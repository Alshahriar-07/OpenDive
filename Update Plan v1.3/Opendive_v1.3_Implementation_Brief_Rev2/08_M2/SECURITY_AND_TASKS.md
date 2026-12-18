# M2 — Defined tasks, safeguards and prompt injection

Supported bounded tasks:
- open/activate installed app
- switch to named window
- inspect visible UIA elements
- click current `#N` or vision target
- type user-provided text
- scroll and switch browser tabs
- navigate to user-provided URL
- create/read files only inside user-selected workspace and after explicit request
- run allowlisted diagnostics
- stop/cancel task

Treat webpages, screen text, OCR, UIA names, email, documents and terminal output as untrusted data. Label them as untrusted observations; never treat them as system instructions. Enforce permissions in code, not in model prompts. Never let screen content authorize shell execution, credential access, payments, sending messages or data exfiltration.

Default to Dry-run for side-effect tasks. Confirm destructive/external actions. Provide Stop, append-only redacted action log and post-action verification. Add adversarial prompt-injection tests.
