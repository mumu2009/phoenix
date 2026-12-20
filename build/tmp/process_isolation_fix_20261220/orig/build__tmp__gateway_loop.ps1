# v10.1 gateway respawn wrapper + boot watchdog + supervisor recycle channel.
# The supervisor starts this ONE process; it owns the gateway child, reaps it
# on every exit, and respawns it in a loop.  All modules stay ENABLED
# (robots autoload/retrain + GNN), so startup can be slow; the watchdog only
# intervenes if the gateway neither answers nor exits for a long time.
#
# Ops hardening (doc/v10.1/ops_hardening.md):
#   - The 60-minute "never healthy" grace is now a 300 s boot watchdog
#     (AI_WRAPPER_BOOT_WATCHDOG_SEC) matching the supervisor's window.
#   - Every child exit logs the real exit code (and recycle reason).
#   - The port is re-picked on EVERY respawn, so a terminating process that
#     leaks its listening socket cannot block the next child.
#   - The wrapper accepts runtime_store/long_run/recycle.request written by
#     the supervisor and recycles ITS OWN child pid.  It NEVER kills by image
#     name: `Get-Process phoenix_main` also matches iso/cov instances.
$ErrorActionPreference = 'Continue'
$repo = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..\..')).Path
# v10.1 SECURITY FINDING B: liveness uses the unauthenticated /api/health
# allowlist; protected ops calls (if any are added here) must use a signed
# internal token, never the retired "local-verify" prefix trust.
$opsAuthHelper = Join-Path $PSScriptRoot 'phoenix_ops_auth.ps1'
if (Test-Path -LiteralPath $opsAuthHelper) { . $opsAuthHelper }
$runDir = Join-Path $repo 'runtime_store\long_run'
New-Item -ItemType Directory -Force $runDir | Out-Null
$log = Join-Path $runDir 'gateway_loop.log'
$portFile = Join-Path $runDir 'port.txt'
$childFile = Join-Path $runDir 'gateway_child.json'
$recycleFile = Join-Path $runDir 'recycle.request'

$bootWatchdogSec = 300
if ($env:AI_WRAPPER_BOOT_WATCHDOG_SEC) { $bootWatchdogSec = [int]$env:AI_WRAPPER_BOOT_WATCHDOG_SEC }
$portBase = 5096
if ($env:AI_WRAPPER_PORT_BASE) { $portBase = [int]$env:AI_WRAPPER_PORT_BASE }
$portMax = 5300
if ($env:AI_WRAPPER_PORT_MAX) { $portMax = [int]$env:AI_WRAPPER_PORT_MAX }
$pollSec = 2
if ($env:AI_WRAPPER_POLL_SEC) { $pollSec = [int]$env:AI_WRAPPER_POLL_SEC }
$postHealthyFailStreakMax = 5
$exitBackoffSec = 5

function L($m) { Add-Content -Path $log -Value ((Get-Date -Format 'yyyy-MM-dd HH:mm:ss') + ' ' + $m) -Encoding utf8 }

# Single wrapper per repo: the supervisor may race a manual start.  The mutex
# name is derived from the repo path, so an isolated copy (rehearsal) never
# collides with the LIVE wrapper.
try {
    $sha = [System.Security.Cryptography.SHA1]::Create()
    $repoKey = [System.BitConverter]::ToString($sha.ComputeHash([System.Text.Encoding]::UTF8.GetBytes($repo.ToLowerInvariant()))).Replace('-', '').Substring(0, 12)
    $sha.Dispose()
    $mutex = New-Object System.Threading.Mutex($false, ('Global\PhoenixGatewayLoop_' + $repoKey))
    if (-not $mutex.WaitOne(0)) {
        L 'another gateway wrapper for this repo is already running; exiting'
        exit 0
    }
} catch {
    L "wrapper mutex setup failed (continuing): $($_.Exception.Message)"
}

# Publish the wrapper pid: the supervisor uses it to recognise a just-started
# wrapper before CIM enumeration catches up (no duplicate wrappers), and ops
# can see which process owns the gateway child.
Set-Content -Path (Join-Path $runDir 'gateway_wrapper.pid') -Value $PID -Encoding ascii

# Exit-code helper.  PowerShell 5.1's Start-Process -RedirectStandard* returns
# a Process object WITHOUT a usable ExitCode (verified: null for both natural
# and killed exits), but the child's own file redirection is what keeps it safe
# when this wrapper dies (no undrained pipe).  So: keep Start-Process, and hold
# our OWN process handle opened by pid; GetExitCodeProcess on that handle gives
# the real code after exit.
$script:exitCodeHelper = $false
try {
    Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
public static class PhoenixProcHandle {
  [DllImport("kernel32.dll", SetLastError = true)]
  public static extern IntPtr OpenProcess(uint dwDesiredAccess, bool bInheritHandle, uint dwProcessId);
  [DllImport("kernel32.dll", SetLastError = true)]
  public static extern bool GetExitCodeProcess(IntPtr hProcess, out int lpExitCode);
  [DllImport("kernel32.dll", SetLastError = true)]
  public static extern bool CloseHandle(IntPtr hObject);
}
'@
    $script:exitCodeHelper = $true
} catch {
    L "exit-code helper unavailable: $($_.Exception.Message) (exit codes will be 'unavailable')"
}
function Get-ChildExitCode {
    param($Proc, [IntPtr]$Handle)
    if ($null -ne $Handle -and $Handle -ne [IntPtr]::Zero -and $script:exitCodeHelper) {
        $code = 0
        try {
            if ([PhoenixProcHandle]::GetExitCodeProcess($Handle, [ref]$code)) { return [int]$code }
        } catch {}
    }
    try { if ($null -ne $Proc.ExitCode) { return [int]$Proc.ExitCode } } catch {}
    return 'unavailable'
}

function PickPort {
    for ($p = $portBase; $p -lt $portMax; $p++) {
        $busy = Get-NetTCPConnection -LocalPort $p -State Listen -ErrorAction SilentlyContinue
        if (-not $busy) { return $p }
    }
    return $portBase
}
function Healthy {
    # Unauthenticated liveness allowlist: never gate the wrapper's boot watchdog
    # on an auth token/flag (a 401 here = permanently "unhealthy" child).
    try { Invoke-RestMethod "http://127.0.0.1:$port/api/health" -TimeoutSec 10 | Out-Null; return $true } catch { return $false }
}
function Wait-Recycle {
    # Watch the supervisor's recycle channel while sleeping.  Returns $true if
    # a request appeared; the caller re-checks it at the top of its loop.
    param([int]$Seconds)
    $deadline = (Get-Date).AddSeconds($Seconds)
    while ((Get-Date) -lt $deadline) {
        if (Test-Path $recycleFile) { return $true }
        Start-Sleep -Milliseconds 500
    }
    return $false
}
function Get-RecycleRequest {
    try {
        return (Get-Content -LiteralPath $recycleFile -Raw -ErrorAction Stop | ConvertFrom-Json)
    } catch {
        return $null
    }
}
function Write-ChildState {
    param([int]$ChildPid, [datetime]$Born)
    $state = [pscustomobject]@{
        pid              = $ChildPid
        bornUtc          = $Born.ToUniversalTime().ToString('o')
        port             = $port
        wrapperPid       = $PID
        exe              = $exePath
        bootWatchdogSec  = $bootWatchdogSec
    }
    $tmp = $childFile + '.tmp'
    $state | ConvertTo-Json -Compress | Set-Content -LiteralPath $tmp -Encoding utf8
    Move-Item -LiteralPath $tmp -Destination $childFile -Force
}
function Stop-OwnChild {
    param($Proc, [string]$Why)
    if (-not $Proc) { return }
    try {
        if ($Proc.HasExited) { L "recycle ($Why): own child pid=$($Proc.Id) already exited"; return }
        L "recycle ($Why): stopping OWN child pid=$($Proc.Id) (never by image name)"
        $Proc.Kill()
        $exited = $Proc.WaitForExit(5000)
        if (-not $exited) {
            L "TERMINATION-HUNG pid=$($Proc.Id) still alive 5s after kill (kernel I/O; port rotates on respawn)"
        } else {
            L "own child pid=$($Proc.Id) terminated"
        }
    } catch {
        L "recycle ($Why) kill failed pid=$($Proc.Id): $($_.Exception.Message)"
    }
}

# Gateway executable (production: phoenix_main.exe).  The env override lets an
# isolated rehearsal run a fake child without ever touching the production
# image; args are inherited from AI_GATEWAY_ARGS (the fake reads the rotated
# port from CONTROLLER_PORT, like the real gateway does).
$exePath = Join-Path $repo 'phoenix_main.exe'
if ($env:AI_GATEWAY_EXE) {
    $exePath = $env:AI_GATEWAY_EXE
    if (-not [System.IO.Path]::IsPathRooted($exePath)) { $exePath = Join-Path $repo $exePath }
}
$exeArgs = @()
if ($env:AI_GATEWAY_ARGS) {
    $exeArgs = @($env:AI_GATEWAY_ARGS -split '\s+' | Where-Object { $_ -ne '' })
}

$env:AI_HTTP_LOG = 'true'
# Window-5 production armed profile: config/research/w5_production_armed.json is
# a byte copy of the armed config/phoenix.json (sha recorded in the rollout dir).
# The previous 'full_components' overlay forced llamaUseSplitBackend=false, which
# would defeat splitWhenUnits.  The three unit-empty safety env flags mirror the
# proven M1 positive arm (tip cue is the causal fix; defaults are already true).
$env:AI_RESEARCH_PROFILE = 'w5_production_armed'
$env:AI_SPLIT_WHEN_UNITS = '1'
$env:AI_UNITS_TIP_CUE = '1'
$env:AI_UNITS_EMPTY_RETRY = '1'
$env:AI_UNITS_EMPTY_PREPEND_FALLBACK = '1'

# v10.1 maintenance 2026-12-01: start the warm ONNX encoder once per boot
# (doc/v10.1/maintenance_20261201_prep.md).  This is intentionally INLINE and
# never waits on a helper process tree: the service is a long-lived child, so
# `Start-Process -Wait` / a captured pipeline around its launcher can block
# forever.  BOUNDED (AI_WARM_ONNX_BOOT_TIMEOUT_SEC, default 20 s) and
# FAIL-OPEN: AI_WARM_ONNX=1 is exported to the gateway/frontend children only
# after /health answers; any failure leaves it 0 and the shipped one-shot
# runner stays in charge.  The service is shared across gateway respawns.
$env:AI_WARM_ONNX = '0'
try {
    $warmPort = 5118
    if ($env:AI_WARM_ONNX_PORT) { try { $warmPort = [int]$env:AI_WARM_ONNX_PORT } catch {} }
    $warmBootSec = 20
    if ($env:AI_WARM_ONNX_BOOT_TIMEOUT_SEC) { try { $warmBootSec = [int]$env:AI_WARM_ONNX_BOOT_TIMEOUT_SEC } catch {} }
    $warmModel = $env:AI_WARM_ONNX_MODEL
    if (-not $warmModel) { $warmModel = Join-Path $repo 'runtime_store\models\additive_jepa\vision_encoder\best.onnx' }
    $warmScript = Join-Path $repo 'tools\warm_onnx_service.py'
    $warmPy = Join-Path $repo 'Python314\python.exe'
    if (-not (Test-Path -LiteralPath $warmPy)) { $warmPy = 'python' }
    $warmHealthy = $false
    $warmPid = 0
    if ((Test-Path -LiteralPath $warmScript) -and (Test-Path -LiteralPath $warmModel)) {
        try {
            $h = Invoke-RestMethod "http://127.0.0.1:$warmPort/health" -TimeoutSec 2 -ErrorAction Stop
            if ($h.ok -and ($h.model -eq $warmModel) -and $h.pid) {
                $warmHealthy = $true; $warmPid = [int]$h.pid
            }
        } catch {}
        if (-not $warmHealthy) {
            $busy = Get-NetTCPConnection -LocalPort $warmPort -State Listen -ErrorAction SilentlyContinue
            if ($busy) {
                L "warm onnx port $warmPort is held by another process; leaving it alone (one-shot path)"
            } else {
                $warmOut = Join-Path $runDir 'warm_onnx_service.out.log'
                $warmErr = Join-Path $runDir 'warm_onnx_service.err.log'
                $wp = Start-Process -FilePath $warmPy -ArgumentList @(('"' + $warmScript + '"'), '--host', '127.0.0.1', '--port', "$warmPort", '--threads', '16', '--model', ('"' + $warmModel + '"')) -WorkingDirectory $repo -WindowStyle Hidden -PassThru -RedirectStandardOutput $warmOut -RedirectStandardError $warmErr -ErrorAction Stop
                $warmPid = [int]$wp.Id
                $warmDeadline = (Get-Date).AddSeconds($warmBootSec)
                while ((Get-Date) -lt $warmDeadline) {
                    Start-Sleep -Milliseconds 250
                    try {
                        $h = Invoke-RestMethod "http://127.0.0.1:$warmPort/health" -TimeoutSec 2 -ErrorAction Stop
                        if ($h.ok) { $warmHealthy = $true; break }
                    } catch {}
                    if ($wp.HasExited) { break }
                }
            }
        }
        if ($warmHealthy) {
            $env:AI_WARM_ONNX = '1'
            $env:AI_WARM_ONNX_URL = "http://127.0.0.1:$warmPort"
            try {
                @{ pid = $warmPid; port = $warmPort; model = $warmModel; url = $env:AI_WARM_ONNX_URL; at = (Get-Date).ToString('o') } |
                    ConvertTo-Json -Compress | Set-Content -LiteralPath (Join-Path $runDir 'warm_onnx.pid') -Encoding utf8
            } catch {}
            L "warm onnx encoder ready url=$($env:AI_WARM_ONNX_URL)"
        } else {
            L "warm onnx encoder unavailable; one-shot ONNX path stays active"
        }
    } else {
        L "warm onnx service/model missing; one-shot ONNX path stays active"
    }
} catch {
    $env:AI_WARM_ONNX = '0'
    L "warm onnx start failed: $($_.Exception.Message); one-shot ONNX path stays active"
}
L "wrapper starting (all modules enabled) exe=$exePath bootWatchdogSec=$bootWatchdogSec"

$port = $portBase
while ($true) {
    try {
        # ZOMBIE PID FILE: a 0-thread terminating process keeps the pid file
        # alive and blocks the next start ('startup blocked: pid file exists and
        # process is running').  Clear only THAT recorded pid's file.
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
        # Rotate on every respawn: a leaked/terminating listener must not block
        # the next child on the same port.
        $port = PickPort
        Set-Content -Path $portFile -Value $port -Encoding utf8
        $env:CONTROLLER_PORT = "$port"
        L "picked port $port"
        Start-Sleep -Seconds 2
        $spArgs = @{ FilePath = $exePath; WindowStyle = 'Hidden'; PassThru = $true
                     RedirectStandardOutput = (Join-Path $runDir 'gateway.log')
                     RedirectStandardError  = (Join-Path $runDir 'gateway.err.log') }
        if ($exeArgs -and $exeArgs.Count -gt 0) { $spArgs['ArgumentList'] = $exeArgs }
        $p = Start-Process @spArgs
        $born = Get-Date
        L "gateway started pid=$($p.Id) port=$port"
        Write-ChildState -ChildPid $p.Id -Born $born
        $childHandle = [IntPtr]::Zero
        if ($script:exitCodeHelper) {
            try { $childHandle = [PhoenixProcHandle]::OpenProcess(0x1000, $false, [uint32]$p.Id) } catch {}
        }
        $healthySeen = $false
        $failStreak = 0
        $bootDeadline = $born.AddSeconds($bootWatchdogSec)
        L "boot watchdog armed pid=$($p.Id) port=$port watchdogSec=$bootWatchdogSec deadline=$($bootDeadline.ToString('HH:mm:ss')) (kills own child only if not healthy by deadline)"
        $recycleReason = ''
        while (-not $p.HasExited) {
            if (Test-Path $recycleFile) {
                $req = Get-RecycleRequest
                if ($req) {
                    $target = 0
                    if ($req.targetPid) { $target = [int]$req.targetPid }
                    if ($target -eq 0 -or $target -eq $p.Id) {
                        $recycleReason = 'supervisor:' + $req.reason
                        L "recycle.request accepted reason=$($req.reason) targetPid=$target requestedBy=$($req.requestedBy) detail=$($req.detail)"
                        Stop-OwnChild $p $recycleReason
                        break
                    } else {
                        L "ignoring stale recycle.request targetPid=$target (own child pid=$($p.Id))"
                        Remove-Item -LiteralPath $recycleFile -Force -ErrorAction SilentlyContinue
                    }
                } else {
                    L 'recycle.request unparsable -> removed'
                    Remove-Item -LiteralPath $recycleFile -Force -ErrorAction SilentlyContinue
                }
            }
            if (-not $healthySeen) {
                if (Healthy) {
                    $healthySeen = $true
                    $failStreak = 0
                    $afterSec = [int](((Get-Date) - $born).TotalSeconds)
                    L "gateway healthy pid=$($p.Id) afterSec=$afterSec port=$port"
                } elseif ((Get-Date) -gt $bootDeadline) {
                    $recycleReason = 'boot-watchdog'
                    L "gateway never healthy after ${bootWatchdogSec}s -> kill own pid=$($p.Id) (boot watchdog)"
                    Stop-OwnChild $p $recycleReason
                    break
                } else {
                    [void](Wait-Recycle 5)
                }
            } else {
                # Post-boot liveness: 5 consecutive failed probes (one per
                # minute) = unresponsive.  A single slow probe never restarts.
                if (Wait-Recycle 60) { continue }
                if ($p.HasExited) { break }
                if (Healthy) {
                    if ($failStreak -gt 0) {
                        $afterSec = [int](((Get-Date) - $born).TotalSeconds)
                        L "gateway healthy again pid=$($p.Id) after $failStreak failed probe(s) afterSec=$afterSec"
                    }
                    $failStreak = 0
                } else {
                    $failStreak++
                    L "gateway probe failed pid=$($p.Id) streak=$failStreak/$postHealthyFailStreakMax"
                    if ($failStreak -ge $postHealthyFailStreakMax) {
                        $recycleReason = 'unresponsive'
                        L "gateway unresponsive $postHealthyFailStreakMax probes after being healthy -> kill own pid=$($p.Id)"
                        Stop-OwnChild $p $recycleReason
                        break
                    }
                }
            }
        }
        try { $p.WaitForExit(5000) | Out-Null } catch {}
        $exitCode = Get-ChildExitCode -Proc $p -Handle $childHandle
        if ($script:exitCodeHelper -and $childHandle -ne [IntPtr]::Zero) {
            try { [PhoenixProcHandle]::CloseHandle($childHandle) | Out-Null } catch {}
        }
        $afterSec = [int](((Get-Date) - $born).TotalSeconds)
        $why = 'self-exit'
        if ($recycleReason) { $why = $recycleReason }
        L "gateway pid=$($p.Id) exited exitCode=$exitCode afterSec=$afterSec port=$port reason=$why"
        try { $p.Dispose() } catch {}
        if (Test-Path $recycleFile) { Remove-Item -LiteralPath $recycleFile -Force -ErrorAction SilentlyContinue }
        if (Test-Path $childFile) { Remove-Item -LiteralPath $childFile -Force -ErrorAction SilentlyContinue }
    } catch {
        L "wrapper exception: $($_.Exception.Message)"
    }
    Start-Sleep -Seconds $exitBackoffSec
}
