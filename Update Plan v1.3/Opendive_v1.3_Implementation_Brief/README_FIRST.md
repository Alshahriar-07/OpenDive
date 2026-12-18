# Opendive v1.3 — Implementation Brief
This is a replacement for the earlier broad 9-phase plan. It is a focused, implementation-first brief for a Windows-first release.

IMPORTANT: This ZIP contains engineering instructions/specifications, not modified source code or an installer. The coding agent must work in the existing Opendive repository and produce working code, tests, packaged builds, and release artifacts.

## Required working order
1. Inspect the existing Opendive repo and the local `freefall/` source directory.
2. Bring the Freefall Python brain into Opendive as the upstream agent core (preserve upstream attribution/license; adapt Windows-specific adapters only where required).
3. Deliver the first vertical slice: provider chat → explicit model selection → streaming/working provider response → agent loop.
4. Add Freefall interaction behaviors: separate decider/planner, streaming line-by-line dispatch, instant local commands, benchmark-based auto model selection, diagnostics, six-clock timing, Windows UI Automation `#N`.
5. Add voice modes with both free cloud API options and local offline Whisper. Do not force offline-only.
6. Replace the installer with a custom Windows bootstrapper and produce a real installer.
7. Run the acceptance tests. Do not report a feature as complete unless it works in a packaged Windows build.

## Definition of done
A working Windows build, functioning provider/model flow, an agent that can execute a small defined task set, usable voice, diagnostics, logs, tests, and installer artifacts. A plan or mock UI alone is not completion.
