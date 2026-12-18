"""MCP server manager for Opendive Desktop.

Runs the existing MCP server (``opendive.cli mcp --http 127.0.0.1:<port>``) as
a hidden child process, bound to loopback only, with per-client tokens and
permissions from :mod:`opendive.mcp.policy`. The child talks to the running
brain through its loopback control port (``OPENDIVE_PORT``).
"""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

from ..mcp.policy import PRESETS, PolicyStore, clean_permissions
from .paths import app_dir, atomic_write

CREATE_NO_WINDOW = 0x08000000
DEFAULT_PORT = 8766
STDIO_SECRET = "MCP_STDIO_TOKEN"


def _port_open(port: int, timeout: float = 0.25) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", int(port)), timeout=timeout):
            return True
    except OSError:
        return False


def _free_port(preferred: int) -> int:
    if not _port_open(preferred):
        return preferred
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


class McpManager:
    def __init__(self, engine, secret_store=None, data_dir: str | Path | None = None) -> None:
        self.engine = engine
        self.secrets = secret_store or getattr(engine, "secrets", None)
        self.dir = Path(data_dir) if data_dir else app_dir()
        self.dir.mkdir(parents=True, exist_ok=True)
        self.policy_path = self.dir / "mcp-policy.json"
        self.audit_path = self.dir / "mcp-audit.jsonl"
        self.config_path = self.dir / "mcp.json"
        self.log_path = self.dir / "mcp.log"
        self.store = PolicyStore(self.policy_path, self.audit_path)
        self._lock = threading.RLock()
        self._proc: subprocess.Popen | None = None
        self._port: int | None = None
        self._brain_port: int | None = None
        self._started_at: float | None = None
        self._error: str | None = None
        self._log_fh = None
        self._ensure_stdio_client()

    # ------------------------------------------------------------------ config
    def _load_config(self) -> dict[str, Any]:
        cfg = {"enabled": True, "http_enabled": True, "port": DEFAULT_PORT}
        try:
            raw = json.loads(self.config_path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                if isinstance(raw.get("enabled"), bool):
                    cfg["enabled"] = raw["enabled"]
                if isinstance(raw.get("http_enabled"), bool):
                    cfg["http_enabled"] = raw["http_enabled"]
                if isinstance(raw.get("port"), int) and 1024 <= raw["port"] <= 65535:
                    cfg["port"] = raw["port"]
        except (OSError, ValueError):
            pass
        return cfg

    def _save_config(self, cfg: dict[str, Any]) -> None:
        atomic_write(self.config_path, json.dumps(cfg, indent=2))

    def _ensure_stdio_client(self) -> None:
        """Create the local stdio client (for Claude Desktop, Cursor and other stdio clients)."""
        existing = next((c for c in self.store.clients() if c.get("kind") == "stdio" and not c.get("revoked")), None)
        token = None
        if self.secrets is not None:
            try:
                token = self.secrets.get(STDIO_SECRET)
            except Exception:
                token = None
        if existing is not None and token:
            return
        perms = dict(PRESETS["control"])
        perms["tools"] = list(PRESETS["control"]["tools"])
        if existing is not None:
            self.store.delete(existing["id"])
        client, token = self.store.create_client("Local stdio client", perms, kind="stdio")
        if self.secrets is not None:
            try:
                self.secrets.set(STDIO_SECRET, token)
            except Exception:
                pass

    def stdio_token(self) -> str:
        if self.secrets is not None:
            try:
                token = self.secrets.get(STDIO_SECRET)
                if token:
                    return token
            except Exception:
                pass
        return ""

    # ---------------------------------------------------------------- lifecycle
    def start(self) -> None:
        with self._lock:
            cfg = self._load_config()
            if not cfg["enabled"] or not cfg["http_enabled"]:
                return
            self._start_locked(cfg)

    def _start_locked(self, cfg: dict[str, Any]) -> None:
        self._stop_locked()
        brain_port = getattr(self.engine, "_port", None)
        port = _free_port(int(cfg.get("port") or DEFAULT_PORT))
        env = {k: v for k, v in os.environ.items() if not k.upper().endswith("_API_KEY")}
        env["OPENDIVE_MCP_POLICY"] = str(self.policy_path)
        env["OPENDIVE_MCP_AUDIT"] = str(self.audit_path)
        env["OPENDIVE_PORT"] = str(brain_port or 8765)
        env.pop("OPENDIVE_MCP_TOKEN", None)
        args = [sys.executable, "-I", "-B", "-m", "opendive.cli", "mcp", "--http", f"127.0.0.1:{port}"]
        creation = CREATE_NO_WINDOW if sys.platform == "win32" else 0
        try:
            self._log_fh = open(self.log_path, "a", encoding="utf-8")
            self._log_fh.write(f"\n--- start {time.strftime('%Y-%m-%d %H:%M:%S')} port {port} brain {brain_port} ---\n")
            self._log_fh.flush()
            self._proc = subprocess.Popen(
                args, stdin=subprocess.DEVNULL, stdout=self._log_fh, stderr=subprocess.STDOUT,
                cwd=str(self.dir), env=env, creationflags=creation, close_fds=True,
            )
        except OSError as exc:
            self._error = f"Cannot start the MCP server: {exc}"
            self._proc = None
            return
        self._port = port
        self._brain_port = brain_port
        self._started_at = time.time()
        self._error = None
        deadline = time.time() + 12.0
        while time.time() < deadline:
            if self._proc.poll() is not None:
                self._error = f"The MCP server stopped at once. See {self.log_path.name}."
                self._proc = None
                break
            if _port_open(port):
                break
            time.sleep(0.15)
        else:
            self._error = "The MCP server did not open its port in time."
        if cfg.get("port") != port:
            cfg = {**cfg, "port": port}
            self._save_config(cfg)

    def _stop_locked(self) -> None:
        proc = self._proc
        self._proc = None
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=4.0)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
        if self._log_fh is not None:
            try:
                self._log_fh.close()
            except Exception:
                pass
            self._log_fh = None
        self._port = None
        self._started_at = None

    def stop(self) -> None:
        with self._lock:
            self._stop_locked()

    def sync(self) -> None:
        """Restart the child when the brain port changed or the child died."""
        with self._lock:
            cfg = self._load_config()
            if not cfg["enabled"] or not cfg["http_enabled"]:
                if self._proc is not None:
                    self._stop_locked()
                return
            brain_port = getattr(self.engine, "_port", None)
            dead = self._proc is not None and self._proc.poll() is not None
            if self._proc is None or dead or (brain_port and brain_port != self._brain_port):
                self._start_locked(cfg)

    def set_config(self, patch: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            cfg = self._load_config()
            if "enabled" in patch:
                cfg["enabled"] = bool(patch["enabled"])
            if "http_enabled" in patch:
                cfg["http_enabled"] = bool(patch["http_enabled"])
            if "port" in patch:
                try:
                    port = int(patch["port"])
                except (TypeError, ValueError):
                    raise ValueError("port must be a whole number") from None
                if not 1024 <= port <= 65535:
                    raise ValueError("port must be between 1024 and 65535")
                cfg["port"] = port
            self._save_config(cfg)
            if cfg["enabled"] and cfg["http_enabled"]:
                self._start_locked(cfg)
            else:
                self._stop_locked()
        return self.status()

    # ------------------------------------------------------------------ clients
    def create_client(self, name: str, permissions: dict[str, Any] | None = None) -> dict[str, Any]:
        client, token = self.store.create_client(name, permissions)
        return {"client": client, "token": token}

    def update_client(self, client_id: str, permissions: dict[str, Any]) -> dict[str, Any] | None:
        return self.store.update_permissions(client_id, permissions)

    def revoke_client(self, client_id: str) -> bool:
        return self.store.revoke(client_id)

    def rotate_client(self, client_id: str) -> dict[str, Any] | None:
        out = self.store.rotate_token(client_id)
        if out is None:
            return None
        client, token = out
        return {"client": client, "token": token}

    def delete_client(self, client_id: str) -> bool:
        client = self.store.get(client_id)
        if client and client.get("kind") == "stdio":
            raise ValueError("the local stdio client cannot be deleted")
        return self.store.delete(client_id)

    def stdio_config(self) -> dict[str, Any]:
        token = self.stdio_token()
        env = {
            "OPENDIVE_MCP_POLICY": str(self.policy_path),
            "OPENDIVE_MCP_AUDIT": str(self.audit_path),
            "OPENDIVE_PORT": str(getattr(self.engine, "_port", None) or 8765),
            "OPENDIVE_MCP_TOKEN": token,
        }
        return {
            "mcpServers": {
                "opendive": {
                    "command": sys.executable,
                    "args": ["-I", "-B", "-m", "opendive.cli", "mcp"],
                    "env": env,
                }
            }
        }

    # ------------------------------------------------------------------- status
    def status(self) -> dict[str, Any]:
        with self._lock:
            cfg = self._load_config()
            running = self._proc is not None and self._proc.poll() is None
            port = self._port
            pid = self._proc.pid if running and self._proc is not None else None
            started = self._started_at
            error = self._error
        return {
            "config": cfg,
            "running": running,
            "pid": pid,
            "port": port,
            "started": started,
            "error": error,
            "endpoint": f"http://127.0.0.1:{port}/mcp" if running and port else None,
            "brain_port": getattr(self.engine, "_port", None),
            "clients": self.store.clients(),
            "audit": list(reversed(self.store.audit_tail(60))),
            "presets": {k: {"label": v["label"], "permissions": clean_permissions(v)} for k, v in PRESETS.items()},
            "stdio": self.stdio_config(),
            "log_path": str(self.log_path),
        }
