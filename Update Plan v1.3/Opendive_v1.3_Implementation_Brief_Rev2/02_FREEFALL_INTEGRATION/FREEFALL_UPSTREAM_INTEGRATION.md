# Freefall upstream brain integration

Use the Freefall Python brain as the upstream agent core, not as loose inspiration.
1. Identify upstream repository, exact commit/version, license and local `freefall/` modifications.
2. Integrate/pin upstream code; preserve copyright/license.
3. Keep Windows-specific operations behind adapters: screen capture, input, windows, UI Automation, process, browser, permissions.
4. Produce `FREEFALL_PARITY_MATRIX.md` showing every upstream feature, source location, reused code, Windows replacement, omitted behavior and test.
5. Prove Opendive invokes the integrated Python brain in a real end-to-end test.

Do not claim integration if only the UI or a similar planner was recreated.
