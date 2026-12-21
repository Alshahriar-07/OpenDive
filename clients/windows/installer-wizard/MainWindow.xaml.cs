using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Media.Animation;
using Microsoft.Win32;

namespace OpendiveInstaller;

public partial class MainWindow : Window
{
    private static readonly string[] StepNames =
    {
        "Welcome",
        "Agreement",
        "Install location",
        "Voice hotkey",
        "Options",
        "Install",
    };

    private const string ReleaseNotesUrl = "https://github.com/Alshahriar-07/OpenDive/releases";

    // Page indices: 0 Welcome, 1 Agreement, 2 Location, 3 Voice hotkey, 4 Options, 5 Install, 6 Done.
    private readonly Grid[] _pages;
    private readonly TextBlock[] _phaseLabels = new TextBlock[InstallerCore.Phases.Length];
    private readonly List<TextBlock> _stepLabels = new();
    private readonly List<Border> _stepDots = new();
    private readonly List<ExistingInstall> _existing = new();

    private int _page;
    private SetupMode _mode = SetupMode.Install;
    private bool _busy;
    private bool _finished;
    private bool _uninstalled;
    private int _resultRc;
    private string _completedDir = "";
    private bool _loading = true;
    private bool _dirEdited;
    private string _voiceHotkey = "Space";

    public MainWindow()
    {
        InitializeComponent();
        // Stay inside the work area on small screens and 125% / 150% scaling.
        var work = SystemParameters.WorkArea;
        if (work.Width > 0 && work.Height > 0)
        {
            MaxWidth = Math.Max(MinWidth, work.Width);
            MaxHeight = Math.Max(MinHeight, work.Height);
            Width = Math.Min(Width, MaxWidth);
            Height = Math.Min(Height, MaxHeight);
        }
        _pages = new[]
        {
            PageWelcome, PageAgreement, PageLocation, PageVoiceHotkey, PageOptions, PageInstall, PageDone,
        };
        SideVersion.Text = $"Setup · version {InstallerCore.Version}";
        PrivacyText.Text = PrivacyPolicy.Text;
        TermsText.Text = TermsOfService.Text;
        DirBox.Text = InstallOptions.DefaultInstallDir;
        UpdateHotkeyBox();
        _completedDir = InstallOptions.DefaultInstallDir;
        BuildStepList();
        BuildPhaseList();
        _existing.AddRange(InstallerCore.DetectExisting());
        if (_existing.Count > 0)
        {
            ExistingPanel.Visibility = Visibility.Visible;
            var version = _existing.Select(e => e.Version).FirstOrDefault(v => !string.IsNullOrEmpty(v)) ?? "an earlier version";
            ExistingText.Text = $"Opendive {version} is already installed on this PC. Choose what to do:";
        }
        _loading = false;
        ShowPage(0, animate: false);
    }

    // ------------------------------------------------------------- step list
    private void BuildStepList()
    {
        for (int i = 0; i < StepNames.Length; i++)
        {
            var row = new Grid { Margin = new Thickness(0, 0, 0, 14), Height = 24 };
            row.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(24) });
            row.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            var dot = new Border
            {
                Width = 22, Height = 22, CornerRadius = new CornerRadius(11),
                Background = Brushes.Transparent,
                BorderBrush = (Brush)FindResource("BorderStrong"), BorderThickness = new Thickness(1),
                Child = new TextBlock
                {
                    Text = (i + 1).ToString(),
                    FontSize = 12,
                    FontWeight = FontWeights.SemiBold,
                    Foreground = (Brush)FindResource("CloudTertiary"),
                    HorizontalAlignment = HorizontalAlignment.Center,
                    VerticalAlignment = VerticalAlignment.Center,
                },
            };
            var label = new TextBlock
            {
                Text = StepNames[i],
                FontSize = 13,
                Margin = new Thickness(10, 0, 0, 0),
                VerticalAlignment = VerticalAlignment.Center,
                Foreground = (Brush)FindResource("CloudTertiary"),
            };
            Grid.SetColumn(dot, 0);
            Grid.SetColumn(label, 1);
            row.Children.Add(dot);
            row.Children.Add(label);
            StepPanel.Children.Add(row);
            _stepDots.Add(dot);
            _stepLabels.Add(label);
        }
    }

    private void BuildPhaseList()
    {
        for (int i = 0; i < InstallerCore.Phases.Length; i++)
        {
            var label = new TextBlock
            {
                Text = "○  " + InstallerCore.Phases[i],
                FontSize = 13,
                Foreground = (Brush)FindResource("CloudTertiary"),
                Margin = new Thickness(0, 0, 0, 10),
            };
            _phaseLabels[i] = label;
            PhaseList.Children.Add(label);
        }
    }

    private void UpdateSteps()
    {
        var cloud = (Brush)FindResource("Cloud");
        var secondary = (Brush)FindResource("CloudSecondary");
        var tertiary = (Brush)FindResource("CloudTertiary");
        var blue = (Brush)FindResource("Blue");
        int current = _page >= 6 ? StepNames.Length : _page;
        for (int i = 0; i < _stepLabels.Count; i++)
        {
            var label = _stepLabels[i];
            var dot = _stepDots[i];
            var number = (TextBlock)dot.Child;
            if (i < current)
            {
                // Done: check mark, dimmed text.
                dot.Background = (Brush)FindResource("BlueSoft");
                dot.BorderBrush = blue;
                number.Text = "✓";
                number.Foreground = cloud;
                label.Foreground = secondary;
                label.FontWeight = FontWeights.Normal;
            }
            else if (i == current)
            {
                // Current: blue number ring, cloud text.
                dot.Background = Brushes.Transparent;
                dot.BorderBrush = blue;
                number.Text = (i + 1).ToString();
                number.Foreground = cloud;
                label.Foreground = cloud;
                label.FontWeight = FontWeights.SemiBold;
            }
            else
            {
                dot.Background = Brushes.Transparent;
                dot.BorderBrush = (Brush)FindResource("BorderStrong");
                number.Text = (i + 1).ToString();
                number.Foreground = tertiary;
                label.Foreground = tertiary;
                label.FontWeight = FontWeights.Normal;
            }
        }
    }

    private void ShowPage(int page, bool animate = true)
    {
        _page = page;
        for (int i = 0; i < _pages.Length; i++)
        {
            _pages[i].Visibility = i == page ? Visibility.Visible : Visibility.Collapsed;
        }
        if (animate && page < _pages.Length)
        {
            // 280 ms enter transition: fade + 8 px rise, transform/opacity only.
            var target = _pages[page];
            var translate = new TranslateTransform(0, 8);
            target.RenderTransform = translate;
            var duration = TimeSpan.FromMilliseconds(280);
            var ease = new CubicEase { EasingMode = EasingMode.EaseOut };
            target.BeginAnimation(OpacityProperty, new DoubleAnimation(0, 1, duration) { EasingFunction = ease });
            translate.BeginAnimation(TranslateTransform.YProperty, new DoubleAnimation(8, 0, duration) { EasingFunction = ease });
        }
        UpdateSteps();
        UpdateButtons();
    }

    private SetupMode SelectedMode()
    {
        if (_existing.Count == 0) return SetupMode.Install;
        if (ModeRepair.IsChecked == true) return SetupMode.Repair;
        if (ModeUninstall.IsChecked == true) return SetupMode.Uninstall;
        return SetupMode.Modify;
    }

    private void UpdateButtons()
    {
        var secondary = (Brush)FindResource("CloudSecondary");
        BackButton.Visibility = _page > 0 && _page <= 4 && !_busy ? Visibility.Visible : Visibility.Collapsed;
        CancelButton.Visibility = !_busy && _page <= 4 ? Visibility.Visible : Visibility.Collapsed;
        NextButton.IsEnabled = !_busy && !_finished;
        NextButton.Visibility = _page == 5 ? Visibility.Collapsed : Visibility.Visible;
        ReleaseNotesLink.Visibility = Visibility.Collapsed;
        FooterNote.Text = "";
        FooterNote.Foreground = secondary;

        switch (_page)
        {
            case 0:
                if (_existing.Count == 0)
                {
                    NextButton.Content = "Continue";
                }
                else
                {
                    NextButton.Content = SelectedMode() switch
                    {
                        SetupMode.Repair => "Repair",
                        SetupMode.Uninstall => "Uninstall",
                        _ => "Continue",
                    };
                }
                break;
            case 1:
                NextButton.Content = "Accept & Continue";
                NextButton.IsEnabled = AcceptCheck.IsChecked == true && !_busy;
                if (AcceptCheck.IsChecked != true)
                {
                    FooterNote.Text = "Tick the box above to accept the Terms and the Privacy Policy.";
                }
                break;
            case 2:
                NextButton.Content = "Next";
                NextButton.IsEnabled = !_busy && IsValidDir();
                if (!IsValidDir())
                {
                    FooterNote.Text = "Choose a valid folder on a local drive.";
                }
                else if (AllUsersCheck.IsChecked == true)
                {
                    LocationNote.Text = "Windows will ask for administrator approval before installing.";
                }
                break;
            case 3:
                NextButton.Content = "Next";
                break;
            case 4:
                var prefMode = SelectedMode();
                NextButton.Content = prefMode == SetupMode.Modify && _existing.Count > 0
                    ? "Update"
                    : "Install";
                break;
            case 5:
                NextButton.Content = "Installing…";
                break;
            case 6:
                if (_finished && _resultRc == 0 && !_uninstalled)
                {
                    NextButton.Content = "Open Opendive";
                    NextButton.IsEnabled = true;
                    ReleaseNotesLink.Visibility = Visibility.Visible;
                }
                else
                {
                    NextButton.Content = "Close";
                    NextButton.IsEnabled = true;
                }
                BackButton.Visibility = Visibility.Collapsed;
                CancelButton.Visibility = Visibility.Collapsed;
                break;
        }
    }

    // ------------------------------------------------------------- events
    private void Mode_Changed(object sender, RoutedEventArgs e)
    {
        if (_loading) return;
        UpdateButtons();
    }

    private void AgreementTab_Changed(object sender, RoutedEventArgs e)
    {
        if (_loading || TermsText == null || PrivacyText == null) return;
        bool privacy = TabPrivacy.IsChecked == true;
        TermsText.Visibility = privacy ? Visibility.Collapsed : Visibility.Visible;
        PrivacyText.Visibility = privacy ? Visibility.Visible : Visibility.Collapsed;
        (privacy ? PrivacyText : TermsText).ScrollToHome();
    }

    private void Accept_Changed(object sender, RoutedEventArgs e)
    {
        if (_loading) return;
        UpdateButtons();
    }

    private bool IsValidDir()
    {
        var dir = (DirBox.Text ?? "").Trim();
        return dir.Length > 0 && Path.IsPathRooted(dir);
    }

    private void Dir_Changed(object sender, TextChangedEventArgs e)
    {
        if (_loading) return;
        _dirEdited = true;
        UpdateButtons();
    }

    private void AllUsers_Changed(object sender, RoutedEventArgs e)
    {
        if (_loading) return;
        bool all = AllUsersCheck.IsChecked == true;
        if (!_dirEdited || string.Equals((DirBox.Text ?? "").Trim(), InstallOptions.PerUserDir, StringComparison.OrdinalIgnoreCase)
            || string.Equals((DirBox.Text ?? "").Trim(), InstallOptions.AllUsersDir, StringComparison.OrdinalIgnoreCase))
        {
            var wasLoading = _loading;
            _loading = true;
            DirBox.Text = all ? InstallOptions.AllUsersDir : InstallOptions.PerUserDir;
            _loading = wasLoading;
            _dirEdited = false;
        }
        LocationNote.Text = all ? "Windows will ask for administrator approval before installing." : "";
        UpdateButtons();
    }

    private void Browse_Click(object sender, RoutedEventArgs e)
    {
        var dialog = new OpenFolderDialog
        {
            Title = "Choose the Opendive install folder",
            InitialDirectory = Directory.Exists(DirBox.Text) ? DirBox.Text : InstallOptions.DefaultInstallDir,
        };
        if (dialog.ShowDialog(this) == true)
        {
            DirBox.Text = dialog.FolderName;
            _dirEdited = true;
        }
    }

    private void UpdateHotkeyBox()
    {
        if (HotkeyBox == null) return;
        HotkeyBox.Text = _voiceHotkey.Contains('+') ? _voiceHotkey : "Double-tap " + _voiceHotkey;
    }

    private static string? KeyName(Key key)
    {
        if (key >= Key.F1 && key <= Key.F24) return key.ToString();
        if (key >= Key.A && key <= Key.Z) return key.ToString();
        if (key >= Key.D0 && key <= Key.D9) return ((char)('0' + (key - Key.D0))).ToString();
        if (key >= Key.NumPad0 && key <= Key.NumPad9) return ((char)('0' + (key - Key.NumPad0))).ToString();
        return key switch
        {
            Key.Space => "Space",
            Key.Enter or Key.Return => "Enter",
            Key.Back => "Backspace",
            Key.Delete => "Delete",
            Key.Insert => "Insert",
            Key.Home => "Home",
            Key.End => "End",
            Key.PageUp => "PageUp",
            Key.PageDown or Key.Next => "PageDown",
            Key.Up => "Up",
            Key.Down => "Down",
            Key.Left => "Left",
            Key.Right => "Right",
            _ => null,
        };
    }

    private void HotkeyBox_PreviewKeyDown(object sender, KeyEventArgs e)
    {
        var key = e.Key == Key.System ? e.SystemKey : e.Key;
        if (key is Key.LeftCtrl or Key.RightCtrl or Key.LeftAlt or Key.RightAlt
            or Key.LeftShift or Key.RightShift or Key.LWin or Key.RWin) return;
        if (key == Key.Tab) return;
        e.Handled = true;
        var mods = Keyboard.Modifiers;
        var name = KeyName(key);
        if (name == null)
        {
            FooterNote.Text = "That key cannot be used as a hotkey.";
            return;
        }
        bool anyMod = (mods & (ModifierKeys.Control | ModifierKeys.Alt | ModifierKeys.Shift | ModifierKeys.Windows)) != 0;
        bool functionKey = key >= Key.F1 && key <= Key.F24;
        if (!anyMod && name != "Space" && !functionKey)
        {
            FooterNote.Text = "Use Space on its own, a function key, or hold Ctrl, Alt, Shift or Win.";
            return;
        }
        var parts = new List<string>();
        if ((mods & ModifierKeys.Control) != 0) parts.Add("Ctrl");
        if ((mods & ModifierKeys.Alt) != 0) parts.Add("Alt");
        if ((mods & ModifierKeys.Shift) != 0) parts.Add("Shift");
        if ((mods & ModifierKeys.Windows) != 0) parts.Add("Win");
        parts.Add(name);
        _voiceHotkey = string.Join("+", parts);
        UpdateHotkeyBox();
        FooterNote.Text = "";
    }

    private void HotkeyReset_Click(object sender, RoutedEventArgs e)
    {
        _voiceHotkey = "Space";
        UpdateHotkeyBox();
        FooterNote.Text = "";
    }

    private void Cancel_Click(object sender, RoutedEventArgs e)
    {
        if (_busy) return;
        Close();
    }

    private void ReleaseNotes_Click(object sender, RoutedEventArgs e)
    {
        try
        {
            Process.Start(new ProcessStartInfo { FileName = ReleaseNotesUrl, UseShellExecute = true });
        }
        catch
        {
            // Nothing else to do offline.
        }
    }

    private void Back_Click(object sender, RoutedEventArgs e)
    {
        if (_busy) return;
        if (_page > 0 && _page <= 4) ShowPage(_page - 1);
    }

    private void Next_Click(object sender, RoutedEventArgs e)
    {
        if (_busy) return;
        switch (_page)
        {
            case 0:
                _mode = SelectedMode();
                if (_mode == SetupMode.Repair || _mode == SetupMode.Uninstall)
                {
                    var current = _existing.Select(e => e.InstallLocation).FirstOrDefault(p => !string.IsNullOrWhiteSpace(p));
                    if (!string.IsNullOrWhiteSpace(current)) _completedDir = current!;
                    StartWork();
                    return;
                }
                if (_existing.Count > 0 && _mode == SetupMode.Modify && !_dirEdited)
                {
                    var installed = _existing.Select(e => e.InstallLocation).FirstOrDefault(p => !string.IsNullOrWhiteSpace(p));
                    if (!string.IsNullOrWhiteSpace(installed)) DirBox.Text = installed!;
                }
                ShowPage(1);
                return;
            case 1:
                if (AcceptCheck.IsChecked != true) return;
                ShowPage(2);
                return;
            case 2:
                if (!IsValidDir()) return;
                ShowPage(3);
                return;
            case 3:
                ShowPage(4);
                return;
            case 4:
                _mode = SelectedMode();
                if (AllUsersCheck.IsChecked == true && !InstallerCore.IsElevated())
                {
                    RunElevatedInstall();
                    return;
                }
                StartWork();
                return;
            case 6:
                if (_finished && _resultRc == 0 && !_uninstalled && RunCheck.IsChecked == true)
                {
                    InstallerCore.Launch(_completedDir);
                }
                Close();
                return;
        }
    }

    private InstallOptions BuildOptions()
    {
        var opts = new InstallOptions
        {
            InstallDir = (DirBox.Text ?? "").Trim(),
            AllUsers = AllUsersCheck.IsChecked == true,
            StartWithWindows = StartCheck.IsChecked == true,
            DesktopShortcut = ShortcutCheck.IsChecked == true,
            RunAfterInstall = RunCheck.IsChecked == true,
            VoiceHotkey = _voiceHotkey,
        };
        if (string.IsNullOrWhiteSpace(opts.InstallDir))
        {
            opts.InstallDir = opts.AllUsers ? InstallOptions.AllUsersDir : InstallOptions.PerUserDir;
        }
        return opts;
    }

    /// <summary>"Install for all users" is the only path that asks for admin approval.</summary>
    private async void RunElevatedInstall()
    {
        if (_busy) return;
        _busy = true;
        UpdateButtons();
        var opts = BuildOptions();
        _completedDir = opts.EffectiveDir;
        var exe = Environment.ProcessPath;
        string args = $"--elevated --silent --mode install --dir \"{opts.InstallDir}\" --all-users" +
                      $" --startup {(opts.StartWithWindows ? "1" : "0")} --shortcut {(opts.DesktopShortcut ? "1" : "0")}" +
                      $" --hotkey \"{opts.VoiceHotkey}\" --run 0";
        int rc;
        try
        {
            rc = await Task.Run(() =>
            {
                var psi = new ProcessStartInfo { FileName = exe!, Arguments = args, UseShellExecute = true, Verb = "runas" };
                using var p = Process.Start(psi);
                if (p == null) return 1;
                p.WaitForExit();
                return p.ExitCode;
            });
        }
        catch
        {
            rc = 1223; // elevation was declined
        }
        _busy = false;
        _finished = true;
        _resultRc = rc;
        ShowDone(rc, opts);
    }

    // ------------------------------------------------------------- install work
    private async void StartWork()
    {
        _busy = true;
        _finished = false;
        var opts = BuildOptions();
        if (_mode == SetupMode.Repair && !string.IsNullOrWhiteSpace(_completedDir) && !IsValidDir())
        {
            opts.InstallDir = _completedDir;
        }
        if (_mode == SetupMode.Uninstall)
        {
            opts.AllUsers = _existing.Any(e => e.AllUsers) || AllUsersCheck.IsChecked == true;
        }
        _completedDir = opts.EffectiveDir;

        ProgressHeadline.Text = _mode switch
        {
            SetupMode.Repair => "Repairing Opendive…",
            SetupMode.Uninstall => "Uninstalling Opendive…",
            SetupMode.Modify => "Updating Opendive…",
            _ => "Installing Opendive…",
        };
        ProgressBar.Value = 0;
        ProgressPercent.Text = "0%";
        for (int i = 0; i < _phaseLabels.Length; i++)
        {
            _phaseLabels[i].Text = "○  " + InstallerCore.Phases[i];
            _phaseLabels[i].Foreground = (Brush)FindResource("CloudTertiary");
        }
        ShowPage(5);

        var progress = new Progress<SetupProgress>(p =>
        {
            if (!string.IsNullOrEmpty(p.Status)) ProgressHeadline.Text = p.Status;
            ProgressBar.Value = p.Percent;
            ProgressPercent.Text = $"{p.Percent}%";
            var cloud = (Brush)FindResource("Cloud");
            var blue = (Brush)FindResource("Blue");
            var tertiary = (Brush)FindResource("CloudTertiary");
            for (int i = 0; i < _phaseLabels.Length; i++)
            {
                var lbl = _phaseLabels[i];
                var name = InstallerCore.Phases[i];
                if (i < p.Phase || p.Percent >= 100)
                {
                    lbl.Text = "✓  " + name;
                    lbl.Foreground = cloud;
                }
                else if (i == p.Phase)
                {
                    lbl.Text = "●  " + name;
                    lbl.Foreground = blue;
                }
                else
                {
                    lbl.Text = "○  " + name;
                    lbl.Foreground = tertiary;
                }
            }
        });

        int rc;
        var mode = _mode;
        try
        {
            rc = await Task.Run(() => InstallerCore.Execute(mode, opts, progress));
        }
        catch
        {
            rc = 1;
        }
        _resultRc = rc;
        _busy = false;
        _finished = true;
        _uninstalled = mode == SetupMode.Uninstall && rc == 0;
        ShowDone(rc, opts);
    }

    private void ShowDone(int rc, InstallOptions opts)
    {
        var cloud = (Brush)FindResource("Cloud");
        var tertiary = (Brush)FindResource("CloudTertiary");
        var mode = _mode;
        if (rc == 0)
        {
            ProgressBar.Value = 100;
            ProgressPercent.Text = "100%";
            foreach (var lbl in _phaseLabels)
            {
                var name = lbl.Text.Length > 3 ? lbl.Text.Substring(3) : lbl.Text;
                lbl.Text = "✓  " + name;
                lbl.Foreground = cloud;
            }
            CompleteBadge.Background = (Brush)FindResource("Blue");
            CompleteGlyph.Text = "✓";
            CompleteGlyph.Foreground = cloud;
            CompleteTitle.Text = mode switch
            {
                SetupMode.Repair => "Opendive is repaired",
                SetupMode.Uninstall => "Opendive has been removed",
                SetupMode.Modify => $"Opendive {InstallerCore.Version} is ready",
                _ => "Opendive is installed",
            };
            CompleteText.Text = mode switch
            {
                SetupMode.Repair => "The Opendive files were restored. Your settings and startup options were kept.",
                SetupMode.Uninstall => "Opendive was removed from this PC, including its Start menu entry, startup entry and shortcuts. Your settings and data in %APPDATA%\\Opendive were kept — delete that folder yourself if you want them gone.",
                _ => $"Opendive {InstallerCore.Version} is installed in {opts.EffectiveDir}. Start it from the Start menu, the desktop shortcut (if you chose one), or sign in to Windows if you turned on startup. Opendive opens as the Island on the top of your screen, and from there you can open the main app.",
            };
            RunNote.Visibility = mode == SetupMode.Uninstall ? Visibility.Collapsed : Visibility.Visible;
            RunNote.Text = mode == SetupMode.Uninstall ? "" : "The default connection works out of the box; you can add your own AI provider key in Settings → AI Providers.";
            RunNote.Foreground = tertiary;
        }
        else
        {
            CompleteBadge.Background = (Brush)FindResource("Graphite");
            CompleteGlyph.Text = "!";
            CompleteGlyph.Foreground = cloud;
            CompleteTitle.Text = "Setup did not finish";
            CompleteText.Text = rc == 1223
                ? "Administrator approval was cancelled, so nothing was changed. Choose the per-user install (no administrator needed) or try again."
                : $"Setup returned code {rc}. Nothing was left half-installed. Logs are in {InstallerCore.LogDir()}.";
            RunNote.Visibility = Visibility.Collapsed;
        }
        ShowPage(6);
    }
}
