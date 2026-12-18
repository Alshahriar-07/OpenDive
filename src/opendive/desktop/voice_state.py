"""Always-on Live Voice Mode: the explicit microphone state machine.

The microphone stays open while the user has Live Voice Mode on. One finished
command never turns it off: after speaking, thinking, working or speaking back,
the state returns to LISTENING on its own. The mic closes only when the user
turns Live off, or when there is a real failure (microphone error, provider
refusal, or a reconnect that failed).

States (shown in the app and on the Dynamic Island):
    OFF, CONNECTING, LISTENING, SPEECH_DETECTED, TRANSCRIBING, THINKING,
    EXECUTING, SPEAKING, INTERRUPTED, ERROR, RECONNECTING
"""

from __future__ import annotations

import time
from typing import Any, Callable

OFF = "OFF"
CONNECTING = "CONNECTING"
LISTENING = "LISTENING"
SPEECH_DETECTED = "SPEECH_DETECTED"
TRANSCRIBING = "TRANSCRIBING"
THINKING = "THINKING"
EXECUTING = "EXECUTING"
SPEAKING = "SPEAKING"
INTERRUPTED = "INTERRUPTED"
ERROR = "ERROR"
RECONNECTING = "RECONNECTING"

ALL_STATES = (
    OFF, CONNECTING, LISTENING, SPEECH_DETECTED, TRANSCRIBING, THINKING,
    EXECUTING, SPEAKING, INTERRUPTED, ERROR, RECONNECTING,
)

# A transient state falls back to LISTENING after this many quiet seconds.
IDLE_AFTER: dict[str, float] = {
    SPEECH_DETECTED: 8.0,
    TRANSCRIBING: 4.0,
    THINKING: 12.0,
    EXECUTING: 20.0,
    SPEAKING: 6.0,
    INTERRUPTED: 1.5,
}


class MicTracker:
    """Tracks the real microphone state from engine and brain events."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self.state = OFF
        self.wanted = False  # the user turned Live on and has not turned it off
        self.live_on = False  # the brain confirmed a live session
        self.error: str | None = None
        self.detail = ""
        self.since = clock()

    # ------------------------------------------------------------- helpers
    def _set(self, state: str, detail: str = "") -> None:
        if state != self.state or detail != self.detail:
            self.state = state
            self.detail = detail
            self.since = self._clock()

    def snapshot(self) -> dict[str, Any]:
        return {
            "state": self.state,
            "live": self.live_on,
            "wanted": self.wanted,
            "error": self.error,
            "detail": self.detail,
        }

    def mic_open(self) -> bool:
        """True while the microphone must stay open."""
        return self.wanted and self.state not in (OFF, ERROR)

    # -------------------------------------------------------------- events
    def live_requested(self, on: bool) -> None:
        """The user pressed Live (on) or Mute/End Live (off)."""
        self.error = None
        if on:
            self.wanted = True
            if not self.live_on:
                self._set(CONNECTING, "Connecting voice…")
        else:
            self.wanted = False
            self.live_on = False
            self._set(OFF, "")

    def on_live(self, on: bool, error: str | None = None) -> None:
        """The brain reported live.state."""
        self.live_on = bool(on)
        if on:
            self.error = None
            if self.wanted:
                self._set(LISTENING, "Listening")
            return
        if not self.wanted:
            # Keep a real ERROR visible; a normal user OFF stays OFF.
            if self.state != ERROR:
                self._set(OFF, "")
        elif error:
            self.error = str(error)
            self.wanted = False
            self._set(ERROR, str(error))
        else:
            # Session closed without an error: keep the mic open and reconnect.
            self._set(RECONNECTING, "Reconnecting voice…")

    def on_activity(self, who: str, active: bool, interrupted: bool = False) -> None:
        if not self.wanted:
            return
        if who == "user":
            if active:
                self._set(SPEECH_DETECTED, "Hearing you…")
            elif self.state == SPEECH_DETECTED:
                self._set(TRANSCRIBING, "Turning speech into text…")
            return
        if interrupted:
            self._set(INTERRUPTED, "Interrupted — listening")
        elif active:
            self._set(SPEAKING, "Speaking…")
        elif self.state == SPEAKING:
            self._set(LISTENING, "Listening")

    def on_transcript(self, role: str, final: bool) -> None:
        if not self.wanted:
            return
        if role == "user":
            if final:
                self._set(THINKING, "Thinking…")
        elif final:
            # The agent finished its reply (turn complete): the mic is listening again.
            self._set(LISTENING, "Listening")
        else:
            self._set(SPEAKING, "Speaking…")

    def on_label(self, label: str) -> None:
        if not self.wanted:
            return
        if label == "Thinking":
            self._set(THINKING, "Thinking…")
        elif label == "Working":
            self._set(EXECUTING, "Working on your screen…")
        elif label in ("Listening", "Idle") and self.state in (
            THINKING, EXECUTING, TRANSCRIBING, SPEECH_DETECTED, INTERRUPTED
        ):
            self._set(LISTENING, "Listening")
        # Paused/Stopped: Stop interrupts the current work; Live stays on.

    def on_task(self, state: str) -> None:
        if not self.wanted:
            return
        if state in ("active", "running", "queued"):
            self._set(EXECUTING, "Working on your task…")
        elif state in ("done", "stopped", "needs_input") and self.state == EXECUTING:
            self._set(LISTENING, "Listening")

    def on_connection(self, status: str) -> None:
        if status == "error":
            self.live_on = False
            if self.wanted:
                self._set(RECONNECTING, "Reconnecting…")
        elif status == "connected":
            if self.wanted and not self.live_on:
                self._set(CONNECTING, "Connecting voice…")

    def on_error(self, code: str, message: str) -> None:
        if code == "live" and self.wanted:
            self.error = message
            self.wanted = False
            self.live_on = False
            self._set(ERROR, message)

    def on_mic_error(self, message: str) -> None:
        """The microphone itself failed (permission, device unplugged)."""
        self.error = message
        self.wanted = False
        self.live_on = False
        self._set(ERROR, message)

    def tick(self) -> bool:
        """Return True when the state changed (a transient state went idle)."""
        if not self.wanted or self.state in (OFF, LISTENING, CONNECTING, ERROR, RECONNECTING):
            return False
        limit = IDLE_AFTER.get(self.state)
        if limit is not None and self._clock() - self.since >= limit:
            self._set(LISTENING, "Listening")
            return True
        return False
