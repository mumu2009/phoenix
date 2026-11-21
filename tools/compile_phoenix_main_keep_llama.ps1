# Compile phoenix_main without stopping or relinking llama-server.
# Requires llama already listening on TCP 8082. Kills phoenix_main only.
$ErrorActionPreference = "Stop"
Set-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)

$listen = netstat -ano | Select-String -Pattern "127\.0\.0\.1:8082\s+.*LISTENING|0\.0\.0\.0:8082\s+.*LISTENING|\[::\]:8082\s+.*LISTENING"
if (-not $listen) {
  Write-Error "llama is not listening on port 8082; refusing to compile"
  exit 1
}
Write-Host "[INFO] llama listen:" ($listen | Select-Object -First 3 | Out-String)

$exe = Join-Path (Get-Location) "phoenix_main.exe"
$before = $null
if (Test-Path -LiteralPath $exe) {
  $before = (Get-Item -LiteralPath $exe).LastWriteTimeUtc
  Write-Host "[INFO] phoenix_main.exe before: $before"
}

$env:PHOENIX_KEEP_LLAMA = "1"
& cmd.exe /c "compile.bat"
$code = $LASTEXITCODE

$after = $null
if (Test-Path -LiteralPath $exe) {
  $after = (Get-Item -LiteralPath $exe).LastWriteTimeUtc
  $len = (Get-Item -LiteralPath $exe).Length
  Write-Host "[INFO] phoenix_main.exe after: $after size=$len exit=$code"
}
if ($null -eq $after) {
  Write-Error "phoenix_main.exe was not produced (compile.bat exit $code)"
  exit 1
}
if ($null -ne $before -and $after -le $before) {
  Write-Error "phoenix_main.exe was not relinked (compile.bat exit $code)"
  exit 1
}
exit $code
