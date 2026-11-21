# 1h host soak of the official RuntimeState GNN path (ingest + query merge +
# identify + compose). Does not call llama. Does not start phoenix_main.
# PowerShell only.
param(
  [double]$Hours = 1,
  [int]$Units = 48,
  [int]$SleepSec = 0
)

$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

$Phoenix = Split-Path -Parent $PSScriptRoot
$Exe = Join-Path $Phoenix 'build\host_main_gnn_flow.exe'
$Corpus = Join-Path $Phoenix 'robots\wikitext-103-all.txt'
if (-not (Test-Path -LiteralPath $Corpus)) {
  $Corpus = Join-Path $Phoenix 'robots\wikitext-101-all.txt'
}
if (-not (Test-Path -LiteralPath $Exe)) { throw "missing $Exe" }
if (-not (Test-Path -LiteralPath $Corpus)) { throw "missing $Corpus" }

Write-Host ("main-flow soak exe={0} hours={1} units={2}" -f $Exe, $Hours, $Units)
& $Exe --corpus $Corpus --hours $Hours --units $Units --sleep $SleepSec
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
exit 0
