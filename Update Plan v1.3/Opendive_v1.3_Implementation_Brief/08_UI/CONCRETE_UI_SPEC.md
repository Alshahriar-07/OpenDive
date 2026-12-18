# Concrete UI specification — no generic "premium UI" instruction

## App shell
- Fixed left navigation rail: Chat, Agent, Voice, Models & Providers, Activity, Settings.
- Main content uses a consistent 12-column grid, 8px spacing scale, clear page title/subtitle, and one dominant primary action.
- Persistent bottom/side status area: active model, provider state, voice state, agent state.
- No excessive gradients, random glass panels, tiny low-contrast text, oversized pill buttons, arbitrary decorative arrows, or fake charts.
- Use one icon library consistently (Lucide or equivalent); no emoji as primary UI icons.
- Minimum body text 14px at 100% scaling; accessible contrast and visible keyboard focus.

## Screens required
1. **Chat**: conversation, composer, attachment action only if functional, model selector, provider status, streaming state, retry/error state.
2. **Models & Providers**: provider cards, credential status, Test Connection, model list, manual selection, Auto mode preference, benchmark date and selected-model explanation.
3. **Agent workspace**: task input, dry-run/execute switch, decider/planner indicators, live plan, line-by-line action queue, approval cards, Stop button, observed result and verification.
4. **Voice**: Push-to-talk and Live Mode controls, mic indicator, STT engine selector, TTS engine selector, transcript preview, latency indicators, permission/privacy explanation.
5. **Activity/Diagnostics**: request timeline, six-clock breakdown, `doctor --ping` status, readiness report, redacted audit log, copy diagnostics.
6. **Settings**: startup behavior, permissions, privacy, theme, keyboard shortcuts, logs/export, updates.
7. **Installer wizard**: screens defined in installer spec.

## Interaction rules
- Every clickable control must have a real action or be visibly disabled with a reason.
- Every async action has loading, success, and failure states.
- Do not clear user input on transient failures.
- Do not silently change selected models/providers.
- Show whether a response came from a model or a deterministic instant command.
- Maintain consistent navigation, focus, hover, pressed, disabled, and error states.

## Visual QA
Capture screenshots at 100%, 125%, and 150% Windows scaling and common 1366×768 and 1920×1080 resolutions. Test keyboard-only navigation and high-contrast mode.
