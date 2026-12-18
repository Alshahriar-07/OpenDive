# v1.3 Release Scope

## In scope — must ship
- Freefall Python brain integrated into Opendive Windows client.
- Provider configuration, connection test, actual chat response.
- Manual model selection that truly controls the request.
- Auto model selection from a maintained benchmark/ranking list, not capability discovery.
- Separate decider and planner model roles.
- Streaming planner output with line-by-line command dispatch where safe.
- Instant commands that do not call an LLM: scroll, next/previous tab, open configured app, type/paste, basic navigation.
- Defined computer-use task set and permission boundaries.
- Windows UI Automation accessibility tree with stable `#N` references.
- Voice: free cloud STT/TTS provider options plus local offline Whisper STT; push-to-talk and opt-in continuous live mode.
- `doctor --ping`, `readiness.json`, six-clock timing logs.
- Custom Windows installer/bootstrapper, Privacy Policy and Terms screens.
- Concrete redesigned screens and working UI states.
- Dry-run default, confirmation gates, Stop control, append-only audit trail.

## Explicitly out of scope for v1.3
- Whole-PC semantic file indexing.
- Persistent personal memory engine.
- MCP marketplace/server framework.
- Full system inventory/map service.
- Background crawling of user folders.
- General-purpose autonomous unrestricted computer control.

Do not add these deferred systems as prerequisites for v1.3. Keep interfaces extensible, but ship the narrow release scope above.
