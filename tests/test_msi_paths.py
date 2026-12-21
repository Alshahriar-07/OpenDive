"""Exercise the MSI staging step without a toolchain or downloads."""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path("clients/windows/packaging/build-msi.ps1")


@pytest.mark.skipif(sys.platform != "win32" and not shutil.which("pwsh"), reason="needs PowerShell")
@pytest.mark.parametrize("checkout", ["plain", "build[2026]"])
def test_msi_uses_literal_checkout_paths(tmp_path, checkout):
    root = tmp_path / checkout
    script = root / SCRIPT
    script.parent.mkdir(parents=True)
    shutil.copyfile(Path(__file__).resolve().parents[1] / SCRIPT, script)
    # The build checks the client's imports and stages the cursor/icon assets.
    (root / "scripts/ci").mkdir(parents=True, exist_ok=True)
    (root / "scripts/ci/check_msi.py").write_text("import sys; sys.exit(0)\n", encoding="utf-8")
    (root / "assets").mkdir(parents=True, exist_ok=True)
    for asset in ("opendive-cursor.cur", "opendive.ico", "opendive-mark-cloud.png",
                  "opendive-logo-cloud.png", "opendive-logo-dark.png", "opendive-icon.png"):
        (root / "assets" / asset).write_bytes(b"fixture")
    (root / "assets" / "icons").mkdir(parents=True, exist_ok=True)
    (root / "assets" / "icons" / "live.svg").write_bytes(b"fixture")
    exe = root / "clients/target/release/opendive-windows.exe"
    exe.parent.mkdir(parents=True)
    exe.write_bytes(b"fixture")
    (root / "clients/target/release/opendive-desktop.exe").write_bytes(b"fixture")
    stage = script.parent / "out/stage"
    stage.mkdir(parents=True)
    stale = stage / "stale.txt"
    stale.touch()

    command = r"""
    $ErrorActionPreference = 'Stop'
    function cargo {
        $global:LASTEXITCODE = 0
        $exe = Join-Path $env:CHECKOUT 'clients\target\release\opendive-windows.exe'
        @{ reason = 'compiler-artifact'; target = @{ name = 'opendive-windows' }; executable = $exe } |
            ConvertTo-Json -Compress
    }
    function Invoke-WebRequest { throw 'stopped before download' }
    try {
        $script = Join-Path $env:CHECKOUT 'clients\windows\packaging\build-msi.ps1'
        & $script -PythonUrl offline -PythonSha256 ('0' * 64)
    } catch {
        if ($_.Exception.Message -ne 'stopped before download') { throw }
        exit 0
    }
    exit 1
    """
    subprocess.run(
        [shutil.which("pwsh") or "powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
        cwd=tmp_path,
        env={**os.environ, "CHECKOUT": str(root)},
        check=True,
        timeout=30,
    )
    assert not stale.exists()
    assert (stage / "bin" / exe.name).read_bytes() == b"fixture"
