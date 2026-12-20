param(
    [int]$Port = 8000,

    [string]$Upstream = 'http://127.0.0.1:11434/v1',

    [int]$TimeoutSec = 5
)

$ErrorActionPreference = 'Continue'

$EdgeBase = "http://127.0.0.1:$Port"
$UpstreamBase = $Upstream.TrimEnd('/')
if ($UpstreamBase.EndsWith('/v1')) {
    $OllamaTagsUrl = $UpstreamBase.Substring(0, $UpstreamBase.Length - 3) + '/api/tags'
} else {
    $OllamaTagsUrl = $UpstreamBase + '/api/tags'
}

$Results = New-Object System.Collections.Generic.List[object]

function Test-HttpEndpoint {
    param(
        [string]$Name,
        [string]$Url
    )
    try {
        $resp = Invoke-WebRequest -Uri $Url -Method GET -TimeoutSec $TimeoutSec -UseBasicParsing -ErrorAction Stop
        $detail = "HTTP $($resp.StatusCode)"
        if ($resp.Content -and $resp.Content.Length -gt 0) {
            $snippet = ($resp.Content -replace '\s+', ' ').Trim()
            if ($snippet.Length -gt 70) { $snippet = $snippet.Substring(0, 70) + '...' }
            $detail = "$detail | $snippet"
        }
        $Results.Add([PSCustomObject]@{ Check = $Name; Status = 'OK'; Detail = $detail })
    } catch {
        $msg = $_.Exception.Message
        if ($_.Exception.Response) {
            $code = [int]$_.Exception.Response.StatusCode
            $msg = "HTTP $code"
        }
        $Results.Add([PSCustomObject]@{ Check = $Name; Status = 'FAIL'; Detail = $msg })
    }
}

Test-HttpEndpoint -Name 'Edge /health' -Url "$EdgeBase/health"
Test-HttpEndpoint -Name 'Edge /ready' -Url "$EdgeBase/ready"
Test-HttpEndpoint -Name 'Edge /v1/models' -Url "$EdgeBase/v1/models"
Test-HttpEndpoint -Name 'Ollama /api/tags (passive)' -Url $OllamaTagsUrl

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
