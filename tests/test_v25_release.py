"""v2.5 behavior: quit stops everything, launch flow, design tokens, assets, cursor bar."""

from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

from PIL import Image

from opendive.desktop import gateway as gw
from opendive.desktop import overlay as ov
from opendive.desktop.design_tokens import (
    CURSOR_BAR_FONT,
    CURSOR_BAR_LAG_MS,
    CURSOR_BAR_MAX_LINES,
    CURSOR_BAR_MAX_W,
    CURSOR_BAR_OFFSET,
)
from opendive.desktop.engine import Engine
from opendive.desktop.jobobject import JobObject
from opendive.desktop.settings import DEFAULTS

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "opendive"
WEB = SRC / "desktop" / "web"
FAKE_KEY = "AIza" + "FakeKeyValue" * 3 + "0123456789"


class FakeSecrets:
    def __init__(self, data: dict[str, str] | None = None):
        self.data = dict(data or {})

    def has(self, name: str) -> bool:
        return bool(self.data.get(name))

    def get(self, name: str) -> str | None:
        return self.data.get(name)

    def keys(self) -> dict[str, str]:
        return dict(self.data)


# ---------------------------------------------------------------- job object / quit
def test_job_object_kills_child_on_close():
    job = JobObject()
    if sys.platform != "win32":
        assert not job.active
        return
    assert job.active
    proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"],
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    try:
        assert job.assign(proc) is True
        assert proc.poll() is None
        job.close()
        deadline = time.monotonic() + 5.0
        while proc.poll() is None and time.monotonic() < deadline:
            time.sleep(0.05)
        assert proc.poll() is not None, "child survived job close"
    finally:
        if proc.poll() is None:
            proc.kill()
        job.close()


def test_quit_stops_everything_in_app_source():
    app = (SRC / "desktop" / "app.py").read_text(encoding="utf-8")
    # Quit paths: Island on_quit, window closing and menu all reach exit_app.
    assert "on_quit=self.exit_app" in app
    assert "def exit_app(self) -> None:" in app
    assert "def _shutdown_and_exit(self) -> None:" in app
    assert "self.stop_backend()" in app
    assert "os._exit(0)" in app
    # stop_backend stops hotkey hooks, wake word, island, overlay, backend server and audio.
    start = app.index("def stop_backend(self) -> None:")
    body = app[start:app.index("def _stop_focus_watcher", start) if "def _stop_focus_watcher" in app[start:] else start + 6000]
    for needle in ("self.voice_hotkey.stop()", "self.wake.stop()", "self.island.stop()", "self.overlay.stop()", "self.engine.stop()"):
        assert needle in body, needle
    # Window close quits the app through the same shutdown path.
    assert "def on_closing() -> bool:" in app
    assert "self._shutdown_and_exit" in app[app.index("def on_closing() -> bool:"):app.index("def on_closing() -> bool:") + 600]
    # No tray, no hidden background start.
    assert "pystray" not in app and "_start_hidden" not in app
    # Launch shows only the Island: the main window is created hidden unless setup is needed.
    assert "hidden=not self._show_main_on_start" in app
    # No top-level tray usage anywhere in the desktop package.
    for path in (SRC / "desktop").glob("*.py"):
        text = path.read_text(encoding="utf-8", errors="ignore")
        if path.name in ("tray.py", "background.py"):
            continue
        assert "import tray" not in text and "from .tray" not in text, path.name


def test_launch_flow_shows_island_first_and_setup_when_no_api():
    app = (SRC / "desktop" / "app.py").read_text(encoding="utf-8")
    # Single instance: a second launch wakes the existing Island / window.
    assert "def _acquire_single_instance() -> bool:" in app
    assert "WM_APP_SHOW_MAIN" in app
    assert "ISLAND_WINDOW_TITLE" in app
    # Main window hidden on launch; no API connection opens AI Providers setup visibly.
    assert "hidden=not self._show_main_on_start" in app
    assert "needs_setup = not self.engine.gateway.has_connection" in app
    assert '"&view=settings&tab=providers"' in app
    setup = app[app.index("if needs_setup:"):app.index("if needs_setup:") + 400]
    assert "self._show_main_on_start = True" in setup
    assert "if self._show_main_on_start:" in app[app.index("def on_loaded()"):app.index("def on_loaded()") + 500]
    # Launch only shows the Island: the island starts visible, the window stays hidden until opened.
    assert "self.island = Island(" in app
    assert "on_open=self.show_window" in app or "on_open" in app
    # Old voice chip and old workflow wording are gone.
    assert "Voice input on" not in (WEB / "index.html").read_text(encoding="utf-8")
    assert "Voice input on" not in (WEB / "app.js").read_text(encoding="utf-8").replace(
        '// v2.5: the old "Voice input on" chip is replaced by a hint for the voice hotkey.', "")


def test_uninstall_stops_the_running_app():
    core = (ROOT / "clients/windows/installer-wizard/InstallerCore.cs").read_text(encoding="utf-8")
    assert "public static void StopRunningApp(string? dir = null)" in core
    uninstall = core[core.index("private static int ExecuteUninstall"):]
    assert "StopRunningApp(dir);" in uninstall
    assert "RemoveShellIntegration(allUsers);" in uninstall


def test_engine_brain_env_uses_default_key_only_without_user_key(tmp_path, monkeypatch):
    monkeypatch.delenv("DEFAULT_APP_API_KEY", raising=False)
    monkeypatch.delenv("DEFAULT_APP_MODEL", raising=False)
    env = tmp_path / ".env"
    env.write_text(f"DEFAULT_APP_API_KEY={FAKE_KEY}\n", encoding="utf-8")
    monkeypatch.setattr(gw, "env_candidates", lambda env_file=None: [Path(env_file)] if env_file else [])

    def make(secrets: FakeSecrets, provider: str = "gemini") -> Engine:
        e = Engine.__new__(Engine)
        e.settings = {**DEFAULTS, "provider": provider, "model": "gemini-2.5-flash"}
        e.secrets = secrets
        e.gateway = gw.Gateway(secrets, env)
        e.active_provider = None
        e._token = "owner-token"
        return e

    monkeypatch.setenv("INHERITED_API_KEY", "inherited")
    monkeypatch.setenv("GEMINI_API_KEY", "inherited-gemini")
    default_env = make(FakeSecrets())._brain_env()
    assert default_env["GEMINI_API_KEY"] == FAKE_KEY
    assert default_env["OPENDIVE_PROVIDER"].startswith("gemini:")
    assert "INHERITED_API_KEY" not in default_env

    user_env = make(FakeSecrets({"GEMINI_API_KEY": "user-key"}))._brain_env()
    assert user_env["GEMINI_API_KEY"] == "user-key"
    assert FAKE_KEY not in user_env.values()

    # With another provider and no user key, no default key is injected.
    other = make(FakeSecrets(), provider="openai")._brain_env()
    assert FAKE_KEY not in other.values()


def test_engine_logs_and_errors_redact_the_default_key(tmp_path, monkeypatch):
    monkeypatch.delenv("DEFAULT_APP_API_KEY", raising=False)
    env = tmp_path / ".env"
    env.write_text(f"DEFAULT_APP_API_KEY={FAKE_KEY}\n", encoding="utf-8")
    monkeypatch.setattr(gw, "env_candidates", lambda env_file=None: [Path(env_file)] if env_file else [])
    events: list[dict] = []
    e = Engine.__new__(Engine)
    e.settings = dict(DEFAULTS)
    e.secrets = FakeSecrets()
    e.gateway = gw.Gateway(e.secrets, env)
    e.active_provider = None
    e.publish = events.append
    e._listeners = []
    e._last_error = None
    e._brain_log = []
    e._brain_log_lock = __import__("threading").Lock()
    e._log(f"brain says key={FAKE_KEY}")
    e._emit_error(f"Lost connection with {FAKE_KEY}", code="connection")
    blob = json.dumps(events)
    assert FAKE_KEY not in blob
    assert FAKE_KEY not in "".join(e._brain_log)
    # The error offers the setup path for the default connection.
    err = [ev for ev in events if ev["type"] == "error"][0]["data"]
    assert err["default_connection"]["setup"] == "providers"


# ---------------------------------------------------------------- cursor bar / overlay
def _cap(state: str, text: str, age: float = 0.0) -> ov._Caption:
    return ov._Caption("Opendive", text, ov.ACCENT, 100.0, 20.0, kind="status", state=state)


def test_cursor_bar_tokens():
    assert CURSOR_BAR_FONT == 13
    assert CURSOR_BAR_MAX_LINES == 3
    assert CURSOR_BAR_OFFSET == 18
    assert CURSOR_BAR_LAG_MS == 120
    assert CURSOR_BAR_MAX_W == 360
    assert ov.CAPTION_OFFSET_Y == 18


def test_cursor_bar_renders_each_state_as_black_capsule():
    overlay = ov.Overlay()
    for state in ("listening", "transcribing", "thinking", "acting"):
        img, _ox, _oy = overlay._caption_image([_cap(state, "Checking the screen now")], now=100.2)
        assert isinstance(img, Image.Image) and img.mode == "RGBA"
        assert img.width <= CURSOR_BAR_MAX_W * 2
        alpha = img.getchannel("A")
        assert alpha.getpixel((0, 0)) == 0
        # Interior is the flat Black token.
        assert alpha.getpixel((img.width // 2, 6)) == 255
        assert img.getpixel((img.width // 2, 6))[:3] == (6, 8, 12)


def test_cursor_bar_wraps_to_three_lines_then_scrolls():
    overlay = ov.Overlay()
    short, _, _ = overlay._caption_image([_cap("transcribing", "One line")], now=100.0)
    long_text = " ".join(f"word{i}" for i in range(60))
    three_lines = " ".join(f"cell{i}" for i in range(24))
    three, _, _ = overlay._caption_image([_cap("transcribing", three_lines)], now=100.0)
    assert three.height > short.height
    a, _, _ = overlay._caption_image([_cap("transcribing", long_text)], now=100.0)
    b, _, _ = overlay._caption_image([_cap("transcribing", long_text)], now=101.6)
    # Capped at three lines and scrolls instead of growing.
    assert a.height == three.height
    assert a.tobytes() != b.tobytes()


def test_cursor_bar_flip_and_follow_are_in_overlay_source():
    src = (SRC / "desktop" / "overlay.py").read_text(encoding="utf-8")
    assert "y = int(round(by - img.height - CAPTION_OFFSET_Y))" in src
    assert "CURSOR_BAR_LAG_MS" in src
    # Never steals focus: caption windows are click-through layered windows.
    assert "WS_EX_NOACTIVATE" in src or "WS_EX_TRANSPARENT" in src


# ---------------------------------------------------------------- tokens / assets / UI
def test_design_tokens_are_single_source():
    tokens = json.loads((ROOT / "design" / "tokens.json").read_text(encoding="utf-8"))
    flat = json.dumps(tokens).lower().replace(" ", "")
    for colour in ("#06080c", "#12161d", "#f4f7fb", "#2563eb"):
        assert colour in flat, colour
    for easing in ("cubic-bezier(0.2,0.9,0.3,1.15)", "cubic-bezier(0.16,1,0.3,1)"):
        assert easing in flat, easing
    for duration in (120, 220, 360, 560):
        assert str(duration) in flat
    css = (WEB / "tokens.css").read_text(encoding="utf-8")
    for colour in ("#06080C", "#12161D", "#F4F7FB", "#2563EB"):
        assert colour in css, colour
    style = (WEB / "style.css").read_text(encoding="utf-8")
    for colour in ("#06080C", "#12161D", "#F4F7FB", "#2563EB", "#06080c", "#12161d", "#f4f7fb", "#2563eb"):
        assert colour not in style, colour
    assert "var(--black)" in style and "var(--blue)" in style
    # The generated desktop tokens carry the same palette.
    desktop = (SRC / "desktop" / "design_tokens.py").read_text(encoding="utf-8")
    assert "BLACK" in desktop and "BLUE" in desktop
    assert "HOTKEY_DOUBLE_TAP_MS" in desktop and "CURSOR_BAR_LAG_MS" in desktop


def test_icons_all_come_from_assets_and_use_current_color():
    icons = sorted((ROOT / "assets" / "icons").glob("*.svg"))
    assert len(icons) >= 40
    names = set()
    for path in icons:
        text = path.read_text(encoding="utf-8")
        assert 'id="icon"' in text, path.name
        assert "currentColor" in text, path.name
        assert "<script" not in text.lower(), path.name
        names.add(path.stem)
    js = (WEB / "app.js").read_text(encoding="utf-8")
    assert "/assets/icons/" in js
    import re
    used_in_js = set(re.findall(r"icon\('([a-z0-9-]+)'", js)) | set(re.findall(r"icon: '([a-z0-9-]+)'", js))
    html = (WEB / "index.html").read_text(encoding="utf-8")
    used_in_html = set(re.findall(r"/assets/icons/([a-z0-9-]+)\.svg", html))
    missing = (used_in_js | used_in_html) - names
    assert not missing, sorted(missing)
    # Icons list in app.js matches the files.
    m = re.search(r"const ICONS = new Set\(\[(.*?)\]\);", js, re.S)
    assert m
    listed = set(re.findall(r"'([a-z0-9-]+)'", m.group(1)))
    assert listed <= names, sorted(listed - names)


def test_logo_assets_used_by_ui_exist_and_assets_only():
    for name in ("opendive-mark-cloud.png", "opendive-logo-cloud.png", "opendive.ico", "opendive-cursor.cur", "opendive-icon.png"):
        assert (ROOT / "assets" / name).is_file(), name
    html = (WEB / "index.html").read_text(encoding="utf-8")
    assert "/assets/opendive-mark-cloud.png" in html
    assert "http://" not in html and "https://" not in html
    # No source file points at assets-logo any more.
    for path in list(SRC.rglob("*.py")) + list(SRC.rglob("*.js")) + list(SRC.rglob("*.html")) + list(SRC.rglob("*.css")):
        text = path.read_text(encoding="utf-8", errors="ignore")
        assert "assets-logo" not in text, path.name
    build = (ROOT / "clients/windows/packaging/build-msi.ps1").read_text(encoding="utf-8")
    assert "assets-logo" not in build


def test_web_ui_uses_v25_palette_flat_surfaces_and_copy():
    html = (WEB / "index.html").read_text(encoding="utf-8")
    js = (WEB / "app.js").read_text(encoding="utf-8")
    css = (WEB / "style.css").read_text(encoding="utf-8")
    all_web = html + js + css
    assert "OpenDive" not in all_web
    assert "Freefall" not in all_web
    assert "2.5.0" in js
    assert "2.2.0" not in all_web
    # Flat system: no glass blur or gradients or glow in UI CSS.
    low = css.lower()
    for banned in ("backdrop-filter", "linear-gradient", "radial-gradient", "box-shadow: 0 0 20px"):
        assert banned not in low, banned
    # Motion tokens and reduced-motion support.
    assert "prefers-reduced-motion" in css
    assert "var(--ease-spring" in css or "var(--spring" in css or "cubic-bezier" in css
    # Old six-state glass island copy is gone.
    assert "Liquid Glass" not in js and "Liquid Glass" not in css
    # Legacy voice toggle chip is removed (comment only).
    assert 'id="voiceToggle"' not in html


def test_settings_pages_and_voice_hotkey_ui_present():
    js = (WEB / "app.js").read_text(encoding="utf-8")
    for label in ("General", "AI Providers", "Models", "Voice & Speech", "Computer Control",
                  "Screen Capture", "Safety & Permissions", "Keyboard Shortcuts"):
        assert label in js, label
    assert "voice_hotkey" in js
    assert "voice_hotkey_ignore_text_fields" in js
    assert "Ignore in text fields" in js
    assert "Double-tap " in js
    html = (WEB / "index.html").read_text(encoding="utf-8")
    assert 'id="view-assistant"' in html and 'id="view-workflows"' in html and 'id="view-settings"' in html
    assert "settings-nav" in html
    # Cursor bar / island pages are reachable from the sidebar.
    assert 'data-view="assistant"' in html and 'data-view="workflows"' in html and 'data-view="settings"' in html
