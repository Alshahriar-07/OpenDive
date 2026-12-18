"""Persistent scheduled workflows for Opendive Desktop.

Workflows live in SQLite (``workflows.db`` in the app data folder) so they
survive restarts. A background thread claims due workflows, submits their
prompt to the running brain through the engine, follows the task to its end
and records the run in history.

Schedules are evaluated in the workflow's timezone: ``local`` (this PC's
clock, including daylight saving) or a fixed UTC offset such as ``+06:00``.
The app must be running for a workflow to fire; a missed run is caught up
once on the next start when catch-up is enabled.
"""

from __future__ import annotations

import re
import sqlite3
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

WEEKDAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
_WEEKDAY_WORDS = {
    "monday": 0, "mon": 0, "tuesday": 1, "tue": 1, "tues": 1, "wednesday": 2, "wed": 2,
    "thursday": 3, "thu": 3, "thur": 3, "thurs": 3, "friday": 4, "fri": 4,
    "saturday": 5, "sat": 5, "sunday": 6, "sun": 6,
}
RETRY_COUNTS = {"none": 0, "retry_once": 1, "retry_twice": 2}
RETRY_DELAY_S = 60.0
TASK_START_TIMEOUT_S = 45.0
TASK_RUN_TIMEOUT_S = 15 * 60.0
LEASE_S = 300.0
MISSED_GRACE_S = 120.0  # a run later than this is a missed run

SCHEMA = """
CREATE TABLE IF NOT EXISTS workflows (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL,
  prompt TEXT NOT NULL,
  schedule_kind TEXT NOT NULL CHECK (schedule_kind IN ('interval','daily','weekly','once')),
  interval_minutes INTEGER,
  time_of_day TEXT,
  weekdays TEXT,
  run_at REAL,
  timezone TEXT NOT NULL DEFAULT 'local',
  mode TEXT,
  enabled INTEGER NOT NULL DEFAULT 1,
  created REAL NOT NULL,
  updated REAL NOT NULL,
  next_run REAL,
  last_run REAL,
  last_status TEXT,
  last_error TEXT,
  last_task_id TEXT,
  run_count INTEGER NOT NULL DEFAULT 0,
  fail_count INTEGER NOT NULL DEFAULT 0,
  retry_policy TEXT NOT NULL DEFAULT 'none',
  retries_left INTEGER NOT NULL DEFAULT 0,
  catch_up INTEGER NOT NULL DEFAULT 1,
  lease_until REAL
);
CREATE TABLE IF NOT EXISTS workflow_runs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  workflow_id INTEGER NOT NULL,
  started REAL NOT NULL,
  finished REAL,
  status TEXT NOT NULL,
  trigger TEXT NOT NULL DEFAULT 'schedule',
  task_id TEXT,
  detail TEXT,
  error TEXT
);
CREATE INDEX IF NOT EXISTS runs_by_workflow ON workflow_runs(workflow_id, id);
"""


# ------------------------------------------------------------------ timezone
def tzinfo_for(name: str | None):
    """A tzinfo for 'local' (None: system local clock), 'UTC' or '+HH:MM'."""
    if not name or name == "local":
        return None
    if name.upper() == "UTC":
        return timezone.utc
    m = re.match(r"^([+-])(\d{1,2}):?(\d{2})$", name.strip())
    if m:
        sign = 1 if m.group(1) == "+" else -1
        return timezone(sign * timedelta(hours=int(m.group(2)), minutes=int(m.group(3))))
    return None


def now_in(tzname: str | None) -> datetime:
    tz = tzinfo_for(tzname)
    return datetime.now(tz) if tz is not None else datetime.now().astimezone()


def _parse_hhmm(text: str | None) -> tuple[int, int] | None:
    if not text:
        return None
    m = re.match(r"^(\d{1,2}):(\d{2})$", str(text).strip())
    if not m:
        return None
    h, mi = int(m.group(1)), int(m.group(2))
    if 0 <= h <= 23 and 0 <= mi <= 59:
        return h, mi
    return None


def compute_next(schedule: dict[str, Any], after_ts: float) -> float | None:
    """The first run time strictly after ``after_ts`` (epoch seconds), or None."""
    kind = schedule.get("schedule_kind")
    tzname = schedule.get("timezone") or "local"
    tz = tzinfo_for(tzname)
    if kind == "interval":
        minutes = int(schedule.get("interval_minutes") or 0)
        if minutes <= 0:
            return None
        return after_ts + minutes * 60.0
    if kind == "once":
        run_at = schedule.get("run_at")
        if run_at is None:
            return None
        run_at = float(run_at)
        return run_at if run_at > after_ts else None
    hm = _parse_hhmm(schedule.get("time_of_day") or "09:00")
    if hm is None:
        return None
    base = datetime.fromtimestamp(after_ts, tz) if tz is not None else datetime.fromtimestamp(after_ts).astimezone()
    if kind == "daily":
        cand = base.replace(hour=hm[0], minute=hm[1], second=0, microsecond=0)
        if cand <= base:
            cand = cand + timedelta(days=1)
        return cand.timestamp()
    if kind == "weekly":
        days = schedule.get("weekdays") or []
        days = sorted({int(d) for d in days if 0 <= int(d) <= 6})
        if not days:
            return None
        for offset in range(0, 8):
            day = base + timedelta(days=offset)
            if day.weekday() not in days:
                continue
            cand = day.replace(hour=hm[0], minute=hm[1], second=0, microsecond=0)
            if cand > base:
                return cand.timestamp()
        return None
    return None


def describe_schedule(schedule: dict[str, Any]) -> str:
    kind = schedule.get("schedule_kind")
    tzname = schedule.get("timezone") or "local"
    tzlabel = "local time" if tzname == "local" else ("UTC" if tzname.upper() == "UTC" else f"UTC{tzname}")
    if kind == "interval":
        minutes = int(schedule.get("interval_minutes") or 0)
        if minutes % 60 == 0 and minutes >= 60:
            n = minutes // 60
            return f"Every {'hour' if n == 1 else f'{n} hours'}"
        return f"Every {'minute' if minutes == 1 else f'{minutes} minutes'}"
    hm = schedule.get("time_of_day") or "09:00"
    if kind == "daily":
        return f"Every day at {hm} ({tzlabel})"
    if kind == "weekly":
        days = sorted({int(d) for d in (schedule.get("weekdays") or [])})
        names = ", ".join(WEEKDAY_NAMES[d] for d in days if 0 <= d <= 6)
        return f"Every {names} at {hm} ({tzlabel})"
    if kind == "once":
        run_at = schedule.get("run_at")
        if run_at is None:
            return "Once"
        dt = datetime.fromtimestamp(float(run_at), tzinfo_for(tzname)) if tzinfo_for(tzname) else datetime.fromtimestamp(float(run_at)).astimezone()
        return f"Once on {dt.strftime('%Y-%m-%d %H:%M')} ({tzlabel})"
    return "Unknown schedule"


# ---------------------------------------------------------------- validation
def validate_workflow(data: dict[str, Any], *, partial: bool = False) -> dict[str, Any]:
    out: dict[str, Any] = {}
    if not isinstance(data, dict):
        raise ValueError("workflow must be an object")

    def text(key: str, limit: int, required: bool = True) -> str | None:
        if key not in data:
            if required and not partial:
                raise ValueError(f"{key} is required")
            return None
        val = data[key]
        if not isinstance(val, str) or not val.strip():
            raise ValueError(f"{key} cannot be blank")
        val = val.strip()
        if len(val) > limit:
            raise ValueError(f"{key} is too long (max {limit} characters)")
        return val

    name = text("name", 120)
    if name is not None:
        out["name"] = name
    prompt = text("prompt", 4000)
    if prompt is not None:
        out["prompt"] = prompt
    if "schedule_kind" in data:
        kind = data["schedule_kind"]
        if kind not in ("interval", "daily", "weekly", "once"):
            raise ValueError("schedule_kind must be interval, daily, weekly or once")
        out["schedule_kind"] = kind
    elif not partial:
        raise ValueError("schedule_kind is required")
    if "interval_minutes" in data and data["interval_minutes"] is not None:
        try:
            minutes = int(data["interval_minutes"])
        except (TypeError, ValueError):
            raise ValueError("interval_minutes must be a whole number") from None
        if not 1 <= minutes <= 10080:
            raise ValueError("interval_minutes must be between 1 and 10080 (one week)")
        out["interval_minutes"] = minutes
    if "time_of_day" in data and data["time_of_day"] not in (None, ""):
        if _parse_hhmm(str(data["time_of_day"])) is None:
            raise ValueError("time_of_day must look like HH:MM")
        out["time_of_day"] = str(data["time_of_day"]).strip()
    if "weekdays" in data and data["weekdays"] is not None:
        days = data["weekdays"]
        if isinstance(days, str):
            days = [d for d in days.split(",") if d.strip() != ""]
        if not isinstance(days, list):
            raise ValueError("weekdays must be a list of numbers 0 (Mon) to 6 (Sun)")
        try:
            clean = sorted({int(d) for d in days})
        except (TypeError, ValueError):
            raise ValueError("weekdays must be numbers 0 (Mon) to 6 (Sun)") from None
        if any(d < 0 or d > 6 for d in clean):
            raise ValueError("weekdays must be numbers 0 (Mon) to 6 (Sun)")
        out["weekdays"] = clean
    if "run_at" in data and data["run_at"] is not None:
        try:
            out["run_at"] = float(data["run_at"])
        except (TypeError, ValueError):
            raise ValueError("run_at must be an epoch timestamp") from None
    if "timezone" in data:
        tz = str(data["timezone"] or "local").strip()
        if tz != "local" and tz.upper() != "UTC" and tzinfo_for(tz) is None:
            raise ValueError("timezone must be 'local', 'UTC' or an offset like +06:00")
        out["timezone"] = "local" if tz == "local" else ("UTC" if tz.upper() == "UTC" else tz)
    if "mode" in data:
        mode = data["mode"]
        if mode in (None, ""):
            out["mode"] = None
        elif mode in ("dry-run", "guide", "drive"):
            out["mode"] = mode
        else:
            raise ValueError("mode must be dry-run, guide, drive or empty")
    if "retry_policy" in data:
        policy = data["retry_policy"] or "none"
        if policy not in RETRY_COUNTS:
            raise ValueError("retry_policy must be none, retry_once or retry_twice")
        out["retry_policy"] = policy
    for key in ("enabled", "catch_up"):
        if key in data:
            out[key] = bool(data[key])
    return out


def _check_schedule_complete(wf: dict[str, Any]) -> None:
    kind = wf.get("schedule_kind")
    if kind == "interval" and not wf.get("interval_minutes"):
        raise ValueError("an interval workflow needs interval_minutes")
    if kind in ("daily", "weekly") and not wf.get("time_of_day"):
        wf["time_of_day"] = "09:00"
    if kind == "weekly" and not wf.get("weekdays"):
        raise ValueError("a weekly workflow needs at least one weekday")
    if kind == "once" and wf.get("run_at") is None:
        raise ValueError("a once workflow needs run_at")


# ------------------------------------------------------------ natural language
_TIME_RE = re.compile(r"(\d{1,2})(?::(\d{2}))?\s*(am|pm|a\.m\.|p\.m\.)?", re.I)


def _parse_time(text: str) -> tuple[int, int] | None:
    m = _TIME_RE.search(text)
    if not m:
        return None
    h = int(m.group(1))
    mi = int(m.group(2) or 0)
    ampm = (m.group(3) or "").lower().replace(".", "")
    if ampm:
        if not 1 <= h <= 12:
            return None
        if ampm == "pm" and h != 12:
            h += 12
        if ampm == "am" and h == 12:
            h = 0
    if not (0 <= h <= 23 and 0 <= mi <= 59):
        return None
    return h, mi


def _strip_lead(rest: str) -> str:
    rest = rest.strip()
    rest = re.sub(r"^[,:;\-–—]+\s*", "", rest)
    rest = re.sub(r"^(please\s+)?(to\s+|and\s+|then\s+)?", "", rest, flags=re.I)
    return rest.strip()


def parse_schedule(text: str, *, now: float | None = None, tzname: str = "local") -> tuple[dict[str, Any] | None, str]:
    """Read a schedule phrase at the start of ``text``.

    Returns ``(schedule, remainder)`` or ``(None, text)`` when the text does
    not start with a schedule. ``remainder`` is the task to run.
    """
    raw = str(text or "").strip()
    low = raw.lower()
    now = time.time() if now is None else now
    base = now_in(tzname)

    def result(sched: dict[str, Any], rest: str) -> tuple[dict[str, Any], str]:
        sched.setdefault("timezone", tzname)
        return sched, _strip_lead(rest)

    # every N minutes / hours
    m = re.match(r"^every\s+(\d+)\s*(minutes?|mins?|hours?|hrs?)\b(.*)$", low, re.S)
    if m:
        n = int(m.group(1))
        unit = m.group(2)
        if n <= 0:
            return None, raw
        minutes = n * 60 if unit.startswith("h") else n
        return result({"schedule_kind": "interval", "interval_minutes": minutes}, raw[m.start(3):])
    if re.match(r"^(every\s+hour|hourly)\b", low):
        m2 = re.match(r"^(every\s+hour|hourly)\b(.*)$", low, re.S)
        return result({"schedule_kind": "interval", "interval_minutes": 60}, raw[m2.start(2):])
    # every weekday [at TIME]
    m = re.match(r"^every\s+(monday|tuesday|wednesday|thursday|friday|saturday|sunday|mon|tue|tues|wed|thu|thur|thurs|fri|sat|sun)\b(.*)$", low, re.S)
    if m:
        wd = _WEEKDAY_WORDS[m.group(1)]
        rest = raw[m.start(2):]
        tm = _parse_time(rest[:24]) if re.match(r"^\s*(at\s+)?\d", rest) else None
        hm = f"{tm[0]:02d}:{tm[1]:02d}" if tm else "09:00"
        rest2 = rest
        if tm:
            mm = re.match(r"^\s*(at\s+)?\d{1,2}(:\d{2})?\s*(am|pm|a\.m\.|p\.m\.)?", rest, re.I)
            if mm:
                rest2 = rest[mm.end():]
        return result({"schedule_kind": "weekly", "weekdays": [wd], "time_of_day": hm}, rest2)
    # every week on WEEKDAY at TIME
    m = re.match(r"^every\s+week(?:\s+on)?\s+(monday|tuesday|wednesday|thursday|friday|saturday|sunday|mon|tue|tues|wed|thu|thur|thurs|fri|sat|sun)\b(.*)$", low, re.S)
    if m:
        wd = _WEEKDAY_WORDS[m.group(1)]
        rest = raw[m.start(2):]
        tm = _parse_time(rest[:24]) if re.match(r"^\s*(at\s+)?\d", rest) else None
        hm = f"{tm[0]:02d}:{tm[1]:02d}" if tm else "09:00"
        rest2 = rest
        mm = re.match(r"^\s*(at\s+)?\d{1,2}(:\d{2})?\s*(am|pm|a\.m\.|p\.m\.)?", rest, re.I)
        if mm:
            rest2 = rest[mm.end():]
        return result({"schedule_kind": "weekly", "weekdays": [wd], "time_of_day": hm}, rest2)
    # every day / daily [at TIME]
    m = re.match(r"^(every\s+day|daily)\b(.*)$", low, re.S)
    if m:
        rest = raw[m.start(2):]
        tm = _parse_time(rest[:24]) if re.match(r"^\s*(at\s+)?\d", rest) else None
        hm = f"{tm[0]:02d}:{tm[1]:02d}" if tm else "09:00"
        rest2 = rest
        mm = re.match(r"^\s*(at\s+)?\d{1,2}(:\d{2})?\s*(am|pm|a\.m\.|p\.m\.)?", rest, re.I)
        if mm:
            rest2 = rest[mm.end():]
        return result({"schedule_kind": "daily", "time_of_day": hm}, rest2)
    # at TIME tomorrow / tomorrow at TIME / at TIME on YYYY-MM-DD / on YYYY-MM-DD at TIME
    m = re.match(r"^(?:at\s+)?(\d{1,2}(?::\d{2})?\s*(?:am|pm|a\.m\.|p\.m\.)?)\s+(tomorrow|today)\b(.*)$", low, re.S)
    if m:
        tm = _parse_time(m.group(1))
        if tm:
            day = base + timedelta(days=1 if m.group(2) == "tomorrow" else 0)
            cand = day.replace(hour=tm[0], minute=tm[1], second=0, microsecond=0)
            if cand.timestamp() <= now:
                cand = cand + timedelta(days=1)
            return result({"schedule_kind": "once", "run_at": cand.timestamp()}, raw[m.start(3):])
    m = re.match(r"^tomorrow\s+at\s+(\d{1,2}(?::\d{2})?\s*(?:am|pm|a\.m\.|p\.m\.)?)\b(.*)$", low, re.S)
    if m:
        tm = _parse_time(m.group(1))
        if tm:
            day = base + timedelta(days=1)
            cand = day.replace(hour=tm[0], minute=tm[1], second=0, microsecond=0)
            return result({"schedule_kind": "once", "run_at": cand.timestamp()}, raw[m.start(2):])
    m = re.match(r"^(?:at\s+)?(\d{1,2}(?::\d{2})?\s*(?:am|pm|a\.m\.|p\.m\.)?)\s+on\s+(\d{4})-(\d{2})-(\d{2})\b(.*)$", low, re.S)
    if m:
        tm = _parse_time(m.group(1))
        if tm:
            try:
                cand = base.replace(year=int(m.group(2)), month=int(m.group(3)), day=int(m.group(4)), hour=tm[0], minute=tm[1], second=0, microsecond=0)
            except ValueError:
                return None, raw
            return result({"schedule_kind": "once", "run_at": cand.timestamp()}, raw[m.start(5):])
    m = re.match(r"^on\s+(\d{4})-(\d{2})-(\d{2})(?:\s+at\s+(\d{1,2}(?::\d{2})?\s*(?:am|pm|a\.m\.|p\.m\.)?))?\b(.*)$", low, re.S)
    if m:
        tm = _parse_time(m.group(4)) if m.group(4) else (9, 0)
        if tm:
            try:
                cand = base.replace(year=int(m.group(1)), month=int(m.group(2)), day=int(m.group(3)), hour=tm[0], minute=tm[1], second=0, microsecond=0)
            except ValueError:
                return None, raw
            return result({"schedule_kind": "once", "run_at": cand.timestamp()}, raw[m.start(5):])
    # at TIME (once, today or tomorrow)
    m = re.match(r"^at\s+(\d{1,2}(?::\d{2})?\s*(?:am|pm|a\.m\.|p\.m\.)?)\b(.*)$", low, re.S)
    if m:
        tm = _parse_time(m.group(1))
        if tm:
            cand = base.replace(hour=tm[0], minute=tm[1], second=0, microsecond=0)
            if cand.timestamp() <= now:
                cand = cand + timedelta(days=1)
            return result({"schedule_kind": "once", "run_at": cand.timestamp()}, raw[m.start(2):])
    return None, raw


def workflow_name_from_prompt(prompt: str, limit: int = 60) -> str:
    text = " ".join(str(prompt or "").split())
    if not text:
        return "Workflow"
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


# ------------------------------------------------------------------- storage
class WorkflowStore:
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
    def _row(row: sqlite3.Row | None) -> dict[str, Any] | None:
        if row is None:
            return None
        d = dict(row)
        d["enabled"] = bool(d["enabled"])
        d["catch_up"] = bool(d["catch_up"])
        if d.get("weekdays"):
            try:
                d["weekdays"] = [int(x) for x in str(d["weekdays"]).split(",") if x != ""]
            except ValueError:
                d["weekdays"] = []
        else:
            d["weekdays"] = []
        d["schedule"] = {
            "schedule_kind": d["schedule_kind"], "interval_minutes": d["interval_minutes"],
            "time_of_day": d["time_of_day"], "weekdays": d["weekdays"], "run_at": d["run_at"],
            "timezone": d["timezone"],
        }
        d["schedule_text"] = describe_schedule(d["schedule"])
        return d

    def list(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self.db.execute("SELECT * FROM workflows ORDER BY id").fetchall()
        return [self._row(r) for r in rows]  # type: ignore[misc]

    def get(self, wf_id: int) -> dict[str, Any] | None:
        with self._lock:
            row = self.db.execute("SELECT * FROM workflows WHERE id=?", (int(wf_id),)).fetchone()
        return self._row(row)

    def create(self, data: dict[str, Any]) -> dict[str, Any]:
        clean = validate_workflow(data)
        _check_schedule_complete(clean)
        now = time.time()
        nxt = compute_next(clean, now)
        if clean["schedule_kind"] == "once" and nxt is None:
            raise ValueError("run_at must be in the future")
        retries = RETRY_COUNTS.get(clean.get("retry_policy", "none"), 0)
        with self._lock:
            cur = self.db.execute(
                """INSERT INTO workflows (name, prompt, schedule_kind, interval_minutes, time_of_day, weekdays, run_at,
                   timezone, mode, enabled, created, updated, next_run, retry_policy, retries_left, catch_up)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    clean["name"], clean["prompt"], clean["schedule_kind"], clean.get("interval_minutes"),
                    clean.get("time_of_day"), ",".join(str(d) for d in clean.get("weekdays", [])) or None,
                    clean.get("run_at"), clean.get("timezone", "local"), clean.get("mode"),
                    1 if clean.get("enabled", True) else 0, now, now, nxt,
                    clean.get("retry_policy", "none"), retries, 1 if clean.get("catch_up", True) else 0,
                ),
            )
            self.db.commit()
            wf_id = int(cur.lastrowid)
        return self.get(wf_id)  # type: ignore[return-value]

    def update(self, wf_id: int, data: dict[str, Any]) -> dict[str, Any] | None:
        old = self.get(wf_id)
        if old is None:
            return None
        clean = validate_workflow(data, partial=True)
        merged = dict(old)
        merged.update(clean)
        _check_schedule_complete(merged)
        schedule_changed = any(
            old.get(k) != merged.get(k) for k in ("schedule_kind", "interval_minutes", "time_of_day", "weekdays", "run_at", "timezone")
        )
        now = time.time()
        nxt = compute_next(merged, now) if schedule_changed else old.get("next_run")
        if merged.get("enabled") and nxt is None and merged["schedule_kind"] == "once" and merged.get("run_at", 0) <= now:
            nxt = None
        retries = RETRY_COUNTS.get(merged.get("retry_policy", "none"), 0)
        with self._lock:
            self.db.execute(
                """UPDATE workflows SET name=?, prompt=?, schedule_kind=?, interval_minutes=?, time_of_day=?, weekdays=?,
                   run_at=?, timezone=?, mode=?, enabled=?, updated=?, next_run=?, retry_policy=?, retries_left=?, catch_up=?
                   WHERE id=?""",
                (
                    merged["name"], merged["prompt"], merged["schedule_kind"], merged.get("interval_minutes"),
                    merged.get("time_of_day"), ",".join(str(d) for d in merged.get("weekdays", [])) or None,
                    merged.get("run_at"), merged.get("timezone", "local"), merged.get("mode"),
                    1 if merged.get("enabled", True) else 0, now, nxt,
                    merged.get("retry_policy", "none"), retries if schedule_changed or "retry_policy" in clean else old.get("retries_left", retries),
                    1 if merged.get("catch_up", True) else 0, int(wf_id),
                ),
            )
            self.db.commit()
        return self.get(wf_id)

    def delete(self, wf_id: int) -> bool:
        with self._lock:
            cur = self.db.execute("DELETE FROM workflows WHERE id=?", (int(wf_id),))
            self.db.execute("DELETE FROM workflow_runs WHERE workflow_id=?", (int(wf_id),))
            self.db.commit()
            return cur.rowcount > 0

    def set_enabled(self, wf_id: int, enabled: bool) -> dict[str, Any] | None:
        wf = self.get(wf_id)
        if wf is None:
            return None
        now = time.time()
        nxt = wf.get("next_run")
        if enabled:
            if nxt is None or nxt <= now:
                nxt = compute_next(wf["schedule"], now)
        with self._lock:
            self.db.execute("UPDATE workflows SET enabled=?, updated=?, next_run=?, lease_until=NULL WHERE id=?",
                            (1 if enabled else 0, now, nxt, int(wf_id)))
            self.db.commit()
        return self.get(wf_id)

    def due(self, now: float) -> list[dict[str, Any]]:
        with self._lock:
            rows = self.db.execute(
                "SELECT * FROM workflows WHERE enabled=1 AND next_run IS NOT NULL AND next_run <= ? AND (lease_until IS NULL OR lease_until < ?) ORDER BY next_run",
                (now, now),
            ).fetchall()
        return [self._row(r) for r in rows]  # type: ignore[misc]

    def start_run(self, wf_id: int, trigger: str, now: float) -> int:
        with self._lock:
            cur = self.db.execute(
                "INSERT INTO workflow_runs (workflow_id, started, status, trigger) VALUES (?,?,?,?)",
                (int(wf_id), now, "running", trigger),
            )
            self.db.execute("UPDATE workflows SET lease_until=?, last_status='running', last_error=NULL WHERE id=?",
                            (now + LEASE_S, int(wf_id)))
            self.db.commit()
            return int(cur.lastrowid)

    def skip(self, wf_id: int, *, next_run: float | None, enabled: bool, now: float) -> None:
        """Move a missed workflow on without running it."""
        with self._lock:
            self.db.execute("UPDATE workflows SET next_run=?, enabled=?, lease_until=NULL, updated=? WHERE id=?",
                            (next_run, 1 if enabled else 0, now, int(wf_id)))
            self.db.commit()

    def finish_run(self, run_id: int, wf_id: int, status: str, *, detail: str | None = None, error: str | None = None,
                   task_id: str | None = None, next_run: float | None = None, enabled: bool | None = None,
                   retries_left: int | None = None, now: float | None = None) -> None:
        now = time.time() if now is None else now
        with self._lock:
            self.db.execute(
                "UPDATE workflow_runs SET finished=?, status=?, detail=?, error=?, task_id=? WHERE id=?",
                (now, status, detail, error, task_id, int(run_id)),
            )
            wf = self.db.execute("SELECT * FROM workflows WHERE id=?", (int(wf_id),)).fetchone()
            if wf is not None:
                ok = status == "ok"
                self.db.execute(
                    """UPDATE workflows SET last_run=?, last_status=?, last_error=?, last_task_id=COALESCE(?, last_task_id),
                       run_count=run_count+?, fail_count=fail_count+?, next_run=?, enabled=COALESCE(?, enabled),
                       retries_left=COALESCE(?, retries_left), lease_until=NULL, updated=? WHERE id=?""",
                    (
                        now, status, error, task_id, 1 if ok else 0, 0 if ok else 1,
                        next_run, None if enabled is None else (1 if enabled else 0),
                        retries_left, now, int(wf_id),
                    ),
                )
            self.db.commit()

    def history(self, wf_id: int | None = None, limit: int = 50) -> list[dict[str, Any]]:
        limit = max(1, min(200, int(limit)))
        with self._lock:
            if wf_id is None:
                rows = self.db.execute("SELECT * FROM workflow_runs ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
            else:
                rows = self.db.execute("SELECT * FROM workflow_runs WHERE workflow_id=? ORDER BY id DESC LIMIT ?", (int(wf_id), limit)).fetchall()
        return [dict(r) for r in rows]


# ------------------------------------------------------------------ scheduler
class Scheduler:
    """Runs due workflows through the engine and follows their tasks."""

    def __init__(self, store: WorkflowStore, submit: Callable[[str], None], is_connected: Callable[[], bool],
                 on_event: Callable[[str, dict[str, Any]], None] | None = None, tick_s: float = 2.0) -> None:
        self.store = store
        self.submit = submit
        self.is_connected = is_connected
        self.on_event = on_event or (lambda kind, data: None)
        self.tick_s = tick_s
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.RLock()
        self._waiting: dict[int, dict[str, Any]] = {}
        self._used_task_ids: set[str] = set()

    def start(self) -> None:
        if self._thread is not None:
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="opendive-scheduler", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=3.0)
            self._thread = None

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                self.tick()
            except Exception:
                pass
            self._stop.wait(self.tick_s)

    # ------------------------------------------------------------- public API
    def list(self) -> list[dict[str, Any]]:
        return self.store.list()

    def history(self, wf_id: int | None = None, limit: int = 50) -> list[dict[str, Any]]:
        return self.store.history(wf_id, limit)

    def create(self, data: dict[str, Any]) -> dict[str, Any]:
        wf = self.store.create(data)
        self.on_event("workflows", {"workflows": self.store.list()})
        return wf

    def update(self, wf_id: int, data: dict[str, Any]) -> dict[str, Any] | None:
        wf = self.store.update(wf_id, data)
        self.on_event("workflows", {"workflows": self.store.list()})
        return wf

    def delete(self, wf_id: int) -> bool:
        ok = self.store.delete(wf_id)
        with self._lock:
            for run_id in [r for r, w in self._waiting.items() if w["workflow_id"] == int(wf_id)]:
                self._waiting.pop(run_id, None)
        self.on_event("workflows", {"workflows": self.store.list()})
        return ok

    def pause(self, wf_id: int) -> dict[str, Any] | None:
        wf = self.store.set_enabled(wf_id, False)
        self.on_event("workflows", {"workflows": self.store.list()})
        return wf

    def resume(self, wf_id: int) -> dict[str, Any] | None:
        wf = self.store.set_enabled(wf_id, True)
        self.on_event("workflows", {"workflows": self.store.list()})
        return wf

    def run_now(self, wf_id: int) -> dict[str, Any]:
        wf = self.store.get(wf_id)
        if wf is None:
            raise ValueError("workflow not found")
        now = time.time()
        if wf.get("lease_until") and float(wf["lease_until"]) > now:
            raise ValueError("this workflow is already running")
        run_id = self._launch(wf, "manual", now)
        return {"ok": True, "run_id": run_id}

    # ---------------------------------------------------------------- internals
    def tick(self) -> None:
        now = time.time()
        for wf in self.store.due(now):
            late = now - float(wf.get("next_run") or now)
            if late > MISSED_GRACE_S:
                if wf.get("catch_up"):
                    self._launch(wf, "catch-up", now)
                else:
                    nxt, enabled = self._advance(wf, now)
                    self.store.skip(int(wf["id"]), next_run=nxt, enabled=enabled, now=now)
                    self._emit_change(int(wf["id"]))
                continue
            self._launch(wf, "schedule", now)
        self._check_waiting(now)

    def _retry_count(self, wf: dict[str, Any]) -> int:
        return RETRY_COUNTS.get(wf.get("retry_policy") or "none", 0)

    def _advance(self, wf: dict[str, Any], now: float, *, missed: bool = False) -> tuple[float | None, bool]:
        """(next_run, enabled) after a run finished or was skipped."""
        sched = wf["schedule"]
        kind = sched.get("schedule_kind")
        if kind == "once":
            return None, False
        if missed and wf.get("catch_up"):
            return now, True
        nxt = compute_next(sched, now)
        if nxt is None and kind == "interval":
            nxt = now + int(sched.get("interval_minutes") or 1) * 60.0
        return nxt, True

    def _launch(self, wf: dict[str, Any], trigger: str, now: float) -> int:
        wf_id = int(wf["id"])
        run_id = self.store.start_run(wf_id, trigger, now)
        if not self.is_connected():
            nxt, enabled = self._advance(wf, now)
            self.store.finish_run(run_id, wf_id, "error", error="Opendive is not connected. Start the app and try again.",
                                  next_run=nxt, enabled=enabled, now=now)
            self._emit_change(wf_id)
            return run_id
        try:
            self.submit(wf["prompt"])
        except Exception as exc:
            nxt, enabled = self._advance(wf, now)
            self.store.finish_run(run_id, wf_id, "error", error=f"Could not start the task: {exc}",
                                  next_run=nxt, enabled=enabled, now=now)
            self._emit_change(wf_id)
            return run_id
        with self._lock:
            self._waiting[run_id] = {
                "workflow_id": wf_id, "prompt": wf["prompt"], "since": now, "task_id": None, "trigger": trigger,
                "retry_policy": wf.get("retry_policy") or "none", "retries_left": int(wf.get("retries_left") or 0),
            }
        self._emit_change(wf_id)
        return run_id

    def _emit_change(self, wf_id: int) -> None:
        self.on_event("workflows", {"workflows": self.store.list()})
        self.on_event("workflow_runs", {"workflow_id": wf_id, "runs": self.store.history(wf_id, 20)})

    def _finish(self, run_id: int, status: str, *, detail: str | None = None, error: str | None = None,
                task_id: str | None = None, now: float | None = None) -> None:
        now = time.time() if now is None else now
        with self._lock:
            info = self._waiting.pop(run_id, None)
        if info is None:
            return
        wf = self.store.get(info["workflow_id"])
        if wf is None:
            return
        if status == "ok":
            nxt, enabled = self._advance(wf, now)
            retries_left = self._retry_count(wf)
        else:
            # Failure: retry when the policy allows, otherwise move on.
            allowed = self._retry_count(wf)
            if status == "error" and info["retries_left"] > 0:
                retries_left = info["retries_left"] - 1
                nxt, enabled = now + RETRY_DELAY_S, True
            else:
                retries_left = allowed
                nxt, enabled = self._advance(wf, now)
        self.store.finish_run(run_id, info["workflow_id"], status, detail=detail, error=error, task_id=task_id,
                              next_run=nxt, enabled=enabled, retries_left=retries_left, now=now)
        self._emit_change(info["workflow_id"])

    def on_tasks(self, tasks: list[dict[str, Any]]) -> None:
        """Called by the engine whenever the task list changes."""
        now = time.time()
        with self._lock:
            waiting = dict(self._waiting)
        for run_id, info in waiting.items():
            if info["task_id"] is None:
                for t in tasks:
                    tid = str(t.get("task_id"))
                    if tid in self._used_task_ids:
                        continue
                    if str(t.get("title") or "").strip() == info["prompt"].strip():
                        info["task_id"] = tid
                        self._used_task_ids.add(tid)
                        break
            tid = info["task_id"]
            if tid is None:
                if now - info["since"] > TASK_START_TIMEOUT_S:
                    self._finish(run_id, "error", error="The task did not start. Check the provider and model settings.", now=now)
                continue
            task = next((t for t in tasks if str(t.get("task_id")) == tid), None)
            if task is None:
                continue
            state = str(task.get("state") or "")
            notes = task.get("notes") or []
            detail = str(notes[-1]) if notes else None
            if state == "done":
                self._finish(run_id, "ok", detail=detail, task_id=tid, now=now)
            elif state == "stopped":
                self._finish(run_id, "stopped", detail=detail, error="Stopped before the task finished.", task_id=tid, now=now)
            elif now - info["since"] > TASK_RUN_TIMEOUT_S:
                self._finish(run_id, "error", detail=detail, error="The task is still running after 15 minutes; it was left running.", task_id=tid, now=now)

    def _check_waiting(self, now: float) -> None:
        with self._lock:
            waiting = dict(self._waiting)
        for run_id, info in waiting.items():
            if info["task_id"] is None and now - info["since"] > TASK_START_TIMEOUT_S:
                self._finish(run_id, "error", error="The task did not start. Check the provider and model settings.", now=now)
            elif info["task_id"] is not None and now - info["since"] > TASK_RUN_TIMEOUT_S:
                self._finish(run_id, "error", error="The task is still running after 15 minutes; it was left running.", now=now)
