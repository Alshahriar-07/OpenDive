"""v1.2: HTTP API tests for saving API keys and managing saved providers.

Runs the real desktop UI server (uvicorn on loopback) and a real local mock
HTTP provider. No real provider API is contacted.
"""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx
import pytest

from opendive.desktop.engine import Engine
from opendive.desktop.server import DesktopServer
from opendive.desktop.secrets import SecretStore
from opendive.desktop.settings import SettingsStore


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
def mock_provider():
    server = ThreadingHTTPServer(("127.0.0.1", 0), _MockHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    _MockHandler.routes = {"/v1/models": (200, {}, json.dumps({"data": [{"id": "model-ok"}]}).encode())}
    yield f"http://127.0.0.1:{server.server_address[1]}/v1"
    server.shutdown()


@pytest.fixture()
def srv(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENDIVE_DESKTOP_DIR", str(tmp_path))
    SettingsStore().save({"provider": "fake", "model": "demo"})
    engine = Engine()
    server = DesktopServer(engine, None)
    server.start()
    try:
        yield server, engine, tmp_path
    finally:
        server.stop()


def client(server):
    return httpx.Client(base_url=f"http://127.0.0.1:{server.port}", headers={"x-opendive-token": server.token}, timeout=15.0)


def test_api_key_save_returns_200_and_persists(tmp_path, srv):
    server, engine, _ = srv
    with client(server) as c:
        r = c.post("/api/keys", json={"account": "OPENAI_API_KEY", "value": "sk-v12-test-key"})
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["ok"] is True and "OPENAI_API_KEY" in body["keys_saved"]
        assert "sk-v12-test-key" not in r.text
        # persisted with DPAPI in a fresh store reading the same file
        assert SecretStore(tmp_path / "secrets.dat").get("OPENAI_API_KEY") == "sk-v12-test-key"
        # the provider that owns the key became active (was fake)
        assert engine.settings["provider"] == "openai"
        # updating the key works
        r2 = c.post("/api/keys", json={"account": "OPENAI_API_KEY", "value": "sk-v12-new-key"})
        assert r2.status_code == 200
        assert SecretStore(tmp_path / "secrets.dat").get("OPENAI_API_KEY") == "sk-v12-new-key"
        # delete works
        r3 = c.post("/api/keys/delete", json={"account": "OPENAI_API_KEY"})
        assert r3.status_code == 200 and SecretStore(tmp_path / "secrets.dat").get("OPENAI_API_KEY") is None
        # invalid input gives a clear error, not a 500
        assert c.post("/api/keys", json={"account": "NOPE_KEY", "value": "x"}).status_code == 400
        assert c.post("/api/keys", json={"account": "OPENAI_API_KEY", "value": "  "}).status_code == 400
        assert c.post("/api/keys", json={"account": "OPENAI_API_KEY"}).status_code == 400


def test_provider_library_http_flow(tmp_path, srv, mock_provider):
    server, engine, _ = srv
    with client(server) as c:
        state = c.get("/api/providers").json()
        assert state["library"]["entries"] == []  # the scripted demo is not a saved provider
        # add a custom OpenAI-compatible provider
        r = c.post("/api/providers", json={
            "action": "add", "custom": True, "name": "Mock Local", "base_url": mock_provider,
            "model": "model-ok", "key": "local-secret-key", "headers": "X-Team: core",
        })
        assert r.status_code == 200, r.text
        entry = r.json()["entry"]
        eid = entry["id"]
        assert entry["custom"] is True and entry["key_saved"] is True
        assert "local-secret-key" not in r.text
        # test connection (real HTTP to the mock server)
        t = c.post("/api/providers", json={"action": "test", "id": eid}).json()
        assert t["ok"] is True and "1 model(s)" in t["detail"]
        # add a second provider (built-in)
        r2 = c.post("/api/providers", json={"action": "add", "vendor": "anthropic", "name": "Claude B", "model": "claude-b", "key": "sk-ant-secret"})
        assert r2.status_code == 200
        bid = r2.json()["entry"]["id"]
        # set primary, reorder, toggle, routing settings
        p = c.post("/api/providers", json={"action": "set_primary", "id": eid}).json()
        assert p["routing"]["primary"] == eid
        assert p["active"] == eid
        ids = [e["id"] for e in p["library"]["entries"]]
        assert ids[0] == eid
        m = c.post("/api/providers", json={"action": "move", "id": bid, "delta": -1}).json()
        assert m["ok"] is True
        t2 = c.post("/api/providers", json={"action": "toggle", "id": bid, "enabled": False}).json()
        assert next(e for e in t2["library"]["entries"] if e["id"] == bid)["enabled"] is False
        s = c.post("/api/providers", json={"action": "settings", "auto_fallback": True, "cooldown_s": 45}).json()
        assert s["routing"]["cooldown_s"] == 45
        # update the custom provider
        u = c.post("/api/providers", json={"action": "update", "id": eid, "changes": {"name": "Mock Local 2", "model": "model-ok"}})
        assert u.status_code == 200 and u.json()["entry"]["name"] == "Mock Local 2"
        # persistence: metadata on disk, keys never in providers.json
        raw = (tmp_path / "providers.json").read_text(encoding="utf-8")
        assert "Mock Local 2" in raw and "local-secret-key" not in raw and "sk-ant-secret" not in raw
        # engine routes the brain to the active saved provider
        env = engine._brain_env()
        assert env["OPENDIVE_PROVIDER"] == "openai-compatible:model-ok"
        assert env["OPENAI_COMPATIBLE_API_KEY"] == "local-secret-key"
        assert env["OPENDIVE_OPENAI_COMPATIBLE_BASE_URL"] == mock_provider
        # delete
        d = c.post("/api/providers", json={"action": "delete", "id": bid})
        assert d.status_code == 200 and d.json()["ok"] is True
        assert all(e["id"] != bid for e in d.json()["library"]["entries"])


def test_failure_classification_triggers_failover_in_server(tmp_path, srv):
    server, engine, _ = srv
    with client(server) as c:
        a = c.post("/api/providers", json={"action": "add", "vendor": "openai", "name": "Primary A", "model": "gpt-a", "key": "sk-a"}).json()["entry"]
        b = c.post("/api/providers", json={"action": "add", "vendor": "anthropic", "name": "Fallback B", "model": "claude-b", "key": "sk-b"}).json()["entry"]
        c.post("/api/providers", json={"action": "set_primary", "id": a["id"]})
        assert (engine.active_provider or {}).get("id") == a["id"]
        # a real quota error on the primary: the server cools A down and routes to B
        server.on_engine_error("provider", "429 insufficient_quota: exceeded your current quota")
        assert (engine.active_provider or {}).get("id") == b["id"]
        st = c.get("/api/providers").json()
        row_a = next(e for e in st["routing"]["entries"] if e["id"] == a["id"])
        row_b = next(e for e in st["routing"]["entries"] if e["id"] == b["id"])
        assert row_a["health"]["last_kind"] == "quota" and row_a["health"]["status"] == "cooldown"
        assert row_b["available"] is True
        # an invalid request does NOT fan out to another provider
        server.on_engine_error("provider", "400 invalid request payload")
        assert (engine.active_provider or {}).get("id") == b["id"]
