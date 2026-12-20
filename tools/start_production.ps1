# start_production.ps1 - launch the Phoenix production SUPERVISOR detached from
# any DSH/plugin process tree.
# Why: closing the DSH Teams plugin killed the supervisor tree (incident
# 2026-11-21 22:00).  A Scheduled Task is owned by the OS task scheduler.
#
# Process isolation (2026-12-20):
#   - The gateway is NO LONGER owned by this supervisor.  Its independent
#     owner task is PhoenixGateway (build\tmp\gateway_loop.ps1); this script
#     never stops gateway_loop and never starts a second gateway wrapper.
#   - -Restart stops ONLY this workspace's PhoenixSupervisor task/process.
#     It does not touch another line's supervisor (A5 / A1.4 / B).
param([switch]$Restart)
$repo = Split-Path -Parent $PSScriptRoot
$sup  = Join-Path $repo 'build\tmp\supervisor.ps1'
$log  = Join-Path $repo 'runtime_store\long_run\bootstrap.log'
function Log([string]$m) { Add-Content -Path $log -Value ((Get-Date -Format 'yyyy-MM-dd HH:mm:ss') + ' ' + $m) -Encoding utf8 }

if ($Restart) {
  $task = Get-ScheduledTask -TaskName 'PhoenixSupervisor' -ErrorAction SilentlyContinue
  if ($task) {
    try {
      Stop-ScheduledTask -TaskName 'PhoenixSupervisor' -ErrorAction Stop
      for ($i = 0; $i -lt 20; $i++) {
        Start-Sleep -Seconds 1
        $st = (Get-ScheduledTask -TaskName 'PhoenixSupervisor' -ErrorAction SilentlyContinue).State
        if ($st -ne 'Running') { break }
      }
      Log 'stopped own PhoenixSupervisor task (PhoenixGateway/gateway_loop left running; independent owner)'
    } catch {
      Log ('Stop-ScheduledTask PhoenixSupervisor failed: ' + $_.Exception.Message)
    }
  } else {
    # No task registered: stop only processes whose command line points at
    # THIS repo's supervisor script (never gateway_loop, never another repo).
    $supFull = (Resolve-Path -LiteralPath $sup -ErrorAction Stop).Path
    $altFull = Join-Path $repo 'tools\supervisor_longrun.ps1'
    $hits = @(Get-CimInstance Win32_Process -Filter "Name='powershell.exe' or Name='pwsh.exe'" -ErrorAction SilentlyContinue |
      Where-Object {
        $_.CommandLine -and (
          $_.CommandLine.IndexOf($supFull, [System.StringComparison]::OrdinalIgnoreCase) -ge 0 -or
          $_.CommandLine.IndexOf($altFull, [System.StringComparison]::OrdinalIgnoreCase) -ge 0 -or
          ($_.CommandLine -match '(?i)-RepoRoot\s+"?' + [regex]::Escape($repo) + '"?(\s|$)')
        )
      })
    foreach ($p in $hits) {
      Log ('stopping own-scoped supervisor pid=' + $p.ProcessId)
      Stop-Process -Id ([int]$p.ProcessId) -Force -ErrorAction SilentlyContinue
    }
  }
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
$supFull = (Resolve-Path -LiteralPath $sup -ErrorAction Stop).Path
Get-CimInstance Win32_Process -Filter "Name='powershell.exe'" -ErrorAction SilentlyContinue |
  Where-Object { $_.CommandLine -and $_.CommandLine.IndexOf($supFull, [System.StringComparison]::OrdinalIgnoreCase) -ge 0 } |
  ForEach-Object { Log "supervisor pid=$($_.ProcessId)" }
