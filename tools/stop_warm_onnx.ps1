# tools/stop_warm_onnx.ps1 - stop the warm ONNX service started by
# tools/start_warm_onnx.ps1.  Idempotent; never touches another process.
#
# Rollback/activation helper for doc/v10.1/maintenance_20261201_prep.md.
param([int]$Port = 0, [switch]$Quiet)

$ErrorActionPreference = 'Continue'
$repo = Split-Path -Parent $PSScriptRoot
$runDir = Join-Path $repo 'runtime_store\long_run'
$pidFile = Join-Path $runDir 'warm_onnx.pid'
if ($Port -le 0) { $Port = 5118 }
$url = ('http://127.0.0.1:{0}' -f $Port)

$pidValue = 0
if (Test-Path -LiteralPath $pidFile) {
    try {
        $meta = Get-Content -LiteralPath $pidFile -Raw | ConvertFrom-Json
        if ($meta.port) { $Port = [int]$meta.port; $url = ('http://127.0.0.1:{0}' -f $Port) }
        if ($meta.pid) { $pidValue = [int]$meta.pid }
    } catch { }
}
$health = $null
try { $health = Invoke-RestMethod -Uri ($url + '/health') -TimeoutSec 2 -ErrorAction Stop } catch { }
if ($health -and $health.pid) { $pidValue = [int]$health.pid }
if ($pidValue -le 0) {
    if (-not $Quiet) { Write-Output '[warm-onnx] not running (no pid file, no healthy service)' }
    exit 0
}
try {
    $proc = Get-Process -Id $pidValue -ErrorAction Stop
    if (-not $Quiet) { Write-Output ("[warm-onnx] stopping pid={0}" -f $pidValue) }
    Stop-Process -Id $pidValue -Force -ErrorAction Stop
} catch {
    if (-not $Quiet) { Write-Output ("[warm-onnx] pid {0} already gone" -f $pidValue) }
}
Remove-Item -LiteralPath $pidFile -Force -ErrorAction SilentlyContinue
exit 0
