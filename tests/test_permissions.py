"""v2.0 smart permission classifier, path normalization and voice approvals."""

from __future__ import annotations

import os

import pytest

from opendive.safety.permissions import (
    APPROVE,
    AUTO,
    VOICE,
    ApprovalManager,
    classify,
    normalize_path,
    path_class,
)

ENV = {
    "USERPROFILE": r"C:\Users\ann",
    "WINDIR": r"C:\Windows",
    "SystemRoot": r"C:\Windows",
    "ProgramFiles": r"C:\Program Files",
    "ProgramFiles(x86)": r"C:\Program Files (x86)",
    "ProgramData": r"C:\ProgramData",
    "APPDATA": r"C:\Users\ann\AppData\Roaming",
    "LOCALAPPDATA": r"C:\Users\ann\AppData\Local",
}


class FakeClock:
    def __init__(self) -> None:
        self.t = 100.0

    def __call__(self) -> float:
        return self.t


# --------------------------------------------------------------- paths
def test_path_normalize_expands_env_and_parent_refs():
    p = normalize_path(r"%USERPROFILE%\Desktop\..\Documents\a.txt", ENV)
    assert p == os.path.normcase(r"C:\Users\ann\Documents\a.txt")


def test_env_and_parent_refs_cannot_reach_protected_root():
    p = r"%USERPROFILE%\Desktop\..\..\..\..\Windows\System32\cmd.exe"
    assert path_class(p, ENV) == "protected"


def test_tilde_expands_to_profile():
    assert path_class("~\\Desktop\\x.txt", ENV) == "workspace"


def test_workspace_detection():
    assert path_class(r"C:\Users\ann\Desktop\notes.txt", ENV) == "workspace"
    assert path_class(r"C:\Users\ann\Documents\a\b\c.txt", ENV) == "workspace"
    assert path_class(r"C:\Users\ann\Downloads\setup.exe", ENV) == "workspace"
    assert path_class(r"C:\Users\ann\Desktop", ENV) == "workspace"


def test_protected_roots():
    assert path_class(r"C:\Windows\System32\drivers\etc\hosts", ENV) == "protected"
    assert path_class(r"C:\Program Files\App\app.exe", ENV) == "protected"
    assert path_class(r"C:\ProgramData\Microsoft\x", ENV) == "protected"
    assert path_class(r"C:\Users\ann\AppData\Roaming\Opendive\settings.json", ENV) == "protected"
    assert path_class(r"C:\Users\bob\Desktop\x.txt", ENV) == "protected"
    assert path_class(r"C:\Windows", ENV) == "protected"


def test_other_and_unclear_paths():
    assert path_class(r"C:\Users\ann\somewhere\x.txt", ENV) == "other"
    assert path_class(r"C:\Users\ann\Desktop\*.txt", ENV) == "other"
    assert path_class(r"%UNKNOWNVAR%\x", ENV) == "other"
    assert path_class("", ENV) == "other"


def test_symlink_out_of_workspace_is_not_workspace(tmp_path):
    profile = tmp_path / "User"
    desktop = profile / "Desktop"
    outside = tmp_path / "outside"
    desktop.mkdir(parents=True)
    outside.mkdir()
    link = desktop / "link"
    try:
        os.symlink(outside, link, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks not permitted on this machine")
    env = {"USERPROFILE": str(profile)}
    assert path_class(str(link / "secret.txt"), env) == "other"


# --------------------------------------------------------- classifier
@pytest.mark.parametrize("verb,args", [
    ("open", {"target": "notepad"}),
    ("open", {"target": "https://example.com"}),
    ("click", {"x": 10, "y": 20}),
    ("move", {"x": 10, "y": 20}),
    ("scroll", {"dx": 0, "dy": 120}),
    ("inspect", {}),
    ("say", {"text": "hello"}),
    ("type", {"text": "hello world"}),
    ("press", {"keys": ["ctrl", "s"]}),
    ("box", {"x": 1, "y": 2, "w": 3, "h": 4}),
])
def test_safe_actions_auto(verb, args):
    assert classify(verb, args, env=ENV).route == AUTO


def test_unknown_action_is_fail_closed():
    d = classify("teleport", {}, env=ENV)
    assert d.route == APPROVE
    assert classify("", {}, env=ENV).route == APPROVE


def test_install_and_uninstall():
    assert classify("install", {"name": "VLC"}, env=ENV).route == APPROVE
    d = classify("uninstall", {"name": "VLC"}, env=ENV)
    assert d.route == VOICE
    assert d.phrase == "approve uninstall"


def test_delete_single_file_needs_approval():
    d = classify("delete", {"path": r"C:\Users\ann\Desktop\old.txt"}, env=ENV)
    assert d.route == APPROVE


def test_delete_protected_wildcard_or_many_files_needs_phrase():
    assert classify("delete", {"path": r"C:\Windows\x.dll"}, env=ENV).route == VOICE
    assert classify("delete", {"path": r"C:\Users\ann\Desktop\*.txt"}, env=ENV).route == VOICE
    many = [rf"C:\Users\ann\Desktop\{i}.txt" for i in range(4)]
    d = classify("delete", {"paths": many}, env=ENV)
    assert d.route == VOICE and d.phrase == "approve delete"
    three = many[:3]
    assert classify("delete", {"paths": three}, env=ENV).route == APPROVE


def test_create_in_workspace_auto_but_existing_or_protected_needs_approval(tmp_path):
    env = {"USERPROFILE": str(tmp_path)}
    desktop = tmp_path / "Desktop"
    desktop.mkdir()
    new_file = desktop / "new.txt"
    assert classify("create_file", {"path": str(new_file)}, env=env).route == AUTO
    new_file.write_text("x")
    assert classify("create_file", {"path": str(new_file)}, env=env).route == APPROVE
    assert classify("create_file", {"path": r"C:\Windows\evil.dll"}, env=ENV).route == APPROVE
    assert classify("create_file", {"path": r"C:\Users\ann\other\x.txt"}, env=ENV).route == APPROVE


def test_write_file_rules(tmp_path):
    env = {"USERPROFILE": str(tmp_path)}
    desktop = tmp_path / "Desktop"
    desktop.mkdir()
    existing = desktop / "existing.txt"
    existing.write_text("x")
    assert classify("write_file", {"path": str(existing)}, env=env).route == APPROVE
    assert classify("write_file", {"path": str(desktop / "fresh.txt")}, env=env).route == AUTO
    d = classify("write_file", {"path": r"C:\Windows\System32\drivers\etc\hosts"}, env=ENV)
    assert d.route == VOICE and d.phrase == "approve system change"


def test_system_changes_need_explicit_phrase():
    d = classify("system_config", {"key": "power"}, env=ENV)
    assert d.route == VOICE and d.phrase == "approve system change"
    assert classify("admin", {"command": "net user"}, env=ENV).route == VOICE


def test_typed_shell_commands_are_classified():
    assert classify("type", {"text": "rm -rf C:\\Users\\ann\\Desktop"}, env=ENV).route == VOICE
    assert classify("type", {"text": "del C:\\Users\\ann\\Desktop\\a.txt"}, env=ENV).route == APPROVE
    assert classify("type", {"text": "winget install VLC"}, env=ENV).route == APPROVE
    assert classify("type", {"text": "winget uninstall VLC"}, env=ENV).route == VOICE
    assert classify("type", {"text": "reg add HKLM\\Software\\X"}, env=ENV).route == VOICE
    assert classify("type", {"text": "hello there"}, env=ENV).route == AUTO


def test_delete_key_press_needs_approval():
    assert classify("press", {"keys": ["delete"]}, env=ENV).route == APPROVE
    assert classify("press", {"keys": ["shift", "delete"]}, env=ENV).route == APPROVE
    assert classify("press", {"keys": ["ctrl", "c"]}, env=ENV).route == AUTO


# ------------------------------------------------------------ approvals
def test_pending_is_single_use_and_bound_to_one_id():
    mgr = ApprovalManager(clock=FakeClock())
    a = mgr.request("action-1", "Install VLC", APPROVE, approval_id="a1")
    b = mgr.request("action-2", "Delete folder", VOICE, "approve delete", approval_id="b1")
    assert mgr.resolve(a.id, True) is True
    assert mgr.resolve(a.id, True) is False
    assert b.state == "pending"
    assert mgr.active().id == "b1"


def test_unused_request_expires():
    clock = FakeClock()
    resolved = []
    mgr = ApprovalManager(clock=clock, on_resolve=lambda i, ok: resolved.append((i, ok)))
    p = mgr.request("action-1", "Do thing", APPROVE, approval_id="x")
    assert mgr.active() is not None
    clock.t += 31.0
    assert mgr.active() is None
    assert p.state == "expired"
    assert resolved == [("x", False)]
    assert mgr.resolve("x", True) is False


def test_voice_approval_phrases():
    mgr = ApprovalManager(clock=FakeClock())
    for i, phrase in enumerate(("Approve.", "approve", "approved", "yes, go ahead", "go ahead", "yes")):
        p = mgr.request("action-1", "Install app", APPROVE, approval_id=f"x{i}")
        assert mgr.match_speech(phrase).state == "approved"
        assert p.state == "approved"
    p = mgr.request("action-2", "Install app", APPROVE, approval_id="y")
    assert mgr.match_speech("deny").state == "denied"
    p = mgr.request("action-3", "Install app", APPROVE, approval_id="z")
    assert mgr.match_speech("cancel").state == "denied"
    assert p.state == "denied"


def test_voice_kind_requires_action_specific_phrase():
    mgr = ApprovalManager(clock=FakeClock())
    p = mgr.request("action-1", "Delete folder", VOICE, "approve delete", approval_id="d1")
    assert mgr.match_speech("yes") is None
    assert mgr.match_speech("approve") is None
    assert p.state == "pending"
    assert mgr.match_speech("Approve delete.").state == "approved"
    assert p.state == "approved"


def test_vague_speech_is_ignored_and_nothing_pending_never_matches():
    mgr = ApprovalManager(clock=FakeClock())
    assert mgr.match_speech("approve") is None
    p = mgr.request("action-1", "Install app", APPROVE, approval_id="x")
    for text in ("I approve of this plan for later", "can you approve it", "yes but wait",
                 "what do you think about this app", "okay so approve later", "sure"):
        assert mgr.match_speech(text) is None, text
    assert p.state == "pending"


def test_speech_while_assistant_speaking_is_ignored():
    mgr = ApprovalManager(clock=FakeClock())
    p = mgr.request("action-1", "Install app", APPROVE, approval_id="x")
    mgr.set_speaking(True)
    assert mgr.match_speech("approve") is None
    assert p.state == "pending"
    mgr.set_speaking(False)
    assert mgr.match_speech("approve").id == "x"


def test_speech_resolves_only_the_active_request():
    got = []
    mgr = ApprovalManager(clock=FakeClock(), on_resolve=lambda i, ok: got.append((i, ok)))
    mgr.request("action-1", "First", APPROVE, approval_id="a")
    mgr.request("action-2", "Second", APPROVE, approval_id="b")
    m = mgr.match_speech("yes go ahead")
    assert m.id == "b" and m.state == "approved"
    assert got == [("b", True)]
    assert mgr.active().id == "a"
