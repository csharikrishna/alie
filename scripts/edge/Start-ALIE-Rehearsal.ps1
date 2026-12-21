# Authenticate and exercise both halves of the RTX/laptop architecture on one PC.
[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)] [string]$Model,
    [ValidateSet('ollama','llamacpp')] [string]$Backend = 'ollama',
    [ValidateSet('legacy','qwen4')] [string]$ReasoningProfile = 'legacy',
    [ValidateSet(8192,16384,32768,65536)] [int]$ContextWindow = 16384,
    [ValidateRange(128,8192)] [int]$OutputTokens = 1024,
    [ValidateRange(0,65535)] [int]$UpstreamPort = 0,
    [ValidateRange(1,65535)] [int]$EdgePort = 8001,
    [ValidateRange(1,65535)] [int]$WebPort = 4097,
    [ValidateRange(0,5)] [int]$BenchmarkRuns = 0,
    [string]$PythonExe = '',
    [string]$OpenCodeExe = '',
    [string]$StateDir = '',
    [switch]$SmokeOnly,
    [switch]$Online,
    [switch]$ParallelSearch
)
$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
if (-not $PythonExe) {
    $PythonExe = Join-Path $repo '.venv\Scripts\python.exe'
    if (-not (Test-Path -LiteralPath $PythonExe -PathType Leaf)) {
        $PythonExe = (Get-Command python -ErrorAction Stop).Source
    }
}
$pythonCommand = (Get-Command $PythonExe -ErrorAction Stop).Source
$runArgs = @('-m','alie.edge.rehearsal','--model',$Model,'--backend',$Backend,
    '--reasoning-profile',$ReasoningProfile,'--context',"$ContextWindow",'--output',"$OutputTokens",
    '--edge-port',"$EdgePort",'--web-port',"$WebPort",'--benchmark-runs',"$BenchmarkRuns")
if ($UpstreamPort) { $runArgs += @('--upstream-port',"$UpstreamPort") }
if ($OpenCodeExe) { $runArgs += @('--opencode-exe',$OpenCodeExe) }
if ($StateDir) { $runArgs += @('--state-dir',$StateDir) }
if ($SmokeOnly) { $runArgs += '--smoke-only' }
if ($Online) { $runArgs += '--online' }
if ($ParallelSearch) { $runArgs += '--parallel-search' }
Push-Location -LiteralPath $repo
try {
    & $pythonCommand @runArgs
    if ($LASTEXITCODE -ne 0) { throw "Rehearsal did not pass (exit $LASTEXITCODE). Review its acceptance.json and edge.log." }
} finally { Pop-Location }
