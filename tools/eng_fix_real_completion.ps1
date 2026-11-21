# Independent short asks that must finish with non-empty model text.
# Never curl llama /health. Never kill llama. No mission assign. No soak.
param(
  [ValidateSet('host', 'rdk')]
  [string]$Target = 'host',
  [int]$Count = 3
)
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$Phoenix = Split-Path -Parent $PSScriptRoot
Set-Location $Phoenix
$Token = 'local-dev'
$dirty = @('2678077', '6477259', '9374278')

if ($Target -eq 'host') {
  $Base = 'http://127.0.0.1:5080'
  $ExpectPid = 35572
} else {
  $Base = 'http://192.168.0.107:5080'
  $ExpectPid = 1033191
  $Count = 1
}

function Get-HostLlama {
  $p = Get-Process -Id $script:ExpectPid -ErrorAction SilentlyContinue
  if (-not $p) {
    $p = Get-Process -Name llama-server -ErrorAction SilentlyContinue | Select-Object -First 1
  }
  if (-not $p) { throw 'host llama-server missing' }
  $c = New-Object System.Net.Sockets.TcpClient
  $iar = $c.BeginConnect('127.0.0.1', 8082, $null, $null)
  if (-not $iar.AsyncWaitHandle.WaitOne(800)) { $c.Close(); throw ':8082 connect timeout' }
  $c.EndConnect($iar)
  $c.Close()
  return [int]$p.Id
}

function Get-BoardLlama {
  $probe = python "$Phoenix\tools\rdk_scope_deploy.py" run "pgrep -x llama-server >/dev/null && echo llama_pid_ok; ss -lnt | grep -q ':8082' && echo port_8082_ok; pgrep -x llama-server | tr '\n' ' '"
  $text = ($probe | Out-String)
  Write-Host $text
  if ($text -notmatch 'llama_pid_ok') { throw 'board llama-server missing' }
  if ($text -notmatch 'port_8082_ok') { throw 'board :8082 not listening' }
  $m = [regex]::Match($text, '(\d+)\s*$')
  if ($m.Success) { return [int]$m.Groups[1].Value }
  return $script:ExpectPid
}

function Invoke-Api([string]$Method, [string]$Path, $Body = $null, [int]$TimeoutSec = 150) {
  $headers = @{ Authorization = "Bearer $Token"; Accept = 'application/json' }
  $uri = $Base + $Path
  if ($null -eq $Body) {
    return Invoke-RestMethod -Uri $uri -Method $Method -Headers $headers -TimeoutSec $TimeoutSec
  }
  $json = ($Body | ConvertTo-Json -Compress -Depth 8)
  return Invoke-RestMethod -Uri $uri -Method $Method -Headers $headers -ContentType 'application/json; charset=utf-8' -Body $json -TimeoutSec $TimeoutSec
}

function Test-RealBody([string]$reply, [string]$err) {
  if ([string]::IsNullOrWhiteSpace($reply)) { return $false }
  $low = $reply.ToLowerInvariant()
  if ($low -match 'generate-timeout') { return $false }
  if ($low -match 'llama-slot-busy') { return $false }
  if ($low -match 'split pipeline failed') { return $false }
  if ($err -match 'generate-timeout|llama-slot-busy') { return $false }
  return $true
}

$llamaBefore = if ($Target -eq 'host') { Get-HostLlama } else { Get-BoardLlama }
Write-Host ("{0} llama pid={1}" -f $Target, $llamaBefore)

$asks = @()
$okN = 0
for ($i = 1; $i -le $Count; $i++) {
  $sid = 'eng-real-' + $Target + '-' + [guid]::NewGuid().ToString('N').Substring(0, 8)
  foreach ($d in $dirty) { if ($sid -eq $d) { throw "refuse dirty id $sid" } }
  $t0 = Get-Date
  $resp = $null
  $err = ''
  try {
    $resp = Invoke-Api POST /api/chat @{
      text = 'Reply with the single word pong.'
      sessionId = $sid
      maxTokens = 16
      disableReasoningCritic = $true
      enableAddonToolContract = $false
    } 150
  } catch {
    $err = [string]$_.Exception.Message
  }
  $ms = [int]((Get-Date) - $t0).TotalMilliseconds
  $reply = ''
  $ok = $false
  if ($resp) {
    if ($resp.result -and $resp.result.reply) { $reply = [string]$resp.result.reply }
    elseif ($resp.reply) { $reply = [string]$resp.reply }
    if ($resp.error) { $err = [string]$resp.error }
    $ok = [bool]$resp.ok
  }
  $real = Test-RealBody $reply $err
  if ($real) { $okN++ }
  $preview = ''
  if ($reply.Length -gt 0) { $preview = $reply.Substring(0, [Math]::Min(80, $reply.Length)) }
  Write-Host ("ask{0} ok={1} real={2} ms={3} chars={4} err={5} reply={6}" -f $i, $ok, $real, $ms, $reply.Length, $err, $preview)
  $asks += [ordered]@{
    n = $i
    sessionId = $sid
    ok = $ok
    realBody = $real
    timeout = ($err -match 'generate-timeout') -or ($reply -match 'generate-timeout')
    ms = $ms
    replyChars = $reply.Length
    tokensEst = [int][Math]::Max(0, [Math]::Ceiling($reply.Length / 4.0))
    error = $err
    replyHead = $preview
  }
  if ($Target -eq 'host') { Get-HostLlama | Out-Null } else { Get-BoardLlama | Out-Null }
  Start-Sleep -Seconds 1
}

$llamaAfter = if ($Target -eq 'host') { Get-HostLlama } else { Get-BoardLlama }
$need = if ($Target -eq 'host') { 2 } else { 1 }
$pass = ($okN -ge $need)
$out = [ordered]@{
  ok = $pass
  target = $Target
  needReal = $need
  realCount = $okN
  llamaPidBefore = $llamaBefore
  llamaPidAfter = $llamaAfter
  llamaKept = ($llamaAfter -eq $llamaBefore)
  asks = $asks
  note = 'independent short asks; no soak; no /health; timeout is failure'
}
$dir = Join-Path $Phoenix 'runtime_store'
if (-not (Test-Path $dir)) { New-Item -ItemType Directory -Path $dir | Out-Null }
$path = Join-Path $dir ("eng_fix_real_completion_{0}.json" -f $Target)
($out | ConvertTo-Json -Depth 8) | Set-Content -LiteralPath $path -Encoding utf8
Write-Host ("WROTE {0} pass={1}" -f $path, $pass)
if (-not $pass) { throw ("need {0} real bodies, got {1}" -f $need, $okN) }
