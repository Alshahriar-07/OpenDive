# UI/UX and Windows Installer Specification

## UI principles

- Windows-first desktop ergonomics.
- Clear hierarchy: task/chat area, agent activity, tools/context and settings.
- Restrained, consistent palette; avoid gratuitous gradients, neon effects and excessive glass.
- Strong typography and comfortable text sizes.
- Consistent spacing, alignment, iconography and motion.
- Preserve visible keyboard focus.
- Every control must have a real action and proper disabled/loading/error states.
- Provide accessible contrast and reduced-motion support.
- Avoid fake metrics, fake status indicators and decorative arrows that imply navigation.

## Essential screens

1. Welcome / first-run onboarding.
2. Main Agent Workspace.
3. Live Voice mode with microphone state and transcript.
4. Provider and Model settings.
5. Agent permissions and tool activity.
6. System Intelligence inventory.
7. Memory and privacy controls.
8. Task history and execution details.
9. Diagnostics and troubleshooting.
10. About, license and update screen.

## Installer flow

1. Welcome and product identity.
2. System compatibility check.
3. License / Terms acceptance.
4. Privacy notice and data collection choices.
5. Install location.
6. Optional components and offline voice model selection.
7. Installation progress with meaningful stages.
8. First-run setup.
9. Finish and launch.

## Installer requirements

- Native Windows x64 support.
- Signed installer when a signing certificate is available; do not claim signed if not.
- Clear publisher identity.
- Upgrade path preserving user settings and local database.
- Uninstall path with explicit choice to retain or remove user data.
- No microphone listening during installation.
- No system inventory collection beyond the clearly disclosed compatibility checks without consent.
- Verify installer hash and build reproducibility where feasible.
- Test clean install, upgrade, rollback/failure and uninstall.

## Legal content

Terms and Privacy Policy must describe actual behavior, data handling, permissions, retention, third-party providers and user responsibilities. A disclaimer cannot eliminate all legal responsibility. Obtain qualified legal review before public distribution.
