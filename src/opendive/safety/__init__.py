"""Safety: allow/deny rules, decider risk scores, confirmations, kill switch."""

from .gate import SafetyGate, Verdict, terminal_confirm
from .killswitch import KillSwitch
from .permissions import (
    APPROVE,
    AUTO,
    VOICE,
    ApprovalManager,
    Decision,
    PendingApproval,
    SpeechMatch,
    classify,
    normalize_path,
    path_class,
)

__all__ = [
    "SafetyGate", "Verdict", "KillSwitch", "terminal_confirm",
    "classify", "normalize_path", "path_class", "Decision",
    "ApprovalManager", "PendingApproval", "SpeechMatch",
    "AUTO", "APPROVE", "VOICE",
]
