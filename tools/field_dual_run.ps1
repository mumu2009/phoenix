# Dual-host field run. Close the IDE agent first to free RAM if you also
# start a local llama. Never curl llama /health. Never kill llama.
param(
    [switch]$Board,
    [switch]$Local,
    [switch]$Assign,
    [switch]$StartLoop,
    [double]$Hours = 12,
    [double]$PollMin = 20,
    [string]$BoardBase = "http://192.168.0.107:5080",
    [string]$LocalBase = "http://127.0.0.1:5080"
)

$ErrorActionPreference = "Stop"
$Phoenix = Split-Path -Parent $PSScriptRoot
if (-not $Board -and -not $Local) { $Board = $true }

$py = Join-Path (Split-Path -Parent $Phoenix) ".venv\Scripts\python.exe"
if (-not (Test-Path $py)) { $py = "python" }

$argsList = @(
    (Join-Path $PSScriptRoot "field_dual_run.py"),
    "--hours", "$Hours",
    "--poll-min", "$PollMin",
    "--board-base", $BoardBase,
    "--local-base", $LocalBase
)
if ($Board) { $argsList += "--board" }
if ($Local) { $argsList += "--local" }
if ($Assign) { $argsList += "--assign" }
if ($StartLoop) { $argsList += "--start-loop" }

Write-Host "python $($argsList -join ' ')"
Write-Host "logs: $(Join-Path $Phoenix 'runtime_store\field_dual_run')"
& $py @argsList
exit $LASTEXITCODE
