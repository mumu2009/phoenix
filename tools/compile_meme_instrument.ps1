$ErrorActionPreference = 'Stop'
$Phoenix = Split-Path -Parent $PSScriptRoot
$gxx = Get-Command g++.exe -ErrorAction SilentlyContinue
if (-not $gxx) { throw 'g++ not on PATH' }
$inc = @(
  (Join-Path $Phoenix '.'),
  (Join-Path $Phoenix 'build\conan_home\p\nlohm1bed1ddc0a2fa\p\include')
)
$args = @('-std=c++17', '-O2', '-DHAVE_NLOHMANN_JSON=1')
foreach ($i in $inc) { $args += @('-I', $i) }
$args += @(
  (Join-Path $Phoenix 'tools\meme_barrier_instrument.cpp'),
  (Join-Path $Phoenix 'memetic_existence.cpp'),
  (Join-Path $Phoenix 'graph_diffusion_summarizer.cpp'),
  (Join-Path $Phoenix 'addons\ThePlugInForSecurity\security_core.cpp'),
  (Join-Path $Phoenix 'addons\ThePlugInForSecurity\meme_tensor.cpp'),
  '-o', (Join-Path $Phoenix 'build\meme_barrier_instrument.exe')
)
Write-Host ($args -join ' ')
& g++.exe @args
if ($LASTEXITCODE -ne 0) { throw "g++ exit $LASTEXITCODE" }
Write-Host "ok $($Phoenix)\build\meme_barrier_instrument.exe"
