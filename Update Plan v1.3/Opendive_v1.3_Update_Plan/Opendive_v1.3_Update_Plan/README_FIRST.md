# Opendive v1.3 — Update Plan Package

**Purpose:** This ZIP is a planning/specification package for a Windows-first Opendive v1.3 upgrade. It is NOT the application source code and does not contain a built installer.

## Product direction

Opendive is intended to become a Windows-native, real-time AI computer agent—not merely a chat interface.

The v1.3 work must:
- Audit the current Opendive implementation before changing it.
- Inspect the local `freefall/` source tree as a reference implementation.
- Identify which Freefall capabilities can be adapted to Windows and which require a Windows-native redesign.
- Fix existing functionality before adding more features.
- Implement real, testable provider/model selection and agent execution.
- Prioritize privacy-preserving, offline-capable voice input without requiring a paid/cloud API.
- Add permission-aware local system intelligence.
- Deliver a polished Windows installation and onboarding experience.

## Instructions for the coding agent

1. Open the existing Opendive repository root.
2. Read `freefall/` in place. Do not delete, overwrite, or blindly copy it.
3. Read every file in this plan package.
4. Perform the audit in `01_AUDIT/` and record evidence: file paths, symbols, logs, screenshots, test output.
5. Create `02_ARCHITECTURE/IMPLEMENTATION_DECISIONS.md` before major refactoring.
6. Follow the phase gates in `03_ROADMAP/`.
7. Do not claim a feature is implemented until it passes its acceptance tests.
8. Preserve working features and user data. Make backups before migrations.
9. Never invent API keys, model IDs, provider capabilities, performance numbers, or test results.
10. If a requirement cannot be implemented safely or reliably, document the limitation and provide a fallback.

## Important voice clarification

“Without API” means local/offline speech recognition and speech synthesis where feasible. It does not mean Opendive can perform high-quality reasoning with no AI model at all. Voice transcription can be offline; the AI brain may use a configured local model or an explicitly selected online provider.

## Suggested execution order

Audit → architecture → critical bug fixes → provider/model system → offline voice → agent/computer-use → system intelligence → UI → installer → release validation.

See `03_ROADMAP/PHASES_AND_GATES.md`.
