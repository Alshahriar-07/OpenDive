# Agent and Windows Computer-Use Design

## Required agent loop

1. Receive user task.
2. Identify intent and risk.
3. Ask a clarifying question if essential information is missing.
4. Create a bounded plan.
5. Select tools from a registered tool catalog.
6. Check permissions and confirmation requirements.
7. Execute one step at a time.
8. Observe actual result.
9. Recover from safe, bounded failures.
10. Verify completion.
11. Report completed, failed and skipped steps honestly.

## Tool categories

- Read-only: system inventory, selected folder listing, app/window discovery.
- Reversible: create folder, rename file with undo record, draft text.
- Sensitive: send email, upload/share file, change system setting.
- Destructive: delete files, uninstall software, overwrite data, execute elevated commands.

Sensitive and destructive actions require explicit confirmation. Elevation must be requested through normal Windows mechanisms; never bypass UAC.

## Windows implementation

Build a Windows-specific adapter layer for:
- Window enumeration and focus.
- Screen capture.
- Mouse and keyboard input.
- File operations.
- Process/application launch.
- Browser automation.
- Terminal execution.

Use least privilege. Prefer supported Windows APIs and maintained automation libraries. Keep adapters isolated so tests can mock them.

## Safety requirements

- Never execute arbitrary model-generated shell commands without policy checks.
- Show the exact command and working directory before high-risk execution.
- Apply timeouts and output limits.
- Prevent path traversal and unintended writes outside approved locations.
- Require confirmation before sending, publishing, purchasing, deleting or changing security settings.
- Provide a global Stop Agent control.
- Log tool name, time, outcome and permission decision; avoid storing sensitive content.
- Do not fake screenshots, clicks, file results or successful completion.
