# Scope and compatibility decisions

## Existing v1.1 features — preserve
The current README lists:
- Workflows scheduler
- MCP server
- Dynamic Island

Decision: **KEEP all three.** They are existing product functionality, not disposable experiments. The v1.3 navigation redesign must include entry points for them:
- Workflows: dedicated Workflows page or section.
- MCP: MCP Server page/section under Integrations or Settings, showing server status and tools.
- Dynamic Island: retain its existing compact floating/overlay experience and settings.

Do not remove these features because they are absent from the new core milestone. M1/M2 should avoid unrelated redesign. M3 must restore or preserve their visible access points. If their implementation conflicts with the integrated Freefall brain, isolate them behind adapters and document the conflict.

## Scope exclusions
Do not build system-wide semantic indexing, personal memory, or full system map in v1.3. Keep MCP server compatibility; do not build an MCP marketplace or broad new MCP framework.

## Existing feature audit
At the start of M1, inspect the actual v1.1 code and create `V1_1_FEATURE_COMPATIBILITY.md` with:
- feature and source location
- current status (working/broken/unknown)
- dependencies
- regression test
- any required compatibility change
Never infer current implementation solely from README.
