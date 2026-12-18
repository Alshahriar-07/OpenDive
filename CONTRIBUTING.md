# Contributing

Thanks for helping. OpenDive can see the screen and, once you allow Drive mode, control the mouse and keyboard, so a few rules keep it safe to run on people's Windows PCs.

## Setup (Windows)

From a checkout in PowerShell:

```powershell
git clone https://github.com/Alshahriar-07/OpenDive.git
cd OpenDive
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m pytest
```

Run the desktop app from the checkout:

```powershell
.\.venv\Scripts\python.exe -m opendive desktop
```

The desktop app needs Windows 10/11 x64 with WebView2 (included in Windows 11; the app falls back to Edge app mode if pywebview cannot start). For the full MSI/installer/portable build, follow [`release/windows/BUILD-v1.1.md`](release/windows/BUILD-v1.1.md).

Keep Win32 calls behind platform checks. Test event encoding with a fake dispatcher, use synthetic frames, and bind local test servers to `127.0.0.1` only. The Windows desktop app and headless Rust client are the supported Windows targets; do not add claims for platforms that have not been implemented and tested.

## Tests and checks

The Python test suite is offline: no network, no real screen capture and no real input injection. Run it before sending a change:

```powershell
.\.venv\Scripts\python.exe -m pytest
```

Targeted tests for the desktop scheduler, MCP policy/server, provider helpers and MSI checks:

```powershell
.\.venv\Scripts\python.exe -m pytest tests\test_desktop_scheduler.py tests\test_mcp_policy.py tests\test_desktop_providers_api.py -q
.\.venv\Scripts\python.exe -m pytest tests\test_check_msi.py tests\test_msi_wix.py tests\test_windows_input.py -q
```

For Rust changes, from the repository root:

```powershell
cargo test --locked --manifest-path clients\Cargo.toml -p opendive-windows
cargo clippy --locked --manifest-path clients\Cargo.toml -p opendive-windows --all-targets -- -D warnings
```

The merge gate is defined in [`.github/workflows/ci.yml`](.github/workflows/ci.yml). Every change must pass lint/format checks, protocol schema checks, the offline Python tests, Rust client clippy/tests, the Windows MSI build/install check, and security checks (secret scan on the full history, dependency vulnerability audit, license/source checks and workflow policy). Nothing merges unless CI passes.

Workflow policy: no `pull_request_target`, every action pinned by a full commit SHA, a read-only token by default, a timeout on every job, and no `continue-on-error`. A test that cannot pass on Windows yet is skipped by name in `tests/conftest.py` with its reason and issue, never by skipping a whole job.

## How we review contributions

OpenDive can see your screen and act in your apps, and many people send changes, so every change goes through the same steps:

- **Read by the maintainer.** Every change is reviewed by the maintainer before it lands (`.github/CODEOWNERS`).
- **Outside pull requests are ported, not merged as they are** (since 15 December 2026). When we take a change from an outside pull request, we write it into our own tree with its tests, name the pull request in the commit and add its author as a co-author (`Co-authored-by`), so you keep the credit.
- **The merge gate.** CI must pass: lint, every offline test, the Rust client checks, the Windows packaging checks and the security checks above.
- **The safety gate holds.** It asks before sending a message or email, deleting, purchases and payments, and entering credentials. No answer within the timeout means no, a client with no UI answers no unless told otherwise, and quitting an app or closing a window or tab asks. Details: [SECURITY.md](SECURITY.md).

## Rules

1. **Tests stay offline.** No network, no real screen injection. Use the fake providers/deciders, `httpx.MockTransport` and synthetic frames.
2. **Dry-run stays the default.** Anything that injects input must go through `src/opendive/act/executor.py`, the safety gate and the kill switch. Drive mode requires explicit user consent and must not become the default.
3. **No vendor SDKs.** Provider adapters use `httpx` directly and follow `providers/base.py` (`create(model, config)`, set `self.timing`, never put keys in errors).
4. **No remote telemetry or analytics, ever.** Local logs and SQLite stores only.
5. **Pin exact versions** for any new dependency and explain why it is needed.
6. **No secrets in code, tests, fixtures or git history.**
7. **Do not claim unverified features or platforms.** Keep README, release notes and website copy aligned with what is built and tested.

## Adding a provider

1. Add `src/opendive/providers/<vendor>.py` with `create(model, config) -> Provider`.
2. Register the vendor alias in `src/opendive/providers/__init__.py` (`VENDORS`).
3. Add a key env var default in `src/opendive/config.py` (`DEFAULT_KEY_ENVS`) and a base URL if needed.
4. Add a mocked streaming test in `tests/test_providers.py` (and desktop provider UI helpers in `src/opendive/desktop/providers.py` if users should configure it in the app).

## Adding a decider

Implement `decide/base.py`'s `Decider` protocol in `decide/<name>.py` with `create(spec_rest, config)`, register it in `decide/__init__.py`, and test it with a mocked transport.

## Windows client and protocol

The Windows headless client is the Rust crate in `clients/windows`, sharing the OS-neutral core in `clients/core`. The wire protocol is `protocol/opendive-protocol.v1.json`; change it first, then the brain and clients, and test it with the protocol tests. The Rust client reads UI Automation only for its bound target and refuses Drive mode in headless runs; the desktop app's consent UI is the supported way to grant Drive. Layout and conventions are in [`clients/MONOREPO.md`](clients/MONOREPO.md) and [`clients/windows/README.md`](clients/windows/README.md).

## Style

Python 3.11+, type hints, small modules, plain docstrings that say why. Use UTF-8 for docs and source. Run the relevant tests before sending a change.
