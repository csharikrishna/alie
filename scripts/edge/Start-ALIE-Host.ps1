# Start the generated private-network RTX host profile in the foreground.
[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)] [string]$Config,
    [string]$Profile = '',
    [string]$PythonExe = '',
    [string]$KeyFile = '',
    [switch]$AllowWildcard
)
$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$configPath = (Resolve-Path -LiteralPath $Config).Path
if (-not $Profile) { $Profile = Join-Path (Split-Path -Parent $configPath) 'opencode.laptop-remote.json' }
$profilePath = (Resolve-Path -LiteralPath $Profile).Path
if (-not $PythonExe) {
    $PythonExe = Join-Path $repo '.venv\Scripts\python.exe'
    if (-not (Test-Path -LiteralPath $PythonExe)) { $PythonExe = (Get-Command python -ErrorAction Stop).Source }
}
$pythonCommand = (Get-Command $PythonExe -ErrorAction Stop).Source
# Never start or reconfigure Ollama implicitly. Refuse externally listening Ollama.
$listeners = @(Get-NetTCPConnection -LocalPort 11434 -State Listen -ErrorAction SilentlyContinue)
if (-not ($listeners | Where-Object LocalAddress -eq '127.0.0.1')) {
    throw 'Start Ollama with OLLAMA_HOST=127.0.0.1:11434 before launching the host.'
}
if ($listeners | Where-Object { $_.LocalAddress -notin @('127.0.0.1','::1') }) {
    throw 'Ollama port 11434 is listening beyond loopback. Stop and reconfigure Ollama; no Edge server started.'
}
$previousKey = $env:ALIE_EDGE_API_KEY
try {
    if (-not $env:ALIE_EDGE_API_KEY -and $KeyFile) {
        # DPAPI encrypted file, same Windows user/machine only. Never plaintext.
        $secure = (Get-Content -LiteralPath $KeyFile -Raw).Trim() | ConvertTo-SecureString
        $env:ALIE_EDGE_API_KEY = [System.Net.NetworkCredential]::new('', $secure).Password
        $secure.Dispose()
    }
    if ([string]::IsNullOrWhiteSpace($env:ALIE_EDGE_API_KEY) -or $env:ALIE_EDGE_API_KEY -notmatch '^[!-~]+$') {
        throw 'Set ALIE_EDGE_API_KEY in this process or supply the local DPAPI-encrypted -KeyFile.'
    }
    $edgeArgs = @('-m','alie.edge.remote','--config',$configPath,'--profile',$profilePath)
    if ($AllowWildcard) { $edgeArgs += '--allow-wildcard' }
    Push-Location $repo
    try {
        & $pythonCommand @edgeArgs
        if ($LASTEXITCODE -ne 0) { throw "ALIE host exited ($LASTEXITCODE)." }
    } finally { Pop-Location }
} finally {
    $env:ALIE_EDGE_API_KEY = $previousKey
}
