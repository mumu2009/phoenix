# Host probe: supervisor policy, shm fallback, mlock degrade. PowerShell only.
$ErrorActionPreference = "Stop"
$phoenix = Split-Path -Parent $PSScriptRoot
Set-Location $phoenix

$py = Get-Command python -ErrorAction SilentlyContinue
if (-not $py) { $py = Get-Command python3 -ErrorAction SilentlyContinue }
if (-not $py) { throw "python not found" }

Write-Host "[runtime_opt] supervisor policy"
& $py.Source (Join-Path $phoenix "tools\test_phoenix_supervisor_policy.py")
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host "[runtime_opt] overlay python"
& $py.Source (Join-Path $phoenix "tools\test_runtime_opt_overlay.py")
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

$gxx = Get-Command g++ -ErrorAction SilentlyContinue
if (-not $gxx) {
  if (Test-Path "D:\Scoop\apps\gcc\current\bin\g++.exe") {
    $env:PATH = "D:\Scoop\apps\gcc\current\bin;" + $env:PATH
    $gxx = Get-Command g++ -ErrorAction SilentlyContinue
  }
}

if ($gxx) {
  Write-Host "[runtime_opt] compile C++ probe"
  $out = Join-Path $phoenix "build\runtime_opt_probe.exe"
  $build = Join-Path $phoenix "build"
  if (-not (Test-Path $build)) { New-Item -ItemType Directory -Path $build | Out-Null }
  $nlohmannInc = $null
  foreach ($cand in @(
      (Join-Path $phoenix "build\include"),
      (Join-Path $phoenix "build")
    )) {
    if (Test-Path (Join-Path $cand "nlohmann\json.hpp")) { $nlohmannInc = $cand; break }
  }
  $inc = @("-I$phoenix")
  if ($nlohmannInc) { $inc += "-I$nlohmannInc" }
  if (Test-Path (Join-Path $phoenix "build\conan_cflags_gtest.txt")) {
    $cflags = Get-Content (Join-Path $phoenix "build\conan_cflags_gtest.txt") -Raw
    $inc += $cflags.Split(" ", [System.StringSplitOptions]::RemoveEmptyEntries)
  }
  $src = Join-Path $phoenix "tools\runtime_opt_probe.cpp"
  & $gxx.Source -std=c++20 -o $out @inc $src
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
  & $out
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
} else {
  Write-Host "[runtime_opt] skip C++ probe (g++ missing)"
}

Write-Host "runtime_opt overlay probe OK"
exit 0
