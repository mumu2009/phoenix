# Pull back exactly one host llama if it died. Never /health. Never double slot.
param()
$ErrorActionPreference = 'Stop'
$Phoenix = Split-Path -Parent $PSScriptRoot
$bin = Join-Path $Phoenix 'outsides\llamacpp\build-gcc\bin\llama-server.exe'
$gguf = Join-Path $Phoenix 'GGUF_models\blobs\sha256-667b0c1932bc6ffc593ed1d03f895bf2dc8dc6df21db3042284a6f4416b06a29'
$store = Join-Path $Phoenix 'runtime_store'
if (Get-Process -Name llama-server -ErrorAction SilentlyContinue) {
  Write-Host 'llama already running; refuse second instance'
  exit 0
}
if (Get-NetTCPConnection -LocalPort 8082 -State Listen -ErrorAction SilentlyContinue) {
  Write-Host '8082 already listening; refuse second instance'
  exit 0
}
$stamp = Get-Date -Format 'yyyyMMddHHmmss'
$p = Start-Process -FilePath $bin -ArgumentList @(
  '-m', $gguf, '--port', '8082', '--host', '127.0.0.1', '--ctx-size', '4096', '--parallel', '1'
) -RedirectStandardOutput (Join-Path $store "host_llama_retest_$stamp.out.log") `
  -RedirectStandardError (Join-Path $store "host_llama_retest_$stamp.err.log") `
  -PassThru -WindowStyle Hidden
$deadline = (Get-Date).AddSeconds(90)
while ((Get-Date) -lt $deadline) {
  if (Get-NetTCPConnection -LocalPort 8082 -State Listen -ErrorAction SilentlyContinue) {
    Write-Host ("revived llama pid={0}" -f $p.Id)
    exit 0
  }
  Start-Sleep -Seconds 2
}
throw 'revived llama but :8082 never listened'
