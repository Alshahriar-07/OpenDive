"""Where the desktop app keeps its own files."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path


def app_dir() -> Path:
    """The folder for desktop settings and secrets.

    %APPDATA%\\OpenDive by default. OPENDIVE_DESKTOP_DIR overrides it (tests
    and portable runs). Created on demand.
    """
    override = os.environ.get("OPENDIVE_DESKTOP_DIR")
    if override:
        root = Path(override).expanduser()
    elif os.environ.get("APPDATA"):
        root = Path(os.environ["APPDATA"]) / "OpenDive"
    else:
        root = Path.home() / ".config" / "opendive-desktop"
    root.mkdir(parents=True, exist_ok=True)
    return root


def local_dir() -> Path:
    """Machine-local folder for logs (never roams)."""
    if os.environ.get("OPENDIVE_DESKTOP_DIR"):
        root = app_dir() / "local"
    elif os.environ.get("LOCALAPPDATA"):
        root = Path(os.environ["LOCALAPPDATA"]) / "OpenDive"
    else:
        root = app_dir() / "local"
    root.mkdir(parents=True, exist_ok=True)
    return root


def atomic_write(path: Path, data: str) -> None:
    """Write text so a crash never leaves a half-written file."""
    fd, name = tempfile.mkstemp(dir=str(path.parent), prefix=path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(name, path)
    except BaseException:
        try:
            os.unlink(name)
        except OSError:
            pass
        raise
