# Existing startup and qualification gates remain authoritative.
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
& (Join-Path $PSScriptRoot 'scripts\Start-ALIE.ps1') @PSBoundParameters
