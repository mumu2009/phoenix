# Short smoke (<15min): 8-token ask must not kill llama; assign->report->ask <30s.
# Never curl llama /health. Never start/kill llama. PowerShell only.
param()
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$Phoenix = Split-Path -Parent $PSScriptRoot
Set-Location $Phoenix
$Token = 'local-dev'
$Base = 'http://127.0.0.1:5080'
$mid = 'eng-hang-' + [int]((Get-Date).ToUniversalTime() - [datetime]'1970-01-01').TotalSeconds % 10000000
foreach ($dirty in @('2678077','6477259','9374278','scope-soak-2429','eng-fix-15737')) {
  if ($mid -eq $dirty) { throw "refuse dirty id $mid" }
}

function Assert-LlamaAlive([int]$expectPid = 0) {
  $p = Get-Process -Id 35572 -ErrorAction SilentlyContinue
  if (-not $p) { $p = Get-Process -Name llama-server -ErrorAction SilentlyContinue | Select-Object -First 1 }
  if (-not $p) { throw 'llama-server missing' }
  $tcp = $null
  try {
    $c = New-Object System.Net.Sockets.TcpClient
    $iar = $c.BeginConnect('127.0.0.1', 8082, $null, $null)
    if (-not $iar.AsyncWaitHandle.WaitOne(800)) { $c.Close(); throw ':8082 connect timeout' }
    $c.EndConnect($iar)
    $c.Close()
    $tcp = $true
  } catch {
    throw (':8082 not listening: {0}' -f $_.Exception.Message)
  }
  if ($expectPid -gt 0 -and $p.Id -ne $expectPid) {
    throw ("llama pid changed {0} -> {1}" -f $expectPid, $p.Id)
  }
  return $p.Id
}

function Invoke-Api([string]$Method, [string]$Path, $Body = $null, [int]$TimeoutSec = 35) {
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

$shortT0 = Get-Date
$short = Invoke-Api POST /api/chat @{
  text = 'Reply with the single word pong.'
  sessionId = "eng-short-$mid"
  maxTokens = 8
  disableReasoningCritic = $true
  enableAddonToolContract = $false
} 35
$shortMs = [int]((Get-Date) - $shortT0).TotalMilliseconds
$shortReply = ''
if ($short.result -and $short.result.reply) { $shortReply = [string]$short.result.reply }
elseif ($short.reply) { $shortReply = [string]$short.reply }
$shortErr = [string]$short.error
Write-Host ("short-ask ok={0} err={1} replyLen={2} ms={3}" -f $short.ok, $shortErr, $shortReply.Length, $shortMs)
if ($shortMs -gt 30000) { throw ("short ask {0}ms > 30s" -f $shortMs) }
if ([string]::IsNullOrWhiteSpace($shortReply) -and [string]::IsNullOrWhiteSpace($shortErr)) {
  throw 'short ask returned empty body and no diagnostic error'
}
$llamaAfterShort = Assert-LlamaAlive $llamaBefore

$assignT0 = Get-Date
$assign = Invoke-Api POST /api/mission/assign @{
  id = $mid
  goal = 'Write one sentence: generate hang smoke.'
  enabled = $true
  ctxSize = 1024
  contextPack = 'summary'
} 20
$assignMs = [int]((Get-Date) - $assignT0).TotalMilliseconds
if (-not $assign.ok) { throw ("assign failed {0}" -f ($assign | ConvertTo-Json -Compress)) }
if ($assignMs -gt 15000) { throw ("assign {0}ms; start still joining?" -f $assignMs) }
Write-Host ("assigned {0} in {1}ms" -f $mid, $assignMs)

$t0 = Get-Date
$report = Invoke-Api POST /api/mission/report @{ goalAchieved = $true; missionId = $mid } 15
$reportMs = [int]((Get-Date) - $t0).TotalMilliseconds
if (-not $report.ok) { throw ("report failed {0}" -f ($report | ConvertTo-Json -Compress)) }
if ($reportMs -gt 8000) { throw ("mission/report took {0}ms; stop still blocking?" -f $reportMs) }
Write-Host ("report {0}ms" -f $reportMs)
Assert-LlamaAlive $llamaBefore | Out-Null

$st = Invoke-Api GET /api/mission/status
$def = [string]$st.result.defaultMissionId
if ($def -eq $mid) { throw 'defaultMissionId still points at the completed mission' }

$askT0 = Get-Date
$chat = Invoke-Api POST /api/chat @{
  text = 'Reply with the single word pong.'
  sessionId = "eng-ask-$mid"
  maxTokens = 8
  disableReasoningCritic = $true
  enableAddonToolContract = $false
} 35
$askMs = [int]((Get-Date) - $askT0).TotalMilliseconds
$askReply = ''
if ($chat.result -and $chat.result.reply) { $askReply = [string]$chat.result.reply }
elseif ($chat.reply) { $askReply = [string]$chat.reply }
$askErr = [string]$chat.error
Write-Host ("post-complete ask ok={0} err={1} replyLen={2} ms={3}" -f $chat.ok, $askErr, $askReply.Length, $askMs)
if ($askMs -gt 30000) { throw ("post-complete ask {0}ms hung like 240s" -f $askMs) }
if ($askErr -eq 'chat-busy' -or $askErr -eq 'llama-slot-busy') { throw 'ask busy after complete' }
if ([string]::IsNullOrWhiteSpace($askReply) -and [string]::IsNullOrWhiteSpace($askErr)) {
  throw 'post-complete ask empty with no diagnostic error'
}
$llamaFinal = Assert-LlamaAlive $llamaBefore

$out = [ordered]@{
  ok = $true
  missionId = $mid
  shortAskMs = $shortMs
  shortAskOk = [bool]$short.ok
  shortAskError = $shortErr
  shortReplyChars = $shortReply.Length
  assignMs = $assignMs
  reportMs = $reportMs
  askMs = $askMs
  askOk = [bool]$chat.ok
  askError = $askErr
  askReplyChars = $askReply.Length
  llamaPid = $llamaFinal
  defaultMissionId = $def
  note = 'old watch PASS not reused; no 2h/3h soak'
}
$reportPath = Join-Path $Phoenix 'runtime_store\eng_fix_generate_hang_smoke.json'
($out | ConvertTo-Json -Depth 6) | Set-Content -LiteralPath $reportPath -Encoding utf8
Write-Host ("SMOKE_OK {0}" -f $reportPath)
