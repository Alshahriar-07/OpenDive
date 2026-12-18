"""Client permissions, tokens and audit log for the OpenDive MCP server.

Used when ``OPENDIVE_MCP_POLICY`` points at a policy file (the desktop app
manages it). Without it the server keeps its original single-token behavior.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import threading
import time
from pathlib import Path
from typing import Any

TOOL_NAMES = [
    "opendive_observe",
    "opendive_run_task",
    "opendive_task_status",
    "opendive_tasks",
    "opendive_act",
    "opendive_point",
    "opendive_decide",
    "opendive_stop",
    "opendive_set_mode",
]

READ_ONLY_TOOLS = ["opendive_observe", "opendive_task_status", "opendive_tasks", "opendive_decide", "opendive_stop"]

PRESETS: dict[str, dict[str, Any]] = {
    "read": {
        "label": "Read only",
        "tools": list(READ_ONLY_TOOLS),
        "allow_run_task": False, "allow_act": False, "allow_point": False, "allow_stop": True,
        "allow_set_mode": False, "allow_drive": False, "allow_background": False, "max_mode": "dry-run",
    },
    "tasks": {
        "label": "Tasks in dry run",
        "tools": list(TOOL_NAMES),
        "allow_run_task": True, "allow_act": False, "allow_point": False, "allow_stop": True,
        "allow_set_mode": True, "allow_drive": False, "allow_background": False, "max_mode": "dry-run",
    },
    "control": {
        "label": "Full control (safety checks stay on)",
        "tools": list(TOOL_NAMES),
        "allow_run_task": True, "allow_act": True, "allow_point": True, "allow_stop": True,
        "allow_set_mode": True, "allow_drive": True, "allow_background": True, "max_mode": "drive",
    },
}


def clean_permissions(data: dict[str, Any] | None) -> dict[str, Any]:
    """Validate and normalize a permissions object (safe defaults)."""
    base = dict(PRESETS["read"])
    base["tools"] = list(READ_ONLY_TOOLS)
    if not isinstance(data, dict):
        return base
    tools = data.get("tools")
    if isinstance(tools, list):
        base["tools"] = [t for t in TOOL_NAMES if t in tools]
    for key in ("allow_run_task", "allow_act", "allow_point", "allow_stop", "allow_set_mode", "allow_drive", "allow_background"):
        if key in data:
            base[key] = bool(data[key])
    max_mode = data.get("max_mode")
    if max_mode in ("dry-run", "guide", "drive", "background"):
        base["max_mode"] = max_mode
    # A client that may not drive cannot ask for drive or background mode.
    if not base["allow_drive"]:
        if base["max_mode"] in ("drive", "background"):
            base["max_mode"] = "guide" if base["max_mode"] == "background" else "dry-run"
        base["allow_background"] = False
    return base


def check_tool(client: dict[str, Any], tool: str, args: dict[str, Any] | None = None) -> str | None:
    """None when the client may call ``tool``, else a short denial message."""
    if not client or client.get("revoked"):
        return "unauthorized: this client token is revoked"
    perms = client.get("permissions") or {}
    tools = perms.get("tools")
    if isinstance(tools, list) and tool not in tools:
        return f"permission denied: {tool} is not allowed for this client"
    if tool == "opendive_run_task" and not perms.get("allow_run_task"):
        return "permission denied: run_task is off for this client"
    if tool == "opendive_act" and not perms.get("allow_act"):
        return "permission denied: act is off for this client"
    if tool == "opendive_point" and not perms.get("allow_point"):
        return "permission denied: point is off for this client"
    if tool == "opendive_set_mode" and not perms.get("allow_set_mode"):
        return "permission denied: set_mode is off for this client"
    if tool == "opendive_stop" and perms.get("allow_stop") is False:
        return "permission denied: stop is off for this client"
    return None


def allowed_mode(client: dict[str, Any], mode: str | None) -> str:
    """The mode a client may run in; raises ValueError when it asks for more."""
    perms = client.get("permissions") or {}
    allowed = {"dry-run", "guide"}
    if perms.get("allow_drive"):
        allowed.add("drive")
    if perms.get("allow_background"):
        allowed.add("background")
    if mode is None:
        want = perms.get("max_mode") or "dry-run"
        return want if want in allowed else "dry-run"
    if mode not in allowed:
        raise ValueError(f"permission denied: this client may not use {mode} mode")
    return mode


def summarize_args(args: dict[str, Any] | None, limit: int = 240) -> str:
    if not args:
        return ""
    try:
        text = json.dumps(args, ensure_ascii=False, default=str)
    except Exception:
        text = str(args)
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


class PolicyStore:
    """Clients, hashed tokens, permissions and the audit log (JSON + JSONL)."""

    def __init__(self, path: str | Path, audit_path: str | Path | None = None) -> None:
        self.path = str(path)
        self.audit_path = str(audit_path) if audit_path else str(Path(self.path).with_name("mcp-audit.jsonl"))
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._data = self._load()
        self._mtime = self._file_mtime()

    def _file_mtime(self) -> float:
        try:
            return os.path.getmtime(self.path)
        except OSError:
            return 0.0

    def _refresh(self) -> None:
        """Reload when another process (the desktop app) changed the policy file."""
        m = self._file_mtime()
        if m != self._mtime:
            self._data = self._load()
            self._mtime = m

    def _load(self) -> dict[str, Any]:
        try:
            data = json.loads(Path(self.path).read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("clients"), list):
                return data
        except (OSError, ValueError):
            pass
        return {"clients": []}

    def _save(self) -> None:
        tmp = Path(self.path).with_suffix(".tmp")
        tmp.write_text(json.dumps(self._data, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, self.path)
        self._mtime = self._file_mtime()

    # ----------------------------------------------------------------- clients
    def clients(self) -> list[dict[str, Any]]:
        with self._lock:
            self._refresh()
            return [self._public(c) for c in self._data["clients"]]

    @staticmethod
    def _public(c: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": c["id"], "name": c["name"], "token_prefix": c.get("token_prefix", ""),
            "permissions": c.get("permissions") or clean_permissions(None),
            "created": c.get("created"), "last_seen": c.get("last_seen"),
            "revoked": bool(c.get("revoked")), "request_count": int(c.get("request_count") or 0),
            "sessions": int(c.get("sessions") or 0), "kind": c.get("kind") or "http",
        }

    def get(self, client_id: str) -> dict[str, Any] | None:
        with self._lock:
            self._refresh()
            for c in self._data["clients"]:
                if c["id"] == client_id:
                    return self._public(c)
        return None

    def create_client(self, name: str, permissions: dict[str, Any] | None = None, *, kind: str = "http",
                      token: str | None = None) -> tuple[dict[str, Any], str]:
        name = str(name or "").strip()
        if not name:
            raise ValueError("client name cannot be blank")
        if len(name) > 80:
            raise ValueError("client name is too long (max 80 characters)")
        token = token or ("odmcp_" + secrets.token_urlsafe(32))
        perms = clean_permissions(permissions)
        with self._lock:
            self._refresh()
            if any(c["name"].lower() == name.lower() and not c.get("revoked") for c in self._data["clients"]):
                raise ValueError("a client with this name already exists")
            client = {
                "id": "c_" + secrets.token_hex(6), "name": name, "kind": kind,
                "token_hash": _hash(token), "token_prefix": token[:10] + "…",
                "permissions": perms, "created": time.time(), "last_seen": None,
                "revoked": False, "request_count": 0, "sessions": 0,
            }
            self._data["clients"].append(client)
            self._save()
            return self._public(client), token

    def update_permissions(self, client_id: str, permissions: dict[str, Any]) -> dict[str, Any] | None:
        with self._lock:
            self._refresh()
            for c in self._data["clients"]:
                if c["id"] == client_id:
                    c["permissions"] = clean_permissions(permissions)
                    self._save()
                    return self._public(c)
        return None

    def rotate_token(self, client_id: str) -> tuple[dict[str, Any], str] | None:
        token = "odmcp_" + secrets.token_urlsafe(32)
        with self._lock:
            self._refresh()
            for c in self._data["clients"]:
                if c["id"] == client_id:
                    c["token_hash"] = _hash(token)
                    c["token_prefix"] = token[:10] + "…"
                    c["revoked"] = False
                    self._save()
                    return self._public(c), token
        return None

    def revoke(self, client_id: str) -> bool:
        with self._lock:
            self._refresh()
            for c in self._data["clients"]:
                if c["id"] == client_id:
                    c["revoked"] = True
                    self._save()
                    return True
        return False

    def delete(self, client_id: str) -> bool:
        with self._lock:
            self._refresh()
            before = len(self._data["clients"])
            self._data["clients"] = [c for c in self._data["clients"] if c["id"] != client_id]
            if len(self._data["clients"]) != before:
                self._save()
                return True
        return False

    def authenticate(self, token: str | None) -> dict[str, Any] | None:
        if not token:
            return None
        digest = _hash(token)
        with self._lock:
            self._refresh()
            for c in self._data["clients"]:
                if hmac.compare_digest(c.get("token_hash", ""), digest):
                    if c.get("revoked"):
                        return None
                    c["last_seen"] = time.time()
                    c["sessions"] = int(c.get("sessions") or 0) + 1
                    self._save()
                    return self._public(c)
        return None

    def touch(self, client_id: str) -> None:
        with self._lock:
            self._refresh()
            for c in self._data["clients"]:
                if c["id"] == client_id:
                    c["last_seen"] = time.time()
                    c["request_count"] = int(c.get("request_count") or 0) + 1
                    self._save()
                    return

    # ------------------------------------------------------------------- audit
    def audit(self, client: dict[str, Any], tool: str, args: dict[str, Any] | None, *, ok: bool, error: str | None, ms: int) -> None:
        entry = {
            "time": time.time(), "client_id": client.get("id"), "client": client.get("name"),
            "tool": tool, "args": summarize_args(args), "ok": bool(ok), "error": error, "ms": int(ms),
        }
        try:
            with self._lock:
                with open(self.audit_path, "a", encoding="utf-8") as fh:
                    fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
            self.touch(str(client.get("id") or ""))
        except OSError:
            pass

    def audit_tail(self, limit: int = 60) -> list[dict[str, Any]]:
        limit = max(1, min(500, int(limit)))
        try:
            with open(self.audit_path, "r", encoding="utf-8") as fh:
                lines = fh.readlines()[-limit:]
        except OSError:
            return []
        out = []
        for line in lines:
            try:
                out.append(json.loads(line))
            except ValueError:
                continue
        return out
