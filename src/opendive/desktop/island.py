"""Dynamic Island (v2.1): content-sized glass pill driven by one state machine.

States: idle, listening, thinking, speaking, acting, error. Engine state names
map onto these. The pill is translucent glass -- 70% black with a backdrop
blur when Windows accepts one, otherwise the glass body alone is the fallback.
Its size follows its content: text is measured, the pill morphs over 420 ms,
width stays between 120 and 520 px, long text wraps to at most two lines and
then marquees instead of being cut with an ellipsis.

One microphone glyph sits on the left; a small chevron on the right expands
or hides the details panel. An inline confirmation (Normal safety mode) is a
blue-outlined pill with a tap target "Yes"; it clears itself after 8 seconds
(treated as No). Max mode shows a small blue "MAX" tag. Animations run only
while a state is active; idle stops them completely.

The island window is excluded from screen capture (WDA_EXCLUDEFROMCAPTURE).
"""

from __future__ import annotations

import ctypes
import math
import queue
import sys
import threading
import time
from typing import Any, Callable

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

from .design_tokens import (ALPHA_BORDER, ALPHA_GLASS, ALPHA_TEXT_TERTIARY, BLACK, BLUE, CLOUD,
                            DUR_MORPH, GRAPHITE, PULSE_MAX_MS, over)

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
MONITOR_DEFAULTTONEAREST = 2

# The single v2.1 state machine.
IDLE = "idle"
LISTENING = "listening"
THINKING = "thinking"
SPEAKING = "speaking"
ACTING = "acting"
ERROR = "error"
ISLAND_STATES = (IDLE, LISTENING, THINKING, SPEAKING, ACTING, ERROR)

# Engine state -> island state.
STATE_MAP: dict[str, str] = {
    "idle": IDLE,
    "completed": IDLE,
    "listening": LISTENING,
    "speech": LISTENING,
    "transcribing": LISTENING,
    "interrupted": LISTENING,
    "reconnecting": LISTENING,
    "thinking": THINKING,
    "processing": THINKING,
    "speaking": SPEAKING,
    "executing": ACTING,
    "waiting": ACTING,
    "acting": ACTING,
    "error": ERROR,
}

STATE_LABELS = {
    IDLE: "Ready",
    LISTENING: "Listening",
    THINKING: "Thinking",
    SPEAKING: "Speaking",
    ACTING: "Working",
    ERROR: "Error",
}

# Per-engine labels kept for the compact subtitle.
ENGINE_LABELS = {
    "idle": "Ready",
    "listening": "Listening",
    "speech": "Hearing you",
    "transcribing": "Transcribing",
    "interrupted": "Interrupted",
    "reconnecting": "Reconnecting",
    "thinking": "Thinking",
    "executing": "Working",
    "waiting": "Working",
    "speaking": "Speaking",
    "completed": "Done",
    "error": "Error",
}

# Only opacity shades of the four brand colors.
INK = CLOUD
INK_DIM = over(BLACK, CLOUD, ALPHA_TEXT_TERTIARY)
ACCENT = BLUE
SURFACE = GRAPHITE
GLASS_BODY = BLACK
GLASS_ALPHA = int(round(ALPHA_GLASS * 255))
BORDER = (*CLOUD, int(round(ALPHA_BORDER * 255)))

STATE_COLORS: dict[str, tuple[int, int, int]] = {
    IDLE: INK_DIM,
    LISTENING: ACCENT,
    THINKING: ACCENT,
    SPEAKING: ACCENT,
    ACTING: ACCENT,
    ERROR: INK,
}

# Confirmation lifetime (Normal mode inline confirmation).
CONFIRM_TIMEOUT_S = 8.0

# Layout (logical pixels before DPI scaling).
MIN_WIDTH = 120
MAX_WIDTH = 520
HEIGHT = 46
TWO_LINE_HEIGHT = 62
EXPANDED_WIDTH = 372
EXPANDED_HEIGHT = 158
TEXT_X = 42
RIGHT_W = 38
MAX_TAG_W = 46
YES_W = 50
TEXT_MAX_W = MAX_WIDTH - TEXT_X - RIGHT_W
LINE_H = 17

# Backwards-compatible defaults.
DEFAULT_WIDTH = EXPANDED_WIDTH
DEFAULT_HEIGHT = HEIGHT


def map_engine_state(state: str) -> str:
    """Map an engine state name (or an island state) to an island state."""
    key = str(state or "idle")
    if key in ISLAND_STATES:
        return key
    return STATE_MAP.get(key, IDLE)


def is_animated(state: str) -> bool:
    """True when the pill needs continuous animation frames."""
    return map_engine_state(state) in ANIMATED_STATES


_FONTS = {
    "regular": ("C:/Windows/Fonts/segoeui.ttf", "DejaVuSans.ttf"),
    "semibold": ("C:/Windows/Fonts/seguisb.ttf", "DejaVuSans-Bold.ttf"),
    "bold": ("C:/Windows/Fonts/segoeuib.ttf", "DejaVuSans-Bold.ttf"),
}
_font_cache: dict[tuple[int, str], Any] = {}


def _font(size: int, weight: str = "regular"):
    key = (int(size), weight)
    hit = _font_cache.get(key)
    if hit is not None:
        return hit
    for name in _FONTS.get(weight, _FONTS["regular"]):
        try:
            f = ImageFont.truetype(name, int(size))
            _font_cache[key] = f
            return f
        except OSError:
            continue
    f = ImageFont.load_default()
    _font_cache[key] = f
    return f


def _wrap(draw: ImageDraw.ImageDraw, text: str, font, max_width: float, max_lines: int = 2) -> list[str]:
    """Wrap text into whole-word lines, never trimming the sentence."""
    words = str(text or "").split()
    if not words:
        return []
    lines: list[str] = []
    cur = ""
    for word in words:
        trial = word if not cur else cur + " " + word
        if draw.textlength(trial, font=font) <= max_width or not cur:
            if not cur and draw.textlength(word, font=font) > max_width:
                # Hard-split a single over-long word (URL, path).
                piece = ""
                for ch in word:
                    if piece and draw.textlength(piece + ch, font=font) > max_width:
                        lines.append(piece)
                        piece = ch
                    else:
                        piece += ch
                cur = piece
            else:
                cur = trial
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


def _confirm_text_limits() -> tuple[float, int]:
    return float(MAX_WIDTH - TEXT_X - YES_W - 30), 2


def measure_island(state: str, text: str = "", *, expanded: bool = False, confirm: str | None = None,
                   max_mode: bool = False) -> tuple[int, int]:
    """Content-fitted pill size between MIN_WIDTH and MAX_WIDTH."""
    if expanded:
        return EXPANDED_WIDTH, EXPANDED_HEIGHT
    six = map_engine_state(state)
    font = _font(13, "semibold")
    draw = ImageDraw.Draw(Image.new("RGBA", (4, 4)))
    tag = MAX_TAG_W if max_mode else 0
    if confirm:
        max_w, _ = _confirm_text_limits()
        lines = _wrap(draw, confirm, font, max_w - tag)
        if len(lines) <= 1:
            w = TEXT_X + (draw.textlength(lines[0], font=font) if lines else 60) + YES_W + 30 + tag
            h = HEIGHT
        elif len(lines) == 2:
            w = TEXT_X + max(draw.textlength(l, font=font) for l in lines) + YES_W + 30 + tag
            h = TWO_LINE_HEIGHT
        else:
            w, h = MAX_WIDTH, HEIGHT
        return int(min(MAX_WIDTH, max(MIN_WIDTH, math.ceil(w)))), h
    if six == IDLE:
        return MIN_WIDTH + tag, HEIGHT
    shown = str(text or "").strip() or STATE_LABELS[six]
    avail = TEXT_MAX_W - tag
    lines = _wrap(draw, shown, font, avail)
    if not lines:
        return MIN_WIDTH + tag, HEIGHT
    if len(lines) <= 2:
        w = TEXT_X + max(draw.textlength(l, font=font) for l in lines) + RIGHT_W + tag + 4
        h = HEIGHT if len(lines) == 1 else TWO_LINE_HEIGHT
    else:
        # Too long for two lines: one marquee line inside the widest pill.
        w = MAX_WIDTH
        h = HEIGHT
    return int(min(MAX_WIDTH, max(MIN_WIDTH, math.ceil(w)))), h


ANIMATED_STATES = frozenset({LISTENING, THINKING, SPEAKING})


# ------------------------------------------------------------------ drawing
def _draw_glyph(d: ImageDraw.ImageDraw, cx: int, cy: int, six: str, phase: float, s: int,
                color: tuple[int, int, int], level: float | None) -> None:
    if six == LISTENING:
        # ONE microphone glyph with soft audio bars following the input level.
        mx = cx - 5 * s
        d.rounded_rectangle((mx - 3 * s, cy - 9 * s, mx + 3 * s, cy + 1 * s), radius=3 * s, fill=(*color, 255))
        d.arc((mx - 6 * s, cy - 5 * s, mx + 6 * s, cy + 5 * s), 0, 180, fill=(*color, 255), width=max(1, int(1.6 * s)))
        d.line((mx, cy + 5 * s, mx, cy + 8 * s), fill=(*color, 255), width=max(1, int(1.6 * s)))
        for i in range(3):
            if level is None:
                amp = 0.25 + 0.55 * abs(math.sin(phase * 3.2 + i * 0.9))
            else:
                amp = max(0.12, min(1.0, float(level) * (0.7 + 0.3 * abs(math.sin(phase * 3.2 + i * 0.9)))))
            bh = (1.8 + 5.0 * amp) * s
            bx = cx + (4 + i * 4) * s
            d.line((bx, cy - bh, bx, cy + bh), fill=(*color, 210), width=max(1, int(1.6 * s)))
    elif six == THINKING:
        # Calm orbit: a ring with one slowly circling dot.
        r = 6.5 * s
        d.ellipse((cx - r, cy - r, cx + r, cy + r), outline=(*color, 80), width=max(1, int(1.5 * s)))
        ang = phase * 1.5
        px = cx + r * math.cos(ang)
        py = cy + r * math.sin(ang)
        pr = 2.4 * s
        d.ellipse((px - pr, py - pr, px + pr, py + pr), fill=(*color, 255))
    elif six == SPEAKING:
        # Gentle waveform.
        for i in range(4):
            amp = 0.25 + 0.6 * abs(math.sin(phase * 4.2 + i * 0.75))
            bh = (1.8 + 6.5 * amp) * s
            bx = cx + (-7 + i * 4.5) * s
            d.line((bx, cy - bh, bx, cy + bh), fill=(*color, 235), width=max(1, int(1.9 * s)))
    elif six == ACTING:
        r = 3.6 * s
        d.ellipse((cx - r - 3 * s, cy - r - 3 * s, cx + r + 3 * s, cy + r + 3 * s), fill=(*color, 34))
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(*color, 255))
    elif six == ERROR:
        # Warning triangle with "!" -- never red.
        pts = [(cx, cy - 9 * s), (cx + 9 * s, cy + 8 * s), (cx - 9 * s, cy + 8 * s)]
        d.polygon(pts, outline=(*color, 255), fill=(*color, 26))
        d.line(pts + [pts[0]], fill=(*color, 255), width=max(1, int(1.8 * s)), joint="curve")
        d.line((cx, cy - 3 * s, cx, cy + 2 * s), fill=(*color, 255), width=max(1, int(1.8 * s)))
        d.ellipse((cx - 1.2 * s, cy + 3.5 * s, cx + 1.2 * s, cy + 5.9 * s), fill=(*color, 255))
    else:  # idle: a small still dot
        r = 3.4 * s
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(*INK_DIM, 220))


def _draw_chevron(d: ImageDraw.ImageDraw, cx: int, cy: int, s: int, up: bool, hover: bool) -> None:
    if hover:
        r = 12 * s
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(*CLOUD, 18))
    if up:
        pts = [(cx - 5 * s, cy + 3 * s), (cx, cy - 2 * s), (cx + 5 * s, cy + 3 * s)]
    else:
        pts = [(cx - 5 * s, cy - 2 * s), (cx, cy + 3 * s), (cx + 5 * s, cy - 2 * s)]
    d.line(pts, fill=(*INK_DIM, 255), width=max(1, int(1.8 * s)), joint="curve")


def _draw_max_tag(d: ImageDraw.ImageDraw, x: int, cy: int, s: int) -> None:
    f = _font(10 * s, "semibold")
    tw = d.textlength("MAX", font=f)
    bw = tw + 12 * s
    d.rounded_rectangle((x, cy - 9 * s, x + bw, cy + 9 * s), radius=6 * s, fill=(*BLUE, 255))
    d.text((x + 6 * s, cy - 6 * s), "MAX", font=f, fill=(*CLOUD, 255))


def _draw_text_block(layer: Image.Image, d: ImageDraw.ImageDraw, text: str, font, x: int, cy: int, s: int,
                     max_w: float, phase: float, horizontal: bool = True) -> None:
    W, H = layer.size
    lines = _wrap(d, text, font, max_w)
    if not lines:
        return
    if len(lines) <= 2:
        total_h = len(lines) * LINE_H * s
        y = cy - total_h / 2 + 1 * s
        for i, line in enumerate(lines):
            d.text((x, y + i * LINE_H * s), line, font=font, fill=(*INK, 255))
        return
    # More than two lines: one marquee line scrolling instead of cutting words.
    full = " ".join(str(text).split())
    tw = d.textlength(full, font=font)
    gap = 48 * s
    span = tw + gap
    offset = (phase * 34 * s) % span
    strip = Image.new("RGBA", (int(max_w), int(20 * s)), (0, 0, 0, 0))
    sd = ImageDraw.Draw(strip)
    top = (20 * s - 16 * s) / 2
    sd.text((-offset, top), full, font=font, fill=(*INK, 255))
    sd.text((-offset + span, top), full, font=font, fill=(*INK, 255))
    layer.alpha_composite(strip, (int(x), int(cy - 10 * s)))


def build_island_image(
    state: str,
    text: str = "",
    phase: float = 0.0,
    *,
    width: int | None = None,
    height: int | None = None,
    expanded: bool = False,
    live: bool = False,
    confirm: str | None = None,
    max_mode: bool = False,
    engine_state: str | None = None,
    hover: str | None = None,
    pressed: str | None = None,
    level: float | None = None,
) -> Image.Image:
    """Render one island frame (RGBA) without any Win32 call."""
    six = map_engine_state(state)
    mw, mh = measure_island(six, text, expanded=expanded, confirm=confirm, max_mode=max_mode)
    W = int(width) if width else mw
    H = int(height) if height else mh
    s = 2
    Ws, Hs = W * s, H * s
    big = Image.new("RGBA", (Ws, Hs), (0, 0, 0, 0))

    confirm_on = bool(confirm) and six != ERROR
    radius = (22 if not expanded else 20) * s
    if H <= TWO_LINE_HEIGHT + 2:
        radius = (H // 2 - 2) * s
    radius = max(8 * s, min(radius, Ws // 2 - 2 * s))

    # Soft shadow behind the pill.
    shadow = Image.new("RGBA", (Ws, Hs), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow)
    sd.rounded_rectangle((6 * s, 7 * s, Ws - 6 * s, Hs - 5 * s), radius=radius, fill=(*BLACK, 150))
    shadow = shadow.filter(ImageFilter.GaussianBlur(4 * s))
    big.alpha_composite(shadow)

    # Translucent glass body (black 70%).
    d = ImageDraw.Draw(big)
    box = (2 * s, 2 * s, Ws - 2 * s - 1, Hs - 4 * s - 1)
    d.rounded_rectangle(box, radius=radius, fill=(*GLASS_BODY, GLASS_ALPHA))
    # Subtle top sheen + specular highlight via a mask so only the rounded body shows it.
    sheen = Image.new("RGBA", (Ws, Hs), (0, 0, 0, 0))
    sh = ImageDraw.Draw(sheen)
    sh.rounded_rectangle((4 * s, 3 * s, Ws - 4 * s, int(min(Hs - 6 * s, 22 * s))), radius=radius, fill=(*CLOUD, 10))
    mask = Image.new("L", (Ws, Hs), 0)
    ImageDraw.Draw(mask).rounded_rectangle(box, radius=radius, fill=255)
    big.paste(Image.alpha_composite(big, sheen), (0, 0), ImageChops.multiply(mask, sheen.getchannel("A")))
    d = ImageDraw.Draw(big)

    if expanded:
        _draw_expanded(big, d, six, text, W, H, s, phase, live, hover, pressed, max_mode, level)
    else:
        _draw_collapsed(big, d, six, text, W, H, s, phase, confirm, max_mode, hover, pressed, level)

    # Border on top: a blue outline for error and inline confirmation, else a faint cloud edge.
    d = ImageDraw.Draw(big)
    if six == ERROR or confirm_on:
        d.rounded_rectangle(box, radius=radius, outline=(*BLUE, 235), width=max(1, int(1.6 * s)))
    else:
        d.rounded_rectangle(box, radius=radius, outline=BORDER, width=max(1, s))
    return big.resize((W, H), Image.LANCZOS)


def _draw_collapsed(big: Image.Image, d: ImageDraw.ImageDraw, six: str, text: str, W: int, H: int, s: int,
                    phase: float, confirm: str | None, max_mode: bool, hover: str | None, pressed: str | None,
                    level: float | None) -> None:
    cy = (H // 2) * s
    color = STATE_COLORS[six]
    _draw_glyph(d, 25 * s, cy, six, phase, s, color, level)

    if confirm and six != ERROR:
        font = _font(13 * s, "semibold")
        yes_font = _font(12 * s, "semibold")
        yes_w = YES_W * s
        yes_x = W * s - 14 * s - yes_w
        max_w = yes_x - 36 * s - 10 * s
        _draw_text_block(big, d, confirm, font, TEXT_X * s, cy, s, max_w, phase)
        by0, by1 = cy - 13 * s, cy + 13 * s
        fill = (*BLUE, 255)
        if pressed == "yes":
            fill = (*over(BLUE, CLOUD, 0.14), 255)
        d.rounded_rectangle((yes_x, by0, yes_x + yes_w, by1), radius=8 * s, fill=fill)
        tw = d.textlength("Yes", font=yes_font)
        d.text((yes_x + (yes_w - tw) / 2, cy - 8 * s), "Yes", font=yes_font, fill=(*CLOUD, 255))
        return

    if six == IDLE:
        if max_mode:
            _draw_max_tag(d, 44 * s, cy, s)
        _draw_chevron(d, (W - 22) * s, cy, s, up=False, hover=hover == "toggle")
        return

    shown = str(text or "").strip() or STATE_LABELS[six]
    if six == ERROR:
        shown = str(text or "").strip() or "Something went wrong"
    font = _font(13 * s, "semibold")
    right = W * s - 38 * s
    tag_w = MAX_TAG_W * s if max_mode else 0
    if max_mode:
        _draw_max_tag(d, int(right - tag_w + 2 * s), cy, s)
    obj = Image.new("RGBA", (W * s, H * s), (0, 0, 0, 0))
    od = ImageDraw.Draw(obj)
    _draw_text_block(obj, od, shown, font, TEXT_X * s, cy, s, right - TEXT_X * s - tag_w - 6 * s, phase)
    big.alpha_composite(obj)
    _draw_chevron(d, (W - 22) * s, cy, s, up=False, hover=hover == "toggle")


def _detail_text(six: str, text: str, engine_state: str | None, max_mode: bool) -> str:
    if text:
        return text
    return {
        IDLE: "Opendive is ready. Give it a task from the app or with Talk.",
        LISTENING: "Listening to your voice…",
        THINKING: "Thinking about the next step…",
        SPEAKING: "Opendive is speaking…",
        ACTING: "Working on your screen…",
        ERROR: "Something went wrong. Open the app for details.",
    }.get(six, "")


def _draw_expanded(big: Image.Image, d: ImageDraw.ImageDraw, six: str, text: str, W: int, H: int, s: int,
                   phase: float, live: bool, hover: str | None, pressed: str | None, max_mode: bool,
                   level: float | None) -> None:
    cy = 21 * s
    color = STATE_COLORS[six]
    _draw_glyph(d, 25 * s, cy, six, phase, s, color, level)
    label = STATE_LABELS.get(six, "Ready")
    sub = str(text or "").strip()
    shown = f"{label} · {sub}" if sub and sub.lower() != label.lower() else label
    if six == ERROR and sub:
        shown = sub
    font = _font(13 * s, "semibold")
    right = W * s - 38 * s
    tag_w = MAX_TAG_W * s if max_mode else 0
    if max_mode:
        _draw_max_tag(d, int(right - tag_w + 2 * s), cy, s)
    obj = Image.new("RGBA", (W * s, H * s), (0, 0, 0, 0))
    _draw_text_block(obj, ImageDraw.Draw(obj), shown, font, TEXT_X * s, cy, s, right - TEXT_X * s - tag_w - 6 * s, 0.0)
    big.alpha_composite(obj)
    _draw_chevron(d, (W - 22) * s, cy, s, up=True, hover=hover == "toggle")
    d.line((16 * s, 46 * s, (W - 16) * s, 46 * s), fill=(*CLOUD, 20), width=s)
    sub_font = _font(12 * s, "regular")
    detail = _detail_text(six, text, None, max_mode)
    lines = _wrap(d, detail, sub_font, (W - 36) * s)[:2]
    for i, line in enumerate(lines):
        d.text((18 * s, (54 + i * 16) * s), line, font=sub_font, fill=(*INK_DIM, 255))
    btn_font = _font(12 * s, "semibold")
    bw, bh, gap, bx, by = 76, 32, 8, 16, 100
    items = (("live", "Mute" if live else "Live", True), ("talk", "Talk", False),
             ("stop", "Stop", False), ("open", "Open", False))
    for name, text_label, primary in items:
        if primary and live:
            fill = (*BLUE, 255)
            outline = (*BLUE, 255)
        else:
            fill = (*CLOUD, 22 if pressed == name else (14 if hover == name else 6))
            outline = (*BLUE, 200) if primary else (*CLOUD, 80)
        d.rounded_rectangle((bx * s, by * s, (bx + bw) * s, (by + bh) * s), radius=10 * s, fill=fill,
                            outline=outline, width=s)
        tw = d.textlength(text_label, font=btn_font)
        d.text(((bx + bw / 2) * s - tw / 2, (by + 8) * s), text_label, font=btn_font, fill=(*CLOUD, 255))
        bx += bw + gap
    d.text((18 * s, 140 * s), "Opendive stays ready while minimized to the island", font=_font(11 * s, "regular"),
           fill=(*INK_DIM, 220))


def enable_backdrop_blur(hwnd: int, tint: tuple[int, int, int, int] = (0, 0, 0, GLASS_ALPHA)) -> bool:
    """Ask Windows for an acrylic backdrop behind the pill.

    Tries SetWindowCompositionAttribute (ACCENT_ENABLE_ACRYLICBLURBEHIND) and
    falls back to DwmEnableBlurBehindWindow. Returns True when one was accepted;
    the caller keeps the translucent glass body either way. Never raises.
    """
    if sys.platform != "win32":
        return False
    try:
        user32 = ctypes.windll.user32
        a, r, g, b = tint
        gradient = ((a & 0xFF) << 24) | ((b & 0xFF) << 16) | ((g & 0xFF) << 8) | (r & 0xFF)

        class ACCENTPOLICY(ctypes.Structure):
            _fields_ = [("AccentState", ctypes.c_int), ("AccentFlags", ctypes.c_int),
                        ("GradientColor", ctypes.c_uint), ("AnimationId", ctypes.c_int)]

        class WINCOMPATTRDATA(ctypes.Structure):
            _fields_ = [("attribute", ctypes.c_int), ("data", ctypes.c_void_p), ("sizeOfData", ctypes.c_size_t)]

        policy = ACCENTPOLICY(4, 2, gradient, 0)
        data = WINCOMPATTRDATA(19, ctypes.cast(ctypes.pointer(policy), ctypes.c_void_p), ctypes.sizeof(policy))
        setter = getattr(user32, "SetWindowCompositionAttribute", None)
        if setter is not None:
            try:
                if setter(wintypes.HWND(hwnd), ctypes.byref(data)):
                    return True
            except Exception:
                pass

        class DWM_BLURBEHIND(ctypes.Structure):
            _fields_ = [("dwFlags", wintypes.DWORD), ("fEnable", wintypes.BOOL),
                        ("hRgnBlur", wintypes.HANDLE), ("fTransitionOnMaximized", wintypes.BOOL)]

        bb = DWM_BLURBEHIND(1 | 2, True, None, False)
        try:
            dwmapi = ctypes.windll.dwmapi
            return bool(dwmapi.DwmEnableBlurBehindWindow(wintypes.HWND(hwnd), ctypes.byref(bb)) == 0)
        except Exception:
            return False
    except Exception:
        return False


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

    class _MONITORINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT),
                    ("dwFlags", wintypes.DWORD)]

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
    _user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
    _user32.GetCursorPos.restype = wintypes.BOOL
    _user32.MonitorFromPoint.argtypes = [wintypes.POINT, wintypes.DWORD]
    _user32.MonitorFromPoint.restype = wintypes.HANDLE
    _user32.GetMonitorInfoW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_MONITORINFO)]
    _user32.GetMonitorInfoW.restype = wintypes.BOOL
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


def _active_monitor_rect() -> tuple[int, int, int, int]:
    """(left, top, width, height) of the screen with the pointer, else primary."""
    if sys.platform == "win32":
        try:
            pt = wintypes.POINT()
            if _user32.GetCursorPos(ctypes.byref(pt)):
                mon = _user32.MonitorFromPoint(pt, MONITOR_DEFAULTTONEAREST)
                if mon:
                    info = _MONITORINFO()
                    info.cbSize = ctypes.sizeof(_MONITORINFO)
                    if _user32.GetMonitorInfoW(mon, ctypes.byref(info)):
                        rc = info.rcMonitor
                        return int(rc.left), int(rc.top), int(rc.right - rc.left), int(rc.bottom - rc.top)
        except Exception:
            pass
    w = _user32.GetSystemMetrics(0) or 1920 if sys.platform == "win32" else 1920
    h = _user32.GetSystemMetrics(1) or 1080 if sys.platform == "win32" else 1080
    return 0, 0, w, h


class Island:
    """Top-center content-sized glass pill with six states."""

    MIN_WIDTH = MIN_WIDTH
    MAX_WIDTH = MAX_WIDTH
    WIDTH = EXPANDED_WIDTH
    HEIGHT = HEIGHT
    TWO_LINE_HEIGHT = TWO_LINE_HEIGHT
    EXPANDED_HEIGHT = EXPANDED_HEIGHT
    MORPH_S = DUR_MORPH / 1000.0
    FRAME_S = 0.033

    def __init__(self, on_talk: Callable[[], None] | None = None, on_stop: Callable[[], None] | None = None,
                 on_open: Callable[[], None] | None = None, on_live: Callable[[], None] | None = None,
                 on_confirm: Callable[[bool], None] | None = None) -> None:
        self.on_talk = on_talk or (lambda: None)
        self.on_stop = on_stop or (lambda: None)
        self.on_open = on_open or (lambda: None)
        self.on_live = on_live or (lambda: None)
        self.on_confirm = on_confirm or (lambda ok: None)
        self._live = False
        self._cmd: queue.Queue[tuple[str, Any]] = queue.Queue()
        self._thread: threading.Thread | None = None
        self._thread_id: int | None = None
        self._ready = threading.Event()
        self._state = "idle"
        self._six = IDLE
        self._text = ""
        self._visible = True
        self._expanded = False
        self._hover: str | None = None
        self._pressed: str | None = None
        self._confirm: str | None = None
        self._confirm_deadline: float | None = None
        self._confirm_forced_state = False
        self._max = False
        self._level: float | None = None
        self._error: str | None = None
        self._blur = False
        self._hwnd: int | None = None
        self._gdi: _Gdi | None = None
        self._regions: list[tuple[str, int, int, int, int]] = []
        self._wndproc_ref = None
        self._dirty = True
        self._last_image: Image.Image | None = None
        self._last_pos: tuple[int, int] | None = None
        self._last_size: tuple[int, int] | None = None
        target_w, target_h = self._measure()
        self._cur_w = float(target_w)
        self._cur_h = float(target_h)
        self._from_w = self._cur_w
        self._from_h = self._cur_h
        self._morph_t0 = 0.0
        self._last_frame = 0.0
        self._phase0 = time.monotonic()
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
        if state not in STATE_MAP and state not in ISLAND_STATES:
            state = "idle"
        self._cmd.put(("state", (state, text)))

    def set_visible(self, on: bool) -> None:
        self._cmd.put(("visible", bool(on)))

    def set_expanded(self, on: bool) -> None:
        self._cmd.put(("expanded", bool(on)))

    def set_live(self, on: bool) -> None:
        """Show the Live Voice Mode microphone as on (Mute) or off (Live)."""
        self._cmd.put(("live", bool(on)))

    def set_max(self, on: bool) -> None:
        """Show the small blue MAX tag while Max safety mode is active."""
        self._cmd.put(("max", bool(on)))

    def set_level(self, level: float | None) -> None:
        """Real microphone input level (0..1) for the listening bars."""
        self._cmd.put(("level", None if level is None else max(0.0, min(1.0, float(level)))))

    def set_confirm(self, question: str | None, timeout: float | None = CONFIRM_TIMEOUT_S) -> None:
        """Show a small inline confirmation; None clears it. Timeout counts as No."""
        self._cmd.put(("confirm", (question, timeout)))

    def set_approval(self, status: str | None, summary: str | None = None, phrase: str | None = None,
                     route: str | None = None) -> None:
        """Compatibility shim: pending shows an inline confirmation; others clear it."""
        st = str(status or "").lower()
        if st == "pending":
            self.set_confirm(str(summary or phrase or "Continue?"))
        else:
            self.set_confirm(None)

    @property
    def error(self) -> str | None:
        return self._error

    @property
    def six_state(self) -> str:
        return self._six

    def _measure(self) -> tuple[int, int]:
        return measure_island(self._six, self._text, expanded=self._expanded, confirm=self._confirm,
                              max_mode=self._max)

    def target_size(self) -> tuple[int, int]:
        return self._measure()

    def status(self) -> dict[str, Any]:
        return {
            "running": self._thread is not None and self._thread.is_alive(),
            "visible": self._visible,
            "expanded": self._expanded,
            "state": self._state,
            "six_state": self._six,
            "animated": self._six in ANIMATED_STATES,
            "text": self._text,
            "live": self._live,
            "confirm": self._confirm,
            "max": self._max,
            "blur": self._blur,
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
            tw, th = self.target_size()
            hwnd = _user32.CreateWindowExW(ex, _CLASS_NAME, "Opendive Island", WS_POPUP, 0, 0, tw, th,
                                           None, None, _hinstance, None)
            if not hwnd:
                raise OSError(ctypes.get_last_error(), "CreateWindowExW failed for the island")
            self._hwnd = int(hwnd)
            self._gdi = _Gdi()
            try:
                from .capture_exclude import exclude_from_capture
                exclude_from_capture(self._hwnd)
            except Exception:
                pass
            # Real backdrop blur when Windows accepts it; otherwise the
            # translucent glass body (black 70%) is the fallback.
            self._blur = enable_backdrop_blur(self._hwnd)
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

    def _snapshot(self) -> tuple[int, int]:
        return self._measure()

    def _apply(self, kind: str, payload: Any) -> None:
        before = self._measure()
        if kind == "state":
            state, text = payload
            if state not in STATE_MAP and state not in ISLAND_STATES:
                state = "idle"
            mapped = map_engine_state(state)
            new_text = str(text or "")
            if mapped != self._six or new_text != self._text or state != self._state:
                self._confirm_forced_state = False
                self._state = state
                self._six = mapped
                self._text = new_text
                self._dirty = True
        elif kind == "visible":
            if bool(payload) != self._visible:
                self._visible = bool(payload)
                if not self._visible and self._hwnd:
                    _user32.ShowWindow(wintypes.HWND(self._hwnd), SW_HIDE)
                self._dirty = True
        elif kind == "expanded":
            if bool(payload) != self._expanded:
                self._expanded = bool(payload)
                self._dirty = True
        elif kind == "live":
            if bool(payload) != self._live:
                self._live = bool(payload)
                self._dirty = True
        elif kind == "max":
            if bool(payload) != self._max:
                self._max = bool(payload)
                self._dirty = True
        elif kind == "level":
            lvl = payload
            if lvl != self._level:
                self._level = lvl
                if self._six == LISTENING:
                    self._dirty = True
        elif kind == "confirm":
            question, timeout = payload
            q = str(question).strip() if question else None
            if q != self._confirm:
                self._confirm = q or None
                if self._confirm:
                    self._confirm_deadline = time.monotonic() + (float(timeout) if timeout is not None else CONFIRM_TIMEOUT_S)
                    # An inline confirmation is an active prompt, not idle.
                    if self._six == IDLE:
                        self._state = ACTING
                        self._six = ACTING
                        self._confirm_forced_state = True
                else:
                    self._confirm_deadline = None
                    if self._confirm_forced_state:
                        self._confirm_forced_state = False
                        if self._state == ACTING and self._six == ACTING:
                            self._state = "idle"
                            self._six = IDLE
                self._dirty = True
        if self._measure() != before:
            self._start_morph()

    def _start_morph(self) -> None:
        self._from_w, self._from_h = self._cur_w, self._cur_h
        self._morph_t0 = time.monotonic()
        self._dirty = True

    def _drain(self) -> None:
        while True:
            try:
                kind, payload = self._cmd.get_nowait()
            except queue.Empty:
                return
            self._apply(kind, payload)

    def _expire_confirm(self, now: float) -> None:
        if self._confirm and self._confirm_deadline is not None and now >= self._confirm_deadline:
            self._confirm = None
            self._confirm_deadline = None
            if self._confirm_forced_state:
                self._confirm_forced_state = False
                if self._six == ACTING and self._state == ACTING:
                    self._six = IDLE
                    self._state = "idle"
            self._dirty = True
            self._start_morph()
            self._safe(lambda: self.on_confirm(False))

    def _morphing(self, now: float | None = None) -> bool:
        now = time.monotonic() if now is None else now
        return self._morph_progress(now) < 1.0

    def _morph_progress(self, now: float) -> float:
        if self._morph_t0 <= 0:
            return 1.0
        t = (now - self._morph_t0) / self.MORPH_S
        if t >= 1.0:
            return 1.0
        # Ease-out cubic bezier (0.32, 0.72, 0, 1) approximation.
        return 1.0 - (1.0 - max(0.0, t)) ** 3

    def _needs_animation(self) -> bool:
        return self._six in ANIMATED_STATES

    def _marquee(self) -> bool:
        img = self._last_image
        return False if img is None else self._last_pos is not None and False

    def _loop(self) -> None:
        ensure_dpi_aware()
        last = 0.0
        while True:
            now = time.monotonic()
            self._expire_confirm(now)
            # Idle and still: sleep on the command queue instead of polling
            # frames; the render loop only wakes for a command or a click.
            if not self._needs_animation() and not self._morphing(now) and not self._dirty and not self._confirm:
                try:
                    kind, payload = self._cmd.get(timeout=0.06)
                    self._apply(kind, payload)
                    self._drain()
                except queue.Empty:
                    pass
            else:
                self._drain()
            msg = wintypes.MSG()
            while _user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
                if msg.message == WM_QUIT:
                    return
                _user32.TranslateMessage(ctypes.byref(msg))
                _user32.DispatchMessageW(ctypes.byref(msg))
            now = time.monotonic()
            self._expire_confirm(now)
            animating = self._needs_animation() or self._morphing(now)
            if self._dirty or animating:
                if self._dirty or now - last >= self.FRAME_S:
                    self._render(now)
                    last = now
            if animating:
                time.sleep(0.008)

    def _click(self, hit: str) -> None:
        if hit == "talk":
            self._safe(self.on_talk)
        elif hit == "stop":
            self._safe(self.on_stop)
        elif hit == "open":
            self._safe(self.on_open)
        elif hit == "live":
            self._safe(self.on_live)
        elif hit == "yes":
            q = self._confirm
            self._cmd.put(("confirm", (None, None)))
            if q:
                self._safe(lambda: self.on_confirm(True))
        elif hit == "toggle":
            self._cmd.put(("expanded", not self._expanded))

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
    def _build_regions(self, W: int, H: int) -> list[tuple[str, int, int, int, int]]:
        if self._expanded:
            regions = [("toggle", W - 38, 4, 36, 38)]
            bx, by, bw, bh, gap = 16, 100, 76, 32, 8
            for name in ("live", "talk", "stop", "open"):
                regions.append((name, bx, by, bw, bh))
                bx += bw + gap
            return regions
        if self._confirm:
            return [("yes", W - 14 - YES_W, H // 2 - 13, YES_W, 26)]
        return [("toggle", W - 38, 2, 36, max(20, H - 4))]

    def _render(self, now: float) -> None:
        if not self._hwnd or self._gdi is None:
            return
        self._dirty = False
        tw, th = self.target_size()
        t = self._morph_progress(now)
        if t >= 1.0:
            self._cur_w, self._cur_h = float(tw), float(th)
            self._morph_t0 = 0.0
        else:
            self._cur_w = self._from_w + (tw - self._from_w) * t
            self._cur_h = self._from_h + (th - self._from_h) * t
        W = max(8, int(round(self._cur_w)))
        H = max(8, int(round(self._cur_h)))
        phase = now - self._phase0
        out = build_island_image(
            self._six, self._text, phase, width=W, height=H, expanded=self._expanded, live=self._live,
            confirm=self._confirm, max_mode=self._max, engine_state=self._state, hover=self._hover,
            pressed=self._pressed, level=self._level,
        )
        self._regions = self._build_regions(W, H)
        left, top, screen_w, _screen_h = _active_monitor_rect()
        x = left + max(0, (screen_w - W) // 2)
        y = top + 10
        if not self._visible:
            _user32.ShowWindow(wintypes.HWND(self._hwnd), SW_HIDE)
            return
        if self._last_size != (W, H) or self._last_pos != (x, y):
            _user32.ShowWindow(wintypes.HWND(self._hwnd), SW_SHOWNOACTIVATE)
            _user32.SetWindowPos(wintypes.HWND(self._hwnd), wintypes.HWND(-1), x, y, W, H, 0x0010)
        self._gdi.upload(self._hwnd, out, x, y)
        self._last_image = out
        self._last_pos = (x, y)
        self._last_size = (W, H)
