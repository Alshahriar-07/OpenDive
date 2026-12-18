"""Tests for MCP client permissions, tokens, audit log and the real HTTP server."""

from __future__ import annotations

import asyncio
import base64
import json
import os
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import httpx
import pytest

from opendive.mcp.policy import (
    PRESETS,
    PolicyStore,
    allowed_mode,
    check_tool,
    clean_permissions,
)


# ------------------------------------------------------------------ policy unit
def test_default_permissions_are_read_only():
    perms = clean_permissions(None)
    assert perms["allow_run_task"] is False
    assert perms["allow_act"] is False
    assert perms["allow_point"] is False
    assert perms["allow_drive"] is False
    assert perms["max_mode"] == "dry-run"
    assert "opendive_observe" in perms["tools"]
    assert "opendive_act" not in perms["tools"]


def test_clean_permissions_cannot_claim_drive_without_allow_drive():
    perms = clean_permissions({"allow_drive": False, "max_mode": "drive", "allow_background": True})
    assert perms["max_mode"] == "dry-run"
    assert perms["allow_background"] is False


def test_check_tool_denies_by_default():
    client = {"permissions": clean_permissions(None), "revoked": False}
    assert check_tool(client, "opendive_observe") is None
    assert "permission denied" in check_tool(client, "opendive_run_task")
    assert "permission denied" in check_tool(client, "opendive_act")
    assert "permission denied" in check_tool(client, "opendive_point")
    assert check_tool(client, "opendive_stop") is None
    assert "revoked" in check_tool({"permissions": PRESETS["control"], "revoked": True}, "opendive_observe")


def test_allowed_mode_caps_client():
    read = {"permissions": clean_permissions(None)}
    assert allowed_mode(read, None) == "dry-run"
    with pytest.raises(ValueError):
        allowed_mode(read, "drive")
    control = {"permissions": clean_permissions(PRESETS["control"])}
    assert allowed_mode(control, None) == "drive"
    assert allowed_mode(control, "guide") == "guide"


def test_policy_store_tokens_revoke_rotate_and_audit(tmp_path):
    store = PolicyStore(tmp_path / "policy.json", tmp_path / "audit.jsonl")
    client, token = store.create_client("Claude Desktop", PRESETS["tasks"])
    assert token.startswith("odmcp_") and len(token) > 30
    assert client["permissions"]["allow_run_task"] is True
    assert client["permissions"]["allow_drive"] is False
    # The raw token is never stored.
    raw = (tmp_path / "policy.json").read_text(encoding="utf-8")
    assert token not in raw
    assert store.authenticate(token)["id"] == client["id"]
    assert store.authenticate("wrong") is None
    with pytest.raises(ValueError):
        store.create_client("Claude Desktop", PRESETS["read"])
    # Permission change.
    updated = store.update_permissions(client["id"], PRESETS["read"])
    assert updated["permissions"]["allow_run_task"] is False
    # Rotate invalidates the old token.
    rotated = store.rotate_token(client["id"])
    assert rotated is not None
    new_client, new_token = rotated
    assert new_token != token
    assert store.authenticate(token) is None
    assert store.authenticate(new_token)["id"] == client["id"]
    # Revoke blocks the token.
    assert store.revoke(client["id"]) is True
    assert store.authenticate(new_token) is None
    # Audit log.
    store.audit(new_client, "opendive_observe", {}, ok=True, error=None, ms=12)
    store.audit(new_client, "opendive_act", {"lines": ["click 1 2"]}, ok=False, error="permission denied", ms=0)
    tail = store.audit_tail(10)
    assert len(tail) == 2 and tail[0]["tool"] == "opendive_observe" and tail[1]["ok"] is False
    assert tail[1]["error"] == "permission denied"
    # Persistence.
    reopened = PolicyStore(tmp_path / "policy.json", tmp_path / "audit.jsonl")
    assert reopened.get(client["id"])["revoked"] is True


# --------------------------------------------------------- real HTTP MCP server
def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


class FakeBrain:
    """Loopback control endpoint that answers the MCP bridge like the brain does."""

    def __init__(self, home: Path):
        self.home = home
        self.port = _free_port()
        self.token = "brain-token"
        self.calls: list[dict] = []
        self._loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._ready = threading.Event()

    def start(self) -> None:
        self._thread.start()
        self._ready.wait(5)

    def _run(self) -> None:
        asyncio.set_event_loop(self._loop)
        self._loop.run_until_complete(self._serve())

    async def _serve(self) -> None:
        async def handle(reader, writer):
            try:
                line = await reader.readline()
                req = json.loads(line)
                self.calls.append(req)
                op = req.get("op")
                if op == "tasks":
                    value = [{"task_id": 1, "title": "demo", "state": "done", "outcome": "completed"}]
                elif op == "run_task":
                    value = {"task_id": 2, "state": "queued"}
                elif op == "observe":
                    value = {"jpeg": base64.b64encode(b"\xff\xd8\xff\xd9").decode(), "seq": 1, "mode": "dry-run", "label": "Idle", "tasks": []}
                elif op == "stop":
                    value = {"ok": True}
                elif op == "act":
                    value = ["ok"]
                elif op == "decide":
                    value = [{"ok": True}]
                else:
                    value = {"ok": True, "op": op}
                writer.write(json.dumps({"value": value}).encode() + b"\n")
                await writer.drain()
            except Exception:
                pass
            finally:
                writer.close()

        server = await asyncio.start_server(handle, "127.0.0.1", self.port)
        directory = self.home / ".opendive"
        directory.mkdir(parents=True, exist_ok=True)
        (directory / f"control-{self.port}.json").write_text(json.dumps({"port": self.port, "token": self.token}), encoding="utf-8")
        self._ready.set()
        async with server:
            await server.serve_forever()


@pytest.fixture()
def mcp_env(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    brain = FakeBrain(home)
    brain.start()
    policy = tmp_path / "policy.json"
    audit = tmp_path / "audit.jsonl"
    store = PolicyStore(policy, audit)
    read_client, read_token = store.create_client("Reader", PRESETS["read"])
    task_client, task_token = store.create_client("Tasker", PRESETS["tasks"])
    control_client, control_token = store.create_client("Controller", PRESETS["control"])
    revoked_client, revoked_token = store.create_client("Revoked", PRESETS["control"])
    store.revoke(revoked_client["id"])
    port = _free_port()
    env = {k: v for k, v in os.environ.items() if not k.upper().endswith("_API_KEY")}
    env.update({
        "OPENDIVE_MCP_POLICY": str(policy),
        "OPENDIVE_MCP_AUDIT": str(audit),
        "OPENDIVE_PORT": str(brain.port),
        "HOME": str(home),
        "USERPROFILE": str(home),
    })
    env.pop("OPENDIVE_MCP_TOKEN", None)
    proc = subprocess.Popen(
        [sys.executable, "-I", "-B", "-m", "opendive.cli", "mcp", "--http", f"127.0.0.1:{port}"],
        env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
    )
    deadline = time.time() + 20
    while time.time() < deadline:
        if proc.poll() is not None:
            out = proc.stdout.read().decode("utf-8", "replace") if proc.stdout else ""
            raise RuntimeError("MCP server exited early: " + out[-800:])
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                break
        except OSError:
            time.sleep(0.15)
    else:
        proc.kill()
        raise RuntimeError("MCP server did not start")
    yield {"url": f"http://127.0.0.1:{port}/mcp", "brain": brain, "store": store, "audit": audit,
           "tokens": {"read": read_token, "tasks": task_token, "control": control_token, "revoked": revoked_token},
           "clients": {"read": read_client, "tasks": task_client, "control": control_client}}
    proc.terminate()
    try:
        proc.wait(timeout=5)
    except Exception:
        proc.kill()


async def _call_tool(url: str, token: str, name: str, arguments: dict | None = None):
    from mcp import ClientSession
    from mcp.client.streamable_http import streamable_http_client

    headers = {"Authorization": f"Bearer {token}"} if token else {}
    async with httpx.AsyncClient(headers=headers, timeout=20) as client:
        async with streamable_http_client(url, http_client=client) as (read, write, _sid):
            async with ClientSession(read, write) as session:
                await session.initialize()
                return await session.call_tool(name, arguments or {})


def _run(coro):
    return asyncio.run(coro)


def _exc_text(exc: BaseException) -> str:
    parts = [str(exc)]
    for sub in getattr(exc, "exceptions", []) or []:
        parts.append(_exc_text(sub))
    return " | ".join(parts)


def test_http_rejects_missing_and_revoked_tokens(mcp_env):
    url = mcp_env["url"]
    # No token at all.
    with pytest.raises(Exception) as exc:
        _run(_call_tool(url, "", "opendive_tasks"))
    assert "401" in _exc_text(exc.value) and "Unauthorized" in _exc_text(exc.value)
    # Revoked token.
    with pytest.raises(Exception) as exc2:
        _run(_call_tool(url, mcp_env["tokens"]["revoked"], "opendive_tasks"))
    assert "401" in _exc_text(exc2.value) and "Unauthorized" in _exc_text(exc2.value)
    # Unknown token.
    with pytest.raises(Exception) as exc3:
        _run(_call_tool(url, "odmcp_not-a-real-token", "opendive_tasks"))
    assert "401" in _exc_text(exc3.value)


def test_http_read_client_can_list_tasks_and_is_denied_actions(mcp_env):
    url = mcp_env["url"]
    token = mcp_env["tokens"]["read"]
    result = _run(_call_tool(url, token, "opendive_tasks"))
    assert not result.isError
    text = result.content[0].text
    assert "demo" in text
    # Real tool execution reached the fake brain.
    assert any(c.get("op") == "tasks" for c in mcp_env["brain"].calls)

    denied = _run(_call_tool(url, token, "opendive_run_task", {"text": "do something"}))
    assert denied.isError
    assert "permission denied" in denied.content[0].text.lower()
    denied_act = _run(_call_tool(url, token, "opendive_act", {"lines": ["click 10 10"]}))
    assert denied_act.isError and "permission denied" in denied_act.content[0].text.lower()
    denied_point = _run(_call_tool(url, token, "opendive_point", {"instruction": "Click OK"}))
    assert denied_point.isError and "permission denied" in denied_point.content[0].text.lower()


def test_http_task_client_runs_dry_run_and_cannot_drive(mcp_env):
    url = mcp_env["url"]
    token = mcp_env["tokens"]["tasks"]
    ok = _run(_call_tool(url, token, "opendive_run_task", {"text": "open settings"}))
    assert not ok.isError
    run_calls = [c for c in mcp_env["brain"].calls if c.get("op") == "run_task"]
    assert run_calls and run_calls[-1]["mode"] == "dry-run"  # capped to the client's max mode
    assert run_calls[-1]["text"] == "open settings"
    denied = _run(_call_tool(url, token, "opendive_run_task", {"text": "open settings", "mode": "drive"}))
    assert denied.isError and "permission denied" in denied.content[0].text.lower()
    # Task client has no act permission.
    denied_act = _run(_call_tool(url, token, "opendive_act", {"lines": ["click 10 10"]}))
    assert denied_act.isError and "permission denied" in denied_act.content[0].text.lower()


def test_http_control_client_can_act_and_audit_log_records_everything(mcp_env):
    url = mcp_env["url"]
    token = mcp_env["tokens"]["control"]
    res = _run(_call_tool(url, token, "opendive_act", {"lines": ["click 10 10"]}))
    assert not res.isError
    act_calls = [c for c in mcp_env["brain"].calls if c.get("op") == "act"]
    assert act_calls and act_calls[-1]["lines"] == ["click 10 10"]
    # A read-only client is denied and the denial is audited too.
    denied = _run(_call_tool(url, mcp_env["tokens"]["read"], "opendive_run_task", {"text": "do something"}))
    assert denied.isError
    # Audit log has allowed and denied entries with client names.
    lines = [json.loads(x) for x in mcp_env["audit"].read_text(encoding="utf-8").splitlines() if x.strip()]
    assert any(e["client"] == "Controller" and e["tool"] == "opendive_act" and e["ok"] for e in lines)
    assert any(e["client"] == "Reader" and e["tool"] == "opendive_run_task" and not e["ok"] and "permission denied" in e["error"] for e in lines)
    # Client stats updated (read the policy file the server child wrote).
    fresh = PolicyStore(mcp_env["audit"].with_name("policy.json"), mcp_env["audit"])
    clients = {c["name"]: c for c in fresh.clients()}
    assert clients["Controller"]["request_count"] >= 1
    assert clients["Controller"]["last_seen"] is not None


# ------------------------------------------------------------- McpManager (desktop)
class _FakeSecrets:
    def __init__(self):
        self.data: dict[str, str] = {}

    def get(self, name):
        return self.data.get(name)

    def set(self, name, value):
        self.data[name] = value


class _FakeEngine:
    def __init__(self):
        self._port = None
        self.secrets = _FakeSecrets()


def test_mcp_manager_starts_child_and_manages_clients(tmp_path):
    from opendive.desktop.mcp_manager import McpManager

    engine = _FakeEngine()
    mgr = McpManager(engine, engine.secrets, tmp_path)
    try:
        status = mgr.status()
        assert status["running"] is False
        assert any(c["kind"] == "stdio" for c in status["clients"])
        assert status["stdio"]["mcpServers"]["opendive"]["env"]["OPENDIVE_MCP_TOKEN"]
        mgr.start()
        status = mgr.status()
        assert status["running"] is True, status
        assert status["port"] and status["endpoint"].startswith("http://127.0.0.1:")
        # A real HTTP request without a token is refused by the child.
        r = httpx.post(status["endpoint"], json={}, timeout=5)
        assert r.status_code == 401
        out = mgr.create_client("Test client", PRESETS["read"])
        token = out["token"]
        r2 = httpx.post(status["endpoint"], json={}, headers={"Authorization": f"Bearer {token}"}, timeout=5)
        assert r2.status_code != 401
        assert mgr.revoke_client(out["client"]["id"]) is True
        r3 = httpx.post(status["endpoint"], json={}, headers={"Authorization": f"Bearer {token}"}, timeout=5)
        assert r3.status_code == 401
        # Disabling stops the child.
        status = mgr.set_config({"enabled": False})
        assert status["running"] is False
        # Re-enabling starts it again.
        status = mgr.set_config({"enabled": True})
        assert status["running"] is True
    finally:
        mgr.stop()
    assert mgr.status()["running"] is False
