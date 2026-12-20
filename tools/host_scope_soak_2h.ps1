# Host 2h isolation soak retest: 1h mission + complete + 1h ask. Keep llama. New mission id.
param(
  [double]$MissionMinutes = 60,
  [double]$AskMinutes = 60,
  [switch]$RestartGateway
)
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$Phoenix = Split-Path -Parent $PSScriptRoot
Set-Location $Phoenix
$Exe = Join-Path $Phoenix 'phoenix_main.exe'
$Store = Join-Path $Phoenix 'runtime_store'
$Model = Join-Path $Phoenix 'GGUF_models\blobs\sha256-667b0c1932bc6ffc593ed1d03f895bf2dc8dc6df21db3042284a6f4416b06a29'
$GwLog = Join-Path $Store 'host_scope_soak_retest_gateway.out.log'
$GwErr = Join-Path $Store 'host_scope_soak_retest_gateway.err.log'
$FeLog = Join-Path $Store 'host_scope_soak_retest_frontend.out.log'
$FeErr = Join-Path $Store 'host_scope_soak_retest_frontend.err.log'
$Report = Join-Path $Store 'host_scope_soak_2h_retest4.json'
$Token = 'local-dev'
# Prefer this script's own gateway log (the gateway we start or reuse writes here).
# Fall back to the legacy eng_fix log only if ours does not exist yet.
$GwLogForSoak = $GwLog

if (-not (Test-Path -LiteralPath $Exe)) { throw "missing $Exe" }
if (-not (Get-Process -Name llama-server -ErrorAction SilentlyContinue)) {
  throw 'llama-server is not running; do not start a second one'
}
$listen = Get-NetTCPConnection -LocalPort 8082 -State Listen -ErrorAction SilentlyContinue
if (-not $listen) { throw 'nothing listening on 8082; refuse' }

$gwUp = [bool](Get-NetTCPConnection -LocalPort 5080 -State Listen -ErrorAction SilentlyContinue)
$feUp = [bool](Get-NetTCPConnection -LocalPort 5081 -State Listen -ErrorAction SilentlyContinue)
$fePids = @(Get-NetTCPConnection -LocalPort 5081 -State Listen -ErrorAction SilentlyContinue |
  Select-Object -ExpandProperty OwningProcess -Unique)
if ($feUp -and $fePids.Count -gt 1) { throw ("frontend already multi-instance pids={0}" -f ($fePids -join ',')) }

if ($RestartGateway -or -not $gwUp) {
  # Process isolation: restart only phoenix_main launched from THIS workspace.
  $stopper = Join-Path $PSScriptRoot 'stop_own_processes.ps1'
  if (Test-Path -LiteralPath $stopper) { & $stopper -Root $Phoenix -Name phoenix_main.exe -Quiet } else { throw 'stop_own_processes.ps1 missing; refusing global Stop-Process by image name' }
  Start-Sleep -Seconds 2
  if (-not (Get-Process -Name llama-server -ErrorAction SilentlyContinue)) {
    throw 'llama-server disappeared; stop'
  }
  $state = Join-Path $Store 'autonomy_state.json'
  if (Test-Path $state) {
    $bak = Join-Path $Store ("autonomy_state.json.bak-retest-{0:yyyyMMddHHmmss}" -f (Get-Date))
    Move-Item -LiteralPath $state -Destination $bak -Force
  }
  $gwArgs = @(
    '--disable-watchdog=1',
    '--gateway-host=127.0.0.1',
    '--port=5080',
    '--frontend-enabled=false',
    '--transformer-mode=llamacpp',
    '--llamacpp-base-url=http://127.0.0.1:8082',
    '--llamacpp-model=' + $Model,
    '--disable-gnn-module=false',
    '--ai-count=1',
    '--concept-matrix-enabled=false',
    '--base-dir=runtime_store',
    '--log-mode=info',
    '--pid-file=runtime_store/phoenix_gateway_scope_retest.pid'
  )
  $feArgs = @(
    '--frontend-only=1',
    '--frontend-host=127.0.0.1',
    '--frontend-port=5081',
    '--base-dir=runtime_store'
  )
  $gw = Start-Process -FilePath $Exe -ArgumentList $gwArgs -RedirectStandardOutput $GwLog -RedirectStandardError $GwErr -PassThru -WindowStyle Hidden
  $fe = Start-Process -FilePath $Exe -ArgumentList $feArgs -RedirectStandardOutput $FeLog -RedirectStandardError $FeErr -PassThru -WindowStyle Hidden
  Write-Host ("restarted gateway pid={0} frontend pid={1}" -f $gw.Id, $fe.Id)
} else {
  Write-Host 'reuse existing gateway :5080 and frontend :5081 (already new binary)'
}

function Wait-Port([string]$url, [int]$sec) {
  $deadline = [DateTime]::UtcNow.AddSeconds($sec)
  while ([DateTime]::UtcNow -lt $deadline) {
    try {
      $r = Invoke-WebRequest -Uri $url -TimeoutSec 3 -UseBasicParsing
      if ($r.StatusCode -ge 200) { return $true }
    } catch {
      if ($_.Exception.Response) { return $true }
    }
    Start-Sleep -Seconds 1
  }
  return $false
}
if (-not (Wait-Port 'http://127.0.0.1:5080/api/system/status' 90)) { throw 'gateway :5080 not ready' }
$fePids2 = @(Get-NetTCPConnection -LocalPort 5081 -State Listen -ErrorAction SilentlyContinue |
  Select-Object -ExpandProperty OwningProcess -Unique)
Write-Host ("frontend pids={0}" -f ($fePids2 -join ','))
if ($fePids2.Count -ne 1) { throw ("frontend not single instance: {0}" -f ($fePids2 -join ',')) }
Write-Host 'gateway ready'

$mid = 'scope-retest11-' + [int]((Get-Date).ToUniversalTime() - [datetime]'1970-01-01').TotalSeconds % 10000000
foreach ($dirty in @('2678077','6477259','9374278','scope-soak-2429','scope-retest-16766','scope-retest-32276','scope-retest3-39324','scope-retest4-53770','host-ask-retest-20482','host-tick-38375','iso-chat2-52648')) {
  if ($mid -eq $dirty -or $mid.StartsWith('eng-fix-') -or $mid.StartsWith('host-tick-') -or $mid.StartsWith('scope-retest3-')) { throw "refuse dirty id $mid" }
}
if (-not (Test-Path -LiteralPath $GwLogForSoak)) {
  $legacy = Join-Path $Store 'eng_fix_chat_canary_gw.out.log'
  if (Test-Path -LiteralPath $legacy) { $GwLogForSoak = $legacy }
}
Write-Host ("mission id={0} report={1} gwlog={2}" -f $mid, $Report, $GwLogForSoak)
python (Join-Path $PSScriptRoot 'scope_isolation_soak.py') `
  --base http://127.0.0.1:5080 `
  --token $Token `
  --mission-minutes $MissionMinutes `
  --ask-minutes $AskMinutes `
  --poll-sec 40 `
  --chat-timeout 240 `
  --max-tokens 80 `
  --report $Report `
  --label host `
  --mission-id $mid `
  --retest `
  --llama-port 8082 `
  --frontend-port 5081 `
  --gw-log $GwLogForSoak
exit $LASTEXITCODE
