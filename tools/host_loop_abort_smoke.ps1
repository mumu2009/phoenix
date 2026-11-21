# <10min smoke: assign -> complete -> immediate ask not busy; :8082 still listens.
# Never curl llama /health. Never start a second llama. PowerShell only.
param()
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$Phoenix = Split-Path -Parent $PSScriptRoot
Set-Location $Phoenix
$Token = 'local-dev'
$Base = 'http://127.0.0.1:5080'
$mid = 'eng-fix-' + [int]((Get-Date).ToUniversalTime() - [datetime]'1970-01-01').TotalSeconds % 10000000
foreach ($dirty in @('2678077','6477259','9374278','main45-helios')) {
  if ($mid -eq $dirty) { throw "refuse dirty id $mid" }
}

function Assert-LlamaAlive {
  $p = Get-Process -Name llama-server -ErrorAction SilentlyContinue
  if (-not $p) { throw 'llama-server missing' }
  $listen = Get-NetTCPConnection -LocalPort 8082 -State Listen -ErrorAction SilentlyContinue
  if (-not $listen) { throw ':8082 not listening' }
  return $p.Id
}

function Invoke-Api([string]$Method, [string]$Path, $Body = $null, [int]$TimeoutSec = 45) {
  $headers = @{ Authorization = "Bearer $Token"; Accept = 'application/json' }
  $uri = $Base + $Path
  if ($null -eq $Body) {
    return Invoke-RestMethod -Uri $uri -Method $Method -Headers $headers -TimeoutSec $TimeoutSec
  }
  $json = ($Body | ConvertTo-Json -Compress -Depth 8)
  return Invoke-RestMethod -Uri $uri -Method $Method -Headers $headers -ContentType 'application/json; charset=utf-8' -Body $json -TimeoutSec $TimeoutSec
}

$llamaBefore = Assert-LlamaAlive
Write-Host ("llama pid={0} :8082 up" -f $llamaBefore)

$assign = Invoke-Api POST /api/mission/assign @{
  id = $mid
  goal = 'Write one sentence: isolation smoke.'
  enabled = $true
  ctxSize = 1024
  contextPack = 'summary'
}
if (-not $assign.ok) { throw ("assign failed {0}" -f ($assign | ConvertTo-Json -Compress)) }
Write-Host ("assigned {0}" -f $mid)

$t0 = Get-Date
$report = Invoke-Api POST /api/mission/report @{ goalAchieved = $true; missionId = $mid }
$reportMs = [int]((Get-Date) - $t0).TotalMilliseconds
if (-not $report.ok) { throw ("report failed {0}" -f ($report | ConvertTo-Json -Compress)) }
if ($reportMs -gt 8000) { throw ("mission/report took {0}ms; stop still blocking?" -f $reportMs) }
Write-Host ("report {0}ms" -f $reportMs)

$llamaAfterReport = Assert-LlamaAlive
if ($llamaAfterReport -ne $llamaBefore) { throw "llama pid changed after report ($llamaBefore -> $llamaAfterReport)" }

$st = Invoke-Api GET /api/mission/status
$def = [string]$st.result.defaultMissionId
Write-Host ("defaultMissionId after complete='$def'")
if ($def -eq $mid) { throw 'defaultMissionId still points at the completed mission' }

$stop = Invoke-Api POST /api/cognition/autonomy/loop @{ action = 'stop' }
$stopMsOk = $true
Write-Host ("loop stop ok={0} stopping={1}" -f $stop.ok, $stop.result.stopping)

$askT0 = Get-Date
$chat = $null
$err = ''
for ($i = 0; $i -lt 2; $i++) {
  $chat = Invoke-Api POST /api/chat @{
    text = 'Reply with the single word pong.'
    sessionId = "eng-ask-$mid"
    maxTokens = 16
    disableReasoningCritic = $true
    enableAddonToolContract = $false
  } 90
  $err = [string]$chat.error
  if ($chat.ok -or ($err -ne 'chat-busy' -and $err -ne 'llama-slot-busy')) { break }
  Start-Sleep -Seconds 3
}
$askMs = [int]((Get-Date) - $askT0).TotalMilliseconds
Write-Host ("ask ok={0} error={1} ms={2}" -f $chat.ok, $err, $askMs)
if ($err -eq 'chat-busy') { throw 'ask returned chat-busy after mission complete' }
if ($chat.ok -eq $false -and $err -eq 'disconnected') { throw 'ask disconnected' }

$llamaFinal = Assert-LlamaAlive
if ($llamaFinal -ne $llamaBefore) { throw "llama pid changed after ask ($llamaBefore -> $llamaFinal)" }

$out = [ordered]@{
  ok = $true
  missionId = $mid
  reportMs = $reportMs
  askMs = $askMs
  askOk = [bool]$chat.ok
  askError = $err
  llamaPid = $llamaFinal
  defaultMissionId = $def
  note = 'old watch PASS not reused'
}
$reportPath = Join-Path $Phoenix 'runtime_store\host_loop_abort_smoke.json'
($out | ConvertTo-Json -Depth 6) | Set-Content -LiteralPath $reportPath -Encoding utf8
Write-Host ("SMOKE_OK {0}" -f $reportPath)
