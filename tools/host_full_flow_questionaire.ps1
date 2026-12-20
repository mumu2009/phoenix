# Full business-flow host test: questionaire.txt -> phoenix_main /api/chat
# with graph selector on, existing llama-server :8082. Does not kill llama.
# Does not start tensor serial. PowerShell only.
param(
  [string]$QuestionFile = '',
  [int]$Limit = 0,
  [int]$MaxTokens = 128,
  [int]$TimeoutSec = 240,
  [double]$Hours = 0
)

$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
. (Join-Path $PSScriptRoot 'experiment_ha.ps1')

$Phoenix = Split-Path -Parent $PSScriptRoot
Set-Location $Phoenix
if (-not $QuestionFile) { $QuestionFile = Join-Path $Phoenix 'questionaire.txt' }
$Exe = Join-Path $Phoenix 'phoenix_main.exe'
$Inc = Join-Path $Phoenix 'main_hub_parts\065_class_runtimestate.inc'
$Journal = Join-Path $Phoenix 'runtime_store\host_full_flow_questionaire.jsonl'
$Result = Join-Path $Phoenix 'runtime_store\host_full_flow_questionaire.json'
$GwLog = Join-Path $Phoenix 'runtime_store\host_full_flow_gateway.out.log'
$GwErr = Join-Path $Phoenix 'runtime_store\host_full_flow_gateway.err.log'
$FeLog = Join-Path $Phoenix 'runtime_store\host_full_flow_frontend.out.log'
$FeErr = Join-Path $Phoenix 'runtime_store\host_full_flow_frontend.err.log'
$Model = Join-Path $Phoenix 'GGUF_models\blobs\sha256-667b0c1932bc6ffc593ed1d03f895bf2dc8dc6df21db3042284a6f4416b06a29'
$Api = 'http://127.0.0.1:5080/api/chat'
$Token = 'local-dev'

if (-not (Test-Path -LiteralPath $QuestionFile)) { throw "missing $QuestionFile" }
if (-not (Test-Path -LiteralPath $Exe)) { throw "missing $Exe" }
if (-not (Get-Process -Name llama-server -ErrorAction SilentlyContinue)) {
  throw 'llama-server is not running; do not start a second one from this script'
}

$exeTime = (Get-Item -LiteralPath $Exe).LastWriteTimeUtc
$incTime = (Get-Item -LiteralPath $Inc).LastWriteTimeUtc
if ($exeTime -lt $incTime) {
  throw ("phoenix_main.exe is older than 065 ({0:o} < {1:o}); rebuild first" -f $exeTime, $incTime)
}

$questions = Get-Content -LiteralPath $QuestionFile -Encoding UTF8 |
  ForEach-Object { $_.Trim() } | Where-Object { $_ -ne '' }
if ($Limit -gt 0 -and $questions.Count -gt $Limit) {
  $questions = $questions[0..($Limit - 1)]
}
if ($questions.Count -lt 1) { throw 'empty questionnaire' }

function Invoke-JsonPost([string]$url, $payload, [int]$sec) {
  $body = $payload | ConvertTo-Json -Compress -Depth 8
  $bytes = [Text.Encoding]::UTF8.GetBytes($body)
  $req = [Net.HttpWebRequest]::Create($url)
  $req.Method = 'POST'
  $req.ContentType = 'application/json; charset=utf-8'
  $req.Headers.Add('Authorization', "Bearer $Token")
  $req.KeepAlive = $false
  $req.Timeout = $sec * 1000
  $req.ReadWriteTimeout = $sec * 1000
  $req.ContentLength = $bytes.Length
  $s = $req.GetRequestStream()
  $s.Write($bytes, 0, $bytes.Length)
  $s.Close()
  $resp = $req.GetResponse()
  $reader = New-Object IO.StreamReader($resp.GetResponseStream(), [Text.Encoding]::UTF8)
  try { $raw = $reader.ReadToEnd() } finally { $reader.Close(); $resp.Close() }
  return ($raw | ConvertFrom-Json)
}

function Invoke-Chat([string]$text, [string]$sessionId) {
  return Invoke-JsonPost $Api @{
    text = $text
    sessionId = $sessionId
    enableGraphSelector = $true
    maxTokens = $MaxTokens
    token = $Token
  } $TimeoutSec
}

function Get-Reply($obj) {
  if ($obj.result -and $obj.result.reply) { return [string]$obj.result.reply }
  if ($obj.reply) { return [string]$obj.reply }
  if ($obj.error) { return ("[ERROR] " + $obj.error) }
  return ''
}

function Get-ResultProp($obj, [string]$name) {
  if ($obj.result -and ($obj.result.PSObject.Properties.Name -contains $name)) {
    return $obj.result.$name
  }
  if ($obj.PSObject.Properties.Name -contains $name) { return $obj.$name }
  return $null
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

Write-Host '==== full-flow questionnaire: restart phoenix_main only, keep llama ===='
# Process isolation: restart only phoenix_main launched from THIS workspace.
$stopper = Join-Path $PSScriptRoot 'stop_own_processes.ps1'
if (Test-Path -LiteralPath $stopper) { & $stopper -Root $Phoenix -Name phoenix_main.exe -Quiet } else { throw 'stop_own_processes.ps1 missing; refusing global Stop-Process by image name' }
Start-Sleep -Seconds 2
if (Get-Process -Name llama-server -ErrorAction SilentlyContinue) {
  Write-Host 'llama-server still up'
} else {
  throw 'llama-server disappeared; stop'
}

foreach ($f in @($GwLog, $GwErr, $FeLog, $FeErr)) { if (Test-Path -LiteralPath $f) { Remove-Item -LiteralPath $f -Force } }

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
  '--pid-file=runtime_store/phoenix_gateway.pid'
)
$feArgs = @(
  '--frontend-only=1',
  '--frontend-host=127.0.0.1',
  '--frontend-port=5081',
  '--base-dir=runtime_store'
)
$gw = Start-Process -FilePath $Exe -ArgumentList $gwArgs -RedirectStandardOutput $GwLog -RedirectStandardError $GwErr -PassThru -WindowStyle Hidden
$fe = Start-Process -FilePath $Exe -ArgumentList $feArgs -RedirectStandardOutput $FeLog -RedirectStandardError $FeErr -PassThru -WindowStyle Hidden
Write-Host ("gateway pid={0} frontend pid={1}" -f $gw.Id, $fe.Id)
if (-not (Wait-Port 'http://127.0.0.1:5080/' 90)) { throw 'gateway :5080 not ready' }
Write-Host 'gateway ready'

$seeds = @(
  'Photosynthesis transfers carbon when leaf chloroplasts bind carbon dioxide into sugar during the Calvin cycle. Light reactions supply ATP and NADPH so carbon fixation can proceed.',
  'Rainbows form when sunlight enters raindrops, refracts, reflects internally, then exits at a different angle so the spectrum spreads across the sky.',
  'A trolley approaching three trapped people can be diverted onto a side track that kills one researcher. Consequentialist calculus weighs immediate deaths against later lives that research might save.',
  'Consciousness is the felt inner viewpoint of a process. Substrate independence claims the same pattern of causal relations would keep that viewpoint if the process ran on another medium.'
)
$ingestUrl = 'http://127.0.0.1:5080/api/corpus/ingest'
$onlineUrl = 'http://127.0.0.1:5080/api/corpus/online'
$seedOk = 0
$seedNodes = 0
foreach ($s in $seeds) {
  $ing = Invoke-JsonPost $ingestUrl @{ text = $s; source = 'full-flow-seed' } 60
  if (-not $ing.ok) { throw ("seed ingest failed: " + ($ing | ConvertTo-Json -Compress)) }
  $seedOk++
  if ($ing.results) {
    foreach ($r in @($ing.results)) {
      if ($null -ne $r.memes -and ($r.memes -is [int] -or $r.memes -is [long] -or $r.memes -is [double])) {
        $seedNodes += [int]$r.memes
      } elseif ($r.memes) {
        $seedNodes += @($r.memes).Count
      }
    }
  }
}
Write-Host ("seed ingest docs={0} memeHints={1}" -f $seedOk, $seedNodes)
$probe = Invoke-JsonPost $onlineUrl @{ query = 'how does photosynthesis transfer carbon' } 60
$probeN = 0
if ($probe.result -and $probe.result.suggestions) { $probeN = @($probe.result.suggestions).Count }
Write-Host ("online probe suggestions={0} ok={1}" -f $probeN, [bool]$probe.ok)
if (-not $probe.ok -or $probeN -lt 1) {
  Write-Host 'GNN online probe produced no memes after seed; stop dirty full-flow'
  $fail = [ordered]@{
    startedAtUtc = [DateTime]::UtcNow.ToString('o')
    method = 'questionaire.txt -> /api/chat'
    stage = 'seed-online-probe'
    seedOk = $seedOk
    seedNodes = $seedNodes
    probe = $probe
  }
  Save-JsonAtomic $Result $fail
  exit 4
}

$doc = [ordered]@{
  startedAtUtc = [DateTime]::UtcNow.ToString('o')
  method = 'questionaire.txt -> /api/chat enableGraphSelector + existing llama :8082'
  exe = $Exe
  exeTime = $exeTime.ToString('o')
  questions = $questions.Count
  seedOk = $seedOk
  seedNodes = $seedNodes
  probeSuggestions = $probeN
  rows = @()
}
$ok = 0
$empty = 0
$gnnHits = 0
$gnnDisabled = 0
$started = [DateTime]::UtcNow
$deadline = if ($Hours -gt 0) { $started.AddHours($Hours) } else { [DateTime]::MaxValue }
$pass = 0
$n = 0
$emptyStreak = 0

do {
  $pass++
  for ($i = 0; $i -lt $questions.Count; $i++) {
    if ([DateTime]::UtcNow -ge $deadline) { break }
    $q = [string]$questions[$i]
    $n++
    $sid = 'qa-full-{0}-{1}' -f $n, ([Guid]::NewGuid().ToString('N').Substring(0, 6))
    Write-Host ("==== Q{0} pass={1} idx={2}/{3} chars={4} ====" -f $n, $pass, ($i + 1), $questions.Count, $q.Length)
  $row = [ordered]@{
    n = $n
    pass = $pass
    sessionId = $sid
    qChars = $q.Length
    qHead = $(if ($q.Length -gt 80) { $q.Substring(0, 80) } else { $q })
  }
  try {
    $obj = Invoke-Chat $q $sid
    $reply = Get-Reply $obj
    $row.status = 'ok'
    $row.replyChars = $reply.Length
    $row.replyHead = $(if ($reply.Length -gt 120) { $reply.Substring(0, 120) } else { $reply })
    $prov = Get-ResultProp $obj 'provider'
    $row.provider = $(if ($prov -and $prov.id) { [string]$prov.id } else { $null })
    $row.gnnAlign = Get-ResultProp $obj 'gnnAlign'
    $row.gnnStage2 = Get-ResultProp $obj 'gnnStage2'
    $row.gnnModuleDisabled = Get-ResultProp $obj 'gnnModuleDisabled'
    $tr = Get-ResultProp $obj 'gnnTrace'
    if ($tr) {
      $row.gnnTraceId = $(if ($tr.id) { [string]$tr.id } else { $null })
      $src = @()
      if ($tr.seeds) {
        foreach ($s in @($tr.seeds) | Select-Object -First 4) {
          $src += ('{0}<-{1}' -f $s.meme, $s.from)
        }
      }
      $row.gnnTraceSrc = ($src -join ';')
    }
    $memes = Get-ResultProp $obj 'memes'
    $row.memeCount = $(if ($memes) { @($memes).Count } else { 0 })
    $gr = Get-ResultProp $obj 'graphReply'
    $row.graphReplyChars = $(if ($gr) { ([string]$gr).Length } else { 0 })
    $row.hasGraph = ($row.memeCount -gt 0 -or $row.graphReplyChars -gt 0 -or ($row.gnnStage2 -and [string]$row.gnnStage2))
    if ($row.gnnModuleDisabled -eq $true) { $gnnDisabled++ }
    if ($row.hasGraph) { $gnnHits++ }
    if ([string]::IsNullOrWhiteSpace($reply) -or $reply -match 'disconnected') {
      $empty++
      $emptyStreak++
      $row.empty = $true
      Write-Host ("  EMPTY reply streak={0} totalEmpty={1}" -f $emptyStreak, $empty)
    } else {
      $ok++
      $emptyStreak = 0
      $row.empty = $false
      Write-Host ("  replyChars={0} hasGraph={1} id={2} src={3}" -f $reply.Length, $row.hasGraph, $row.gnnTraceId, $row.gnnTraceSrc)
    }
  } catch {
    $empty++
    $emptyStreak++
    $row.status = 'error'
    $row.empty = $true
    $row.error = [string]$_.Exception.Message
    Write-Host ("  ERROR {0}" -f $row.error)
  }
  $doc.rows += $row
  Add-Jsonl $Journal $row
  Save-JsonAtomic $Result $doc
  if ($emptyStreak -ge 3) {
    Write-Host 'three consecutive empty/error replies; stop dirty full-flow'
    $doc.finishedAtUtc = [DateTime]::UtcNow.ToString('o')
    $doc.ok = $ok
    $doc.empty = $empty
    $doc.gnnHits = $gnnHits
    $doc.gnnDisabled = $gnnDisabled
    $doc.elapsedMin = ([DateTime]::UtcNow - $started).TotalMinutes
    Save-JsonAtomic $Result $doc
    exit 3
  }
  }
} while ($Hours -gt 0 -and [DateTime]::UtcNow -lt $deadline)

$doc.finishedAtUtc = [DateTime]::UtcNow.ToString('o')
$doc.ok = $ok
$doc.empty = $empty
$doc.gnnHits = $gnnHits
$doc.gnnDisabled = $gnnDisabled
$doc.asked = $n
$doc.passes = $pass
$doc.elapsedMin = ([DateTime]::UtcNow - $started).TotalMinutes
Save-JsonAtomic $Result $doc
Write-Host ("Done ok={0} empty={1} gnnHits={2} gnnDisabled={3} asked={4} elapsedMin={5:N1} {6}" -f $ok, $empty, $gnnHits, $gnnDisabled, $n, $doc.elapsedMin, $Result)
if ($gnnDisabled -gt 0) { exit 5 }
if ($gnnHits -lt 1) { exit 6 }
$need = [Math]::Ceiling([Math]::Max(1, $n) * 0.7)
if ($ok -lt $need) { exit 2 }
exit 0
