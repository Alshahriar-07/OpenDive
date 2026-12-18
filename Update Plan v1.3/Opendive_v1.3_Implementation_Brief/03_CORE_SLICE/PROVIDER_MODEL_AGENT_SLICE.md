# First vertical slice: provider → model → agent

This is the first implementation milestone. Do not spend the first milestone polishing animations or building system inventory.

## A. Provider lifecycle
Each provider must have explicit states:
`Not configured → Saved / untested → Testing → Connected` or a precise failure state (`Invalid key`, `Unauthorized`, `Rate limited`, `Network error`, `Model unavailable`).
- Save credentials securely using Windows Credential Manager/DPAPI-backed storage.
- Never show a saved provider as working until a real request succeeds.
- Provide Test Connection and a minimal test prompt.
- Show sanitized request/error diagnostics.
- Never log API keys, auth headers, or full secrets.

## B. Manual model selection
- Model picker displays provider + exact model ID.
- Selecting a model persists across restart.
- The exact selected model ID must be sent in the outgoing request.
- Show the active model in the chat header and diagnostic panel.
- If unavailable, show the failure; do not silently switch models.

## C. Auto model selection
- Use a curated, versioned benchmark list maintained in a data file.
- Store benchmark dimensions such as latency, quality/reliability, cost/free-tier status, context size, tool-call support, and last verified date.
- Let the user choose a preference: Fast / Balanced / Best quality / Free-first.
- Auto mode selects from this benchmark list and explains the chosen model.
- Do not describe capability discovery as the selection algorithm.
- If benchmark data is stale or missing, show a warning and use a transparent fallback rule.

## D. Agent loop
Implement and demonstrate:
`User request → decider → planner → streamed plan lines → policy check → command dispatch → observe result → next step → verified final response`.
- Decider model and planner model are separate configurable roles. They may point to the same model, but the roles remain separate.
- Planner can emit structured commands incrementally.
- Dispatch each validated safe line as soon as it is complete; do not wait for the entire plan when doing so is safe.
- Destructive or external side-effect commands must pause for confirmation.
- Tool output is fed back to the planner/decider.
- Every action has status: queued, running, succeeded, failed, skipped, awaiting approval.
- Never claim success without observing and verifying the result.

## Required demo
Configure one provider, test it, choose a model, send a chat message, then ask the agent to open Notepad and type a short sentence. Show the plan, dispatched action, observed result, and final verification in the UI.
