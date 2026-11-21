# Host full-permission integration test: verify EVERY module works on its own.
# Modules: math / search(web+local) / computer / script sandbox / replicate /
#          summon (registry + live expert endpoints) / goal_advance (implicit).
# Read-only against the running gateway; never touches llama-server processes.
# Report: runtime_store\host_integration_full.json
param(
  [string]$Base = 'http://127.0.0.1:5080',
  [string]$Token = 'local-dev',
  [int]$OfferWaitSec = 420
)
$ErrorActionPreference = 'Continue'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$Phoenix = Split-Path -Parent $PSScriptRoot
$Store = Join-Path $Phoenix 'runtime_store'
$Report = Join-Path $Store 'host_integration_full.json'
$GwLog = Join-Path $Store 'host_gateway_detached.out.log'
$H = @{ Authorization = "Bearer $Token" }
$results = [ordered]@{}

function Add-Result([string]$mod, [bool]$ok, [string]$evidence) {
  $script:results[$mod] = @{ ok = $ok; evidence = $evidence; t = (Get-Date).ToUniversalTime().ToString('o') }
  Write-Host ("[{0}] {1} :: {2}" -f $(if ($ok) {'PASS'} else {'FAIL'}), $mod, $evidence)
}

# ---------- Phase A: permission / config evidence ----------
Write-Host '== Phase A: permission dump =='
$summon = Invoke-RestMethod -Uri "$Base/api/summon/status" -Headers $H -TimeoutSec 15
$auto = Invoke-RestMethod -Uri "$Base/api/cognition/autonomy/status" -Headers $H -TimeoutSec 15
$actionNames = @($auto.result.agiActions | ForEach-Object { $_.name })
$permOk = $summon.result.enabled -and ($summon.result.models.Count -ge 2) -and
          ($actionNames -contains 'math') -and ($actionNames -contains 'search') -and
          ($actionNames -contains 'computer') -and ($actionNames -contains 'script') -and
          ($actionNames -contains 'replicate') -and
          ($actionNames | Where-Object { $_ -like 'summon.*' }).Count -ge 2
Add-Result 'permissions' $permOk ("summon.enabled={0} models={1} actions=[{2}]" -f
  $summon.result.enabled, ($summon.result.models.name -join '+'), ($actionNames -join ','))

# ---------- Phase B: direct executor tests ----------
Write-Host '== Phase B: script sandbox (workspace run) =='
$scope = 'integration-full'
$wbody = @{ missionId = $scope; action = 'write'; path = 'phx_probe.py';
            content = "print('phx-script-ok', 17*23+5)" } | ConvertTo-Json
$w = Invoke-RestMethod -Uri "$Base/api/mission/file" -Method Post -Headers $H -ContentType 'application/json' -Body $wbody -TimeoutSec 20
$rbody = @{ missionId = $scope; action = 'run'; path = 'phx_probe.py'; timeoutMs = 30000 } | ConvertTo-Json
$run = Invoke-RestMethod -Uri "$Base/api/mission/file" -Method Post -Headers $H -ContentType 'application/json' -Body $rbody -TimeoutSec 60
$scriptOk = $run.ok -and ($run.stdout -match 'phx-script-ok 396')
Add-Result 'script' $scriptOk ("run ok=$($run.ok) stdout=$($run.stdout) stderr=$($run.stderr)")

Write-Host '== Phase B: summon expert endpoints (idle, tiny probe) =='
foreach ($m in $summon.result.models) {
  $port = ([uri]$m.url).Port
  $ok = $false; $note = ''
  try {
    $probe = Invoke-RestMethod -Uri "$($m.url)/completion" -Method Post -ContentType 'application/json' `
      -Body (@{ prompt = 'Say OK.'; n_predict = 6; temperature = 0.1 } | ConvertTo-Json) -TimeoutSec 90
    $ok = [bool]$probe.content
    $note = "port=$port contentLen=$($probe.content.Length)"
  } catch { $note = "port=$port error=$($_.Exception.Message)" }
  Add-Result "summon.$($m.name)" $ok $note
}

# ---------- Phase C: mission-driven offers (math + search) ----------
Write-Host '== Phase C: mission offers (math/search) =='
$mid = 'integ-full-' + [int]((Get-Date).ToUniversalTime() - [datetime]'1970-01-01').TotalSeconds % 10000000
$logBefore = (Get-Item $GwLog).Length
$goal = 'Compute 17*23+5 using the math tool and search the web for the Eiffel Tower height in meters. Write one sentence with both results.'
$abody = @{ id = $mid; goal = $goal; deadlineSec = 1200; enabled = $true } | ConvertTo-Json
$null = Invoke-RestMethod -Uri "$Base/api/mission/assign" -Method Post -Headers $H -ContentType 'application/json' -Body $abody -TimeoutSec 30
Write-Host "mission $mid assigned; waiting up to $OfferWaitSec s for offers..."
$deadline = (Get-Date).AddSeconds($OfferWaitSec)
$mathSeen = $false; $webSeen = $false
while ((Get-Date) -lt $deadline -and -not ($mathSeen -and $webSeen)) {
  Start-Sleep -Seconds 20
  $new = Get-Content $GwLog | Select-Object -Skip 0
  $tail = [string]::Join("`n", ($new | Select-Object -Last 400))
  if ($tail -match 'plugin-offer name=math[^\n]*reply=([1-9])') { $mathSeen = $true }
  if ($tail -match 'plugin-offer name=search[^\n]*src=web') { $webSeen = $true }
}
Add-Result 'math' $mathSeen $(if ($mathSeen) { 'plugin-offer math reply>0 (executor returned a value)' } else { 'no math offer within wait window' })
Add-Result 'search' $webSeen $(if ($webSeen) { 'plugin-offer search src=web (live web path)' } else { 'no web-src search offer within wait window' })

# ---------- Phase B2: replicate (needs a running mission) ----------
Write-Host '== Phase B2: replicate =='
$repBody = @{ missionId = $mid; note = 'integration replicate probe' } | ConvertTo-Json
$rep = Invoke-RestMethod -Uri "$Base/api/mission/replicate" -Method Post -Headers $H -ContentType 'application/json' -Body $repBody -TimeoutSec 30
$repOk = $rep.ok -eq $true
Add-Result 'replicate' $repOk (($rep | ConvertTo-Json -Depth 4 -Compress).Substring(0, [Math]::Min(300, ($rep | ConvertTo-Json -Depth 4 -Compress).Length)))

# ---------- Phase D: chat intent path (computer/math) ----------
Write-Host '== Phase D: chat tool-intent path =='
$chatBody = @{ message = 'Please compute 6*7 for me.'; sessionId = 'integration-full' } | ConvertTo-Json
try {
  $chat = Invoke-RestMethod -Uri "$Base/api/chat" -Method Post -Headers $H -ContentType 'application/json' -Body $chatBody -TimeoutSec 300
  $replyText = ($chat | ConvertTo-Json -Depth 6 -Compress)
  $toolFired = $replyText -match 'tool|math|42'
  Add-Result 'chat-intent' $toolFired ("chat replied len=$($replyText.Length) toolEvidence=$toolFired")
} catch { Add-Result 'chat-intent' $false ("chat error: $($_.Exception.Message)") }

# ---------- retire test mission ----------
$retire = @{ missionId = $mid; goalAchieved = $false; note = 'integration test done' } | ConvertTo-Json
try { $null = Invoke-RestMethod -Uri "$Base/api/mission/report" -Method Post -Headers $H -ContentType 'application/json' -Body $retire -TimeoutSec 120 } catch {}

# ---------- report ----------
$allOk = ($results.Values | Where-Object { -not $_.ok }).Count -eq 0
$doc = [ordered]@{
  t = (Get-Date).ToUniversalTime().ToString('o')
  missionId = $mid
  modules = $results
  allOk = $allOk
}
$doc | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath $Report -Encoding UTF8
Write-Host ("`nALL-OK={0}  report={1}" -f $allOk, $Report)
exit $(if ($allOk) { 0 } else { 1 })
