"""Exclude OpenDive's own windows from screen capture (Windows 10 2004+ / 11).

Uses SetWindowDisplayAffinity(hwnd, WDA_EXCLUDEFROMCAPTURE). On older
Windows the call fails and capture falls back to its normal path (the capture
loop can also skip the rectangles of these windows when a handle list is
available). Failures are never fatal.
"""

from __future__ import annotations

import logging
import sys

log = logging.getLogger(__name__)

WDA_EXCLUDEFROMCAPTURE = 0x00000011
WDA_MONITOR = 0x00000001

_excluded: set[int] = set()


def exclude_from_capture(hwnd: int) -> bool:
    """Ask Windows to leave the window out of any screen capture.

    Returns True when the call succeeded (or the handle was already set).
    On non-Windows or unsupported builds returns False without raising.
    """
    if not hwnd or sys.platform != "win32":
        return False
    if int(hwnd) in _excluded:
        return True
    try:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.WinDLL("user32", use_last_error=True)
        fn = user32.SetWindowDisplayAffinity
        fn.argtypes = [wintypes.HWND, wintypes.DWORD]
        fn.restype = wintypes.BOOL
        ok = bool(fn(wintypes.HWND(int(hwnd)), WDA_EXCLUDEFROMCAPTURE))
        if ok:
            _excluded.add(int(hwnd))
        else:
            log.debug("SetWindowDisplayAffinity failed for %s (%s)", hwnd, ctypes.get_last_error())
        return ok
    except Exception:  # pragma: no cover - only on unusual builds
        log.debug("SetWindowDisplayAffinity unavailable", exc_info=True)
        return False


def excluded_handles() -> list[int]:
    """Windows already excluded from capture by this process (for fallback skip)."""
    return list(_excluded)


def reset_excluded() -> None:
    """Test helper: forget the cached handles."""
    _excluded.clear()
