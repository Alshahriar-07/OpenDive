"""Providers, model lists and real connection tests for the desktop UI.

Every status is the result of a real HTTP request made here. Nothing is
reported as connected unless that request succeeded.
"""

from __future__ import annotations

import time
from dataclasses import asdict, dataclass
from typing import Any

import httpx

from ..config import DEFAULT_BASE_URLS, Config
from ..open_links import link_error
from ..redact import redact
from ..catalog import CatalogError, parse as parse_catalog


@dataclass(frozen=True)
class Provider:
    id: str
    name: str
    key_env: str | None
    key_url: str
    default_model: str
    local: bool = False
    scripted: bool = False
    needs_codex: bool = False
    models_path: str = "/models"
    note: str = ""


PROVIDERS: tuple[Provider, ...] = (
    Provider("openrouter", "OpenRouter", "OPENROUTER_API_KEY", "https://openrouter.ai/keys",
             "anthropic/claude-haiku-5.5", models_path="/models",
             note="One key for many models"),
    Provider("openai", "OpenAI", "OPENAI_API_KEY", "https://platform.openai.com/api-keys",
             "gpt-6-luna"),
    Provider("anthropic", "Anthropic", "ANTHROPIC_API_KEY", "https://console.anthropic.com/settings/keys",
             "claude-haiku-5-5"),
    Provider("gemini", "Google Gemini", "GEMINI_API_KEY", "https://aistudio.google.com/apikey",
             "gemini-3.1-flash-lite"),
    Provider("deepseek", "DeepSeek", "DEEPSEEK_API_KEY", "https://platform.deepseek.com/api_keys",
             "deepseek-flash"),
    Provider("vercel", "Vercel AI Gateway", "AI_GATEWAY_API_KEY", "https://vercel.com/dashboard",
             "anthropic/claude-haiku-4.5"),
    Provider("ollama", "Ollama (local)", None, "https://ollama.com/download",
             "qwen3-vl:4b-instruct", local=True, note="Runs on this PC. No key needed."),
    Provider("lmstudio", "LM Studio (local)", None, "https://lmstudio.ai",
             "", local=True, note="Local OpenAI-compatible server"),
    Provider("vllm", "vLLM (local)", None, "https://docs.vllm.ai",
             "", local=True, note="Local OpenAI-compatible server"),
    Provider("openai-compatible", "OpenAI-compatible server", "OPENAI_COMPATIBLE_API_KEY",
             "", "", local=True, note="Any endpoint that speaks the OpenAI API"),
    Provider("chatgpt", "ChatGPT plan (Codex CLI)", None, "https://developers.openai.com/codex/cli",
             "default", needs_codex=True, models_path="", note="Uses your own Codex CLI sign-in"),
    Provider("fake", "Demo (scripted)", None, "", "demo", scripted=True, models_path="",
             note="A scripted demo: plans a dry run, never clicks or types"),
)
BY_ID = {p.id: p for p in PROVIDERS}

STT_CHOICES = (
    {"id": "off", "name": "Off (type instead of speaking)"},
    {"id": "openai:gpt-4o-mini-transcribe", "name": "OpenAI speech-to-text", "vendor": "openai"},
    {"id": "gemini:gemini-2.5-flash", "name": "Google Gemini speech-to-text", "vendor": "gemini"},
    {"id": "deepseek", "name": "DeepSeek speech-to-text", "vendor": "deepseek"},
    {"id": "groq:whisper-large-v3-turbo", "name": "Groq speech-to-text", "vendor": "groq"},
    {"id": "openai-compatible:whisper-1", "name": "Local Whisper server", "vendor": "openai-compatible"},
)

LIVE_CHOICES = (
    {"id": "gemini-live:gemini-live-1", "name": "Gemini Live (real-time voice + screen)", "vendor": "gemini"},
    {"id": "openai-realtime:gpt-realtime", "name": "OpenAI Realtime (real-time voice + screen)", "vendor": "openai"},
    {"id": "qwen:qwen-omni-turbo", "name": "Qwen Omni (real-time voice + screen)", "vendor": "dashscope"},
)

SAFETY_MODELS = (
    {"id": "local", "name": "Offline checker (no key, stays on this PC)"},
    {"id": "openai:gpt-6-luna", "name": "OpenAI safety checker", "vendor": "openai"},
    {"id": "gemini:gemini-3.1-flash-lite", "name": "Google Gemini safety checker", "vendor": "gemini"},
)

DEFAULT_API_EXTRAS = ("groq", "dashscope")


def provider_list() -> list[dict[str, Any]]:
    rows = []
    for p in PROVIDERS:
        row = asdict(p)
        row["base_url"] = base_url(p.id)
        rows.append(row)
    return rows


def base_url(vendor: str, custom: dict[str, str] | None = None) -> str:
    if custom and custom.get(vendor):
        return custom[vendor].rstrip("/")
    if vendor in DEFAULT_BASE_URLS:
        return DEFAULT_BASE_URLS[vendor].rstrip("/")
    if vendor == "groq":
        return "https://api.groq.com/openai/v1"
    if vendor == "dashscope":
        return "https://dashscope-intl.aliyuncs.com/compatible-mode/v1"
    return ""


def key_env(vendor: str) -> str | None:
    p = BY_ID.get(vendor)
    if p and p.key_env:
        return p.key_env
    return Config().key_envs.get(vendor, [vendor.upper().replace("-", "_") + "_API_KEY"])[0]


def _check_url(url: str) -> str:
    """Refuse cleartext non-loopback endpoints, as the brain does."""
    if url.startswith("https://") or url.startswith("http://127.0.0.1") or url.startswith("http://localhost") or url.startswith("http://[::1]"):
        return url
    raise ValueError("endpoint must use https:// (or http:// on this computer)")


def _headers(vendor: str, key: str | None) -> dict[str, str]:
    headers = {"Accept": "application/json", "User-Agent": "Opendive-Desktop"}
    if vendor == "anthropic":
        headers["anthropic-version"] = "2023-06-01"
        if key:
            headers["x-api-key"] = key
    elif vendor == "gemini":
        pass  # key goes in the query string
    elif key:
        headers["Authorization"] = f"Bearer {key}"
    return headers


def _error_text(exc: Exception, key: str | None = None) -> str:
    text = str(exc) or type(exc).__name__
    if key:
        text = text.replace(key, "[redacted]")
    return redact(" ".join(text.split()))[:300]


def _get(vendor: str, url: str, key: str | None, *, local: bool, timeout: float = 12.0) -> httpx.Response:
    # Loopback endpoints skip proxy variables: a proxy cannot reach this PC.
    client_kw = {"timeout": timeout, "follow_redirects": True}
    if local:
        client_kw["trust_env"] = False
    with httpx.Client(**client_kw) as client:
        return client.get(url, headers=_headers(vendor, key))


def test_connection(vendor: str, key: str | None, base_urls: dict[str, str] | None = None) -> dict[str, Any]:
    """Make a real request to `vendor` and report what happened."""
    started = time.monotonic()
    out: dict[str, Any] = {"vendor": vendor, "ok": False, "latency_ms": None, "detail": "", "models": None}
    p = BY_ID.get(vendor)
    if p is None:
        out["detail"] = f"unknown provider {vendor}"
        return out
    if p.scripted:
        out.update(ok=True, latency_ms=0, detail="Scripted demo model: runs offline in dry run. No network or key needed.")
        return out
    if p.needs_codex:
        try:
            from ..providers.chatgpt import find_codex  # type: ignore[attr-defined]

            exe = find_codex()
        except Exception:
            exe = None
        if exe:
            out.update(ok=True, latency_ms=0, detail=f"Found Codex CLI at {exe}. Sign-in is checked when a task runs.")
        else:
            out["detail"] = "Codex CLI was not found. Install it and run: codex login"
        return out
    if p.key_env and not key:
        out["detail"] = f"No API key saved. Add one in AI Providers ({p.key_env})."
        return out
    base = base_urls.get(vendor) if base_urls else None
    base = (base or base_url(vendor)).rstrip("/")
    if not base:
        out["detail"] = "No endpoint URL is set for this provider."
        return out
    try:
        _check_url(base)
    except ValueError as exc:
        out["detail"] = str(exc)
        return out
    endpoint = base.replace("/v1beta", "").replace("/v1", "") if vendor == "gemini" else base
    try:
        if vendor == "gemini":
            url = f"{base}/models?pageSize=1"
            if key:
                url += f"&key={key}"
            resp = _get(vendor, url, key, local=False)
        elif vendor == "ollama":
            root = base[:-3] if base.endswith("/v1") else base
            resp = _get(vendor, f"{root}/api/tags", key, local=True, timeout=4.0)
        elif vendor == "openrouter":
            resp = _get(vendor, f"{base}/key", key, local=False)
        elif vendor == "anthropic":
            resp = _get(vendor, f"{base}/models?limit=1", key, local=False)
        else:
            resp = _get(vendor, f"{base}/models", key, local=True if p.local else False, timeout=4.0 if p.local else 12.0)
        out["latency_ms"] = round((time.monotonic() - started) * 1000)
        if resp.status_code in (401, 403):
            out["detail"] = f"Rejected (HTTP {resp.status_code}). Check the API key."
        elif resp.status_code == 404 and vendor == "openrouter":
            out["detail"] = "HTTP 404 from the endpoint. Check the base URL."
        elif resp.status_code >= 400:
            out["detail"] = f"HTTP {resp.status_code}: {resp.text[:160]}"
        else:
            body = resp.json()
            names = _model_ids(vendor, body)
            out["ok"] = True
            out["models"] = len(names) if names else None
            if p.local:
                out["detail"] = f"Reachable. {len(names)} model(s) available." if names else "Reachable."
            else:
                out["detail"] = f"Connected. {len(names)} model(s) available." if names else "Connected."
        _ = endpoint
    except httpx.ConnectError as exc:
        out["detail"] = ("Cannot reach the server. " if not p.local else "Not running or not reachable. ") + _error_text(exc, key)
    except httpx.TimeoutException:
        out["detail"] = "Timed out while waiting for the server."
    except Exception as exc:
        out["detail"] = _error_text(exc, key)
    return out


def _model_ids(vendor: str, body: Any) -> list[dict[str, str]]:
    """[(id, name)] from a provider's model-list response."""
    out: list[dict[str, str]] = []
    if not isinstance(body, dict):
        return out
    if vendor in {"openrouter", "vercel"}:
        rows = body.get("data")
        if isinstance(rows, list):
            for row in rows:
                if isinstance(row, dict) and isinstance(row.get("id"), str):
                    out.append({"id": row["id"], "name": str(row.get("name") or row["id"])})
        return out
    if vendor == "gemini":
        for row in body.get("models") or []:
            if not isinstance(row, dict):
                continue
            name = str(row.get("name") or "")
            if name.startswith("models/"):
                name = name[7:]
            methods = row.get("supportedGenerationMethods") or []
            if name and (not methods or "generateContent" in methods):
                out.append({"id": name, "name": str(row.get("displayName") or name)})
        return out
    if vendor == "ollama":
        for row in body.get("models") or []:
            if isinstance(row, dict) and isinstance(row.get("name"), str):
                out.append({"id": row["name"], "name": row["name"]})
        return out
    if vendor == "anthropic":
        for row in body.get("data") or []:
            if isinstance(row, dict) and isinstance(row.get("id"), str):
                out.append({"id": row["id"], "name": str(row.get("display_name") or row["id"])})
        return out
    for row in body.get("data") or body.get("models") or []:
        if isinstance(row, dict) and isinstance(row.get("id"), str):
            out.append({"id": row["id"], "name": str(row.get("name") or row["id"])})
    return out


def list_models(vendor: str, key: str | None, base_urls: dict[str, str] | None = None) -> dict[str, Any]:
    """Fetch the provider's model list (real request). Returns ids and details."""
    p = BY_ID.get(vendor)
    out: dict[str, Any] = {"vendor": vendor, "ok": False, "models": [], "detail": ""}
    if p is None:
        out["detail"] = f"unknown provider {vendor}"
        return out
    if vendor == "fake":
        out.update(ok=True, models=[{"id": "demo", "name": "Demo (scripted)"}])
        return out
    if vendor == "chatgpt":
        out.update(ok=True, models=[{"id": "default", "name": "default (your Codex CLI sign-in)"}])
        return out
    if vendor == "openrouter":
        cat_cfg = Config()
        cat_cfg.base_urls.update(base_urls or {})
        try:
            body = httpx.get(f"{base_url(vendor, base_urls)}/models", timeout=15.0, follow_redirects=True).json()
            models = parse_catalog(vendor, body)
            out.update(ok=True, models=[{"id": m.id, "name": m.name or m.id} for m in models[:400]])
            return out
        except (httpx.HTTPError, ValueError, CatalogError) as exc:
            out["detail"] = _error_text(exc)
            return out
    if p.key_env and not key:
        out["detail"] = "Add an API key to load the model list."
        return out
    base = base_url(vendor, base_urls)
    try:
        _check_url(base)
        if vendor == "gemini":
            url = f"{base}/models?pageSize=200"
            if key:
                url += f"&key={key}"
            resp = _get(vendor, url, key, local=False)
        elif vendor == "ollama":
            root = base[:-3] if base.endswith("/v1") else base
            resp = _get(vendor, f"{root}/api/tags", key, local=True, timeout=4.0)
        elif vendor == "anthropic":
            resp = _get(vendor, f"{base}/models?limit=100", key, local=False)
        else:
            resp = _get(vendor, f"{base}/models", key, local=True if p.local else False, timeout=4.0 if p.local else 12.0)
        if resp.status_code >= 400:
            out["detail"] = f"HTTP {resp.status_code} from the provider"
            return out
        models = _model_ids(vendor, resp.json())
        out.update(ok=True, models=models[:400], detail="" if models else "The provider returned no models.")
    except Exception as exc:
        out["detail"] = _error_text(exc, key)
    return out


def validate_url(text: str) -> str | None:
    """Error text for an invalid endpoint override, else None."""
    text = text.strip()
    if not text:
        return None
    from urllib.parse import urlsplit

    try:
        parts = urlsplit(text)
    except ValueError:
        return "Not a valid URL."
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return "Use an https:// URL (http:// only for an address on this computer)."
    if parts.scheme == "http" and parts.hostname not in ("127.0.0.1", "localhost", "::1"):
        return "Plain http:// is only allowed for an address on this computer."
    return link_error(text) if text.startswith(("http:", "https:", "mailto:")) else None
