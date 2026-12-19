"""v2.0 settings: Gemini default, legacy migration, corrupt fallback, reset."""

from __future__ import annotations

import json

from opendive.desktop.settings import (
    DEFAULTS,
    GEMINI_MODEL,
    GEMINI_PROVIDER,
    SettingsStore,
    migrate_legacy,
)


def test_default_provider_is_gemini():
    assert DEFAULTS["provider"] == GEMINI_PROVIDER == "gemini"
    assert DEFAULTS["model"] == GEMINI_MODEL
    assert DEFAULTS["live_provider"].startswith("gemini-live")
    assert DEFAULTS["confirmations"] is True
    assert DEFAULTS["wake_word"] is True


def test_fresh_install_has_gemini(tmp_path):
    store = SettingsStore(tmp_path / "settings.json")
    s = store.load()
    assert s["provider"] == "gemini"
    assert s["model"] == GEMINI_MODEL
    assert s["provider_chosen"] is False


def test_corrupt_or_missing_settings_fall_back_to_gemini(tmp_path):
    p = tmp_path / "settings.json"
    p.write_text("{not json", encoding="utf-8")
    assert SettingsStore(p).load()["provider"] == "gemini"
    p.write_text(json.dumps(["not", "an", "object"]), encoding="utf-8")
    assert SettingsStore(p).load()["provider"] == "gemini"
    p.write_text(json.dumps({"provider": 42, "model": None}), encoding="utf-8")
    assert SettingsStore(p).load()["provider"] == "gemini"
    p.write_text(json.dumps({"provider": "", "model": ""}), encoding="utf-8")
    assert SettingsStore(p).load()["provider"] == "gemini"


def test_unknown_provider_falls_back_to_gemini():
    m = migrate_legacy({"provider": "not-a-provider", "model": "x"})
    assert m["provider"] == "gemini"
    assert m["model"] == GEMINI_MODEL


def test_legacy_default_moves_to_gemini(tmp_path):
    p = tmp_path / "settings.json"
    p.write_text(json.dumps({
        "provider": "openrouter",
        "model": "anthropic/claude-haiku-5.5",
    }), encoding="utf-8")
    s = SettingsStore(p).load()
    assert s["provider"] == "gemini"
    assert s["model"] == GEMINI_MODEL


def test_explicit_old_provider_choice_is_kept(tmp_path):
    p = tmp_path / "settings.json"
    p.write_text(json.dumps({
        "provider": "openrouter",
        "model": "anthropic/claude-haiku-5.5",
        "provider_chosen": True,
    }), encoding="utf-8")
    assert SettingsStore(p).load()["provider"] == "openrouter"
    # Another provider and model from an earlier install also stays.
    p.write_text(json.dumps({"provider": "openai", "model": "gpt-6-luna"}), encoding="utf-8")
    s = SettingsStore(p).load()
    assert s["provider"] == "openai" and s["model"] == "gpt-6-luna"
    p.write_text(json.dumps({"provider": "anthropic", "model": "claude-haiku-5-5"}), encoding="utf-8")
    assert SettingsStore(p).load()["provider"] == "anthropic"
    # OpenRouter with a non-default model was clearly chosen.
    p.write_text(json.dumps({"provider": "openrouter", "model": "other/model"}), encoding="utf-8")
    assert SettingsStore(p).load()["provider"] == "openrouter"


def test_reset_returns_to_gemini(tmp_path):
    store = SettingsStore(tmp_path / "settings.json")
    store.save({"provider": "openai", "model": "gpt-6-luna", "provider_chosen": True})
    s = store.reset()
    assert s["provider"] == "gemini" and s["provider_chosen"] is False


def test_saved_confirmations_off_cannot_bypass_classifier(tmp_path):
    p = tmp_path / "settings.json"
    p.write_text(json.dumps({"confirmations": False}), encoding="utf-8")
    assert SettingsStore(p).load()["confirmations"] is True


def test_v21_safety_and_cursor_defaults(tmp_path):
    s = SettingsStore(tmp_path / "settings.json").load()
    assert s["safety_mode"] == "normal"
    assert s["max_mode_ack"] is False
    assert s["cursor_highlight"] == "off"


def test_v21_safety_and_cursor_values_validate(tmp_path):
    store = SettingsStore(tmp_path / "settings.json")
    s = store.save({"safety_mode": "max", "max_mode_ack": True, "cursor_highlight": "ring"})
    assert s["safety_mode"] == "max"
    assert s["max_mode_ack"] is True
    assert s["cursor_highlight"] == "ring"
    assert migrate_legacy({"safety_mode": "other", "cursor_highlight": "other"})["safety_mode"] == "normal"
    assert migrate_legacy({"cursor_highlight": "other"})["cursor_highlight"] == "off"


def test_wake_settings_validate(tmp_path):
    store = SettingsStore(tmp_path / "settings.json")
    s = store.save({"wake_word": False, "wake_threshold": 0.5})
    assert s["wake_word"] is False and s["wake_threshold"] == 0.5
    try:
        store.save({"wake_threshold": 5})
    except ValueError:
        pass
    else:
        raise AssertionError("out-of-range threshold must be rejected")
