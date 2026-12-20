param(
    [ValidateSet("16k-q8", "32k-q4", "8k-q8")]
    [string]$Profile = "16k-q8",
    [switch]$Rollback
)

$ErrorActionPreference = "Stop"

$Vars = @(
    "OLLAMA_HOST",
    "OLLAMA_NUM_PARALLEL",
    "OLLAMA_MAX_LOADED_MODELS",
    "OLLAMA_MAX_QUEUE",
    "OLLAMA_FLASH_ATTENTION",
    "OLLAMA_KV_CACHE_TYPE",
    "OLLAMA_CONTEXT_LENGTH",
    "OLLAMA_KEEP_ALIVE",
    "OLLAMA_NO_CLOUD",
    "LLAMA_ARG_FIT",
    "LLAMA_ARG_FIT_TARGET"
)

if ($Rollback) {
    foreach ($k in $Vars) {
        [Environment]::SetEnvironmentVariable($k, $null, "User")
    }
    Write-Host "Cleared persistent User-scope Ollama/llama.cpp env vars." -ForegroundColor Yellow
    exit 0
}

switch ($Profile) {
    "16k-q8" { $ctx = "16384"; $kv = "q8_0"; $fit = "256" }
    "32k-q4" { $ctx = "32768"; $kv = "q4_0"; $fit = "128" }
    "8k-q8"  { $ctx = "8192";  $kv = "q8_0"; $fit = "256" }
}

$Settings = [ordered]@{
    OLLAMA_HOST              = "127.0.0.1:11434"
    OLLAMA_NUM_PARALLEL      = "1"
    OLLAMA_MAX_LOADED_MODELS = "1"
    OLLAMA_MAX_QUEUE         = "8"
    OLLAMA_FLASH_ATTENTION   = "1"
    OLLAMA_KV_CACHE_TYPE     = $kv
    OLLAMA_CONTEXT_LENGTH    = $ctx
    OLLAMA_KEEP_ALIVE        = "15m"
    OLLAMA_NO_CLOUD          = "1"
    LLAMA_ARG_FIT            = "on"
    LLAMA_ARG_FIT_TARGET     = $fit
}

foreach ($kvp in $Settings.GetEnumerator()) {
    [Environment]::SetEnvironmentVariable($kvp.Key, $kvp.Value, "User")
    Write-Host "Set User env: $($kvp.Key)=$($kvp.Value)" -ForegroundColor Green
}

Write-Host "`nPersistent config applied for profile '$Profile'. Restart Ollama (or run start-ollama-salieri.ps1) to apply." -ForegroundColor Cyan
