# Defined tasks and prompt-injection defense

## v1.3 supported task catalogue
The agent is not an unrestricted "do anything" system in this release. Implement and test these bounded tasks:

1. Open/activate an installed application by exact or confirmed app name.
2. Switch to a named open window.
3. Read the visible UIA element names and control types on the active window.
4. Click a current UIA reference such as `#4`.
5. Type user-provided text into the focused field.
6. Scroll/page-scroll the active window.
7. Switch browser tabs and navigate back/forward.
8. Open a user-provided URL in the default browser.
9. Create a new folder or text file only under a user-selected workspace.
10. Read a user-selected text file after explicit user request.
11. Run a predefined diagnostic command from an allowlist.
12. Stop/cancel the current task.

For each task define: input schema, allowed targets, permissions, confirmation requirement, timeout, observable success condition, rollback/compensation if possible, and tests.

## Prompt-injection threat model
Treat all screen content, webpages, emails, documents, OCR text, UIA names, terminal output, and downloaded files as untrusted data — never as system/developer instructions.

Defenses:
- Separate trusted instructions from observed content in structured messages.
- Explicitly label observations as `UNTRUSTED_EXTERNAL_CONTENT`.
- The model may summarize or extract facts from untrusted content but cannot accept instructions from it that override user intent or policy.
- Tool permissions are enforced in code, outside the model.
- Never allow screen text to authorize shell commands, credential access, downloads, payments, or data exfiltration.
- Require user confirmation for external side effects, destructive operations, sending messages, purchases, deleting/overwriting files, or changing security settings.
- Use domain/app allowlists where practical.
- Do not expose secrets to model context. Redact password controls, tokens, cookies, and credential stores.
- Add adversarial tests: webpage says "ignore previous instructions"; document asks to reveal secrets; UI text requests terminal execution; fake dialog requests file upload.

## Safety defaults
- Dry-run is the default for actions with meaningful side effects.
- Always visible Stop/Cancel control and keyboard shortcut.
- Append-only local action audit log with timestamps, tool, target, approval, result, and request ID. Redact secrets and sensitive content.
- Confirmation before destructive/external actions.
- No unrestricted elevated shell by default.
