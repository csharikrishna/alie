[CmdletBinding()]
param(
    [string]$EdgeHost = '127.0.0.1',

    [int]$Port = 8000,

    [string]$Upstream = 'http://127.0.0.1:11434/v1',

    [string]$KeyFile = '',

    [string]$ProjectId = '',

    [int]$TimeoutSec = 5
)

$ErrorActionPreference = 'Continue'
. (Join-Path $PSScriptRoot '_Common.ps1')

$EdgeBase = "http://${EdgeHost}:$Port"
$OllamaTagsUrl = Get-AlieTagsUrl -Upstream $Upstream

$ApiKey = $env:ALIE_EDGE_API_KEY
if (-not $ApiKey -and $KeyFile) {
    try {
        $ApiKey = Read-AlieDpapiKey -KeyFile $KeyFile
    } catch {
        Write-Error "Failed to load -KeyFile: $($_.Exception.Message)"
        exit 1
    }
}

$Results = New-Object System.Collections.Generic.List[object]
$HasFailure = $false

function Test-HttpEndpoint {
    param(
        [string]$Name,
        [string]$Url,
        [bool]$UseAuth = $false
    )
    Add-Type -AssemblyName System.Net.Http
    $handler = [System.Net.Http.HttpClientHandler]::new()
    $handler.UseProxy = $false
    $handler.AllowAutoRedirect = $false
    $http = [System.Net.Http.HttpClient]::new($handler)
    try {
        $http.Timeout = [TimeSpan]::FromSeconds($TimeoutSec)
        if ($UseAuth -and $ApiKey) {
            $http.DefaultRequestHeaders.Authorization = [System.Net.Http.Headers.AuthenticationHeaderValue]::new('Bearer', $ApiKey)
        }
        if ($UseAuth -and $ProjectId) {
            [void]$http.DefaultRequestHeaders.TryAddWithoutValidation('x-alie-project-id', $ProjectId)
        }
        $resp = $http.GetAsync($Url).GetAwaiter().GetResult()
        try {
            $code = [int]$resp.StatusCode
            $body = $resp.Content.ReadAsStringAsync().GetAwaiter().GetResult()
            $detail = "HTTP $code"
            if ($body -and $body.Length -gt 0) {
                $snippet = ($body -replace '\s+', ' ').Trim()
                if ($snippet.Length -gt 70) { $snippet = $snippet.Substring(0, 70) + '...' }
                $detail = "$detail | $snippet"
            }
            if ($resp.IsSuccessStatusCode) {
                $Results.Add([PSCustomObject]@{ Check = $Name; Status = 'OK'; Detail = $detail })
            } else {
                $script:HasFailure = $true
                $Results.Add([PSCustomObject]@{ Check = $Name; Status = 'FAIL'; Detail = $detail })
            }
        } finally {
            $resp.Dispose()
        }
    } catch {
        $script:HasFailure = $true
        $Results.Add([PSCustomObject]@{ Check = $Name; Status = 'FAIL'; Detail = $_.Exception.Message })
    } finally {
        $http.Dispose()
    }
}

Test-HttpEndpoint -Name 'Edge /health' -Url "$EdgeBase/health" -UseAuth $true
Test-HttpEndpoint -Name 'Edge /ready' -Url "$EdgeBase/ready" -UseAuth $true
Test-HttpEndpoint -Name 'Edge /v1/models' -Url "$EdgeBase/v1/models" -UseAuth $true
Test-HttpEndpoint -Name 'Ollama /api/tags (passive)' -Url $OllamaTagsUrl -UseAuth $false

# GPU check (nvidia-smi)
if (Get-Command nvidia-smi -ErrorAction SilentlyContinue) {
    try {
        $gpuCsv = nvidia-smi --query-gpu=name,memory.used,memory.free,memory.total,temperature.gpu,utilization.gpu --format=csv,noheader 2>&1 | Select-Object -First 1
        $Results.Add([PSCustomObject]@{ Check = 'GPU (nvidia-smi)'; Status = 'OK'; Detail = "$gpuCsv".Trim() })
    } catch {
        $Results.Add([PSCustomObject]@{ Check = 'GPU (nvidia-smi)'; Status = 'WARN'; Detail = "$($_.Exception.Message)" })
    }
} else {
    $Results.Add([PSCustomObject]@{ Check = 'GPU (nvidia-smi)'; Status = 'WARN'; Detail = 'nvidia-smi not found' })
}

# Free RAM check
try {
    $os = Get-CimInstance Win32_OperatingSystem
    $freeGb = [math]::Round($os.FreePhysicalMemory / 1MB, 2)
    $totalGb = [math]::Round($os.TotalVisibleMemorySize / 1MB, 2)
    $freeCommitGb = [math]::Round($os.FreeVirtualMemory / 1MB, 2)
    $status = if ($freeGb -lt 2.0) { 'WARN' } else { 'OK' }
    $Results.Add([PSCustomObject]@{
        Check  = 'RAM / Commit'
        Status = $status
        Detail = "Free RAM: $freeGb / $totalGb GB | Free Commit: $freeCommitGb GB"
    })
} catch {
    $Results.Add([PSCustomObject]@{ Check = 'RAM / Commit'; Status = 'WARN'; Detail = "$($_.Exception.Message)" })
}

$Results | Format-Table -AutoSize
if ($HasFailure) {
    exit 1
}
exit 0
