# v10.1 quantity-based long-run supervisor + ops hardening (2026-11-23).
# Rotation is driven by COMPLETED WORK UNITS, not wall-clock: each phase
# finishes a fixed count of items, then rotates.  No idle sleep between
# items (only the health probe every few items), so no time is wasted on
# timers.  The training phase is sized to run ~2h per round (60 items).
#
# Ops hardening (doc/v10.1/ops_hardening.md):
#   1a. STALL action: StallThreshold (3) consecutive STALL probes within
#       StallWindowSec (600 s) => write runtime_store/long_run/recycle.request
#       so the WRAPPER recycles ITS OWN child pid.  Never kill by image name
#       (a name sweep also matches iso/cov instances).  A single STALL probe
#       still only logs (2026-11-21 lesson).
#   1b. BOOT WATCHDOG: no listener on the chosen port BootWatchdogSec (300 s)
#       after the wrapper logged "gateway started pid=<pid>" => capture
#       `gdb -p <pid> -batch -ex "thread apply all bt"` into
#       runtime_store/long_run/stacks/<stamp>.txt, then recycle via the wrapper.
#   4.  8B death log: when the :8082 child disappears without a crash line,
#       log "8B gone pid=... exitCode=..." (parent-side) then restart as before.
#
# Rehearsal knobs (defaults are production values; see the doc for evidence):
#   -RepoRoot <dir>        run against an isolated copy (own cwd/ports)
#   -ProbeEverySec <n>     probe-only loop (no mission traffic), every n s
#   -No8B                  do not touch :8082
#   -NoCoder               do not touch :8093
#   -LogHealthy            log every successful gateway probe
#   -MutexName             distinct single-instance guard for an isolated copy
param(
    [string]$RepoRoot = '',
    [string]$MutexName = 'Global\PhoenixLongRunSupervisor',
    [int]$DefaultGatewayPort = 5096,
    [int]$BootWatchdogSec = 300,
    [int]$StallThreshold = 3,
    [int]$StallWindowSec = 600,
    [int]$ProbeTimeoutSec = 15,
    [int]$ProbeEverySec = 0,
    [switch]$No8B,
    [switch]$NoCoder,
    [switch]$LogHealthy,
    [switch]$SelfTest8B
)
$Manage8B = -not $No8B
$ManageCoder = -not $NoCoder
$ErrorActionPreference = 'Continue'
if ($RepoRoot) {
    Set-Location (Resolve-Path -LiteralPath $RepoRoot).Path
} else {
    Set-Location (Join-Path $PSScriptRoot '..\..')
}
$repo = (Get-Location).Path
$runDir = Join-Path $repo 'runtime_store\long_run'
New-Item -ItemType Directory -Force $runDir | Out-Null
$supLog = Join-Path $runDir 'supervisor.log'
$mmluHist = Join-Path $runDir 'mmlu_history.jsonl'
$trainLog = Join-Path $runDir 'training.log'
# The gateway wrapper rotates ports when a dead process leaks its listening
# socket; read the live port so every API call follows the gateway.
$portFile = Join-Path $runDir 'port.txt'
$recycleFile = Join-Path $runDir 'recycle.request'
$childFile = Join-Path $runDir 'gateway_child.json'
$stacksDir = Join-Path $runDir 'stacks'

$script:gwPort = $DefaultGatewayPort
$script:base = "http://127.0.0.1:$DefaultGatewayPort"
$script:stallCount = 0
$script:stallWindowStart = $null
$script:stallActionPid = 0
$script:stallActions = 0
$script:bootActionPid = 0
$script:bootActions = 0
$script:bootArmedPid = 0
$script:lastDownLoggedPid = -1
$script:childFirstSeen = @{}

# Single instance guard: two supervisors would double the health-check/restart
# rate and spawn duplicate gateways (the 2026-11-09 zombie accumulation).
# A rehearsal passes a distinct -MutexName so it cannot collide with LIVE.
if (-not $SelfTest8B) {
    $mutex = New-Object System.Threading.Mutex($false, $MutexName)
    if (-not $mutex.WaitOne(0)) {
        Write-Host 'another supervisor instance is already running; exiting.'
        exit 0
    }
}

function Log($m) {
    Add-Content -Path $supLog -Value ((Get-Date -Format 'yyyy-MM-dd HH:mm:ss') + ' ' + $m) -Encoding utf8
}
# Exit-code helper (same reason as the wrapper): PowerShell 5.1
# Start-Process -RedirectStandard* returns a Process object with a null
# ExitCode, but Start8B keeps the child's file redirection.  Hold our own
# process handle by pid and read GetExitCodeProcess after exit.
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
    Log "exit-code helper unavailable: $($_.Exception.Message) (8B exit codes will be 'unavailable')"
}
$script:eightBHandle = [IntPtr]::Zero
function Probe($url) {    try { $r = Invoke-RestMethod $url -TimeoutSec 6; return "$r" -ne '' } catch { return $false }
}
function GwPortUp {
    param([int]$Port)
    $c = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
    return ($null -ne $c)
}
function ProbeGwTimed {
    # Returns @{ok; ms}.  ok=false + port listening == STALL, not death.
    $sw = [System.Diagnostics.Stopwatch]::StartNew()
    $ok = $false
    try {
        Invoke-RestMethod "$script:base/api/mission/status" -Headers @{Authorization='Bearer local-verify'} -TimeoutSec $ProbeTimeoutSec | Out-Null
        $ok = $true
    } catch {
        $ok = $false
    }
    $sw.Stop()
    return [pscustomobject]@{ ok = $ok; ms = [int]$sw.ElapsedMilliseconds }
}
function ProbeGw {
    # Kept for callers/tests: boolean form of ProbeGwTimed.
    return (ProbeGwTimed).ok
}
function Sync-GatewayPort {
    $p2 = $DefaultGatewayPort
    if (Test-Path $portFile) {
        $raw = (Get-Content -LiteralPath $portFile -Raw -ErrorAction SilentlyContinue).Trim()
        if ($raw -match '^\d+$') { $p2 = [int]$raw }
    }
    if ($script:gwPort -ne $p2) { Log "gateway port now $p2 (wrapper rotation)" }
    $script:gwPort = $p2
    $script:base = "http://127.0.0.1:$p2"
}
function Get-WrapperProcess {
    $wrapperPath = Join-Path $repo 'build\tmp\gateway_loop.ps1'
    $procs = Get-CimInstance Win32_Process -Filter "Name='powershell.exe' OR Name='pwsh.exe'" -ErrorAction SilentlyContinue
    return @($procs | Where-Object {
        $_.CommandLine -and
        $_.CommandLine.IndexOf($wrapperPath, [System.StringComparison]::OrdinalIgnoreCase) -ge 0
    })
}
$script:wrapperPid = 0
function WrapperRunning {
    # CIM enumeration can lag a just-started powershell; remember the pid we
    # started (and the wrapper's own gateway_wrapper.pid) so the supervisor
    # never spawns a duplicate wrapper.
    if ($script:wrapperPid -gt 0 -and (Get-Process -Id $script:wrapperPid -ErrorAction SilentlyContinue)) { return $true }
    $hits = Get-WrapperProcess
    if ($hits.Count -gt 0) {
        $script:wrapperPid = [int]$hits[0].ProcessId
        return $true
    }
    $pidFile = Join-Path $runDir 'gateway_wrapper.pid'
    if (Test-Path $pidFile) {
        $raw = (Get-Content -LiteralPath $pidFile -Raw -ErrorAction SilentlyContinue).Trim()
        if ($raw -match '^\d+$' -and (Get-Process -Id ([int]$raw) -ErrorAction SilentlyContinue)) {
            $script:wrapperPid = [int]$raw
            return $true
        }
    }
    return $false
}
function Read-WrapperChild {
    if (Test-Path $childFile) {
        try {
            $j = Get-Content -LiteralPath $childFile -Raw -ErrorAction Stop | ConvertFrom-Json
            if ($j -and $j.pid) { return $j }
        } catch {}
    }
    # Fallback for an older wrapper: last "gateway started pid=<pid>" line.
    $wl = Join-Path $runDir 'gateway_loop.log'
    if (Test-Path $wl) {
        try {
            $m = Select-String -Path $wl -Pattern 'gateway started pid=(\d+)' -ErrorAction Stop | Select-Object -Last 1
            if ($m) { return [pscustomobject]@{ pid = [int]$m.Matches[0].Groups[1].Value; bornUtc = $null; port = $null } }
        } catch {}
    }
    return $null
}
function Get-ChildAgeSec {
    param($Child)
    if (-not $Child -or -not $Child.pid) { return $null }
    $pid2 = [int]$Child.pid
    if ($Child.bornUtc) {
        try {
            $born = [datetime]$Child.bornUtc
            $age = [int]((Get-Date).ToUniversalTime() - $born.ToUniversalTime()).TotalSeconds
            if ($age -lt 0) { $age = 0 }
            return $age
        } catch {}
    }
    if (-not $script:childFirstSeen.ContainsKey($pid2)) { $script:childFirstSeen[$pid2] = Get-Date }
    return [int]((Get-Date) - $script:childFirstSeen[$pid2]).TotalSeconds
}
function Invoke-GdbCapture {
    # Read-only stack capture; the exact command that identified the WAL wedge.
    param([int]$TargetPid, [string]$OutFile)
    $lines = New-Object System.Collections.Generic.List[string]
    $lines.Add('# Phoenix ops-hardening stack capture')
    $lines.Add('capturedAt=' + (Get-Date -Format o))
    $lines.Add('targetPid=' + $TargetPid)
    $lines.Add('command=gdb -p ' + $TargetPid + ' -batch -ex "thread apply all bt"')
    $lines.Add('')
    $gdb = Get-Command gdb -ErrorAction SilentlyContinue
    if (-not $gdb) {
        $lines.Add('gdb not found on PATH; capture skipped')
        Set-Content -LiteralPath $OutFile -Value $lines -Encoding utf8
        return
    }
    $lines.Add('gdbPath=' + $gdb.Source)
    $job = Start-Job -ScriptBlock {
        param($Gdb, $Pid2)
        & $Gdb -p $Pid2 -batch -ex "thread apply all bt" 2>&1 | Out-String
    } -ArgumentList $gdb.Source, $TargetPid
    $done = Wait-Job -Job $job -Timeout 45
    if ($done) {
        $out = Receive-Job -Job $job
        if ($out) { $lines.Add($out) }
    } else {
        $lines.Add('gdb attach TIMED OUT after 45s (target may be parked in kernel I/O)')
    }
    Remove-Job -Job $job -Force -ErrorAction SilentlyContinue
    Set-Content -LiteralPath $OutFile -Value $lines -Encoding utf8
}
function Request-Recycle {
    # Ask the WRAPPER to recycle its own child (it owns the pid).  The
    # supervisor never kills the gateway; only the wrapper does.
    param([string]$Reason, [int]$TargetPid, [string]$Detail)
    $alive = $false
    if ($TargetPid -gt 0) {
        $alive = $null -ne (Get-Process -Id $TargetPid -ErrorAction SilentlyContinue)
    }
    if (-not $alive) {
        Log "[recycle-request] skipped reason=$Reason targetPid=$TargetPid (target already gone)"
        return $false
    }
    $req = [pscustomobject]@{
        schema      = 1
        reason      = $Reason
        requestedAt = (Get-Date -Format o)
        requestedBy = "supervisor:$PID"
        targetPid   = $TargetPid
        gatewayPort = $script:gwPort
        detail      = $Detail
    }
    $tmp = Join-Path $runDir 'recycle.request.tmp'
    $req | ConvertTo-Json -Compress | Set-Content -LiteralPath $tmp -Encoding utf8
    Move-Item -LiteralPath $tmp -Destination $recycleFile -Force
    Log "[recycle-request] reason=$Reason targetPid=$TargetPid port=$($script:gwPort) detail=$Detail"
    return $true
}
function Stop-RecordedChild {
    # Only for the case "wrapper gone, its child still alive": the child is an
    # orphan and there is no wrapper to ask.  Kills the RECORDED pid (with a
    # start-time guard against pid reuse) - never by image name.
    param($Child)
    if (-not $Child -or -not $Child.pid) { return }
    $pid2 = [int]$Child.pid
    $proc = Get-Process -Id $pid2 -ErrorAction SilentlyContinue
    if (-not $proc) { Log "recorded child pid=$pid2 already gone"; return }
    if ($Child.bornUtc) {
        try {
            $born = ([datetime]$Child.bornUtc).ToLocalTime()
            $delta = [math]::Abs(($proc.StartTime - $born).TotalSeconds)
            if ($delta -gt 90) {
                Log "recorded child pid=$pid2 start-time mismatch (delta=${delta}s) -> refusing to kill (pid reuse)"
                return
            }
        } catch {}
    }
    Log "stopping recorded orphan child pid=$pid2 (by recorded pid, never by image name)"
    try {
        Stop-Process -Id $pid2 -Force -ErrorAction Stop
        Start-Sleep -Seconds 2
    } catch {
        Log "orphan stop failed pid=$pid2 : $($_.Exception.Message)"
    }
    if (Get-Process -Id $pid2 -ErrorAction SilentlyContinue) {
        Log "TERMINATION-HUNG pid=$pid2 still alive after Stop-Process -Force (kernel I/O); wrapper rotates port on respawn"
    }
}
function Invoke-BootWatchdog {
    param($Child, [int]$AgeSec)
    $childPid = [int]$Child.pid
    $script:bootActionPid = $childPid
    New-Item -ItemType Directory -Force $stacksDir | Out-Null
    $stamp = Get-Date -Format 'yyyyMMdd_HHmmss'
    $stackFile = Join-Path $stacksDir ("boot_{0}_pid{1}.txt" -f $stamp, $childPid)
    Log "[boot-watchdog] port $($script:gwPort) has no listener ageSec=$AgeSec after 'gateway started pid=$childPid' (>${BootWatchdogSec}s) -> gdb capture $stackFile"
    Invoke-GdbCapture -TargetPid $childPid -OutFile $stackFile
    if (Request-Recycle -Reason 'boot-watchdog' -TargetPid $childPid -Detail "no listener on port $($script:gwPort) ${AgeSec}s after gateway start") {
        Log "[boot-watchdog] wrapper recycle requested pid=$childPid (stack=$stackFile)"
        $script:bootActions = $script:bootActions + 1
    }
}
function Check-Gateway {
    $wrapperUp = WrapperRunning
    if (-not $wrapperUp) {
        $child0 = Read-WrapperChild
        if ($child0 -and $child0.pid -and (Get-Process -Id ([int]$child0.pid) -ErrorAction SilentlyContinue)) {
            Log "gateway wrapper not running but recorded child pid=$($child0.pid) is alive -> recycle orphan by recorded pid"
            Stop-RecordedChild $child0
        }
        StartGw
        Start-Sleep -Seconds 1
    }
    $child = Read-WrapperChild
    $childPid = 0
    if ($child -and $child.pid) { $childPid = [int]$child.pid }
    $childAlive = $false
    if ($childPid -gt 0) {
        $childAlive = $null -ne (Get-Process -Id $childPid -ErrorAction SilentlyContinue)
    }
    if ($childAlive -and $script:bootArmedPid -ne $childPid) {
        $script:bootArmedPid = $childPid
        Log "boot watchdog armed pid=$childPid port=$($script:gwPort) bootWatchdogSec=$BootWatchdogSec (recycles only if no listener by deadline)"
    }
    $portUp = GwPortUp $script:gwPort
    if (-not $portUp) {
        # No listener: either still booting or dead.  A single probe never
        # restarts; the wrapper's child is recycled only after the boot
        # watchdog window ("gateway started pid=<pid>" + BootWatchdogSec).
        if ($script:stallCount -gt 0) {
            $script:stallCount = 0
            $script:stallWindowStart = $null
        }
        $ageSec = Get-ChildAgeSec $child
        if ($childAlive -and $ageSec -ne $null -and $ageSec -ge $BootWatchdogSec) {
            if ($script:bootActionPid -ne $childPid) { Invoke-BootWatchdog $child ([int]$ageSec) }
        } elseif ($script:lastDownLoggedPid -ne $childPid) {
            $ageText = 'unknown'
            if ($ageSec -ne $null) { $ageText = "$ageSec" }
            Log "gateway port DOWN pid=$childPid ageSec=$ageText -> boot watch (recycle only after ${BootWatchdogSec}s)"
            $script:lastDownLoggedPid = $childPid
        }
        return
    }
    $script:lastDownLoggedPid = 0
    $r = ProbeGwTimed
    if ($r.ok) {
        if ($script:stallCount -gt 0) {
            Log "gateway recovered after $($script:stallCount) consecutive STALL probe(s) (no restart)"
        }
        $script:stallCount = 0
        $script:stallWindowStart = $null
        if ($LogHealthy) { Log "gateway healthy pid=$childPid port=$($script:gwPort) probeMs=$($r.ms)" }
        return
    }
    # Port listening + request slow == STALL.  2026-11-21 lesson: a single slow
    # probe must NEVER restart a healthy process; only StallThreshold
    # consecutive STALL probes within StallWindowSec ask the wrapper to recycle.
    if ($null -eq $script:stallWindowStart) { $script:stallWindowStart = Get-Date }
    $script:stallCount = $script:stallCount + 1
    $windowSec = [int]((Get-Date) - $script:stallWindowStart).TotalSeconds
    Log "gateway STALL (port listening, request slow) -> no restart (consecutive=$($script:stallCount)/$StallThreshold windowSec=$windowSec latencyMs=$($r.ms) pid=$childPid)"
    if ($script:stallCount -lt $StallThreshold) { return }
    if ($windowSec -gt $StallWindowSec) {
        Log "[stall-action] window ${StallWindowSec}s exceeded; counter restarts at 1 (no restart)"
        $script:stallWindowStart = Get-Date
        $script:stallCount = 1
        return
    }
    if ($script:stallActionPid -eq $childPid -and $childPid -gt 0) {
        Log "[stall-action] suppressed: a recycle was already requested for pid=$childPid"
        return
    }
    New-Item -ItemType Directory -Force $stacksDir | Out-Null
    $stamp = Get-Date -Format 'yyyyMMdd_HHmmss'
    $stackFile = Join-Path $stacksDir ("stall_{0}_pid{1}.txt" -f $stamp, $childPid)
    Invoke-GdbCapture -TargetPid $childPid -OutFile $stackFile
    if (Request-Recycle -Reason 'stall-action' -TargetPid $childPid -Detail "$($script:stallCount) consecutive STALL probes in ${windowSec}s latencyMs=$($r.ms)") {
        Log "[stall-action] $($script:stallCount) consecutive STALL probes -> wrapper recycle pid=$childPid (stack=$stackFile)"
        $script:stallActionPid = $childPid
        $script:stallActions = $script:stallActions + 1
    }
    $script:stallCount = 0
    $script:stallWindowStart = $null
}
function Start8B {
    $env:PATH = 'C:\Program Files\NVIDIA GPU Computing Toolkit\CUDA\v13.5\bin\x64;C:\Program Files\NVIDIA GPU Computing Toolkit\CUDA\v13.5\bin;' + $env:PATH
    # kill only the process that owns port 8082 (never by image name: a name
    # sweep also matches iso/cov instances)
    Get-NetTCPConnection -LocalPort 8082 -State Listen -ErrorAction SilentlyContinue | Select-Object -ExpandProperty OwningProcess -Unique | ForEach-Object { Stop-Process -Id $_ -Force -ErrorAction SilentlyContinue }
    if ($script:eightBProcess) {
        try { $script:eightBProcess.Dispose() } catch {}
        $script:eightBProcess = $null
    }
    if ($script:eightBHandle -ne [IntPtr]::Zero -and $script:exitCodeHelper) {
        try { [PhoenixProcHandle]::CloseHandle($script:eightBHandle) | Out-Null } catch {}
        $script:eightBHandle = [IntPtr]::Zero
    }
    $p = Start-Process -FilePath (Join-Path $repo 'outsides\llamacpp\build-cuda\bin\Release\llama-server.exe') `
        -ArgumentList @('-m', (Join-Path $repo 'GGUF_models\blobs\sha256-667b0c1932bc6ffc593ed1d03f895bf2dc8dc6df21db3042284a6f4416b06a29'), '--host','127.0.0.1','--port','8082','--ctx-size','2048','--parallel','3','--threads','8','--n-gpu-layers','99') `
        -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $runDir '8b.log') -RedirectStandardError (Join-Path $runDir '8b.err.log')
    if ($p) {
        # Keep the Process object alive (do NOT Dispose) and hold our own
        # process handle: with redirection, Process.ExitCode is null in PS 5.1.
        $script:eightBProcess = $p
        $script:eightBPid = $p.Id
        $script:eightBStartedAt = Get-Date
        if ($script:exitCodeHelper) {
            try { $script:eightBHandle = [PhoenixProcHandle]::OpenProcess(0x1000, $false, [uint32]$p.Id) } catch {}
        }
        Log "8B started pid=$($p.Id)"
    }
}
function StartCoder {
    $env:PATH = 'C:\Program Files\NVIDIA GPU Computing Toolkit\CUDA\v13.5\bin\x64;C:\Program Files\NVIDIA GPU Computing Toolkit\CUDA\v13.5\bin;' + $env:PATH
    Get-NetTCPConnection -LocalPort 8093 -State Listen -ErrorAction SilentlyContinue | Select-Object -ExpandProperty OwningProcess -Unique | ForEach-Object { Stop-Process -Id $_ -Force -ErrorAction SilentlyContinue }
    $p = Start-Process -FilePath (Join-Path $repo 'outsides\llamacpp\build-cuda\bin\Release\llama-server.exe') `
        -ArgumentList @('-m', (Join-Path $repo 'GGUF_models\qwen2.5-coder-1.5b-instruct-q4_k_m.gguf'), '--host','127.0.0.1','--port','8093','--ctx-size','2048','--parallel','3','--threads','8','--n-gpu-layers','0','-dev','none') `
        -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $runDir 'coder.log') -RedirectStandardError (Join-Path $runDir 'coder.err.log')
    Log "coder started pid=$($p.Id)"
    if ($p) { $p.Dispose() }
}
function StartGw {
    # Start the ONE respawn wrapper (gateway_loop.ps1); it owns the gateway
    # child and reaps it on every exit, so restarts never leak process
    # handles or inherited listening sockets (the 2026-11-09 zombie pile).
    $existing = Get-WrapperProcess
    if ($existing.Count -gt 0) { Log "gateway wrapper already running pid=$($existing[0].ProcessId)"; return }
    $wrapperPath = Join-Path $repo 'build\tmp\gateway_loop.ps1'
    $argLine = '-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "{0}"' -f $wrapperPath
    $p = Start-Process -FilePath 'powershell' -ArgumentList $argLine -WindowStyle Hidden -PassThru
    if ($p) { $script:wrapperPid = $p.Id }
    Log "gateway wrapper started pid=$($p.Id)"
    if ($p) { $p.Dispose() }
}
function Get-8BCrashLine {
    # A "crash line" = the child itself said why it died.  When there is none,
    # the parent logs the exit code so the disappearance is never silent.
    $markers = 'GGML_ASSERT|terminate called|Access violation|access violation|fatal error|Fatal error|CUDA error|out of memory|OutOfMemory|unhandled exception|Aborted|SIGSEGV|assertion'
    foreach ($name in @('8b.err.log', '8b.log')) {
        $path = Join-Path $runDir $name
        if (-not (Test-Path $path)) { continue }
        try {
            $tail = Get-Content -LiteralPath $path -Tail 40 -ErrorAction Stop
            foreach ($line in $tail) {
                if ($line -match $markers) { return "$name : $line" }
            }
        } catch {}
    }
    return $null
}
function Check8BDeath {
    if (-not $script:eightBProcess) { return }
    $p = $script:eightBProcess
    $exited = $false
    try { $p.Refresh(); $exited = $p.HasExited } catch { $exited = $false }
    if (-not $exited) { return }
    $code = 'unavailable'
    if ($script:exitCodeHelper -and $script:eightBHandle -ne [IntPtr]::Zero) {
        $rawCode = 0
        try {
            if ([PhoenixProcHandle]::GetExitCodeProcess($script:eightBHandle, [ref]$rawCode)) { $code = [int]$rawCode }
        } catch {}
        try { [PhoenixProcHandle]::CloseHandle($script:eightBHandle) | Out-Null } catch {}
        $script:eightBHandle = [IntPtr]::Zero
    } else {
        try { if ($null -ne $p.ExitCode) { $code = [int]$p.ExitCode } } catch {}
    }
    $uptime = ''
    if ($script:eightBStartedAt) { $uptime = ' uptimeSec=' + [int]((Get-Date) - $script:eightBStartedAt).TotalSeconds }
    $crash = Get-8BCrashLine
    if ($crash) {
        Log "8B gone pid=$($script:eightBPid) exitCode=$code$uptime crashLine=`"$crash`" -> restart"
    } else {
        Log "8B gone pid=$($script:eightBPid) exitCode=$code$uptime (no crash line in 8b.err.log/8b.log) -> restart"
    }
    try { $p.Dispose() } catch {}
    $script:eightBProcess = $null
    $script:eightBPid = 0
    $script:eightBStartedAt = $null
}
function HealthCheck {
    Sync-GatewayPort
    if ($Manage8B) {
        if ($script:eightBProcess) { Check8BDeath }
        if (-not (Probe 'http://127.0.0.1:8082/health')) {
            if ($script:eightBProcess) {
                Log '8B health probe failed but recorded child is alive -> restart (existing path)'
            } else {
                Log '8B down -> restart'
            }
            Start8B
            Start-Sleep 60
        }
    }
    if ($ManageCoder) {
        if (-not (Probe 'http://127.0.0.1:8093/health')) { Log 'coder down -> restart'; StartCoder; Start-Sleep 60 }
    }
    Check-Gateway
    $st = Join-Path $repo 'runtime_store\autonomy_state.json'
    if (Test-Path $st) {
        $sz = (Get-Item $st).Length
        if ($sz -gt 100MB) {
            $rot = Join-Path $repo ("runtime_store\autonomy_state.rot-" + (Get-Date -Format 'yyyyMMddHHmmss') + ".json")
            Copy-Item $st $rot -Force
            Log "state rotated ($([math]::Round($sz/1MB,1))MB) -> $rot"
        }
    }
}
function ChatMsg($msg, $sid) {
    $body = @{ message = $msg; sessionId = $sid; maxTokens = 200 } | ConvertTo-Json -Depth 5
    try {
        Invoke-RestMethod "$script:base/api/chat" -Method POST -Headers @{Authorization='Bearer local-verify'} `
            -ContentType 'application/json' -Body $body -TimeoutSec 90 | Out-Null
        return $true
    } catch { return $false }
}
function AssignMission($id, $goal) {
    try {
        $body = @{ id = $id; goal = $goal } | ConvertTo-Json
        Invoke-RestMethod "$script:base/api/mission/assign" -Method POST -Headers @{Authorization='Bearer local-verify'} `
            -ContentType 'application/json' -Body $body -TimeoutSec 20 | Out-Null
        return $true
    } catch { return $false }
}

# ---- parent-side 8B self-test (ops verification; never touches :8082) -----
# Mirrors Start8B exactly, including the file redirection (the case where
# Process.ExitCode is null on PowerShell 5.1 - the whole point of the helper).
if ($SelfTest8B) {
    Log 'selftest-8b: starting dummy child that exits 3 with no crash line'
    $dummy = Start-Process -FilePath 'powershell' -ArgumentList '-NoProfile -Command "Start-Sleep -Milliseconds 300; exit 3"' -WindowStyle Hidden -PassThru `
        -RedirectStandardOutput (Join-Path $runDir '8b.selftest.log') -RedirectStandardError (Join-Path $runDir '8b.selftest.err.log')
    $dummyId = $dummy.Id
    $script:eightBProcess = $dummy
    $script:eightBPid = $dummyId
    $script:eightBStartedAt = Get-Date
    $script:eightBHandle = [IntPtr]::Zero
    if ($script:exitCodeHelper) {
        try { $script:eightBHandle = [PhoenixProcHandle]::OpenProcess(0x1000, $false, [uint32]$dummyId) } catch {}
    }
    Start-Sleep -Seconds 3
    Check8BDeath
    Log "selftest-8b: done (pid=$dummyId); expected an '8B gone ... exitCode=3 (no crash line ...)' line above"
    Write-Output "selftest-8b log=$supLog"
    exit 0
}

# ---- probe-only mode (rehearsal / on-demand verification) ---------------
if ($ProbeEverySec -gt 0) {
    Log "probe-only mode every ${ProbeEverySec}s (rehearsal; Manage8B=$Manage8B ManageCoder=$ManageCoder BootWatchdogSec=$BootWatchdogSec StallThreshold=$StallThreshold/$StallWindowSec s)"
    while ($true) {
        try { HealthCheck } catch { Log "probe-only exception: $($_.Exception.Message)" }
        Start-Sleep -Seconds $ProbeEverySec
    }
}

# ---- the quantity-based phases -------------------------------------------
# train : 60 items (short self-mod + long completion missions + test
#         questions) -> roughly 2 hours of GPU work per round.
# test  : one MMLU eval (40 questions) -> one score record.
# The long missions complete during the train phase and drive adoptElite
# (the evolution), so evolution is exercised inside the train phase.
$shortGoals = @(
    'clarify the surpriseema expected behaviour in active_inference.cpp',
    'add a test for the empty vector in normalizeVector',
    'fix the mission pressure comment in mission_layer.md',
    'document the tokenizer stem fallback in emotion_system.hpp',
    'make the plannedEditCount lround comment exact',
    'add a guard for n<=0 in plannedEditCount'
)
$longGoals = @(
    'write a detailed 1500-character analysis of the active inference loop and its failure modes',
    'write a 2000-character tutorial on the replica trace format and the force identification'
)

Log 'quantity-based supervisor starting'
$phase = 'train'
$phaseDone = 0
$round = 0
$trainItems = 60
$testItems = 40
$item = 0
while ($true) {
    try {
        # follow the wrapper's rotated port
        Sync-GatewayPort
        if ($item -eq 0 -or ($item % 5) -eq 0) { HealthCheck }
        switch ($phase) {
            'train' {
                $round++
                # Backpressure + recycle: missions do not auto-complete (the
                # 8B almost never emits {"done":true}), so keep at most 6
                # Running and retire the oldest ones via /api/mission/report
                # (goalAchieved=false) before assigning new work.  Without this
                # the running set grew to thousands and bloated the state.
                $running = 0
                $runIds = @()
                try {
                    $st = Invoke-RestMethod "$script:base/api/mission/status" -Headers @{Authorization='Bearer local-verify'} -TimeoutSec 10
                    $runIds = @($st.result.missions | Where-Object { $_.stats.mission.state -eq 1 } | ForEach-Object { $_.id })
                    $running = $runIds.Count
                } catch {}
                $oks = 0
                if ($running -ge 6) {
                    # retire the oldest (sorted by id round) to make room
                    $old = @($runIds | Sort-Object { [int](($_ -split '-')[1]) } | Select-Object -First ($running - 2))
                    $running = $running - $old.Count
                    foreach ($rid in $old) {
                        try {
                            Invoke-RestMethod "$script:base/api/mission/report" -Method POST -Headers @{Authorization='Bearer local-verify'} `
                                -ContentType 'application/json' -Body (@{missionId=$rid;goalAchieved=$false;summary="auto-retired"}|ConvertTo-Json) -TimeoutSec 15 | Out-Null
                        } catch {}
                    }
                }
                if ($running -lt 6) {
                    for ($b = 0; $b -lt 2; $b++) {
                        $n = $phaseDone + $b
                        $isLong = ($n % 5 -eq 4)   # every fifth item is a long mission
                        $goal = if ($isLong) { $longGoals[$n % $longGoals.Count] } else { $shortGoals[$n % $shortGoals.Count] }
                        # The iteration tag changes the field text so the expert
                        # re-arms (it trains on a CHANGED goal, throttled 5 min).
                        if (AssignMission "tr-$round-$n" "SELF-MOD: $goal [iter $round-$n]") { $oks++ }
                    }
                }
                try {
                    Invoke-RestMethod "$script:base/api/cognition/autonomy/loop" -Method POST -Headers @{Authorization='Bearer local-verify'} `
                        -ContentType 'application/json' -Body '{"action":"start"}' -TimeoutSec 20 | Out-Null
                } catch {}
                # Parallel chats (fill the remaining slots while the missions run).
                $jobs = @()
                for ($c = 0; $c -lt 1; $c++) {
                    $q = "Question $round-$c : what is $((($round * 60 + $c) % 20) + 1) times 3? Answer with the number."
                    $jobs += Start-Job -ScriptBlock {
                        param($m, $s, $b)
                        try {
                            Invoke-RestMethod "$b/api/chat" -Method POST -Headers @{Authorization='Bearer local-verify'} `
                                -ContentType 'application/json' -Body (@{message=$m;sessionId=$s;maxTokens=200}|ConvertTo-Json) -TimeoutSec 90 | Out-Null
                        } catch {}
                    } -ArgumentList $q, "chat-$round-$c", $script:base
                }
                $jobs | Wait-Job -Timeout 30 | Out-Null
                $jobs | Remove-Job -Force
                $phaseDone += 2
                $item += 2
                Add-Content -Path $trainLog -Value ((Get-Date -Format 'yyyy-MM-dd HH:mm:ss') + " phase=train round=$round batch=2 assigned=$oks chats=3") -Encoding utf8
                if ($phaseDone -ge $trainItems) { Log "train phase complete ($phaseDone items)"; $phase = 'test'; $phaseDone = 0 }
            }
            'test' {
                try {
                    $out = & (Join-Path $repo 'Python314\python.exe') (Join-Path $repo 'tools\mmlu_subset_eval.py') --n $testItems 2>&1 | Out-String
                    $m = [regex]::Match($out, 'baseline mmlu subset: (\d+)/(\d+) = ([\d\.]+)')
                    if ($m.Success) {
                        $rec = @{ ts = (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'); correct = [int]$m.Groups[1].Value; total = [int]$m.Groups[2].Value; score = [double]$m.Groups[3].Value } | ConvertTo-Json -Compress
                        Add-Content -Path $mmluHist -Value $rec -Encoding utf8
                        Log "mmlu $($m.Value)"
                    } else { Log 'mmlu parse failed' }
                } catch { Log "mmlu err: $($_.Exception.Message)" }
                $phaseDone++
                $item++
                if ($phaseDone -ge 1) { $phase = 'train'; $phaseDone = 0 }
            }
        }
    } catch {
        Log "supervisor exception: $($_.Exception.Message)"
    }
}
