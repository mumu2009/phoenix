# process_isolation_tests.ps1
# ---------------------------------------------------------------------------
# Negative controls for the process-isolation fix (2026-12-20).
#
# Proves:
#   1. The ownership helper refuses to stop a process from another workspace,
#      a PID with a mismatched start time, and a PID it has no record for.
#   2. A process with a valid owned record IS stopped (positive control).
#   3. A foreign TCP listener is only observed (read-only port lookup); it is
#      left alive.
#   4. The cooperative B perf window denies a second owner, cannot be released
#      by a wrong token, and is released by its owner; build_guard DEFERS
#      (exit 75) instead of killing.
#   5. Source audit: supervisor has no gateway lifecycle, no port/image kill,
#      no global mutex; gateway wrapper has no recycle.request channel; build
#      and start scripts have no global taskkill /IM phoenix_main|llama-server.
#
# Everything runs in %TEMP%; no production runtime file, task or process is
# touched.  Child processes started here are this test's own and are cleaned up
# in finally (exact PIDs only).
# ---------------------------------------------------------------------------
$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path -LiteralPath (Split-Path -Parent (Split-Path -Parent $PSScriptRoot))).Path
. (Join-Path $repo 'build\tmp\phoenix_process_ownership.ps1')
$psExe = (Get-Process -Id $PID).Path
$tmp = Join-Path $env:TEMP ('phoenix_process_isolation_test_' + [guid]::NewGuid().ToString('n'))
$wsA = Join-Path $tmp 'workspace_a'
$wsB = Join-Path $tmp 'workspace_b'
New-Item -ItemType Directory -Force -Path $wsA, $wsB | Out-Null
$script:Failures = New-Object System.Collections.Generic.List[string]
$script:Passes = 0
function Check {
    param([string]$Name, [bool]$Condition, [string]$Detail = '')
    if ($Condition) {
        $script:Passes++
        Write-Output ("PASS  " + $Name)
    } else {
        $script:Failures.Add($Name + ' ' + $Detail) | Out-Null
        Write-Output ("FAIL  " + $Name + ' ' + $Detail)
    }
}
function Start-Dummy {
    param([string]$Command)
    $enc = [Convert]::ToBase64String([System.Text.Encoding]::Unicode.GetBytes($Command))
    return Start-Process -FilePath $psExe -ArgumentList @('-NoProfile', '-EncodedCommand', $enc) -WindowStyle Hidden -PassThru
}
function Get-CodeLines {
    # strip full-line comments so audit rules do not trip on explanatory text
    param([string]$Path)
    $ext = [System.IO.Path]::GetExtension($Path).ToLowerInvariant()
    $out = New-Object System.Collections.Generic.List[string]
    foreach ($ln in (Get-Content -LiteralPath $Path -ErrorAction Stop)) {
        $t = $ln.Trim()
        if ($ext -eq '.ps1' -and $t.StartsWith('#')) { continue }
        if ($ext -eq '.bat' -and ($t -match '^(?i)rem\b' -or $t.StartsWith('::'))) { continue }
        if ($ext -eq '.py' -and $t.StartsWith('#')) { continue }
        $out.Add($ln) | Out-Null
    }
    return $out
}
$children = New-Object System.Collections.Generic.List[object]
try {
    # Make sure the helper is loaded and the repo key is per-workspace.
    Check 'repo key is workspace-specific' ((Get-PhoenixRepoKey -RepoRoot $wsA) -ne (Get-PhoenixRepoKey -RepoRoot $wsB))
    Check 'mutex name is workspace-specific' ((Get-PhoenixMutexName -RepoRoot $wsA) -ne (Get-PhoenixMutexName -RepoRoot $wsB))

    # ---- 1. negative controls: foreign workspace / wrong start / no record --
    $foreign = Start-Dummy 'Start-Sleep -Seconds 180'
    $children.Add($foreign) | Out-Null
    $recForeignWs = New-PhoenixOwnedRecord -Process $foreign -Workspace $wsB -Role 'foreign-test' -AllowExternalExe
    $stopped = Stop-PhoenixOwnedProcess -Record $recForeignWs -Workspace $wsA
    $foreign.Refresh()
    Check 'foreign-workspace record is refused' (-not $stopped)
    Check 'foreign-workspace process is still alive' (-not $foreign.HasExited)

    $recWrongStart = New-PhoenixOwnedRecord -Process $foreign -Workspace $wsA -Role 'pid-reuse-test' -AllowExternalExe
    $recWrongStart.startUtc = ([datetime]$recWrongStart.startUtc).AddHours(2).ToString('o')
    $stopped2 = Stop-PhoenixOwnedProcess -Record $recWrongStart -Workspace $wsA
    $foreign.Refresh()
    Check 'mismatched start time (pid reuse) is refused' (-not $stopped2)
    Check 'mismatched-start process is still alive' (-not $foreign.HasExited)

    $stopped3 = Stop-PhoenixOwnedProcess -Record ([pscustomobject]@{ workspace = $wsA; pid = 999999 }) -Workspace $wsA
    Check 'missing/absent record is refused' (-not $stopped3)

    # ---- 2. positive control: exact owned record IS stopped -----------------
    $owned = Start-Dummy 'Start-Sleep -Seconds 180'
    $children.Add($owned) | Out-Null
    $recOwned = New-PhoenixOwnedRecord -Process $owned -Workspace $wsA -Role 'owned-test' -AllowExternalExe
    $stoppedOwn = Stop-PhoenixOwnedProcess -Record $recOwned -Workspace $wsA
    try { $owned.WaitForExit(5000) | Out-Null } catch {}
    $owned.Refresh()
    Check 'owned record is accepted and stopped' ($stoppedOwn)
    Check 'owned process exited after verified stop' ($owned.HasExited)

    # ---- 3. foreign listener is only observed -------------------------------
    $probePort = 23456
    $listener = Start-Dummy ("`$l=[System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Loopback,$probePort); `$l.Start(); Start-Sleep -Seconds 180")
    $children.Add($listener) | Out-Null
    $lpid = 0
    for ($i = 0; $i -lt 40; $i++) {
        Start-Sleep -Milliseconds 250
        $lpid = Get-PhoenixPortOwner -Port $probePort
        if ($lpid -gt 0) { break }
    }
    Check 'foreign listener observed on probe port' ($lpid -eq $listener.Id)
    Check 'port is reported not free' (-not (Test-PhoenixPortFree -Port $probePort))
    $listener.Refresh()
    Check 'foreign listener left alive by read-only port lookup' (-not $listener.HasExited)
    # Shared ports are not ownable.
    $threw = $false
    try { Assert-PhoenixOwnedPort -Port 8082 } catch { $threw = $true }
    Check 'shared port 8082 is rejected for owned services' $threw
    $threw2 = $false
    try { Assert-PhoenixOwnedPort -Port 8093 } catch { $threw2 = $true }
    Check 'shared port 8093 is rejected for owned services' $threw2

    # ---- 4. cooperative B perf window ---------------------------------------
    $lock = Join-Path $tmp 'coord\perf_window.lock'
    $acqB = Enter-PhoenixPerfWindowLock -OwnerLine 'B-perf-test' -Workspace $wsB -LeaseSec 600 -LockPath $lock
    Check 'B perf window acquired by first owner' $acqB.acquired
    $acqA = Enter-PhoenixPerfWindowLock -OwnerLine 'A5-test' -Workspace $wsA -LeaseSec 600 -LockPath $lock
    Check 'second owner is denied while B window is active' (-not $acqA.acquired)
    $st = Get-PhoenixPerfWindowStatus -LockPath $lock
    Check 'status reports B owner and active pid' ($st.active -and $st.ownerLine -eq 'B-perf-test' -and $st.pid -eq $PID)
    Check 'wrong token cannot release B window' (-not (Exit-PhoenixPerfWindowLock -Token 'wrong' -Workspace $wsB -LockPath $lock))
    Check 'B window still present after wrong-token release' (Test-Path -LiteralPath $lock)

    # build_guard must DEFER, not kill, while the window is held.
    $guard = Join-Path $repo 'tools\build_guard.ps1'
    $out = & $psExe -NoProfile -ExecutionPolicy Bypass -File $guard -Root $wsA -PerfLock $lock 2>&1 | Out-String
    $gcode = $LASTEXITCODE
    Check 'build_guard defers during B window (exit 75)' ($gcode -eq 75) ('exit=' + $gcode + ' out=' + ($out -replace '\s+', ' '))
    $st2 = Get-PhoenixPerfWindowStatus -LockPath $lock
    Check 'B owner process still alive after guard deferral' ($st2.pidAlive -and $st2.active)

    Check 'B token releases the window' (Exit-PhoenixPerfWindowLock -Token $acqB.token -Workspace $wsB -LockPath $lock)
    Check 'lock file removed after owner release' (-not (Test-Path -LiteralPath $lock))
    $out2 = & $psExe -NoProfile -ExecutionPolicy Bypass -File $guard -Root $wsA -PerfLock $lock 2>&1 | Out-String
    $gcode2 = $LASTEXITCODE
    Check 'build_guard is clear after release' ($gcode2 -eq 0) ('exit=' + $gcode2)

    # ---- 4b. scoped stop helper: another workspace's process is untouched ---
    $scopeHelper = Join-Path $repo 'tools\stop_own_processes.ps1'
    $leaf = Split-Path -Leaf $psExe
    $scopeProc = Start-Process -FilePath $psExe -ArgumentList ('-NoProfile -Command "Start-Sleep -Seconds 180; # ' + $wsB + '"') -WindowStyle Hidden -PassThru
    $children.Add($scopeProc) | Out-Null
    Start-Sleep -Milliseconds 500
    & $psExe -NoProfile -ExecutionPolicy Bypass -File $scopeHelper -Root $wsA -Name $leaf -Quiet | Out-Null
    $scopeProc.Refresh()
    Check 'scoped stop does not touch another workspace process' (-not $scopeProc.HasExited)
    & $psExe -NoProfile -ExecutionPolicy Bypass -File $scopeHelper -Root $wsB -Name $leaf -Quiet | Out-Null
    try { $scopeProc.WaitForExit(5000) | Out-Null } catch {}
    $scopeProc.Refresh()
    Check 'scoped stop stops its own workspace process' ($scopeProc.HasExited)

    # ---- 5. source audit ----------------------------------------------------
    $supPath = Join-Path $repo 'build\tmp\supervisor.ps1'
    $sup = (Get-CodeLines $supPath) -join "`n"
    Check 'supervisor has no gateway StartGw' ($sup -notmatch '(?m)^function\s+StartGw\b')
    Check 'supervisor has no Check-Gateway' ($sup -notmatch '(?m)^function\s+Check-Gateway\b')
    Check 'supervisor has no Request-Recycle' ($sup -notmatch 'Request-Recycle')
    Check 'supervisor writes no recycle.request' ($sup -notmatch 'recycle\.request')
    Check 'supervisor has no Get-NetTCPConnection / Stop-Process' (($sup -notmatch 'Get-NetTCPConnection') -and ($sup -notmatch 'Stop-Process'))
    Check 'supervisor has no bootWatchdog parameter/logic' ($sup -notmatch '(?i)bootWatchdog|StallThreshold|StallWindowSec')
    Check 'supervisor uses per-workspace mutex helper' ($sup -match 'Get-PhoenixMutexName')
    Check 'supervisor owns services by private port + record' (($sup -match 'Test-PhoenixSharedPort') -and ($sup -match 'Test-PhoenixOwnedRecord') -and ($sup -match 'Get-PhoenixPortOwner'))
    Check 'supervisor defers to cooperative perf window' ($sup -match 'Test-PerfWindowDeferral')
    Check 'supervisor has no global supervisor mutex literal' ($sup -notmatch 'Global\\PhoenixLongRunSupervisor')
    $mirrorPath = Join-Path $repo 'tools\supervisor_longrun.ps1'
    Check 'tools/supervisor_longrun.ps1 mirrors the fixed supervisor' ((Get-FileHash -LiteralPath $supPath).Hash -eq (Get-FileHash -LiteralPath $mirrorPath).Hash)

    $gwPath = Join-Path $repo 'build\tmp\gateway_loop.ps1'
    $gw = (Get-CodeLines $gwPath) -join "`n"
    Check 'gateway wrapper has no recycle.request channel' (($gw -notmatch 'recycle\.request') -and ($gw -notmatch 'Get-RecycleRequest') -and ($gw -notmatch 'Wait-Recycle'))
    Check 'gateway wrapper has no Stop-Process/taskkill' (($gw -notmatch 'Stop-Process') -and ($gw -notmatch '(?i)taskkill'))
    Check 'gateway wrapper stops own child only' ($gw -match 'Stop-OwnChild')
    Check 'gateway wrapper has human-only stop sentinel' ($gw -match 'gateway_owner\.stop')

    $bat = (Get-CodeLines (Join-Path $repo 'compile.bat')) -join "`n"
    Check 'compile.bat has no taskkill' ($bat -notmatch '(?i)taskkill')
    Check 'compile.bat runs scoped build_guard' ($bat -match 'build_guard\.ps1')
    Check 'compile.bat has no /IM phoenix_main' ($bat -notmatch '(?i)/IM\s+phoenix_main')
    $one = (Get-CodeLines (Join-Path $repo 'start_079_oneclick.bat')) -join "`n"
    Check 'oneclick has no global taskkill /IM' ($one -notmatch '(?i)taskkill\s+/IM')
    Check 'oneclick uses scoped stop helper' ($one -match 'stop_own_processes\.ps1')
    $launcher = (Get-CodeLines (Join-Path $repo 'tools\start_079_launcher.py')) -join "`n"
    Check 'launcher has no taskkill' ($launcher -notmatch '(?i)taskkill')
    Check 'launcher uses scoped stop helper' ($launcher -match 'stop_own_processes\.ps1')
    $bc = Get-Content -LiteralPath (Join-Path $repo 'tools\code_bridge\harness\build_candidate.py') -Raw
    Check 'bridge build defers to perf window' ($bc -match 'perf_window_lock' -and $bc -match 'return 75')
    Check 'bridge build is below-normal priority by default' ($bc -match 'BELOW_NORMAL = 0 if os\.environ\.get\("BRIDGE_BUILD_NORMAL_PRIORITY"\) == "1" else 0x4000')
    $warm = (Get-CodeLines (Join-Path $repo 'tools\start_warm_onnx.ps1')) -join "`n"
    Check 'warm ONNX start never kills a shared service' ($warm -notmatch 'Stop-Process')
    $warmStop = (Get-CodeLines (Join-Path $repo 'tools\stop_warm_onnx.ps1')) -join "`n"
    Check 'warm ONNX stop requires workspace proof or -Force' (($warmStop -match 'metaWorkspace') -and ($warmStop -match '\[switch\]\$Force'))
    $w5 = (Get-CodeLines (Join-Path $repo 'tools\window5_apply.ps1')) -join "`n"
    Check 'window5 apply no longer sweeps gateway_loop/phoenix_main by name' (($w5 -notmatch 'CommandLine -match ''gateway_loop') -and ($w5 -match 'stop_own_processes\.ps1'))
    $lh = (Get-CodeLines (Join-Path $repo 'tools\launch_headless.py')) -join "`n"
    Check 'launch_headless has no taskkill and no :8082 port kill' (($lh -notmatch '(?i)taskkill') -and ($lh -notmatch 'netstat'))
    foreach ($hf in @('tools\host_full_flow_main45.ps1', 'tools\host_full_flow_questionaire.ps1', 'tools\host_scope_soak_2h.ps1')) {
        $txt = (Get-CodeLines (Join-Path $repo $hf)) -join "`n"
        Check ((Split-Path -Leaf $hf) + ' has no global phoenix_main Stop-Process') (($txt -notmatch 'Get-Process\s+-Name\s+phoenix_main[^\r\n]*Stop-Process') -and ($txt -match 'stop_own_processes\.ps1'))
    }
    foreach ($bf in @('tools\run_memory_tier_benchmark_phoenix_llamaserver.ps1', 'tools\run_tri_sequential.ps1')) {
        $txt = (Get-CodeLines (Join-Path $repo $bf)) -join "`n"
        Check ((Split-Path -Leaf $bf) + ' has no global ollama/llama-server sweep') (($txt -notmatch 'Get-Process\s+ollama,llama-server,phoenix_main') -and ($txt -match 'stop_own_processes\.ps1'))
    }
    $at = (Get-CodeLines (Join-Path $repo 'tools\auto_tune_phoenix_params.py')) -join "`n"
    Check 'auto_tune has no global taskkill/wmic sweep' (($at -notmatch '\["taskkill"') -and ($at -notmatch '\["wmic"') -and ($at -notmatch '\["pkill"') -and ($at -match 'stop_own_processes\.ps1'))
    foreach ($tf in @('test\apis\runtest.bat', 'test\apis\run_backend_matrix.bat')) {
        $txt = (Get-CodeLines (Join-Path $repo $tf)) -join "`n"
        Check ((Split-Path -Leaf $tf) + ' has no taskkill /IM') (($txt -notmatch '(?i)taskkill\s+/IM') -and ($txt -match 'stop_own_processes\.ps1'))
    }
    $apimain = (Get-CodeLines (Join-Path $repo 'test\apis\main.py')) -join "`n"
    Check 'test/apis/main.py has no default global taskkill' (($apimain -notmatch '(?i)taskkill') -and ($apimain -match 'stop_own_processes\.ps1'))
    $profMain = (Get-CodeLines (Join-Path $repo 'test\prof\main.py')) -join "`n"
    Check 'test/prof/main.py no longer kills shared ollama by image name' (($profMain -notmatch '\["taskkill"') -and ($profMain -notmatch 'proc\.kill\(\)'))
    $profOff = (Get-CodeLines (Join-Path $repo 'test\prof\offline_matrix.py')) -join "`n"
    Check 'test/prof/offline_matrix.py uses scoped stop only' (($profOff -notmatch '\["taskkill"') -and ($profOff -match 'stop_own_processes\.ps1'))

    # Parse all changed PowerShell files (syntax gate).
    foreach ($f in @($supPath, $gwPath, (Join-Path $repo 'build\tmp\phoenix_process_ownership.ps1'), (Join-Path $repo 'build\tmp\perf_window.ps1'), (Join-Path $repo 'build\tmp\install_gateway_task.ps1'), (Join-Path $repo 'tools\build_guard.ps1'), (Join-Path $repo 'tools\stop_own_processes.ps1'), (Join-Path $repo 'tools\start_production.ps1'), (Join-Path $repo 'tools\start_warm_onnx.ps1'), (Join-Path $repo 'tools\stop_warm_onnx.ps1'), (Join-Path $repo 'tools\window5_apply.ps1'))) {
        $tok = $null; $err = $null
        [System.Management.Automation.Language.Parser]::ParseFile($f, [ref]$tok, [ref]$err) | Out-Null
        Check ('parse ok: ' + (Split-Path -Leaf $f)) ($err.Count -eq 0) (($err | ForEach-Object { $_.Message }) -join '; ')
    }
} finally {
    foreach ($c in $children) {
        try { if (-not $c.HasExited) { Stop-Process -Id $c.Id -Force -ErrorAction SilentlyContinue } } catch {}
        try { $c.Dispose() } catch {}
    }
    try { Remove-Item -LiteralPath $tmp -Recurse -Force -ErrorAction SilentlyContinue } catch {}
}
Write-Output ('RESULT: passes={0} failures={1}' -f $script:Passes, $script:Failures.Count)
if ($script:Failures.Count -gt 0) {
    $script:Failures | ForEach-Object { Write-Output ('FAILED: ' + $_) }
    exit 1
}
exit 0
