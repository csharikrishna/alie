[CmdletBinding()]
param([string]$Work=(Join-Path $env:LOCALAPPDATA 'ALIE\v0.10'),
      [string]$Peaks,[string]$ReviewedProfile,[string]$WorkerSettings,
      [ValidateSet(1024,2048,4096,8192,16384,32768)][int]$Context=8192,
      [switch]$ReviewedBudgets,
      [ValidateSet('none','zcode')][string]$ClientCompat='none',
      [switch]$EnableWebRag,
      [switch]$ReuseClientKey,
      [ValidateSet('none','qwen4-iq4xs','qwen4-iq3xxs','ornith35-q4km')][string]$Architect='none',
      [string]$ArchitectPeaks,[string]$ArchitectSettings,[switch]$ReviewedSingleModelTrials)
$ErrorActionPreference='Stop'
if ($Architect -ne 'none' -and $ClientCompat -ne 'none') { throw 'Client compatibility is currently worker-only.' }
if (-not $ReviewedBudgets) { throw 'Supply reviewed, positive incremental resource budgets. See docs/INSTALL.md.' }
if ([bool]$Peaks -eq [bool]$ReviewedProfile) { throw 'Choose exactly one of -Peaks or -ReviewedProfile.' }
if ($Architect -ne 'none' -and ($ReviewedProfile -or $WorkerSettings)) { throw 'Reviewed worker settings/profile startup is worker-only.' }
$Work=$ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Work)
function Assert-PrivatePath([string]$Path) {
    $current=[IO.Path]::GetFullPath($Path)
    while ($current) {
        $item=Get-Item -LiteralPath $current -Force -ErrorAction SilentlyContinue
        if ($item -and ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) { throw 'ALIE startup path contains a reparse point.' }
        $parent=[IO.Path]::GetDirectoryName($current)
        if (-not $parent -or $parent -eq $current) { break }
        $current=$parent
    }
}
Assert-PrivatePath (Join-Path $Work 'bootstrap.lock')
foreach ($name in @('Peaks','ReviewedProfile','WorkerSettings','ArchitectPeaks','ArchitectSettings')) {
    $value=Get-Variable -Name $name -ValueOnly
    if ($value) {
        $value=$ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($value)
        Assert-PrivatePath $value
        Set-Variable -Name $name -Value $value
    }
}
if ($Architect -ne 'none') {
    if (-not $ArchitectPeaks -or -not $ArchitectSettings -or -not $ReviewedSingleModelTrials) { throw 'Dual lab requires separately qualified single-model trials, settings and budgets.' }
} elseif ($ArchitectPeaks -or $ArchitectSettings -or $ReviewedSingleModelTrials) { throw 'Architect arguments require -Architect.' }
$py=Join-Path $Work 'venv\Scripts\python.exe'
Assert-PrivatePath $py
if (-not (Test-Path $py)) { throw 'Run Setup-ALIE.ps1 first.' }
$cuda=[Environment]::GetEnvironmentVariable('CUDA_PATH','Machine')
if ($cuda) { $env:Path += ';'+(Join-Path $cuda 'bin') }
$bootstrap = [IO.File]::Open((Join-Path $Work 'bootstrap.lock'),[IO.FileMode]::OpenOrCreate,[IO.FileAccess]::ReadWrite,[IO.FileShare]::None)
Push-Location (Split-Path -Parent $PSScriptRoot)
try {
    if ($Architect -eq 'none') {
        $argv=@('-m','alie.cli','start','--work',$Work,'--reviewed-budgets')
        if ($ReviewedProfile) { $argv+=@('--profile',$ReviewedProfile) } else { $argv+=@('--peaks',$Peaks); if ($PSBoundParameters.ContainsKey('Context')) { $argv+=@('--context',"$Context") } }
        if ($WorkerSettings) { $argv+=@('--worker-settings',$WorkerSettings) }
        if ($ClientCompat -eq 'zcode') { $argv+=@('--client-compat','zcode') }
        if ($EnableWebRag) { $argv+=@('--enable-web-rag') }
        if ($ReuseClientKey) { $argv+=@('--reuse-client-key') }
        & $py @argv
    } else {
        & $py -m alie.install start-dual --work $Work --peaks $Peaks --context $Context --architect $Architect --architect-peaks $ArchitectPeaks --architect-settings $ArchitectSettings --reviewed-budgets --reviewed-single-model-trials
    }
    if ($LASTEXITCODE -ne 0) { throw 'ALIE lab stopped or failed. Inspect the new trial directory; do not bypass quarantine.' }
} finally { Pop-Location; $bootstrap.Dispose() }
