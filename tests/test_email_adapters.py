"""Email adapter contract: the registry starts empty and never fakes a connection."""

from __future__ import annotations

import pytest

from opendive.desktop import email_adapters as ea


class _Fake(ea.EmailAdapter):
    name = "fake-test"
    display_name = "Fake"

    def __init__(self):
        self._connected = False

    def connect(self):
        self._connected = True
        return ea.EmailAccount(provider=self.name, address="me@example.test")

    def disconnect(self):
        self._connected = False

    def list_messages(self, *, limit=20, unread_only=False):
        if not self._connected:
            raise ea.EmailNotConnected("not connected")
        return []

    def send(self, message):
        if not self._connected:
            raise ea.EmailNotConnected("not connected")
        return "id-1"

    def status(self):
        return {"connected": self._connected, "account": "me@example.test" if self._connected else None}


def test_no_provider_is_registered_by_default():
    assert ea.available_providers() == []
    with pytest.raises(KeyError):
        ea.create_adapter("gmail")


def test_an_adapter_must_be_connected_before_use():
    a = _Fake()
    assert a.status() == {"connected": False, "account": None}
    with pytest.raises(ea.EmailNotConnected):
        a.list_messages()
    with pytest.raises(ea.EmailNotConnected):
        a.send(ea.EmailMessage(uid="", subject="hi", sender="me@example.test"))
    assert ea.connected_accounts([a]) == []
    a.connect()
    assert ea.connected_accounts([a]) == [ea.EmailAccount(provider="fake-test", address="me@example.test")]
    a.disconnect()
    assert ea.connected_accounts([a]) == []


def test_register_and_create_round_trip():
    try:
        ea.register_adapter(_Fake)
        assert "fake-test" in ea.available_providers()
        assert isinstance(ea.create_adapter("fake-test"), _Fake)
    finally:
        ea._ADAPTERS.pop("fake-test", None)


def test_adapter_needs_a_name():
    class _Nameless(_Fake):
        name = ""

    with pytest.raises(ValueError):
        ea.register_adapter(_Nameless)
