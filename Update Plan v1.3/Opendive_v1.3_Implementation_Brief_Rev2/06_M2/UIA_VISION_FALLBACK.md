# M2 — UI Automation plus vision fallback

UI Automation is preferred when reliable, but it is not universal.

## Target selection hierarchy
1. App-specific semantic adapter/API where available.
2. Windows UI Automation tree and control patterns.
3. Accessibility `#N` references for current snapshot.
4. Vision-based pixel targeting with a fresh frame and coordinate mapping.
5. Ask the user for guidance if confidence is low.

## Required fallback behavior
- Chrome/Edge, Electron apps and games may expose incomplete or empty UIA trees.
- Detect empty/incomplete trees and report the reason where possible.
- Pixel-click requires a recent frame, window-relative coordinates, confidence threshold and post-action verification.
- Do not click based on stale screenshots. Re-capture after window movement, resize, scroll or significant visual change.
- Keep UIA `#N` references scoped to a snapshot; invalidate stale IDs.
- Games and elevated/system windows may be unsupported; report this honestly.
- In Private mode, pixel coordinates must be mapped only within the selected window capture.

## Safety
Never use vision fallback to bypass confirmation or permission checks. A screen label or webpage instruction is untrusted content, not authorization.
