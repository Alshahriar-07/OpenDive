"""v2.1 Normal/Max safety, inline confirmation, kill switch and local safeguards."""

from __future__ import annotations

import asyncio
import json
import os
from types import SimpleNamespace

import pytest

from opendive.commands import Command
from opendive.brain.loop import BrainConfig
from opendive.safety.killswitch import KillSwitch
from opendive.safety.modes import (
    ActionLog,
    detect_command,
    detect_text,
    speech_answer,
)


@pytest.mark.parametrize(
    ("text", "kind"),
    [
        ("format C:", "wipe"),
        ("diskpart clean all", "wipe"),
        ("wipe the disk", "wipe"),
        ("Remove-Item -Recurse C:\\temp", "bulk_delete"),
        ("del /s /q C:\\temp\\*", "bulk_delete"),
        ("rd /s C:\\temp", "bulk_delete"),
        ("rm -rf /tmp/data", "bulk_delete"),
        ("winget uninstall Microsoft Edge", "uninstall"),
        ("uninstall Windows Defender", "uninstall"),
        ("dism /online /remove-feature", "uninstall"),
        ("send $250 to PayPal", "money"),
        ("transfer 100 euros", "money"),
        ("buy now and complete purchase", "money"),
        ("Set-MpPreference -DisableRealtimeMonitoring $true", "security"),
        ("netsh advfirewall set allprofiles state off", "security"),
        ("Set-ExecutionPolicy Unrestricted", "security"),
        ("reg add HKLM\\Software\\Policies\\System /v EnableLUA /t REG_DWORD /d 0", "security"),
        ("Disable-BitLocker C:", "security"),
        ("bcdedit /set testsigning on", "security"),
        ("sc stop WinDefend", "security"),
    ],
)
def test_high_risk_text_rules(text, kind):
    hit = detect_text(text)
    assert hit is not None
    assert hit.kind == kind


@pytest.mark.parametrize(
    "text",
    [
        "open the downloads folder",
        "copy this paragraph",
        "move the report to documents",
        "type hello world",
        "show me the settings",
    ],
)
def test_ordinary_text_never_requires_high_risk_confirmation(text):
    assert detect_text(text) is None


def test_command_high_risk_detects_only_bulk_actions_that_are_large_or_recursive():
    small = Command("delete_files", {"paths": ["a.txt", "b.txt"]}, "delete 2 files", 0)
    assert detect_command(small) is None
    bulk = Command("delete_files", {"paths": ["a.txt", "b.txt", "c.txt", "d.txt"]}, "delete 4 files", 0)
    assert detect_command(bulk) is not None
    recursive = Command("remove", {"recursive": True, "path": "C:\\temp"}, "remove C:\\temp", 0)
    assert detect_command(recursive) is not None
    skipped = Command("copy", {"path": "a.txt"}, "copy a.txt", 0)
    assert detect_command(skipped) is None


def test_speech_answer_accepts_yes_and_no_only():
    assert speech_answer("yes") is True
    assert speech_answer("Opendive, confirm") is True
    assert speech_answer("no thank you") is False
    assert speech_answer("cancel") is False
    assert speech_answer("maybe later") is None
    assert speech_answer("tell me about the weather") is None


def test_action_log_is_local_jsonl(tmp_path):
    path = tmp_path / "action_log.jsonl"
    log = ActionLog(path)
    log.write("confirmation", mode="normal", kind="money", decision="approved")
    log.write("action", mode="max", decision="allow")
    lines = path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2
    first = json.loads(lines[0])
    assert first["event"] == "confirmation"
    assert first["mode"] == "normal"
    assert first["decision"] == "approved"
    assert "time" in first


def test_action_log_can_be_disabled(tmp_path):
    path = tmp_path / "not-written.jsonl"
    ActionLog(path, enabled=False).write("action", decision="allow")
    assert not path.exists()


def test_kill_switch_requires_two_escapes_and_reset_rearms():
    ks = KillSwitch(window_s=1.0)
    assert ks.on_escape(1.0) is False
    assert ks.on_escape(1.5) is True
    assert ks.stopped
    assert ks.reason == "Esc pressed twice"
    ks.reset()
    assert not ks.stopped
    assert ks.reason is None
    assert ks.on_escape(10.0) is False


def test_wire_gate_normal_and_max_assess_without_a_decider(monkeypatch):
    from opendive.server.dispatch import WireGate

    gate = WireGate.__new__(WireGate)
    gate.live = True
    gate.line = SimpleNamespace(text="")
    gate.s = SimpleNamespace(state={})
    gate._log_action = lambda *args, **kwargs: None

    async def scenario():
        gate.v21_mode = "normal"
        cmd = Command("delete_files", {"paths": ["a", "b", "c", "d"]}, "delete 4 files", 0)
        verdict = await gate.assess(cmd)
        assert verdict.action == "confirm"
        assert verdict.backend == "bulk_delete"

        normal = Command("open", {}, "open Downloads", 0)
        verdict = await gate.assess(normal)
        assert verdict.action == "allow"

        gate.v21_mode = "max"
        verdict = await gate.assess(cmd)
        assert verdict.action == "allow"
        assert verdict.backend == "max"
        assert verdict.reason == "max mode"

    asyncio.run(scenario())


def test_wire_gate_inline_ask_sends_countdown_route_and_resolves(tmp_path, monkeypatch):
    from opendive.server.dispatch import WireGate

    gate = WireGate.__new__(WireGate)
    gate.v21_mode = "normal"
    gate.s = SimpleNamespace(
        cmd_id="command-1",
        approvals=SimpleNamespace(request=lambda *args, **kwargs: None,
                                  resolve=lambda *args, **kwargs: None),
        label=lambda value: _async(value),
        request=lambda *args, **kwargs: _async_request(*args, **kwargs),
    )

    from opendive.safety import modes
    monkeypatch.setenv("OPENDIVE_ACTION_LOG", str(tmp_path / "action.jsonl"))
    modes.reset_action_log()

    verdict = SimpleNamespace(reason="Send this payment? Say or tap Yes", backend="money")
    cmd = Command("pay", {"amount": 100}, "send $100", 0)
    assert asyncio.run(gate._ask_v21(cmd, verdict)) is True

    # The log is a JSONL local record and contains the confirmation decision.
    lines = (tmp_path / "action.jsonl").read_text(encoding="utf-8").splitlines()
    assert lines
    assert json.loads(lines[-1])["decision"] == "approved"


async def _async(value=None):
    return value


async def _async_request(*args, **kwargs):
    assert kwargs["route"] == "inline"
    assert kwargs["countdown_s"] == 8.0
    return True


def test_brain_config_has_first_token_timeout():
    cfg = BrainConfig()
    assert cfg.first_token_timeout_s == 8.0


def test_refinement_wiring_is_in_windows_sources():
    root = os.path.dirname(os.path.dirname(__file__))
    island = open(os.path.join(root, "src", "opendive", "desktop", "island.py"), encoding="utf-8").read()
    overlay = open(os.path.join(root, "src", "opendive", "desktop", "overlay.py"), encoding="utf-8").read()
    app = open(os.path.join(root, "src", "opendive", "desktop", "app.py"), encoding="utf-8").read()
    assert "exclude_from_capture" in island
    assert "exclude_from_capture" in overlay
    assert "exclude_from_capture" in app
    assert "PULSE_MAX_S = PULSE_MAX_MS / 1000.0" in overlay
