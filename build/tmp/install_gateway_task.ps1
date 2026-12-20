# install_gateway_task.ps1
# ---------------------------------------------------------------------------
# Register the gateway's OWN independent lifecycle task (PhoenixGateway),
# owner = build\tmp\gateway_loop.ps1.  The long-run supervisor no longer
# starts/stops/recycles the gateway.
#
# NOT RUN by the process-isolation change.  Default is a read-only plan.
#   -Install    register/update PhoenixGateway (AtStartup)
#   -Uninstall  remove the PhoenixGateway task (does NOT kill a gateway child)
#   -Start      start the task
#   -Stop       human-only safe stop: writes gateway_owner.stop so the wrapper
#               stops ITS OWN child and exits (no image-name/port kill)
# ---------------------------------------------------------------------------
param(
    [switch]$Install,
    [switch]$Uninstall,
    [switch]$Start,
    [switch]$Stop,
    [int]$StopWaitSec = 30
)
$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path -LiteralPath (Split-Path -Parent (Split-Path -Parent $PSScriptRoot))).Path
$loop = Join-Path $repo 'build\tmp\gateway_loop.ps1'
$runDir = Join-Path $repo 'runtime_store\long_run'
$taskName = 'PhoenixGateway'
$stopFile = Join-Path $runDir 'gateway_owner.stop'

function Show-Plan {
    Write-Output ('repo          = ' + $repo)
    Write-Output ('owner script  = ' + $loop)
    Write-Output ('task          = ' + $taskName)
    Write-Output 'Default is a plan only. Use -Install, -Start, -Stop or -Uninstall explicitly.'
    Write-Output 'The gateway binds the service port published in runtime_store\long_run\port.txt (default 5096).'
}

if ($Uninstall) {
    $t = Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
    if ($t) { Unregister-ScheduledTask -TaskName $taskName -Confirm:$false -ErrorAction Stop }
    Write-Output ('uninstalled task ' + $taskName + ' (gateway process untouched)')
    exit 0
}
if ($Stop) {
    if (-not (Test-Path -LiteralPath $runDir)) { New-Item -ItemType Directory -Force -Path $runDir | Out-Null }
    Set-Content -LiteralPath $stopFile -Value ('human stop at ' + (Get-Date).ToString('o')) -Encoding ascii
    $deadline = (Get-Date).AddSeconds($StopWaitSec)
    while ((Get-Date) -lt $deadline) {
        if (-not (Test-Path -LiteralPath (Join-Path $runDir 'gateway_wrapper.pid'))) { break }
        Start-Sleep -Milliseconds 500
    }
    # Confirm the pre-existing owner actually exited.  A wrapper started before
    # the isolation fix has no sentinel handler and can still be running here.
    $wrapperText = 'none'
    $wrapperPidFile = Join-Path $runDir 'gateway_wrapper.pid'
    if (Test-Path -LiteralPath $wrapperPidFile) {
        [int]$ownerPid = 0
        $rawPid = (Get-Content -LiteralPath $wrapperPidFile -Raw -ErrorAction SilentlyContinue)
        if ($rawPid -and [int]::TryParse($rawPid.Trim(), [ref]$ownerPid) -and $ownerPid -gt 0) {
            $ownerProc = Get-CimInstance Win32_Process -Filter "ProcessId=$ownerPid" -ErrorAction SilentlyContinue
            if ($ownerProc -and $ownerProc.CommandLine -match 'gateway_loop\.ps1') {
                $wrapperText = "running pid=$ownerPid"
            } else {
                $wrapperText = "stale pid=$ownerPid"
            }
        }
    }
    $childText = 'none'
    $childFile = Join-Path $runDir 'gateway_child.json'
    if (Test-Path -LiteralPath $childFile) {
        try {
            $child = Get-Content -LiteralPath $childFile -Raw | ConvertFrom-Json
            $childPid = [int]$child.pid
            $childProc = Get-CimInstance Win32_Process -Filter "ProcessId=$childPid" -ErrorAction SilentlyContinue
            if ($childProc -and $childProc.ExecutablePath -eq (Join-Path $repo 'phoenix_main.exe')) {
                $childText = "running pid=$childPid"
            } else {
                $childText = "stale pid=$childPid"
            }
        } catch {
            $childText = 'unreadable record'
        }
    }
    if ($wrapperText -like 'running *' -or $childText -like 'running *') {
        Write-Output ('STOP NOT CONFIRMED: wrapper=' + $wrapperText + ' gateway_child=' + $childText)
        Write-Output ('The running process may predate the isolation fix and ignored the sentinel. Stop only the verified PID(s) recorded above, remove a stale sentinel/pid file, then rerun -Stop before starting ' + $taskName + '.')
        exit 2
    }
    Write-Output ('human stop confirmed: wrapper=' + $wrapperText + ' gateway_child=' + $childText)
    Write-Output ('human stop sentinel written: ' + $stopFile + ' (owner wrapper stops its own child and exits)')
    exit 0
}
if ($Install) {
    if (-not (Test-Path -LiteralPath $loop)) { throw ('owner script missing: ' + $loop) }
    $action = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument ('-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "' + $loop + '"')
    $trigger = New-ScheduledTaskTrigger -AtStartup
    $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1) -MultipleInstances IgnoreNew -StartWhenAvailable
    $principal = New-ScheduledTaskPrincipal -UserId ($env:USERDOMAIN + '\' + $env:USERNAME) -LogonType Interactive -RunLevel Highest
    Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger -Settings $settings -Principal $principal -Force | Out-Null
    Write-Output ('registered independent gateway task ' + $taskName + ' -> ' + $loop)
    if (-not $Start) { Write-Output 'Task installed but NOT started; use -Start when you intend to hand gateway ownership to it.' }
    exit 0
}
if ($Start) {
    Start-ScheduledTask -TaskName $taskName -ErrorAction Stop
    Write-Output ('started task ' + $taskName)
    exit 0
}
Show-Plan
