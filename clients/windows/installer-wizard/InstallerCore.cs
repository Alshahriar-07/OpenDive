using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Reflection;
using System.Security.Principal;
using System.Text;
using Microsoft.Win32;

namespace OpendiveInstaller;

public enum SetupMode
{
    Install,
    Modify,
    Repair,
    Uninstall,
}

public sealed record SetupProgress(int Percent, int Phase, string Status);

public sealed class InstallOptions
{
    /// <summary>Per-user default: no administrator prompt.</summary>
    public static string PerUserDir =>
        Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Programs", "Opendive");

    /// <summary>All-users location, used only when "Install for all users" is chosen.</summary>
    public static string AllUsersDir =>
        Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles), "Opendive");

    public static string DefaultInstallDir => PerUserDir;

    public string InstallDir { get; set; } = "";
    public bool AllUsers { get; set; }
    public bool StartWithWindows { get; set; }
    public bool DesktopShortcut { get; set; } = true;
    public bool RunAfterInstall { get; set; } = true;
    // Kept for the app's one-time install_options.json reader (v2.5: no tray or hidden background start).
    public bool Background { get; set; }
    public bool WakeWord { get; set; }
    /// <summary>Voice hotkey chosen at install time ("Space" = double-tap Space).</summary>
    public string VoiceHotkey { get; set; } = "Space";

    public string EffectiveDir =>
        string.IsNullOrWhiteSpace(InstallDir) ? (AllUsers ? AllUsersDir : PerUserDir) : InstallDir.Trim();
}

public sealed class ExistingInstall
{
    public string DisplayName { get; set; } = "";
    public string Version { get; set; } = "";
    public string ProductCode { get; set; } = "";
    public string InstallLocation { get; set; } = "";
    public bool AllUsers { get; set; }
}

/// <summary>
/// The v2.1 setup engine: per-user install by default (no administrator prompt),
/// optional all-users install, real progress percentage (copying files,
/// shortcuts, registering the app), a --silent / /S mode, and logs in local
/// app data. It never touches the network.
/// </summary>
public static class InstallerCore
{
    public const string ProductName = "Opendive";
    public const string Publisher = "Eagox Studio";
    public const string Version = "2.5.0";
    public const string PayloadResourceName = "Opendive.zip";
    public const string RunKeyPath = @"Software\Microsoft\Windows\CurrentVersion\Run";
    public const string RunValueName = "Opendive";
    public const string OptionsFileName = "install_options.json";
    public const string UninstallKeyPath = @"Software\Microsoft\Windows\CurrentVersion\Uninstall\Opendive";

    public static readonly string[] Phases =
    {
        "Preparing",
        "Copying files",
        "Creating shortcuts",
        "Registering Opendive",
    };

    public static string OptionsFilePath() =>
        Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData), "Opendive", OptionsFileName);

    public static string StartMenuShortcut(bool allUsers) =>
        Path.Combine(allUsers
                ? Environment.GetFolderPath(Environment.SpecialFolder.CommonPrograms)
                : Environment.GetFolderPath(Environment.SpecialFolder.Programs),
            "Opendive.lnk");

    public static string DesktopShortcutPath(bool allUsers) =>
        Path.Combine(allUsers
                ? Environment.GetFolderPath(Environment.SpecialFolder.CommonDesktopDirectory)
                : Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory),
            "Opendive.lnk");

    public static string ShortcutPath() => DesktopShortcutPath(false);

    public static string LauncherPath(string installDir) =>
        Path.Combine(installDir, "bin", "opendive-desktop.exe");

    /// <summary>Installer logs live in local app data (never in a shared temp folder).</summary>
    public static string LogDir()
    {
        var dir = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Opendive", "logs");
        Directory.CreateDirectory(dir);
        return dir;
    }

    public static string LogPath() => Path.Combine(LogDir(), "setup.log");

    public static void Log(string message)
    {
        try
        {
            File.AppendAllText(LogPath(), $"{DateTime.Now:yyyy-MM-dd HH:mm:ss} {message}{Environment.NewLine}", new UTF8Encoding(false));
        }
        catch
        {
            // Logging is best-effort.
        }
    }

    public static bool IsElevated()
    {
        try
        {
            using var identity = WindowsIdentity.GetCurrent();
            var principal = new WindowsPrincipal(identity);
            return principal.IsInRole(WindowsBuiltInRole.Administrator);
        }
        catch
        {
            return false;
        }
    }

    // ------------------------------------------------------------ embedded payload
    public static bool HasPayload() => PayloadSize() > 0;

    public static long PayloadSize()
    {
        try
        {
            using var stream = Assembly.GetExecutingAssembly().GetManifestResourceStream(PayloadResourceName);
            return stream?.Length ?? 0;
        }
        catch
        {
            return 0;
        }
    }

    // ---------------------------------------------------------- existing install
    public static List<ExistingInstall> DetectExisting()
    {
        var found = new List<ExistingInstall>();
        foreach (var (hive, allUsers) in new[] { (RegistryHive.CurrentUser, false), (RegistryHive.LocalMachine, true) })
        {
            foreach (var view in new[] { RegistryView.Registry64, RegistryView.Registry32 })
            {
                try
                {
                    using var baseKey = RegistryKey.OpenBaseKey(hive, view);
                    using var key = baseKey.OpenSubKey(@"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\Opendive");
                    if (key == null) continue;
                    var display = (key.GetValue("DisplayName") as string ?? "").Trim();
                    if (!string.Equals(display, ProductName, StringComparison.OrdinalIgnoreCase)) continue;
                    var item = new ExistingInstall
                    {
                        DisplayName = display,
                        Version = (key.GetValue("DisplayVersion") as string ?? "").Trim(),
                        ProductCode = "Opendive",
                        InstallLocation = (key.GetValue("InstallLocation") as string ?? "").Trim(),
                        AllUsers = allUsers,
                    };
                    if (!found.Any(f => string.Equals(f.InstallLocation, item.InstallLocation, StringComparison.OrdinalIgnoreCase) && f.AllUsers == item.AllUsers))
                    {
                        found.Add(item);
                    }
                }
                catch
                {
                    // A missing hive or unreadable key is skipped.
                }
            }
        }
        return found;
    }

    // ------------------------------------------------------------- shell integration
    public static void ApplyShellIntegration(InstallOptions opts)
    {
        var dir = opts.EffectiveDir;
        try
        {
            using var run = Registry.CurrentUser.CreateSubKey(RunKeyPath, true);
            if (run != null)
            {
                if (opts.StartWithWindows)
                {
                    var exe = LauncherPath(dir);
                    run.SetValue(RunValueName, $"\"{exe}\"", RegistryValueKind.String);
                }
                else
                {
                    run.DeleteValue(RunValueName, false);
                }
            }
        }
        catch
        {
            // The startup entry is best-effort; the app still works.
        }
        try
        {
            var lnk = DesktopShortcutPath(opts.AllUsers);
            if (opts.DesktopShortcut)
            {
                CreateShortcut(lnk, dir);
            }
            else if (File.Exists(lnk))
            {
                File.Delete(lnk);
            }
        }
        catch
        {
            // The desktop shortcut is best-effort.
        }
        try
        {
            if (!opts.AllUsers)
            {
                var other = DesktopShortcutPath(true);
                if (File.Exists(other) && opts.DesktopShortcut == false) File.Delete(other);
            }
        }
        catch
        {
            // Nothing to clean up.
        }
    }

    public static void CreateStartMenuShortcut(string installDir, bool allUsers)
    {
        try
        {
            CreateShortcut(StartMenuShortcut(allUsers), installDir);
        }
        catch
        {
            // Start menu entry is best-effort.
        }
    }

    private static void CreateShortcut(string lnk, string installDir)
    {
        var exe = LauncherPath(installDir);
        var shellType = Type.GetTypeFromProgID("WScript.Shell")
            ?? throw new InvalidOperationException("WScript.Shell is not available");
        var shell = Activator.CreateInstance(shellType)!;
        var sc = shellType.InvokeMember("CreateShortcut", BindingFlags.InvokeMethod, null, shell, new object[] { lnk })!;
        var scType = sc.GetType();
        scType.InvokeMember("TargetPath", BindingFlags.SetProperty, null, sc, new object[] { exe });
        scType.InvokeMember("WorkingDirectory", BindingFlags.SetProperty, null, sc, new object[] { installDir });
        var ico = Path.Combine(installDir, "assets", "opendive.ico");
        scType.InvokeMember("IconLocation", BindingFlags.SetProperty, null, sc, new object[] { File.Exists(ico) ? ico : exe + ",0" });
        scType.InvokeMember("Description", BindingFlags.SetProperty, null, sc, new object[] { "Opendive" });
        scType.InvokeMember("Save", BindingFlags.InvokeMethod, null, sc, null);
    }

    public static void RemoveShellIntegration(bool allUsers)
    {
        try
        {
            using var run = Registry.CurrentUser.OpenSubKey(RunKeyPath, true);
            run?.DeleteValue(RunValueName, false);
        }
        catch
        {
            // Nothing to remove.
        }
        foreach (var path in new[] { DesktopShortcutPath(false), DesktopShortcutPath(true), StartMenuShortcut(false), StartMenuShortcut(true) })
        {
            try
            {
                if (File.Exists(path)) File.Delete(path);
            }
            catch
            {
                // Nothing to remove.
            }
        }
    }

    // --------------------------------------------------------------- registration
    public static void WriteUninstallEntry(InstallOptions opts, long sizeBytes)
    {
        var dir = opts.EffectiveDir;
        try
        {
            var hive = opts.AllUsers ? Registry.LocalMachine : Registry.CurrentUser;
            using var key = hive.CreateSubKey(UninstallKeyPath, true);
            if (key == null) return;
            key.SetValue("DisplayName", ProductName, RegistryValueKind.String);
            key.SetValue("DisplayVersion", Version, RegistryValueKind.String);
            key.SetValue("Publisher", Publisher, RegistryValueKind.String);
            key.SetValue("InstallLocation", dir, RegistryValueKind.String);
            key.SetValue("DisplayIcon", Path.Combine(dir, "assets", "opendive.ico"), RegistryValueKind.String);
            key.SetValue("UninstallString", $"\"{Environment.ProcessPath}\" --silent --mode uninstall{(opts.AllUsers ? " --all-users" : "")}", RegistryValueKind.String);
            key.SetValue("NoModify", 1, RegistryValueKind.DWord);
            key.SetValue("NoRepair", 1, RegistryValueKind.DWord);
            key.SetValue("EstimatedSize", (int)Math.Max(1, sizeBytes / 1024), RegistryValueKind.DWord);
        }
        catch (Exception ex)
        {
            Log($"register failed: {ex.Message}");
        }
    }

    public static void RemoveUninstallEntry(bool allUsers)
    {
        try
        {
            var hive = allUsers ? Registry.LocalMachine : Registry.CurrentUser;
            hive.DeleteSubKeyTree(UninstallKeyPath, false);
        }
        catch
        {
            // Nothing to remove.
        }
    }

    /// <summary>Return a safe canonical hotkey ("Space", "Ctrl+Shift+Space"), or null.</summary>
    public static string? SanitizeHotkey(string? raw)
    {
        var text = (raw ?? "").Trim();
        if (text.Length == 0 || text.Length > 40) return null;
        if (!System.Text.RegularExpressions.Regex.IsMatch(text, @"^[A-Za-z0-9+]+$")) return null;
        var parts = text.Split('+', StringSplitOptions.RemoveEmptyEntries);
        if (parts.Length == 0) return null;
        var mods = new List<string>();
        string? key = null;
        foreach (var part in parts)
        {
            var up = part.ToUpperInvariant();
            if (up is "CTRL" or "CONTROL")
            {
                if (!mods.Contains("Ctrl")) mods.Add("Ctrl");
            }
            else if (up is "ALT" or "OPTION")
            {
                if (!mods.Contains("Alt")) mods.Add("Alt");
            }
            else if (up == "SHIFT")
            {
                if (!mods.Contains("Shift")) mods.Add("Shift");
            }
            else if (up is "WIN" or "WINDOWS" or "META" or "SUPER")
            {
                if (!mods.Contains("Win")) mods.Add("Win");
            }
            else
            {
                if (key != null) return null;
                if (up == "ESC") up = "Esc";
                if (up == "RETURN") up = "Enter";
                key = up;
            }
        }
        if (key == null) return null;
        if (key.Length == 1)
        {
            if (!char.IsAsciiLetterOrDigit(key[0])) return null;
            key = key.ToUpperInvariant() == key || key.Length == 1 ? key.ToUpperInvariant() : key;
        }
        else if (!System.Text.RegularExpressions.Regex.IsMatch(key, @"^(SPACE|ENTER|TAB|BACKSPACE|DELETE|INSERT|HOME|END|PAGEUP|PAGEDOWN|UP|DOWN|LEFT|RIGHT|F([1-9]|1[0-9]|2[0-4]))$"))
        {
            return null;
        }
        var ordered = new List<string>();
        foreach (var m in new[] { "Ctrl", "Alt", "Shift", "Win" })
        {
            if (mods.Contains(m)) ordered.Add(m);
        }
        ordered.Add(key == "SPACE" ? "Space" : key);
        return string.Join("+", ordered);
    }

    /// <summary>Stop Opendive (and its bundled Python brain) so files can be replaced or removed.</summary>
    public static void StopRunningApp(string? dir = null)
    {
        foreach (var name in new[] { "opendive-desktop", "opendive-windows" })
        {
            try
            {
                foreach (var p in Process.GetProcessesByName(name))
                {
                    try { p.Kill(true); p.WaitForExit(3000); } catch { }
                }
            }
            catch
            {
                // best-effort
            }
        }
        var prefix = string.IsNullOrWhiteSpace(dir) ? null : dir!.TrimEnd('\\') + "\\";
        foreach (var name in new[] { "python", "pythonw" })
        {
            try
            {
                foreach (var p in Process.GetProcessesByName(name))
                {
                    try
                    {
                        var path = p.MainModule?.FileName ?? "";
                        if (path.Length == 0) continue;
                        bool ours = prefix != null
                            ? path.StartsWith(prefix, StringComparison.OrdinalIgnoreCase)
                            : path.IndexOf("\\Opendive\\brain\\python\\", StringComparison.OrdinalIgnoreCase) >= 0;
                        if (!ours) continue;
                        p.Kill(true);
                        p.WaitForExit(3000);
                    }
                    catch
                    {
                        // The process may have exited or belong to another user.
                    }
                }
            }
            catch
            {
                // best-effort
            }
        }
    }

    public static void WriteOptions(InstallOptions opts)
    {
        var path = OptionsFilePath();
        Directory.CreateDirectory(Path.GetDirectoryName(path)!);
        var json =
            "{\n" +
            $"  \"version\": \"{Version}\",\n" +
            $"  \"install_dir\": \"{opts.EffectiveDir.Replace("\\", "\\\\")}\",\n" +
            $"  \"all_users\": {(opts.AllUsers ? "true" : "false")},\n" +
            $"  \"start_with_windows\": {(opts.StartWithWindows ? "true" : "false")},\n" +
            $"  \"background\": {(opts.Background ? "true" : "false")},\n" +
            $"  \"wake_word\": {(opts.WakeWord ? "true" : "false")},\n" +
            $"  \"voice_hotkey\": \"{SanitizeHotkey(opts.VoiceHotkey) ?? "Space"}\",\n" +
            $"  \"desktop_shortcut\": {(opts.DesktopShortcut ? "true" : "false")}\n" +
            "}\n";
        File.WriteAllText(path, json, new UTF8Encoding(false));
    }

    public static void RemoveOptionsFile()
    {
        try
        {
            var path = OptionsFilePath();
            if (File.Exists(path)) File.Delete(path);
        }
        catch
        {
            // The app tolerates a missing or stale options file.
        }
    }

    // ----------------------------------------------------------------- execute
    private static void Report(IProgress<SetupProgress>? progress, int percent, int phase, string status) =>
        progress?.Report(new SetupProgress(Math.Max(0, Math.Min(100, percent)), phase, status));

    private static string NormalizeZipPath(string fullName)
    {
        var rel = fullName.Replace('/', '\\').TrimStart('\\');
        if (string.IsNullOrEmpty(rel)) return "";
        return rel;
    }

    private static void ValidatePayload()
    {
        using var stream = Assembly.GetExecutingAssembly().GetManifestResourceStream(PayloadResourceName)
            ?? throw new InvalidOperationException("This installer carries no application payload.");
        using var zip = new ZipArchive(stream, ZipArchiveMode.Read);

        var required = new[]
        {
            "bin\\opendive-desktop.exe",
            "bin\\opendive-windows.exe",
            "brain\\python\\python.exe",
            "assets\\opendive.ico",
        };
        var paths = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        foreach (var entry in zip.Entries)
        {
            var rel = NormalizeZipPath(entry.FullName);
            if (string.IsNullOrEmpty(rel)) continue;
            if (Path.IsPathRooted(rel) || rel.Split(new[] { '\\' }, StringSplitOptions.RemoveEmptyEntries).Contains(".."))
                throw new InvalidOperationException("The application payload contains an unsafe path.");
            paths.Add(rel.TrimEnd('\\'));
        }
        foreach (var requiredPath in required)
        {
            if (!paths.Contains(requiredPath))
                throw new InvalidOperationException($"The application payload is missing {requiredPath.Replace('\\', '/')}.");
        }
    }

    private static long ReplacePayloadTransactionally(string targetDir, IProgress<SetupProgress>? progress)
    {
        var targetFull = Path.GetFullPath(targetDir);
        var root = Path.GetPathRoot(targetFull) ?? "";
        if (string.Equals(targetFull.TrimEnd(Path.DirectorySeparatorChar), root.TrimEnd(Path.DirectorySeparatorChar), StringComparison.OrdinalIgnoreCase))
            throw new InvalidOperationException("The install location cannot be a drive root.");

        var parent = Path.GetDirectoryName(targetFull);
        if (string.IsNullOrWhiteSpace(parent)) throw new InvalidOperationException("The install location has no parent folder.");
        Directory.CreateDirectory(parent);

        var stageDir = Path.Combine(parent, $".Opendive-stage-{Guid.NewGuid():N}");
        var backupDir = Path.Combine(parent, $".Opendive-backup-{Guid.NewGuid():N}");
        bool hasExisting = Directory.Exists(targetFull);

        try
        {
            Directory.CreateDirectory(stageDir);
            Report(progress, 4, 1, "Copying files… 0%");
            var size = ExtractPayload(stageDir, progress);

            ValidateExtractedPayload(stageDir);
            if (hasExisting)
            {
                Directory.Move(targetFull, backupDir);
            }

            try
            {
                Directory.Move(stageDir, targetFull);
                stageDir = "";
            }
            catch
            {
                if (hasExisting && Directory.Exists(backupDir) && !Directory.Exists(targetFull))
                    Directory.Move(backupDir, targetFull);
                throw;
            }

            if (hasExisting && Directory.Exists(backupDir))
            {
                try { DeleteInstallDir(backupDir); } catch (Exception ex) { Log($"old backup cleanup deferred: {ex.Message}"); }
            }
            return size;
        }
        catch
        {
            if (!string.IsNullOrEmpty(stageDir) && Directory.Exists(stageDir))
            {
                try { Directory.Delete(stageDir, true); } catch { }
            }
            if (hasExisting && Directory.Exists(backupDir) && !Directory.Exists(targetFull))
            {
                try { Directory.Move(backupDir, targetFull); } catch (Exception ex) { Log($"rollback failed: {ex.Message}"); }
            }
            throw;
        }
    }

    private static void ValidateExtractedPayload(string targetDir)
    {
        foreach (var rel in new[]
        {
            Path.Combine("bin", "opendive-desktop.exe"),
            Path.Combine("bin", "opendive-windows.exe"),
            Path.Combine("brain", "python", "python.exe"),
            Path.Combine("assets", "opendive.ico"),
        })
        {
            var file = Path.Combine(targetDir, rel);
            if (!File.Exists(file)) throw new InvalidOperationException($"Extracted payload is missing {rel.Replace('\\', '/')}.");
        }
    }

    private static long ExtractPayload(string targetDir, IProgress<SetupProgress>? progress)
    {
        using var stream = Assembly.GetExecutingAssembly().GetManifestResourceStream(PayloadResourceName)
            ?? throw new InvalidOperationException("This installer carries no application payload.");
        using var zip = new ZipArchive(stream, ZipArchiveMode.Read);
        Directory.CreateDirectory(targetDir);
        long total = zip.Entries.Sum(e => Math.Max(0, e.Length));
        long done = 0;
        int lastPercent = -1;
        foreach (var entry in zip.Entries)
        {
            var rel = NormalizeZipPath(entry.FullName);
            if (string.IsNullOrEmpty(rel)) continue;
            var dest = Path.GetFullPath(Path.Combine(targetDir, rel));
            var targetFull = Path.GetFullPath(targetDir).TrimEnd(Path.DirectorySeparatorChar) + Path.DirectorySeparatorChar;
            if (!dest.StartsWith(targetFull, StringComparison.OrdinalIgnoreCase))
                throw new InvalidOperationException("The application payload contains an unsafe destination.");
            if (rel.EndsWith(Path.DirectorySeparatorChar.ToString()) || entry.FullName.EndsWith("/"))
            {
                Directory.CreateDirectory(dest);
                continue;
            }
            Directory.CreateDirectory(Path.GetDirectoryName(dest)!);
            entry.ExtractToFile(dest, true);
            done += Math.Max(0, entry.Length);
            int pct = total > 0 ? (int)(done * 90 / total) : 90;
            if (pct != lastPercent)
            {
                lastPercent = pct;
                int phase = pct < 10 ? 0 : 1;
                Report(progress, pct, phase, $"Copying files… {pct}%");
            }
        }
        return total;
    }

    private static void DeleteInstallDir(string dir)
    {
        if (string.IsNullOrWhiteSpace(dir) || !Directory.Exists(dir)) return;
        var full = Path.GetFullPath(dir);
        var root = Path.GetPathRoot(full) ?? "";
        if (string.Equals(full.TrimEnd('\\'), root.TrimEnd('\\'), StringComparison.OrdinalIgnoreCase)) return;
        // Remove shortcuts first so Explorer does not keep stale links alive.
        try
        {
            foreach (var file in Directory.EnumerateFiles(full, "*", SearchOption.AllDirectories))
            {
                try { File.SetAttributes(file, FileAttributes.Normal); } catch { }
            }
            Directory.Delete(full, true);
        }
        catch (Exception ex)
        {
            Log($"delete {full} failed: {ex.Message}");
            throw;
        }
    }

    /// <summary>Run one setup mode end to end. Returns 0 on success.</summary>
    public static int Execute(SetupMode mode, InstallOptions opts, IProgress<SetupProgress>? progress = null)
    {
        var stamp = DateTime.Now.ToString("yyyyMMdd-HHmmss");
        Log($"start mode={mode} dir={opts.EffectiveDir} allUsers={opts.AllUsers} elevated={IsElevated()} opts=startup:{opts.StartWithWindows},shortcut:{opts.DesktopShortcut},run:{opts.RunAfterInstall},hotkey:{opts.VoiceHotkey}");
        try
        {
            switch (mode)
            {
                case SetupMode.Install:
                case SetupMode.Modify:
                case SetupMode.Repair:
                    return ExecuteInstall(mode, opts, progress);
                case SetupMode.Uninstall:
                    return ExecuteUninstall(opts, progress);
                default:
                    return 2;
            }
        }
        catch (Exception ex)
        {
            Log($"error mode={mode}: {ex}");
            Report(progress, 100, 3, "Setup did not finish");
            return 1;
        }
        finally
        {
            Log($"end mode={mode} at {stamp}");
        }
    }

    private static int ExecuteInstall(SetupMode mode, InstallOptions opts, IProgress<SetupProgress>? progress)
    {
        Report(progress, 0, 0, "Preparing…");
        if (!HasPayload())
        {
            Log("no payload embedded");
            return 1619;
        }
        try
        {
            ValidatePayload();
        }
        catch (Exception ex)
        {
            Log($"invalid payload: {ex.Message}");
            return 1619;
        }
        var dir = opts.EffectiveDir;
        if (opts.AllUsers && !IsElevated())
        {
            Log("all-users install needs elevation");
            return 740;
        }
        // Stop a running Opendive so its files can be replaced.
        StopRunningApp(dir);
        Report(progress, 2, 0, "Preparing staged payload…");
        var size = ReplacePayloadTransactionally(dir, progress);
        Report(progress, 90, 2, "Creating shortcuts…");
        CreateStartMenuShortcut(dir, opts.AllUsers);
        ApplyShellIntegration(opts);
        Report(progress, 96, 3, "Registering Opendive…");
        WriteUninstallEntry(opts, size);
        WriteOptions(opts);
        Report(progress, 100, 3, "Done");
        Log($"installed {Version} into {dir}");
        return 0;
    }

    private static int ExecuteUninstall(InstallOptions opts, IProgress<SetupProgress>? progress)
    {
        Report(progress, 0, 0, "Preparing uninstall…");
        var existing = DetectExisting();
        var targets = new List<(string Dir, bool AllUsers)>();
        if (opts.AllUsers) targets.Add((opts.EffectiveDir == "" ? InstallOptions.AllUsersDir : opts.EffectiveDir, true));
        foreach (var e in existing)
        {
            var d = string.IsNullOrWhiteSpace(e.InstallLocation) ? (e.AllUsers ? InstallOptions.AllUsersDir : InstallOptions.PerUserDir) : e.InstallLocation;
            if (!targets.Any(t => string.Equals(t.Dir, d, StringComparison.OrdinalIgnoreCase))) targets.Add((d, e.AllUsers));
        }
        if (targets.Count == 0 && Directory.Exists(InstallOptions.PerUserDir)) targets.Add((InstallOptions.PerUserDir, false));
        int i = 0;
        foreach (var (dir, allUsers) in targets)
        {
            if (allUsers && !IsElevated())
            {
                Log("all-users uninstall needs elevation");
                return 740;
            }
            Report(progress, 10 + i * 20, 1, $"Removing files in {dir}…");
            StopRunningApp(dir);
            RemoveShellIntegration(allUsers);
            RemoveUninstallEntry(allUsers);
            try
            {
                DeleteInstallDir(dir);
            }
            catch
            {
                return 1;
            }
            i++;
        }
        RemoveOptionsFile();
        Report(progress, 100, 3, "Done");
        Log("uninstalled; user data kept");
        return 0;
    }

    // --------------------------------------------------------------- silent CLI
    public static int RunSilent(string[] args)
    {
        try
        {
            var mode = SetupMode.Install;
            var opts = new InstallOptions();
            bool elevatedRun = false;
            var passthrough = new List<string>();
            for (int i = 0; i < args.Length; i++)
            {
                var arg = args[i].ToLowerInvariant();
                string? next = i + 1 < args.Length ? args[i + 1] : null;
                switch (arg)
                {
                    case "--mode":
                        if (next == null || !Enum.TryParse<SetupMode>(next, true, out mode)) return 2;
                        passthrough.Add("--mode"); passthrough.Add(next);
                        i++;
                        break;
                    case "--dir":
                        if (next == null) return 2;
                        opts.InstallDir = next;
                        passthrough.Add("--dir"); passthrough.Add(next);
                        i++;
                        break;
                    case "--all-users":
                        opts.AllUsers = true;
                        passthrough.Add("--all-users");
                        break;
                    case "--startup":
                        opts.StartWithWindows = next != "0";
                        passthrough.Add("--startup"); passthrough.Add(next ?? "1");
                        if (next != null) i++;
                        break;
                    case "--shortcut":
                        opts.DesktopShortcut = next != "0";
                        passthrough.Add("--shortcut"); passthrough.Add(next ?? "1");
                        if (next != null) i++;
                        break;
                    case "--run":
                        opts.RunAfterInstall = next != "0";
                        if (next != null) i++;
                        break;
                    case "--hotkey":
                        if (next == null) return 2;
                        var hotkey = SanitizeHotkey(next);
                        if (hotkey == null) return 2;
                        opts.VoiceHotkey = hotkey;
                        passthrough.Add("--hotkey"); passthrough.Add(hotkey);
                        i++;
                        break;
                    case "--elevated":
                        elevatedRun = true;
                        break;
                    case "--silent":
                    case "/s":
                    case "/silent":
                        break;
                    default:
                        return 2;
                }
            }
            if ((mode == SetupMode.Install || mode == SetupMode.Modify) &&
                !string.IsNullOrWhiteSpace(opts.InstallDir) && !Path.IsPathRooted(opts.InstallDir))
            {
                return 2;
            }
            if (opts.AllUsers && !elevatedRun && !IsElevated() && mode != SetupMode.Modify)
            {
                // Ask for administrator only when all-users was chosen.
                var exe = Environment.ProcessPath ?? throw new InvalidOperationException("no process path");
                passthrough.Add("--elevated");
                passthrough.Add("--silent");
                var psi = new ProcessStartInfo
                {
                    FileName = exe,
                    Arguments = string.Join(" ", passthrough.ConvertAll(Quote)),
                    UseShellExecute = true,
                    Verb = "runas",
                };
                try
                {
                    using var p = Process.Start(psi) ?? throw new InvalidOperationException("elevation failed");
                    p.WaitForExit();
                    return p.ExitCode;
                }
                catch (Exception ex)
                {
                    Log($"elevation declined: {ex.Message}");
                    return 1223;
                }
            }
            var rc = Execute(mode, opts);
            if (rc == 0 && opts.RunAfterInstall && opts.AllUsers && elevatedRun)
            {
                // The elevated helper must not start the app inside the admin context;
                // it is launched by the original, non-elevated process.
            }
            return rc;
        }
        catch (Exception ex)
        {
            Log($"silent error: {ex}");
            return 1;
        }
    }

    private static string Quote(string s)
    {
        if (s.Length == 0) return "\"\"";
        var sb = new StringBuilder();
        sb.Append('"');
        int backslashes = 0;
        foreach (char c in s)
        {
            if (c == '\\')
            {
                backslashes++;
                continue;
            }
            if (c == '"')
            {
                sb.Append('\u005c', backslashes * 2 + 1);
                sb.Append('"');
            }
            else
            {
                sb.Append('\u005c', backslashes);
                sb.Append(c);
            }
            backslashes = 0;
        }
        sb.Append('\u005c', backslashes * 2);
        sb.Append('"');
        return sb.ToString();
    }

    /// <summary>Launch Opendive after a successful install.</summary>
    public static void Launch(string installDir)
    {
        try
        {
            var exe = LauncherPath(installDir);
            if (File.Exists(exe))
            {
                Process.Start(new ProcessStartInfo { FileName = exe, UseShellExecute = true, WorkingDirectory = installDir });
            }
        }
        catch
        {
            // The user can still start Opendive from the Start menu.
        }
    }
}
