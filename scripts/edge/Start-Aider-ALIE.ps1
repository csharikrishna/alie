<#
.SYNOPSIS
    Launch Aider's browser GUI wired to ALIE Edge (no terminal vibecoding).
.DESCRIPTION
    Uses Aider's built-in Streamlit browser UI (--browser) pointed at ALIE Edge's
    OpenAI-compatible endpoint with compact repo-map and diff edit settings tuned
    for local 16k-context GPUs. Keeps API keys in environment variables (or DPAPI
    -KeyFile), never in command-line arguments, and disables auto-commits.
#>
[CmdletBinding()]
param(
    [string]$Model = 'qwen3.5-4b-salieri:q4_k_m',
    [string]$BaseUrl = 'http://127.0.0.1:8000/v1',
    [string]$Workspace = (Get-Location).Path,
    [string]$KeyFile = '',
    [ValidateSet('diff', 'whole', 'udiff')]
    [string]$EditFormat = 'diff',
    [ValidateRange(0, 4096)]
    [int]$MapTokens = 512
)

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot '_Common.ps1')

$aider = Get-Command aider -ErrorAction SilentlyContinue
if (-not $aider) {
    throw "Aider is not installed. Install it with: uv tool install aider-chat"
}

$resolvedWorkspace = (Resolve-Path -LiteralPath $Workspace).Path
$normalizedBase = $BaseUrl.TrimEnd('/')
if (-not $normalizedBase.EndsWith('/v1')) { $normalizedBase += '/v1' }
$healthUrl = ($normalizedBase -replace '/v1$', '') + '/health'

$apiKey = $env:ALIE_EDGE_API_KEY
if ($KeyFile) {
    $apiKey = Read-AlieDpapiKey -KeyFile $KeyFile
}
if (-not $apiKey) {
    # OpenAI client requires a non-empty placeholder only when gateway auth is off.
    $apiKey = 'local-no-auth'
}

try {
    $headers = @{}
    if ($apiKey -ne 'local-no-auth') { $headers['Authorization'] = "Bearer $apiKey" }
    $null = Invoke-RestMethod -Uri $healthUrl -Headers $headers -TimeoutSec 5
} catch {
    Write-Warning "ALIE Edge health check failed at $healthUrl. Make sure Edge is running (.\scripts\edge\alie.ps1 start single ...)."
}

$prevBase = $env:OPENAI_API_BASE
$prevKey = $env:OPENAI_API_KEY
$prevLocation = Get-Location
try {
    $env:OPENAI_API_BASE = $normalizedBase
    $env:OPENAI_API_KEY = $apiKey
    Set-Location -LiteralPath $resolvedWorkspace
    Write-Host "Starting Aider browser UI -> $normalizedBase (model: openai/$Model, map-tokens: $MapTokens, edit-format: $EditFormat)"
    & $aider.Source `
        --browser `
        --model "openai/$Model" `
        --edit-format $EditFormat `
        --map-tokens $MapTokens `
        --no-auto-commits `
        --no-show-model-warnings
} finally {
    Set-Location -LiteralPath $prevLocation
    if ($null -eq $prevBase) { Remove-Item Env:OPENAI_API_BASE -ErrorAction SilentlyContinue } else { $env:OPENAI_API_BASE = $prevBase }
    if ($null -eq $prevKey) { Remove-Item Env:OPENAI_API_KEY -ErrorAction SilentlyContinue } else { $env:OPENAI_API_KEY = $prevKey }
}
