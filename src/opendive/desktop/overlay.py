"""The floating overlay: cursor companion, captions and on-screen drawings.

Every window here is a Win32 layered window (UpdateLayeredWindow, per-pixel
alpha) with WS_EX_TRANSPARENT | WS_EX_LAYERED | WS_EX_TOOLWINDOW |
WS_EX_NOACTIVATE | WS_EX_TOPMOST: it floats above every app, clicks pass
through it, and it never takes focus from the app being controlled.

Everything is drawn in physical screen pixels on one render thread that
polls the real cursor and keeps the visual ring on it. The overlay reads the
real state (cursor position, button presses) and reports real coordinates:
it never shows unrelated animation.
"""

from __future__ import annotations

import ctypes
import math
import queue
import sys
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

from .capture_exclude import exclude_from_capture
from .cursor_skin import CursorSkin, default_cursor_skin
from .design_tokens import (BLACK, BLUE, CLOUD, CONTENT_BLUR, CURSOR_BAR_FONT, CURSOR_BAR_LAG_MS,
                            CURSOR_BAR_MAX_LINES, CURSOR_BAR_MAX_W, CURSOR_BAR_OFFSET, GRAPHITE,
                            PULSE_MAX_MS, RADIUS_CURSOR_BAR, over)

if sys.platform == "win32":
    from ctypes import wintypes

    from .._win32 import ensure_dpi_aware

WS_POPUP = 0x80000000
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_TOPMOST = 0x00000008
WS_EX_LAYERED = 0x00080000
WS_EX_NOACTIVATE = 0x08000000
SW_HIDE = 0
SW_SHOWNOACTIVATE = 4
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOACTIVATE = 0x0010
SWP_SHOWWINDOW = 0x0040
HWND_TOPMOST = -1
ULW_ALPHA = 0x00000002
AC_SRC_OVER = 0
AC_SRC_ALPHA = 1
BI_RGB = 0
DIB_RGB_COLORS = 0
VK_LBUTTON = 0x01
VK_RBUTTON = 0x02
WM_HOTKEY = 0x0312
WM_QUIT = 0x0012

CAPTION_OFFSET_Y = CURSOR_BAR_OFFSET  # cursor bar sits 18 px below the pointer (flips near edges)
REVEAL_DELAY_S = 0.08
REVEAL_CHARS_PER_S = 42.0
REVEAL_SLIDE_S = 0.22
REVEAL_SLIDE_PX = 4

# Palette: the four brand tokens only; shades are opacity over black/graphite.
ACCENT = BLUE
ACCENT_USER = CLOUD
ACCENT_WARN = CLOUD
INK = CLOUD
INK_DIM = over(BLACK, CLOUD, 0.56)
SURFACE = GRAPHITE

# Hard timeouts: a click pulse never lives longer than 600 ms.
PULSE_MAX_S = PULSE_MAX_MS / 1000.0
RING_PULSE_S = 0.45
AI_PULSE_S = 0.60
BUBBLE_FADE_IN_S = 0.15
BUBBLE_FADE_OUT_S = 0.28


def pulse_strength(now: float, started: float, duration: float = PULSE_MAX_S) -> float:
    """Strength of a pulse started at `started`, 0 once it has timed out.

    Every pulse is clamped to at most PULSE_MAX_S (600 ms) so a pulse can never
    stay on screen, whatever happened to the UI that started it.
    """
    if started <= 0.0:
        return 0.0
    duration = min(float(duration), PULSE_MAX_S)
    age = now - started
    if age < 0.0 or age >= duration:
        return 0.0
    return 1.0 - age / duration

_FONTS = {
    "regular": ("C:/Windows/Fonts/segoeui.ttf", "DejaVuSans.ttf"),
    "semibold": ("C:/Windows/Fonts/seguisb.ttf", "DejaVuSans-Bold.ttf"),
    "bold": ("C:/Windows/Fonts/segoeuib.ttf", "DejaVuSans-Bold.ttf"),
}


def _font(size: int, weight: str = "regular") -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for name in _FONTS.get(weight, _FONTS["regular"]):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def _rgba(color: tuple[int, ...], alpha: int = 255) -> tuple[int, int, int, int]:
    if len(color) == 4:
        return color[0], color[1], color[2], int(color[3] * alpha / 255)
    return color[0], color[1], color[2], alpha


class _GdiBitmap:
    """One DIB section reused for a window when possible; created per size."""

    def __init__(self) -> None:
        self.hdc_mem = None
        self.hbitmap = None
        self.bits = None
        self.size = (0, 0)
        self._old = None

    def close(self) -> None:
        if self.hdc_mem and self._old:
            _gdi32.SelectObject(self.hdc_mem, self._old)
            self._old = None
        if self.hbitmap:
            _gdi32.DeleteObject(self.hbitmap)
            self.hbitmap = None
        if self.hdc_mem:
            _gdi32.DeleteDC(self.hdc_mem)
            self.hdc_mem = None
        self.bits = None
        self.size = (0, 0)

    def ensure(self, width: int, height: int) -> None:
        width = max(1, int(width))
        height = max(1, int(height))
        if self.size == (width, height):
            return
        self.close()
        hwnd_dc = _user32.GetDC(None)
        self.hdc_mem = _gdi32.CreateCompatibleDC(hwnd_dc)
        _user32.ReleaseDC(None, hwnd_dc)
        bmi = _BITMAPINFO()
        bmi.bmiHeader.biSize = ctypes.sizeof(_BITMAPINFOHEADER)
        bmi.bmiHeader.biWidth = width
        bmi.bmiHeader.biHeight = -height  # top-down
        bmi.bmiHeader.biPlanes = 1
        bmi.bmiHeader.biBitCount = 32
        bmi.bmiHeader.biCompression = BI_RGB
        bits = ctypes.c_void_p()
        self.hbitmap = _gdi32.CreateDIBSection(self.hdc_mem, ctypes.byref(bmi), DIB_RGB_COLORS, ctypes.byref(bits), None, 0)
        self.bits = bits
        self._old = _gdi32.SelectObject(self.hdc_mem, self.hbitmap)
        self.size = (width, height)

    def upload(self, hwnd: int, image: Image.Image, x: int, y: int) -> None:
        """Premultiply `image` (RGBA) and put it on the layered window."""
        w, h = image.size
        if (w, h) != self.size:
            self.ensure(w, h)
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
        _user32.UpdateLayeredWindow(
            wintypes.HWND(hwnd), None, ctypes.byref(dst), ctypes.byref(size),
            self.hdc_mem, ctypes.byref(src), 0, ctypes.byref(blend), ULW_ALPHA,
        )


if sys.platform == "win32":

    class _BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [
            ("biSize", wintypes.DWORD),
            ("biWidth", wintypes.LONG),
            ("biHeight", wintypes.LONG),
            ("biPlanes", wintypes.WORD),
            ("biBitCount", wintypes.WORD),
            ("biCompression", wintypes.DWORD),
            ("biSizeImage", wintypes.DWORD),
            ("biXPelsPerMeter", wintypes.LONG),
            ("biYPelsPerMeter", wintypes.LONG),
            ("biClrUsed", wintypes.DWORD),
            ("biClrImportant", wintypes.DWORD),
        ]

    class _BITMAPINFO(ctypes.Structure):
        _fields_ = [("bmiHeader", _BITMAPINFOHEADER), ("bmiColors", wintypes.DWORD * 3)]

    class _BLENDFUNCTION(ctypes.Structure):
        _fields_ = [
            ("BlendOp", ctypes.c_ubyte),
            ("BlendFlags", ctypes.c_ubyte),
            ("SourceConstantAlpha", ctypes.c_ubyte),
            ("AlphaFormat", ctypes.c_ubyte),
        ]

    _user32 = ctypes.WinDLL("user32", use_last_error=True)
    _gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
    _user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    _user32.DefWindowProcW.restype = ctypes.c_ssize_t
    _WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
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
    _gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
    _gdi32.CreateCompatibleDC.restype = wintypes.HDC
    _gdi32.CreateDIBSection.argtypes = [wintypes.HDC, ctypes.c_void_p, wintypes.UINT, ctypes.POINTER(ctypes.c_void_p), wintypes.HANDLE, wintypes.DWORD]
    _gdi32.CreateDIBSection.restype = wintypes.HBITMAP
    _gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
    _gdi32.SelectObject.restype = wintypes.HGDIOBJ
    _gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
    _gdi32.DeleteDC.argtypes = [wintypes.HDC]
    _user32.GetDC.argtypes = [wintypes.HWND]
    _user32.GetDC.restype = wintypes.HDC
    _user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
    _user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
    _user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
    _user32.GetAsyncKeyState.restype = ctypes.c_short
    _user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
    _user32.RegisterHotKey.restype = wintypes.BOOL
    _user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
    _user32.PeekMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT, wintypes.UINT]
    _user32.PeekMessageW.restype = wintypes.BOOL
    _user32.TranslateMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]
    _user32.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
    _user32.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _kernel32.GetCurrentThreadId.restype = wintypes.DWORD
    _kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
    _kernel32.GetModuleHandleW.restype = wintypes.HMODULE


# --------------------------------------------------------------------- drawing
def _rounded_bar(image: Image.Image, box: tuple[int, int, int, int], radius: int, fill, outline=None, width: int = 1) -> None:
    overlay = Image.new("RGBA", image.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    d.rounded_rectangle(box, radius=radius, fill=fill, outline=outline, width=width)
    image.alpha_composite(overlay)


def _cursor_skin_frame(skin: CursorSkin, color: tuple[int, int, int], intensity: float,
                       ripple: float) -> tuple[Image.Image, int, int]:
    """Compose the cursor skin with an optional click ripple around its hotspot.

    Returns (image, hotspot_x, hotspot_y) so the pointer tip lands exactly on
    the real cursor position.
    """
    pad = 22 if ripple > 0 else 4
    w = skin.image.width + pad * 2
    h = skin.image.height + pad * 2
    canvas = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    if ripple > 0:
        overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(overlay)
        cx = pad + skin.hotspot[0]
        cy = pad + skin.hotspot[1]
        base_r = max(skin.image.size) * 0.62
        rr = base_r + (max(skin.image.size) * 0.45) * (1.0 - ripple)
        rw = max(1, int(2.4 * ripple))
        d.ellipse((cx - rr, cy - rr, cx + rr, cy + rr),
                  outline=_rgba(color, int(210 * ripple * max(0.35, intensity))), width=rw)
        canvas.alpha_composite(overlay)
    canvas.alpha_composite(skin.image, (pad, pad))
    return canvas, pad + skin.hotspot[0], pad + skin.hotspot[1]


def _ring_image(size: int, color: tuple[int, int, int], intensity: float, ripple: float) -> Image.Image:
    """Thin ring plus a small dot around the pointer (drawn supersampled)."""
    s = 4
    big = Image.new("RGBA", (size * s, size * s), (0, 0, 0, 0))
    d = ImageDraw.Draw(big)
    cx = cy = size * s / 2
    r_line = size * s / 2 - 22 * s
    lw = max(2, int(2.0 * s))
    alpha = int(210 * max(0.35, intensity))
    d.ellipse((cx - r_line, cy - r_line, cx + r_line, cy + r_line), outline=_rgba(color, alpha), width=lw)
    # Small centre dot so the highlight tracks the pointer even when still.
    rd = 3.0 * s
    d.ellipse((cx - rd, cy - rd, cx + rd, cy + rd), fill=_rgba(color, min(255, int(235 * max(0.35, intensity)))))
    if ripple > 0:
        rr = r_line + (size * s / 2 - r_line - 2 * s) * (1 - ripple)
        rw = max(1, int(2.5 * s * ripple))
        d.ellipse((cx - rr, cy - rr, cx + rr, cy + rr), outline=_rgba(color, int(220 * ripple * max(0.35, intensity))), width=rw)
    return big.resize((size, size), Image.LANCZOS)


def reveal_text(text: str, elapsed: float, *, delay: float = REVEAL_DELAY_S,
                chars_per_sec: float = REVEAL_CHARS_PER_S) -> str:
    """Word-by-word reveal: return the prefix visible after `elapsed` seconds."""
    full = str(text or "")
    if elapsed <= delay or not full:
        return ""
    count = int((elapsed - delay) * chars_per_sec)
    if count >= len(full):
        return full
    cut = full[:count]
    # Snap back to a word boundary so words appear whole, not letter by letter.
    if count < len(full) and full[count] != " ":
        space = cut.rfind(" ")
        if space > 0:
            cut = cut[:space]
    return cut


def reveal_slide(elapsed: float) -> int:
    """Subtle upward settle of a new transcript (pixels, no bounce)."""
    p = max(0.0, min(1.0, elapsed / REVEAL_SLIDE_S))
    return int(round(REVEAL_SLIDE_PX * (1.0 - p)))


def _bar_pop(img: Image.Image, p: float) -> Image.Image:
    """Cursor-bar pop entrance: scale .88 -> 1, blur 6 -> 0, opacity 0 -> 1."""
    t = max(0.0, min(1.0, float(p)))
    c3 = 2.70158
    e = 1.0 + c3 * (t - 1.0) ** 3 + 1.70158 * (t - 1.0) ** 2
    scale = 0.88 + 0.12 * e
    opacity = min(1.0, t * 1.35)
    blur = CONTENT_BLUR * (1.0 - t)
    W, H = img.size
    tw, th = max(1, int(round(W * scale))), max(1, int(round(H * scale)))
    scaled = img.resize((tw, th), Image.LANCZOS)
    if opacity < 1.0:
        a = scaled.getchannel("A").point(lambda v, f=opacity: int(v * f))
        scaled.putalpha(a)
    if blur > 0.15:
        pad = int(math.ceil(blur * 2.2))
        padded = Image.new("RGBA", (tw + pad * 2, th + pad * 2), (0, 0, 0, 0))
        padded.alpha_composite(scaled, (pad, pad))
        padded = padded.filter(ImageFilter.GaussianBlur(blur))
        canvas = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ox = int(round((W - tw) / 2.0)) - pad
        oy = int(round((H - th) / 2.0)) - pad
        canvas.alpha_composite(padded, (max(0, ox), max(0, oy)))
        return canvas
    canvas = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    canvas.alpha_composite(scaled, (max(0, (W - tw) // 2), max(0, (H - th) // 2)))
    return canvas


def _wrap(draw: ImageDraw.ImageDraw, text: str, font, width: int, max_lines: int = 8) -> list[str]:
    lines: list[str] = []
    for raw in str(text).splitlines() or [""]:
        words = raw.split()
        if not words:
            lines.append("")
            continue
        cur = ""
        for word in words:
            probe = f"{cur} {word}".strip()
            if draw.textlength(probe, font=font) <= width or not cur:
                cur = probe
            else:
                lines.append(cur)
                cur = word
        lines.append(cur)
    if len(lines) > max_lines:
        lines = lines[: max_lines - 1] + [lines[max_lines - 1][: max(0, len(lines[max_lines - 1]) - 1)] + "…"]
    return lines


@dataclass
class _Caption:
    title: str
    text: str
    accent: tuple[int, int, int]
    created: float
    ttl: float
    kind: str = "status"
    state: str = ""  # listening | transcribing | thinking | acting


@dataclass
class _Drawing:
    ident: str | None
    image: Image.Image
    x: int
    y: int
    created: float
    ttl: float
    keep: bool


@dataclass
class _Point:
    x: float
    y: float
    label: str
    created: float
    ttl: float = 2.5


@dataclass
class _Window:
    hwnd: int
    gdi: _GdiBitmap = field(default_factory=_GdiBitmap)
    visible: bool = False
    last_pos: tuple[int, int] | None = None
    last_sig: Any = None


class _StopOverlay(Exception):
    pass


class Overlay:
    """Thread that owns every overlay window and draws at up to 60 Hz."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._cmd: queue.Queue[tuple[str, Any]] = queue.Queue()
        self._thread: threading.Thread | None = None
        self._thread_id: int | None = None
        self._ready = threading.Event()
        self._enabled = True
        self._follow = True
        self._speed = "normal"
        self._working = False
        self._captions_on = True
        self._cursor: tuple[float, float] = (0.0, 0.0)
        self._cursor_target: tuple[float, float] = (0.0, 0.0)
        self._cursor_seen = False
        self._ripple_t = 0.0
        self._ai_pulse_t = 0.0
        self._highlight = False  # cursor highlight: False = Off (system cursor only)
        self._pulse_pos: tuple[float, float] | None = None
        self._skin: CursorSkin | None = None
        self._skin_key: tuple[int, int] | None = None
        self._skin_missing_logged = False
        self._ai_pulse_pos: tuple[float, float] = (0.0, 0.0)
        self._intensity = 0.85
        self._button_down: set[int] = set()
        self._caption: _Caption | None = None
        self._stack: list[_Caption] = []
        self._bar_pos: tuple[float, float] | None = None  # smoothed cursor bar anchor
        self._drawings: list[_Drawing] = []
        self._points: list[_Point] = []
        self._hotkeys: dict[int, tuple[str, Callable[[], None]]] = {}
        self._hotkey_notes: list[str] = []
        self._error: str | None = None
        self._wins: dict[str, list[_Window]] = {"cursor": [], "caption": [], "draw": [], "point": []}
        self._font_cache: dict[tuple[int, str], Any] = {}
        self._wake = threading.Event()

    # ------------------------------------------------------------ public API
    def set_enabled(self, on: bool) -> None:
        self._cmd.put(("enabled", bool(on)))

    def set_follow(self, on: bool) -> None:
        self._cmd.put(("follow", bool(on)))

    def set_speed(self, speed: str) -> None:
        self._cmd.put(("speed", speed if speed in ("slow", "normal", "fast") else "normal"))

    def set_captions(self, on: bool) -> None:
        self._cmd.put(("captions", bool(on)))

    def set_working(self, on: bool) -> None:
        self._cmd.put(("working", bool(on)))

    def set_highlight(self, on: bool | str) -> None:
        """Cursor highlight: Off (default, real system cursor untouched) or Ring and dot."""
        if isinstance(on, str):
            on = on.strip().lower() in ("ring", "ring and dot", "ring_and_dot", "on", "true", "1")
        self._cmd.put(("highlight", bool(on)))

    def cleanup(self) -> None:
        """Force-clear transient visuals (pulses, captions) and hide the cursor window."""
        self._cmd.put(("cleanup", None))

    def set_intensity(self, value: float) -> None:
        """Overall overlay strength: 0.3 (subtle) to 1.0 (strong)."""
        try:
            v = max(0.3, min(1.0, float(value)))
        except (TypeError, ValueError):
            v = 0.85
        self._cmd.put(("intensity", v))

    def click_pulse(self, x: float, y: float, source: str = "ai") -> None:
        """Show a click pulse at a real click position (AI action or user click)."""
        self._cmd.put(("pulse", (float(x), float(y), source)))

    def show_caption(self, text: str, *, kind: str = "agent", ttl: float = 4.5, title: str | None = None) -> None:
        """Show a cursor-bar caption.

        `kind` selects the bar state: 'listening' (Blue bars), 'transcribing'
        (wraps to 3 lines then scrolls), 'thinking', 'acting', or the legacy
        'user' / 'agent' / 'status' / 'warning' kinds (transcribing / acting).
        """
        self._cmd.put(("caption", (text, kind, ttl, title)))

    def show_bar(self, state: str, text: str = "", *, ttl: float = 4.0) -> None:
        """Show one cursor-bar state: listening, transcribing, thinking or acting."""
        self.show_caption(text, kind=state, ttl=ttl)

    def clear_captions(self) -> None:
        self._cmd.put(("clear_captions", None))

    def draw(self, shape: dict[str, Any]) -> None:
        """Queue one drawing (processed on the render thread)."""
        self._cmd.put(("draw", shape))

    def clear_drawings(self, *, by_user: bool = False) -> None:
        self._cmd.put(("clear_drawings", by_user))

    def point_at(self, x: float, y: float, label: str = "", ttl: float = 2.5) -> None:
        self._cmd.put(("point", (x, y, label, ttl)))

    def withdraw_point(self) -> None:
        self._cmd.put(("withdraw_point", None))

    def set_hotkeys(self, bindings: dict[str, tuple[str, Callable[[], None]]]) -> None:
        """bindings: name -> (shortcut text, callback run on the overlay thread)."""
        self._cmd.put(("hotkeys", bindings))

    @property
    def hotkey_notes(self) -> list[str]:
        with self._lock:
            return list(self._hotkey_notes)

    @property
    def error(self) -> str | None:
        return self._error

    def start(self) -> "Overlay":
        if sys.platform != "win32":
            self._error = "the overlay runs on Windows only"
            return self
        if self._thread is None:
            self._thread = threading.Thread(target=self._run, name="opendive-overlay", daemon=True)
            self._thread.start()
            self._ready.wait(timeout=5.0)
        return self

    def stop(self) -> None:
        if self._thread and self._thread_id:
            _user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
            self._thread.join(timeout=2.0)
            self._thread = None

    # ----------------------------------------------------------- render loop
    def _mk_window(self, tag: str) -> _Window:
        ensure_dpi_aware()
        ex = WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE | WS_EX_TOPMOST
        hwnd = _user32.CreateWindowExW(
            ex, _CLASS_NAME, "Opendive overlay", WS_POPUP, 0, 0, 1, 1, None, None, _hinstance, None,
        )
        if not hwnd:
            raise OSError(ctypes.get_last_error(), "CreateWindowExW failed for the overlay")
        exclude_from_capture(int(hwnd))
        win = _Window(int(hwnd))
        self._wins[tag].append(win)
        return win

    def _hide(self, win: _Window) -> None:
        if win.visible:
            _user32.ShowWindow(wintypes.HWND(win.hwnd), SW_HIDE)
            win.visible = False
            win.last_pos = None
            win.last_sig = None

    def _show(self, win: _Window, image: Image.Image, x: int, y: int, sig: Any = None) -> None:
        if not win.visible:
            _user32.ShowWindow(wintypes.HWND(win.hwnd), SW_SHOWNOACTIVATE)
            win.visible = True
        win.gdi.upload(win.hwnd, image, x, y)
        win.last_pos = (x, y)
        win.last_sig = sig

    def _run(self) -> None:
        self._thread_id = int(_kernel32.GetCurrentThreadId())
        try:
            _register_overlay_class(self)
            self._cursor_win = self._mk_window("cursor")
            self._caption_win = self._mk_window("caption")
            self._point_win = self._mk_window("point")
            self._ready.set()
            self._loop()
        except _StopOverlay:
            pass
        except Exception as exc:  # pragma: no cover - only on a broken desktop
            self._error = f"overlay failed: {exc}"
            self._ready.set()
        finally:
            self._cleanup()

    def _cleanup(self) -> None:
        self._ripple_t = 0.0
        self._ai_pulse_t = 0.0
        self._caption = None
        self._stack.clear()
        for windows in self._wins.values():
            for win in windows:
                win.gdi.close()
                _user32.ShowWindow(wintypes.HWND(win.hwnd), SW_HIDE)
        for hk_id in list(self._hotkeys):
            _user32.UnregisterHotKey(None, hk_id)

    def _pump(self) -> None:
        msg = wintypes.MSG()
        while _user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
            if msg.message == WM_QUIT:
                raise _StopOverlay()
            if msg.message == WM_HOTKEY:
                entry = self._hotkeys.get(int(msg.wParam))
                if entry:
                    try:
                        entry[1]()
                    except Exception:
                        pass
            else:
                _user32.TranslateMessage(ctypes.byref(msg))
                _user32.DispatchMessageW(ctypes.byref(msg))

    def _loop(self) -> None:
        ensure_dpi_aware()
        last = time.monotonic()
        next_draw = 0.0
        while True:
            self._drain_commands()
            self._pump()
            now = time.monotonic()
            dt = min(0.1, now - last)
            last = now
            if now >= next_draw:
                self._render(now, dt)
                active = (
                    self._highlight or self._working or self._caption is not None or bool(self._stack)
                    or bool(self._points) or bool(self._drawings)
                    or pulse_strength(now, self._ripple_t) > 0 or pulse_strength(now, self._ai_pulse_t) > 0
                )
                next_draw = now + (1 / 60.0 if (self._enabled and active) else 1 / 8.0)
            time.sleep(0.004)

    def _drain_commands(self) -> None:
        while True:
            try:
                kind, payload = self._cmd.get_nowait()
            except queue.Empty:
                return
            try:
                self._handle_command(kind, payload)
            except Exception as exc:
                self._error = f"overlay command {kind}: {exc}"
                self._reset_transient()

    def _reset_transient(self) -> None:
        """Remove pulses and transient visuals from the overlay (used on timeout, errors and stop)."""
        self._ripple_t = 0.0
        self._ai_pulse_t = 0.0
        self._pulse_pos = None
        self._caption = None
        self._stack.clear()
        win = getattr(self, "_cursor_win", None)
        if win is not None:
            self._hide(win)
        cap = getattr(self, "_caption_win", None)
        if cap is not None:
            self._hide(cap)

    def _handle_command(self, kind: str, payload: Any) -> None:
        if kind == "enabled":
            self._enabled = payload
            if not payload:
                self._hide(self._cursor_win)
                self._hide(self._caption_win)
                self._hide(self._point_win)
                for win in self._wins["draw"]:
                    self._hide(win)
        elif kind == "follow":
            self._follow = payload
        elif kind == "speed":
            self._speed = payload
        elif kind == "captions":
            self._captions_on = payload
            if not payload:
                self._caption = None
                self._stack.clear()
        elif kind == "working":
            self._working = payload
        elif kind == "highlight":
            self._highlight = bool(payload)
            if not self._highlight:
                self._ripple_t = 0.0
                self._ai_pulse_t = 0.0
                if getattr(self, "_cursor_win", None) is not None:
                    self._hide(self._cursor_win)
        elif kind == "cleanup":
            self._reset_transient()
        elif kind == "intensity":
            self._intensity = payload
        elif kind == "pulse":
            x, y, source = payload
            now = time.monotonic()
            if source == "user":
                self._ripple_t = now
            else:
                self._ai_pulse_t = now
                self._ai_pulse_pos = (x, y)
            self._pulse_pos = (x, y)
        elif kind == "caption":
            text, style, ttl, title = payload
            text = str(text or "").strip()
            if not text:
                return
            colors = {"user": ACCENT_USER, "warning": ACCENT_WARN, "status": ACCENT, "agent": ACCENT}
            titles = {"user": "You", "warning": "Opendive", "status": "Opendive", "agent": "Opendive"}
            states = {
                "listening": "listening", "transcribing": "transcribing", "thinking": "thinking",
                "acting": "acting", "user": "transcribing", "agent": "transcribing",
                "status": "acting", "warning": "thinking",
            }
            state = states.get(style, "acting")
            default_text = {"listening": "Listening…", "thinking": "Thinking…", "acting": "Working…"}.get(state, "")
            if not text:
                text = default_text
            cap = _Caption(title or titles.get(style, "Opendive"), text, colors.get(style, ACCENT),
                           time.monotonic(), ttl, kind=style, state=state)
            if style in ("user", "agent"):
                self._stack = [c for c in self._stack if c.title != cap.title][-1:] + [cap]
                self._caption = None
            else:
                self._caption = cap
        elif kind == "clear_captions":
            self._caption = None
            self._stack.clear()
        elif kind == "draw":
            self._add_drawing(payload)
        elif kind == "clear_drawings":
            self._drawings.clear()
        elif kind == "point":
            x, y, label, ttl = payload
            self._points = [_Point(x, y, label, time.monotonic(), ttl)]
        elif kind == "withdraw_point":
            self._points.clear()
        elif kind == "hotkeys":
            for hk_id in list(self._hotkeys):
                _user32.UnregisterHotKey(None, hk_id)
            self._hotkeys.clear()
            notes: list[str] = []
            from .shortcuts import parse_shortcut

            next_id = 1
            for name, (text, callback) in (payload or {}).items():
                if not text:
                    continue
                try:
                    mods, vk = parse_shortcut(text)
                except ValueError as exc:
                    notes.append(f"{name}: {exc}")
                    continue
                if _user32.RegisterHotKey(None, next_id, mods | 0x4000, vk):  # MOD_NOREPEAT
                    self._hotkeys[next_id] = (name, callback)
                    next_id += 1
                else:
                    notes.append(f"{name}: {text} is already used by another app")
            with self._lock:
                self._hotkey_notes = notes

    # ------------------------------------------------------------- rendering
    def _render(self, now: float, dt: float) -> None:
        pt = wintypes.POINT()
        _user32.GetCursorPos(ctypes.byref(pt))
        target = (float(pt.x), float(pt.y))
        if not self._cursor_seen:
            self._cursor = target
            self._cursor_seen = True
        tau = {"slow": 0.16, "normal": 0.07, "fast": 0.028}.get(self._speed, 0.07)
        alpha = 1.0 - math.exp(-dt / tau)
        if not self._working:
            alpha = max(alpha, 0.35)  # idle follow stays close to the real pointer
        cx = self._cursor[0] + (target[0] - self._cursor[0]) * alpha
        cy = self._cursor[1] + (target[1] - self._cursor[1]) * alpha
        self._cursor = (cx, cy)
        # Click ripples from the real mouse buttons (user input).
        for vk, key in ((VK_LBUTTON, 1), (VK_RBUTTON, 2)):
            down = bool(_user32.GetAsyncKeyState(vk) & 0x8000)
            if down and key not in self._button_down:
                if self._highlight:
                    self._ripple_t = now
                self._ai_pulse_pos = target
            if down:
                self._button_down.add(key)
            else:
                self._button_down.discard(key)
        if not self._enabled:
            self._render_cursor(now)
            return
        self._render_cursor(now)
        self._render_caption(now, dt)
        self._render_drawings(now)
        self._render_point(now)

    def _dpi(self) -> int:
        try:
            getter = getattr(_user32, "GetDpiForSystem", None)
            if getter is not None:
                getter.restype = ctypes.c_uint
                dpi = int(getter())
                if dpi >= 96:
                    return dpi
        except Exception:
            pass
        try:
            gdi32 = ctypes.WinDLL("gdi32")
            dc = _user32.GetDC(None)
            dpi = int(gdi32.GetDeviceCaps(dc, 88))  # LOGPIXELSX
            _user32.ReleaseDC(None, dc)
            if dpi >= 96:
                return dpi
        except Exception:
            pass
        return 96

    def _ensure_skin(self) -> CursorSkin | None:
        """Load assets/opendive-cursor.cur at the DPI-scaled size."""
        dpi = self._dpi()
        target = max(8, min(128, int(round(32 * dpi / 96.0))))
        key = (dpi, target)
        if self._skin is not None and self._skin_key == key:
            return self._skin
        skin = default_cursor_skin(target)
        self._skin = skin
        self._skin_key = key
        if skin is None and not self._skin_missing_logged:
            self._skin_missing_logged = True
            # Fallback to the drawn ring when the skin file is absent.
        return skin

    def _render_cursor(self, now: float) -> None:
        # Default: the real system cursor only; the overlay draws nothing.
        if not self._highlight:
            if getattr(self, "_cursor_win", None) is not None and self._cursor_win.visible:
                self._hide(self._cursor_win)
            return
        if not (self._follow or self._working):
            self._hide(self._cursor_win)
            return
        # Hard timeout: pulses are cleared once they reach 600 ms, always.
        if self._ripple_t and now - self._ripple_t >= PULSE_MAX_S:
            self._ripple_t = 0.0
        if self._ai_pulse_t and now - self._ai_pulse_t >= PULSE_MAX_S:
            self._ai_pulse_t = 0.0
        age_u = now - self._ripple_t if self._ripple_t else 0.0
        user_ripple = (1.0 - age_u / RING_PULSE_S) if self._ripple_t and 0.0 <= age_u < RING_PULSE_S else 0.0
        age_a = now - self._ai_pulse_t if self._ai_pulse_t else 0.0
        ai_ripple = (1.0 - age_a / AI_PULSE_S) if self._ai_pulse_t and 0.0 <= age_a < AI_PULSE_S else 0.0
        ripple = max(user_ripple, ai_ripple)
        # Blue ring and dot (the only accent); cloud for the user's own click pulse.
        color = ACCENT_USER if (user_ripple > ai_ripple and not self._working) else ACCENT
        base = 1.0 if self._working else 0.72
        intensity = max(0.15, min(1.0, base * self._intensity))
        size = 104
        sig = (color, round(intensity, 2), round(ripple, 1))
        x = int(round(self._cursor[0] - size / 2))
        y = int(round(self._cursor[1] - size / 2))
        if self._cursor_win.visible and self._cursor_win.last_sig == sig and self._cursor_win.last_pos == (x, y):
            return
        image = _ring_image(size, color, intensity, ripple)
        self._show(self._cursor_win, image, x, y, sig)

    def _render_caption(self, now: float, dt: float = 0.016) -> None:
        if self._caption and now - self._caption.created > self._caption.ttl:
            self._caption = None
        self._stack = [c for c in self._stack if now - c.created <= c.ttl]
        caps = [c for c in [self._caption, *self._stack] if c is not None]
        if not caps or not self._captions_on:
            self._hide(self._caption_win)
            self._bar_pos = None
            return
        # One capsule shows the newest caption (the cursor bar).
        newest_cap = max(caps, key=lambda c: c.created)
        img, ox, oy = self._caption_image([newest_cap], now)
        newest = max(c.created + c.ttl for c in caps)
        remaining = newest - now
        age_newest = max(0.0, now - newest_cap.created)
        fade_in = min(1.0, age_newest / BUBBLE_FADE_IN_S)
        fade_out = min(1.0, remaining / BUBBLE_FADE_OUT_S) if remaining < BUBBLE_FADE_OUT_S else 1.0
        fade = max(0.0, min(fade_in, fade_out))
        # Pop entrance: scale .88 -> 1, blur 6 -> 0, opacity 0 -> 1.
        pop = min(1.0, age_newest / 0.45)
        if pop < 1.0 and fade >= 0.99:
            img = _bar_pop(img, pop)
        if fade < 1.0:
            img = img.copy()
            a = img.getchannel("A").point(lambda v: int(v * fade))
            img.putalpha(a)
        # Smoothed ~120 ms follow of the pointer for the bar anchor.
        cx, cy = self._cursor
        if self._bar_pos is None:
            self._bar_pos = (cx, cy)
        tau = max(0.02, CURSOR_BAR_LAG_MS / 1000.0)
        k = 1.0 - math.exp(-max(0.0, dt) / tau)
        bx = self._bar_pos[0] + (cx - self._bar_pos[0]) * k
        by = self._bar_pos[1] + (cy - self._bar_pos[1]) * k
        self._bar_pos = (bx, by)
        # 18 px below the pointer; flip above near the bottom edge, clamp at the sides.
        vw = _user32.GetSystemMetrics(78) or 1920
        vh = _user32.GetSystemMetrics(79) or 1080
        vx = _user32.GetSystemMetrics(76)
        vy = _user32.GetSystemMetrics(77)
        x = int(round(bx - img.width / 2))
        y = int(round(by + CAPTION_OFFSET_Y))
        if y + img.height > vy + vh - 8:
            y = int(round(by - img.height - CAPTION_OFFSET_Y))
        if x < vx + 8:
            x = vx + 8
        if x + img.width > vx + vw - 8:
            x = vx + vw - 8 - img.width
        x = max(vx + 8, x)
        y = max(vy + 8, y)
        sig = (newest_cap.title, newest_cap.text, newest_cap.kind, round(fade, 2), round(pop, 2),
               round(bx, 1), round(by, 1))
        if self._caption_win.visible and self._caption_win.last_sig == sig and self._caption_win.last_pos == (x, y):
            return
        self._show(self._caption_win, img, x, y, sig)

    def _caption_image(self, caps: list[_Caption], now: float | None = None) -> tuple[Image.Image, int, int]:
        """Render the cursor bar capsule (v2.5): Black, Cloud 10% ring, 13 px Inter.

        States: listening (Blue bars), transcribing (wraps to 3 lines, then
        scrolls), thinking (pulsing Blue dot), acting (Blue caret).
        """
        s = 2  # supersample for smooth corners and text
        cap = caps[-1] if caps else _Caption("Opendive", "", ACCENT, 0.0, 0.0)
        state = cap.state or "acting"
        text = str(cap.text or "").strip()
        if state == "listening" and not text:
            text = "Listening…"
        if state == "thinking" and not text:
            text = "Thinking…"
        if state == "acting" and not text:
            text = "Working…"
        phase = 0.0 if now is None else max(0.0, now - cap.created)
        measure = ImageDraw.Draw(Image.new("RGBA", (8, 8)))
        body_font = self._get_font(CURSOR_BAR_FONT * s, "medium")
        pad_x = 14 * s
        pad_y = 9 * s
        max_w = CURSOR_BAR_MAX_W * s
        line_h = int(round(18 * s))
        icon_gap = 9 * s
        # Left accessory: bars (listening) / dot (thinking) / caret (acting) / none (transcribing).
        has_icon = state in ("listening", "thinking", "acting")
        icon_w = (5 * 3 + 4 * 3) * s if state == "listening" else (10 * s if has_icon else 0)
        avail = max_w - 2 * pad_x - (icon_w + icon_gap if has_icon else 0)
        max_lines = CURSOR_BAR_MAX_LINES
        lines = _wrap(measure, text, body_font, avail, max_lines=64) if text else []
        widest = max((int(measure.textlength(t, font=body_font)) for t in lines), default=0)
        content_w = widest + (icon_w + icon_gap if has_icon else 0)
        W = int(max((112 if state != "listening" else 132) * s, min(max_w, content_w + 2 * pad_x)))
        if state == "listening" and lines:
            # Bars + short label; the bars alone carry the state.
            W = int(max(132 * s, min(max_w, widest + icon_w + icon_gap + 2 * pad_x)))
        shown_lines = min(len(lines), max_lines) if lines else 1
        H = int(pad_y * 2 + max(18 * s, max(18 * s, shown_lines * line_h)))
        if state == "listening":
            H = int(36 * s)
        img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        radius = RADIUS_CURSOR_BAR * s
        inset = 0.5
        box = (inset * s, inset * s, W - inset * s - 1, H - inset * s - 1)
        d.rounded_rectangle(box, radius=radius, fill=(*BLACK, 255), outline=(*CLOUD, 26), width=s)
        cy = H / 2.0
        x = pad_x
        if state == "listening":
            bars_w = (5 * 3 + 4 * 3) * s
            bx0 = x + 1.5 * s
            for i in range(5):
                wave = 0.5 + 0.5 * math.sin(2.0 * math.pi * (phase * 0.95 + i * 0.15))
                bh = 14 * s * (0.3 + 0.7 * wave)
                bx = bx0 + i * 6 * s
                d.rounded_rectangle((bx, cy - bh / 2, bx + 3 * s, cy + bh / 2), radius=2 * s, fill=(*BLUE, 255))
            x += bars_w + icon_gap
        elif state == "thinking":
            # Pulsing Blue dot (live indicator).
            pulse = 0.55 + 0.45 * (0.5 + 0.5 * math.sin(phase * 5.0))
            r = 4.0 * s
            dcx = x + r
            d.ellipse((dcx - r - 3 * s, cy - r - 3 * s, dcx + r + 3 * s, cy + r + 3 * s),
                      fill=(*BLUE, int(70 * pulse)))
            d.ellipse((dcx - r, cy - r, dcx + r, cy + r), fill=(*BLUE, 255))
            x += 10 * s + icon_gap
        elif state == "acting":
            # Blue caret block.
            d.rounded_rectangle((x, cy - 7 * s, x + 3 * s, cy + 7 * s), radius=1.5 * s, fill=(*BLUE, 255))
            x += 10 * s + icon_gap
        if lines:
            total_lines = len(lines)
            if total_lines <= max_lines:
                for i, line in enumerate(lines):
                    ly = pad_y + i * line_h
                    d.text((x, ly + (line_h - 13 * s) / 2 - 1 * s), line, font=body_font, fill=(*CLOUD, 255))
            else:
                # More than 3 lines: scroll the wrapped lines inside the 3-line window.
                visible_h = max_lines * line_h
                scroll_lines = total_lines - max_lines
                cycle_s = 1.5
                step = int(phase / cycle_s)
                frac = min(1.0, (phase - step * cycle_s) / 0.28)
                idx = (step % (scroll_lines + 1))
                idx = min(idx, scroll_lines)
                offset = (idx - (1.0 - frac if idx > 0 else 1.0) + (0.0 if idx == 0 else 0.0))
                if idx == 0:
                    offset = 0.0
                else:
                    offset = (idx - 1) + frac
                strip = Image.new("RGBA", (W, visible_h + line_h * 2), (0, 0, 0, 0))
                sd = ImageDraw.Draw(strip)
                start = max(0, int(math.floor(offset)))
                frac_px = int(round((offset - start) * line_h))
                for i in range(max_lines + 2):
                    li = start + i
                    if li >= total_lines:
                        break
                    ly = i * line_h - frac_px
                    sd.text((x, ly + (line_h - 13 * s) / 2 - 1 * s), lines[li], font=body_font, fill=(*CLOUD, 255))
                img.alpha_composite(strip.crop((0, pad_y, W, pad_y + visible_h)), (0, pad_y))
        out = img.resize((W // s, H // s), Image.LANCZOS)
        return out, 0, 0

    def _get_font(self, size: int, weight: str):
        key = (size, weight)
        if key not in self._font_cache:
            self._font_cache[key] = _font(size, weight)
        return self._font_cache[key]

    def _render_point(self, now: float) -> None:
        self._points = [p for p in self._points if now - p.created <= p.ttl]
        if not self._points:
            self._hide(self._point_win)
            return
        p = self._points[-1]
        age = now - p.created
        pulse = 0.5 + 0.5 * math.sin(age * 6.0)
        size = 84
        img = _ring_image(size, BLUE, 0.75 + 0.25 * pulse, 0.0)
        x = int(round(p.x - size / 2))
        y = int(round(p.y - size / 2))
        if p.label:
            img2, lx, ly = self._label_chip(p.label, BLUE)
            combined = Image.new("RGBA", (max(img.width, img2.width) + 8, img.height + img2.height + 6), (0, 0, 0, 0))
            combined.alpha_composite(img, ((combined.width - img.width) // 2, 0))
            combined.alpha_composite(img2, ((combined.width - img2.width) // 2, img.height + 4))
            img = combined
            x = int(round(p.x - img.width / 2))
            y = int(round(p.y - size / 2))
        self._show(self._point_win, img, x, y, None)

    def _label_chip(self, text: str, accent: tuple[int, int, int]) -> tuple[Image.Image, int, int]:
        s = 2
        font = self._get_font(14 * s, "semibold")
        measure = ImageDraw.Draw(Image.new("RGBA", (8, 8)))
        line = _wrap(measure, text, font, 260 * s, max_lines=2)
        tw = max(int(measure.textlength(t, font=font)) for t in line)
        padx, pady = 10 * s, 6 * s
        W = min(280 * s, tw + padx * 2)
        H = len(line) * int(18 * s) + pady * 2
        img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.rounded_rectangle((0, 0, W - s, H - s), radius=9 * s, fill=(*BLACK, 179), outline=(*CLOUD, 20), width=s)
        y = pady
        for t in line:
            d.text((padx, y), t, font=font, fill=(*INK, 255))
            y += int(18 * s)
        return img.resize((W // s, H // s), Image.LANCZOS), 0, 0

    def _add_drawing(self, shape: dict[str, Any]) -> None:
        ident = shape.get("id")
        if ident:
            self._drawings = [d for d in self._drawings if d.ident != ident]
        erase = shape.get("erase")
        if erase is not None:
            self._drawings = [d for d in self._drawings if d.ident != erase]
            return
        img, x, y = render_shape(shape)
        if img is None:
            return
        ttl = float(shape.get("ttl_ms") or 6000) / 1000.0
        keep = bool(shape.get("keep", False))
        self._drawings.append(_Drawing(ident, img, x, y, time.monotonic(), ttl if not keep else 1e9, keep))
        while len(self._drawings) > 24:
            # Oldest non-kept first.
            candidates = [d for d in self._drawings if not d.keep] or self._drawings
            self._drawings.remove(candidates[0])
        while len(self._wins["draw"]) < len(self._drawings):
            try:
                self._mk_window("draw")
            except Exception:
                break

    def _render_drawings(self, now: float) -> None:
        self._drawings = [d for d in self._drawings if d.keep or now - d.created <= d.ttl]
        wins = self._wins["draw"]
        for i, d in enumerate(self._drawings):
            if i >= len(wins):
                break
            win = wins[i]
            remaining = d.ttl - (now - d.created)
            fade = 1.0 if remaining > 0.6 else max(0.0, remaining / 0.6)
            img = d.image
            if fade < 1.0:
                img = d.image.copy()
                img.putalpha(d.image.getchannel("A").point(lambda v, f=fade: int(v * f)))
            sig = (id(d), round(fade, 1))
            if win.visible and win.last_sig == sig and win.last_pos == (d.x, d.y):
                continue
            self._show(win, img, d.x, d.y, sig)
        for win in wins[len(self._drawings):]:
            self._hide(win)


_CLASS_NAME = "OpendiveOverlayWindow"
_hinstance = None
if sys.platform == "win32":
    _hinstance = _kernel32.GetModuleHandleW(None)


# ------------------------------------------------------------- shape renderer
_COLORS = {
    "red": CLOUD, "orange": CLOUD, "yellow": CLOUD, "green": BLUE,
    "mint": CLOUD, "teal": BLUE, "cyan": BLUE, "blue": BLUE,
    "indigo": BLUE, "purple": CLOUD, "pink": CLOUD, "brown": CLOUD,
    "gray": over(BLACK, CLOUD, 0.56), "white": CLOUD, "black": BLACK,
}


def parse_color(value: Any, default: tuple[int, int, int] = ACCENT) -> tuple[int, int, int, int]:
    if not value:
        return (*default, 255)
    text = str(value).strip().lower()
    if text in _COLORS:
        return (*_COLORS[text], 255)
    if text.startswith("#") and len(text) in (7, 9):
        try:
            r, g, b = int(text[1:3], 16), int(text[3:5], 16), int(text[5:7], 16)
            a = int(text[7:9], 16) if len(text) == 9 else 255
            return (r, g, b, a)
        except ValueError:
            pass
    return (*default, 255)


def _arrow_head(d: ImageDraw.ImageDraw, x1: float, y1: float, x2: float, y2: float, color, width: int) -> None:
    ang = math.atan2(y2 - y1, x2 - x1)
    size = max(12, width * 4)
    left = (x2 - size * math.cos(ang - 0.45), y2 - size * math.sin(ang - 0.45))
    right = (x2 - size * math.cos(ang + 0.45), y2 - size * math.sin(ang + 0.45))
    d.polygon([(x2, y2), left, right], fill=color)


def render_shape(shape: dict[str, Any]) -> tuple[Image.Image | None, int, int]:
    """Render one drawing to an RGBA image positioned at screen (x, y)."""
    kind = str(shape.get("shape") or "").lower()
    color = parse_color(shape.get("color"))
    r, g, b, a = color
    width = int(shape.get("width") or 4)
    width = max(1, min(24, width))
    label = str(shape.get("label") or shape.get("text") or "")
    s = 3  # supersample
    pad = 26
    if kind in ("rect", "highlight", "box"):
        x, y, w, h = (float(shape.get(k, 0)) for k in ("x", "y", "w", "h"))
        if w <= 1 or h <= 1:
            return None, 0, 0
        fill_alpha = 60 if kind == "highlight" else 28
        W, H = int(w) + pad * 2, int(h) + pad * 2
        img = Image.new("RGBA", (W * s, H * s), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        box = (pad * s, pad * s, (pad + w) * s, (pad + h) * s)
        d.rounded_rectangle(box, radius=10 * s, fill=(r, g, b, fill_alpha if kind == "highlight" else 20), outline=(r, g, b, 235), width=width * s)
        if kind == "highlight":
            # translucent marker fill plus outline, like a highlighter box
            d.rounded_rectangle(box, radius=10 * s, fill=(r, g, b, fill_alpha))
            d.rounded_rectangle(box, radius=10 * s, outline=(r, g, b, 240), width=max(2, width // 2) * s)
        out = img.resize((W, H), Image.LANCZOS)
        _maybe_label(out, label, color, s)
        return out, int(x - pad), int(y - pad)
    if kind in ("circle", "ellipse"):
        if kind == "circle":
            x, y, rad = float(shape.get("x", 0)), float(shape.get("y", 0)), float(shape.get("r", 30))
            w = h = rad * 2
            x0, y0 = x - rad, y - rad
        else:
            x0, y0, w, h = (float(shape.get(k, 0)) for k in ("x", "y", "w", "h"))
        if w <= 1 or h <= 1:
            return None, 0, 0
        W, H = int(w) + pad * 2, int(h) + pad * 2
        img = Image.new("RGBA", (W * s, H * s), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.ellipse((pad * s, pad * s, (pad + w) * s, (pad + h) * s), outline=(r, g, b, 240), width=width * s, fill=(r, g, b, 22))
        out = img.resize((W, H), Image.LANCZOS)
        _maybe_label(out, label, color, s)
        return out, int(x0 - pad), int(y0 - pad)
    if kind == "line":
        x1, y1, x2, y2 = (float(shape.get(k, 0)) for k in ("x1", "y1", "x2", "y2"))
        return _line_arrow(x1, y1, x2, y2, color, width, arrow=False, label=label, curve=0.0, s=s, pad=pad)
    if kind == "arrow":
        x1, y1, x2, y2 = (float(shape.get(k, 0)) for k in ("x1", "y1", "x2", "y2"))
        curve = 0.0 if shape.get("straight") else 0.18
        return _line_arrow(x1, y1, x2, y2, color, width, arrow=True, label=label, curve=curve, s=s, pad=pad)
    if kind in ("stroke", "pen", "marker"):
        pts = shape.get("pts") or shape.get("points") or []
        if not pts:
            return None, 0, 0
        pts = [(float(p[0]), float(p[1])) for p in pts]
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        W, H = int(max(xs) - min(xs)) + pad * 2, int(max(ys) - min(ys)) + pad * 2
        img = Image.new("RGBA", (W * s, H * s), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        ox, oy = min(xs), min(ys)
        line = [((px - ox + pad) * s, (py - oy + pad) * s) for px, py in pts]
        lw = (width + (8 if kind == "marker" else 0)) * s
        d.line(line, fill=(r, g, b, 205 if kind == "marker" else 245), width=lw, joint="curve")
        out = img.resize((W, H), Image.LANCZOS)
        _maybe_label(out, label, color, s)
        return out, int(ox - pad), int(oy - pad)
    if kind in ("label", "text", "card", "answer"):
        x, y = float(shape.get("x", 0)), float(shape.get("y", 0))
        text = str(shape.get("text") or label or "").strip()
        if not text:
            return None, 0, 0
        return _text_card(text, color, kind, x, y)
    if kind == "step":
        x, y = float(shape.get("x", 0)), float(shape.get("y", 0))
        num = str(shape.get("n") or shape.get("step") or "1")
        return _step_badge(num, label, color, x, y)
    if kind == "erase":
        return None, 0, 0
    return None, 0, 0


def _maybe_label(img: Image.Image, label: str, color: tuple[int, int, int, int], s: int) -> None:
    if not label:
        return
    font = _font(14 * s, "semibold")
    measure = ImageDraw.Draw(Image.new("RGBA", (8, 8)))
    lines = _wrap(measure, label, font, 260 * s, max_lines=2)
    tw = max(int(measure.textlength(t, font=font)) for t in lines)
    lh = int(18 * s)
    w, h = tw + 18 * s, len(lines) * lh + 10 * s
    chip = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(chip)
    d.rounded_rectangle((0, 0, w - s, h - s), radius=8 * s, fill=(*SURFACE, 242), outline=(*color[:3], 200), width=s)
    yy = 5 * s
    for t in lines:
        d.text((9 * s, yy), t, font=font, fill=(*INK, 255))
        yy += lh
    chip = chip.resize((w // s, h // s), Image.LANCZOS)
    img.alpha_composite(chip, (max(0, (img.width - chip.width) // 2), 0))


def _line_arrow(x1, y1, x2, y2, color, width, *, arrow: bool, label: str, curve: float, s: int, pad: int):
    r, g, b, _a = color
    pts: list[tuple[float, float]] = []
    steps = 24
    if curve:
        mx, my = (x1 + x2) / 2, (y1 + y2) / 2
        dx, dy = x2 - x1, y2 - y1
        nx, ny = -dy, dx
        length = math.hypot(dx, dy) or 1.0
        cx, cy = mx + nx / length * length * curve, my + ny / length * length * curve
        for i in range(steps + 1):
            t = i / steps
            px = (1 - t) ** 2 * x1 + 2 * (1 - t) * t * cx + t ** 2 * x2
            py = (1 - t) ** 2 * y1 + 2 * (1 - t) * t * cy + t ** 2 * y2
            pts.append((px, py))
    else:
        for i in range(steps + 1):
            t = i / steps
            pts.append((x1 + (x2 - x1) * t, y1 + (y2 - y1) * t))
    minx = min(p[0] for p in pts) - pad - width * 3
    miny = min(p[1] for p in pts) - pad - width * 3
    maxx = max(p[0] for p in pts) + pad + width * 3
    maxy = max(p[1] for p in pts) + pad + width * 3
    W, H = int(maxx - minx), int(maxy - miny)
    img = Image.new("RGBA", (W * s, H * s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    sp = [((px - minx) * s, (py - miny) * s) for px, py in pts]
    d.line(sp, fill=(r, g, b, 245), width=width * s, joint="curve")
    if arrow:
        ex, ey = sp[-1]
        prev = sp[-2]
        _arrow_head(d, prev[0], prev[1], ex, ey, (r, g, b, 250), width * s)
    out = img.resize((W, H), Image.LANCZOS)
    _maybe_label(out, label, color, s)
    return out, int(minx), int(miny)


def _text_card(text: str, color, kind: str, x: float, y: float) -> tuple[Image.Image, int, int]:
    s = 2
    accent = color[:3]
    is_card = kind in ("card", "answer")
    body_px = 15 if is_card else 14
    font = _font(body_px * s, "regular")
    measure = ImageDraw.Draw(Image.new("RGBA", (8, 8)))
    max_w = (430 if kind == "answer" else 360) * s
    lines = _wrap(measure, text, font, max_w, max_lines=18 if kind == "answer" else 8)
    tw = max(int(measure.textlength(t, font=font)) for t in lines)
    lh = int(body_px * 1.42 * s)
    padx, pady = (14 if is_card else 6) * s, (11 if is_card else 5) * s
    W = min(max_w, tw) + padx * 2 + 4 * s
    H = len(lines) * lh + pady * 2 + (0 if is_card else 0)
    if not is_card:
        img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        yy = pady
        for t in lines:
            # Halo makes text readable over any background.
            for dx, dy in ((-2, 0), (2, 0), (0, -2), (0, 2), (0, 0)):
                d.text((padx + dx * s, yy + dy * s), t, font=font, fill=(*BLACK, 230))
            d.text((padx, yy), t, font=font, fill=(*accent, 255))
            yy += lh
        return img.resize((W // s, H // s), Image.LANCZOS), int(x - 6), int(y - 5)
    img = Image.new("RGBA", (W, H + 6 * s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((1 * s, 3 * s, W - s, H + 3 * s), radius=14 * s, fill=(0, 0, 0, 70))
    d.rounded_rectangle((0, 0, W - 2 * s, H), radius=14 * s, fill=(*BLACK, 179), outline=(*CLOUD, 20), width=s)
    # accent bar
    d.rounded_rectangle((0, 0, 4 * s, H), radius=2 * s, fill=(*BLUE, 235))
    yy = pady
    for t in lines:
        d.text((padx + 4 * s, yy), t, font=font, fill=(*CLOUD, 255))
        yy += lh
    return img.resize((W // s, (H + 6 * s) // s), Image.LANCZOS), int(x - 14), int(y - 11)


def _step_badge(num: str, label: str, color, x: float, y: float) -> tuple[Image.Image, int, int]:
    s = 3
    font = _font(16 * s, "bold")
    rad = 15
    measure = ImageDraw.Draw(Image.new("RGBA", (8, 8)))
    lw = int(measure.textlength(num, font=font) / s) + 10
    rad = max(15, lw // 2)
    W = rad * 2 + 2
    H = rad * 2 + 2
    if label:
        lfont = _font(14 * s, "semibold")
        ll = _wrap(measure, label, lfont, 240 * s, max_lines=2)
        lw2 = max(int(measure.textlength(t, font=lfont)) for t in ll) // s + 20
        W = max(W, rad * 2 + lw2 + 6)
        H = max(H, 28 + len(ll) * 18 + 6)
    img = Image.new("RGBA", (W * s, H * s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.ellipse((0, 0, (rad * 2 + 2) * s, (rad * 2 + 2) * s), fill=(*BLUE, 245), outline=(*CLOUD, 220), width=2 * s)
    tw = measure.textlength(num, font=font) / s
    d.text(((rad + 1) * s - tw * s / 2, (rad + 1) * s - 11 * s), num, font=font, fill=(*CLOUD, 255))
    if label:
        chip_w = int(measure.textlength(label, font=_font(14 * s, "semibold")) / s) + 22 if len(label) < 30 else 260
        lx = (rad * 2 + 8) * s
        lfont = _font(14 * s, "semibold")
        ll = _wrap(measure, label, lfont, 240 * s, max_lines=2)
        chip_h = len(ll) * 18 + 10
        d.rounded_rectangle((lx, rad * s - chip_h * s // 2 + s, lx + chip_w * s, rad * s + chip_h * s // 2 + s), radius=8 * s, fill=(*BLACK, 179), outline=(*CLOUD, 20), width=s)
        yy = rad * s - chip_h * s // 2 + 6 * s
        for t in ll:
            d.text((lx + 10 * s, yy), t, font=lfont, fill=(*INK, 255))
            yy += 18 * s
    return img.resize((W, H), Image.LANCZOS), int(x - rad - 1), int(y - rad - 1)


def _register_overlay_class(owner: "Overlay") -> None:
    """Register the overlay window class once, on the overlay thread."""
    if getattr(Overlay, "_class_ready", False):
        return
    ensure_dpi_aware()
    wndproc = _WNDPROC(lambda hwnd, msg, wp, lp: _user32.DefWindowProcW(hwnd, msg, wp, lp))

    class _WNDCLASSEXW(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.UINT),
            ("style", wintypes.UINT),
            ("lpfnWndProc", _WNDPROC),
            ("cbClsExtra", ctypes.c_int),
            ("cbWndExtra", ctypes.c_int),
            ("hInstance", wintypes.HINSTANCE),
            ("hIcon", wintypes.HICON),
            ("hCursor", wintypes.HANDLE),
            ("hbrBackground", wintypes.HBRUSH),
            ("lpszMenuName", wintypes.LPCWSTR),
            ("lpszClassName", wintypes.LPCWSTR),
            ("hIconSm", wintypes.HICON),
        ]

    _user32.RegisterClassExW.argtypes = [ctypes.POINTER(_WNDCLASSEXW)]
    _user32.RegisterClassExW.restype = wintypes.ATOM
    wc = _WNDCLASSEXW()
    wc.cbSize = ctypes.sizeof(_WNDCLASSEXW)
    wc.style = 0
    wc.lpfnWndProc = wndproc
    wc.hInstance = _hinstance
    wc.lpszClassName = _CLASS_NAME
    atom = _user32.RegisterClassExW(ctypes.byref(wc))
    if not atom and ctypes.get_last_error() not in (0, 1410):  # 1410: already registered
        raise OSError(ctypes.get_last_error(), "RegisterClassExW failed")
    owner._wndproc_ref = wndproc  # keep the callback alive
    Overlay._class_ready = True
