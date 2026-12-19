"""One-time installer options (v2.0).

The Windows installer wizard writes %APPDATA%\\Opendive\\install_options.json
(no secrets). The desktop app reads it once on launch, applies the wake-word
preference to settings and starts hidden when the background assistant option
is on, then marks the file consumed so later user changes win.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .paths import app_dir, atomic_write

FILENAME = "install_options.json"


def options_path(base: Path | None = None) -> Path:
    return (base or app_dir()) / FILENAME


def read_options(base: Path | None = None) -> dict[str, Any] | None:
    """Return the options when the file exists and has not been consumed."""
    path = options_path(base)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(raw, dict) or raw.get("consumed"):
        return None
    return {
        "version": str(raw.get("version") or ""),
        "start_with_windows": bool(raw.get("start_with_windows", True)),
        "background": bool(raw.get("background", True)),
        "wake_word": bool(raw.get("wake_word", True)),
        "desktop_shortcut": bool(raw.get("desktop_shortcut", True)),
    }


def consume(base: Path | None = None) -> None:
    """Mark the options file consumed; it stays on disk for diagnostics."""
    path = options_path(base)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raw = {}
    if not isinstance(raw, dict):
        raw = {}
    raw["consumed"] = True
    try:
        atomic_write(path, json.dumps(raw, indent=2, sort_keys=True))
    except OSError:
        pass


def apply_once(settings: Any, base: Path | None = None) -> dict[str, Any] | None:
    """Apply the options to a SettingsStore exactly once.

    Returns the options dict when they were applied, else None. The wake-word
    choice goes into settings; `background` is returned for the caller to start
    hidden. `start_with_windows` and `desktop_shortcut` are applied by the
    installer itself (Run key and shortcut).
    """
    opts = read_options(base)
    if opts is None:
        return None
    try:
        settings.save({"wake_word": bool(opts["wake_word"])})
    finally:
        consume(base)
    return opts
