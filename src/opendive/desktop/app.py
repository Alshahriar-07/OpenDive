"""Opendive Desktop entry point.

Starts the floating overlay, the Dynamic Island, the client engine (which
launches the hidden brain child process), the workflow scheduler and the
local UI server. Launch (v2.5) shows only the compact Island; the main
window opens from the Island Open control, the Start menu shortcut, or
straight to AI Providers setup when no API connection exists. Closing the
window or quitting from the Island exits the whole app: no tray, no hidden
background process.

    python -m opendive.cli desktop
"""

from __future__ import annotations

import ctypes
import logging
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

from .chat import ChatStore
from .engine import Engine
from .design_tokens import BLACK
from .hotkey import VoiceHotkey
from .island import Island
from .jobobject import JobObject
from .migrations import migrate_v21_mcp_cleanup
from .overlay import Overlay
from .paths import app_dir, local_dir
from .scheduler import Scheduler, WorkflowStore
from .secrets import SecretStore
from .server import DesktopServer
from .settings import SettingsStore
from . import winutil

APP_NAME = "Opendive"
WINDOW_TITLE = "Opendive"
ISLAND_WINDOW_TITLE = "Opendive Island"
MUTEX_NAME = "Local\\OpendiveDesktop.SingleInstance"
WM_APP_SHOW_MAIN = 0x80A5
CREATE_NO_WINDOW = 0x08000000

log = logging.getLogger("opendive.desktop")


def _setup_logging() -> None:
    local_dir().mkdir(parents=True, exist_ok=True)
    path = local_dir() / "desktop.log"
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=[logging.FileHandler(path, encoding="utf-8")],
        force=True,
    )


def _icon_path() -> str | None:
    env = os.environ.get("OPENDIVE_ICON")
    candidates = []
    if env:
        candidates.append(Path(env))
    here = Path(sys.executable).resolve()
    # Bundled layout: <stage>/brain/python/python.exe + <stage>/assets/opendive.ico
    for parent in list(here.parents)[:4]:
        candidates.append(parent / "assets" / "opendive.ico")
    # Source checkout layout.
    repo = Path(__file__).resolve().parents[3]
    candidates.append(repo / "clients" / "windows" / "packaging" / "out" / "stage" / "assets" / "opendive.ico")
    candidates.append(repo / "assets" / "opendive.ico")
    candidates.append(repo / "app" / "Assets.xcassets" / "AppIcon.appiconset" / "icon_512.png")
    for c in candidates:
        try:
            if c.is_file():
                return str(c)
        except OSError:
            pass
    return None


def _find_edge() -> str | None:
    roots = [
        os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
        os.environ.get("ProgramFiles", r"C:\Program Files"),
        os.environ.get("LocalAppData", ""),
    ]
    for root in roots:
        if not root:
            continue
        for rel in (r"Microsoft\Edge\Application\msedge.exe", r"Microsoft\Edge Beta\Application\msedge.exe"):
            p = Path(root) / rel
            if p.is_file():
                return str(p)
    return None


def _focus_existing_window() -> bool:
    """Bring a running Opendive window to the front (single instance)."""
    if sys.platform != "win32":
        return False
    try:
        user32 = ctypes.windll.user32
        user32.FindWindowW.restype = ctypes.c_void_p
        # The Island owns the app when the main window is hidden: ask it to
        # open the main window. Fall back to restoring an existing window.
        island = user32.FindWindowW(None, ISLAND_WINDOW_TITLE)
        if island:
            user32.PostMessageW(ctypes.c_void_p(island), WM_APP_SHOW_MAIN, 0, 0)
            return True
        hwnd = user32.FindWindowW(None, WINDOW_TITLE)
        if not hwnd:
            return False
        user32.ShowWindow(ctypes.c_void_p(hwnd), 9)  # SW_RESTORE
        user32.SetForegroundWindow(ctypes.c_void_p(hwnd))
        return True
    except Exception:
        return False


def _acquire_single_instance() -> bool:
    """True when this process owns the app; False when another one runs."""
    if sys.platform != "win32":
        return True
    try:
        kernel32 = ctypes.windll.kernel32
        kernel32.CreateMutexW.restype = ctypes.c_void_p
        handle = kernel32.CreateMutexW(None, False, MUTEX_NAME)
        if not handle:
            return True
        if kernel32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
            kernel32.CloseHandle(ctypes.c_void_p(handle))
            return False
        _acquire_single_instance.handle = handle  # type: ignore[attr-defined]
        return True
    except Exception:
        return True


def _set_app_id() -> None:
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Opendive.Desktop.1")
    except Exception:
        pass


class DesktopApp:
    def __init__(self) -> None:
        self.settings_store = SettingsStore()
        self.secret_store = SecretStore()
        self.engine = Engine(self.settings_store, self.secret_store)
        self.overlay: Overlay | None = None
        self.server: DesktopServer | None = None
        self.chat: ChatStore | None = None
        self.workflow_store: WorkflowStore | None = None
        self.scheduler: Scheduler | None = None
        self.island: Island | None = None
        self.window = None
        self._window_shown = False
        self._show_main_on_start = False
        self._stopping = False
        self.voice_hotkey: VoiceHotkey | None = None
        self._edge_proc: subprocess.Popen | None = None
        self._edge_job: JobObject | None = None
        self._seen_tasks: dict[str, str] = {}
        self._seen_runs: set[int] = set()
        self._island_timers: list[threading.Timer] = []
        self._island_current = "idle"
        self._esc_stop_until = 0.0
        self.background = None
        self.wake = None
        self._exiting = False
        self._quit_thread: threading.Thread | None = None

    # -------------------------------------------------------------- hotkeys
    def apply_hotkeys(self) -> None:
        if self.overlay is None:
            return
        s = self.engine.settings.get("shortcuts") or {}
        bindings: dict[str, tuple[str, object]] = {}
        if s.get("talk"):
            bindings["talk"] = (s["talk"], lambda: self.engine.publish({"type": "hotkey", "data": {"name": "talk"}}))
        if s.get("stop"):
            bindings["stop"] = (s["stop"], lambda: self.engine.stop_now())
        if s.get("open"):
            bindings["open"] = (s["open"], self.show_window)
        self.overlay.set_hotkeys(bindings)  # type: ignore[arg-type]

    def hide_window(self) -> None:
        """Hide the main window only: assistant, island and wake word keep running."""
        win = self.window
        if win is not None:
            try:
                win.hide()
                return
            except Exception:
                pass
        hwnd = winutil.find_window_by_title(WINDOW_TITLE)
        if hwnd:
            try:
                winutil.minimize_hwnd(hwnd)
            except Exception:
                pass

    def exit_app(self) -> None:
        """Quit from the Island, the main window or the menu: stop everything and exit."""
        if self._exiting:
            return
        self._exiting = True
        # Run the stop off the GUI/island thread so the window can close cleanly.
        self._quit_thread = threading.Thread(target=self._shutdown_and_exit, name="opendive-quit", daemon=True)
        self._quit_thread.start()

    def _shutdown_and_exit(self) -> None:
        try:
            self.stop_backend()
        except Exception:
            log.exception("stop_backend failed during quit")
        win = self.window
        if win is not None:
            try:
                win.destroy()
            except Exception:
                pass
        try:
            if self._edge_proc is not None and self._edge_proc.poll() is None:
                self._edge_proc.terminate()
                self._edge_proc.wait(timeout=2.0)
        except Exception:
            pass
        try:
            if self._edge_job is not None:
                self._edge_job.close()
        except Exception:
            pass
        log.info("Opendive quit: all services stopped")
        try:
            logging.shutdown()
        except Exception:
            pass
        # Everything is stopped: exit now so no helper thread or handle keeps
        # the process alive.
        os._exit(0)

    # ---------------------------------------------------- background service
    def _start_background_services(self) -> None:
        """Wake-word service only: v2.5 removed the tray and any hidden residency."""
        from .background import BackgroundAssistant

        self.background = BackgroundAssistant(
            on_show=self.show_window,
            on_hide=self.hide_window,
            on_live=lambda on: self.engine.set_live(bool(on)),
            on_stop=self.engine.stop_now,
            on_exit=self.exit_app,
            on_state=self._on_bg_state,
            on_wake=self._on_wake_word,
        )
        self._apply_wake_settings()

    def _apply_hotkey_settings(self) -> None:
        """Apply the voice hotkey (default double-tap Space) and ignore-in-text-fields."""
        s = self.engine.settings
        text = str(s.get("voice_hotkey") if s.get("voice_hotkey") is not None else "Space")
        ignore = bool(s.get("voice_hotkey_ignore_text_fields", True))
        if self.voice_hotkey is None:
            self.voice_hotkey = VoiceHotkey(self._on_voice_hotkey, ignore_text_fields=ignore, hotkey=text)
        else:
            try:
                self.voice_hotkey.configure(text, ignore)
            except Exception:
                log.exception("voice hotkey could not be applied: %r", text)
                self.voice_hotkey.configure("Space", ignore)
        if self.voice_hotkey.hotkey and not self.voice_hotkey.active:
            self.voice_hotkey.start()
            if self.voice_hotkey.error:
                log.warning("voice hotkey not active: %s", self.voice_hotkey.error)

    def _on_voice_hotkey(self) -> None:
        """Double-tap Space (or the chosen key/combo) toggles listening."""
        try:
            self._toggle_live()
        except Exception:
            log.exception("voice hotkey toggle failed")

    def _apply_runtime_settings(self) -> None:
        self._apply_island_settings()
        self._apply_safety_mode()
        self._apply_wake_settings()
        self._apply_hotkey_settings()

    def _apply_safety_mode(self) -> None:
        """Mirror the safety mode on the Island: Max shows a small blue MAX tag."""
        if self.island is None:
            return
        try:
            self.island.set_max(str(self.engine.settings.get("safety_mode") or "normal") == "max")
        except Exception:
            log.exception("island safety mode update failed")

    def _on_island_confirm(self, approved: bool) -> None:
        """The Island's inline confirmation (tap Yes, or 8 s timeout = No)."""
        try:
            self.engine.answer_pending_confirm(bool(approved))
        except Exception:
            log.exception("island confirm failed")

    def _apply_wake_settings(self) -> None:
        if self.background is None or not hasattr(self, "engine"):
            return
        s = self.engine.settings
        enabled = bool(s.get("wake_word", True))
        try:
            threshold = float(s.get("wake_threshold", 0.65))
        except (TypeError, ValueError):
            threshold = 0.65
        wake = self.wake
        if wake is not None:
            wake.threshold = threshold
        if not enabled:
            if wake is not None:
                wake.stop()
            self.background.set_wake_enabled(False)
            return
        if wake is None:
            from .wakeword import WakeWord

            wake = WakeWord(on_detect=self.background.wake_detected, on_error=self._on_wake_error, threshold=threshold)
            self.wake = wake
        self.background.attach_wake(wake, enabled=True)
        if not wake.active:
            wake.start()
        if self.background.live_active or self.engine.mic.wanted or self.engine.mic.live_on:
            wake.pause()

    def _on_wake_error(self, message: str) -> None:
        log.warning("wake word: %s", message)

    def _on_bg_state(self, state: str) -> None:
        if state == "paused":
            self._island_state("idle", "Assistant paused — say Opendive")
        elif state == "ai_disabled":
            self._island_state("idle", "AI session off — wake word on")
        elif state == "ai_enabled":
            self._island_state("idle", "Ready")

    def _on_wake_word(self, text: str, conf: float) -> None:
        log.info("wake word detected: %s (%.2f)", text, conf)
        self._island_state("listening", "Wake word heard")
        if not self.engine.mic.wanted:
            # Start Live Voice Mode with the default provider (Gemini).
            self.engine.set_live(True)

    def show_window(self) -> None:
        """Open the main app window (from the Island Open control or the Start menu)."""
        self._window_shown = True

        def run() -> None:
            win = self.window
            if win is not None:
                try:
                    win.show()
                    try:
                        win.restore()
                    except Exception:
                        pass
                except Exception:
                    pass
            hwnd = winutil.find_window_by_title(WINDOW_TITLE)
            if hwnd:
                winutil.bring_to_front_hwnd(hwnd)
            else:
                _focus_existing_window()

        threading.Thread(target=run, daemon=True, name="opendive-show-window").start()

    # ------------------------------------------------------------ start/stop
    def start_backend(self) -> bool:
        # Installer options (v2.0) apply once on the first launch after setup.
        try:
            from .install_options import apply_once

            opts = apply_once(self.settings_store)
            if opts is not None:
                self.engine.settings = self.settings_store.load()
                log.info("installer options applied (voice hotkey: %s)", self.engine.settings.get("voice_hotkey"))
        except Exception:
            log.exception("install options could not be applied")
        self.overlay = Overlay()
        try:
            self.overlay.start()
        except Exception:
            log.exception("overlay failed to start")
        self.engine.overlay = self.overlay
        self.engine.raise_window = self.show_window
        self.engine._apply_overlay_settings()

        data_dir = app_dir()
        migrate_v21_mcp_cleanup(data_dir, self.secret_store)
        self.chat = ChatStore(data_dir / "chat.db")
        self.workflow_store = WorkflowStore(data_dir / "workflows.db")
        self.scheduler = Scheduler(
            self.workflow_store, self.engine.submit_text, lambda: bool(self.engine._connected),
            on_event=self._on_scheduler_event,
        )
        self.island = Island(
            on_talk=lambda: self.engine.publish({"type": "hotkey", "data": {"name": "talk"}}),
            on_stop=self.engine.stop_now,
            on_open=self.show_window,
            on_live=self._toggle_live,
            on_confirm=self._on_island_confirm,
            on_quit=self.exit_app,
        )
        self.server = DesktopServer(
            self.engine, self.overlay, apply_hotkeys=self.apply_hotkeys,
            scheduler=self.scheduler, chat=self.chat, island=self.island,
            on_minimize=self.hide_window,
        )
        self.server.start()
        self.engine.add_listener(self._on_engine_event)
        self.engine.on_settings_changed = self._apply_runtime_settings
        self.engine.start()
        self.apply_hotkeys()
        self.scheduler.start()
        self._apply_island_settings()
        self._apply_safety_mode()
        self._start_background_services()
        self._apply_hotkey_settings()
        self._start_focus_watcher()
        return True

    def stop_backend(self) -> None:
        if self._stopping:
            return
        self._stopping = True
        try:
            if self.voice_hotkey is not None:
                self.voice_hotkey.stop()
        except Exception:
            log.exception("voice hotkey stop failed")
        try:
            if self.wake is not None:
                self.wake.stop()
        except Exception:
            log.exception("wake word stop failed")
        for timer in self._island_timers:
            try:
                timer.cancel()
            except Exception:
                pass
        try:
            if self.scheduler is not None:
                self.scheduler.stop()
        except Exception:
            log.exception("scheduler stop failed")
        try:
            if self.island is not None:
                self.island.stop()
        except Exception:
            log.exception("island stop failed")
        try:
            self.engine.stop()
        except Exception:
            log.exception("engine stop failed")
        try:
            if self.overlay is not None:
                self.overlay.stop()
        except Exception:
            log.exception("overlay stop failed")
        try:
            if self.server is not None:
                self.server.stop()
        except Exception:
            log.exception("server stop failed")
        try:
            if self._edge_proc is not None and self._edge_proc.poll() is None:
                self._edge_proc.terminate()
                self._edge_proc.wait(timeout=2.0)
        except Exception:
            pass
        try:
            if self._edge_job is not None:
                self._edge_job.close()
                self._edge_job = None
        except Exception:
            pass
        for store in (self.workflow_store, self.chat):
            try:
                if store is not None:
                    store.close()
            except Exception:
                pass

    # ------------------------------------------------------- island + focus
    def _apply_island_settings(self) -> None:
        island = self.island
        if island is None:
            return
        on = bool(self.engine.settings.get("island", True))
        if on:
            island.start()
            island.set_visible(True)
        else:
            island.set_visible(False)
            # No Island and no main window would leave no way into the app.
            if not self._window_shown and not self._exiting:
                self.show_window()

    def _toggle_live(self) -> None:
        """The Island's Live/Mute button: the user's explicit microphone ON/OFF."""
        self.engine.set_live(not self.engine.mic.wanted)

    def _island_state(self, state: str, text: str | None = None) -> None:
        self._island_current = state
        if self.island is not None:
            try:
                self.island.set_state(state, text)
            except Exception:
                pass

    def _island_later(self, state: str, text: str | None, delay: float) -> None:
        def run() -> None:
            if self._stopping:
                return
            # A delayed "Ready" must not hide Live Voice Mode or a real mic error.
            if state == "idle" and (self.engine.mic.wanted or self.engine.mic.state == "ERROR"):
                return
            self._island_state(state, text)

        timer = threading.Timer(delay, run)
        timer.daemon = True
        self._island_timers.append(timer)
        if len(self._island_timers) > 20:
            self._island_timers = [t for t in self._island_timers if t.is_alive()][-10:]
        timer.start()

    def _start_focus_watcher(self) -> None:
        threading.Thread(target=self._focus_loop, name="opendive-focus-watch", daemon=True).start()

    def _focus_loop(self) -> None:
        """Minimize the main window to the Dynamic Island when another app takes focus."""
        while not self._stopping:
            time.sleep(0.35)
            try:
                s = self.engine.settings
                if not s.get("island", True) or not s.get("island_auto_minimize", True):
                    continue
                if getattr(self.engine, "_pending_confirm", None):
                    continue
                hwnd = winutil.foreground_hwnd()
                if not hwnd:
                    continue
                if winutil.window_pid(hwnd) == os.getpid():
                    continue
                own = winutil.find_window_by_title(WINDOW_TITLE)
                if not own or winutil.is_minimized(own) or not winutil.is_window_visible(own):
                    continue
                winutil.minimize_hwnd(own)
            except Exception:
                pass

    # ------------------------------------------------------------ engine events
    def _chat_add(self, role: str, text: str, kind: str = "message", meta: dict | None = None) -> None:
        if self.server is not None:
            try:
                self.server.chat_add(role, text, kind, meta)
            except Exception:
                pass

    def _on_engine_event(self, kind: str, d: dict) -> None:
        try:
            if kind == "connection":
                status = d.get("status")
                if status == "starting":
                    self._island_state("thinking", "Starting…")
                elif status == "connected":
                    self._island_state("idle", "Ready")
                    if self.server is not None:
                        self.server.on_brain_connected()
                elif status == "error":
                    self._island_state("error", str(d.get("error") or "Connection error")[:48])
                    self._island_later("idle", "Ready", 6.0)
            elif kind == "input":
                self._chat_add("user", str(d.get("text") or ""), "message")
                self._island_state("thinking", "Starting task…")
            elif kind == "say":
                text = str(d.get("text") or "")
                if text:
                    self._chat_add("assistant", text, "message")
                    self._island_state("speaking", text[:44])
                    self._island_later("idle", "Ready", 5.0)
                    if self.server is not None:
                        self.server.on_provider_ok()
            elif kind == "error":
                msg = str(d.get("message") or "")
                if msg:
                    self._chat_add("system", msg, "error")
                    self._island_state("error", msg[:44])
                    self._island_later("idle", "Ready", 5.0)
                    if self.server is not None:
                        self.server.on_engine_error(str(d.get("code") or "error"), msg)
            elif kind == "transcript":
                text = str(d.get("text") or "")
                role = "user" if d.get("role") == "user" else "assistant"
                live = self.engine.mic.wanted
                if text and live:
                    # Live transcription on the Island while the user speaks or the agent answers.
                    if role == "user":
                        self._island_state("speech" if not d.get("final") else "thinking", text[:44])
                    else:
                        self._island_state("speaking" if not d.get("final") else "listening", text[:44])
                if d.get("final") and text:
                    self._chat_add(role, text, "voice")
                    if role == "user":
                        if live:
                            self._voice_workflow_draft(text)
                        self._island_state("thinking", "Heard you")
                    else:
                        self._island_state("listening" if live else "speaking", text[:44])
            elif kind == "mic":
                self._on_mic_state(d)
            elif kind == "ptt":
                if d.get("active"):
                    self._island_state("listening", "Hold to talk…")
                else:
                    self._island_state("transcribing", "Turning speech into text…")
            elif kind == "live":
                if self.island is not None:
                    try:
                        self.island.set_live(bool(d.get("on")))
                    except Exception:
                        pass
                if d.get("on"):
                    self._island_state("listening", "Live voice is on")
                elif self.engine.mic.state == "ERROR":
                    pass  # keep the honest microphone error on the Island
                elif self.engine.mic.wanted:
                    self._island_state("reconnecting", "Reconnecting voice…")
                else:
                    self._island_state("idle", "Ready")
            elif kind == "label":
                label = str(d.get("label") or "")
                if label in ("Thinking",):
                    self._island_state("thinking", "Planning the next step…")
                elif label in ("Working",):
                    self._island_state("executing", "Working on your screen…")
                elif label in ("Paused", "Stopped"):
                    self._island_state("idle", "Paused")
                elif label in ("Listening", "Idle"):
                    self._island_state("idle", "Ready")
            elif kind == "activity":
                akind = d.get("kind")
                if akind == "command":
                    self._island_state("executing", str(d.get("text") or "")[:44])
                elif akind == "gate":
                    self._island_state("thinking", "Checking the next step…")
                elif akind == "stop":
                    self._island_state("idle", "Stopped")
            elif kind == "confirm":
                # v2.1: one small inline confirmation on the Island, never a
                # modal dialog. Unanswered after 8 s it counts as No.
                question = str(d.get("summary") or "Continue? Say or tap Yes")[:120]
                if self.island is not None:
                    self.island.set_confirm(question, timeout=float(d.get("countdown_s") or 8.0))
            elif kind == "confirm_closed":
                approved = bool(d.get("approved"))
                if self.island is not None:
                    self.island.set_confirm(None)
                if not approved:
                    self._island_state("idle", "Ready")
            elif kind == "approval":
                # Legacy event from older brains; the v2.1 gate sends none.
                pass
            elif kind == "stop":
                if d.get("reason") == "escape":
                    self._esc_stop_until = time.monotonic() + 3.0
                    self._island_state("idle", "Stopped")
                elif self.engine.mic.wanted:
                    self._island_state("interrupted", "Interrupted — listening")
                else:
                    self._island_state("idle", "Stopped")
            elif kind == "tasks":
                tasks = d.get("tasks") or []
                if self.scheduler is not None:
                    self.scheduler.on_tasks(tasks)
                self._on_tasks(tasks)
        except Exception:
            log.exception("engine event handler failed for %s", kind)

    _MIC_ISLAND = {
        "OFF": ("idle", "Mic off"),
        "CONNECTING": ("thinking", "Connecting voice…"),
        "LISTENING": ("listening", "Listening"),
        "SPEECH_DETECTED": ("speech", "Hearing you…"),
        "TRANSCRIBING": ("transcribing", "Turning speech into text…"),
        "THINKING": ("thinking", "Thinking…"),
        "EXECUTING": ("executing", "Working on your screen…"),
        "SPEAKING": ("speaking", "Speaking…"),
        "INTERRUPTED": ("interrupted", "Interrupted — listening"),
        "ERROR": ("error", "Voice error"),
        "RECONNECTING": ("reconnecting", "Reconnecting voice…"),
    }

    def _on_mic_state(self, d: dict) -> None:
        """Drive the Dynamic Island from the real microphone state machine."""
        state = str(d.get("state") or "OFF")
        if self.island is not None:
            try:
                self.island.set_live(bool(d.get("live")))
            except Exception:
                pass
        island_state, text = self._MIC_ISLAND.get(state, ("idle", "Ready"))
        if self.background is not None:
            # Live owns the microphone while it is wanted; the wake word takes
            # the microphone back when Live ends.
            self.background.on_live_state(bool(d.get("wanted")))
        if state == "OFF" and time.monotonic() < self._esc_stop_until:
            # Esc twice just stopped Live voice: keep "Stopped" on the Island.
            return
        if state == "ERROR":
            text = str(d.get("error") or "Voice error")[:44]
            self._island_state(island_state, text)
            self._island_later("idle", "Mic off", 6.0)
            return
        self._island_state(island_state, text)

    def _voice_workflow_draft(self, text: str) -> None:
        """A spoken schedule phrase becomes a workflow draft card in Chat."""
        try:
            from .chat import workflow_intent

            draft = workflow_intent(text)
            if draft is None or self.server is None:
                return
            self.server.publish({"type": "workflow_draft", "data": {"draft": draft}})
            self._island_state("thinking", "Workflow draft ready — confirm in Workflows")
        except Exception:
            log.exception("voice workflow draft failed")

    def _on_tasks(self, tasks: list[dict]) -> None:
        latest = None
        for t in tasks:
            tid = str(t.get("task_id"))
            state = str(t.get("state") or "")
            prev = self._seen_tasks.get(tid)
            title = str(t.get("title") or "Task")
            notes = t.get("notes") or []
            note = str(notes[-1]) if notes else None
            if prev is None:
                self._seen_tasks[tid] = state
                self._chat_add("system", title, "task", {"task_id": tid, "state": state, "title": title, "note": note, "outcome": t.get("outcome")})
            elif prev != state:
                self._seen_tasks[tid] = state
                if state in ("done", "stopped", "needs_input"):
                    self._chat_add("system", title, "task", {"task_id": tid, "state": state, "title": title, "note": note, "outcome": t.get("outcome")})
            latest = t
        if latest is not None:
            state = str(latest.get("state") or "")
            title = str(latest.get("title") or "Task")[:40]
            if state in ("active", "running"):
                self._island_state("executing", title)
            elif state == "queued":
                self._island_state("thinking", title)
            elif state == "done":
                self._island_state("completed", title)
                self._island_later("idle", "Ready", 4.0)
            elif state == "stopped":
                self._island_state("idle", "Stopped")
            elif state == "needs_input":
                self._island_state("waiting", title)

    # ---------------------------------------------------------- scheduler events
    def _on_scheduler_event(self, kind: str, data: dict) -> None:
        if self.server is not None:
            try:
                self.server.publish({"type": kind, "data": data})
            except Exception:
                pass
        if kind == "workflow_runs":
            runs = data.get("runs") or []
            wf = None
            if self.scheduler is not None:
                wf = next((w for w in self.scheduler.list() if int(w["id"]) == int(data.get("workflow_id") or -1)), None)
            for run in runs:
                rid = int(run.get("id") or 0)
                if run.get("status") == "running" or rid in self._seen_runs:
                    continue
                self._seen_runs.add(rid)
                name = (wf or {}).get("name") or "Workflow"
                self._chat_add("system", name, "workflow", {"run": run, "workflow": wf})

    # ---------------------------------------------------------------- window
    def _allow_microphone(self, window=None) -> None:
        """Install the WebView2 microphone permission handler on the GUI thread.

        WebView2 asks the host for microphone permission. Allow it only for the
        app's own loopback page; deny every other permission and origin."""
        if getattr(self, "_perm_handler", None) is not None:
            return
        win = window or self.window
        try:
            import clr
            import webview as _wv
            from pathlib import Path

            lib = Path(_wv.__file__).resolve().parent / "lib"
            clr.AddReference(str(lib / "Microsoft.Web.WebView2.Core.dll"))
            from System import Action
            from Microsoft.Web.WebView2.Core import CoreWebView2PermissionKind, CoreWebView2PermissionState

            control = win.native.browser.webview  # WinForms WebView2 control
            self._perm_handler = None

            def attach() -> None:
                # CoreWebView2 can only be read on the WinForms UI thread.
                try:
                    if getattr(self, "_perm_handler", None) is not None:
                        return
                    core = control.CoreWebView2
                    if core is None:
                        return

                    def on_permission(sender, args):
                        try:
                            uri = str(args.Uri or "")
                            own = uri.startswith("http://127.0.0.1:") or uri.startswith("http://localhost:")
                            if own and int(args.PermissionKind) == int(CoreWebView2PermissionKind.Microphone):
                                args.State = CoreWebView2PermissionState.Allow
                            else:
                                args.State = CoreWebView2PermissionState.Deny
                        except Exception:
                            pass

                    core.PermissionRequested += on_permission
                    self._perm_handler = on_permission  # keep the delegate alive
                except Exception:
                    log.exception("could not hook the WebView2 microphone permission")

            control.BeginInvoke(Action(attach))
        except Exception:
            log.exception("could not hook the WebView2 microphone permission")

    def _exclude_main_from_capture(self) -> None:
        """Keep OpenDive's own window out of screen capture (v2.1)."""
        try:
            hwnd = None
            native = getattr(getattr(self.window, "native", None), None)
            handle = getattr(native, "Handle", None)
            if handle is not None:
                hwnd = int(handle.ToInt64())
            if not hwnd:
                gui = getattr(self.window, "gui", None)
                if gui is not None and getattr(gui, "window", None) is not None:
                    hwnd = int(getattr(gui.window, "Handle", 0) or 0)
            if hwnd:
                from .capture_exclude import exclude_from_capture
                exclude_from_capture(hwnd)
        except Exception:
            log.debug("could not exclude the main window from capture", exc_info=True)

    def _run_webview(self, url: str) -> None:
        import webview

        # Launch shows only the Island: the main window stays hidden until the
        # Island Open control (or the no-connection setup path) shows it.
        self.window = webview.create_window(
            WINDOW_TITLE, url,
            width=1180, height=780, min_size=(1000, 640),
            background_color="#%02X%02X%02X" % BLACK, text_select=True, zoomable=False,
            confirm_close=False, resizable=True, hidden=not self._show_main_on_start,
        )

        def on_loaded() -> None:
            self._allow_microphone()
            self._exclude_main_from_capture()
            if self._show_main_on_start:
                try:
                    self.window.show()
                except Exception:
                    pass

        try:
            self.window.events.loaded += on_loaded
        except Exception:
            pass

        def on_closed() -> None:
            self._stopping = True

        try:
            self.window.events.closed += on_closed
        except Exception:
            pass

        def on_closing() -> bool:
            # Closing the main window quits the whole app (v2.5): no tray, no
            # hidden background process.
            self._exiting = True
            threading.Thread(target=self._shutdown_and_exit, name="opendive-quit", daemon=True).start()
            return True

        try:
            self.window.events.closing += on_closing
        except Exception:
            pass
        icon = _icon_path()
        kwargs = dict(gui="edgechromium", debug=False, private_mode=False, storage_path=str(local_dir() / "webview"))
        if icon:
            kwargs["icon"] = icon
        webview.start(**kwargs)

    def _run_edge(self, url: str) -> None:
        edge = _find_edge()
        if not edge:
            raise RuntimeError("No WebView2 runtime and no Microsoft Edge found. Install the WebView2 runtime from Microsoft.")
        profile = local_dir() / "edge-app"
        profile.mkdir(parents=True, exist_ok=True)
        args = [edge, f"--app={url}", "--window-size=1180,780", f"--user-data-dir={profile}", "--no-first-run", "--no-default-browser-check"]
        self._edge_proc = subprocess.Popen(args, creationflags=CREATE_NO_WINDOW)
        self._edge_job = JobObject()
        if not self._edge_job.assign(self._edge_proc):
            self._edge_job.close()
            self._edge_job = None
        while self._edge_proc.poll() is None and not self._exiting:
            time.sleep(0.4)

    def run(self) -> int:
        _setup_logging()
        _set_app_id()
        if not _acquire_single_instance():
            if _focus_existing_window():
                return 0
            time.sleep(0.4)
            _focus_existing_window()
            return 0
        self.start_backend()
        assert self.server is not None
        url = self.server.url
        # No API connection at all: open the main window straight on AI Providers setup.
        needs_setup = not self.engine.gateway.has_connection(self.engine.settings, self.engine.active_provider)
        if needs_setup:
            url = url + "&view=settings&tab=providers"
            self._window_shown = True
            self._show_main_on_start = True
            log.info("no API connection: opening AI Providers setup")
        log.info("Opendive desktop UI at %s", url.split("?")[0])
        try:
            try:
                self._run_webview(url)
            except Exception:
                log.exception("pywebview failed; falling back to Edge app mode")
                if not self._window_shown:
                    # Edge fallback has no hidden-create flag: open the window.
                    self._run_edge(url)
                else:
                    self._run_edge(url)
        finally:
            self.stop_backend()
        try:
            os._exit(0)
        except Exception:
            pass
        return 0


def main(argv: list[str] | None = None) -> int:
    args = list(argv) if argv is not None else sys.argv[1:]
    _ = args  # --background is accepted for old shortcuts but ignored (v2.5)
    app = DesktopApp()
    return app.run()


if __name__ == "__main__":
    raise SystemExit(main())
