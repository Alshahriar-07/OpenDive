# Opendive v2.0.0 — Design

Date: 2026-12-19
Status: Approved for planning

## 1. Intent and why

Opendive is a voice-first, hands-free desktop AI assistant for Windows. v2.0
makes it truly hands-free: the assistant starts talking as soon as the user
enables it, keeps running when the main window is closed, wakes on the spoken
name "Opendive", asks for permission by voice instead of dialogs, and defaults
to Google Gemini with Live Voice Mode.

The chat window worked against this goal: it pulled the user back to the
keyboard. The v2.0 app keeps the voice transcript but removes the standalone
chat page.

## 2. Goals, non-goals, anti-goals

### Goals

- Remove the standalone Chat interface; keep the voice conversation history.
- Google Gemini is the default provider and is pre-selected in every provider
  and model control. Live Voice Mode is the default mode and starts
  automatically when the assistant is enabled.
- Replace per-action confirmation dialogs with a permission classifier and
  hands-free voice approval.
- Liquid Glass Dynamic Island with animated, distinct states.
- Use the existing cursor skin from `assets-logo/` and improve the transcript
  under the cursor.
- Persistent background assistant: closing the window hides it; the wake word
  "Opendive" (also "Open Drive"/"Open Dive") wakes the assistant at any time;
  only explicit Exit stops the background service.
- A custom dark installer wizard (Opera GX style) with real privacy and terms
  text, verified by fresh install, upgrade from 1.2.0, repair and uninstall.
- Ship v2.0.0 with installer, x64 portable exe, checksums and release info in
  `release/v2.0/`.
- Optimize AI runtime, resources and architecture where it is cheap and safe.

### Non-goals

- No rebuild from scratch. The existing Python brain, Rust clients, WiX MSI
  and web UI stay; changes are targeted edits.
- No macOS or Linux work.
- No code signing (no certificate in this build). The SmartScreen warning is
  documented, not removed.
- No cloud wake word. No telemetry. No account system.
- No new heavyweight dependencies. No dependency where the existing pinned set
  can do the job.

### Anti-goals

- A build that silently overwrites user files or bypasses Windows UAC.
- Permission behavior that can be bypassed by phrasing speech, or that treats
  unknown actions as safe.
- An installer or privacy text that claims data is never sent when it is sent
  to the chosen AI provider.
- Features that keep the microphone, animation loop or network busy while idle.

## 3. Constraints

- Windows 10/11 x64. WebView2 is present on Windows 11 and is required for the
  main window (existing fallback: Edge app mode).
- Product name stays **Opendive** everywhere. `%APPDATA%\Opendive` and
  `%LOCALAPPDATA%\Opendive` stay unchanged. "OpenDrive" in the request was a
  typo.
- Existing users keep their explicitly chosen provider and their data.
- The existing safety gate (deny rules, risk checks, kill switch) remains the
  final check for every action.
- Existing offline tests stay offline. New tests use the scripted `fake:demo`
  provider or local fakes.
- Build machine: Python 3.12, .NET 8 SDK, Rust toolchain in `~/.cargo/bin`,
  Node 26. WiX 5 is fetched by the build script as before.

## 4. Approaches (decided in conversation)

### Wake-word engine

- **A. Vosk small English model with keyword-spotting grammar — chosen.**
  Open source (Apache-2.0), fully offline, one wheel plus a small model.
  Grammar: `["open drive", "open dive", "[unk]"]`. "opendive" is likely
  out-of-vocabulary in the small model, so the grammar uses the separable
  forms. No custom-model training needed.
- B. sherpa-onnx keyword spotting — rejected: keyword models are tuned for
  other languages; the custom phrase needs token conversion and carries a
  higher miss risk.
- C. Reuse the local speech-to-text models — rejected: rolling transcription
  costs too much idle CPU and memory.

### Installer bootstrapper

- **A. New WPF app (.NET 8) that embeds the MSI — chosen.** .NET 8 SDK is
  installed. Draws the wizard and runs the existing WiX MSI silently with the
  chosen options as properties. Trade-off: larger self-contained .exe.
- B. WiX Burn custom bootstrapper — rejected: more plumbing, WiX CLI not
  installed locally.
- C. Browser wizard — rejected: needs WebView2, not guaranteed on Windows 10.

The current WiX bundle stays as a fallback build until the new installer is
verified.

### Permission system

- **Chosen: a permission module inside the Python brain** (`safety/`), beside
  the executor. Safety must not live in the UI. The classifier sits above the
  existing safety gate, which stays the final check.

## 5. Design

Build order: 5.1, 5.2, 5.3, 5.4, 5.5, 5.6, 5.7, with 5.8 as a cross-cutting
pass. Each step is verified before the next starts.

### 5.1 Permission module

New file `src/opendive/safety/permissions.py` plus tests.

**Classifier.** `classify(action) -> Decision` with route:

- `auto` — execute immediately.
- `approve` — ask for approval (UI or voice).
- `voice` — ask for approval, and accept only an action-specific spoken phrase.

Rules, fail-closed:

- **Auto:** open apps and websites, switch windows, search, read accessible
  UI information, navigate and view files and directories, normal desktop
  control (move, click, double, drag, scroll, type, press, hold, release,
  copy, inspect, point, draw, say, wait), launch of an existing application,
  and file/directory **creation** in a user workspace folder when the target
  does not already exist.
- **Approve:** install or uninstall an application, delete a file, overwrite
  or modify an existing file, create a file or directory in a protected or
  outside-workspace location, modify a protected system file, change system
  configuration, run an administrative command.
- **Voice (explicit phrase):** bulk delete (a directory, a wildcard, or more
  than 3 files), uninstall of an application, and system-level configuration
  changes.
- **Unknown verb, unknown arguments, or unparseable target → `approve`.**
  Never `auto`.

**Path normalization.** Before any file or directory is classified:

1. Expand environment variables (`%WINDIR%`, `%APPDATA%`, …) and `~`.
2. Make the path absolute and resolve `..` and `.`.
3. Resolve symlinks and directory junctions (`os.path.realpath`).
4. Case-fold and strip trailing separators (Windows).
5. Compare against protected roots (`%WINDIR%`, `%ProgramFiles%`,
   `%ProgramFiles(x86)%`, `%ProgramData%`, `%SystemRoot%\System32`, other user
   profiles, `%APPDATA%\Opendive`) and workspace roots (Desktop, Documents,
   Downloads, Pictures of the current user).

Workspace folders: creation is `auto` only when the target does not exist.
Overwrite or existing target is always `approve`, never silent.

**Approval manager.** A registry of pending actions:

- Each entry: `id`, action summary, required phrase kind (`approve` or
  `voice`), state (`pending`, `approved`, `denied`, `expired`), created time,
  expiry.
- One approval is bound to one pending action id and is single-use. Use,
  deny, expiry, Stop or an explicit cancel all clear it.
- Timeout: 30 s for `approve`, 45 s for `voice`. Expired actions are denied.
  *(Builder call: timeouts set here; adjust only with test evidence.)*
- Emits `approval.request` and `approval.update` events to the UI, engine and
  Dynamic Island. The island shows the pending action and its state.

**Voice approval matching.**

- Accepted only while a request is pending and the assistant is not speaking
  (reply audio active → ignore approval speech).
- The utterance must be a short, direct response: after trimming filler and
  punctuation, the whole utterance must equal an allowed phrase.
  - Approve: "approve", "approved", "yes go ahead", "go ahead", "yes".
  - Deny: "deny", "denied", "cancel", "no", "stop".
  - Voice kind: the action-specific phrase, e.g. "approve delete",
    "approve uninstall", "approve system change". Plain "yes" or "approve" is
    not enough for these.
- Unrelated background speech never matches because matching is whole-utterance
  and only while a request is open.
- A denied or expired request is reported to the model as denied; it does not
  retry the same action silently.

**Integration with the existing gate.**

- `WireGate` keeps all deny rules, risk checks and the kill switch.
- When the gate would say `confirm`, the classifier decides: `auto` → run
  without prompting; otherwise consult the approval manager. The UI prompt
  stays for clicks and keys. In Live mode, voice approval runs and the app
  also shows Approve/Deny buttons as a fallback.
- Privileged actions can no longer be auto-approved by a setting. The old
  "confirmations off" shortcut does not apply to `approve`/`voice` routes in
  the desktop app. Headless CLI flags keep their documented behavior.
- The "Confirm before sensitive actions" setting is removed from the desktop
  Settings page; the classifier replaces it.

### 5.2 Provider default and Live mode

- `settings.DEFAULTS`: `provider = "gemini"`,
  `model = "gemini-3.1-flash-lite"` (the Gemini default model already defined
  in `providers.py`). `live_provider` stays `gemini-live:gemini-live-1`.
- New marker `provider_chosen` (bool). Set `true` when the user changes the
  provider or model in the UI; `false` on reset and fresh install.
- **Migration rule:** if a settings file made before v2 has
  `provider == "openrouter"` and `model == "anthropic/claude-haiku-5.5"` (the
  old default) and no `provider_chosen` marker, treat it as never chosen and
  switch to Gemini. Any other saved provider or model is kept. A saved
  provider library with an explicit Primary is kept. Missing, unreadable or
  invalid settings fall back to Gemini.
- Reset to default returns to Gemini.
- Gemini is pre-selected in every provider/model control: Live screen,
  provider selector, Settings, provider editor, router, wake-word startup and
  island runtime.
- Gemini API key: one field on first run; stored only in the DPAPI
  `SecretStore`. Never stored in settings, logs or release files.
- **Enabling OpenDrive** (one control, plus the existing Go Live button):
  initialize Gemini, start Live Voice Mode, start the microphone after
  permission is granted, show the Listening state on the island. No settings
  navigation needed.
- Errors: missing or invalid key → clear error state plus an "Add Gemini key"
  action; network loss, quota or disconnect → clear error state and automatic
  reconnect with backoff; no tight retry loop. Existing router error classes
  (quota, rate limit, auth, network, timeout) are reused.

### 5.3 Chat removal

- Remove: Chat nav item and icon, `#view-chat` section, chat-only CSS, chat
  composer and message rendering JS, chat-only endpoints, dead code, and any
  dependency that only chat used.
- Keep: `desktop/chat.py` store, message history and transcript endpoints used
  by the voice assistant. The Live view shows the voice transcript.
- Default view becomes Live (`assistant`).
- Schedule phrases still create workflows: the confirm card lives in the Live
  composer where text input remains available.
- Check that no test or endpoint still expects the Chat view; update docs and
  the About/README text that mentions Chat.

### 5.4 Background assistant and wake word

Split responsibilities into separate components:

- **Main window** (`desktop/app.py` + WebView): close button hides the window.
  It does not stop the assistant.
- **Background assistant service** (new `desktop/background.py`): owns the
  lifecycle of the assistant, island, overlay, brain and wake word. Runs while
  the window is hidden.
- **Wake word** (new `desktop/wakeword.py`): Vosk, fully offline, grammar
  `["open drive", "open dive", "[unk]"]` at 16 kHz mono, confidence threshold
  tuned on test samples. Listen thread sleeps on short chunks.
- **Dynamic Island** and **AI runtime** (Engine + brain) remain separate.

**Tray menu** (new `desktop/tray.py`, Win32 `Shell_NotifyIcon` through the
already-pinned pywin32; no new dependency). Clear, separate actions:

- Show Opendive
- Hide Window — hides the window only; assistant, island and wake word keep
  running.
- Pause Assistant — stops the current task and ends Live; island shows Paused;
  wake word stays on and resumes the assistant.
- Disable AI Session — turns the AI session off (Live closed, mic released);
  the wake word keeps listening if enabled in settings.
- Exit Opendive — the only action that stops the background service, the wake
  word listener, the island, the overlay, the brain and the tray.

**Wake-word behavior.**

- Saying "Opendive" (or "Open Drive"/"Open Dive") in any state — window
  hidden, minimized, island idle, AI session disabled, assistant paused —
  brings the assistant up and starts Live Voice Mode with Gemini.
- Microphone ownership is exclusive: the wake-word listener releases the mic
  before Live starts; when Live ends (End Live, mic error, AI session
  disabled), wake word takes the mic back if enabled.
- Single instance: the existing mutex stays; a second launch shows the hidden
  window of the first process.
- Starts at login only when the installer/startup setting is on; idle
  listening is low CPU and memory.

**Measurements.** Before/after idle CPU and memory of the background service.
False-accept and miss rates measured with generated speech samples (Windows
SAPI by default; plus recorded live samples if available): positive samples
for both phrases, negative samples with unrelated speech and near-miss words.
Report the tested threshold and the sample counts; do not claim rates that
were not measured.

### 5.5 Dynamic Island and cursor

**Dynamic Island (Liquid Glass).**

- Real backdrop blur behind the pill (DWM blur/acrylic or system backdrop via
  Win32, whichever works on the running Windows version), translucent glass
  body, 1 px specular top highlight, refined border, soft shadow, rounded
  shape. No heavy glow, no generic gradients, no clutter. If backdrop blur is
  unavailable, fall back to translucent dark glass without crashing.
- Smooth morph-style size changes when the state changes.
- Distinct animated states on one render thread; animation loop stops when
  idle:
  - Listening: mic indicator, audio-reactive waveform, gentle breathing.
  - Processing: moving light/particle effect.
  - Speaking: audio-reactive waveform.
  - Waiting for approval: subtle notification animation, shows the pending
    action and its status (pending/approved/denied/expired).
  - Idle: minimal and still.
  - Error: clear, same visual language.
- Existing engine state names map to these six states.

**Cursor skin.**

- Use `assets-logo/opendive-cursor.cur` and `.svg` unchanged. Replace the
  drawn ring with this skin on the overlay cursor window: correct DPI scaling
  and hotspot from the `.cur` file, low-latency follow of the real pointer.
- The system cursor is not changed. *(Builder call.)*
- Transcript under the cursor: smooth word-by-word/phrase reveal, subtle
  upward motion, readable text, no bounce, incremental redraw only.
- Build script copies the cursor from `assets-logo/`.

### 5.6 Installer wizard

New WPF .NET 8 app in `clients/windows/installer-wizard/`, built as a
self-contained single-file x64 .exe that embeds the built MSI.

- Pages: Welcome, Privacy Policy, Terms & Conditions, Install Location,
  Startup Preferences, Progress, Complete.
- Preferences: install folder, start with Windows, background assistant on
  startup, wake word on/off, desktop shortcut.
- Existing install detected: offer Modify, Repair, Uninstall (msiexec `/f`,
  `/x`). Upgrade over 1.2.0 uses the same UpgradeCode.
- Progress page reports real install phases (from the msiexec log), not a
  fake timer.
- The wizard runs `msiexec` with the MSI and properties (`INSTALLDIR`,
  `STARTUP`, `BACKGROUND`, `WAKE_WORD`, `DESKTOP_SHORTCUT`), then writes
  `%APPDATA%\Opendive\install_options.json`. The wizard creates the
  start-with-Windows entry (per-user Run key) and the desktop shortcut. The
  app reads `install_options.json` once on first launch, applies
  background-on-startup and wake-word on/off to settings, then marks the file
  consumed. The file contains no secrets.
- "Start with Windows" starts the app at login. "Background assistant on
  startup" starts it hidden in the tray with the island and wake word active.
  Uninstall removes the Run key, shortcuts and the app files; user data in
  `%APPDATA%\Opendive` stays unless the user removes it.
- Privacy Policy and Terms text is written from real behavior: microphone
  use, local wake word, audio/text/screen context sent to the chosen provider
  (Gemini by default; OpenAI, Anthropic or another provider only if chosen),
  local storage folders, DPAPI key handling, permission model (auto / approve
  / voice approval, UAC untouched).
- Acceptance is explicit (checkbox/text) and required before install.
- Both documents stay readable in the app later (Settings → Legal and the
  About page).
- Verification: fresh install, upgrade over 1.2.0, repair, uninstall, on a
  clean folder; plus the existing MSI tests. Keep the WiX bundle build as the
  fallback until all pass.

### 5.7 Release packaging (v2.0.0)

- Version `2.0.0` in `pyproject.toml`, MSI and bundle metadata, installer
  wizard metadata, About screen, README version text and the version test.
- Build final artifacts: `Opendive-v2.0-Installer.exe` (new wizard) and
  `Opendive-v2.0-x64.exe` (portable x64). Copy both to `release/v2.0/`.
  Older release folders are untouched.
- `release/v2.0/SHA256SUMS.txt`: one line per .exe, `<hash>  <filename>`.
- `release/v2.0/RELEASE_INFO.md`: version 2.0.0, release date, file names,
  sizes, SHA256 per file, short changelog (Chat removed, Gemini default +
  Live Mode, smart voice-approval permissions, Liquid Glass Dynamic Island,
  new cursor skin, persistent background assistant, new installer), minimum
  requirements (Windows 10/11 x64), and the unsigned-binary SmartScreen
  warning.
- Hashes are generated from the copied files with SHA256, then re-read and
  compared against both files. No keys, secrets or personal data in any
  release file.

### 5.8 Optimization and reliability pass

- AI runtime: one Live session, no duplicate requests, streaming kept,
  cancellation on Stop, reconnect with backoff, faster tool dispatch.
- Resources: wake-word listener idle sleep, island animation stops when idle,
  single microphone stream at a time, no timer or thread leaks, clean shutdown
  of every thread.
- Architecture: UI, AI runtime, permissions, voice and provider management
  stay separate; remove dead and duplicate code after chat removal; no new
  abstraction layers beyond the modules named here.

## 6. What's left to the builder

- Exact verb-to-route table and the file/system tool classification, with
  unit tests for every route and path normalization case.
- Vosk model version, file list, SHA-256 pins and packaging in the brain lock.
- Confidence threshold tuning and the speech-sample harness.
- Win32 mechanism for real backdrop blur on Windows 10 and 11, and its
  fallback.
- Animation timings and sizes for the island; transcript reveal timing.
- Wizard visual design details and msiexec log parsing for the progress page.
- Exact text of Privacy Policy and Terms (must match the behavior above).
- Measurement scripts for idle CPU/memory and wake-word rates.

## 7. Acceptance mapping

The request's final checklist maps to sections: Chat → 5.3; Gemini default and
secure key → 5.2; auto Live on enable → 5.2/5.4; other providers → 5.2;
permission auto/approve/voice, expiry, background speech → 5.1; Liquid Glass
island → 5.5; cursor skin and transcript → 5.5; close keeps assistant and wake
word → 5.4; explicit Exit → 5.4; installer and policies → 5.6; optimization →
5.8; version → 5.7; release files and hashes → 5.7; no regressions → tests at
each step.
