# Implementation Decisions — Fill Before Major Refactoring

For each decision, record alternatives and evidence.

## Runtime and app architecture
- Existing desktop framework:
- Current app entry points:
- Windows-specific APIs already used:
- Packaging system:
- Supported Windows versions:
- Main process/service boundaries:

## Freefall porting
- Reusable concepts:
- macOS-only dependencies:
- Windows replacements:
- License review:
- Deferred capabilities:

## Offline voice
- Audio capture library:
- VAD:
- STT engine/model:
- TTS engine/voice:
- Model sizes and licenses:
- Bangla quality test:
- English quality test:
- Measured latency and resource use:
- Offline verification:

## Provider/model engine
- Provider abstraction:
- Model capability schema:
- Credential storage:
- Auto-selection policy:
- Fallback policy:
- Test coverage:

## System inventory
- Data schema:
- Storage location:
- Consent UX:
- Exclusions:
- Refresh mechanism:
- Deletion/export:

## Agent safety
- Tool permission levels:
- Confirmation rules:
- Command execution policy:
- Stop/cancel mechanism:
- Audit log policy:

## Open risks and decisions
| Decision | Options | Evidence | Chosen approach | Risk | Owner/status |
|---|---|---|---|---|---|
