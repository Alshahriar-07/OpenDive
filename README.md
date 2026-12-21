<h1 align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/opendive-logo-dark.png">
    <source media="(prefers-color-scheme: light)" srcset="assets/opendive-logo-light.png">
    <img src="assets/opendive-logo-light.png" alt="Opendive" width="320">
  </picture>
</h1>

<p align="center">
  <b>Your open-source AI desktop assistant for Windows.</b><br>
  <sub>Talk to it, automate workflows, and let it work in your apps — with the model <i>you</i> choose.</sub>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/platform-Windows%2010%2F11%20x64-0078D4?style=for-the-badge&logo=windows11&logoColor=white" alt="Platform: Windows 10/11 x64">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-GPL--3.0-blue?style=for-the-badge" alt="License: GPL-3.0"></a>
  <img src="https://img.shields.io/badge/version-2.5.0-2563EB?style=for-the-badge" alt="Version 2.5.0">
  <img src="https://img.shields.io/badge/telemetry-none-2EA44F?style=for-the-badge" alt="No telemetry">
</p>

<p align="center">
  <a href="https://opendive-ai.vercel.app/"><b>Website</b></a> &nbsp;·&nbsp;
  <a href="#-quick-start"><b>Quick start</b></a> &nbsp;·&nbsp;
  <a href="#-whats-new-in-v20"><b>What's new</b></a> &nbsp;·&nbsp;
  <a href="#-privacy--security"><b>Privacy</b></a> &nbsp;·&nbsp;
  <a href="#-build-from-source"><b>Build</b></a> &nbsp;·&nbsp;
  <a href="https://github.com/Alshahriar-07/OpenDive"><b>GitHub</b></a>
</p>

---

Opendive is a Windows-first, model-agnostic desktop agent. It pairs a native Windows app (shown as `Opendive` in the Start menu and window title) with a local Python brain. The app sees your screen, takes voice or text instructions, runs every task through a safety gate, and only moves the real mouse and keyboard **after you grant Drive permission**. Use a hosted provider, or keep the model entirely on your own PC.

## Table of contents

- [Highlights](#highlights)
- [Compatibility](#compatibility)
- [What's new in v2.0](#whats-new-in-v20)
- [Quick start](#quick-start)
- [Using Opendive](#using-opendive)
- [Privacy & security](#privacy--security)
- [Providers & models](#providers--models)
- [Command line](#command-line)
- [Architecture](#architecture)
- [Build from source](#build-from-source)
- [Known limitations](#known-limitations)
- [Contributing & security](#contributing--security)
- [License & attribution](#license--attribution)

## Highlights

| | |
|---|---|
| **Live voice** | Talk or hold-to-talk. Gemini Live is the default, with a transcript card under your cursor. |
| **Smart permissions** | Safe, reversible actions run automatically. Risky ones ask first, even by voice. |
| **Liquid Glass island** | Translucent Dynamic Island with six animated states. |
| **Bring your own model** | OpenRouter, OpenAI, Anthropic, Gemini, DeepSeek, Ollama, LM Studio, vLLM and more. |
| **Local-first** | No telemetry. Keys in Windows DPAPI. Logs and settings stay on your PC. |
| **Workflows** | Describe a schedule, confirm the card, and OpenDive runs it. |
| **No Python needed** | The installer and portable `.exe` bundle their own runtime. |

## Compatibility

| | |
|---|---|
| **Supported target** | Windows 10/11 **x64** (v2.5.0 installers are x64 builds) |
| **Runtime** | WebView2 for the native window (included in Windows 11). If pywebview can't start, the app falls back to Edge app mode. |
| **For end users** | No Python needed. Everything is bundled. |
| **macOS / Linux** | No release is provided. Don't assume they work. |
| **Version** | **v2.5.0** (21 December 2026). Artifacts are in [`release/v2.5/`](release/v2.5/) with `SHA256SUMS.txt` and `RELEASE_NOTES.md`. |

## What's new in v2.0

<table>
<tr>
<td width="50%" valign="top">

### Gemini by default
`gemini-3.1-flash-lite` is the default provider, with Live Voice Mode (`gemini-live:gemini-live-1`) that starts automatically when you enable the app. Paste your Gemini API key once. Keys stay in the Windows DPAPI store (`%APPDATA%\Opendive\secrets.dat`), never in settings or logs. Other providers (OpenAI, Anthropic, local models) remain available.

</td>
<td width="50%" valign="top">

### Live-first interface
**Chat is removed.** Live is the main view: talk or hold to talk, with the transcript card under the cursor and approval actions on screen.

</td>
</tr>
<tr>
<td valign="top">

### Normal / Max safety modes
Normal is the default: ordinary actions run automatically, while bulk delete, drive wipe, system uninstall, money transfers and system-security changes show an inline Island confirmation for 8 seconds. Max mode performs actions without asking. Say or tap Yes/No; pressing Esc twice stops everything.

</td>
<td valign="top">

### Liquid Glass Dynamic Island
A translucent glass pill with real backdrop blur when Windows provides it (falls back to translucent glass), morphing size, and six states: **idle, listening, thinking, speaking, acting** and **error**. Listening, thinking and speaking animate; inline confirmations show in the pill and timeout as No.

</td>
</tr>
<tr>
<td valign="top">

### Cursor skin & transcript
The overlay draws the `assets-logo/opendive-cursor.cur` skin (DPI-scaled, hotspot from the file; the system cursor is unchanged) and reveals the transcript under the cursor word by word with a subtle upward settle.

</td>
<td valign="top">

### Persistent background assistant
Closing the window hides it. The tray icon offers *Show Opendive, Hide Window, Pause Assistant, Disable AI Session* and *Exit Opendive*. A local **Vosk** wake word (“Opendive”, “Open Drive”, “Open Dive”) runs offline, hands the microphone to Live Voice Mode and takes it back when Live ends. Only **Exit** stops the background service.

</td>
</tr>
<tr>
<td colspan="2" valign="top">

### Opera GX-style setup wizard
WPF .NET 8 wizard with Welcome, Agreement, Install Location, Options, Install and Done pages. Explicit policy acceptance, per-user install as the default, optional all-users elevation, **Modify / Repair / Uninstall** for an existing install, and an embedded payload zip. Logs stay under `%LOCALAPPDATA%\Opendive\logs`; the wizard has no network calls.

</td>
</tr>
</table>

> **Also from v1.2:** workflows, local speech models and all earlier safety features remain.

## Quick start

### 1. Verify the download

The two release files are in [`release/v2.0/`](release/v2.0/). Check their SHA-256 hashes in PowerShell before running them:

```powershell
Get-FileHash -Algorithm SHA256 .\release\v2.0\Opendive-v2.0-Installer.exe
Get-FileHash -Algorithm SHA256 .\release\v2.0\Opendive-v2.0-x64.exe
```

Compare with [`SHA256SUMS.txt`](release/v2.0/SHA256SUMS.txt). See [`RELEASE_INFO.md`](release/v2.0/RELEASE_INFO.md) for sizes, hashes and the changelog.

### 2. Pick your flavor

| File | How it works |
|---|---|
| **`Opendive-v2.0-Installer.exe`** | Setup wizard (WPF, .NET 8, embedded MSI). Installs for all users into Program Files (or a folder you choose), adds the Start menu entry, optional desktop shortcut, optional start-with-Windows entry and background-assistant startup, and lets you choose the wake word. Uninstall from *Apps & features* or the wizard. |
| **`Opendive-v2.0-x64.exe`** | Portable single-file app. No install, no separate Python. On first run it unpacks itself under `%LOCALAPPDATA%\Opendive\portable\<tag>`, so the first start takes a little longer. The wake-word model is downloaded once on first use into `%APPDATA%\Opendive\models` (SHA-256 verified). |

> [!WARNING]
> **Unsigned build.** The installer and executables are not code-signed (there is no certificate in this build), so Windows SmartScreen may warn on first run. Verify the SHA-256 hash above before choosing to run it.

> [!NOTE]
> **Your data survives upgrades.** Settings, saved keys, workflows and logs live in `%APPDATA%\Opendive`. Upgrades keep that folder, and an uninstall keeps user data too unless you remove it yourself.

## Using Opendive

1. Start **Opendive** from the Start menu (or run the portable `.exe`).
2. Open **Settings → AI Providers**, pick a provider and save its API key, or choose **Demo (scripted)** / a local provider such as Ollama. Key status and connection tests use real HTTP requests.
3. Use **Live** to talk, hold-to-talk, see the live screen preview, the activity log and the task list.
4. Describe a schedule and confirm the workflow card with **Create workflow**.
5. Use **Workflows** to inspect runs, run now, pause/resume, edit or delete.

### Modes

| Mode | Behavior |
|---|---|
| **Dry run** *(default)* | Plans each step and shows what it would do. Posts no input. |
| **Guide** | Explains and points/draws on screen. Never clicks or types. |
| **Drive** | Moves the real mouse, clicks, scrolls and types through Windows `SendInput`. Requires **Allow mouse and keyboard control** and the explicit Drive consent dialog. |
| **Background** *(engine/headless only)* | The engine and the headless client (`opendive-windows --mode background`) can act on a bound target app without moving the pointer. The desktop mode picker offers Dry run, Guide and Drive. |

The engine defaults to Dry run with `drive_consent = false`. In **Private mode** (`Settings → Screen Capture`), capture is limited to one selected app's window region, and Drive refuses to act when that app is not in front.

### Keyboard shortcuts

Changeable in **Settings → Keyboard Shortcuts**.

| Action | Default |
|---|---|
| Talk / voice input | <kbd>Ctrl</kbd> + <kbd>Alt</kbd> + <kbd>Q</kbd> |
| Emergency stop | <kbd>Ctrl</kbd> + <kbd>Alt</kbd> + <kbd>End</kbd> |
| Open Opendive | <kbd>Ctrl</kbd> + <kbd>Alt</kbd> + <kbd>O</kbd> |
| Stop everything | Press <kbd>Esc</kbd> twice |

> [!TIP]
> Moving the mouse or typing yourself interrupts Drive actions and releases held keys/buttons. Touch or type during a run to take back control.

### Voice and speech

- **Push-to-talk** uses a configured speech-to-text provider. The default speech-to-text setting is **Off**. Choose OpenAI, Gemini, DeepSeek, Groq or a local Whisper-compatible server in **Settings → Voice & Speech** (or Models → Agent roles).
- **Live voice and screen** (Go Live) defaults to `gemini-live:gemini-live-1`. OpenAI Realtime and Qwen Omni are also listed.
- **Spoken replies** are off by default. Turn on **Speak answers aloud** to use Windows speech voices, choose a system voice and set the speaking rate.

## Privacy & security

<table>
<tr>
<td width="50%" valign="top">

**What leaves your computer**

- The selected **planner model** receives the screen frames needed to plan (changes only, JPEG, default up to 1280 px long edge at 4 fps while active, quality 70), the task text and conversation context.
- A hosted **safety checker** or hosted **speech-to-text / Live** provider receives data for its role *only if you configure it*.
- The default safety/risk checker is the offline `local` heuristic (no key, stays on this PC).
- The default provider is OpenRouter with model `anthropic/claude-haiku-5.5`. Change both in the app.

</td>
<td width="50%" valign="top">

**What stays on your computer**

- **No telemetry or analytics** is built in.
- Logs, chats, workflows, settings and audit records stay local under `%APPDATA%\Opendive` or `%LOCALAPPDATA%` (the exact folder is shown in *Settings → Advanced → Storage*).
- The UI server listens on `127.0.0.1` on a random port with a per-launch token and is never exposed to the network.

</td>
</tr>
</table>

- **API keys** are encrypted with Windows DPAPI (`CryptProtectData`, bound to the current Windows user plus app entropy) and stored in `%APPDATA%\Opendive\secrets.dat`. The UI can only ask whether a key is saved, never display it. A brain started by the app receives only the needed keys in its child-process environment. Command-line tools read keys from environment variables at call time.
- **Private mode** limits capture and control to the selected app window region.

> [!CAUTION]
> The Python desktop capture path does not read Windows UI Automation trees or mask password fields in pixels. Avoid showing sensitive fields on screen while a hosted model is active, or use a local model.

## Providers & models

The desktop provider list is defined in [`src/opendive/desktop/providers.py`](src/opendive/desktop/providers.py).

| Provider | Default model / note |
|---|---|
| **OpenRouter** *(default)* | `anthropic/claude-haiku-5.5` |
| **OpenAI** | `gpt-6-luna` |
| **Anthropic** | `claude-haiku-5-5` |
| **Google Gemini** | `gemini-3.1-flash-lite` |
| **DeepSeek** | `deepseek-flash` |
| **Vercel AI Gateway** | `anthropic/claude-haiku-4.5` |
| **Ollama** *(local)* | `qwen3-vl:4b-instruct` |
| **LM Studio** / **vLLM** *(local)* | Local OpenAI-compatible endpoints |
| **OpenAI-compatible server** | Any HTTPS endpoint (or HTTP on loopback) |
| **ChatGPT plan (Codex CLI)** | Uses your own signed-in Codex CLI |
| **Demo (scripted)** | `fake:demo`, an offline scripted dry-run provider for trying the UI without a key |

<details>
<summary><b>Speech, Live and safety-checker choices</b></summary>

<br>

| Role | Choices |
|---|---|
| **Speech-to-text** | Off, OpenAI `gpt-4o-mini-transcribe`, Gemini `gemini-2.5-flash`, DeepSeek ASR, Groq `whisper-large-v3-turbo`, local OpenAI-compatible `whisper-1` server |
| **Live** | Gemini Live, OpenAI Realtime, Qwen Omni |
| **Safety checker** | Offline `local` (default), OpenAI `gpt-6-luna`, Gemini `gemini-3.1-flash-lite` |

</details>

<details>
<summary><b>Environment variables for the command line</b></summary>

<br>

Keys come from environment variables such as `OPENROUTER_API_KEY`, `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `GEMINI_API_KEY`, `DEEPSEEK_API_KEY` and `AI_GATEWAY_API_KEY`. See [`.env.example`](.env.example). Custom endpoints can be set per provider in the app or in the brain config/CLI.

</details>

## Command line

The optional Python package installs the `opendive` console script (also runnable as `python -m opendive`).

```powershell
opendive doctor                         # check setup, keys and providers
opendive desktop                        # run the Windows desktop app
opendive run --dry-run --text "open Notepad"
opendive run --provider fake:demo --decider local --text "show me a dry run"
opendive models                         # list a provider's public models (no key sent)
opendive serve                          # local brain WebSocket server
opendive speech-model install parakeet:v3
opendive notes list
opendive replay runs/                   # timing table from local JSONL logs
opendive bench                          # measure capture/provider latency
```

The installer's `bin` folder is on `PATH` and contains the headless Rust client `opendive-windows` as well as the app launchers. The headless client accepts `--mode dry-run|background|guide` and **refuses `--mode drive`** because it has no consent UI. See [`clients/windows/README.md`](clients/windows/README.md).

## Architecture

```mermaid
flowchart LR
    U[You: Live voice, shortcuts] --> UI[Opendive Desktop UI<br/>pywebview / WebView2 + local loopback server]
    UI --> E[Desktop engine<br/>screen capture, SendInput, overlay]
    E <-->|WebSocket loopback + owner token| B[Python brain<br/>planner, safety gate, tasks, Live]
    B -->|HTTPS / localhost| P[Your chosen provider or local model]
    UI --> W[Workflow scheduler<br/>SQLite workflows.db]
    UI --> C[Chat history<br/>SQLite chat.db]
    E --> O[Dynamic Island + cursor/caption overlay]
    E --> K[Safety: confirmations, risk check, Esc twice, kill switch]
```

| Path | Purpose |
|---|---|
| `src/opendive/desktop/` | Windows desktop app: local UI server, engine, overlay, Dynamic Island, SQLite chat/workflow stores, scheduler, DPAPI key store and provider helpers |
| `src/opendive/` | Python brain and providers, safety gate, act/executor, capture, Live mode, CLI and speech support |
| `clients/windows/` | Rust headless client, windowless `opendive-desktop` launcher, portable launcher and WiX packaging |
| `protocol/` | Client/brain WebSocket protocol schema |
| `docs/` | Source of the official website, <https://opendive-ai.vercel.app/> |
| `release/` | Release notes, build notes, checksums and built artifacts (`v2.0/` and `windows/`) |
| `tests/` | Offline automated tests (no real screen capture or input injection) |

## Build from source

### Run from a development checkout

Requires Python 3.11+ (64-bit) on Windows.

```powershell
git clone https://github.com/Alshahriar-07/OpenDive.git
cd OpenDive
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m opendive desktop
```

The desktop command starts the bundled local UI server, window, overlay, Dynamic Island, workflow scheduler and island.

### Package the v2.5.0 release

**Requirements:** Windows 10/11 x64 with WebView2, Rust toolchain with the `x86_64-pc-windows-gnu` target, a host Python 3.13 x64 matching the bundled embeddable runtime, .NET 8 SDK (WiX 5 and the WPF setup wizard), and network access during the build. Full details are in [`release/windows/BUILD-v1.1.md`](release/windows/BUILD-v1.1.md) and [`release/v2.5/RELEASE_NOTES.md`](release/v2.5/RELEASE_NOTES.md).

Build the MSI, the payload setup wizard, the fallback WiX bundle and the portable executable from the repository root:

```powershell
$env:PATH = "$HOME\.cargo\bin;$env:PATH"
powershell -NoProfile -ExecutionPolicy Bypass -File clients\windows\packaging\build-msi.ps1 `
  -HostPython "C:\Path\To\Python313\python.exe" -Version 2.5.0
```

Outputs are copied to `release\v2.5\Opendive-2.5.0-Setup.exe` and `release\v2.5\Opendive-2.5.0-x64.exe`, with `SHA256SUMS.txt`, `RELEASE_NOTES.md`, the license and third-party notice files. The build script does not sign, upload or publish anything.
2.5\Opendive-2.5.0-Setup.exe` and `release2.5\Opendive-2.5.0-x64.exe`, with `SHA256SUMS.txt`, `RELEASE_NOTES.md`, the license and third-party notice files. The build script does not sign, upload or publish anything.

## Known limitations

Verified limitations from [`RELEASE_NOTES-v1.1.md`](release/windows/RELEASE_NOTES-v1.1.md), carried into v2.0.

- **Email integration is not connected.** The adapter contract and empty registry exist, but no Gmail/Microsoft/IMAP adapter ships and no account is reported as connected.
- **No live provider/voice tests in the build environment.** No real API keys, speech-to-text or Live voice calls were available there. The scripted `fake:demo` provider was used for UI and workflow verification.
- **Drive mode:** real mouse/keyboard control and confirmations were tested in v1.0 with a mock model server. Later click-pulse and overlay changes were not re-tested against a real model.
- **Timezones:** schedules use this PC's local time or fixed UTC offsets. IANA names (for example `Europe/Paris`) are not available in the bundled runtime.
- **Workflows run only while Opendive is open.** If the PC or app was off at the scheduled time, an enabled workflow catches up once on the next start.
- **Dynamic Island:** Pause/Resume is not part of the brain protocol. Stop ends the current task.
- **Unsigned binaries:** SmartScreen may warn.
- **Portable startup:** the `.exe` unpacks on first run. Later starts use the unpacked copy under `%LOCALAPPDATA%\Opendive\portable\<tag>`.
- **WebView2:** required for the main window (included in Windows 11). Edge app mode is the fallback when pywebview fails.
- **No published GitHub Release yet:** build locally or use the local artifacts above.

## Contributing & security

Contributions are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md) for the Windows development workflow and merge rules. Tests stay offline, dry-run remains the default, dependencies are pinned, and no remote telemetry is allowed.

For vulnerabilities, see [SECURITY.md](SECURITY.md). Please report suspected issues **privately**, not in a public issue.

## License & attribution

OpenDive is free software: you can redistribute it and/or modify it under the terms of the **GNU General Public License, version 3** (`GPL-3.0-only`), as published by the Free Software Foundation. See [LICENSE](LICENSE).

**Third-party components**

- **Dexter-1** — the optional pointer lane talks to Steelman Labs' Dexter-1 0.8B model and server (Apache-2.0). Neither is bundled here.
- **Rust crates** — pinned in `clients/Cargo.lock`. Permissive licenses (MIT, Apache-2.0, etc.) and notices remain with their crates.
- **Windows key/pointer mappings** — ported from a fork's Windows implementation (MIT). See [`clients/MONOREPO.md`](clients/MONOREPO.md) for the preserved attribution.
- **Interface fonts** — Geist and Geist Mono under the SIL Open Font License 1.1. See [`docs/assets/fonts/LICENSE-geist.txt`](docs/assets/fonts/LICENSE-geist.txt).

---

<p align="center">
  <a href="https://opendive-ai.vercel.app/">Website</a> &nbsp;·&nbsp;
  <a href="https://github.com/Alshahriar-07/OpenDive">Source code</a> &nbsp;·&nbsp;
  <a href="https://github.com/Alshahriar-07/OpenDive/releases">Releases</a> <sub>(no published binary release yet)</sub> &nbsp;·&nbsp;
  <a href="LICENSE">License</a>
  <br><br>
  <sub>Created by <a href="https://github.com/Alshahriar-07">Al Shahriar</a></sub>
</p>