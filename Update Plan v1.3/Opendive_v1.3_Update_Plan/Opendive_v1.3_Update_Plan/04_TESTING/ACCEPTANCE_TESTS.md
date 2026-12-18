# v1.3 Acceptance Test Checklist

## Build and startup
- [ ] Clean Windows x64 build succeeds.
- [ ] App launches without missing runtime/dependency errors.
- [ ] Startup failures produce actionable diagnostics.
- [ ] Existing user data survives an upgrade.

## Provider and models
- [ ] Add, edit, remove provider.
- [ ] Saved-but-untested state is clear.
- [ ] Test connection gives accurate result.
- [ ] Manual model selection persists after restart.
- [ ] Actual request uses selected model ID.
- [ ] Auto mode selects only compatible configured models.
- [ ] Fallback follows user policy and is visible.
- [ ] Invalid key, unsupported model, timeout and rate limit are handled.

## Offline voice
- [ ] Voice model assets can be installed/downloaded with clear consent.
- [ ] After setup, disconnect internet and test STT.
- [ ] Verify no cloud voice endpoint is contacted.
- [ ] Live microphone state is visible.
- [ ] User can stop listening immediately.
- [ ] Partial transcript works if supported by selected model.
- [ ] Final transcript reaches the agent once, not duplicated.
- [ ] TTS plays and can be interrupted.
- [ ] Device removal/permission denial is recoverable.
- [ ] Bangla and English test samples are evaluated separately.
- [ ] No raw audio retained by default.

## Agent and computer use
- [ ] Agent creates a plan for a multi-step task.
- [ ] Read-only task works without unnecessary prompts.
- [ ] Destructive action requires confirmation.
- [ ] Stop Agent halts ongoing actions.
- [ ] Tool errors are visible and recoverable.
- [ ] Results are verified from real tool output.
- [ ] No arbitrary unreviewed elevated command execution.

## System intelligence
- [ ] Inventory requires clear consent.
- [ ] Hardware and OS data are accurate.
- [ ] Installed app/runtime scan is accurate enough and timestamped.
- [ ] No secret values are collected.
- [ ] No whole-disk content scan occurs.
- [ ] User can exclude folders and clear local inventory.
- [ ] Database migration and corruption recovery tested.

## UI and installer
- [ ] No dead buttons or fake progress.
- [ ] Loading, empty, error and permission states exist.
- [ ] Keyboard focus and readable text work.
- [ ] Clean install, upgrade, uninstall and data-retention choice work.
- [ ] Terms and Privacy Policy match actual implementation.

## Release evidence
For every checked item, attach test date, OS/build, steps, result, logs and relevant screenshot or test report. Never check a box based on assumption.
