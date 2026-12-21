"""v2.5 voice hotkey: double-tap Space by default, combos, text-field guard."""

from __future__ import annotations

from opendive.desktop import hotkey as hk
from opendive.desktop.settings import DEFAULTS, SettingsStore
from opendive.desktop.shortcuts import (
    MOD_ALT,
    MOD_CONTROL,
    MOD_SHIFT,
    MOD_WIN,
    display_hotkey,
    format_shortcut,
    hotkey_from_key_event,
    normalize_hotkey,
    parse_hotkey,
)

SPACE = 0x20
Q = 0x51


def test_double_tap_space_fires_within_280_ms():
    m = hk.HotkeyMatcher(SPACE, 0, window_ms=280)
    assert m.feed("down", SPACE, 0, False, 1000) is False
    assert m.feed("up", SPACE, 0, False, 1040) is False
    assert m.feed("down", SPACE, 0, False, 1045) is True
    assert m.feed("up", SPACE, 0, False, 1060) is False
    # After firing, the next tap starts a new pair.
    assert m.feed("down", SPACE, 0, False, 2000) is False
    assert m.feed("up", SPACE, 0, False, 2010) is False
    assert m.feed("down", SPACE, 0, False, 2020) is True


def test_double_tap_window_is_280_ms():
    assert hk.HOTKEY_DOUBLE_TAP_MS == 280
    m = hk.HotkeyMatcher(SPACE, 0)
    assert m.feed("down", SPACE, 0, False, 1000) is False
    assert m.feed("up", SPACE, 0, False, 1010) is False
    assert m.feed("down", SPACE, 0, False, 1280) is True
    m2 = hk.HotkeyMatcher(SPACE, 0)
    assert m2.feed("down", SPACE, 0, False, 1000) is False
    assert m2.feed("up", SPACE, 0, False, 1010) is False
    assert m2.feed("down", SPACE, 0, False, 1300) is False


def test_other_key_or_modifier_between_taps_breaks_the_pair():
    m = hk.HotkeyMatcher(SPACE, 0)
    assert m.feed("down", SPACE, 0, False, 1000) is False
    assert m.feed("up", SPACE, 0, False, 1010) is False
    assert m.feed("down", Q, 0, False, 1020) is False
    assert m.feed("up", Q, 0, False, 1030) is False
    assert m.feed("down", SPACE, 0, False, 1040) is False  # new first tap
    assert m.feed("up", SPACE, 0, False, 1050) is False

    m = hk.HotkeyMatcher(SPACE, 0)
    assert m.feed("down", SPACE, 0, False, 1000) is False
    assert m.feed("up", SPACE, 0, False, 1005) is False
    assert m.feed("down", 0xA2, MOD_CONTROL, False, 1010) is False  # Ctrl down
    assert m.feed("up", 0xA2, MOD_CONTROL, False, 1015) is False
    assert m.feed("down", SPACE, 0, False, 1030) is False  # late Space after modifier: fresh start
    assert m.feed("up", SPACE, 0, False, 1035) is False
    assert m.feed("down", SPACE, 0, False, 1040) is True


def test_shift_space_does_not_count_as_double_tap_space():
    m = hk.HotkeyMatcher(SPACE, 0)
    assert m.feed("down", SPACE, MOD_SHIFT, False, 1000) is False
    assert m.feed("up", SPACE, MOD_SHIFT, False, 1010) is False
    assert m.feed("down", SPACE, MOD_SHIFT, False, 1020) is False
    assert m.feed("up", SPACE, MOD_SHIFT, False, 1030) is False


def test_key_repeat_never_fires_or_breaks_a_pending_tap():
    m = hk.HotkeyMatcher(SPACE, 0)
    # Held key: down + repeats must not fire.
    assert m.feed("down", SPACE, 0, False, 1000) is False
    for t in (1030, 1060, 1090, 1120):
        assert m.feed("down", SPACE, 0, True, t) is False
    assert m.feed("up", SPACE, 0, False, 1150) is False
    # Duplicate down without repeat flag (OS missed key-up) is still a repeat.
    assert m.feed("down", SPACE, 0, False, 1500) is False
    assert m.feed("down", SPACE, 0, False, 1510) is False
    assert m.feed("up", SPACE, 0, False, 1520) is False
    assert m.feed("down", SPACE, 0, False, 1600) is True
    assert m.feed("up", SPACE, 0, False, 1610) is False
    # First tap, then a repeat of the same hold must not consume the pending tap.
    assert m.feed("down", SPACE, 0, False, 1300) is False
    assert m.feed("down", SPACE, 0, True, 1320) is False
    assert m.feed("up", SPACE, 0, False, 1330) is False
    assert m.feed("down", SPACE, 0, False, 1340) is True


def test_normal_typing_does_not_trigger_double_tap_space_by_accident():
    # Two spaces typed far apart in normal text are not a hotkey.
    m = hk.HotkeyMatcher(SPACE, 0)
    assert m.feed("down", SPACE, 0, False, 1000) is False
    assert m.feed("up", SPACE, 0, False, 1050) is False
    assert m.feed("down", SPACE, 0, False, 1600) is False
    assert m.feed("up", SPACE, 0, False, 1650) is False


def test_combo_fires_once_on_keydown_with_exact_modifiers():
    m = hk.HotkeyMatcher(Q, MOD_CONTROL | MOD_ALT)
    assert m.feed("down", Q, MOD_CONTROL | MOD_ALT, False, 1000) is True
    assert m.feed("down", Q, MOD_CONTROL, False, 1010) is False
    assert m.feed("down", Q, MOD_CONTROL | MOD_ALT | MOD_SHIFT, False, 1020) is False


def test_shortcut_parsing_helpers():
    assert parse_hotkey("Space") == (0, SPACE)
    assert parse_hotkey("ctrl+shift+space") == (MOD_CONTROL | MOD_SHIFT, SPACE)
    assert parse_hotkey("Ctrl+Alt+Q") == (MOD_CONTROL | MOD_ALT, Q)
    assert normalize_hotkey("  ctrl + alt + q ") == "Ctrl+Alt+Q"
    assert normalize_hotkey("space") == "Space"
    assert normalize_hotkey("F8") == "F8"
    assert display_hotkey("Space") == "Double-tap Space"
    assert display_hotkey("ctrl+alt+q") == "Ctrl+Alt+Q"
    assert format_shortcut(MOD_WIN | MOD_ALT, Q) == "Alt+Win+Q"
    assert hotkey_from_key_event(" ", ctrl=True, shift=True) == "Ctrl+Shift+Space"
    assert hotkey_from_key_event("q", alt=True) == "Alt+Q"
    assert hotkey_from_key_event("Control") is None
    assert hotkey_from_key_event("F8") == "F8"


def test_settings_default_voice_hotkey_and_text_field_guard(tmp_path):
    assert DEFAULTS["voice_hotkey"] == "Space"
    assert DEFAULTS["voice_hotkey_ignore_text_fields"] is True
    store = SettingsStore(tmp_path / "settings.json")
    s = store.load()
    assert s["voice_hotkey"] == "Space"
    assert s["voice_hotkey_ignore_text_fields"] is True
    saved = store.save({"voice_hotkey": "ctrl+shift+space", "voice_hotkey_ignore_text_fields": False})
    assert saved["voice_hotkey"] == "Ctrl+Shift+Space"
    assert saved["voice_hotkey_ignore_text_fields"] is False


def test_voice_hotkey_configure_and_text_field_guard(monkeypatch):
    fired: list[int] = []
    vh = hk.VoiceHotkey(lambda: fired.append(1), hotkey="Space")
    assert vh.ignore_text_fields is True
    assert vh.hotkey == "Space"
    assert vh.display == "Double-tap Space"
    # Reconfiguring with the display form is avoided: the stored value stays canonical.
    vh.configure("Ctrl+Alt+Q", ignore_text_fields=False)
    assert vh.hotkey == "Ctrl+Alt+Q"
    assert vh.ignore_text_fields is False
    vh.configure("", None)
    assert vh.hotkey == ""
    vh.configure("Space", ignore_text_fields=True)

    monkeypatch.setattr(hk, "is_focused_text_field", lambda: True)
    vh._fire()
    assert fired == []
    monkeypatch.setattr(hk, "is_focused_text_field", lambda: False)
    vh._fire()
    for _ in range(50):
        if fired:
            break
        __import__("time").sleep(0.01)
    assert fired == [1]


def test_hotkey_thread_starts_and_stops_cleanly():
    vh = hk.VoiceHotkey(lambda: None, hotkey="Space")
    if __import__("sys").platform != "win32":
        vh.start()
        assert not vh.active
        return
    vh.start()
    assert vh.active
    vh.stop()
    assert not vh.active
