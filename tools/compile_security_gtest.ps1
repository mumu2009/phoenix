# Recompile gtest_runner with existing Conan flags. PowerShell only.
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
$env:PATH = 'D:\Scoop\apps\gcc\current\bin;' + $env:PATH
if (-not (Test-Path -LiteralPath 'build\tmp')) {
    New-Item -ItemType Directory -Path 'build\tmp' | Out-Null
}
$env:TMP = (Resolve-Path 'build\tmp').Path
$env:TEMP = $env:TMP
$gxx = (Get-Command g++).Source
$cflags = Get-Content -LiteralPath 'build\conan_cflags_gtest.txt' -Raw
$libs = Get-Content -LiteralPath 'build\conan_libs_gtest.txt' -Raw
$srcFile = 'build\gtest_all_sources.txt'
if (-not (Test-Path -LiteralPath $srcFile)) {
    throw "missing $srcFile; generate it from a prior gtest compile"
}
$pyInc = 'Python314\include'
$pyLib = 'Python314\libs'
$args = @(
    '-o', 'gtest_runner.exe',
    '-std=c++20',
    '-Wa,-mbig-obj',
    '-DAI_EXTERNAL_BACKEND_COMPAT=1',
    '-DAI_EXTERNAL_LEARNER_BRIDGE=1',
    '-DHAVE_SQLITE',
    '-DPHOENIX_EDGE_IMAGE_ENABLED=1',
    '-DPHOENIX_EDGE_SPEECH_ENABLED=1'
)
$args += ($cflags.Trim() -split '\s+' | Where-Object { $_ })
$args += @(
    '-I' + (Get-Location).Path,
    '-I' + ((Get-Location).Path + '\poppler-25.12.0\Library\include'),
    '-I' + ((Get-Location).Path + '\' + $pyInc),
    '-I' + ((Get-Location).Path + '\outsides\llamacpp\include'),
    '-I' + ((Get-Location).Path + '\tests\gtest'),
    '-I' + ((Get-Location).Path + '\test\gtest'),
    '@' + $srcFile,
    '-Wl,--start-group'
)
$args += ($libs.Trim() -split '\s+' | Where-Object { $_ })
$args += @(
    '-Wl,--end-group',
    ((Get-Location).Path + '\poppler-25.12.0\Library\lib\poppler-cpp.lib'),
    ((Get-Location).Path + '\poppler-25.12.0\Library\lib\poppler.lib'),
    '-L' + ((Get-Location).Path + '\' + $pyLib),
    '-lpython314',
    '-lws2_32',
    '-O0',
    '-g'
)
Write-Host ("g++ " + $gxx)
& $gxx @args
if ($LASTEXITCODE -ne 0) { throw "g++ failed: $LASTEXITCODE" }
Write-Host 'gtest_runner.exe rebuilt'
