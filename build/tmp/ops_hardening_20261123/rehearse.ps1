# Isolated rehearsal for doc/v10.1/ops_hardening.md.
# Runs the EDITED build\tmp\supervisor.ps1 + build\tmp\gateway_loop.ps1 in
# per-case isolated roots (own cwd, own ports 54xx, own runtime_store) against
# build\tmp\ops_hardening_20261123\fake_gateway.exe.
#
# It never starts, stops or signals a production process:
#   * the only production processes it reads are read-only (Get-Process /
#     Get-NetTCPConnection) and it asserts they are untouched after every case;
#   * every process it stops is verified by recorded pid + command line
#     (isolated directory) first.
#
# Cases:
#   01 healthy            - normally healthy gateway is NOT recycled
#   02 single slow probe  - one delayed probe logs STALL, no recycle (2026-11-21)
#   03 boot watchdog      - noport child: gdb capture in stacks\ + wrapper recycle
#   04 three stalls       - exactly one stall-action recycle
#   05 port rotation      - wrapper re-picks a free port when the base is held
#   06 8B gone log        - parent-side death log with the real exit code
#   07 unset args         - PRODUCTION PATH: AI_GATEWAY_ARGS unset => empty
#                           ArgumentList must still spawn + health + arm the
#                           boot watchdog (2026-11-23 activation failure)
param(
    [string]$RepoRoot = 'E:\079\v6.0Alixander\phoenix'
)
$ErrorActionPreference = 'Continue'
$base = Join-Path $RepoRoot 'build\tmp\ops_hardening_20261123'
$srcSup = Join-Path $RepoRoot 'build\tmp\supervisor.ps1'
$srcWrap = Join-Path $RepoRoot 'build\tmp\gateway_loop.ps1'
$fakeExeSrc = Join-Path $base 'fake_gateway.exe'
$evidence = Join-Path $base 'evidence'
$isoRoot = Join-Path $base 'iso'
$resultsPath = Join-Path $base 'results.json'
$harnessLog = Join-Path $base 'rehearsal.log'
New-Item -ItemType Directory -Force $evidence | Out-Null
New-Item -ItemType Directory -Force $isoRoot | Out-Null

function HLog($m) {
    $line = (Get-Date -Format 'yyyy-MM-dd HH:mm:ss.fff') + ' ' + $m
    Write-Host $line
    Add-Content -Path $harnessLog -Value $line -Encoding utf8
}

# ---------------- production safety snapshot (read-only) ------------------
function Get-ProdSnapshot {
    $pids = @{}
    foreach ($p in Get-Process phoenix_main -ErrorAction SilentlyContinue) { $pids["$($p.Id)"] = $p.StartTime.ToString('o') }
    $gw = $null; $b8 = $null; $coder = $null
    $c1 = Get-NetTCPConnection -LocalPort 5096 -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($c1) { $gw = $c1.OwningProcess }
    $c2 = Get-NetTCPConnection -LocalPort 8082 -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($c2) { $b8 = $c2.OwningProcess }
    $c3 = Get-NetTCPConnection -LocalPort 8093 -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($c3) { $coder = $c3.OwningProcess }
    return [pscustomobject]@{ pids = $pids; gw = $gw; b8 = $b8; coder = $coder }
}
$prodBefore = Get-ProdSnapshot
if (-not $prodBefore.gw) { throw 'production gateway :5096 has no listener - aborting rehearsal (nothing to protect? no: live state expected)' }
HLog ("[safety] production snapshot: :5096 pid={0} :8082 pid={1} :8093 pid={2} phoenix_main pids={3}" -f $prodBefore.gw, $prodBefore.b8, $prodBefore.coder, (($prodBefore.pids.Keys | Sort-Object) -join ','))

function Assert-ProdIntact([string]$Phase) {
    $now = Get-ProdSnapshot
    $issues = @()
    foreach ($k in $prodBefore.pids.Keys) {
        if (-not $now.pids.ContainsKey($k)) { $issues += "phoenix_main pid=$k disappeared" }
    }
    if ($prodBefore.gw -and $now.gw -ne $prodBefore.gw) { $issues += "5096 owner changed $($prodBefore.gw) -> $($now.gw)" }
    if ($prodBefore.b8 -and $now.b8 -ne $prodBefore.b8) { $issues += "8082 owner changed $($prodBefore.b8) -> $($now.b8)" }
    if ($prodBefore.coder -and $now.coder -ne $prodBefore.coder) { $issues += "8093 owner changed $($prodBefore.coder) -> $($now.coder)" }
    if ($issues.Count -gt 0) { throw "PRODUCTION SAFETY VIOLATION ($Phase): $($issues -join '; ')" }
    HLog "[safety] production intact at $Phase (gateway=$($now.gw) 8B=$($now.b8) coder=$($now.coder))"
}

# ------------------------------- helpers ----------------------------------
function Get-Log([string]$Path) {
    if (Test-Path $Path) { return (Get-Content -LiteralPath $Path -Raw -ErrorAction SilentlyContinue) }
    return ''
}
function Count-Regex([string]$Text, [string]$Pattern) {
    if (-not $Text) { return 0 }
    return ([regex]::Matches($Text, $Pattern)).Count
}
function Wait-For([scriptblock]$Probe, [int]$TimeoutSec, [int]$IntervalMs = 250) {
    $deadline = (Get-Date).AddSeconds($TimeoutSec)
    while ((Get-Date) -lt $deadline) {
        if (& $Probe) { return $true }
        Start-Sleep -Milliseconds $IntervalMs
    }
    return $false
}
function New-Case([string]$Name) {
    $iso = Join-Path $isoRoot $Name
    if (Test-Path $iso) { Remove-Item -LiteralPath $iso -Recurse -Force }
    New-Item -ItemType Directory -Force (Join-Path $iso 'build\tmp') | Out-Null
    New-Item -ItemType Directory -Force (Join-Path $iso 'runtime_store\long_run') | Out-Null
    Copy-Item -LiteralPath $srcSup -Destination (Join-Path $iso 'build\tmp\supervisor.ps1') -Force
    Copy-Item -LiteralPath $srcWrap -Destination (Join-Path $iso 'build\tmp\gateway_loop.ps1') -Force
    # per-case fake exe: its command line then identifies the isolated case
    Copy-Item -LiteralPath $fakeExeSrc -Destination (Join-Path $iso 'fake_gateway.exe') -Force
    return $iso
}
function Set-CaseEnv([string]$Iso, [int]$Port, [int]$WrapperBootSec, [string]$FakeArgs) {
    $env:AI_GATEWAY_EXE = Join-Path $Iso 'fake_gateway.exe'
    # An empty $FakeArgs means UNSET, which is the production path: no
    # AI_GATEWAY_ARGS -> the wrapper's $exeArgs is an empty array.  Windows
    # PowerShell 5.1 rejects an empty -ArgumentList (2026-11-23 failure), so
    # this branch must be exercised, not skipped.
    if ($FakeArgs) {
        $env:AI_GATEWAY_ARGS = $FakeArgs
    } else {
        Remove-Item Env:AI_GATEWAY_ARGS -ErrorAction SilentlyContinue
    }
    $env:AI_WRAPPER_PORT_BASE = "$Port"
    $env:AI_WRAPPER_PORT_MAX = "$($Port + 20)"
    $env:AI_WRAPPER_BOOT_WATCHDOG_SEC = "$WrapperBootSec"
    $env:AI_WRAPPER_POLL_SEC = '1'
    $env:FAKE_SLOW_FLAG = Join-Path $Iso 'slow.flag'
}
function Start-Sup([string]$Iso, [int]$Port, [string]$MutexSuffix, [int]$BootSec, [int]$ProbeTimeoutSec) {
    $sup = Join-Path $Iso 'build\tmp\supervisor.ps1'
    $rd = Join-Path $Iso 'runtime_store\long_run'
    $fmt = '-NoProfile -ExecutionPolicy Bypass -File "{0}" -RepoRoot "{1}" -MutexName "Global\OpsHarden_{2}" -DefaultGatewayPort {3} -BootWatchdogSec {4} -StallThreshold 3 -StallWindowSec 600 -ProbeTimeoutSec {5} -ProbeEverySec 1 -No8B -NoCoder -LogHealthy'
    $argLine = $fmt -f $sup, $Iso, $MutexSuffix, $Port, $BootSec, $ProbeTimeoutSec
    return Start-Process -FilePath 'powershell.exe' -ArgumentList $argLine -WindowStyle Hidden -PassThru `
        -RedirectStandardOutput (Join-Path $rd 'supervisor.stdout.log') -RedirectStandardError (Join-Path $rd 'supervisor.stderr.log')
}
function Stop-Case([string]$Iso, $SupProc) {
    $rd = Join-Path $Iso 'runtime_store\long_run'
    HLog "[stop] $Iso"
    if ($SupProc) {
        try { if (-not $SupProc.HasExited) { Stop-Process -Id $SupProc.Id -Force -ErrorAction SilentlyContinue } } catch {}
    }
    Start-Sleep -Milliseconds 400
    # The wrapper pid is recorded by the SUPERVISOR ("gateway wrapper started
    # pid=..." in supervisor.log); gateway_loop.log itself only has
    # "wrapper starting".  Fall back to the wrapper's own pid file.
    $wpid = 0
    $supLogPath = Join-Path $rd 'supervisor.log'
    if (Test-Path $supLogPath) {
        $m = Select-String -Path $supLogPath -Pattern 'gateway wrapper started pid=(\d+)' | Select-Object -Last 1
        if ($m) { $wpid = [int]$m.Matches[0].Groups[1].Value }
    }
    if (-not $wpid) {
        $wf = Join-Path $rd 'gateway_wrapper.pid'
        if (Test-Path $wf) {
            $raw = (Get-Content -LiteralPath $wf -Raw -ErrorAction SilentlyContinue).Trim()
            if ($raw -match '^\d+$') { $wpid = [int]$raw }
        }
    }
    if ($wpid -gt 0) {
        $wp = Get-CimInstance Win32_Process -Filter "ProcessId=$wpid" -ErrorAction SilentlyContinue
        if ($wp -and $wp.CommandLine -and $wp.CommandLine.IndexOf($Iso, [System.StringComparison]::OrdinalIgnoreCase) -ge 0) {
            HLog "[stop] wrapper pid=$wpid (verified isolated command line)"
            Stop-Process -Id $wpid -Force -ErrorAction SilentlyContinue
        } elseif ($wp) {
            HLog "[stop] wrapper pid=$wpid NOT stopped (command line does not contain the isolated dir)"
        } else {
            HLog "[stop] wrapper pid=$wpid already gone"
        }
    }
    Start-Sleep -Milliseconds 400
    $cf = Join-Path $rd 'gateway_child.json'
    if (Test-Path $cf) {
        try {
            $j = Get-Content -LiteralPath $cf -Raw | ConvertFrom-Json
            if ($j.pid) {
                $cp = Get-Process -Id ([int]$j.pid) -ErrorAction SilentlyContinue
                if ($cp) {
                    HLog "[stop] child pid=$($j.pid) from gateway_child.json"
                    Stop-Process -Id ([int]$j.pid) -Force -ErrorAction SilentlyContinue
                }
            }
        } catch {}
    }
    # safety net: only fake_gateway.exe processes whose command line names THIS iso dir
    Get-CimInstance Win32_Process -Filter "Name='fake_gateway.exe'" -ErrorAction SilentlyContinue |
        Where-Object { $_.CommandLine -and $_.CommandLine.IndexOf($Iso, [System.StringComparison]::OrdinalIgnoreCase) -ge 0 } |
        ForEach-Object {
            HLog "[stop] leftover fake child pid=$($_.ProcessId) (isolated dir match)"
            Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue
        }
    Start-Sleep -Milliseconds 500
}
function Save-Evidence([string]$Iso, [string]$Name) {
    $dst = Join-Path $evidence $Name
    if (Test-Path $dst) { Remove-Item -LiteralPath $dst -Recurse -Force }
    New-Item -ItemType Directory -Force $dst | Out-Null
    $rd = Join-Path $Iso 'runtime_store\long_run'
    foreach ($f in @('supervisor.log', 'supervisor.stdout.log', 'supervisor.stderr.log', 'gateway_loop.log', 'gateway.log', 'gateway.err.log', 'port.txt', 'gateway_child.json', 'recycle.request')) {
        $s = Join-Path $rd $f
        if (Test-Path $s) { Copy-Item -LiteralPath $s -Destination (Join-Path $dst $f) -Force }
    }
    $st = Join-Path $rd 'stacks'
    if (Test-Path $st) { Copy-Item -LiteralPath $st -Destination (Join-Path $dst 'stacks') -Recurse -Force }
}
function New-Result([string]$Name) {
    return [ordered]@{
        case = $Name
        startedAt = (Get-Date -Format o)
        finishedAt = $null
        pass = $false
        checks = @()
        evidence = (Join-Path $evidence $Name)
        pids = @{}
        ports = @{}
        counts = @{}
        notes = @()
    }
}
function Add-Check($Result, [string]$Name, [bool]$Ok, [string]$Detail) {
    $Result.checks += [ordered]@{ name = $Name; ok = $Ok; detail = $Detail }
    if (-not $Ok -and -not $Result.notes.Contains("FAILED: $Name")) { $Result.notes += "FAILED: $Name ($Detail)" }
}

# ------------------------------- cases -----------------------------------
function Case-Healthy {
    $r = New-Result '01_healthy'
    $port = 5420
    $iso = New-Case '01_healthy'
    Set-CaseEnv $iso $port 120 'healthy'
    $rd = Join-Path $iso 'runtime_store\long_run'
    $sup = Start-Sup $iso $port 'healthy' 120 3
    $r.pids['supervisor'] = $sup.Id
    $seen = Wait-For { ((Get-Log (Join-Path $rd 'supervisor.log')) -match 'gateway healthy pid=') } 25
    $child1 = 0
    if (Test-Path (Join-Path $rd 'gateway_child.json')) {
        try { $child1 = [int](Get-Content (Join-Path $rd 'gateway_child.json') -Raw | ConvertFrom-Json).pid } catch {}
    }
    Start-Sleep -Seconds 9
    $child2 = 0
    $childPort = 0
    if (Test-Path (Join-Path $rd 'gateway_child.json')) {
        try {
            $j = Get-Content (Join-Path $rd 'gateway_child.json') -Raw | ConvertFrom-Json
            $child2 = [int]$j.pid
            $childPort = [int]$j.port
        } catch {}
    }
    Stop-Case $iso $sup
    Save-Evidence $iso '01_healthy'
    $supLog = Get-Log (Join-Path $rd 'supervisor.log')
    $loopLog = Get-Log (Join-Path $rd 'gateway_loop.log')
    $stackDir = Join-Path $rd 'stacks'
    $stacks = @()
    if (Test-Path $stackDir) { $stacks = @(Get-ChildItem -LiteralPath $stackDir -ErrorAction SilentlyContinue) }
    $r.pids['gatewayChildFirst'] = $child1
    $r.pids['gatewayChildLast'] = $child2
    $r.ports['chosen'] = $childPort
    $r.counts['healthyProbes'] = Count-Regex $supLog 'gateway healthy pid='
    $r.counts['stallLines'] = Count-Regex $supLog 'gateway STALL'
    $r.counts['recycleRequests'] = Count-Regex $supLog '\[recycle-request\]'
    $r.counts['wrapperRecycles'] = Count-Regex $loopLog 'recycle.request accepted'
    $r.counts['wrapperKillOwn'] = Count-Regex $loopLog 'stopping OWN child'
    Add-Check $r 'healthy probe observed' $seen ("healthy lines=" + $r.counts['healthyProbes'])
    Add-Check $r 'at least 5 healthy probes' ($r.counts['healthyProbes'] -ge 5) ("probes=" + $r.counts['healthyProbes'])
    Add-Check $r 'child pid stable (no recycle)' ($child1 -gt 0 -and $child1 -eq $child2) ("first=$child1 last=$child2")
    Add-Check $r 'no STALL lines' ($r.counts['stallLines'] -eq 0) ("stall=" + $r.counts['stallLines'])
    Add-Check $r 'no recycle request' ($r.counts['recycleRequests'] -eq 0) ("requests=" + $r.counts['recycleRequests'])
    Add-Check $r 'no wrapper recycle' ($r.counts['wrapperRecycles'] -eq 0 -and $r.counts['wrapperKillOwn'] -eq 0) ("accepted=" + $r.counts['wrapperRecycles'] + " killOwn=" + $r.counts['wrapperKillOwn'])
    Add-Check $r 'no gdb capture' ($stacks.Count -eq 0) ("stacks=" + $stacks.Count)
    $r.finishedAt = (Get-Date -Format o)
    $r.pass = ($r.checks | Where-Object { -not $_.ok }).Count -eq 0
    return $r
}

function Case-SingleSlowProbe {
    $r = New-Result '02_single_slow_probe'
    $port = 5430
    $iso = New-Case '02_single_slow_probe'
    $flag = Join-Path $iso 'slow.flag'
    Set-CaseEnv $iso $port 120 ("slowflag {0}" -f $flag)
    $rd = Join-Path $iso 'runtime_store\long_run'
    $sup = Start-Sup $iso $port 'slow' 120 1
    $r.pids['supervisor'] = $sup.Id
    $healthy = Wait-For { ((Get-Log (Join-Path $rd 'supervisor.log')) -match 'gateway healthy pid=') } 25
    $child1 = 0
    if (Test-Path (Join-Path $rd 'gateway_child.json')) {
        try { $child1 = [int](Get-Content (Join-Path $rd 'gateway_child.json') -Raw | ConvertFrom-Json).pid } catch {}
    }
    # Consume-once slow flag: the NEXT request that sees the flag is delayed
    # 3 s and the fake gateway deletes the flag, so exactly one probe is slow.
    # The wrapper just became healthy and sits in its 60 s post-boot wait, so
    # the supervisor's 1 s probe cadence consumes it.
    New-Item -ItemType File -Path $flag -Force | Out-Null
    $stallSeen = Wait-For { ((Get-Log (Join-Path $rd 'supervisor.log')) -match 'gateway STALL \(port listening') } 12
    $recovered = Wait-For { ((Get-Log (Join-Path $rd 'supervisor.log')) -match 'gateway recovered after') } 15
    Start-Sleep -Seconds 2
    $child2 = 0
    if (Test-Path (Join-Path $rd 'gateway_child.json')) {
        try { $child2 = [int](Get-Content (Join-Path $rd 'gateway_child.json') -Raw | ConvertFrom-Json).pid } catch {}
    }
    Stop-Case $iso $sup
    Save-Evidence $iso '02_single_slow_probe'
    $supLog = Get-Log (Join-Path $rd 'supervisor.log')
    $loopLog = Get-Log (Join-Path $rd 'gateway_loop.log')
    $stackDir = Join-Path $rd 'stacks'
    $stacks = @()
    if (Test-Path $stackDir) { $stacks = @(Get-ChildItem -LiteralPath $stackDir -ErrorAction SilentlyContinue) }
    $r.pids['gatewayChildFirst'] = $child1
    $r.pids['gatewayChildLast'] = $child2
    $r.counts['stallLines'] = Count-Regex $supLog 'gateway STALL'
    $r.counts['recoveredLines'] = Count-Regex $supLog 'gateway recovered after'
    $r.counts['recycleRequests'] = Count-Regex $supLog '\[recycle-request\]'
    $r.counts['stallActions'] = Count-Regex $supLog '\[stall-action\]'
    $r.counts['wrapperRecycles'] = Count-Regex $loopLog 'recycle.request accepted'
    Add-Check $r 'gateway became healthy first' $healthy 'healthy probe before slow window'
    Add-Check $r 'single slow probe observed' ($stallSeen -and $r.counts['stallLines'] -ge 1) ("stall=" + $r.counts['stallLines'])
    Add-Check $r 'exactly one consecutive STALL (consume-once)' ($r.counts['stallLines'] -eq 1) ("stall=" + $r.counts['stallLines'])
    Add-Check $r 'recovery logged' ($recovered -and $r.counts['recoveredLines'] -ge 1) ("recovered=" + $r.counts['recoveredLines'])
    Add-Check $r 'NO recycle request' ($r.counts['recycleRequests'] -eq 0) ("requests=" + $r.counts['recycleRequests'])
    Add-Check $r 'NO stall action' ($r.counts['stallActions'] -eq 0) ("actions=" + $r.counts['stallActions'])
    Add-Check $r 'NO wrapper recycle' ($r.counts['wrapperRecycles'] -eq 0) ("accepted=" + $r.counts['wrapperRecycles'])
    Add-Check $r 'child pid unchanged' ($child1 -gt 0 -and $child1 -eq $child2) ("first=$child1 last=$child2")
    Add-Check $r 'no gdb capture' ($stacks.Count -eq 0) ("stacks=" + $stacks.Count)
    $r.finishedAt = (Get-Date -Format o)
    $r.pass = ($r.checks | Where-Object { -not $_.ok }).Count -eq 0
    return $r
}

function Case-BootWatchdog {
    $r = New-Result '03_boot_watchdog_noport'
    $port = 5440
    $iso = New-Case '03_boot_watchdog_noport'
    # wrapper boot watchdog 60 s, supervisor boot watchdog 8 s: the supervisor
    # must fire first and capture the stack before the recycle.
    Set-CaseEnv $iso $port 60 'noport'
    $rd = Join-Path $iso 'runtime_store\long_run'
    $sup = Start-Sup $iso $port 'boot' 8 1
    $r.pids['supervisor'] = $sup.Id
    $reqSeen = Wait-For { ((Get-Log (Join-Path $rd 'supervisor.log')) -match '\[recycle-request\] reason=boot-watchdog') } 90
    $supLogNow = Get-Log (Join-Path $rd 'supervisor.log')
    $bootReqTs = (Get-Date -Format o)
    $firstChild = 0
    if (Test-Path (Join-Path $rd 'gateway_child.json')) {
        try { $firstChild = [int](Get-Content (Join-Path $rd 'gateway_child.json') -Raw | ConvertFrom-Json).pid } catch {}
    }
    $accepted = Wait-For { ((Get-Log (Join-Path $rd 'gateway_loop.log')) -match 'recycle.request accepted reason=boot-watchdog') } 45
    $respawned = Wait-For {
        $ll = Get-Log (Join-Path $rd 'gateway_loop.log')
        $m = [regex]::Matches($ll, 'gateway started pid=(\d+)')
        return ($m.Count -ge 2)
    } 45
    $loopLog = Get-Log (Join-Path $rd 'gateway_loop.log')
    $startPids = @([regex]::Matches($loopLog, 'gateway started pid=(\d+)') | ForEach-Object { [int]$_.Groups[1].Value })
    $newChild = 0
    if ($startPids.Count -ge 2) { $newChild = $startPids[$startPids.Count - 1] }
    Stop-Case $iso $sup
    Save-Evidence $iso '03_boot_watchdog_noport'
    $supLog = Get-Log (Join-Path $rd 'supervisor.log')
    $stackDir = Join-Path $rd 'stacks'
    $bootStacks = @()
    if (Test-Path $stackDir) { $bootStacks = @(Get-ChildItem -LiteralPath $stackDir -Filter 'boot_*.txt' -ErrorAction SilentlyContinue) }
    $stackChars = 0
    if ($bootStacks.Count -gt 0) { $stackChars = (Get-Content -LiteralPath $bootStacks[0].FullName -Raw).Length }
    $stackText = ''
    if ($bootStacks.Count -gt 0) { $stackText = Get-Content -LiteralPath $bootStacks[0].FullName -Raw }
    $r.pids['gatewayChildFirst'] = $firstChild
    $r.pids['gatewayChildRespawn'] = $newChild
    $r.counts['bootWatchdogLines'] = Count-Regex $supLog '\[boot-watchdog\]'
    $r.counts['bootRecycleRequests'] = Count-Regex $supLog '\[recycle-request\] reason=boot-watchdog'
    $r.counts['wrapperAccepted'] = Count-Regex $loopLog 'recycle.request accepted reason=boot-watchdog'
    $r.counts['stackChars'] = $stackChars
    $r.counts['stackFiles'] = $bootStacks.Count
    Add-Check $r 'supervisor boot watchdog fired' $reqSeen ("boot-watchdog lines=" + $r.counts['bootWatchdogLines'])
    Add-Check $r 'one boot-watchdog recycle request' ($r.counts['bootRecycleRequests'] -eq 1) ("requests=" + $r.counts['bootRecycleRequests'])
    Add-Check $r 'wrapper accepted the recycle' $accepted ("accepted=" + $r.counts['wrapperAccepted'])
    Add-Check $r 'wrapper respawned a new child' $respawned ("firstPid=$firstChild newPid=$newChild")
    Add-Check $r 'gdb stack captured to stacks\' ($bootStacks.Count -ge 1 -and $stackChars -gt 300) ("files=" + $bootStacks.Count + " chars=" + $stackChars)
    Add-Check $r 'stack contains gdb output' (($stackText -match 'Thread \d+') -or ($stackText -match 'gdbPath=')) 'thread backtrace or gdb path recorded'
    $r.notes += "boot-watchdog recycle requested at $bootReqTs"
    $r.finishedAt = (Get-Date -Format o)
    $r.pass = ($r.checks | Where-Object { -not $_.ok }).Count -eq 0
    return $r
}

function Case-ThreeStalls {
    $r = New-Result '04_three_stalls'
    $port = 5450
    $iso = New-Case '04_three_stalls'
    Set-CaseEnv $iso $port 120 'stall'
    $rd = Join-Path $iso 'runtime_store\long_run'
    $sup = Start-Sup $iso $port 'stall' 120 1
    $r.pids['supervisor'] = $sup.Id
    $reqSeen = Wait-For { ((Get-Log (Join-Path $rd 'supervisor.log')) -match '\[recycle-request\] reason=stall-action') } 40
    $supLogNow = Get-Log (Join-Path $rd 'supervisor.log')
    $firstChild = 0
    if (Test-Path (Join-Path $rd 'gateway_child.json')) {
        try { $firstChild = [int](Get-Content (Join-Path $rd 'gateway_child.json') -Raw | ConvertFrom-Json).pid } catch {}
    }
    $accepted = Wait-For { ((Get-Log (Join-Path $rd 'gateway_loop.log')) -match 'recycle.request accepted reason=stall-action') } 30
    # stop right after the single accepted recycle: the count must stay 1
    Start-Sleep -Milliseconds 800
    Stop-Case $iso $sup
    Save-Evidence $iso '04_three_stalls'
    $supLog = Get-Log (Join-Path $rd 'supervisor.log')
    $loopLog = Get-Log (Join-Path $rd 'gateway_loop.log')
    $stackDir = Join-Path $rd 'stacks'
    $stallStacks = @()
    if (Test-Path $stackDir) { $stallStacks = @(Get-ChildItem -LiteralPath $stackDir -Filter 'stall_*.txt' -ErrorAction SilentlyContinue) }
    $r.pids['gatewayChild'] = $firstChild
    $r.counts['stallLines'] = Count-Regex $supLog 'gateway STALL'
    $r.counts['stallActions'] = Count-Regex $supLog '\[stall-action\] 3 consecutive STALL probes'
    $r.counts['stallRecycleRequests'] = Count-Regex $supLog '\[recycle-request\] reason=stall-action'
    $r.counts['wrapperAccepted'] = Count-Regex $loopLog 'recycle.request accepted reason=stall-action'
    $r.counts['wrapperKillOwn'] = Count-Regex $loopLog 'stopping OWN child'
    $r.counts['stallStacks'] = $stallStacks.Count
    Add-Check $r 'three STALL probes observed' ($r.counts['stallLines'] -ge 3) ("stall=" + $r.counts['stallLines'])
    Add-Check $r 'exactly one stall-action' ($r.counts['stallActions'] -eq 1) ("actions=" + $r.counts['stallActions'])
    Add-Check $r 'exactly one recycle request' ($r.counts['stallRecycleRequests'] -eq 1) ("requests=" + $r.counts['stallRecycleRequests'])
    Add-Check $r 'exactly one wrapper recycle' ($r.counts['wrapperAccepted'] -eq 1 -and $r.counts['wrapperKillOwn'] -eq 1) ("accepted=" + $r.counts['wrapperAccepted'] + " killOwn=" + $r.counts['wrapperKillOwn'])
    Add-Check $r 'gdb stack captured for the stall' ($stallStacks.Count -ge 1) ("files=" + $stallStacks.Count)
    $r.finishedAt = (Get-Date -Format o)
    $r.pass = ($r.checks | Where-Object { -not $_.ok }).Count -eq 0
    return $r
}

function Case-PortRotation {
    $r = New-Result '05_port_rotation'
    $port = 5460
    $iso = New-Case '05_port_rotation'
    Set-CaseEnv $iso $port 120 'healthy'
    $rd = Join-Path $iso 'runtime_store\long_run'
    # hold the base port so PickPort must choose the next one
    $holder = [System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Loopback, $port)
    $holder.Start()
    try {
        $sup = Start-Sup $iso $port 'rotate' 120 3
        $r.pids['supervisor'] = $sup.Id
        $ready = Wait-For { (Test-Path (Join-Path $rd 'gateway_child.json')) } 25
        Start-Sleep -Seconds 3
        $chosen = 0
        if (Test-Path (Join-Path $rd 'gateway_child.json')) {
            try { $chosen = [int](Get-Content (Join-Path $rd 'gateway_child.json') -Raw | ConvertFrom-Json).port } catch {}
        }
        $portTxt = (Get-Content (Join-Path $rd 'port.txt') -Raw -ErrorAction SilentlyContinue).Trim()
        Stop-Case $iso $sup
    } finally {
        try { $holder.Stop() } catch {}
    }
    Save-Evidence $iso '05_port_rotation'
    $loopLog = Get-Log (Join-Path $rd 'gateway_loop.log')
    $picked = @([regex]::Matches($loopLog, 'picked port (\d+)') | ForEach-Object { [int]$_.Groups[1].Value })
    $r.ports['baseHeld'] = $port
    $r.ports['chosen'] = $chosen
    $r.ports['portTxt'] = $portTxt
    $r.counts['pickedLines'] = $picked.Count
    Add-Check $r 'wrapper started a child' ($ready -and $chosen -gt 0) ("ready=$ready chosen=$chosen")
    Add-Check $r 'chosen port differs from held base' ($chosen -ne $port -and $chosen -gt 0) ("base=$port chosen=$chosen")
    Add-Check $r 'port.txt matches chosen port' ("$portTxt" -eq "$chosen") ("portTxt=$portTxt chosen=$chosen")
    Add-Check $r 'rotation logged' ($picked.Count -ge 1 -and $picked[0] -eq $chosen) ("picked=" + ($picked -join ','))
    $r.finishedAt = (Get-Date -Format o)
    $r.pass = ($r.checks | Where-Object { -not $_.ok }).Count -eq 0
    return $r
}

function Case-8BDeathLog {
    $r = New-Result '06_8b_gone_log'
    $iso = New-Case '06_8b_gone_log'
    $rd = Join-Path $iso 'runtime_store\long_run'
    $sup = Join-Path $iso 'build\tmp\supervisor.ps1'
    $argLine = '-NoProfile -ExecutionPolicy Bypass -File "{0}" -RepoRoot "{1}" -MutexName "Global\OpsHarden_8b" -SelfTest8B' -f $sup, $iso
    $p = Start-Process -FilePath 'powershell.exe' -ArgumentList $argLine -WindowStyle Hidden -PassThru `
        -RedirectStandardOutput (Join-Path $rd 'selftest.stdout.log') -RedirectStandardError (Join-Path $rd 'selftest.stderr.log')
    $r.pids['selftestSupervisor'] = $p.Id
    $exited = $p.WaitForExit(30000)
    Save-Evidence $iso '06_8b_gone_log'
    $supLog = Get-Log (Join-Path $rd 'supervisor.log')
    $r.counts['goneLines'] = Count-Regex $supLog '8B gone pid=\d+ exitCode='
    $r.counts['noCrashLines'] = Count-Regex $supLog '8B gone pid=\d+ exitCode=\d+.*\(no crash line'
    $m = [regex]::Match($supLog, '8B gone pid=(\d+) exitCode=(\d+)')
    $r.pids['eightBDummy'] = 0
    $r.notes += ('death log line: ' + $(if ($m.Success) { $m.Value } else { '<missing>' }))
    Add-Check $r 'supervisor self-test exited' $exited 'selftest exit'
    Add-Check $r 'parent-side 8B gone line present' ($r.counts['goneLines'] -ge 1) ("lines=" + $r.counts['goneLines'])
    Add-Check $r 'exit code 3 recorded' ($m.Success -and [int]$m.Groups[2].Value -eq 3) $(if ($m.Success) { "exitCode=" + $m.Groups[2].Value } else { 'missing' })
    Add-Check $r 'no-crash-line path recorded' ($r.counts['noCrashLines'] -ge 1) ("lines=" + $r.counts['noCrashLines'])
    $r.finishedAt = (Get-Date -Format o)
    $r.pass = ($r.checks | Where-Object { -not $_.ok }).Count -eq 0
    return $r
}

function Case-UnsetArgs {
    # 07: THE PRODUCTION PATH.  AI_GATEWAY_ARGS is UNSET (production default),
    # so the wrapper's $exeArgs is the EMPTY array.  Windows PowerShell 5.1
    # rejects an empty -ArgumentList - exactly the 2026-11-23 activation
    # failure.  The fixed wrapper must splat WITHOUT ArgumentList and still
    # spawn the child, get health on the chosen port, and arm the boot watchdog.
    $r = New-Result '07_unset_args_production_path'
    $port = 5470
    $iso = New-Case '07_unset_args_production_path'
    Set-CaseEnv $iso $port 60 ''      # '' => remove AI_GATEWAY_ARGS (unset)
    $rd = Join-Path $iso 'runtime_store\long_run'
    $envArgsPresent = ($null -ne $env:AI_GATEWAY_ARGS)
    $sup = Start-Sup $iso $port 'unsetargs' 60 3
    $r.pids['supervisor'] = $sup.Id
    $spawned = Wait-For { ((Get-Log (Join-Path $rd 'gateway_loop.log')) -match 'gateway started pid=\d+') } 25
    $child1 = 0
    $chosen = 0
    $watchdogSec = 0
    if (Test-Path (Join-Path $rd 'gateway_child.json')) {
        try {
            $j = Get-Content (Join-Path $rd 'gateway_child.json') -Raw | ConvertFrom-Json
            $child1 = [int]$j.pid
            $chosen = [int]$j.port
            $watchdogSec = [int]$j.bootWatchdogSec
        } catch {}
    }
    $healthy = Wait-For { ((Get-Log (Join-Path $rd 'supervisor.log')) -match 'gateway healthy pid=') } 25
    $armedWrap = Wait-For { ((Get-Log (Join-Path $rd 'gateway_loop.log')) -match 'boot watchdog armed pid=') } 5
    $armedSup = Wait-For { ((Get-Log (Join-Path $rd 'supervisor.log')) -match 'boot watchdog armed pid=') } 5
    # End-to-end health on the wrapper's CHOSEN port (not the base port).
    $httpOk = $false
    $httpCode = 0
    if ($chosen -gt 0) {
        try {
            $resp = Invoke-WebRequest "http://127.0.0.1:$chosen/api/mission/status" -Headers @{Authorization='Bearer local-verify'} -TimeoutSec 5 -UseBasicParsing
            $httpCode = [int]$resp.StatusCode
            $httpOk = ($httpCode -eq 200)
        } catch { $httpOk = $false }
    }
    Start-Sleep -Seconds 5
    $child2 = 0
    if (Test-Path (Join-Path $rd 'gateway_child.json')) {
        try { $child2 = [int](Get-Content (Join-Path $rd 'gateway_child.json') -Raw | ConvertFrom-Json).pid } catch {}
    }
    $portTxt = (Get-Content (Join-Path $rd 'port.txt') -Raw -ErrorAction SilentlyContinue).Trim()
    Stop-Case $iso $sup
    Save-Evidence $iso '07_unset_args_production_path'
    $supLog = Get-Log (Join-Path $rd 'supervisor.log')
    $loopLog = Get-Log (Join-Path $rd 'gateway_loop.log')
    $argErr = Count-Regex $loopLog 'ArgumentList|Cannot validate argument|wrapper exception'
    $r.pids['gatewayChildFirst'] = $child1
    $r.pids['gatewayChildLast'] = $child2
    $r.ports['chosen'] = $chosen
    $r.counts['healthyProbes'] = Count-Regex $supLog 'gateway healthy pid='
    $r.counts['argListErrors'] = $argErr
    $r.counts['bootWatchdogSec'] = $watchdogSec
    $r.notes += "AI_GATEWAY_ARGS unset=$(-not $envArgsPresent) child=$child1 port=$chosen"
    Add-Check $r 'AI_GATEWAY_ARGS was unset (failing production case)' (-not $envArgsPresent) ("envSet=" + $envArgsPresent)
    Add-Check $r 'wrapper spawned the child with no args' ($spawned -and $child1 -gt 0) ("spawned=$spawned child=$child1")
    Add-Check $r 'NO empty-ArgumentList error' ($argErr -eq 0) ("matches=" + $argErr)
    Add-Check $r 'gateway became healthy' ($healthy -and $r.counts['healthyProbes'] -ge 1) ("probes=" + $r.counts['healthyProbes'])
    Add-Check $r 'health 200 on the chosen port' $httpOk ("port=$chosen http=$httpCode")
    Add-Check $r 'port.txt matches chosen port' ("$portTxt" -eq "$chosen") ("portTxt=$portTxt chosen=$chosen")
    Add-Check $r 'boot watchdog armed (wrapper log)' $armedWrap 'wrapper boot watchdog armed line'
    Add-Check $r 'boot watchdog armed (supervisor log)' $armedSup 'supervisor boot watchdog armed line'
    Add-Check $r 'child state records the watchdog window' ($watchdogSec -eq 60) ("bootWatchdogSec=$watchdogSec")
    Add-Check $r 'child pid stable (no respawn/recycle)' ($child1 -gt 0 -and $child1 -eq $child2) ("first=$child1 last=$child2")
    $r.finishedAt = (Get-Date -Format o)
    $r.pass = ($r.checks | Where-Object { -not $_.ok }).Count -eq 0
    return $r
}

# ------------------------------- main ------------------------------------
HLog '=== rehearsal start ==='
# Clear leftovers from an interrupted previous rehearsal: ONLY processes whose
# command line names an isolated dir under this base (never production).
function Clear-StaleIsolated {
    $needle = $base + '\iso\'
    $n = 0
    foreach ($name in @('powershell.exe', 'fake_gateway.exe')) {
        Get-CimInstance Win32_Process -Filter "Name='$name'" -ErrorAction SilentlyContinue |
            Where-Object { $_.CommandLine -and $_.CommandLine.IndexOf($needle, [System.StringComparison]::OrdinalIgnoreCase) -ge 0 } |
            ForEach-Object {
                HLog "[prep] stopping stale isolated process pid=$($_.ProcessId) name=$($_.Name)"
                Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue
                $n++
            }
    }
    return $n
}
$stale = Clear-StaleIsolated
HLog "[prep] stale isolated processes stopped=$stale"
Start-Sleep -Seconds 1
$all = @()
try {
    Assert-ProdIntact 'before 01'
    $all += Case-Healthy
    Assert-ProdIntact 'after 01'
    $all += Case-SingleSlowProbe
    Assert-ProdIntact 'after 02'
    $all += Case-BootWatchdog
    Assert-ProdIntact 'after 03'
    $all += Case-ThreeStalls
    Assert-ProdIntact 'after 04'
    $all += Case-PortRotation
    Assert-ProdIntact 'after 05'
    $all += Case-8BDeathLog
    Assert-ProdIntact 'after 06'
    $all += Case-UnsetArgs
    Assert-ProdIntact 'after 07'
} catch {
    HLog "REHEARSAL EXCEPTION: $($_.Exception.Message)"
    $all += [ordered]@{ case = '99_exception'; pass = $false; notes = @($_.Exception.Message); finishedAt = (Get-Date -Format o) }
}
$doc = [ordered]@{
    generatedAt = (Get-Date -Format o)
    repo = $RepoRoot
    production = [ordered]@{ gatewayPid5096 = $prodBefore.gw; eightBPid8082 = $prodBefore.b8; coderPid8093 = $prodBefore.coder; phoenixMainPids = @($prodBefore.pids.Keys | Sort-Object) }
    cases = $all
    allPass = (($all | Where-Object { -not $_.pass }).Count -eq 0)
}
$doc | ConvertTo-Json -Depth 10 | Set-Content -Path $resultsPath -Encoding utf8
HLog ("=== rehearsal end: allPass={0} cases={1} ===" -f $doc.allPass, $all.Count)
$all | ForEach-Object {
    HLog ("CASE {0} pass={1}" -f $_.case, $_.pass)
    foreach ($c in $_.checks) { HLog ("   [{0}] {1} :: {2}" -f $(if ($c.ok) { 'PASS' } else { 'FAIL' }), $c.name, $c.detail) }
}
Write-Output "results=$resultsPath"
exit $(if ($doc.allPass) { 0 } else { 2 })
