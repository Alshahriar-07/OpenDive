"""v2.5 installer wizard: seven pages (with Voice hotkey), policies, payload, options and build wiring."""

from __future__ import annotations

import json
import re
from pathlib import Path

from opendive.desktop import legal
from opendive.desktop.install_options import apply_once, consume, options_path, read_options
from opendive.desktop.settings import DEFAULTS, SettingsStore

ROOT = Path(__file__).resolve().parents[1]
WIZ = ROOT / "clients/windows/installer-wizard"
PKG = ROOT / "clients/windows/packaging"


def xaml() -> str:
    return (WIZ / "MainWindow.xaml").read_text(encoding="utf-8")


def core_cs() -> str:
    return (WIZ / "InstallerCore.cs").read_text(encoding="utf-8")


# ----------------------------------------------------------------- wizard

def test_wizard_project_is_self_contained_win_x64_wpf():
    csproj = (WIZ / "OpendiveInstaller.csproj").read_text(encoding="utf-8")
    assert "<TargetFramework>net8.0-windows</TargetFramework>" in csproj
    assert "<UseWPF>true</UseWPF>" in csproj
    assert "<RuntimeIdentifier>win-x64</RuntimeIdentifier>" in csproj
    assert "<SelfContained>true</SelfContained>" in csproj
    assert "<PublishSingleFile>true</PublishSingleFile>" in csproj
    assert '<EmbeddedResource Include="$(PayloadFile)" LogicalName="Opendive.zip"' in csproj
    assert "<Version>2.5.0</Version>" in csproj


def test_wizard_has_seven_pages_and_six_step_names():
    text = xaml()
    for page in ("PageWelcome", "PageAgreement", "PageLocation", "PageVoiceHotkey", "PageOptions", "PageInstall", "PageDone"):
        assert f'x:Name="{page}"' in text, page
    code = (WIZ / "MainWindow.xaml.cs").read_text(encoding="utf-8")
    for step in ('"Welcome"', '"Agreement"', '"Install location"', '"Voice hotkey"', '"Options"', '"Install"'):
        assert step in code, step


def test_voice_hotkey_page_defaults_to_double_tap_space():
    text = xaml()
    for name in ("HotkeyBox", "HotkeyResetButton"):
        assert f'x:Name="{name}"' in text, name
    assert "HotkeyBox_PreviewKeyDown" in text
    code = (WIZ / "MainWindow.xaml.cs").read_text(encoding="utf-8")
    assert '_voiceHotkey = "Space"' in code
    assert '"Double-tap "' in code
    # Chosen at install time and passed to the app through install_options.json.
    core = core_cs()
    assert 'public string VoiceHotkey { get; set; } = "Space";' in core
    assert "SanitizeHotkey" in core
    assert "voice_hotkey" in core
    assert "case \"--hotkey\":" in core
    assert "--hotkey" in code


def test_agreement_has_tabs_fixed_acceptance_row_and_checkbox():
    text = xaml()
    assert 'x:Name="TabTerms"' in text and 'x:Name="TabPrivacy"' in text
    assert 'x:Name="TermsText"' in text and 'x:Name="PrivacyText"' in text
    assert 'x:Name="AcceptRow"' in text
    assert 'x:Name="AcceptCheck"' in text
    assert 'AutomationProperties.AutomationId="AcceptCheck"' in text
    assert "I have read and accept the Terms and the Privacy Policy" in text
    code = (WIZ / "MainWindow.xaml.cs").read_text(encoding="utf-8")
    assert "AcceptCheck.IsChecked == true && !_busy" in code


def test_location_is_per_user_by_default_and_all_users_is_explicit():
    text = xaml()
    for name in ("DirBox", "BrowseButton", "AllUsersCheck", "LocationNote"):
        assert f'x:Name="{name}"' in text
    core = core_cs()
    assert "PerUserDir" in core and "AllUsersDir" in core
    assert "DefaultInstallDir => PerUserDir" in core
    assert "Environment.SpecialFolder.LocalApplicationData" in core
    assert "Environment.SpecialFolder.ProgramFiles" in core


def test_options_offer_opt_in_startup_shortcut_and_run_after_install():
    text = xaml()
    for name in ("ShortcutCheck", "RunCheck"):
        assert f'x:Name="{name}"' in text
        assert 'IsChecked="True"' in text[text.index(f'x:Name="{name}"'):text.index(f'x:Name="{name}"') + 260]
    # v2.5: autostart is opt-in only (unchecked by default in the wizard and the core).
    start = text.index('x:Name="StartCheck"')
    start_tag = text[start:text.index("/>", start)]
    assert 'IsChecked="True"' not in start_tag
    core = core_cs()
    assert "public bool StartWithWindows { get; set; }" in core
    assert "StartWithWindows { get; set; } = true" not in core


def test_install_page_has_real_progress_and_four_phases():
    text = xaml()
    for name in ("ProgressBar", "ProgressPercent", "ProgressHeadline", "PhaseList"):
        assert f'x:Name="{name}"' in text
    core = core_cs()
    for phase in ("Preparing", "Copying files", "Creating shortcuts", "Registering Opendive"):
        assert f'"{phase}"' in core or f'"{phase}…"' in core


def test_existing_install_offers_modify_repair_uninstall():
    text = xaml()
    for name in ("ExistingPanel", "ModeModify", "ModeRepair", "ModeUninstall"):
        assert f'x:Name="{name}"' in text
    code = (WIZ / "MainWindow.xaml.cs").read_text(encoding="utf-8")
    assert "DetectExisting" in code
    core = core_cs()
    for mode in ("SetupMode.Repair", "SetupMode.Uninstall", "SetupMode.Modify"):
        assert mode in core


def test_payload_embeds_zip_and_installer_never_calls_network():
    core = core_cs()
    assert 'PayloadResourceName = "Opendive.zip"' in core
    assert "ZipArchiveMode.Read" in core
    assert "GetManifestResourceStream(PayloadResourceName)" in core
    assert "HttpClient" not in core and "WebRequest" not in core and "Invoke-WebRequest" not in core


def test_silent_mode_and_local_log_are_supported():
    core = core_cs()
    assert 'case "--silent"' in core
    assert 'case "--mode"' in core
    assert "setup.log" in core
    assert 'SpecialFolder.LocalApplicationData' in core


def test_run_key_and_desktop_shortcut_are_supported():
    core = core_cs()
    assert r'Software\Microsoft\Windows\CurrentVersion\Run' in core
    assert 'RunValueName = "Opendive"' in core
    assert '"Opendive.lnk"' in core
    assert "RemoveShellIntegration(" in core
    # v2.5: no --background argument in the startup entry.
    assert "--background" not in core
    assert "StopRunningApp(" in core


def test_installer_writes_options_without_secrets():
    core = core_cs()
    assert 'OptionsFileName = "install_options.json"' in core
    for key in ("start_with_windows", "background", "wake_word", "voice_hotkey", "desktop_shortcut", "version"):
        assert f"\\\"{key}\\\"" in core, key


# ------------------------------------------------------------------- policies

def _cs_const(source: str, name: str) -> str:
    m = re.search(rf'public const string {name} = @"(.*?)";', source, re.S)
    assert m, name
    return m.group(1).replace('""', '"').strip()


def test_privacy_policy_and_terms_match_the_app_and_describe_real_behavior():
    privacy = _cs_const((WIZ / "PrivacyPolicy.cs").read_text(encoding="utf-8"), "Text")
    terms = _cs_const((WIZ / "TermsOfService.cs").read_text(encoding="utf-8"), "Text")
    assert privacy == legal.PRIVACY_POLICY.strip()
    assert terms == legal.TERMS_OF_SERVICE.strip()
    low = privacy.lower()
    for topic in ("microphone", "wake word", "offline", "google gemini", "dpapi", "uac",
                  "%appdata%\\opendive", "max", "esc twice", "inline",
                  "8 seconds", "high-risk", "action log"):
        assert topic in low, topic
    low_t = terms.lower()
    for topic in ("gpl-3.0", "api key", "google gemini", "warranty", "uac"):
        assert topic in low_t, topic


# ------------------------------------------------------------- build wiring

def test_build_wires_payload_wizard_and_version_2_5():
    script = (PKG / "build-msi.ps1").read_text(encoding="utf-8")
    assert '[string] $Version = "2.5.0"' in script
    assert 'assets\\opendive-cursor.cur' in script
    assert "assets-logo" not in script
    assert 'Opendive-payload.zip' in script
    assert 'installer-wizard\\OpendiveInstaller.csproj' in script
    assert "dotnet publish $WizardProj" in script
    assert "-p:PayloadFile=$Payload" in script
    assert 'release\\v$ShortVersion' in script
    assert "import vosk, sounddevice" in script


def test_no_secrets_in_installer_sources():
    secret_patterns = [
        r"AIza[0-9A-Za-z_\-]{30,}",
        r"sk-[A-Za-z0-9]{20,}",
        r"-----BEGIN [A-Z ]*PRIVATE KEY-----",
        r"(?i)(api[_-]?key|secret|password)\s*[:=]\s*[\"'][A-Za-z0-9_\-]{16,}",
    ]
    files = list(WIZ.glob("*")) + [PKG / "OpenDive.wxs", PKG / "build-msi.ps1", PKG / "check-msi.ps1"]
    for f in files:
        if not f.is_file() or f.suffix not in (".cs", ".xaml", ".csproj", ".ps1", ".wxs", ".manifest"):
            continue
        text = f.read_text(encoding="utf-8", errors="ignore")
        for pat in secret_patterns:
            assert not re.search(pat, text), (f.name, pat)


# ------------------------------------------------------ install_options one-shot

def test_installer_options_apply_once_and_are_consumed(tmp_path):
    base = tmp_path / "appdata"
    base.mkdir()
    path = options_path(base)
    path.write_text(json.dumps({
        "version": "2.5.0",
        "start_with_windows": False,
        "background": False,
        "wake_word": False,
        "voice_hotkey": "Ctrl+Shift+Space",
        "desktop_shortcut": True,
    }), encoding="utf-8")
    store = SettingsStore(tmp_path / "settings.json")
    assert store.load()["wake_word"] is True

    opts = apply_once(store, base)
    assert opts is not None
    assert opts["wake_word"] is False and opts["background"] is False
    assert opts["voice_hotkey"] == "Ctrl+Shift+Space"
    assert store.load()["wake_word"] is False
    assert store.load()["voice_hotkey"] == "Ctrl+Shift+Space"
    assert read_options(base) is None
    assert apply_once(store, base) is None
    store.save({"wake_word": True})
    assert apply_once(store, base) is None
    assert store.load()["wake_word"] is True


def test_installer_options_tolerate_missing_or_corrupt_files(tmp_path):
    base = tmp_path / "appdata"
    base.mkdir()
    assert read_options(base) is None
    (base / "install_options.json").write_text("{not json", encoding="utf-8")
    assert read_options(base) is None
    store = SettingsStore(tmp_path / "settings.json")
    assert apply_once(store, base) is None
    consume(base)


def test_settings_defaults_include_wake_word():
    assert DEFAULTS["wake_word"] is True
    assert 0.05 <= DEFAULTS["wake_threshold"] <= 0.99


def test_installer_validates_payload_and_uses_transactional_replacement():
    core = core_cs()
    for token in ("ValidatePayload()", "ReplacePayloadTransactionally", "ValidateExtractedPayload", "Directory.Move(backupDir, targetFull)"):
        assert token in core, token


def test_build_wires_release_layout_and_payload_validation():
    script = (PKG / "build-msi.ps1").read_text(encoding="utf-8")
    assert "Opendive-payload.zip" in script
    assert "staged payload is missing" in script
    assert '"Installer"' in script or "InstallerDir" in script
    assert '"x64"' in script or "PortableDir" in script


def test_app_has_no_background_start_in_v25():
    app = (ROOT / "src/opendive/desktop/app.py").read_text(encoding="utf-8")
    assert "apply_once(self.settings_store)" in app
    assert "_start_hidden" not in app
    assert "pystray" not in app and "import tray" not in app
    assert "def on_closing() -> bool:" in app
    # --background is accepted for old shortcuts but ignored: launch shows the Island only.
    assert "--background is accepted for old shortcuts but ignored" in app
    cli = (ROOT / "src/opendive/cli.py").read_text(encoding="utf-8")
    assert "deprecated and ignored" in cli
    rs = (ROOT / "clients/windows/src/desktop.rs").read_text(encoding="utf-8")
    assert 'a == "--background"' in rs
    assert "accepted and ignored" in rs
