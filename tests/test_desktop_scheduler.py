"""Tests for the persistent workflow scheduler and the natural-language schedule parser."""

from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone

import pytest

from opendive.desktop.chat import workflow_intent
from opendive.desktop.scheduler import (
    Scheduler,
    WorkflowStore,
    compute_next,
    describe_schedule,
    parse_schedule,
    validate_workflow,
)


def _local_ts(y, mo, d, h, mi, tz=timezone.utc):
    return datetime(y, mo, d, h, mi, tzinfo=tz).timestamp()


# ------------------------------------------------------------------ compute_next
def test_interval_next_run():
    assert compute_next({"schedule_kind": "interval", "interval_minutes": 10}, 1000.0) == 1600.0


def test_daily_next_run_uses_timezone_and_rolls_over():
    sched = {"schedule_kind": "daily", "time_of_day": "09:30", "timezone": "+02:00"}
    tz = timezone(timedelta(hours=2))
    before = _local_ts(2026, 12, 18, 8, 0, tz)
    nxt = compute_next(sched, before)
    assert datetime.fromtimestamp(nxt, tz).strftime("%Y-%m-%d %H:%M") == "2026-12-18 09:30"
    after = _local_ts(2026, 12, 18, 10, 0, tz)
    nxt2 = compute_next(sched, after)
    assert datetime.fromtimestamp(nxt2, tz).strftime("%Y-%m-%d %H:%M") == "2026-12-19 09:30"


def test_weekly_next_run_picks_next_weekday():
    # 2026-12-18 is a Friday.
    sched = {"schedule_kind": "weekly", "time_of_day": "08:00", "weekdays": [0], "timezone": "UTC"}
    after = _local_ts(2026, 12, 18, 12, 0)
    nxt = compute_next(sched, after)
    assert datetime.fromtimestamp(nxt, timezone.utc).strftime("%Y-%m-%d %H:%M") == "2026-12-21 08:00"


def test_once_next_run_is_none_after_it_passed():
    assert compute_next({"schedule_kind": "once", "run_at": 500.0}, 1000.0) is None
    assert compute_next({"schedule_kind": "once", "run_at": 1500.0}, 1000.0) == 1500.0


def test_describe_schedule():
    assert describe_schedule({"schedule_kind": "interval", "interval_minutes": 15}) == "Every 15 minutes"
    assert describe_schedule({"schedule_kind": "interval", "interval_minutes": 120}) == "Every 2 hours"
    assert describe_schedule({"schedule_kind": "daily", "time_of_day": "09:00", "timezone": "local"}) == "Every day at 09:00 (local time)"
    assert "Mon, Wed" in describe_schedule({"schedule_kind": "weekly", "time_of_day": "07:30", "weekdays": [0, 2], "timezone": "UTC"})


# ------------------------------------------------------------------ validation
def test_validate_workflow_rejects_bad_input():
    with pytest.raises(ValueError):
        validate_workflow({"name": "", "prompt": "x", "schedule_kind": "daily"})
    with pytest.raises(ValueError):
        validate_workflow({"name": "a", "prompt": "x", "schedule_kind": "hourly"})
    with pytest.raises(ValueError):
        validate_workflow({"name": "a", "prompt": "x", "schedule_kind": "interval", "interval_minutes": 0})
    with pytest.raises(ValueError):
        validate_workflow({"name": "a", "prompt": "x", "schedule_kind": "daily", "time_of_day": "25:00"})
    with pytest.raises(ValueError):
        validate_workflow({"name": "a", "prompt": "x", "schedule_kind": "weekly", "weekdays": [9]})
    with pytest.raises(ValueError):
        validate_workflow({"name": "a", "prompt": "x", "schedule_kind": "daily", "timezone": "Europe/Paris"})
    with pytest.raises(ValueError):
        validate_workflow({"name": "a", "prompt": "x", "schedule_kind": "daily", "retry_policy": "always"})


# -------------------------------------------------------------- natural language
@pytest.mark.parametrize(
    "text,kind,check",
    [
        ("Every 10 minutes, check my inbox", "interval", lambda s: s["interval_minutes"] == 10),
        ("every 2 hours summarize the news", "interval", lambda s: s["interval_minutes"] == 120),
        ("Every day at 9:00 review my tasks", "daily", lambda s: s["time_of_day"] == "09:00"),
        ("daily at 6 pm back up notes", "daily", lambda s: s["time_of_day"] == "18:00"),
        ("Every Monday at 8:30 plan the week", "weekly", lambda s: s["weekdays"] == [0] and s["time_of_day"] == "08:30"),
        ("At 9 AM tomorrow, remind me to review my project.", "once", lambda s: s["run_at"] > 0),
        ("tomorrow at 7 pm send the report", "once", lambda s: s["run_at"] > 0),
    ],
)
def test_parse_schedule_phrases(text, kind, check):
    sched, rest = parse_schedule(text, now=_local_ts(2026, 12, 18, 12, 0, timezone.utc), tzname="UTC")
    assert sched is not None, text
    assert sched["schedule_kind"] == kind
    assert check(sched)
    assert rest and not rest.lower().startswith("every")


def test_parse_schedule_returns_none_for_plain_task():
    sched, rest = parse_schedule("Open the settings app", now=1000.0)
    assert sched is None
    assert rest == "Open the settings app"


def test_workflow_intent_needs_a_task():
    assert workflow_intent("Every day at 9:00") is None
    draft = workflow_intent("Every 5 minutes check the build", now=1000.0)
    assert draft is not None
    assert draft["prompt"] == "check the build"
    assert draft["schedule"]["schedule_kind"] == "interval"


# ------------------------------------------------------------------- store
def test_store_crud_and_persistence(tmp_path):
    path = tmp_path / "workflows.db"
    store = WorkflowStore(path)
    wf = store.create({"name": "Check inbox", "prompt": "Check my inbox", "schedule_kind": "interval", "interval_minutes": 30})
    assert wf["id"] > 0 and wf["enabled"] is True and wf["next_run"] > time.time()
    assert wf["schedule_text"] == "Every 30 minutes"
    updated = store.update(wf["id"], {"name": "Check mail", "interval_minutes": 60})
    assert updated["name"] == "Check mail" and updated["interval_minutes"] == 60
    paused = store.set_enabled(wf["id"], False)
    assert paused["enabled"] is False
    store.close()

    reopened = WorkflowStore(path)
    again = reopened.get(wf["id"])
    assert again is not None and again["name"] == "Check mail" and again["enabled"] is False
    assert reopened.delete(wf["id"]) is True
    assert reopened.get(wf["id"]) is None
    reopened.close()


def test_store_rejects_past_once(tmp_path):
    store = WorkflowStore(tmp_path / "w.db")
    with pytest.raises(ValueError):
        store.create({"name": "Old", "prompt": "x", "schedule_kind": "once", "run_at": time.time() - 60})
    store.close()


# ------------------------------------------------------------------- scheduler
class FakeEngine:
    def __init__(self):
        self.connected = True
        self.submitted: list[str] = []

    def submit(self, text: str) -> None:
        self.submitted.append(text)


def _make(tmp_path, engine=None):
    store = WorkflowStore(tmp_path / "workflows.db")
    engine = engine or FakeEngine()
    events: list[tuple[str, dict]] = []
    sched = Scheduler(store, engine.submit, lambda: engine.connected, on_event=lambda k, d: events.append((k, d)), tick_s=0.05)
    return store, engine, sched, events


def test_scheduler_runs_due_workflow_once_and_records_history(tmp_path):
    store, engine, sched, events = _make(tmp_path)
    wf = store.create({"name": "Check inbox", "prompt": "Check my inbox", "schedule_kind": "interval", "interval_minutes": 10})
    # Make it due now.
    store.db.execute("UPDATE workflows SET next_run=? WHERE id=?", (time.time() - 1, wf["id"]))
    store.db.commit()
    sched.tick()
    assert engine.submitted == ["Check my inbox"]
    # A second tick must not submit again (lease prevents duplicates).
    sched.tick()
    assert engine.submitted == ["Check my inbox"]
    # The brain reports the task as done.
    sched.on_tasks([{"task_id": 7, "title": "Check my inbox", "state": "done", "notes": ["Inbox has 3 new mails"]}])
    runs = store.history(wf["id"])
    assert len(runs) == 1 and runs[0]["status"] == "ok" and runs[0]["task_id"] == "7"
    assert "3 new mails" in runs[0]["detail"]
    after = store.get(wf["id"])
    assert after["last_status"] == "ok" and after["run_count"] == 1 and after["next_run"] > time.time()
    assert any(k == "workflow_runs" for k, _ in events)
    store.close()


def test_scheduler_failure_retries_then_succeeds(tmp_path):
    store, engine, sched, _ = _make(tmp_path)
    wf = store.create({"name": "Report", "prompt": "Send report", "schedule_kind": "interval", "interval_minutes": 60, "retry_policy": "retry_once"})
    store.db.execute("UPDATE workflows SET next_run=? WHERE id=?", (time.time() - 1, wf["id"]))
    store.db.commit()
    sched.tick()
    assert engine.submitted == ["Send report"]
    sched.on_tasks([{"task_id": 1, "title": "Send report", "state": "stopped", "notes": []}])
    runs = store.history(wf["id"])
    assert runs[0]["status"] == "stopped" and runs[0]["error"]
    after = store.get(wf["id"])
    assert after["fail_count"] == 1 and after["retries_left"] == 1
    # Retry is scheduled one minute later; make it due and let it succeed.
    store.db.execute("UPDATE workflows SET next_run=? WHERE id=?", (time.time() - 1, wf["id"]))
    store.db.commit()
    sched.tick()
    assert engine.submitted == ["Send report", "Send report"]
    sched.on_tasks([{"task_id": 2, "title": "Send report", "state": "done", "notes": ["Sent"]}])
    after = store.get(wf["id"])
    assert after["last_status"] == "ok" and after["retries_left"] == 1 and after["run_count"] == 1
    store.close()


def test_scheduler_retry_exhausted_moves_to_next_run(tmp_path):
    store, engine, sched, _ = _make(tmp_path)
    wf = store.create({"name": "Report", "prompt": "Send report", "schedule_kind": "interval", "interval_minutes": 60, "retry_policy": "none"})
    store.db.execute("UPDATE workflows SET next_run=? WHERE id=?", (time.time() - 1, wf["id"]))
    store.db.commit()
    sched.tick()
    sched.on_tasks([{"task_id": 1, "title": "Send report", "state": "stopped", "notes": []}])
    after = store.get(wf["id"])
    assert after["last_status"] == "stopped"
    assert after["next_run"] > time.time() + 3000  # moved to the next hourly slot
    store.close()


def test_scheduler_offline_records_error_and_advances(tmp_path):
    store, engine, sched, _ = _make(tmp_path)
    engine.connected = False
    wf = store.create({"name": "Offline", "prompt": "Do it", "schedule_kind": "interval", "interval_minutes": 5})
    store.db.execute("UPDATE workflows SET next_run=? WHERE id=?", (time.time() - 1, wf["id"]))
    store.db.commit()
    sched.tick()
    assert engine.submitted == []
    runs = store.history(wf["id"])
    assert runs[0]["status"] == "error" and "not connected" in runs[0]["error"]
    assert store.get(wf["id"])["next_run"] > time.time()
    store.close()


def test_scheduler_task_never_starts_times_out(tmp_path):
    store, engine, sched, _ = _make(tmp_path)
    wf = store.create({"name": "Stuck", "prompt": "Do it", "schedule_kind": "interval", "interval_minutes": 5})
    store.db.execute("UPDATE workflows SET next_run=? WHERE id=?", (time.time() - 1, wf["id"]))
    store.db.commit()
    sched.tick()
    # Pretend 60 seconds passed without any matching task.
    for info in sched._waiting.values():
        info["since"] -= 60
    sched.tick()
    runs = store.history(wf["id"])
    assert runs[0]["status"] == "error" and "did not start" in runs[0]["error"]
    store.close()


def test_scheduler_once_disables_after_run(tmp_path):
    store, engine, sched, _ = _make(tmp_path)
    wf = store.create({"name": "Once", "prompt": "Do once", "schedule_kind": "once", "run_at": time.time() + 0.05})
    time.sleep(0.1)
    sched.tick()
    assert engine.submitted == ["Do once"]
    sched.on_tasks([{"task_id": 3, "title": "Do once", "state": "done", "notes": []}])
    after = store.get(wf["id"])
    assert after["enabled"] is False and after["next_run"] is None
    store.close()


def test_scheduler_pause_resume_run_now_and_delete(tmp_path):
    store, engine, sched, _ = _make(tmp_path)
    wf = store.create({"name": "Manual", "prompt": "Do manual", "schedule_kind": "daily", "time_of_day": "09:00"})
    paused = sched.pause(wf["id"])
    assert paused["enabled"] is False
    # Paused workflows do not fire on their own...
    store.db.execute("UPDATE workflows SET next_run=? WHERE id=?", (time.time() - 1, wf["id"]))
    store.db.commit()
    sched.tick()
    assert engine.submitted == []
    # ...but Run now works.
    sched.run_now(wf["id"])
    assert engine.submitted == ["Do manual"]
    with pytest.raises(ValueError):
        sched.run_now(wf["id"])  # already running
    sched.on_tasks([{"task_id": 4, "title": "Do manual", "state": "done", "notes": []}])
    resumed = sched.resume(wf["id"])
    assert resumed["enabled"] is True and resumed["next_run"] > time.time()
    assert sched.delete(wf["id"]) is True
    assert sched.list() == []
    store.close()


def test_scheduler_missed_run_catch_up(tmp_path):
    store, engine, sched, _ = _make(tmp_path)
    wf = store.create({"name": "Catch", "prompt": "Catch up", "schedule_kind": "interval", "interval_minutes": 60, "catch_up": True})
    # Simulate the app being closed for two hours.
    store.db.execute("UPDATE workflows SET next_run=? WHERE id=?", (time.time() - 7200, wf["id"]))
    store.db.commit()
    sched.tick()
    assert engine.submitted == ["Catch up"]
    sched.on_tasks([{"task_id": 5, "title": "Catch up", "state": "done", "notes": []}])
    after = store.get(wf["id"])
    # Next run is one hour from now, not two hours in the past.
    assert after["next_run"] > time.time() + 3500
    store.close()


def test_scheduler_missed_run_without_catch_up_skips(tmp_path):
    store, engine, sched, _ = _make(tmp_path)
    wf = store.create({"name": "Skip", "prompt": "Skip missed", "schedule_kind": "interval", "interval_minutes": 60, "catch_up": False})
    store.db.execute("UPDATE workflows SET next_run=? WHERE id=?", (time.time() - 7200, wf["id"]))
    store.db.commit()
    sched.tick()
    assert engine.submitted == []
    assert store.get(wf["id"])["next_run"] > time.time()
    store.close()


def test_scheduler_thread_start_stop(tmp_path):
    store, engine, sched, _ = _make(tmp_path)
    wf = store.create({"name": "Thread", "prompt": "Run in thread", "schedule_kind": "interval", "interval_minutes": 5})
    store.db.execute("UPDATE workflows SET next_run=? WHERE id=?", (time.time() - 1, wf["id"]))
    store.db.commit()
    sched.start()
    deadline = time.time() + 3
    while time.time() < deadline and not engine.submitted:
        time.sleep(0.05)
    sched.stop()
    assert engine.submitted == ["Run in thread"]
    store.close()
