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


def hex_to_rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def write_css() -> None:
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

    def rgba(color: str, alpha_key: str) -> str:
        return f"rgba(var(--{color}-rgb), {A[alpha_key]})"

    lines += [
        f"  --text-secondary: {rgba('cloud', 'text-secondary')};",
        f"  --text-tertiary: {rgba('cloud', 'text-tertiary')};",
        f"  --border: {rgba('cloud', 'border')};",
        f"  --border-strong: {rgba('cloud', 'border-strong')};",
        f"  --hover: {rgba('cloud', 'hover')};",
        f"  --pressed: {rgba('cloud', 'pressed')};",
        f"  --glass: {rgba('black', 'glass')};",
        f"  --glass-raised: {rgba('graphite', 'glass-raised')};",
        f"  --blue-soft: {rgba('blue', 'blue-soft')};",
        f"  --black-soft: {rgba('black', 'black-soft')};",
        f"  --radius-control: {R['control']}px;",
        f"  --radius-card: {R['card']}px;",
        f"  --radius-panel: {R['panel']}px;",
        f"  --radius-pill: {R['pill']}px;",
        f"  --font-sans: {T['family-sans']};",
        f"  --font-mono: {T['family-mono']};",
        f"  --fs-12: {T['sizes'][0]}px;",
        f"  --fs-13: {T['sizes'][1]}px;",
        f"  --fs-15: {T['sizes'][2]}px;",
        f"  --fs-17: {T['sizes'][3]}px;",
        f"  --fs-22: {T['sizes'][4]}px;",
        f"  --fs-28: {T['sizes'][5]}px;",
        f"  --ease-enter: {M['enter']};",
        f"  --ease-leave: {M['leave']};",
        f"  --dur-hover: {M['hover']}ms;",
        f"  --dur-panel: {M['panel']}ms;",
        f"  --dur-morph: {M['morph']}ms;",
        f"  --press-scale: {M['press-scale']};",
        "".join(f"  --space-{n}: {n}px;\n" for n in S["steps"]),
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
        '"""GENERATED from design/tokens.json by design/gen_tokens.py. Do not edit."""',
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
        f"ALPHA_HOVER = {A['hover']}",
        f"ALPHA_PRESSED = {A['pressed']}",
        f"ALPHA_GLASS = {A['glass']}",
        f"ALPHA_GLASS_RAISED = {A['glass-raised']}",
        "",
        "# Radii (px) and motion (ms / curve).",
        f"RADIUS_CONTROL = {R['control']}",
        f"RADIUS_CARD = {R['card']}",
        f"RADIUS_PANEL = {R['panel']}",
        f"RADIUS_PILL = {R['pill']}",
        f"DUR_HOVER = {M['hover']}",
        f"DUR_PANEL = {M['panel']}",
        f"DUR_MORPH = {M['morph']}",
        f"PRESS_SCALE = {M['press-scale']}",
        f"PULSE_MAX_MS = {M['pulse-max']}",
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
        f'  <SolidColorBrush x:Key="Hover" Color="{{StaticResource CloudColor}}" Opacity="{A["hover"]}" />',
        f'  <SolidColorBrush x:Key="Pressed" Color="{{StaticResource CloudColor}}" Opacity="{A["pressed"]}" />',
        f'  <SolidColorBrush x:Key="BlueSoft" Color="{{StaticResource BlueColor}}" Opacity="{A["blue-soft"]}" />',
        f'  <SolidColorBrush x:Key="BlackSoft" Color="{{StaticResource BlackColor}}" Opacity="{A["black-soft"]}" />',
        f'  <CornerRadius x:Key="RadiusControl">{R["control"]}</CornerRadius>',
        f'  <CornerRadius x:Key="RadiusCard">{R["card"]}</CornerRadius>',
        f'  <CornerRadius x:Key="RadiusPanel">{R["panel"]}</CornerRadius>',
        f'  <CornerRadius x:Key="RadiusPill">{R["pill"]}</CornerRadius>',
        '  <FontFamily x:Key="FontSans">Geist, Segoe UI</FontFamily>',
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
