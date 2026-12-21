# Opendive installer for Windows.
# Run in PowerShell: irm https://opendive-ai.vercel.app/install.ps1 | iex
# The script downloads the official release asset, checks its SHA-256 sum
# against SHA256SUMS.txt, then starts the setup wizard.
[CmdletBinding()]
param(
    [string]$Version = "2.5.0",
    [switch]$Portable,
    [switch]$NoLaunch
)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"

$releaseBase = "https://github.com/Alshahriar-07/OpenDive/releases/latest/download"
$assetName = "Opendive-$Version-Setup.exe"
if ($Portable) { $assetName = "Opendive-$Version-x64.exe" }
$sumsName = "SHA256SUMS.txt"

function Get-RemoteFile {
    param([string]$Uri, [string]$OutFile)
    try {
        Invoke-WebRequest -Uri $Uri -OutFile $OutFile -UseBasicParsing -MaximumRedirection 10
    } catch {
        throw "Could not download $Uri. Check your internet connection and try again."
    }
}

function Find-Checksum {
    param([string]$Path, [string]$Name)
    foreach ($line in Get-Content -LiteralPath $Path) {
        $parts = $line.Trim() -split '\s+', 2
        if ($parts.Count -eq 2 -and $parts[1].TrimStart('*') -ieq $Name) {
            return $parts[0].ToLowerInvariant()
        }
    }
    return $null
}

function Install-Opendive {
    if ($PSVersionTable.PSVersion.Major -lt 5) {
        throw "Opendive needs Windows PowerShell 5 or later."
    }
    if ([Environment]::OSVersion.Platform -ne [PlatformID]::Win32NT) {
        throw "This script is for Windows. Use the download links for other systems."
    }
    try {
        [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
    } catch {
        # Newer PowerShell versions set TLS defaults themselves.
    }

    $tempDir = Join-Path ([IO.Path]::GetTempPath()) ("opendive-install-" + [Guid]::NewGuid().ToString("N"))
    New-Item -ItemType Directory -Path $tempDir -Force | Out-Null
    try {
        $sumsPath = Join-Path $tempDir $sumsName
        Write-Host "Fetching checksums..."
        Get-RemoteFile -Uri "$releaseBase/$sumsName" -OutFile $sumsPath
        $expected = Find-Checksum -Path $sumsPath -Name $assetName
        if (-not $expected) {
            throw "SHA256SUMS.txt has no entry for $assetName."
        }

        $assetPath = Join-Path $tempDir $assetName
        Write-Host "Downloading $assetName..."
        Get-RemoteFile -Uri "$releaseBase/$assetName" -OutFile $assetPath

        $actual = (Get-FileHash -LiteralPath $assetPath -Algorithm SHA256).Hash.ToLowerInvariant()
        if ($actual -ne $expected) {
            throw "SHA-256 check failed for $assetName. The download was not started."
        }
        Write-Host "SHA-256 verified for $assetName."

        if ($Portable) {
            $destDir = Join-Path $env:LOCALAPPDATA "Programs\Opendive"
            New-Item -ItemType Directory -Path $destDir -Force | Out-Null
            $destPath = Join-Path $destDir "Opendive.exe"
            Copy-Item -LiteralPath $assetPath -Destination $destPath -Force
            Write-Host "Portable copy saved to $destPath"
            if (-not $NoLaunch) {
                Start-Process -FilePath $destPath
            }
        } else {
            if ($NoLaunch) {
                $keep = Join-Path $env:TEMP $assetName
                Copy-Item -LiteralPath $assetPath -Destination $keep -Force
                Write-Host "Installer saved to $keep"
            } else {
                Write-Host "Starting the Opendive setup wizard..."
                Start-Process -FilePath $assetPath -Wait
            }
        }
    } finally {
        if (Test-Path -LiteralPath $tempDir) {
            Remove-Item -LiteralPath $tempDir -Recurse -Force -ErrorAction SilentlyContinue
        }
    }
}

try {
    Install-Opendive
} catch {
    Write-Host ""
    Write-Host ("Opendive install did not complete: " + $_.Exception.Message) -ForegroundColor Red
    Write-Host "Download the installer from https://opendive-ai.vercel.app/#download instead."
}
