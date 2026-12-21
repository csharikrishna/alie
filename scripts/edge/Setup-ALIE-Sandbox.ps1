<#
.SYNOPSIS
    Create or remove a restricted non-admin Windows user sandbox for OpenCode Web.
.DESCRIPTION
    Creates a standard local user (default: alie-sandbox) and a dedicated workspace
    folder (default: C:\ALIE_Sandbox) granted Modify access ONLY to that user.
    Windows isolates other users' profiles (e.g. C:\Users\<you>) automatically.
    Requires an Administrator PowerShell window. Never hardcodes passwords and
    never adds the sandbox user to Administrators.
#>
[CmdletBinding()]
param(
    [string]$UserName = 'alie-sandbox',
    [string]$SandboxDir = 'C:\ALIE_Sandbox',
    [string]$OpenCodeProfile = '',
    [switch]$Remove
)

$ErrorActionPreference = 'Stop'

$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator
)
if (-not $isAdmin) {
    throw "Run this script from an Administrator PowerShell window (right-click PowerShell -> Run as administrator)."
}

if ($UserName -notmatch '^[A-Za-z0-9][A-Za-z0-9_-]{1,19}$') {
    throw "Invalid local username: '$UserName'. Use 2-20 alphanumeric, hyphen, or underscore characters."
}

if ($Remove) {
    $existing = Get-LocalUser -Name $UserName -ErrorAction SilentlyContinue
    if ($existing) {
        Remove-LocalUser -Name $UserName
        Write-Host "[OK] Removed local user '$UserName'. Sandbox folder '$SandboxDir' was preserved."
    } else {
        Write-Host "[INFO] Local user '$UserName' does not exist."
    }
    exit 0
}

# 1. Create standard (non-admin) local user if missing.
$user = Get-LocalUser -Name $UserName -ErrorAction SilentlyContinue
if (-not $user) {
    $pw = Read-Host "Enter password for sandbox user '$UserName'" -AsSecureString
    if ($pw.Length -eq 0) {
        throw "Password cannot be empty."
    }
    New-LocalUser -Name $UserName -Password $pw -Description "ALIE OpenCode restricted sandbox user" -AccountNeverExpires | Out-Null
    Add-LocalGroupMember -Group "Users" -Member $UserName
    Write-Host "[OK] Created standard user '$UserName' (member of Users only, NOT Administrators)."
} else {
    Write-Host "[INFO] Local user '$UserName' already exists."
}

# Safety check: verify sandbox user is NOT in Administrators.
$admins = Get-LocalGroupMember -Group "Administrators" -ErrorAction SilentlyContinue
if ($admins | Where-Object { $_.Name -like "*\$UserName" }) {
    throw "Safety abort: '$UserName' is a member of Administrators. Remove it before using as a sandbox."
}

# 2. Create dedicated sandbox directory and grant Modify access to the sandbox user.
New-Item -ItemType Directory -Force -Path $SandboxDir | Out-Null
& icacls.exe $SandboxDir /grant "${UserName}:(OI)(CI)M" /T | Out-Null
if ($LASTEXITCODE -ne 0) {
    throw "icacls failed for '$SandboxDir' (exit $LASTEXITCODE)."
}
Write-Host "[OK] Sandbox folder ready: $SandboxDir"

# 3. Optional: copy a non-secret OpenCode profile into the sandbox workspace.
if ($OpenCodeProfile) {
    if (-not (Test-Path -LiteralPath $OpenCodeProfile -PathType Leaf)) {
        throw "OpenCode profile not found: $OpenCodeProfile"
    }
    $dest = Join-Path $SandboxDir 'opencode.json'
    if (Test-Path -LiteralPath $dest) {
        Write-Host "[INFO] Existing $dest preserved (not overwritten)."
    } else {
        Copy-Item -LiteralPath $OpenCodeProfile -Destination $dest
        Write-Host "[OK] Copied non-secret profile to $dest"
    }
}

Write-Host ""
Write-Host "Next steps (run from a normal PowerShell window):"
Write-Host "  1. Keep Ollama (:11434) and ALIE Edge (:8000) running on your main account."
Write-Host "  2. Launch a restricted shell:  runas /user:$UserName `"powershell.exe`""
Write-Host "  3. Inside that shell:          Set-Location `"$SandboxDir`"; opencode web --hostname 127.0.0.1 --port 4096"
Write-Host "  4. Verify isolation:           Get-ChildItem `"$env:USERPROFILE\Documents`"  (should be Access Denied)"
