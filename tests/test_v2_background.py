"""v2.5: no tray and no hidden background residency; exit stops the wake service."""

from __future__ import annotations

from pathlib import Path

from opendive.desktop.background import BackgroundAssistant

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "opendive"


class FakeWake:
    def __init__(self):
        self.paused = False
        self.stopped = False
        self.started = False

    def pause(self):
        self.paused = True

    def resume(self):
        self.paused = False

    def stop(self):
        self.stopped = True

    def start(self):
        self.started = True


def make(**kw):
    log = []
    bg = BackgroundAssistant(
        on_show=lambda: log.append("show"),
        on_hide=lambda: log.append("hide"),
        on_live=lambda on: log.append(("live", on)),
        on_stop=lambda: log.append("stop"),
        on_exit=lambda: log.append("exit"),
        on_state=lambda s: log.append(("state", s)),
        on_wake=lambda t, c: log.append(("wake", t, c)),
    )
    wake = FakeWake()
    bg.attach_wake(wake, enabled=True)
    return bg, wake, log


def test_app_has_no_tray_and_no_hidden_start():
    app = (SRC / "desktop" / "app.py").read_text(encoding="utf-8")
    assert "pystray" not in app
    assert "from .tray" not in app and "import tray" not in app
    assert "_start_hidden" not in app
    assert "hidden=not self._show_main_on_start" in app
    # Tray menu actions from v2.0 are no longer part of the UI.
    for name in ("index.html", "app.js", "style.css"):
        text = (SRC / "desktop" / "web" / name).read_text(encoding="utf-8")
        assert "Hide Window" not in text and "Pause Assistant" not in text
    # Only the background.py / tray.py modules themselves remain for compatibility.
    for path in (SRC / "desktop").glob("*.py"):
        if path.name in ("background.py", "tray.py"):
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        assert "pystray" not in text, path.name
        assert "from .tray" not in text and "import tray" not in text, path.name


def test_explicit_exit_stops_wake_word_and_service():
    bg, wake, log = make()
    assert bg.handle_tray("exit") == "exited"
    assert wake.stopped is True
    assert "exit" in log


def test_live_takes_mic_and_releases_it_when_it_ends():
    bg, wake, log = make()
    bg.on_live_state(True)
    assert wake.paused is True
    bg.on_live_state(False)
    assert wake.paused is False


def test_wake_word_stays_paused_when_disabled():
    bg, wake, log = make()
    bg.set_wake_enabled(False)
    assert wake.stopped is True
    bg.on_live_state(True)
    bg.on_live_state(False)
    assert wake.paused is True  # never resumed while disabled
