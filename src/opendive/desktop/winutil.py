"""Small Win32 helpers for the desktop client: visible windows, clipboard."""

from __future__ import annotations

import base64
import ctypes
import io
import sys
from ctypes import wintypes
from dataclasses import asdict, dataclass
from pathlib import Path

from .._win32 import ensure_dpi_aware

if sys.platform == "win32":
    _user32 = ctypes.WinDLL("user32", use_last_error=True)
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    _gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)

    _user32.EnumWindows.argtypes = [ctypes.c_void_p, wintypes.LPARAM]
    _user32.EnumWindows.restype = wintypes.BOOL
    _user32.IsWindowVisible.argtypes = [wintypes.HWND]
    _user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    _user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    _user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    _user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    _user32.IsIconic.argtypes = [wintypes.HWND]
    _user32.GetForegroundWindow.restype = wintypes.HWND
    _user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
    _user32.GetWindowLongW.restype = ctypes.c_long
    _user32.OpenClipboard.argtypes = [wintypes.HWND]
    _user32.CloseClipboard.argtypes = []
    _user32.EmptyClipboard.argtypes = []
    _user32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
    _user32.SetClipboardData.restype = wintypes.HANDLE
    _kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    _kernel32.OpenProcess.restype = wintypes.HANDLE
    _kernel32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
    _kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
    _kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    _kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
    _kernel32.GlobalAlloc.restype = wintypes.HGLOBAL
    _kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
    _kernel32.GlobalLock.restype = ctypes.c_void_p
    _kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]

GWL_EXSTYLE = -20
WS_EX_TOOLWINDOW = 0x80
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000


@dataclass
class WindowInfo:
    hwnd: int
    title: str
    app: str  # executable file name, e.g. "notepad.exe"
    name: str  # executable without .exe, e.g. "notepad"
    x: int
    y: int
    w: int
    h: int
    minimized: bool


def exe_name_for_pid(pid: int) -> str:
    if sys.platform != "win32" or pid <= 0:
        return ""
    handle = _kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(1024)
        size = wintypes.DWORD(1024)
        if _kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
            return Path(buf.value).name
    finally:
        _kernel32.CloseHandle(handle)
    return ""


def exe_name_for_hwnd(hwnd: int) -> str:
    pid = wintypes.DWORD(0)
    _user32.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(pid))
    return exe_name_for_pid(int(pid.value))


def list_windows() -> list[WindowInfo]:
    """Visible top-level windows with a title and a non-empty rect."""
    if sys.platform != "win32":
        return []
    ensure_dpi_aware()
    found: list[WindowInfo] = []
    proto = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def collect(hwnd, _lparam):
        try:
            if not _user32.IsWindowVisible(hwnd):
                return True
            if _user32.GetWindowLongW(hwnd, GWL_EXSTYLE) & WS_EX_TOOLWINDOW:
                return True
            length = _user32.GetWindowTextLengthW(hwnd)
            if length <= 0:
                return True
            buf = ctypes.create_unicode_buffer(length + 1)
            _user32.GetWindowTextW(hwnd, buf, length + 1)
            rect = wintypes.RECT()
            if not _user32.GetWindowRect(hwnd, ctypes.byref(rect)):
                return True
            w, h = rect.right - rect.left, rect.bottom - rect.top
            if w < 40 or h < 40:
                return True
            exe = exe_name_for_hwnd(int(hwnd))
            if not exe:
                return True
            found.append(
                WindowInfo(
                    hwnd=int(hwnd), title=buf.value, app=exe, name=exe[:-4] if exe.lower().endswith(".exe") else exe,
                    x=int(rect.left), y=int(rect.top), w=int(w), h=int(h), minimized=bool(_user32.IsIconic(hwnd)),
                )
            )
        except Exception:
            pass
        return True

    cb = proto(collect)
    _user32.EnumWindows(ctypes.cast(cb, ctypes.c_void_p), 0)
    return found


def windows_payload() -> list[dict]:
    """Windows for the app picker: one row per app (the largest window)."""
    best: dict[str, WindowInfo] = {}
    for win in list_windows():
        if win.minimized:
            continue
        prev = best.get(win.app.lower())
        if prev is None or win.w * win.h > prev.w * prev.h:
            best[win.app.lower()] = win
    rows = sorted(best.values(), key=lambda w: w.name.lower())
    return [asdict(w) for w in rows]


def foreground_app() -> str:
    """Executable name of the foreground window's process, e.g. 'notepad.exe'."""
    if sys.platform != "win32":
        return ""
    hwnd = _user32.GetForegroundWindow()
    if not hwnd:
        return ""
    return exe_name_for_hwnd(int(hwnd))


def bring_to_front_hwnd(hwnd: int) -> None:
    if sys.platform != "win32":
        return
    _user32.ShowWindow(wintypes.HWND(hwnd), 9)  # SW_RESTORE
    _user32.SetForegroundWindow(wintypes.HWND(hwnd))


def find_target_window(app_name: str) -> WindowInfo | None:
    """The topmost visible (best: foreground) window of app `app_name`."""
    wanted = app_name.strip().lower()
    if wanted.endswith(".exe"):
        wanted = wanted[:-4]
    if not wanted:
        return None
    candidates = [w for w in list_windows() if w.name.lower() == wanted or w.app.lower() == app_name.strip().lower()]
    if not candidates:
        return None
    fg = wintypes.DWORD(0)
    fg_hwnd = int(_user32.GetForegroundWindow() or 0)
    for w in candidates:
        if w.hwnd == fg_hwnd:
            return w
    visible = [w for w in candidates if not w.minimized]
    if not visible:
        return None
    return max(visible, key=lambda w: w.w * w.h)


def set_clipboard_png(png_b64: str) -> bool:
    """Put an image (base64 PNG, as the brain sends for `copy`) on the clipboard."""
    if sys.platform != "win32":
        return False
    from PIL import Image

    try:
        img = Image.open(io.BytesIO(base64.b64decode(png_b64))).convert("RGB")
    except Exception:
        return False
    buf = io.BytesIO()
    img.save(buf, format="BMP")
    data = buf.getvalue()[14:]  # CF_DIB: skip the 14-byte BITMAPFILEHEADER
    for _ in range(5):
        if _user32.OpenClipboard(None):
            break
        ctypes.windll.kernel32.Sleep(40)
    else:
        return False
    try:
        _user32.EmptyClipboard()
        handle = _kernel32.GlobalAlloc(0x0002, len(data))  # GMEM_MOVEABLE
        if not handle:
            return False
        ptr = _kernel32.GlobalLock(handle)
        ctypes.memmove(ptr, data, len(data))
        _kernel32.GlobalUnlock(handle)
        CF_DIB = 8
        if not _user32.SetClipboardData(CF_DIB, handle):
            return False
        return True
    finally:
        _user32.CloseClipboard()


def open_target(target: str) -> str | None:
    """Open a URL or app with the Windows shell. Returns an error text or None."""
    name = target.strip()
    if not name:
        return "open needs a name or link"
    if sys.platform != "win32":
        return "open runs on Windows only"
    try:
        result = _shell32.ShellExecuteW(None, "open", name, None, None, 1)
    except Exception as exc:
        return f"could not open {name}: {exc}"
    if result <= 32:
        return f"open_not_found: Windows could not open {name!r} (error {result})"
    return None


def foreground_hwnd() -> int:
    """Window handle of the current foreground window, or 0."""
    if sys.platform != "win32":
        return 0
    try:
        return int(_user32.GetForegroundWindow() or 0)
    except Exception:
        return 0


def find_window_by_title(title: str) -> int:
    """Handle of the first top-level window with this exact title, or 0."""
    if sys.platform != "win32":
        return 0
    try:
        finder = _user32.FindWindowW
        finder.restype = wintypes.HWND
        finder.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
        hwnd = finder(None, title)
        return int(hwnd or 0)
    except Exception:
        return 0


def window_pid(hwnd: int) -> int:
    """Process id that owns a window, or 0."""
    if sys.platform != "win32" or not hwnd:
        return 0
    try:
        pid = wintypes.DWORD(0)
        _user32.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(pid))
        return int(pid.value)
    except Exception:
        return 0


def is_minimized(hwnd: int) -> bool:
    if sys.platform != "win32" or not hwnd:
        return False
    try:
        return bool(_user32.IsIconic(wintypes.HWND(hwnd)))
    except Exception:
        return False


def is_window_visible(hwnd: int) -> bool:
    if sys.platform != "win32" or not hwnd:
        return False
    try:
        return bool(_user32.IsWindowVisible(wintypes.HWND(hwnd)))
    except Exception:
        return False


def minimize_hwnd(hwnd: int) -> None:
    if sys.platform != "win32" or not hwnd:
        return
    try:
        _user32.ShowWindow(wintypes.HWND(hwnd), 6)  # SW_MINIMIZE
    except Exception:
        pass


def flash_app_window(title: str = "Opendive") -> None:
    """Flash the app in the taskbar without stealing focus."""
    if sys.platform != "win32":
        return
    try:
        hwnd = find_window_by_title(title)
        if not hwnd:
            return

        class FLASHWINFO(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.UINT), ("hwnd", wintypes.HWND), ("dwFlags", wintypes.DWORD),
                        ("uCount", wintypes.UINT), ("dwTimeout", wintypes.DWORD)]

        info = FLASHWINFO(ctypes.sizeof(FLASHWINFO), hwnd, 0x00000003 | 0x0000000C, 0, 0)  # ALL | TIMERNOFG
        _user32.FlashWindowEx(ctypes.byref(info))
    except Exception:
        pass
