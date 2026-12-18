"""v1.2: saved provider library, custom endpoints, failure classification and
Primary/fallback routing. Failure cases use a real local HTTP mock server; no
real provider API is contacted."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from opendive.desktop.providers_store import Entry, ProviderLibrary
from opendive.desktop.router import (
    AUTH, BILLING, CONTEXT_LENGTH, INVALID_REQUEST, MODEL, NETWORK, QUOTA, RATE_LIMIT, SERVER,
    TIMEOUT, ProviderRouter, classify_failure, probe_entry, retry_after_seconds,
    should_fallback,
)


class _Secrets:
    """In-memory stand-in for SecretStore (DPAPI is tested separately)."""

    def __init__(self):
        self.data: dict[str, str] = {}

    def get(self, name):
        return self.data.get(name)

    def set(self, name, value):
        value = str(value).strip()
        if value:
            self.data[name] = value
        else:
            self.data.pop(name, None)

    def delete(self, name):
        return self.data.pop(name, None) is not None

    def has(self, name):
        return name in self.data

    def names(self):
        return sorted(self.data)


class Clock:
    def __init__(self):
        self.t = 1_000_000.0

    def __call__(self):
        return self.t

    def advance(self, s):
        self.t += s


def make_lib(tmp_path, secrets=None):
    lib = ProviderLibrary(tmp_path / "providers.json", secrets or _Secrets())
    lib.load()
    return lib


def add(lib, vendor, name, model="m", **kw):
    return lib.add({"name": name, "model": model, **kw}, vendor=vendor, custom=(vendor == "openai-compatible"))


def test_save_multiple_providers_persist_across_restart(tmp_path):
    secrets = _Secrets()
    lib = make_lib(tmp_path, secrets)
    a = add(lib, "openai", "OpenAI A", "gpt-a", base_url="https://api.openai.com/v1")
    lib.save_key(a.id, "sk-aaa")
    b = add(lib, "anthropic", "Claude B", "claude-b")
    lib.save_key(b.id, "sk-ant-bbb")
    c = add(lib, "openai-compatible", "Local vLLM", "qwen", base_url="http://127.0.0.1:8000/v1", headers="X-Tenant: blue", auth="bearer")
    lib.save_key(c.id, "local-key")
    # restart: fresh library and secrets instance reading the same files
    secrets2 = _Secrets()
    secrets2.data = dict(secrets.data)
    lib2 = make_lib(tmp_path, secrets2)
    names = [e.name for e in lib2.ordered()]
    assert names == ["OpenAI A", "Claude B", "Local vLLM"]
    assert lib2.ordered()[0].model == "gpt-a"
    assert lib2.ordered()[2].base_url == "http://127.0.0.1:8000/v1"
    assert lib2.ordered()[2].headers == {"X-Tenant": "blue"}
    assert lib2.key_for(lib2.get(a.id)) == "sk-aaa"
    assert lib2.key_for(lib2.get(b.id)) == "sk-ant-bbb"
    assert lib2.key_for(lib2.get(c.id)) == "local-key"
    # raw keys never appear in providers.json
    raw = (tmp_path / "providers.json").read_text(encoding="utf-8")
    assert "sk-aaa" not in raw and "sk-ant-bbb" not in raw and "local-key" not in raw
    public = lib2.public_state()["entries"]
    assert all("key" not in k.lower() or k in ("key_env", "key_saved") for row in public for k in row)


def test_edit_delete_and_custom_validation(tmp_path):
    lib = make_lib(tmp_path)
    e = add(lib, "openai-compatible", "Custom", "m1", base_url="http://127.0.0.1:9000/v1")
    lib.update(e.id, {"name": "Custom 2", "model": "m2"})
    assert lib.get(e.id).name == "Custom 2" and lib.get(e.id).model == "m2"
    with pytest.raises(ValueError):
        add(lib, "openai-compatible", "Bad", "m", base_url="http://example.com/v1")  # cleartext remote refused
    with pytest.raises(ValueError):
        add(lib, "openai-compatible", "No model", "", base_url="http://127.0.0.1:9000/v1")
    assert lib.delete(e.id) and lib.get(e.id) is None
    assert lib.delete(e.id) is False


def test_primary_and_reorder(tmp_path):
    lib = make_lib(tmp_path)
    a = add(lib, "openai", "A")
    b = add(lib, "anthropic", "B")
    c = add(lib, "gemini", "C")
    assert lib.primary().id == a.id
    lib.set_primary(c.id)
    assert [e.name for e in lib.ordered()] == ["C", "A", "B"]
    assert lib.move(b.id, -1) is True
    assert [e.name for e in lib.ordered()] == ["C", "B", "A"]
    assert lib.move(c.id, 1) is True
    assert [e.name for e in lib.ordered()] == ["B", "C", "A"]
    assert lib.primary().id == b.id


@pytest.mark.parametrize("status,body,expected", [
    (429, '{"error":"insufficient_quota: exceeded your current quota"}', QUOTA),
    (429, '{"error":"rate limit reached"}', RATE_LIMIT),
    (402, '{"error":"credit balance"}', BILLING),
    (401, '{"error":"invalid api key"}', AUTH),
    (403, '{"error":"forbidden"}', AUTH),
    (404, '{"error":"model not found"}', MODEL),
    (400, '{"error":"maximum context length exceeded"}', CONTEXT_LENGTH),
    (400, '{"error":"bad parameter"}', INVALID_REQUEST),
    (422, '{"error":"unprocessable"}', INVALID_REQUEST),
    (500, '{"error":"internal"}', SERVER),
    (503, '{"error":"overloaded"}', SERVER),
    (None, 'timeout while reading', TIMEOUT),
    (None, 'connection refused', NETWORK),
])
def test_classify_failure(status, body, expected):
    assert classify_failure(status=status, body=body) == expected


def test_invalid_request_and_context_length_do_not_fan_out():
    assert should_fallback(QUOTA) and should_fallback(RATE_LIMIT) and should_fallback(AUTH)
    assert should_fallback(TIMEOUT) and should_fallback(NETWORK) and should_fallback(SERVER)
    assert not should_fallback(INVALID_REQUEST)
    assert not should_fallback(CONTEXT_LENGTH)


def test_retry_after_only_when_provider_gives_it():
    assert retry_after_seconds({"Retry-After": "12"}) == 12.0
    assert retry_after_seconds(None, '{"error":"rate limit; try again in 7 seconds"}') == 7.0
    assert retry_after_seconds(None, "rate limit reached") is None


def test_router_fallback_chain_and_recovery(tmp_path):
    lib = make_lib(tmp_path)
    a = add(lib, "openai", "A")
    b = add(lib, "anthropic", "B")
    c = add(lib, "gemini", "C")
    clock = Clock()
    r = ProviderRouter(lib, clock=clock, cooldown_s=30)
    # primary succeeds
    assert r.pick().id == a.id
    r.record_success(a)
    # primary hits quota -> next is B, then C, then all cooling -> no pick
    r.record_failure(a, QUOTA, message="quota exhausted")
    assert r.pick(exclude={a.id}).id == b.id
    r.record_failure(b, RATE_LIMIT, message="rate limit", retry_after=10)
    assert r.pick(exclude={a.id, b.id}).id == c.id
    r.record_failure(c, SERVER, message="HTTP 503")
    assert r.pick(exclude={a.id, b.id, c.id}) is None
    status = r.status()
    kinds = {row["id"]: row["kind"] for row in status["entries"]}
    assert kinds[a.id] == "primary" and kinds[b.id] == "fallback"
    # B's provider retry-after (10 s) is shorter than the 30 s cooldown
    clock.advance(11)
    assert r.pick(exclude={a.id, c.id}).id == b.id
    # primary recovers after its cooldown
    r.record_failure(a, QUOTA)
    assert not r.primary_recovered(b.id)
    clock.advance(31)
    assert r.primary_recovered(b.id) is True
    assert r.pick().id == a.id


def test_router_respects_disabled_and_auto_fallback_off(tmp_path):
    lib = make_lib(tmp_path)
    a = add(lib, "openai", "A")
    b = add(lib, "anthropic", "B")
    lib.update(a.id, {"enabled": False})
    r = ProviderRouter(lib, cooldown_s=30)
    assert r.pick().id == b.id
    lib.auto_fallback = False
    r.record_failure(r.library.get(b.id), SERVER)
    assert r.pick() is None


def test_migrate_from_single_provider_settings(tmp_path):
    lib = make_lib(tmp_path)
    entry = lib.migrate({"provider": "openai", "model": "gpt-x", "base_urls": {"openai": "https://proxy.example/v1"}})
    assert entry is not None and entry.vendor == "openai" and entry.model == "gpt-x"
    assert entry.base_url == "https://proxy.example/v1"
    assert lib.migrate({"provider": "anthropic", "model": "c"}) is None  # already seeded


# ------------------------------------------------------ real HTTP mock server
class _MockHandler(BaseHTTPRequestHandler):
    routes: dict[str, tuple[int, dict, bytes]] = {}

    def do_GET(self):
        status, headers, body = self.routes.get(self.path, (404, {}, b"{}"))
        self.send_response(status)
        for k, v in headers.items():
            self.send_header(k, v)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


@pytest.fixture()
def mock_server():
    server = ThreadingHTTPServer(("127.0.0.1", 0), _MockHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}/v1", server
    server.shutdown()


def custom(lib, base, name="Mock"):
    return lib.add({"name": name, "model": "model-ok", "base_url": base}, vendor="openai-compatible", custom=True)


def test_custom_provider_real_http_success_and_failure_modes(tmp_path, mock_server):
    base, _ = mock_server
    secrets = _Secrets()
    lib = make_lib(tmp_path, secrets)
    e = custom(lib, base)
    lib.save_key(e.id, "sk-test-secret")
    entry = lib.get(e.id)

    _MockHandler.routes = {"/v1/models": (200, {}, json.dumps({"data": [{"id": "model-ok"}, {"id": "model-2"}]}).encode())}
    ok = probe_entry(entry, "sk-test-secret")
    assert ok["ok"] is True and "2 model(s)" in ok["detail"]
    assert "sk-test-secret" not in json.dumps(ok)

    _MockHandler.routes = {"/v1/models": (401, {}, b'{"error":"invalid api key sk-test-secret"}')}
    bad = probe_entry(entry, "sk-test-secret")
    assert bad["ok"] is False and bad["kind"] == AUTH
    assert "sk-test-secret" not in bad["detail"]

    _MockHandler.routes = {"/v1/models": (429, {"Retry-After": "9"}, b'{"error":"insufficient quota"}')}
    q = probe_entry(entry, "sk-test-secret")
    assert q["kind"] == QUOTA and retry_after_seconds({"Retry-After": "9"}) == 9.0

    _MockHandler.routes = {"/v1/models": (404, {}, b'{"error":"model not found"}')}
    m = probe_entry(entry, "sk-test-secret")
    assert m["kind"] == MODEL

    _MockHandler.routes = {"/v1/models": (200, {}, b"not json")}
    n = probe_entry(entry, "sk-test-secret")
    assert n["ok"] is False and n["kind"] == INVALID_REQUEST


def test_custom_provider_connection_refused_is_network(tmp_path):
    lib = make_lib(tmp_path)
    e = custom(lib, "http://127.0.0.1:9/v1")
    res = probe_entry(e, None)
    assert res["ok"] is False and res["kind"] in (NETWORK, TIMEOUT)


def test_custom_headers_and_auth_formats_stored(tmp_path):
    lib = make_lib(tmp_path)
    e = lib.add({"name": "Hdr", "model": "m", "base_url": "http://127.0.0.1:8080/v1", "headers": "X-Api-Version: 2026-01-01\nX-Team: core", "auth": "x-api-key"},
                vendor="openai-compatible", custom=True)
    assert e.headers == {"X-Api-Version": "2026-01-01", "X-Team": "core"} and e.auth == "x-api-key"
