"""The desktop client engine: brain process, protocol client, capture and input.

One engine runs in its own asyncio thread:

- starts the brain as a hidden child process (loopback WebSocket, owner token),
- sends screen frames and the target's state to the brain,
- runs the brain's commands on this PC (Drive: real SendInput; Dry run: plan only),
- relays confirmations, tasks, captions, drawings and Live voice to the UI,
- turns Esc twice and user input into an immediate stop or takeover.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import io
import json
import os
import secrets
import socket
import struct
import subprocess
import sys
import threading
import time
import traceback
from pathlib import Path
from typing import Any, Callable

from PIL import Image

from ..act.executor import Executor
from ..act.interrupt import UserInputMonitor
from ..act.quartz import DryRunBackend
from ..capture.displays import cursor_position, list_displays
from ..capture.gate import ChangeGate, downscale, encode_jpeg
from ..commands import Command, Rejected, describe_command, parse_line
from ..draw import ALL_DRAW_VERBS
from ..safety.killswitch import KillSwitch
from ..types import DisplayGeometry, Frame
from . import providers, winutil
from .gateway import Gateway
from .jobobject import JobObject
from .paths import app_dir, local_dir
from .settings import SettingsStore
from .secrets import SecretStore
from .voice_state import MicTracker

HEADER = struct.Struct(">BdI")
CLIENT_NAME = "Opendive-Desktop/0.3"
CREATE_NO_WINDOW = 0x08000000

OWNER_APP_ROLE = b"opendive owner app\n"
OWNER_BRAIN_ROLE = b"opendive owner brain\n"


def _owner_proof(token: str, role: bytes, nonce: str) -> str:
    return hmac.new(token.encode(), role + nonce.encode(), hashlib.sha256).hexdigest()


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _python_exe() -> str:
    """The interpreter that runs the brain: this one (bundled or venv)."""
    return sys.executable


def _spec(settings: dict[str, Any]) -> str:
    vendor = settings.get("provider") or "openrouter"
    model = settings.get("model") or ""
    if vendor == "fake":
        return f"fake:{model or 'demo'}"
    if vendor == "chatgpt":
        return "chatgpt:default"
    return f"{vendor}:{model}"


def _effective_mode(settings: dict[str, Any]) -> str:
    """The mode the session really gets (as the macOS app's BrainLaunch)."""
    mode = settings.get("mode") or "dry-run"
    if settings.get("provider") == "fake":
        return "guide" if mode == "guide" else "dry-run"
    if mode == "drive" and not settings.get("drive_consent"):
        return "dry-run"
    if mode == "background":
        return "background"
    return mode


def _event(kind: str, **data: Any) -> str:
    return json.dumps({"type": kind, "data": data}, ensure_ascii=False)


def _short(text: str, n: int = 60) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= n else text[: n - 1] + "…"


def describe_line(cmd: Command) -> str:
    """One short human line for the overlay: what the agent is about to do."""
    v = cmd.verb
    a = cmd.args
    if v in {"click", "double"}:
        return ("Double-clicking" if v == "double" else "Clicking") + f" at {a.get('x')}, {a.get('y')}"
    if v == "move":
        return f"Moving the pointer to {a.get('x')}, {a.get('y')}"
    if v == "drag":
        return "Dragging"
    if v == "scroll":
        return "Scrolling"
    if v == "type":
        return f"Typing “{_short(a.get('text', ''), 36)}”"
    if v == "press":
        return f"Pressing {a.get('key', '')}"
    if v == "hold":
        return f"Holding {a.get('key', '')}"
    if v == "release":
        return "Releasing input"
    if v == "wait":
        return "Waiting a moment"
    if v == "open":
        return f"Opening {_short(a.get('text', ''), 40)}"
    if v == "copy":
        return "Copying a picture to the clipboard"
    if v == "point_at":
        return a.get("label") or "Pointing there"
    if v == "clear":
        return "Clearing drawings"
    if v == "inspect":
        return "Looking closer at the screen"
    if v in ALL_DRAW_VERBS:
        return "Drawing on screen"
    return describe_command(cmd)


class Engine:
    def __init__(self, settings_store: SettingsStore | None = None, secret_store: SecretStore | None = None) -> None:
        self.settings_store = settings_store or SettingsStore()
        self.secrets = secret_store or SecretStore()
        self.publish: Callable[[dict[str, Any]], None] = lambda event: None
        self.audio_publish: Callable[[bytes], None] | None = None
        # v2.5 default connection gateway: the only reader of DEFAULT_APP_API_KEY.
        self.gateway = Gateway(self.secrets)
        self.overlay = None  # set by the app (Overlay instance)
        self.raise_window: Callable[[], None] = lambda: None
        self.on_settings_changed: Callable[[], None] = lambda: None
        self._listeners: list[Callable[[str, dict[str, Any]], None]] = []
        self.settings: dict[str, Any] = self.settings_store.load()
        self.loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None
        self._stopping = False
        # Brain process
        self._proc: subprocess.Popen | None = None
        self._job: JobObject | None = None
        self._port: int | None = None
        self._token: str = ""
        self._brain_log: list[str] = []
        self._brain_log_lock = threading.Lock()
        # WS session
        self._ws = None
        self._session: str | None = None
        self._brain_name: str = ""
        self._connected = False
        self._expect_close = False
        self._recv_task: asyncio.Task | None = None
        self._status = "starting"
        self._last_error: str | None = None
        self._seq = 0
        self._event_id = 0
        self._t0 = time.monotonic()
        # Protocol state
        self._label = "Idle"
        self._tasks: dict[Any, dict[str, Any]] = {}
        self._live = {"on": False, "provider": None, "fps": None, "error": None}
        self._in_private: bool = False
        self._wake = threading.Event()
        # capture
        self._capture_stop = threading.Event()
        self._capture_thread: threading.Thread | None = None
        self._frames: dict[int, dict[str, Any]] = {}
        self._latest_frame: dict[str, Any] | None = None
        self._capture_note: str | None = None
        # queue and executor
        self._cmd_queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        self._queue_size = 0
        self._held: list[str] = []
        self._executor: Executor | None = None
        self._killswitch = KillSwitch()
        self._monitor: UserInputMonitor | None = None
        self._audio_q: asyncio.Queue[bytes] = asyncio.Queue(maxsize=1024)
        self._live_on = False
        self._ptt_active = False
        self._connected_event = asyncio.Event()
        # Always-on Live Voice Mode: explicit microphone state (see voice_state.py).
        self.mic = MicTracker()
        # v1.2 routing: the saved provider entry currently used by the brain.
        self.active_provider: dict[str, Any] | None = None

    # ------------------------------------------------------------ lifecycle
    def start(self) -> None:
        self._thread = threading.Thread(target=self._thread_main, name="opendive-engine", daemon=True)
        self._thread.start()

    def _thread_main(self) -> None:
        loop = asyncio.new_event_loop()
        self.loop = loop
        asyncio.set_event_loop(loop)
        try:
            loop.run_until_complete(self._boot())
            loop.run_forever()
        except Exception:
            self._emit_error("Engine crashed: " + traceback.format_exc(limit=4))
        finally:
            try:
                loop.run_until_complete(self._shutdown_async())
            except Exception:
                pass
            try:
                pending = [t for t in asyncio.all_tasks(loop) if not t.done()]
                for t in pending:
                    t.cancel()
                if pending:
                    loop.run_until_complete(asyncio.gather(*pending, return_exceptions=True))
                loop.run_until_complete(loop.shutdown_asyncgens())
            except Exception:
                pass
            loop.close()

    def stop(self) -> None:
        self._stopping = True
        loop = self.loop
        if loop and loop.is_running():
            loop.call_soon_threadsafe(loop.stop)
        if self._thread:
            self._thread.join(timeout=6.0)
        # Guarantee the brain and its children are gone even if the loop was slow.
        self._kill_proc()

    def _submit(self, coro) -> "asyncio.Future | None":
        loop = self.loop
        if loop and loop.is_running():
            return asyncio.run_coroutine_threadsafe(coro, loop)
        coro.close()
        return None

    # -------------------------------------------------------------- publisher
    def snapshot(self) -> dict[str, Any]:
        return {
            "status": self._status,
            "connected": self._connected,
            "label": self._label,
            "error": self._last_error,
            "session": self._session,
            "brain": self._brain_name,
            "port": self._port,
            "tasks": [self._tasks[k] for k in self._tasks],
            "live": dict(self._live),
            "mic": self.mic.snapshot(),
            "settings": self.settings,
            "brain_log": list(self._brain_log[-80:]),
            "capture_note": self._capture_note,
            "queue": self._queue_size,
            "connection": self.gateway.status(self.settings, self.active_provider, self._connected),
        }

    def add_listener(self, fn: Callable[[str, dict[str, Any]], None]) -> None:
        """Subscribe to every engine event (type, data). Called on the emitter's thread."""
        if fn not in self._listeners:
            self._listeners.append(fn)

    def _emit(self, _type: str, /, **data: Any) -> None:
        try:
            self.publish({"type": _type, "data": data})
        except Exception:
            pass
        for fn in list(self._listeners):
            try:
                fn(_type, data)
            except Exception:
                pass

    def _emit_error(self, text: str, code: str = "error") -> None:
        text = self.gateway.redact(text)
        self._last_error = text
        friendly = None
        if code in ("connection", "missing_key", "brain", "live"):
            friendly = self.gateway.note_error("connection" if code == "connection" else code, text,
                                               self.settings, self.active_provider)
        data: dict[str, Any] = {"code": code, "message": text}
        if friendly:
            data["default_connection"] = friendly
        self._emit("error", **data)

    def _emit_mic(self) -> None:
        self._emit("mic", **self.mic.snapshot())

    def _log(self, line: str) -> None:
        line = self.gateway.redact(line)
        with self._brain_log_lock:
            self._brain_log.append(line)
            if len(self._brain_log) > 400:
                del self._brain_log[: len(self._brain_log) - 400]
        self._emit("brain.log", line=line)

    # ------------------------------------------------------------- brain child
    def _brain_env(self) -> dict[str, str]:
        s = self.settings
        env = {k: v for k, v in os.environ.items()}
        # Only keys saved in the app reach the brain: strip inherited ones.
        for name in list(env):
            if name.upper().endswith("_API_KEY"):
                env.pop(name, None)
        for name, value in self.secrets.keys().items():
            env[name] = value
        vendor = s["provider"]
        env["OPENDIVE_PROVIDER"] = _spec(s)
        # v2.1 safety modes: Normal asks inline (Island) only for the short
        # high-risk list; Max never asks. Risk checks are local rules, so no
        # decision model is built and no extra model call is made.
        env["OPENDIVE_SAFETY_MODE"] = "max" if s.get("safety_mode") == "max" else "normal"
        env["OPENDIVE_DECIDER"] = "local"
        env["OPENDIVE_STT"] = s.get("stt") or "off"
        env["OPENDIVE_LIVE_PROVIDER"] = s.get("live_provider") or "gemini-live:gemini-live-1"
        env["OPENDIVE_RISK_CHECK"] = "off"
        try:
            env["OPENDIVE_ACTION_LOG"] = str(app_dir() / "action_log.jsonl")
        except Exception:
            pass
        env["OPENDIVE_APP_NOTES"] = "1" if s.get("app_notes", True) else "0"
        env["OPENDIVE_MAX_TURNS"] = str(int(s.get("max_turns") or 0))
        env["OPENDIVE_MAX_SECONDS"] = str(int(s.get("max_seconds") or 120))
        if s.get("stt_language"):
            env["OPENDIVE_STT_LANGUAGE"] = s["stt_language"]
        else:
            env.pop("OPENDIVE_STT_LANGUAGE", None)
        if s.get("pointer"):
            env["OPENDIVE_POINTER"] = s["pointer"]
        else:
            env.pop("OPENDIVE_POINTER", None)
        for vendor_id, url in (s.get("base_urls") or {}).items():
            env[f"OPENDIVE_{vendor_id.upper().replace('-', '_')}_BASE_URL"] = url
        active = self.active_provider
        if active:
            # A saved provider entry is the active route: its vendor, model, key
            # account and base URL win over the single-provider settings.
            vendor_id = str(active.get("vendor") or s["provider"])
            model = str(active.get("model") or "")
            env["OPENDIVE_PROVIDER"] = f"{vendor_id}:{model}" if model else vendor_id
            account = str(active.get("key_env") or "")
            key = self.secrets.get(account) if account else None
            if key:
                env_name = providers.key_env(vendor_id) or account
                env[env_name] = key
            base = str(active.get("base_url") or "")
            if base:
                env[f"OPENDIVE_{vendor_id.upper().replace('-', '_')}_BASE_URL"] = base
            if active.get("org"):
                env["OPENAI_ORG_ID"] = str(active["org"])
            if active.get("project"):
                env["OPENAI_PROJECT_ID"] = str(active["project"])
        # v2.5 default connection: the gateway injects the app key only when
        # the user has no key of their own and Gemini is the active provider.
        env.update(self.gateway.brain_env(s, self.active_provider))
        if self.gateway.mode(s, self.active_provider) == "default":
            env["OPENDIVE_PROVIDER"] = f"gemini:{self.gateway.model()}"
        env["OPENDIVE_OWNER_TOKEN"] = self._token
        env["OPENDIVE_EXIT_WITH_APP"] = "1"
        _ = vendor
        return env

    async def _launch_brain(self) -> None:
        self._token = secrets.token_hex(32)
        last_err = ""
        for _attempt in range(10):
            port = _free_port()
            args = [
                _python_exe(), "-I", "-B", "-m", "opendive.cli", "serve",
                "--host", "127.0.0.1", "--port", str(port),
            ]
            cmdline = subprocess.list2cmdline(args)
            creation = CREATE_NO_WINDOW if sys.platform == "win32" else 0
            try:
                proc = subprocess.Popen(
                    cmdline, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                    cwd=str(local_dir()), env=self._brain_env(), creationflags=creation,
                    close_fds=True,
                )
            except OSError as exc:
                raise RuntimeError(f"Cannot start the brain process: {exc}") from None
            self._proc = proc
            self._port = port
            job = JobObject()
            if job.assign(proc):
                self._job = job
            else:
                job.close()
            self._log(f"brain process started (pid {proc.pid}) on port {port}")
            threading.Thread(target=self._read_brain, args=(proc,), daemon=True, name="opendive-brain-log").start()
            deadline = time.monotonic() + 60.0
            while time.monotonic() < deadline:
                if proc.poll() is not None:
                    last_err = f"The brain stopped while starting (exit code {proc.returncode})."
                    break
                if await asyncio.to_thread(self._port_open, port):
                    return
                await asyncio.sleep(0.1)
            else:
                last_err = "The brain did not start listening within a minute."
            self._kill_proc()
            await asyncio.sleep(0.2)
        tail = "\n".join(self._brain_log[-12:])
        raise RuntimeError((last_err + ("\n" + tail if tail else "")).strip())

    def _read_brain(self, proc: subprocess.Popen) -> None:
        try:
            stream = proc.stdout
            if stream is None:
                return
            for raw in iter(stream.readline, b""):
                line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
                if line:
                    self._log(line)
        except Exception:
            pass

    @staticmethod
    def _port_open(port: int) -> bool:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.3):
                return True
        except OSError:
            return False

    def _kill_proc(self) -> None:
        proc, self._proc = self._proc, None
        if proc is None:
            return
        try:
            if proc.stdin:
                proc.stdin.close()
        except Exception:
            pass
        try:
            proc.terminate()
        except Exception:
            pass
        try:
            proc.wait(timeout=3.0)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass
        job, self._job = self._job, None
        if job is not None:
            job.close()  # kill-on-close: any process the brain started goes too

    # ------------------------------------------------------------ WS session
    async def _connect(self) -> None:
        import websockets

        assert self._port is not None
        url = f"ws://127.0.0.1:{self._port}/v1/session"
        self._ws = await websockets.connect(url, max_size=32 << 20, ping_interval=None, open_timeout=8)
        displays = await asyncio.to_thread(list_displays)
        s = self.settings
        mode = _effective_mode(s)
        self._in_private = (s.get("capture") == "app" and bool(s.get("target_app"))) or mode == "background"
        target = (s.get("target_app") or "").strip() or None
        nonce = secrets.token_hex(24)
        proof = _owner_proof(self._token, OWNER_APP_ROLE, nonce)
        expected = _owner_proof(self._token, OWNER_BRAIN_ROLE, nonce)
        create = {
            "client": CLIENT_NAME,
            "displays": [
                {"id": int(d.display_id), "width_pt": float(d.width_pt), "height_pt": float(d.height_pt),
                 "scale": 1.0, "origin": [float(d.x), float(d.y)]}
                for d in displays
            ] or [{"id": 1, "width_pt": 1920.0, "height_pt": 1080.0, "scale": 1.0, "origin": [0.0, 0.0]}],
            "modes": ["dry-run", "guide", "drive", "background"],
            "mode": mode,
            "input_backend": "dry-run" if mode in ("dry-run", "guide") else "sendinput",
            "target_app": target if self._in_private else None,
            "capabilities": ["live", "voice.out"],
            "drive_consent": bool(s.get("drive_consent")) if mode == "drive" else False,
            "capture": "app" if self._in_private else "screen",
            "confirmations": True,
            "platform": "windows",
            "app_notes": bool(s.get("app_notes", True)),
            "owner_nonce": nonce,
            "owner_proof": proof,
        }
        await self._send_event("session.create", create)
        deadline = time.monotonic() + 10.0
        while time.monotonic() < deadline:
            try:
                async with asyncio.timeout(max(0.1, deadline - time.monotonic())):
                    raw = await self._ws.recv()
            except TimeoutError:
                break
            if isinstance(raw, bytes):
                continue
            ev = json.loads(raw)
            if ev.get("type") != "session.created":
                continue
            data = ev.get("data") or {}
            got = data.get("owner_proof")
            if not isinstance(got, str) or not hmac.compare_digest(got, expected):
                raise RuntimeError("The program listening on the brain's port did not prove it is this app's Opendive brain.")
            self._session = ev.get("session") or data.get("session")
            self._brain_name = str(data.get("brain") or "")
            self._connected = True
            self._status = "connected"
            self._label = "Listening"
            self._last_error = None
            self.gateway.note_ok(self.settings, self.active_provider)
            self._emit(
                "connection", status="connected", session=self._session, mode=mode,
                provider=data.get("provider"), decider=data.get("decider"), stt=data.get("stt"),
                voice_local=bool(data.get("voice_local")),
            )
            self._recv_task = asyncio.create_task(self._recv_loop())
            self.mic.on_connection("connected")
            self._emit_mic()
            if self.mic.wanted and not self.mic.live_on:
                # The user had Live on: start it again on the new session.
                await self._send_event("live.start", {"provider": self.settings.get("live_provider"), "speak": bool(self.settings.get("voice_replies"))})
            return
        raise RuntimeError("No session.created from the brain.")

    async def _send_event(self, kind: str, data: dict[str, Any]) -> None:
        if self._ws is None:
            return
        self._event_id += 1
        payload = {"type": kind, "id": f"d_{self._event_id}", "session": self._session, "ts": self._now(), "data": data}
        await self._ws.send(json.dumps(payload))

    def _now(self) -> float:
        return round(time.monotonic() - self._t0, 6)

    async def _boot(self) -> None:
        self._status = "starting"
        self._emit("connection", status="starting")
        try:
            await self._launch_brain()
            await self._connect()
        except Exception as exc:
            self._status = "error"
            self._connected = False
            self._emit("connection", status="error", error=str(exc))
            self._emit_error(str(exc), code="brain")
            return
        self._start_monitor()
        self._executor = self._make_executor()
        asyncio.create_task(self._command_loop())
        asyncio.create_task(self._audio_loop())
        asyncio.create_task(self._state_loop())
        self._start_capture()
        self._apply_overlay_settings()
        self._emit_state()

    def _make_executor(self) -> Executor:
        mode = _effective_mode(self.settings)
        live = mode == "drive"
        if live and sys.platform == "win32":
            from ..act.windows import WindowsBackend

            backend = WindowsBackend()
        else:
            backend = DryRunBackend()
        return Executor(backend, _Clock(), self._killswitch, live=live)

    def _start_monitor(self) -> None:
        if self._monitor is not None or sys.platform != "win32":
            return
        loop = self.loop

        def on_user_input(kind: str, keycode: int | None, at: float) -> None:
            if loop is not None:
                loop.call_soon_threadsafe(lambda: asyncio.create_task(self._user_takeover()))

        def on_kill() -> None:
            if loop is not None:
                loop.call_soon_threadsafe(lambda: asyncio.create_task(self._stop_everything("esc")))

        monitor = UserInputMonitor(self._killswitch, on_user_input=on_user_input, on_kill=on_kill)
        monitor.start()
        if monitor.error:
            self._emit_error(monitor.error, code="hooks")
        else:
            self._monitor = monitor

    def _start_capture(self) -> None:
        self._capture_stop.clear()
        self._capture_thread = threading.Thread(target=self._capture_loop, name="opendive-desktop-capture", daemon=True)
        self._capture_thread.start()

    def _stop_capture(self) -> None:
        self._capture_stop.set()
        if self._capture_thread:
            self._capture_thread.join(timeout=2.0)
            self._capture_thread = None

    # -------------------------------------------------------------- capture
    def _capture_region(self) -> tuple[dict[str, Any], int] | None:
        """(mss monitor dict, display id) for the next frame, or None when no frame."""
        s = self.settings
        if self._in_private:
            target = (s.get("target_app") or "").strip()
            win = winutil.find_target_window(target)
            if win is None:
                self._capture_note = f"Waiting for a visible window of {target}"
                return None
            self._capture_note = None
            displays = list_displays()
            display_id = displays[0].display_id if displays else 1
            for d in displays:
                if d.x <= win.x < d.x + d.width_pt and d.y <= win.y < d.y + d.height_pt:
                    display_id = d.display_id
                    break
            if win.w < 8 or win.h < 8:
                return None
            return {"left": win.x, "top": win.y, "width": win.w, "height": win.h}, display_id
        self._capture_note = None
        wanted = int(s.get("display") or 0)
        displays = list_displays()
        if not displays:
            self._capture_note = "No active display"
            return None
        if wanted > 0:
            d = displays[min(wanted, len(displays)) - 1]
        else:
            cx, cy = cursor_position()
            d = next((x for x in displays if x.x <= cx < x.x + x.width_pt and x.y <= cy < x.y + x.height_pt), displays[0])
        return {"left": int(d.x), "top": int(d.y), "width": int(d.width_pt), "height": int(d.height_pt)}, int(d.display_id)

    def _capture_fps(self) -> float:
        """Adaptive frame rate (v2.1): 1 fps while idle or listening, up to
        4 fps while acting. ChangeGate drops unchanged frames, so a still
        screen is not re-sent."""
        peak = min(4.0, max(1.0, float(self.settings.get("fps") or 4)))
        busy = (
            self._queue_size > 0
            or self._label in ("Thinking", "Working")
            or (self._live_on and self.mic.wanted)
        )
        return peak if busy else 1.0

    def _capture_loop(self) -> None:
        import mss

        gate = ChangeGate(1.5, 1.0)
        sct = mss.mss()
        try:
            self._capture_loop_body(sct, gate)
        except Exception as exc:  # never leave capture silently dead
            self._capture_note = f"Capture stopped: {exc}"
            self._emit_capture_note()
        finally:
            try:
                sct.close()
            except Exception:
                pass

    def _capture_loop_body(self, sct, gate: ChangeGate) -> None:
        last_preview = 0.0
        while not self._capture_stop.is_set():
            started = time.monotonic()
            fps = self._capture_fps()
            try:
                if not self._connected or self._ws is None:
                    time.sleep(0.1)
                    continue
                region = self._capture_region()
                if region is None:
                    self._emit_capture_note()
                    time.sleep(0.3)
                    continue
                mon, display_id = region
                shot = sct.grab(mon)
                raw = getattr(shot, "raw", None) or shot.bgra
                img = Image.frombytes("RGB", shot.size, raw, "raw", "BGRX")
                max_edge = int(self.settings.get("max_edge") or 1280)
                scaled = downscale(img, max_edge)
                keep, changed, _score = gate.check(scaled, time.monotonic())
                if not keep:
                    time.sleep(max(0.0, 1.0 / fps - (time.monotonic() - started)))
                    continue
                jpeg = encode_jpeg(scaled, int(self.settings.get("jpeg_quality") or 70))
                seq = None
                if self.loop is not None and not self._capture_stop.is_set():
                    fut = asyncio.run_coroutine_threadsafe(
                        self._send_frame(scaled.width, scaled.height, jpeg, display_id, mon), self.loop
                    )
                    try:
                        seq = fut.result(timeout=2.0)
                    except Exception:
                        seq = None
                if seq is not None and time.monotonic() - last_preview > 1.0:
                    last_preview = time.monotonic()
                    try:
                        thumb = img.copy()
                        thumb.thumbnail((520, 360))
                        buf = io.BytesIO()
                        thumb.save(buf, format="JPEG", quality=55)
                        self._emit("preview", jpeg=base64.b64encode(buf.getvalue()).decode("ascii"))
                    except Exception:
                        pass
            except Exception as exc:
                self._capture_note = f"Capture: {exc}"
                self._emit_capture_note()
                time.sleep(0.5)
            elapsed = time.monotonic() - started
            self._capture_stop.wait(max(0.0, 1.0 / fps - elapsed))

    def _emit_capture_note(self) -> None:
        if self._capture_note:
            self._emit("capture_note", note=self._capture_note)

    async def _send_frame(self, width: int, height: int, jpeg: bytes, display_id: int, mon: dict[str, Any]) -> int | None:
        ws = self._ws
        if ws is None or not self._connected:
            return None
        self._seq += 1
        seq = self._seq
        captured = self._now()
        region = [mon["left"], mon["top"], mon["width"], mon["height"]]
        self._frames[seq] = {"size": [width, height], "region": region, "display": display_id}
        while len(self._frames) > 24:
            self._frames.pop(next(iter(self._frames)))
        self._latest_frame = self._frames[seq]
        header = HEADER.pack(1, captured, seq)
        await ws.send(header + jpeg)
        meta: dict[str, Any] = {
            "seq": seq, "width": width, "height": height, "display": display_id,
            "scale": round(width / max(1, mon["width"]), 4), "captured": captured,
        }
        if self._in_private:
            meta["region"] = region
        await self._send_event("media.frame.meta", meta)
        return seq

    # --------------------------------------------------------- receive events
    async def _recv_loop(self) -> None:
        ws = self._ws
        if ws is None:
            return
        try:
            async for msg in ws:
                if isinstance(msg, bytes):
                    if len(msg) >= HEADER.size:
                        kind, _ts, _seq = HEADER.unpack_from(msg)
                        if kind == 3:
                            self._emit_audio_out(msg[HEADER.size:])
                    continue
                ev = json.loads(msg)
                try:
                    await self._handle_event(ev)
                except Exception as exc:
                    self._log(f"event {ev.get('type')} failed: {exc}")
        except Exception as exc:
            if not self._stopping and not self._expect_close:
                self._connected = False
                self._status = "error"
                text = self.gateway.redact(f"Lost the brain connection: {exc}")
                self._last_error = text
                self.gateway.note_error("connection", text, self.settings, self.active_provider)
                self._emit("connection", status="error", error=text)
                self.mic.on_connection("error")
                self._emit_mic()
                self._emit_error(text, code="connection")
        finally:
            if not self._expect_close:
                self._connected = False

    async def _handle_event(self, ev: dict[str, Any]) -> None:
        kind = ev.get("type")
        d = ev.get("data") or {}
        if kind == "computer.label.updated":
            label = str(d.get("label") or "")
            self._label = label
            self._emit("label", label=label)
            if label in ("Paused", "Listening"):
                self._queue_size = 0
                self._release_held()
            if self.overlay is not None:
                self.overlay.set_working(label in ("Thinking", "Working"))
            self.mic.on_label(label)
            self._emit_mic()
            self._emit_state()
        elif kind == "computer.commands":
            for cmd in d.get("cmds") or []:
                if isinstance(cmd, dict) and "cmd_id" in cmd and "line" in cmd:
                    self._cmd_queue.put_nowait(cmd)
                    self._queue_size += 1
        elif kind == "computer.safety.started":
            target = d.get("target")
            if isinstance(target, dict) and self.overlay is not None:
                gx, gy = self._frame_to_global(d.get("frame_seq"), float(target.get("x", 0)), float(target.get("y", 0)))
                if gx is not None:
                    self.overlay.point_at(gx, gy, "", ttl=2.0)
            self._emit("activity", kind="gate", text="Checking the next step…")
        elif kind == "computer.safety.finished":
            if d.get("withdrawn") and self.overlay is not None:
                self.overlay.withdraw_point()
        elif kind == "confirm.request":
            await self._ask_confirm(d)
        elif kind == "approval.update":
            # Pending / approved / denied / expired permission state (v2.0).
            self._emit("approval", **{k: d.get(k) for k in (
                "id", "action_id", "summary", "route", "phrase", "state", "reason")})
        elif kind == "say":
            text = str(d.get("text") or "")
            if text:
                self._say(text)
        elif kind == "task.updated":
            tid = d.get("task_id")
            self._tasks[tid] = d
            self.mic.on_task(str(d.get("state") or ""))
            self._emit_mic()
            self._emit("tasks", tasks=[self._tasks[k] for k in self._tasks])
        elif kind == "error":
            code = str(d.get("code") or "error")
            message = self.gateway.redact(str(d.get("message") or ""))
            if code == "missing_key" or message.startswith("No key for"):
                message = "No API key is saved for this provider. Add it in Settings → AI Providers."
            self._emit_error(message, code=code)
            if self.overlay is not None and message:
                self.overlay.show_caption(message, kind="warning", ttl=5.0)
            if code in ("missing_key", "dry_run_only"):
                self._emit("needs_settings", code=code)
            if code == "live":
                self.mic.on_error(code, message)
                self._emit_mic()
        elif kind == "live.state":
            on = bool(d.get("on"))
            self._live = {"on": on, "provider": d.get("provider"), "fps": d.get("fps"), "error": d.get("error")}
            self._live_on = on
            self.mic.on_live(on, d.get("error"))
            self._emit_mic()
            if not on and self.mic.wanted and not d.get("error"):
                # The session closed on its own: keep the mic open and reconnect.
                asyncio.create_task(self._live_reconnect())
            self._emit("live", **self._live)
            if self.overlay is not None:
                if on:
                    self.overlay.show_caption("Live voice is on. Speak naturally.", kind="status", ttl=4.0)
                elif d.get("error"):
                    self.overlay.show_caption(f"Live stopped: {d['error']}", kind="warning", ttl=6.0)
                else:
                    self.overlay.show_caption("Live voice is off.", kind="status", ttl=3.0)
            if not on and d.get("error"):
                self._emit_error(str(d["error"]), code="live")
        elif kind == "live.transcript":
            role = str(d.get("role") or "agent")
            text = str(d.get("text") or "")
            final = bool(d.get("final"))
            self.mic.on_transcript(role, final)
            self._emit_mic()
            self._emit("transcript", role=role, text=text, final=final)
            if self.overlay is not None and text:
                self.overlay.show_caption(text, kind="user" if role == "user" else "agent", ttl=6.0 if final else 4.0)
        elif kind == "live.activity":
            self.mic.on_activity(str(d.get("who") or ""), bool(d.get("active")), bool(d.get("interrupted")))
            self._emit_mic()
            self._emit("live_activity", who=d.get("who"), active=bool(d.get("active")), interrupted=bool(d.get("interrupted")))
        elif kind == "ink.draw":
            self._handle_ink_draw(d)
        elif kind == "ax.query":
            await self._send_event("ax.result", {"query_id": d.get("query_id"), "app": None, "elements": []})

    def _say(self, text: str) -> None:
        if self.overlay is not None:
            self.overlay.show_caption(text, kind="agent", ttl=5.5)
        self._emit("say", text=text)

    def _frame_to_global(self, seq: Any, x: float, y: float) -> tuple[float | None, float | None]:
        mapping = self._frames.get(int(seq)) if isinstance(seq, (int, float)) else None
        if mapping is None:
            mapping = self._latest_frame
        if mapping is None:
            return None, None
        fw, fh = mapping["size"]
        rx, ry, rw, rh = mapping["region"]
        gx = rx + (min(max(x, 0), fw - 1) + 0.5) * rw / fw
        gy = ry + (min(max(y, 0), fh - 1) + 0.5) * rh / fh
        return gx, gy

    def _handle_ink_draw(self, d: dict[str, Any]) -> None:
        shape = str(d.get("shape") or "").lower()
        params = d.get("params") or {}
        if shape == "clear":
            if self.overlay is not None:
                self.overlay.clear_drawings()
            return
        if not self.settings.get("drawing", True):
            return
        seq = params.get("seq")
        conv: dict[str, Any] = {"shape": shape, "color": d.get("color"), "ttl_ms": d.get("ttl_ms")}
        if "x" in params and "y" in params:
            gx, gy = self._frame_to_global(seq, float(params["x"]), float(params["y"]))
            conv["x"], conv["y"] = gx, gy
        if "w" in params:
            m = self._frames.get(int(seq)) if isinstance(seq, (int, float)) else None
            m = m or self._latest_frame
            fw = m["size"][0] if m else params.get("w", 1)
            rw = m["region"][2] if m else fw
            conv["w"] = float(params["w"]) * rw / max(1, fw)
        if "h" in params:
            m = self._frames.get(int(seq)) if isinstance(seq, (int, float)) else None
            m = m or self._latest_frame
            fh = m["size"][1] if m else params.get("h", 1)
            rh = m["region"][3] if m else fh
            conv["h"] = float(params["h"]) * rh / max(1, fh)
        if "r" in params:
            m = self._frames.get(int(seq)) if isinstance(seq, (int, float)) else None
            m = m or self._latest_frame
            conv["r"] = float(params["r"]) * (m["region"][2] / max(1, m["size"][0])) if m else params["r"]
        if "text" in params:
            conv["text"] = params["text"]
        if "label" in params:
            conv["label"] = params["label"]
        if self.overlay is not None and conv.get("x") is not None:
            self.overlay.draw(conv)

    # ------------------------------------------------------------- confirmations
    async def _ask_confirm(self, d: dict[str, Any]) -> None:
        """Inline, non-blocking confirmation (v2.1).

        Shown on the Island, never as a modal dialog: the main window is not
        raised or flashed and focus stays on whatever app the user is using.
        Unanswered after 8 seconds it counts as No.
        """
        confirm_id = str(d.get("confirm_id"))
        summary = str(d.get("summary") or "Continue? Say or tap Yes")
        countdown = float(d.get("countdown_s") or 8)
        fut: asyncio.Future = asyncio.get_running_loop().create_future()
        self._confirm_future = fut  # type: ignore[attr-defined]
        self._pending_confirm = (confirm_id, fut)  # type: ignore[attr-defined]
        self._emit(
            "confirm", confirm_id=confirm_id, summary=summary, countdown_s=countdown,
            route=d.get("route") or "inline", phrase=d.get("phrase") or "",
            reason=d.get("reason") or "",
        )
        if self.overlay is not None:
            self.overlay.show_caption(summary, kind="status", ttl=countdown)
        try:
            async with asyncio.timeout(countdown + 1.5):
                approved = bool(await fut)
        except TimeoutError:
            approved = False
        except Exception:
            approved = False
        finally:
            self._pending_confirm = None  # type: ignore[attr-defined]
        await self._send_event("confirm.reply", {"confirm_id": confirm_id, "approved": approved})
        self._emit("confirm_closed", confirm_id=confirm_id, approved=approved)
        if self.overlay is not None:
            try:
                self.overlay.clear_captions()
            except Exception:
                pass

    def confirm(self, confirm_id: str, approved: bool) -> None:
        loop = self.loop
        if loop is None:
            return

        def resolve() -> None:
            pending = getattr(self, "_pending_confirm", None)
            if pending and pending[0] == confirm_id and not pending[1].done():
                pending[1].set_result(bool(approved))

        loop.call_soon_threadsafe(resolve)

    def answer_pending_confirm(self, approved: bool) -> None:
        """Answer the open inline confirmation (Island Yes button or spoken Yes)."""
        pending = getattr(self, "_pending_confirm", None)
        if pending:
            self.confirm(str(pending[0]), bool(approved))

    # ------------------------------------------------------------- user events
    async def _user_takeover(self) -> None:
        mode = _effective_mode(self.settings)
        if mode in ("background", "guide"):
            return
        if self._queue_size == 0 and not self._held_has_work():
            return
        await self._interrupt("user-input")

    async def _interrupt(self, scope: str) -> None:
        cmd_ids, self._queue_size = self._drain_queue_ids(), 0
        released = self._release_held()
        if self.overlay is not None:
            self.overlay.show_caption("You took control." if scope == "user-input" else "Stopped.", kind="status", ttl=2.5)
        try:
            await self._send_event("computer.input.nack", {"scope": scope, "cmd_ids": cmd_ids, "released": released})
        except Exception:
            pass
        self._emit("activity", kind="stop", text="You took control" if scope == "user-input" else ("Stopped with Esc twice" if scope == "escape" else "Stopped by user"))
        self._emit_state()

    async def _stop_everything(self, reason: str = "button") -> None:
        # In Live Voice Mode, the Stop button interrupts the current task and
        # the agent's voice but keeps the live session and microphone open.
        # "escape" (Esc twice, the kill switch) stops everything: actions,
        # voice and running tasks. Works the same in Normal and Max mode.
        esc = reason == "esc"
        live = self.mic.live_on or self.mic.wanted
        scope = "escape" if (esc or not live) else "button"
        self._ptt_active = False
        # An open inline confirmation is answered No; nothing runs after Esc.
        pending = getattr(self, "_pending_confirm", None)
        if pending and not pending[1].done():
            pending[1].set_result(False)
        self._emit("stop", reason="escape" if esc else "button")
        if self.overlay is not None:
            self.overlay.show_caption("Stopped.", kind="status", ttl=2.5)
        try:
            await self._interrupt(scope)
        finally:
            # Re-arm: the desktop app stays usable for the next task.
            self._killswitch.reset()
        if live:
            if esc:
                # The kill switch also ends Live voice and closes the mic.
                self.mic.live_requested(False)
            else:
                self.mic.on_activity("agent", False, interrupted=True)
            self._emit_mic()
        self._label = "Paused"
        if not esc:
            self._emit("label", label="Paused")

    def _drain_queue_ids(self) -> list[str]:
        ids: list[str] = []
        while True:
            try:
                cmd = self._cmd_queue.get_nowait()
            except asyncio.QueueEmpty:
                break
            ids.append(str(cmd.get("cmd_id")))
        return ids

    def _held_has_work(self) -> bool:
        ex = self._executor
        if ex is None:
            return False
        return bool(ex.held.keys or ex.held.button)

    def _release_held(self) -> list[str]:
        ex = self._executor
        if ex is None:
            return []
        released: list[str] = list(ex.held.keys)
        if ex.held.button:
            released.append(f"mouse_{ex.held.button}")
        try:
            ex.release_all()
        except Exception:
            pass
        return released

    # ----------------------------------------------------------- command queue
    async def _command_loop(self) -> None:
        while not self._stopping:
            try:
                async with asyncio.timeout(0.5):
                    cmd = await self._cmd_queue.get()
            except TimeoutError:
                continue
            except asyncio.CancelledError:
                return
            self._queue_size = max(0, self._queue_size - 1)
            result = await self._execute(cmd)
            try:
                await self._send_event("computer.command.results", {"results": [result]})
            except Exception:
                pass

    async def _execute(self, wire: dict[str, Any]) -> dict[str, Any]:
        cmd_id = str(wire.get("cmd_id") or "")
        line = str(wire.get("line") or "")
        at = self._now()
        mode = _effective_mode(self.settings)
        self._emit("activity", kind="command", text=line, mode=mode)
        mapping = self._mapping_for(wire)
        parse_frame = Frame(jpeg=b"", width=mapping["size"][0], height=mapping["size"][1], t=0.0,
                            display=DisplayGeometry(mapping["display"], *mapping["region"], scale=1.0))
        parsed = parse_line(line, width=mapping["size"][0], height=mapping["size"][1])
        if parsed is None:
            return {"cmd_id": cmd_id, "ok": False, "at": at, "error": "bad_command: unknown line"}
        if isinstance(parsed, Rejected):
            return {"cmd_id": cmd_id, "ok": False, "at": at, "error": f"bad_command: {parsed.reason}"}
        cmd: Command = parsed
        caption = describe_line(cmd)
        if self.overlay is not None and self.settings.get("captions", True):
            self.overlay.show_caption(caption, kind="status", ttl=4.0)
        # Drawings and points never post input.
        if cmd.verb in ALL_DRAW_VERBS or cmd.verb in {"point_at", "inspect"}:
            error = self._draw_command(cmd, wire, mapping, parse_frame)
            if error:
                return {"cmd_id": cmd_id, "ok": False, "at": at, "error": error}
            return {"cmd_id": cmd_id, "ok": True, "at": self._now(), "observed": {"via": "overlay"}}
        if cmd.verb == "wait":
            await asyncio.sleep(min(10.0, float(cmd.args.get("ms", 0)) / 1000.0))
            return {"cmd_id": cmd_id, "ok": True, "at": self._now(), "observed": {"via": "noop"}}
        if cmd.verb == "open":
            return await self._open_command(cmd, cmd_id, mode)
        if cmd.verb == "copy":
            return self._copy_command(cmd, wire, cmd_id, mode)
        if mode == "guide":
            return {"cmd_id": cmd_id, "ok": False, "at": at, "error": "bad_command: Guide mode never acts"}
        if mode == "background":
            return {"cmd_id": cmd_id, "ok": False, "at": at, "error": "background_focus: Background mode is not available in this client"}
        if cmd.verb == "release" and cmd.args.get("key") == "all":
            if mode == "dry-run":
                return {"cmd_id": cmd_id, "ok": True, "at": at, "observed": {"via": "dry-run", "planned": ["release all"]}}
            released = self._release_held()
            return {"cmd_id": cmd_id, "ok": True, "at": self._now(), "observed": {"via": "hid-events", "released": released}}
        ex = self._executor
        if ex is None:
            return {"cmd_id": cmd_id, "ok": False, "at": at, "error": "bad_command: engine not ready"}
        if mode == "drive" and self._in_private:
            refusal = self._check_private_target()
            if refusal:
                return {"cmd_id": cmd_id, "ok": False, "at": at, "error": refusal}
        # Show the planned target before acting (dry-run and guide).
        if mode != "drive" and self.overlay is not None and cmd.verb in {"click", "double", "move", "drag", "scroll"}:
            a = cmd.args
            tx = a.get("x", a.get("x1"))
            ty = a.get("y", a.get("y1"))
            if tx is not None and ty is not None:
                from ..act.mapping import Mapping

                gx, gy = Mapping.for_frame(parse_frame).to_global(float(tx), float(ty))
                self.overlay.point_at(gx, gy, "", ttl=2.0)
        try:
            res = await ex.execute(cmd, parse_frame)
        except Exception as exc:
            self._release_held()
            return {"cmd_id": cmd_id, "ok": False, "at": self._now(), "error": f"bad_command: {exc}"}
        if os.environ.get("OPENDIVE_DESKTOP_DEBUG"):
            self._log(f"debug exec {line!r} mode={mode} size={mapping['size']} region={mapping['region']} frame_seq={wire.get('frame_seq')} seq={wire.get('seq')} live={ex.live} err={res.error} evs={[(ev.kind, ev.x, ev.y) for ev in res.events][:6]}")
        if res.error:
            self._release_held()
            return {"cmd_id": cmd_id, "ok": False, "at": self._now(), "error": res.error}
        if mode == "dry-run":
            planned = [ev.describe() for ev in res.events]
            return {"cmd_id": cmd_id, "ok": True, "at": self._now(), "observed": {"via": "dry-run", "planned": planned}}
        # Real input ran: show a click pulse at the real click point.
        if self.overlay is not None and cmd.verb in {"click", "double"}:
            a = cmd.args
            tx, ty = a.get("x"), a.get("y")
            if tx is not None and ty is not None:
                from ..act.mapping import Mapping

                gx, gy = Mapping.for_frame(parse_frame).to_global(float(tx), float(ty))
                self.overlay.click_pulse(gx, gy, "ai")
        return {"cmd_id": cmd_id, "ok": True, "at": self._now(), "observed": {"via": "hid-events"}}

    def _check_private_target(self) -> str | None:
        target = (self.settings.get("target_app") or "").strip().lower()
        if target.endswith(".exe"):
            target = target[:-4]
        fg = winutil.foreground_app().lower()
        fg = fg[:-4] if fg.endswith(".exe") else fg
        if fg != target:
            return "off_target_window"
        return None

    def _mapping_for(self, wire: dict[str, Any]) -> dict[str, Any]:
        seq = wire.get("frame_seq", wire.get("seq"))
        if isinstance(seq, (int, float)) and int(seq) in self._frames:
            return self._frames[int(seq)]
        if self._latest_frame is not None:
            return self._latest_frame
        displays = list_displays()
        d = displays[0] if displays else None
        if d is not None:
            region = [int(d.x), int(d.y), int(d.width_pt), int(d.height_pt)]
            size = [int(d.width_pt), int(d.height_pt)]
            display_id = int(d.display_id)
        else:
            region, size, display_id = [0, 0, 1920, 1080], [1920, 1080], 1
        return {"size": size, "region": region, "display": display_id}

    async def _open_command(self, cmd: Command, cmd_id: str, mode: str) -> dict[str, Any]:
        text = str(cmd.args.get("text") or "")
        if self._in_private:
            return {"cmd_id": cmd_id, "ok": False, "at": self._now(), "error": "off_target_app"}
        if mode == "dry-run":
            return {"cmd_id": cmd_id, "ok": True, "at": self._now(), "observed": {"via": "dry-run", "planned": [f"open {text}"]}}
        if mode == "guide":
            return {"cmd_id": cmd_id, "ok": False, "at": self._now(), "error": "bad_command: Guide mode never acts"}
        error = await asyncio.to_thread(winutil.open_target, text)
        if error:
            return {"cmd_id": cmd_id, "ok": False, "at": self._now(), "error": error}
        return {"cmd_id": cmd_id, "ok": True, "at": self._now(), "observed": {"via": "launch", "opened_app": text}}

    def _copy_command(self, cmd: Command, wire: dict[str, Any], cmd_id: str, mode: str) -> dict[str, Any]:
        image = wire.get("image")
        if mode == "dry-run":
            return {"cmd_id": cmd_id, "ok": True, "at": self._now(), "observed": {"via": "dry-run", "planned": ["copy"]}}
        if mode == "guide":
            return {"cmd_id": cmd_id, "ok": False, "at": self._now(), "error": "bad_command: Guide mode never acts"}
        if not isinstance(image, dict) or not image.get("png"):
            return {"cmd_id": cmd_id, "ok": False, "at": self._now(), "error": "bad_command: nothing to copy"}
        ok = winutil.set_clipboard_png(str(image["png"]))
        if not ok:
            return {"cmd_id": cmd_id, "ok": False, "at": self._now(), "error": "clipboard_failed"}
        return {"cmd_id": cmd_id, "ok": True, "at": self._now(), "observed": {"via": "clipboard"}}

    # ---------------------------------------------------------------- drawings
    def _draw_command(self, cmd: Command, wire: dict[str, Any], mapping: dict[str, Any], frame: Frame) -> str | None:
        from ..act.mapping import Mapping

        if cmd.verb == "point_at":
            tx, ty = cmd.args.get("x"), cmd.args.get("y")
            gx, gy = Mapping.for_frame(frame).to_global(float(tx), float(ty))
            if self.overlay is not None:
                self.overlay.point_at(gx, gy, str(cmd.args.get("label") or ""), ttl=3.0)
            return None
        if cmd.verb == "inspect":
            if self.overlay is not None:
                self._draw_shape_from_cmd(cmd, mapping, frame)
            return None
        if self.overlay is None or not self.settings.get("drawing", True):
            return None
        if cmd.verb == "clear":
            self.overlay.clear_drawings()
            return None
        self._draw_shape_from_cmd(cmd, mapping, frame)
        return None

    def _draw_shape_from_cmd(self, cmd: Command, mapping: dict[str, Any], frame: Frame) -> None:
        assert self.overlay is not None
        from ..act.mapping import Mapping

        m = Mapping.for_frame(frame)
        a = cmd.args
        v = cmd.verb
        if "el" in a:
            return  # element-anchored drawings need the accessibility table

        def g(x: float, y: float) -> tuple[float, float]:
            return m.to_global(float(x), float(y))

        sx = m.width_pt / m.shot_w
        sy = m.height_pt / m.shot_h
        color = a.get("color")
        keep = bool(a.get("keep"))
        ttl_ms = 0 if keep else 6000
        ident = a.get("id")
        shape: dict[str, Any] = {"color": color, "keep": keep, "ttl_ms": ttl_ms}
        if ident:
            shape["id"] = ident
        if v in ("box", "highlight"):
            gx, gy = g(a["x"], a["y"])
            shape.update(shape="highlight" if v == "highlight" else "box",
                         x=gx - 0.5 * sx, y=gy - 0.5 * sy,
                         w=float(a.get("w", 0)) * sx, h=float(a.get("h", 0)) * sy)
            if not color:
                shape["color"] = "yellow" if v == "highlight" else "indigo"
        elif v in ("circle", "ellipse"):
            gx, gy = g(a["x"], a["y"])
            shape.update(shape="circle" if v == "circle" else "ellipse", x=gx, y=gy)
            if v == "circle":
                shape["r"] = float(a.get("r", 30)) * (sx + sy) / 2
            else:
                shape.update(w=float(a.get("w", 0)) * sx, h=float(a.get("h", 0)) * sy)
        elif v in ("line", "arrow"):
            x1, y1 = g(a["x1"], a["y1"])
            x2, y2 = g(a["x2"], a["y2"])
            shape.update(shape=v, x1=x1, y1=y1, x2=x2, y2=y2, straight=bool(a.get("straight")))
            if v == "arrow" and not color:
                shape["color"] = "teal"
        elif v == "stroke":
            pts = [g(px, py) for px, py in a.get("pts", [])]
            shape.update(shape="stroke", pts=pts)
        elif v in ("pen", "marker"):
            pts = []
            px, py = float(a["x"]), float(a["y"])
            gx, gy = g(px, py)
            pts.append((gx, gy))
            for dx, dy in a.get("moves", []):
                px += float(dx)
                py += float(dy)
                pts.append(g(px, py))
            shape.update(shape=v, pts=pts)
        elif v == "step":
            gx, gy = g(a["x"], a["y"])
            shape.update(shape="step", x=gx, y=gy, n=str(a.get("n", "1")))
        elif v in ("label", "text", "card", "answer"):
            text = str(a.get("text") or a.get("label") or "")
            if "x" in a and "y" in a:
                gx, gy = g(a["x"], a["y"])
            else:
                cx, cy = cursor_position()
                gx, gy = cx + 24, cy + 26
            shape.update(shape=v, x=gx, y=gy, text=text)
            if not color:
                shape["color"] = "indigo"
        elif v == "erase":
            if a.get("id"):
                shape = {"erase": a["id"]}
            else:
                gx, gy = g(a["x"], a["y"])
                shape.update(shape="erase", x=gx - 0.5 * sx, y=gy - 0.5 * sy,
                             w=float(a.get("w", 0)) * sx, h=float(a.get("h", 0)) * sy)
        else:
            return
        if a.get("label") and "label" not in shape:
            shape["label"] = str(a["label"])
        if "text" in shape and a.get("label") and v in ("card", "answer"):
            shape["label"] = str(a["label"])
        if a.get("width"):
            shape["width"] = int(a["width"])
        self.overlay.draw(shape)

    # ------------------------------------------------------------------- state
    async def _state_loop(self) -> None:
        while not self._stopping:
            if self.mic.tick():
                self._emit_mic()
            if not self._connected:
                await asyncio.sleep(0.3)
                continue
            try:
                cx, cy = cursor_position()
                held: list[str] = []
                ex = self._executor
                if ex is not None and ex.held.keys:
                    held.extend(ex.held.keys)
                if ex is not None and ex.held.button:
                    held.append(f"mouse_{ex.held.button}")
                state: dict[str, Any] = {
                    "held": held,
                    "pointer": {"x": cx, "y": cy},
                    "frontmost_app": self._frontmost_for_wire(),
                }
                if _effective_mode(self.settings) == "drive":
                    state["drive_consent"] = bool(self.settings.get("drive_consent"))
                await self._send_event("client.state", state)
            except Exception:
                pass
            await asyncio.sleep(0.5)

    def _frontmost_for_wire(self) -> str | None:
        fg = winutil.foreground_app()
        if not fg:
            return None
        name = fg[:-4] if fg.lower().endswith(".exe") else fg
        if self._in_private:
            target = (self.settings.get("target_app") or "").strip().lower()
            if target.endswith(".exe"):
                target = target[:-4]
            return name if name.lower() == target else None
        # Never send our own app as the front app.
        try:
            own = Path(sys.executable).stem.lower()
            if name.lower() in {own, "opendive", "opendive-windows", "opendive-desktop"}:
                return None
        except Exception:
            pass
        return name

    # ------------------------------------------------------------------- audio
    def _emit_audio_out(self, pcm: bytes) -> None:
        pub = self.audio_publish
        if pub is not None and pcm:
            pub(pcm)

    async def _audio_loop(self) -> None:
        while not self._stopping:
            try:
                async with asyncio.timeout(0.5):
                    pcm = await self._audio_q.get()
            except TimeoutError:
                continue
            except asyncio.CancelledError:
                return
            if not self._connected or self._ws is None:
                continue
            if not (self._live_on or self._ptt_active):
                continue
            try:
                header = HEADER.pack(2, self._now(), self._event_id)
                self._event_id += 1
                await self._ws.send(header + pcm)
            except Exception:
                pass

    def audio_in(self, pcm: bytes) -> None:
        """A chunk of PCM16 mono 24 kHz audio from the UI microphone."""
        loop = self.loop
        if loop is None or not pcm:
            return

        def put() -> None:
            if self._audio_q.full():
                try:
                    self._audio_q.get_nowait()
                except Exception:
                    pass
            self._audio_q.put_nowait(pcm)

        loop.call_soon_threadsafe(put)

    # -------------------------------------------------------------- UI actions
    def submit_text(self, text: str) -> None:
        text = str(text or "").strip()
        if not text:
            return
        self._emit("input", text=text)

        async def run() -> None:
            if not self._connected:
                self._emit_error("Not connected to the brain yet.", code="connection")
                return
            await self._send_event("input.text.append", {"text": text})

        self._submit(run())

    def push_to_talk(self, active: bool) -> None:
        self._emit("ptt", active=bool(active))

        async def run() -> None:
            self._ptt_active = bool(active)
            if not active and self._connected:
                try:
                    await self._send_event("input.audio.end", {})
                except Exception as exc:
                    self._emit_error(f"Could not end the recording: {exc}", code="audio")

        self._submit(run())

    def set_live(self, on: bool) -> None:
        """Turn Live Voice Mode on or off (the user's explicit mic ON/OFF)."""
        self.mic.live_requested(bool(on))
        self._emit_mic()

        async def run() -> None:
            if not self._connected:
                if on:
                    self.mic.on_error("live", "Not connected to the brain yet.")
                    self._emit_mic()
                return
            if on:
                await self._send_event("live.start", {"provider": self.settings.get("live_provider"), "speak": bool(self.settings.get("voice_replies"))})
            else:
                await self._send_event("live.stop", {})

        self._submit(run())

    def mic_error(self, message: str) -> None:
        """The microphone failed in the UI (permission, device unplugged): close Live honestly."""
        was_live = self.mic.live_on
        self.mic.on_mic_error(str(message or "Microphone unavailable"))
        self._emit_mic()
        if was_live:
            async def run() -> None:
                if self._connected:
                    try:
                        await self._send_event("live.stop", {})
                    except Exception:
                        pass

            self._submit(run())

    async def _live_reconnect(self) -> None:
        """The live session closed without an error: start it again while the
        user still wants Live on. Gives up after three tries and reports ERROR."""
        for delay in (1.0, 2.0, 4.0):
            await asyncio.sleep(delay)
            if self._stopping or not self.mic.wanted or self.mic.live_on:
                return
            if not self._connected or self._ws is None:
                continue
            try:
                await self._send_event("live.start", {"provider": self.settings.get("live_provider"), "speak": bool(self.settings.get("voice_replies"))})
            except Exception:
                continue
            for _ in range(30):
                await asyncio.sleep(0.1)
                if self.mic.live_on or not self.mic.wanted or self._stopping:
                    return
        if self.mic.wanted and not self.mic.live_on:
            self.mic.on_mic_error("Voice session could not reconnect")
            self._emit_mic()

    def stop_now(self) -> None:
        self._emit("stop", reason="button")
        self._submit(self._stop_everything("button"))

    def task_action(self, op: str, task_id: Any) -> None:
        async def run() -> None:
            if op in ("activate", "dismiss", "finish") and self._connected:
                await self._send_event(f"task.{op}", {"task_id": task_id})

        self._submit(run())

    def request_state(self) -> dict[str, Any]:
        return self.snapshot()

    # ---------------------------------------------------- settings application
    def update_settings(self, new_settings: dict[str, Any], *, brain_changed: bool = False) -> None:
        old = self.settings
        self.settings = new_settings
        self._apply_overlay_settings()
        try:
            self.on_settings_changed()
        except Exception:
            pass
        if brain_changed:
            self._submit(self._restart())
        elif self._brain_reconnect_needed(old, new_settings):
            self._submit(self._reconnect())
        else:
            self._submit(self._push_session_flags())

    @staticmethod
    def _brain_reconnect_needed(old: dict[str, Any], new: dict[str, Any]) -> bool:
        keys = ("mode", "capture", "target_app", "app_notes", "display")
        return any(old.get(k) != new.get(k) for k in keys)

    async def _push_session_flags(self) -> None:
        # confirmations can only be set in session.create; reconnect when it changes.
        if self._connected and self._ws is not None:
            try:
                await self._send_event("client.state", {
                    "held": self._held, "pointer": {"x": cursor_position()[0], "y": cursor_position()[1]},
                    "frontmost_app": self._frontmost_for_wire(),
                    "drive_consent": bool(self.settings.get("drive_consent")) if _effective_mode(self.settings) == "drive" else False,
                })
            except Exception:
                pass

    async def _close_ws(self) -> None:
        self._expect_close = True
        self._connected = False
        if self._ws is not None:
            try:
                await self._ws.close()
            except Exception:
                pass
            self._ws = None
        if self._recv_task is not None and not self._recv_task.done():
            self._recv_task.cancel()
            try:
                await self._recv_task
            except (asyncio.CancelledError, Exception):
                pass
        self._recv_task = None
        self._expect_close = False

    async def _reconnect(self) -> None:
        self._stop_capture()
        await self._close_ws()
        self._drain_queue_ids()
        self._queue_size = 0
        self._frames.clear()
        self._latest_frame = None
        self._executor = self._make_executor()
        try:
            await self._connect()
        except Exception as exc:
            self._status = "error"
            self._emit("connection", status="error", error=str(exc))
            self._emit_error(str(exc), code="brain")
            return
        self._emit_state()
        self._start_capture()

    async def _restart(self) -> None:
        """Stop the brain and start it again with new model/keys/settings."""
        self._stop_capture()
        await self._close_ws()
        self._drain_queue_ids()
        self._queue_size = 0
        self._kill_proc()
        self._status = "starting"
        self._emit("connection", status="starting")
        try:
            await self._launch_brain()
            await self._connect()
        except Exception as exc:
            self._status = "error"
            self._emit("connection", status="error", error=str(exc))
            self._emit_error(str(exc), code="brain")
            return
        self._executor = self._make_executor()
        self._emit_state()
        self._start_capture()

    def _apply_overlay_settings(self) -> None:
        ov = self.overlay
        if ov is None:
            return
        s = self.settings
        ov.set_enabled(bool(s.get("overlay", True)))
        ov.set_follow(bool(s.get("follow_cursor", True)))
        ov.set_speed(str(s.get("cursor_speed") or "normal"))
        ov.set_captions(bool(s.get("captions", True)))
        ov.set_intensity(float(s.get("overlay_intensity", 0.85)))
        ov.set_highlight(str(s.get("cursor_highlight") or "off") != "off")

    def _emit_state(self) -> None:
        self._emit("state", **{k: v for k, v in self.snapshot().items() if k not in ("brain_log",)})

    async def _shutdown_async(self) -> None:
        self._stop_capture()
        if self._monitor is not None:
            try:
                self._monitor.stop()
            except Exception:
                pass
            self._monitor = None
        try:
            self._release_held()
        except Exception:
            pass
        await self._close_ws()
        self._kill_proc()


class _Clock:
    """Session clock for the Executor: monotonic seconds from engine start."""

    def __init__(self) -> None:
        self._t0 = time.monotonic()

    def now(self) -> float:
        return time.monotonic() - self._t0
