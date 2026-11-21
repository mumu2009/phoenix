# tools/run_gtest_parallel.ps1
#
# SIDECAR parallel runner for gtest_runner.exe.  It never rebuilds anything and
# never touches the live gateway / llama-servers.
#
# Sharding strategy:
#   1. native gtest sharding via GTEST_TOTAL_SHARDS / GTEST_SHARD_INDEX
#      (GoogleTest honours these at run time; --gtest_list_tests ignores them).
#   2. automatic fallback: balanced suite groups passed through --gtest_filter
#      when the native run does not cover every test exactly once.
#
# Modes:
#   (default)  sharded parallel run + PASS/FAIL aggregation
#   -Serial    one canonical serial run (baseline)
#   -Prove     serial run + sharded run + machine-checked equivalence proof:
#              identical suite set, identical test-name set, identical per-test
#              PASS/FAIL/SKIP status, no duplicates, identical exit semantics.
#              Proof is written to <run>\shard_proof.{json,md} and the aggregate
#              per-test results to <run>\aggregate.json.
#
# Examples:
#   pwsh -File tools\run_gtest_parallel.ps1 -Serial
#   pwsh -File tools\run_gtest_parallel.ps1 -Shards 8
#   pwsh -File tools\run_gtest_parallel.ps1 -Prove -Shards 8
#   pwsh -File tools\run_gtest_parallel.ps1 -Prove -Shards 16 -Filter '*Autonomy*:*Mission*'
[CmdletBinding()]
param(
    [string]$Executable = '.\gtest_runner.exe',
    [int]$Shards = 0,
    [string]$Filter = '',
    [switch]$Serial,
    [switch]$Prove,
    [string]$SerialJson = '',
    [switch]$Isolate,
    [switch]$NoIsolate,
    [ValidateSet('auto', 'native', 'suite')][string]$ShardMode = 'auto',
    [string]$OutDir = 'build\tmp\speedup',
    [int]$TimeoutSec = 7200
)

$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root
if (-not [IO.Path]::IsPathRooted($OutDir)) { $OutDir = Join-Path $Root $OutDir }
New-Item -ItemType Directory -Force $OutDir | Out-Null
$stamp = Get-Date -Format 'yyyyMMdd_HHmmss'
$RunDir = Join-Path $OutDir ("gtest_shards_{0}" -f $stamp)
New-Item -ItemType Directory -Force $RunDir | Out-Null

$exe = if ([IO.Path]::IsPathRooted($Executable)) { $Executable } else { Join-Path $Root ($Executable -replace '^\.\\', '') }
if (-not (Test-Path $exe)) { throw "gtest executable not found: $exe" }
$useIsolation = ($Isolate -and -not $NoIsolate)

$env:TMP = Join-Path $Root 'build\tmp'
$env:TEMP = $env:TMP
if (Test-Path (Join-Path $Root 'Python314')) { $env:PYTHONHOME = Join-Path $Root 'Python314' }

function Get-TestList([string]$filter) {
    $listArgs = @('--gtest_list_tests')
    if ($filter) { $listArgs += "--gtest_filter=$filter" }
    $lines = & $exe @listArgs 2>&1
    if ($LASTEXITCODE -ne 0) { throw "gtest --gtest_list_tests failed ($LASTEXITCODE)" }
    $pairs = [System.Collections.Generic.List[object]]::new()
    $suite = $null
    foreach ($line in $lines) {
        if ($line -match '^(\S.*)\.\s*$') { $suite = $matches[1]; continue }
        if ($suite -and $line -match '^  (\S+)\s*$') {
            $pairs.Add([pscustomobject]@{ suite = $suite; test = $matches[1]; name = "$suite.$($matches[1])" })
        }
    }
    return $pairs.ToArray()
}

function Read-GtestJson([string]$path) {
    $out = [System.Collections.Generic.List[object]]::new()
    if (-not (Test-Path $path)) { return , $out.ToArray() }
    try { $doc = Get-Content $path -Raw | ConvertFrom-Json } catch { return , $out.ToArray() }
    foreach ($suite in @($doc.testsuites)) {
        if ($null -eq $suite) { continue }
        foreach ($t in @($suite.testsuite)) {
            if ($null -eq $t -or $null -eq $t.name -or $null -eq $suite.name) { continue }
            $failCount = @($t.failures | Where-Object { $_ }).Count
            $result = if ($t.result) { [string]$t.result } else { '' }
            if ($failCount -gt 0) { $status = 'FAIL' }
            elseif ($result -eq 'SKIPPED') { $status = 'SKIP' }
            else { $status = 'PASS' }
            $msg = ''
            if ($failCount -gt 0) {
                $msg = (@($t.failures | ForEach-Object { [string]$_.message }) -join "`n")
                if ($msg.Length -gt 2000) { $msg = $msg.Substring(0, 2000) }
            }
            $out.Add([pscustomobject]@{
                suite = [string]$suite.name; test = [string]$t.name
                name = "$($suite.name).$($t.name)"; status = $status
                time = [string]$t.time; message = $msg
            })
        }
    }
    return $out.ToArray()
}

function New-ShardBat([string]$name, [string]$filter, [int]$totalShards, [int]$shardIndex, [string]$jsonPath, [string]$logPath, [string]$workDir) {
    $bat = Join-Path $RunDir ("run_{0}.bat" -f $name)
    $lines = @('@echo off')
    $lines += ('cd /d "{0}"' -f $(if ($workDir) { $workDir } else { $Root }))
    if ($workDir) { $lines += ('set "TMP={0}\build\tmp"& set "TEMP={0}\build\tmp"' -f $workDir) }
    if ($totalShards -gt 0) { $lines += ('set GTEST_TOTAL_SHARDS={0}& set GTEST_SHARD_INDEX={1}' -f $totalShards, $shardIndex) }
    $cmd = '"{0}" --gtest_color=no --gtest_output=json:"{1}"' -f $exe, $jsonPath
    if ($filter) { $cmd += (' --gtest_filter="{0}"' -f $filter) }
    $lines += ($cmd + ' > "' + $logPath + '" 2>&1')
    $lines += 'exit /b %errorlevel%'
    Set-Content -Path $bat -Value $lines -Encoding ascii
    return $bat
}

function Start-Shard([string]$name, [string]$filter, [int]$totalShards, [int]$shardIndex, [string]$workDir) {
    $jsonPath = Join-Path $RunDir ("{0}.json" -f $name)
    $logPath = Join-Path $RunDir ("{0}.log" -f $name)
    $bat = New-ShardBat $name $filter $totalShards $shardIndex $jsonPath $logPath $workDir
    $sw = [Diagnostics.Stopwatch]::StartNew()
    $p = Start-Process -FilePath 'cmd.exe' -ArgumentList '/c', "`"$bat`"" -PassThru -WindowStyle Hidden
    return [pscustomobject]@{ name = $name; proc = $p; sw = $sw; json = $jsonPath; log = $logPath; exit = $null }
}

function Wait-Shards([object[]]$handles) {
    $deadline = (Get-Date).AddSeconds($TimeoutSec)
    $done = @{}
    while ($true) {
        $all = $true
        foreach ($h in $handles) {
            if ($done.ContainsKey($h.name)) { continue }
            if ($h.proc.HasExited) {
                $h.proc.WaitForExit()
                $h.sw.Stop()
                $h.exit = $h.proc.ExitCode
                $done[$h.name] = 1
            } else { $all = $false }
        }
        if ($all) { break }
        if ((Get-Date) -gt $deadline) {
            foreach ($h in $handles) {
                if (-not $done.ContainsKey($h.name)) {
                    try { & taskkill.exe /T /F /PID $h.proc.Id 2>&1 | Out-Null } catch {}
                    $h.sw.Stop(); $h.exit = 124
                }
            }
            break
        }
        Start-Sleep -Milliseconds 200
    }
    return $handles | ForEach-Object {
        $tests = @(Read-GtestJson $_.json)
        [pscustomobject]@{
            name = $_.name; wall = [math]::Round($_.sw.Elapsed.TotalSeconds, 2); exit = $_.exit
            tests = $tests.Count; json = $_.json; log = $_.log
        }
    }
}

function Initialize-WorkDir([string]$workDir) {
    New-Item -ItemType Directory -Force $workDir | Out-Null
    $skip = @('build', 'runtime_store', 'tmp', 'uploads', '.git', '.venv', '__pycache__',
              '.pytest_cache', 'node_modules', '.idea', '.playwright-mcp')
    foreach ($d in Get-ChildItem $Root -Directory -ErrorAction SilentlyContinue) {
        if ($skip -contains $d.Name) { continue }
        try { New-Item -ItemType Junction -Path (Join-Path $workDir $d.Name) -Target $d.FullName | Out-Null } catch {}
    }
    New-Item -ItemType Directory -Force (Join-Path $workDir 'build\tmp'), (Join-Path $workDir 'runtime_store'),
        (Join-Path $workDir 'tmp'), (Join-Path $workDir 'uploads') | Out-Null
    return $workDir
}

function Write-SummaryFromTests([object[]]$tests, [string]$label) {
    $fails = @($tests | Where-Object { $_.status -eq 'FAIL' })
    $skips = @($tests | Where-Object { $_.status -eq 'SKIP' })
    Write-Host ("[gtest_parallel] {0}: tests={1} pass={2} fail={3} skip={4}" -f `
        $label, $tests.Count, ($tests.Count - $fails.Count - $skips.Count), $fails.Count, $skips.Count)
    foreach ($f in $fails | Select-Object -First 25) { Write-Host ("  FAIL {0}" -f $f.name) -ForegroundColor Red }
    if ($fails.Count -gt 25) { Write-Host ("  ... {0} more failures" -f ($fails.Count - 25)) }
}

# ---------------------------------------------------------------- serial phase
$serialRun = $null
$serialTests = @()
$serialProv = 'live'
if ($SerialJson) {
    if (-not [IO.Path]::IsPathRooted($SerialJson)) { $SerialJson = Join-Path $Root $SerialJson }
    if (-not (Test-Path $SerialJson)) { throw "SerialJson not found: $SerialJson" }
    $serialJsonPath = $SerialJson
    $serialTests = @(Read-GtestJson $serialJsonPath)
    $serialExit = 0
    if ($serialTests.Count -eq 0) { $serialExit = 1 }
    $serialRun = [pscustomobject]@{ mode = 'serial'; wall = 0.0; tests = $serialTests.Count; exit = $serialExit; json = $serialJsonPath }
    $serialProv = 'reused-json'
    Write-Host ("[gtest_parallel] serial reused from {0} ({1} tests)" -f $serialJsonPath, $serialTests.Count)
} elseif ($Serial -or $Prove) {
    $serialJsonPath = Join-Path $RunDir 'serial.json'
    $h = Start-Shard -name 'serial' -filter $Filter -totalShards 0 -shardIndex 0 -workDir ''
    $serialResult = @(Wait-Shards @($h))[0]
    $serialTests = @(Read-GtestJson $serialJsonPath)
    $serialRun = [pscustomobject]@{ mode = 'serial'; wall = $serialResult.wall; tests = $serialTests.Count; exit = $serialResult.exit; json = $serialJsonPath }
    Write-Host ("[gtest_parallel] serial: wall={0}s tests={1} exit={2}" -f $serialResult.wall, $serialTests.Count, $serialResult.exit)
    Write-SummaryFromTests $serialTests 'serial'
    if ($Serial -and -not $Prove) {
        Write-Host ("[gtest_parallel] run dir: {0}" -f $RunDir)
        exit $serialResult.exit
    }
}

# ---------------------------------------------------------------- parallel phase
$expected = @(Get-TestList $Filter)
$expectedCount = if ($serialTests.Count -gt 0) { $serialTests.Count } else { $expected.Count }
$haveReference = ($serialTests.Count -gt 0)
if ($Shards -le 0) {
    # ~64 tests/shard keeps startup and the longest test in balance; cap at 16
    # because each shard pages in the (large) gtest binary.
    $Shards = [Math]::Max(2, [Math]::Min(16, [int][Math]::Ceiling($expectedCount / 64.0)))
}
Write-Host ("[gtest_parallel] parallel: shards={0} filter={1} expected_tests={2} isolate={3}" -f `
    $Shards, $(if ($Filter) { $Filter } else { '<all>' }), $expectedCount, $useIsolation)

function Invoke-ParallelGroup([int]$n, [string[]]$filters, [switch]$Native) {
    $handles = @()
    $swAll = [Diagnostics.Stopwatch]::StartNew()
    for ($i = 0; $i -lt $n; $i++) {
        $work = ''
        if ($useIsolation) { $work = Initialize-WorkDir (Join-Path $RunDir ("work_s{0:D2}" -f $i)) }
        $h = if ($Native) {
            Start-Shard -name ("s{0:D2}" -f $i) -filter $Filter -totalShards $n -shardIndex $i -workDir $work
        } else {
            Start-Shard -name ("s{0:D2}" -f $i) -filter $filters[$i] -totalShards 0 -shardIndex 0 -workDir $work
        }
        $handles += $h
    }
    $results = @(Wait-Shards $handles)
    $swAll.Stop()
    return [pscustomobject]@{
        mode = if ($Native) { 'native-env' } else { 'suite-groups' }
        wall = [math]::Round($swAll.Elapsed.TotalSeconds, 2)
        shards = $results
    }
}

function Merge-ShardTests([object[]]$shards) {
    $all = [System.Collections.Generic.List[object]]::new()
    $seen = @{}
    $dups = [System.Collections.Generic.List[string]]::new()
    foreach ($s in $shards) {
        foreach ($t in @(Read-GtestJson $s.json)) {
            if ($seen.ContainsKey($t.name)) { $dups.Add($t.name) } else { $seen[$t.name] = 1; $all.Add($t) }
        }
    }
    return [pscustomobject]@{ tests = $all.ToArray(); duplicates = $dups.ToArray() }
}

$par = $null
$merged = $null
$nativeOk = $false
if ($ShardMode -ne 'suite') {
    $par = Invoke-ParallelGroup -n $Shards -Native
    $merged = Merge-ShardTests $par.shards
    $nativeOk = ($merged.duplicates.Count -eq 0 -and
                 $(if ($haveReference) { $merged.tests.Count -eq $expectedCount } else { $merged.tests.Count -gt 0 -and $merged.tests.Count -le $expectedCount }))
}

if (-not $nativeOk) {
    if ($null -ne $merged) {
        Write-Host ("[gtest_parallel] native sharding covered {0}/{1} tests ({2} duplicates) - falling back to suite groups" -f `
            $merged.tests.Count, $expectedCount, $merged.duplicates.Count)
    } else {
        Write-Host '[gtest_parallel] suite-group sharding selected (-ShardMode suite)'
    }
    # Balance suites across shards by test count.
    $suiteCounts = @{}
    foreach ($t in $expected) { if ($suiteCounts.ContainsKey($t.suite)) { $suiteCounts[$t.suite]++ } else { $suiteCounts[$t.suite] = 1 } }
    $groups = @()
    for ($i = 0; $i -lt $Shards; $i++) { $groups += , @{ names = [System.Collections.Generic.List[string]]::new(); count = 0 } }
    foreach ($s in @($suiteCounts.GetEnumerator() | Sort-Object { $_.Value } -Descending)) {
        $min = 0
        for ($i = 1; $i -lt $Shards; $i++) { if ($groups[$i].count -lt $groups[$min].count) { $min = $i } }
        $groups[$min].names.Add($s.Key); $groups[$min].count += $s.Value
    }
    $filters = @()
    foreach ($g in $groups) {
        if ($g.names.Count -eq 0) { $filters += '__NO_SUCH_SUITE__*' }
        else { $filters += (($g.names | ForEach-Object { "$_.*" }) -join ':') }
    }
    Get-ChildItem $RunDir -Filter 's??.json' -ErrorAction SilentlyContinue | Remove-Item -Force
    Get-ChildItem $RunDir -Filter 's??.log' -ErrorAction SilentlyContinue | Remove-Item -Force
    $par = Invoke-ParallelGroup -n $Shards -filters $filters
    $merged = Merge-ShardTests $par.shards
}

$parallelTests = @($merged.tests)
$parallelWall = $par.wall
$shardExitMax = 0
$shardFailures = 0
foreach ($s in $par.shards) { if ($s.exit -ne 0) { $shardFailures++; if ($s.exit -gt $shardExitMax) { $shardExitMax = $s.exit } } }

$fails = @($parallelTests | Where-Object { $_.status -eq 'FAIL' })
$skips = @($parallelTests | Where-Object { $_.status -eq 'SKIP' })
Write-Host ("[gtest_parallel] parallel: wall={0}s mode={1} tests={2} pass={3} fail={4} skip={5} shard_nonzero={6}" -f `
    $parallelWall, $par.mode, $parallelTests.Count, ($parallelTests.Count - $fails.Count - $skips.Count), $fails.Count, $skips.Count, $shardFailures)
foreach ($f in $fails | Select-Object -First 25) { Write-Host ("  FAIL {0}" -f $f.name) -ForegroundColor Red }
if ($fails.Count -gt 25) { Write-Host ("  ... {0} more failures" -f ($fails.Count - 25)) }

$aggregate = [ordered]@{
    mode = $par.mode; shards = $Shards; wall_seconds = $parallelWall
    tests = $parallelTests.Count; passed = ($parallelTests.Count - $fails.Count - $skips.Count)
    failed = $fails.Count; skipped = $skips.Count
    shard_max_exit = $shardExitMax; shards_nonzero = $shardFailures
    tests_detail = $parallelTests; shards_detail = $par.shards
}
$aggregate | ConvertTo-Json -Depth 6 | Set-Content (Join-Path $RunDir 'aggregate.json') -Encoding utf8
$parSummary = [ordered]@{
    mode = $par.mode; shards = $Shards; wall_seconds = $parallelWall; tests = $parallelTests.Count
    failed = $fails.Count; shard_max_exit = $shardExitMax; run_dir = $RunDir
}
$parSummary | ConvertTo-Json | Set-Content (Join-Path $RunDir 'parallel.summary.json') -Encoding utf8

# ---------------------------------------------------------------- proof
$proofOk = $true
if ($Prove) {
    $serialMap = @{}
    foreach ($t in $serialTests) { $serialMap[$t.name] = $t.status }
    $parMap = @{}
    foreach ($t in $parallelTests) { $parMap[$t.name] = $t.status }
    $missing = @($serialMap.Keys | Where-Object { -not $parMap.ContainsKey($_) } | Sort-Object)
    $extra = @($parMap.Keys | Where-Object { -not $serialMap.ContainsKey($_) } | Sort-Object)
    $mismatch = @($serialMap.Keys | Where-Object { $parMap.ContainsKey($_) -and $serialMap[$_] -ne $parMap[$_] } |
        ForEach-Object { [pscustomobject]@{ name = $_; serial = $serialMap[$_]; parallel = $parMap[$_] } })
    $serialSuites = @($serialTests | ForEach-Object { $_.suite } | Sort-Object -Unique)
    $parSuites = @($parallelTests | ForEach-Object { $_.suite } | Sort-Object -Unique)
    $suiteDiff = @(Compare-Object $serialSuites $parSuites)
    $exitSemantics = (($serialRun.exit -eq 0) -eq ($shardFailures -eq 0))
    $proofOk = ($missing.Count -eq 0 -and $extra.Count -eq 0 -and $mismatch.Count -eq 0 -and
                $merged.duplicates.Count -eq 0 -and $suiteDiff.Count -eq 0 -and
                $serialTests.Count -eq $parallelTests.Count -and $exitSemantics)
    $speedup = if ($parallelWall -gt 0 -and $serialRun.wall -gt 0) { [math]::Round($serialRun.wall / $parallelWall, 2) } else { $null }
    $proof = [ordered]@{
        generated_at       = (Get-Date).ToString('o')
        executable         = $exe
        filter             = $Filter
        shards             = $Shards
        sharding_mode      = $par.mode
        serial             = [ordered]@{ wall_seconds = $serialRun.wall; tests = $serialTests.Count; suites = $serialSuites.Count; exit = $serialRun.exit; source = $serialProv }
        parallel           = [ordered]@{ wall_seconds = $parallelWall; tests = $parallelTests.Count; suites = $parSuites.Count; exit_max = $shardExitMax; nonzero_shards = $shardFailures }
        speedup            = $speedup
        identical_suites   = ($suiteDiff.Count -eq 0)
        identical_test_set = ($missing.Count -eq 0 -and $extra.Count -eq 0)
        identical_statuses = ($mismatch.Count -eq 0)
        duplicate_tests    = @($merged.duplicates)
        missing_in_parallel = $missing
        extra_in_parallel   = $extra
        status_mismatches   = $mismatch
        exit_semantics_ok   = $exitSemantics
        equivalent          = $proofOk
    }
    $proof | ConvertTo-Json -Depth 6 | Set-Content (Join-Path $RunDir 'shard_proof.json') -Encoding utf8

    $md = @(
        '# GTest sharding equivalence proof', '',
        ("- executable: ``{0}``" -f $exe),
        ("- filter: ``{0}``" -f $(if ($Filter) { $Filter } else { '<all>' })),
        ("- shards: {0} (mode: {1})" -f $Shards, $par.mode), '',
        '| run | wall (s) | suites | tests | exit |',
        '|---|---|---|---|---|',
        ("| serial | {0} | {1} | {2} | {3} |" -f $serialRun.wall, $serialSuites.Count, $serialTests.Count, $serialRun.exit),
        ("| parallel | {0} | {1} | {2} | max {3} / {4} nonzero |" -f $parallelWall, $parSuites.Count, $parallelTests.Count, $shardExitMax, $shardFailures), '',
        ("- identical suite set: **{0}**" -f ($suiteDiff.Count -eq 0)),
        ("- identical test-name set: **{0}** (missing {1}, extra {2})" -f ($missing.Count -eq 0 -and $extra.Count -eq 0), $missing.Count, $extra.Count),
        ("- identical per-test PASS/FAIL/SKIP status: **{0}** ({1} mismatches)" -f ($mismatch.Count -eq 0), $mismatch.Count),
        ("- duplicate tests across shards: {0}" -f $merged.duplicates.Count),
        ("- exit semantics identical: **{0}** (serial exit {1}, {2} nonzero shard(s))" -f $exitSemantics, $serialRun.exit, $shardFailures),
        ("- speedup: **{0}x**" -f $speedup), '',
        ("**equivalent: {0}**" -f $proofOk)
    )
    Set-Content -Path (Join-Path $RunDir 'shard_proof.md') -Value ($md -join "`n") -Encoding utf8
    Write-Host ("[gtest_parallel] PROOF equivalent={0} speedup={1}x serial={2}s parallel={3}s tests={4}/{5} missing={6} extra={7} mismatch={8} dups={9}" -f `
        $proofOk, $speedup, $serialRun.wall, $parallelWall, $parallelTests.Count, $serialTests.Count,
        $missing.Count, $extra.Count, $mismatch.Count, $merged.duplicates.Count)
    if ($mismatch.Count -gt 0) {
        foreach ($m in $mismatch | Select-Object -First 25) {
            Write-Host ("  MISMATCH {0}: serial={1} parallel={2}" -f $m.name, $m.serial, $m.parallel)
        }
    }
}

$exit = if ($shardFailures -gt 0) { 1 } elseif ($Prove -and -not $proofOk) { 1 } else { 0 }
Write-Host ("[gtest_parallel] run dir: {0}" -f $RunDir)
exit $exit



