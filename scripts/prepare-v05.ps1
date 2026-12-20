# Install tool dependencies, run regression suite and acquire candidate source pins.
# No model downloads, untrusted code execution or GPU workload.
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path -Parent $PSScriptRoot)
if (-not (Test-Path .venv\Scripts\python.exe)) { python -m venv .venv; if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE } }
$py = Join-Path $PWD '.venv\Scripts\python.exe'
& $py -m pip install -e '.[test,windows,download]'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $py -m pytest -q
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $py -m alie.cli doctor
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $py -m alie.cli acquire --fetch
exit $LASTEXITCODE
