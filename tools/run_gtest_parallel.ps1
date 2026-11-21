# tools/run_gtest_parallel.ps1
#
# Run gtest suites in parallel shards and aggregate PASS/FAIL.
#
# Strategies:
#   1. native gtest sharding via GTEST_TOTAL_SHARDS / GTEST_SHARD_INDEX env vars
#      (used when the binary honours them - verified by union-equality with serial)
#   2. fallback: suite-group sharding via --gtest_filter (partition the suite list
#      from --gtest_list_tests round-robin)
#
# Modes:
#   (default)        parallel run only
#   -Serial          one serial run only (baseline)
#   -Prove           serial run + parallel run + machine-checked equivalence proof
#                    (identical test-name set, identical per-test status, same counts,
#                     same exit code semantics) written to build\tmp\speedup\shard_proof.*
#
# Sidecar/test-process only: never touches the gateway, never rebuilds anything.
#
# Examples:
#   pwsh -File tools\run_gtest_parallel.ps1 -Shards 8 -Prove
#   pwsh -File tools\run_gtest_parallel.ps1 -Shards 16
#   pwsh -File tools\run_gtest_parallel.ps1 -Serial
#   pwsh -File tools\run_gtest_parallel.ps1 -Full -Shards 16   # whole suite list
[CmdletBinding()]
param(
    [string]$Executable = '.\gtest_runner.exe',
    [int]$Shards = 8,
    [string]$Filter = '*Autonomy*:*Mission*:*Study*:*Population*:*Summon*:*Memetic*:*TinyExpert*:*Expert*',
    [switch]$Full,
    [switch]$Serial,
    [switch]$Prove,
    [switch]$NoIsolate,
    [string]$OutDir = 'build\tmp\speedup',
    [int]$TimeoutSec = 3600
)

$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root
if (-not [IO.Path]::IsPathRooted($OutDir)) { $OutDir = Join-Path $Root $OutDir }
New-Item -ItemType Directory -Force $OutDir | Out-Null
$RunDir = Join-Path $OutDir ('gtest_shards_{0}' -f (Get-Date -Format 'yyyyMMdd_HHmmss'))
New-Item -ItemType Directory -Force $RunDir | Out-Null

if ($Full) { $Filter = '' }
$exe = if ([IO.Path]::IsPathRooted($Executable)) { $Executable } else { Join-Path $Root ($Executable -replace '^\.\\', '') }
if (-not (Test-Path $exe)) { throw "gtest executable not found: $exe" }

$env:TMP = Join-Path $Root 'build\tmp'
$env:TEMP = $env:TMP
if (Test-Path (Join-Path $Root 'Python314')) { $env:PYTHONHOME = Join-Path $Root 'Python314' }

function Get-TestList([string]$exePath, [string]$filter) {
    $args = @('--gtest_list_tests')
    if ($filter) { $args += "--gtest_filter=$filter" }
    $lines = & $exePath @args 2>&1
    if ($LASTEXITCODE -ne 0) { throw "gtest --gtest_list_tests failed ($LASTEXITCODE)" }
    $pairs = [System.Collections.Generic.List[object]]::new()
    $suite = $null
    foreach ($line in $lines) {
        if ($line -match '^([A-Za-z0-9_/<>:\-]+)\.$') { $suite = $matches[1]; continue }
        if ($suite -and $line -match '^  (\S+)') { $pairs.Add([pscustomobject]@{ suite = $suite; test = $matches[1]; name = "$suite.$($matches[1])" }) }
    }
    return $pairs
}

function Test-Wildcard([string]$name, [string]$pattern) {
    $escaped = [regex]::Escape($pattern)
    $rx = '^' + $escaped.Replace('\*', '.*').Replace('\?', '.') + '$'
    return [regex]::IsMatch($name, $rx)
}

function Get-FilteredTests([string]$filter) {
    $all = @(Get-TestList $exe '')
    if (-not $filter) { return $all }
    $parts = $filter -split '-', 2
    $pos = @($parts[0] -split ':' | Where-Object { $_ })
    $neg = if ($parts.Count -gt 1) { @($parts[1] -split ':' | Where-Object { $_ }) } else { @() }
    $selected = @($all | Where-Object {
        $name = $_.name
        $ok = ($pos.Count -eq 0) -or ($pos | Where-Object { Test-Wildcard $name $_ })
        if ($ok -and $neg.Count -gt 0) {
            $blocked = $neg | Where-Object { Test-Wildcard $name $_ }
            if ($blocked) { $ok = $false }
        }
        $ok
    })
    return $selected
}

function Save-GtestJsonTests([string]$jsonPath) {
    if (-not (Test-Path $jsonPath)) { return @() }
    try { $doc = Get-Content $jsonPath -Raw | ConvertFrom-Json } catch { return @() }
    $out = [System.Collections.Generic.List[object]]::new()
    foreach ($suite in @($doc.testsuites)) {
        if ($null -eq $suite) { continue }
        # gtest JSON layout: testsuites[] has a "testsuite" array of per-test entries
        foreach ($t in @($suite.testsuite)) {
            if ($null -eq $t) { continue }
            $failures = @($t.failures | Where-Object { $_ }).Count
            $result = if ($t.result) { [string]$t.result } else { '' }
            $status = if ($t.status) { [string]$t.status } else { '' }
            $outcome = if ($failures -gt 0) { 'FAIL' }
                       elseif ($status -eq 'SKIPPED' -or $result -eq 'SKIPPED') { 'SKIP' }
                       elseif ($status -eq 'RUN' -or $result -eq 'COMPLETED') { 'PASS' }
                       else { 'UNKNOWN' }
            $timeMs = 0.0
            if ($t.time -match '^([0-9.]+)') { [void][double]::TryParse($matches[1], [ref]$timeMs) }
            $out.Add([pscustomobject]@{
                name    = "$($suite.name).$($t.name)"
                status  = $outcome
                time_ms = $timeMs
            })
        }
    }
    return $out
}

function Initialize-ShardWorkDir([string]$workDir) {
    if (Test-Path $workDir) { Remove-Item $workDir -Recurse -Force }
    New-Item -ItemType Directory -Force $workDir | Out-Null
    # Tests are path-coupled to the repo cwd.  Give every shard its own real
    # build\ and runtime_store\ but junction the rest of the read-only tree, so
    # concurrent shards cannot race on build\phoenix_unit_workflow_test etc.
    $skip = @('build', 'runtime_store', '.git', '.venv', '__pycache__', '.pytest_cache',
              'node_modules', '.idea', '.playwright-mcp')
    foreach ($d in Get-ChildItem $Root -Directory -ErrorAction SilentlyContinue) {
        if ($skip -contains $d.Name) { continue }
        try { New-Item -ItemType Junction -Path (Join-Path $workDir $d.Name) -Target $d.FullName | Out-Null } catch {}
    }
    New-Item -ItemType Directory -Force (Join-Path $workDir 'build') | Out-Null
    New-Item -ItemType Directory -Force (Join-Path $workDir 'build\tmp') | Out-Null
    New-Item -ItemType Directory -Force (Join-Path $workDir 'runtime_store') | Out-Null
    return $workDir
}

function Start-GtestRun([string]$name, [string]$filter, [string]$envShard, [string]$jsonPath, [string]$logPath, [string]$workDir = '') {
    $bat = Join-Path $RunDir ("run_$name.bat")
    $lines = @('@echo off')
    if ($workDir) { $lines += "cd /d `"$workDir`"" } else { $lines += "cd /d `"$Root`"" }
    if ($envShard) { $lines += $envShard }   # e.g. "set GTEST_TOTAL_SHARDS=8& set GTEST_SHARD_INDEX=3"
    if ($workDir) {
        $lines += ('set "TMP={0}\build\tmp"& set "TEMP={0}\build\tmp"' -f $workDir)
    }
    $argLine = '"{0}" --gtest_color=no --gtest_output=json:"{1}"' -f $exe, $jsonPath
    if ($filter) { $argLine += (' --gtest_filter="{0}"' -f $filter) }
    $lines += ($argLine + ' > "' + $logPath + '" 2>&1')
    $lines += 'exit /b %errorlevel%'
    Set-Content -Path $bat -Value $lines -Encoding ascii
    $p = Start-Process -FilePath 'cmd.exe' -ArgumentList '/c', "`"$bat`"" -PassThru -WindowStyle Hidden
    return [pscustomobject]@{ name = $name; proc = $p; sw = [Diagnostics.Stopwatch]::StartNew(); log = $logPath; json = $jsonPath }
}

function Wait-GtestRun($run) {
    $done = $run.proc.WaitForExit($TimeoutSec * 1000)
    if (-not $done) { try { $run.proc.Kill() } catch {} }
    $run.sw.Stop()
    return [pscustomobject]@{
        name = $run.name
        exit = if ($done) { $run.proc.ExitCode } else { 124 }
        wall = [math]::Round($run.sw.Elapsed.TotalSeconds, 2)
        log  = $run.log
        json = $run.json
    }
}

function Get-SummaryFromTests($tests) {
    $passed = @($tests | Where-Object { $_.status -eq 'RUN' -or $_.status -eq 'COMPLETED' -or $_.status -eq '' }).Count
    # gtest JSON status is 'RUN' for executed; failures are separate list. Use exit codes + per-test 'failures'.
    return [pscustomobject]@{ total = $tests.Count }
}

# ---------------- serial path ----------------
$serialJson = Join-Path $RunDir 'serial.json'
$serialLog = Join-Path $RunDir 'serial.log'
if ($Serial -or $Prove) {
    Write-Host "[gtest_parallel] serial run: filter=$(if($Filter){$Filter}else{'<all>'})"
    $serialHandle = Start-GtestRun -Name 'serial' -Filter $Filter -EnvShard '' -JsonPath $serialJson -LogPath $serialLog
    $serialRun = Wait-GtestRun $serialHandle
    $serialTests = @(Save-GtestJsonTests $serialJson)
    $serialSummary = [pscustomobject]@{
        mode = 'serial'; wall_seconds = $serialRun.wall; exit = $serialRun.exit
        tests = $serialTests.Count; log = $serialRun.log; json = $serialRun.json
    }
    $serialSummary | ConvertTo-Json | Set-Content (Join-Path $RunDir 'serial.summary.json') -Encoding utf8
    Write-Host ("[gtest_parallel] serial: wall={0}s tests={1} exit={2}" -f $serialRun.wall, $serialTests.Count, $serialRun.exit)
    if ($Serial -and -not $Prove) {
        $serialSummary | Format-List
        exit $serialRun.exit
    }
}

# ---------------- sharding mode selection ----------------
# Native sharding uses env vars.  We verify it by union-equality against serial
# (or against the filtered list when no serial run was requested); on failure we
# fall back to suite-group filtering for the whole run.
$useNative = $true
$shardJobs = @()
$swAll = [Diagnostics.Stopwatch]::StartNew()
Write-Host "[gtest_parallel] parallel run: shards=$Shards mode=native-env filter=$(if($Filter){$Filter}else{'<all>'})"
$handles = @()
for ($i = 0; $i -lt $Shards; $i++) {
    $envLine = "set GTEST_TOTAL_SHARDS=$Shards& set GTEST_SHARD_INDEX=$i"
    $work = if ($NoIsolate) { '' } else { Initialize-ShardWorkDir (Join-Path $RunDir ("work_s{0:D2}" -f $i)) }
    $handles += Start-GtestRun -Name ("s{0:D2}" -f $i) -Filter $Filter -EnvShard $envLine `
        -JsonPath (Join-Path $RunDir ("shard{0:D2}.json" -f $i)) -LogPath (Join-Path $RunDir ("shard{0:D2}.log" -f $i)) -WorkDir $work
}
foreach ($h in $handles) { $shardJobs += Wait-GtestRun $h }
$swAll.Stop()
$parallelTests = [System.Collections.Generic.List[object]]::new()
$seen = @{}
$shardExit = 0
foreach ($j in $shardJobs) {
    if ($j.exit -ne 0) { $shardExit = $j.exit }
    foreach ($t in @(Save-GtestJsonTests $j.json)) {
        if ($seen.ContainsKey($t.name)) { $seen[$t.name] = $seen[$t.name] + 1 } else { $seen[$t.name] = 1; $parallelTests.Add($t) }
    }
}
$nativeWorked = $true
if ($serialTests) {
    $serialNames = @($serialTests | ForEach-Object { $_.name })
    $parallelNames = @($parallelTests | ForEach-Object { $_.name })
    $nativeWorked = ($serialNames.Count -eq $parallelNames.Count)
    if ($nativeWorked) {
        $nativeWorked = @(Compare-Object ($serialNames | Sort-Object) ($parallelNames | Sort-Object)).Count -eq 0
    }
}

if (-not $nativeWorked) {
    Write-Host '[gtest_parallel] native sharding not honoured - falling back to suite-group filters'
    $useNative = $false
    Get-ChildItem $RunDir -Filter 'shard*.json' -ErrorAction SilentlyContinue | Remove-Item -Force
    $filtered = @(Get-FilteredTests $Filter)
    $suites = @($filtered | ForEach-Object { $_.suite } | Sort-Object -Unique)
    $groups = @()
    for ($i = 0; $i -lt $Shards; $i++) { $groups += ,@() }
    for ($i = 0; $i -lt $suites.Count; $i++) { $groups[$i % $Shards] += $suites[$i] }
    $shardJobs = @()
    $swAll = [Diagnostics.Stopwatch]::StartNew()
    $handles = @()
    for ($i = 0; $i -lt $Shards; $i++) {
        if ($groups[$i].Count -eq 0) { continue }
        $groupFilter = (($groups[$i] | ForEach-Object { "$_.*" }) -join ':')
        $work = if ($NoIsolate) { '' } else { Initialize-ShardWorkDir (Join-Path $RunDir ("work_s{0:D2}" -f $i)) }
        $handles += Start-GtestRun -Name ("s{0:D2}" -f $i) -Filter $groupFilter -EnvShard '' `
            -JsonPath (Join-Path $RunDir ("shard{0:D2}.json" -f $i)) -LogPath (Join-Path $RunDir ("shard{0:D2}.log" -f $i)) -WorkDir $work
    }
    foreach ($h in $handles) { $shardJobs += Wait-GtestRun $h }
    $swAll.Stop()
    $parallelTests = [System.Collections.Generic.List[object]]::new()
    $seen = @{}
    $shardExit = 0
    foreach ($j in $shardJobs) {
        if ($j.exit -ne 0) { $shardExit = $j.exit }
        foreach ($t in @(Save-GtestJsonTests $j.json)) {
            if (-not $seen.ContainsKey($t.name)) { $seen[$t.name] = 1; $parallelTests.Add($t) }
        }
    }
}

# ---------------- aggregate ----------------
$wallParallel = [math]::Round($swAll.Elapsed.TotalSeconds, 2)
$shardSummary = @($shardJobs | ForEach-Object {
    $ts = @(Save-GtestJsonTests $_.json)
    [pscustomobject]@{ shard = $_.name; wall_s = $_.wall; exit = $_.exit; tests = $ts.Count }
})
$parallelSummary = [pscustomobject]@{
    mode = if ($useNative) { 'parallel-native' } else { 'parallel-filter' }
    shards = $Shards; wall_seconds = $wallParallel; tests = $parallelTests.Count
    shard_exit_max = $shardExit; shards_detail = $shardSummary
    run_dir = $RunDir
}
$parallelSummary | ConvertTo-Json -Depth 5 | Set-Content (Join-Path $RunDir 'parallel.summary.json') -Encoding utf8
Write-Host ("[gtest_parallel] parallel: wall={0}s tests={1} shards={2} mode={3} exit={4}" -f `
    $wallParallel, $parallelTests.Count, $Shards, $parallelSummary.mode, $shardExit)

# ---------------- prove equivalence ----------------
$proveOk = $true
if ($Prove) {
    $serialMap = @{}
    foreach ($t in $serialTests) { $serialMap[$t.name] = $t.status }
    $parallelMap = @{}
    foreach ($t in $parallelTests) { $parallelMap[$t.name] = $t.status }
    $missing = @($serialMap.Keys | Where-Object { -not $parallelMap.ContainsKey($_) } | Sort-Object)
    $extra = @($parallelMap.Keys | Where-Object { -not $serialMap.ContainsKey($_) } | Sort-Object)
    $statusMismatch = @($serialMap.Keys | Where-Object { $parallelMap.ContainsKey($_) -and $serialMap[$_] -ne $parallelMap[$_] } | Sort-Object)
    $dup = @($seen.GetEnumerator() | Where-Object { $_.Value -gt 1 } | ForEach-Object { $_.Key })
    $proveOk = ($missing.Count -eq 0 -and $extra.Count -eq 0 -and $statusMismatch.Count -eq 0 -and $dup.Count -eq 0 -and
                $serialTests.Count -eq $parallelTests.Count -and ($serialRun.exit -eq 0) -eq ($shardExit -eq 0))
    $speedup = if ($wallParallel -gt 0) { [math]::Round($serialRun.wall / $wallParallel, 2) } else { $null }
    $proof = [ordered]@{
        generated_at = (Get-Date).ToString('o')
        executable = $exe
        filter = $Filter
        shards = $Shards
        sharding_mode = $parallelSummary.mode
        serial = [ordered]@{ wall_seconds = $serialRun.wall; tests = $serialTests.Count; exit = $serialRun.exit }
        parallel = [ordered]@{ wall_seconds = $wallParallel; tests = $parallelTests.Count; exit = $shardExit }
        speedup = $speedup
        identical_test_set = ($missing.Count -eq 0 -and $extra.Count -eq 0)
        identical_statuses = ($statusMismatch.Count -eq 0)
        duplicates = $dup
        missing_in_parallel = $missing
        extra_in_parallel = $extra
        status_mismatches = $statusMismatch
        equivalent = $proveOk
    }
    $proof | ConvertTo-Json -Depth 6 | Set-Content (Join-Path $RunDir 'shard_proof.json') -Encoding utf8
    $md = @(
        '# GTest sharding equivalence proof',
        '',
        "- executable: ``$exe``",
        "- filter: ``$Filter``",
        '- shards: {0} (mode: {1})' -f $Shards, $parallelSummary.mode,
        '',
        '| run | wall (s) | tests | exit |',
        '|---|---|---|---|',
        '| serial | {0} | {1} | {2} |' -f $serialRun.wall, $serialTests.Count, $serialRun.exit,
        '| parallel | {0} | {1} | {2} |' -f $wallParallel, $parallelTests.Count, $shardExit,
        '',
        "- identical test-name set: **{0}**" -f ($missing.Count -eq 0 -and $extra.Count -eq 0),
        "- identical per-test statuses: **{0}**" -f ($statusMismatch.Count -eq 0),
        "- duplicates across shards: {0}" -f $dup.Count,
        "- speedup: **{0}x**" -f $speedup,
        '',
        "**equivalent: {0}**" -f $proveOk
    )
    Set-Content -Path (Join-Path $RunDir 'shard_proof.md') -Value ($md -join "`n") -Encoding utf8
    Write-Host ("[gtest_parallel] PROOF equivalent={0} speedup={1}x serial={2}s parallel={3}s tests={4} (serial {5})" -f `
        $proveOk, $speedup, $serialRun.wall, $wallParallel, $parallelTests.Count, $serialTests.Count)
}

$exit = if ($shardExit -ne 0) { 1 } elseif ($Prove -and -not $proveOk) { 1 } else { 0 }
Write-Host ("[gtest_parallel] run dir: {0}" -f $RunDir)
exit $exit
