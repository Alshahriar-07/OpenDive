# Freefall upstream brain integration

## Required direction
Use the Freefall Python brain as the upstream agent core. Do not replace it with a newly invented Opendive-only planner unless a documented technical blocker makes integration impossible.

## Required steps
1. Locate the actual upstream Freefall source and identify its exact commit/version and license.
2. Compare the local `freefall/` directory with upstream. Record commit IDs, local modifications, missing files, and license obligations.
3. Import/vendor or add as a pinned submodule/subtree according to repository constraints. Preserve copyright and license notices.
4. Build a Windows client adapter layer around the brain. Keep platform-specific operations behind interfaces:
   - `ScreenAdapter`
   - `InputAdapter`
   - `WindowAdapter`
   - `AccessibilityAdapter`
   - `ProcessAdapter`
   - `BrowserAdapter`
   - `PermissionAdapter`
5. Reuse upstream planning/deciding/dispatch behavior wherever available. Implement Windows equivalents only for platform-specific macOS integrations.
6. Produce `FREEFALL_PARITY_MATRIX.md`: every upstream capability, source location, whether Opendive reuses it, Windows replacement, intentionally excluded status, and test proving parity.
7. If any upstream component is not copied/integrated, list it explicitly with reason. No silent omissions.

## Required report
- Upstream URL and pinned commit.
- License review result.
- Imported modules and changed modules.
- Windows-specific replacements.
- Unported features and reasons.
- Tests proving the integrated brain is actually invoked by Opendive.

## Guardrails
Do not copy code without preserving license obligations. Do not claim "Freefall brain integrated" if Opendive only imitates its UI or behavior.
