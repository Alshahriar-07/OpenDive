"""Smart permission classifier and pending-approval registry (v2.0).

The classifier routes every action:

    auto     safe and reversible: run immediately, no prompt
    approve  privileged: ask the user (app dialog or voice)
    voice    especially destructive: require an explicit spoken phrase
             (for example "approve delete")

Unknown actions are always routed to approval (fail-closed). The existing
safety gate stays the final check for every action.
"""

from __future__ import annotations

import os
import re
import time
import uuid
from dataclasses import dataclass
from typing import Any, Callable, Mapping

from ..draw import ALL_DRAW_VERBS

AUTO = "auto"
APPROVE = "approve"
VOICE = "voice"

# Deleting more than this many files is a bulk delete (needs an explicit phrase).
MAX_AUTO_DELETE_FILES = 3

# Desktop verbs that are safe and reversible.
AUTO_VERBS = {
    "move", "click", "double", "drag", "scroll", "wait", "inspect", "say",
    "done", "task", "note", "point", "point_at", "el_point", "focus", "open",
    "copy", "hold", "release", "el_press", "el_type", "el_focus", "key",
    "press", "type", "clear", "erase",
} | set(ALL_DRAW_VERBS)

# File / system action verbs (used by tools and the Live agent).
INSTALL_VERBS = {"install"}
UNINSTALL_VERBS = {"uninstall"}
DELETE_VERBS = {"delete", "delete_file", "delete_dir", "remove"}
CREATE_VERBS = {"create", "create_file", "create_dir", "mkdir", "touch"}
WRITE_VERBS = {"write", "write_file", "overwrite", "edit_file", "move_file", "rename"}
SYSTEM_VERBS = {"modify_system", "system_config", "registry", "admin", "shell", "run_command"}

_SHELL_UNINSTALL = re.compile(
    r"\b(winget\s+uninstall|msiexec(\.exe)?\s+/x|uninstall-package|choco\s+uninstall|"
    r"scoop\s+uninstall|remove-appxpackage|pip\s+uninstall)\b",
    re.I,
)
_SHELL_INSTALL = re.compile(
    r"\b(winget\s+install|msiexec(\.exe)?\s+/i|choco\s+install|scoop\s+install|"
    r"install-package|add-appxpackage|pip\s+install)\b",
    re.I,
)
_SHELL_DELETE = re.compile(
    r"\b(rm|del|erase|rmdir|rd|remove-item|ri|unlink)\b",
    re.I,
)
_SHELL_BULK = re.compile(r"(\*|\?|-rf\b|-r\b|-recurse|/s\b|\s-s\b|\s-r\b)", re.I)
_SHELL_ADMIN = re.compile(
    r"\b(reg\s+(add|delete|import)|bcdedit|shutdown|diskpart|format|takeown|icacls|"
    r"net\s+(user|localgroup)|sc\s+(create|delete|config|stop|start)|sfc\b|dism\b|"
    r"set-executionpolicy|runas|schtasks|netsh|powercfg|setx)\b",
    re.I,
)

APPROVE_PHRASES = {"approve", "approved", "yes go ahead", "go ahead", "yes"}
DENY_PHRASES = {"deny", "denied", "cancel", "no", "stop"}
_FILLER = {"please", "uh", "um", "uhm", "ok", "okay", "opendive"}


@dataclass(frozen=True)
class Decision:
    route: str
    reason: str
    phrase: str = ""


def _voice(phrase: str, reason: str) -> Decision:
    return Decision(VOICE, reason, phrase)


def _approve(reason: str, phrase: str = "I need permission to continue. Do you approve?") -> Decision:
    return Decision(APPROVE, reason, phrase)


# --------------------------------------------------------------------- paths
def _env_get(env: Mapping[str, str], name: str) -> str | None:
    if name in env:
        return env[name]
    low = name.lower()
    for k, v in env.items():
        if k.lower() == low:
            return v
    return None


def _expand(text: str, env: Mapping[str, str]) -> str:
    def pct(m: re.Match) -> str:
        val = _env_get(env, m.group(1))
        return val if val else m.group(0)

    text = re.sub(r"%([^%]+)%", pct, text)

    def dollar(m: re.Match) -> str:
        val = _env_get(env, m.group(1) or m.group(2))
        return val if val else m.group(0)

    text = re.sub(r"\$\{([^}]+)\}|\$([A-Za-z_][A-Za-z0-9_]*)", dollar, text)
    if text == "~" or text.startswith(("~/", "~\\")):
        home = _env_get(env, "USERPROFILE") or _env_get(env, "HOME")
        if home:
            text = home + text[1:]
    return text


def normalize_path(path: str, env: Mapping[str, str] | None = None, cwd: str | None = None) -> str:
    """Expand variables, resolve `..`, symlinks and junctions, case-fold."""
    env = os.environ if env is None else env
    text = str(path or "").strip().strip('"').strip("'")
    if not text:
        return ""
    text = _expand(text, env)
    base = cwd or _env_get(env, "USERPROFILE") or os.getcwd()
    if not os.path.isabs(text) and not re.match(r"^[A-Za-z]:[\\/]", text):
        text = os.path.join(base, text)
    text = os.path.normpath(text)
    try:
        text = os.path.realpath(text)
    except OSError:
        pass
    return os.path.normcase(os.path.normpath(text))


def _under(path: str, root: str) -> bool:
    if not root:
        return False
    root = root.rstrip("\\/")
    if not root:
        return False
    return path == root or path.startswith(root + os.sep)


def _roots(env: Mapping[str, str]) -> tuple[list[str], list[str], str | None]:
    profile = _env_get(env, "USERPROFILE") or _env_get(env, "HOME")
    workspace: list[str] = []
    protected: list[str] = []
    if profile:
        up = normalize_path(profile, env)
        for name in ("Desktop", "Documents", "Downloads", "Pictures"):
            workspace.append(normalize_path(os.path.join(up, name), env))
        onedrive = _env_get(env, "OneDrive") or _env_get(env, "OneDriveConsumer")
        if onedrive:
            od = normalize_path(onedrive, env)
            for name in ("Desktop", "Documents"):
                workspace.append(normalize_path(os.path.join(od, name), env))
    for name in ("WINDIR", "SystemRoot", "ProgramFiles", "ProgramFiles(x86)", "ProgramData"):
        val = _env_get(env, name)
        if val:
            protected.append(normalize_path(val, env))
    if profile:
        protected.append(normalize_path(os.path.join(profile, "AppData", "Roaming", "Opendive"), env))
        protected.append(normalize_path(os.path.join(profile, "AppData", "Local", "Opendive"), env))
    for name in ("APPDATA", "LOCALAPPDATA"):
        val = _env_get(env, name)
        if val:
            protected.append(normalize_path(os.path.join(val, "Opendive"), env))
    return workspace, protected, (normalize_path(profile, env) if profile else None)


def path_class(path: str, env: Mapping[str, str] | None = None) -> str:
    """Return "workspace", "protected" or "other" for a path."""
    env = os.environ if env is None else env
    raw = str(path or "").strip()
    if not raw or any(ch in raw for ch in "*?"):
        return "other"
    text = _expand(raw, env)
    if re.search(r"%[^%]+%|\$\{?[A-Za-z_]", text):
        return "other"  # an unknown variable: do not guess
    norm = normalize_path(raw, env)
    if not norm:
        return "other"
    # A drive root (C:\) is protected.
    if re.fullmatch(r"[a-z]:\\?", norm):
        return "protected"
    workspace, protected, profile = _roots(env)
    for root in protected:
        if _under(norm, root):
            return "protected"
    if profile:
        users_dir = os.path.dirname(profile.rstrip("\\/"))
        if users_dir and _under(norm, normalize_path(users_dir, env)) and not _under(norm, profile):
            return "protected"
        if _under(norm, normalize_path(os.path.join(profile, "AppData"), env)):
            return "protected"
    for root in workspace:
        if _under(norm, root):
            return "workspace"
    return "other"


# ---------------------------------------------------------------- classifier
def _classify_typed_text(text: str) -> Decision:
    """Text typed by the assistant: watch for shell commands with real impact."""
    text = str(text or "")
    if not text.strip():
        return Decision(AUTO, "plain text")
    if _SHELL_UNINSTALL.search(text):
        return _voice("approve uninstall", "typing an uninstall command")
    if _SHELL_ADMIN.search(text):
        return _voice("approve system change", "typing a system command")
    if _SHELL_DELETE.search(text):
        if _SHELL_BULK.search(text):
            return _voice("approve delete", "typing a bulk delete command")
        return _approve("typing a delete command")
    if _SHELL_INSTALL.search(text):
        return _approve("typing an install command")
    return Decision(AUTO, "plain text")


def _targets(args: Mapping[str, Any]) -> list[str]:
    out: list[str] = []
    for key in ("path", "paths", "target", "targets", "file", "files", "dir", "directory", "source", "destination"):
        val = args.get(key)
        if isinstance(val, str) and val.strip():
            out.append(val)
        elif isinstance(val, (list, tuple)):
            out.extend(str(v) for v in val if str(v).strip())
    return out


def _exists(path: str) -> bool:
    try:
        return os.path.exists(path)
    except OSError:
        return False


def _classify_delete(args: Mapping[str, Any], env: Mapping[str, str] | None) -> Decision:
    paths = _targets(args)
    if not paths:
        return _approve("delete with no clear target")
    bulk = len(paths) > MAX_AUTO_DELETE_FILES
    for raw in paths:
        if any(ch in raw for ch in "*?"):
            bulk = True
            continue
        norm = normalize_path(raw, env)
        if path_class(raw, env) == "protected":
            return _voice("approve delete", "deleting a protected path")
        try:
            if os.path.isdir(norm):
                bulk = True
        except OSError:
            pass
    if bulk:
        return _voice("approve delete", "bulk delete")
    return _approve("deleting a file")


def _classify_create(args: Mapping[str, Any], env: Mapping[str, str] | None) -> Decision:
    paths = _targets(args)
    if not paths:
        return _approve("create with no clear target")
    for raw in paths:
        norm = normalize_path(raw, env)
        kind = path_class(raw, env)
        if kind != "workspace" or _exists(norm) or any(ch in raw for ch in "*?"):
            return _approve("creating outside the workspace or overwriting")
    return Decision(AUTO, "creating a new item in a workspace folder")


def _classify_write(args: Mapping[str, Any], env: Mapping[str, str] | None) -> Decision:
    paths = _targets(args)
    if not paths:
        return _approve("write with no clear target")
    for raw in paths:
        norm = normalize_path(raw, env)
        kind = path_class(raw, env)
        if kind == "protected":
            return _voice("approve system change", "modifying a protected file")
        if any(ch in raw for ch in "*?") and kind != "workspace":
            return _approve("writing to an unclear path")
        if kind == "workspace" and _exists(norm):
            return _approve("overwriting an existing file")
        if kind != "workspace":
            return _approve("writing outside the workspace")
    return Decision(AUTO, "creating a new file in a workspace folder")


def classify(
    verb: str,
    args: Mapping[str, Any] | None = None,
    raw: str = "",
    platform: str = "windows",
    env: Mapping[str, str] | None = None,
) -> Decision:
    """Route one action: auto, approve or voice. Unknown verbs require approval."""
    args = dict(args or {})
    v = str(verb or "").strip().lower()
    if not v:
        return _approve("unrecognized action")
    if v in INSTALL_VERBS:
        return _approve("installing an application")
    if v in UNINSTALL_VERBS:
        return _voice("approve uninstall", "uninstalling an application")
    if v in DELETE_VERBS:
        return _classify_delete(args, env)
    if v in CREATE_VERBS:
        return _classify_create(args, env)
    if v in WRITE_VERBS:
        return _classify_write(args, env)
    if v in SYSTEM_VERBS:
        return _voice("approve system change", "changing system configuration")
    if v in AUTO_VERBS:
        if v in ("type", "el_type"):
            return _classify_typed_text(str(args.get("text") or ""))
        if v in ("press", "hold"):
            keys = args.get("keys") or ([args.get("key")] if args.get("key") else [])
            names = {str(k).lower() for k in keys}
            if "delete" in names:
                if "shift" in names:
                    return _approve("deleting with Shift+Delete")
                return _approve("pressing Delete")
        return Decision(AUTO, "safe and reversible")
    return _approve(f"unrecognized action: {v[:40]}")


# ----------------------------------------------------------- approvals
@dataclass
class PendingApproval:
    id: str
    action_id: str
    summary: str
    kind: str
    phrase: str
    state: str = "pending"
    created: float = 0.0
    expires: float = 0.0


@dataclass(frozen=True)
class SpeechMatch:
    id: str
    state: str  # approved | denied


def _norm_speech(text: str) -> str:
    words = re.sub(r"[^a-z0-9\s]", " ", str(text or "").lower()).split()
    while words and words[0] in _FILLER:
        words.pop(0)
    while words and words[-1] in _FILLER:
        words.pop()
    return " ".join(words)


class ApprovalManager:
    """Pending approvals bound to one action id each. One use, short timeout."""

    def __init__(
        self,
        *,
        clock: Callable[[], float] = time.monotonic,
        timeout_approve: float = 30.0,
        timeout_voice: float = 45.0,
        on_resolve: Callable[[str, bool], None] | None = None,
    ) -> None:
        self.clock = clock
        self.timeout_approve = timeout_approve
        self.timeout_voice = timeout_voice
        self.on_resolve = on_resolve
        self.speaking = False
        self._pending: dict[str, PendingApproval] = {}
        self._last: PendingApproval | None = None

    def set_speaking(self, value: bool) -> None:
        self.speaking = bool(value)

    def _expire(self) -> None:
        now = self.clock()
        for p in list(self._pending.values()):
            if p.state == "pending" and now >= p.expires:
                p.state = "expired"
                self._pending.pop(p.id, None)
                self._last = p
                if self.on_resolve is not None:
                    self.on_resolve(p.id, False)

    def request(
        self,
        action_id: str,
        summary: str,
        kind: str = APPROVE,
        phrase: str = "",
        approval_id: str | None = None,
    ) -> PendingApproval:
        self._expire()
        aid = approval_id or uuid.uuid4().hex
        timeout = self.timeout_voice if kind == VOICE else self.timeout_approve
        if not phrase:
            phrase = "approve delete" if kind == VOICE else "I need permission to continue. Do you approve?"
        now = self.clock()
        p = PendingApproval(
            id=aid, action_id=str(action_id), summary=str(summary), kind=kind,
            phrase=phrase, state="pending", created=now, expires=now + timeout,
        )
        self._pending[aid] = p
        self._last = p
        return p

    def active(self) -> PendingApproval | None:
        self._expire()
        pending = [p for p in self._pending.values() if p.state == "pending"]
        return pending[-1] if pending else None

    def resolve(self, approval_id: str, state: Any, source: str = "ui") -> bool:
        self._expire()
        p = self._pending.get(approval_id)
        if p is None or p.state != "pending":
            return False
        if state in (True, "approve", "approved"):
            p.state = "approved"
        elif state == "expired":
            p.state = "expired"
        else:
            p.state = "denied"
        self._pending.pop(approval_id, None)
        self._last = p
        return True

    def _finish_match(self, p: PendingApproval, state: str) -> SpeechMatch:
        p.state = state
        self._pending.pop(p.id, None)
        self._last = p
        if self.on_resolve is not None:
            self.on_resolve(p.id, state == "approved")
        return SpeechMatch(p.id, state)

    def match_speech(self, text: str) -> SpeechMatch | None:
        """Match a short direct approval utterance while a request is open.

        Returns None when nothing is pending, the assistant is speaking, or the
        speech is not a whole-utterance approve/deny phrase.
        """
        if self.speaking:
            return None
        p = self.active()
        if p is None:
            return None
        norm = _norm_speech(text)
        if not norm or len(norm.split()) > 8:
            return None
        if p.kind == VOICE:
            needed = _norm_speech(p.phrase or "approve delete")
            if norm == needed:
                return self._finish_match(p, "approved")
            if norm in DENY_PHRASES:
                return self._finish_match(p, "denied")
            return None
        if norm in APPROVE_PHRASES:
            return self._finish_match(p, "approved")
        if norm in DENY_PHRASES:
            return self._finish_match(p, "denied")
        return None

    def snapshot(self) -> dict[str, Any]:
        p = self.active() or self._last
        if p is None:
            return {"state": "none"}
        return {
            "id": p.id, "action_id": p.action_id, "summary": p.summary, "kind": p.kind,
            "phrase": p.phrase, "state": p.state, "expires": p.expires,
            "remaining": max(0.0, p.expires - self.clock()) if p.state == "pending" else 0.0,
        }
