"""Email adapter interface for Opendive (design only, no provider connected).

No email provider has been chosen yet. This module defines the small contract a
provider adapter must implement so that Gmail OAuth, Microsoft OAuth or
IMAP/SMTP can be added later without changing the rest of the app. Nothing here
connects to a server, holds credentials or reports a connected account: the
registry starts empty and ``available_providers()`` returns no names until a
real adapter registers itself.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Iterable


@dataclass(frozen=True)
class EmailAccount:
    """A connected mailbox. ``provider`` is the adapter name, e.g. "gmail"."""

    provider: str
    address: str
    display_name: str = ""


@dataclass(frozen=True)
class EmailMessage:
    """One message as adapters return it and accept it for sending."""

    uid: str
    subject: str
    sender: str
    recipients: tuple[str, ...] = ()
    date: str = ""
    snippet: str = ""
    body: str = ""
    unread: bool = False
    labels: tuple[str, ...] = field(default_factory=tuple)


class EmailAdapter(ABC):
    """Contract for one email provider.

    An adapter owns authentication for its provider. ``connect`` must raise
    ``EmailNotConnected`` (or a provider error) when it cannot authenticate; it
    must never return a fake connected state. Tokens and passwords belong in
    the app's SecretStore, not in this object's public fields.
    """

    name: str = ""
    display_name: str = ""

    @abstractmethod
    def connect(self) -> EmailAccount:
        """Authenticate and return the connected account."""

    @abstractmethod
    def disconnect(self) -> None:
        """Forget the current session (does not delete stored credentials)."""

    @abstractmethod
    def list_messages(self, *, limit: int = 20, unread_only: bool = False) -> list[EmailMessage]:
        """Return recent messages, newest first."""

    @abstractmethod
    def send(self, message: EmailMessage) -> str:
        """Send a message and return its provider id."""

    @abstractmethod
    def status(self) -> dict:
        """Return real connection state: {"connected": bool, "account": str | None}."""


class EmailNotConnected(RuntimeError):
    """Raised when an adapter method is used before a successful connect."""


_ADAPTERS: dict[str, type[EmailAdapter]] = {}


def register_adapter(cls: type[EmailAdapter]) -> type[EmailAdapter]:
    """Register an adapter class under its ``name``. Used by provider modules."""
    if not cls.name:
        raise ValueError("an email adapter needs a name")
    _ADAPTERS[cls.name] = cls
    return cls


def available_providers() -> list[str]:
    """Names of registered adapters. Empty until a real provider is added."""
    return sorted(_ADAPTERS)


def create_adapter(name: str) -> EmailAdapter:
    """Make an adapter instance for a registered provider name."""
    try:
        cls = _ADAPTERS[name]
    except KeyError:
        raise KeyError(f"no email adapter named {name!r}; available: {available_providers()}") from None
    return cls()


def connected_accounts(adapters: Iterable[EmailAdapter]) -> list[EmailAccount]:
    """Accounts whose adapter reports a real connection (never guessed)."""
    out: list[EmailAccount] = []
    for adapter in adapters:
        state = adapter.status()
        if state.get("connected") and state.get("account"):
            out.append(EmailAccount(provider=adapter.name, address=str(state["account"])))
    return out
