# Opendive installer for Windows
# Run in PowerShell:   irm https://opendive-ai.vercel.app/install.ps1 | iex
# Portable build:      $env:OPENDIVE_PORTABLE = "1"; irm https://opendive-ai.vercel.app/install.ps1 | iex
# Download only:       $env:OPENDIVE_NOLAUNCH = "1"; irm https://opendive-ai.vercel.app/install.ps1 | iex
# It downloads the official release asset, checks its SHA-256 sum against
# SHA256SUMS.txt, then starts the setup wizard. Nothing starts if the check fails.
[CmdletBinding()]
param(
    [string]$Version = "2.5.0",
    [switch]$Portable,
    [switch]$NoLaunch
)

$ErrorActionPreference = "Stop"
if ($env:OPENDIVE_PORTABLE -eq "1") { $Portable = $true }
if ($env:OPENDIVE_NOLAUNCH -eq "1") { $NoLaunch = $true }

$repo = "https://github.com/Alshahriar-07/OpenDive/releases"
$assetName = "Opendive-$Version-Setup.exe"
if ($Portable) { $assetName = "Opendive-$Version-x64.exe" }
$sumsName = "SHA256SUMS.txt"
$fallbackUrl = "https://opendive-ai.vercel.app/#download"

# ---------- terminal capabilities ----------
$script:vt = $false
try {
    if (-not [Console]::IsOutputRedirected) {
        if (-not ("Od.K" -as [type])) {
            Add-Type -Namespace Od -Name K -MemberDefinition '[DllImport("kernel32.dll")] public static extern IntPtr GetStdHandle(int n); [DllImport("kernel32.dll")] public static extern bool GetConsoleMode(IntPtr h, out int m); [DllImport("kernel32.dll")] public static extern bool SetConsoleMode(IntPtr h, int m);'
        }
        $h = [Od.K]::GetStdHandle(-11)
        $m = 0
        if ([Od.K]::GetConsoleMode($h, [ref]$m)) { $script:vt = [Od.K]::SetConsoleMode($h, ($m -bor 4)) }
    }
} catch { $script:vt = $false }

$uni = ($PSVersionTable.PSVersion.Major -ge 7) -or [bool]$env:WT_SESSION -or [bool]$env:TERM_PROGRAM
if ($uni) {
    $frames = @(0x280B, 0x2819, 0x2839, 0x2838, 0x283C, 0x2834, 0x2826, 0x2827, 0x2807, 0x280F | ForEach-Object { [string][char]$_ })
    $gOk = [string][char]0x2713; $gNo = [string][char]0x2717; $gWait = [string][char]0x25CB; $gMark = [string][char]0x25B8
} else {
    $frames = @('|', '/', '-', '\')
    $gOk = '+'; $gNo = 'x'; $gWait = '.'; $gMark = '>'
}
$blk = [string][char]0x2588
$lt = [string][char]0x2591

# Palette: Blue #2563EB, Cloud #F4F7FB, muted Cloud, plain red only for errors.
function Col($r, $g, $b) { if ($script:vt) { return "$([char]27)[38;2;$r;$g;${b}m" } else { return "" } }
$E = [char]27
$cB = Col 37 99 235
$cW = Col 244 247 251
$cM = Col 150 157 170
$cR = Col 255 120 120
$cX = if ($script:vt) { "$E[0m" } else { "" }

# ---------- tiny renderer ----------
$names = @("Checking your PC", "Fetching checksums", "Downloading installer", "Verifying SHA-256", "Starting setup")
$script:st = @()
foreach ($n in $names) { $script:st += [pscustomobject]@{ N = $n; S = 'pending'; D = '' } }
$script:drawn = 0
$script:frame = 0
$script:last = 0
$script:cur = 0
$script:sw = [Diagnostics.Stopwatch]::StartNew()

function Say($t) { [Console]::Out.WriteLine($t) }
function MB($b) { "{0:N1}" -f ($b / 1MB) }
function Secs($w) { "{0:N1}s" -f $w.Elapsed.TotalSeconds }
function Bar($p) {
    $w = 22
    $f = [int][math]::Round([math]::Max(0, [math]::Min(1, $p)) * $w)
    return "$cB" + ($blk * $f) + "$cM" + ($lt * ($w - $f)) + "$cX"
}

function Render {
    if (-not $script:vt) { return }
    $o = New-Object Text.StringBuilder
    if ($script:drawn -gt 0) { [void]$o.Append("$E[$($script:drawn)A") }
    foreach ($s in $script:st) {
        switch ($s.S) {
            'done' { $i = "$cB$gOk$cX"; $c = $cW }
            'run'  { $i = "$cB$($frames[$script:frame % $frames.Count])$cX"; $c = $cW }
            'fail' { $i = "$cR$gNo$cX"; $c = $cW }
            default { $i = "$cM$gWait$cX"; $c = $cM }
        }
        $d = ""
        if ($s.D) { $d = $s.D }
        [void]$o.Append("$E[2K  $i $c$($s.N.PadRight(22))$cX $cM$d$cX`n")
    }
    [Console]::Out.Write($o.ToString())
    $script:drawn = $script:st.Count
}

function Tick {
    $now = $script:sw.ElapsedMilliseconds
    if ($now -ge $script:last + 80) { $script:last = $now; $script:frame++; Render }
}

function Set-Step($i, $s, $d) {
    $script:st[$i].S = $s
    $script:st[$i].D = $d
    if ($script:vt) { Render }
    elseif ($s -eq 'done' -or $s -eq 'fail') {
        $tag = if ($s -eq 'done') { 'ok' } else { '!!' }
        Say ("  [{0}] {1} {2}" -f $tag, $script:st[$i].N, $d)
    }
}

function Wait-Task($t) {
    while (-not $t.IsCompleted) { Tick; Start-Sleep -Milliseconds 15 }
    if ($t.IsFaulted) {
        $ex = $t.Exception
        while ($ex.InnerException) { $ex = $ex.InnerException }
        throw $ex.Message
    }
    if ($t.IsCanceled) { throw "The request was canceled." }
    return $t.Result
}

# ---------- install ----------
function Start-OpendiveInstall {
    $tmp = Join-Path ([IO.Path]::GetTempPath()) ("opendive-" + [Guid]::NewGuid().ToString("N"))
    New-Item -ItemType Directory -Path $tmp -Force | Out-Null
    $client = $null
    $oldEnc = $null
    try {
        try { $oldEnc = [Console]::OutputEncoding; [Console]::OutputEncoding = [Text.Encoding]::UTF8 } catch {}
        if ($script:vt) { [Console]::Out.Write("$E[?25l") }

        Say ""
        Say "  $cB$gMark$cX $cW$([char]27)[1mOpendive$cX $cM$Version$cX"
        Say "    ${cM}Talk to your PC. It gets to work.$cX"
        Say ""
        Render

        # 1. system check
        $script:cur = 0
        $w = [Diagnostics.Stopwatch]::StartNew()
        Set-Step 0 'run' ''
        if ($PSVersionTable.PSVersion.Major -lt 5) { throw "Windows PowerShell 5 or later is required." }
        if ([Environment]::OSVersion.Platform -ne [PlatformID]::Win32NT) { throw "This installer is for Windows." }
        if (-not [Environment]::Is64BitOperatingSystem) { throw "Opendive needs 64-bit Windows 10 or 11." }
        try { [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12 } catch {}
        Add-Type -AssemblyName System.Net.Http
        $client = New-Object System.Net.Http.HttpClient
        $client.Timeout = [TimeSpan]::FromMinutes(20)
        $client.DefaultRequestHeaders.UserAgent.ParseAdd("OpendiveInstaller/$Version")
        Set-Step 0 'done' (Secs $w)

        # 2. checksums
        $script:cur = 1
        $w = [Diagnostics.Stopwatch]::StartNew()
        Set-Step 1 'run' ''
        $sums = $null; $base = $null
        foreach ($b in @("$repo/download/v$Version", "$repo/latest/download")) {
            try { $sums = Wait-Task ($client.GetStringAsync("$b/$sumsName")); $base = $b; break } catch {}
        }
        if (-not $sums) { throw "Could not reach the release checksums. Check your internet connection." }
        $expected = $null
        foreach ($line in ($sums -split "`n")) {
            $p = $line.Trim() -split '\s+', 2
            if ($p.Count -eq 2 -and $p[1].TrimStart('*') -ieq $assetName) { $expected = $p[0].ToLowerInvariant() }
        }
        if (-not $expected) { throw "$sumsName has no entry for $assetName." }
        Set-Step 1 'done' (Secs $w)

        # 3. download
        $script:cur = 2
        $w = [Diagnostics.Stopwatch]::StartNew()
        Set-Step 2 'run' ''
        $dest = Join-Path $tmp $assetName
        $resp = Wait-Task ($client.GetAsync("$base/$assetName", [System.Net.Http.HttpCompletionOption]::ResponseHeadersRead))
        if (-not $resp.IsSuccessStatusCode) { throw "Download failed (HTTP $([int]$resp.StatusCode)) for $assetName." }
        $total = $resp.Content.Headers.ContentLength
        if (-not $total) { $total = 0 }
        $in = Wait-Task ($resp.Content.ReadAsStreamAsync())
        $fs = [IO.File]::Create($dest)
        $buf = New-Object byte[] 262144
        $got = 0L; $wb = 0L; $ws = 0; $speed = 0.0
        try {
            while ($true) {
                $n = Wait-Task ($in.ReadAsync($buf, 0, $buf.Length))
                if ($n -le 0) { break }
                $fs.Write($buf, 0, $n)
                $got += $n
                $ms = $w.ElapsedMilliseconds
                if ($ms - $ws -ge 500) { $speed = ($got - $wb) / (($ms - $ws) / 1000.0); $wb = $got; $ws = $ms }
                if ($total -gt 0) {
                    $pct = [math]::Min(1, $got / $total)
                    $script:st[2].D = "$(Bar $pct) $cW$([int]($pct * 100))%$cX $cM$(MB $got)/$(MB $total) MB  $(MB $speed) MB/s"
                } else {
                    $script:st[2].D = "$cM$(MB $got) MB  $(MB $speed) MB/s"
                }
            }
        } finally { $fs.Dispose(); $in.Dispose() }
        Set-Step 2 'done' ("$(MB $got) MB  " + (Secs $w))

        # 4. verify
        $script:cur = 3
        $w = [Diagnostics.Stopwatch]::StartNew()
        Set-Step 3 'run' ''
        $sha = [Security.Cryptography.SHA256]::Create()
        $rs = [IO.File]::OpenRead($dest)
        $len = $rs.Length; $pos = 0L
        $hb = New-Object byte[] 1048576
        try {
            while (($n = $rs.Read($hb, 0, $hb.Length)) -gt 0) {
                [void]$sha.TransformBlock($hb, 0, $n, $null, 0)
                $pos += $n
                $script:st[3].D = (Bar ($pos / $len))
                Tick
            }
            [void]$sha.TransformFinalBlock($hb, 0, 0)
        } finally { $rs.Dispose() }
        $actual = ([BitConverter]::ToString($sha.Hash) -replace '-', '').ToLowerInvariant()
        if ($actual -ne $expected) { throw "SHA-256 check failed for $assetName. The installer was not started." }
        Set-Step 3 'done' ("sha256 " + $actual.Substring(0, 12) + "...  " + (Secs $w))

        # 5. start
        $script:cur = 4
        Set-Step 4 'run' ''
        $result = ""
        if ($Portable) {
            $destDir = Join-Path $env:LOCALAPPDATA "Programs\Opendive"
            New-Item -ItemType Directory -Path $destDir -Force | Out-Null
            $destPath = Join-Path $destDir "Opendive.exe"
            Copy-Item -LiteralPath $dest -Destination $destPath -Force
            if (-not $NoLaunch) { Start-Process -FilePath $destPath }
            $result = "Portable copy saved to $destPath"
            Set-Step 4 'done' "portable"
        } elseif ($NoLaunch) {
            $keep = Join-Path (Join-Path $env:USERPROFILE "Downloads") $assetName
            Copy-Item -LiteralPath $dest -Destination $keep -Force
            $result = "Installer saved to $keep"
            Set-Step 4 'done' "not started"
        } else {
            $script:st[4].D = "setup wizard is open"
            $proc = Start-Process -FilePath $dest -PassThru
            while (-not $proc.HasExited) { Tick; Start-Sleep -Milliseconds 100 }
            $result = "Setup wizard closed. Open Opendive from the Start menu. It starts with the island."
            Set-Step 4 'done' "finished"
        }
        Say ""
        Say "  $cB$gOk$cX $cW$result$cX"
        Say ""
    } catch {
        Set-Step $script:cur 'fail' ''
        Say ""
        Say "  ${cR}$($_.Exception.Message)$cX"
        Say "  ${cM}Download it manually instead: $fallbackUrl$cX"
        Say ""
        $global:LASTEXITCODE = 1
    } finally {
        if ($script:vt) { [Console]::Out.Write("$E[?25h") }
        if ($oldEnc) { try { [Console]::OutputEncoding = $oldEnc } catch {} }
        if ($client) { $client.Dispose() }
        if (Test-Path -LiteralPath $tmp) { Remove-Item -LiteralPath $tmp -Recurse -Force -ErrorAction SilentlyContinue }
    }
}

Start-OpendiveInstall