# Thin Windows client: only PowerShell, OpenCode and a generated JSON profile.
[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)] [string]$Profile,
    [string]$Workspace = (Get-Location).Path,
    [ValidateRange(1,65535)] [int]$Port = 4096,
    [string]$KeyFile = ''
)
$ErrorActionPreference = 'Stop'
$workspacePath = (Resolve-Path -LiteralPath $Workspace).Path
if (-not (Test-Path -LiteralPath $workspacePath -PathType Container)) { throw 'Workspace must be a directory.' }
$raw = Get-Content -LiteralPath $Profile -Raw
$profileData = $raw | ConvertFrom-Json
$opts = $profileData.provider.alie.options
if (@($profileData.enabled_providers).Count -ne 1 -or @($profileData.enabled_providers)[0] -ne 'alie' -or
    $opts.apiKey -cne '{env:ALIE_EDGE_API_KEY}' -or
    $opts.headers.'x-alie-project-id' -notmatch '^[A-Za-z0-9._-]{1,64}$') {
    throw 'Use the generated ALIE laptop profile with an environment key and project ID.'
}
if ($opts.baseURL -cmatch '^http://([0-9.]+):([0-9]{1,5})/v1$') {
    $hostIP = $Matches[1]
    $hostPort = [int]$Matches[2]
} else { throw 'Expected an explicit private IPv4 Edge endpoint.' }
$ip = $null
if (-not [System.Net.IPAddress]::TryParse($hostIP,[ref]$ip) -or $ip.ToString() -cne $hostIP -or $hostPort -lt 1 -or $hostPort -gt 65535) {
    throw 'Invalid literal IPv4 endpoint.'
}
$b = $ip.GetAddressBytes()
if ($b.Length -ne 4 -or -not ($b[0] -eq 10 -or ($b[0] -eq 172 -and $b[1] -ge 16 -and $b[1] -le 31) -or
    ($b[0] -eq 192 -and $b[1] -eq 168) -or ($b[0] -eq 100 -and $b[1] -ge 64 -and $b[1] -le 127))) {
    throw 'Public, loopback and wildcard endpoints are not permitted in the laptop profile.'
}
$opencode = (Get-Command opencode -ErrorAction Stop).Source
$envNames = @('ALIE_EDGE_API_KEY','OPENCODE_CONFIG_CONTENT','HTTP_PROXY','HTTPS_PROXY','ALL_PROXY','NO_PROXY')
$previous = @{}
foreach ($name in $envNames) { $previous[$name] = [Environment]::GetEnvironmentVariable($name,'Process') }
try {
    if (-not $env:ALIE_EDGE_API_KEY -and $KeyFile) {
        $secure = (Get-Content -LiteralPath $KeyFile -Raw).Trim() | ConvertTo-SecureString
        $env:ALIE_EDGE_API_KEY = [System.Net.NetworkCredential]::new('', $secure).Password
        $secure.Dispose()
    }
    if ([string]::IsNullOrWhiteSpace($env:ALIE_EDGE_API_KEY) -or $env:ALIE_EDGE_API_KEY -notmatch '^[!-~]+$') {
        throw 'Set ALIE_EDGE_API_KEY in this process or supply the local DPAPI-encrypted -KeyFile.'
    }
    # Direct readiness probe: never forward auth through proxies or redirects.
    Add-Type -AssemblyName System.Net.Http
    $handler = [System.Net.Http.HttpClientHandler]::new()
    $handler.UseProxy = $false
    $handler.AllowAutoRedirect = $false
    $http = [System.Net.Http.HttpClient]::new($handler)
    try {
        $http.Timeout = [TimeSpan]::FromSeconds(10)
        $http.DefaultRequestHeaders.Authorization = [System.Net.Http.Headers.AuthenticationHeaderValue]::new('Bearer',$env:ALIE_EDGE_API_KEY)
        [void]$http.DefaultRequestHeaders.TryAddWithoutValidation('x-alie-project-id',[string]$opts.headers.'x-alie-project-id')
        $response = $http.GetAsync("http://${hostIP}:${hostPort}/ready").GetAwaiter().GetResult()
        try {
            if (-not $response.IsSuccessStatusCode) { throw "ALIE host not ready (HTTP $([int]$response.StatusCode))." }
            $ready = $response.Content.ReadAsStringAsync().GetAwaiter().GetResult() | ConvertFrom-Json
            if ($ready.ready -ne $true) { throw 'ALIE host reported not ready.' }
        } finally { $response.Dispose() }
    } finally { $http.Dispose() }
    # Keep the agent's API connection on the private route. Process only.
    foreach ($name in @('HTTP_PROXY','HTTPS_PROXY','ALL_PROXY')) {
        [Environment]::SetEnvironmentVariable($name,$null,'Process')
    }
    $env:NO_PROXY = (@($previous['NO_PROXY'],'127.0.0.1','localhost',$hostIP) | Where-Object { $_ }) -join ','
    $env:OPENCODE_CONFIG_CONTENT = $raw
    Write-Host "ALIE host ready: $($opts.baseURL)"
    Write-Host "OpenCode Web: http://127.0.0.1:$Port (local tools, remote inference)"
    Push-Location -LiteralPath $workspacePath
    try {
        & $opencode web --hostname 127.0.0.1 --port $Port
        if ($LASTEXITCODE -ne 0) { throw "OpenCode exited ($LASTEXITCODE)." }
    } finally { Pop-Location }
} finally {
    foreach ($name in $envNames) { [Environment]::SetEnvironmentVariable($name,$previous[$name],'Process') }
}
