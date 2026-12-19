"""Background assistant service (v2.0).

Separates the assistant lifetime from the main window:

    Hide Window        hides the window only; assistant, island and wake word run
    Pause Assistant    stops the task and ends Live; wake word stays on and the
                       next wake word resumes the assistant
    Disable AI Session turns the AI session off (Live closed); the wake word
                       still listens when enabled, and saying it starts Live
    Exit Application   stops the background service and the wake word listener

The microphone is exclusive: the wake-word listener releases it when Live
starts and takes it back when Live ends.
"""

from __future__ import annotations

import logging
import threading
from typing import Any, Callable

log = logging.getLogger("opendive.desktop.background")


class BackgroundAssistant:
    def __init__(
        self,
        *,
        on_show: Callable[[], None] | None = None,
        on_hide: Callable[[], None] | None = None,
        on_live: Callable[[bool], None] | None = None,
        on_stop: Callable[[], None] | None = None,
        on_exit: Callable[[], None] | None = None,
        on_state: Callable[[str], None] | None = None,
        on_wake: Callable[[str, float], None] | None = None,
    ) -> None:
        self.on_show = on_show
        self.on_hide = on_hide
        self.on_live = on_live
        self.on_stop = on_stop
        self.on_exit = on_exit
        self.on_state = on_state or (lambda _s: None)
        self.on_wake_cb = on_wake
        self.wake: Any = None
        self.wake_enabled = True
        self.paused = False
        self.ai_enabled = True
        self.live_active = False
        self._lock = threading.RLock()

    # ------------------------------------------------------------ lifecycle
    def attach_wake(self, wake: Any, enabled: bool = True) -> None:
        self.wake = wake
        self.wake_enabled = bool(enabled)

    def set_wake_enabled(self, enabled: bool) -> None:
        """Setting changed: stop or start the listener; pause it if Live is on."""
        with self._lock:
            self.wake_enabled = bool(enabled)
            wake = self.wake
            if wake is None:
                return
            if not enabled:
                wake.stop()
            else:
                wake.start()
                if self.live_active:
                    wake.pause()

    def on_live_state(self, live: bool) -> None:
        """The engine reports whether Live Voice Mode owns the microphone."""
        with self._lock:
            self.live_active = bool(live)
            wake = self.wake
            if wake is None:
                return
            if live:
                # Release the microphone to Live mode.
                wake.pause()
                self.paused = False
                self.ai_enabled = True
            elif self.wake_enabled:
                # Live ended: take the microphone back.
                wake.resume()

    # -------------------------------------------------------------- actions
    def handle_tray(self, action: str) -> str:
        if action == "show":
            self.show_window()
            return "shown"
        if action == "hide":
            self.hide_window()
            return "hidden"
        if action == "pause":
            self.pause()
            return "paused"
        if action == "resume":
            self.resume()
            return "resumed"
        if action == "disable_ai":
            self.disable_ai()
            return "ai_disabled"
        if action == "exit":
            self.exit()
            return "exited"
        return "unknown"

    def show_window(self) -> None:
        if self.on_show:
            self.on_show()

    def hide_window(self) -> None:
        if self.on_hide:
            self.on_hide()

    def pause(self) -> None:
        with self._lock:
            self.paused = True
        if self.on_stop:
            try:
                self.on_stop()
            except Exception:
                log.exception("stop callback failed")
        if self.on_live:
            self.on_live(False)
        self.on_state("paused")

    def resume(self) -> None:
        with self._lock:
            self.paused = False
            self.ai_enabled = True
        self.on_state("ai_enabled")

    def disable_ai(self) -> None:
        with self._lock:
            self.ai_enabled = False
        if self.on_live:
            self.on_live(False)
        self.on_state("ai_disabled")

    def enable_ai(self) -> None:
        with self._lock:
            self.ai_enabled = True
            self.paused = False
        self.on_state("ai_enabled")

    def can_wake(self) -> bool:
        return bool(self.wake_enabled and (self.wake is None or not self._wake_stopped()))

    @staticmethod
    def _wake_stopped() -> bool:
        return False

    def wake_detected(self, text: str = "", conf: float = 0.0) -> None:
        """The wake word fired in any state: bring the assistant up."""
        with self._lock:
            self.paused = False
            self.ai_enabled = True
        if self.on_show:
            try:
                self.on_show()
            except Exception:
                log.exception("show callback failed")
        if self.on_wake_cb:
            try:
                self.on_wake_cb(text, conf)
            except Exception:
                log.exception("wake callback failed")

    def exit(self) -> None:
        with self._lock:
            wake = self.wake
            self.wake = None
        if wake is not None:
            try:
                wake.stop()
            except Exception:
                log.exception("wake word stop failed")
        if self.on_exit:
            self.on_exit()
