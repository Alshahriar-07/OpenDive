"""v2.5 default Gemini gateway: key stays in the main process, UI shows only status."""

from __future__ import annotations

import json
from pathlib import Path

from opendive.desktop import gateway as gw
from opendive.desktop.settings import DEFAULTS

ROOT = Path(__file__).resolve().parents[1]
FAKE_KEY = "AIza" + "FakeKeyValue" * 3 + "0123456789"


class FakeSecrets:
    def __init__(self, keys: dict[str, str] | None = None):
        self.keys = dict(keys or {})

    def has(self, name: str) -> bool:
        return bool(self.keys.get(name))

    def get(self, name: str) -> str | None:
        return self.keys.get(name)


def write_env(tmp_path: Path, key: str = FAKE_KEY, model: str | None = None) -> Path:
    env = tmp_path / ".env"
    lines = [f"DEFAULT_APP_API_KEY={key}"]
    if model:
        lines.append(f"DEFAULT_APP_MODEL={model}")
    env.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return env


def isolate(monkeypatch):
    """Only read the explicit env file; do not fall back to the checkout's .env."""
    monkeypatch.setattr(gw, "env_candidates", lambda env_file=None: [Path(env_file)] if env_file else [])


def test_default_key_is_read_from_env_file(tmp_path, monkeypatch):
    monkeypatch.delenv("DEFAULT_APP_API_KEY", raising=False)
    monkeypatch.delenv("DEFAULT_APP_MODEL", raising=False)
    isolate(monkeypatch)
    env = write_env(tmp_path)
    assert gw.default_key(env) == FAKE_KEY
    assert gw.has_default_key(env) is True
    assert gw.default_key(tmp_path / "missing.env") is None


def test_connection_mode_default_user_priority_and_none(tmp_path, monkeypatch):
    monkeypatch.delenv("DEFAULT_APP_API_KEY", raising=False)
    isolate(monkeypatch)
    monkeypatch.delenv("DEFAULT_APP_MODEL", raising=False)
    env = write_env(tmp_path)
    settings = {"provider": "gemini", "model": "gemini-2.5-flash"}
    empty = FakeSecrets()
    assert gw.connection_mode(empty, settings, None, env) == "default"
    # A saved user key wins over the default connection.
    user = FakeSecrets({"GEMINI_API_KEY": "user-key"})
    assert gw.connection_mode(user, settings, None, env) == "user"
    # No default key and no user key means no connection.
    assert gw.connection_mode(empty, settings, None, tmp_path / "none.env") == "none"


def test_brain_env_injects_default_key_only_for_default_mode(tmp_path, monkeypatch):
    monkeypatch.delenv("DEFAULT_APP_API_KEY", raising=False)
    isolate(monkeypatch)
    monkeypatch.delenv("DEFAULT_APP_MODEL", raising=False)
    env = write_env(tmp_path)
    settings = {"provider": "gemini", "model": "gemini-2.5-flash"}
    g = gw.Gateway(FakeSecrets(), env)
    assert g.brain_env(settings) == {"GEMINI_API_KEY": FAKE_KEY}
    user = gw.Gateway(FakeSecrets({"GEMINI_API_KEY": "user-key"}), env)
    assert user.brain_env(settings) == {}
    other = gw.Gateway(FakeSecrets(), env)
    assert other.brain_env({"provider": "openai"}) == {}


def test_status_never_contains_the_key_and_uses_default_label(tmp_path, monkeypatch):
    monkeypatch.delenv("DEFAULT_APP_API_KEY", raising=False)
    isolate(monkeypatch)
    env = write_env(tmp_path, model="gemini-2.5-pro")
    settings = dict(DEFAULTS)
    g = gw.Gateway(FakeSecrets(), env)
    status = g.status(settings, None, connected=True)
    blob = json.dumps(status)
    assert FAKE_KEY not in blob
    assert status["mode"] == "default"
    assert status["label"] == "Connected · Opendive default connection"
    assert status["state"] == "ok"
    assert status["model"] == "gemini-2.5-pro"
    assert "key" not in blob.lower() or "key" not in {k.lower() for k in status}
    # Before the brain connects, the state is "starting" with the same safe label.
    starting = g.status(settings, None, connected=False)
    assert starting["state"] == "starting"
    assert starting["label"] == "Connected · Opendive default connection"


def test_failure_is_friendly_and_offers_setup_without_key(tmp_path, monkeypatch):
    monkeypatch.delenv("DEFAULT_APP_API_KEY", raising=False)
    isolate(monkeypatch)
    env = write_env(tmp_path)
    settings = dict(DEFAULTS)
    g = gw.Gateway(FakeSecrets(), env)
    friendly = g.note_error("quota", f"429 for key {FAKE_KEY}", settings)
    assert friendly is not None
    assert friendly["setup"] == "providers"
    status = g.status(settings, None, connected=True)
    blob = json.dumps(status)
    assert FAKE_KEY not in blob
    assert status["state"] == "error"
    assert status["setup"] == "providers"
    assert status["title"] == "The Opendive default connection is at its limit right now."
    # A user-key failure is not reported as a default-connection error.
    g.note_ok(settings)
    assert g.note_error("auth", "bad key", {**settings, "provider": "openai"}) is None
    g.note_ok(settings)
    g.note_ok(settings)
    assert g.status(settings, None, connected=True)["state"] == "ok"


def test_friendly_failure_messages():
    quota = gw.Gateway.friendly_failure("quota", "429")
    network = gw.Gateway.friendly_failure("network", "timed out")
    auth = gw.Gateway.friendly_failure("auth", "invalid")
    other = gw.Gateway.friendly_failure("weird", "")
    for item in (quota, network, auth, other):
        assert item["state"] == "error" and item["setup"] == "providers"
        assert "key" in item["detail"].lower()
    assert "limit" in quota["title"].lower()
    assert "offline" in network["title"].lower()
    assert "not available" in auth["title"].lower()


def test_redact_masks_default_key_and_key_shaped_tokens():
    text = f"request failed for {FAKE_KEY} and AIza{'B' * 30} plus api_key=abcdef123456"
    out = gw.redact(text, FAKE_KEY)
    assert FAKE_KEY not in out
    assert "AIza" + "B" * 30 not in out
    assert "abcdef123456" not in out
    assert "••••" in out
    assert gw.redact("") == ""


def test_gateway_resolve_key_prefers_typed_then_saved_then_default(tmp_path, monkeypatch):
    monkeypatch.delenv("DEFAULT_APP_API_KEY", raising=False)
    isolate(monkeypatch)
    env = write_env(tmp_path)
    settings = dict(DEFAULTS)
    g = gw.Gateway(FakeSecrets(), env)
    assert g.resolve_key("gemini", "typed", "saved", settings) == "typed"
    assert g.resolve_key("gemini", None, "saved", settings) == "saved"
    assert g.resolve_key("gemini", None, None, settings) == FAKE_KEY
    assert g.resolve_key("openai", None, None, settings) is None


def test_env_candidates_include_requested_and_checkout_paths(tmp_path):
    env = tmp_path / ".env"
    candidates = gw.env_candidates(env)
    assert candidates[0] == env
    assert any(p.name == ".env" for p in candidates)


def test_gateway_is_the_only_reader_of_the_default_key_variable():
    hits = []
    for path in (ROOT / "src" / "opendive").rglob("*"):
        if path.suffix not in (".py", ".js", ".html", ".css"):
            continue
        if path.name == "gateway.py":
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        if "DEFAULT_APP_API_KEY" in text or "DEFAULT_APP_MODEL" in text:
            hits.append(path.name)
    # Only a comment in engine.py may name the variable.
    assert hits == ["engine.py"], hits
    engine = (ROOT / "src/opendive/desktop/engine.py").read_text(encoding="utf-8")
    for line in engine.splitlines():
        if "DEFAULT_APP_API_KEY" in line:
            assert line.lstrip().startswith("#")


def test_env_is_gitignored_and_not_packaged_by_build():
    gitignore = (ROOT / ".gitignore").read_text(encoding="utf-8")
    assert ".env" in gitignore and "!.env.example" in gitignore
    build = (ROOT / "clients/windows/packaging/build-msi.ps1").read_text(encoding="utf-8")
    assert "a .env file was staged for packaging" in build
    assert ".env" in build
    # The gateway source itself never logs the key.
    src = (ROOT / "src/opendive/desktop/gateway.py").read_text(encoding="utf-8")
    assert "print(" not in src and "log." not in src


def test_default_connection_ui_copy_matches():
    js = (ROOT / "src/opendive/desktop/web/app.js").read_text(encoding="utf-8")
    assert "Connected · Opendive default connection" in js
    assert "Use my own key instead" in js
    assert "Save my key" in js
    assert "DEFAULT_APP_API_KEY" not in js
