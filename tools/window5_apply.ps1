# window5_apply.ps1 - ONE-SHOT window-5 apply with backup + health gate + auto-rollback.
param([string]$NewExe = "phoenix_main.window5.exe", [string]$ConfigProfile = "config/research/window5_units.json", [int]$HealthTimeoutSec = 300)
$ErrorActionPreference='Stop'
$repo = Split-Path -Parent $PSScriptRoot
$log  = Join-Path $repo 'runtime_store\long_run\window5_apply.log'
function Log($m){ Add-Content -Path $log -Value ((Get-Date -Format 'yyyy-MM-dd HH:mm:ss')+" "+$m) -Encoding utf8; Write-Host $m }
$exe = Join-Path $repo 'phoenix_main.exe'; $new = Join-Path $repo $NewExe
if(-not (Test-Path $new)){ Log "ABORT new exe missing: $new"; exit 2 }
$backup = Join-Path $repo ("build\tmp\window5_backup\phoenix_main.pre-window5-"+(Get-Date -Format 'yyyyMMdd-HHmmss')+".exe")
New-Item -ItemType Directory -Force (Split-Path $backup) | Out-Null
Copy-Item $exe $backup -Force; Log "backup -> $backup sha=$((Get-FileHash $backup -Algorithm SHA256).Hash.Substring(0,16))"
$shaBefore = (Get-FileHash $exe -Algorithm SHA256).Hash
Copy-Item $new $exe -Force; $shaInstalled = (Get-FileHash $exe -Algorithm SHA256).Hash
Log "installed sha=$($shaInstalled.Substring(0,16)) (was $($shaBefore.Substring(0,16)))"
$port = (Get-Content (Join-Path $repo 'runtime_store\long_run\port.txt') -ErrorAction SilentlyContinue)
# Process isolation: stop ONLY this workspace's gateway child; the independent
# wrapper task (PhoenixGateway) respawns it with the installed exe.  Never
# sweep another line's gateway_loop / phoenix_main by image name.
$stopper = Join-Path $PSScriptRoot 'stop_own_processes.ps1'
if (Test-Path -LiteralPath $stopper) {
    & $stopper -Root $repo -Name phoenix_main.exe -Quiet
} else {
    Log 'ABORT: tools\stop_own_processes.ps1 missing; refusing a global kill'; exit 3
}
Start-Sleep -Seconds 3
if (-not (Get-ScheduledTask -TaskName 'PhoenixGateway' -ErrorAction SilentlyContinue)) {
    Start-Process -FilePath "C:\WINDOWS\System32\WindowsPowerShell\v1.0\powershell.exe" -ArgumentList '-NoProfile','-ExecutionPolicy','Bypass','-File','build\tmp\gateway_loop.ps1' -WorkingDirectory $repo -WindowStyle Hidden
}
$deadline=(Get-Date).AddSeconds($HealthTimeoutSec); $ok=$false
while((Get-Date) -lt $deadline){ try { $h=Invoke-RestMethod "http://127.0.0.1:$port/api/health" -Headers @{Authorization='Bearer local-probe'} -TimeoutSec 5; if($h.ok){$ok=$true;break} } catch {}; Start-Sleep -Seconds 5 }
$proc = Get-Process phoenix_main -ErrorAction SilentlyContinue | Where-Object { $_.Path -and $_.Path.StartsWith($repo + '\', [System.StringComparison]::OrdinalIgnoreCase) } | Select-Object -First 1
$shaRunning = if($proc){ (Get-FileHash $proc.Path -Algorithm SHA256).Hash } else { '' }
if(-not $ok -or $shaRunning -ne $shaInstalled){ Log "HEALTH/SHA FAIL ok=$ok running=$($shaRunning.Substring(0,16)) installed=$($shaInstalled.Substring(0,16)) -> ROLLBACK"; Copy-Item $backup $exe -Force; Log "rolled back; manual restart required"; exit 1 }
Log "PASS ok=$ok running sha=$($shaRunning.Substring(0,16)) == installed"
