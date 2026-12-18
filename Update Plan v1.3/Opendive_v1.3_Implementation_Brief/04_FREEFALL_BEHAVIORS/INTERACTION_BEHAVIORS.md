# Freefall behaviors required in Opendive

## 1. Separate decider and planner
- Decider: classifies intent, decides whether a direct command, tool action, or multi-step plan is needed, and selects the appropriate route.
- Planner: generates ordered executable steps for tasks that need reasoning.
- Separate role settings, model IDs, latency logs, and failure handling.
- Avoid invoking the planner for deterministic instant commands.

## 2. Line-by-line dispatch
- Parse structured planner output incrementally.
- Validate each completed command against schema and policy.
- Dispatch immediately when safe; show each action as it is dispatched.
- Buffer incomplete/invalid lines.
- On parse error, stop dispatch and request repair; never execute malformed text as a shell command.
- For risky actions, pause at the approval gate.

## 3. Instant commands without a model
At minimum support:
- Scroll up/down and page up/down.
- Next/previous browser tab.
- Open/activate a configured app by name.
- Type text into the focused control.
- Basic navigation/back/forward where the active app adapter supports it.
- Stop current action.
These commands must be deterministic, local, and fast. Show a visible indication that no model call was made.

## 4. Benchmark-list auto selection
Use the curated benchmark data defined in `03_CORE_SLICE`. Do not use a vague "discover model capabilities" approach. Expose the selected model and reason.

## 5. Diagnostics
Provide CLI or equivalent commands:
- `opendive doctor`
- `opendive doctor --ping`
- `opendive doctor --json`
`doctor --ping` must ping configured provider endpoints with bounded timeouts and report latency/status without exposing secrets.

Generate `readiness.json` with:
- app version/build
- Python runtime/brain status
- provider connectivity status
- selected decider/planner model IDs
- voice engine status
- Windows adapter availability
- permissions status
- timestamp and actionable errors
Do not include credentials or personal content.

## 6. Six-clocks timing log
Instrument six distinct timings for each request:
1. user input received
2. decider started/completed
3. planner first token / completed
4. first command dispatched
5. tool action completed
6. final response rendered
Also record provider request duration and voice STT/TTS durations as named sub-spans. Use monotonic timestamps; correlate events with a request ID. Display a compact timing breakdown in diagnostics.

## 7. Windows accessibility references
Implement Windows UI Automation (UIA) tree inspection.
- Expose visible, interactable elements as stable per-snapshot references such as `#1`, `#2`, `#3`.
- Each reference maps to automation ID, control type, name, bounds, enabled state, and supported patterns where available.
- Refresh references when the UI tree changes; reject stale references.
- Agent actions must target a current reference and verify the resulting state.
- Do not infer hidden controls or expose password field contents.
