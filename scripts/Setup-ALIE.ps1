# Native Windows x64. Installs a local lab, never silently starts inference.
[CmdletBinding()]
param(
    [string]$Work = (Join-Path $env:LOCALAPPDATA 'ALIE\v0.40'),
    [ValidateSet('UltraLight','Balanced','Performance','CPUOnly','Custom')][string]$Profile = 'Custom',
    [ValidateSet('worker','qwen-coder-1.5b')][string]$WorkerModel='worker',
    [ValidateSet('none','qwen4-iq4xs','qwen4-iq3xxs','ornith35-q4km')][string]$Architect = 'none',
    [ValidateRange(1,4)][int]$Jobs = 2,
    [string]$SourceArchive, [string]$Supplement,
    [string]$NativeBundle, [string]$NativeBundleDigest,
    [switch]$InstallToolchains, [switch]$ReviewedUpstream, [switch]$Offline, [switch]$CPUOnly,
    [switch]$StartLab, [string]$Peaks, [switch]$ReviewedBudgets,
    [switch]$Calibrate, [string]$CalibrationOut,
    [switch]$ConfigureZCode, [ValidateRange(1024,65535)][int]$ZCodePort=8090,
    [ValidateSet('auto','compat_4','expanded')][string]$ZCodeToolMode='auto',
    [switch]$Knowledge, [switch]$KnowledgeWeb, [switch]$KnowledgeSemantic, [switch]$KnowledgeDocuments,
    [string]$EmbeddingRevision, [string]$RerankerRevision,
    [string]$McpWheel, [string]$McpWheelSha256
)
$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
if ($env:OS -ne 'Windows_NT' -or -not [Environment]::Is64BitOperatingSystem) { throw 'Use native Windows x64, not WSL.' }
if (-not $ReviewedUpstream) { throw 'Review bundled upstream sources/licenses and docs/INSTALL.md; then supply -ReviewedUpstream.' }
if ([bool]$NativeBundle -ne [bool]$NativeBundleDigest -or ($NativeBundleDigest -and $NativeBundleDigest -cnotmatch '^[a-f0-9]{64}$')) { throw 'Supply the reviewed native bundle directory and independently trusted digest.' }
if ($NativeBundle) { $NativeBundle=$ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($NativeBundle) }
if ([bool]$SourceArchive -ne [bool]$Supplement) { throw 'Pass both original ZIP paths, or neither (bundled core).'}
if ($Offline -and ($InstallToolchains -or $Knowledge)) { throw 'Offline setup requires a prepared inference environment; optional acquisition is not permitted.' }
if ($Profile -eq 'CPUOnly') { $CPUOnly = $true }
if ($Profile -in @('UltraLight','CPUOnly') -and -not $PSBoundParameters.ContainsKey('WorkerModel')) { $WorkerModel = 'qwen-coder-1.5b' }
if ($CPUOnly) { throw 'CPU-only managed deployment is not implemented; no changes made. Use a reviewed GPU profile.' }
if ($Calibrate -and (-not $Peaks -or -not $ReviewedBudgets)) { throw 'Measured calibration requires -Peaks and -ReviewedBudgets.' }
if ($StartLab -and (-not $Peaks -or -not $ReviewedBudgets)) { throw 'Automatic lab start requires -Peaks and -ReviewedBudgets.' }
if (($KnowledgeWeb -or $KnowledgeSemantic -or $KnowledgeDocuments -or $EmbeddingRevision -or $RerankerRevision -or $McpWheel -or $McpWheelSha256) -and -not $Knowledge) { throw 'Knowledge options require -Knowledge.' }
if (($EmbeddingRevision -or $RerankerRevision) -and -not $KnowledgeSemantic) { throw 'Reviewed model revisions require -KnowledgeSemantic.' }
foreach ($rev in @($EmbeddingRevision,$RerankerRevision)) { if ($rev -and $rev -cnotmatch '^[a-f0-9]{40}$') { throw 'Use an exact reviewed 40-character model commit.' } }
if ([bool]$McpWheel -ne [bool]$McpWheelSha256) { throw 'Supply both reviewed MCP wheel path and SHA-256.' }
if ($McpWheel) { $McpWheel=(Resolve-Path $McpWheel).Path }
if ($Peaks) { $Peaks=(Resolve-Path $Peaks).Path }
if ($SourceArchive) { $SourceArchive=(Resolve-Path $SourceArchive).Path; $Supplement=(Resolve-Path $Supplement).Path }
$Work = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Work)
function Run-Checked([string]$Exe, [string[]]$Argv) {
    & $Exe @Argv
    if ($LASTEXITCODE -ne 0) { throw "$Exe failed with exit $LASTEXITCODE. See console and installation receipts." }
}
function Refresh-ToolPath {
    # Preserve developer-shell paths and append newly installed machine/user paths.
    $extra = @([Environment]::GetEnvironmentVariable('Path','Machine'),[Environment]::GetEnvironmentVariable('Path','User'),"$env:ProgramFiles\CMake\bin","$env:ProgramFiles\Go\bin","$env:LOCALAPPDATA\Programs\Python\Python312", "$env:LOCALAPPDATA\Programs\Python\Launcher")
    foreach ($entry in [Environment]::GetEnvironmentVariables('Machine').GetEnumerator()) {
        if ($entry.Key -like 'CUDA_PATH*' -and $entry.Value) { [Environment]::SetEnvironmentVariable($entry.Key, $entry.Value, 'Process') }
    }
    $cuda = [Environment]::GetEnvironmentVariable('CUDA_PATH','Machine')
    if ($cuda -and (Test-Path (Join-Path $cuda 'bin\nvcc.exe'))) { $env:CUDA_PATH=$cuda; $extra+= (Join-Path $cuda 'bin') }
    $env:Path = (($env:Path -split ';') + (($extra -join ';') -split ';') | Where-Object { $_ } | Select-Object -Unique) -join ';'
}
function Install-Package([string]$Id,[string[]]$Extra=@()) {
    if (-not $InstallToolchains) { throw "Missing $Id. Re-run with -InstallToolchains, or install the official package yourself." }
    if (-not (Get-Command winget.exe -ErrorAction SilentlyContinue)) { throw 'WinGet/App Installer is required for automated toolchain installation.' }
    Write-Host "Installing $Id using WinGet. Vendor elevation/restart may be required."
    Run-Checked 'winget.exe' (@('install','--exact','--id',$Id,'--source','winget','--accept-package-agreements','--accept-source-agreements','--disable-interactivity')+$Extra)
    Refresh-ToolPath
}
function Find-Python {
    if (Get-Command py.exe -ErrorAction SilentlyContinue) {
        $p = & py.exe -3.12 -c "import sys,struct; assert struct.calcsize('P')==8; print(sys.executable)" 2>$null
        if ($LASTEXITCODE -eq 0) { return ($p | Select-Object -Last 1) }
    }
    if (Get-Command python.exe -ErrorAction SilentlyContinue) {
        $p = & python.exe -c "import sys,struct; assert sys.version_info[:2]==(3,12) and struct.calcsize('P')==8; print(sys.executable)" 2>$null
        if ($LASTEXITCODE -eq 0) { return ($p | Select-Object -Last 1) }
    }
    return $null
}
function Find-VS {
    $vswhere = Join-Path ${env:ProgramFiles(x86)} 'Microsoft Visual Studio\Installer\vswhere.exe'
    if (Test-Path $vswhere) {
        $v = & $vswhere -latest -products '*' -version '[17.0,18.0)' -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
        if ($LASTEXITCODE -eq 0 -and $v) { return ($v | Select-Object -Last 1) }
    }
    return $null
}
function Go-Ready {
    if (-not (Get-Command go.exe -ErrorAction SilentlyContinue)) { return $false }
    $env:GOTOOLCHAIN='local'
    $v = & go.exe version
    if ($LASTEXITCODE -ne 0 -or $v -notmatch 'go(\d+\.\d+\.\d+)\s') { return $false }
    return ([version]$Matches[1] -ge [version]'1.27.3')
}
# Static path checks before creating any setup files. Private operator-owned
# installation roots are required; this is not protection against concurrent hostile writers.
function Assert-NoReparse([string]$Path) {
    $current=[IO.Path]::GetFullPath($Path)
    while ($current) {
        $item=Get-Item -LiteralPath $current -Force -ErrorAction SilentlyContinue
        if ($item -and ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) { throw 'ALIE setup path contains a reparse point.' }
        $parent=[IO.Path]::GetDirectoryName($current)
        if (-not $parent -or $parent -eq $current) { break }
        $current=$parent
    }
}
foreach ($name in @('bootstrap.lock','setup.lock','bootstrap.pending','install.json','venv\Scripts\python.exe','python-installed.txt')) { Assert-NoReparse (Join-Path $Work $name) }
if ($Offline -and -not (Test-Path -LiteralPath (Join-Path $Work 'venv\Scripts\python.exe') -PathType Leaf)) { throw 'Offline setup needs an existing reviewed Python environment. No files changed.' }
New-Item -ItemType Directory -Path $Work -Force | Out-Null
$bootstrap = [IO.File]::Open((Join-Path $Work 'bootstrap.lock'),[IO.FileMode]::OpenOrCreate,[IO.FileAccess]::ReadWrite,[IO.FileShare]::None)
$setupGuard=$null
Push-Location $repo
try {
    # Hold the Python setup lock during environment modification; hand off under the durable marker.
    $setupGuard=[IO.File]::Open((Join-Path $Work 'setup.lock'),[IO.FileMode]::OpenOrCreate,[IO.FileAccess]::ReadWrite,[IO.FileShare]::None)
    # Invalidate earlier launch receipts before modifying the shared toolchain/venv.
    $pending = Join-Path $Work 'bootstrap.pending'
    if (-not (Test-Path -LiteralPath $pending)) {
        $marker=[IO.File]::Open($pending,[IO.FileMode]::CreateNew,[IO.FileAccess]::Write,[IO.FileShare]::None)
        try { $bytes=[Text.Encoding]::UTF8.GetBytes('setup incomplete'); $marker.Write($bytes,0,$bytes.Length); $marker.Flush($true) } finally { $marker.Dispose() }
    } elseif (-not (Test-Path -LiteralPath $pending -PathType Leaf)) { throw 'Invalid bootstrap marker.' }
    Refresh-ToolPath
    if ($Offline) {
        $py=Join-Path $Work 'venv\Scripts\python.exe'
        Run-Checked $py @('-c',"import sys,struct; assert sys.version_info[:2]==(3,12) and struct.calcsize('P')==8")
        Run-Checked $py @('-m','pip','check')
        Run-Checked $py @('-m','alie.test_runner')
    } else {
    if (-not $CPUOnly) {
        if (-not (Get-Command nvidia-smi.exe -ErrorAction SilentlyContinue)) { throw 'Install the official NVIDIA display driver first, or use -CPUOnly / -Profile CPUOnly. ALIE does not replace GPU drivers automatically.' }
        Run-Checked 'nvidia-smi.exe' @('--query-gpu=name,memory.total,driver_version','--format=csv')
    }
    $python=Find-Python
    if (-not $python) { Install-Package 'Python.Python.3.12'; $python=Find-Python }
    if (-not $python) { throw 'Python 3.12 x64 unavailable; open a fresh terminal and rerun.' }
    if ($Knowledge -and -not (Get-Command git.exe -ErrorAction SilentlyContinue)) { Install-Package 'Git.Git' }
    if (-not $NativeBundle) {
    if (-not (Get-Command cmake.exe -ErrorAction SilentlyContinue)) { Install-Package 'Kitware.CMake' }
    if (-not (Go-Ready)) { Install-Package 'GoLang.Go' @('--version','1.27.3') }
    if (-not (Go-Ready)) { throw 'Go >=1.27.3 not on PATH; open a fresh terminal or fix the older Go path.' }
    $vs=Find-VS
    if (-not $vs) { Install-Package 'Microsoft.VisualStudio.2022.BuildTools' @('--override','--passive --wait --norestart --add Microsoft.VisualStudio.Workload.VCTools --includeRecommended'); $vs=Find-VS }
    if (-not $vs) { throw 'VS 2022 C++ x64 build workload missing. Modify the existing installation using Visual Studio Installer and rerun.' }
    if (-not $CPUOnly) {
        if (-not (Get-Command nvcc.exe -ErrorAction SilentlyContinue)) {
            Write-Warning 'The official CUDA Toolkit installer may request elevation and offer driver components. Review vendor prompts.'
            Install-Package 'Nvidia.CUDA'
        }
        if (-not (Get-Command nvcc.exe -ErrorAction SilentlyContinue)) { throw 'CUDA nvcc missing; restart terminal after Toolkit installation.' }
    }
    $env:CMAKE_GENERATOR='Visual Studio 17 2022'
    $env:CMAKE_GENERATOR_INSTANCE=$vs
    }
    # No machine-wide environment changes; install project dependencies in its own venv.
    $venv=Join-Path $Work 'venv'; $py=Join-Path $venv 'Scripts\python.exe'
    if (-not (Test-Path $py)) { Run-Checked $python @('-m','venv',$venv) }
    Run-Checked $py @('-c',"import sys,struct; assert sys.version_info[:2]==(3,12) and struct.calcsize('P')==8")
    Run-Checked $py @('-m','pip','--isolated','install','--disable-pip-version-check','--index-url','https://pypi.org/simple','--only-binary=:all:','-c',(Join-Path $repo 'config\python-constraints.txt'),'setuptools==82.0.1','wheel')
    Run-Checked $py @('-m','pip','--isolated','install','--disable-pip-version-check','--index-url','https://pypi.org/simple','--only-binary=:all:','--no-build-isolation','-c',(Join-Path $repo 'config\python-constraints.txt'),'.[test,windows,download]')
    Run-Checked $py @('-m','pip','check')
    Run-Checked $py @('-c',"import sys,subprocess; from pathlib import Path; from alie.common import atomic_write; atomic_write(Path(sys.argv[1]),subprocess.check_output([sys.executable,'-m','pip','freeze']))",(Join-Path $Work 'python-installed.txt'))
    # Tests never start production inference. Windows-only containment tests must pass here.
    Run-Checked $py @('-m','alie.test_runner')
    }
    $setupGuard.Dispose(); $setupGuard=$null
    $argv=@('-m','alie.install','setup','--repo',$repo,'--work',$Work,'--jobs',"$Jobs",'--reviewed-upstream','--bootstrap-managed')
    if ($Offline) { $argv+=@('--offline') }
    if ($WorkerModel -ne 'worker') { $argv+=@('--worker-model',$WorkerModel) }
    if ($Architect -ne 'none') { $argv+=@('--architect',$Architect) }
    if ($NativeBundle) { $argv+=@('--native-bundle',$NativeBundle,'--native-bundle-digest',$NativeBundleDigest) }
    if ($SourceArchive) { $argv+=@('--archive',$SourceArchive,'--supplement',$Supplement) }
    Run-Checked $py $argv
    # Core inference is independently usable; knowledge uses a separate venv.
    Remove-Item -LiteralPath $pending -ErrorAction Stop
    if ($Knowledge) {
        $knowledgeArgs=@{Work=(Join-Path $Work 'knowledge-lab');ReviewedDependencies=$true;Python=$python;Web=$KnowledgeWeb;Semantic=$KnowledgeSemantic;Documents=$KnowledgeDocuments;EmbeddingRevision=$EmbeddingRevision;RerankerRevision=$RerankerRevision}
        if ($McpWheel) { $knowledgeArgs.McpWheel=$McpWheel; $knowledgeArgs.McpWheelSha256=$McpWheelSha256 }
        & (Join-Path $repo 'scripts\Setup-Knowledge.ps1') @knowledgeArgs
    }
    Write-Host "Installation receipt: $Work\install.json"
    Write-Host 'Installation is not GPU qualification. Read docs/V040_USER_GUIDE.md and docs/INSTALL.md for the isolated worker launch and physical acceptance.'
    if ($ConfigureZCode) {
        $archAlias = if ($Architect -ne 'none') { 'local-architect' } else { $null }
        Run-Checked $py @('-c',"import json,sys; from pathlib import Path; from alie.configure import render_zcode_config; arch=sys.argv[4] or None; print(json.dumps(render_zcode_config(Path(sys.argv[1]), port=int(sys.argv[2]), tool_mode=sys.argv[3], architect_alias=arch)))",$Work,"$ZCodePort",$ZCodeToolMode,"$archAlias")
        Write-Host "ZCode client configuration written to: $Work\zcode-client.json"
    }
    if ($Calibrate) {
        $calProfiles = Join-Path $Work 'calibration-profiles.json'
        $calOutDir = if ($CalibrationOut) { $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($CalibrationOut) } else { Join-Path $Work 'calibration-run' }
        $ctx = if ($WorkerModel -eq 'qwen-coder-1.5b') { '2048' } else { '8192' }
        Run-Checked $py @('-m','alie.cli','calibration-profiles','--work',$Work,'--ceilings',$Peaks,'--context',$ctx,'--out',$calProfiles,'--reviewed-budgets')
        $baseId = & $py -c "import json,sys; from alie.profiles import Profile; print(Profile.parse(json.load(open(sys.argv[1]))[0]).id)" $calProfiles
        if ($LASTEXITCODE -ne 0) { throw 'Failed to read generated calibration baseline ID.' }
        Run-Checked $py @('-m','alie.cli','calibrate','--work',$Work,'--profiles',$calProfiles,'--baseline',$baseId,'--out',$calOutDir,'--reviewed-budgets','--isolated-lab')
        Write-Host "Measured calibration summary written to: $calOutDir\summary.json"
    }
    if ($StartLab) {
        $startArgs = @('-m','alie.cli','start','--work',$Work,'--peaks',$Peaks,'--reviewed-budgets')
        if ($ConfigureZCode) { $startArgs += @('--client-compat','zcode') }
        if ($WorkerModel -eq 'qwen-coder-1.5b') { $startArgs += @('--context','2048') }
        Run-Checked $py $startArgs
    }
} finally { if ($setupGuard) { $setupGuard.Dispose() }; Pop-Location; $bootstrap.Dispose() }
