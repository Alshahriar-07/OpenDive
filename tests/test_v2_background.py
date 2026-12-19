"""v2.0 background assistant: hide, pause, disable AI, exit and wake-word handoff."""

from __future__ import annotations

from opendive.desktop.background import BackgroundAssistant
from opendive.desktop.tray import Tray, action_for_id, menu_items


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


def test_hide_window_keeps_background_running():
    bg, wake, log = make()
    assert bg.handle_tray("hide") == "hidden"
    assert log == ["hide"]
    assert not wake.stopped


def test_pause_stops_task_ends_live_but_keeps_wake_word():
    bg, wake, log = make()
    bg.handle_tray("pause")
    assert bg.paused is True
    assert "stop" in log and ("live", False) in log
    assert not wake.stopped and wake.paused is False


def test_disable_ai_ends_live_and_keeps_wake_word():
    bg, wake, log = make()
    bg.handle_tray("disable_ai")
    assert bg.ai_enabled is False
    assert ("live", False) in log
    assert not wake.stopped


def test_wake_word_works_when_window_hidden_paused_or_ai_disabled():
    for setup in ("hide", "pause", "disable_ai"):
        bg, wake, log = make()
        bg.handle_tray(setup)
        log.clear()
        bg.wake_detected("open dive", 1.0)
        assert "show" in log, setup
        assert ("wake", "open dive", 1.0) in log, setup
        assert bg.paused is False and bg.ai_enabled is True, setup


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


def test_explicit_exit_stops_wake_word_and_service():
    bg, wake, log = make()
    assert bg.handle_tray("exit") == "exited"
    assert wake.stopped is True
    assert "exit" in log


def test_tray_menu_has_distinct_actions():
    actions = [a for a, _ in menu_items()]
    for needed in ("show", "hide", "pause", "disable_ai", "exit"):
        assert needed in actions
    labels = dict(menu_items())
    assert labels["hide"] == "Hide Window"
    assert labels["pause"] == "Pause Assistant"
    assert labels["disable_ai"] == "Disable AI Session"
    assert labels["exit"] == "Exit Opendive"


def test_tray_dispatch_routes_and_rejects_unknown():
    got = []
    tray = Tray(got.append)
    from opendive.desktop.tray import _ID_ACTIONS

    assert action_for_id(_ID_ACTIONS["exit"]) == "exit"
    assert tray.dispatch("exit") is True
    assert tray.dispatch("nonsense") is False
    assert got == ["exit"]
