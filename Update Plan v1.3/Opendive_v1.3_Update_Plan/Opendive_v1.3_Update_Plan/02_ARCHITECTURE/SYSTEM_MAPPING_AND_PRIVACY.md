# Local System Mapping and Privacy Specification

## Principle

Build a useful local inventory, not a complete copy of the user's computer. A full-disk scan or collection of file contents is unnecessary and creates privacy and performance risks.

## Initial setup scan

With clear user notice and consent, collect only useful metadata:

- Windows edition, version, build and architecture.
- CPU model and core count.
- GPU model and available memory where exposed safely.
- Installed RAM.
- Drive letters, volume type, capacity and free space.
- Installed application names, versions and publisher where available.
- Developer tools/runtimes such as Python, Node.js, Git, Java and package managers.
- Relevant application capabilities and permission state.

Do not collect:
- Passwords or credential values.
- Browser cookies, history, saved passwords or profile contents.
- API keys, tokens, SSH private keys or certificates' private material.
- Personal document contents.
- Full directory listings of the whole disk.
- Clipboard contents by default.
- Network packet contents or browsing activity.

## File metadata indexing

Optional and opt-in. Start with user-selected folders only. Store only:
- Relative path
- File name
- Extension/type
- Size
- Modified timestamp

Exclude hidden/system folders, app data, browser profiles, credential stores, secrets, private keys, and user-configured exclusions. Do not read file contents unless the user asks for a task that requires it and access is permitted.

## Refresh strategy

- Full inventory on first run (not necessarily during the installer).
- Refresh on demand.
- Refresh at app launch only when stale.
- Use Windows event sources or lightweight periodic checks where reliable.
- Do not continuously rescan the entire disk.
- Record scan timestamp, source and confidence.
- Provide pause, rescan and delete controls.

## Storage

Use a versioned local database (SQLite is a reasonable candidate) under the user's app-data location, not inside a protected Program Files installation directory.

Suggested logical tables:
- system_snapshot
- hardware_component
- installed_application
- developer_runtime
- storage_volume
- approved_folder
- file_metadata
- scan_job
- user_exclusion
- permission_grant

Add database migrations, backup/restore and a “Clear local system data” action.

## Agent access

The agent should query the inventory through a narrow tool interface. Do not give the LLM direct unrestricted database or filesystem access. Return only the minimum fields needed for the current task.
