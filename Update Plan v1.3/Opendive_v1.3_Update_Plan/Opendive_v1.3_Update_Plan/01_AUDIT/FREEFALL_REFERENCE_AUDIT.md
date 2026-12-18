# Freefall Reference Audit

The local `freefall/` folder is available in the project workspace. Treat it as a reference codebase to inspect—not as a guarantee that every feature is portable or suitable for Windows.

## Inspect these areas

1. Application lifecycle and process architecture.
2. Microphone capture and continuous voice session.
3. Speech activity detection and streaming/partial transcription.
4. Speech synthesis and audio playback.
5. Conversation state, context and interruption handling.
6. Agent planning and tool execution loop.
7. Screen capture and visual understanding.
8. Mouse, keyboard and application interaction.
9. Browser automation.
10. Permissions, privacy controls and user confirmation.
11. Error handling, retries, cancellation and recovery.
12. UI interaction patterns and accessibility.
13. Build, packaging and update mechanisms.

## Required comparison table

Create `FREEFALL_TO_OPENDIVE_MATRIX.md` with columns:

- Capability
- Freefall source path and implementation
- Platform-specific dependencies
- Current Opendive equivalent
- Windows-native approach
- Reuse/adapt/rewrite decision
- Security implications
- Test required
- Status

## Porting rules

- Do not copy macOS-only APIs into Windows code.
- Identify macOS permissions and replace them with Windows permission/consent flows.
- Keep the original Freefall folder intact.
- Respect the source project's license and notices. Verify the exact license in the repository before reusing code.
- Do not assume that a visual feature proves the underlying capability works.
- Prefer small, testable adapters over a large blind port.

## Deliverable

A prioritized technical report identifying the best Freefall patterns to adapt, the Windows-specific replacements required, and features that should not be ported.
