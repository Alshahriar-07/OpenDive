"""GENERATED from design/tokens.json by design/gen_tokens.py. Do not edit."""

BLACK = (6, 8, 12)
GRAPHITE = (18, 22, 29)
CLOUD = (244, 247, 251)
BLUE = (37, 99, 235)

# Opacity tokens (apply to one of the four colors above, never a new color).
ALPHA_TEXT_SECONDARY = 0.62
ALPHA_TEXT_TERTIARY = 0.45
ALPHA_BORDER = 0.07
ALPHA_BORDER_STRONG = 0.14
ALPHA_RING = 0.1
ALPHA_HOVER = 0.05
ALPHA_ACTIVE = 0.07
ALPHA_PRESSED = 0.07
ALPHA_OVERLAY = 0.8
ALPHA_BLUE_SOFT = 0.14

# Radii (px), layout and motion (ms / curve).
RADIUS_CONTROL = 7
RADIUS_CARD = 10
RADIUS_PANEL = 10
RADIUS_CHIP = 6
RADIUS_ISLAND_COMPACT = 18
RADIUS_ISLAND_EXPANDED = 30
RADIUS_CURSOR_BAR = 16
DUR_FAST = 120
DUR_BASE = 220
DUR_SLOW = 360
DUR_MORPH = 560
HOVER_SCALE = 1.03
PRESS_SCALE = 0.96
CONTENT_BLUR = 6
ISLAND_IDLE_W = 136
ISLAND_IDLE_H = 36
ISLAND_LISTENING_W = 176
ISLAND_EXPANDED_W = 372
ISLAND_WORKING_H = 72
ISLAND_CONTROLS_H = 118
ISLAND_CONFIRM_H = 135
ISLAND_RADIUS_COMPACT = 18
ISLAND_RADIUS_EXPANDED = 30
ISLAND_TOP_OFFSET = 12
ISLAND_CONFIRM_SECONDS = 8
HOTKEY_DOUBLE_TAP_MS = 280
CURSOR_BAR_FONT = 13
CURSOR_BAR_MAX_LINES = 3
CURSOR_BAR_OFFSET = 18
CURSOR_BAR_LAG_MS = 120
CURSOR_BAR_MAX_W = 360
PULSE_MAX_MS = 600


def over(base: tuple[int, int, int], color: tuple[int, int, int], alpha: float) -> tuple[int, int, int]:
    """Flatten `color` at `alpha` over an opaque `base` (opacity shades only)."""
    return tuple(int(round(b + (c - b) * alpha)) for b, c in zip(base, color))  # type: ignore[return-value]
