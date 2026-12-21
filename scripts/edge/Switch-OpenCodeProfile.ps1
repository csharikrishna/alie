[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [ValidateSet('A', 'B', 'C', 'D')]
    [string]$Profile,

    [string]$Workspace = (Get-Location).Path,

    [switch]$DryRun = $false
)

$ErrorActionPreference = 'Stop'

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$ProfileDir = Join-Path $RepoRoot 'config\opencode_profiles'

$ProfileMap = @{
    'A' = 'opencode.profile-a-direct-online.json'
    'B' = 'opencode.profile-b-direct-offline.json'
    'C' = 'opencode.profile-c-edge-online.json'
    'D' = 'opencode.profile-d-edge-offline.json'
}

$SourceFile = Join-Path $ProfileDir $ProfileMap[$Profile.ToUpperInvariant()]
if (-not (Test-Path $SourceFile)) {
    throw "Profile config not found: $SourceFile"
}

if (-not (Test-Path $Workspace)) {
    throw "Workspace directory not found: $Workspace"
}

$TargetFile = Join-Path $Workspace 'opencode.json'
$BackupFile = Join-Path $Workspace 'opencode.json.bak'

# Validate JSON parses cleanly before making any change
$null = Get-Content -Path $SourceFile -Raw | ConvertFrom-Json

Write-Host "Profile : $Profile ($($ProfileMap[$Profile.ToUpperInvariant()]))"
Write-Host "Source  : $SourceFile"
Write-Host "Target  : $TargetFile"
Write-Host "Backup  : $BackupFile"

if ($DryRun) {
    Write-Host "[DryRun] Validated JSON. No files were copied or modified."
    exit 0
}

if (Test-Path $TargetFile) {
    Copy-Item -Path $TargetFile -Destination $BackupFile -Force
    Write-Host "Backed up existing opencode.json -> $BackupFile"
} else {
    Write-Host "No existing opencode.json found in workspace; skipping backup."
}

Copy-Item -Path $SourceFile -Destination $TargetFile -Force
Write-Host "Activated Profile $Profile at $TargetFile"
