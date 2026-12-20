param(
    [string]$Model = "qwen3.5-4b-salieri:q4_k_m",
    [int]$NumCtx = 16384,
    [switch]$Full
)

$ErrorActionPreference = "Stop"
$HostUrl = "http://127.0.0.1:11434"

Write-Host "Checking Ollama server at $HostUrl ..." -ForegroundColor Cyan
$ver = Invoke-RestMethod -Uri "$HostUrl/api/version" -TimeoutSec 5
Write-Host "  Ollama version: $($ver.version)" -ForegroundColor Green

# Quick GPU residency + sampling warmup
$body = @{
    model = $Model
    messages = @(@{ role = "user"; content = "Reply with only: OK" })
    stream = $false
    think = $false
    keep_alive = "15m"
    options = @{
        num_ctx = $NumCtx
        num_predict = 16
        temperature = 0.6
        top_p = 0.95
        top_k = 20
    }
} | ConvertTo-Json -Depth 6

$res = Invoke-RestMethod -Uri "$HostUrl/api/chat" -Method Post -ContentType "application/json" -Body $body -TimeoutSec 120
Write-Host "  Warmup reply: $($res.message.content.Trim())"

$ps = Invoke-RestMethod -Uri "$HostUrl/api/ps" -TimeoutSec 5
$entry = $ps.models | Where-Object { $_.name -eq $Model -or $_.model -eq $Model } | Select-Object -First 1
if (-not $entry) {
    throw "Model $Model not found in /api/ps after warmup"
}
$pct = if ($entry.size -gt 0) { [math]::Round(100.0 * $entry.size_vram / $entry.size, 2) } else { 0 }
$sizeMiB = [math]::Round($entry.size / 1MB, 1)
$vramMiB = [math]::Round($entry.size_vram / 1MB, 1)
Write-Host "  Residency: $pct% GPU ($vramMiB / $sizeMiB MiB) | context_length=$($entry.context_length)" -ForegroundColor $(if ($pct -ge 99.9) { "Green" } else { "Yellow" })

nvidia-smi --query-gpu=name,memory.used,memory.free,temperature.gpu --format=csv

if ($Full) {
    $out = Join-Path $PSScriptRoot ("results\manual_suite_{0}.json" -f (Get-Date -Format "yyyyMMdd_HHmmss"))
    Write-Host "`nRunning full automated sandbox suite -> $out" -ForegroundColor Cyan
    python -u (Join-Path $PSScriptRoot "test_coding_suite.py") --model $Model --num-ctx $NumCtx --output $out
} else {
    Write-Host "`nQuick check passed. Run with -Full for the 6-test coding/debugging/tool-calling sandbox suite." -ForegroundColor Cyan
}
