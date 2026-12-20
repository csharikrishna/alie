# Optional source build for the candidate pins. Run only after reviewing upstream
# source/dependencies and installing supported MSVC, CUDA, CMake, Go, Node and GNU Make.
param([switch]$ReviewedUpstream, [ValidateSet("baseline","current")] [string]$RuntimeCandidate="baseline")
$ErrorActionPreference = 'Stop'
if (-not $ReviewedUpstream) { throw 'Explicit reviewed-upstream confirmation required.' }
Set-Location (Split-Path -Parent $PSScriptRoot)
$root = (Get-Location).Path
$py = Join-Path $root '.venv\Scripts\python.exe'
if ($RuntimeCandidate -eq 'current') { $sourceRoot = 'upstream-challenger'; $lock = 'config/upstream-challenger.lock.json' } else { $sourceRoot = 'upstream'; $lock = 'config/upstream.lock.json' }
& $py -m alie.cli acquire --root $sourceRoot --lock $lock --report "state/build-source-check-$RuntimeCandidate.json"
if ($LASTEXITCODE -ne 0) { throw 'Pinned source verification failed.' }
foreach ($cmd in @('cmake','nvcc','go','node','npm','make')) { Get-Command $cmd -ErrorAction Stop | Out-Null }
$build = Join-Path $root "state\build-llama-cuda-$RuntimeCandidate"
if (Test-Path $build) { throw 'Use a clean build directory.' }
# No unsupported features or patch merging: compile stock Ampere CUDA baseline.
& cmake -S (Join-Path $root "$sourceRoot\llama.cpp") -B $build -DGGML_CUDA=ON -DCMAKE_CUDA_ARCHITECTURES=86 -DLLAMA_BUILD_SERVER=ON -DLLAMA_BUILD_TESTS=ON
if ($LASTEXITCODE -ne 0) { throw 'CMake configuration failed.' }
& cmake --build $build --config Release --target llama-server llama-bench -j 2
if ($LASTEXITCODE -ne 0) { throw 'CUDA build failed.' }
Push-Location (Join-Path $root "$sourceRoot\llama-swap")
try {
    & make windows-amd64
    if ($LASTEXITCODE -ne 0) { throw 'llama-swap build failed.' }
} finally { Pop-Location }
Write-Host 'Build command finished. Review actual binary provenance, DLLs, native tests and hashes before generating a lab manifest. No inference has started.'
