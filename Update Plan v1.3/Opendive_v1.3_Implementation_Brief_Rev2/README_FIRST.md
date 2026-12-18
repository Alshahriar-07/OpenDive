# Opendive v1.3 — Implementation Brief (Revision 2)

This revision closes the ten gaps identified in the previous brief. It is an implementation specification, not source code or an installer.

## Product decisions (do not let the coding agent decide these)
- Windows-first. Integrate the upstream Freefall Python brain and preserve license/attribution.
- Preserve existing v1.1 features: Workflows scheduler, MCP server, and Dynamic Island. Do not delete, hide, or rewrite them as part of v1.3. Keep them working; only make compatibility fixes required by the new agent core. If a feature is currently broken, document it and add a regression test rather than silently removing it.
- Keep the three milestones separate. Stop at each milestone and produce evidence. Do not start the next milestone until the user reviews and approves the previous milestone.
- Free-tier-first: offline heuristic decider by default, bounded frame/token budgets, visible provider fallback, no paid API requirement.
- No whole-PC indexing, personal memory engine, or full inventory service in v1.3.

## Milestones
**M1 — Working brain and first task:** upstream integration, provider chat/model selection, offline heuristic decider, planner/agent loop, Notepad fixture app, doctor/readiness. Evidence and user review required before M2.

**M2 — Interaction, safety, voice:** instant commands, UIA + vision fallback, screen streaming, Dry-run/Background/Drive/Guide modes, stop/pause controls, voice, security and audit. Evidence and user review required before M3.

**M3 — Product finish:** visual redesign, preserve v1.1 surfaces, installer/bootstrapper, legal content and first-use cloud disclosure, packaging and release QA.

## Non-negotiable completion rule
A milestone is complete only when its acceptance tests pass in a real Windows build and the agent supplies logs/screenshots/test output. A checklist, mockup, TODO, or code that is not exercised is not evidence.
