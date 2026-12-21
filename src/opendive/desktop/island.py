"""Dynamic Island (v2.5): one flat black capsule drawn frame by frame.

The Island is a single transparent layered window sized for the largest
state (372 px capsule plus bleed for the entrance/blur animation). The
capsule itself is drawn inside that window and morphs with spring physics
(width, height and radius) over about 560 ms. Only pixels of the capsule
are opaque, so only the capsule receives mouse clicks.

States (from UI Update/Main.dc.html):
  Idle      136x36, r18: logo left, three flat Cloud bars right
  Listening 176x36, r18: logo left, five animated Blue bars right
  Working   372x72, r30: 40 px round logo, title 14/600, subtitle 12 @62%,
                        Blue progress ring 30x30
  Controls  372x118, r30: Working header + Mute / Stop / Open 36 px pills
                        (Stop is Cloud-filled with black text)
  Confirm   372x135, r30: question title, "Say “Yes” or “No” · 8 s",
                        3 px Blue countdown draining 8 s, No / Yes buttons
  Max       small Blue MAX tag on the capsule
  Done      compact pill with a Blue self-drawing check
  Stopped   compact pill with a Cloud 9 px square

Content changes cross-fade with a 6 px blur over 220 ms; the entrance scales
.88 -> 1 while unblurring 6 -> 0 and fading in over 600 ms. Frames for static
states are cached; animations run at ~60 fps and stop when idle. The window
is excluded from screen capture (WDA_EXCLUDEFROMCAPTURE).
"""

from __future__ import annotations

import ctypes
import math
import os
import queue
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

from .design_tokens import (
    ALPHA_ACTIVE,
    ALPHA_BLUE_SOFT,
    ALPHA_BORDER,
    ALPHA_HOVER,
    ALPHA_RING,
    ALPHA_TEXT_SECONDARY,
    ALPHA_TEXT_TERTIARY,
    BLACK,
    BLUE,
    CLOUD,
    CONTENT_BLUR,
    DUR_BASE,
    DUR_MORPH,
    GRAPHITE,
    ISLAND_CONFIRM_H,
    ISLAND_CONFIRM_SECONDS,
    ISLAND_CONTROLS_H,
    ISLAND_EXPANDED_W,
    ISLAND_IDLE_H,
    ISLAND_IDLE_W,
    ISLAND_LISTENING_W,
    ISLAND_RADIUS_COMPACT,
    ISLAND_RADIUS_EXPANDED,
    ISLAND_TOP_OFFSET,
    ISLAND_WORKING_H,
)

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
WM_APP = 0x8000
WM_APP_SHOW_MAIN = WM_APP + 0xA5
WM_LBUTTONDOWN = 0x0201
WM_LBUTTONUP = 0x0202
WM_MOUSEMOVE = 0x0200
WM_MOUSELEAVE = 0x02A3
WM_RBUTTONUP = 0x0205
TME_LEAVE = 0x00000002
MONITOR_DEFAULTTONEAREST = 2
SPI_GETCLIENTAREAANIMATION = 0x1042

# ------------------------------------------------------------- state machine
IDLE = "idle"
LISTENING = "listening"
THINKING = "thinking"
SPEAKING = "speaking"
ACTING = "acting"
ERROR = "error"
DONE = "done"
STOPPED = "stopped"
ISLAND_STATES = (IDLE, LISTENING, THINKING, SPEAKING, ACTING, ERROR, DONE, STOPPED)

# Engine state -> island state.
STATE_MAP: dict[str, str] = {
    "idle": IDLE,
    "ready": IDLE,
    "completed": DONE,
    "done": DONE,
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
    "working": ACTING,
    "acting": ACTING,
    "error": ERROR,
    "stopped": STOPPED,
    "stop": STOPPED,
}

STATE_LABELS = {
    IDLE: "Ready",
    LISTENING: "Listening",
    THINKING: "Thinking",
    SPEAKING: "Speaking",
    ACTING: "Working",
    ERROR: "Error",
    DONE: "Done",
    STOPPED: "Stopped",
}

ANIMATED_STATES = frozenset({LISTENING, THINKING, SPEAKING, ACTING})
WORKING_STATES = frozenset({THINKING, SPEAKING, ACTING, ERROR})

# Opacity shades of the four brand colors only.
INK = CLOUD
INK_SECONDARY = (*CLOUD, int(round(ALPHA_TEXT_SECONDARY * 255)))
INK_TERTIARY = (*CLOUD, int(round(ALPHA_TEXT_TERTIARY * 255)))
HAIRLINE = (*CLOUD, int(round(ALPHA_BORDER * 255)))
RING = (*CLOUD, int(round(ALPHA_RING * 255)))
RING_STRONG = (*CLOUD, 36)  # rgba(244,247,251,.14) ring track
HOVER_FILL = (*CLOUD, int(round(ALPHA_HOVER * 255)))
ACTIVE_FILL = (*CLOUD, int(round(ALPHA_ACTIVE * 255)))
BLUE_SOFT = (*BLUE, int(round(ALPHA_BLUE_SOFT * 255)))
ACCENT = BLUE
SURFACE = GRAPHITE

# Confirmation lifetime (Normal safety mode inline confirmation).
CONFIRM_TIMEOUT_S = float(ISLAND_CONFIRM_SECONDS)

# Layout (logical pixels before DPI scaling).
MIN_WIDTH = ISLAND_IDLE_W
MAX_WIDTH = ISLAND_EXPANDED_W
EXPANDED_WIDTH = ISLAND_EXPANDED_W
HEIGHT = ISLAND_IDLE_H
TWO_LINE_HEIGHT = ISLAND_WORKING_H
EXPANDED_HEIGHT = ISLAND_CONTROLS_H
WORKING_HEIGHT = ISLAND_WORKING_H
CONFIRM_HEIGHT = ISLAND_CONFIRM_H
MAX_TAG_W = 34
YES_W = 166
# Fixed transparent window: capsule + bleed for the .88 scale and 6 px blur.
BLEED_X = 24
BLEED_TOP = 12
BLEED_BOTTOM = 36
CANVAS_W = EXPANDED_WIDTH + BLEED_X * 2
CANVAS_H = CONFIRM_HEIGHT + BLEED_TOP + BLEED_BOTTOM
MORPH_S = DUR_MORPH / 1000.0
CONTENT_FADE_S = DUR_BASE / 1000.0
POP_S = 0.6
CHECK_S = 0.6
FRAME_S = 1.0 / 60.0
_REDUCE_MOTION: bool | None = None

# Supersampling factor for smooth rounded corners at 1x DIP drawing.
S = 2

_FONTS = {
    "regular": ("C:/Windows/Fonts/InterVariable.ttf", "C:/Windows/Fonts/Inter-Regular.ttf",
                "C:/Windows/Fonts/segoeui.ttf", "DejaVuSans.ttf"),
    "medium": ("C:/Windows/Fonts/InterVariable.ttf", "C:/Windows/Fonts/Inter-Medium.ttf",
               "C:/Windows/Fonts/seguisb.ttf", "DejaVuSans-Bold.ttf"),
    "semibold": ("C:/Windows/Fonts/InterVariable.ttf", "C:/Windows/Fonts/Inter-SemiBold.ttf",
                 "C:/Windows/Fonts/seguisb.ttf", "DejaVuSans-Bold.ttf"),
    "bold": ("C:/Windows/Fonts/InterVariable.ttf", "C:/Windows/Fonts/Inter-Bold.ttf",
             "C:/Windows/Fonts/segoeuib.ttf", "DejaVuSans-Bold.ttf"),
}
_font_cache: dict[tuple[int, str], Any] = {}
_asset_cache: dict[tuple[str, int], Image.Image | None] = {}


def reduced_motion() -> bool:
    """Honor prefers-reduced-motion: OPENDIVE_REDUCED_MOTION=1 or Windows animation setting."""
    global _REDUCE_MOTION
    if _REDUCE_MOTION is not None:
        return _REDUCE_MOTION
    if os.environ.get("OPENDIVE_REDUCED_MOTION", "").strip().lower() in {"1", "true", "yes", "on"}:
        _REDUCE_MOTION = True
        return True
    if sys.platform == "win32":
        try:
            enabled = wintypes.BOOL(1)
            ok = ctypes.windll.user32.SystemParametersInfoW(SPI_GETCLIENTAREAANIMATION, 0, ctypes.byref(enabled), 0)
            if ok:
                _REDUCE_MOTION = not bool(enabled.value)
                return _REDUCE_MOTION
        except Exception:
            pass
    _REDUCE_MOTION = False
    return False


def set_reduced_motion(value: bool | None) -> None:
    """Testing hook: force reduced motion on (True) / off (False) / auto (None)."""
    global _REDUCE_MOTION
    _REDUCE_MOTION = value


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


def _asset_file(*names: str) -> Path | None:
    here = Path(__file__).resolve()
    roots: list[Path] = []
    if len(here.parents) > 3:
        roots.append(here.parents[3] / "assets")
    try:
        exe = Path(sys.executable).resolve().parent
        roots += [exe / "assets", exe.parent / "assets"]
    except Exception:
        pass
    roots.append(Path.cwd() / "assets")
    for name in names:
        for root in roots:
            cand = root / name
            try:
                if cand.is_file():
                    return cand
            except OSError:
                continue
    return None


def mark_image(size: int) -> Image.Image | None:
    """The Opendive mark from assets/ tinted Cloud, cached at `size` px.

    The source pixels come from `assets/opendive-mark-cloud.png` (derived from
    the project logo asset). Returns None when the asset is missing so the
    caller can fall back to a vector triangle.
    """
    key = ("mark", int(size))
    if key in _asset_cache:
        return _asset_cache[key]
    img: Image.Image | None = None
    path = _asset_file("opendive-mark-cloud.png", "opendive-icon.png")
    if path is not None:
        try:
            raw = Image.open(path).convert("RGBA")
            # Opaque square asset: use the alpha of the logo instead if needed.
            if path.name == "opendive-icon.png":
                raw = raw.resize((int(size), int(size)), Image.LANCZOS)
            else:
                raw = raw.resize((int(size), int(size)), Image.LANCZOS)
            img = raw
        except Exception:
            img = None
    _asset_cache[key] = img
    return img


def _draw_mark(d: ImageDraw.ImageDraw, cx: float, cy: float, size: float, color=INK) -> None:
    """Draw the Opendive triangle mark centred at (cx, cy) in pixels (supersampled)."""
    asset = mark_image(max(8, int(round(size))))
    if asset is not None:
        px = int(round(cx - asset.width / 2))
        py = int(round(cy - asset.height / 2))
        d._image.alpha_composite(asset, (px, py))  # type: ignore[attr-defined]
        return
    pts = [(5, 3), (19, 11), (13, 13), (11, 19)]
    k = size / 16.0
    ox = cx - 8 * k
    oy = cy - 11 * k
    d.polygon([(ox + x * k, oy + y * k) for x, y in pts], fill=color)


def _wrap(draw: ImageDraw.ImageDraw, text: str, font, max_width: float, max_lines: int = 2) -> list[str]:
    words = str(text or "").split()
    if not words:
        return []
    lines: list[str] = []
    cur = ""
    for word in words:
        trial = word if not cur else cur + " " + word
        if draw.textlength(trial, font=font) <= max_width or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


def _ellipsis(draw: ImageDraw.ImageDraw, text: str, font, max_width: float) -> str:
    s = str(text or "").strip()
    if draw.textlength(s, font=font) <= max_width:
        return s
    while s and draw.textlength(s + "…", font=font) > max_width:
        s = s[:-1]
    return (s.rstrip() + "…") if s else "…"


# --------------------------------------------------------------- animation
def ease_out_back(t: float, overshoot: float = 1.70158) -> float:
    t = max(0.0, min(1.0, float(t)))
    c3 = overshoot + 1.0
    return 1.0 + c3 * (t - 1.0) ** 3 + overshoot * (t - 1.0) ** 2


def clamp(v: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return lo if v < lo else hi if v > hi else v


def spring_step(pos: float, vel: float, target: float, dt: float,
                stiffness: float = 190.0, damping: float = 21.0) -> tuple[float, float]:
    """Advance a damped spring by `dt` seconds. Slight overshoot like cubic-bezier(.2,.9,.3,1.15)."""
    dt = max(0.0, min(0.05, float(dt)))
    if dt <= 0:
        return pos, vel
    steps = max(1, int(math.ceil(dt / (1.0 / 240.0))))
    h = dt / steps
    for _ in range(steps):
        acc = -stiffness * (pos - target) - damping * vel
        vel += acc * h
        pos += vel * h
    return pos, vel


class MorphSpring:
    """Spring-driven width/height for the capsule morph."""

    def __init__(self, w: float, h: float) -> None:
        self.w, self.h = float(w), float(h)
        self.vw = 0.0
        self.vh = 0.0
        self.tw, self.th = float(w), float(h)
        self.active = False

    def set_target(self, w: float, h: float) -> None:
        if (float(w), float(h)) != (self.tw, self.th):
            self.tw, self.th = float(w), float(h)
            self.active = True

    def snap(self, w: float | None = None, h: float | None = None) -> None:
        if w is not None:
            self.tw = float(w)
        if h is not None:
            self.th = float(h)
        self.w, self.h = self.tw, self.th
        self.vw = self.vh = 0.0
        self.active = False

    def update(self, dt: float) -> bool:
        if not self.active:
            return False
        self.w, self.vw = spring_step(self.w, self.vw, self.tw, dt)
        self.h, self.vh = spring_step(self.h, self.vh, self.th, dt)
        if abs(self.w - self.tw) < 0.25 and abs(self.h - self.th) < 0.25 and abs(self.vw) < 2.0 and abs(self.vh) < 2.0:
            self.snap()
            return False
        return True


def radius_for_height(h: float) -> float:
    """r18 for the 36 px compact capsule, r30 for expanded states."""
    t = clamp((float(h) - HEIGHT) / max(1.0, float(TWO_LINE_HEIGHT - HEIGHT)))
    return float(ISLAND_RADIUS_COMPACT) + (ISLAND_RADIUS_EXPANDED - ISLAND_RADIUS_COMPACT) * t


# ---------------------------------------------------------------- measuring
def map_engine_state(state: str) -> str:
    """Map an engine state name (or an island state) to an island state."""
    key = str(state or "idle").strip().lower()
    if key in ISLAND_STATES:
        return key
    return STATE_MAP.get(key, IDLE)


def is_animated(state: str) -> bool:
    """True when the capsule needs continuous animation frames while shown."""
    return map_engine_state(state) in ANIMATED_STATES


def _compact_label_width(label: str, icon_w: int = 0, gap: int = 8, pad: int = 14) -> int:
    f = _font(13 * S, "semibold")
    probe = ImageDraw.Draw(Image.new("RGBA", (4, 4)))
    tw = probe.textlength(label, font=f) / S
    return int(math.ceil(pad * 2 + icon_w + (gap if icon_w else 0) + tw))


def measure_island(state: str, text: str = "", *, expanded: bool = False, confirm: str | None = None,
                   max_mode: bool = False) -> tuple[int, int]:
    """Capsule size for a state (logical pixels, before DPI scaling)."""
    if confirm:
        return EXPANDED_WIDTH, CONFIRM_HEIGHT
    six = map_engine_state(state)
    if six == DONE:
        return _compact_label_width("Done", icon_w=14), HEIGHT
    if six == STOPPED or str(text or "").strip().lower() == "stopped":
        return _compact_label_width("Stopped", icon_w=9), HEIGHT
    if expanded:
        return EXPANDED_WIDTH, EXPANDED_HEIGHT
    if six in WORKING_STATES:
        return EXPANDED_WIDTH, WORKING_HEIGHT
    if six == LISTENING:
        return ISLAND_LISTENING_W, HEIGHT
    return ISLAND_IDLE_W, HEIGHT


def layout_kind(state: str, text: str = "", *, expanded: bool = False, confirm: str | None = None) -> str:
    """'idle' | 'listening' | 'working' | 'controls' | 'confirm' | 'done' | 'stopped'."""
    if confirm:
        return "confirm"
    six = map_engine_state(state)
    if six == DONE:
        return "done"
    if six == STOPPED or str(text or "").strip().lower() == "stopped":
        return "stopped"
    if expanded:
        return "controls"
    if six in WORKING_STATES:
        return "working"
    if six == LISTENING:
        return "listening"
    return "idle"


def regions_for(kind: str, w: int, h: int) -> list[tuple[str, int, int, int, int]]:
    """Click regions in capsule coordinates: (name, x, y, w, h)."""
    if kind == "confirm":
        return [("no", 16, 85, 166, 36), ("yes", 190, 85, 166, 36)]
    if kind == "controls":
        col = (int(w) - 32 - 16) / 3.0
        regs = [("toggle", 0, 0, int(w), 64)]
        for i, name in enumerate(("live", "stop", "open")):
            regs.append((name, int(round(16 + i * (col + 8))), 68, int(round(col)), 36))
        return regs
    if kind in ("idle", "listening", "done", "stopped", "working"):
        return [("toggle", 0, 0, int(w), int(h))]
    return []


# ------------------------------------------------------------------ drawing
def _draw_bars(d: ImageDraw.ImageDraw, x: float, cy: float, count: int, phase: float, *,
               animated: bool = True, level: float | None = None, color=BLUE, height: float = 14.0,
               width: float = 3.0, gap: float = 3.0, radius: float = 2.0) -> None:
    for i in range(count):
        if animated:
            wave = 0.5 + 0.5 * math.sin(2.0 * math.pi * (phase * 0.95 + i * 0.15))
            amp = 0.3 + 0.7 * wave
            if level is not None:
                amp = max(0.3, min(1.0, float(level) * (0.55 + 0.45 * wave)))
        else:
            amp = 1.0
        bh = max(3.0, height * amp)
        bx = x + i * (width + gap)
        d.rounded_rectangle(
            (bx * S, (cy - bh / 2) * S, (bx + width) * S, (cy + bh / 2) * S),
            radius=radius * S, fill=color,
        )


def _draw_ring(d: ImageDraw.ImageDraw, cx: float, cy: float, phase: float, animated: bool = True) -> None:
    r = 11.0  # outer diameter 30 with 3 px stroke on r=11 (box 30x30)
    box = ((cx - r) * S, (cy - r) * S, (cx + r) * S, (cy + r) * S)
    d.ellipse(box, outline=RING_STRONG, width=int(round(3 * S)))
    # Blue arc sweeping along the track like the artboard dash animation.
    sweep = 0.5 + 0.34 * math.sin(phase * (1.7 if animated else 0.0))
    start = -90.0 + 60.0 * (0.5 + 0.5 * math.sin(phase * 0.8 if animated else 0.6))
    end = start + 360.0 * sweep
    d.arc(box, start=start, end=end, fill=(*BLUE, 255), width=int(round(3 * S)))
    # Rounded caps.
    for ang in (start, end):
        rad = math.radians(ang)
        px, py = cx + r * math.cos(rad), cy + r * math.sin(rad)
        cap = 1.5
        d.ellipse(((px - cap) * S, (py - cap) * S, (px + cap) * S, (py + cap) * S), fill=(*BLUE, 255))


def _draw_max_tag(d: ImageDraw.ImageDraw, right_x: float, cy: float, next_right: bool = True) -> float:
    """Blue MAX tag right-aligned at right_x. Returns the tag width."""
    f = _font(10 * S, "bold")
    tw = d.textlength("MAX", font=f) / S
    bw = tw + 12.0
    hh = 16.0
    x0 = right_x - bw
    d.rounded_rectangle((x0 * S, (cy - hh / 2) * S, right_x * S, (cy + hh / 2) * S), radius=6 * S, fill=(*BLUE, 255))
    d.text(((x0 + 6.0) * S, (cy - 6.2) * S), "MAX", font=f, fill=(*CLOUD, 255))
    return bw


def _draw_logo_small(d: ImageDraw.ImageDraw, x: float, cy: float) -> None:
    _draw_mark(d, (x + 8.0) * S, cy * S, 16.0 * S)


def _draw_logo_round(d: ImageDraw.ImageDraw, cx: float, cy: float) -> None:
    r = 20.0
    d.ellipse(((cx - r) * S, (cy - r) * S, (cx + r) * S, (cy + r) * S), fill=(*GRAPHITE, 255))
    _draw_mark(d, cx * S, cy * S, 16.0 * S)


def _draw_check(d: ImageDraw.ImageDraw, x: float, cy: float, progress: float) -> None:
    """Blue check mark drawn stroke by stroke (0..1 progress)."""
    pts = [(x, cy - 0.5), (x + 4.2, cy + 4.0), (x + 13.0, cy - 4.5)]
    seg1 = math.hypot(pts[1][0] - pts[0][0], pts[1][1] - pts[0][1])
    seg2 = math.hypot(pts[2][0] - pts[1][0], pts[2][1] - pts[1][1])
    total = seg1 + seg2
    remaining = total * clamp(progress)
    p0 = pts[0]
    out = [p0]
    take = min(remaining, seg1)
    if take > 0:
        t = take / seg1
        p = (pts[0][0] + (pts[1][0] - pts[0][0]) * t, pts[0][1] + (pts[1][1] - pts[0][1]) * t)
        out.append(p)
        remaining -= take
    if remaining > 0:
        t = min(1.0, remaining / seg2)
        out.append((pts[1][0] + (pts[2][0] - pts[1][0]) * t, pts[1][1] + (pts[2][1] - pts[1][1]) * t))
    width = int(round(2.6 * S))
    if len(out) >= 2:
        d.line([(px * S, py * S) for px, py in out], fill=(*BLUE, 255), width=width, joint="curve")
        for px, py in out:
            cap = width / 2.0
            d.ellipse((px * S - cap, py * S - cap, px * S + cap, py * S + cap), fill=(*BLUE, 255))


def _title_for(six: str, text: str) -> tuple[str, str]:
    """(title, subtitle) for the expanded header."""
    shown = str(text or "").strip()
    if six == ERROR:
        return "Error", shown or "Something went wrong"
    if six == THINKING:
        return "Thinking", shown or "Working on the next step…"
    if six == SPEAKING:
        return "Speaking", shown or "Opendive is speaking…"
    return "Working", shown or "Working on your screen…"


def _header(d: ImageDraw.ImageDraw, title: str, subtitle: str, w: float, *,
            phase: float = 0.0, ring: bool = False, bars: bool = False, max_mode: bool = False,
            animated: bool = True) -> None:
    """Expanded header row: 40 px logo at (36, 34), title/subtitle, right accessory."""
    _draw_logo_round(d, 36.0, 34.0)
    right = w - 16.0
    if max_mode:
        right -= _draw_max_tag(d, right, 34.0) + 10.0
    if ring:
        _draw_ring(d, right - 15.0, 34.0, phase, animated)
        right -= 30.0 + 10.0
    elif bars:
        _draw_bars(d, right - (3 * 3 + 2 * 3) + 1.5, 34.0, 3, phase, animated=animated, color=(*BLUE, 255), height=14.0)
        right -= 15.0 + 10.0
    tx = 68.0
    text_w = max(20.0, right - tx)
    title_font = _font(14 * S, "semibold")
    sub_font = _font(12 * S, "regular")
    d.text((tx * S, (34.0 - 16.0) * S), _ellipsis(d, title, title_font, text_w * S), font=title_font, fill=(*CLOUD, 255))
    d.text((tx * S, (34.0 + 2.0) * S), _ellipsis(d, subtitle, sub_font, text_w * S), font=sub_font, fill=INK_SECONDARY)


def _button(d: ImageDraw.ImageDraw, x: float, y: float, w: float, h: float, label: str, *,
            icon: str, fill, text_color, hover: bool = False, pressed: bool = False) -> None:
    scale = 0.96 if pressed else (1.03 if hover else 1.0)
    cx, cy = x + w / 2.0, y + h / 2.0
    bw, bh = w * scale, h * scale
    x0, y0 = cx - bw / 2.0, cy - bh / 2.0
    d.rounded_rectangle((x0 * S, y0 * S, (x0 + bw) * S, (y0 + bh) * S), radius=18 * S, fill=fill)
    f = _font(13 * S, "medium")
    icon_w, gap = 15.0, 7.0
    tw = d.textlength(label, font=f) / S
    total = icon_w + gap + tw
    start_x = cx - total / 2.0
    iy = cy
    ix = start_x + icon_w / 2.0
    lw = int(round(1.8 * S))
    col = text_color
    if icon == "mic-mute":
        d.rounded_rectangle(((ix - 2.6) * S, (iy - 6.4) * S, (ix + 2.6) * S, (iy + 1.2) * S), radius=2.6 * S, outline=col, width=lw)
        d.arc(((ix - 5.0) * S, (iy - 4.0) * S, (ix + 5.0) * S, (iy + 4.4) * S), 0, 180, fill=col, width=lw)
        d.line(((ix - 5.0) * S, (iy - 5.0) * S, (ix + 5.0) * S, (iy + 5.0) * S), fill=col, width=lw)
        d.line((ix * S, (iy + 4.2) * S, ix * S, (iy + 6.8) * S), fill=col, width=lw)
    elif icon == "stop":
        d.rounded_rectangle(((ix - 4.6) * S, (iy - 4.6) * S, (ix + 4.6) * S, (iy + 4.6) * S), radius=2 * S, fill=col)
    elif icon == "ext":
        d.line(((ix - 3.8) * S, (iy + 3.8) * S, (ix + 3.8) * S, (iy - 3.8) * S), fill=col, width=lw)
        d.line([((ix - 1.5) * S, (iy - 3.8) * S), ((ix + 3.8) * S, (iy - 3.8) * S), ((ix + 3.8) * S, (iy + 1.5) * S)], fill=col, width=lw)
    d.text(((start_x + icon_w + gap) * S, (cy - 7.5) * S), label, font=f, fill=col)


def _draw_confirm_buttons(d: ImageDraw.ImageDraw, w: float, phase: float, hover: str | None, pressed: str | None,
                          animated: bool = True) -> None:
    _ = phase, animated
    _button(d, 16.0, 85.0, 166.0, 36.0, "No", icon="", fill=(*GRAPHITE, 255), text_color=(*CLOUD, 255),
            hover=hover == "no", pressed=pressed == "no")
    _button(d, 190.0, 85.0, 166.0, 36.0, "Yes", icon="", fill=(*BLUE, 255), text_color=(*CLOUD, 255),
            hover=hover == "yes", pressed=pressed == "yes")


def _draw_content(kind: str, state: str, text: str, w: int, h: int, *, phase: float, live: bool,
                  confirm: str | None, max_mode: bool, level: float | None, hover: str | None,
                  pressed: str | None, confirm_timeout: float, confirm_elapsed: float, done_t: float,
                  reduced: bool) -> Image.Image:
    """Draw the state content at supersampled resolution (transparent background)."""
    layer = Image.new("RGBA", (w * S, h * S), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    d._image = layer  # type: ignore[attr-defined]
    six = map_engine_state(state)
    animated = not reduced
    cy = h / 2.0 if kind in ("idle", "listening", "done", "stopped") else 34.0
    if kind == "idle":
        _draw_logo_small(d, 14.0, cy)
        if max_mode:
            _draw_max_tag(d, w - 14.0, cy)
        else:
            _draw_bars(d, w - 14.0 - 15.0, cy, 3, phase, animated=False, color=INK_TERTIARY, height=3.0)
    elif kind == "listening":
        _draw_logo_small(d, 14.0, cy)
        right = w - 14.0
        if max_mode:
            right -= _draw_max_tag(d, right, cy) + 10.0
        _draw_bars(d, right - 27.0, cy, 5, phase, animated=animated, level=level, color=(*BLUE, 255), height=14.0)
    elif kind == "working":
        title, sub = _title_for(six, text)
        _header(d, title, sub, w, phase=phase, ring=True, max_mode=max_mode, animated=animated)
    elif kind == "controls":
        title, sub = _title_for(six, text)
        _header(d, title, sub, w, phase=phase, ring=True, max_mode=max_mode, animated=animated)
        col = (w - 32 - 16) / 3.0
        labels = (("live", "Mute", "mic-mute", (*GRAPHITE, 255), (*CLOUD, 255)),
                  ("stop", "Stop", "stop", (*CLOUD, 255), (*BLACK, 255)),
                  ("open", "Open", "ext", (*GRAPHITE, 255), (*CLOUD, 255)))
        for i, (name, label, icon, fill, tc) in enumerate(labels):
            _button(d, 16.0 + i * (col + 8.0), 68.0, col, 36.0, label, icon=icon, fill=fill, text_color=tc,
                    hover=hover == name, pressed=pressed == name)
    elif kind == "confirm":
        question = str(confirm or "Continue?").strip()
        remaining = max(0.0, float(confirm_timeout) - float(confirm_elapsed))
        secs = int(math.ceil(remaining))
        title_font = _font(14 * S, "semibold")
        tx = 68.0
        right = w - 16.0
        right -= 15.0 + 10.0
        if max_mode:
            right -= _draw_max_tag(d, right, cy) + 10.0
        _draw_bars(d, right - 10.0, cy, 3, phase, animated=animated, color=(*BLUE, 255), height=14.0)
        _draw_logo_round(d, 36.0, 34.0)
        d.text((tx * S, (34.0 - 16.0) * S), _ellipsis(d, question, title_font, (right - tx) * S), font=title_font, fill=(*CLOUD, 255))
        sub_font = _font(12 * S, "regular")
        d.text((tx * S, (34.0 + 2.0) * S), f"Say “Yes” or “No” · {secs} s", font=sub_font, fill=INK_SECONDARY)
        # 3 px countdown bar draining over the full timeout.
        bar_x0, bar_x1 = 16.0, w - 16.0
        bar_y = 68.0
        d.rounded_rectangle((bar_x0 * S, bar_y * S, bar_x1 * S, (bar_y + 3.0) * S), radius=2 * S, fill=(*GRAPHITE, 255))
        frac = clamp(remaining / max(0.001, float(confirm_timeout)))
        fill_w = (bar_x1 - bar_x0) * frac
        if fill_w > 0.5:
            d.rounded_rectangle((bar_x0 * S, bar_y * S, (bar_x0 + fill_w) * S, (bar_y + 3.0) * S),
                                radius=2 * S, fill=(*BLUE, 255))
        _draw_confirm_buttons(d, w, phase, hover, pressed, animated=animated)
    elif kind == "done":
        _draw_check(d, 14.0, cy, 1.0 if reduced else clamp(done_t))
        f = _font(13 * S, "semibold")
        d.text(((14.0 + 14.0 + 8.0) * S, (cy - 8.2) * S), "Done", font=f, fill=(*CLOUD, 255))
    elif kind == "stopped":
        sq = 9.0
        d.rounded_rectangle((14.0 * S, (cy - sq / 2.0) * S, (14.0 + sq) * S, (cy + sq / 2.0) * S), radius=2 * S, fill=(*CLOUD, 255))
        f = _font(13 * S, "semibold")
        d.text(((14.0 + sq + 8.0) * S, (cy - 8.2) * S), "Stopped", font=f, fill=(*CLOUD, 255))
    return layer


def _capsule_base(w: int, h: int, radius: float) -> Image.Image:
    """Flat Black capsule with a 1 px Cloud 10% ring, at supersampled size."""
    big = Image.new("RGBA", (w * S, h * S), (0, 0, 0, 0))
    d = ImageDraw.Draw(big)
    inset = 0.5
    box = (inset * S, inset * S, (w - inset) * S - 1, (h - inset) * S - 1)
    r = max(2.0, min(radius, w / 2.0, h / 2.0)) * S
    d.rounded_rectangle(box, radius=r, fill=(*BLACK, 255), outline=RING, width=S)
    return big


def _finish(big: Image.Image, w: int, h: int) -> Image.Image:
    return big.resize((w, h), Image.LANCZOS)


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
    radius: float | None = None,
    content_t: float = 1.0,
    prev: dict[str, Any] | None = None,
    pop_t: float = 1.0,
    confirm_timeout: float = CONFIRM_TIMEOUT_S,
    confirm_elapsed: float = 0.0,
    done_t: float = 1.0,
    reduced: bool | None = None,
) -> Image.Image:
    """Render one capsule frame (RGBA, logical pixels) without any Win32 call."""
    _ = engine_state
    red = reduced_motion() if reduced is None else bool(reduced)
    kind = layout_kind(state, text, expanded=expanded, confirm=confirm)
    mw, mh = measure_island(state, text, expanded=expanded, confirm=confirm, max_mode=max_mode)
    W = int(width) if width else mw
    H = int(height) if height else mh
    rad = float(radius) if radius is not None else radius_for_height(H)
    big = _capsule_base(W, H, rad)

    def content_for(k: str, st: str, tx: str, conf: str | None, ex: bool, counter: float) -> Image.Image:
        return _draw_content(
            k, st, tx, W, H, phase=phase, live=live, confirm=conf, max_mode=max_mode,
            level=level, hover=hover, pressed=pressed, confirm_timeout=confirm_timeout,
            confirm_elapsed=counter, done_t=done_t, reduced=red,
        )

    t = clamp(content_t)
    if t < 1.0 and prev:
        pk = str(prev.get("kind") or kind)
        old = _draw_content(
            pk, str(prev.get("state") or IDLE), str(prev.get("text") or ""), W, H, phase=phase, live=bool(prev.get("live")),
            confirm=prev.get("confirm"), max_mode=bool(prev.get("max")), level=prev.get("level"),
            hover=None, pressed=None, confirm_timeout=confirm_timeout,
            confirm_elapsed=float(prev.get("confirm_elapsed") or 0.0), done_t=1.0, reduced=red,
        )
        new = content_for(kind, state, text, confirm, expanded, confirm_elapsed)
        # Old content blurs out to `content_blur` while fading; new blurs in from it.
        old_blur = CONTENT_BLUR * t * S
        new_blur = CONTENT_BLUR * (1.0 - t) * S
        if old_blur > 0.2:
            old = old.filter(ImageFilter.GaussianBlur(old_blur))
        if new_blur > 0.2:
            new = new.filter(ImageFilter.GaussianBlur(new_blur))
        for layer, alpha in ((old, 1.0 - t), (new, t)):
            if alpha < 1.0:
                a = layer.getchannel("A").point(lambda v, f=alpha: int(v * f))
                layer.putalpha(a)
            big.alpha_composite(layer)
    else:
        layer = content_for(kind, state, text, confirm, expanded, confirm_elapsed)
        big.alpha_composite(layer)

    out = _finish(big, W, H)
    # Entrance / re-entry pop: scale .88 -> 1, blur 6 -> 0, opacity 0 -> 1.
    p = clamp(pop_t)
    if not red and p < 1.0:
        scale = 1.0 + (0.88 - 1.0) * (1.0 - ease_out_back(p))
        opacity = clamp(p * 1.35)
        blur = CONTENT_BLUR * (1.0 - p)
        tw, th = max(1, int(round(W * scale))), max(1, int(round(H * scale)))
        scaled = out.resize((tw, th), Image.LANCZOS)
        if opacity < 1.0:
            a = scaled.getchannel("A").point(lambda v, f=opacity: int(v * f))
            scaled.putalpha(a)
        if blur > 0.15:
            pad = int(math.ceil(blur * 2.2))
            padded = Image.new("RGBA", (tw + pad * 2, th + pad * 2), (0, 0, 0, 0))
            padded.alpha_composite(scaled, (pad, pad))
            blurred = padded.filter(ImageFilter.GaussianBlur(blur))
            scaled = blurred
            canvas = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            ox = int(round((W - tw) / 2.0)) - pad
            oy = int(round((H - th) / 2.0)) - pad
            canvas.alpha_composite(scaled, (max(0, ox), max(0, oy)))
            out = canvas
        else:
            canvas = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            ox, oy = (W - tw) // 2, (H - th) // 2
            canvas.alpha_composite(scaled, (max(0, ox), max(0, oy)))
            out = canvas
    return out


def enable_backdrop_blur(hwnd: int, tint: tuple[int, int, int, int] = (0, 0, 0, 255)) -> bool:
    """Compatibility hook: the v2.5 Island is flat, never blurred. Always False."""
    _ = hwnd, tint
    return False


# ------------------------------------------------------------------- Win32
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


def _primary_monitor_rect() -> tuple[int, int, int, int]:
    """(left, top, width, height) of the primary monitor."""
    if sys.platform == "win32":
        try:
            info = _MONITORINFO()
            info.cbSize = ctypes.sizeof(_MONITORINFO)
            pt = wintypes.POINT(0, 0)
            mon = _user32.MonitorFromPoint(pt, 1)  # MONITOR_DEFAULTTOPRIMARY
            if mon and _user32.GetMonitorInfoW(mon, ctypes.byref(info)):
                rc = info.rcMonitor
                return int(rc.left), int(rc.top), int(rc.right - rc.left), int(rc.bottom - rc.top)
        except Exception:
            pass
    w = (_user32.GetSystemMetrics(0) or 1920) if sys.platform == "win32" else 1920
    h = (_user32.GetSystemMetrics(1) or 1080) if sys.platform == "win32" else 1080
    return 0, 0, w, h


class Island:
    """Flat Black capsule with spring morph, drawn frame by frame."""

    MIN_WIDTH = MIN_WIDTH
    MAX_WIDTH = MAX_WIDTH
    WIDTH = EXPANDED_WIDTH
    HEIGHT = HEIGHT
    TWO_LINE_HEIGHT = TWO_LINE_HEIGHT
    EXPANDED_HEIGHT = EXPANDED_HEIGHT
    CONFIRM_HEIGHT = CONFIRM_HEIGHT
    WORKING_HEIGHT = WORKING_HEIGHT
    CANVAS_W = CANVAS_W
    CANVAS_H = CANVAS_H
    MORPH_S = MORPH_S
    FRAME_S = FRAME_S

    def __init__(self, on_talk: Callable[[], None] | None = None, on_stop: Callable[[], None] | None = None,
                 on_open: Callable[[], None] | None = None, on_live: Callable[[], None] | None = None,
                 on_confirm: Callable[[bool], None] | None = None,
                 on_quit: Callable[[], None] | None = None) -> None:
        self.on_talk = on_talk or (lambda: None)
        self.on_stop = on_stop or (lambda: None)
        self.on_open = on_open or (lambda: None)
        self.on_live = on_live or (lambda: None)
        self.on_confirm = on_confirm or (lambda ok: None)
        self.on_quit = on_quit or (lambda: None)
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
        self._confirm_total = CONFIRM_TIMEOUT_S
        self._confirm_started = 0.0
        self._max = False
        self._level: float | None = None
        self._error: str | None = None
        self._blur = False
        self._hwnd: int | None = None
        self._gdi: _Gdi | None = None
        self._regions: list[tuple[str, int, int, int, int]] = []
        self._wndproc_ref = None
        self._dirty = True
        self._class_ready = False
        self._reduced = reduced_motion()
        tw, th = self.target_size()
        self._spring = MorphSpring(tw, th)
        self._from_kind = "idle"
        self._phase0 = time.monotonic()
        # Content cross-fade state.
        self._prev: dict[str, Any] | None = None
        self._content_t0 = -1.0
        # Entrance pop and done check timing.
        self._born = time.monotonic()
        self._pop_t0 = self._born
        self._done_t0 = 0.0
        self._last_canvas_key: Any = None
        self._last_frame_at = 0.0
        self._static_cache: dict[Any, Image.Image] = {}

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
            try:
                _user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
            except Exception:
                pass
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
        self._cmd.put(("live", bool(on)))

    def set_max(self, on: bool) -> None:
        self._cmd.put(("max", bool(on)))

    def set_level(self, level: float | None) -> None:
        self._cmd.put(("level", None if level is None else max(0.0, min(1.0, float(level)))))

    def set_confirm(self, question: str | None, timeout: float | None = CONFIRM_TIMEOUT_S) -> None:
        self._cmd.put(("confirm", (question, timeout)))

    def set_approval(self, status: str | None, summary: str | None = None, phrase: str | None = None,
                     route: str | None = None) -> None:
        _ = route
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

    @property
    def hwnd(self) -> int | None:
        return self._hwnd

    def _kind(self) -> str:
        return layout_kind(self._six, self._text, expanded=self._expanded, confirm=self._confirm)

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
            "kind": self._kind(),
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
                if msg == WM_APP_SHOW_MAIN:
                    self._safe(self.on_open)
                    return 0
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
                if msg == WM_RBUTTONUP:
                    x = ctypes.c_short(lp & 0xFFFF).value
                    y = ctypes.c_short((lp >> 16) & 0xFFFF).value
                    if self._hit(x, y) is not None:
                        self._safe(self.on_quit)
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
            left, top, screen_w, _screen_h = _primary_monitor_rect()
            x = left + max(0, (screen_w - CANVAS_W) // 2)
            y = top + ISLAND_TOP_OFFSET - BLEED_TOP
            hwnd = _user32.CreateWindowExW(ex, _CLASS_NAME, "Opendive Island", WS_POPUP, x, y, CANVAS_W, CANVAS_H,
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
            self._blur = False
            self._ready.set()
            self._loop()
        except Exception as exc:
            self._error = f"island failed: {exc}"
            self._ready.set()
        finally:
            if self._gdi is not None:
                self._gdi.close()
            if self._hwnd:
                try:
                    _user32.ShowWindow(wintypes.HWND(self._hwnd), SW_HIDE)
                    _user32.DestroyWindow(wintypes.HWND(self._hwnd))
                except Exception:
                    pass

    # -------------------------------------------------------------- commands
    def _snapshot_prev(self) -> None:
        self._prev = {
            "kind": self._kind(), "state": self._six, "text": self._text,
            "live": self._live, "confirm": self._confirm, "max": self._max,
            "level": self._level,
            "confirm_elapsed": max(0.0, time.monotonic() - self._confirm_started) if self._confirm else 0.0,
        }

    def _apply(self, kind: str, payload: Any) -> None:
        changed = False
        now = time.monotonic()
        if kind == "state":
            state, text = payload
            if state not in STATE_MAP and state not in ISLAND_STATES:
                state = "idle"
            mapped = map_engine_state(state)
            new_text = str(text or "")
            if mapped != self._six or new_text != self._text or state != self._state:
                self._snapshot_prev()
                self._state = state
                self._six = mapped
                self._text = new_text
                self._content_t0 = now
                if mapped == DONE:
                    self._done_t0 = now
                changed = True
        elif kind == "visible":
            if bool(payload) != self._visible:
                self._visible = bool(payload)
                if not self._visible and self._hwnd:
                    _user32.ShowWindow(wintypes.HWND(self._hwnd), SW_HIDE)
                elif self._visible:
                    self._pop_t0 = now
                self._dirty = True
        elif kind == "expanded":
            if bool(payload) != self._expanded:
                self._snapshot_prev()
                self._expanded = bool(payload)
                self._content_t0 = now
                changed = True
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
                self._snapshot_prev()
                self._confirm = q or None
                if self._confirm:
                    self._confirm_total = float(timeout) if timeout is not None else CONFIRM_TIMEOUT_S
                    self._confirm_started = now
                    self._confirm_deadline = now + self._confirm_total
                else:
                    self._confirm_deadline = None
                self._content_t0 = now
                changed = True
        if changed:
            self._dirty = True
            tw, th = self._measure()
            if self._reduced:
                self._spring.snap(tw, th)
            else:
                self._spring.set_target(tw, th)

    def _drain(self) -> None:
        while True:
            try:
                kind, payload = self._cmd.get_nowait()
            except queue.Empty:
                return
            self._apply(kind, payload)

    def _expire_confirm(self, now: float) -> None:
        if self._confirm and self._confirm_deadline is not None and now >= self._confirm_deadline:
            self._snapshot_prev()
            self._confirm = None
            self._confirm_deadline = None
            self._content_t0 = now
            self._dirty = True
            tw, th = self._measure()
            if self._reduced:
                self._spring.snap(tw, th)
            else:
                self._spring.set_target(tw, th)
            self._safe(lambda: self.on_confirm(False))

    def _morphing(self) -> bool:
        return bool(self._spring.active)

    def _fading(self, now: float) -> bool:
        return self._content_t0 >= 0 and (now - self._content_t0) < CONTENT_FADE_S

    def _pop_active(self, now: float) -> bool:
        return (not self._reduced) and (now - self._pop_t0) < POP_S

    def _done_anim_active(self, now: float) -> bool:
        return (not self._reduced) and self._six == DONE and (now - self._done_t0) < CHECK_S + 0.05

    def _needs_animation(self) -> bool:
        return self._six in ANIMATED_STATES or bool(self._confirm)

    def _loop(self) -> None:
        ensure_dpi_aware()
        while True:
            now = time.monotonic()
            self._expire_confirm(now)
            animating = (self._needs_animation() and not self._reduced) or self._morphing() or self._fading(now) \
                or self._pop_active(now) or self._done_anim_active(now)
            if not animating and not self._dirty:
                try:
                    kind, payload = self._cmd.get(timeout=0.08)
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
            animating = (self._needs_animation() and not self._reduced) or self._morphing() or self._fading(now) \
                or self._pop_active(now) or self._done_anim_active(now)
            if self._dirty or animating:
                if self._dirty or now - self._last_frame_at >= FRAME_S:
                    self._render(now)
                    self._last_frame_at = now
            if animating:
                time.sleep(0.004)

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
        elif hit == "no":
            q = self._confirm
            self._cmd.put(("confirm", (None, None)))
            if q:
                self._safe(lambda: self.on_confirm(False))
        elif hit == "toggle":
            self._cmd.put(("expanded", not self._expanded))
        elif hit == "quit":
            self._safe(self.on_quit)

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
    def _render(self, now: float) -> None:
        if not self._hwnd or self._gdi is None:
            return
        self._dirty = False
        if self._spring.active:
            dt = max(1.0 / 240.0, min(0.05, now - self._last_frame_at if self._last_frame_at else FRAME_S))
            self._spring.update(dt)
        W = max(8, int(round(self._spring.w)))
        H = max(8, int(round(self._spring.h)))
        radius = radius_for_height(self._spring.h)
        kind = self._kind()
        phase = now - self._phase0
        t = 1.0 if self._content_t0 < 0 else clamp((now - self._content_t0) / CONTENT_FADE_S)
        pop = 1.0 if self._reduced else clamp((now - self._pop_t0) / POP_S)
        done_t = clamp((now - self._done_t0) / CHECK_S) if self._six == DONE else 1.0
        confirm_elapsed = max(0.0, now - self._confirm_started) if self._confirm else 0.0
        animating = ((self._needs_animation() and not self._reduced) or self._morphing()
                     or self._fading(now) or self._pop_active(now) or self._done_anim_active(now))
        key = (W, H, round(radius, 2), kind, self._six, self._text, self._live, self._confirm, self._max,
               self._level, self._hover, self._pressed)
        capsule: Image.Image
        if not animating and not self._hover and not self._pressed and t >= 1.0 and key in self._static_cache:
            capsule = self._static_cache[key]
        else:
            capsule = build_island_image(
                self._six, self._text, phase, width=W, height=H,
                expanded=self._expanded or kind == "controls", live=self._live,
                confirm=self._confirm, max_mode=self._max, hover=self._hover, pressed=self._pressed,
                level=self._level, radius=radius, content_t=t,
                prev=self._prev if t < 1.0 else None, pop_t=pop,
                confirm_timeout=self._confirm_total, confirm_elapsed=confirm_elapsed,
                done_t=done_t, reduced=self._reduced,
            )
            if not animating and not self._hover and not self._pressed and t >= 1.0:
                if len(self._static_cache) > 32:
                    self._static_cache.clear()
                self._static_cache[key] = capsule
        # Canvas: capsule centred horizontally, top fixed at BLEED_TOP (12 px from screen top).
        ox = (CANVAS_W - W) // 2
        oy = BLEED_TOP
        canvas = Image.new("RGBA", (CANVAS_W, CANVAS_H), (0, 0, 0, 0))
        canvas.alpha_composite(capsule, (ox, oy))
        self._regions = [(name, rx + ox, ry + oy, rw, rh) for name, rx, ry, rw, rh in regions_for(kind, W, H)]
        if not self._visible:
            _user32.ShowWindow(wintypes.HWND(self._hwnd), SW_HIDE)
            return
        if not getattr(self, "_shown", False):
            self._shown = True
            _user32.ShowWindow(wintypes.HWND(self._hwnd), SW_SHOWNOACTIVATE)
        left, top, screen_w, _h = _primary_monitor_rect()
        win_x = left + max(0, (screen_w - CANVAS_W) // 2)
        win_y = top + ISLAND_TOP_OFFSET - BLEED_TOP
        if getattr(self, "_win_pos", None) != (win_x, win_y):
            self._win_pos = (win_x, win_y)
            _user32.SetWindowPos(wintypes.HWND(self._hwnd), wintypes.HWND(-1), win_x, win_y, CANVAS_W, CANVAS_H, 0x0010)
        self._gdi.upload(self._hwnd, canvas, win_x, win_y)
