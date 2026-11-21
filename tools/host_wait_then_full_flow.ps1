# After load-soak Done and compile_keep_llama Done, run questionnaire full-flow.
# Does not start tensor serial. Does not kill llama.
param(
  [int]$MaxWaitMin = 90
)
$ErrorActionPreference = 'Stop'
$store = 'D:\_phoenix\_079\v6.0Alixander\phoenix\runtime_store'
$soak = Join-Path $store 'host_main_gnn_flow_load.out.log'
$comp = Join-Path $store 'compile_keep_llama.out.log'
$flag = Join-Path $store 'host_wait_then_full_flow.started'
$qlog = Join-Path $store 'host_full_flow_questionaire.out.log'
$qerr = Join-Path $store 'host_full_flow_questionaire.err.log'
$ps1 = 'D:\_phoenix\_079\v6.0Alixander\phoenix\tools\host_full_flow_questionaire.ps1'
$deadline = [DateTime]::UtcNow.AddMinutes($MaxWaitMin)

function Tail-Text([string]$path, [int]$n = 8) {
  if (-not (Test-Path -LiteralPath $path)) { return '(missing)' }
  return ((Get-Content -LiteralPath $path -Tail $n) -join "`n")
}

function Soak-Done {
  if (-not (Test-Path -LiteralPath $soak)) { return $false }
  $t = Tail-Text $soak 20
  return ($t -match '(?m)^Done ')
}

function Compile-Done {
  if (-not (Test-Path -LiteralPath $comp)) { return $false }
  $t = Get-Content -LiteralPath $comp -Raw -ErrorAction SilentlyContinue
  if (-not $t) { return $false }
  if ($t -match 'phoenix_main\.exe compiled successfully|Build completed successfully with new phoenix_main\.exe') { return $true }
  if ($t -match 'g\+\+ compile failed|No existing phoenix_main\.exe found') { return $true }
  if ($t -match 'gcc not found|conan install failed|Build failed') { return $true }
  return $false
}

Write-Host ("wait soak+compile until {0:o}" -f $deadline)
while ([DateTime]::UtcNow -lt $deadline) {
  $s = Soak-Done
  $c = Compile-Done
  Write-Host ("{0:o} soakDone={1} compileDone={2}" -f [DateTime]::UtcNow, $s, $c)
  if ($s -and $c) { break }
  Start-Sleep -Seconds 30
}
if (-not (Soak-Done)) { throw 'soak not Done in time; do not start full-flow' }
$ct = Get-Content -LiteralPath $comp -Raw
if ($ct -match 'g\+\+ compile failed|No existing phoenix_main\.exe found|gcc not found|conan install failed|Build failed') {
  throw 'compile failed; do not start full-flow on stale exe'
}
if ($ct -notmatch 'phoenix_main\.exe compiled successfully|Build completed successfully with new phoenix_main\.exe') {
  throw 'compile did not produce a new phoenix_main.exe'
}
$exe = 'D:\_phoenix\_079\v6.0Alixander\phoenix\phoenix_main.exe'
$inc = 'D:\_phoenix\_079\v6.0Alixander\phoenix\main_hub_parts\065_class_runtimestate.inc'
$e = (Get-Item $exe).LastWriteTimeUtc
$i = (Get-Item $inc).LastWriteTimeUtc
if ($e -lt $i) {
  throw 'phoenix_main still older than 065; do not start full-flow'
}
if (-not (Get-Process -Name llama-server -ErrorAction SilentlyContinue)) {
  throw 'llama-server missing; do not start a second one'
}
if (Test-Path -LiteralPath $flag) { Remove-Item -LiteralPath $flag -Force }
Set-Content -LiteralPath $flag -Value ([DateTime]::UtcNow.ToString('o')) -Encoding UTF8
foreach ($f in @($qlog, $qerr)) { if (Test-Path -LiteralPath $f) { Remove-Item -LiteralPath $f -Force } }
Write-Host 'starting host_full_flow_questionaire.ps1'
& $ps1
exit $LASTEXITCODE
