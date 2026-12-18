# M3 — Opendive visual identity and concrete UI rules

## Visual identity
Use the Opendive website's restrained, dark, technical identity as the reference. Apply one accent hue and its lighter/darker shades consistently; do not introduce unrelated accent colors per component.

## Design tokens (starting values; validate against website)
- Background: `#08090B`
- Surface 1: `#101216`
- Surface 2: `#171A20`
- Border: `#252A32`
- Primary text: `#F2F4F7`
- Secondary text: `#A3AAB5`
- Accent: `#8FA8FF`
- Accent hover: `#A9BCFF`
- Success/warning/error use restrained semantic colors only where meaning requires them.

Typography:
- Use Inter or the existing website font if licensed and available.
- Page title 24–28 px, section title 16–18 px, body 14–15 px, metadata 12–13 px.
- Avoid thin weights for body text. Use clear hierarchy and line-height.

## Explicit anti-slop rules
- No decorative arrows, sparkle icons, AI-face motifs, random gradients, neon glow, or glow-on-every-card.
- No oversized pill/capsule controls. Use modest radii (6–10 px) and clear rectangular hierarchy.
- No excessive glassmorphism or blurred panels.
- Shadows must stay within the same hue family as the surface; use subtle elevation only.
- Icons must come from one consistent library (Lucide or equivalent), same stroke weight and optical size. No emoji as primary controls.
- No fake metrics, placeholder charts, fake progress, decorative status indicators, or controls that do nothing.
- Keep spacing on an 8 px grid, align baselines, and use consistent panel widths.
- Maintain strong contrast, visible keyboard focus, and reduced-motion support.

## Required screens
Chat; Models & Providers; Agent workspace; Voice; Activity/Diagnostics; Workflows; MCP Server/Integrations; Settings; Dynamic Island settings; Installer wizard.

Preserve existing Dynamic Island behavior and Workflows/MCP functionality. Do not redesign away existing working features.
