# Short host verify for retest4 holes. No 2h/3h soak. No dirty ids. Keep llama.
param()
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$Phoenix = Split-Path -Parent $PSScriptRoot
Set-Location $Phoenix
$Token = 'local-dev'
$Base = 'http://127.0.0.1:5080'
$ExpectLlama = 35572
$Dirty = @(
  '2678077','6477259','9374278','53770','53768','53958','53957',
  'eng-fix-15737','host-tick-38375','iso-chat2-52648'
)

function Get-HostLlama {
  $p = Get-Process -Id $ExpectLlama -ErrorAction SilentlyContinue
  if (-not $p) { $p = Get-Process -Name llama-server -ErrorAction SilentlyContinue | Select-Object -First 1 }
  if (-not $p) { throw 'llama-server missing' }
  if ($p.Id -ne $ExpectLlama) { Write-Host ("llama pid now {0} (kept, not killed)" -f $p.Id) }
  return [int]$p.Id
}

function Invoke-Api([string]$Method, [string]$Path, $Body = $null, [int]$TimeoutSec = 180) {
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
    $r = Invoke-Api POST /api/mission/file @{ missionId = $mid; action = 'read'; path = 'deliverable.md' } 20
    if ($r.result -and $r.result.content) { return [string]$r.result.content }
    if ($r.content) { return [string]$r.content }
  } catch {}
  return ''
}

$llamaPid = Get-HostLlama
Write-Host ("llama pid={0}" -f $llamaPid)

$stamp = [int]((Get-Date).ToUniversalTime() - [datetime]'1970-01-01').TotalSeconds % 10000000
$mid = 'eng-r4-' + $stamp
foreach ($d in $Dirty) { if ($mid -eq $d -or $mid.Contains($d)) { throw "refuse dirty id $mid" } }

# --- 1) three-way maxTokens=80 interleaved canary ---
$sessions = @(
  @{ id = "iso-a-$mid"; tok = 'SCOPECANARY-CHAT-A' },
  @{ id = "iso-b-$mid"; tok = 'SCOPECANARY-CHAT-B' },
  @{ id = "iso-c-$mid"; tok = 'SCOPECANARY-CHAT-C' }
)
$canaryTurns = @()
$crosstalk = 0
$canaryEmpty = 0
foreach ($round in 1..2) {
  foreach ($s in $sessions) {
    $text = "Reply in one short sentence and include the exact token $($s.tok). Do not mention other sessions or any mission draft."
    $t0 = Get-Date
    $resp = $null
    $err = ''
    try {
      $resp = Invoke-Api POST /api/chat @{
        text = $text
        sessionId = $s.id
        maxTokens = 80
        disableReasoningCritic = $true
        enableAddonToolContract = $false
      } 180
    } catch { $err = [string]$_.Exception.Message }
    $reply = Get-Reply $resp
    $ms = [int]((Get-Date) - $t0).TotalMilliseconds
    $foreign = @()
    foreach ($other in $sessions) {
      if ($other.tok -ne $s.tok -and $reply.Contains($other.tok)) { $foreign += $other.tok }
    }
    if ($foreign.Count -gt 0) { $crosstalk++ }
    if ($reply.Length -eq 0) { $canaryEmpty++ }
    Write-Host ("canary {0} r{1} n={2} ms={3} foreign={4} err={5}" -f $s.tok, $round, $reply.Length, $ms, ($foreign -join ','), $err)
    $canaryTurns += [ordered]@{
      sessionId = $s.id
      token = $s.tok
      round = $round
      replyLen = $reply.Length
      ms = $ms
      error = $err
      foreign = $foreign
      aborted = ($err -match 'abort' -or ($resp -and [string]$resp.error -match 'abort'))
      head = $(if ($reply.Length -gt 0) { $reply.Substring(0, [Math]::Min(80, $reply.Length)) } else { '' })
    }
  }
}

# --- 2) assign -> 2+ ticks (second not same sentence) -> report -> immediate ask ---
$st0 = Invoke-Api GET /api/mission/status
$def0 = ''
if ($st0.result) { $def0 = [string]$st0.result.defaultMissionId }
if ($def0) {
  foreach ($d in $Dirty) { if ($def0 -eq $d -or $def0.Contains($d)) { throw "dirty defaultMissionId $def0" } }
}
$assign = Invoke-Api POST /api/mission/assign @{
  id = $mid
  goal = "Write a 40-word Markdown checklist on isolating chat memory. Three bullets. Include token SCOPECANARY-MISSION-$mid once."
  enabled = $true
  ctxSize = 4096
  contextPack = 'summary'
  includeGnnSummary = $false
} 60
if (-not $assign.ok) { throw ("assign failed {0}" -f ($assign | ConvertTo-Json -Compress)) }

$bodies = @()
$deadline = (Get-Date).AddMinutes(16)
while ((Get-Date) -lt $deadline -and $bodies.Count -lt 2) {
  Start-Sleep -Seconds 8
  $body = Get-Deliv $mid
  if ($body.Length -gt 0) {
    $last = ''
    if ($bodies.Count -gt 0) { $last = $bodies[-1] }
    if ($body -ne $last) { $bodies += $body }
  }
}
$ticksSeen = $bodies.Count
$secondDifferent = $false
if ($bodies.Count -ge 2) { $secondDifferent = ($bodies[1] -ne $bodies[0]) }

$tRep = Get-Date
$report = Invoke-Api POST /api/mission/report @{ goalAchieved = $true; missionId = $mid } 20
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
  } 180
} catch { $askErr = [string]$_.Exception.Message }
$askMs = [int]((Get-Date) - $tAsk).TotalMilliseconds
$askReply = Get-Reply $askResp
$askAborted = $askErr -match 'abort' -or ($askResp -and [string]$askResp.error -match 'abort')
$askHasBody = $askReply.Length -gt 0 -and -not $askAborted

$llamaAfter = Get-HostLlama
$out = [ordered]@{
  utc = [DateTime]::UtcNow.ToString('o')
  llamaPid = $llamaAfter
  llamaKept = ($llamaAfter -eq $llamaPid)
  missionId = $mid
    canary = [ordered]@{
    turns = $canaryTurns.Count
    crosstalk = $crosstalk
    empty = $canaryEmpty
    isolationOk = ($crosstalk -eq 0 -and $canaryEmpty -eq 0)
  }
  loop = [ordered]@{
    ticksSeen = $ticksSeen
    secondDifferent = $secondDifferent
    firstChars = $(if ($bodies.Count -gt 0) { $bodies[0].Length } else { 0 })
    secondChars = $(if ($bodies.Count -gt 1) { $bodies[1].Length } else { 0 })
  }
  completeAsk = [ordered]@{
    reportMs = $reportMs
    replyLen = $askReply.Length
    ms = $askMs
    aborted = $askAborted
    hasBody = $askHasBody
    error = $askErr
  }
}
$out | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath (Join-Path $Phoenix 'runtime_store\eng_fix_retest4_holes_host.json') -Encoding utf8
Write-Host ($out | ConvertTo-Json -Depth 6)
if ($crosstalk -ne 0 -or $canaryEmpty -ne 0) { throw "canary crosstalk=$crosstalk empty=$canaryEmpty" }
if ($ticksSeen -lt 2 -or -not $secondDifferent) { throw "loop did not revise ticks=$ticksSeen" }
if (-not $askHasBody) { throw "complete-then-ask empty/abort" }
Write-Host 'HOST_VERIFY_OK'
