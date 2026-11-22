#Requires -Version 5.1
<#
.SYNOPSIS
  Thin PowerShell wrapper for tools/experiment_invariants.py (v10.1 I1/I10).

.DESCRIPTION
  Fail-closed experiment invariant checker.  Never runs an experiment, never
  builds, never touches :5096 or the llama-servers, never writes outside the
  --json path.

  Exit codes: 0 valid, 1 warning, 2 invalid, 3 usage/internal error.

.EXAMPLE
  .\experiment_invariants.ps1 -Dir runtime_store\experiments\exp-001 `
      -Invariants quality_ab -Prereg runtime_store\experiments\exp-001\prereg.json `
      -Json runtime_store\experiments\exp-001\integrity.json

.EXAMPLE
  .\experiment_invariants.ps1 -Dir runtime_store\memetic_eval\20261121T1840_clean\ON-r1 `
      -Invariants delivery

.EXAMPLE
  .\experiment_invariants.ps1 -Dir build\tmp\a1_iso -Invariants delivery `
      -Binary build\tmp\a1_build\phoenix_a1.exe -Source loggerCXX.cpp -StrictProvenance `
      -Json build\tmp\a1_iso\integrity.json
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$Dir,

    [Parameter(Mandatory = $true)]
    [ValidateSet('delivery', 'rows', 'quality_ab', 'ab', 'quality', 'build', 'test', 'tests',
        'representation', 'rig', 'config', 'reliability', 'soak', 'selfmod')]
    [string]$Invariants,

    [string]$Prereg,
    [string]$Json,
    [string]$Binary,
    [string[]]$Source = @(),
    [int]$ProcessId = 0,
    [switch]$StrictProvenance,
    [ValidateSet('full', 'hard')]
    [string]$Ruleset = 'full',
    [string]$Python
)

$ErrorActionPreference = 'Stop'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$checker = Join-Path $here 'experiment_invariants.py'
if (-not (Test-Path -LiteralPath $checker)) {
    Write-Error "checker not found next to wrapper: $checker"
    exit 3
}

$pythonExe = $null
$pythonPrefix = @()
if ($Python) {
    $pythonExe = $Python
}
else {
    $cmd = Get-Command python -ErrorAction SilentlyContinue
    if ($cmd) {
        $pythonExe = $cmd.Source
    }
    else {
        $py = Get-Command py -ErrorAction SilentlyContinue
        if ($py) {
            $pythonExe = $py.Source
            $pythonPrefix = @('-3')
        }
    }
}
if (-not $pythonExe) {
    Write-Error "no python interpreter found; pass -Python <path> or put python on PATH"
    exit 3
}

$argv = @()
$argv += $pythonPrefix
$argv += $checker
$argv += @('--dir', $Dir, '--invariants', $Invariants, '--ruleset', $Ruleset)
if ($Prereg) { $argv += @('--prereg', $Prereg) }
if ($Json) { $argv += @('--json', $Json) }
if ($Binary) { $argv += @('--binary', $Binary) }
foreach ($s in $Source) { $argv += @('--source', $s) }
if ($ProcessId -gt 0) { $argv += @('--pid', [string]$ProcessId) }
if ($StrictProvenance) { $argv += '--strict-provenance' }

& $pythonExe @argv
$code = $LASTEXITCODE
if ($null -eq $code) { exit 3 }
exit $code
