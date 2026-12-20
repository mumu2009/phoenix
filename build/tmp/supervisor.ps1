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
    [switch]$SelfTest8B,
    [switch]$SelfTestFatal,
    # ---- 2026-12-04 watchdog false-positive fix ---------------------------
    [int]$HeartbeatEverySec = 5,    # independent writer cadence
    [switch]$NoHeartbeatWriter,     # fall back to main-loop-only beats
    [int]$EvalMaxSec = 900,         # hard cap for one MMLU eval child
    # verification-only hooks (never enabled by the production task command line)
    [int]$SelfTestBlockSec = 0,     # simulate a blocking call (writer still beats)
    [int]$SelfTestAgeSec = 0,       # pretend the last main-loop progress was N s ago
    [int]$SelfTestEvalSec = 0,      # run Invoke-BoundedCommand against a sleeping child
    [string]$SelfTestPhase = 'mmlu',
    # ---- ShortGoal code bridge (off by default; MVP copy only) ------------
    [switch]$CodeBridge,            # route SELF-MOD shortGoals to the full-copy edit path
    [string]$CodeBridgeRoot = '',   # bridge harness dir (default tools\code_bridge)
    [string]$CodeBridgeWorkspace = '', # full-copy tree to edit (default: this repo)
    [int]$CodeBridgeMaxItems = 1,   # 0 = unlimited; 1 bounds the MVP proof
    [string]$CodeBridgeBEvaluation = '' # optional B evidence JSON for adoptElite
)
# v10.1 SILENT-EXIT FIX (2026-11-30 incident, doc/v10.1/supervisor_silent_exit_20261130.md)
# --------------------------------------------------------------------------------
# The 2026-11-30 14:04 silent death was NOT a script bug: the Scheduled Task
# killed the process at 14:12:37 = start (2026-11-27 14:12:37) + the task's
# default ExecutionTimeLimit of 72 h.  Task Scheduler terminates the process
# without WER/event/error lines, so the old script could not see it coming.
# This version makes any exit provable and recovery automatic:
#   1. top-level trap + main try/catch: every terminating error is written to
#      supervisor.err.log (type/message/stack/position) and supervisor.log,
#      then the process exits with a DISTINCT code (90 = fatal, 91 = bootstrap,
#      95 = heartbeat failure);
#   2. supervisor_heartbeat.json is rewritten every loop AND inside every long
#      wait (so a wedged supervisor is detectable, not just a dead one);
#   3. startup banner records pid/version/PSVersion/script/cmdline;
#   4. fragile calls (Set-Location, file IO, ConvertFrom-Json, Start-Process,
#      auth headers, Start-Job/Remove-Job) are individually guarded + logged.
#
# 'Continue' is kept on purpose: the existing cmdlet flow relies on
# non-terminating errors, and a global 'Stop' would change production
# behaviour.  Only terminating errors can end the process; those are covered
# by the trap + try/catch.
#
# v10.1 WATCHDOG FALSE-POSITIVE FIX (2026-12-04 incident,
# doc/v10.1/watchdog_false_positive_20261204.md)
# --------------------------------------------------------------------------------
# 2026-12-04 01:08:29: the 1-minute watchdog restart a HEALTHY supervisor
# (pid 19740) because its heartbeat said "STALE age=137s > 120s phase=mmlu".
# The heartbeat was published only by the main loop thread, and the MMLU phase
# calls a python eval SYNCHRONOUSLY with no beat in between (line "& $pythonExe
# ... mmlu_subset_eval.py"), so any eval longer than 120 s looked like a wedge.
# The restart reset the training loop (training.log round 7110 -> 1).
# This version makes the beat independent of the main loop:
#   1. a BACKGROUND job rewrites supervisor_heartbeat.json every
#      HeartbeatEverySec (default 5 s) from shared state
#      (supervisor_state.json: phase/busy/last-progress), so a blocked call
#      cannot stall the beat;
#   2. the beat carries busy + progressAgeSec, so the watchdog can still tell a
#      busy-but-progressing supervisor from a genuinely wedged one (the writer
#      can never mask a dead main loop);
#   3. the MMLU call is now bounded and polled (Invoke-BoundedCommand): it beats
#      every 5 s while the eval runs and kills the child at EvalMaxSec (900 s)
#      instead of blocking forever;
#   4. the main loop keeps publishing its own beat as a fallback, so a failed
#      writer only degrades the beat to the old (loop-rate) behaviour.
$Manage8B = -not $No8B
$ManageCoder = -not $NoCoder
$ErrorActionPreference = 'Continue'
$script:SupVersion = 'v10.1-fpfix-20261204'
$script:SupStartedAt = Get-Date
$script:Loop = 0
$script:LogCount = 0
$script:LogWarnAt = @{}
$script:HeartbeatCount = 0
# ---- shared state published to the independent heartbeat writer ------------
$script:PhaseNow = 'startup'
$script:PhaseStartedAt = Get-Date
$script:BusyActive = $false
$script:BusySince = $null
$script:ProgressAt = Get-Date
$script:ProgressLabel = 'startup'
$script:HbWriterJob = $null
$script:HbWriterMode = 'off'

# ---- bootstrap: resolve repo + run dir BEFORE anything can throw unlogged --
# If even this fails there is no log destination, so it must be loud on stderr
# and exit with a distinct code - never a silent exit.
$script:RepoRootPath = ''
try {
    if ($RepoRoot) {
        $script:RepoRootPath = (Resolve-Path -LiteralPath $RepoRoot -ErrorAction Stop).Path
    } else {
        $script:RepoRootPath = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..\..') -ErrorAction Stop).Path
    }
    Set-Location -LiteralPath $script:RepoRootPath -ErrorAction Stop
} catch {
    [Console]::Error.WriteLine('[fatal] supervisor bootstrap: cannot resolve repo (RepoRoot=' + $RepoRoot +
        ' PSScriptRoot=' + $PSScriptRoot + '): ' + $_.Exception.Message)
    exit 91
}
$repo = $script:RepoRootPath
$runDir = Join-Path $repo 'runtime_store\long_run'
try {
    if (-not (Test-Path -LiteralPath $runDir)) {
        New-Item -ItemType Directory -Force -Path $runDir -ErrorAction Stop | Out-Null
    }
} catch {
    [Console]::Error.WriteLine('[fatal] supervisor bootstrap: cannot create ' + $runDir + ': ' + $_.Exception.Message)
    exit 91
}
$supLog = Join-Path $runDir 'supervisor.log'
$supErrLog = Join-Path $runDir 'supervisor.err.log'
$fatalJson = Join-Path $runDir 'supervisor_fatal.json'
$exitJson = Join-Path $runDir 'supervisor.exit.json'
$heartbeatFile = Join-Path $runDir 'supervisor_heartbeat.json'
$alertDir = Join-Path $runDir 'ALERTS'
$mmluHist = Join-Path $runDir 'mmlu_history.jsonl'
$trainLog = Join-Path $runDir 'training.log'
# v10.1 SECURITY FINDING B: protected /api/* calls use a signed internal token
# (auth.jwtSecret, aud=internal) instead of the retired "local-verify" prefix
# token.  Liveness probes use the unauthenticated /api/health allowlist.
$opsAuthHelper = Join-Path $PSScriptRoot 'phoenix_ops_auth.ps1'
if (Test-Path -LiteralPath $opsAuthHelper) {
    try { . $opsAuthHelper } catch {
        # Log() is defined below; record on stderr now, the banner repeats it.
        [Console]::Error.WriteLine('[warn] ops auth helper failed to load: ' + $_.Exception.Message)
    }
}

# ---- logging that can never throw (a throw here used to be the silent exit) --
function Append-LogFile {
    param([string]$Path, [string]$Line)
    for ($i = 0; $i -lt 3; $i++) {
        try {
            Add-Content -LiteralPath $Path -Value $Line -Encoding utf8 -ErrorAction Stop
            return $true
        } catch {
            Start-Sleep -Milliseconds 40
        }
    }
    try {
        $enc = New-Object System.Text.UTF8Encoding($false)
        [System.IO.File]::AppendAllText($Path, $Line + [Environment]::NewLine, $enc)
        return $true
    } catch {}
    try { [Console]::Error.WriteLine($Line) } catch {}
    return $false
}
function Log {
    param([string]$Message)
    $line = (Get-Date -Format 'yyyy-MM-dd HH:mm:ss') + ' ' + $Message
    # [void]: never leak a boolean into the caller's output stream (functions
    # such as Start8B/StartCoder are used in boolean context).
    [void](Append-LogFile -Path $supLog -Line $line)
    $script:LogCount = $script:LogCount + 1
}
function LogThrottled {
    # Bounded-frequency logging for per-loop failure paths (corrupt JSON,
    # failed probe, ...) so a broken input cannot flood/rotate the log away.
    param([string]$Key, [int]$EverySec, [string]$Message)
    $now = Get-Date
    $last = [datetime]'2000-01-01'
    if ($script:LogWarnAt.ContainsKey($Key)) { $last = $script:LogWarnAt[$Key] }
    if (($now - $last).TotalSeconds -lt $EverySec) { return }
    $script:LogWarnAt[$Key] = $now
    Log $Message
}

# ---- fatal record: exception + script stack + position, then distinct exit --
function Write-FatalRecord {
    param($ErrorRecord, [string]$Origin = 'unknown', [int]$Code = 90)
    $type = 'unknown'; $msg = 'unknown'; $stack = ''; $pos = ''; $cat = ''
    try {
        if ($ErrorRecord -and $ErrorRecord.Exception) {
            $type = $ErrorRecord.Exception.GetType().FullName
            $msg = $ErrorRecord.Exception.Message
        }
    } catch {}
    try { if ($ErrorRecord -and $ErrorRecord.ScriptStackTrace) { $stack = $ErrorRecord.ScriptStackTrace } } catch {}
    try { if ($ErrorRecord -and $ErrorRecord.CategoryInfo) { $cat = [string]$ErrorRecord.CategoryInfo.Category } } catch {}
    try { if ($ErrorRecord -and $ErrorRecord.InvocationInfo) { $pos = [string]$ErrorRecord.InvocationInfo.PositionMessage } } catch {}
    $now = Get-Date
    # 1) operator-visible one-liner + position in supervisor.log
    Log ('[fatal] origin={0} exitCode={1} type={2} message={3}' -f $Origin, $Code, $type, $msg)
    if ($pos) { Log ('[fatal] position: ' + (($pos -replace '\s+', ' ').Trim())) }
    # 2) full block (with stack) in supervisor.err.log
    $block = @(
        '==== ' + $now.ToString('o') + ' FATAL origin=' + $Origin + ' exitCode=' + $Code + ' ====',
        'pid=' + $PID,
        'version=' + $script:SupVersion,
        'loop=' + $script:Loop,
        'heartbeatCount=' + $script:HeartbeatCount,
        'repo=' + $repo,
        'script=' + $PSCommandPath,
        'cmdline=' + ([Environment]::CommandLine),
        'exceptionType=' + $type,
        'category=' + $cat,
        'message=' + $msg,
        'position=' + (($pos -replace '\s+', ' ').Trim()),
        'scriptStackTrace:',
        $stack
    ) -join [Environment]::NewLine
    Append-LogFile -Path $supErrLog -Line $block
    # 3) machine-readable record for the watchdog / post-mortems
    $rec = [ordered]@{
        schema        = 'phoenix.supervisor.fatal.v1'
        ts            = $now.ToString('o')
        tsUnix        = ([DateTimeOffset]$now).ToUnixTimeSeconds()
        pid           = $PID
        version       = $script:SupVersion
        origin        = $Origin
        exitCode      = $Code
        loop          = $script:Loop
        phase         = $script:Phase
        exceptionType = $type
        category      = $cat
        message       = $msg
        position      = (($pos -replace '\s+', ' ').Trim())
        scriptStackTrace = $stack
        repo          = $repo
        script        = $PSCommandPath
        cmdline       = [Environment]::CommandLine
    }
    try {
        $text = $rec | ConvertTo-Json -Depth 6
        Set-Content -LiteralPath $fatalJson -Value $text -Encoding utf8 -ErrorAction Stop
        Set-Content -LiteralPath $exitJson -Value $text -Encoding utf8 -ErrorAction Stop
    } catch {
        try { [Console]::Error.WriteLine('[fatal] could not persist fatal JSON: ' + $_.Exception.Message) } catch {}
    }
}
# Top-level trap: installed BEFORE the mutex/main body so any terminating error
# from any scope (including a cmdlet with -ErrorAction Stop, a .NET method, or
# a throw inside a catch block) is logged and exits 90.
trap {
    Write-FatalRecord -ErrorRecord $_ -Origin 'trap' -Code 90
    exit 90
}

# ---- heartbeat: independent background writer + main-loop fallback --------
# doc/v10.1/watchdog_false_positive_20261204.md
# The main loop writes supervisor_state.json (phase, busy lease, last-progress
# timestamp) and one beat of its own.  A separate Start-Job process rewrites
# supervisor_heartbeat.json every HeartbeatEverySec from that state, so a
# synchronous call that blocks the main loop (the MMLU python eval, a slow
# llama batch, a gdb capture) can no longer make the supervisor look wedged.
# busy + progressAgeSec are published so the watchdog can still tell "busy and
# progressing" from "wedged while the writer keeps beating" - the writer can
# never mask a dead main loop.
$script:StateFile = Join-Path $runDir 'supervisor_state.json'

function Write-SupState {
    # Shared state for the background writer.  Best effort ONLY: a failed state
    # write must never end the supervisor (the main loop still beats itself).
    $now = Get-Date
    $busySec = 0
    if ($script:BusySince) {
        try { $busySec = [int]($now - $script:BusySince).TotalSeconds } catch { $busySec = 0 }
        if ($busySec -lt 0) { $busySec = 0 }
    }
    $st = [ordered]@{
        schema            = 'phoenix.supervisor.state.v1'
        ts                = $now.ToString('o')
        updatedUnix       = ([DateTimeOffset]$now).ToUnixTimeSeconds()
        pid               = $PID
        loop              = $script:Loop
        phase             = $script:PhaseNow
        phaseStartedUnix  = ([DateTimeOffset]$script:PhaseStartedAt).ToUnixTimeSeconds()
        busy              = [bool]$script:BusyActive
        busySec           = $busySec
        progressUnix      = ([DateTimeOffset]$script:ProgressAt).ToUnixTimeSeconds()
        progressLabel     = $script:ProgressLabel
        version           = $script:SupVersion
        gwPort            = $script:gwPort
        heartbeatEverySec = $HeartbeatEverySec
    }
    $text = ''
    try { $text = $st | ConvertTo-Json -Compress } catch { return }
    $tmp = $script:StateFile + '.' + $PID + '.tmp'
    for ($i = 0; $i -lt 3; $i++) {
        try {
            Set-Content -LiteralPath $tmp -Value $text -Encoding utf8 -ErrorAction Stop
            Move-Item -LiteralPath $tmp -Destination $script:StateFile -Force -ErrorAction Stop
            return
        } catch { Start-Sleep -Milliseconds 30 }
    }
}

function Set-SupPhase {
    # Declare what the main loop is about to do so the background writer keeps
    # publishing it while the loop is blocked inside the call.
    param([string]$Phase, [string]$Label = '', [switch]$Busy, [switch]$NotBusy)
    $now = Get-Date
    if ($Phase -and $Phase -ne $script:PhaseNow) {
        $script:PhaseNow = $Phase
        $script:PhaseStartedAt = $now
    }
    if ($Busy -and -not $script:BusyActive) { $script:BusySince = $now }
    if ($Busy) { $script:BusyActive = $true }
    if ($NotBusy) { $script:BusyActive = $false; $script:BusySince = $null }
    if ($Label) { $script:ProgressLabel = $Label }
    $script:ProgressAt = $now
    Write-SupState
}

function Write-Heartbeat {
    param([string]$Phase = '')
    $script:HeartbeatCount = $script:HeartbeatCount + 1
    $now = Get-Date
    if ($Phase) {
        if ($Phase -ne $script:PhaseNow) { $script:PhaseNow = $Phase; $script:PhaseStartedAt = $now }
        $script:ProgressAt = $now
        $script:ProgressLabel = $Phase
    }
    $busySec = 0
    if ($script:BusySince) {
        try { $busySec = [int]($now - $script:BusySince).TotalSeconds } catch { $busySec = 0 }
        if ($busySec -lt 0) { $busySec = 0 }
    }
    # A main-loop beat IS progress: refresh the shared state first so the
    # background writer cannot publish a stale progress timestamp.
    Write-SupState
    $hb = [ordered]@{
        schema         = 'phoenix.supervisor.heartbeat.v1'
        ts             = $now.ToString('o')
        tsUnix         = ([DateTimeOffset]$now).ToUnixTimeSeconds()
        pid            = $PID
        loop           = $script:Loop
        phase          = $Phase
        beat           = $script:HeartbeatCount
        startedAt      = $script:SupStartedAt.ToString('o')
        uptimeSec      = [int]($now - $script:SupStartedAt).TotalSeconds
        version        = $script:SupVersion
        repo           = $repo
        script         = $PSCommandPath
        gwPort         = $script:gwPort
        logCount       = $script:LogCount
        phaseStartedAt = $script:PhaseStartedAt.ToString('o')
        busy           = [bool]$script:BusyActive
        busySec        = $busySec
        progressTs     = $script:ProgressAt.ToString('o')
        progressAgeSec = 0
        writer         = 'main'
        writerPid      = $PID
        mainLoop       = $true
    }
    $text = ''
    try { $text = $hb | ConvertTo-Json -Compress } catch {}
    if (-not $text) { $text = '{"schema":"phoenix.supervisor.heartbeat.v1","pid":' + $PID + ',"loop":' + $script:Loop + '}' }
    # Two writers share this file (main loop + background job): retry a lost
    # replace race instead of treating it as a fatal heartbeat failure.
    $tmp = $heartbeatFile + '.' + $PID + '.main.tmp'
    $lastErr = $null
    for ($i = 0; $i -lt 5; $i++) {
        try {
            Set-Content -LiteralPath $tmp -Value $text -Encoding utf8 -ErrorAction Stop
            Move-Item -LiteralPath $tmp -Destination $heartbeatFile -Force -ErrorAction Stop
            return
        } catch {
            $lastErr = $_
            Start-Sleep -Milliseconds 50
        }
    }
    # Liveness cannot be published => fatal (loud), never stall silently.
    Write-FatalRecord -ErrorRecord $lastErr -Origin 'heartbeat' -Code 95
    exit 95
}

function Start-HeartbeatWriter {
    param([string]$Why = 'startup')
    if ($NoHeartbeatWriter) {
        $script:HbWriterMode = 'disabled'
        if ($Why -eq 'startup') { Log 'background heartbeat writer DISABLED (-NoHeartbeatWriter): the beat depends on the main loop again' }
        return $false
    }
    try {
        $script:HbWriterJob = Start-Job -Name ('phoenix-hb-' + $PID) -ArgumentList @(
            [int]$PID,
            [string]$heartbeatFile,
            [string]$script:StateFile,
            [string]$script:SupStartedAt.ToString('o'),
            [string]$script:SupVersion,
            [string]$repo,
            [string]$PSCommandPath,
            [int]$HeartbeatEverySec
        ) -ScriptBlock {
            param($SupPid, $HbFile, $StateFile, $StartedAtIso, $Version, $RepoPath, $ScriptPath, $IntervalSec)
            # Independent heartbeat writer.  Self-contained on purpose: it has
            # its own runspace, must not trust the main loop to be responsive,
            # and must exit as soon as its parent is gone (no orphan writer).
            if (-not $IntervalSec -or $IntervalSec -lt 1) { $IntervalSec = 5 }
            $startDto = [DateTimeOffset]::Parse($StartedAtIso)
            $epoch = [DateTimeOffset]'1970-01-01T00:00:00Z'
            $beat = 0
            $tmp = $HbFile + '.' + $SupPid + '.bg.tmp'
            $lastGood = $null
            $stateFails = 0
            while ($true) {
                try {
                    if ($null -eq (Get-Process -Id $SupPid -ErrorAction SilentlyContinue)) { return }
                } catch { return }
                $st = $null
                try {
                    if (Test-Path -LiteralPath $StateFile) {
                        $st = Get-Content -LiteralPath $StateFile -Raw -ErrorAction Stop | ConvertFrom-Json
                    }
                } catch { $st = $null }
                if ($st) {
                    $lastGood = $st
                    $stateFails = 0
                } else {
                    # A failed read must NOT fake progress: reuse the last good
                    # state so progressAge keeps growing (an unreadable state
                    # file is logged, not turned into progressAge=0).
                    $stateFails = $stateFails + 1
                    $st = $lastGood
                }
                $now = Get-Date
                $beat = $beat + 1
                $phase = ''
                $loop = 0
                $busy = $false
                $progressAge = $null
                $progressTs = $null
                $phaseStartedAt = $null
                $gwPort = 0
                if ($st) {
                    try { if ($st.phase) { $phase = [string]$st.phase } } catch {}
                    try { if ($null -ne $st.loop) { $loop = [int]$st.loop } } catch {}
                    try { if ($st.busy) { $busy = [bool]$st.busy } } catch {}
                    try { if ($st.gwPort) { $gwPort = [int]$st.gwPort } } catch {}
                    try {
                        if ($st.progressUnix) {
                            $p = $epoch.AddSeconds([int64]$st.progressUnix).LocalDateTime
                            $progressTs = $p.ToString('o')
                            $progressAge = [int]($now - $p).TotalSeconds
                        }
                    } catch {}
                    try {
                        if ($st.phaseStartedUnix) {
                            $phaseStartedAt = $epoch.AddSeconds([int64]$st.phaseStartedUnix).LocalDateTime.ToString('o')
                        }
                    } catch {}
                }
                if ($progressAge -ne $null -and $progressAge -lt 0) { $progressAge = 0 }
                $uptime = 0
                try { $uptime = [int]($now.ToUniversalTime() - $startDto.UtcDateTime).TotalSeconds } catch {}
                $hb = [ordered]@{
                    schema         = 'phoenix.supervisor.heartbeat.v1'
                    ts             = $now.ToString('o')
                    tsUnix         = ([DateTimeOffset]$now).ToUnixTimeSeconds()
                    pid            = $SupPid
                    loop           = $loop
                    phase          = $phase
                    beat           = $beat
                    startedAt      = $StartedAtIso
                    uptimeSec      = $uptime
                    version        = $Version
                    repo           = $RepoPath
                    script         = $ScriptPath
                    gwPort         = $gwPort
                    logCount       = 0
                    phaseStartedAt = $phaseStartedAt
                    busy           = $busy
                    busySec        = 0
                    progressTs     = $progressTs
                    progressAgeSec = $progressAge
                    writer         = 'background'
                    writerPid      = $PID
                    mainLoop       = $false
                }
                $text = ''
                try { $text = $hb | ConvertTo-Json -Compress } catch { $text = '' }
                if ($text) {
                    for ($i = 0; $i -lt 4; $i++) {
                        try {
                            Set-Content -LiteralPath $tmp -Value $text -Encoding utf8 -ErrorAction Stop
                            Move-Item -LiteralPath $tmp -Destination $HbFile -Force -ErrorAction Stop
                            break
                        } catch { Start-Sleep -Milliseconds 60 }
                    }
                }
                Start-Sleep -Seconds $IntervalSec
            }
        }
        $script:HbWriterMode = 'background'
        if ($Why -eq 'startup') { Log ('background heartbeat writer started (every {0}s, job={1})' -f $HeartbeatEverySec, $script:HbWriterJob.Id) }
        return $true
    } catch {
        $script:HbWriterJob = $null
        $script:HbWriterMode = 'failed'
        Log ("background heartbeat writer FAILED to start: {0} (falling back to main-loop beats)" -f $_.Exception.Message)
        return $false
    }
}

function Confirm-HeartbeatWriter {
    # Called once per loop (~30 s): restart the writer if it died, so a failed
    # job degrades to the old beat rate instead of silently losing the beat.
    if ($NoHeartbeatWriter) { return }
    $j = $script:HbWriterJob
    if (-not $j) { [void](Start-HeartbeatWriter -Why 'recover'); return }
    $state = 'Unknown'
    # NOTE: PSRemotingJob (Start-Job) has NO Refresh() method - calling it throws
    # and would make this function recreate the writer on every loop.  State is
    # maintained by the job machinery; just read it.
    try { $state = [string]$j.State } catch { $state = 'Unknown' }
    if ($state -eq 'Running' -or $state -eq 'NotStarted') { return }
    Log ("heartbeat writer job state={0} -> restarting it" -f $state)
    try { Remove-Job -Job $j -Force -ErrorAction SilentlyContinue } catch {}
    $script:HbWriterJob = $null
    if (-not (Start-HeartbeatWriter -Why 'recover')) {
        Log 'heartbeat writer unavailable: main-loop beats only (watchdog remains phase-aware)'
    }
}

function Stop-HeartbeatWriter {
    $j = $script:HbWriterJob
    if (-not $j) { return }
    $script:HbWriterJob = $null
    try { Stop-Job -Job $j -ErrorAction SilentlyContinue } catch {}
    try { Remove-Job -Job $j -Force -ErrorAction SilentlyContinue } catch {}
}

function Invoke-BoundedCommand {
    # Run ONE external command with a hard time cap while the heartbeat keeps
    # being published.  This replaces the old unbounded
    #   $out = & $pythonExe $mmluScript --n 40 2>&1 | Out-String
    # which blocked the only heartbeat publisher for the whole MMLU eval (the
    # 2026-12-04 false restart).
    param(
        [string]$FilePath,
        [string[]]$Arguments,
        [int]$MaxSec,
        [string]$Phase = 'eval',
        [string]$Tag = 'eval'
    )
    $result = [pscustomobject]@{ text = ''; exitCode = $null; timedOut = $false; error = ''; sec = 0 }
    $tmpDir = Join-Path $runDir 'eval_tmp'
    try { if (-not (Test-Path -LiteralPath $tmpDir)) { New-Item -ItemType Directory -Force -Path $tmpDir -ErrorAction Stop | Out-Null } } catch {}
    $stamp = Get-Date -Format 'yyyyMMdd_HHmmss_fff'
    $outFile = Join-Path $tmpDir ("{0}_{1}.out" -f $Tag, $stamp)
    $errFile = $outFile + '.err'
    $argLine = (@($Arguments) | ForEach-Object {
        $a = [string]$_
        if ($a -match '[\s"]') { '"' + ($a -replace '"', '\"') + '"' } else { $a }
    }) -join ' '
    $sw = [System.Diagnostics.Stopwatch]::StartNew()
    $p = $null
    try {
        $p = Start-Process -FilePath $FilePath -ArgumentList $argLine -WorkingDirectory $repo -WindowStyle Hidden -PassThru `
            -RedirectStandardOutput $outFile -RedirectStandardError $errFile -ErrorAction Stop
    } catch {
        $result.error = $_.Exception.Message
        Log ("[$Tag] start FAILED: " + $_.Exception.Message)
        return $result
    }
    while ($true) {
        $exited = $false
        try { $p.Refresh(); $exited = [bool]$p.HasExited } catch { $exited = $true }
        if ($exited) { break }
        if ($sw.Elapsed.TotalSeconds -ge $MaxSec) { $result.timedOut = $true; break }
        Start-SleepHeartbeat -Seconds 5 -Phase $Phase
    }
    if ($result.timedOut) {
        try {
            Stop-Process -Id $p.Id -Force -ErrorAction Stop
            Log ("[{0}] exceeded {1}s -> killed pid={2}" -f $Tag, $MaxSec, $p.Id)
        } catch {
            Log ("[{0}] exceeded {1}s and kill FAILED: {2}" -f $Tag, $MaxSec, $_.Exception.Message)
        }
        Start-Sleep -Seconds 1
    }
    $sw.Stop()
    $result.sec = [int]$sw.Elapsed.TotalSeconds
    try { $result.exitCode = $p.ExitCode } catch {}
    $text = ''
    try { if (Test-Path -LiteralPath $outFile) { $text = [System.IO.File]::ReadAllText($outFile) } } catch {}
    try {
        if (Test-Path -LiteralPath $errFile) {
            $err = [System.IO.File]::ReadAllText($errFile)
            if ($err) { $text = $text + $err }
        }
    } catch {}
    $result.text = $text
    foreach ($f in @($outFile, $errFile)) { try { Remove-Item -LiteralPath $f -Force -ErrorAction SilentlyContinue } catch {} }
    return $result
}

function Start-SleepHeartbeat {
    # Sleep in <=5 s slices, refreshing the heartbeat so long health-check
    # restarts (60 s llama-server boots, 45 s gdb capture, ...) never look
    # stale to the watchdog.
    param([int]$Seconds, [string]$Phase = 'sleep')
    $deadline = (Get-Date).AddSeconds($Seconds)
    while ($true) {
        Write-Heartbeat $Phase
        $remain = [int][math]::Ceiling(($deadline - (Get-Date)).TotalSeconds)
        if ($remain -le 0) { break }
        Start-Sleep -Seconds ([math]::Max(1, [math]::Min(5, $remain)))
    }
}

# ---- main body: any terminating error here is logged and exits 90 ----------
try {
$script:gwPort = $DefaultGatewayPort
# The gateway wrapper rotates ports when a dead process leaks its listening
# socket; read the live port so every API call follows the gateway.
$portFile = Join-Path $runDir 'port.txt'
$recycleFile = Join-Path $runDir 'recycle.request'
$childFile = Join-Path $runDir 'gateway_child.json'
$stacksDir = Join-Path $runDir 'stacks'

$script:gwPort = $DefaultGatewayPort
$script:base = "http://127.0.0.1:$DefaultGatewayPort"
$script:Phase = 'startup'
$script:stallCount = 0
$script:stallWindowStart = $null
$script:stallActionPid = 0
$script:stallActions = 0
$script:bootActionPid = 0
$script:bootActions = 0
$script:bootArmedPid = 0
$script:lastDownLoggedPid = -1
$script:childFirstSeen = @{}

# ---- startup banner: proves WHO started WHICH script WHEN ------------------
# (Task Scheduler's own log is disabled on this host; this is the only
# durable record of a process start.)
Log ('=== supervisor starting === version={0} pid={1} ps={2} repo={3}' -f $script:SupVersion, $PID, $PSVersionTable.PSVersion.ToString(), $repo)
try { Log ('script=' + $PSCommandPath) } catch {}
try { Log ('cmdline=' + [Environment]::CommandLine) } catch {}
Log ('heartbeat={0} supervisorLog={1} fatalLog={2}' -f $heartbeatFile, $supLog, $supErrLog)
Log ('manage8B={0} manageCoder={1} probeEverySec={2} mutex={3} bootWatchdogSec={4}' -f $Manage8B, $ManageCoder, $ProbeEverySec, $MutexName, $BootWatchdogSec)
# NOTE: the heartbeat is published only AFTER the single-instance guard.  A
# duplicate instance must never overwrite the live heartbeat with its own pid
# (the watchdog would read "pid gone" and restart a perfectly healthy
# supervisor).

# Single instance guard: two supervisors would double the health-check/restart
# rate and spawn duplicate gateways (the 2026-11-09 zombie accumulation).
# A rehearsal passes a distinct -MutexName so it cannot collide with LIVE.
# The old code exited silently (Write-Host only) when the mutex was taken; now
# the duplicate is logged and the mutex itself is guarded (a mutex failure is
# fatal and must not be silent).
if (-not $SelfTest8B) {
    try {
        $mutex = New-Object System.Threading.Mutex($false, $MutexName)
        if (-not $mutex.WaitOne(0)) {
            Log ("another supervisor instance holds mutex '{0}' (pid={1}) -> exit 0, nothing touched" -f $MutexName, $PID)
            exit 0
        }
        Log ("single-instance mutex acquired '{0}'" -f $MutexName)
    } catch {
        Log ("mutex setup FAILED for '{0}': {1} - refusing to run without the single-instance guard" -f $MutexName, $_.Exception.Message)
        throw
    }
}
Write-Heartbeat 'startup'
Log ('heartbeat published pid={0} path={1}' -f $PID, $heartbeatFile)
# v10.1-fpfix: the beat is now published by an INDEPENDENT job process (see
# Start-HeartbeatWriter).  Started only after the single-instance guard so a
# duplicate instance can never publish a heartbeat with its own pid.
Set-SupPhase -Phase 'startup' -Label 'writer-start'
if (Start-HeartbeatWriter -Why 'startup') {
    Log ('heartbeat writer mode=background every {0}s state={1}' -f $HeartbeatEverySec, $script:StateFile)
} else {
    Log 'heartbeat writer mode=main-loop-only (fallback)'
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
function Probe($url) {
    try { $r = Invoke-RestMethod $url -TimeoutSec 6; return "$r" -ne '' } catch { return $false }
}
function GwPortUp {
    param([int]$Port)
    # Get-NetTCPConnection is absent/blocked on some hosts; a missing cmdlet is a
    # terminating CommandNotFound, so it must not be able to escape the loop.
    try {
        $c = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
        return ($null -ne $c)
    } catch {
        LogThrottled 'gwportup' 300 "port probe unavailable on $Port : $($_.Exception.Message)"
        return $false
    }
}
function ProbeGwTimed {
    # Returns @{ok; ms}.  ok=false + port listening == STALL, not death.
    # Liveness uses the unauthenticated /api/health allowlist: it must never
    # depend on an auth flag/token (a 401 here would be counted as a STALL and
    # recycle a healthy gateway - the v10.1 Finding B activation hazard).
    $sw = [System.Diagnostics.Stopwatch]::StartNew()
    $ok = $false
    try {
        Invoke-RestMethod "$script:base/api/health" -TimeoutSec $ProbeTimeoutSec | Out-Null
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
    if (Test-Path -LiteralPath $portFile) {
        try {
            $raw = (Get-Content -LiteralPath $portFile -Raw -ErrorAction Stop).Trim()
            if ($raw -match '^\d+$') { $p2 = [int]$raw }
        } catch {
            LogThrottled 'sync-port' 300 "port.txt unreadable ($($_.Exception.Message)); keeping port $($script:gwPort)"
            $p2 = $script:gwPort
        }
    }
    if ($script:gwPort -ne $p2) { Log "gateway port now $p2 (wrapper rotation)" }
    $script:gwPort = $p2
    $script:base = "http://127.0.0.1:$p2"
}
function Get-WrapperProcess {
    $wrapperPath = Join-Path $repo 'build\tmp\gateway_loop.ps1'
    try {
        $procs = Get-CimInstance Win32_Process -Filter "Name='powershell.exe' OR Name='pwsh.exe'" -ErrorAction SilentlyContinue
    } catch {
        LogThrottled 'wrapper-cim' 300 "CIM enumeration failed: $($_.Exception.Message)"
        return @()
    }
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
    if (Test-Path -LiteralPath $pidFile) {
        try {
            $raw = (Get-Content -LiteralPath $pidFile -Raw -ErrorAction Stop).Trim()
            if ($raw -match '^\d+$' -and (Get-Process -Id ([int]$raw) -ErrorAction SilentlyContinue)) {
                $script:wrapperPid = [int]$raw
                return $true
            }
        } catch {
            LogThrottled 'wrapper-pidfile' 300 "gateway_wrapper.pid unreadable: $($_.Exception.Message)"
        }
    }
    return $false
}
function Read-WrapperChild {
    if (Test-Path -LiteralPath $childFile) {
        try {
            $j = Get-Content -LiteralPath $childFile -Raw -ErrorAction Stop | ConvertFrom-Json
            if ($j -and $j.pid) { return $j }
        } catch {
            # A corrupt child file used to be swallowed; log it (throttled) so a
            # broken wrapper state is visible instead of silently disabling the
            # boot watchdog path.
            LogThrottled 'child-json' 600 "gateway_child.json unreadable: $($_.Exception.Message)"
        }
    }
    # Fallback for an older wrapper: last "gateway started pid=<pid>" line.
    $wl = Join-Path $runDir 'gateway_loop.log'
    if (Test-Path -LiteralPath $wl) {
        try {
            $m = Select-String -Path $wl -Pattern 'gateway started pid=(\d+)' -ErrorAction Stop | Select-Object -Last 1
            if ($m) { return [pscustomobject]@{ pid = [int]$m.Matches[0].Groups[1].Value; bornUtc = $null; port = $null } }
        } catch {
            LogThrottled 'child-log' 600 "gateway_loop.log unreadable: $($_.Exception.Message)"
        }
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
    # Every step (Start-Job/Receive-Job/file write) is guarded: a failed capture
    # must never abort the health loop, and it must say so in the log.
    param([int]$TargetPid, [string]$OutFile)
    $lines = New-Object System.Collections.Generic.List[string]
    $lines.Add('# Phoenix ops-hardening stack capture')
    $lines.Add('capturedAt=' + (Get-Date -Format o))
    $lines.Add('targetPid=' + $TargetPid)
    $lines.Add('command=gdb -p ' + $TargetPid + ' -batch -ex "thread apply all bt"')
    $lines.Add('')
    try {
        $gdb = Get-Command gdb -ErrorAction SilentlyContinue
        if (-not $gdb) {
            $lines.Add('gdb not found on PATH; capture skipped')
            Set-Content -LiteralPath $OutFile -Value $lines -Encoding utf8 -ErrorAction Stop
            return
        }
        $lines.Add('gdbPath=' + $gdb.Source)
        $job = $null
        try {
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
        } catch {
            $lines.Add('gdb capture FAILED: ' + $_.Exception.Message)
        } finally {
            if ($job) { try { Remove-Job -Job $job -Force -ErrorAction SilentlyContinue } catch {} }
        }
    } catch {
        $lines.Add('stack capture setup FAILED: ' + $_.Exception.Message)
        Log "gdb capture failed pid=$TargetPid : $($_.Exception.Message)"
    }
    try {
        Set-Content -LiteralPath $OutFile -Value $lines -Encoding utf8 -ErrorAction Stop
    } catch {
        Log "stack capture write failed ($OutFile): $($_.Exception.Message)"
    }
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
    try {
        $req | ConvertTo-Json -Compress | Set-Content -LiteralPath $tmp -Encoding utf8 -ErrorAction Stop
        Move-Item -LiteralPath $tmp -Destination $recycleFile -Force -ErrorAction Stop
    } catch {
        Log "[recycle-request] FAILED reason=$Reason targetPid=$TargetPid : $($_.Exception.Message)"
        return $false
    }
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
    try {
        Get-NetTCPConnection -LocalPort 8082 -State Listen -ErrorAction SilentlyContinue | Select-Object -ExpandProperty OwningProcess -Unique | ForEach-Object { Stop-Process -Id $_ -Force -ErrorAction SilentlyContinue }
    } catch {
        LogThrottled 'start8b-port' 300 "8082 owner lookup failed: $($_.Exception.Message)"
    }
    if ($script:eightBProcess) {
        try { $script:eightBProcess.Dispose() } catch {}
        $script:eightBProcess = $null
    }
    if ($script:eightBHandle -ne [IntPtr]::Zero -and $script:exitCodeHelper) {
        try { [PhoenixProcHandle]::CloseHandle($script:eightBHandle) | Out-Null } catch {}
        $script:eightBHandle = [IntPtr]::Zero
    }
    try {
        $p = Start-Process -FilePath (Join-Path $repo 'outsides\llamacpp\build-cuda\bin\Release\llama-server.exe') `
            -ArgumentList @('-m', (Join-Path $repo 'GGUF_models\blobs\sha256-667b0c1932bc6ffc593ed1d03f895bf2dc8dc6df21db3042284a6f4416b06a29'), '--host','127.0.0.1','--port','8082','--ctx-size','2048','--parallel','3','--threads','8','--n-gpu-layers','99') `
            -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $runDir '8b.log') -RedirectStandardError (Join-Path $runDir '8b.err.log') -ErrorAction Stop
    } catch {
        # A missing llama-server.exe used to throw out of HealthCheck; now it is
        # a logged failure and the loop continues (never a silent exit).
        Log "8B start FAILED: $($_.Exception.Message)"
        return $false
    }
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
        return $true
    }
    return $false
}
function StartCoder {
    $env:PATH = 'C:\Program Files\NVIDIA GPU Computing Toolkit\CUDA\v13.5\bin\x64;C:\Program Files\NVIDIA GPU Computing Toolkit\CUDA\v13.5\bin;' + $env:PATH
    try {
        Get-NetTCPConnection -LocalPort 8093 -State Listen -ErrorAction SilentlyContinue | Select-Object -ExpandProperty OwningProcess -Unique | ForEach-Object { Stop-Process -Id $_ -Force -ErrorAction SilentlyContinue }
    } catch {
        LogThrottled 'startcoder-port' 300 "8093 owner lookup failed: $($_.Exception.Message)"
    }
    try {
        $p = Start-Process -FilePath (Join-Path $repo 'outsides\llamacpp\build-cuda\bin\Release\llama-server.exe') `
            -ArgumentList @('-m', (Join-Path $repo 'GGUF_models\qwen2.5-coder-1.5b-instruct-q4_k_m.gguf'), '--host','127.0.0.1','--port','8093','--ctx-size','2048','--parallel','3','--threads','8','--n-gpu-layers','0','-dev','none') `
            -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $runDir 'coder.log') -RedirectStandardError (Join-Path $runDir 'coder.err.log') -ErrorAction Stop
    } catch {
        Log "coder start FAILED: $($_.Exception.Message)"
        return $false
    }
    Log "coder started pid=$($p.Id)"
    if ($p) { $p.Dispose() }
    return $true
}
function StartGw {
    # Start the ONE respawn wrapper (gateway_loop.ps1); it owns the gateway
    # child and reaps it on every exit, so restarts never leak process
    # handles or inherited listening sockets (the 2026-11-09 zombie pile).
    $existing = Get-WrapperProcess
    if ($existing.Count -gt 0) { Log "gateway wrapper already running pid=$($existing[0].ProcessId)"; return }
    $wrapperPath = Join-Path $repo 'build\tmp\gateway_loop.ps1'
    $argLine = '-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "{0}"' -f $wrapperPath
    try {
        $p = Start-Process -FilePath 'powershell' -ArgumentList $argLine -WindowStyle Hidden -PassThru -ErrorAction Stop
    } catch {
        Log "gateway wrapper start FAILED: $($_.Exception.Message)"
        return $false
    }
    if ($p) { $script:wrapperPid = $p.Id }
    Log "gateway wrapper started pid=$($p.Id)"
    if ($p) { $p.Dispose() }
    return $true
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
            if (Start8B) { Start-SleepHeartbeat -Seconds 60 -Phase '8b-boot' }
        }
    }
    if ($ManageCoder) {
        if (-not (Probe 'http://127.0.0.1:8093/health')) {
            Log 'coder down -> restart'
            if (StartCoder) { Start-SleepHeartbeat -Seconds 60 -Phase 'coder-boot' }
        }
    }
    Check-Gateway
    # Heartbeat after the (potentially slow) health/restart work so a legit
    # 60 s llama-server boot never looks like a wedged supervisor.
    Write-Heartbeat 'health'
    $st = Join-Path $repo 'runtime_store\autonomy_state.json'
    if (Test-Path -LiteralPath $st) {
        try {
            $sz = (Get-Item -LiteralPath $st -ErrorAction Stop).Length
            if ($sz -gt 100MB) {
                $rot = Join-Path $repo ("runtime_store\autonomy_state.rot-" + (Get-Date -Format 'yyyyMMddHHmmss') + ".json")
                Copy-Item -LiteralPath $st -Destination $rot -Force -ErrorAction Stop
                Log "state rotated ($([math]::Round($sz/1MB,1))MB) -> $rot"
            }
        } catch {
            # TOCTOU: the file can vanish/be locked between Test-Path and Get-Item.
            LogThrottled 'state-rotate' 600 "autonomy_state.json check/rotate failed: $($_.Exception.Message)"
        }
    }
}
function AuthHeaders {
    # Never let credential minting throw out of the loop: a bad config is a
    # logged failure, and the protected call fails closed with an empty map.
    try {
        if (-not (Get-Command Get-PhoenixAuthHeaders -ErrorAction SilentlyContinue)) {
            LogThrottled 'auth-missing' 600 'phoenix_ops_auth.ps1 not loaded: protected /api/* calls will fail closed'
            return @{}
        }
        return (Get-PhoenixAuthHeaders $repo)
    } catch {
        LogThrottled 'auth-error' 600 "auth header minting failed: $($_.Exception.Message)"
        return @{}
    }
}
function ChatMsg($msg, $sid) {
    $body = @{ message = $msg; sessionId = $sid; maxTokens = 200 } | ConvertTo-Json -Depth 5
    try {
        Invoke-RestMethod "$script:base/api/chat" -Method POST -Headers (AuthHeaders) `
            -ContentType 'application/json' -Body $body -TimeoutSec 90 | Out-Null
        return $true
    } catch { return $false }
}
function AssignMission($id, $goal) {
    try {
        $body = @{ id = $id; goal = $goal } | ConvertTo-Json
        Invoke-RestMethod "$script:base/api/mission/assign" -Method POST -Headers (AuthHeaders) `
            -ContentType 'application/json' -Body $body -TimeoutSec 20 | Out-Null
        return $true
    } catch { return $false }
}

# ---- ShortGoal code bridge + adoptElite (v12.0 MVP) ----------------------
# The old train loop put SELF-MOD shortGoals into the text mission workspace,
# where the model had no code tool and wrote suggestions only.  With
# -CodeBridge, shortGoals go to the A1.4 free-A edit harness against a full
# physical copy.  The build is real, and adoptElite is evidence-gated: no B
# evidence means "experiment", never "adopted".  No production merge happens.
function Get-CodeBridgeRoot {
    if ($CodeBridgeRoot) {
        try { return (Resolve-Path -LiteralPath $CodeBridgeRoot -ErrorAction Stop).Path } catch {}
    }
    return (Join-Path $repo 'tools\code_bridge')
}
function Get-CodeBridgeWorkspace {
    if ($CodeBridgeWorkspace) {
        try { return (Resolve-Path -LiteralPath $CodeBridgeWorkspace -ErrorAction Stop).Path } catch {}
    }
    return $repo
}
function Invoke-ShortGoalCodeBridge {
    param([string]$Id, [string]$Goal)
    $bridgeRoot = Get-CodeBridgeRoot
    $runner = Join-Path $bridgeRoot 'harness\run_shortgoal_bridge.py'
    if (-not (Test-Path -LiteralPath $runner)) {
        Log "code-bridge: runner missing at $runner"
        return $null
    }
    $workspace = Get-CodeBridgeWorkspace
    $pythonExe = Join-Path $repo 'Python314\python.exe'
    if (-not (Test-Path -LiteralPath $pythonExe)) { $pythonExe = 'python' }
    $cbRun = Join-Path $runDir ('code_bridge\' + $Id)
    try { New-Item -ItemType Directory -Force -Path $cbRun -ErrorAction Stop | Out-Null } catch {}
    $cbArgs = @($runner, '--goal', $Goal, '--workspace', $workspace,
                '--root', $bridgeRoot, '--run-dir', $cbRun)
    Log ("code-bridge start id={0} workspace={1}" -f $Id, $workspace)
    $r = Invoke-BoundedCommand -FilePath $pythonExe -Arguments $cbArgs `
        -MaxSec 5400 -Phase 'code-bridge' -Tag ('cb-' + $Id)
    $resultPath = Join-Path $cbRun 'bridge_result.json'
    if (Test-Path -LiteralPath $resultPath) {
        try {
            $br = Get-Content -LiteralPath $resultPath -Raw -ErrorAction Stop | ConvertFrom-Json
            Log ("code-bridge done id={0} status={1} editFiles={2} buildOk={3} sec={4}" -f `
                $Id, $br.status, [int]$br.edit.n_files, [bool]$br.build.ok, $r.sec)
            return $br
        } catch { Log ("code-bridge result parse failed id={0}: {1}" -f $Id, $_.Exception.Message) }
    } else {
        Log ("code-bridge no result id={0} exit={1} timedOut={2} sec={3}" -f `
            $Id, $r.exitCode, $r.timedOut, $r.sec)
    }
    return $null
}
function Adopt-EliteCandidate {
    param([string]$Id, $BridgeResult, [string]$BEvaluation = '')
    $bridgeRoot = Get-CodeBridgeRoot
    $adopt = Join-Path $bridgeRoot 'tools\adopt_elite.py'
    if (-not (Test-Path -LiteralPath $adopt)) {
        Log "adoptElite: gate missing at $adopt"
        return $null
    }
    if ($null -eq $BridgeResult) { return $null }
    if (-not $BEvaluation) { $BEvaluation = $CodeBridgeBEvaluation }
    $buildEvidence = ''
    if ($BridgeResult.build_evidence) { $buildEvidence = [string]$BridgeResult.build_evidence }
    if (-not $buildEvidence) {
        $buildEvidence = Join-Path (Join-Path $runDir ('code_bridge\' + $Id)) 'candidate_build.json'
    }
    $adoptOut = Join-Path (Join-Path $runDir ('code_bridge\' + $Id)) 'adoption.json'
    $pythonExe = Join-Path $repo 'Python314\python.exe'
    if (-not (Test-Path -LiteralPath $pythonExe)) { $pythonExe = 'python' }
    $adoptArgs = @($adopt, '--build', $buildEvidence, '--out', $adoptOut)
    if ($BEvaluation) { $adoptArgs += @('--b-eval', $BEvaluation) }
    $r = Invoke-BoundedCommand -FilePath $pythonExe -Arguments $adoptArgs `
        -MaxSec 300 -Phase 'adopt-elite' -Tag ('adopt-' + $Id)
    if (Test-Path -LiteralPath $adoptOut) {
        try {
            $ad = Get-Content -LiteralPath $adoptOut -Raw -ErrorAction Stop | ConvertFrom-Json
            $ledger = Join-Path $runDir 'code_bridge\adoption_ledger.jsonl'
            try {
                $line = @{ ts = (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'); id = $Id;
                           status = $ad.status; adopted = [bool]$ad.adopted;
                           reasons = $ad.reasons; build_sha256 = $ad.build_exe_sha256;
                           production_merge = $false } | ConvertTo-Json -Compress -Depth 6
                Add-Content -LiteralPath $ledger -Value $line -Encoding utf8 -ErrorAction SilentlyContinue
            } catch {}
            Log ("adoptElite id={0} status={1} adopted={2} reasons={3}" -f `
                $Id, $ad.status, [bool]$ad.adopted, (@($ad.reasons) -join ','))
            return $ad
        } catch { Log ("adoptElite parse failed id={0}: {1}" -f $Id, $_.Exception.Message) }
    } else {
        Log ("adoptElite no decision id={0} exit={1}" -f $Id, $r.exitCode)
    }
    return $null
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

# ---- fatal self-test (verification only; isolated copies) -----------------
# Simulates an *unguarded* terminating error from a NESTED function: the
# top-level trap must log it (supervisor.err.log + supervisor.log), write
# supervisor_fatal.json, and exit 90.  Never enabled by the production task
# command line (the scheduled action passes no switches).
function Invoke-SelfTestFatal {
    param([string]$ProbePath)
    # A .NET call that throws FileNotFoundException: terminating by nature, so
    # $ErrorActionPreference='Continue' does NOT contain it - exactly the class
    # of error that could kill the process with no log line.
    $text = [System.IO.File]::ReadAllText($ProbePath)
    return $text
}
if ($SelfTestFatal) {
    Write-Heartbeat 'selftest-fatal'
    Log 'selftest-fatal: throwing an unguarded terminating error from a nested function'
    Invoke-SelfTestFatal -ProbePath (Join-Path $repo '__selftest_missing_file__.txt') | Out-Null
    Log 'selftest-fatal: UNEXPECTED - the terminating error was swallowed (exit 0)'
    exit 0
}

# ---- blocked-call self-test (verification only; isolated copies) ----------
# Reproduces the 2026-12-04 incident shape: the main loop enters a WORK phase
# and then blocks for N seconds WITHOUT beating (exactly what the MMLU python
# eval did).  The independent writer must keep the beat fresh.  With
# -SelfTestAgeSec the last main-loop progress is backdated, which lets the
# isolation harness prove the watchdog still catches a wedged main loop.
# Never enabled by the production task command line (no switches there).
if ($SelfTestBlockSec -gt 0 -or $SelfTestAgeSec -gt 0) {
    Set-SupPhase -Phase $SelfTestPhase -Label 'selftest-block' -Busy
    if ($SelfTestAgeSec -gt 0) {
        $script:ProgressAt = (Get-Date).AddSeconds(-1 * $SelfTestAgeSec)
        Write-SupState
    }
    Log ("selftest-block: phase={0} blockSec={1} agedProgressSec={2} writer={3} pid={4}" -f `
        $SelfTestPhase, $SelfTestBlockSec, $SelfTestAgeSec, $script:HbWriterMode, $PID)
    if ($SelfTestBlockSec -gt 0) {
        # NO Write-Heartbeat here: this is the blocked call under test.
        Start-Sleep -Seconds $SelfTestBlockSec
    } else {
        Start-Sleep -Seconds 2
    }
    # Verification: Confirm-HeartbeatWriter must KEEP a healthy writer job
    # (regression guard: PSRemotingJob has no Refresh(), a bad liveness check
    # used to recreate the writer on every loop).
    $jobBefore = 0
    if ($script:HbWriterJob) { $jobBefore = $script:HbWriterJob.Id }
    Confirm-HeartbeatWriter
    $jobAfter = 0
    if ($script:HbWriterJob) { $jobAfter = $script:HbWriterJob.Id }
    Log ("selftest-block: writer job before={0} afterConfirm={1} churn={2}" -f $jobBefore, $jobAfter, ($jobBefore -ne $jobAfter))
    Log 'selftest-block: done'
    exit 0
}

# ---- bounded-eval self-test (verification only; isolated copies) ----------
# Exercises the exact MMLU code path (Invoke-BoundedCommand): a child that
# sleeps SelfTestEvalSec must (a) leave the heartbeat advancing while it runs
# and (b) be killed at -EvalMaxSec when it overruns.
if ($SelfTestEvalSec -gt 0) {
    Log ("selftest-eval: childSleepSec={0} evalMaxSec={1} writer={2}" -f $SelfTestEvalSec, $EvalMaxSec, $script:HbWriterMode)
    Set-SupPhase -Phase 'mmlu' -Label 'selftest-eval' -Busy
    $psExe = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
    $cmd = "Start-Sleep -Seconds $SelfTestEvalSec; Write-Output 'baseline mmlu subset: 30/40 = 0.7500'"
    $enc = [Convert]::ToBase64String([System.Text.Encoding]::Unicode.GetBytes($cmd))
    $r = Invoke-BoundedCommand -FilePath $psExe -Arguments @('-NoProfile', '-EncodedCommand', $enc) -MaxSec $EvalMaxSec -Phase 'mmlu' -Tag 'selftest-eval'
    $m = [regex]::Match([string]$r.text, 'baseline mmlu subset: (\d+)/(\d+) = ([\d\.]+)')
    Log ("selftest-eval: sec={0} timedOut={1} matched={2} text={3}" -f $r.sec, $r.timedOut, $m.Success, (($r.text -replace '\s+', ' ').Trim()))
    exit 0
}

# ---- probe-only mode (rehearsal / on-demand verification) ---------------
if ($ProbeEverySec -gt 0) {
    Log "probe-only mode every ${ProbeEverySec}s (rehearsal; Manage8B=$Manage8B ManageCoder=$ManageCoder BootWatchdogSec=$BootWatchdogSec StallThreshold=$StallThreshold/$StallWindowSec s)"
    while ($true) {
        $script:Loop = $script:Loop + 1
        $script:Phase = 'probe'
        Write-Heartbeat 'probe-loop'
        try { HealthCheck } catch { Log "probe-only exception: $($_.Exception.GetType().FullName): $($_.Exception.Message)" }
        Start-SleepHeartbeat -Seconds $ProbeEverySec -Phase 'probe-idle'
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
# v10.1 Finding B: report which credential path the protected (/api/*) calls
# will use.  Health probes are on /api/health and never depend on this.
$opsAuthCheck = AuthHeaders
if (-not $opsAuthCheck -or $opsAuthCheck.Count -eq 0) {
    Log 'ops auth: auth.jwtSecret not configured -> protected ops calls fail closed (health probes use /api/health)'
} else {
    Log 'ops auth: signed internal token enabled (aud=internal) for protected /api/* calls'
}
$phase = 'train'
$phaseDone = 0
$round = 0
$trainItems = 60
$script:CodeBridgeDone = 0
$script:CodeBridgeAdopted = 0
# 2026-12-11: the 40-item MMLU phase was 51.7% of wall time and had produced ZERO scores since
# 2026-12-08 (178 consecutive timeout cycles, 14.1 GPU-hours wasted); even 8 items still timed out at
# 900 s because the eval queues behind the exclusive /phx gate.
# 2026-12-12 (S2, doc/v10.1/decode_mmlu_route_20261212.md): the eval's URL was never the gateway -
# it already calls :8082/v1 directly; the stall is the /phx gate owning ctx, which starves the slot
# path regardless of URL.  A private CPU llama-server on :8199 (same GGUF, --n-gpu-layers 0) is off
# the gate: 8/8 MMLU items completed in 60.5 s with a real score vs 1/8 requests served in 300 s on
# :8082.  The eval now passes --base-url explicitly.  ACTIVATED 2026-12-12: the :8199 CPU server is
# provisioned and measured (8 items in 34.9 s, 40 items ~3-6 min, well under EvalMaxSec=900).
$testItems = 40
$mmluBaseUrl = 'http://127.0.0.1:8199/v1'   # S2: private CPU server, never the /phx gate
$item = 0
while ($true) {
    $script:Loop = $script:Loop + 1
    $script:Phase = $phase
    # v10.1-fpfix: keep the independent writer alive even if its job died.
    Confirm-HeartbeatWriter
    # Each iteration starts with NO busy lease: a lease is declared only around
    # the work that needs one, so an aborted iteration can never leave a stale
    # 900 s tolerance behind.
    $script:BusyActive = $false
    $script:BusySince = $null
    # Heartbeat FIRST, then work: a loop that wedges inside HealthCheck still
    # leaves a stale timestamp for the watchdog to act on.
    Write-Heartbeat ('loop:' + $phase)
    try {
        # follow the wrapper's rotated port
        Sync-GatewayPort
        if ($item -eq 0 -or ($item % 5) -eq 0) {
            # HealthCheck can run a 45 s gdb capture plus llama restarts: declare
            # the busy lease so the watchdog tolerates it instead of guessing.
            Set-SupPhase -Phase 'health' -Label 'healthcheck' -Busy
            HealthCheck
            Set-SupPhase -Phase ('loop:' + $phase) -Label 'healthcheck-done' -NotBusy
        }
        switch ($phase) {
            'train' {
                $round++
                Set-SupPhase -Phase 'train' -Label ("train-round-$round") -Busy
                # Backpressure + recycle: missions do not auto-complete (the
                # 8B almost never emits {"done":true}), so keep at most 6
                # Running and retire the oldest ones via /api/mission/report
                # (goalAchieved=false) before assigning new work.  Without this
                # the running set grew to thousands and bloated the state.
                $running = 0
                $runIds = @()
                try {
                    $st = Invoke-RestMethod "$script:base/api/mission/status" -Headers (AuthHeaders) -TimeoutSec 10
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
                            Invoke-RestMethod "$script:base/api/mission/report" -Method POST -Headers (AuthHeaders) `
                                -ContentType 'application/json' -Body (@{missionId=$rid;goalAchieved=$false;summary="auto-retired"}|ConvertTo-Json) -TimeoutSec 15 | Out-Null
                        } catch {}
                    }
                }
                if ($running -lt 6) {
                    for ($b = 0; $b -lt 2; $b++) {
                        $n = $phaseDone + $b
                        $isLong = ($n % 5 -eq 4)   # every fifth item is a long mission
                        $goal = if ($isLong) { $longGoals[$n % $longGoals.Count] } else { $shortGoals[$n % $shortGoals.Count] }
                        # ShortGoal code bridge (opt-in): the text mission path has
                        # no code tool, so route short SELF-MOD work to a real full
                        # copy with the A1.4 edit harness, then run the evidence-gated
                        # adoptElite step.  If max items is reached, fall through to
                        # the historical mission assignment.
                        if ($CodeBridge -and -not $isLong -and `
                            ($CodeBridgeMaxItems -le 0 -or $script:CodeBridgeDone -lt $CodeBridgeMaxItems)) {
                            $script:CodeBridgeDone++
                            $cb = Invoke-ShortGoalCodeBridge -Id "tr-$round-$n" -Goal $goal
                            if ($null -ne $cb -and $cb.status -eq 'edit_and_build_ok') {
                                $ad = Adopt-EliteCandidate -Id "tr-$round-$n" -BridgeResult $cb
                                if ($null -ne $ad -and $ad.adopted) {
                                    $script:CodeBridgeAdopted++
                                }
                                $oks++
                            }
                            continue
                        }
                        # The iteration tag changes the field text so the expert
                        # re-arms (it trains on a CHANGED goal, throttled 5 min).
                        if (AssignMission "tr-$round-$n" "SELF-MOD: $goal [iter $round-$n]") { $oks++ }
                    }
                }
                try {
                    Invoke-RestMethod "$script:base/api/cognition/autonomy/loop" -Method POST -Headers (AuthHeaders) `
                        -ContentType 'application/json' -Body '{"action":"start"}' -TimeoutSec 20 | Out-Null
                } catch {}
                # Progress marker: mission bookkeeping is done, the loop is alive.
                Write-Heartbeat 'train-step'
                # Parallel chats (fill the remaining slots while the missions run).
                $jobs = @()
                $chatAuthHeaders = AuthHeaders
                for ($c = 0; $c -lt 1; $c++) {
                    $q = "Question $round-$c : what is $((($round * 60 + $c) % 20) + 1) times 3? Answer with the number."
                    try {
                        $jobs += Start-Job -ScriptBlock {
                            param($m, $s, $b, $h)
                            try {
                                Invoke-RestMethod "$b/api/chat" -Method POST -Headers $h `
                                    -ContentType 'application/json' -Body (@{message=$m;sessionId=$s;maxTokens=200}|ConvertTo-Json) -TimeoutSec 90 | Out-Null
                            } catch {}
                        } -ArgumentList $q, "chat-$round-$c", $script:base, $chatAuthHeaders
                    } catch {
                        LogThrottled 'start-job' 300 "chat Start-Job failed: $($_.Exception.Message)"
                    }
                }
                try {
                    $jobs | Wait-Job -Timeout 30 | Out-Null
                    $jobs | Remove-Job -Force -ErrorAction SilentlyContinue
                } catch {
                    LogThrottled 'job-cleanup' 300 "chat job wait/cleanup failed: $($_.Exception.Message)"
                }
                $phaseDone += 2
                $item += 2
                try {
                    Add-Content -LiteralPath $trainLog -Value ((Get-Date -Format 'yyyy-MM-dd HH:mm:ss') + " phase=train round=$round batch=2 assigned=$oks chats=3") -Encoding utf8 -ErrorAction Stop
                } catch {
                    LogThrottled 'train-log' 300 "training.log append failed: $($_.Exception.Message)"
                }
                Set-SupPhase -Phase 'train' -Label ("train-round-$round-done") -NotBusy
                if ($phaseDone -ge $trainItems) { Log "train phase complete ($phaseDone items)"; $phase = 'test'; $phaseDone = 0 }
            }
            'test' {
                if ($testItems -le 0) {
                    # STILL DISABLED.  S2 is evidence-complete (doc/v10.1/decode_mmlu_route_20261212.md):
                    # :8082 is already the direct server URL and is still starved by the /phx gate,
                    # while the :8199 CPU server completes 8/8 items in 60.5 s.  Enabling requires the
                    # :8199 CPU llama-server to be provisioned first (activation step in the doc);
                    # then set $testItems back to 40 and this guard becomes the health check below.
                    Log 'mmlu disabled (testItems=0; S2 evidence done, enable after :8199 CPU server is provisioned)'
                    $phase = 'train'; $phaseDone = 0
                    break
                }
                try {
                    # v10.1-fpfix: the MMLU eval used to block the ONLY heartbeat
                    # publisher for its whole run:
                    #   $out = & $pythonExe $mmluScript --n $testItems 2>&1 | Out-String
                    # It is now bounded + polled: the beat continues every 5 s and
                    # a runaway eval is killed at EvalMaxSec instead of hanging.
                    # S2 (2026-12-12): the eval is pointed at the private CPU server
                    # explicitly and only runs when that server is healthy.  The old
                    # default (:8082/v1) is the same GPU server that owns the /phx
                    # gate, so it starved: 0/3 requests in 40 s each, 1 request in
                    # 300 s.  :8199 has no /phx traffic and completed 8 items in 60.5 s.
                    $pythonExe = Join-Path $repo 'Python314\python.exe'
                    $mmluScript = Join-Path $repo 'tools\mmlu_subset_eval.py'
                    $mmluHealth = ($mmluBaseUrl -replace '/v1$', '/health')
                    if (-not (Probe $mmluHealth)) {
                        Log ("mmlu skipped: S2 CPU server not healthy at {0} (start llama-server --port 8199 first)" -f $mmluHealth)
                    } else {
                        Set-SupPhase -Phase 'mmlu' -Label 'mmlu-eval' -Busy
                        Write-Heartbeat 'mmlu'
                        if (-not (Test-Path -LiteralPath $pythonExe)) { Log ("mmlu skipped: python not found at {0}" -f $pythonExe) }
                        $eval = Invoke-BoundedCommand -FilePath $pythonExe -Arguments @($mmluScript, '--n', "$testItems", '--base-url', $mmluBaseUrl) -MaxSec $EvalMaxSec -Phase 'mmlu' -Tag 'mmlu'
                        Write-Heartbeat 'mmlu-done'
                        if ($eval.timedOut) { Log ("mmlu eval TIMED OUT at ${EvalMaxSec}s -> child killed, supervisor continues") }
                        if ($eval.error) { Log ("mmlu start failed: " + $eval.error) }
                        $out = [string]$eval.text
                        $m = [regex]::Match($out, 'baseline mmlu subset: (\d+)/(\d+) = ([\d\.]+)')
                        if ($m.Success) {
                            $rec = @{ ts = (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'); correct = [int]$m.Groups[1].Value; total = [int]$m.Groups[2].Value; score = [double]$m.Groups[3].Value } | ConvertTo-Json -Compress
                            Add-Content -LiteralPath $mmluHist -Value $rec -Encoding utf8
                            Log "mmlu $($m.Value) (evalSec=$($eval.sec) timedOut=$($eval.timedOut) url=$mmluBaseUrl)"
                        } else { Log ("mmlu parse failed (evalSec={0} timedOut={1})" -f $eval.sec, $eval.timedOut) }
                    }
                } catch { Log "mmlu err: $($_.Exception.GetType().FullName): $($_.Exception.Message)" }
                finally { Set-SupPhase -Phase 'test' -Label 'mmlu-done' -NotBusy }
                $phaseDone++
                $item++
                if ($phaseDone -ge 1) { $phase = 'train'; $phaseDone = 0 }
            }
        }
    } catch {
        # A non-fatal loop error must be loud but must NOT end the process; the
        # top-level trap only handles errors that escape this catch (e.g. a
        # throw inside the catch itself).
        Log "supervisor exception: $($_.Exception.GetType().FullName): $($_.Exception.Message)"
    }
}
} catch {
    # Final guard: a terminating error that escaped the loop (or the startup
    # path) is recorded with type/stack/position, then exits 90.
    Write-FatalRecord -ErrorRecord $_ -Origin 'main' -Code 90
    exit 90
} finally {
    # Stop the independent heartbeat writer with the supervisor.  (It also
    # self-terminates within one interval if the parent pid disappears, but an
    # explicit stop keeps the process table clean on an orderly exit.)
    Stop-HeartbeatWriter
}
