"""Dynamic Island: a small always-on-top pill at the top of the screen.

It shows the real state of Opendive (idle, listening, transcribing, thinking,
executing, waiting for approval, speaking, completed, error) and gives quick
controls: Talk (same as the talk shortcut), Stop and Open Opendive. The window
never takes focus from the app you are working in.

Win32 layered window (UpdateLayeredWindow), drawn on its own thread.
"""

from __future__ import annotations

import ctypes
import queue
import sys
import threading
import time
from typing import Any, Callable

from PIL import Image, ImageChops, ImageDraw, ImageFont

if sys.platform == "win32":
    from ctypes import wintypes

    from .._win32 import ensure_dpi_aware

WS_POPUP = 0x80000000
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_TOPMOST = 0x00000008
WS_EX_LAYERED = 0x00080000
WS_EX_NOACTIVATE = 0x08000000
SW_HIDE = 0
SW_SHOWNOACTIVATE = 4
ULW_ALPHA = 0x00000002
AC_SRC_OVER = 0
AC_SRC_ALPHA = 1
BI_RGB = 0
DIB_RGB_COLORS = 0
WM_QUIT = 0x0012
WM_LBUTTONDOWN = 0x0201
WM_LBUTTONUP = 0x0202
WM_MOUSEMOVE = 0x0200
WM_MOUSELEAVE = 0x02A3
WM_RBUTTONUP = 0x0205
TME_LEAVE = 0x00000002

STATE_COLORS: dict[str, tuple[int, int, int]] = {
    "idle": (138, 147, 166),
    "listening": (63, 212, 189),
    "speech": (63, 212, 189),
    "transcribing": (63, 212, 189),
    "interrupted": (240, 195, 90),
    "reconnecting": (240, 195, 90),
    "thinking": (130, 147, 255),
    "executing": (130, 147, 255),
    "waiting": (240, 195, 90),
    "speaking": (130, 147, 255),
    "completed": (88, 209, 145),
    "error": (240, 106, 106),
}
STATE_LABELS: dict[str, str] = {
    "idle": "Ready",
    "listening": "Listening",
    "speech": "Hearing you",
    "transcribing": "Transcribing",
    "interrupted": "Interrupted",
    "reconnecting": "Reconnecting",
    "thinking": "Thinking",
    "executing": "Working",
    "waiting": "Needs approval",
    "speaking": "Speaking",
    "completed": "Done",
    "error": "Error",
}
SURFACE = (17, 19, 24)
INK = (244, 245, 247)
INK_DIM = (150, 156, 168)
LINE = (255, 255, 255, 26)

_FONTS = {
    "regular": ("C:/Windows/Fonts/segoeui.ttf", "DejaVuSans.ttf"),
    "semibold": ("C:/Windows/Fonts/seguisb.ttf", "DejaVuSans-Bold.ttf"),
    "bold": ("C:/Windows/Fonts/segoeuib.ttf", "DejaVuSans-Bold.ttf"),
}


def _font(size: int, weight: str = "regular"):
    for name in _FONTS.get(weight, _FONTS["regular"]):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


if sys.platform == "win32":
    _user32 = ctypes.WinDLL("user32", use_last_error=True)
    _gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    class _BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [
            ("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG),
            ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
            ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG), ("biYPelsPerMeter", wintypes.LONG),
            ("biClrUsed", wintypes.DWORD), ("biClrImportant", wintypes.DWORD),
        ]

    class _BITMAPINFO(ctypes.Structure):
        _fields_ = [("bmiHeader", _BITMAPINFOHEADER), ("bmiColors", wintypes.DWORD * 3)]

    class _BLENDFUNCTION(ctypes.Structure):
        _fields_ = [("BlendOp", ctypes.c_ubyte), ("BlendFlags", ctypes.c_ubyte),
                    ("SourceConstantAlpha", ctypes.c_ubyte), ("AlphaFormat", ctypes.c_ubyte)]

    class _TRACKMOUSEEVENT(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("dwFlags", wintypes.DWORD), ("hwndTrack", wintypes.HWND),
                    ("dwHoverTime", wintypes.DWORD)]

    _WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
    _user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    _user32.DefWindowProcW.restype = ctypes.c_ssize_t
    _user32.CreateWindowExW.argtypes = [
        wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
        ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
        wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID,
    ]
    _user32.CreateWindowExW.restype = wintypes.HWND
    _user32.UpdateLayeredWindow.argtypes = [
        wintypes.HWND, wintypes.HDC, ctypes.POINTER(wintypes.POINT), ctypes.POINTER(wintypes.SIZE),
        wintypes.HDC, ctypes.POINTER(wintypes.POINT), wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD,
    ]
    _user32.UpdateLayeredWindow.restype = wintypes.BOOL
    _user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    _user32.SetWindowPos.argtypes = [wintypes.HWND, ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT]
    _user32.GetDC.argtypes = [wintypes.HWND]
    _user32.GetDC.restype = wintypes.HDC
    _user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
    _user32.GetSystemMetrics.argtypes = [ctypes.c_int]
    _user32.GetSystemMetrics.restype = ctypes.c_int
    _user32.PeekMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT, wintypes.UINT]
    _user32.PeekMessageW.restype = wintypes.BOOL
    _user32.TranslateMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]
    _user32.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
    _user32.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    _user32.TrackMouseEvent.argtypes = [ctypes.POINTER(_TRACKMOUSEEVENT)]
    _user32.SetCapture.argtypes = [wintypes.HWND]
    _user32.ReleaseCapture.argtypes = []
    _gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
    _gdi32.CreateCompatibleDC.restype = wintypes.HDC
    _gdi32.CreateDIBSection.argtypes = [wintypes.HDC, ctypes.c_void_p, wintypes.UINT, ctypes.POINTER(ctypes.c_void_p), wintypes.HANDLE, wintypes.DWORD]
    _gdi32.CreateDIBSection.restype = wintypes.HBITMAP
    _gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
    _gdi32.SelectObject.restype = wintypes.HGDIOBJ
    _gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
    _gdi32.DeleteDC.argtypes = [wintypes.HDC]
    _kernel32.GetCurrentThreadId.restype = wintypes.DWORD
    _kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
    _kernel32.GetModuleHandleW.restype = wintypes.HMODULE


class _Gdi:
    def __init__(self) -> None:
        self.hdc = None
        self.hbitmap = None
        self.bits = None
        self.size = (0, 0)
        self._old = None

    def close(self) -> None:
        if self.hdc and self._old:
            _gdi32.SelectObject(self.hdc, self._old)
            self._old = None
        if self.hbitmap:
            _gdi32.DeleteObject(self.hbitmap)
            self.hbitmap = None
        if self.hdc:
            _gdi32.DeleteDC(self.hdc)
            self.hdc = None
        self.bits = None
        self.size = (0, 0)

    def upload(self, hwnd: int, image: Image.Image, x: int, y: int) -> None:
        w, h = image.size
        if (w, h) != self.size:
            self.close()
            screen_dc = _user32.GetDC(None)
            self.hdc = _gdi32.CreateCompatibleDC(screen_dc)
            _user32.ReleaseDC(None, screen_dc)
            bmi = _BITMAPINFO()
            bmi.bmiHeader.biSize = ctypes.sizeof(_BITMAPINFOHEADER)
            bmi.bmiHeader.biWidth = w
            bmi.bmiHeader.biHeight = -h
            bmi.bmiHeader.biPlanes = 1
            bmi.bmiHeader.biBitCount = 32
            bmi.bmiHeader.biCompression = BI_RGB
            bits = ctypes.c_void_p()
            self.hbitmap = _gdi32.CreateDIBSection(self.hdc, ctypes.byref(bmi), DIB_RGB_COLORS, ctypes.byref(bits), None, 0)
            self.bits = bits
            self._old = _gdi32.SelectObject(self.hdc, self.hbitmap)
            self.size = (w, h)
        rgba = image.convert("RGBA")
        r, g, b, a = rgba.split()
        r = ImageChops.multiply(r, a)
        g = ImageChops.multiply(g, a)
        b = ImageChops.multiply(b, a)
        bgra = Image.merge("RGBA", (b, g, r, a)).tobytes()
        ctypes.memmove(self.bits, bgra, len(bgra))
        blend = _BLENDFUNCTION(AC_SRC_OVER, 0, 255, AC_SRC_ALPHA)
        size = wintypes.SIZE(w, h)
        src = wintypes.POINT(0, 0)
        dst = wintypes.POINT(int(x), int(y))
        _user32.UpdateLayeredWindow(wintypes.HWND(hwnd), None, ctypes.byref(dst), ctypes.byref(size),
                                    self.hdc, ctypes.byref(src), 0, ctypes.byref(blend), ULW_ALPHA)


_CLASS_NAME = "OpendiveIslandWindow"
_hinstance = None
if sys.platform == "win32":
    _hinstance = _kernel32.GetModuleHandleW(None)


class Island:
    """Top-center pill with state, Talk, Stop and Open controls."""

    WIDTH = 372
    HEIGHT = 46
    EXPANDED_HEIGHT = 158

    def __init__(self, on_talk: Callable[[], None] | None = None, on_stop: Callable[[], None] | None = None,
                 on_open: Callable[[], None] | None = None, on_live: Callable[[], None] | None = None) -> None:
        self.on_talk = on_talk or (lambda: None)
        self.on_stop = on_stop or (lambda: None)
        self.on_open = on_open or (lambda: None)
        self.on_live = on_live or (lambda: None)
        self._live = False
        self._cmd: queue.Queue[tuple[str, Any]] = queue.Queue()
        self._thread: threading.Thread | None = None
        self._thread_id: int | None = None
        self._ready = threading.Event()
        self._lock = threading.Lock()
        self._state = "idle"
        self._text = ""
        self._visible = True
        self._expanded = False
        self._hover: str | None = None
        self._pressed: str | None = None
        self._error: str | None = None
        self._hwnd: int | None = None
        self._gdi: _Gdi | None = None
        self._regions: list[tuple[str, int, int, int, int]] = []
        self._wndproc_ref = None
        self._dirty = True
        self._last_image: Image.Image | None = None
        self._last_pos: tuple[int, int] | None = None
        self._class_ready = False

    # ------------------------------------------------------------ public API
    def start(self) -> "Island":
        if sys.platform != "win32":
            self._error = "the Dynamic Island runs on Windows only"
            return self
        if self._thread is None:
            self._ready.clear()
            self._thread = threading.Thread(target=self._run, name="opendive-island", daemon=True)
            self._thread.start()
            self._ready.wait(timeout=5.0)
        return self

    def stop(self) -> None:
        if self._thread and self._thread_id:
            _user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
            self._thread.join(timeout=2.0)
        self._thread = None
        self._thread_id = None

    def set_state(self, state: str, text: str | None = None) -> None:
        if state not in STATE_COLORS:
            state = "idle"
        self._cmd.put(("state", (state, text)))

    def set_visible(self, on: bool) -> None:
        self._cmd.put(("visible", bool(on)))

    def set_expanded(self, on: bool) -> None:
        self._cmd.put(("expanded", bool(on)))

    def set_live(self, on: bool) -> None:
        """Show the Live Voice Mode microphone as on (Mute button) or off (Live button)."""
        self._cmd.put(("live", bool(on)))

    @property
    def error(self) -> str | None:
        return self._error

    def status(self) -> dict[str, Any]:
        return {
            "running": self._thread is not None and self._thread.is_alive(),
            "visible": self._visible,
            "expanded": self._expanded,
            "state": self._state,
            "text": self._text,
            "live": self._live,
            "error": self._error,
        }

    # ------------------------------------------------------------- window
    def _register_class(self) -> None:
        if self._class_ready:
            return
        ensure_dpi_aware()

        def proc(hwnd, msg, wp, lp):
            try:
                if msg == WM_LBUTTONDOWN:
                    x = ctypes.c_short(lp & 0xFFFF).value
                    y = ctypes.c_short((lp >> 16) & 0xFFFF).value
                    self._pressed = self._hit(x, y)
                    self._dirty = True
                    return 0
                if msg == WM_LBUTTONUP:
                    x = ctypes.c_short(lp & 0xFFFF).value
                    y = ctypes.c_short((lp >> 16) & 0xFFFF).value
                    hit = self._hit(x, y)
                    pressed, self._pressed = self._pressed, None
                    self._dirty = True
                    if hit and hit == pressed:
                        self._click(hit)
                    return 0
                if msg == WM_MOUSEMOVE:
                    x = ctypes.c_short(lp & 0xFFFF).value
                    y = ctypes.c_short((lp >> 16) & 0xFFFF).value
                    hit = self._hit(x, y)
                    if hit != self._hover:
                        self._hover = hit
                        self._dirty = True
                    track = _TRACKMOUSEEVENT(ctypes.sizeof(_TRACKMOUSEEVENT), TME_LEAVE, hwnd, 0)
                    _user32.TrackMouseEvent(ctypes.byref(track))
                    return 0
                if msg == WM_MOUSELEAVE:
                    if self._hover is not None:
                        self._hover = None
                        self._dirty = True
                    return 0
            except Exception:
                pass
            return _user32.DefWindowProcW(hwnd, msg, wp, lp)

        wndproc = _WNDPROC(proc)
        self._wndproc_ref = wndproc

        class _WNDCLASSEXW(ctypes.Structure):
            _fields_ = [
                ("cbSize", wintypes.UINT), ("style", wintypes.UINT), ("lpfnWndProc", _WNDPROC),
                ("cbClsExtra", ctypes.c_int), ("cbWndExtra", ctypes.c_int), ("hInstance", wintypes.HINSTANCE),
                ("hIcon", wintypes.HICON), ("hCursor", wintypes.HANDLE), ("hbrBackground", wintypes.HBRUSH),
                ("lpszMenuName", wintypes.LPCWSTR), ("lpszClassName", wintypes.LPCWSTR), ("hIconSm", wintypes.HICON),
            ]

        _user32.RegisterClassExW.argtypes = [ctypes.POINTER(_WNDCLASSEXW)]
        _user32.RegisterClassExW.restype = wintypes.ATOM
        wc = _WNDCLASSEXW()
        wc.cbSize = ctypes.sizeof(_WNDCLASSEXW)
        wc.lpfnWndProc = wndproc
        wc.hInstance = _hinstance
        wc.lpszClassName = _CLASS_NAME
        atom = _user32.RegisterClassExW(ctypes.byref(wc))
        if not atom and ctypes.get_last_error() not in (0, 1410):
            raise OSError(ctypes.get_last_error(), "RegisterClassExW failed for the island")
        self._class_ready = True

    def _run(self) -> None:
        self._thread_id = int(_kernel32.GetCurrentThreadId())
        try:
            self._register_class()
            ex = WS_EX_LAYERED | WS_EX_TOOLWINDOW | WS_EX_TOPMOST | WS_EX_NOACTIVATE
            hwnd = _user32.CreateWindowExW(ex, _CLASS_NAME, "Opendive Island", WS_POPUP, 0, 0, self.WIDTH, self.HEIGHT,
                                           None, None, _hinstance, None)
            if not hwnd:
                raise OSError(ctypes.get_last_error(), "CreateWindowExW failed for the island")
            self._hwnd = int(hwnd)
            self._gdi = _Gdi()
            self._ready.set()
            self._loop()
        except Exception as exc:
            self._error = f"island failed: {exc}"
            self._ready.set()
        finally:
            if self._gdi is not None:
                self._gdi.close()
            if self._hwnd:
                _user32.ShowWindow(wintypes.HWND(self._hwnd), SW_HIDE)

    def _loop(self) -> None:
        ensure_dpi_aware()
        last = 0.0
        while True:
            self._drain()
            msg = wintypes.MSG()
            while _user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
                if msg.message == WM_QUIT:
                    return
                _user32.TranslateMessage(ctypes.byref(msg))
                _user32.DispatchMessageW(ctypes.byref(msg))
            now = time.monotonic()
            if self._dirty and now - last > 0.03:
                self._render()
                last = now
            time.sleep(0.01)

    def _drain(self) -> None:
        while True:
            try:
                kind, payload = self._cmd.get_nowait()
            except queue.Empty:
                return
            if kind == "state":
                state, text = payload
                if state != self._state or (text or "") != self._text:
                    self._state = state
                    self._text = str(text or "")
                    self._dirty = True
            elif kind == "visible":
                if payload != self._visible:
                    self._visible = bool(payload)
                    if not self._visible and self._hwnd:
                        _user32.ShowWindow(wintypes.HWND(self._hwnd), SW_HIDE)
                    self._dirty = True
            elif kind == "expanded":
                if payload != self._expanded:
                    self._expanded = bool(payload)
                    self._dirty = True
            elif kind == "live":
                if payload != self._live:
                    self._live = bool(payload)
                    self._dirty = True

    def _click(self, hit: str) -> None:
        if hit == "talk":
            self._safe(self.on_talk)
        elif hit == "stop":
            self._safe(self.on_stop)
        elif hit == "open":
            self._safe(self.on_open)
        elif hit == "live":
            self._safe(self.on_live)
        elif hit == "toggle":
            self._expanded = not self._expanded
            self._dirty = True

    @staticmethod
    def _safe(fn: Callable[[], None]) -> None:
        try:
            fn()
        except Exception:
            pass

    def _hit(self, x: int, y: int) -> str | None:
        for name, rx, ry, rw, rh in self._regions:
            if rx <= x < rx + rw and ry <= y < ry + rh:
                return name
        return None

    # ------------------------------------------------------------- rendering
    def _render(self) -> None:
        if not self._hwnd or self._gdi is None:
            return
        self._dirty = False
        s = 2
        W = self.WIDTH
        H = self.EXPANDED_HEIGHT if self._expanded else self.HEIGHT
        img = Image.new("RGBA", (W * s, H * s), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        color = STATE_COLORS.get(self._state, STATE_COLORS["idle"])
        # Pill surface with a soft shadow.
        d.rounded_rectangle((2 * s, 4 * s, W * s - 2 * s, H * s - 2 * s), radius=22 * s, fill=(0, 0, 0, 90))
        d.rounded_rectangle((0, 0, W * s - 1, H * s - 4 * s), radius=22 * s, fill=(*SURFACE, 246), outline=LINE, width=s)
        regions: list[tuple[str, int, int, int, int]] = []
        title_font = _font(13 * s, "semibold")
        sub_font = _font(11 * s, "regular")
        btn_font = _font(12 * s, "semibold")
        cy = 21 * s
        # State dot (pulsing ring for active states).
        active = self._state in ("listening", "speech", "transcribing", "thinking", "executing", "speaking", "waiting", "interrupted", "reconnecting")
        if active:
            d.ellipse((14 * s, cy - 9 * s, 32 * s, cy + 9 * s), fill=(*color, 46))
        d.ellipse((19 * s, cy - 4 * s, 27 * s, cy + 4 * s), fill=(*color, 255))
        label = STATE_LABELS.get(self._state, "Ready")
        text = self._text.strip()
        if text and text.lower() != label.lower():
            label = f"{label} · {text}"
        # Truncate to fit.
        max_w = (W - 118) * s
        while len(label) > 4 and d.textlength(label, font=title_font) > max_w:
            label = label[:-2].rstrip() + "…"
        d.text((40 * s, cy - 9 * s), label, font=title_font, fill=(*INK, 255))
        # Talk button (circle with mic glyph).
        talk_cx, talk_cy, talk_r = (W - 62) * s, cy, 14 * s
        hover_talk = self._hover == "talk"
        d.ellipse((talk_cx - talk_r, talk_cy - talk_r, talk_cx + talk_r, talk_cy + talk_r),
                  fill=(*color, 60 if hover_talk else 34), outline=(*color, 190), width=s)
        # Mic glyph: capsule + arc.
        d.rounded_rectangle((talk_cx - 3 * s, talk_cy - 7 * s, talk_cx + 3 * s, talk_cy + 1 * s), radius=3 * s, fill=(*color, 255))
        d.arc((talk_cx - 6 * s, talk_cy - 3 * s, talk_cx + 6 * s, talk_cy + 5 * s), 0, 180, fill=(*color, 255), width=int(1.6 * s))
        d.line((talk_cx, talk_cy + 5 * s, talk_cx, talk_cy + 8 * s), fill=(*color, 255), width=int(1.6 * s))
        regions.append(("talk", W - 62 - 16, 5, 32, 32))
        # Expand / collapse chevron.
        chev_cx = (W - 26) * s
        hover_toggle = self._hover == "toggle"
        if hover_toggle:
            d.ellipse((chev_cx - 12 * s, cy - 12 * s, chev_cx + 12 * s, cy + 12 * s), fill=(255, 255, 255, 18))
        if self._expanded:
            d.line([(chev_cx - 5 * s, cy + 2 * s), (chev_cx, cy - 3 * s), (chev_cx + 5 * s, cy + 2 * s)], fill=(*INK_DIM, 255), width=int(1.8 * s), joint="curve")
        else:
            d.line([(chev_cx - 5 * s, cy - 3 * s), (chev_cx, cy + 2 * s), (chev_cx + 5 * s, cy - 3 * s)], fill=(*INK_DIM, 255), width=int(1.8 * s), joint="curve")
        regions.append(("toggle", W - 26 - 15, 5, 30, 32))
        if self._expanded:
            # Divider.
            d.line((16 * s, 46 * s, (W - 16) * s, 46 * s), fill=(255, 255, 255, 22), width=s)
            # Detail line: what Opendive is doing right now.
            detail = self._detail_text()
            while len(detail) > 4 and d.textlength(detail, font=sub_font) > (W - 36) * s:
                detail = detail[:-2].rstrip() + "…"
            d.text((18 * s, 56 * s), detail, font=sub_font, fill=(*INK_DIM, 255))
            # Buttons row: Live (mic on/off), Talk, Stop, Open.
            bw, bh, gap = 78, 34, 8
            bx = 16
            by = 82
            live_label = "Mute" if self._live else "Live"
            live_accent = (63, 212, 189) if self._live else (150, 156, 168)
            for name, text_label, accent in (("live", live_label, live_accent), ("talk", "Talk", (63, 212, 189)), ("stop", "Stop", (240, 106, 106)), ("open", "Open", (130, 147, 255))):
                hover = self._hover == name
                pressed = self._pressed == name
                fill = (*accent, 46 if hover else 26)
                if pressed:
                    fill = (*accent, 70)
                d.rounded_rectangle((bx * s, by * s, (bx + bw) * s, (by + bh) * s), radius=10 * s, fill=fill, outline=(*accent, 150), width=s)
                tw = d.textlength(text_label, font=btn_font)
                d.text(((bx + bw / 2) * s - tw / 2, (by + 9) * s), text_label, font=btn_font, fill=(*INK, 255))
                regions.append((name, bx, by, bw, bh))
                bx += bw + gap
            # Footer note: the app must stay open for workflows and control.
            d.text((18 * s, 126 * s), "Opendive stays in the taskbar while minimized", font=sub_font, fill=(*INK_DIM, 190))
        out = img.resize((W, H), Image.LANCZOS)
        self._regions = regions
        screen_w = _user32.GetSystemMetrics(0) or 1920
        x = max(0, (screen_w - W) // 2)
        y = 10
        if not self._visible:
            _user32.ShowWindow(wintypes.HWND(self._hwnd), SW_HIDE)
            return
        if self._last_image is None or self._last_pos != (x, y) or self._last_image.size != out.size:
            _user32.ShowWindow(wintypes.HWND(self._hwnd), SW_SHOWNOACTIVATE)
        self._gdi.upload(self._hwnd, out, x, y)
        self._last_image = out
        self._last_pos = (x, y)

    def _detail_text(self) -> str:
        if self._text:
            return self._text
        return {
            "idle": "Opendive is ready. Give it a task from the app or with Talk.",
            "listening": "Listening to your voice…",
            "speech": "Hearing you speak…",
            "transcribing": "Turning your speech into text…",
            "interrupted": "Interrupted. Still listening…",
            "reconnecting": "Voice session closed. Reconnecting…",
            "thinking": "Planning the next step…",
            "executing": "Working on your screen…",
            "waiting": "Opendive needs your approval in the app window.",
            "speaking": "Opendive is speaking…",
            "completed": "The task finished.",
            "error": "Something went wrong. Open the app for details.",
        }.get(self._state, "")
