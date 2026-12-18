# OpenDive for Windows

OpenDive v1.1.0 targets **Windows 10/11 x64**. It ships a desktop app (native window via pywebview/WebView2 with Edge app mode fallback, plus a bundled local Python brain) and a headless Rust client, `opendive-windows`.

Official repository: <https://github.com/Alshahriar-07/OpenDive>  
Official website: <https://opendive-ai.vercel.app/>  
License: GPL-3.0-only (see the repository `LICENSE`).

## Local v1.1.0 artifacts

The local artifacts live under `release/windows/` in the repository checkout. No GitHub Release is published yet. The installer and portable executable are **unsigned**, so Windows SmartScreen may warn.

| File | What it is |
|---|---|
| `Opendive-v1.1-Installer.exe` | Per-machine installer. Installs to Program Files, adds a Start menu shortcut named **Opendive** that runs `bin\opendive-desktop.exe` without a console window, and adds `bin` to `PATH`. Uninstall from **Apps & features**. |
| `Opendive-v1.1-x64.exe` | Portable single-file app. No install and no separate Python needed. Unpacks under `%LOCALAPPDATA%\Opendive\portable\<tag>` on first run; the first start takes a little longer. |

SHA-256 checksums (`release/windows/SHA256SUMS-v1.1.txt`):

```text
f86936a38eeebb36a50f85ae8dc0940b2e7a688438662c8d57de2767456c404a *Opendive-v1.1-Installer.exe
549deb103865a7d2bd7e1998e3f957a5f3855b150d4a2694dbe2ce296267116a *Opendive-v1.1-x64.exe
```

Verify before running:

```powershell
Get-FileHash -Algorithm SHA256 .\release\windows\Opendive-v1.1-Installer.exe
Get-FileHash -Algorithm SHA256 .\release\windows\Opendive-v1.1-x64.exe
```

User data stays in `%APPDATA%\Opendive` across upgrades: settings, DPAPI-encrypted secrets (`secrets.dat`), chat (`chat.db`), workflows (`workflows.db`), MCP policy and `mcp-audit.jsonl`.

## Desktop app (v1.1.0)

- **Chat workspace (default view):** persistent SQLite chat history, task cards and workflow cards. Type a task or a plain-language schedule; schedule phrases show a confirmation card before anything is saved.
- **Workflows:** persistent SQLite scheduler with intervals, daily times, chosen weekdays, one-time runs, pause/resume/edit/delete, **Run now**, duplicate-run leases, retry once or twice, run history and optional catch-up of a missed run on next start while Opendive is open. Schedules use PC local time or fixed UTC offsets only.
- **MCP server management:** hidden child on `127.0.0.1` (Streamable HTTP) with per-client hashed tokens shown once, permission presets, mode cap, rotation/revocation, local stdio configuration and audit log at `%APPDATA%\Opendive\mcp-audit.jsonl`.
- **Dynamic Island:** always-on-top pill showing real task state with **Talk**, **Stop** and **Open**; switching apps can minimize the window to the Island. Pause/Resume is not in the brain protocol; Stop ends the current task.
- **Cursor overlay:** indigo while acting/clicked, teal for your clicks, grey when idle; real click pulses in Drive and adjustable strength (30%–100%).
- **Modes:** Dry run is the default (plans only). Guide explains and points without acting. Drive uses real mouse/keyboard through Windows `SendInput` after **Allow mouse and keyboard control** and the Drive consent dialog. Background exists in the engine and the headless `opendive-windows` client, not in the v1.1.0 desktop mode picker.
- **Providers:** OpenRouter (default, `anthropic/claude-haiku-5.5`), OpenAI, Anthropic, Google Gemini, DeepSeek, Vercel AI Gateway, Ollama, LM Studio, vLLM, OpenAI-compatible server, ChatGPT plan via Codex CLI, and scripted Demo (`fake:demo`). Speech-to-text defaults to Off; Live choices default to Gemini Live when enabled.
- **Privacy and keys:** no remote telemetry. Keys are encrypted with Windows DPAPI in `%APPDATA%\Opendive\secrets.dat`. Private capture limits the desktop engine to one selected app window region; Drive refuses when that app is not in front. The Python desktop capture path does not read UI Automation trees or mask password pixels.

## Build and package desktop v1.1.0

Complete requirements and steps are in [`release/windows/BUILD-v1.1.md`](../../release/windows/BUILD-v1.1.md) and [`release/windows/RELEASE_NOTES-v1.1.md`](../../release/windows/RELEASE_NOTES-v1.1.md). From the repository root in PowerShell:

```powershell
$env:PATH = "$HOME\.cargo\bin;$env:PATH"
powershell -NoProfile -ExecutionPolicy Bypass -File clients\windows\packaging\build-msi.ps1 `
  -HostPython "C:\Path\To\Python313\python.exe" -Version 1.1.0
```

The script builds `opendive-windows.exe`, the windowless `opendive-desktop.exe` launcher and `opendive-portable.exe` with `+crt-static`; downloads and verifies signed python.org embeddable Python 3.13.17; installs hash-locked dependencies from `scripts\brain-lock-windows.txt`; builds the MSI with WiX 5.0.2; then builds the installer bootstrapper and appends the staged app zip to the portable launcher. Outputs go to `clients\windows\packaging\out\` and are copied to `release\windows\` as `Opendive-v1.1-Installer.exe` and `Opendive-v1.1-x64.exe`. It does not sign, upload or publish anything.

The Start menu shortcut runs `bin\opendive-desktop.exe`; the windowless launcher starts the bundled Python and opens the desktop app. No console window appears, and the app stops with the launcher.

## Headless Rust client: `opendive-windows`

The Rust client shares the OS-neutral core in `../core` and talks to the local brain over the loopback WebSocket.

```text
opendive-windows [--brain ws://127.0.0.1:8765/v1/session] [--text "..."]
                 [--mode dry-run|background|guide] [--private APP] [--seconds N]
opendive-windows --fake ...      # fake backends: nothing captured or touched
```

- **Dry run is the default.** Full-screen capture is the default scope.
- **`--private APP`** binds the session to the topmost running instance of that executable (pid plus process creation time): for example `notepad`. Behavior is fail-closed: no matching window means no frame. `--private WindowsTerminal` and `--private ApplicationFrameHost` are refused because those windows can host other programs; run a shell in its own console (`conhost.exe powershell`) and name the shell, or name a Store app by its own executable (`Notepad`, `CalculatorApp`). When no window matches, the error lists the visible windows considered (title, executable, reason). Titles can name files, so edit them before sharing.
- **Background mode needs `--private APP`.** It acts only on the bound app; a full-screen session binds none. Background works in the engine and headless client; the desktop app does not offer it in its mode picker.
- **Drive mode is refused by the headless binary** (`--mode drive`), because Drive requires a consent UI the headless client does not have. The desktop app is the supported way to grant Drive consent.
- **Esc twice** stops the session in every mode. A client with no UI denies confirmations. Takeover by your own input interrupts running commands or held keys/buttons in Drive and Dry run; held keys/buttons are released. Esc may not reach the client while an elevated window has focus; click a normal window first.
- **Command results and replies** go to stdout. Exit status is 0 when done, stopped with Esc twice, or a connection check with no `--text`; 1 when the brain stopped the task, `--seconds` expired, or the run failed; 2 for bad arguments including blank `--text`.
- **Platform:** the session sends `platform: "windows"`, so the brain plans ctrl shortcuts and applies Windows shell rules. The client is per-monitor DPI aware (v2), so coordinates are physical pixels and displays report scale 1. Full-screen capture uses the primary monitor; `--private APP` picks the monitor showing the largest part of the app's topmost visible window for the session.

### What each part does

| Part | Windows API | Decisions (tested on any OS) |
|---|---|---|
| Process identity, window list | `OpenProcess` + `GetProcessTimes`, `EnumWindows`, `IsWindowVisible`, `IsIconic`, `DWMWA_CLOAKED`, `DWMWA_EXTENDED_FRAME_BOUNDS` | `winlist.rs` |
| Capture, full screen | Windows.Graphics.Capture monitor item, D3D11 staging readback, WIC JPEG | `frame.rs` (crop, fit long edge to 1920) |
| Capture, Private mode | one capture item per top-level window of the target, composited on black; no window or failed capture means no frame; frame owner is the target | `frame.rs`, `winlist.rs` |
| Accessibility | `IUIAutomation`, `ElementFromHandleBuildCache` on the target's windows, one cache request | `uia.rs` |
| Secure fields | `IsPassword` cached; password values never in the cache and never read or acted on; fields under a password are never read | `uia.rs` |
| Act, background | `InvokePattern`, `TogglePattern`, `SelectionItemPattern`, `ExpandCollapsePattern`, `ValuePattern.SetValue`, `SetFocus`; raw lines posted to the target's own windows; pointer never moves | `uia.rs`, `background.rs`, `winlist.rs` |
| Act, drive | `SendInput` with `EVENT_TAG` in `dwExtraInfo`; typed text one character per call with 15 ms pause (brain refuses Drive `type` over 1,000 characters); user input, lost hooks, held modifiers or another window in front stops the line; Private mode requires points/presses on target and target in front | `keys.rs` |
| Held keys/buttons | held input tracked and released on Esc twice, takeover, `release all`, failed `SendInput`, and exit | core `plan::Held`, `Input::release_all`; `keys.rs` |
| Esc twice, takeover | low-level keyboard/mouse hooks on their own thread, never swallowing input; hook loop failure stops the session | `hooks.rs`, core `safety.rs`, `session.rs` |

If Windows builds fail with `LNK1104: cannot open file ...build_script_build-*.exe`, the checkout path is too long for the linker (paths under `clients\target` add about 130 characters). Clone to a shorter path or set a short target folder for the session:

```powershell
$env:CARGO_TARGET_DIR = "C:\ft"
```

### Tests

From the repository root in PowerShell:

```powershell
cargo test --locked --manifest-path clients\Cargo.toml -p opendive-windows
cargo clippy --locked --manifest-path clients\Cargo.toml -p opendive-windows --all-targets -- -D warnings
cargo test --locked --manifest-path clients\Cargo.toml -p opendive-client-core
```

`tests/e2e_windows.rs` runs on a real Windows desktop when `OPENDIVE_WINDOWS_E2E=1` is set in CI. It starts the brain with the scripted fake model and the Win32 fixture app (a Name field, a Password field with a known secret, a button), binds to the fixture in Private mode, types and presses the button through UI Automation, and checks that the fixture saw the press, the secret never appeared, reads/frames belonged to the fixture, full-screen capture produced a JPEG of the primary display, and the hooks treat user Esc twice as stop while ignoring the agent's own tagged Esc.

MSI/WiX and Windows input checks run through `pytest` as described in `CONTRIBUTING.md` and `release/windows/BUILD-v1.1.md`.

## Known limitations (v1.1.0)

- Email integration is not connected; the adapter contract and empty registry exist.
- No live provider, speech-to-text or Live voice tests were run in the build environment; the scripted demo provider was used for UI and workflow verification.
- Drive mode was tested in v1.0 with a mock model server; v1.1 click-pulse and overlay changes were not re-tested against a real model.
- Workflows run only while Opendive is open; schedules use PC local time or fixed UTC offsets only.
- The installer and portable executable are unsigned, so Windows SmartScreen may warn.
- A real install/upgrade/uninstall through the installer was not run in the build environment (the build shell was not elevated); package tables were checked.
- WebView2 is required for the main window; Edge app mode is the fallback if pywebview cannot start.

## Credit

The Windows key and pointer mapping (`clients/windows/src/keys.rs`) includes code ported from the Windows implementation in the aievolutionpl/Voice-control-agent fork (`src/opendive/act/windows.py`, MIT, <https://github.com/aievolutionpl/Voice-control-agent/blob/main/LICENSE>). Rust crates keep their own permissive license notices.
