# Opendive v1.3 — Phased Roadmap and Release Gates

## Phase 0 — Baseline and backup
- Identify repository root, branch, build commands and supported Windows versions.
- Back up current source and user data.
- Preserve `freefall/`.
- Establish reproducible baseline build.
**Gate:** app can be built/launched or blockers are documented.

## Phase 1 — Full audit
- Complete problem register.
- Trace UI → state → service → provider/tool → result.
- Audit Freefall and create porting matrix.
- Run current tests and add missing smoke tests.
**Gate:** root causes and priorities are evidence-based.

## Phase 2 — Architecture decisions
- Document app boundaries and service contracts.
- Choose local STT/VAD/TTS candidates after license and hardware tests.
- Define provider/model schema and migrations.
- Define permissions and system inventory schema.
**Gate:** decisions reviewed before broad refactoring.

## Phase 3 — Critical reliability fixes
- Fix startup/build/runtime errors.
- Remove dead controls and misleading statuses.
- Fix provider save/test/chat flow.
- Fix model selection and auto-selection.
- Add structured logs and diagnostics.
**Gate:** each supported provider passes real connection and chat tests.

## Phase 4 — Offline voice
- Implement microphone lifecycle and VAD.
- Integrate local STT and local TTS.
- Add continuous session, partial transcript where supported, endpointing and barge-in.
- Test Bangla and English.
**Gate:** works offline after model assets are installed; no cloud voice call.

## Phase 5 — Agent and computer use
- Implement bounded planning/execution loop.
- Add Windows tool adapters.
- Add screen observation, application/window actions and browser workflow.
- Add permission prompts, stop control and verification.
**Gate:** complete defined multi-step tasks reliably without fabricated outcomes.

## Phase 6 — System intelligence
- Initial consent-based inventory.
- Local database and migrations.
- Refresh and exclusions.
- Agent query interface.
**Gate:** no secret values or document contents collected by inventory.

## Phase 7 — UI/UX
- Establish design tokens and component library.
- Rebuild priority screens.
- Implement all state variants and accessibility.
- Conduct usability review at common window sizes.
**Gate:** no dead controls; all main flows are testable.

## Phase 8 — Installer and onboarding
- Build Windows setup wizard.
- Add Terms and Privacy notice based on real behavior.
- Implement upgrade/uninstall/data-retention choices.
**Gate:** clean install, upgrade, rollback and uninstall pass.

## Phase 9 — Release validation
- Regression, security, performance and offline tests.
- Verify packaged dependencies and model licensing.
- Generate checksums and release notes.
- Test on a clean Windows account/machine.
**Gate:** no unresolved release-blocking defects.

## Priority definitions

P0: app cannot launch, data loss, security/privacy breach, provider/agent core path unusable.
P1: model selection, voice, agent execution, installer failures.
P2: polish, secondary workflows, convenience improvements.
P3: optional enhancements.

Do not set a release date until the audit estimates the work.
