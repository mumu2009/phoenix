#!/usr/bin/env pwsh
# Build the focused hot-reload MVP artifacts without touching compile.bat
# (compile.bat taskkills every phoenix_main.exe on the machine, which would
# disturb the running production gateway).
#
# Outputs:
#   build/hot_reload_probe.exe   process-level watcher proof harness
#   build/hot_reload_gtest.exe   unit tests for the reload core + C21 hook
#
# Requires the same MSYS2 g++ + Conan-cached nlohmann_json / gtest that the
# main project already uses.

$ErrorActionPreference = "Stop"
$root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path

$gxx = (Get-Command g++ -ErrorAction SilentlyContinue).Source
if (-not $gxx -and (Test-Path "C:\msys64\mingw64\bin\g++.exe")) {
  $gxx = "C:\msys64\mingw64\bin\g++.exe"
}
if (-not $gxx) { Write-Error "g++ not found"; exit 1 }

function Find-First($pathPattern) {
  $hit = Get-ChildItem -Path $pathPattern -ErrorAction SilentlyContinue |
    Select-Object -First 1
  if (-not $hit) { throw "missing build dependency: $pathPattern" }
  return $hit
}

$jsonHeader = Find-First (Join-Path $root "build\conan_home\p\nlohm*\p\include\nlohmann\json.hpp")
$gtestHeader = Find-First (Join-Path $root "build\conan_home\p\b\gtest*\p\include\gtest\gtest.h")
$gtestMain = Find-First (Join-Path $root "build\conan_home\p\b\gtest*\p\lib\libgtest_main.a")
$gtestLib = Find-First (Join-Path $root "build\conan_home\p\b\gtest*\p\lib\libgtest.a")

$jsonInc = Split-Path -Parent (Split-Path -Parent $jsonHeader.FullName)
$gtestInc = Split-Path -Parent (Split-Path -Parent $gtestHeader.FullName)
$env:Path = (Split-Path -Parent $gxx) + ";" + $env:Path
New-Item -ItemType Directory -Force -Path (Join-Path $root "build") | Out-Null

Write-Host "[hot-reload-mvp] compiling probe"
& $gxx -std=c++20 -O2 -pthread -I"$root" -I"$jsonInc" `
  (Join-Path $root "tools\hot_reload_probe.cpp") `
  (Join-Path $root "meme_lineage_host_hook.cpp") `
  -o (Join-Path $root "build\hot_reload_probe.exe")
if ($LASTEXITCODE -ne 0) { Write-Host "[hot-reload-mvp] probe build FAILED"; exit $LASTEXITCODE }

Write-Host "[hot-reload-mvp] compiling gtest"
& $gxx -std=c++20 -O2 -pthread -I"$root" -I"$jsonInc" -I"$gtestInc" `
  (Join-Path $root "tests\gtest\unit\runtime\test_config_hot_reload.cpp") `
  (Join-Path $root "meme_lineage_host_hook.cpp") `
  $gtestMain.FullName $gtestLib.FullName `
  -o (Join-Path $root "build\hot_reload_gtest.exe")
if ($LASTEXITCODE -ne 0) { Write-Host "[hot-reload-mvp] gtest build FAILED"; exit $LASTEXITCODE }

Write-Host "[hot-reload-mvp] build OK"
