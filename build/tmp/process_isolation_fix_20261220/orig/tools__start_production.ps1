# start_production.ps1 - launch the Phoenix production stack DETACHED from any DSH/plugin process tree.
# Why: closing the DSH Teams plugin killed the supervisor tree and took the gateway + llama-servers with it
# (incident 2026-11-21 22:00). A Scheduled Task is owned by the OS task scheduler, not by an agent session.
param([switch]$Restart)
$repo = Split-Path -Parent $PSScriptRoot
$sup  = Join-Path $repo 'build\tmp\supervisor.ps1'
$log  = Join-Path $repo 'runtime_store\long_run\bootstrap.log'
function Log([string]$m) { Add-Content -Path $log -Value ((Get-Date -Format 'yyyy-MM-dd HH:mm:ss') + ' ' + $m) -Encoding utf8 }

if ($Restart) {
  Get-CimInstance Win32_Process -Filter "Name='powershell.exe' or Name='pwsh.exe'" |
    Where-Object { $_.CommandLine -match 'supervisor\.ps1|gateway_loop\.ps1' } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
  Log 'stopped existing supervisor tree (Restart)'
  Start-Sleep -Seconds 2
}

$task = 'PhoenixSupervisor'
$action = "powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$sup`""
schtasks /create /tn $task /tr $action /sc onlogon /f 2>&1 | ForEach-Object { Log "schtasks create: $_" }
schtasks /run /tn $task 2>&1 | ForEach-Object { Log "schtasks run: $_" }
Log "task=$task launched; health probe follows"
Start-Sleep -Seconds 8
$port = (Get-Content (Join-Path $repo 'runtime_store\long_run\port.txt') -ErrorAction SilentlyContinue)
Log "port=$port"
try { $r = Invoke-RestMethod "http://127.0.0.1:$port/api/health" -Headers @{Authorization='Bearer local-probe'} -TimeoutSec 15; Log "health=$($r.ok)" } catch { Log "health=starting" }
Get-CimInstance Win32_Process -Filter "Name='powershell.exe'" | Where-Object { $_.CommandLine -match 'supervisor\.ps1' } |
  ForEach-Object { Log "supervisor pid=$($_.ProcessId)" }
