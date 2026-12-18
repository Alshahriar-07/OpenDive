# M1 — Working brain and first task

M1 contains only:
1. Freefall source audit and upstream integration.
2. Provider lifecycle, real chat reply, manual model selection, benchmark-list auto selection.
3. Offline heuristic decider by default (`local` behavior); planner model is separately configurable.
4. First end-to-end agent loop and a reliable Windows fixture app.
5. `doctor`, `doctor --ping`, `readiness.json`.

## Free-tier design
- Decider default is deterministic/offline heuristic. It must classify common intents and instant commands without a key or model call.
- Planner can use a configured free-tier provider or a local model. Never silently incur a paid request.
- On HTTP 429: classify the provider/model as rate-limited; try the next eligible provider from the user's configured free-provider fallback order. Show a visible banner/event naming the fallback provider and model. Never silently switch. If no fallback is configured, stop and explain how to continue.
- Retry only with bounded backoff and a request budget. Avoid retry storms.
- Manual model choice never silently changes. Auto mode may fall back only with visible notice and recorded reason.

## Notepad fixture app
Create a small Opendive-owned Windows test application, analogous to Freefall's FixtureApp. It must have:
- deterministic window title and controls
- named text input, button, checkbox, list, and status label
- stable automation IDs and predictable UIA tree
- test actions such as enter text, submit, toggle, and report state
- a test mode that resets to a known state
Use this app for CI/integration tests. Also run a separate smoke test against Windows 11 Store Notepad, including its tabbed UI, but do not make Store Notepad the sole CI fixture.

## M1 acceptance evidence
- provider connection test and real chat response
- selected exact model ID visible in request diagnostics
- 429 fallback test with visible user notification
- offline decider test with network disabled and no key configured
- planner opens fixture app, enters text, and verifies resulting state
- `doctor --ping` output and generated `readiness.json`
- Freefall parity matrix and v1.1 feature compatibility report

Stop after M1. Do not begin M2 until user reviews evidence.
