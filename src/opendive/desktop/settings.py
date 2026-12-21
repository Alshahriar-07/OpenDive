"""Desktop app settings: typed, validated and saved as JSON.

Settings live in %APPDATA%\\Opendive\\settings.json. API keys never live here:
they go to the DPAPI store (secrets.py). Values are validated against the
defaults' types so a bad edit never reaches the engine.
"""

from __future__ import annotations

import copy
import json
from typing import Any

from .paths import app_dir, atomic_write

SHORTCUT_DEFAULTS = {"talk": "Ctrl+Alt+Q", "stop": "Ctrl+Alt+End", "open": "Ctrl+Alt+O"}

GEMINI_PROVIDER = "gemini"
GEMINI_MODEL = "gemini-3.1-flash-lite"
# The pre-v2 default; a saved file with exactly this and no explicit choice
# is migrated to Gemini (see migrate_legacy).
LEGACY_DEFAULT_PROVIDER = "openrouter"
LEGACY_DEFAULT_MODEL = "anthropic/claude-haiku-5.5"

DEFAULTS: dict[str, Any] = {
    # Models
    "provider": GEMINI_PROVIDER,
    "model": GEMINI_MODEL,
    "provider_chosen": False,  # True once the user picks a provider or model
    "decider": "local",  # "local" (offline safety checker) or vendor:model
    "stt": "off",  # speech-to-text spec, or "off"
    "stt_language": "",
    "live_provider": "gemini-live:gemini-live-1",
    "base_urls": {},  # vendor -> custom endpoint URL
    # Control
    "mode": "dry-run",  # dry-run | guide | drive | background
    "capture": "screen",  # screen | app (Private mode)
    "target_app": "",
    "drive_consent": False,  # the user accepted real mouse/keyboard control
    # Legacy keys kept so old settings files still load; the v2.1 safety
    # modes do not use them (risk checks are local rules, asks are inline).
    "confirmations": True,
    "safety_check": True,
    # Safety mode (v2.1): normal = only a short list of high-risk actions ask
    # inline in the Island; max = nothing asks. Esc twice stops everything.
    "safety_mode": "normal",
    # True once the one-time Max mode message ("Enable Max") was accepted.
    "max_mode_ack": False,
    "max_turns": 0,
    "max_seconds": 120,
    "app_notes": True,
    # Overlay / cursor
    "overlay": True,
    "follow_cursor": True,
    "drawing": True,
    "cursor_speed": "normal",  # slow | normal | fast
    "captions": True,
    "overlay_intensity": 0.85,  # 0.3 .. 1.0
    # Cursor highlight (v2.1): "off" keeps the real system cursor untouched;
    # "ring" draws a thin blue ring + small dot in the overlay window.
    "cursor_highlight": "off",
    # Dynamic Island
    "island": True,
    "island_auto_minimize": True,
    # Voice
    "voice_hotkey": "Space",  # single key = double-tap, or a combo like Ctrl+Alt+Q
    "voice_hotkey_ignore_text_fields": True,  # skip the hotkey while typing in any app
    "voice_replies": False,
    "voice_name": "",
    "voice_rate": 1.0,
    # Wake word (v2.0): local "Opendive" / "Open Drive" detection
    "wake_word": True,
    "wake_threshold": 0.65,
    # Screen capture
    "display": 0,
    "fps": 4.0,
    "max_edge": 1280,
    "jpeg_quality": 70,
    # Keyboard shortcuts
    "shortcuts": dict(SHORTCUT_DEFAULTS),
    # Advanced
    "pointer": "",
}

_ENUMS = {
    "mode": {"dry-run", "guide", "drive", "background"},
    "capture": {"screen", "app"},
    "cursor_speed": {"slow", "normal", "fast"},
    "cursor_highlight": {"off", "ring"},
    "safety_mode": {"normal", "max"},
}


def _coerce(key: str, value: Any) -> Any:
    default = DEFAULTS[key]
    if isinstance(default, bool):
        if isinstance(value, bool):
            return value
        if isinstance(value, str):
            return value.lower() in {"1", "true", "yes", "on"}
        return bool(value)
    if isinstance(default, int) and not isinstance(default, bool):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f"{key} must be a whole number")
        return int(value)
    if isinstance(default, float):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f"{key} must be a number")
        return float(value)
    if isinstance(default, str):
        if not isinstance(value, str):
            raise ValueError(f"{key} must be text")
        value = value.strip()
        if key in _ENUMS and value not in _ENUMS[key]:
            raise ValueError(f"{key} must be one of: {', '.join(sorted(_ENUMS[key]))}")
        return value
    if isinstance(default, dict):
        if not isinstance(value, dict):
            raise ValueError(f"{key} must be an object")
        if key == "shortcuts":
            out = dict(SHORTCUT_DEFAULTS)
            for name in out:
                if name in value:
                    if not isinstance(value[name], str):
                        raise ValueError(f"shortcut {name} must be text")
                    out[name] = value[name].strip()
            return out
        if key == "base_urls":
            out = {}
            for vendor, url in value.items():
                if isinstance(vendor, str) and isinstance(url, str) and url.strip():
                    out[vendor.strip().lower()] = url.strip().rstrip("/")
            return out
        return value
    return value


def validate(data: dict[str, Any]) -> dict[str, Any]:
    """Merge `data` over the defaults, validate and return a full settings dict."""
    if not isinstance(data, dict):
        raise ValueError("settings must be an object")
    out = copy.deepcopy(DEFAULTS)
    for key, value in data.items():
        if key not in DEFAULTS:
            continue  # unknown keys are ignored, not stored
        out[key] = _coerce(key, value)
    if not out["model"] and out["provider"] not in {"fake", "chatgpt"}:
        raise ValueError("model cannot be blank")
    if not 1 <= out["fps"] <= 30:
        raise ValueError("fps must be between 1 and 30")
    if not 640 <= out["max_edge"] <= 2560:
        raise ValueError("max_edge must be between 640 and 2560")
    if not 30 <= out["jpeg_quality"] <= 95:
        raise ValueError("jpeg_quality must be between 30 and 95")
    if not 5 <= out["max_seconds"] <= 3600:
        raise ValueError("max_seconds must be between 5 and 3600")
    if not 0 <= out["max_turns"] <= 100:
        raise ValueError("max_turns must be between 0 and 100")
    if not 0 <= out["display"] <= 32:
        raise ValueError("display must be between 0 and 32")
    if not 0.25 <= out["voice_rate"] <= 3.0:
        raise ValueError("voice_rate must be between 0.25 and 3")
    if not 0.3 <= out["overlay_intensity"] <= 1.0:
        raise ValueError("overlay_intensity must be between 0.3 and 1.0")
    if not 0.05 <= out["wake_threshold"] <= 0.99:
        raise ValueError("wake_threshold must be between 0.05 and 0.99")
    if out["capture"] == "app" and not out["target_app"]:
        raise ValueError("Private capture needs a target app")
    if out["mode"] == "background" and not out["target_app"]:
        raise ValueError("Background mode acts on one app: pick a target app")
    if out["voice_hotkey"]:
        from .shortcuts import normalize_hotkey

        out["voice_hotkey"] = normalize_hotkey(out["voice_hotkey"])
    return out


def _known_providers() -> set[str]:
    try:
        from . import providers as _prov

        return {p.id for p in _prov.PROVIDERS} | {"typesafe"}
    except Exception:
        return set()


def migrate_legacy(raw: Any) -> dict[str, Any]:
    """Normalise a saved settings object from any earlier version.

    - A pre-v2 file with the old default provider/model and no explicit
      choice moves to Gemini. Any other saved provider or model is kept.
    - Missing, blank or unknown provider values fall back to Gemini.
    - "confirmations off" can no longer skip the v2 permission classifier.
    """
    if not isinstance(raw, dict):
        return {}
    out = dict(raw)
    if "confirmations" in out:
        out["confirmations"] = True
    if out.get("safety_mode") not in ("normal", "max"):
        out["safety_mode"] = "normal"
    if out.get("cursor_highlight") not in ("off", "ring"):
        out["cursor_highlight"] = "off"
    prov = out.get("provider")
    model = out.get("model")
    if prov == LEGACY_DEFAULT_PROVIDER and model == LEGACY_DEFAULT_MODEL and not out.get("provider_chosen"):
        out["provider"] = GEMINI_PROVIDER
        out["model"] = GEMINI_MODEL
        prov = GEMINI_PROVIDER
    known = _known_providers()
    if not isinstance(prov, str) or not prov.strip() or (known and prov.strip() not in known):
        out["provider"] = GEMINI_PROVIDER
        out["model"] = GEMINI_MODEL
        out["provider_chosen"] = False
    return out


class SettingsStore:
    def __init__(self, path=None) -> None:
        self.path = path or (app_dir() / "settings.json")
        self._data: dict[str, Any] | None = None

    def load(self) -> dict[str, Any]:
        if self._data is not None:
            return copy.deepcopy(self._data)
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (FileNotFoundError, OSError, ValueError):
            raw = {}
        try:
            self._data = validate(migrate_legacy(raw))
        except ValueError:
            self._data = copy.deepcopy(DEFAULTS)
        return copy.deepcopy(self._data)

    def save(self, changes: dict[str, Any]) -> dict[str, Any]:
        current = self.load()
        merged = {**current, **{k: v for k, v in changes.items() if k in DEFAULTS}}
        data = validate(merged)
        atomic_write(self.path, json.dumps(data, indent=2, sort_keys=True))
        self._data = data
        return copy.deepcopy(data)

    def reset(self) -> dict[str, Any]:
        return self.save(copy.deepcopy(DEFAULTS))
