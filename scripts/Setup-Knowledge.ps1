# Optional knowledge lab. Uses an isolated environment; does not alter the inference venv.
[CmdletBinding()]
param(
    [string]$Work = (Join-Path $env:LOCALAPPDATA 'ALIE\knowledge-lab'),
    [switch]$ReviewedDependencies,
    [switch]$Web,
    [switch]$Semantic,
    [switch]$Documents,
    [string]$EmbeddingRevision, [string]$RerankerRevision,
    [string]$Python,
    [string]$McpWheel,
    [string]$McpWheelSha256
)
$ErrorActionPreference='Stop'
if (-not $ReviewedDependencies) { throw 'Review docs/KNOWLEDGE.md and dependency sources first.' }
if (($EmbeddingRevision -or $RerankerRevision) -and -not $Semantic) { throw 'Reviewed model revisions require -Semantic.' }
foreach ($rev in @($EmbeddingRevision,$RerankerRevision)) { if ($rev -and $rev -cnotmatch '^[a-f0-9]{40}$') { throw 'Use an exact reviewed 40-character model commit.' } }
if ([bool]$McpWheel -ne [bool]$McpWheelSha256) { throw 'Provide both a reviewed MCP v2 wheel and SHA-256.' }
if ($McpWheel) {
    $McpWheel=(Resolve-Path $McpWheel).Path
    if ((Get-FileHash -LiteralPath $McpWheel -Algorithm SHA256).Hash.ToLowerInvariant() -ne $McpWheelSha256.ToLowerInvariant()) { throw 'MCP wheel hash mismatch.' }
}
$repo=Split-Path -Parent $PSScriptRoot
$Work=$ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Work)
New-Item -ItemType Directory -Path $Work -Force | Out-Null
function Run-Checked([string]$exe,[string[]]$a) { & $exe @a; if ($LASTEXITCODE -ne 0) { throw "$exe failed ($LASTEXITCODE). Knowledge setup not certified." } }
# PowerShell variable names are case-insensitive: retain the bootstrap Python parameter.
$bootstrapPython=$Python
$venv=Join-Path $Work 'venv';$python=Join-Path $venv 'Scripts\python.exe'
if (-not (Test-Path $python)) { if ($bootstrapPython) { Run-Checked $bootstrapPython @('-m','venv',$venv) } else { Run-Checked 'py.exe' @('-3.12','-m','venv',$venv) } }
Push-Location $repo
try {
    $pip=@('-m','pip','--isolated','install','--disable-pip-version-check','--index-url','https://pypi.org/simple','--only-binary=:all:')
    Run-Checked $python ($pip+@('setuptools==82.0.1','wheel'))
    Run-Checked $python ($pip+@('--no-build-isolation','.'))
    if ($Documents) { Run-Checked $python ($pip+@('pypdf==5.9.0','python-docx==1.2.0','openpyxl==3.1.5','python-pptx==1.0.2','defusedxml==0.7.1','pywin32==311')) }
    if ($Web) { Run-Checked $python ($pip+@('trafilatura==2.4.0')) }
    if ($Semantic) { Run-Checked $python ($pip+@('fastembed==0.9.1','sqlite-vec==0.1.9','huggingface_hub>=0.28,<2')) }
    if ($McpWheel) { Run-Checked $python ($pip+@($McpWheel)); Run-Checked $python @('-c','from mcp.server.mcpserver import MCPServer') }
    Run-Checked $python @('-m','pip','check')
    if ($McpWheel) { Run-Checked $python @('-m','alie.knowledge_mcp_probe') }
    if ($EmbeddingRevision) { Run-Checked $python @('-m','alie.knowledge_assets','--candidate','embedding','--revision',$EmbeddingRevision,'--root',(Join-Path $Work 'embedding-model'),'--manifest',(Join-Path $Work 'embedding.json'),'--reviewed-model') }
    if ($RerankerRevision) { Run-Checked $python @('-m','alie.knowledge_assets','--candidate','reranker','--revision',$RerankerRevision,'--root',(Join-Path $Work 'reranker-model'),'--manifest',(Join-Path $Work 'reranker.json'),'--reviewed-model') }
    Run-Checked $python @('-m','alie.knowledge_cli','--help')
    if ($Documents) { Run-Checked $python ($pip+@('pytest==9.0.2')); Run-Checked $python @('-m','pytest','-q','-p','no:cacheprovider','tests/test_final_integration.py','-k','document_extraction or office_external') }
    & $python -m pip freeze | Set-Content -Encoding UTF8 (Join-Path $Work 'packages.txt')
    if ($LASTEXITCODE -ne 0) { throw 'Dependency inventory failed.' }
    Write-Host 'Knowledge environment prepared, NOT production-qualified. Start with local lexical retrieval. Read docs/KNOWLEDGE.md for optional provider, reviewed model and MCP configuration.'
} finally { Pop-Location }
