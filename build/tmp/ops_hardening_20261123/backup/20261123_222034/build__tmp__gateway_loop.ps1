# v10.1 gateway respawn wrapper + startup watchdog.
# The supervisor starts this ONE process; it owns the gateway child, reaps it
# on every exit, and respawns it in a loop.  All modules stay ENABLED
# (robots autoload/retrain + GNN), so startup can be slow; the watchdog only
# intervenes if the gateway neither answers nor exits for a long time.
$ErrorActionPreference = 'Continue'
Set-Location (Join-Path $PSScriptRoot '..\..')
$repo = (Get-Location).Path
$runDir = Join-Path $repo 'runtime_store\long_run'
New-Item -ItemType Directory -Force $runDir | Out-Null
$log = Join-Path $runDir 'gateway_loop.log'
$port = 0
$startupGraceMin = 60
$portFile = Join-Path $runDir 'port.txt'
function PickPort {
    for ($p = 5096; $p -lt 5300; $p++) {
        $busy = Get-NetTCPConnection -LocalPort $p -State Listen -ErrorAction SilentlyContinue
        if (-not $busy) { return $p }
    }
    return 5096
}   # robots retrain + GNN pretrain can take a while

function L($m) { Add-Content -Path $log -Value ((Get-Date -Format 'yyyy-MM-dd HH:mm:ss') + ' ' + $m) -Encoding utf8 }
function Healthy {
    try { Invoke-RestMethod "http://127.0.0.1:$port/api/mission/status" -Headers @{Authorization='Bearer local-verify'} -TimeoutSec 10 | Out-Null; return $true } catch { return $false }
}

$port = PickPort
Set-Content -Path $portFile -Value $port -Encoding utf8
L "picked port $port"
$env:CONTROLLER_PORT = "$port"
$env:AI_HTTP_LOG = 'true'
$env:AI_RESEARCH_PROFILE = 'full_components'

L 'wrapper starting (all modules enabled)'
while ($true) {
    try {
        Get-Process phoenix_main -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
        # A 0-thread zombie keeps the pid file alive and blocks the next start
        # ('startup blocked: pid file exists and process is running'). Clear it.
        $pidFile = Join-Path $repo 'runtime_store\phoenix_main.pid'
        if (Test-Path $pidFile) {
            $oldPid = (Get-Content $pidFile -Raw -ErrorAction SilentlyContinue).Trim()
            if ($oldPid) {
                $oldProc = Get-Process -Id ([int]$oldPid) -ErrorAction SilentlyContinue
                if ($oldProc -and $oldProc.Threads.Count -eq 0) {
                    Remove-Item $pidFile -Force -ErrorAction SilentlyContinue
                    L "cleared zombie pid $oldPid"
                }
            }
        }
        Start-Sleep 2
        $p = Start-Process -FilePath (Join-Path $repo 'phoenix_main.exe') -WindowStyle Hidden -PassThru `
            -RedirectStandardOutput (Join-Path $runDir 'gateway.log') -RedirectStandardError (Join-Path $runDir 'gateway.err.log')
        $born = Get-Date
        L "gateway started pid=$($p.Id)"
        $healthySeen = $false
        $failStreak = 0
        while (-not $p.HasExited) {
            Start-Sleep 60
            if (Healthy) {
                $healthySeen = $true
                $failStreak = 0
            } else {
                $failStreak++
                if ($healthySeen -and $failStreak -ge 5) {
                    # Was healthy, then went unresponsive (e.g. every drogon
                    # worker stuck on a request to a dead llama-server).
                    L "gateway unresponsive 5 min after being healthy -> kill+restart"
                    try { $p.Kill() } catch {}
                    break
                }
            }
            if (-not $healthySeen -and ((Get-Date) - $born).TotalMinutes -gt $startupGraceMin) {
                L "gateway never healthy after $startupGraceMin min -> kill+restart"
                try { $p.Kill() } catch {}
                break
            }
        }
        try { $p.WaitForExit(5000) | Out-Null } catch {}
        L "gateway pid=$($p.Id) exited"
        $p.Dispose()
    } catch {
        L "wrapper exception: $($_.Exception.Message)"
    }
    Start-Sleep 5
}




