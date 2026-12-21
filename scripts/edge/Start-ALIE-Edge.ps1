[CmdletBinding()]
param(
    [ValidateSet('online', 'offline')]
    [string]$Profile = 'offline',

    [int]$Port = 8000,

    [string]$Upstream = 'http://127.0.0.1:11434/v1',

    [string]$Config = '',

    [string]$StateDir = '',

    [string]$PythonExe = '',

    [switch]$EnableMemory,

    [string]$MemoryDb = '',

    [string]$Model = '',

    [int]$ContextWindow = 0,

    [switch]$FixOllamaCtx,

    [switch]$Foreground
)

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot '_Common.ps1')

$RepoRoot = Get-AlieRepoRoot -ScriptRoot $PSScriptRoot
if (-not $StateDir) {
    $StateDir = Get-AlieDefaultStateDir
}
$PythonExe = Resolve-AliePython -RepoRoot $RepoRoot -PythonExe $PythonExe

# Passive Ollama reachability check via HTTP (NEVER invoke `ollama` CLI, which auto-starts Ollama on Windows)
$TagsUrl = Get-AlieTagsUrl -Upstream $Upstream

Write-Host "Checking upstream Ollama passively at $TagsUrl ..."
try {
    $resp = Invoke-WebRequest -Uri $TagsUrl -Method GET -TimeoutSec 3 -UseBasicParsing -ErrorAction Stop
    Write-Host "Upstream Ollama reachable (HTTP $($resp.StatusCode))."
} catch {
    Write-Warning "Upstream Ollama not reachable at $TagsUrl ($($_.Exception.Message)). Edge will start in degraded state until upstream is available."
}

# Ensure state directory exists
if (-not (Test-Path $StateDir)) {
    New-Item -ItemType Directory -Path $StateDir -Force | Out-Null
}
$PidFile = Join-Path $StateDir 'edge.pid'
$MetaFile = Join-Path $StateDir 'edge.meta.json'

# Refuse to start if an owned process is already running
if (Test-Path $PidFile) {
    $existingRaw = (Get-Content -Path $PidFile -ErrorAction SilentlyContinue | Select-Object -First 1)
    $existingPid = 0
    if ([int]::TryParse("$existingRaw".Trim(), [ref]$existingPid) -and $existingPid -gt 0) {
        $existingProc = Get-Process -Id $existingPid -ErrorAction SilentlyContinue
        if ($existingProc) {
            throw "ALIE Edge appears to be already running (PID $existingPid, Process '$($existingProc.ProcessName)'). Run Stop-ALIE-Edge.ps1 first."
        }
    }
}

# Refuse if target port is already listening
$listening = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
if ($listening) {
    $owners = ($listening | Select-Object -ExpandProperty OwningProcess -Unique) -join ', '
    throw "Port $Port is already in use by PID(s): $owners."
}

# Explicit model checks are read-only unless -FixOllamaCtx is requested.
if ($FixOllamaCtx -and -not $Model) { throw '-FixOllamaCtx requires -Model' }
if ($Model) {
    $CheckArgs = @('-m', 'alie.edge.ollama_context', '--model', $Model, '--upstream', $Upstream)
    if ($Config) { $CheckArgs += @('--config', (Resolve-Path $Config).Path) }
    if ($ContextWindow -gt 0) { $CheckArgs += @('--context', "$ContextWindow") }
    if ($FixOllamaCtx) { $CheckArgs += '--fix-ollama-ctx' }
    Push-Location $RepoRoot
    try {
        $SelectedModel = & $PythonExe @CheckArgs
        if ($LASTEXITCODE -ne 0) { throw 'Ollama Modelfile context verification failed.' }
        if ("$SelectedModel" -ne $Model) {
            throw "Created separate model '$SelectedModel'. Regenerate OpenCode profile with that model before launching Edge."
        }
        Write-Host "Verified explicit num_ctx for $Model."
    } finally { Pop-Location }
}

# Build CLI arguments for python -m alie.edge
$EdgeArgs = @('-m', 'alie.edge', '--port', "$Port", '--upstream', $Upstream)
if ($Config -and $Config.Trim().Length -gt 0) {
    $EdgeArgs += @('--config', (Resolve-Path $Config).Path)
} else {
    $EdgeArgs += @('--host', '127.0.0.1')
}
if ($ContextWindow -gt 0) { $EdgeArgs += @('--context-window', "$ContextWindow") }
if ($Profile -eq 'offline') {
    $EdgeArgs += '--offline'
} else {
    $EdgeArgs += '--enable-web-rag'
}

if ($EnableMemory) {
    if (-not $MemoryDb) { $MemoryDb = Join-Path $StateDir 'edge-memory.sqlite' }
    $EdgeArgs += @('--enable-memory', '--memory-db', $MemoryDb)
} elseif ($MemoryDb) {
    throw '-MemoryDb requires -EnableMemory'
}

Write-Host "Starting ALIE Edge (profile=$Profile, port=$Port, upstream=$Upstream) ..."
Write-Host "Command: $PythonExe $($EdgeArgs -join ' ')"

if ($Foreground) {
    # Track Python's actual PID (not PowerShell's $PID) so Stop-ALIE-Edge.ps1 can verify identity.
    $proc = $null
    try {
        $proc = Start-Process -FilePath $PythonExe `
            -ArgumentList $EdgeArgs `
            -WorkingDirectory $RepoRoot `
            -NoNewWindow `
            -PassThru
        $proc.Id | Out-File -FilePath $PidFile -Encoding ascii -Force
        $meta = @{
            pid          = $proc.Id
            process_name = $proc.ProcessName
            mode         = 'foreground'
            profile      = $Profile
            port         = $Port
            upstream     = $Upstream
            python       = $PythonExe
            repo_root    = $RepoRoot
            started_at   = (Get-Date).ToUniversalTime().ToString('o')
        }
        $meta | ConvertTo-Json | Set-Content -Path $MetaFile -Encoding utf8
        $proc.WaitForExit()
        if ($proc.ExitCode -ne 0) {
            exit $proc.ExitCode
        }
    } finally {
        Remove-Item -Path $PidFile -Force -ErrorAction SilentlyContinue
        Remove-Item -Path $MetaFile -Force -ErrorAction SilentlyContinue
    }
} else {
    $OutLog = Join-Path $StateDir 'edge.stdout.log'
    $ErrLog = Join-Path $StateDir 'edge.stderr.log'
    $proc = Start-Process -FilePath $PythonExe `
        -ArgumentList $EdgeArgs `
        -WorkingDirectory $RepoRoot `
        -RedirectStandardOutput $OutLog `
        -RedirectStandardError $ErrLog `
        -PassThru `
        -WindowStyle Hidden

    $proc.Id | Out-File -FilePath $PidFile -Encoding ascii -Force
    $meta = @{
        pid          = $proc.Id
        process_name = $proc.ProcessName
        mode         = 'background'
        profile      = $Profile
        port         = $Port
        upstream     = $Upstream
        python       = $PythonExe
        repo_root    = $RepoRoot
        stdout_log   = $OutLog
        stderr_log   = $ErrLog
        started_at   = (Get-Date).ToUniversalTime().ToString('o')
    }
    $meta | ConvertTo-Json | Set-Content -Path $MetaFile -Encoding utf8
    Write-Host "ALIE Edge started in background (PID $($proc.Id)). PID saved to $PidFile"
    Write-Host "Logs: $OutLog | $ErrLog"
}
