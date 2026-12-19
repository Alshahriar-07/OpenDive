"""v2.1 safety modes: exactly Normal and Max.

Normal (default) runs every action without asking, except a short list of
irreversible or high-risk actions. Those ask with a small inline
confirmation on the Island ("...? Say or tap Yes") that disappears after 8
seconds and counts as No when unanswered:

- bulk delete (recursive or wildcard delete commands, deleting many files)
- formatting or wiping a drive
- uninstalling system software
- sending money
- changing system security settings (firewall, Defender, UAC, ...)

Max (god mode) has no restrictions and no prompts at all.

Both modes: pressing Esc twice within a second stops everything (the kill
switch lives in the desktop app's own keyboard-hook thread).

Everything in this module is local rule matching (regular expressions on
the planned command). No model is called and no network request is made.
"""

from __future__ import annotations

import json
import os
import re
import threading
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

NORMAL = "normal"
MAX = "max"
MODES = (NORMAL, MAX)

#: How long an inline confirmation stays on the Island before it counts as No.
CONFIRM_TIMEOUT_S = 8.0

#: Short question shown on the Island. The button and the spoken word are "Yes".
CONFIRM_HINT = "Say or tap Yes"

_QUESTIONS = {
    "bulk_delete": "Delete these files? " + CONFIRM_HINT,
    "wipe": "Format or wipe this drive? " + CONFIRM_HINT,
    "uninstall": "Uninstall this system software? " + CONFIRM_HINT,
    "money": "Send this payment? " + CONFIRM_HINT,
    "security": "Change system security settings? " + CONFIRM_HINT,
}


@dataclass(frozen=True)
class HighRisk:
    kind: str
    question: str
    reason: str


def normalize_mode(value: Any) -> str:
    return MAX if str(value or "").strip().lower() == MAX else NORMAL


def current_mode(env: Mapping[str, str] | None = None) -> str:
    """The brain's safety mode: OPENDIVE_SAFETY_MODE (normal | max).

    Empty when the brain was not started by a v2.1 desktop app (the CLI and
    older clients keep their own gate behaviour).
    """
    raw = (os.environ if env is None else env).get("OPENDIVE_SAFETY_MODE", "")
    value = str(raw or "").strip().lower()
    return value if value in MODES else ""


# --------------------------------------------------------------------- rules
# Each rule is (kind, pattern, short reason). Patterns run on lowercased
# command text; keep them specific so ordinary typing never asks.
_MONEY = r"(?:\$\s*\d|usd\b|eur\b|gbp\b|£|€|¥|inr\b|rupees?\b|\d+(?:[.,]\d+)?\s*(?:dollars?|euros?|pounds?|bucks|grand))"

_RULES: tuple[tuple[str, re.Pattern[str], str], ...] = (
    # Formatting or wiping a drive / partition / disk.
    ("wipe", re.compile(r"\bformat(?:\.com|\.exe)?\s+[a-z]:(?:\s|$|/)", re.I), "formatting a drive"),
    (
        "wipe",
        re.compile(
            r"\bformat-volume\b|\bclear-disk\b|\binitialize-disk\b|\bremove-partition\b|\bdiskpart\b|"
            r"\bwipefs\b|\bmkfs(?:\.[a-z0-9]+)?\b|\bcipher(?:\.exe)?\s+/w\b|\bshred\b[^\n]*/dev/",
            re.I,
        ),
        "wiping a drive",
    ),
    (
        "wipe",
        re.compile(r"\bdd\b[^\n]*\bof=/dev/|\bdd\b[^\n]*\bof=\\\\\.\\physicaldrive|\bclean\b[^\n]*\ball\b", re.I),
        "wiping a disk",
    ),
    (
        "wipe",
        re.compile(r"\b(?:format|wipe|erase|reformat)\s+(?:the\s+|my\s+|this\s+)?(?:drive|disk|partition|volume|hard\s*drive|ssd|usb|flash\s*drive)\b", re.I),
        "formatting or wiping a drive",
    ),
    # Uninstalling system software (Windows features, Defender, runtimes, ...).
    (
        "uninstall",
        re.compile(
            r"\b(?:uninstall|remove)-windowsfeature\b|\bdisable-windowsoptionalfeature\b|"
            r"\bdism(?:\.exe)?\b[^\n]*\s/(?:remove|disable-feature)\b|\bwusa(?:\.exe)?\b[^\n]*\s/uninstall\b",
            re.I,
        ),
        "uninstalling Windows features",
    ),
    (
        "uninstall",
        re.compile(
            r"\b(?:remove-appxpackage|winget\s+uninstall|choco\s+uninstall|msiexec(?:\.exe)?\s+/x)\b[^\n]*"
            r"\b(?:windows|microsoft|defender|security|edge|store|runtime|visual\s*c\+\+|redistributable|\.net)\b",
            re.I,
        ),
        "uninstalling system software",
    ),
    (
        "uninstall",
        re.compile(
            r"\buninstall\b[^\n]*\b(?:windows\s+(?:defender|security|update|features?)|microsoft\s+edge|"
            r"system\s+software|antivirus|firewall|runtime|visual\s*c\+\+)\b",
            re.I,
        ),
        "uninstalling system software",
    ),
    # Bulk delete.
    ("bulk_delete", re.compile(r"\b(?:del|erase)\b[^\n]*(?:\*|/[a-z]*[sq][a-z]*\b)", re.I), "bulk delete command"),
    ("bulk_delete", re.compile(r"\b(?:rd|rmdir)\b[^\n]*(?:\s/s\b|\*)", re.I), "recursive folder delete"),
    ("bulk_delete", re.compile(r"\bremove-item\b[^\n]*(?:\s-recurse\b|\s-ri\b|\s-r\b)", re.I), "recursive delete"),
    ("bulk_delete", re.compile(r"\bget-childitem\b[^\n]*\|[^\n]*\b(?:remove-item|ri|del|erase)\b", re.I), "piped bulk delete"),
    ("bulk_delete", re.compile(r"\brm\b[^\n]*(?:\s-[a-z]*r[a-z]*\b|\*)", re.I), "recursive delete"),
    ("bulk_delete", re.compile(r"\brimraf\b|\bdel(?:ete)?\s+(?:all|every)\s+(?:the\s+)?files\b", re.I), "bulk delete"),
    # Sending money.
    ("money", re.compile(r"\b(?:send|transfer|wire|pay)\b[^\n]{0,60}?" + _MONEY, re.I | re.S), "sending money"),
    (
        "money",
        re.compile(
            r"\b(?:send|transfer|wire)\s+money\b|\b(?:pay|send|transfer)\b[^\n]*\b(?:paypal|venmo|cash\s*app|zelle|wise|"
            r"payoneer|revolut|bank|iban|swift|bitcoin|btc|ethereum|usdt|crypto|wallet)\b",
            re.I,
        ),
        "sending money",
    ),
    (
        "money",
        re.compile(
            r"\b(?:place\s+(?:the\s+|your\s+|my\s+)?order|buy\s+now|complete\s+(?:the\s+)?(?:purchase|payment|order)|"
            r"confirm\s+(?:the\s+)?(?:purchase|payment|order)|make\s+(?:a\s+)?payment|submit\s+payment|"
            r"authorize\s+payment|donate\s+now)\b",
            re.I,
        ),
        "making a payment",
    ),
    # Changing system security settings.
    (
        "security",
        re.compile(
            r"\b(?:set|add|remove)-mppreference\b|\bdisableantimalware\b|\bdisableantispyware\b|"
            r"\bdisablebehaviormonitoring\b|\bdisableioavprotection\b|\bdisableantivirus\b|"
            r"\bdefender\b[^\n]*\b(?:disable|turn\s+off|exclusion|exclusionpath|exclusionprocess)\b",
            re.I,
        ),
        "changing Defender settings",
    ),
    (
        "security",
        re.compile(
            r"\b(?:turn\s+off|disable|enable|bypass|stop)\b[^\n]{0,40}\b(?:firewall|windows\s+defender|defender|"
            r"antivirus|anti-virus|uac|user\s+account\s+control|windows\s+security|smartscreen|smart\s+screen|"
            r"tamper\s+protection|bitlocker|secure\s+boot|credential\s+guard|core\s+isolation|memory\s+integrity|"
            r"real-?time\s+protection)\b",
            re.I,
        ),
        "changing system security settings",
    ),
    (
        "security",
        re.compile(
            r"\bnetsh(?:\.exe)?\b[^\n]*advfirewall[^\n]*(?:state\s+off|opmode\s+disable)|"
            r"\bset-netfirewallprofile\b[^\n]*-enabled\s+(?:false|0)|\bnew-netfirewallrule\b[^\n]*-action\s+allow",
            re.I,
        ),
        "changing firewall settings",
    ),
    (
        "security",
        re.compile(
            r"\bmanage-bde\b[^\n]*-off(?:line)?\b|\bdisable-bitlocker\b|"
            r"\bbcdedit\b[^\n]*\b(?:testsigning|nointegritychecks|disable)\b|"
            r"\bset-executionpolicy\b[^\n]*\b(?:unrestricted|bypass)\b",
            re.I,
        ),
        "changing boot or execution policy",
    ),
    (
        "security",
        re.compile(
            r"\breg(?:\.exe)?\s+(?:add|delete|import)\b[^\n]*(?:enablelua|disableantispyware|disableantimalware|"
            r"windows\s+defender|firewall|policies\\system|uac|securityhealth|credssp)",
            re.I,
        ),
        "changing security registry settings",
    ),
    (
        "security",
        re.compile(r"\bset-itemproperty\b[^\n]*(?:enablelua|disableantispyware|disableantimalware|firewall|defender)", re.I),
        "changing security registry settings",
    ),
    (
        "security",
        re.compile(r"\b(?:sc(?:\.exe)?|stop-service|set-service)\b[^\n]*\b(?:windefend|mpssvc|securityhealthservice|wscsvc|sense|wdnissvc)\b", re.I),
        "stopping a security service",
    ),
    (
        "security",
        re.compile(
            r"\bnet\s+user\b[^\n]*\b(?:administrator|guest)\b[^\n]*(?:/active:\s*(?:yes|no)|/add\b)|"
            r"\bnet\s+localgroup\s+administrators\b[^\n]*/add\b|\bsecedit(?:\.exe)?\b[^\n]*/configure\b|"
            r"\bvssadmin(?:\.exe)?\b[^\n]*delete\b[^\n]*shadows\b|\bwbadmin(?:\.exe)?\b[^\n]*delete\b",
            re.I,
        ),
        "changing accounts or backups",
    ),
)


def _hit(kind: str, reason: str, question: str | None = None) -> HighRisk:
    return HighRisk(kind, question or _QUESTIONS[kind], reason)


def detect_text(text: str) -> HighRisk | None:
    """Match a command line or typed text against the high-risk rules."""
    body = str(text or "")
    if not body.strip():
        return None
    for kind, rx, reason in _RULES:
        if rx.search(body):
            return _hit(kind, reason)
    return None


_TOOL_VERBS = {
    "delete": "bulk_delete",
    "delete_file": "bulk_delete",
    "delete_files": "bulk_delete",
    "delete_dir": "bulk_delete",
    "remove": "bulk_delete",
    "remove_files": "bulk_delete",
    "uninstall": "uninstall",
    "pay": "money",
    "purchase": "money",
    "send_money": "money",
    "transfer": "money",
    "donate": "money",
    "buy": "money",
    "format": "wipe",
    "format_drive": "wipe",
    "wipe": "wipe",
    "wipe_drive": "wipe",
    "modify_system": "security",
    "system_config": "security",
    "registry": "security",
    "set_security": "security",
    "shell": "security",
    "run_command": "security",
}
_SKIP_VERBS = {
    "move", "wait", "say", "done", "note", "task", "answer", "el_answer", "inspect", "copy", "open",
    "point", "point_at", "el_point", "clear", "erase", "click", "double", "drag", "scroll",
}
_ENTER_KEYS = {"return", "enter", "keypad_enter", "numpad_enter"}


def _tool_paths(args: Mapping[str, Any]) -> list[str]:
    out: list[str] = []
    for key in ("path", "paths", "target", "targets", "file", "files", "dir", "directory"):
        value = args.get(key)
        if isinstance(value, str) and value.strip():
            out.append(value)
        elif isinstance(value, (list, tuple)):
            out.extend(str(v) for v in value if str(v).strip())
    return out


def _delete_count(args: Mapping[str, Any]) -> int:
    for key in ("count", "file_count", "num_files"):
        value = args.get(key)
        if isinstance(value, int) and not isinstance(value, bool) and value > 0:
            return value
    return len(_tool_paths(args))


def detect_command(cmd: Any, typed_line: str = "", safety_check: bool = True) -> HighRisk | None:
    """High-risk check for one parsed command. Local regex rules only."""
    verb = str(getattr(cmd, "verb", "") or "").strip().lower()
    args = dict(getattr(cmd, "args", None) or {})
    raw = str(getattr(cmd, "raw", "") or "")

    if verb in _TOOL_VERBS:
        kind = _TOOL_VERBS[verb]
        if kind != "bulk_delete":
            return _hit(kind, kind.replace("_", " "))
        paths = _tool_paths(args)
        count = _delete_count(args)
        recursive = bool(args.get("recursive") or args.get("all") or args.get("recurse") or args.get("force"))
        wildcard = any(ch in p for p in paths for ch in "*?")
        if recursive or wildcard or count > 3:
            question = f"Delete {count} files? {CONFIRM_HINT}" if count > 3 else None
            return _hit("bulk_delete", "bulk delete", question)
        return None

    if verb in ("type", "el_type"):
        text = str(args.get("text") or "")
        combined = (typed_line or "") + text
        # Whole typed line first: a command split over several `type` commands
        # or finished by Return is matched once the pieces are together.
        return detect_text(combined) or detect_text(text)

    if verb in ("press", "hold"):
        keys = {str(k).lower() for k in (args.get("keys") or ([args.get("key")] if args.get("key") else []))}
        if keys & _ENTER_KEYS and typed_line:
            return detect_text(typed_line)
        return detect_text(raw)

    if verb in _SKIP_VERBS:
        return None

    text = str(args.get("text") or args.get("command") or "")
    return detect_text(text or raw)


# ------------------------------------------------------------------- speech
_YES = {
    "yes", "yeah", "yep", "yup", "yes please", "yes go ahead", "go ahead", "do it", "confirm", "confirmed",
    "approve", "approved", "ok yes", "sure", "do it now", "yes do it",
}
_NO = {
    "no", "nope", "nah", "no thanks", "no thank you", "cancel", "stop", "don't", "dont", "don't do it",
    "do not", "deny", "denied", "abort",
}


def _words(text: str) -> str:
    cleaned = re.sub(r"[^a-z0-9'\s]", " ", str(text or "").lower())
    parts = [p for p in cleaned.split() if p]
    fillers = {"please", "uh", "um", "uhm", "ok", "okay", "opendive"}
    while parts and parts[0] in fillers:
        parts.pop(0)
    while parts and parts[-1] in fillers:
        parts.pop()
    return " ".join(parts)


def speech_answer(text: str) -> bool | None:
    """True for a spoken Yes, False for a spoken No, None for anything else."""
    norm = _words(text)
    if not norm or len(norm.split()) > 6:
        return None
    if norm in _YES:
        return True
    if norm in _NO:
        return False
    return None


# ---------------------------------------------------------------- action log
def default_action_log_path() -> Path:
    override = os.environ.get("OPENDIVE_ACTION_LOG")
    if override:
        path = Path(override)
    elif os.environ.get("APPDATA"):
        path = Path(os.environ["APPDATA"]) / "OpenDive" / "action_log.jsonl"
    else:
        path = Path.home() / ".config" / "opendive-desktop" / "action_log.jsonl"
    return path


class ActionLog:
    """Append-only local action log (JSON lines in app data). Never networked."""

    def __init__(self, path: Path | str | None = None, *, enabled: bool = True) -> None:
        self.path = Path(path) if path is not None else default_action_log_path()
        self.enabled = enabled
        self._lock = threading.Lock()

    def write(self, event: str, **fields: Any) -> None:
        if not self.enabled:
            return
        entry = {
            "time": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
            "event": str(event),
            **{k: v for k, v in fields.items() if v is not None},
        }
        try:
            line = json.dumps(entry, ensure_ascii=False, default=str)
            with self._lock:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                with open(self.path, "a", encoding="utf-8", newline="\n") as fh:
                    fh.write(line + "\n")
        except Exception:
            # The log must never break an action.
            pass

    def read(self, limit: int = 200) -> list[dict[str, Any]]:
        try:
            lines = self.path.read_text(encoding="utf-8").splitlines()[-limit:]
        except OSError:
            return []
        out: list[dict[str, Any]] = []
        for line in lines:
            try:
                item = json.loads(line)
            except ValueError:
                continue
            if isinstance(item, dict):
                out.append(item)
        return out


_DEFAULT_LOG: ActionLog | None = None


def action_log() -> ActionLog:
    global _DEFAULT_LOG
    if _DEFAULT_LOG is None or _DEFAULT_LOG.path != default_action_log_path():
        _DEFAULT_LOG = ActionLog()
    return _DEFAULT_LOG


def reset_action_log() -> None:
    global _DEFAULT_LOG
    _DEFAULT_LOG = None


__all__ = [
    "NORMAL", "MAX", "MODES", "CONFIRM_TIMEOUT_S", "CONFIRM_HINT", "HighRisk",
    "normalize_mode", "current_mode", "detect_text", "detect_command", "speech_answer",
    "ActionLog", "action_log", "default_action_log_path", "reset_action_log",
]
