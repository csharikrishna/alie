[CmdletBinding()]
param(
    [string]$StateDir = '',

    [int]$TimeoutSeconds = 10
)

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot '_Common.ps1')

if (-not $StateDir) {
    $StateDir = Get-AlieDefaultStateDir
}

$PidFile = Join-Path $StateDir 'edge.pid'
$MetaFile = Join-Path $StateDir 'edge.meta.json'

if (-not (Test-Path $PidFile)) {
    Write-Host "No PID file found at '$PidFile'. ALIE Edge is not tracked as running."
    exit 0
}

$rawPid = (Get-Content -Path $PidFile -ErrorAction Stop | Select-Object -First 1)
$edgePid = 0
if (-not ([int]::TryParse("$rawPid".Trim(), [ref]$edgePid)) -or $edgePid -le 0) {
    Write-Warning "Invalid PID content in '$PidFile': '$rawPid'. Removing stale PID file."
    Remove-Item -Path $PidFile -Force -ErrorAction SilentlyContinue
    exit 1
}

$proc = Get-Process -Id $edgePid -ErrorAction SilentlyContinue
if (-not $proc) {
    Write-Host "Process PID $edgePid is not running. Cleaning up stale PID file."
    Remove-Item -Path $PidFile -Force -ErrorAction SilentlyContinue
    Remove-Item -Path $MetaFile -Force -ErrorAction SilentlyContinue
    exit 0
}

# Safety check: verify process identity before stopping; never touch Ollama or OpenCode
$procName = "$($proc.ProcessName)".ToLowerInvariant()
if ($procName -match 'ollama|opencode') {
    throw "Refusing to stop PID $edgePid because ProcessName is '$($proc.ProcessName)'. Expected ALIE Edge python process."
}

$cmdLine = ''
try {
    $cim = Get-CimInstance Win32_Process -Filter "ProcessId = $edgePid" -ErrorAction SilentlyContinue
    if ($cim -and $cim.CommandLine) {
        $cmdLine = "$($cim.CommandLine)"
    }
} catch {
    $cmdLine = ''
}

if (-not $cmdLine) {
    throw "Refusing to stop PID $edgePid ('$($proc.ProcessName)'): command line could not be retrieved; cannot positively verify ALIE Edge identity."
}

if ($cmdLine -notmatch 'alie\.edge') {
    throw "Refusing to stop PID $edgePid ('$($proc.ProcessName)'): command line does not match 'alie.edge'."
}

# Optional PID-reuse guard: cross-check process creation time against edge.meta.json started_at
if ((Test-Path $MetaFile) -and $cim -and $cim.CreationDate) {
    try {
        $meta = Get-Content -Path $MetaFile -Raw | ConvertFrom-Json
        if ($meta.started_at) {
            $metaStart = [DateTimeOffset]::Parse("$($meta.started_at)").UtcDateTime
            $procStart = ([DateTime]$cim.CreationDate).ToUniversalTime()
            $deltaSec = [math]::Abs(($procStart - $metaStart).TotalSeconds)
            if ($deltaSec -gt 60) {
                throw "Refusing to stop PID ${edgePid}: process start time ($procStart UTC) differs from edge.meta.json started_at ($metaStart UTC) by $([math]::Round($deltaSec, 1))s (possible PID reuse)."
            }
        }
    } catch {
        if ($_.Exception.Message -like 'Refusing to stop PID*') {
            throw
        }
        Write-Warning "Could not validate CreationDate against edge.meta.json: $($_.Exception.Message)"
    }
}

Write-Host "Stopping ALIE Edge PID $edgePid ($($proc.ProcessName)) ..."
try {
    Stop-Process -Id $edgePid -ErrorAction Stop
    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    while ((Get-Date) -lt $deadline) {
        if (-not (Get-Process -Id $edgePid -ErrorAction SilentlyContinue)) {
            break
        }
        Start-Sleep -Milliseconds 250
    }
    if (Get-Process -Id $edgePid -ErrorAction SilentlyContinue) {
        Write-Warning "PID $edgePid did not exit within $TimeoutSeconds s; forcing stop."
        Stop-Process -Id $edgePid -Force -ErrorAction Stop
    }
} finally {
    Remove-Item -Path $PidFile -Force -ErrorAction SilentlyContinue
    Remove-Item -Path $MetaFile -Force -ErrorAction SilentlyContinue
}

Write-Host "ALIE Edge PID $edgePid stopped cleanly."
