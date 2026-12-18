# build_isolated_exe.ps1 - build a TEST-ONLY phoenix_main clone for the v10.1
# Finding B verification.
#
# Why not compile.bat: compile.bat runs `taskkill /IM phoenix_main.exe /F` (and
# kills llama-server) and writes phoenix_main.exe, i.e. it would stop the
# production processes (gateway pid 23536 / frontend pid 12788).  This script
# never touches running processes and writes only under build/tmp/proxyfix_build.
#
# Usage (parallel per-TU build + link, ~10-25 min on this box):
#   pwsh -NoProfile -File build_isolated_exe.ps1 [-Jobs 12] [-Only main.cpp,frontend_server.cpp]
#
# Output: build/tmp/proxyfix_build/phoenix_proxyfix.exe (+ build.log)
param(
    [int]$Jobs = 12,
    [string[]]$Only = @(),
    [switch]$CompileOnly
)
$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..\..\..')).Path
$outDir = Join-Path $repo 'build\tmp\proxyfix_build'
$objDir = Join-Path $outDir 'obj'
New-Item -ItemType Directory -Force $objDir | Out-Null
$log = Join-Path $outDir 'build.log'
$exe = Join-Path $outDir 'phoenix_proxyfix.exe'

$cflagsFile = Join-Path $repo 'build\conan_cflags_582514529.txt'
$libsFile = Join-Path $repo 'build\conan_libs_3081218535.txt'
if (-not (Test-Path $cflagsFile)) { throw "missing $cflagsFile" }
if (-not (Test-Path $libsFile)) { throw "missing $libsFile" }
$conanCflags = (Get-Content $cflagsFile -Raw).Trim() -split '\s+'
$conanLibs = (Get-Content $libsFile -Raw).Trim()

$gxx = 'C:\msys64\mingw64\bin\g++.exe'
$outsidesCflags = @(
    '-I' + (Join-Path $repo 'outsides\llamacpp\include'),
    '-I' + (Join-Path $repo 'outsides\llamacpp\ggml\include'),
    '-I' + (Join-Path $repo 'outsides\llamacpp\ggml\src'),
    '-I' + (Join-Path $repo 'outsides\BitNet\include'),
    '-I' + (Join-Path $repo 'outsides\BitNet\src')
)
$compileFlags = @(
    '-c', '-std=c++20', '-O0', '-g0', '-Wa,-mbig-obj',
    '-DAI_EXTERNAL_BACKEND_COMPAT=1', '-DAI_EXTERNAL_LEARNER_BRIDGE=1',
    '-DHAVE_SQLITE', '-DPHOENIX_EDGE_IMAGE_ENABLED=1', '-DPHOENIX_EDGE_SPEECH_ENABLED=1',
    '-DAI_OUTSIDES_LINK_MODE="headers-only"',
    '-I' + $repo,
    '-I' + (Join-Path $repo 'poppler-25.12.0\Library\include'),
    '-I' + (Join-Path $repo 'Python314\include')
) + $conanCflags + $outsidesCflags

$sources = New-Object System.Collections.Generic.List[string]
$sources.Add((Join-Path $repo 'main.cpp'))
foreach ($line in Get-Content (Join-Path $repo 'build\compile_sources.txt')) {
    $rel = $line.Trim()
    if ([string]::IsNullOrWhiteSpace($rel)) { continue }
    $sources.Add((Join-Path $repo ($rel -replace '/', '\')))
}
if ($Only.Count -gt 0) {
    $wanted = @{}
    foreach ($entry in $Only) {
        foreach ($piece in ($entry -split ',')) {
            if (-not [string]::IsNullOrWhiteSpace($piece)) {
                $wanted[$piece.Trim().ToLowerInvariant()] = $true
            }
        }
    }
    $filtered = New-Object System.Collections.Generic.List[string]
    foreach ($s in $sources) {
        $name = Split-Path $s -Leaf
        if ($wanted.ContainsKey($name.ToLowerInvariant()) -or $wanted.ContainsKey((Split-Path $s -Parent | Split-Path -Leaf).ToLowerInvariant())) {
            $filtered.Add($s)
        }
    }
    $sources = $filtered
}

function Get-ObjPath([string]$src) {
    $rel = $src.Substring($repo.Length).TrimStart('\')
    $flat = ($rel -replace '[\\/]', '_')
    return (Join-Path $objDir ($flat + '.o'))
}

Add-Content -Path $log -Value ("=== build start {0} jobs={1} sources={2}" -f (Get-Date -Format o), $Jobs, $sources.Count) -Encoding utf8
$failures = New-Object System.Collections.Generic.List[string]
$sw = [System.Diagnostics.Stopwatch]::StartNew()

$sources | ForEach-Object -Parallel {
    $src = $_
    $gxx = $using:gxx
    $flags = $using:compileFlags
    $repo = $using:repo
    $objDir = $using:objDir
    $rel = $src.Substring($repo.Length).TrimStart('\')
    $flat = ($rel -replace '[\\/]', '_')
    $obj = Join-Path $objDir ($flat + '.o')
    if ((Test-Path $obj) -and ((Get-Item $obj).LastWriteTimeUtc -gt (Get-Item $src).LastWriteTimeUtc)) {
        return "cached $src"
    }
    $argList = @($flags) + @($src, '-o', $obj)
    & $gxx @argList 1> ($obj + '.out') 2> ($obj + '.err')
    if ($LASTEXITCODE -ne 0) {
        $tail = (Get-Content ($obj + '.err') -Tail 40 -ErrorAction SilentlyContinue) -join "`n"
        return "FAIL $src`n$tail"
    }
    return "ok $src"
} -ThrottleLimit $Jobs | ForEach-Object {
    if ($_ -like 'FAIL*') { $failures.Add($_); Add-Content -Path $log -Value $_ -Encoding utf8 }
    elseif ($_ -like 'ok*') { Add-Content -Path $log -Value $_ -Encoding utf8 }
}
$sw.Stop()
Add-Content -Path $log -Value ("=== compile done {0:N1}s failures={1}" -f $sw.Elapsed.TotalSeconds, $failures.Count) -Encoding utf8
if ($failures.Count -gt 0) {
    $failures | ForEach-Object { Write-Output $_ }
    exit 1
}
Write-Output ("compile-only: {0} sources ok" -f $sources.Count)
if ($CompileOnly) { exit 0 }
$objs = $sources | ForEach-Object { Get-ObjPath $_ }
Add-Content -Path $log -Value ("=== link {0} objects" -f $objs.Count) -Encoding utf8
$linkArgs = @('-o', $exe, '-std=c++20', '-Wa,-mbig-obj', '-O0', '-Wl,--no-keep-memory')
$linkArgs += $objs
$linkArgs += @('-Wl,--start-group')
$linkArgs += ($conanLibs -split '\s+' | Where-Object { $_ -ne '' })
$linkArgs += @('-Wl,--end-group')
$linkArgs += @(
    (Join-Path $repo 'poppler-25.12.0\Library\lib\poppler-cpp.lib'),
    (Join-Path $repo 'poppler-25.12.0\Library\lib\poppler.lib'),
    '-L' + (Join-Path $repo 'Python314\libs'), '-lpython314', '-lws2_32',
    '-Wl,--wrap,__emutls_get_address'
)
& $gxx @linkArgs 1> (Join-Path $outDir 'link.out') 2> (Join-Path $outDir 'link.err')
$linkExit = $LASTEXITCODE
Add-Content -Path $log -Value ("=== link exit={0}" -f $linkExit) -Encoding utf8
if ($linkExit -ne 0) {
    Get-Content (Join-Path $outDir 'link.err') -Tail 60
    exit 1
}
if (-not (Test-Path $exe)) { throw "link reported success but $exe is missing" }
Add-Content -Path $log -Value ("=== exe {0} size={1}" -f $exe, (Get-Item $exe).Length) -Encoding utf8
Write-Output ("OK {0} size={1}" -f $exe, (Get-Item $exe).Length)
