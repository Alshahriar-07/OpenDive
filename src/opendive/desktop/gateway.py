"""Default provider gateway (v2.5).

The one module that reads the default Gemini key from ``.env``
(``DEFAULT_APP_API_KEY``). The key stays in the main process: it is never
returned to the UI layer, written to logs, error messages, crash reports or
exports, and every message that could mention it is masked with ``redact``.
All provider calls resolve their key through this gateway so the key can
later move to a server-side proxy without UI changes.
"""

from __future__ import annotations

import os
import re
import sys
import threading
from pathlib import Path
from typing import Any

from . import providers
from .settings import GEMINI_MODEL, GEMINI_PROVIDER

DEFAULT_ENV_VAR = "DEFAULT_APP_API_KEY"
DEFAULT_MODEL_VAR = "DEFAULT_APP_MODEL"
DEFAULT_VENDOR = GEMINI_PROVIDER
DEFAULT_LABEL = "Connected · Opendive default connection"
_KEY_RE = re.compile(r"\bAIza[0-9A-Za-z_\-]{20,}\b")
_SECRET_RE = re.compile(r"(?i)(api[_-]?key|secret|password|authorization)\s*[:=]\s*([\"']?)[^\s\"',}]+")

_lock = threading.Lock()
_cached: dict[str, Any] = {"path": None, "mtime": None, "key": None, "model": None}


def _parse_env_text(text: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, value = line.split("=", 1)
        name = name.strip()
        if name.startswith("export "):
            name = name[7:].strip()
        value = value.strip().strip('"').strip("'")
        if name:
            out[name] = value
    return out


def env_candidates(env_file: str | Path | None = None) -> list[Path]:
    """Where a `.env` with the default key may live, most specific first."""
    out: list[Path] = []
    if env_file:
        out.append(Path(env_file))

    def add(p: Path | None) -> None:
        if p is not None and p not in out:
            out.append(p)

    override = os.environ.get("OPENDIVE_ENV_FILE")
    if override:
        add(Path(override))
    try:
        from .paths import app_dir

        add(app_dir() / ".env")
    except Exception:
        pass
    try:
        here = Path(__file__).resolve()
        add(here.parents[3] / ".env")  # source checkout: <repo>/.env
    except Exception:
        pass
    try:
        exe = Path(sys.executable).resolve()
        for parent in list(exe.parents)[:4]:
            add(parent / ".env")
        add(exe.parent / ".env")
    except Exception:
        pass
    try:
        add(Path.cwd() / ".env")
    except Exception:
        pass
    return out


def _load_env(env_file: str | Path | None = None) -> dict[str, str]:
    for path in env_candidates(env_file):
        try:
            if not path.is_file():
                continue
            data = _parse_env_text(path.read_text(encoding="utf-8", errors="ignore"))
            if data.get(DEFAULT_ENV_VAR):
                return data
        except OSError:
            continue
    return {}


def _read_default_key(env_file: str | Path | None = None) -> tuple[str | None, str | None]:
    """Return (key, model override) from environment or `.env`. Main process only."""
    key: str | None = (os.environ.get(DEFAULT_ENV_VAR) or "").strip()
    model: str | None = (os.environ.get(DEFAULT_MODEL_VAR) or "").strip() or None
    if key:
        return key, model
    data = _load_env(env_file)
    key = (data.get(DEFAULT_ENV_VAR) or "").strip() or None
    model = model or (data.get(DEFAULT_MODEL_VAR) or "").strip() or None
    return key, model


def mask_key(key: str | None) -> str:
    if not key:
        return ""
    return (key[:2] + "••••") if len(key) > 4 else "••••"


def redact(text: str | None, key: str | None = None) -> str:
    """Mask the default key (and key-shaped tokens) in any message."""
    if not text:
        return ""
    out = str(text)
    secret = key or default_key()
    if secret:
        out = out.replace(secret, mask_key(secret))
    out = _KEY_RE.sub("••••", out)
    out = _SECRET_RE.sub(lambda m: f"{m.group(1)}=••••", out)
    return out


def default_key(env_file: str | Path | None = None) -> str | None:
    """The default Gemini key, or None. Never log or return this to the UI."""
    if env_file is not None:
        return _read_default_key(env_file)[0]
    key, _model = _read_default_key()
    with _lock:
        _cached["key"] = key
    return key


def default_model(env_file: str | Path | None = None) -> str:
    _key, model = _read_default_key(env_file)
    return model or GEMINI_MODEL


def has_default_key(env_file: str | Path | None = None) -> bool:
    return bool(default_key(env_file))


def _user_key_present(secret_store, settings: dict[str, Any], active_provider: dict[str, Any] | None) -> bool:
    if secret_store is None:
        return False
    try:
        if active_provider:
            account = str(active_provider.get("key_env") or "")
            if account and secret_store.has(account):
                return True
        vendor = str(settings.get("provider") or "")
        if vendor == "fake":
            return True
        env_name = providers.key_env(vendor) if vendor else None
        if env_name and secret_store.has(env_name):
            return True
    except Exception:
        return False
    return False


def connection_mode(secret_store, settings: dict[str, Any],
                    active_provider: dict[str, Any] | None = None,
                    env_file: str | Path | None = None) -> str:
    """'user' when the user has their own key, 'default' for the app key, else 'none'."""
    if _user_key_present(secret_store, settings, active_provider):
        return "user"
    vendor = str(settings.get("provider") or DEFAULT_VENDOR)
    if vendor in (DEFAULT_VENDOR, "") and has_default_key(env_file):
        return "default"
    return "none"


def has_connection(secret_store, settings: dict[str, Any],
                   active_provider: dict[str, Any] | None = None,
                   env_file: str | Path | None = None) -> bool:
    return connection_mode(secret_store, settings, active_provider, env_file) != "none"


def brain_env(secret_store, settings: dict[str, Any],
              active_provider: dict[str, Any] | None = None) -> dict[str, str]:
    """Environment additions for the brain child. Empty unless the default key is active."""
    mode = connection_mode(secret_store, settings, active_provider)
    if mode != "default":
        return {}
    key = default_key()
    if not key:
        return {}
    env_name = providers.key_env(DEFAULT_VENDOR) or "GEMINI_API_KEY"
    return {env_name: key}


class Gateway:
    """Per-process facade: resolves keys, masks errors and reports UI-safe status."""

    def __init__(self, secret_store=None, env_file: str | Path | None = None) -> None:
        self.secrets = secret_store
        self.env_file = env_file
        self._last_error: dict[str, Any] | None = None

    # -------------------------------------------------------------- key access
    def default_key(self) -> str | None:
        return default_key(self.env_file)

    def model(self) -> str:
        return default_model(self.env_file)

    def mode(self, settings: dict[str, Any], active_provider: dict[str, Any] | None = None) -> str:
        return connection_mode(self.secrets, settings, active_provider, self.env_file)

    def has_connection(self, settings: dict[str, Any], active_provider: dict[str, Any] | None = None) -> bool:
        return has_connection(self.secrets, settings, active_provider, self.env_file)

    def brain_env(self, settings: dict[str, Any], active_provider: dict[str, Any] | None = None) -> dict[str, str]:
        env = brain_env(self.secrets, settings, active_provider)
        if self.env_file is None:
            return env
        if connection_mode(self.secrets, settings, active_provider, self.env_file) == "default":
            key = default_key(self.env_file)
            if key:
                return {providers.key_env(DEFAULT_VENDOR) or "GEMINI_API_KEY": key}
        return {}

    # ----------------------------------------------------------- provider calls
    def resolve_key(self, vendor: str, typed_key: str | None, saved_key: str | None,
                    settings: dict[str, Any], active_provider: dict[str, Any] | None = None) -> str | None:
        if typed_key:
            return typed_key
        if saved_key:
            return saved_key
        if vendor == DEFAULT_VENDOR and connection_mode(self.secrets, settings, active_provider, self.env_file) == "default":
            return default_key(self.env_file)
        return None

    def redact(self, text: str | None) -> str:
        return redact(text, default_key(self.env_file))

    def test_connection(self, vendor: str, typed_key: str | None, saved_key: str | None,
                        settings: dict[str, Any], base_urls: dict[str, str] | None = None,
                        active_provider: dict[str, Any] | None = None) -> dict[str, Any]:
        key = self.resolve_key(vendor, typed_key, saved_key, settings, active_provider)
        result = providers.test_connection(vendor, key, base_urls)
        if isinstance(result.get("detail"), str):
            result["detail"] = self.redact(result["detail"])
        return result

    def list_models(self, vendor: str, typed_key: str | None, saved_key: str | None,
                    settings: dict[str, Any], base_urls: dict[str, str] | None = None,
                    active_provider: dict[str, Any] | None = None) -> dict[str, Any]:
        key = self.resolve_key(vendor, typed_key, saved_key, settings, active_provider)
        result = providers.list_models(vendor, key, base_urls)
        if isinstance(result.get("detail"), str):
            result["detail"] = self.redact(result["detail"])
        for item in result.get("models") or []:
            if isinstance(item, dict) and isinstance(item.get("name"), str):
                item["name"] = self.redact(item["name"])
        return result

    # --------------------------------------------------------------- UI status
    def note_error(self, code: str | None, message: str | None, settings: dict[str, Any],
                   active_provider: dict[str, Any] | None = None) -> dict[str, Any] | None:
        """Record a failure only when the default connection is the active route."""
        if self.mode(settings, active_provider) != "default":
            self._last_error = None
            return None
        friendly = self.friendly_failure(code, message)
        self._last_error = friendly
        return friendly

    def note_ok(self, settings: dict[str, Any], active_provider: dict[str, Any] | None = None) -> None:
        if self.mode(settings, active_provider) == "default":
            self._last_error = None

    @staticmethod
    def friendly_failure(code: str | None, message: str | None = None) -> dict[str, Any]:
        code = str(code or "").lower()
        text = str(message or "").lower()
        if code in ("quota", "rate_limit", "billing") or "quota" in text or "rate limit" in text or "429" in text:
            title = "The Opendive default connection is at its limit right now."
            detail = "Try again shortly, or add your own key in AI Providers to keep going."
        elif code in ("network", "timeout", "connection", "offline") or "network" in text or "offline" in text \
                or "timed out" in text or "timeout" in text or "connect" in text:
            title = "The Opendive default connection is offline right now."
            detail = "Check your internet connection, or add your own key in AI Providers."
        elif code in ("auth", "missing_key", "model", "invalid_request"):
            title = "The Opendive default connection is not available."
            detail = "Add your own key in AI Providers to keep going."
        else:
            title = "The Opendive default connection could not finish that request."
            detail = "Try again, or add your own key in AI Providers."
        return {"state": "error", "title": title, "detail": detail, "code": code or "error", "setup": "providers"}

    def status(self, settings: dict[str, Any], active_provider: dict[str, Any] | None = None,
               connected: bool = False) -> dict[str, Any]:
        """UI-safe connection status. Never contains the key."""
        mode = self.mode(settings, active_provider)
        if mode == "default":
            err = self._last_error if self._last_error is not None else None
            if err is not None:
                return {
                    "mode": "default", "active": True, "vendor": DEFAULT_VENDOR,
                    "model": self.model(), "label": "Opendive default connection",
                    "state": "error", "title": err["title"], "detail": err["detail"],
                    "code": err["code"], "setup": "providers", "connected": False,
                    "label_ok": DEFAULT_LABEL,
                }
            return {
                "mode": "default", "active": True, "vendor": DEFAULT_VENDOR,
                "model": self.model(), "label": DEFAULT_LABEL,
                "state": "ok" if connected else "starting",
                "title": DEFAULT_LABEL, "detail": self.model(),
                "code": None, "setup": None, "connected": bool(connected),
            }
        if mode == "user":
            return {
                "mode": "user", "active": False, "vendor": str(settings.get("provider") or ""),
                "model": str(settings.get("model") or ""), "label": "",
                "state": "ok" if connected else "starting", "title": "", "detail": "",
                "code": None, "setup": None, "connected": bool(connected),
            }
        return {
            "mode": "none", "active": False, "vendor": str(settings.get("provider") or ""),
            "model": str(settings.get("model") or ""), "label": "",
            "state": "none", "title": "No AI provider is connected yet.",
            "detail": "Add your own key in AI Providers, or use the Opendive default connection.",
            "code": "missing_key", "setup": "providers", "connected": False,
        }
