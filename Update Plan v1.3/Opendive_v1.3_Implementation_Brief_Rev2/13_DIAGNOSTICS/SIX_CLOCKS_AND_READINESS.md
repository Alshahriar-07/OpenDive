# Diagnostics

Commands:
- `opendive doctor`
- `opendive doctor --ping`
- `opendive doctor --json`

`readiness.json` includes app/build version, Python brain status, provider connectivity, decider/planner model IDs, voice engine status, Windows adapter availability, permissions, timestamp and actionable errors. Never include secrets or personal content.

Six-clocks per request:
1. input received
2. decider start/complete
3. planner first token/complete
4. first command dispatched
5. tool action completed
6. final response rendered

Add capture pipeline and voice spans. Use monotonic clock and request IDs.
