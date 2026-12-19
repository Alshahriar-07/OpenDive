"""One-time data migrations for the desktop app.

v2.1 (MCP removal): the optional MCP server was deleted from OpenDive. On the
first v2.1 launch the old MCP config, per-client token policy, audit log and
the stored stdio token are removed from the user's config without a dialog.
The cleanup is idempotent; a marker in ``migrations.json`` records that it ran.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

from .paths import atomic_write

log = logging.getLogger(__name__)

MCP_FILES = ("mcp.json", "mcp-policy.json", "mcp-audit.jsonl", "mcp.log")
MCP_SECRET = "MCP_STDIO_TOKEN"
MCP_SETTING_KEYS = ("mcp", "mcp_port", "mcp_enabled", "mcp_http_enabled", "mcp_server")


def _load_markers(path: Path) -> dict:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return raw if isinstance(raw, dict) else {}


def migrate_v21_mcp_cleanup(data_dir: Path, secret_store=None) -> bool:
    """Delete leftover MCP settings and stored client tokens once.

    Returns True when the migration ran in this call (marker written), False
    when it had already run.
    """
    marker_path = data_dir / "migrations.json"
    markers = _load_markers(marker_path)
    if markers.get("v2.1_mcp_removed"):
        return False
    removed: list[str] = []
    for name in MCP_FILES:
        target = data_dir / name
        try:
            if target.is_file():
                target.unlink()
                removed.append(name)
        except OSError:
            log.exception("could not delete old MCP file %s", target)
    if secret_store is not None:
        try:
            if secret_store.delete(MCP_SECRET):
                removed.append("secret:" + MCP_SECRET)
        except Exception:
            log.exception("could not delete old MCP token")
    settings_path = data_dir / "settings.json"
    try:
        raw = json.loads(settings_path.read_text(encoding="utf-8"))
        if isinstance(raw, dict) and any(k in raw for k in MCP_SETTING_KEYS):
            for key in MCP_SETTING_KEYS:
                raw.pop(key, None)
            atomic_write(settings_path, json.dumps(raw, indent=2, sort_keys=True))
            removed.append("settings.json")
    except (OSError, ValueError):
        pass
    markers["v2.1_mcp_removed"] = True
    try:
        atomic_write(marker_path, json.dumps(markers, indent=2, sort_keys=True))
    except OSError:
        log.exception("could not write migration marker")
    if removed:
        log.info("v2.1 MCP cleanup removed: %s", ", ".join(removed))
    return True
