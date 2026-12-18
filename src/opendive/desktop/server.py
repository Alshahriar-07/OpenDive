"""Local UI server for Opendive Desktop: JSON API, WebSocket relay, static UI.

Listens on 127.0.0.1 on a random port with a per-launch token. The native
window loads this address; no remote code or content is ever loaded.
"""

from __future__ import annotations

import asyncio
import json
import secrets
import socket
import threading
import time
from pathlib import Path
from typing import Any, Callable

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Route, WebSocketRoute
from starlette.websockets import WebSocket, WebSocketDisconnect

from .. import __version__
from ..capture.displays import list_displays
from . import providers, winutil
from .engine import Engine
from .paths import app_dir
from .providers_store import Entry, ProviderLibrary
from .router import ProviderRouter, classify_failure, probe_entry, retry_after_seconds, should_fallback
from .settings import DEFAULTS

WEB_DIR = Path(__file__).resolve().parent / "web"
BRAIN_KEYS = (
    "provider", "model", "decider", "stt", "stt_language", "live_provider", "base_urls",
    "safety_check", "max_turns", "max_seconds", "pointer", "app_notes",
)
MEDIA_TYPES = {
    ".html": "text/html; charset=utf-8", ".js": "application/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8", ".svg": "image/svg+xml", ".png": "image/png",
    ".woff2": "font/woff2", ".ico": "image/x-icon", ".json": "application/json",
}


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _json_error(message: str, status: int = 400) -> JSONResponse:
    return JSONResponse({"ok": False, "error": message}, status_code=status)


class DesktopServer:
    def __init__(self, engine: Engine, overlay, apply_hotkeys: Callable[[], None] | None = None,
                 scheduler=None, chat=None, mcp=None, island=None) -> None:
        self.engine = engine
        self.overlay = overlay
        self.apply_hotkeys = apply_hotkeys or (lambda: None)
        self.scheduler = scheduler
        self.chat = chat
        self.mcp = mcp
        self.island = island
        self.token = secrets.token_hex(24)
        self.port = _free_port()
        self._clients: list[tuple[asyncio.AbstractEventLoop, asyncio.Queue]] = []
        self._clients_lock = threading.Lock()
        self.tested: dict[str, dict[str, Any]] = {}
        # v1.2 saved provider library + routing (Primary and ordered fallbacks).
        self.library = ProviderLibrary(app_dir() / "providers.json", engine.secrets)
        self.router = ProviderRouter(self.library)
        self._last_user_text: str | None = None
        self._pending_resubmit: str | None = None
        self._route_restart = False
        self._failover_lock = threading.Lock()
        self.library.migrate(engine.settings)
        self._apply_active_provider(self.library.primary())
        self._uvicorn = None
        self._thread: threading.Thread | None = None
        engine.publish = self.publish
        engine.audio_publish = self.publish_audio
        self.app = self._build_app()

    # ------------------------------------------------------------ lifecycle
    def start(self) -> None:
        import uvicorn

        config = uvicorn.Config(
            self.app, host="127.0.0.1", port=self.port, log_level="warning", access_log=False,
            ws_ping_interval=30, ws_ping_timeout=30,
        )
        self._uvicorn = uvicorn.Server(config)
        self._uvicorn.install_signal_handlers = lambda: None  # type: ignore[assignment]
        self._thread = threading.Thread(target=self._uvicorn.run, name="opendive-ui-server", daemon=True)
        self._thread.start()
        deadline = time.monotonic() + 10.0
        while time.monotonic() < deadline:
            if getattr(self._uvicorn, "started", False):
                break
            time.sleep(0.05)

    def stop(self) -> None:
        if self._uvicorn is not None:
            self._uvicorn.should_exit = True
        if self._thread is not None:
            self._thread.join(timeout=4.0)

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}/?token={self.token}"

    # ------------------------------------------------------------- broadcast
    def publish(self, event: dict[str, Any]) -> None:
        payload = ("json", event)
        with self._clients_lock:
            clients = list(self._clients)
        for loop, q in clients:
            try:
                loop.call_soon_threadsafe(q.put_nowait, payload)
            except Exception:
                pass

    def publish_audio(self, pcm: bytes) -> None:
        payload = ("bytes", pcm)
        with self._clients_lock:
            clients = list(self._clients)
        for loop, q in clients:
            try:
                loop.call_soon_threadsafe(q.put_nowait, payload)
            except Exception:
                pass

    def _snapshot_full(self) -> dict[str, Any]:
        snap = self.engine.snapshot()
        snap.update(
            providers=providers.provider_list(),
            stt_choices=list(providers.STT_CHOICES),
            live_choices=list(providers.LIVE_CHOICES),
            safety_models=list(providers.SAFETY_MODELS),
            keys_saved=self.engine.secrets.names(),
            tested=dict(self.tested),
            displays=[{"id": d.display_id, "width": d.width_pt, "height": d.height_pt, "x": d.x, "y": d.y, "main": d.is_main} for d in list_displays()],
            windows=winutil.windows_payload(),
            hotkey_notes=list(self.overlay.hotkey_notes) if self.overlay is not None else [],
            overlay_error=(self.overlay.error if self.overlay is not None else None),
            version=__version__,
            app_dir=str(app_dir()),
            python=__import__("sys").executable,
            workflows=self.scheduler.list() if self.scheduler is not None else [],
            workflow_runs=self.scheduler.history(None, 40) if self.scheduler is not None else [],
            chat=self.chat.list(300) if self.chat is not None else [],
            mcp=self.mcp.status() if self.mcp is not None else None,
            island=self.island.status() if self.island is not None else None,
            provider_library=self._providers_payload(),
        )
        return snap

    # ------------------------------------------------------------- chat helpers
    def chat_add(self, role: str, text: str, kind: str = "message", meta: dict[str, Any] | None = None) -> dict[str, Any] | None:
        if self.chat is None:
            return None
        msg = self.chat.add(role, text, kind, meta)
        self.publish({"type": "chat", "data": {"message": msg}})
        return msg

    def handle_user_text(self, text: str, *, force_task: bool = False) -> dict[str, Any]:
        """Shared by the Chat view and the Live view: a schedule phrase becomes a
        workflow draft (shown for confirmation); anything else is a task."""
        from .chat import workflow_intent

        text = str(text or "").strip()
        if not text:
            raise ValueError("type what Opendive should do")
        if not force_task:
            draft = workflow_intent(text)
            if draft is not None:
                return {"ok": True, "workflow_draft": draft}
        self._last_user_text = text
        self._ensure_primary()
        # engine.submit_text emits "input"; the app listener records the user message once.
        self.engine.submit_text(text)
        return {"ok": True}

    # ---------------------------------------------------- provider routing (v1.2)
    def _apply_active_provider(self, entry: Entry | None) -> None:
        if entry is None:
            self.engine.active_provider = None
            return
        self.engine.active_provider = {
            "id": entry.id, "vendor": entry.vendor, "model": entry.model, "base_url": entry.base_url,
            "key_env": entry.key_env, "org": entry.org, "project": entry.project,
        }
        s = self.engine.settings
        if s.get("provider") != entry.vendor or s.get("model") != entry.model:
            try:
                self.engine.settings = self.engine.settings_store.save({"provider": entry.vendor, "model": entry.model})
            except ValueError:
                pass

    def _sync_library_from_settings(self, settings: dict[str, Any]) -> None:
        """Keep the saved-provider library in step with the single-provider
        settings used by the classic AI Providers cards."""
        vendor = str(settings.get("provider") or "")
        model = str(settings.get("model") or "")
        base = str((settings.get("base_urls") or {}).get(vendor) or "")
        try:
            entry = next((e for e in self.library.entries if e.vendor == vendor and not e.custom), None)
            if entry is None:
                if not vendor or vendor == "fake" or vendor not in providers.BY_ID:
                    self._route_restart = False
                    return
                entry = self.library.add(
                    {"name": providers.BY_ID[vendor].name, "model": model, "base_url": base, "key_env": providers.key_env(vendor) or ""},
                    vendor=vendor, custom=False,
                )
            else:
                self.library.update(entry.id, {"model": model, "base_url": base})
            self.library.set_primary(entry.id)
            self._apply_active_provider(entry)
            self._route_restart = True
        except Exception:
            self._route_restart = False

    def _providers_payload(self) -> dict[str, Any]:
        active = (self.engine.active_provider or {}).get("id")
        return {"library": self.library.public_state(), "routing": self.router.status(), "active": active}

    def _switch_provider(self, entry: Entry) -> None:
        with self._failover_lock:
            self._apply_active_provider(entry)
            self.engine.update_settings(self.engine.settings, brain_changed=True)

    def _ensure_primary(self) -> None:
        """Automatic recovery: go back to the Primary once it is out of cooldown."""
        if not self.library.auto_fallback:
            return
        active = self.engine.active_provider or {}
        if self.router.primary_recovered(str(active.get("id") or "") or None):
            primary = self.library.primary()
            if primary is not None:
                self._switch_provider(primary)

    def _resubmit_prompt(self) -> str | None:
        text = self._last_user_text
        if not text:
            return None
        history: list[str] = []
        if self.chat is not None:
            try:
                for m in self.chat.list(20):
                    if m.get("kind") == "message" and m.get("role") in ("user", "assistant") and str(m.get("text") or "").strip():
                        history.append(f"{m['role']}: {m['text']}")
            except Exception:
                history = []
        history = history[-6:]
        if history:
            return "Earlier conversation (keep this context):\n" + "\n".join(history) + "\n\nNow do this request:\n" + text
        return text

    def on_brain_connected(self) -> None:
        pending, self._pending_resubmit = self._pending_resubmit, None
        if pending:
            try:
                self.engine.submit_text(pending)
            except Exception:
                pass

    def on_provider_ok(self) -> None:
        """A reply arrived from the active provider: record it as healthy."""
        active = self.engine.active_provider or {}
        entry = self.library.get(str(active.get("id") or ""))
        if entry is None:
            return
        if entry.health.get("status") != "ok" or entry.health.get("last_error"):
            self.router.record_success(entry)
            self.publish({"type": "providers", "data": self._providers_payload()})

    def on_engine_error(self, code: str, message: str) -> None:
        """A real provider failure: classify it, cool the provider down and
        automatically try the next saved provider. Invalid requests do not
        fan out across every provider."""
        active = self.engine.active_provider or {}
        entry = self.library.get(str(active.get("id") or ""))
        if entry is None or not self.library.auto_fallback:
            return
        kind: str | None = None
        if code == "missing_key":
            kind = "auth"
        elif code in ("quota", "rate_limit", "billing", "auth", "model", "timeout", "network", "server", "context_length", "invalid_request"):
            kind = code
        elif code not in ("audio", "audio_busy", "audio_empty", "insert", "instant", "task", "dry_run_only", "hooks", "live", "connection", "brain"):
            guessed = classify_failure(body=f"{code} {message}")
            if guessed != "unknown":
                kind = guessed
        if kind is None:
            return
        self.router.record_failure(entry, kind, message=message, retry_after=retry_after_seconds(None, message))
        if not should_fallback(kind):
            self.publish({"type": "providers", "data": self._providers_payload()})
            return
        nxt = self.router.pick(exclude={entry.id})
        if nxt is None:
            self.publish({"type": "providers", "data": self._providers_payload()})
            return
        self._pending_resubmit = self._resubmit_prompt()
        self._switch_provider(nxt)
        self.publish({"type": "providers", "data": self._providers_payload()})

    # ----------------------------------------------------------- auth helpers
    def _authed(self, request: Request) -> bool:
        token = request.headers.get("x-opendive-token") or request.query_params.get("token")
        return bool(token) and secrets.compare_digest(token, self.token)

    # ------------------------------------------------------------- HTTP routes
    async def index(self, request: Request) -> Response:
        return FileResponse(WEB_DIR / "index.html", media_type=MEDIA_TYPES[".html"], headers={"Cache-Control": "no-store"})

    async def asset(self, request: Request) -> Response:
        name = request.path_params.get("name", "")
        target = (WEB_DIR / name).resolve()
        if not str(target).startswith(str(WEB_DIR.resolve())) or not target.is_file():
            return Response("not found", status_code=404)
        return FileResponse(target, media_type=MEDIA_TYPES.get(target.suffix.lower(), "application/octet-stream"),
                            headers={"Cache-Control": "no-store"})

    async def api_state(self, request: Request) -> JSONResponse:
        if not self._authed(request):
            return _json_error("unauthorized", 401)
        return JSONResponse(self._snapshot_full())

    async def api_settings(self, request: Request) -> JSONResponse:
        if not self._authed(request):
            return _json_error("unauthorized", 401)
        try:
            body = await request.json()
        except Exception:
            return _json_error("invalid JSON")
        changes = body.get("settings", body) if isinstance(body, dict) else None
        if not isinstance(changes, dict):
            return _json_error("settings must be an object")
        if "shortcuts" in changes and isinstance(changes["shortcuts"], dict):
            from .shortcuts import parse_shortcut

            for name, val in changes["shortcuts"].items():
                if isinstance(val, str) and val.strip():
                    try:
                        parse_shortcut(val)
                    except ValueError as exc:
                        return _json_error(f"Shortcut {name}: {exc}")
        old = self.engine.settings
        try:
            new = self.engine.settings_store.save(changes)
        except ValueError as exc:
            return _json_error(str(exc))
        brain_changed = any(old.get(k) != new.get(k) for k in BRAIN_KEYS)
        if old.get("provider") != new.get("provider") or old.get("model") != new.get("model") or old.get("base_urls") != new.get("base_urls"):
            self._sync_library_from_settings(new)
            new = self.engine.settings
        self.engine.update_settings(new, brain_changed=brain_changed or self._route_restart)
        if old.get("shortcuts") != new.get("shortcuts"):
            self.apply_hotkeys()
            self._publish_hotkeys()
        self.publish({"type": "settings", "data": {"settings": new, "brain_restarting": brain_changed}})
        return JSONResponse({"ok": True, "settings": new, "brain_restarting": brain_changed, "hotkey_notes": self._hotkey_notes()})

    async def api_key_save(self, request: Request) -> JSONResponse:
        if not self._authed(request):
            return _json_error("unauthorized", 401)
        try:
            body = await request.json()
        except Exception:
            return _json_error("invalid JSON")
        account = str(body.get("account") or "").strip().upper()
        value = str(body.get("value") or "").strip()
        # v1.2 root-cause fix: PROVIDERS holds Provider objects, not dicts. The
        # old comprehension indexed v["vendor"] and raised TypeError -> HTTP 500
        # on every key save.
        known = {p.key_env for p in providers.PROVIDERS if p.key_env}
        known |= {providers.key_env(p.id) for p in providers.PROVIDERS if p.id not in ("fake",)}
        known |= {"DEEPSEEK_API_KEY", "GROQ_API_KEY", "DASHSCOPE_API_KEY", "VERCEL_API_KEY"}
        if not account or account not in known:
            return _json_error("unknown key account")
        if not value:
            return _json_error("the key is empty")
        try:
            self.engine.secrets.set(account, value)
            # Read the key back: never report a save that did not persist.
            if self.engine.secrets.get(account) != value:
                raise RuntimeError("the key did not persist")
        except Exception as exc:
            from ..redact import redact

            detail = redact(str(exc)).replace(value, "[redacted]")[:200]
            return _json_error(f"Could not save the key securely: {detail}", 500)
        changes: dict[str, Any] = {}
        if self.engine.settings.get("provider") == "fake":
            for p in providers.PROVIDERS:
                if p.key_env == account and p.id != "fake":
                    changes["provider"] = p.id
                    changes["model"] = p.default_model
                    break
        old = self.engine.settings
        try:
            new = self.engine.settings_store.save(changes) if changes else old
        except Exception as exc:
            # The key is saved; report that the provider setting could not be written.
            return JSONResponse({"ok": False, "error": f"Key saved, but settings could not be written: {exc}", "keys_saved": self.engine.secrets.names()}, status_code=500)
        # Keep a matching saved provider entry linked and healthy again.
        for entry in self.library.entries:
            if entry.key_env == account:
                h = dict(entry.health)
                if h.get("last_kind") == "auth":
                    entry.health.clear()
                    self.library.save()
        self.engine.update_settings(new, brain_changed=True)
        if changes:
            self.publish({"type": "settings", "data": {"settings": new, "brain_restarting": True}})
        self.publish({"type": "providers", "data": self._providers_payload()})
        return JSONResponse({"ok": True, "account": account, "keys_saved": self.engine.secrets.names(), "settings": new})

    async def api_providers(self, request: Request) -> JSONResponse:
        """Saved provider library + routing: list, add, edit, delete, test,
        set primary, reorder fallbacks, enable/disable and routing settings."""
        if not self._authed(request):
            return _json_error("unauthorized", 401)
        if request.method == "GET":
            return JSONResponse(self._providers_payload())
        try:
            body = await request.json()
        except Exception:
            return _json_error("invalid JSON")
        if not isinstance(body, dict):
            return _json_error("invalid request")
        action = str(body.get("action") or "")
        try:
            if action == "add":
                custom = bool(body.get("custom")) or str(body.get("vendor") or "") == "custom"
                vendor = str(body.get("vendor") or "")
                entry = self.library.add(body, vendor=vendor, custom=custom)
                key = str(body.get("key") or "").strip()
                if key:
                    self.library.save_key(entry.id, key)
                primary = self.library.primary()
                if self.engine.active_provider is None and primary is not None and primary.id == entry.id:
                    self._apply_active_provider(entry)
                    self.engine.update_settings(self.engine.settings, brain_changed=True)
                self.publish({"type": "providers", "data": self._providers_payload()})
                return JSONResponse({"ok": True, "entry": entry.public(self.engine.secrets), **self._providers_payload()})
            if action == "update":
                entry = self.library.update(str(body.get("id") or ""), body.get("changes") or {})
                key = str(body.get("key") or "").strip()
                if key:
                    self.library.save_key(entry.id, key)
                if (self.engine.active_provider or {}).get("id") == entry.id:
                    self._apply_active_provider(entry)
                self.publish({"type": "providers", "data": self._providers_payload()})
                return JSONResponse({"ok": True, "entry": entry.public(self.engine.secrets), **self._providers_payload()})
            if action == "delete":
                if not self.library.delete(str(body.get("id") or "")):
                    return _json_error("provider not found", 404)
                primary = self.library.primary()
                if primary is not None:
                    self._apply_active_provider(primary)
                else:
                    self._apply_active_provider(None)
                self.publish({"type": "providers", "data": self._providers_payload()})
                return JSONResponse({"ok": True, **self._providers_payload()})
            if action == "test":
                entry = self.library.get(str(body.get("id") or ""))
                if entry is None:
                    return _json_error("provider not found", 404)
                typed = str(body.get("key") or "").strip()
                key = typed or self.library.key_for(entry)
                # Test with unsaved form overrides without changing the entry.
                probe = Entry(**{**entry.__dict__})
                if body.get("base_url"):
                    probe.base_url = str(body["base_url"]).strip().rstrip("/")
                if body.get("model"):
                    probe.model = str(body["model"]).strip()
                if body.get("headers") is not None:
                    from .providers_store import _clean_headers

                    probe.headers = _clean_headers(body.get("headers"))
                if body.get("auth"):
                    probe.auth = str(body["auth"])[:20]
                result = await asyncio.to_thread(probe_entry, probe, key)
                result["id"] = entry.id
                if result.get("ok"):
                    self.router.record_success(entry)
                else:
                    self.router.record_failure(entry, str(result.get("kind") or "unknown"), message=str(result.get("detail") or ""))
                self.publish({"type": "providers", "data": self._providers_payload()})
                return JSONResponse({"ok": bool(result.get("ok")), **result, **self._providers_payload()})
            if action == "set_primary":
                entry = self.library.set_primary(str(body.get("id") or ""))
                self._switch_provider(entry)
                self.publish({"type": "providers", "data": self._providers_payload()})
                return JSONResponse({"ok": True, **self._providers_payload()})
            if action == "move":
                moved = self.library.move(str(body.get("id") or ""), int(body.get("delta") or 0))
                if moved and self.library.primary() is not None:
                    active = (self.engine.active_provider or {}).get("id")
                    if active != self.library.primary().id and active is None:
                        self._apply_active_provider(self.library.primary())
                self.publish({"type": "providers", "data": self._providers_payload()})
                return JSONResponse({"ok": True, "moved": moved, **self._providers_payload()})
            if action == "toggle":
                entry = self.library.update(str(body.get("id") or ""), {"enabled": bool(body.get("enabled"))})
                if not entry.enabled and (self.engine.active_provider or {}).get("id") == entry.id:
                    nxt = self.router.pick(exclude={entry.id})
                    if nxt is not None:
                        self._switch_provider(nxt)
                self.publish({"type": "providers", "data": self._providers_payload()})
                return JSONResponse({"ok": True, **self._providers_payload()})
            if action == "settings":
                if "auto_fallback" in body:
                    self.library.auto_fallback = bool(body["auto_fallback"])
                if "cooldown_s" in body:
                    self.library.cooldown_s = max(5, min(3600, int(body["cooldown_s"])))
                self.library.save()
                self.publish({"type": "providers", "data": self._providers_payload()})
                return JSONResponse({"ok": True, **self._providers_payload()})
            return _json_error("unknown provider action")
        except ValueError as exc:
            return _json_error(str(exc))
        except Exception as exc:
            return _json_error(f"provider action failed: {exc}", 500)

    async def api_key_delete(self, request: Request) -> JSONResponse:
        if not self._authed(request):
            return _json_error("unauthorized", 401)
        try:
            body = await request.json()
        except Exception:
            return _json_error("invalid JSON")
        account = str(body.get("account") or "").strip().upper()
        removed = self.engine.secrets.delete(account)
        self.engine.update_settings(self.engine.settings, brain_changed=True)
        return JSONResponse({"ok": True, "removed": removed, "keys_saved": self.engine.secrets.names()})

    async def api_test(self, request: Request) -> JSONResponse:
        if not self._authed(request):
            return _json_error("unauthorized", 401)
        try:
            body = await request.json()
        except Exception:
            return _json_error("invalid JSON")
        vendor = str(body.get("vendor") or "")
        p = providers.BY_ID.get(vendor)
        if p is None:
            return _json_error("unknown provider")
        typed_key = str(body.get("key") or "").strip()
        base_override = str(body.get("base_url") or "").strip()
        base_urls = dict(self.engine.settings.get("base_urls") or {})
        if base_override:
            err = providers.validate_url(base_override)
            if err:
                return JSONResponse({"ok": False, "vendor": vendor, "ok_result": False, "detail": err})
            base_urls[vendor] = base_override
        key = typed_key or (self.engine.secrets.get(p.key_env) if p.key_env else None)
        result = await asyncio.to_thread(providers.test_connection, vendor, key, base_urls)
        result["vendor"] = vendor
        self.tested[vendor] = dict(result)
        self.publish({"type": "test", "data": {"vendor": vendor, "result": result}})
        return JSONResponse({"vendor": vendor, **result})

    async def api_models(self, request: Request) -> JSONResponse:
        if not self._authed(request):
            return _json_error("unauthorized", 401)
        try:
            body = await request.json()
        except Exception:
            return _json_error("invalid JSON")
        vendor = str(body.get("vendor") or "")
        p = providers.BY_ID.get(vendor)
        if p is None:
            return _json_error("unknown provider")
        key = (self.engine.secrets.get(p.key_env) if p.key_env else None) or str(body.get("key") or "").strip() or None
        base_urls = dict(self.engine.settings.get("base_urls") or {})
        if body.get("base_url"):
            base_urls[vendor] = str(body["base_url"]).strip().rstrip("/")
        result = await asyncio.to_thread(providers.list_models, vendor, key, base_urls)
        return JSONResponse({"vendor": vendor, **result})

    async def api_task(self, request: Request) -> JSONResponse:
        if not self._authed(request):
            return _json_error("unauthorized", 401)
        try:
            body = await request.json()
        except Exception:
            return _json_error("invalid JSON")
        text = str(body.get("text") or "").strip()
        if not text:
            return _json_error("type what Opendive should do")
        self.engine.submit_text(text)
        return JSONResponse({"ok": True})

    # ----------------------------------------------------------- chat endpoints
    async def api_chat(self, request: Request) -> JSONResponse:
        if not self._authed(request):
            return _json_error("unauthorized", 401)
        return JSONResponse({"ok": True, "messages": self.chat.list(300) if self.chat is not None else []})

    async def api_chat_send(self, request: Request) -> JSONResponse:
        if not self._authed(request):
            return _json_error("unauthorized", 401)
        try:
            body = await request.json()
        except Exception:
            return _json_error("invalid JSON")
        try:
            result = self.handle_user_text(str(body.get("text") or ""), force_task=bool(body.get("force_task")))
        except ValueError as exc:
            return _json_error(str(exc))
        return JSONResponse(result)

    async def api_chat_clear(self, request: Request) -> JSONResponse:
        if not self._authed(request):
            return _json_error("unauthorized", 401)
        if self.chat is not None:
            self.chat.clear()
        self.publish({"type": "chat", "data": {"cleared": True}})
        return JSONResponse({"ok": True})

    # ------------------------------------------------------ workflow endpoints
    async def api_workflows(self, request: Request) -> JSONResponse:
        if not self._authed(request):
            return _json_error("unauthorized", 401)
        if self.scheduler is None:
            return _json_error("the scheduler is not running", 503)
        if request.method == "GET":
            return JSONResponse({"ok": True, "workflows": self.scheduler.list(), "runs": self.scheduler.history(None, 60)})
        try:
            body = await request.json()
        except Exception:
            return _json_error("invalid JSON")
        action = str(body.get("action") or "")
        wf_id = body.get("id")
        try:
            if action == "create":
                data = body.get("workflow") if isinstance(body.get("workflow"), dict) else body
                wf = self.scheduler.create(data)
                if body.get("from_chat"):
                    self.chat_add("system", wf["name"], "workflow", {"workflow": wf, "created": True})
                return JSONResponse({"ok": True, "workflow": wf, "workflows": self.scheduler.list()})
            if wf_id is None:
                return _json_error("workflow id is required")
            wf_id = int(wf_id)
            if action == "update":
                data = body.get("workflow") if isinstance(body.get("workflow"), dict) else body
                wf = self.scheduler.update(wf_id, data)
                if wf is None:
                    return _json_error("workflow not found", 404)
                return JSONResponse({"ok": True, "workflow": wf, "workflows": self.scheduler.list()})
            if action == "delete":
                ok = self.scheduler.delete(wf_id)
                return JSONResponse({"ok": ok, "workflows": self.scheduler.list()})
            if action == "pause":
                wf = self.scheduler.pause(wf_id)
                if wf is None:
                    return _json_error("workflow not found", 404)
                return JSONResponse({"ok": True, "workflow": wf, "workflows": self.scheduler.list()})
            if action == "resume":
                wf = self.scheduler.resume(wf_id)
                if wf is None:
                    return _json_error("workflow not found", 404)
                return JSONResponse({"ok": True, "workflow": wf, "workflows": self.scheduler.list()})
            if action == "run":
                result = self.scheduler.run_now(wf_id)
                return JSONResponse({"ok": True, **result, "workflows": self.scheduler.list()})
            if action == "history":
                return JSONResponse({"ok": True, "runs": self.scheduler.history(wf_id, 40)})
        except ValueError as exc:
            return _json_error(str(exc))
        return _json_error("unknown workflow action")

    # ----------------------------------------------------------- MCP endpoints
    def _mcp_payload(self, **extra: Any) -> dict[str, Any]:
        payload: dict[str, Any] = {"ok": True, "mcp": self.mcp.status() if self.mcp is not None else None}
        payload.update(extra)
        return payload

    async def api_mcp(self, request: Request) -> JSONResponse:
        if not self._authed(request):
            return _json_error("unauthorized", 401)
        if self.mcp is None:
            return _json_error("MCP is not available", 503)
        if request.method == "GET":
            return JSONResponse(self._mcp_payload())
        try:
            body = await request.json()
        except Exception:
            return _json_error("invalid JSON")
        action = str(body.get("action") or "")
        try:
            if action == "set_config":
                patch = body.get("config") if isinstance(body.get("config"), dict) else {k: body[k] for k in ("enabled", "http_enabled", "port") if k in body}
                status = self.mcp.set_config(patch)
                payload = {"ok": True, "mcp": status}
            elif action == "create_client":
                perms = body.get("permissions")
                if perms is None and body.get("preset"):
                    from ..mcp.policy import PRESETS

                    preset = PRESETS.get(str(body["preset"]))
                    if preset is None:
                        return _json_error("unknown preset")
                    perms = preset
                out = self.mcp.create_client(str(body.get("name") or ""), perms)
                payload = self._mcp_payload(token=out["token"], client=out["client"])
            elif action == "update_client":
                client = self.mcp.update_client(str(body.get("id") or ""), body.get("permissions") or {})
                if client is None:
                    return _json_error("client not found", 404)
                payload = self._mcp_payload(client=client)
            elif action == "revoke":
                if not self.mcp.revoke_client(str(body.get("id") or "")):
                    return _json_error("client not found", 404)
                payload = self._mcp_payload()
            elif action == "rotate":
                out = self.mcp.rotate_client(str(body.get("id") or ""))
                if out is None:
                    return _json_error("client not found", 404)
                payload = self._mcp_payload(token=out["token"], client=out["client"])
            elif action == "delete_client":
                if not self.mcp.delete_client(str(body.get("id") or "")):
                    return _json_error("client not found", 404)
                payload = self._mcp_payload()
            else:
                return _json_error("unknown MCP action")
        except ValueError as exc:
            return _json_error(str(exc))
        self.publish({"type": "mcp", "data": {"mcp": payload["mcp"]}})
        return JSONResponse(payload)

    async def api_live(self, request: Request) -> JSONResponse:
        if not self._authed(request):
            return _json_error("unauthorized", 401)
        try:
            body = await request.json()
        except Exception:
            return _json_error("invalid JSON")
        self.engine.set_live(bool(body.get("on")))
        return JSONResponse({"ok": True})

    async def api_ptt(self, request: Request) -> JSONResponse:
        if not self._authed(request):
            return _json_error("unauthorized", 401)
        try:
            body = await request.json()
        except Exception:
            return _json_error("invalid JSON")
        self.engine.push_to_talk(bool(body.get("active")))
        return JSONResponse({"ok": True})

    async def api_stop(self, request: Request) -> JSONResponse:
        if not self._authed(request):
            return _json_error("unauthorized", 401)
        self.engine.stop_now()
        return JSONResponse({"ok": True})

    async def api_confirm(self, request: Request) -> JSONResponse:
        if not self._authed(request):
            return _json_error("unauthorized", 401)
        try:
            body = await request.json()
        except Exception:
            return _json_error("invalid JSON")
        self.engine.confirm(str(body.get("confirm_id") or ""), bool(body.get("approved")))
        return JSONResponse({"ok": True})

    async def api_task_action(self, request: Request) -> JSONResponse:
        if not self._authed(request):
            return _json_error("unauthorized", 401)
        try:
            body = await request.json()
        except Exception:
            return _json_error("invalid JSON")
        self.engine.task_action(str(body.get("op") or ""), body.get("task_id"))
        return JSONResponse({"ok": True})

    async def api_preview(self, request: Request) -> JSONResponse:
        if not self._authed(request):
            return _json_error("unauthorized", 401)
        self.preview_overlay()
        return JSONResponse({"ok": True})

    async def api_info(self, request: Request) -> JSONResponse:
        if not self._authed(request):
            return _json_error("unauthorized", 401)
        return JSONResponse(self._snapshot_full())

    def _hotkey_notes(self) -> list[str]:
        try:
            return list(self.overlay.hotkey_notes) if self.overlay is not None else []
        except Exception:
            return []

    def _publish_hotkeys(self) -> None:
        self.publish({"type": "hotkeys", "data": {"notes": self._hotkey_notes()}})

    async def api_open_url(self, request: Request) -> JSONResponse:
        if not self._authed(request):
            return _json_error("unauthorized", 401)
        try:
            body = await request.json()
        except Exception:
            return _json_error("invalid JSON")
        url = str(body.get("url") or "").strip()
        from urllib.parse import urlsplit

        parts = urlsplit(url)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            return _json_error("only http and https links can open")
        try:
            import webbrowser

            webbrowser.open(url)
        except Exception as exc:
            return _json_error(str(exc))
        return JSONResponse({"ok": True})

    async def api_open_folder(self, request: Request) -> JSONResponse:
        if not self._authed(request):
            return _json_error("unauthorized", 401)
        try:
            winutil.open_target(str(app_dir()))
        except Exception as exc:
            return _json_error(str(exc))
        return JSONResponse({"ok": True})

    async def api_reset(self, request: Request) -> JSONResponse:
        if not self._authed(request):
            return _json_error("unauthorized", 401)
        old = self.engine.settings
        new = self.engine.settings_store.reset()
        self.engine.update_settings(new, brain_changed=True)
        if old.get("shortcuts") != new.get("shortcuts"):
            self.apply_hotkeys()
            self._publish_hotkeys()
        self.publish({"type": "settings", "data": {"settings": new, "brain_restarting": True}})
        return JSONResponse({"ok": True, "settings": new, "hotkey_notes": self._hotkey_notes()})

    async def api_restart(self, request: Request) -> JSONResponse:
        if not self._authed(request):
            return _json_error("unauthorized", 401)
        self.engine.update_settings(self.engine.settings, brain_changed=True)
        return JSONResponse({"ok": True})

    # ---------------------------------------------------------------- websocket
    async def ws_endpoint(self, ws: WebSocket) -> None:
        token = ws.query_params.get("token") or ""
        if not secrets.compare_digest(token, self.token):
            await ws.close(code=1008, reason="unauthorized")
            return
        await ws.accept()
        loop = asyncio.get_running_loop()
        q: asyncio.Queue = asyncio.Queue(maxsize=512)
        with self._clients_lock:
            self._clients.append((loop, q))
        sender = asyncio.create_task(self._ws_sender(ws, q))
        try:
            await ws.send_text(json.dumps({"type": "snapshot", "data": self._snapshot_full()}))
            while True:
                msg = await ws.receive()
                if msg.get("type") == "websocket.disconnect":
                    break
                if msg.get("bytes") is not None:
                    self.engine.audio_in(msg["bytes"])
                    continue
                text = msg.get("text")
                if not text:
                    continue
                try:
                    cmd = json.loads(text)
                except ValueError:
                    continue
                await self._handle_ws_command(ws, cmd)
        except WebSocketDisconnect:
            pass
        except Exception:
            pass
        finally:
            sender.cancel()
            with self._clients_lock:
                self._clients = [c for c in self._clients if c[1] is not q]

    async def _ws_sender(self, ws: WebSocket, q: asyncio.Queue) -> None:
        try:
            while True:
                kind, payload = await q.get()
                if kind == "json":
                    await ws.send_text(json.dumps(payload, ensure_ascii=False, default=str))
                else:
                    await ws.send_bytes(payload)
        except Exception:
            return

    async def _handle_ws_command(self, ws: WebSocket, cmd: dict[str, Any]) -> None:
        kind = cmd.get("type")
        if kind == "text":
            try:
                self.handle_user_text(str(cmd.get("text") or ""))
            except ValueError:
                pass
        elif kind == "ptt":
            self.engine.push_to_talk(bool(cmd.get("active")))
        elif kind == "live":
            self.engine.set_live(bool(cmd.get("on")))
        elif kind == "mic_error":
            self.engine.mic_error(str(cmd.get("message") or "Microphone unavailable"))
        elif kind == "stop":
            self.engine.stop_now()
        elif kind == "confirm":
            self.engine.confirm(str(cmd.get("confirm_id") or ""), bool(cmd.get("approved")))
        elif kind == "task_action":
            self.engine.task_action(str(cmd.get("op") or ""), cmd.get("task_id"))
        elif kind == "refresh":
            await ws.send_text(json.dumps({"type": "snapshot", "data": self._snapshot_full()}, default=str))
        elif kind == "test_overlay":
            self.preview_overlay()

    # ---------------------------------------------------------------- overlay preview
    def preview_overlay(self) -> None:
        if self.overlay is None:
            return
        try:
            from ..capture.displays import cursor_position

            cx, cy = cursor_position()
            self.overlay.set_working(True)
            self.overlay.show_caption("Opening Settings...", kind="status", ttl=6.0)
            self.overlay.show_caption("Open the settings app on my computer", kind="user", ttl=7.0)
            self.overlay.show_caption("Opening Settings now.", kind="agent", ttl=7.0)
            x = max(120, int(cx - 360))
            y = max(140, int(cy - 220))
            self.overlay.point_at(cx + 160, cy + 60, "Example target", ttl=4.0)
            self.overlay.draw({"shape": "highlight", "x": x, "y": y, "w": 320, "h": 84, "color": "yellow", "label": "Highlight a region"})
            self.overlay.draw({"shape": "circle", "x": x + 520, "y": y + 130, "r": 58, "color": "indigo"})
            self.overlay.draw({"shape": "arrow", "x1": x + 380, "y1": y + 260, "x2": x + 500, "y2": y + 170, "color": "teal", "label": "This button"})
            self.overlay.draw({"shape": "step", "x": x + 700, "y": y + 60, "n": "1", "label": "Type your question"})
            self.overlay.draw({"shape": "card", "x": x + 40, "y": y + 330, "text": "This is the floating overlay.\nIt follows your real cursor and shows what Opendive is doing.", "color": "indigo"})
        except Exception:
            pass

    # -------------------------------------------------------------- build app
    def _build_app(self) -> Starlette:
        routes = [
            Route("/", self.index, methods=["GET"]),
            Route("/assets/{name:path}", self.asset, methods=["GET"]),
            Route("/api/state", self.api_state, methods=["GET"]),
            Route("/api/settings", self.api_settings, methods=["POST"]),
            Route("/api/keys", self.api_key_save, methods=["POST"]),
            Route("/api/providers", self.api_providers, methods=["GET", "POST"]),
            Route("/api/keys/delete", self.api_key_delete, methods=["POST"]),
            Route("/api/test", self.api_test, methods=["POST"]),
            Route("/api/models", self.api_models, methods=["POST"]),
            Route("/api/task", self.api_task, methods=["POST"]),
            Route("/api/live", self.api_live, methods=["POST"]),
            Route("/api/ptt", self.api_ptt, methods=["POST"]),
            Route("/api/stop", self.api_stop, methods=["POST"]),
            Route("/api/confirm", self.api_confirm, methods=["POST"]),
            Route("/api/task_action", self.api_task_action, methods=["POST"]),
            Route("/api/preview", self.api_preview, methods=["POST"]),
            Route("/api/restart", self.api_restart, methods=["POST"]),
            Route("/api/reset", self.api_reset, methods=["POST"]),
            Route("/api/open-folder", self.api_open_folder, methods=["POST"]),
            Route("/api/open-url", self.api_open_url, methods=["POST"]),
            Route("/api/info", self.api_info, methods=["GET"]),
            Route("/api/chat", self.api_chat, methods=["GET"]),
            Route("/api/chat/send", self.api_chat_send, methods=["POST"]),
            Route("/api/chat/clear", self.api_chat_clear, methods=["POST"]),
            Route("/api/workflows", self.api_workflows, methods=["GET", "POST"]),
            Route("/api/mcp", self.api_mcp, methods=["GET", "POST"]),
            WebSocketRoute("/ws", self.ws_endpoint),
        ]
        return Starlette(routes=routes)
