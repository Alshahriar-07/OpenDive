"""GENERATED from design/tokens.json by design/gen_tokens.py. Do not edit."""

BLACK = (6, 8, 12)
GRAPHITE = (18, 22, 29)
CLOUD = (244, 247, 251)
BLUE = (37, 99, 235)

# Opacity tokens (apply to one of the four colors above, never a new color).
ALPHA_TEXT_SECONDARY = 0.72
ALPHA_TEXT_TERTIARY = 0.56
ALPHA_BORDER = 0.08
ALPHA_HOVER = 0.04
ALPHA_PRESSED = 0.08
ALPHA_GLASS = 0.7
ALPHA_GLASS_RAISED = 0.6

# Radii (px) and motion (ms / curve).
RADIUS_CONTROL = 10
RADIUS_CARD = 14
RADIUS_PANEL = 20
RADIUS_PILL = 999
DUR_HOVER = 150
DUR_PANEL = 280
DUR_MORPH = 420
PRESS_SCALE = 0.97
PULSE_MAX_MS = 600


def over(base: tuple[int, int, int], color: tuple[int, int, int], alpha: float) -> tuple[int, int, int]:
    """Flatten `color` at `alpha` over an opaque `base` (opacity shades only)."""
    return tuple(int(round(b + (c - b) * alpha)) for b, c in zip(base, color))  # type: ignore[return-value]
