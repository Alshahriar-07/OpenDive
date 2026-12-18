# M2 — Agent modes and interruption controls

Implement four explicit modes plus Dry-run:

1. **Dry-run:** plan and preview actions, but do not execute. Default mode for first run and risky tasks.
2. **Background:** prefer Windows UI Automation/control patterns and app APIs; do not move the physical mouse or steal keyboard focus. If UIA cannot perform an action, report limitation and ask before switching to Drive.
3. **Drive:** visible computer control using mouse/keyboard/pixel targeting. Show a clear active-control indicator and current target.
4. **Guide:** observe and explain/coach the user; do not take control or execute actions unless the user explicitly changes mode.
5. **Private:** a capture privacy setting that can be combined with permitted modes; capture only the selected app/window.

## Emergency and pause behavior
- Press `Esc` twice within a short configurable interval (default 700 ms) to stop the current agent task.
- A single `Esc` cancels the current pending action/dialog where appropriate; do not accidentally stop on one press.
- Detect physical mouse movement during Drive. Pause automation immediately, preserve task state, and show Resume/Stop controls. Do not fight the user's mouse.
- Always show a persistent Stop button and a visible current mode.
- Stop must cancel pending model/tool work and prevent queued commands from dispatching.
- Add tests for double-Esc, single-Esc, mouse movement pause, resume and cancellation race conditions.
