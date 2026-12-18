# Three milestone execution contract

## M1 — Working brain and first task
Scope: upstream Freefall integration, provider chat, model selection, offline heuristic decider, planner/agent loop, fixture app, doctor/readiness.
Evidence: real chat response, exact model ID, offline decider test, fixture task test, 429 fallback test, diagnostics output, parity matrix, v1.1 compatibility report.
Stop and request user review. Do not start M2 without approval.

## M2 — Interaction, safety and voice
Scope: screen streaming/budgets/private capture, Dry-run/Background/Drive/Guide, double-Esc stop, mouse-movement pause, instant commands, UIA + vision fallback, task safety/prompt injection, Whisper and optional free cloud voice, Bangla WER/TTS report.
Evidence: screen-stream metrics, mode demo, UIA+vision fallback tests, interruption tests, safety tests, voice quality report.
Stop and request user review. Do not start M3 without approval.

## M3 — UI, installer and release
Scope: visual redesign, Workflows/MCP/Dynamic Island preservation, custom installer, legal pages and cloud disclosure, packaging and final regression.
Evidence: screenshots at target resolutions/scaling, keyboard/accessibility QA, install/upgrade/uninstall test, privacy network audit, signed/unsigned status, checksums, release report.

## Agent behavior
Do not interpret "continue autonomously" as permission to cross milestone gates. Complete only the currently approved milestone, report evidence, then wait.
