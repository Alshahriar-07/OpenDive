<#
.SYNOPSIS
  End-to-end test of the Opendive v2.0 setup wizard on Windows.

.DESCRIPTION
  Must run as administrator (per-machine MSI). Uses the wizard's own --silent
  mode so the same embedded MSI, msiexec calls, Run key, desktop shortcut and
  install_options.json code paths run as the UI uses.

  Order:
    1. Upgrade over the installed 1.2.0 (if present) to 2.0.0
    2. Repair (delete a file, repair, file is back)
    3. Uninstall (app files, Run key, shortcuts and options removed; user data kept)
    4. Fresh install into a chosen folder with chosen options
    5. Modify (change options on the same version)
    6. Uninstall the fresh install

  Exit code 0 only when every check passes.

.EXAMPLE
  powershell -NoProfile -ExecutionPolicy Bypass -File clients/windows/installer-wizard/test-installer.ps1 `
    -Installer "<path to Opendive-2.0.0-Installer.exe>"
#>
param(
  [Parameter(Mandatory = $true)] [string] $Installer,
  [string] $PreviousInstaller = "",
  [string] $LogDir = (Join-Path $env:TEMP "OpendiveInstallerTest")
)

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

$Installer = (Resolve-Path -LiteralPath $Installer).Path
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
$env:OPENDIVE_SETUP_LOG_DIR = $LogDir

$principal = New-Object Security.Principal.WindowsPrincipal([Security.Principal.WindowsIdentity]::GetCurrent())
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
  throw "Run this script as administrator: the MSI installs for all users."
}

$InstallDir = Join-Path $env:ProgramFiles "Opendive"
$FreshDir = Join-Path $env:ProgramFiles "OpendiveFreshTest"
$RunKey = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run"
$Shortcut = Join-Path ([Environment]::GetFolderPath("DesktopDirectory")) "Opendive.lnk"
$StartMenu = Join-Path $env:ProgramData "Microsoft\Windows\Start Menu\Programs\Opendive.lnk"
$OptionsFile = Join-Path $env:APPDATA "Opendive\install_options.json"
$UninstallRoots = @(
  "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*",
  "HKLM:\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\*",
  "HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*"
)

function Assert([bool] $Condition, [string] $Message) {
  if (-not $Condition) { throw "CHECK FAILED: $Message" }
  Write-Host "  ok: $Message"
}

function Get-OpendiveEntries {
  @(Get-ItemProperty -Path $UninstallRoots -ErrorAction SilentlyContinue |
    Where-Object { $_.PSObject.Properties["DisplayName"] -and $_.DisplayName -ceq "Opendive" })
}

function Invoke-Wizard([string[]] $Arguments) {
  Write-Host ">> OpendiveInstaller.exe $($Arguments -join ' ')"
  $p = Start-Process -FilePath $Installer -ArgumentList $Arguments -Wait -PassThru
  if ($p.ExitCode -ne 0) { throw "setup wizard exited with $($p.ExitCode) for: $($Arguments -join ' ')" }
}

function Get-RunValue {
  (Get-ItemProperty -Path $RunKey -Name "Opendive" -ErrorAction SilentlyContinue).Opendive
}

# ---------------------------------------------------------------- 1. upgrade over 1.2.0
$before = Get-OpendiveEntries
Write-Host "1/6 upgrade over 1.2.0 (installed entries: $($before.Count))"
$upgraded = $before.Count -gt 0
if (-not $upgraded -and $PreviousInstaller -ne "") {
  # Install 1.2.0 first so the 2.0.0 run below is a real upgrade over it.
  $prev = (Resolve-Path -LiteralPath $PreviousInstaller).Path
  Write-Host "  installing 1.2.0 first from $prev"
  $p = Start-Process -FilePath $prev -ArgumentList @("/install", "/quiet", "/norestart") -Wait -PassThru
  if ($p.ExitCode -ne 0) { throw "1.2.0 installer exited with $($p.ExitCode)" }
  $before = Get-OpendiveEntries
  Assert ($before | Where-Object { $_.DisplayVersion -eq "1.2.0" }) "setup: 1.2.0 is installed before the upgrade"
  $upgraded = $true
}
if ($upgraded) {
  $versions = @($before | ForEach-Object { $_.DisplayVersion } | Select-Object -Unique)
  Write-Host "  installed before: $($versions -join ', ')"
  Invoke-Wizard @("--silent", "--mode", "install", "--dir", $InstallDir, "--startup", "1", "--background", "1", "--wake", "1", "--shortcut", "1")
  $entries = Get-OpendiveEntries
  Assert ($entries | Where-Object { $_.DisplayVersion -eq "2.0.0" }) "upgrade: version 2.0.0 is listed in Apps and features"
  Assert (-not ($entries | Where-Object { $_.DisplayVersion -eq "1.2.0" })) "upgrade: no 1.2.0 entry is left"
  Assert (-not ($entries | Where-Object { $_.IsMsi -eq $false -and $_.PSChildName -notmatch '^\{' })) "upgrade: the old Burn bundle entry is gone"
  Assert (Test-Path -LiteralPath (Join-Path $InstallDir "brain\python\python.exe")) "upgrade: files are in $InstallDir"
  Assert (Test-Path -LiteralPath $StartMenu) "upgrade: Start menu shortcut exists"
} else {
  Write-Host "  (no earlier install and no -PreviousInstaller: installing 2.0.0 into an empty machine)"
  Invoke-Wizard @("--silent", "--mode", "install", "--dir", $InstallDir, "--startup", "1", "--background", "1", "--wake", "1", "--shortcut", "1")
  $entries = Get-OpendiveEntries
  Assert ($entries | Where-Object { $_.DisplayVersion -eq "2.0.0" }) "fresh-machine install: version 2.0.0 is listed"
}

$run1 = Get-RunValue
Assert ($run1 -and $run1 -like "*`"$InstallDir\bin\opendive-desktop.exe`" --background") "Run key starts hidden in the background: $run1"
Assert (Test-Path -LiteralPath $Shortcut) "desktop shortcut exists"
Assert (Test-Path -LiteralPath $OptionsFile) "install_options.json is written"
$opt = Get-Content -LiteralPath $OptionsFile -Raw | ConvertFrom-Json
Assert ($opt.version -eq "2.0.0" -and $opt.background -eq $true -and $opt.wake_word -eq $true -and $opt.start_with_windows -eq $true) "install_options.json holds the chosen options"
$python = Join-Path $InstallDir "brain\python\python.exe"
& $python -I -B -c "import opendive, vosk, sounddevice; print('installed brain', opendive.__version__)"
Assert ($LASTEXITCODE -eq 0) "installed brain imports opendive, vosk and sounddevice"
$ver = (& $python -I -B -c "import opendive; print(opendive.__version__)").Trim()
Assert ($ver -eq "2.0.0") "installed opendive package reports 2.0.0"

# ---------------------------------------------------------------- 2. repair
Write-Host "2/6 repair"
$lic = Join-Path $InstallDir "LICENSE.txt"
Assert (Test-Path -LiteralPath $lic) "LICENSE.txt exists before repair"
Remove-Item -LiteralPath $lic -Force
Assert (-not (Test-Path -LiteralPath $lic)) "LICENSE.txt removed to simulate damage"
Invoke-Wizard @("--silent", "--mode", "repair")
Assert (Test-Path -LiteralPath $lic) "repair restored LICENSE.txt"
Assert ((Get-RunValue) -eq $run1) "repair kept the Run key"
Assert (Test-Path -LiteralPath $Shortcut) "repair kept the desktop shortcut"

# ---------------------------------------------------------------- 3. uninstall
Write-Host "3/6 uninstall"
$userData = Join-Path $env:APPDATA "Opendive"
New-Item -ItemType Directory -Force -Path $userData | Out-Null
$keep = Join-Path $userData "installer-test-keep.txt"
Set-Content -LiteralPath $keep -Value "keep" -Encoding ascii
Invoke-Wizard @("--silent", "--mode", "uninstall")
Assert (-not (Test-Path -LiteralPath $InstallDir)) "uninstall removed $InstallDir"
Assert ((Get-OpendiveEntries).Count -eq 0) "uninstall removed the Apps and features entry"
Assert (-not (Get-RunValue)) "uninstall removed the Run key entry"
Assert (-not (Test-Path -LiteralPath $Shortcut)) "uninstall removed the desktop shortcut"
Assert (-not (Test-Path -LiteralPath $OptionsFile)) "uninstall removed install_options.json"
Assert (-not (Test-Path -LiteralPath $StartMenu)) "uninstall removed the Start menu shortcut"
Assert (Test-Path -LiteralPath $keep) "uninstall kept user data in %APPDATA%\Opendive"
Remove-Item -LiteralPath $keep -Force -ErrorAction SilentlyContinue

# ---------------------------------------------------------------- 4. fresh install
Write-Host "4/6 fresh install into a chosen folder"
if (Test-Path -LiteralPath $FreshDir) { Remove-Item -LiteralPath $FreshDir -Recurse -Force }
Invoke-Wizard @("--silent", "--mode", "install", "--dir", $FreshDir, "--startup", "1", "--background", "0", "--wake", "0", "--shortcut", "0")
$entries = Get-OpendiveEntries
Assert ($entries | Where-Object { $_.DisplayVersion -eq "2.0.0" }) "fresh: version 2.0.0 is listed"
Assert (Test-Path -LiteralPath (Join-Path $FreshDir "bin\opendive-desktop.exe")) "fresh: installed into the chosen folder $FreshDir"
Assert (-not (Test-Path -LiteralPath $InstallDir)) "fresh: the default folder was not used"
Assert (Test-Path -LiteralPath $StartMenu) "fresh: Start menu shortcut exists"
$runFresh = Get-RunValue
Assert ($runFresh -eq "`"$FreshDir\bin\opendive-desktop.exe`"") "fresh: Run key has no --background flag when background is off: $runFresh"
Assert (-not (Test-Path -LiteralPath $Shortcut)) "fresh: no desktop shortcut when the option is off"
$opt = Get-Content -LiteralPath $OptionsFile -Raw | ConvertFrom-Json
Assert ($opt.background -eq $false -and $opt.wake_word -eq $false -and $opt.desktop_shortcut -eq $false -and $opt.start_with_windows -eq $true) "fresh: install_options.json stores the chosen options"

# ---------------------------------------------------------------- 5. modify
Write-Host "5/6 modify (same version, new options)"
Invoke-Wizard @("--silent", "--mode", "modify", "--dir", $FreshDir, "--startup", "0", "--background", "1", "--wake", "1", "--shortcut", "1")
$opt = Get-Content -LiteralPath $OptionsFile -Raw | ConvertFrom-Json
Assert ($opt.start_with_windows -eq $false -and $opt.background -eq $true -and $opt.wake_word -eq $true -and $opt.desktop_shortcut -eq $true) "modify: install_options.json updated"
Assert (-not (Get-RunValue)) "modify: Run key removed when start-with-Windows is off"
Assert (Test-Path -LiteralPath $Shortcut) "modify: desktop shortcut created"
$link = (New-Object -ComObject WScript.Shell).CreateShortcut($Shortcut)
Assert ($link.TargetPath -eq (Join-Path $FreshDir "bin\opendive-desktop.exe")) "modify: shortcut points at the chosen folder"
Get-Process opendive* -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue

# ---------------------------------------------------------------- 6. uninstall fresh
Write-Host "6/6 uninstall the fresh install"
Invoke-Wizard @("--silent", "--mode", "uninstall")
Assert (-not (Test-Path -LiteralPath $FreshDir)) "fresh uninstall removed $FreshDir"
Assert ((Get-OpendiveEntries).Count -eq 0) "fresh uninstall removed the Apps and features entry"
Assert (-not (Get-RunValue)) "fresh uninstall left no Run key entry"
Assert (-not (Test-Path -LiteralPath $Shortcut)) "fresh uninstall removed the desktop shortcut"
Assert (-not (Test-Path -LiteralPath $StartMenu)) "fresh uninstall removed the Start menu shortcut"

Write-Host "INSTALLER TEST: PASS (upgrade 1.2.0 -> 2.0.0, repair, uninstall, fresh install, modify, uninstall)"
