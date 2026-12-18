# Coding-agent work order

You are modifying the existing Opendive repository. This is an implementation task, not a planning-only task.

## Rules
- Inspect the actual repository and local `freefall/` source first.
- Do not stop after writing documentation, diagrams, TODOs, or mockups.
- Preserve user data and existing working functionality.
- Do not overwrite or delete source without a backup/commit.
- Do not invent APIs, benchmark scores, test results, or Freefall parity.
- Work in small commits. Keep a `WORKLOG.md` with changed files, commands run, test output, blockers, and next action.
- Continue autonomously through the work order. Ask only when a genuine credential, legal, destructive, or product decision cannot be safely inferred.
- If a feature cannot be completed, report the exact blocker and leave a working partial implementation rather than pretending it is done.

## Order of execution
1. Repository and Freefall upstream/source audit; pin upstream revision and license.
2. Integrate the Python brain and Windows adapter interfaces. Prove Opendive invokes it.
3. Implement provider lifecycle, manual model selection, benchmark-list auto selection.
4. Implement decider/planner separation and first end-to-end agent task.
5. Implement line-by-line safe dispatch and deterministic instant commands.
6. Implement Windows UIA `#N` references and verification.
7. Implement diagnostics (`doctor --ping`, `readiness.json`) and six-clock logs.
8. Implement dry-run, confirmations, Stop, audit log, prompt-injection defenses.
9. Implement voice modes: local Whisper baseline plus optional free cloud adapters and TTS.
10. Implement concrete UI screens and real states.
11. Implement custom installer/bootstrapper and package Windows builds.
12. Run every release gate and produce release artifacts.

## Required final report
- What actually works, with evidence.
- What remains incomplete and why.
- Freefall upstream commit/license and parity matrix.
- Tests run and exact results.
- Installer/build paths and SHA-256 hashes.
- Known issues.
