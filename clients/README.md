# OpenDive clients

OpenDive v1.1.0 targets **Windows 10/11 x64**. The supported desktop app lives in `src/opendive/desktop/` (pywebview/WebView2 window with Edge app mode fallback plus a local Python brain). The Windows client workspace here provides the Rust headless client and Windows desktop/portable launchers.

No Linux or macOS client is part of the supported v1.1.0 release.

## Layout

- `core/` — shared OS-neutral Rust session, safety, privacy, fakes and protocol re-exports.
- `windows/` — Windows backends, `opendive-windows` headless client, windowless `opendive-desktop` launcher, single-file portable launcher and WiX packaging.
- `protocol/` — Rust types for the wire contract.
- `scripts/fake_brain.py` — brain with scripted fake model, used by client tests.

See [`windows/README.md`](windows/README.md) for Windows app artifacts, packaging, headless usage, backends and limitations. Layout conventions and contribution rules are in [`MONOREPO.md`](MONOREPO.md).

## Build and test (Windows PowerShell)

From the repository root:

```powershell
cargo test --locked --manifest-path clients\Cargo.toml -p opendive-client-core
cargo test --locked --manifest-path clients\Cargo.toml -p opendive-windows
cargo clippy --locked --manifest-path clients\Cargo.toml -p opendive-windows --all-targets -- -D warnings
```

Try the headless client against the fakes:

```powershell
cargo run --locked --manifest-path clients\Cargo.toml -p opendive-windows -- --fake --text "show me a dry run"
```

The desktop installer and portable build are produced by `clients\windows\packaging\build-msi.ps1`; see [`../release/windows/BUILD-v1.1.md`](../release/windows/BUILD-v1.1.md).

## Headless modes

Dry run is the default (plans only, posts nothing). Background requires `--private APP` and acts only on the bound app. Guide explains and points; the client refuses every acting command itself. Drive requires the desktop app's consent flow, so the headless `opendive-windows` binary refuses `--mode drive`.

Esc twice stops everything. The full-screen default capture scope, Private mode binding rules, UI Automation and input behavior are described in [`windows/README.md`](windows/README.md).

All Rust client tests use fake OS seams (`core/src/fakes.rs`) so they run on any OS without capturing the real screen or touching the real pointer or keyboard. The Windows end-to-end test runs on a real Windows desktop when `OPENDIVE_WINDOWS_E2E=1` is set in CI.

Dependencies are pinned exactly in `clients/Cargo.toml` and fixed with checksums in `clients/Cargo.lock`; build with `--locked`.
