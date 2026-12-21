"""Global voice hotkey (v2.5).

The default is a double-tap of Space: two clean key-downs within 280 ms, no
other key or modifier in between, key-repeat events ignored. A recorded combo
(for example Ctrl+Alt+Q) fires once on its key-down instead.

The hook runs on its own thread (WH_KEYBOARD_LL) and never blocks the UI.
When "Ignore in text fields" is on (default), the trigger is skipped while the
focused element in another app is an editable text control, checked through
Windows UI Automation.
"""

from __future__ import annotations

import ctypes
import sys
import threading
import time
from typing import Any, Callable

from .design_tokens import HOTKEY_DOUBLE_TAP_MS
from .shortcuts import MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN, display_hotkey, normalize_hotkey, parse_hotkey

WH_KEYBOARD_LL = 13
WM_KEYDOWN = 0x0100
WM_KEYUP = 0x0101
WM_SYSKEYDOWN = 0x0104
WM_SYSKEYUP = 0x0105
WM_QUIT = 0x0012

VK_SHIFT = 0x10
VK_CONTROL = 0x11
VK_MENU = 0x12
VK_LWIN = 0x5B
VK_RWIN = 0x5C
VK_RMENU = 0xA5
VK_LCONTROL = 0xA2
VK_RCONTROL = 0xA3
VK_LSHIFT = 0xA0
VK_RSHIFT = 0xA1


class HotkeyMatcher:
    """Pure timing logic: feed key events, get True when the hotkey fires.

    ``feed(event, vk, mods, repeat, t_ms)`` where event is "down" or "up",
    ``mods`` is the modifier mask held *excluding* the key itself and ``t_ms``
    is a monotonic timestamp in milliseconds.
    """

    def __init__(self, vk: int, mods: int = 0, window_ms: int = HOTKEY_DOUBLE_TAP_MS) -> None:
        self.vk = int(vk)
        self.mods = int(mods)
        self.window_ms = int(window_ms)
        self._pending: float | None = None
        self._pressed: set[int] = set()

    @property
    def double_tap(self) -> bool:
        return self.mods == 0

    def reset(self) -> None:
        self._pending = None

    def feed(self, event: str, vk: int, mods: int = 0, repeat: bool = False, t_ms: float | None = None) -> bool:
        now = time.monotonic() * 1000.0 if t_ms is None else float(t_ms)
        vk = int(vk)
        mods = int(mods)
        if event == "down":
            is_repeat = bool(repeat) or vk in self._pressed
            self._pressed.add(vk)
            if is_repeat:
                # Held keys and key-repeat never count as a tap and never break
                # an existing first tap (the repeat arrives after the hold).
                return False
            if not self.double_tap:
                # Combo: fire on the key-down when the exact modifiers are held.
                if vk == self.vk and mods == self.mods:
                    return True
                return False
            # Single-key double-tap.
            if vk == self.vk and mods == 0:
                if self._pending is not None and 0 <= now - self._pending <= self.window_ms:
                    self._pending = None
                    return True
                self._pending = now
                return False
            # Any modifier or any other key breaks the chain.
            if mods != 0 or vk != self.vk:
                self._pending = None
            return False
        # "up": ignore the target key's own release; any modifier release
        # between taps also breaks the chain only if it was pressed down.
        self._pressed.discard(vk)
        if vk != self.vk and vk in _MODIFIER_VKS:
            self._pending = None
        return False


_MODIFIER_VKS = {
    VK_SHIFT, VK_CONTROL, VK_MENU, VK_LWIN, VK_RWIN,
    VK_LCONTROL, VK_RCONTROL, VK_LSHIFT, VK_RSHIFT, VK_RMENU,
}


def modifier_mask_from_async() -> int:
    """Modifier mask currently held, read from Windows async key state."""
    if sys.platform != "win32":
        return 0
    try:
        user32 = ctypes.windll.user32
        mask = 0
        if user32.GetAsyncKeyState(VK_CONTROL) & 0x8000:
            mask |= MOD_CONTROL
        if user32.GetAsyncKeyState(VK_MENU) & 0x8000:
            mask |= MOD_ALT
        if user32.GetAsyncKeyState(VK_SHIFT) & 0x8000:
            mask |= MOD_SHIFT
        if (user32.GetAsyncKeyState(VK_LWIN) & 0x8000) or (user32.GetAsyncKeyState(VK_RWIN) & 0x8000):
            mask |= MOD_WIN
        return mask
    except Exception:
        return 0


# --------------------------------------------------------------- UI Automation
def _uia_focused_is_text_field() -> bool | None:
    """True/False through UI Automation, or None when UIA is unavailable."""
    if sys.platform != "win32":
        return False
    try:
        import clr  # type: ignore

        for asm in ("UIAutomationClient", "UIAutomationTypes"):
            try:
                clr.AddReference(asm)
            except Exception:
                pass
        from System.Windows.Automation import AutomationElement, ValuePattern  # type: ignore

        el = AutomationElement.FocusedElement
        if el is None:
            return False
        try:
            ctype = el.Current.ControlType
            cid = int(ctype.Id)
            # Edit (50004), Document (50030), ComboBox (50003), Spinner (50016)
            if cid in (50004, 50030, 50003, 50016):
                return True
        except Exception:
            pass
        try:
            pattern = el.GetCurrentPattern(ValuePattern.Pattern)
            if pattern is not None and not bool(pattern.Current.IsReadOnly):
                return True
        except Exception:
            pass
        return False
    except Exception:
        return None


def _class_focused_is_text_field() -> bool:
    """Class-name fallback for the focused control (no UIA available)."""
    if sys.platform != "win32":
        return False
    try:
        from ctypes import wintypes

        user32 = ctypes.windll.user32

        class _GUITHREADINFO(ctypes.Structure):
            _fields_ = [
                ("cbSize", wintypes.DWORD), ("flags", wintypes.DWORD),
                ("hwndActive", wintypes.HWND), ("hwndFocus", wintypes.HWND),
                ("hwndCapture", wintypes.HWND), ("hwndMenuOwner", wintypes.HWND),
                ("hwndMoveSize", wintypes.HWND), ("hwndCaret", wintypes.HWND),
                ("rcCaret", wintypes.RECT),
            ]

        info = _GUITHREADINFO()
        info.cbSize = ctypes.sizeof(_GUITHREADINFO)
        if not user32.GetGUIThreadInfo(0, ctypes.byref(info)) or not info.hwndFocus:
            return False
        buf = ctypes.create_unicode_buffer(256)
        user32.GetClassNameW(info.hwndFocus, buf, 256)
        cls = buf.value.lower()
        for prefix in ("edit", "richedit", "scintilla", "windowsforms10.edit",
                       "windowsforms10.richedit", "ttextbox", "tmemo", "trichedit"):
            if cls.startswith(prefix):
                return True
        return False
    except Exception:
        return False


def is_focused_text_field() -> bool:
    """True when the focused element (any app) is an editable text control."""
    result = _uia_focused_is_text_field()
    if result is None:
        return _class_focused_is_text_field()
    return bool(result)


# ----------------------------------------------------------------- global hook
class VoiceHotkey:
    """Owns the WH_KEYBOARD_LL hook on a dedicated thread."""

    def __init__(self, on_trigger: Callable[[], None] | None = None, *, ignore_text_fields: bool = True,
                 hotkey: str = "Space") -> None:
        self.on_trigger = on_trigger or (lambda: None)
        self.ignore_text_fields = bool(ignore_text_fields)
        self.hotkey = hotkey
        self._matcher: HotkeyMatcher | None = None
        self._thread: threading.Thread | None = None
        self._thread_id: int | None = None
        self._hook: int | None = None
        self._proc_ref: Any = None
        self._ready = threading.Event()
        self.error: str | None = None
        self._lock = threading.Lock()
        self.configure(hotkey)

    def configure(self, hotkey: str, ignore_text_fields: bool | None = None) -> None:
        """Set the hotkey text ('Space', 'Ctrl+Alt+Q', or '' to disable)."""
        self.hotkey = (hotkey or "").strip()
        if ignore_text_fields is not None:
            self.ignore_text_fields = bool(ignore_text_fields)
        with self._lock:
            if not self.hotkey:
                self._matcher = None
                return
            mods, vk = parse_hotkey(self.hotkey, allow_single=True)
            self._matcher = HotkeyMatcher(vk, mods)
            self.hotkey = normalize_hotkey(self.hotkey)

    @property
    def display(self) -> str:
        return display_hotkey(self.hotkey) if self.hotkey else ""

    @property
    def active(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self) -> "VoiceHotkey":
        if sys.platform != "win32" or self.active:
            return self
        self._ready.clear()
        self._thread = threading.Thread(target=self._run, name="opendive-hotkey", daemon=True)
        self._thread.start()
        self._ready.wait(timeout=5.0)
        return self

    def stop(self) -> None:
        thread, self._thread = self._thread, None
        if thread is not None and self._thread_id:
            try:
                ctypes.windll.user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
            except Exception:
                pass
            thread.join(timeout=2.0)
        self._thread_id = None

    def _fire(self) -> None:
        if self.ignore_text_fields:
            try:
                if is_focused_text_field():
                    return
            except Exception:
                pass
        try:
            threading.Thread(target=self.on_trigger, name="opendive-hotkey-fire", daemon=True).start()
        except Exception:
            pass

    def _on_hook(self, code, wparam, lparam):
        try:
            if code >= 0:
                kb = ctypes.cast(lparam, ctypes.POINTER(_KBDLLHOOKSTRUCT)).contents
                vk = int(kb.vkCode)
                if wparam in (WM_KEYDOWN, WM_KEYUP, WM_SYSKEYDOWN, WM_SYSKEYUP):
                    event = "down" if wparam in (WM_KEYDOWN, WM_SYSKEYDOWN) else "up"
                    mods = modifier_mask_from_async()
                    if vk in _MODIFIER_VKS or not event == "down":
                        # Modifier state is read explicitly; exclude the key itself.
                        pass
                    if event == "down" and vk in _MODIFIER_VKS:
                        mods &= ~_mod_bit_for(vk)
                    matcher = self._matcher
                    if matcher is not None:
                        with self._lock:
                            fire = matcher.feed(event, vk, mods, False)
                        if fire:
                            self._fire()
        except Exception:
            pass
        try:
            return ctypes.windll.user32.CallNextHookEx(None, code, wparam, lparam)
        except Exception:
            return 0

    def _run(self) -> None:
        try:
            user32 = ctypes.windll.user32
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            user32 = ctypes.WinDLL("user32", use_last_error=True)
            self._thread_id = int(kernel32.GetCurrentThreadId())
            self._proc_ref = _HOOKPROC(self._on_hook)
            kernel32.GetModuleHandleW.argtypes = [ctypes.c_void_p]
            kernel32.GetModuleHandleW.restype = ctypes.c_void_p
            user32.SetWindowsHookExW.argtypes = [ctypes.c_int, _HOOKPROC, ctypes.c_void_p, ctypes.c_ulong]
            user32.SetWindowsHookExW.restype = ctypes.c_void_p
            user32.CallNextHookEx.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_size_t, ctypes.c_ssize_t]
            user32.CallNextHookEx.restype = ctypes.c_ssize_t
            user32.UnhookWindowsHookEx.argtypes = [ctypes.c_void_p]
            user32.UnhookWindowsHookEx.restype = ctypes.c_int
            user32.GetMessageW.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint, ctypes.c_uint]
            user32.GetMessageW.restype = ctypes.c_int
            user32.PostThreadMessageW.argtypes = [ctypes.c_ulong, ctypes.c_uint, ctypes.c_size_t, ctypes.c_ssize_t]
            user32.PostThreadMessageW.restype = ctypes.c_int
            hmod = kernel32.GetModuleHandleW(None)
            self._hook = int(user32.SetWindowsHookExW(WH_KEYBOARD_LL, self._proc_ref, hmod, 0) or 0)
            if not self._hook:
                self.error = f"could not install the keyboard hook (error {ctypes.get_last_error()})"
                self._ready.set()
                return
            self._ready.set()
            msg = _MSG()
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))
        except Exception as exc:
            self.error = f"hotkey hook failed: {exc}"
            self._ready.set()
        finally:
            if self._hook:
                try:
                    ctypes.windll.user32.UnhookWindowsHookEx(ctypes.c_void_p(self._hook))
                except Exception:
                    pass
                self._hook = None


def _mod_bit_for(vk: int) -> int:
    if vk in (VK_SHIFT, VK_LSHIFT, VK_RSHIFT):
        return MOD_SHIFT
    if vk in (VK_CONTROL, VK_LCONTROL, VK_RCONTROL):
        return MOD_CONTROL
    if vk in (VK_MENU, VK_RMENU):
        return MOD_ALT
    if vk in (VK_LWIN, VK_RWIN):
        return MOD_WIN
    return 0


if sys.platform == "win32":
    from ctypes import wintypes

    class _KBDLLHOOKSTRUCT(ctypes.Structure):
        _fields_ = [("vkCode", wintypes.DWORD), ("scanCode", wintypes.DWORD),
                    ("flags", wintypes.DWORD), ("time", wintypes.DWORD),
                    ("dwExtraInfo", ctypes.c_size_t)]

    class _MSG(ctypes.Structure):
        _fields_ = [("hwnd", wintypes.HWND), ("message", wintypes.UINT),
                    ("wParam", wintypes.WPARAM), ("lParam", wintypes.LPARAM),
                    ("time", wintypes.DWORD), ("pt", wintypes.POINT)]

    _HOOKPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
else:  # pragma: no cover - non-Windows stubs for import-time use
    class _KBDLLHOOKSTRUCT(ctypes.Structure):  # type: ignore[no-redef]
        _fields_ = [("vkCode", ctypes.c_ulong), ("scanCode", ctypes.c_ulong),
                    ("flags", ctypes.c_ulong), ("time", ctypes.c_ulong),
                    ("dwExtraInfo", ctypes.c_size_t)]

    class _MSG(ctypes.Structure):  # type: ignore[no-redef]
        _fields_ = [("hwnd", ctypes.c_void_p), ("message", ctypes.c_uint),
                    ("wParam", ctypes.c_size_t), ("lParam", ctypes.c_ssize_t),
                    ("time", ctypes.c_ulong), ("pt", ctypes.c_void_p)]

    _HOOKPROC = ctypes.CFUNCTYPE(ctypes.c_ssize_t, ctypes.c_int, ctypes.c_size_t, ctypes.c_ssize_t)
