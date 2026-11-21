# run_gateway_iso.ps1 - end-to-end proof that a REAL gateway payload with
# io.matrix.unitPosition="tip" is honoured by the rebuilt units2 server.
#
# Uses the already-built A1 sidecar gateway binary (build/tmp/a1_build/phoenix_a1.exe);
# that binary already sends unit_position from io.matrix.unitPosition (A1 plumbing).
# It is NOT the production gateway and is started on an isolated port only.
#
# Evidence expected:
#   gateway stderr : [io-matrix] unit-soft sent=8 ... placement=tip
#                    [io-matrix] delivery sent=8 used=8 ...
#   server  stderr : [phx] unit_position=tip units=8 tip_repeated=1
#
# Does not touch :5096 / :8082 / :8093 / :8100.
param(
  [int]$Port = 5118,
  [string]$ServerUrl = 'http://127.0.0.1:8103',
  [int]$Minutes = 4,
  [string]$Profile = 'a1_units_gate',
  [string]$ServerErrLog = 'E:\079\v6.0Alixander\phoenix\build\tmp\append_tip_impl\llama8103.err.log'
)
$ErrorActionPreference = 'Continue'
$root = 'E:\079\v6.0Alixander\phoenix'
$iso = Join-Path $root 'build\tmp\append_tip_iso'
$srcExe = Join-Path $root 'build\tmp\a1_build\phoenix_a1.exe'
$exe = Join-Path $iso 'phoenix_tip.exe'
$outLog = Join-Path $iso 'gateway.out.log'
$errLog = Join-Path $iso 'gateway.err.log'
if (-not (Test-Path $srcExe)) { Write-Host "MISSING sidecar $srcExe"; exit 2 }
foreach ($sub in @('lmdb', 'snapshots', 'uploads', 'runtime_store')) {
  $pth = Join-Path $iso $sub
  if (Test-Path $pth) { Get-ChildItem $pth -Force -ErrorAction SilentlyContinue | Remove-Item -Recurse -Force -ErrorAction SilentlyContinue }
}
New-Item -ItemType Directory -Force -Path $iso, (Join-Path $iso 'runtime_store'), (Join-Path $iso 'lmdb'), (Join-Path $iso 'snapshots'), (Join-Path $iso 'runtime_store\matrices') | Out-Null
Copy-Item $srcExe $exe -Force
Copy-Item (Join-Path $root 'build\tmp\a1_iso\runtime_store\matrices\a1seed-media64.f32') (Join-Path $iso 'runtime_store\matrices') -Force
Copy-Item (Join-Path $root 'build\tmp\a1_iso\runtime_store\matrices\a1seed-media64.json') (Join-Path $iso 'runtime_store\matrices') -Force
Remove-Item $errLog, $outLog -ErrorAction SilentlyContinue

$env:CONTROLLER_PORT = "$Port"
$env:AI_GATEWAY_HOST = '127.0.0.1'
$env:AI_RESEARCH_PROFILE = $Profile
$env:AI_BASE_DIR = (Join-Path $iso 'runtime_store')
$env:AI_DB_PATH = (Join-Path $iso 'ai_store.sqlite')
$env:LMDB_DIR = (Join-Path $iso 'lmdb')
$env:AI_SNAPSHOT_DIR = (Join-Path $iso 'snapshots')
$env:AI_EXPORT_DIR = (Join-Path $iso 'runtime_store')
$env:AI_ROBOTS_AUTOLOAD = 'false'
$env:AI_ROBOTS_LIMIT = '0'
$env:AI_GNN_BOOTSTRAP = 'false'
$env:AI_TRANSFORMER_BOOTSTRAP = 'false'
$env:AI_FRONTEND_ENABLED = 'false'
$env:AI_HTTP_LOG = 'true'
$env:AI_LLAMACPP_BASE_URL = $ServerUrl
$env:AI_TINYLLAMA_BASE_URL = $ServerUrl
$env:AI_LLAMACPP_TIMEOUT_MS = '600000'
$env:AI_SPLIT_WHEN_UNITS = '1'
$env:AI_IO_DECOMP_ENABLED = '1'
$env:AI_IO_DECOMP_SEND128 = '0'
$env:AI_IO_MEME_PRODUCER_ENABLED = '1'
$env:AI_IO_MATRIX_ENABLED = '1'
$env:AI_IO_MATRIX_REQUIRE_DELIVERY = '1'
$env:AI_IO_MATRIX_SOFT_POSITIONS = '8'
$env:AI_IO_MATRIX_POOL_MODE = 'gist'
$env:AI_IO_MATRIX_ROW_NORM_TARGET = '0.55'
$env:AI_IO_MATRIX_DEDUP_COS = '0.99'
$env:AI_IO_MATRIX_UNIT_POSITION = 'tip'
$env:AI_SLOT_CTX_TOKENS = '2048'
$env:AI_LLAMA_EMB_DIM = '4096'
$env:AI_IO_DECOMP_SOFT_POSITIONS = '16'
$env:PATH = "$root;C:\msys64\mingw64\bin;" + $env:PATH

$p = Start-Process -FilePath $exe -WorkingDirectory $iso -PassThru -WindowStyle Hidden -RedirectStandardOutput $outLog -RedirectStandardError $errLog
Write-Host "isolated gateway pid=$($p.Id) port=$Port server=$ServerUrl"
$base = "http://127.0.0.1:$Port"
$headers = @{ Authorization = 'Bearer local-verify' }
function Invoke-Gw([string]$Method, [string]$Path, $Body) {
  $req = @{ Method = $Method; Uri = "$base$Path"; Headers = $headers; TimeoutSec = 60 }
  if ($null -ne $Body) { $req['ContentType'] = 'application/json'; $req['Body'] = ($Body | ConvertTo-Json -Compress -Depth 8) }
  try { return Invoke-RestMethod @req }
  catch {
    $req.Remove('Headers')
    try { return Invoke-RestMethod @req } catch { Write-Host "GW $Method $Path failed: $($_.Exception.Message)"; return $null }
  }
}
$healthy = $false
for ($i = 0; $i -lt 90; $i++) {
  if ($p.HasExited) { break }
  if ($null -ne (Invoke-Gw 'GET' '/api/health' $null)) { $healthy = $true; break }
  Start-Sleep 2
}
if (-not $healthy) {
  Write-Host 'ISOLATED GATEWAY FAILED TO START'
  Get-Content $errLog -Tail 30 -ErrorAction SilentlyContinue
  if (-not $p.HasExited) { Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue }
  exit 1
}
Write-Host 'health ok'
$assignResp = Invoke-Gw 'POST' '/api/mission/assign' @{ goal = 'State the capital of France in one word.' }
Write-Host ("assign resp: " + ($assignResp | ConvertTo-Json -Compress -Depth 4))
Start-Sleep 2
$status = Invoke-Gw 'GET' '/api/mission/status' $null
$mid = $null
if ($null -ne $status) {
  if ($status.result.PSObject.Properties.Name -contains 'defaultMissionId') { $mid = $status.result.defaultMissionId }
  elseif ($status.result.PSObject.Properties.Name -contains 'missions' -and @($status.result.missions).Count -gt 0) { $mid = @($status.result.missions)[0].id }
}
if ($mid) {
  $ws = Join-Path $iso "runtime_store\mission_workspace\$mid"
  New-Item -ItemType Directory -Force -Path $ws | Out-Null
  @{ images = @(@{ file = 'a1_seed_hidden.f32'; concept = 'seeded 4096-d hidden rows'; matrixKey = 'a1seed-media64'; matrixStatus = 'ready'; matrixRows = 64; matrixDim = 4096 }) } |
    ConvertTo-Json -Depth 8 | Set-Content (Join-Path $ws 'attachments.json') -Encoding utf8
  Write-Host "media attached mission=$mid"
} else { Write-Host 'WARN mission id not found' }

$serverStart = 0
if (Test-Path $ServerErrLog) { $serverStart = (Get-Item $ServerErrLog).Length }
$deadline = (Get-Date).AddMinutes($Minutes)
$found = $null
while ((Get-Date) -lt $deadline) {
  Start-Sleep 5
  if ($p.HasExited) { break }
  $srv = ''
  if (Test-Path $ServerErrLog) {
    $fs = [System.IO.File]::Open($ServerErrLog, 'Open', 'Read', 'ReadWrite')
    try {
      $fs.Seek($serverStart, 'Begin') | Out-Null
      $sr = New-Object System.IO.StreamReader($fs)
      $srv = $sr.ReadToEnd()
    } finally { $fs.Dispose() }
  }
  $m = [regex]::Match($srv, '\[phx\] unit_position=tip units=8 tip_repeated=1')
  if ($m.Success) { $found = $m.Value; break }
}
$gwTail = Get-Content $errLog -Tail 400 -ErrorAction SilentlyContinue
$delivery = @($gwTail | Select-String -Pattern '\[io-matrix\] unit-soft sent=|\[io-matrix\] delivery sent=|\[io-decomp\] unit_soft_positions=' | ForEach-Object { $_.Line })
Write-Host '--- gateway placement lines ---'
$delivery | Select-Object -Last 12 | ForEach-Object { Write-Host $_ }
Write-Host "--- server native tip proof: $found"
if (-not $p.HasExited) { Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue }
if ($found) { exit 0 } else { exit 1 }
