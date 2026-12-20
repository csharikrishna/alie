# Thin profile launcher; existing installer owns every installation stage.
[CmdletBinding()]
param(
    [ValidateSet('UltraLight','Balanced','Performance','CPUOnly','Minimal','Knowledge','Research','DualPreparation')][string]$Profile='Balanced',
    [string]$Work=(Join-Path $env:LOCALAPPDATA 'ALIE\v0.40'),
    [switch]$InstallToolchains,[switch]$ReviewedUpstream,[switch]$Offline,
    [switch]$Knowledge,[switch]$Research,[switch]$Semantic,[switch]$Documents,
    [ValidateSet('none','qwen4-iq4xs','qwen4-iq3xxs','ornith35-q4km')][string]$Architect='none',
    [string]$NativeBundle,[string]$NativeBundleDigest,
    [string]$EmbeddingRevision,[string]$RerankerRevision,[string]$McpWheel,[string]$McpWheelSha256,
    [switch]$Calibrate,[string]$Peaks,[switch]$ReviewedBudgets,[string]$CalibrationOut,
    [switch]$ConfigureZCode,[ValidateRange(1024,65535)][int]$ZCodePort=8090,
    [ValidateSet('auto','compat_4','expanded')][string]$ZCodeToolMode='auto'
)
$ErrorActionPreference='Stop'
if (-not $ReviewedUpstream) { throw 'Review docs/V040_USER_GUIDE.md, docs/INSTALL.md, and bundled upstream licenses, then pass -ReviewedUpstream.' }
if ($Profile -eq 'DualPreparation' -and $Architect -eq 'none') { throw 'Select an explicit -Architect candidate for DualPreparation.' }
if ($Architect -ne 'none' -and $Profile -notin @('Performance','DualPreparation')) { throw 'Architect candidates are only permitted with Performance or DualPreparation profiles.' }

$enableKnowledge = $Knowledge -or $Research -or ($Profile -in @('Knowledge','Research'))
$enableWeb = $Research -or ($Profile -eq 'Research')
$enableSemantic = $Semantic -or [bool]$EmbeddingRevision -or [bool]$RerankerRevision
$enableDocuments = $Documents -or $enableKnowledge

if ($Offline -and ($enableKnowledge -or $enableSemantic -or $InstallToolchains)) {
    throw 'Offline bootstrap supports prepared environments only; no dependency or knowledge acquisition.'
}
if (-not $enableKnowledge -and ($enableSemantic -or $EmbeddingRevision -or $RerankerRevision -or $McpWheel -or $McpWheelSha256)) {
    throw 'Optional knowledge inputs require -Knowledge, -Research, Knowledge, or Research.'
}
if ($Calibrate -and (-not $Peaks -or -not $ReviewedBudgets)) {
    throw 'Measured calibration requires -Peaks and -ReviewedBudgets.'
}

$options = @{
    Work = $Work
    Profile = if ($Profile -in @('UltraLight','Balanced','Performance','CPUOnly')) { $Profile } else { 'Custom' }
    InstallToolchains = $InstallToolchains
    ReviewedUpstream = $ReviewedUpstream
    Architect = $Architect
    Knowledge = $enableKnowledge
    KnowledgeDocuments = $enableDocuments
    KnowledgeSemantic = $enableSemantic
    KnowledgeWeb = $enableWeb
    Offline = $Offline
    CPUOnly = ($Profile -eq 'CPUOnly')
    ConfigureZCode = $ConfigureZCode
    ZCodePort = $ZCodePort
    ZCodeToolMode = $ZCodeToolMode
}
if ($Profile -in @('UltraLight','CPUOnly')) { $options.WorkerModel = 'qwen-coder-1.5b' }
if ($Calibrate) {
    $options.Calibrate = $true
    $options.Peaks = $Peaks
    $options.ReviewedBudgets = $ReviewedBudgets
    if ($CalibrationOut) { $options.CalibrationOut = $CalibrationOut }
}
foreach ($name in @('EmbeddingRevision','RerankerRevision','McpWheel','McpWheelSha256','NativeBundle','NativeBundleDigest')) {
    if ($PSBoundParameters.ContainsKey($name)) { $options[$name] = $PSBoundParameters[$name] }
}
& (Join-Path $PSScriptRoot 'scripts\Setup-ALIE.ps1') @options
