"""Multi-provider routing (v1.2): classify provider failures, health/cooldown
tracking, ordered fallback and recovery to the Primary provider.

Works on metadata only. Real HTTP requests are made by `probe_entry` and the
brain; nothing here invents quota or usage data.
"""

from __future__ import annotations

import time
from typing import Any, Callable

import httpx

from ..redact import redact
from . import providers as _prov
from .providers_store import Entry, ProviderLibrary

# Failure kinds
QUOTA = "quota"
RATE_LIMIT = "rate_limit"
BILLING = "billing"
AUTH = "auth"
MODEL = "model"
INVALID_REQUEST = "invalid_request"
CONTEXT_LENGTH = "context_length"
SERVER = "server"
TIMEOUT = "timeout"
NETWORK = "network"
UNKNOWN = "unknown"

# Kinds that are worth trying another provider for. An invalid request or an
# over-long context is the caller's fault: retrying every provider is pointless.
FALLBACK_KINDS = {QUOTA, RATE_LIMIT, BILLING, AUTH, MODEL, SERVER, TIMEOUT, NETWORK, UNKNOWN}


def classify_failure(status: int | None = None, body: str = "", exc: BaseException | None = None) -> str:
    """Map an HTTP status, error body or exception to a failure kind."""
    text = (body or "").lower()
    if exc is not None:
        name = type(exc).__name__.lower()
        if "timeout" in name:
            return TIMEOUT
        if isinstance(exc, (httpx.ConnectError, httpx.NetworkError, ConnectionError, OSError)):
            return NETWORK
    if any(w in text for w in ("quota", "insufficient_quota", "exceeded your current quota", "billing", "credit balance", "payment required")):
        if "rate" in text and "quota" not in text:
            pass
        else:
            return QUOTA if ("quota" in text or "exceeded" in text) else BILLING
    if "context length" in text or "context_length" in text or "maximum context" in text or "too many tokens" in text:
        return CONTEXT_LENGTH
    if "rate limit" in text or "rate_limit" in text or "too many requests" in text or "retry after" in text:
        return RATE_LIMIT
    if status == 429:
        return RATE_LIMIT
    if status in (401, 403):
        return AUTH
    if status == 402:
        return BILLING
    if status == 400 or status == 422:
        if "model" in text and ("not found" in text or "does not exist" in text or "unavailable" in text):
            return MODEL
        return INVALID_REQUEST
    if status == 404:
        return MODEL if "model" in text else INVALID_REQUEST
    if status is not None and 500 <= status <= 599:
        return SERVER
    if "model" in text and ("not found" in text or "not available" in text or "unavailable" in text):
        return MODEL
    if "invalid api key" in text or "invalid_api_key" in text or "unauthorized" in text or "authentication" in text:
        return AUTH
    if "timeout" in text or "timed out" in text:
        return TIMEOUT
    if "connection" in text or "network" in text or "unreachable" in text:
        return NETWORK
    return UNKNOWN


def should_fallback(kind: str) -> bool:
    return kind in FALLBACK_KINDS


def retry_after_seconds(headers: dict[str, str] | None, body: str = "") -> float | None:
    """Provider retry-after hint, or None when it gave none. Never invented."""
    if headers:
        for key, val in headers.items():
            if key.lower() == "retry-after":
                try:
                    return max(0.0, float(str(val).strip()))
                except ValueError:
                    pass
    low = (body or "").lower()
    for token in ("retry after ", "retry_after", "try again in "):
        if token in low:
            rest = low.split(token, 1)[1]
            num = ""
            for ch in rest:
                if ch.isdigit() or ch == ".":
                    num += ch
                elif num:
                    break
            if num:
                try:
                    return max(0.0, float(num))
                except ValueError:
                    pass
    return None


class ProviderRouter:
    """Chooses the provider for each request: Primary first, then the enabled
    fallbacks in order. A failing provider cools down; the Primary is retried
    automatically after its cooldown (recovery)."""

    def __init__(self, library: ProviderLibrary, clock: Callable[[], float] = time.time,
                 cooldown_s: int | None = None) -> None:
        self.library = library
        self.clock = clock
        self._cooldown_override = cooldown_s

    @property
    def cooldown_s(self) -> int:
        return self._cooldown_override if self._cooldown_override is not None else self.library.cooldown_s

    def _cooling(self, entry: Entry, now: float | None = None) -> float:
        """Seconds left in cooldown, 0 when ready."""
        until = float(entry.health.get("cooldown_until") or 0)
        now = self.clock() if now is None else now
        return max(0.0, until - now)

    def is_available(self, entry: Entry) -> bool:
        return entry.enabled and self._cooling(entry) <= 0

    def candidates(self) -> list[Entry]:
        """Enabled entries, Primary first, then fallbacks in order; ready ones
        come before cooling ones so traffic does not bounce to unhealthy providers."""
        entries = self.library.enabled()
        if not entries:
            return []
        primary, rest = entries[0], entries[1:]
        ready = [e for e in [primary] + rest if self.is_available(e)]
        cooling = [e for e in [primary] + rest if e.enabled and not self.is_available(e)]
        return ready + cooling

    def pick(self, exclude: set[str] | None = None) -> Entry | None:
        exclude = exclude or set()
        ready = [e for e in self.candidates() if e.id not in exclude and self.is_available(e)]
        if ready:
            return ready[0]
        if not self.library.auto_fallback:
            return None
        return None

    def primary_recovered(self, active_id: str | None) -> bool:
        """True when the Primary is ready again and differs from the active one."""
        primary = self.library.primary()
        if primary is None or primary.id == active_id:
            return False
        return self.is_available(primary)

    def record_success(self, entry: Entry) -> None:
        entry.health.update({
            "status": "ok", "last_ok": self._iso(), "last_error": None, "last_kind": None,
            "cooldown_until": 0, "retry_after": None,
        })
        self.library.save()

    def record_failure(self, entry: Entry, kind: str, *, status: int | None = None, message: str = "",
                       retry_after: float | None = None) -> None:
        now = self.clock()
        cool = retry_after if retry_after is not None else float(self.cooldown_s)
        cool = max(0.0, min(24 * 3600.0, cool))
        entry.health.update({
            "status": "cooldown" if cool > 0 else "error",
            "last_error": redact(" ".join(str(message or kind).split()))[:240],
            "last_kind": kind, "last_status": status, "last_failure": self._iso(),
            "cooldown_until": now + cool, "retry_after": round(cool, 1) if cool else None,
        })
        self.library.save()

    def record_success_by_id(self, entry_id: str) -> None:
        entry = self.library.get(entry_id)
        if entry is not None:
            self.record_success(entry)

    def status(self) -> dict[str, Any]:
        now = self.clock()
        entries = []
        for e in self.library.ordered():
            left = self._cooling(e, now)
            entries.append({
                "id": e.id,
                "name": e.name,
                "kind": "primary" if (self.library.primary() is not None and self.library.primary().id == e.id) else "fallback",
                "enabled": e.enabled,
                "available": e.enabled and left <= 0,
                "cooldown_left": round(left, 1) if left > 0 else 0,
                "health": dict(e.health),
            })
        return {
            "primary": self.library.primary().id if self.library.primary() else None,
            "auto_fallback": self.library.auto_fallback,
            "cooldown_s": self.cooldown_s,
            "entries": entries,
        }

    def _iso(self) -> str:
        return time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime())


def probe_entry(entry: Entry, key: str | None, *, timeout: float = 12.0) -> dict[str, Any]:
    """Real connection test for a saved provider (built-in or custom)."""
    started = time.monotonic()
    out: dict[str, Any] = {"ok": False, "latency_ms": None, "detail": "", "kind": None, "status": None}
    if entry.vendor == "openai-compatible":
        base = (entry.base_url or "").rstrip("/")
        if not base:
            out["detail"] = "No API base URL is set."
            return out
        err = _prov.validate_url(base)
        if err:
            out["detail"] = err
            return out
        headers = {"Accept": "application/json", "User-Agent": "Opendive-Desktop"}
        headers.update(entry.headers or {})
        auth = entry.auth or "bearer"
        if key and auth == "bearer":
            headers["Authorization"] = f"Bearer {key}"
        elif key and auth == "x-api-key":
            headers["x-api-key"] = key
        local = base.startswith("http://127.0.0.1") or base.startswith("http://localhost") or base.startswith("http://[::1]")
        try:
            with httpx.Client(timeout=timeout, follow_redirects=True, trust_env=not local) as client:
                resp = client.get(f"{base}/models", headers=headers)
            out["status"] = resp.status_code
            out["latency_ms"] = round((time.monotonic() - started) * 1000)
            if resp.status_code >= 400:
                kind = classify_failure(resp.status_code, resp.text)
                out["kind"] = kind
                out["detail"] = _describe_failure(kind, resp.status_code, resp.text, key)
            else:
                try:
                    body = resp.json()
                    names = _prov._model_ids("openai-compatible", body)
                except ValueError:
                    out["detail"] = "The endpoint answered but did not return JSON. Check the API base URL."
                    out["kind"] = INVALID_REQUEST
                    return out
                out["ok"] = True
                if entry.model and not any(m["id"] == entry.model for m in names):
                    out["detail"] = f"Connected, but the server does not list model “{entry.model}”."
                else:
                    out["detail"] = f"Connected. {len(names)} model(s) available." if names else "Connected."
        except Exception as exc:
            out["kind"] = classify_failure(exc=exc)
            out["detail"] = "Timed out while waiting for the server." if out["kind"] == TIMEOUT else redact(str(exc) or type(exc).__name__)[:300]
        return out
    key = key if key is not None else None
    base_urls = {entry.vendor: entry.base_url} if entry.base_url else None
    res = _prov.test_connection(entry.vendor, key, base_urls)
    out.update(
        ok=bool(res.get("ok")), latency_ms=res.get("latency_ms"), detail=str(res.get("detail") or ""),
        status=None, kind=None if res.get("ok") else classify_failure(body=str(res.get("detail") or "")),
    )
    return out


def _describe_failure(kind: str, status: int, body: str, key: str | None) -> str:
    text = body or ""
    if key:
        text = text.replace(key, "[redacted]")
    text = redact(" ".join(text.split()))[:200]
    if kind == AUTH:
        return f"Authentication failed (HTTP {status}). Check the API key."
    if kind == QUOTA:
        return f"Quota exhausted (HTTP {status}). {text}".strip()
    if kind == RATE_LIMIT:
        return f"Rate limit reached (HTTP {status}). {text}".strip()
    if kind == BILLING:
        return f"Billing or credit problem (HTTP {status}). {text}".strip()
    if kind == MODEL:
        return f"Model unavailable (HTTP {status}). {text}".strip()
    if kind == INVALID_REQUEST:
        return f"The endpoint rejected the request (HTTP {status}). {text}".strip()
    if kind == CONTEXT_LENGTH:
        return f"Context length exceeded (HTTP {status}). {text}".strip()
    if kind == SERVER:
        return f"Provider server error (HTTP {status}). {text}".strip()
    return f"HTTP {status}: {text}".strip()
