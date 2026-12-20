# v10.1 supervisor Scheduled-Task ops (2026-11-30 silent-exit incident).
# doc/v10.1/supervisor_silent_exit_20261130.md
#
# Root cause of the 14:12:37 silent death: the PhoenixSupervisor task had the
# DEFAULT ExecutionTimeLimit (PT72H) and RestartCount=0.  Task Scheduler
# terminated the process 72 h after its 2026-11-27 14:12:37 start, with no WER
# event, no Application/System error and no supervisor log line (its own
# operational log is disabled on this host).
#
# This script only touches Scheduled-Task DEFINITIONS.  It never starts, stops
# or kills the running supervisor unless you explicitly ask for a restart.
#   Configure        : ExecutionTimeLimit=PT0S (unlimited), RestartCount=3,
#                      RestartInterval=PT1M, StartWhenAvailable, no battery stop
#                      + enable Microsoft-Windows-TaskScheduler/Operational
#   InstallWatchdog  : register PhoenixSupervisorWatchdog (1-minute check)
#   RemoveWatchdog   : unregister it
#   Status           : show task settings, watchdog task, heartbeat age
#   Rollback         : restore the most recent XML backup (+ remove watchdog)
#   WatchdogDryRun   : run one watchdog check with no writes and no restart
param(
    [ValidateSet('Status', 'Configure', 'InstallWatchdog', 'RemoveWatchdog', 'Rollback', 'WatchdogDryRun')]
    [string]$Action = 'Status',
    [string]$SupervisorTaskName = 'PhoenixSupervisor',
    [string]$WatchdogTaskName = 'PhoenixSupervisorWatchdog',
    [string]$RepoRoot = '',
    [string]$SupervisorPid = '',
    [int]$RestartCount = 3,
    [string]$RestartInterval = 'PT1M',
    [string]$ExecutionTimeLimit = 'PT0S',
    [switch]$DryRun
)
$ErrorActionPreference = 'Continue'
function Say($m) { Write-Output ((Get-Date -Format 'HH:mm:ss') + ' ' + $m) }
function Fail($m) { Write-Output ('ERROR: ' + $m); exit 1 }

try {
    if (-not $RepoRoot) { $RepoRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..\..') -ErrorAction Stop).Path }
    $repo = (Resolve-Path -LiteralPath $RepoRoot -ErrorAction Stop).Path
} catch { Fail ('cannot resolve repo: ' + $_.Exception.Message) }
$runDir = Join-Path $repo 'runtime_store\long_run'
$hbFile = Join-Path $runDir 'supervisor_heartbeat.json'
$backupDir = Join-Path $runDir 'task_backup'
$watchdogScript = Join-Path $PSScriptRoot 'supervisor_watchdog.ps1'
$supervisorScript = Join-Path $PSScriptRoot 'supervisor.ps1'

function Get-TaskView {
    param([string]$Name)
    $v = [ordered]@{ name = $Name; exists = $false; state = 'unknown'; executionTimeLimit = $null; restartCount = $null; restartInterval = $null; startWhenAvailable = $null; disallowOnBatteries = $null; stopOnBatteries = $null; lastRunTime = $null; lastTaskResult = $null; command = $null; arguments = $null }
    try {
        $t = Get-ScheduledTask -TaskName $Name -ErrorAction Stop
        $v.exists = $true
        $v.state = [string]$t.State
        $v.executionTimeLimit = [string]$t.Settings.ExecutionTimeLimit
        $v.restartCount = $t.Settings.RestartCount
        $v.restartInterval = [string]$t.Settings.RestartInterval
        $v.startWhenAvailable = $t.Settings.StartWhenAvailable
        $v.disallowOnBatteries = $t.Settings.DisallowStartIfOnBatteries
        $v.stopOnBatteries = $t.Settings.StopIfGoingOnBatteries
        if ($t.Actions -and $t.Actions.Count -gt 0) {
            $v.command = [string]$t.Actions[0].Execute
            $v.arguments = [string]$t.Actions[0].Arguments
        }
        $i = Get-ScheduledTaskInfo -TaskName $Name -ErrorAction SilentlyContinue
        if ($i) { $v.lastRunTime = $i.LastRunTime; $v.lastTaskResult = $i.LastTaskResult }
    } catch {}
    return $v
}
function Show-TaskView($v) {
    Say ('task={0} exists={1} state={2}' -f $v.name, $v.exists, $v.state)
    if (-not $v.exists) { return }
    Say ('  ExecutionTimeLimit={0}  RestartCount={1}  RestartInterval={2}' -f $v.executionTimeLimit, $v.restartCount, $v.restartInterval)
    Say ('  StartWhenAvailable={0} DisallowStartIfOnBatteries={1} StopIfGoingOnBatteries={2}' -f $v.startWhenAvailable, $v.disallowOnBatteries, $v.stopOnBatteries)
    Say ('  lastRunTime={0} lastTaskResult={1}' -f $v.lastRunTime, $v.lastTaskResult)
    Say ('  action={0} {1}' -f $v.command, $v.arguments)
}
function Get-HeartbeatAge {
    try {
        if (-not (Test-Path -LiteralPath $hbFile)) { return $null }
        $j = Get-Content -LiteralPath $hbFile -Raw -ErrorAction Stop | ConvertFrom-Json
        $t = [DateTimeOffset]::Parse([string]$j.ts).UtcDateTime
        return [ordered]@{ ageSec = [int][math]::Round(((Get-Date).ToUniversalTime() - $t).TotalSeconds, 0); pid = $j.pid; loop = $j.loop; phase = $j.phase; version = $j.version }
    } catch { return $null }
}
function Export-TaskXml {
    param([string]$Name)
    if (-not (Test-Path -LiteralPath $backupDir)) { New-Item -ItemType Directory -Force -Path $backupDir -ErrorAction Stop | Out-Null }
    $stamp = Get-Date -Format 'yyyyMMdd_HHmmss'
    $path = Join-Path $backupDir ('{0}_{1}.xml' -f $Name, $stamp)
    $xml = & schtasks.exe /Query /TN $Name /XML 2>&1 | Out-String
    if ($LASTEXITCODE -ne 0) { return $null }
    # strip the possible leading blank line; keep UTF-16 as schtasks emits it
    Set-Content -LiteralPath $path -Value $xml -Encoding Unicode -ErrorAction Stop
    return $path
}

switch ($Action) {
    'Status' {
        $sv = Get-TaskView $SupervisorTaskName
        Show-TaskView $sv
        Say ''
        $wv = Get-TaskView $WatchdogTaskName
        Show-TaskView $wv
        Say ''
        $hb = Get-HeartbeatAge
        if ($hb) { Say ('heartbeat age={0}s pid={1} loop={2} phase={3} version={4}' -f $hb.ageSec, $hb.pid, $hb.loop, $hb.phase, $hb.version) }
        else { Say 'heartbeat: MISSING (pre-hardening supervisor or wrong run dir)' }
        Say ('supervisor script: {0}' -f $supervisorScript)
        Say ('watchdog script  : {0}' -f $watchdogScript)
        Say ('task log enabled : ' + (& wevtutil gl Microsoft-Windows-TaskScheduler/Operational 2>&1 | Select-String 'enabled' | Out-String).Trim())
    }

    'Configure' {
        $before = Get-TaskView $SupervisorTaskName
        if (-not $before.exists) { Fail ('task {0} is not registered' -f $SupervisorTaskName) }
        Show-TaskView $before
        Say ''
        if ($DryRun) { Say ('DRY RUN: would set ExecutionTimeLimit={0} RestartCount={1} RestartInterval={2} StartWhenAvailable=true battery-stops=off' -f $ExecutionTimeLimit, $RestartCount, $RestartInterval); exit 0 }
        $backup = Export-TaskXml $SupervisorTaskName
        if (-not $backup) { Fail 'could not export the current task XML (aborting without changes)' }
        Say ('backup XML: {0}' -f $backup)

        $settings = $null
        try { $task = Get-ScheduledTask -TaskName $SupervisorTaskName -ErrorAction Stop; $settings = $task.Settings } catch { Fail ('cannot read task settings: ' + $_.Exception.Message) }
        # The 72 h cap is the root cause: PT0S = no execution time limit.
        $settings.ExecutionTimeLimit = $ExecutionTimeLimit
        $settings.RestartCount = $RestartCount
        $settings.RestartInterval = $RestartInterval
        $settings.StartWhenAvailable = $true
        $settings.DisallowStartIfOnBatteries = $false
        $settings.StopIfGoingOnBatteries = $false

        $procBefore = @()
        if ($SupervisorPid -and $SupervisorPid -match '^\d+$') {
            $procBefore = @(Get-Process -Id ([int]$SupervisorPid) -ErrorAction SilentlyContinue | Select-Object Id, StartTime)
        }
        Say ('applying settings via Set-ScheduledTask (definition only; the running instance is not stopped)...')
        try {
            Set-ScheduledTask -TaskName $SupervisorTaskName -Settings $settings -ErrorAction Stop | Out-Null
        } catch {
            Say ('Set-ScheduledTask FAILED: ' + $_.Exception.Message)
            Say 'If it failed because the task is running, apply the same change at the next maintenance restart (see the doc, section "Activation").'
            exit 2
        }
        $after = Get-TaskView $SupervisorTaskName
        Show-TaskView $after
        if ($procBefore.Count -gt 0) {
            $still = @(Get-Process -Id ([int]$SupervisorPid) -ErrorAction SilentlyContinue)
            if ($still.Count -gt 0) { Say ('RUNNING SUPERVISOR pid={0} SURVIVED the settings change (startTime={1})' -f $SupervisorPid, $still[0].StartTime) }
            else { Say ('WARNING: supervisor pid={0} is NO LONGER RUNNING after the settings change' -f $SupervisorPid) }
        }
        # Forensics: Task Scheduler's own log is disabled by default on this host,
        # which is why the 72 h kill left no trace anywhere.
        $logState = (& wevtutil gl Microsoft-Windows-TaskScheduler/Operational 2>&1 | Select-String 'enabled' | Out-String)
        if ($logState -match 'false') {
            try { & wevtutil sl Microsoft-Windows-TaskScheduler/Operational /e:true 2>&1 | Out-Null; Say 'TaskScheduler/Operational log ENABLED (future task stops/kills are recorded)' }
            catch { Say ('could not enable TaskScheduler/Operational log: ' + $_.Exception.Message) }
        } else { Say 'TaskScheduler/Operational log already enabled' }
        Say 'NOTE: if the current run started under PT72H, its 72 h deadline is already fixed and only the NEXT start is unlimited.'
    }

    'InstallWatchdog' {
        if (-not (Test-Path -LiteralPath $watchdogScript)) { Fail ('watchdog script missing: ' + $watchdogScript) }
        $wv = Get-TaskView $WatchdogTaskName
        if ($wv.exists -and $DryRun) { Say ('DRY RUN: would replace existing task {0}' -f $WatchdogTaskName) ; exit 0 }
        $argLine = '-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "{0}" -RepoRoot "{1}" -TaskName "{2}"' -f $watchdogScript, $repo, $SupervisorTaskName
        Say ('registering {0}' -f $WatchdogTaskName)
        Say ('  action: powershell.exe ' + $argLine)
        if ($DryRun) { Say 'DRY RUN: not registering'; exit 0 }
        $wdAction = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument $argLine
        $wdTrigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes 1) -RepetitionDuration (New-TimeSpan -Days 3650)
        $wdPrincipal = New-ScheduledTaskPrincipal -UserId ($env:USERDOMAIN + '\' + $env:USERNAME) -LogonType Interactive -RunLevel Highest
        $wdSettings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 5) -RestartCount 0
        try {
            Register-ScheduledTask -TaskName $WatchdogTaskName -Action $wdAction -Trigger $wdTrigger -Principal $wdPrincipal -Settings $wdSettings -Description 'Phoenix supervisor heartbeat watchdog (v10.1, 2026-11-30): restarts the supervisor task when its heartbeat is stale (default >120 s) or its process is gone; never touches gateway/frontend/wrapper.' -Force -ErrorAction Stop | Out-Null
        } catch { Fail ('Register-ScheduledTask failed: ' + $_.Exception.Message) }
        $wv = Get-TaskView $WatchdogTaskName
        Show-TaskView $wv
        Say 'watchdog installed. First check runs within 1 minute. Verify with:'
        Say ('  powershell -NoProfile -File "{0}" -RepoRoot "{1}" -TaskName "{2}" -DryRun -Json' -f $watchdogScript, $repo, $SupervisorTaskName)
    }

    'RemoveWatchdog' {
        $wv = Get-TaskView $WatchdogTaskName
        if (-not $wv.exists) { Say ('task {0} is not registered; nothing to do' -f $WatchdogTaskName); exit 0 }
        if ($DryRun) { Say ('DRY RUN: would unregister {0}' -f $WatchdogTaskName); exit 0 }
        try { Unregister-ScheduledTask -TaskName $WatchdogTaskName -Confirm:$false -ErrorAction Stop; Say ('unregistered {0}' -f $WatchdogTaskName) }
        catch { Fail ('Unregister-ScheduledTask failed: ' + $_.Exception.Message) }
    }

    'Rollback' {
        if (-not (Test-Path -LiteralPath $backupDir)) { Fail ('no task backups under ' + $backupDir) }
        $latest = Get-ChildItem -LiteralPath $backupDir -Filter ($SupervisorTaskName + '_*.xml') -ErrorAction SilentlyContinue | Sort-Object LastWriteTime -Descending | Select-Object -First 1
        if (-not $latest) { Fail ('no backup XML for ' + $SupervisorTaskName) }
        Say ('restoring ' + $latest.FullName)
        if ($DryRun) { Say ('DRY RUN: would restore with schtasks /Create /XML and unregister ' + $WatchdogTaskName); exit 0 }
        & schtasks.exe /Create /TN $SupervisorTaskName /XML $latest.FullName /F 2>&1 | Out-String | Write-Output
        if ($LASTEXITCODE -ne 0) { Fail 'schtasks /Create /XML failed' }
        $wv = Get-TaskView $WatchdogTaskName
        if ($wv.exists) {
            try { Unregister-ScheduledTask -TaskName $WatchdogTaskName -Confirm:$false -ErrorAction Stop; Say ('unregistered {0}' -f $WatchdogTaskName) } catch { Say ('watchdog unregister failed: ' + $_.Exception.Message) }
        }
        Show-TaskView (Get-TaskView $SupervisorTaskName)
        Say 'rollback complete (heartbeat file and ALERTS left for the record; delete runtime_store/long_run/supervisor_heartbeat.json if you revert to the old script)'
    }

    'WatchdogDryRun' {
        Say 'running one watchdog check (DryRun: no writes, no restart)'
        & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $watchdogScript -RepoRoot $repo -TaskName $SupervisorTaskName -DryRun -Json
        Say ('watchdog exit=' + $LASTEXITCODE)
    }
}
