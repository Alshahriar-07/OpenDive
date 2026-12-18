"""Chat history for the agentic workspace (SQLite in the app data folder)."""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

from .scheduler import parse_schedule, workflow_name_from_prompt

SCHEMA = """
CREATE TABLE IF NOT EXISTS messages (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  role TEXT NOT NULL,
  kind TEXT NOT NULL DEFAULT 'message',
  text TEXT NOT NULL,
  created REAL NOT NULL,
  meta TEXT
);
"""


class ChatStore:
    def __init__(self, path: str | Path) -> None:
        self.path = str(path)
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self.db = sqlite3.connect(self.path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        with self._lock:
            self.db.executescript(SCHEMA)
            self.db.commit()

    def close(self) -> None:
        with self._lock:
            self.db.close()

    @staticmethod
    def _row(row: sqlite3.Row) -> dict[str, Any]:
        d = dict(row)
        try:
            d["meta"] = json.loads(d["meta"]) if d.get("meta") else None
        except ValueError:
            d["meta"] = None
        return d

    def add(self, role: str, text: str, kind: str = "message", meta: dict[str, Any] | None = None) -> dict[str, Any]:
        role = role if role in ("user", "assistant", "system") else "system"
        text = str(text or "")
        now = time.time()
        with self._lock:
            cur = self.db.execute(
                "INSERT INTO messages (role, kind, text, created, meta) VALUES (?,?,?,?,?)",
                (role, kind, text, now, json.dumps(meta, ensure_ascii=False) if meta else None),
            )
            self.db.commit()
            msg_id = int(cur.lastrowid)
        return {"id": msg_id, "role": role, "kind": kind, "text": text, "created": now, "meta": meta}

    def list(self, limit: int = 300) -> list[dict[str, Any]]:
        limit = max(1, min(1000, int(limit)))
        with self._lock:
            rows = self.db.execute("SELECT * FROM messages ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [self._row(r) for r in reversed(rows)]

    def clear(self) -> None:
        with self._lock:
            self.db.execute("DELETE FROM messages")
            self.db.commit()


def workflow_intent(text: str, *, now: float | None = None) -> dict[str, Any] | None:
    """If ``text`` starts with a schedule phrase and a task, return a draft workflow.

    The draft is shown to the user for confirmation before anything is saved.
    """
    raw = str(text or "").strip()
    if not raw:
        return None
    schedule, rest = parse_schedule(raw, now=now)
    if not schedule:
        return None
    prompt = rest.strip()
    if len(prompt) < 3:
        return None
    return {
        "name": workflow_name_from_prompt(prompt),
        "prompt": prompt,
        "schedule": schedule,
        "source_text": raw,
    }
