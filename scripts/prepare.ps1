# M0 acquisition only: no server start, no GPU workload, no unverified binaries.
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path -Parent $PSScriptRoot)
if (-not (Test-Path .venv\Scripts\python.exe)) { python -m venv .venv; if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE } }
$py = Join-Path $PWD '.venv\Scripts\python.exe'
& $py -m pip install -e '.[test]'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $py -m pytest -q
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $py -m alie.cli doctor
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $py -m alie.cli acquire --fetch
exit $LASTEXITCODE
