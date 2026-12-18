# OpenDive repository layout and Windows client

OpenDive is Windows-first. The Python brain plans; the Windows desktop app and the Rust headless client capture the screen and act in apps. They speak one protocol, written in `protocol/` and checked against implementations by tests.

## Layout

```text
src/opendive/                 Python brain, providers, safety gate, capture, Live, MCP, CLI
src/opendive/desktop/         Windows desktop app: local UI server, engine, overlay,
                              Dynamic Island, SQLite chat/workflows, DPAPI secrets,
                              workflow scheduler and MCP server manager
tests/                        offline Python tests
clients/
  core/                       Rust: session, safety, privacy, fakes; re-exports protocol
  windows/                    Rust: Windows backends, opendive-windows headless client,
                              windowless desktop launcher and portable launcher,
                              WiX packaging
  protocol/                   Rust: the wire contract types
  scripts/fake_brain.py       real brain with scripted fake model for client tests
  Cargo.toml, Cargo.lock      Rust workspace, dependencies pinned exactly
protocol/
  opendive-protocol.v1.json   protocol as JSON Schema (2020-12)
  README.md
docs/                         static website source for https://opendive-ai.vercel.app/
release/windows/              local v1.1.0 notes, build steps, checksums and artifacts
pyproject.toml                builds the Python brain and desktop app
```

No Linux or macOS desktop release is provided or supported.

## Build and test (Windows PowerShell)

From the repository root:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m pytest
cargo test --locked --manifest-path clients\Cargo.toml -p opendive-client-core
cargo test --locked --manifest-path clients\Cargo.toml -p opendive-windows
```

Run the desktop app from the checkout:

```powershell
.\.venv\Scripts\python.exe -m opendive desktop
```

For the installer and portable build, follow [`release/windows/BUILD-v1.1.md`](../release/windows/BUILD-v1.1.md) and [`clients/windows/README.md`](windows/README.md). The Python suite stays offline: no network, no real screen capture and no real input injection. Tests use fake providers/deciders, `httpx.MockTransport` and synthetic frames.

Try the headless Windows client with fakes:

```powershell
cargo run --locked --manifest-path clients\Cargo.toml -p opendive-windows -- --fake --text "show me a dry run"
```

## Why Rust for the headless Windows client

- Strong Windows APIs for capture (Windows.Graphics.Capture monitor or target-window items), accessibility (UI Automation on the bound target only) and input (`SendInput` with tagged events).
- Every dependency is pinned exactly in `Cargo.toml` with checksums in `Cargo.lock`, built with `--locked`.
- Client decisions are tested with fakes on any OS; the Windows end-to-end test runs on a Windows CI runner against a fixture app.
- Memory safety for code that posts input to the desktop.

## Rules every client keeps

- **Dry run is the default:** plan every event, post nothing.
- **Guide mode never acts:** the client refuses every acting command itself.
- **Full-screen capture is the default.** Private mode binds to one target app instance (pid plus process start time) and fails closed: no matching window means no frame; a frame from another owner or after process exit stops capture.
- **Accessibility reads only the bound target.** Secure text fields and everything under them are never read or listed. Another app's name never goes to the brain.
- **Esc twice stops everything.** A client without UI denies every confirmation.
- **`session.create` names `platform: "windows"`** so the brain plans ctrl shortcuts and applies Windows shell rules.
- **The brain listens on loopback only.**

## Windows verification status

The Windows Rust backends type-check and are exercised by tests; CI runs the headless Windows end-to-end test against the fixture app when `OPENDIVE_WINDOWS_E2E=1`. Reports from real Windows machines, display setups and specific apps are welcome. The desktop app's Drive mode and packaging status are recorded in [`../release/windows/RELEASE_NOTES-v1.1.md`](../release/windows/RELEASE_NOTES-v1.1.md) and [`windows/README.md`](windows/README.md).

## Credit

The Windows key and pointer mapping (`clients/windows/src/keys.rs`) includes code ported from the Windows implementation in the aievolutionpl/Voice-control-agent fork (`src/opendive/act/windows.py`, MIT, <https://github.com/aievolutionpl/Voice-control-agent/blob/main/LICENSE>).
