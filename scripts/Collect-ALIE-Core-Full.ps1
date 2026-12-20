# Collect complete tracked source checkouts of the three core commits. No model downloads.
# In particular, DO NOT delete directories named models: they contain C++ source.
[CmdletBinding()]
param([string]$OutputDirectory = (Get-Location).Path)
$ErrorActionPreference = 'Stop'
Get-Command git -ErrorAction Stop | Out-Null
Get-Command tar.exe -ErrorAction Stop | Out-Null
$env:GIT_LFS_SKIP_SMUDGE = '1'
$repos = @(
  @{name='llama.cpp-pinned'; repo='ggml-org/llama.cpp'; sha='1579b02545274244eb159d204218d8dfab37baf0'},
  @{name='llama.cpp-current'; repo='ggml-org/llama.cpp'; sha='e985837fb173deda811150be0f003d585c950504'},
  @{name='llama-swap-pinned'; repo='mostlygeek/llama-swap'; sha='d7950a921be6863eb08fafd93bc9b410a1cdfa0e'}
)
$root = Join-Path $OutputDirectory ('ALIE_Core_Full_' + (Get-Date -Format 'yyyyMMdd_HHmmss'))
New-Item -ItemType Directory -Path $root | Out-Null
$manifest = @()
function Invoke-GitChecked([string[]]$Arguments) {
  $out = & git @Arguments
  if ($LASTEXITCODE -ne 0) { throw ('git failed: ' + ($Arguments -join ' ')) }
  return $out
}
foreach ($r in $repos) {
  $dest = Join-Path $root $r.name
  $url = 'https://github.com/' + $r.repo + '.git'
  New-Item -ItemType Directory -Path $dest | Out-Null
  Invoke-GitChecked -Arguments @('-C',$dest,'init') | Out-Null
  Invoke-GitChecked -Arguments @('-C',$dest,'config','core.autocrlf','false') | Out-Null
  Invoke-GitChecked -Arguments @('-C',$dest,'config','core.symlinks','false') | Out-Null
  Invoke-GitChecked -Arguments @('-C',$dest,'remote','add','origin',$url) | Out-Null
  Invoke-GitChecked -Arguments @('-C',$dest,'fetch','--depth','1','origin',$r.sha) | Out-Null
  Invoke-GitChecked -Arguments @('-C',$dest,'checkout','--detach',$r.sha) | Out-Null
  $actual = (Invoke-GitChecked -Arguments @('-C',$dest,'rev-parse','HEAD')).Trim()
  if ($actual -ne $r.sha) { throw 'Commit mismatch' }
  $dirty = @(Invoke-GitChecked -Arguments @('-C',$dest,'status','--porcelain','--untracked-files=all'))
  if ($dirty.Count -ne 0) { throw 'Checkout is not clean' }
  $submodules = @(Invoke-GitChecked -Arguments @('-C',$dest,'submodule','status','--recursive'))
  if ($submodules.Count -ne 0) { throw 'Unexpected submodule; review before collecting' }
  if ($r.name.StartsWith('llama.cpp')) {
    if (-not (Test-Path (Join-Path $dest 'src\models') -PathType Container)) { throw 'Missing language model implementation directory' }
    if (-not (Test-Path (Join-Path $dest 'tools\mtmd\models\models.h') -PathType Leaf)) { throw 'Missing mtmd implementation source' }
  }
  $tree = @(Invoke-GitChecked -Arguments @('-C',$dest,'ls-tree','-r','--full-tree','HEAD'))
  $tree | Set-Content -Encoding UTF8 -LiteralPath (Join-Path $root ($r.name + '.git-tree.txt'))
  $manifest += [pscustomobject]@{name=$r.name;url=$url;actual_commit=$actual;status='collected';tracked_entries=$tree.Count}
  Remove-Item -LiteralPath (Join-Path $dest '.git') -Force -Recurse
}
$manifest | ConvertTo-Json -Depth 5 | Set-Content -Encoding UTF8 -LiteralPath (Join-Path $root 'SOURCE_MANIFEST.json')
$zip = "$root.zip"
& tar.exe -a -cf $zip -C $root .
if ($LASTEXITCODE -ne 0) { throw 'ZIP creation failed' }
Write-Host "Full tracked core source archive: $zip"
Get-FileHash -Algorithm SHA256 -LiteralPath $zip
