# Native Windows developer PowerShell; no Git clone or model download.
param(
    [Parameter(Mandatory=$true)][string]$SourceRoot,
    [Parameter(Mandatory=$true)][string]$Work,
    [ValidateSet('llama.cpp-pinned','llama.cpp-current','Betelgeuse','tandem.cpp','llama-swap-pinned')][string]$Candidate='llama.cpp-pinned',
    [ValidateSet('cpu','cuda')][string]$Backend='cuda',
    [switch]$ConfigureOnly, [switch]$AllowGoDownload, [switch]$ReviewedUpstream
)
$ErrorActionPreference='Stop'
if (-not $ReviewedUpstream) { throw 'Review upstream licenses and source before building.' }
$source = (Resolve-Path $SourceRoot).Path
$workPath = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Work)
Set-Location (Split-Path -Parent $PSScriptRoot)
if ($Candidate -eq 'llama-swap-pinned') { $Backend='cpu' }
$arguments=@('-m','alie.cli','m6-native-build','--root',$source,'--candidate',$Candidate,'--work',$workPath,'--backend',$Backend,'--jobs','2','--reviewed-upstream')
if ($ConfigureOnly) { $arguments+='--configure-only' }
if ($AllowGoDownload) { $arguments+='--allow-go-download' }
$python=Join-Path (Get-Location).Path '.venv\Scripts\python.exe'
if (-not (Test-Path $python)) { throw 'Install ALIE in .venv first; see README.' }
& $python @arguments
if ($LASTEXITCODE -ne 0) { throw 'Native build blocked. Inspect build-receipt.json in the workspace.' }
