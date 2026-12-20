param(
    [ValidateSet("16k-q8", "32k-q4", "8k-q8")]
    [string]$Profile = "16k-q8",
    [switch]$Foreground
)

$ErrorActionPreference = "Stop"
$OllamaExe = "C:\Users\cshar\AppData\Local\Programs\Ollama\ollama.exe"
if (-not (Test-Path $OllamaExe)) {
    throw "Ollama executable not found at $OllamaExe"
}

switch ($Profile) {
    "16k-q8" {
        $ctx = "16384"
        $kv = "q8_0"
        $fitTarget = "256"
        $desc = "Recommended balanced: 16K ctx, Q8_0 KV (272 MiB), 100% GPU (34/34), ~830 MiB free VRAM"
    }
    "32k-q4" {
        $ctx = "32768"
        $kv = "q4_0"
        $fitTarget = "128"
        $desc = "Max context: 32K ctx, Q4_0 KV (288 MiB), 100% GPU (34/34), ~734 MiB free VRAM (slower cold prefill)"
    }
    "8k-q8" {
        $ctx = "8192"
        $kv = "q8_0"
        $fitTarget = "256"
        $desc = "Fastest/safest headroom: 8K ctx, Q8_0 KV (136 MiB), 100% GPU (34/34), ~1005 MiB free VRAM"
    }
}

# Stop only Ollama processes (never touch unrelated llama-server processes)
Stop-Process -Name "ollama app", "ollama" -Force -ErrorAction SilentlyContinue
Start-Sleep -Seconds 1

$env:OLLAMA_HOST = "127.0.0.1:11434"
$env:OLLAMA_NUM_PARALLEL = "1"
$env:OLLAMA_MAX_LOADED_MODELS = "1"
$env:OLLAMA_MAX_QUEUE = "8"
$env:OLLAMA_FLASH_ATTENTION = "1"
$env:OLLAMA_KV_CACHE_TYPE = $kv
$env:OLLAMA_CONTEXT_LENGTH = $ctx
$env:OLLAMA_KEEP_ALIVE = "15m"
$env:OLLAMA_NO_CLOUD = "1"
$env:LLAMA_ARG_FIT = "on"
$env:LLAMA_ARG_FIT_TARGET = $fitTarget

Write-Host "Starting Ollama with profile '$Profile': $desc" -ForegroundColor Cyan
Write-Host "  OLLAMA_HOST=$env:OLLAMA_HOST | CTX=$ctx | KV=$kv | FA=1 | PARALLEL=1 | FIT_TARGET=$fitTarget"

if ($Foreground) {
    & $OllamaExe serve
    exit $LASTEXITCODE
}

$logDir = Join-Path $PSScriptRoot "logs"
New-Item -ItemType Directory -Force -Path $logDir | Out-Null
$stdoutLog = Join-Path $logDir "ollama-$Profile.out.log"
$stderrLog = Join-Path $logDir "ollama-$Profile.err.log"

$proc = Start-Process -FilePath $OllamaExe -ArgumentList "serve" `
    -WindowStyle Hidden -PassThru `
    -RedirectStandardOutput $stdoutLog `
    -RedirectStandardError $stderrLog

$ready = $false
for ($i = 0; $i -lt 40; $i++) {
    Start-Sleep -Milliseconds 500
    try {
        $ver = Invoke-RestMethod -Uri "http://127.0.0.1:11434/api/version" -TimeoutSec 2
        Write-Host "Ollama ready: v$($ver.version) (PID $($proc.Id)) bound to http://127.0.0.1:11434" -ForegroundColor Green
        $ready = $true
        break
    } catch {}
}

if (-not $ready) {
    Write-Warning "Ollama did not respond within 20s. Check $stderrLog"
    exit 1
}
