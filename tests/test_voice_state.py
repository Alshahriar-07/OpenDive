"""Always-on Live Voice Mode state machine: one command never turns the mic off."""

from __future__ import annotations

from opendive.desktop.voice_state import (
    CONNECTING, ERROR, EXECUTING, INTERRUPTED, LISTENING, OFF, RECONNECTING,
    SPEAKING, SPEECH_DETECTED, THINKING, TRANSCRIBING, MicTracker,
)


class Clock:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t

    def advance(self, s):
        self.t += s


def live_on(clock=None):
    clock = clock or Clock()
    m = MicTracker(clock)
    m.live_requested(True)
    assert m.state == CONNECTING and m.mic_open()
    m.on_live(True)
    assert m.state == LISTENING and m.mic_open()
    return m, clock


def test_off_by_default_and_mic_closed():
    m = MicTracker()
    assert m.state == OFF and not m.mic_open()
    assert m.snapshot() == {"state": OFF, "live": False, "wanted": False, "error": None, "detail": ""}


def test_one_command_returns_to_listening_and_keeps_the_mic_open():
    m, clock = live_on()
    # user speaks
    m.on_activity("user", True)
    assert m.state == SPEECH_DETECTED and m.mic_open()
    m.on_activity("user", False)
    assert m.state == TRANSCRIBING and m.mic_open()
    m.on_transcript("user", True)
    assert m.state == THINKING and m.mic_open()
    # agent answers
    m.on_activity("agent", True)
    assert m.state == SPEAKING and m.mic_open()
    m.on_transcript("agent", True)
    # turn complete: the agent's reply ended, the mic listens again
    assert m.state == LISTENING and m.mic_open()
    # silence does not end Live
    clock.advance(120)
    assert m.tick() is False
    assert m.state == LISTENING and m.mic_open() and m.wanted and m.live_on


def test_ten_commands_in_a_row_never_close_the_mic():
    m, clock = live_on()
    for _ in range(10):
        m.on_activity("user", True)
        m.on_activity("user", False)
        m.on_transcript("user", True)
        m.on_activity("agent", True)
        m.on_transcript("agent", True)
        assert m.state == LISTENING and m.mic_open()
        clock.advance(5)
        assert m.tick() is False
    assert m.wanted and m.live_on and m.state == LISTENING


def test_transient_state_falls_back_to_listening_after_idle():
    m, clock = live_on()
    m.on_transcript("user", True)
    assert m.state == THINKING
    clock.advance(11.9)
    assert m.tick() is False
    clock.advance(0.2)
    assert m.tick() is True
    assert m.state == LISTENING and m.mic_open()


def test_interruption_returns_to_listening():
    m, clock = live_on()
    m.on_activity("agent", True)
    m.on_activity("agent", False, interrupted=True)
    assert m.state == INTERRUPTED and m.mic_open()
    clock.advance(1.6)
    assert m.tick() is True
    assert m.state == LISTENING


def test_stop_does_not_end_live():
    m, _ = live_on()
    m.on_activity("agent", True)
    # Stop sends an interrupted activity; label Paused must not close Live.
    m.on_activity("agent", False, interrupted=True)
    m.on_label("Paused")
    assert m.state == INTERRUPTED and m.mic_open() and m.wanted


def test_user_off_closes_the_mic():
    m, _ = live_on()
    m.live_requested(False)
    assert m.state == OFF and not m.mic_open() and not m.wanted
    m.on_live(False)
    assert m.state == OFF


def test_closed_session_reconnects_without_closing_the_mic():
    m, _ = live_on()
    m.on_live(False)
    assert m.state == RECONNECTING and m.mic_open() and m.wanted
    m.on_live(True)
    assert m.state == LISTENING and m.mic_open()


def test_provider_error_closes_the_mic_with_error():
    m, _ = live_on()
    m.on_live(False, error="no key")
    assert m.state == ERROR and not m.mic_open() and not m.wanted
    assert m.error == "no key"


def test_microphone_failure_closes_the_mic_with_error():
    m, _ = live_on()
    m.on_mic_error("Microphone disconnected")
    assert m.state == ERROR and not m.mic_open() and not m.wanted
    assert m.error == "Microphone disconnected"


def test_connection_loss_reconnects_and_keeps_live_wanted():
    m, _ = live_on()
    m.on_connection("error")
    assert m.state == RECONNECTING and m.mic_open()
    m.on_connection("connected")
    assert m.state == CONNECTING and m.mic_open()


def test_task_execution_shows_executing_then_listening():
    m, _ = live_on()
    m.on_task("active")
    assert m.state == EXECUTING and m.mic_open()
    m.on_task("done")
    assert m.state == LISTENING and m.mic_open()


def test_label_thinking_and_working_map_to_states():
    m, _ = live_on()
    m.on_label("Thinking")
    assert m.state == THINKING
    m.on_label("Working")
    assert m.state == EXECUTING
    m.on_label("Listening")
    assert m.state == LISTENING
