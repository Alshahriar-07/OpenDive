"""OpenDive MCP tools. The app is the only live input backend.

When ``OPENDIVE_MCP_POLICY`` points at a policy file (the desktop app sets it),
each request is authenticated against a per-client token and every tool call
is checked against that client's permissions and written to the audit log.
Without a policy file the server keeps the original single-token behavior.
"""

import asyncio
import contextvars
import hmac
import json
import os
import sys
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.server import Settings
from mcp.types import ImageContent, TextContent
from starlette.responses import Response
from pydantic import BaseModel, Field

from ..config import load_config
from ..server import Session, socket_path
from .policy import PolicyStore, allowed_mode, check_tool

Mode = Literal["dry-run", "background", "drive", "guide"]

_client_var: contextvars.ContextVar = contextvars.ContextVar("opendive_mcp_client", default=None)
_stdio_client: dict | None = None
_policy: PolicyStore | None = None


def _policy_store() -> PolicyStore | None:
    global _policy
    path = os.environ.get("OPENDIVE_MCP_POLICY", "")
    if not path:
        return None
    if _policy is None or _policy.path != path:
        _policy = PolicyStore(path, audit_path=os.environ.get("OPENDIVE_MCP_AUDIT") or None)
    return _policy


def _client() -> dict | None:
    client = _client_var.get()
    return client if client is not None else _stdio_client


@asynccontextmanager
async def _audit(tool: str, args: dict | None = None):
    """Check the client's permission for ``tool`` and write one audit entry."""
    store = _policy_store()
    client = _client()
    started = time.monotonic()
    if store is not None:
        err = "unauthorized: no client identity" if client is None else check_tool(client, tool, args)
        if err:
            if client is not None:
                store.audit(client, tool, args, ok=False, error=err, ms=0)
            raise ValueError(err)
    ok = False
    error = None
    try:
        yield
        ok = True
    except Exception as exc:
        error = str(exc)[:300]
        raise
    finally:
        if store is not None and client is not None:
            store.audit(client, tool, args, ok=ok, error=error, ms=int((time.monotonic() - started) * 1000))


class LocalHTTP(FastMCP):
    def streamable_http_app(self):
        store = _policy_store()
        token = os.environ.get("OPENDIVE_MCP_TOKEN", "")
        expected = ("Bearer " + token).encode()
        if store is None and (len(token) < 32 or not token.isascii() or not token.isprintable() or " " in token):
            raise ValueError("Set OPENDIVE_MCP_TOKEN to a random token (32+ printable ASCII characters, no spaces)")
        app = super().streamable_http_app()

        def authenticate(next_app):
            async def handle(scope, receive, send):
                if scope["type"] == "http":
                    values = [v for k, v in scope["headers"] if k.lower() == b"authorization"]
                    if store is not None:
                        raw = values[0] if len(values) == 1 and values[0].lower().startswith(b"bearer ") else b""
                        client = store.authenticate(raw[7:].decode("utf-8", "ignore").strip()) if raw else None
                        if client is None:
                            return await Response(status_code=401, headers={"WWW-Authenticate": "Bearer"})(
                                scope, receive, send
                            )
                        reset = _client_var.set(client)
                        try:
                            await next_app(scope, receive, send)
                        finally:
                            _client_var.reset(reset)
                        return
                    if len(values) != 1 or not hmac.compare_digest(values[0], expected):
                        return await Response(status_code=401, headers={"WWW-Authenticate": "Bearer"})(
                            scope, receive, send
                        )
                await next_app(scope, receive, send)

            return handle

        app.add_middleware(authenticate)
        return app


class Decision(BaseModel):
    name: str
    kind: Literal["predicate", "choice", "score"]
    instructions: str
    options: list[str] | None = None
    levels: int | None = Field(None, ge=2, le=10)


class Bridge:
    def __init__(self):
        self.local = None

    async def close(self):
        if self.local:
            await self.local.close()
            self.local = None

    @staticmethod
    async def _open_windows(path):
        """(reader, writer, token) for the brain's loopback control port, or
        None when no brain is running (missing, stale or malformed endpoint)."""
        try:
            endpoint = json.loads(Path(path).read_text(encoding="utf-8"))
            port, token = int(endpoint["port"]), endpoint["token"]
            if not isinstance(token, str):
                return None
            async with asyncio.timeout(5):
                reader, writer = await asyncio.open_connection("127.0.0.1", port, limit=16 << 20)
        except (OSError, ValueError, KeyError, TypeError, TimeoutError):
            return None
        return reader, writer, token

    async def call(self, op, **args):
        path = socket_path(int(os.getenv("OPENDIVE_PORT", "8765")))
        conn = None
        if sys.platform == "win32":
            conn = await self._open_windows(path)
        else:
            try:
                reader, writer = await asyncio.open_unix_connection(path, limit=16 << 20)
                conn = reader, writer, None
            except (FileNotFoundError, ConnectionRefusedError):
                pass
        if conn is not None:
            reader, writer, token = conn
            request = dict(op=op, **args)
            if token is not None:
                request["token"] = token
            try:
                writer.write(json.dumps(request).encode() + b"\n")
                await writer.drain()
                response = json.loads(await reader.readline())
            finally:
                writer.close()
            if token is not None and response.get("error") == "unauthorized":
                response = {}  # endpoint file from an older run: use the local session
            if "error" in response:
                raise ValueError(response["error"])
            if "value" in response:
                await self.close()
                return response["value"]
        if not self.local:
            self.local = Session(load_config())
        return await self.local.call(op, **args)


def build(bridge=None, host="127.0.0.1", port=8766, *, http=False):
    global _stdio_client
    bridge = bridge or Bridge()
    store = _policy_store()
    if store is not None and not http:
        token = os.environ.get("OPENDIVE_MCP_TOKEN", "")
        _stdio_client = store.authenticate(token) if token else None

    @asynccontextmanager
    async def lifespan(server):
        try:
            yield {}
        finally:
            await bridge.close()

    # Resolve the SDK lifespan forward reference before settings validation.
    Settings.model_rebuild()
    server = LocalHTTP if http else FastMCP
    m = server(
        "opendive",
        host=host,
        port=port,
        stateless_http=http,
        lifespan=None if http else lifespan,
    )

    @m.tool()
    async def opendive_observe():
        """Return the latest JPEG, frame sequence, mode, label and task states."""
        async with _audit("opendive_observe"):
            data = await bridge.call("observe")
            jpeg = data.pop("jpeg")
            return [
                TextContent(type="text", text=json.dumps(data)),
                ImageContent(type="image", data=jpeg, mimeType="image/jpeg"),
            ]

    @m.tool()
    async def opendive_run_task(
        text: str,
        mode: Mode | None = None,
        provider: str | None = None,
        decider: str | None = None,
    ) -> dict:
        """Start a task in `mode`, or in the app's current mode (Background by default; dry-run
        without the app). Poll opendive_task_status with task_id. Drive needs explicit app consent."""
        async with _audit("opendive_run_task", {"text": text[:120], "mode": mode, "provider": provider, "decider": decider}):
            client = _client()
            if client is not None:
                mode = allowed_mode(client, mode)
            return await bridge.call("run_task", text=text, mode=mode, provider=provider, decider=decider)

    @m.tool()
    async def opendive_task_status(id: int) -> dict:
        """Look up one task by the numeric task_id opendive_run_task returned, as `id`: its state,
        notes and outcome ("needs_input" when it ended on a question for the user,
        "completed", "stopped", or null while running). Treat the id as an opaque number. After a reconnect, a brain restart
        or an upgrade an earlier id may be unknown; then its outcome is unavailable, so check
        what actually happened before submitting the task again. An unknown id never answers
        for another task."""
        async with _audit("opendive_task_status", {"id": id}):
            return await bridge.call("task_status", id=id)

    @m.tool()
    async def opendive_tasks() -> list[dict]:
        """List this session's active, queued, done and stopped tasks. Each has `outcome`:
        "needs_input" (done on a question for the user: bring it back to them), "completed",
        "stopped", or null while active or queued."""
        async with _audit("opendive_tasks"):
            return await bridge.call("tasks")

    @m.tool()
    async def opendive_act(lines: list[str]) -> list[str]:
        """Run validated command lines in order through safety in the current mode. Coordinates are JPEG pixels."""
        async with _audit("opendive_act", {"lines": lines[:20]}):
            return await bridge.call("act", lines=lines)

    @m.tool()
    async def opendive_point(instruction: str) -> list[str]:
        """Hand one short mouse step, e.g. 'Click the "Apply" button', to the pointer lane (Dexter).
        Its clicks, moves and scrolls run through safety in the current mode. Needs OPENDIVE_POINTER
        and a client capturing one target app."""
        async with _audit("opendive_point", {"instruction": instruction[:160]}):
            instruction = instruction.strip()
            if not instruction:
                # Otherwise the empty line reaches the command parser and comes back
                # as "invalid command batch", which names neither the tool nor the argument.
                raise ValueError("point needs an instruction, e.g. 'Click the \"Apply\" button'")
            quoted = instruction.replace("\\", "\\\\").replace('"', '\\"')
            return await bridge.call("act", lines=[f'point "{quoted}"'])

    @m.tool()
    async def opendive_decide(questions: list[Decision]) -> list[dict]:
        """Ask predicate, choice (options) or score (levels) questions about the screen without acting."""
        async with _audit("opendive_decide", {"count": len(questions)}):
            return await bridge.call("decide", questions=[q.model_dump() for q in questions])

    @m.tool()
    async def opendive_stop() -> dict:
        """Cancel the current task and pending commands. A fresh frame is required to resume."""
        async with _audit("opendive_stop"):
            return await bridge.call("stop")

    @m.tool()
    async def opendive_set_mode(mode: Mode) -> dict:
        """Select a supported input mode while idle. Only the app can grant drive consent."""
        async with _audit("opendive_set_mode", {"mode": mode}):
            client = _client()
            if client is not None:
                allowed_mode(client, mode)
            return await bridge.call("set_mode", mode=mode)

    return m


def run(http):
    if not http:
        return build().run()
    host, port = http.rsplit(":", 1)
    if host != "127.0.0.1":
        raise ValueError("MCP HTTP requires 127.0.0.1")

    async def serve_http():
        # A shared local brain must survive individual stateless HTTP requests.
        bridge = Bridge()
        try:
            await build(bridge, host, int(port), http=True).run_streamable_http_async()
        finally:
            await bridge.close()

    asyncio.run(serve_http())
