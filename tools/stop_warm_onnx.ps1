# tools/stop_warm_onnx.ps1 - stop the warm ONNX service started by
# tools/start_warm_onnx.ps1.  Idempotent; never touches another process.
#
# Rollback/activation helper for doc/v10.1/maintenance_20261201_prep.md.
param([int]$Port = 0, [switch]$Quiet, [switch]$Force)

$ErrorActionPreference = 'Continue'
$repo = Split-Path -Parent $PSScriptRoot
$runDir = Join-Path $repo 'runtime_store\long_run'
$pidFile = Join-Path $runDir 'warm_onnx.pid'
if ($Port -le 0) { $Port = 5118 }
$url = ('http://127.0.0.1:{0}' -f $Port)

$pidValue = 0
$metaWorkspace = ''
$metaOwner = ''
if (Test-Path -LiteralPath $pidFile) {
    try {
        $meta = Get-Content -LiteralPath $pidFile -Raw | ConvertFrom-Json
        if ($meta.port) { $Port = [int]$meta.port; $url = ('http://127.0.0.1:{0}' -f $Port) }
        if ($meta.pid) { $pidValue = [int]$meta.pid }
        if ($meta.workspace) { $metaWorkspace = [string]$meta.workspace }
        if ($meta.owner) { $metaOwner = [string]$meta.owner }
    } catch { }
}
$health = $null
try { $health = Invoke-RestMethod -Uri ($url + '/health') -TimeoutSec 2 -ErrorAction Stop } catch { }
if ($health -and $health.pid) { $pidValue = [int]$health.pid }
if ($pidValue -le 0) {
    if (-not $Quiet) { Write-Output '[warm-onnx] not running (no pid file, no healthy service)' }
    exit 0
}
# Shared service isolation: 127.0.0.1:5118 may be reused by several lines.
# Stop it only when the pid-file ownership proof points at THIS workspace, or
# when a human explicitly passes -Force (audited), or via the health endpoint's
# own model-change fail-open path (which never stops the service).
if (-not $Force) {
    if (-not $metaWorkspace -or -not ($metaWorkspace -ieq $repo)) {
        if (-not $Quiet) {
            Write-Output ("[warm-onnx] REFUSED: pid={0} owner='{1}' workspace='{2}' is not this repo's own warm service; use -Force only as a human override" -f $pidValue, $metaOwner, $metaWorkspace)
        }
        exit 2
    }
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
