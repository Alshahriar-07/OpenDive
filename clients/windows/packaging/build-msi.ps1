<#
.SYNOPSIS
  Build the Opendive MSI for Windows x64: the client and the bundled brain.

.DESCRIPTION
  1. cargo build --locked --release of opendive-windows.
  2. The python.org Windows embeddable Python (pinned version and SHA-256
     below). Its python.exe, DLLs and .pyd files are signed by the Python
     Software Foundation, so Windows Smart App Control (signed or reputable
     code only) lets the brain start (public #810: the unsigned
     python-build-standalone _asyncio.pyd and _overlapped.pyd were blocked).
     The build fails unless each one is validly signed by its exact expected
     signer (the PSF, or Microsoft for the two Visual C++ runtime DLLs).
  3. The brain's dependencies from the hash lock scripts\brain-lock-windows.txt
     (--require-hashes --no-deps, wheels only, PyPI only, no pip config), then
     the brain built offline from this checkout, by a host Python of the same
     minor version (the embeddable one has no pip).
  4. WiX Toolset 5 (pinned) builds out\Opendive-<version>-x64.msi.

  It builds a file. It does not sign, upload or publish anything. It prints
  the shipped executables, DLLs and .pyd files that are not signed (the
  client and some dependency wheels); Smart App Control judges those by
  reputation.

.EXAMPLE
  pwsh clients/windows/packaging/build-msi.ps1 -HostPython python
#>
param(
  # python.org stopped Windows binaries for 3.13 after 3.13.17 (security-only
  # releases are source only). Bump both values together: the SHA-256 is the
  # one python.org lists for python-<version>-embed-amd64.zip.
  [ValidatePattern('^3\.\d+\.\d+$')] [string] $PythonVersion = "3.13.17",
  [ValidatePattern('^[0-9a-fA-F]{64}$')] [string] $PythonSha256 = "9e35319bffedab8b36ad44d8f377cb4f1733bcec257a0b6d04d94f01486ddb38",
  # A full Python of the same major.minor that runs pip (CI: actions/setup-python).
  [string] $HostPython = "python",
  [string] $Version = "2.5.0",
  [string] $WixVersion = "5.0.2"
)

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

$Here = $PSScriptRoot
$Root = (Resolve-Path -LiteralPath (Join-Path $Here "..\..\..")).Path
$Out = Join-Path $Here "out"
$Stage = Join-Path $Out "stage"

if (Test-Path -LiteralPath $Stage) { Remove-Item -LiteralPath $Stage -Recurse -Force }
New-Item -ItemType Directory -Force -Path (Join-Path $Stage "bin"), (Join-Path $Stage "brain"), (Join-Path $Stage "assets") | Out-Null

Write-Host "1/4 client (release)"
# No build-machine paths in the binary: panic locations name the checkout
# and the cargo registry (which holds the user name); map both to neutral names.
# The C runtime is linked in (crt-static): a clean Windows has no Visual C++
# runtime, and the v0.2.0 client, which needed VCRUNTIME140.dll, could not
# start there. The CI runners have it installed, so only the import check
# below catches that.
$CargoHome = if ($env:CARGO_HOME) { $env:CARGO_HOME } else { Join-Path $HOME ".cargo" }
$PreviousRustFlags = $env:RUSTFLAGS
try {
  $env:RUSTFLAGS = "-C target-feature=+crt-static --remap-path-prefix=$Root=opendive --remap-path-prefix=$CargoHome=cargo"
  cargo build --locked --release --manifest-path (Join-Path $Root "clients\Cargo.toml") -p opendive-windows --bin opendive-windows --bin opendive-desktop --bin opendive-portable
  if ($LASTEXITCODE -ne 0) { throw "cargo build failed" }
} finally {
  $env:RUSTFLAGS = $PreviousRustFlags
}
Copy-Item -LiteralPath (Join-Path $Root "clients\target\release\opendive-windows.exe") -Destination (Join-Path $Stage "bin")
# The windowless desktop launcher: the Start menu entry runs it, and it starts
# the bundled Python with the desktop app module.
Copy-Item -LiteralPath (Join-Path $Root "clients\target\release\opendive-desktop.exe") -Destination (Join-Path $Stage "bin")
# v2.5: every icon, logo and the cursor skin comes from assets/ only.
$StageAssets = Join-Path $Stage "assets"
Copy-Item -LiteralPath (Join-Path $Root "assets\opendive-cursor.cur") -Destination $StageAssets
Copy-Item -LiteralPath (Join-Path $Root "assets\opendive.ico") -Destination $StageAssets
Copy-Item -LiteralPath (Join-Path $Root "assets\opendive-mark-cloud.png") -Destination $StageAssets
Copy-Item -LiteralPath (Join-Path $Root "assets\opendive-logo-cloud.png") -Destination $StageAssets
Copy-Item -LiteralPath (Join-Path $Root "assets\opendive-logo-dark.png") -Destination $StageAssets
Copy-Item -LiteralPath (Join-Path $Root "assets\opendive-icon.png") -Destination $StageAssets
Copy-Item -LiteralPath (Join-Path $Root "assets\icons") -Destination (Join-Path $StageAssets "icons") -Recurse
& $HostPython -I (Join-Path $Root "scripts\ci\check_msi.py") imports (Join-Path $Stage "bin\opendive-windows.exe")
if ($LASTEXITCODE -ne 0) { throw "the client needs a Visual C++ runtime DLL (see above)" }
& $HostPython -I (Join-Path $Root "scripts\ci\check_msi.py") imports (Join-Path $Stage "bin\opendive-desktop.exe")
if ($LASTEXITCODE -ne 0) { throw "the desktop launcher needs a Visual C++ runtime DLL (see above)" }

Write-Host "2/4 python.org embeddable Python $PythonVersion, checked and signed"
$PythonUrl = "https://www.python.org/ftp/python/$PythonVersion/python-$PythonVersion-embed-amd64.zip"
$Archive = Join-Path $Out "python-embed.zip"
Invoke-WebRequest -Uri $PythonUrl -OutFile $Archive -UseBasicParsing
$Actual = (Get-FileHash -Algorithm SHA256 -LiteralPath $Archive).Hash
if ($Actual -ne $PythonSha256.ToUpperInvariant()) { throw "Python archive SHA-256 is $Actual, expected $PythonSha256" }
$PyDir = Join-Path $Stage "brain\python"
# One spelling for a folder, whatever its slashes or a trailing separator, so
# "is this file in the top folder" does not depend on how the path was built.
function Get-FullDir([string] $Path) {
  [IO.Path]::GetFullPath($Path).Replace('/', '\').TrimEnd('\')
}
$PyDirFull = Get-FullDir $PyDir
Expand-Archive -LiteralPath $Archive -DestinationPath $PyDir
$Python = Join-Path $PyDir "python.exe"
if (-not (Test-Path -LiteralPath $Python)) { throw "the archive has no python.exe (use the embed-amd64 zip)" }
# Every executable file python.org ships must carry a valid signature from an
# exact, expected signer: that is what Smart App Control lets run. The two
# Visual C++ runtime DLLs are Microsoft's; everything else is the Python
# Software Foundation's, under one of the certificates python.org used for
# this release. Signers are matched by certificate thumbprint (SHA-1, as
# Windows reports it) and by exact common name, never by substring. The
# SHA-256 pin on the archive above is what fixes the files themselves.
# A version bump can change the signers: the error names every file that did
# not match, with its signer and thumbprint.
$PsfName = "Python Software Foundation"
$PsfThumbprints = @(
  "BC3C0F36FC89EE2CAB2F6A91C724C8C0DB625032",  # python.exe, the core DLLs and the .pyd files
  "D168B1A7474EF0190D23B7CABEB4482986ED73F6",  # libcrypto-3.dll, libssl-3.dll
  "36168EE17C1A240517388540C903BB6717DD2563"   # libffi-8.dll
)
# Microsoft's signer for the runtime DLLs, as exact (thumbprint, name) pairs.
# The file's own signature is "Microsoft Windows Software Compatibility
# Publisher". Windows ships the same runtime DLLs, and on a Windows runner
# Get-AuthenticodeSignature reported the system catalog's "Microsoft Windows"
# signature for vcruntime140_1.dll instead. Either one is accepted.
$MsSigners = @{
  "2650247AC56048BC7928663C02733D25898A1D6E" = "Microsoft Windows Software Compatibility Publisher"  # embedded
  "AD714D3C4B2B794A95441375C954130E9109EF4C" = "Microsoft Windows"  # Windows system catalog
  "667BBA1E1F478221AA65DE4F75187A751B03A453" = "Microsoft Windows"  # Windows 11 system catalog
}
$MsFiles = @("vcruntime140.dll", "vcruntime140_1.dll")
$PeFilter = { $_.Extension -in @(".exe", ".dll", ".pyd") }
$SimpleName = [System.Security.Cryptography.X509Certificates.X509NameType]::SimpleName
$PyBinaries = @(Get-ChildItem -LiteralPath $PyDir -Recurse -File | Where-Object $PeFilter)
if ($PyBinaries.Count -lt 10) { throw "too few binaries in the embeddable Python ($($PyBinaries.Count))" }
$Unexpected = @()
foreach ($f in $PyBinaries) {
  $sig = Get-AuthenticodeSignature -LiteralPath $f.FullName
  $cert = $sig.SignerCertificate
  $cn = if ($cert) { $cert.GetNameInfo($SimpleName, $false) } else { "" }
  $thumb = if ($cert) { $cert.Thumbprint.ToUpperInvariant() } else { "" }
  if ($MsFiles -ccontains $f.Name -and (Get-FullDir $f.DirectoryName) -eq $PyDirFull) {
    $ok = $sig.Status -eq "Valid" -and $MsSigners.ContainsKey($thumb) -and $cn -ceq $MsSigners[$thumb]
  } else {
    $ok = $sig.Status -eq "Valid" -and $cn -ceq $PsfName -and $PsfThumbprints -ccontains $thumb
  }
  if (-not $ok) {
    $Unexpected += "$($f.Name): status $($sig.Status), signer '$cn', thumbprint $thumb"
  }
}
if ($Unexpected.Count -gt 0) {
  # Every file at once, so one run shows all of them.
  foreach ($line in $Unexpected) { Write-Host "unexpected signature: $line" }
  throw "$($Unexpected.Count) file(s) in the embeddable Python have an unexpected signature: $($Unexpected -join '; ')"
}
# The ._pth file is the whole sys.path of an embeddable Python (environment
# variables and the registry are ignored). Add site-packages for the brain and
# its dependencies, and import site so their .pth files are read.
$Pth = @(Get-ChildItem -LiteralPath $PyDir -Filter "python*._pth")
if ($Pth.Count -ne 1) { throw "expected one python*._pth file, found $($Pth.Count)" }
$StdlibZip = $Pth[0].BaseName + ".zip"
Set-Content -LiteralPath $Pth[0].FullName -Encoding ascii -Value @($StdlibZip, ".", "Lib\site-packages", "import site")
$SitePackages = Join-Path $PyDir "Lib\site-packages"
New-Item -ItemType Directory -Force -Path $SitePackages | Out-Null

Write-Host "3/4 brain and its hash-locked dependencies (wheels only)"
$Want = ($PythonVersion -split '\.')[0..1] -join '.'
$HostMinor = (& $HostPython -c "import sys; print('%d.%d' % sys.version_info[:2])").Trim()
if ($LASTEXITCODE -ne 0) { throw "cannot run the host Python '$HostPython'" }
if ($HostMinor -ne $Want) { throw "the host Python is $HostMinor; it must be $Want, like the embeddable Python" }
# As the macOS DMG build does (scripts/dmg_brain.py): every dependency is an
# exact pin in pyproject.toml, installed from scripts/brain-lock-windows.txt
# with --require-hashes --no-deps from PyPI only, with no pip config file and
# no PIP_* variable from this machine. The lock must match the pins, and pip's
# report must hold exact pins only. The brain itself is then built offline
# with the setuptools the lock installed into a throwaway build venv
# (--no-build-isolation --no-index), so nothing unhashed is downloaded.
$Lock = Join-Path $Root "scripts\brain-lock-windows.txt"
$LockTool = Join-Path $Root "scripts\dmg_brain.py"
Get-ChildItem env: | Where-Object { $_.Name -like "PIP_*" } | ForEach-Object { Remove-Item -LiteralPath "env:$($_.Name)" }
$env:PIP_CONFIG_FILE = "nul"  # os.devnull on Windows: pip reads no config file
$env:PIP_NO_INPUT = "1"
& $HostPython -I $LockTool check-lock --target windows
if ($LASTEXITCODE -ne 0) { throw "scripts\brain-lock-windows.txt does not match pyproject.toml" }
$BuildVenv = Join-Path $Out "build-venv"
if (Test-Path -LiteralPath $BuildVenv) { Remove-Item -LiteralPath $BuildVenv -Recurse -Force }
& $HostPython -I -m venv $BuildVenv
if ($LASTEXITCODE -ne 0) { throw "cannot create the build venv" }
$Pip = Join-Path $BuildVenv "Scripts\python.exe"
$Common = @("-I", "-m", "pip", "install", "--disable-pip-version-check", "--no-cache-dir", "--no-compile",
  "--no-warn-script-location", "--no-deps")
# --require-hashes pins every downloaded file to the lock's SHA-256. Wheels are
# preferred; proxy-tools (needed by pywebview) is only published as an sdist,
# so it is built here from its hashed source archive.
$Locked = @("--require-hashes", "--prefer-binary", "--index-url", "https://pypi.org/simple", "-r", $Lock)
& $Pip @Common @Locked
if ($LASTEXITCODE -ne 0) { throw "pip could not install the locked wheels into the build venv" }
# The venv holds the same locked set: every dependency's own requirements are met.
& $Pip -I -m pip check
if ($LASTEXITCODE -ne 0) { throw "the locked wheels do not satisfy each other's requirements" }
$Report = Join-Path $Out "pip-report.json"
& $Pip @Common @Locked --target $SitePackages --report $Report
if ($LASTEXITCODE -ne 0) { throw "pip could not install the locked wheels" }
& $HostPython -I $LockTool check-report --target windows --report $Report
if ($LASTEXITCODE -ne 0) { throw "pip installed something that is not an exact pin" }
& $Pip @Common --target $SitePackages --no-build-isolation --no-index $Root
if ($LASTEXITCODE -ne 0) { throw "pip install of the brain failed" }
Remove-Item -LiteralPath $BuildVenv -Recurse -Force
# Strip this machine's paths, as the macOS DMG build does:
# - direct_url.json records the checkout this was installed from (file:///...);
# - console-script launchers (site-packages\bin) embed the build-time python.exe path
#   (the brain runs as `python.exe -m opendive.cli`, pip as `python -m pip`);
# - byte-code is compiled once here with the stage folder stripped (-s) and a
#   neutral prefix (-p), and unchecked-hash so it stays valid wherever it lands.
#   -B and -f, as the macOS DMG build does: -I ignores PYTHONDONTWRITEBYTECODE,
#   so the modules compileall and its workers import would be cached with full
#   paths first and then skipped as up to date.
Get-ChildItem -LiteralPath $SitePackages -Recurse -Filter "direct_url.json" | Remove-Item -Force
# Leave out what the brain never runs, as PRUNE_SITE in scripts\dmg_brain.py
# does for the DMG. setuptools only builds the brain above: its unsigned cli
# and gui launchers would ship, and distutils-precedence.pth would run at every
# brain start, even under -I. The import check below proves what stays still loads.
$Pruned = @()
foreach ($Pattern in @("setuptools", "setuptools-*.dist-info", "_distutils_hack", "distutils-precedence.pth")) {
  foreach ($Item in @(Get-Item -Path (Join-Path $SitePackages $Pattern) -ErrorAction SilentlyContinue)) {
    Remove-Item -LiteralPath $Item.FullName -Recurse -Force
    $Pruned += $Item.Name
  }
}
if (-not ($Pruned -contains "setuptools")) {
  throw "setuptools was not found to leave out: check the prune list ($($Pruned -join ', '))"
}
Write-Host "left out ($($Pruned.Count)): $($Pruned -join ', ')"
# pip --target puts console-script launchers in site-packages\bin.
foreach ($Scripts in @((Join-Path $SitePackages "bin"), (Join-Path $PyDir "Scripts"))) {
  if (Test-Path -LiteralPath $Scripts) { Remove-Item -LiteralPath $Scripts -Recurse -Force }
}
Get-ChildItem -LiteralPath $PyDir -Recurse -Directory -Filter "__pycache__" | Remove-Item -Recurse -Force
& $Python -I -B -m compileall -f -q -j 0 --invalidation-mode unchecked-hash -s $PyDir -p "brain\python" (Join-Path $PyDir "Lib")
if ($LASTEXITCODE -ne 0) { throw "compileall failed" }
& $Python -I -B -c "import opendive, sys; print('brain', opendive.__name__, sys.version)"
if ($LASTEXITCODE -ne 0) { throw "the bundled brain does not import" }
# v2.0 wake word dependencies (locked with hashes like everything else).
& $Python -I -B -c "import vosk, sounddevice; print('wake word ok')"
if ($LASTEXITCODE -ne 0) { throw "the bundled wake-word dependencies (vosk, sounddevice) do not import" }
# The launchers: opendive.cmd (the Start menu entry) starts the brain through
# opendive-brain.cmd and asks for tasks; bin\opendive-brain.cmd runs that one
# from PATH, which holds only bin\ (public #1105). cmd.exe runs them, so no
# new program ships. Written with CRLF line ends: cmd can miss a `goto` label
# in a file with LF only, whatever the checkout's line ends are.
function Test-Ascii([string] $Text) { -not @($Text.ToCharArray() | Where-Object { [int] $_ -gt 127 }) }
foreach ($Launcher in @("opendive.cmd", "opendive-brain.cmd", "bin\opendive-brain.cmd")) {
  $Text = [IO.File]::ReadAllText((Join-Path $Here $Launcher))
  if (-not (Test-Ascii $Text)) { throw "$Launcher must be ASCII" }
  [IO.File]::WriteAllText((Join-Path $Stage $Launcher), ($Text -replace "`r?`n", "`r`n"), [Text.Encoding]::ASCII)
}
Copy-Item -LiteralPath (Join-Path $Root "LICENSE") -Destination (Join-Path $Stage "LICENSE.txt")
# The installer's license page needs RTF: the LICENSE text, escaped, one
# paragraph per line.
$LicenseText = [IO.File]::ReadAllText((Join-Path $Root "LICENSE"))
if (-not (Test-Ascii $LicenseText)) { throw "LICENSE must be ASCII for the RTF license page" }
$LicenseRtf = Join-Path $Out "license.rtf"
$Body = $LicenseText.Replace('\', '\\').Replace('{', '\{').Replace('}', '\}') -replace "`r?`n", "\par`r`n"
[IO.File]::WriteAllText($LicenseRtf, "{\rtf1\ansi\deff0{\fonttbl{\f0 Tahoma;}}\f0\fs16 " + $Body + "}", [Text.Encoding]::ASCII)

# Nothing in the package may name the checkout or the stage folder: fail the
# build if any file does. The cargo home (the build user's profile) is checked
# in the files we build ourselves: the client, the brain's own package, its
# dist-info and the launcher. Not in the prebuilt PyPI wheels: their Rust
# extensions (cryptography, pydantic-core, rpds-py) are built by their
# maintainers on GitHub-hosted runners and carry that runner's
# C:\Users\runneradmin\.cargo paths, the same string as this runner's cargo
# home but not this machine.
$Needles = @($Root, $Stage) | ForEach-Object { $_; $_.Replace('\', '/') } | Select-Object -Unique
$CargoNeedles = @($CargoHome) | ForEach-Object { $_; $_.Replace('\', '/') } | Select-Object -Unique
$Own = @(Get-ChildItem -LiteralPath (Join-Path $Stage "bin") -Recurse -File) +
  @(Get-ChildItem -LiteralPath $SitePackages -Directory | Where-Object { $_.Name -eq "opendive" -or $_.Name -like "opendive-*.dist-info" } |
    Get-ChildItem -Recurse -File) +
  @(Get-Item -LiteralPath (Join-Path $Stage "opendive-brain.cmd"))
if ($Own.Count -lt 3) { throw "the files to check for the cargo home were not found" }
$Hits = @(Get-ChildItem -LiteralPath $Stage -Recurse -File | Select-String -SimpleMatch -Pattern $Needles -List) +
  @($Own | Select-String -SimpleMatch -Pattern $CargoNeedles -List)
if ($Hits) {
  $Hits | ForEach-Object { Write-Host "build path in: $($_.Path)" }
  throw "build-machine paths left in the package (see above)"
}

# What still ships unsigned: the client (until it has a code-signing
# certificate) and the compiled parts of some dependency wheels. Smart App
# Control judges these by reputation, not signature.
$Unsigned = @(Get-ChildItem -LiteralPath $Stage -Recurse -File | Where-Object $PeFilter |
  Where-Object { (Get-AuthenticodeSignature -LiteralPath $_.FullName).Status -ne "Valid" })
Write-Host "not signed ($($Unsigned.Count)):"
$Unsigned | ForEach-Object { Write-Host "  $($_.FullName.Substring($Stage.Length + 1))" }

Write-Host "4/5 MSI (WiX $WixVersion)"
# Keep each pin in its own directory so changing -WixVersion or building
# another release cannot silently reuse the previous wix.exe.
$Tools = Join-Path $Out ("tools\wix-" + [Uri]::EscapeDataString($WixVersion))
if (-not (Test-Path -LiteralPath (Join-Path $Tools "wix.exe"))) {
  dotnet tool install --tool-path $Tools wix --version $WixVersion
  if ($LASTEXITCODE -ne 0) { throw "cannot install WiX $WixVersion" }
}
$Wix = Join-Path $Tools "wix.exe"
$Msi = Join-Path $Out "Opendive-$Version-x64.msi"
# The UI extension (license, progress and last pages), pinned to the WiX
# version, in a cache under out\ (wix reads .wix\extensions in the current
# folder) so no extension from this machine's global cache is used.
$UiExt = "WixToolset.UI.wixext/$WixVersion"
Push-Location -LiteralPath $Out
try {
  & $Wix extension add $UiExt
  if ($LASTEXITCODE -ne 0) { throw "cannot add $UiExt" }
  & $Wix build (Join-Path $Here "OpenDive.wxs") -arch x64 -ext $UiExt `
    -d "Version=$Version" -d "StageDir=$Stage" -d "LicenseRtf=$LicenseRtf" -o $Msi
  if ($LASTEXITCODE -ne 0) { throw "wix build failed" }
} finally {
  Pop-Location
}

Write-Host "5/6 WiX Burn bundle (kept as the fallback installer)"
$BalExt = "WixToolset.BootstrapperApplications.wixext/$WixVersion"
$BundleExe = Join-Path $Out "Opendive-$Version-Bundle.exe"
$Icon = Join-Path $Root "assets\opendive.ico"
Push-Location -LiteralPath $Out
try {
  & $Wix extension add $BalExt
  if ($LASTEXITCODE -ne 0) { throw "cannot add $BalExt" }
  & $Wix build (Join-Path $Here "OpenDiveBundle.wxs") -arch x64 -ext $BalExt `
    -d "Version=$Version" -d "MsiPath=$Msi" -d "IconPath=$Icon" -o $BundleExe
  if ($LASTEXITCODE -ne 0) { throw "wix bundle build failed" }
} finally {
  Pop-Location
}

Write-Host "6/7 setup wizard (WPF .NET 8, embedded payload zip)"
# The primary installer for v2.2 is a self-contained WPF wizard that copies
# the staged app directly from the embedded Opendive.zip payload.
Add-Type -AssemblyName System.IO.Compression.FileSystem
$Payload = Join-Path $Out "Opendive-payload.zip"
if (Test-Path -LiteralPath $Payload) { Remove-Item -LiteralPath $Payload -Force }
[System.IO.Compression.ZipFile]::CreateFromDirectory($Stage, $Payload, [System.IO.Compression.CompressionLevel]::Optimal, $false)
$PayloadCheck = [System.IO.Compression.ZipFile]::OpenRead($Payload)
try {
  $PayloadNames = @($PayloadCheck.Entries | ForEach-Object { $_.FullName.Replace('/', '\') })
  foreach ($RequiredEntry in @("bin\opendive-desktop.exe", "bin\opendive-windows.exe", "brain\python\python.exe", "assets\opendive.ico", "assets\opendive-cursor.cur", "assets\opendive-mark-cloud.png", "assets\icons\live.svg")) {
    if (-not ($PayloadNames -icontains $RequiredEntry)) { throw "the staged payload is missing $RequiredEntry" }
  }
} finally {
  $PayloadCheck.Dispose()
}
$PayloadSize = (Get-Item -LiteralPath $Payload).Length
if ($PayloadSize -lt 1048576) { throw "the staged application payload is unexpectedly small: $PayloadSize bytes" }
$WizardProj = Join-Path $Root "clients\windows\installer-wizard\OpendiveInstaller.csproj"
$WizardOut = Join-Path $Out "wizard"
if (Test-Path -LiteralPath $WizardOut) { Remove-Item -LiteralPath $WizardOut -Recurse -Force }
dotnet publish $WizardProj -c Release -r win-x64 --self-contained true `
  -p:PublishSingleFile=true -p:IncludeNativeLibrariesForSelfExtract=true `
  -p:EnableCompressionInSingleFile=true -p:Version=$Version -p:PayloadFile=$Payload -o $WizardOut
if ($LASTEXITCODE -ne 0) { throw "dotnet publish of the setup wizard failed" }
$Exe = Join-Path $Out "Opendive-$Version-Installer.exe"
Copy-Item -LiteralPath (Join-Path $WizardOut "OpendiveInstaller.exe") -Destination $Exe -Force
if (-not (Test-Path -LiteralPath $Exe)) { throw "the setup wizard executable was not built" }

# Portable executable: the portable launcher with the same staged payload
# appended as a zip plus a 16-byte footer (length + magic).
Write-Host "7/7 portable executable"
$Portable = Join-Path $Out "Opendive-$Version-x64.exe"
Copy-Item -LiteralPath (Join-Path $Root "clients\target\release\opendive-portable.exe") -Destination $Portable -Force
$PayloadBytes = [IO.File]::ReadAllBytes($Payload)
$Stream = [IO.File]::Open($Portable, [IO.FileMode]::Append)
try {
  $Stream.Write($PayloadBytes, 0, $PayloadBytes.Length)
  $LenBytes = [BitConverter]::GetBytes([uint64]$PayloadBytes.Length)
  $Stream.Write($LenBytes, 0, 8)
  $Magic = [Text.Encoding]::ASCII.GetBytes("ODPORT1`0")
  $Stream.Write($Magic, 0, 8)
} finally {
  $Stream.Close()
}

# Never ship secrets or a .env file: the build must not package one.
$EnvLeaks = @(Get-ChildItem -LiteralPath $Stage -Recurse -Force -File | Where-Object { $_.Name -eq ".env" -or $_.Name -like ".env.*" })
if ($EnvLeaks.Count -gt 0) {
  throw "a .env file was staged for packaging: $($EnvLeaks[0].FullName)"
}

$Hash = (Get-FileHash -Algorithm SHA256 -LiteralPath $Msi).Hash
$ExeHash = (Get-FileHash -Algorithm SHA256 -LiteralPath $Exe).Hash
$PortableHash = (Get-FileHash -Algorithm SHA256 -LiteralPath $Portable).Hash
Write-Host "built $Msi"
Write-Host "sha256 $Hash"
$ShortVersion = $Version -replace '^(\d+\.\d+)\..*$', '$1'
$ReleaseDir = Join-Path $Root "release\v$ShortVersion"
New-Item -ItemType Directory -Force -Path $ReleaseDir | Out-Null
# v2.5 release layout: one flat folder with the installer exe, the x64 exe,
# SHA256SUMS.txt and RELEASE_NOTES.md. Remove stale copies from older layouts.
$Stale = @(
  (Join-Path $ReleaseDir "Installer"),
  (Join-Path $ReleaseDir "x64"),
  (Join-Path $ReleaseDir "OpenDrive-Setup.exe"),
  (Join-Path $ReleaseDir "OpenDrive.exe"),
  (Join-Path $ReleaseDir "SHA256SUMS.txt"),
  (Join-Path $ReleaseDir "RELEASE_NOTES.md"),
  (Join-Path $ReleaseDir "RELEASE_INFO.md")
)
foreach ($Old in $Stale) { if (Test-Path -LiteralPath $Old) { Remove-Item -LiteralPath $Old -Recurse -Force } }
Get-ChildItem -LiteralPath $ReleaseDir -File -Filter "Opendive-$Version-*.exe" -ErrorAction SilentlyContinue | Remove-Item -Force
$ReleaseSetup = Join-Path $ReleaseDir "Opendive-$Version-Setup.exe"
$ReleasePortable = Join-Path $ReleaseDir "Opendive-$Version-x64.exe"
Copy-Item -LiteralPath $Exe -Destination $ReleaseSetup -Force
Copy-Item -LiteralPath $Portable -Destination $ReleasePortable -Force
foreach ($Extra in @((Join-Path $Root "LICENSE"), (Join-Path $Root "THIRD_PARTY_NOTICES.md"))) {
  if (Test-Path -LiteralPath $Extra) { Copy-Item -LiteralPath $Extra -Destination $ReleaseDir -Force }
}
$ReleaseDate = [DateTime]::UtcNow.ToString('yyyy-MM-dd')
$Notes = @"
# Opendive v$Version (Windows x64)

Release date: $ReleaseDate

## Artifacts

- Opendive-$Version-Setup.exe: self-contained WPF setup wizard with an embedded, validated application payload.
- Opendive-$Version-x64.exe: portable x64 application with the application payload appended to the executable.
- SHA256SUMS.txt: SHA-256 hashes for every file in this folder (except itself).
- LICENSE, THIRD_PARTY_NOTICES.md: license and third-party notices.

Both executables are unsigned. This build script does not upload or publish them.

## What changed in 2.5.0

- New UI system: flat Linear-style dark surfaces with the four brand colours (Black, Graphite, Cloud, Blue) and exported design tokens. Live, Workflows and Settings use the new artboard layouts, and the Island and cursor bar are restyled to match.
- Island: a single flat black capsule (136x36 idle, 176x36 listening, 372x72 working, 372x118 controls, 372x135 confirmation) with spring morphs, blur cross-fades, a self-drawing check mark and a pop entrance.
- Cursor bar: Black capsule with a Cloud ring, Blue bars/dot/caret, about 120 ms follow, 18 px offset, edge flipping, and listening/transcribing/thinking/acting states.
- Quit stops everything: Island quit, window close and uninstall stop every thread, child process, hotkey hook, overlay and audio stream. Child processes use a Windows Job Object with kill-on-close. There is no tray and no hidden background process.
- Launch shows only the Island. The main window opens from the Island or Start menu. With no API configured, the main window opens on AI Providers setup.
- Voice hotkey: double-tap Space by default. The hotkey is chosen in the installer and can be changed in Settings > Voice & Speech. "Ignore in text fields" is on by default.
- Default Gemini connection: the default key is read only in the main process from .env (DEFAULT_APP_API_KEY) through the gateway module. The UI shows only "Connected - Opendive default connection"; the key is never sent to the UI, logs, crash reports, release artifacts or this installer. A user key takes priority.

## Security trade-off: default Gemini connection

The release binaries contain a gateway that can read the operator's default Gemini key from an `.env` file next to the app or from the build environment when the app is packaged that way. If a build embeds a default key, anyone who obtains that build can extract and use it; a client-side key is never secret from a determined user. The build script refuses to package a `.env` file, but if you distribute binaries with a compiled-in default key, treat that key as public and budget for its quota/abuse. For a fully private setup, leave the default key out and let each user save their own key in Settings > AI Providers.

## Known limitations

- The executables are unsigned; Smart App Control may warn about them.
- Island and cursor bar animations are drawn per frame with Pillow; very slow machines may drop frames.
- macOS and Linux clients are not part of this Windows release folder.
- The default Gemini connection depends on network access to Google Gemini; failures show a friendly error and an offer to save a personal key.
"@
[IO.File]::WriteAllText((Join-Path $ReleaseDir "RELEASE_NOTES.md"), $Notes, (New-Object System.Text.UTF8Encoding($false)))
$Hashed = @(Get-ChildItem -LiteralPath $ReleaseDir -File | Where-Object { $_.Name -ne "SHA256SUMS.txt" } | Sort-Object Name)
$Lines = @($Hashed | ForEach-Object { $h = (Get-FileHash -Algorithm SHA256 -LiteralPath $_.FullName).Hash.ToLowerInvariant(); "$h  $($_.Name)" })
[IO.File]::WriteAllText((Join-Path $ReleaseDir "SHA256SUMS.txt"), ($Lines -join "`n") + "`n", [Text.Encoding]::ASCII)
Write-Host "built $Exe"
Write-Host "sha256 $ExeHash"
Write-Host "built $Portable"
Write-Host "sha256 $PortableHash"
Write-Host "release folder: $ReleaseDir"
Write-Host "Not signed and not published. Install for a test with: `"$ReleaseSetup`""
