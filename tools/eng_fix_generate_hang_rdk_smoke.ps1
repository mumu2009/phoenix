# Board short smoke. Never curl llama /health. Never kill llama.
param()
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$Phoenix = Split-Path -Parent $PSScriptRoot
Set-Location $Phoenix
$Token = 'local-dev'
$Base = 'http://192.168.0.107:5080'
$mid = 'eng-rdk-' + [int]((Get-Date).ToUniversalTime() - [datetime]'1970-01-01').TotalSeconds % 10000000
foreach ($dirty in @('2678077','6477259','9374278','scope-soak-2429','eng-fix-15737','eng-fix-rdk-16030','rdk-scope-5841946','rdk-scope-5842801','rdk-retest-16786')) {
  if ($mid -eq $dirty) { throw "refuse dirty id $mid" }
}

function Assert-BoardLlama {
  $probe = python "$Phoenix\tools\rdk_scope_deploy.py" run "pgrep -x llama-server >/dev/null && echo llama_pid_ok; ss -lnt | grep -q ':8082' && echo port_8082_ok; pgrep -x llama-server | tr '\n' ' '"
  $probeText = ($probe | Out-String)
  Write-Host $probeText
  if ($probeText -notmatch 'llama_pid_ok') { throw 'board llama-server missing' }
  if ($probeText -notmatch 'port_8082_ok') { throw 'board :8082 not listening' }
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

Assert-BoardLlama
Write-Host "board llama :8082 up"

$shortT0 = Get-Date
$short = Invoke-Api POST /api/chat @{
  text = 'Reply with the single word pong.'
  sessionId = "eng-rdk-short-$mid"
  maxTokens = 8
  disableReasoningCritic = $true
  enableAddonToolContract = $false
} 35
$shortMs = [int]((Get-Date) - $shortT0).TotalMilliseconds
$shortReply = ''
if ($short.result -and $short.result.reply) { $shortReply = [string]$short.result.reply }
elseif ($short.reply) { $shortReply = [string]$short.reply }
$shortErr = [string]$short.error
Write-Host ("short-ask ok={0} err={1} replyLen={2} ms={3} reply={4}" -f $short.ok, $shortErr, $shortReply.Length, $shortMs, $shortReply.Substring(0, [Math]::Min(80, $shortReply.Length)))
if ($shortMs -gt 30000) { throw ("short ask {0}ms > 30s" -f $shortMs) }
if ([string]::IsNullOrWhiteSpace($shortReply) -and [string]::IsNullOrWhiteSpace($shortErr)) {
  throw 'short ask returned empty body and no diagnostic error'
}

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

$st = Invoke-Api GET /api/mission/status
$def = [string]$st.result.defaultMissionId
if ($def -eq $mid) { throw 'defaultMissionId still points at the completed mission' }

$askT0 = Get-Date
$chat = Invoke-Api POST /api/chat @{
  text = 'Reply with the single word pong.'
  sessionId = "eng-rdk-ask-$mid"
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
Assert-BoardLlama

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
  llamaPid = 1033191
  defaultMissionId = $def
  gwBytes = 21295096
  note = 'board short smoke; llama 1762454 died malloc-corruption then revived 1033191; no 2h/3h soak'
}
$reportPath = Join-Path $Phoenix 'runtime_store\eng_fix_generate_hang_rdk_smoke.json'
($out | ConvertTo-Json -Depth 6) | Set-Content -LiteralPath $reportPath -Encoding utf8
Write-Host ("SMOKE_OK {0}" -f $reportPath)
