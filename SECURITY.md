# Security

OpenDive can see your screen and, in Drive mode after explicit permission, control your mouse and keyboard. Treat it like any tool with those powers.

## Reporting a vulnerability

Please report privately through a GitHub security advisory on <https://github.com/Alshahriar-07/OpenDive/security/advisories/new> (once the repository is public) or contact the maintainer privately. Do not open a public issue for vulnerabilities. We aim to reply within 7 days.

## What the project guarantees

- **Windows key storage.** API keys saved in the desktop app are encrypted with Windows DPAPI (`CryptProtectData`) bound to the current Windows user plus the application entropy `OpendiveDesktop/v1`, and stored in `%APPDATA%\Opendive\secrets.dat`. The UI can only ask whether a key is saved, never read it back. Only the brain child process started by the app receives the needed keys, in its environment. Command-line tools read keys from environment variables at call time and do not write them to disk.
- **Kill switch.** Press `Esc` twice, press the emergency shortcut (default `Ctrl+Alt+End`), or click **Stop** to stop the current task immediately and release held keys and mouse buttons. Moving the mouse or typing yourself interrupts Drive actions and releases held input. In the headless Rust client, `Esc` twice is detected by low-level keyboard/mouse hooks and Drive/Dry-run runs can be interrupted by user input; keyboard hooks may not see input while an elevated window has focus.
- **Confirmation for irreversible actions.** Sending a message or email, deleting, purchases and payments, entering credentials, quitting an app, and closing a window or tab ask first by default. The safety checker defaults to the offline `local` heuristic; a hosted checker can be selected in settings. Confirmations are enabled by default (`confirmations = true`, `safety_check = true`), and Drive requires explicit consent (`drive_consent = true`).
- **No remote telemetry.** There is no analytics or usage reporting. Logs, chat history, workflows, settings, consent state and the local action log stay on the local PC under the app's data folders.
- **Private mode.** On Windows, choosing Private mode in **Settings → Screen Capture** limits the Python desktop engine's capture to the selected app's window region and makes Drive refuse to act when that app is not in front. The Rust headless Windows client additionally binds to a target process (PID plus process start time), reads UI Automation only for the bound target, never reads or lists secure text field values, and fails closed if the target window is missing.
- **Pinned dependencies.** Exact dependency pins are kept in `pyproject.toml`, `scripts/brain-lock-windows.txt` and `clients/Cargo.lock`. The release build uses locked hashes and verifies the bundled Python runtime's signatures.

## What you should know

- **Screen pixels are sent to the provider you choose.** While OpenDive runs, screen frames (and microphone audio and prompts when voice/Live is enabled) go to the configured model provider, and to any configured safety/speech provider for its role. Use Private mode, or a local provider such as Ollama/LM Studio/vLLM, if you do not want that data leaving the PC.
- **Pixel capture is not password masking.** The Python desktop engine captures screen pixels with `mss`; it does not black out password fields in frames and does not read Windows UI Automation trees. Avoid displaying passwords, recovery codes or other secrets while a hosted model is active. The Rust headless client's UIA path reads only its bound target and excludes secure fields, but custom controls and pixel capture are not a substitute for keeping secrets off-screen.
- **Private mode uses a window region.** It restricts capture to one app's visible window area, not a cryptographic isolation boundary; overlapping windows or dialogs can appear in that region. Keep the target app in front and verify the live preview on the **Live** page.
- **Local data is sensitive.** Chat history (`%APPDATA%\Opendive\chat.db`), workflows (`workflows.db`), the local action log, and local logs can contain prompts, app text and task output. Protect your Windows account and folder permissions and remove the data folder if you no longer want it. API keys stay DPAPI-encrypted.
- **Unsigned executables.** The v1.1.0 installer and portable executable are not code-signed; Windows SmartScreen may warn. Verify the SHA-256 checksums in `release/windows/SHA256SUMS-v1.1.txt` before running them. The portable executable unpacks under `%LOCALAPPDATA%\Opendive\portable\<tag>`.
- **Elevated apps.** Windows blocks a non-elevated process from injecting input into an elevated window. Do not run OpenDive as administrator unless you need to control elevated apps; run it as your normal user otherwise.
- **Single instance and local API.** The desktop UI server binds only to `127.0.0.1` on a random port with a per-launch token. The brain is a hidden child process and listens on loopback only.
- **Drivers/portal permissions.** Windows may prompt for microphone access the first time you hold the mic button or press **Go Live**. Screen capture uses the desktop capture API and does not require a separate system capture permission prompt.
