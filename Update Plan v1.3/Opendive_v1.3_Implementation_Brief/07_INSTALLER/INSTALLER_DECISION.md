# Windows installer decision

## Product requirement
Create a custom bootstrapper/wizard with a distinctive futuristic, polished visual identity inspired by the quality and pacing of Opera GX — not a clone of its branding or assets.

## Technology decision
Use a custom Windows desktop bootstrapper built with the existing app's compatible Windows stack if it can reliably support:
- branded animated wizard UI
- signed/verified payload downloads
- install path selection
- component selection
- progress, cancel, retry, rollback
- prerequisite checks
- upgrade/uninstall
- Terms and Privacy screens
If the current stack cannot deliver reliable installation/rollback, use a dedicated installer framework (evaluate WiX Toolset Burn or Inno Setup for packaging) and keep the branded bootstrapper as the front-end. Record the selected technology and rationale before implementation.

## Required screens
1. Welcome / product identity
2. System compatibility check
3. Terms of Use + Privacy Policy (scrollable, links, explicit acceptance)
4. Install location
5. Components (app, Python brain/runtime, voice model optional download)
6. Download/install progress with per-component status
7. Complete / launch Opendive

## Visual direction
- Dark graphite base, restrained accent color, high contrast.
- Large clear typography; one primary action per screen.
- Distinct progress stages and meaningful motion, never decorative motion that blocks installation.
- Consistent spacing/grid, clear focus states, keyboard navigation, reduced-motion support.
- No fake buttons, fake percentages, or simulated progress.
- Errors must explain what failed and offer retry/log details.

## Signing and SmartScreen
- Unsigned Windows executables may trigger SmartScreen warnings. Do not claim otherwise.
- Prefer Authenticode signing with a legitimate code-signing certificate and timestamping.
- If signing is not available for this release, disclose that the installer is unsigned and provide published SHA-256 hashes and a trusted release page. Do not advise users to bypass security warnings.
- Verify downloaded payload hashes before installation.
