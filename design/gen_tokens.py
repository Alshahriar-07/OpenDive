"""Generate the per-platform design token files from design/tokens.json.

Outputs:
  src/opendive/desktop/web/tokens.css        CSS custom properties (web UI)
  src/opendive/desktop/design_tokens.py       RGB tuples / timings (overlay, island)
  clients/windows/installer-wizard/Tokens.xaml  WPF ResourceDictionary (installer)

Run from the repository root:
    .venv/Scripts/python.exe design/gen_tokens.py
"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = json.loads((ROOT / "tokens.json").read_text(encoding="utf-8"))
C = DATA["color"]
A = DATA["alpha"]
R = DATA["radius"]
M = DATA["motion"]
T = DATA["type"]
S = DATA["space"]
L = DATA["layout"]
I = DATA["island"]
H = DATA["hotkey"]
CB = DATA["cursor-bar"]


def hex_to_rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def write_css() -> None:
    def rgba(color: str, alpha_key: str) -> str:
        return f"rgba(var(--{color}-rgb), {A[alpha_key]})"

    lines = [
        "/* GENERATED from design/tokens.json by design/gen_tokens.py. Do not edit. */",
        ":root {",
        f"  --black: {C['black']};",
        f"  --graphite: {C['graphite']};",
        f"  --cloud: {C['cloud']};",
        f"  --blue: {C['blue']};",
    ]
    for name in ("black", "graphite", "cloud", "blue"):
        r, g, b = hex_to_rgb(C[name])
        lines.append(f"  --{name}-rgb: {r}, {g}, {b};")
    lines += [
        f"  --text-secondary: {rgba('cloud', 'text-secondary')};",
        f"  --text-tertiary: {rgba('cloud', 'text-tertiary')};",
        f"  --text-placeholder: {rgba('cloud', 'text-placeholder')};",
        f"  --border: {rgba('cloud', 'border')};",
        f"  --border-strong: {rgba('cloud', 'border-strong')};",
        f"  --ring: {rgba('cloud', 'ring')};",
        f"  --hover: {rgba('cloud', 'hover')};",
        f"  --active: {rgba('cloud', 'active')};",
        f"  --pressed: {rgba('cloud', 'pressed')};",
        f"  --disabled: {rgba('cloud', 'disabled')};",
        f"  --overlay: {rgba('black', 'overlay')};",
        f"  --blue-soft: {rgba('blue', 'blue-soft')};",
        f"  --blue-ring: {rgba('blue', 'blue-ring')};",
        f"  --black-soft: {rgba('black', 'black-soft')};",
        f"  --switch-off: {rgba('cloud', 'switch-off')};",
        f"  --radius-control: {R['control']}px;",
        f"  --radius-card: {R['card']}px;",
        f"  --radius-panel: {R['panel']}px;",
        f"  --radius-chip: {R['chip']}px;",
        f"  --radius-pill: {R['pill']}px;",
        f"  --radius-island-compact: {R['island-compact']}px;",
        f"  --radius-island-expanded: {R['island-expanded']}px;",
        f"  --radius-cursor-bar: {R['cursor-bar']}px;",
        f"  --font-sans: {T['family-sans']};",
        f"  --font-mono: {T['family-mono']};",
        f"  --fs-base: {T['base']}px;",
    ]
    for size in T["sizes"]:
        lines.append(f"  --fs-{size}: {size}px;")
    lines += [
        f"  --lh: {T['line-height']};",
        f"  --ease-spring: {M['spring']};",
        f"  --ease-out: {M['out']};",
        f"  --dur-fast: {M['fast']}ms;",
        f"  --dur-base: {M['base']}ms;",
        f"  --dur-slow: {M['slow']}ms;",
        f"  --dur-page: {M['page']}ms;",
        f"  --dur-morph: {M['morph']}ms;",
        f"  --hover-scale: {M['hover-scale']};",
        f"  --press-scale: {M['press-scale']};",
        f"  --stagger: {M['stagger']}ms;",
        f"  --page-shift: {M['page-shift']}px;",
        f"  --content-blur: {M['content-blur']}px;",
        *[f"  --space-{n}: {n}px;" for n in S["steps"]],
        f"  --sidebar-w: {L['sidebar']}px;",
        f"  --settings-nav-w: {L['settings-nav']}px;",
        f"  --control-h: {L['control-height']}px;",
        f"  --pill-h: {L['pill-height']}px;",
        f"  --toggle-w: {L['toggle-width']}px;",
        f"  --toggle-h: {L['toggle-height']}px;",
        f"  --toggle-knob: {L['toggle-knob']}px;",
        f"  --sidebar-item-h: {L['sidebar-item-height']}px;",
        f"  --settings-item-h: {L['settings-item-height']}px;",
        f"  --icon-size: {L['icon']}px;",
        "}",
        "",
    ]
    out = ROOT.parent / "src" / "opendive" / "desktop" / "web" / "tokens.css"
    out.write_text("\n".join(lines), encoding="utf-8")
    docs_out = ROOT.parent / "docs" / "tokens.css"
    if docs_out.parent.exists():
        docs_out.write_text("\n".join(lines), encoding="utf-8")


def write_python() -> None:
    black, graphite, cloud, blue = (hex_to_rgb(C[k]) for k in ("black", "graphite", "cloud", "blue"))
    lines = [
        '"' * 3 + "GENERATED from design/tokens.json by design/gen_tokens.py. Do not edit." + '"' * 3,
        "",
        f"BLACK = {black}",
        f"GRAPHITE = {graphite}",
        f"CLOUD = {cloud}",
        f"BLUE = {blue}",
        "",
        "# Opacity tokens (apply to one of the four colors above, never a new color).",
        f"ALPHA_TEXT_SECONDARY = {A['text-secondary']}",
        f"ALPHA_TEXT_TERTIARY = {A['text-tertiary']}",
        f"ALPHA_BORDER = {A['border']}",
        f"ALPHA_BORDER_STRONG = {A['border-strong']}",
        f"ALPHA_RING = {A['ring']}",
        f"ALPHA_HOVER = {A['hover']}",
        f"ALPHA_ACTIVE = {A['active']}",
        f"ALPHA_PRESSED = {A['pressed']}",
        f"ALPHA_OVERLAY = {A['overlay']}",
        f"ALPHA_BLUE_SOFT = {A['blue-soft']}",
        "",
        "# Radii (px), layout and motion (ms / curve).",
        f"RADIUS_CONTROL = {R['control']}",
        f"RADIUS_CARD = {R['card']}",
        f"RADIUS_PANEL = {R['panel']}",
        f"RADIUS_CHIP = {R['chip']}",
        f"RADIUS_ISLAND_COMPACT = {R['island-compact']}",
        f"RADIUS_ISLAND_EXPANDED = {R['island-expanded']}",
        f"RADIUS_CURSOR_BAR = {R['cursor-bar']}",
        f"DUR_FAST = {M['fast']}",
        f"DUR_BASE = {M['base']}",
        f"DUR_SLOW = {M['slow']}",
        f"DUR_MORPH = {M['morph']}",
        f"HOVER_SCALE = {M['hover-scale']}",
        f"PRESS_SCALE = {M['press-scale']}",
        f"CONTENT_BLUR = {M['content-blur']}",
        f"ISLAND_IDLE_W = {I['idle-width']}",
        f"ISLAND_IDLE_H = {I['idle-height']}",
        f"ISLAND_LISTENING_W = {I['listening-width']}",
        f"ISLAND_EXPANDED_W = {I['expanded-width']}",
        f"ISLAND_WORKING_H = {I['working-height']}",
        f"ISLAND_CONTROLS_H = {I['controls-height']}",
        f"ISLAND_CONFIRM_H = {I['confirm-height']}",
        f"ISLAND_RADIUS_COMPACT = {I['radius-compact']}",
        f"ISLAND_RADIUS_EXPANDED = {I['radius-expanded']}",
        f"ISLAND_TOP_OFFSET = {I['top-offset']}",
        f"ISLAND_CONFIRM_SECONDS = {I['confirm-seconds']}",
        f"HOTKEY_DOUBLE_TAP_MS = {H['double-tap-ms']}",
        f"CURSOR_BAR_FONT = {CB['font-size']}",
        f"CURSOR_BAR_MAX_LINES = {CB['max-lines']}",
        f"CURSOR_BAR_OFFSET = {CB['offset']}",
        f"CURSOR_BAR_LAG_MS = {CB['lag-ms']}",
        f"CURSOR_BAR_MAX_W = {CB['max-width']}",
        f"PULSE_MAX_MS = {M.get('pulse-max', 600)}",
        "",
        "",
        "def over(base: tuple[int, int, int], color: tuple[int, int, int], alpha: float) -> tuple[int, int, int]:",
        '    """Flatten `color` at `alpha` over an opaque `base` (opacity shades only)."""',
        "    return tuple(int(round(b + (c - b) * alpha)) for b, c in zip(base, color))  # type: ignore[return-value]",
        "",
    ]
    out = ROOT.parent / "src" / "opendive" / "desktop" / "design_tokens.py"
    out.write_text("\n".join(lines), encoding="utf-8")


def write_xaml() -> None:
    lines = [
        "<!-- GENERATED from design/tokens.json by design/gen_tokens.py. Do not edit. -->",
        '<ResourceDictionary xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation"',
        '                    xmlns:x="http://schemas.microsoft.com/winfx/2006/xaml">',
        f'  <Color x:Key="BlackColor">{C["black"]}</Color>',
        f'  <Color x:Key="GraphiteColor">{C["graphite"]}</Color>',
        f'  <Color x:Key="CloudColor">{C["cloud"]}</Color>',
        f'  <Color x:Key="BlueColor">{C["blue"]}</Color>',
        '  <SolidColorBrush x:Key="Black" Color="{StaticResource BlackColor}" />',
        '  <SolidColorBrush x:Key="Graphite" Color="{StaticResource GraphiteColor}" />',
        '  <SolidColorBrush x:Key="Cloud" Color="{StaticResource CloudColor}" />',
        '  <SolidColorBrush x:Key="Blue" Color="{StaticResource BlueColor}" />',
        f'  <SolidColorBrush x:Key="CloudSecondary" Color="{{StaticResource CloudColor}}" Opacity="{A["text-secondary"]}" />',
        f'  <SolidColorBrush x:Key="CloudTertiary" Color="{{StaticResource CloudColor}}" Opacity="{A["text-tertiary"]}" />',
        f'  <SolidColorBrush x:Key="Border" Color="{{StaticResource CloudColor}}" Opacity="{A["border"]}" />',
        f'  <SolidColorBrush x:Key="BorderStrong" Color="{{StaticResource CloudColor}}" Opacity="{A["border-strong"]}" />',
        f'  <SolidColorBrush x:Key="Ring" Color="{{StaticResource CloudColor}}" Opacity="{A["ring"]}" />',
        f'  <SolidColorBrush x:Key="Hover" Color="{{StaticResource CloudColor}}" Opacity="{A["hover"]}" />',
        f'  <SolidColorBrush x:Key="Pressed" Color="{{StaticResource CloudColor}}" Opacity="{A["active"]}" />',
        f'  <SolidColorBrush x:Key="BlueSoft" Color="{{StaticResource BlueColor}}" Opacity="{A["blue-soft"]}" />',
        f'  <SolidColorBrush x:Key="BlackSoft" Color="{{StaticResource BlackColor}}" Opacity="{A["black-soft"]}" />',
        f'  <CornerRadius x:Key="RadiusControl">{R["control"]}</CornerRadius>',
        f'  <CornerRadius x:Key="RadiusCard">{R["card"]}</CornerRadius>',
        f'  <CornerRadius x:Key="RadiusPanel">{R["panel"]}</CornerRadius>',
        f'  <CornerRadius x:Key="RadiusPill">{R["pill"]}</CornerRadius>',
        '  <FontFamily x:Key="FontSans">Inter, Segoe UI</FontFamily>',
        "  <sys:Double xmlns:sys=\"clr-namespace:System;assembly=mscorlib\" x:Key=\"ControlHeight\">30</sys:Double>",
        "</ResourceDictionary>",
        "",
    ]
    out = ROOT.parent / "clients" / "windows" / "installer-wizard" / "Tokens.xaml"
    out.write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    write_css()
    write_python()
    write_xaml()
    print("tokens generated")
