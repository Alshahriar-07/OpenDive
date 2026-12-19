"""System tray icon (v2.0).

Separates the actions the user must be able to tell apart:
    Show Opendive        bring the main window back
    Hide Window          hide the main window only; everything keeps running
    Pause Assistant      stop the current task and end Live; wake word stays on
    Disable AI Session   turn the AI session off; wake word stays available
    Exit Opendive        the only action that stops the background service

Win32 only, built on ctypes so no new dependency is needed. Off Windows, or
when the shell rejects the icon, the tray stays inactive without crashing.
"""

from __future__ import annotations

import logging
import sys
import threading
from typing import Callable

log = logging.getLogger("opendive.desktop.tray")

TRAY_ACTIONS: tuple[tuple[str, str], ...] = (
    ("show", "Show Opendive"),
    ("hide", "Hide Window"),
    ("pause", "Pause Assistant"),
    ("resume", "Resume Assistant"),
    ("disable_ai", "Disable AI Session"),
    ("exit", "Exit Opendive"),
)
_ACTION_IDS = {i + 1: action for i, (action, _label) in enumerate(TRAY_ACTIONS)}
_ID_ACTIONS = {action: i + 1 for i, (action, _label) in enumerate(TRAY_ACTIONS)}


def menu_items() -> list[tuple[str, str]]:
    return list(TRAY_ACTIONS)


def action_for_id(menu_id: int) -> str | None:
    return _ACTION_IDS.get(int(menu_id))


class Tray:
    """Notification-area icon with a popup menu. `dispatch` is pure logic."""

    WM_APP = 0x8000
    WM_TRAY = WM_APP + 1
    WM_COMMAND = 0x0111
    WM_DESTROY = 0x0002
    WM_RBUTTONUP = 0x0205
    WM_LBUTTONUP = 0x0202
    NIM_ADD = 0
    NIM_DELETE = 2

    def __init__(self, on_action: Callable[[str], None], icon_path: str | None = None, tooltip: str = "Opendive") -> None:
        self.on_action = on_action
        self.icon_path = icon_path
        self.tooltip = tooltip
        self._thread: threading.Thread | None = None
        self._hwnd = None
        self._running = False

    def dispatch(self, action: str) -> bool:
        if action not in _ID_ACTIONS:
            return False
        try:
            self.on_action(action)
        except Exception:
            log.exception("tray action %s failed", action)
            return False
        return True

    def start(self) -> bool:
        if sys.platform != "win32":
            return False
        if self._thread is not None and self._thread.is_alive():
            return True
        try:
            self._thread = threading.Thread(target=self._run, name="opendive-tray", daemon=True)
            self._thread.start()
            return True
        except Exception:
            log.exception("could not start the tray icon")
            return False

    def stop(self) -> None:
        hwnd = self._hwnd
        if sys.platform == "win32" and hwnd:
            try:
                import ctypes

                ctypes.windll.user32.PostMessageW(hwnd, self.WM_DESTROY, 0, 0)
            except Exception:
                pass
        self._running = False

    # ------------------------------------------------------------------ Win32
    def _run(self) -> None:  # pragma: no cover - real Win32 message loop
        try:
            import ctypes
            from ctypes import wintypes

            user32 = ctypes.WinDLL("user32", use_last_error=True)
            shell32 = ctypes.WinDLL("shell32", use_last_error=True)
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

            WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)

            class WNDCLASSW(ctypes.Structure):
                _fields_ = [
                    ("style", wintypes.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int),
                    ("cbWndExtra", ctypes.c_int), ("hInstance", wintypes.HINSTANCE),
                    ("hIcon", wintypes.HICON), ("hCursor", wintypes.HANDLE),
                    ("hbrBackground", wintypes.HBRUSH), ("lpszMenuName", wintypes.LPCWSTR),
                    ("lpszClassName", wintypes.LPCWSTR),
                ]

            class GUID(ctypes.Structure):
                _fields_ = [("Data1", wintypes.DWORD), ("Data2", wintypes.WORD), ("Data3", wintypes.WORD), ("Data4", ctypes.c_ubyte * 8)]

            class NOTIFYICONDATAW(ctypes.Structure):
                _fields_ = [
                    ("cbSize", wintypes.DWORD), ("hWnd", wintypes.HWND), ("uID", wintypes.UINT),
                    ("uFlags", wintypes.UINT), ("uCallbackMessage", wintypes.UINT), ("hIcon", wintypes.HICON),
                    ("szTip", wintypes.WCHAR * 128), ("dwState", wintypes.DWORD), ("dwStateMask", wintypes.DWORD),
                    ("szInfo", wintypes.WCHAR * 256), ("uVersion", wintypes.UINT),
                    ("szInfoTitle", wintypes.WCHAR * 64), ("dwInfoFlags", wintypes.DWORD),
                    ("guidItem", GUID), ("hBalloonIcon", wintypes.HICON),
                ]

            class MSG(ctypes.Structure):
                _fields_ = [
                    ("hwnd", wintypes.HWND), ("message", wintypes.UINT), ("wParam", wintypes.WPARAM),
                    ("lParam", wintypes.LPARAM), ("time", wintypes.DWORD), ("pt", wintypes.POINT),
                ]

            class POINT(ctypes.Structure):
                _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]

            user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
            user32.DefWindowProcW.restype = ctypes.c_ssize_t
            kernel32.GetModuleHandleW.restype = wintypes.HMODULE
            shell32.Shell_NotifyIconW.argtypes = [wintypes.DWORD, ctypes.POINTER(NOTIFYICONDATAW)]
            shell32.Shell_NotifyIconW.restype = wintypes.BOOL
            class_name = f"OpendiveTray{id(self)}"
            hinst = kernel32.GetModuleHandleW(None)

            def wndproc(hwnd, msg, wparam, lparam):
                try:
                    if msg == self.WM_TRAY:
                        if lparam in (self.WM_RBUTTONUP, self.WM_LBUTTONUP):
                            menu = user32.CreatePopupMenu()
                            for action, label in TRAY_ACTIONS:
                                if action in ("resume",):
                                    continue  # resume appears only as part of Pause semantics
                                user32.AppendMenuW(menu, 0, _ID_ACTIONS[action], label)
                            pt = POINT()
                            user32.GetCursorPos(ctypes.byref(pt))
                            user32.SetForegroundWindow(hwnd)
                            user32.TrackPopupMenu(menu, 0, pt.x, pt.y, 0, hwnd, None)
                            user32.PostMessageW(hwnd, 0, 0, 0)
                            user32.DestroyMenu(menu)
                        return 0
                    if msg == self.WM_COMMAND:
                        action = action_for_id(int(wparam) & 0xFFFF)
                        if action:
                            self.dispatch(action)
                        return 0
                    if msg == self.WM_DESTROY:
                        self._running = False
                        user32.PostQuitMessage(0)
                        return 0
                except Exception:
                    log.exception("tray window procedure failed")
                return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

            self._wndproc = WNDPROC(wndproc)
            wc = WNDCLASSW()
            wc.lpfnWndProc = self._wndproc
            wc.hInstance = hinst
            wc.lpszClassName = class_name
            user32.RegisterClassW(ctypes.byref(wc))
            hwnd = user32.CreateWindowExW(0, class_name, class_name, 0, 0, 0, 0, 0, None, None, hinst, None)
            if not hwnd:
                return
            self._hwnd = hwnd
            icon = None
            if self.icon_path:
                try:
                    icon = user32.LoadImageW(None, self.icon_path, 1, 0, 0, 0x10)  # IMAGE_ICON, LR_LOADFROMFILE
                except Exception:
                    icon = None
            if not icon:
                icon = user32.LoadIconW(None, ctypes.c_void_p(32512))  # IDI_APPLICATION
            nid = NOTIFYICONDATAW()
            nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
            nid.hWnd = hwnd
            nid.uID = 1
            nid.uFlags = 0x1 | 0x2 | 0x4  # NIF_MESSAGE | NIF_ICON | NIF_TIP
            nid.uCallbackMessage = self.WM_TRAY
            nid.hIcon = icon
            nid.szTip = self.tooltip
            shell32.Shell_NotifyIconW(self.NIM_ADD, ctypes.byref(nid))
            self._running = True
            msg = MSG()
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))
            shell32.Shell_NotifyIconW(self.NIM_DELETE, ctypes.byref(nid))
            user32.DestroyWindow(hwnd)
        except Exception:
            log.exception("tray icon failed")
            self._running = False
        finally:
            self._hwnd = None
