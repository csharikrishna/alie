# Unified PowerShell wrapper for ALIE Edge CLI.
# Pure-PowerShell fast path for `start client` so thin laptops need no Python.
[CmdletBinding(PositionalBinding = $false)]
param(
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$CliArgs = @()
)

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot '_Common.ps1')

$RepoRoot = Get-AlieRepoRoot -ScriptRoot $PSScriptRoot

# Pure-PowerShell thin-client path (no Python required on laptop)
if ($CliArgs.Count -ge 2 -and $CliArgs[0] -eq 'start' -and $CliArgs[1] -eq 'client') {
    $clientParams = @{}
    $i = 2
    while ($i -lt $CliArgs.Count) {
        $arg = $CliArgs[$i]
        switch ($arg) {
            '--profile'   { if ($i + 1 -ge $CliArgs.Count) { throw '--profile requires a value' }; $clientParams['Profile']   = $CliArgs[$i + 1]; $i += 2 }
            '-Profile'    { if ($i + 1 -ge $CliArgs.Count) { throw '-Profile requires a value' };  $clientParams['Profile']   = $CliArgs[$i + 1]; $i += 2 }
            '--workspace' { if ($i + 1 -ge $CliArgs.Count) { throw '--workspace requires a value' }; $clientParams['Workspace'] = $CliArgs[$i + 1]; $i += 2 }
            '-Workspace'  { if ($i + 1 -ge $CliArgs.Count) { throw '-Workspace requires a value' };  $clientParams['Workspace'] = $CliArgs[$i + 1]; $i += 2 }
            '--port'      { if ($i + 1 -ge $CliArgs.Count) { throw '--port requires a value' };    $clientParams['Port']      = [int]$CliArgs[$i + 1]; $i += 2 }
            '-Port'       { if ($i + 1 -ge $CliArgs.Count) { throw '-Port requires a value' };     $clientParams['Port']      = [int]$CliArgs[$i + 1]; $i += 2 }
            '--key-file'  { if ($i + 1 -ge $CliArgs.Count) { throw '--key-file requires a value' }; $clientParams['KeyFile']  = $CliArgs[$i + 1]; $i += 2 }
            '-KeyFile'    { if ($i + 1 -ge $CliArgs.Count) { throw '-KeyFile requires a value' };   $clientParams['KeyFile']  = $CliArgs[$i + 1]; $i += 2 }
            default       { throw "Unknown 'start client' argument: $arg" }
        }
    }
    if (-not $clientParams.ContainsKey('Profile')) {
        throw "Usage: alie.ps1 start client --profile <opencode.laptop-remote.json> [--workspace <dir>] [--port 4096] [--key-file <file>]"
    }
    $laptopScript = Join-Path $PSScriptRoot 'Start-OpenCode-Laptop.ps1'
    & $laptopScript @clientParams
    exit $LASTEXITCODE
}

$PythonExe = Resolve-AliePython -RepoRoot $RepoRoot
Push-Location $RepoRoot
try {
    & $PythonExe -m alie.edge.cli @CliArgs
    exit $LASTEXITCODE
} finally {
    Pop-Location
}
