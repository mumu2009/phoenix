# tools/build_parallel.ps1
#
# SIDECAR parallel build driver for the two expensive Phoenix builds.  It never
# runs compile.bat / compile_gtest.bat, never touches phoenix_main.exe,
# gtest_runner.exe or the live gateway, and writes only under build\tmp\w_buildspeed
# by default.  -InstallTo copies the finished exe to an EXPLICIT path only; the
# tool never overwrites the shared root binaries on its own.
#
#   -Target gtest : tests/gtest + test/gtest + COMMON_SOURCES (the gtest_runner build)
#   -Target next  : main.cpp + build/compile_sources.txt (the phoenix_main sidecar build)
#
#   -Mode parallel (default)
#       Compile every translation unit as its own g++ -c job, N jobs at a time
#       (rolling queue, longest source first, RAM guard), then ONE link.
#       Object cache is incremental by default: objects are reused while their
#       command signature matches and no header named in the -MMD dep file is
#       newer than the object.  -Clean forces a full rebuild.
#   -Mode baseline
#       ONE g++ invocation over all sources + link, i.e. the shape of
#       compile_gtest.bat / compile_next.bat, for an apples-to-apples wall-clock
#       comparison.  CPU utilisation is sampled.
#
# Examples
#   pwsh -File tools\build_parallel.ps1 -Target gtest -Mode parallel -Jobs 24
#   pwsh -File tools\build_parallel.ps1 -Target gtest -Mode baseline -OutExe build\tmp\speedup\gtest.baseline.exe
#   pwsh -File tools\build_parallel.ps1 -Target gtest -Mode parallel -InstallTo build\tmp\w_buildspeed\gtest_runner.local.exe
#   pwsh -File tools\build_parallel.ps1 -Target next  -Mode parallel -Jobs 24
[CmdletBinding()]
param(
    [ValidateSet('gtest', 'next')][string]$Target = 'gtest',
    [ValidateSet('baseline', 'parallel')][string]$Mode = 'parallel',
    [int]$Jobs = 0,
    [string]$OutDir = 'build\tmp\w_buildspeed',
    [string]$OutExe = '',
    [switch]$Clean,
    [switch]$Incremental,
    [switch]$NoLink,
    [string]$InstallTo = '',
    [int]$TimeoutMin = 240,
    # ---- ccache (opt-in; sidecar/test builds only) -------------------------
    [switch]$UseCcache,
    [string]$CcacheExe = '',
    [string]$CcacheDir = '',
    [switch]$ClearCache,
    # ---- diagnostics -------------------------------------------------------
    [int]$LimitSources = 0
)

$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

function Join-Root([string]$p) {
    if ([IO.Path]::IsPathRooted($p)) { return [IO.Path]::GetFullPath($p) }
    return [IO.Path]::GetFullPath((Join-Path $Root $p))
}
function To-Slash([string]$p) { return $p.Replace('\', '/') }

$OutDir = Join-Root $OutDir
New-Item -ItemType Directory -Force $OutDir | Out-Null
if (-not $OutExe) { $OutExe = Join-Path $OutDir ("{0}.parallel.exe" -f $Target) }
$OutExe = Join-Root $OutExe

$GXX = 'C:\msys64\mingw64\bin\g++.exe'
if (-not (Test-Path $GXX)) { $GXX = (Get-Command g++ -ErrorAction Stop).Source }

# ---------------------------------------------------------------- ccache setup
# ccache is opt-in.  It is only ever applied to the per-TU compile jobs (and, in
# baseline mode, to the single pass-through invocation); the link always uses the
# real g++, because ccache does not cache links and we want the link byte-for-byte
# comparable with the .bat recipe.
$CCACHE = $null
if ($UseCcache) {
    $candidates = [System.Collections.Generic.List[string]]::new()
    if ($CcacheExe) { $candidates.Add((Join-Root $CcacheExe)) }
    $candidates.Add((Join-Path $Root 'build\tmp\ccache\mingw64\bin\ccache.exe'))
    $onPath = Get-Command ccache -ErrorAction SilentlyContinue
    if ($onPath) { $candidates.Add($onPath.Source) }
    foreach ($c in $candidates) { if ($c -and (Test-Path $c)) { $CCACHE = $c; break } }
    if (-not $CCACHE) {
        throw 'ccache not found (pass -CcacheExe or install to build\tmp\ccache\mingw64\bin\ccache.exe)'
    }
}
if ($Jobs -le 0) {
    # 56 logical cores on the reference box: 24 jobs is ~2.5x the big-TU critical
    # path without starving the live gateway / llama-servers of RAM.
    $Jobs = [Math]::Max(2, [Math]::Min(24, [Environment]::ProcessorCount - 8))
}
if (-not $Incremental -and -not $Clean) { $Incremental = $true }

# ---------------------------------------------------------------- source recipe
function Get-SourceList {
    $list = [System.Collections.Generic.List[string]]::new()
    if ($Target -eq 'next') {
        $list.Add((Join-Path $Root 'main.cpp'))
        foreach ($line in Get-Content (Join-Path $Root 'build\compile_sources.txt')) {
            $rel = $line.Trim()
            if ($rel) { $list.Add((Join-Root $rel)) }
        }
    } else {
        foreach ($dir in @('tests\gtest', 'test\gtest')) {
            $full = Join-Path $Root $dir
            if (Test-Path $full) {
                Get-ChildItem $full -Recurse -Filter *.cpp | Sort-Object FullName |
                    ForEach-Object { $list.Add($_.FullName) }
            }
        }
        $bat = Get-Content (Join-Path $Root 'compile_gtest.bat') -Raw
        $m = [regex]::Match($bat, 'set\s+"COMMON_SOURCES=(.*?)"', 'Singleline')
        if (-not $m.Success) { throw 'cannot parse COMMON_SOURCES from compile_gtest.bat' }
        foreach ($rel in @($m.Groups[1].Value -split '\s+' | Where-Object { $_ -match '\.cpp$' })) {
            $list.Add((Join-Root ($rel -replace '/', '\')))
        }
        # BULLET3_EMBEDDED_SOURCES (only when vendored sources exist)
        if (Test-Path (Join-Path $Root 'outsides\bullet3\src\btLinearMathAll.cpp')) {
            foreach ($rel in @('outsides\bullet3\src\btLinearMathAll.cpp',
                               'outsides\bullet3\src\btBulletCollisionAll.cpp',
                               'outsides\bullet3\src\btBulletDynamicsAll.cpp')) {
                $list.Add((Join-Root $rel))
            }
        }
    }
    $seen = @{}
    $unique = [System.Collections.Generic.List[string]]::new()
    foreach ($s in $list) {
        $k = $s.ToLowerInvariant()
        if (-not $seen.ContainsKey($k)) { $seen[$k] = 1; $unique.Add($s) }
    }
    $missing = @($unique | Where-Object { -not (Test-Path $_) })
    if ($missing.Count) { throw "missing sources: $($missing -join ', ')" }
    return , $unique.ToArray()
}

function Read-TokenFile([string]$path) {
    if (-not (Test-Path $path)) { throw "required flag file missing: $path (run compile_gtest.bat / compile_next.bat once)" }
    $raw = Get-Content $path -Raw
    $tokens = [regex]::Matches($raw, '[^\s"]+|"[^"]*"') | ForEach-Object { $_.Value.Trim('"') }
    return @($tokens | Where-Object { $_ })
}

function Get-BuildFlags {
    $flags = [System.Collections.Generic.List[string]]::new()
    $cflagsFile = if ($Target -eq 'next') { Join-Path $Root 'build\conan_cflags_1704327571.txt' }
                  else { Join-Path $Root 'build\conan_cflags_gtest.txt' }
    $libsFile = if ($Target -eq 'next') { Join-Path $Root 'build\conan_libs_2028731685.txt' }
                else { Join-Path $Root 'build\conan_libs_gtest.txt' }

    $flags.AddRange([string[]]@('-std=c++20', '-Wa,-mbig-obj',
        '-DAI_EXTERNAL_BACKEND_COMPAT=1', '-DAI_EXTERNAL_LEARNER_BRIDGE=1', '-DHAVE_SQLITE'))
    if ($Target -eq 'gtest') {
        $flags.AddRange([string[]]@('-DPHOENIX_EDGE_IMAGE_ENABLED=1', '-DPHOENIX_EDGE_SPEECH_ENABLED=1', '-O0', '-g1'))
    } else {
        # PHOENIX_EDGE_* are not in compile_next.bat's sidecar recipe; it relies on
        # the 000_*.inc defaults, so match that exactly.
        $flags.AddRange([string[]]@('-O3'))
    }
    foreach ($t in (Read-TokenFile $cflagsFile)) { $flags.Add($t) }

    $inc = @(
        (Join-Path $Root ''),
        (Join-Path $Root 'poppler-25.12.0\Library\include'),
        (Join-Path $Root 'Python314\include')
    )
    if ($Target -eq 'next') {
        $inc += @(
            (Join-Path $Root 'outsides\llamacpp\include'),
            (Join-Path $Root 'outsides\llamacpp\ggml\include'),
            (Join-Path $Root 'outsides\llamacpp\ggml\src'),
            (Join-Path $Root 'outsides\BitNet\include'),
            (Join-Path $Root 'outsides\BitNet\src')
        )
    } else {
        $inc += @(
            (Join-Path $Root 'outsides\llamacpp\include'),
            (Join-Path $Root 'outsides\BitNet\include'),
            (Join-Path $Root 'tests\gtest'),
            (Join-Path $Root 'test\gtest')
        )
        if (Test-Path (Join-Path $Root 'outsides\bullet3\src\btBulletDynamicsCommon.h')) {
            $inc += (Join-Path $Root 'outsides\bullet3\src')
        }
    }
    foreach ($i in $inc) { $flags.Add('-I' + (To-Slash $i)) }

    $conanLibs = @(Read-TokenFile $libsFile)
    $tailLibs = [System.Collections.Generic.List[string]]::new()
    $tailLibs.Add((To-Slash (Join-Path $Root 'poppler-25.12.0\Library\lib\poppler-cpp.lib')))
    $tailLibs.Add((To-Slash (Join-Path $Root 'poppler-25.12.0\Library\lib\poppler.lib')))
    $tailLibs.Add('-L' + (To-Slash (Join-Path $Root 'Python314\libs')))
    $tailLibs.Add('-lpython314')
    if ($Target -eq 'next') {
        $tailLibs.Add('-Wl,-Map=' + (To-Slash (Join-Path $OutDir ("{0}.parallel.map" -f $Target))))
    }
    $tailLibs.Add('-lws2_32')
    $tailLibs.Add('-Wl,--wrap,__emutls_get_address')
    $tailLibs.Add('-Wl,--no-keep-memory')
    return [pscustomobject]@{
        Compile    = $flags.ToArray()
        ConanLibs  = [string[]]$conanLibs
        TailLibs   = $tailLibs.ToArray()
        CflagsFile = $cflagsFile
        LibsFile   = $libsFile
        Signature  = (Get-FileHash $cflagsFile -Algorithm SHA256).Hash + '|' + (Get-FileHash $libsFile -Algorithm SHA256).Hash
    }
}

function Write-ResponseFile([string]$Path, [string[]]$Items) {
    $lines = foreach ($item in $Items) {
        if ($item -match '[\s"]') { '"' + ($item -replace '"', '\"') + '"' } else { $item }
    }
    Set-Content -Path $Path -Value $lines -Encoding ascii
}

function Test-NeedCompile($task, [string]$sigBase) {
    if ($Clean) { return $true }
    if (-not (Test-Path $task.Obj)) { return $true }
    $sig = $sigBase + '|' + $task.Rel
    $sigFile = $task.Obj + '.sig'
    if (-not (Test-Path $sigFile)) { return $true }
    if ((Get-Content $sigFile -Raw).Trim() -ne $sig) { return $true }
    if ((Get-Item $task.Src).LastWriteTimeUtc -gt (Get-Item $task.Obj).LastWriteTimeUtc) { return $true }
    if ($Incremental) {
        $depFile = $task.Obj + '.d'
        if (-not (Test-Path $depFile)) { return $true }
        $objTime = (Get-Item $task.Obj).LastWriteTimeUtc
        $txt = Get-Content $depFile -Raw
        $txt = $txt -replace "\\\r?\n", ' '
        # BUGFIX: the rule starts "E:/.../x.cpp.o: ...", so the FIRST ':' is the
        # drive colon; Substring(first ':') yielded garbage deps and every TU
        # looked dirty.  Split on the target separator "'.o: '" instead.
        $m = [regex]::Match($txt, '(?s)^.*?\.o:\s(.*)$')
        if (-not $m.Success) { return $true }
        $deps = $m.Groups[1].Value -split '\s+' | Where-Object { $_ }
        foreach ($d in $deps) {
            $p = $d -replace '\\ ', ' '
            if (-not [IO.Path]::IsPathRooted($p)) { $p = Join-Path $Root $p }
            try {
                if ([IO.File]::GetLastWriteTimeUtc($p) -gt $objTime) { return $true }
            } catch { return $true }
        }
    }
    return $false
}

function Get-FreeGB {
    try {
        $free = (Get-CimInstance Win32_OperatingSystem -Property FreePhysicalMemory).FreePhysicalMemory
        return [math]::Round($free / 1MB, 1)
    } catch { return 999 }
}

# Normalised SHA-256 for reproducible-build comparison: zero the PE COFF
# TimeDateStamp (PE signature + 8) and the PE optional-header CheckSum
# (PE signature + 4 + 20 + 0x40 = PE signature + 0x58).  With those two fields
# zeroed, two links of the same objects are byte-identical.
function Get-PeNormalizedHash([string]$Path) {
    if (-not (Test-Path $Path)) { return $null }
    try {
        $bytes = [IO.File]::ReadAllBytes($Path)
        $pe = -1
        for ($k = 0; $k -lt $bytes.Length - 3; $k++) {
            if ($bytes[$k] -eq 0x50 -and $bytes[$k + 1] -eq 0x45 -and
                $bytes[$k + 2] -eq 0 -and $bytes[$k + 3] -eq 0) { $pe = $k; break }
        }
        if ($pe -lt 0) { return $null }
        foreach ($off in @(8, 0x58)) {
            for ($k = 0; $k -lt 4; $k++) { $bytes[$pe + $off + $k] = 0 }
        }
        $sha = [Security.Cryptography.SHA256]::Create()
        return ([BitConverter]::ToString($sha.ComputeHash($bytes)) -replace '-', '')
    } catch { return $null }
}

# ------------------------------------------------------------------- main setup
$Sources = Get-SourceList
if ($LimitSources -gt 0) {
    $Sources = @($Sources | Select-Object -First $LimitSources)
    Write-Host ("[build_parallel] DIAGNOSTIC: limited to {0} source(s)" -f $Sources.Count)
}
$B = Get-BuildFlags
$stamp = Get-Date -Format 'yyyyMMdd_HHmmss'
$ObjDir = Join-Path $OutDir ("obj_{0}" -f $Target)
$LogDir = Join-Path $OutDir ("logs_{0}_{1}_{2}" -f $Target, $Mode, $stamp)
New-Item -ItemType Directory -Force $ObjDir, $LogDir | Out-Null

# ---- ccache environment (A11: bucket CCACHE_DIR by compiler + flag hash) ----
$ccacheInfo = $null
$ccacheStatsBase = $null
$compilerExe = $GXX
$compilerPrefix = @()
if ($UseCcache) {
    $ccVersion = (& $CCACHE --version | Select-Object -First 1)
    $bucketSource = ($ccVersion + '|' + $GXX + '|' + ($B.Compile -join ' '))
    $bucketBytes = [Text.Encoding]::UTF8.GetBytes($bucketSource)
    $bucketHash = ([BitConverter]::ToString(([Security.Cryptography.SHA256]::Create()).ComputeHash($bucketBytes)) -replace '-', '')
    $bucket = $bucketHash.Substring(0, 12).ToLowerInvariant()
    if ($CcacheDir) { $resolvedCcacheDir = Join-Root $CcacheDir }
    else { $resolvedCcacheDir = Join-Path $Root ("build\tmp\ccache_dir_{0}_{1}" -f $Target, $bucket) }
    New-Item -ItemType Directory -Force $resolvedCcacheDir | Out-Null
    $env:CCACHE_DIR = $resolvedCcacheDir
    $env:CCACHE_MAXSIZE = '10G'
    $env:CCACHE_COMPRESS = '1'
    $env:CCACHE_COMPRESSLEVEL = '0'
    $env:CCACHE_BASEDIR = $Root
    $env:CCACHE_NOHASHDIR = 'true'
    $env:CCACHE_COMPILERCHECK = 'content'
    if ($ClearCache) { & $CCACHE --clear | Out-Null }
    & $CCACHE --zero-stats | Out-Null
    $ccacheStatsBase = (((& $CCACHE --print-stats --format json) -join "`n") | ConvertFrom-Json)
    $compilerExe = $CCACHE
    $compilerPrefix = @($GXX)
    $ccacheInfo = [pscustomobject]@{
        exe     = $CCACHE
        version = $ccVersion
        dir     = $resolvedCcacheDir
        bucket  = $bucket
        maxsize = $env:CCACHE_MAXSIZE
        clear   = [bool]$ClearCache
    }
    Write-Host ("[build_parallel] ccache: {0} ({1}) dir={2}" -f $ccVersion, $bucket, $resolvedCcacheDir)
}

$sigBase = $B.Signature + '|' + (Get-Item $GXX).LastWriteTimeUtc.Ticks + '|' + ($B.Compile -join ' ')
if ($UseCcache) { $sigBase += '|ccache:' + $ccacheInfo.version }
$tasks = [System.Collections.Generic.List[object]]::new()
$i = 0
foreach ($src in $Sources) {
    $i++
    $rel = $src.Substring($Root.Length).TrimStart('\')
    $name = ($rel -replace '[\\/]', '__') + '.o'
    $obj = Join-Path $ObjDir $name
    $tasks.Add([pscustomobject]@{
        Index = $i; Src = $src; Rel = $rel; Obj = $obj
        Size = (Get-Item $src).Length
        Need = $false; Proc = $null; Start = $null; Exit = $null; Seconds = 0.0; Cpu = 0.0
    })
}

Write-Host ("[build_parallel] target={0} mode={1} jobs={2} sources={3} incremental={4}" -f `
    $Target, $Mode, $Jobs, $Sources.Count, $Incremental)
Write-Host ("[build_parallel] out={0}" -f $OutExe)

$swTotal = [Diagnostics.Stopwatch]::StartNew()
$compileSeconds = 0.0
$linkSeconds = 0.0
$cpuSeconds = 0.0
$peakWs = 0L
$exit = 0
$timedOut = $false
$toBuild = [System.Collections.Generic.List[object]]::new()
$compiledCount = 0

if ($Mode -eq 'baseline') {
    $compiledCount = $Sources.Count
    # One g++ invocation mirroring the .bat recipe, for a fair wall-clock baseline.
    $rsp = Join-Path $LogDir 'baseline.rsp'
    $argsAll = @($B.Compile) + @($Sources | ForEach-Object { To-Slash $_ }) +
               @('-o', (To-Slash $OutExe), '-Wl,--start-group') + $B.ConanLibs +
               @('-Wl,--end-group') + $B.TailLibs
    Write-ResponseFile $rsp $argsAll
    Write-Host ("[build_parallel] baseline: one g++ invocation over {0} sources" -f $Sources.Count)
    $p = Start-Process -FilePath $compilerExe -ArgumentList (@($compilerPrefix) + @("@$rsp")) -PassThru -NoNewWindow `
        -RedirectStandardOutput (Join-Path $LogDir 'stdout.log') `
        -RedirectStandardError (Join-Path $LogDir 'stderr.log')
    $lastSample = [Diagnostics.Stopwatch]::StartNew()
    $prevCpu = 0.0
    $linkAt = $null
    while (-not $p.HasExited) {
        Start-Sleep -Milliseconds 500
        try {
            $sum = 0.0
            foreach ($n in @('g++', 'cc1plus', 'ld', 'collect2')) {
                foreach ($q in @(Get-Process -Name $n -ErrorAction SilentlyContinue)) { $sum += $q.CPU }
            }
            $t = $swTotal.Elapsed.TotalSeconds
            if ($lastSample.Elapsed.TotalSeconds -ge 1.0) {
                $dt = $lastSample.Elapsed.TotalSeconds
                if ($sum -ge $prevCpu) { $cpuSeconds += ($sum - $prevCpu) }
                $prevCpu = $sum
                $lastSample.Restart()
            }
            if ($null -eq $linkAt -and @(Get-Process -Name ld -ErrorAction SilentlyContinue).Count -gt 0) { $linkAt = $t }
            $sumWs = 0L
            foreach ($q in @(Get-Process -Name cc1plus -ErrorAction SilentlyContinue)) { $sumWs += $q.WorkingSet64 }
            if ($sumWs -gt $peakWs) { $peakWs = $sumWs }
        } catch {}
        if ($swTotal.Elapsed.TotalMinutes -gt $TimeoutMin) { $timedOut = $true; try { $p.Kill() } catch {} }
    }
    $p.WaitForExit()
    $exit = $p.ExitCode
    $compileSeconds = $swTotal.Elapsed.TotalSeconds
    if ($exit -ne 0) {
        $errLog = Join-Path $LogDir 'stderr.log'
        $tail = @(Get-Content $errLog -Tail 25 -ErrorAction SilentlyContinue)
        Copy-Item $errLog (Join-Path $LogDir 'failure.stderr.txt') -Force -ErrorAction SilentlyContinue
        Write-Host ("[build_parallel] BASELINE FAILED exit={0}; stderr tail:" -f $exit) -ForegroundColor Red
        foreach ($line in $tail) { Write-Host ("  " + $line) }
        $script:baselineStderrTail = $tail
    }
} else {
    # Decide what needs building ($sigBase was computed above, incl. ccache version).
    $toBuild = [System.Collections.Generic.List[object]]::new()
    foreach ($t in $tasks) {
        if (Test-NeedCompile $t $sigBase) {
            $t.Need = $true; $toBuild.Add($t)
            $obj = $t.Obj
            $sig = $sigBase + '|' + $t.Rel
            $dep = $obj + '.d'
            foreach ($f in @($obj, ($obj + '.sig'), $dep)) { if (Test-Path $f) { Remove-Item $f -Force -ErrorAction SilentlyContinue } }
        }
    }
    $skipped = $Sources.Count - $toBuild.Count
    $compiledCount = $toBuild.Count
    Write-Host ("[build_parallel] compile: {0} TUs ({1} up-to-date)" -f $toBuild.Count, $skipped)
    $swCompile = [Diagnostics.Stopwatch]::StartNew()
    $running = [System.Collections.Generic.List[object]]::new()
    $queue = [System.Collections.Generic.Queue[object]]::new()
    # longest source first: minimises makespan on the 4.7 MB transformer_main.cpp
    foreach ($t in @($toBuild | Sort-Object Size -Descending)) { $queue.Enqueue($t) }
    $done = 0
    $lastProgress = [Diagnostics.Stopwatch]::StartNew()
    $lastRam = [Diagnostics.Stopwatch]::StartNew()
    $freeGB = Get-FreeGB
    # BUGFIX: cc1plus does the work; the g++/ccache driver's Process.CPU is ~0,
    # so the old per-task CPU sum reported cpu_avg_cores=0.02 for a 24-job build.
    # Sample the live cc1plus set and accumulate per-PID deltas (the same
    # counter the baseline mode sums), independent of the driver parent.
    $cc1Seen = @{}
    $cc1Cpu = 0.0
    while (($queue.Count -gt 0 -or $running.Count -gt 0) -and -not $timedOut) {
        if ($lastRam.Elapsed.TotalSeconds -ge 3) { $freeGB = Get-FreeGB; $lastRam.Restart() }
        while ($running.Count -lt $Jobs -and $queue.Count -gt 0 -and $freeGB -gt 8 -and -not $timedOut) {
            $t = $queue.Dequeue()
            $rsp = Join-Path $LogDir ("tu{0:D4}.rsp" -f $t.Index)
            $argsTu = @($B.Compile) + @('-c', (To-Slash $t.Src), '-o', (To-Slash $t.Obj),
                                        '-MMD', '-MF', (To-Slash ($t.Obj + '.d')))
            Write-ResponseFile $rsp $argsTu
            $t.Start = [Diagnostics.Stopwatch]::StartNew()
            $t.Proc = Start-Process -FilePath $compilerExe -ArgumentList (@($compilerPrefix) + @("@$rsp")) -PassThru -NoNewWindow `
                -RedirectStandardOutput ($t.Obj + '.out.log') -RedirectStandardError ($t.Obj + '.err.log')
            $running.Add($t)
        }
        Start-Sleep -Milliseconds 100
        try {
            foreach ($q in @(Get-Process -Name cc1plus -ErrorAction SilentlyContinue)) {
                $prev = 0.0
                if ($cc1Seen.ContainsKey($q.Id)) { $prev = [double]$cc1Seen[$q.Id] }
                if ($q.CPU -ge $prev) { $cc1Cpu += ($q.CPU - $prev) } else { $cc1Cpu += $q.CPU }
                $cc1Seen[$q.Id] = $q.CPU
            }
        } catch {}
        $still = [System.Collections.Generic.List[object]]::new()
        foreach ($t in $running) {
            $exited = $false
            try { $exited = $t.Proc.HasExited } catch { $exited = $true }
            if ($exited) {
                $t.Proc.WaitForExit()
                $t.Start.Stop()
                $t.Seconds = $t.Start.Elapsed.TotalSeconds
                # Read the exit code and CPU separately. Two failure modes were seen on
                # 2026-12-08: (a) a short-lived ccache-hit process makes $t.Proc.CPU throw,
                # which the old combined try/catch turned into ExitCode=1; (b) some PS
                # builds return $null from .ExitCode even after WaitForExit, and
                # $null -ne 0 marked every successful TU as failed. Fall back to the
                # object file existing (and no compiler error line) when ExitCode is null.
                $ec = $null
                try { $ec = $t.Proc.ExitCode } catch { $ec = $null }
                if ($null -eq $ec) {
                    $objOk = (Test-Path $t.Obj)
                    $errHasError = $false
                    $errPath = $t.Obj + '.err.log'
                    if (Test-Path $errPath) {
                        try { $errHasError = [bool](Select-String -Path $errPath -Pattern 'error:|fatal error' -Quiet) } catch { $errHasError = $false }
                    }
                    $ec = if ($objOk -and -not $errHasError) { 0 } else { 1 }
                }
                $t.Exit = [int]$ec
                try { $t.Cpu = $t.Proc.CPU } catch { $t.Cpu = 0 }
                Set-Content -Path ($t.Obj + '.sig') -Value ($sigBase + '|' + $t.Rel) -Encoding ascii
                $done++
                if ($t.Cpu -gt 0) { $cpuSeconds += $t.Cpu }
            } else { $still.Add($t) }
        }
        $running = $still
        try {
            $sumWs = 0L
            foreach ($q in @(Get-Process -Name cc1plus -ErrorAction SilentlyContinue)) { $sumWs += $q.WorkingSet64 }
            if ($sumWs -gt $peakWs) { $peakWs = $sumWs }
        } catch {}
        if ($lastProgress.Elapsed.TotalSeconds -ge 5) {
            Write-Host ("[build_parallel]   {0}/{1} done, {2} running, {3}s elapsed" -f `
                $done, $toBuild.Count, $running.Count, [math]::Round($swCompile.Elapsed.TotalSeconds, 1))
            $lastProgress.Restart()
        }
        if ($swCompile.Elapsed.TotalMinutes -gt $TimeoutMin) { $timedOut = $true }
    }
    if ($timedOut) { foreach ($t in $running) { try { $t.Proc.Kill() } catch {} } }
    $swCompile.Stop()
    $compileSeconds = $swCompile.Elapsed.TotalSeconds
    $cpuSeconds += $cc1Cpu

    $failures = @($tasks | Where-Object { $_.Need -and $_.Exit -ne 0 })
    if ($failures.Count -gt 0) {
        $exit = 1
        Write-Host ("[build_parallel] {0} TU compile(s) FAILED" -f $failures.Count) -ForegroundColor Red
        foreach ($f in $failures | Select-Object -First 5) {
            Write-Host ("  {0}" -f $f.Rel)
            Get-Content ($f.Obj + '.err.log') -Tail 4 -ErrorAction SilentlyContinue | ForEach-Object { Write-Host "    $_" }
        }
    } elseif (-not $NoLink) {
        $needLink = (-not (Test-Path $OutExe))
        if (-not $needLink) {
            $exeTime = (Get-Item $OutExe).LastWriteTimeUtc
            if ($toBuild.Count -gt 0) { $needLink = $true }
            else {
                foreach ($t in $tasks) { if ((Get-Item $t.Obj).LastWriteTimeUtc -gt $exeTime) { $needLink = $true; break } }
            }
        }
        if ($needLink) {
            $linkRsp = Join-Path $LogDir 'link.rsp'
            $linkItems = @($tasks | ForEach-Object { To-Slash $_.Obj }) +
                         @('-o', (To-Slash $OutExe), '-Wl,--start-group') + $B.ConanLibs +
                         @('-Wl,--end-group') + $B.TailLibs
            Write-ResponseFile $linkRsp $linkItems
            Write-Host ("[build_parallel] link: {0} objects -> {1}" -f $tasks.Count, $OutExe)
            $swLink = [Diagnostics.Stopwatch]::StartNew()
            $lp = Start-Process -FilePath $GXX -ArgumentList "@$linkRsp" -PassThru -NoNewWindow -Wait `
                -RedirectStandardOutput (Join-Path $LogDir 'link.out.log') `
                -RedirectStandardError (Join-Path $LogDir 'link.err.log')
            $swLink.Stop()
            $linkSeconds = $swLink.Elapsed.TotalSeconds
            if ($lp.ExitCode -ne 0) {
                $exit = 1
                Write-Host '[build_parallel] LINK FAILED' -ForegroundColor Red
                Get-Content (Join-Path $LogDir 'link.err.log') -Tail 15 -ErrorAction SilentlyContinue | ForEach-Object { Write-Host "  $_" }
            }
        } else {
            Write-Host '[build_parallel] link: up-to-date'
        }
    }
    if ($toBuild.Count -gt 0) {
        $toBuild | Sort-Object Seconds -Descending |
            Export-Csv (Join-Path $LogDir 'per_tu_seconds.csv') -NoTypeInformation -Encoding utf8
    }
}

$swTotal.Stop()
if ($timedOut) { $exit = 124 }
$outSize = if (Test-Path $OutExe) { (Get-Item $OutExe).Length } else { 0 }
$outHash = if ($outSize -gt 0) { (Get-FileHash $OutExe -Algorithm SHA256).Hash } else { $null }
$outNormHash = if ($outSize -gt 0) { Get-PeNormalizedHash $OutExe } else { $null }
$avgCores = if ($compileSeconds -gt 0.1) { [math]::Round($cpuSeconds / $compileSeconds, 2) } else { $null }

# ccache counters for this run (delta over the zeroed baseline)
$ccacheResult = $null
if ($UseCcache) {
    $ccacheStatsAfter = $null
    try { $ccacheStatsAfter = (((& $CCACHE --print-stats --format json) -join "`n") | ConvertFrom-Json) } catch {}
    $delta = [ordered]@{}
    if ($ccacheStatsAfter -and $ccacheStatsBase) {
        foreach ($prop in $ccacheStatsAfter.PSObject.Properties) {
            $before = 0
            $bp = $ccacheStatsBase.PSObject.Properties[$prop.Name]
            if ($bp) { $before = [double]$bp.Value }
            $after = [double]$prop.Value
            if (($after - $before) -ne 0 -or $prop.Name -match 'cache_hit|miss|cache_size|files_in_cache') {
                $delta[$prop.Name] = $after - $before
            }
        }
    }
    $hits = 0; if ($delta.Contains('direct_cache_hit')) { $hits += $delta['direct_cache_hit'] }
    if ($delta.Contains('preprocessed_cache_hit')) { $hits += $delta['preprocessed_cache_hit'] }
    $misses = 0; if ($delta.Contains('cache_miss')) { $misses = $delta['cache_miss'] }
    $calls = $hits + $misses
    $ccacheResult = [ordered]@{
        enabled          = $true
        exe              = $ccacheInfo.exe
        version          = $ccacheInfo.version
        dir              = $ccacheInfo.dir
        bucket           = $ccacheInfo.bucket
        maxsize          = $ccacheInfo.maxsize
        hits             = $hits
        misses           = $misses
        callable         = $calls
        hit_rate         = if ($calls -gt 0) { [math]::Round($hits / $calls, 4) } else { $null }
        stats_delta      = $delta
    }
    Write-Host ("[build_parallel] ccache hits={0} misses={1} rate={2}" -f $hits, $misses, $ccacheResult.hit_rate)
}

$summary = [ordered]@{
    target              = $Target
    mode                = $Mode
    jobs                = if ($Mode -eq 'parallel') { $Jobs } else { 1 }
    sources             = $Sources.Count
    compiled            = $compiledCount
    up_to_date          = $Sources.Count - $compiledCount
    wall_seconds        = [math]::Round($swTotal.Elapsed.TotalSeconds, 1)
    compile_seconds     = [math]::Round($compileSeconds, 1)
    link_seconds        = [math]::Round($linkSeconds, 1)
    cpu_seconds         = [math]::Round($cpuSeconds, 1)
    cpu_avg_cores       = $avgCores
    peak_ws_gb          = [math]::Round($peakWs / 1GB, 2)
    exit                = $exit
    timed_out           = $timedOut
    out_exe             = $OutExe
    out_size            = $outSize
    out_sha256          = $outHash
    out_normalized_sha256 = $outNormHash
    ccache              = $ccacheResult
    baseline_stderr_tail = if ($script:baselineStderrTail) { @($script:baselineStderrTail) } else { $null }
    log_dir             = $LogDir
    generated_at        = (Get-Date).ToString('o')
}
$summaryPath = Join-Path $OutDir ("{0}.{1}.summary.json" -f $Target, $Mode)
$summary | ConvertTo-Json | Set-Content $summaryPath -Encoding utf8

if ($exit -eq 0 -and $InstallTo -and -not $NoLink) {
    $installPath = Join-Root $InstallTo
    $installDir = Split-Path -Parent $installPath
    if ($installDir) { New-Item -ItemType Directory -Force $installDir | Out-Null }
    Copy-Item $OutExe $installPath -Force
    Write-Host ("[build_parallel] installed -> {0}" -f $installPath)
}

Write-Host ("[build_parallel] RESULT target={0} mode={1} wall={2}s compile={3}s link={4}s avg_cores={5} peakWS={6}GB exit={7}" -f `
    $Target, $Mode, $summary.wall_seconds, $summary.compile_seconds, $summary.link_seconds,
    $summary.cpu_avg_cores, $summary.peak_ws_gb, $exit)
Write-Host ("[build_parallel] summary: {0}" -f $summaryPath)
exit $exit

