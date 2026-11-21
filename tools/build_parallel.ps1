# tools/build_parallel.ps1
#
# Sidecar-only parallel build driver for the two expensive Phoenix builds:
#   -Target next   : main.cpp + build/compile_sources.txt  (production-equivalent sidecar)
#   -Target gtest  : tests/gtest + test/gtest + COMMON_SOURCES (production-equivalent sidecar)
#
# Modes:
#   -Mode baseline : ONE g++ invocation for all sources + link (mirrors compile*.bat,
#                    the wall-clock baseline; CPU-sampled)
#   -Mode serial   : compile every TU to an object serially with g++ -c, then link once
#   -Mode parallel : compile TU objects in parallel (-Jobs N, rolling queue), then link once
#
# It NEVER runs compile.bat / compile_gtest.bat, never touches phoenix_main.exe or
# gtest_runner.exe, and never stops the live gateway.  Outputs go to build\tmp\speedup.
#
# Examples:
#   pwsh -File tools\build_parallel.ps1 -Target gtest -Mode baseline
#   pwsh -File tools\build_parallel.ps1 -Target gtest -Mode parallel -Jobs 12
#   pwsh -File tools\build_parallel.ps1 -Target next  -Mode parallel -Jobs 12
[CmdletBinding()]
param(
    [ValidateSet('next', 'gtest')][string]$Target = 'gtest',
    [ValidateSet('baseline', 'serial', 'parallel')][string]$Mode = 'parallel',
    [int]$Jobs = 0,
    [string]$OutDir = 'build\tmp\speedup',
    [switch]$NoLink,
    [switch]$KeepObjects,
    [int]$Limit = 0,
    [int]$TimeoutMin = 180
)

$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root
if (-not [IO.Path]::IsPathRooted($OutDir)) { $OutDir = Join-Path $Root $OutDir }
New-Item -ItemType Directory -Force $OutDir | Out-Null

$GXX = 'C:\msys64\mingw64\bin\g++.exe'
if (-not (Test-Path $GXX)) { throw "g++ not found: $GXX" }
$PKGCONFIG = 'C:\msys64\mingw64\bin\pkg-config.exe'
if (-not (Test-Path $PKGCONFIG)) { throw "pkg-config not found: $PKGCONFIG" }
if ($Jobs -le 0) { $Jobs = [Math]::Max(2, [Math]::Min(16, [Environment]::ProcessorCount - 1)) }

$PcPath = (Join-Path $Root 'build').Replace('\', '/')
$Pkgs = @('drogon', 'trantor', 'opencv', 'sqlite3', 'lmdb', 'hiredis',
          'redis++', 'nlohmann_json', 'jwt-cpp', 'jsoncpp')
if ($Target -eq 'gtest') { $Pkgs += 'gtest' }

function Invoke-PkgConfig([string[]]$ArgsIn) {
    $out = & $PKGCONFIG "--with-path=$PcPath" @ArgsIn 2>&1
    if ($LASTEXITCODE -ne 0) { throw "pkg-config failed: $($out -join ' ')" }
    return ($out -join ' ')
}

$ConanCflags = (Invoke-PkgConfig (@('--cflags') + $Pkgs)) -split ' ' | Where-Object { $_ }
$ConanLibs = (Invoke-PkgConfig (@('--libs') + $Pkgs)) -split ' ' | Where-Object { $_ }

$Defines = @(
    '-DAI_EXTERNAL_BACKEND_COMPAT=1',
    '-DAI_EXTERNAL_LEARNER_BRIDGE=1',
    '-DHAVE_SQLITE',
    '-DPHOENIX_EDGE_IMAGE_ENABLED=1',
    '-DPHOENIX_EDGE_SPEECH_ENABLED=1',
    '-DAI_OUTSIDES_LINK_MODE="headers-only"'
)

$Includes = @(
    "-I$((Join-Path $Root 'poppler-25.12.0\Library\include').Replace('\', '/'))",
    "-I$((Join-Path $Root 'Python314\include').Replace('\', '/'))",
    "-I$((Join-Path $Root 'outsides\llamacpp\include').Replace('\', '/'))",
    "-I$((Join-Path $Root 'outsides\llamacpp\ggml\include').Replace('\', '/'))",
    "-I$((Join-Path $Root 'outsides\llamacpp\ggml\src').Replace('\', '/'))",
    "-I$((Join-Path $Root 'outsides\BitNet\include').Replace('\', '/'))",
    "-I$((Join-Path $Root 'outsides\BitNet\src').Replace('\', '/'))",
    "-I$($Root.Replace('\', '/'))"
)
if ($Target -eq 'gtest') {
    $Includes += "-I$((Join-Path $Root 'tests\gtest').Replace('\', '/'))"
    $Includes += "-I$((Join-Path $Root 'test\gtest').Replace('\', '/'))"
}

$BaseFlags = @('-std=c++20', '-Wa,-mbig-obj') + $Defines + @($ConanCflags) + $Includes + @('-fdiagnostics-color=never')
$OptFlags = if ($Target -eq 'next') { @('-O3') } else { @('-O0', '-g1') }
$LinkFlags = @('-Wl,--no-keep-memory')
if ($Target -eq 'next') { $LinkFlags += "-Wl,-Map=$((Join-Path $OutDir 'next.map').Replace('\', '/'))" }

$PopplerLib = (Join-Path $Root 'poppler-25.12.0\Library\lib\poppler-cpp.lib').Replace('\', '/')
$PopplerLib2 = (Join-Path $Root 'poppler-25.12.0\Library\lib\poppler.lib').Replace('\', '/')
$PyLibDir = (Join-Path $Root 'Python314\libs').Replace('\', '/')
$TailLibs = @($ConanLibs) + @($PopplerLib, $PopplerLib2, "-L$PyLibDir", '-lpython314', '-lws2_32',
             '-Wl,--wrap,__emutls_get_address')

# ---------------- source recipe ----------------
function Get-Sources {
    $sources = [System.Collections.Generic.List[string]]::new()
    if ($Target -eq 'next') {
        $sources.Add((Join-Path $Root 'main.cpp'))
        $listFile = Join-Path $Root 'build\compile_sources.txt'
        foreach ($rel in Get-Content $listFile) {
            $rel = $rel.Trim()
            if (-not $rel) { continue }
            $sources.Add((Join-Path $Root ($rel -replace '/', '\')))
        }
    } else {
        foreach ($dir in @('tests\gtest', 'test\gtest')) {
            $full = Join-Path $Root $dir
            if (Test-Path $full) {
                Get-ChildItem $full -Recurse -Filter *.cpp | Sort-Object FullName | ForEach-Object { $sources.Add($_.FullName) }
            }
        }
        $bat = Get-Content (Join-Path $Root 'compile_gtest.bat') -Raw
        $m = [regex]::Match($bat, 'set\s+"COMMON_SOURCES=(.*?)"', 'Singleline')
        if (-not $m.Success) { throw 'cannot parse COMMON_SOURCES from compile_gtest.bat' }
        foreach ($rel in @($m.Groups[1].Value -split '\s+' | Where-Object { $_ -match '\.cpp$' })) {
            $sources.Add((Join-Path $Root ($rel -replace '/', '\')))
        }
    }
    $missing = @($sources | Where-Object { -not (Test-Path $_) })
    if ($missing.Count -gt 0) { throw "missing sources: $($missing -join ', ')" }
    return $sources
}

function Write-Lines([string]$Path, [string[]]$Lines) {
    Set-Content -Path $Path -Value $Lines -Encoding ascii
}

function To-RespPath([string]$p) { return $p.Replace('\', '/') }

function Start-CpuSampler([string]$StopFile, [string]$CsvPath) {
    if (Test-Path $StopFile) { Remove-Item $StopFile -Force }
    return Start-Job -ArgumentList $StopFile, $CsvPath -ScriptBlock {
        param($stopFile, $csvPath)
        $sw = [Diagnostics.Stopwatch]::StartNew()
        $rows = [System.Collections.Generic.List[string]]::new()
        $rows.Add('t_s,cpu_s')
        while (-not (Test-Path $stopFile)) {
            $sum = 0.0
            foreach ($n in @('g++', 'cc1plus', 'ld', 'gcc', 'collect2')) {
                Get-Process -Name $n -ErrorAction SilentlyContinue | ForEach-Object { $sum += $_.CPU }
            }
            $rows.Add(('{0},{1}' -f [math]::Round($sw.Elapsed.TotalSeconds, 2), [math]::Round($sum, 2)))
            Start-Sleep -Milliseconds 1500
            if ($rows.Count -gt 20000) { break }
        }
        Set-Content -Path $csvPath -Value $rows -Encoding ascii
    }
}

function Complete-CpuSampler($Sampler, [string]$StopFile) {
    New-Item -ItemType File -Force $StopFile | Out-Null
    try { Wait-Job $Sampler -Timeout 15 | Out-Null } catch {}
    try { Receive-Job $Sampler -ErrorAction SilentlyContinue | Out-Null } catch {}
    Remove-Job $Sampler -Force -ErrorAction SilentlyContinue
}

function Get-SamplerStats([string]$CsvPath) {
    if (-not (Test-Path $CsvPath)) { return [pscustomobject]@{ avg_cores = $null; max_cores = $null } }
    $rows = @(Get-Content $CsvPath | Select-Object -Skip 1 | ForEach-Object {
        $p = $_ -split ','
        if ($p.Count -eq 2) { [pscustomobject]@{ t = [double]$p[0]; cpu = [double]$p[1] } }
    })
    if ($rows.Count -lt 2) { return [pscustomobject]@{ avg_cores = $null; max_cores = $null } }
    $cores = @()
    for ($i = 1; $i -lt $rows.Count; $i++) {
        $dt = $rows[$i].t - $rows[$i - 1].t
        $dc = $rows[$i].cpu - $rows[$i - 1].cpu
        if ($dt -gt 0.2) { $cores += ($dc / $dt) }
    }
    if ($cores.Count -eq 0) { return [pscustomobject]@{ avg_cores = $null; max_cores = $null } }
    return [pscustomobject]@{
        avg_cores = [math]::Round(($cores | Measure-Object -Average).Average, 2)
        max_cores = [math]::Round(($cores | Measure-Object -Maximum).Maximum, 2)
    }
}

$Sources = Get-Sources
if ($Limit -gt 0 -and $Sources.Count -gt $Limit) {
    $Sources = @($Sources | Select-Object -First $Limit)
    Write-Host "[build_parallel] LIMIT active: only $Limit sources (smoke-test mode)"
}
$OutExe = Join-Path $OutDir ("{0}.{1}.exe" -f $Target, $Mode)
$LogDir = Join-Path $OutDir ("logs_{0}_{1}" -f $Target, $Mode)
if (Test-Path $LogDir) { Remove-Item $LogDir -Recurse -Force }
New-Item -ItemType Directory -Force $LogDir | Out-Null
$ObjDir = Join-Path $OutDir ("obj_{0}_{1}" -f $Target, $Mode)
if (-not $KeepObjects -and (Test-Path $ObjDir)) { Remove-Item $ObjDir -Recurse -Force }
New-Item -ItemType Directory -Force $ObjDir | Out-Null

Write-Host ("[build_parallel] target={0} mode={1} jobs={2} sources={3}" -f $Target, $Mode, $Jobs, $Sources.Count)
Write-Host ("[build_parallel] out={0}" -f $OutExe)

$StopFile = Join-Path $LogDir 'sampler.stop'
$CsvPath = Join-Path $LogDir 'cpu.csv'
$swTotal = [Diagnostics.Stopwatch]::StartNew()
$sampler = Start-CpuSampler $StopFile $CsvPath
$compileSeconds = 0.0
$linkSeconds = 0.0
$perTu = [System.Collections.Generic.List[object]]::new()
$exit = 0
$timedOut = $false

try {
    if ($Mode -eq 'baseline') {
        # ONE g++ invocation, exactly like compile.bat / compile_gtest.bat (response file for length)
        $rsp = Join-Path $LogDir 'baseline.rsp'
        $srcArgs = @($Sources | ForEach-Object { To-RespPath $_ })
        Write-Lines $rsp (@($BaseFlags + $OptFlags + $srcArgs) + @('-o', (To-RespPath $OutExe)) + $LinkFlags + $TailLibs)
        Write-Host "[build_parallel] baseline: one g++ invocation over $($Sources.Count) sources"
        $p = Start-Process -FilePath $GXX -ArgumentList "@$rsp" -PassThru -NoNewWindow `
            -RedirectStandardOutput (Join-Path $LogDir 'stdout.log') `
            -RedirectStandardError (Join-Path $LogDir 'stderr.log')
        $done = $p.WaitForExit($TimeoutMin * 60 * 1000)
        if (-not $done) { try { $p.Kill() } catch {}; $timedOut = $true; $exit = 124 } else { $exit = $p.ExitCode }
        $compileSeconds = $swTotal.Elapsed.TotalSeconds
    } else {
        # object compile phase (serial or parallel)
        $swCompile = [Diagnostics.Stopwatch]::StartNew()
        $index = 0
        $tasks = @()
        foreach ($src in $Sources) {
            $index++
            $name = '{0:D4}_{1}.o' -f $index, ([IO.Path]::GetFileNameWithoutExtension($src) -replace '[^A-Za-z0-9_.-]', '_')
            $obj = Join-Path $ObjDir $name
            $rsp = Join-Path $LogDir ('tu{0:D4}.rsp' -f $index)
            Write-Lines $rsp (@($BaseFlags + $OptFlags + @('-c', (To-RespPath $src), '-o', (To-RespPath $obj))))
            $outLog = Join-Path $LogDir ('tu{0:D4}.out.log' -f $index)
            $errLog = Join-Path $LogDir ('tu{0:D4}.err.log' -f $index)
            $tasks += [pscustomobject]@{ Index = $index; Rsp = $rsp; Obj = $obj; Out = $outLog; Err = $errLog; Src = $src; Start = $null }
        }

        $objFailures = [System.Collections.Generic.List[object]]::new()
        if ($Mode -eq 'serial') {
            foreach ($t in $tasks) {
                $t.Start = [Diagnostics.Stopwatch]::StartNew()
                $p = Start-Process -FilePath $GXX -ArgumentList "@$($t.Rsp)" -PassThru -NoNewWindow -Wait `
                    -RedirectStandardOutput $t.Out -RedirectStandardError $t.Err
                $t.Start.Stop()
                $perTu.Add([pscustomobject]@{ src = (Split-Path $t.Src -Leaf); seconds = [math]::Round($t.Start.Elapsed.TotalSeconds, 2); exit = $p.ExitCode })
                if ($p.ExitCode -ne 0) { $objFailures.Add($t) }
                if ($swCompile.Elapsed.TotalMinutes -gt $TimeoutMin) { $timedOut = $true; break }
            }
        } else {
            $queue = [System.Collections.Queue]::new()
            foreach ($t in $tasks) { $queue.Enqueue($t) }
            $running = @()
            while (($queue.Count -gt 0 -or $running.Count -gt 0) -and -not $timedOut) {
                while ($running.Count -lt $Jobs -and $queue.Count -gt 0) {
                    $t = $queue.Dequeue()
                    $t.Start = [Diagnostics.Stopwatch]::StartNew()
                    $proc = Start-Process -FilePath $GXX -ArgumentList "@$($t.Rsp)" -PassThru -NoNewWindow `
                        -RedirectStandardOutput $t.Out -RedirectStandardError $t.Err
                    $running += [pscustomobject]@{ Proc = $proc; Task = $t }
                }
                Start-Sleep -Milliseconds 120
                $still = @()
                foreach ($r in $running) {
                    if ($r.Proc.HasExited) {
                        $r.Proc.WaitForExit()
                        $r.Task.Start.Stop()
                        $perTu.Add([pscustomobject]@{ src = (Split-Path $r.Task.Src -Leaf); seconds = [math]::Round($r.Task.Start.Elapsed.TotalSeconds, 2); exit = $r.Proc.ExitCode })
                        if ($r.Proc.ExitCode -ne 0) { $objFailures.Add($r.Task) }
                    } else { $still += $r }
                }
                $running = $still
                if ($swCompile.Elapsed.TotalMinutes -gt $TimeoutMin) { $timedOut = $true }
            }
            foreach ($r in $running) { try { $r.Proc.Kill() } catch {} }
        }
        $swCompile.Stop()
        $compileSeconds = $swCompile.Elapsed.TotalSeconds

        if ($objFailures.Count -gt 0) {
            $exit = 1
            Write-Host ("[build_parallel] {0} object compile(s) FAILED" -f $objFailures.Count) -ForegroundColor Red
            foreach ($t in $objFailures | Select-Object -First 5) {
                Write-Host ("  {0}: {1}" -f (Split-Path $t.Src -Leaf), ((Get-Content $t.Err -Tail 2 -ErrorAction SilentlyContinue) -join ' | '))
            }
        } elseif (-not $NoLink -and -not $timedOut) {
            # single link
            $objPaths = @($tasks | ForEach-Object { To-RespPath $_.Obj })
            $linkRsp = Join-Path $LogDir 'link.rsp'
            Write-Lines $linkRsp (@($objPaths) + @('-o', (To-RespPath $OutExe)) + $LinkFlags + $TailLibs)
            Write-Host "[build_parallel] link: $($objPaths.Count) objects"
            $swLink = [Diagnostics.Stopwatch]::StartNew()
            $lp = Start-Process -FilePath $GXX -ArgumentList "@$linkRsp" -PassThru -NoNewWindow -Wait `
                -RedirectStandardOutput (Join-Path $LogDir 'link.out.log') -RedirectStandardError (Join-Path $LogDir 'link.err.log')
            $swLink.Stop()
            $linkSeconds = $swLink.Elapsed.TotalSeconds
            if ($lp.ExitCode -ne 0) {
                $exit = 1
                Write-Host '[build_parallel] LINK FAILED' -ForegroundColor Red
                Get-Content (Join-Path $LogDir 'link.err.log') -Tail 20 -ErrorAction SilentlyContinue | ForEach-Object { Write-Host "  $_" }
            }
        }
    }
} finally {
    Complete-CpuSampler $sampler $StopFile
    $swTotal.Stop()
}

$stats = Get-SamplerStats $CsvPath
$outSize = if (Test-Path $OutExe) { (Get-Item $OutExe).Length } else { 0 }
$outHash = if (Test-Path $OutExe) { (Get-FileHash $OutExe -Algorithm SHA256).Hash } else { $null }
$summary = [ordered]@{
    target          = $Target
    mode            = $Mode
    jobs            = if ($Mode -eq 'parallel') { $Jobs } else { 1 }
    sources         = $Sources.Count
    wall_seconds    = [math]::Round($swTotal.Elapsed.TotalSeconds, 1)
    compile_seconds = [math]::Round($compileSeconds, 1)
    link_seconds    = [math]::Round($linkSeconds, 1)
    cpu_avg_cores   = $stats.avg_cores
    cpu_max_cores   = $stats.max_cores
    exit            = $exit
    timed_out       = $timedOut
    out_exe         = $OutExe
    out_size        = $outSize
    out_sha256      = $outHash
    generated_at    = (Get-Date).ToString('o')
}
$summaryPath = Join-Path $OutDir ("{0}.{1}.summary.json" -f $Target, $Mode)
$summary | ConvertTo-Json | Set-Content $summaryPath -Encoding utf8
if ($perTu.Count -gt 0) {
    $perTu | Sort-Object seconds -Descending | Export-Csv (Join-Path $LogDir 'per_tu_seconds.csv') -NoTypeInformation -Encoding utf8
}
Write-Host ("[build_parallel] RESULT target={0} mode={1} wall={2}s compile={3}s link={4}s avg_cores={5} max_cores={6} exit={7}" -f `
    $Target, $Mode, $summary.wall_seconds, $summary.compile_seconds, $summary.link_seconds, `
    $summary.cpu_avg_cores, $summary.cpu_max_cores, $exit)
Write-Host ("[build_parallel] summary: {0}" -f $summaryPath)
exit $exit
