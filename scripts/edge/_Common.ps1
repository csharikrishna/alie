# Shared helpers for ALIE Edge PowerShell scripts (dot-source from scripts/edge/*.ps1).

function Get-AlieRepoRoot {
    param([string]$ScriptRoot = $PSScriptRoot)
    return (Resolve-Path (Join-Path $ScriptRoot '..\..')).Path
}

function Get-AlieDefaultStateDir {
    return (Join-Path $HOME '.alie\edge')
}

function Resolve-AliePython {
    param(
        [string]$RepoRoot,
        [string]$PythonExe = ''
    )
    if ($PythonExe -and (Test-Path -LiteralPath $PythonExe)) {
        return (Resolve-Path -LiteralPath $PythonExe).Path
    }
    if ($PythonExe) {
        $cmd = Get-Command $PythonExe -ErrorAction SilentlyContinue
        if ($cmd) { return $cmd.Source }
    }
    if ($RepoRoot) {
        $venvPy = Join-Path $RepoRoot '.venv\Scripts\python.exe'
        if (Test-Path -LiteralPath $venvPy) {
            return $venvPy
        }
    }
    $fallback = Get-Command python -ErrorAction SilentlyContinue
    if ($fallback) {
        return $fallback.Source
    }
    throw "Python executable not found. Run '.\scripts\edge\alie.ps1 install' or supply -PythonExe."
}

function Get-AlieTagsUrl {
    param([Parameter(Mandatory = $true)] [string]$Upstream)
    $base = $Upstream.Trim().TrimEnd('/')
    if ($base.EndsWith('/v1')) {
        return $base.Substring(0, $base.Length - 3) + '/api/tags'
    }
    return $base + '/api/tags'
}

function Read-AlieDpapiKey {
    param([Parameter(Mandatory = $true)] [string]$KeyFile)
    if (-not (Test-Path -LiteralPath $KeyFile)) {
        throw "DPAPI key file not found: $KeyFile"
    }
    $secure = (Get-Content -LiteralPath $KeyFile -Raw).Trim() | ConvertTo-SecureString
    try {
        $plain = [System.Net.NetworkCredential]::new('', $secure).Password
    } finally {
        $secure.Dispose()
    }
    if ([string]::IsNullOrWhiteSpace($plain) -or $plain -notmatch '^[!-~]+$') {
        throw 'Decrypted DPAPI key is empty or contains invalid characters.'
    }
    return $plain
}
