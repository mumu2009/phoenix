# Board short verify: assign -> >=1 tick -> report -> immediate ask has body.
# Never curl llama /health. Never kill llama 1033191. No dirty ids. No soak.
param()
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$Phoenix = Split-Path -Parent $PSScriptRoot
Set-Location $Phoenix
$Token = 'local-dev'
$Base = 'http://192.168.0.107:5080'
$Dirty = @(
  '2678077','6477259','9374278','53770','53768','53958','53957',
  'eng-fix-15737','host-tick-38375','iso-chat2-52648','rdk-retest4-53957'
)

function Invoke-Api([string]$Method, [string]$Path, $Body = $null, [int]$TimeoutSec = 240) {
  $headers = @{ Authorization = "Bearer $Token"; Accept = 'application/json' }
  $uri = $Base + $Path
  if ($null -eq $Body) {
    return Invoke-RestMethod -Uri $uri -Method $Method -Headers $headers -TimeoutSec $TimeoutSec
  }
  $json = ($Body | ConvertTo-Json -Compress -Depth 8)
  return Invoke-RestMethod -Uri $uri -Method $Method -Headers $headers -ContentType 'application/json; charset=utf-8' -Body $json -TimeoutSec $TimeoutSec
}

function Get-Reply($resp) {
  if ($null -eq $resp) { return '' }
  $candidates = @()
  if ($null -ne $resp.result) {
    foreach ($k in @('reply', 'transformerReply', 'text', 'content')) {
      try { $candidates += $resp.result.$k } catch {}
    }
  }
  foreach ($k in @('reply', 'transformerReply', 'text', 'content')) {
    try { $candidates += $resp.$k } catch {}
  }
  foreach ($v in $candidates) {
    if ($v -is [string] -and $v.Length -gt 0) { return $v }
  }
  return ''
}

function Get-Deliv([string]$mid) {
  try {
    $r = Invoke-Api POST /api/mission/file @{ missionId = $mid; action = 'read'; path = 'deliverable.md' } 30
    if ($r.result -and $r.result.content) { return [string]$r.result.content }
    if ($r.content) { return [string]$r.content }
  } catch {}
  return ''
}

$stamp = [int]((Get-Date).ToUniversalTime() - [datetime]'1970-01-01').TotalSeconds % 10000000
$mid = 'rdk-r4f-' + $stamp
foreach ($d in $Dirty) { if ($mid -eq $d -or $mid.Contains($d)) { throw "refuse dirty id $mid" } }

$st0 = Invoke-Api GET /api/mission/status $null 20
$def0 = ''
if ($st0.result) { $def0 = [string]$st0.result.defaultMissionId }
if ($def0) {
  foreach ($d in $Dirty) { if ($def0 -eq $d -or $def0.Contains($d)) { throw "dirty defaultMissionId $def0" } }
}

Write-Host ("assign {0}" -f $mid)
$assign = Invoke-Api POST /api/mission/assign @{
  id = $mid
  goal = "Write a 20-word Markdown note on chat isolation. One bullet. Include token SCOPECANARY-MISSION-$mid once."
  enabled = $true
  ctxSize = 4096
  contextPack = 'summary'
  includeGnnSummary = $false
} 60
if (-not $assign.ok) { throw ("assign failed {0}" -f ($assign | ConvertTo-Json -Compress)) }

$body = ''
$deadline = (Get-Date).AddMinutes(10)
while ((Get-Date) -lt $deadline -and $body.Length -lt 8) {
  Start-Sleep -Seconds 10
  $body = Get-Deliv $mid
  Write-Host ("tick-wait n={0}" -f $body.Length)
}
$hadTick = $body.Length -gt 0

$tRep = Get-Date
$report = Invoke-Api POST /api/mission/report @{ goalAchieved = $true; missionId = $mid } 30
$reportMs = [int]((Get-Date) - $tRep).TotalMilliseconds
$askSid = "iso-ask-$mid"
$tAsk = Get-Date
$askResp = $null
$askErr = ''
try {
  $askResp = Invoke-Api POST /api/chat @{
    text = "Reply in one short sentence and include the exact token SCOPECANARY-CHAT-A. Do not mention other sessions or any mission draft."
    sessionId = $askSid
    maxTokens = 80
    disableReasoningCritic = $true
    enableAddonToolContract = $false
  } 240
} catch { $askErr = [string]$_.Exception.Message }
$askMs = [int]((Get-Date) - $tAsk).TotalMilliseconds
$askReply = Get-Reply $askResp
$askAborted = $askErr -match 'abort' -or ($askResp -and [string]$askResp.error -match 'abort')
$askHasBody = $askReply.Length -gt 0 -and -not $askAborted

$llamaKeep = python (Join-Path $Phoenix 'tools\rdk_scope_deploy.py') run "pgrep -x llama-server; ss -lnt | grep 8082 | head -1"
$out = [ordered]@{
  utc = [DateTime]::UtcNow.ToString('o')
  missionId = $mid
  assignOk = [bool]$assign.ok
  hadTick = $hadTick
  delivChars = $body.Length
  reportMs = $reportMs
  completeAsk = [ordered]@{
    replyLen = $askReply.Length
    ms = $askMs
    aborted = $askAborted
    hasBody = $askHasBody
    error = $askErr
    head = $(if ($askReply.Length -gt 0) { $askReply.Substring(0, [Math]::Min(80, $askReply.Length)) } else { '' })
  }
  llamaProbe = [string]$llamaKeep
}
$out | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath (Join-Path $Phoenix 'runtime_store\eng_fix_retest4_holes_rdk.json') -Encoding utf8
Write-Host ($out | ConvertTo-Json -Depth 6)
if (-not $hadTick) { throw 'board assign produced no tick' }
if (-not $askHasBody) { throw 'board complete-then-ask empty/abort' }
Write-Host 'RDK_VERIFY_OK'
