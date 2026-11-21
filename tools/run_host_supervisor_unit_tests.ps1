# Host-only unit tests for runtime_supervisor (do not run on RDK).
$ErrorActionPreference = "Stop"
$phoenix = Split-Path -Parent $PSScriptRoot
Set-Location $phoenix

$py = Get-Command python -ErrorAction SilentlyContinue
if (-not $py) { $py = Get-Command python3 -ErrorAction SilentlyContinue }
if ($py) {
  & $py.Source (Join-Path $phoenix "tools\test_phoenix_supervisor_policy.py")
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
  & $py.Source (Join-Path $phoenix "tools\test_runtime_opt_overlay.py")
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

$gxx = Get-Command g++ -ErrorAction SilentlyContinue
if (-not $gxx) {
  if (Test-Path "D:\Scoop\apps\gcc\current\bin\g++.exe") {
    $env:PATH = "D:\Scoop\apps\gcc\current\bin;" + $env:PATH
  }
}
$gxx = (Get-Command g++).Source
$nlohmann = Join-Path $phoenix "build"
$inc = @("-I$phoenix")
if (Test-Path (Join-Path $phoenix "build\conan_cflags_gtest.txt")) {
  $cflags = Get-Content (Join-Path $phoenix "build\conan_cflags_gtest.txt") -Raw
  $inc += $cflags.Split(" ", [System.StringSplitOptions]::RemoveEmptyEntries)
}

$out = Join-Path $phoenix "build\test_runtime_supervisor.exe"
$src = Join-Path $phoenix "tests\gtest\unit\runtime_supervisor\test_runtime_supervisor.cpp"
# This TU only needs gtest + nlohmann. The full conan line exceeds the
# Windows command limit and drops the gtest include.
$gtestInc = Join-Path $phoenix "build\conan_home\p\b\gtesta603b40da79d1\p\include"
$jsonInc = Join-Path $phoenix "build\conan_home\p\nlohm1bed1ddc0a2fa\p\include"
$gtestLib = Join-Path $phoenix "build\conan_home\p\b\gtesta603b40da79d1\p\lib\libgtest.a"
$gtestMain = Join-Path $phoenix "build\conan_home\p\b\gtesta603b40da79d1\p\lib\libgtest_main.a"
if (-not (Test-Path $gtestInc)) { Write-Error "missing gtest headers at $gtestInc" }
if (-not (Test-Path $gtestLib)) { Write-Error "missing $gtestLib" }
& $gxx -std=c++20 "-I$phoenix" "-I$gtestInc" "-I$jsonInc" -pthread -o $out $src $gtestMain $gtestLib
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $out --gtest_filter=RuntimeSupervisor*
exit $LASTEXITCODE
