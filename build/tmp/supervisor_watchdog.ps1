# v10.1 supervisor watchdog (2026-11-30 silent-exit incident).
# doc/v10.1/supervisor_silent_exit_20261130.md
#
# WHY: the Phoenix supervisor died at 2026-11-30 14:12:37 because the Scheduled
# Task's default ExecutionTimeLimit (PT72H, counted from the 2026-11-27 14:12:37
# start) terminated the process.  Task Scheduler kills silently (no WER, no
# Application/System event, no supervisor log line), so the gateway/wrapper kept
# running orphaned and the training loop stalled at round 7874 for ~7 h.
#
# WHAT THIS DOES (one short check per invocation; scheduled every minute):
#   1. read runtime_store/long_run/supervisor_heartbeat.json
#   2. fresh = process alive AND ts age <= MaxAgeSec (default 120 s)
#   3. if the recorded pid is GONE  -> restart the task immediately (a killed
#      process is detected in <= one scheduler minute, independent of the age)
#   4. if the pid is ALIVE but the beat is older than MaxAgeSec -> wedged
#      supervisor -> write ALERTS/supervisor_stale.json, append to
#      supervisor.log, restart the task
#   5. if the heartbeat file is missing but a supervisor process is running,
#      this is the pre-hardening script (or a just-started one): NO action,
#      just a throttled note (rollout safety - it never kills a legacy run)
#   6. restart-loop protection: at most MaxRestartsPerHour, then a BackoffSec
#      suppression window + ALERTS/supervisor_restart_suppressed.json
#
# It NEVER touches the gateway/frontend/wrapper: it only acts on the
# supervisor Scheduled Task, and only when the supervisor itself is dead or
# stale.  A STOP sentinel (runtime_store/long_run/SUPERVISOR_STOP) disables it.
#
# Exit codes: 0 healthy/skip/none, 2 alert only, 3 restarted, 4 suppressed, 5 error.
param(
    [string]$RepoRoot = '',
    [string]$RunDir = '',
    [string]$TaskName = 'PhoenixSupervisor',
    [int]$MaxAgeSec = 120,
    [int]$GraceSec = 180,
    [int]$MaxRestartsPerHour = 4,
    [int]$BackoffSec = 1800,
    [int]$VerifyRestartSec = 60,
    [switch]$NoRestart,
    [switch]$DryRun,
    [switch]$Json
)
$ErrorActionPreference = 'Continue'
$script:WatchdogVersion = 'v10.1-silentexit-20261130'

# ---- paths -----------------------------------------------------------------
try {
    if (-not $RepoRoot) { $RepoRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..\..') -ErrorAction Stop).Path }
    $repo = (Resolve-Path -LiteralPath $RepoRoot -ErrorAction Stop).Path
} catch {
    [Console]::Error.WriteLine('[fatal] watchdog: cannot resolve repo: ' + $_.Exception.Message)
    exit 5
}
if (-not $RunDir) { $RunDir = Join-Path $repo 'runtime_store\long_run' }
$runDir = $RunDir
$hbFile = Join-Path $runDir 'supervisor_heartbeat.json'
$supLog = Join-Path $runDir 'supervisor.log'
$errLog = Join-Path $runDir 'supervisor.err.log'
$wdLog = Join-Path $runDir 'supervisor_watchdog.log'
$alertDir = Join-Path $runDir 'ALERTS'
$staleAlert = Join-Path $alertDir 'supervisor_stale.json'
$recoveredAlert = Join-Path $alertDir 'supervisor_recovered.json'
$noHbAlert = Join-Path $alertDir 'supervisor_no_heartbeat.json'
$suppressedAlert = Join-Path $alertDir 'supervisor_restart_suppressed.json'
$statePath = Join-Path $runDir 'watchdog_state.json'
$stopPath = Join-Path $runDir 'SUPERVISOR_STOP'
$fatalJson = Join-Path $runDir 'supervisor_fatal.json'
$exitJson = Join-Path $runDir 'supervisor.exit.json'

# ---- helpers ---------------------------------------------------------------
function Append-File {
    param([string]$Path, [string]$Line)
    for ($i = 0; $i -lt 3; $i++) {
        try { Add-Content -LiteralPath $Path -Value $Line -Encoding utf8 -ErrorAction Stop; return $true } catch { Start-Sleep -Milliseconds 40 }
    }
    try {
        $enc = New-Object System.Text.UTF8Encoding($false)
        [System.IO.File]::AppendAllText($Path, $Line + [Environment]::NewLine, $enc)
        return $true
    } catch {}
    try { [Console]::Error.WriteLine($Line) } catch {}
    return $false
}
function WLog {
    param([string]$Message, [string]$Level = 'INFO')
    if ($DryRun) { Write-Output ('[dry-run] ' + $Message); return }
    # keep the watchdog log bounded (~1.4 k checks/day at one check/minute)
    try {
        $fi = Get-Item -LiteralPath $wdLog -ErrorAction SilentlyContinue
        if ($fi -and $fi.Length -gt 2MB) {
            Move-Item -LiteralPath $wdLog -Destination ($wdLog + '.1') -Force -ErrorAction SilentlyContinue
        }
    } catch {}
    [void](Append-File -Path $wdLog -Line ((Get-Date -Format 'yyyy-MM-dd HH:mm:ss') + ' ' + $Level + ' ' + $Message))
}
function Write-SupLogLine {
    # The alert must also be visible in the supervisor's own log (requirement 4).
    param([string]$Message)
    if ($DryRun) { Write-Output ('[dry-run] supervisor.log += ' + $Message); return }
    [void](Append-File -Path $supLog -Line ((Get-Date -Format 'yyyy-MM-dd HH:mm:ss') + ' [watchdog] ' + $Message))
}
function Read-JsonFile {
    param([string]$Path)
    try {
        if (-not (Test-Path -LiteralPath $Path)) { return $null }
        return (Get-Content -LiteralPath $Path -Raw -ErrorAction Stop | ConvertFrom-Json)
    } catch { return $null }
}
function Write-JsonFile {
    param([string]$Path, $Object)
    if ($DryRun) { return $false }
    try {
        $dir = Split-Path -Parent $Path
        if ($dir -and -not (Test-Path -LiteralPath $dir)) { New-Item -ItemType Directory -Force -Path $dir -ErrorAction Stop | Out-Null }
        $tmp = $Path + '.tmp'
        ($Object | ConvertTo-Json -Depth 8) | Set-Content -LiteralPath $tmp -Encoding utf8 -ErrorAction Stop
        Move-Item -LiteralPath $tmp -Destination $Path -Force -ErrorAction Stop
        return $true
    } catch {
        [Console]::Error.WriteLine('[warn] watchdog: cannot write ' + $Path + ': ' + $_.Exception.Message)
        return $false
    }
}
function Test-ProcessForRepo {
    # Match a powershell command line to THIS repo only.  A plain
    # 'supervisor.ps1' substring match would also list isolated/other-repo
    # supervisors (and this watchdog), which would mask a dead local one.
    param([string]$CmdLine)
    if (-not $CmdLine) { return $false }
    if ($CmdLine.IndexOf('supervisor_watchdog', [System.StringComparison]::OrdinalIgnoreCase) -ge 0) { return $false }
    if ($CmdLine.IndexOf('supervisor.ps1', [System.StringComparison]::OrdinalIgnoreCase) -lt 0 -and
        $CmdLine.IndexOf('supervisor_longrun.ps1', [System.StringComparison]::OrdinalIgnoreCase) -lt 0) { return $false }
    if ($CmdLine -match '(?i)-RepoRoot\s+"?([^"]+?)"?(?:\s+-|\s*$)') {
        try { return ((Resolve-Path -LiteralPath $Matches[1].Trim() -ErrorAction Stop).Path -ieq $repo) } catch { return $false }
    }
    # No -RepoRoot: derive the repo from the script path
    #   <repo>\build\tmp\supervisor.ps1      -> up 2
    #   <repo>\tools\supervisor_longrun.ps1  -> up 1
    if ($CmdLine -match '(?i)([A-Z]:\\[^"]*?)\\build\\tmp\\supervisor\.ps1') {
        return ($Matches[1].TrimEnd('\') -ieq $repo)
    }
    if ($CmdLine -match '(?i)([A-Z]:\\[^"]*?)\\tools\\supervisor_longrun\.ps1') {
        return ($Matches[1].TrimEnd('\') -ieq $repo)
    }
    return $false
}
function Get-SupervisorProcesses {
    try {
        $procs = Get-CimInstance Win32_Process -Filter "Name='powershell.exe' OR Name='pwsh.exe'" -ErrorAction SilentlyContinue
    } catch {
        WLog ('CIM enumeration failed: ' + $_.Exception.Message) 'WARN'
        return @()
    }
    return @($procs | Where-Object { Test-ProcessForRepo ([string]$_.CommandLine) })
}
function Get-TaskInfo {
    $ti = [ordered]@{ exists = $false; state = 'unknown'; lastRunTime = $null; lastTaskResult = $null; error = '' }
    try {
        $t = Get-ScheduledTask -TaskName $TaskName -ErrorAction Stop
        $ti.exists = $true
        $ti.state = [string]$t.State
        $i = Get-ScheduledTaskInfo -TaskName $TaskName -ErrorAction SilentlyContinue
        if ($i) {
            try { $ti.lastRunTime = ([datetime]$i.LastRunTime).ToString('o') } catch { $ti.lastRunTime = [string]$i.LastRunTime }
            $ti.lastTaskResult = $i.LastTaskResult
        }
    } catch {
        $ti.error = $_.Exception.Message
    }
    return $ti
}
function Get-Heartbeat {
    $h = [ordered]@{
        exists = $false; path = $hbFile; ts = $null; ageSec = $null; pid = 0
        pidAlive = $false; loop = $null; phase = $null; version = $null; raw = $null; error = ''
    }
    $j = Read-JsonFile $hbFile
    if (-not $j) {
        if (Test-Path -LiteralPath $hbFile) { $h.error = 'heartbeat file present but unparsable' }
        return $h
    }
    $h.exists = $true
    $h.raw = $j
    try { if ($j.pid) { $h.pid = [int]$j.pid } } catch {}
    try { if ($j.loop -ne $null) { $h.loop = [int]$j.loop } } catch {}
    try { if ($j.phase) { $h.phase = [string]$j.phase } } catch {}
    try { if ($j.version) { $h.version = [string]$j.version } } catch {}
    try {
        $raw = [string]$j.ts
        $h.ts = $raw
        if ($raw) {
            $t = [DateTimeOffset]::Parse($raw).UtcDateTime
            $h.ageSec = [int][math]::Round(((Get-Date).ToUniversalTime() - $t).TotalSeconds, 0)
            if ($h.ageSec -lt 0) { $h.ageSec = 0 }
        }
    } catch { $h.error = 'heartbeat ts unparsable' }
    if ($h.pid -gt 0) { $h.pidAlive = ($null -ne (Get-Process -Id $h.pid -ErrorAction SilentlyContinue)) }
    return $h
}
function Get-RestartState {
    $st = [ordered]@{ restarts = @(); lastLegacyLogAt = $null; backoffUntil = $null; lastAction = $null }
    $j = Read-JsonFile $statePath
    if ($j) {
        try { if ($j.restarts) { $st.restarts = @($j.restarts) } } catch {}
        try { if ($j.lastLegacyLogAt) { $st.lastLegacyLogAt = [string]$j.lastLegacyLogAt } } catch {}
        try { if ($j.backoffUntil) { $st.backoffUntil = [string]$j.backoffUntil } } catch {}
    }
    return $st
}
function Save-RestartState {
    param($State)
    Write-JsonFile -Path $statePath -Object ([ordered]@{
        schema         = 'phoenix.supervisor.watchdog.state.v1'
        updatedAt      = (Get-Date).ToString('o')
        restarts       = @($State.restarts)
        lastLegacyLogAt = $State.lastLegacyLogAt
        backoffUntil   = $State.backoffUntil
        lastAction     = $State.lastAction
    }) | Out-Null
}
function Test-RecentRestarts {
    param($State, [int]$WindowSec)
    $cut = (Get-Date).ToUniversalTime().AddSeconds(-1 * $WindowSec)
    $n = 0
    foreach ($r in @($State.restarts)) {
        try {
            $t = [DateTimeOffset]::Parse([string]$r).UtcDateTime
            if ($t -ge $cut) { $n++ }
        } catch {}
    }
    return $n
}

# ---- one watchdog at a time (manual runs must not race the scheduled one) ---
try {
    $sha = [System.Security.Cryptography.SHA1]::Create()
    $key = [System.BitConverter]::ToString($sha.ComputeHash([System.Text.Encoding]::UTF8.GetBytes($repo.ToLowerInvariant()))).Replace('-', '').Substring(0, 12)
    $sha.Dispose()
    $mutex = New-Object System.Threading.Mutex($false, ('Global\PhoenixSupervisorWatchdog_' + $key))
    if (-not $mutex.WaitOne(0)) {
        if ($Json) { [pscustomobject]@{ action = 'skip'; reason = 'another watchdog instance is running' } | ConvertTo-Json -Depth 5 }
        exit 0
    }
} catch {
    WLog ('mutex setup failed (continuing): ' + $_.Exception.Message) 'WARN'
}

# ---- act -------------------------------------------------------------------
$now = Get-Date
$hb = Get-Heartbeat
# @(): a single CimInstance is unwrapped on assignment and .Count becomes $null,
# which once made a live supervisor look absent (caught in the production
# dry-run before activation).  Always count a real array.
$procs = @(Get-SupervisorProcesses)
$procCount = $procs.Count
$task = Get-TaskInfo
$state = Get-RestartState

$action = 'none'
$reason = ''
$stale = $false

if (Test-Path -LiteralPath $stopPath) {
    $action = 'skip'
    $reason = 'SUPERVISOR_STOP sentinel present'
} elseif ($hb.exists) {
    if ($hb.ageSec -eq $null -and -not $hb.error) { $hb.error = 'heartbeat ts missing' }
    if ($hb.error -and $hb.ageSec -eq $null) {
        $action = 'alert'
        $reason = 'heartbeat unreadable: ' + $hb.error
        $stale = $true
    } elseif (-not $hb.pidAlive) {
        $action = 'restart'
        $reason = ('heartbeat pid={0} is GONE (last beat age={1}s loop={2})' -f $hb.pid, $hb.ageSec, $hb.loop)
        $stale = $true
    } elseif ($hb.ageSec -gt $MaxAgeSec) {
        $action = 'restart'
        $reason = ('heartbeat STALE age={0}s > {1}s (pid={2} alive but not beating, loop={3} phase={4})' -f $hb.ageSec, $MaxAgeSec, $hb.pid, $hb.loop, $hb.phase)
        $stale = $true
    } else {
        $action = 'healthy'
        $reason = ('heartbeat fresh age={0}s <= {1}s pid={2} loop={3} phase={4}' -f $hb.ageSec, $MaxAgeSec, $hb.pid, $hb.loop, $hb.phase)
    }
} else {
    # No heartbeat file at all.
    if ($procCount -gt 0) {
        $action = 'legacy_no_heartbeat'
        $reason = ('{0} supervisor process(es) running but no heartbeat file (pre-hardening script or startup race) -> no action' -f $procCount)
    } else {
        $lastRun = $null
        try { if ($task.lastRunTime) { $lastRun = [datetime]$task.lastRunTime } } catch {}
        if ($lastRun -and ((Get-Date) - $lastRun).TotalSeconds -le $GraceSec) {
            $action = 'grace'
            $reason = ('no heartbeat yet, but the task started {0}s ago (< {1}s grace)' -f [int]((Get-Date) - $lastRun).TotalSeconds, $GraceSec)
        } else {
            $action = 'restart'
            $reason = 'no heartbeat file and no supervisor process (task state=' + $task.state + ')'
            $stale = $true
        }
    }
}

# ---- safety interlock (defence in depth) -----------------------------------
# Never restart while ANOTHER live supervisor process exists for this repo:
# the mutex normally makes this impossible, but a race with a manual start must
# not turn into a kill/duplicate loop.  Exception: the wedged-heartbeat case,
# where the recorded pid IS the live process we intend to recycle.
if ($action -eq 'restart') {
    if (-not $hb.exists -and $procCount -gt 0) {
        $action = 'legacy_no_heartbeat'
        $reason = ('safety interlock: {0} live supervisor process(es) for this repo (no heartbeat file) -> no action' -f $procCount)
        $stale = $false
    } elseif ($hb.exists -and -not $hb.pidAlive -and $procCount -gt 0) {
        $action = 'alert'
        $reason = ('safety interlock: heartbeat pid={0} is gone but {1} other supervisor process(es) are alive -> alert only' -f $hb.pid, $procCount)
    }
}

# ---- restart-loop protection ----------------------------------------------
$restartsLastHour = Test-RecentRestarts -State $state -WindowSec 3600
$suppressed = $false
$suppressReason = ''
if ($action -eq 'restart') {
    $backoff = $null
    try { if ($state.backoffUntil) { $backoff = [DateTimeOffset]::Parse([string]$state.backoffUntil).UtcDateTime } } catch {}
    if ($backoff -and (Get-Date).ToUniversalTime() -lt $backoff) {
        $suppressed = $true
        $suppressReason = ('restart backoff active until {0}Z (crash loop guard)' -f $backoff.ToString('o'))
    } elseif ($restartsLastHour -ge $MaxRestartsPerHour) {
        $suppressed = $true
        $suppressReason = ('{0} restarts in the last hour >= {1} (crash loop guard)' -f $restartsLastHour, $MaxRestartsPerHour)
        $state.backoffUntil = (Get-Date).ToUniversalTime().AddSeconds($BackoffSec).ToString('o')
    }
    if ($suppressed) {
        $action = 'alert_restart_suppressed'
        $reason = $reason + ' | ' + $suppressReason
    }
}
if ($NoRestart -and $action -eq 'restart') {
    $action = 'alert_only'
    $reason = $reason + ' | -NoRestart'
}

# ---- alert artefacts -------------------------------------------------------
$alertObject = [ordered]@{
    schema          = 'phoenix.supervisor.stale.v1'
    alert           = 'supervisor_stale'
    detectedAt      = $now.ToString('o')
    detectedBy      = 'supervisor_watchdog.ps1'
    watchdogVersion = $script:WatchdogVersion
    host            = $env:COMPUTERNAME
    task            = $task
    heartbeat       = [ordered]@{
        path     = $hb.path
        exists   = $hb.exists
        ts       = $hb.ts
        ageSec   = $hb.ageSec
        pid      = $hb.pid
        pidAlive = $hb.pidAlive
        loop     = $hb.loop
        phase    = $hb.phase
        version  = $hb.version
        error    = $hb.error
    }
    supervisorProcesses = @($procs | ForEach-Object { [ordered]@{ pid = [int]$_.ProcessId; commandLine = [string]$_.CommandLine } })
    action               = $action
    reason               = $reason
    stale                = $stale
    maxAgeSec            = $MaxAgeSec
    restartsLastHour     = $restartsLastHour
    restartsInState      = @($state.restarts)
    lastFatal            = (Read-JsonFile $fatalJson)
    lastExit             = (Read-JsonFile $exitJson)
    note                 = 'A stale heartbeat means the supervisor process is dead or wedged. The watchdog restarts ONLY the supervisor Scheduled Task; the gateway/frontend/wrapper are never touched.'
}

$restartResult = 'not_attempted'
$restartVerifiedSec = $null
if ($stale -and -not $DryRun) {
    if ($action -eq 'restart') {
        if (-not $task.exists) {
            $restartResult = 'no_task'
            WLog ('cannot restart: scheduled task {0} is not registered' -f $TaskName) 'ERROR'
        } else {
            WLog ('stale: {0}' -f $reason) 'WARN'
            $t = Get-Date
            if ($task.state -eq 'Running') {
                try {
                    Stop-ScheduledTask -TaskName $TaskName -ErrorAction Stop
                    WLog ('Stop-ScheduledTask {0} (state was Running)' -f $TaskName) 'WARN'
                } catch {
                    WLog ('Stop-ScheduledTask failed: ' + $_.Exception.Message) 'ERROR'
                }
                for ($i = 0; $i -lt 20; $i++) {
                    Start-Sleep -Seconds 1
                    if ((Get-TaskInfo).state -ne 'Running') { break }
                }
            }
            try {
                Start-ScheduledTask -TaskName $TaskName -ErrorAction Stop
                WLog ('Start-ScheduledTask {0} issued' -f $TaskName) 'INFO'
                $restartResult = 'started'
            } catch {
                $restartResult = 'start_failed'
                WLog ('Start-ScheduledTask failed: ' + $_.Exception.Message) 'ERROR'
            }
            # verify a fresh heartbeat (or at least a NEW live supervisor process)
            $deadline = (Get-Date).AddSeconds($VerifyRestartSec)
            while ($restartResult -eq 'started' -and (Get-Date) -lt $deadline) {
                Start-Sleep -Seconds 2
                $hb2 = Get-Heartbeat
                if ($hb2.exists -and $hb2.pidAlive -and $hb2.ageSec -ne $null -and $hb2.ageSec -le $MaxAgeSec) {
                    $restartResult = 'verified'
                    $restartVerifiedSec = [int]((Get-Date) - $t).TotalSeconds
                    break
                }
                $p2 = @(Get-SupervisorProcesses)
                if ($p2.Count -gt 0 -and [int]$p2[0].ProcessId -ne [int]$hb.pid) {
                    # process is up, but its heartbeat has not landed yet (or the
                    # heartbeat path is being read from a different RunDir)
                    $restartResult = 'verified_process'
                    $restartVerifiedSec = [int]((Get-Date) - $t).TotalSeconds
                    break
                }
            }
            WLog ('restart result={0} verifiedAfterSec={1}' -f $restartResult, $restartVerifiedSec) 'INFO'
            $state.restarts = @((@($state.restarts) + @($t.ToUniversalTime().ToString('o'))) | Select-Object -Last 50)
            $state.lastAction = 'restart:' + $restartResult
            Save-RestartState $state
        }
    } else {
        # alert_only / suppressed: no restart, but still record the alert
        if ($action -eq 'alert_restart_suppressed') {
            [void](Write-JsonFile -Path $suppressedAlert -Object $alertObject)
            $state.lastAction = 'suppressed'
            Save-RestartState $state
        }
    }
    [void](Write-JsonFile -Path $staleAlert -Object $alertObject)
    Write-SupLogLine ('heartbeat STALE {0} -> {1} ({2})' -f $reason, $action, $restartResult)
} elseif (-not $DryRun) {
    if ($action -eq 'healthy') {
        WLog ('healthy: ' + $reason) 'INFO'
        if (Test-Path -LiteralPath $noHbAlert) {
            # the supervisor now publishes a heartbeat: the pre-hardening
            # "no heartbeat" alert is obsolete
            Remove-Item -LiteralPath $noHbAlert -Force -ErrorAction SilentlyContinue
        }
        if (Test-Path -LiteralPath $staleAlert) {
            Remove-Item -LiteralPath $staleAlert -Force -ErrorAction SilentlyContinue
            [void](Write-JsonFile -Path $recoveredAlert -Object ([ordered]@{
                schema     = 'phoenix.supervisor.recovered.v1'
                recoveredAt = $now.ToString('o')
                detectedBy = 'supervisor_watchdog.ps1'
                heartbeat  = $alertObject.heartbeat
                task       = $task
                note       = 'heartbeat fresh again; stale alert cleared'
            }))
            Write-SupLogLine ('heartbeat RECOVERED age={0}s pid={1} loop={2}' -f $hb.ageSec, $hb.pid, $hb.loop)
            WLog 'stale alert cleared; recovery recorded' 'INFO'
        }
        $state.lastAction = 'healthy'
        Save-RestartState $state
    } elseif ($action -eq 'legacy_no_heartbeat') {
        $last = $null
        try { if ($state.lastLegacyLogAt) { $last = [DateTimeOffset]::Parse([string]$state.lastLegacyLogAt).UtcDateTime } } catch {}
        if (-not $last -or ((Get-Date).ToUniversalTime() - $last).TotalSeconds -ge 600) {
            $state.lastLegacyLogAt = $now.ToUniversalTime().ToString('o')
            Save-RestartState $state
            WLog $reason 'WARN'
            [void](Write-JsonFile -Path $noHbAlert -Object ([ordered]@{
                schema      = 'phoenix.supervisor.no_heartbeat.v1'
                detectedAt  = $now.ToString('o')
                detectedBy  = 'supervisor_watchdog.ps1'
                reason      = $reason
                task        = $task
                processes   = $alertObject.supervisorProcesses
                action      = 'none'
                note        = 'Pre-hardening supervisor (no heartbeat). The watchdog takes no action for this state; it becomes fully active after the next supervisor start with supervisor.ps1 v10.1-silentexit-20261130.'
            }))
        } else {
            $state.lastAction = 'legacy_no_heartbeat'
            Save-RestartState $state
        }
    } else {
        $state.lastAction = $action
        Save-RestartState $state
    }
}

# ---- output ----------------------------------------------------------------
$result = [ordered]@{
    schema          = 'phoenix.supervisor.watchdog.v1'
    checkedAt       = $now.ToString('o')
    watchdogVersion = $script:WatchdogVersion
    taskName        = $TaskName
    action          = $action
    reason          = $reason
    stale           = $stale
    dryRun          = [bool]$DryRun
    heartbeat       = $alertObject.heartbeat
    task            = $task
    supervisorPids  = @($procs | ForEach-Object { [int]$_.ProcessId })
    restartsLastHour = $restartsLastHour
    restartResult   = $restartResult
    restartVerifiedSec = $restartVerifiedSec
    alerts          = [ordered]@{ stale = $staleAlert; recovered = $recoveredAlert; noHeartbeat = $noHbAlert; suppressed = $suppressedAlert }
}
if ($Json) { $result | ConvertTo-Json -Depth 8 } else {
    Write-Output ('watchdog: action={0} reason={1}' -f $action, $reason)
}
switch ($action) {
    'restart' { if ($restartResult -eq 'verified' -or $restartResult -eq 'verified_process' -or $restartResult -eq 'started') { exit 3 } else { exit 5 } }
    'alert' { exit 2 }
    'alert_only' { exit 2 }
    'alert_restart_suppressed' { exit 4 }
    default { exit 0 }
}
