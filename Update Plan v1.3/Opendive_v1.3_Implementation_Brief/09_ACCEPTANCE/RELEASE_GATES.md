# v1.3 acceptance tests and release gates

Do not mark release-ready until all P0 tests pass in a packaged Windows build.

## P0 — core slice
- [ ] Configure a supported provider and successfully test connection.
- [ ] Send a chat message and receive a real provider response.
- [ ] Select a specific model; verify the outgoing request uses that exact model ID.
- [ ] Restart app; selected provider/model persists.
- [ ] Auto mode selects from benchmark list and explains the choice.
- [ ] Invalid key, rate limit, network timeout, unsupported model show actionable errors.
- [ ] Decider and planner are separate roles and separately visible in diagnostics.
- [ ] Agent opens Notepad, types user text, verifies visible result.
- [ ] Safe planner lines dispatch incrementally; malformed lines never execute.

## P0 — instant commands and Windows UIA
- [ ] Scroll, next tab, open app, type text work without an LLM request.
- [ ] UIA tree returns visible elements and `#N` references.
- [ ] Stale references are rejected and refreshed.
- [ ] Click/type action verifies resulting state.

## P0 — safety
- [ ] Dry-run is default for side-effect tasks.
- [ ] User confirmation required for destructive/external side effects.
- [ ] Stop cancels current execution promptly.
- [ ] Audit log records actions and outcomes with secrets redacted.
- [ ] Prompt-injection adversarial tests pass.

## P0 — voice
- [ ] Local Whisper Bangla and English transcription works in push-to-talk.
- [ ] Continuous Live Mode is explicitly opt-in and has clear mic status.
- [ ] Optional free cloud STT/TTS adapters can be configured and tested.
- [ ] TTS interruption/barge-in works.
- [ ] No microphone capture during installer or app startup without consent.

## P0 — diagnostics and installer
- [ ] `doctor --ping` reports provider status and latency.
- [ ] `readiness.json` generated and contains no secrets.
- [ ] Six-clock timing is recorded for each request.
- [ ] Installer performs real compatibility checks, install, cancel/retry, upgrade and uninstall.
- [ ] Unsigned status is disclosed; signed build is verified if certificate is available.
- [ ] SHA-256 hashes generated for release artifacts.

## Release output
- Windows x64 installer and portable build if supported.
- Release notes, known issues, SHA-256 checksums.
- Test report with pass/fail evidence.
- Freefall parity matrix and license attribution.
- No fabricated test results or fake completion claims.
