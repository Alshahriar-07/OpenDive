<h1 align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/opendive-logo-dark.png">
    <source media="(prefers-color-scheme: light)" srcset="assets/opendive-logo-light.png">
    <img src="assets/opendive-logo-light.png" alt="OpenDive" width="320">
  </picture>
</h1>

<p align="center">
  <img src="https://img.shields.io/badge/platform-Windows%2010%2F11%20x64-0078D4" alt="Platform: Windows 10/11 x64">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-GPL--3.0-blue" alt="License: GPL-3.0"></a>
  <img src="https://img.shields.io/badge/version-1.1.0-informational" alt="Version 1.1.0">
</p>

<p align="center"><b>OpenDive — your open-source AI desktop assistant for Windows.</b><br><sub>Chat, speak, automate workflows and let it work in your apps with the model you choose.</sub></p>

OpenDive is a Windows-first, model-agnostic desktop agent. It combines a native Windows desktop app (`Opendive` in the Start menu and window title) with a local Python brain: the app sees the screen, takes voice or text instructions, runs tasks through a safety gate, and only moves the real mouse and keyboard after you grant Drive permission. You can use a hosted provider or keep the model on your own PC.

- **Official website:** <https://opendive-ai.vercel.app/>
- **Official repository:** <https://github.com/Alshahriar-07/OpenDive>
- **License:** GNU General Public License v3.0 only (`GPL-3.0-only`), see [LICENSE](LICENSE).

## Windows status and compatibility

- **Supported target:** Windows 10/11 x64. The v1.1.0 desktop installers are built for x64 Windows.
- **Runtime:** WebView2 is required for the native window (included in Windows 11). If pywebview cannot start, the app falls back to Edge app mode.
- **No Python needed for end users:** the installer and portable executable bundle their own Python runtime and brain.
- **No macOS or Linux release is provided by this Windows-first documentation.** Do not assume they work; the supported path in this repository is Windows.
- **Version:** v1.1.0 (18 December 2026). No GitHub Release is published yet for this fork/branch; the local v1.1.0 artifacts are in [`release/windows/`](release/windows/).

## What's new in v1.1

- **Chat workspace (default view):** type a task or a plain-language schedule such as “Every day at 9:00 check my inbox”. Schedule phrases show a confirmation card before anything is saved. Chat history, task cards and workflow cards persist in SQLite at `%APPDATA%\Opendive\chat.db`.
- **Workflows (persistent scheduler):** intervals, daily schedules, selected weekdays, or one-time runs; pause/resume/edit/delete and **Run now**; run history; duplicate-run leases; retry once or twice; optional catch-up of a missed run on the next start. Stored in `%APPDATA%\Opendive\workflows.db`.
- **MCP server management:** the desktop app runs the MCP server as a hidden child on `127.0.0.1` (Streamable HTTP), with per-client hashed tokens, permission presets, revocation/rotation, a local stdio configuration, and an audit log at `%APPDATA%\Opendive\mcp-audit.jsonl`.
- **Dynamic Island:** an always-on-top pill showing the real state (Ready, Listening, Transcribing, Thinking, Working, Needs approval, Speaking, Done, Error) with **Talk**, **Stop** and **Open** controls. Switching to another app can minimize the main window to the Island.
- **Cursor overlay:** indigo when Opendive is acting, teal when you click, grey when idle; real click pulses in Drive mode; adjustable **Overlay strength** (30%–100%), captions and drawings.
- **Windows branding and launchers:** product name `Opendive`, version `1.1.0`, windowless `opendive-desktop.exe` Start menu launcher, and a single-file portable executable.

## Install from the local v1.1.0 artifacts

The two release files are in [`release/windows/`](release/windows/). Verify their SHA-256 hashes before running them in PowerShell:

```powershell
Get-FileHash -Algorithm SHA256 .\release\windows\Opendive-v1.1-Installer.exe
Get-FileHash -Algorithm SHA256 .\release\windows\Opendive-v1.1-x64.exe
```

Expected hashes (also in [`release/windows/SHA256SUMS-v1.1.txt`](release/windows/SHA256SUMS-v1.1.txt)):

```text
f86936a38eeebb36a50f85ae8dc0940b2e7a688438662c8d57de2767456c404a *Opendive-v1.1-Installer.exe
549deb103865a7d2bd7e1998e3f957a5f3855b150d4a2694dbe2ce296267116a *Opendive-v1.1-x64.exe
```

| File | How it works |
|---|---|
| `Opendive-v1.1-Installer.exe` | Per-machine installer. Installs into Program Files, adds a Start menu shortcut named **Opendive** that runs `bin\opendive-desktop.exe` with no console window, and adds the app's `bin` folder to `PATH`. Uninstall from **Apps & features**. |
| `Opendive-v1.1-x64.exe` | Portable single-file app. No install and no separate Python needed. On first run it unpacks itself under `%LOCALAPPDATA%\Opendive\portable\<tag>`; the first start takes a little longer. |

**Unsigned build warning:** the installer and executables are not code-signed (there is no certificate in this build), so Windows SmartScreen may warn on first run. Verify the SHA-256 hash above before choosing to run it.

**Your data survives upgrades:** settings, saved keys, chat history, workflows and MCP policy live in `%APPDATA%\Opendive`. The v1.1.0 installer keeps that folder during upgrades; an uninstall keeps user data too unless you remove it yourself.

## Build from source

Release packaging requirements (Windows 10/11 x64 with WebView2, Rust toolchain with the `x86_64-pc-windows-gnu` target, a host Python 3.13 x64 matching the bundled embeddable runtime, .NET SDK for WiX 5, and network access during the build) and the complete verified procedure are in [`release/windows/BUILD-v1.1.md`](release/windows/BUILD-v1.1.md) and [`release/windows/RELEASE_NOTES-v1.1.md`](release/windows/RELEASE_NOTES-v1.1.md).

Build the MSI, installer bootstrapper and portable executable from the repository root in PowerShell:

```powershell
$env:PATH = "$HOME\.cargo\bin;$env:PATH"
powershell -NoProfile -ExecutionPolicy Bypass -File clients\windows\packaging\build-msi.ps1 `
  -HostPython "C:\Path\To\Python313\python.exe" -Version 1.1.0
```

Outputs are copied to `release\windows\Opendive-v1.1-Installer.exe` and `release\windows\Opendive-v1.1-x64.exe`. The build script does not sign, upload or publish anything.

### Run the desktop app from a development checkout

With Python 3.11+ (64-bit) on Windows:

```powershell
git clone https://github.com/Alshahriar-07/OpenDive.git
cd OpenDive
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m opendive desktop
```

The desktop command starts the bundled local UI server, window, overlay, Dynamic Island, workflow scheduler and MCP server manager. The UI server listens on `127.0.0.1` on a random port with a per-launch token and is never exposed to the network.

## Using Opendive Desktop

1. Start **Opendive** from the Start menu (or run the portable `.exe`).
2. Open **Settings → AI Providers**, pick a provider and save its API key, or choose **Demo (scripted)** / a local provider such as Ollama. Key status and provider connection tests use real HTTP requests.
3. Use the **Chat** page to type a task, or describe a schedule and confirm the workflow card with **Create workflow**.
4. Use **Live** for the live screen preview, hold-to-talk/Go Live controls, activity log and task list.
5. Use **Workflows** to inspect runs, run a workflow now, pause/resume, edit or delete it.
6. Use **MCP Server** to create a client, set its tool permissions and copy its token once, or copy the local stdio configuration for clients such as Claude Desktop/Code, Codex or Cursor.

### Modes and keyboard shortcuts

| Mode | Behavior |
|---|---|
| **Dry run** (default) | Plans each step and shows what it would do; posts no input. |
| **Guide** | Explains and points/draws on screen; never clicks or types. |
| **Drive** | Moves the real mouse, clicks, scrolls and types through Windows `SendInput`. Requires **Allow mouse and keyboard control** and the explicit Drive consent dialog. |
| **Background** (engine/headless only) | The engine and the headless Windows client (`opendive-windows --mode background`) can act on a bound target app without moving the pointer. The v1.1.0 desktop mode picker offers Dry run, Guide and Drive. |

The engine defaults to Dry run with `drive_consent = false`. In Private mode (`Settings → Screen Capture`), capture is limited to one selected app's window region; Drive refuses to act when that app is not in front.

Default global shortcuts (changeable in **Settings → Keyboard Shortcuts**):

| Action | Default |
|---|---|
| Talk / voice input | `Ctrl+Alt+Q` |
| Emergency stop | `Ctrl+Alt+End` |
| Open Opendive | `Ctrl+Alt+O` |
| Stop everything | Press `Esc` twice |

Moving the mouse or typing yourself interrupts Drive actions and releases held keys/buttons. Touch or type during a run to take back control.

### Voice and speech

- Push-to-talk uses a configured speech-to-text provider. In v1.1 the default speech-to-text setting is **Off**; choose OpenAI, Gemini, DeepSeek, Groq or a local Whisper-compatible server in **Settings → Voice & Speech** (or Models → Agent roles).
- **Live voice and screen** (Go Live) defaults to `gemini-live:gemini-live-1`; OpenAI Realtime and Qwen Omni choices are also listed.
- Spoken replies are off by default; turn on **Speak answers aloud** to use Windows speech voices, choose a system voice and set the speaking rate.

### What leaves your computer and privacy

- The selected planner model receives the screen frames (changes, JPEG, default up to 1280 px long edge at 4 fps while active, quality 70), task text and conversation context needed to plan. A hosted safety checker or hosted speech-to-text/Live provider receives the data needed for its role only if you configure it.
- The default safety/risk checker is the offline `local` heuristic (no key, stays on this PC). The default provider is OpenRouter with model `anthropic/claude-haiku-5.5`; change both in the app.
- **Private mode** limits capture and control to the selected app window region. The Python desktop capture path does not read Windows UI Automation trees or mask password fields in pixels; avoid showing sensitive fields on screen while a hosted model is active, or use a local model.
- **No telemetry or analytics** is built in. Logs, chats, workflows, settings and audit records stay local under `%APPDATA%\Opendive` or `%LOCALAPPDATA%` (the exact folder is shown in Settings → Advanced → Storage).
- **API keys** are encrypted with Windows DPAPI (`CryptProtectData`, bound to the current Windows user plus app entropy) and stored in `%APPDATA%\Opendive\secrets.dat`. The UI can only ask whether a key is saved, never display it. A brain started by the app receives only the needed keys in its child-process environment; command-line tools read keys from environment variables at call time.
- **MCP** binds to `127.0.0.1` only, requires per-client bearer tokens (stored hashed, shown once), enforces per-client tool permissions, starts new clients read-only, and writes tool calls to `%APPDATA%\Opendive\mcp-audit.jsonl`. Unauthenticated or revoked tokens receive HTTP 401.

### MCP server

The desktop app starts the MCP server as a hidden child process on loopback (`127.0.0.1`, Streamable HTTP). In the app's **MCP Server** page you can create clients, pick permissions (read only, tasks in dry run, full control, or custom) and a maximum mode cap, rotate or revoke tokens, and copy the generated local stdio configuration for other agents. The stdio client cannot be revoked from the UI (it is needed for the stdio configuration) but can be rotated.

## Supported providers and models

The desktop provider list is defined in [`src/opendive/desktop/providers.py`](src/opendive/desktop/providers.py):

- **OpenRouter** — default provider, default model `anthropic/claude-haiku-5.5`
- **OpenAI** — default model `gpt-6-luna`
- **Anthropic** — default model `claude-haiku-5-5`
- **Google Gemini** — default model `gemini-3.1-flash-lite`
- **DeepSeek** — default model `deepseek-flash`
- **Vercel AI Gateway** — default model `anthropic/claude-haiku-4.5`
- **Ollama (local)** — default model `qwen3-vl:4b-instruct`
- **LM Studio (local)** and **vLLM (local)** — local OpenAI-compatible endpoints
- **OpenAI-compatible server** — any HTTPS endpoint (or HTTP on loopback)
- **ChatGPT plan (Codex CLI)** — uses your own signed-in Codex CLI
- **Demo (scripted)** — `fake:demo`, offline scripted dry-run provider for trying the UI without a key

Speech-to-text choices: Off, OpenAI `gpt-4o-mini-transcribe`, Gemini `gemini-2.5-flash`, DeepSeek ASR, Groq `whisper-large-v3-turbo`, and a local OpenAI-compatible `whisper-1` server. Live choices: Gemini Live, OpenAI Realtime, and Qwen Omni. Safety checker choices: offline `local` (default), OpenAI `gpt-6-luna`, and Gemini `gemini-3.1-flash-lite`.

For the command line, keys come from environment variables such as `OPENROUTER_API_KEY`, `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `GEMINI_API_KEY`, `DEEPSEEK_API_KEY` and `AI_GATEWAY_API_KEY`; see [`.env.example`](.env.example). Custom endpoints can be set per provider in the app or in the brain config/CLI.

## Command line

The optional Python package installs the `opendive` console script (also runnable as `python -m opendive`). Verified subcommands include:

```powershell
opendive doctor                         # check setup, keys and providers
opendive desktop                        # run the Windows desktop app
opendive run --dry-run --text "open Notepad"
opendive run --provider fake:demo --decider local --text "show me a dry run"
opendive models                         # list a provider's public models (no key sent)
opendive serve                          # local brain WebSocket server
opendive mcp                            # expose local brain tools over stdio/HTTP
opendive speech-model install parakeet:v3
opendive notes list
opendive replay runs/                   # timing table from local JSONL logs
opendive bench                          # measure capture/provider latency
```

The installer's `bin` folder is on `PATH` and contains the headless Rust client `opendive-windows` as well as the app launchers. The headless client accepts `--mode dry-run|background|guide`; it refuses `--mode drive` because it has no consent UI. See [`clients/windows/README.md`](clients/windows/README.md) for the headless client and its Windows API backends.

## Architecture

```mermaid
flowchart LR
    U[You: Chat, voice, shortcuts] --> UI[Opendive Desktop UI<br/>pywebview / WebView2 + local loopback server]
    UI --> E[Desktop engine<br/>screen capture, SendInput, overlay]
    E <-->|WebSocket loopback + owner token| B[Python brain<br/>planner, safety gate, tasks, Live]
    B -->|HTTPS / localhost| P[Your chosen provider or local model]
    UI --> W[Workflow scheduler<br/>SQLite workflows.db]
    UI --> C[Chat history<br/>SQLite chat.db]
    UI --> M[MCP manager<br/>127.0.0.1 Streamable HTTP + per-client tokens]
    E --> O[Dynamic Island + cursor/caption overlay]
    E --> K[Safety: confirmations, risk check, Esc twice, kill switch]
```

- `src/opendive/desktop/` — Windows desktop app: local UI server, engine, overlay, Dynamic Island, SQLite chat/workflow stores, scheduler, MCP manager, DPAPI key store and provider helpers.
- `src/opendive/` — Python brain and providers, safety gate, act/executor, capture, Live mode, MCP, CLI and speech support.
- `clients/windows/` — Rust Windows headless client, windowless `opendive-desktop` launcher, portable launcher and WiX packaging.
- `protocol/` — client/brain WebSocket protocol schema.
- `docs/` — official static website source for <https://opendive-ai.vercel.app/>.
- `release/windows/` — local v1.1.0 release notes, build notes, checksums and built artifacts.
- `tests/` — offline automated tests (no real screen capture or input injection).

## Known limitations (v1.1.0)

These are verified limitations from [`release/windows/RELEASE_NOTES-v1.1.md`](release/windows/RELEASE_NOTES-v1.1.md):

- **Email integration is not connected.** The adapter contract and empty registry exist, but no Gmail/Microsoft/IMAP adapter is shipped and no account is reported as connected.
- **No live provider/voice tests were run in the build environment.** No real API keys, real speech-to-text or real Live voice calls were available there; the scripted `fake:demo` provider was used for UI and workflow verification.
- **Drive mode:** real mouse/keyboard control and confirmations were tested in v1.0 with a mock model server; the v1.1 click-pulse and overlay changes were not re-tested against a real model.
- **Timezones:** schedules use this PC's local time or fixed UTC offsets. IANA zone names (for example `Europe/Paris`) are not available in the bundled runtime.
- **Workflows run only while Opendive is open.** If the PC or app was off at the scheduled time, an enabled workflow catches up once on the next start.
- **Dynamic Island:** Pause/Resume is not part of the brain protocol; Stop ends the current task.
- **Unsigned binaries:** the installer and portable executable are not code-signed, so SmartScreen may warn.
- **Portable startup:** the portable `.exe` unpacks on first run; subsequent starts use the unpacked copy under `%LOCALAPPDATA%\Opendive\portable\<tag>`.
- **WebView2:** required for the main window (included in Windows 11); Edge app mode is the fallback when pywebview fails.
- **No published GitHub Release:** the repository has no published download release yet; build locally or use the local artifacts listed above.

## Contributing and security

Contributions are welcome; see [CONTRIBUTING.md](CONTRIBUTING.md) for the Windows development workflow and merge rules. Tests stay offline, dry-run remains the default, dependencies are pinned, and no remote telemetry is allowed.

For vulnerabilities, see [SECURITY.md](SECURITY.md). Report suspected issues privately rather than in a public issue.

## License and third-party attribution

OpenDive is free software: you can redistribute it and/or modify it under the terms of the **GNU General Public License, version 3** (`GPL-3.0-only`), as published by the Free Software Foundation. See the full [LICENSE](LICENSE).

Third-party components and attributions:

- **Dexter-1** — the optional pointer lane talks to Steelman Labs' Dexter-1 0.8B model and server, licensed under Apache-2.0; neither is bundled here.
- **Rust crates** — dependencies are pinned in `clients/Cargo.lock`; permissive licenses (MIT, Apache-2.0, etc.) and notices remain with their respective crates.
- **Windows key/pointer mappings** — the Rust client's Windows mappings were ported from a fork's Windows implementation (MIT); see [`clients/MONOREPO.md`](clients/MONOREPO.md) for the preserved attribution.
- **Interface fonts** — Geist and Geist Mono are used under the SIL Open Font License 1.1; see [`docs/assets/fonts/LICENSE-geist.txt`](docs/assets/fonts/LICENSE-geist.txt).

## Official links

- Website: <https://opendive-ai.vercel.app/>
- Source code: <https://github.com/Alshahriar-07/OpenDive>
- Releases (no published binary release yet): <https://github.com/Alshahriar-07/OpenDive/releases>
- License: [LICENSE](LICENSE)
