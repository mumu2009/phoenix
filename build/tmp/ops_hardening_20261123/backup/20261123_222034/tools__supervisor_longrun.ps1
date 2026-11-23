# v10.1 quantity-based long-run supervisor.
# Rotation is driven by COMPLETED WORK UNITS, not wall-clock: each phase
# finishes a fixed count of items, then rotates.  No idle sleep between
# items (only the health probe every few items), so no time is wasted on
# timers.  The training phase is sized to run ~2h per round (60 items).
$ErrorActionPreference = 'Continue'
Set-Location (Join-Path $PSScriptRoot '..\..')
$repo = (Get-Location).Path
$runDir = Join-Path $repo 'runtime_store\long_run'
New-Item -ItemType Directory -Force $runDir | Out-Null
$supLog = Join-Path $runDir 'supervisor.log'
$mmluHist = Join-Path $runDir 'mmlu_history.jsonl'
$trainLog = Join-Path $runDir 'training.log'
# The gateway wrapper rotates ports when a dead process leaks its listening
# socket; read the live port so every API call follows the gateway.
$base = 'http://127.0.0.1:5096'
$portFile = Join-Path $runDir 'port.txt'

# Single instance guard: two supervisors would double the health-check/restart
# rate and spawn duplicate gateways (the 2026-11-09 zombie accumulation).
$mutex = New-Object System.Threading.Mutex($false, 'Global\PhoenixLongRunSupervisor')
if (-not $mutex.WaitOne(0)) {
    Write-Host 'another supervisor instance is already running; exiting.'
    exit 0
}

function Log($m) {
    Add-Content -Path $supLog -Value ((Get-Date -Format 'yyyy-MM-dd HH:mm:ss') + ' ' + $m) -Encoding utf8
}
function Probe($url) {
    try { $r = Invoke-RestMethod $url -TimeoutSec 6; return "$r" -ne '' } catch { return $false }
}
function GwPortUp {
    $c = Get-NetTCPConnection -LocalPort 5096 -State Listen -ErrorAction SilentlyContinue
    return ($null -ne $c)
}
function ProbeGw {
    try { Invoke-RestMethod "$base/api/mission/status" -Headers @{Authorization='Bearer local-verify'} -TimeoutSec 15 | Out-Null; return $true } catch { return $false }
}
function Start8B {
    $env:PATH = 'C:\Program Files\NVIDIA GPU Computing Toolkit\CUDA\v13.5\bin\x64;C:\Program Files\NVIDIA GPU Computing Toolkit\CUDA\v13.5\bin;' + $env:PATH
    # kill only the process that owns port 8082 (never the coder's 8093)
    Get-NetTCPConnection -LocalPort 8082 -State Listen -ErrorAction SilentlyContinue | Select-Object -ExpandProperty OwningProcess -Unique | ForEach-Object { Stop-Process -Id $_ -Force -ErrorAction SilentlyContinue }
    $p = Start-Process -FilePath (Join-Path $repo 'outsides\llamacpp\build-cuda\bin\Release\llama-server.exe') `
        -ArgumentList @('-m', (Join-Path $repo 'GGUF_models\blobs\sha256-667b0c1932bc6ffc593ed1d03f895bf2dc8dc6df21db3042284a6f4416b06a29'), '--host','127.0.0.1','--port','8082','--ctx-size','2048','--parallel','3','--threads','8','--n-gpu-layers','99') `
        -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $runDir '8b.log') -RedirectStandardError (Join-Path $runDir '8b.err.log')
    Log "8B started pid=$($p.Id)"
    if ($p) { $p.Dispose() }   # release the handle -> no zombie process object
}
function StartCoder {
    $env:PATH = 'C:\Program Files\NVIDIA GPU Computing Toolkit\CUDA\v13.5\bin\x64;C:\Program Files\NVIDIA GPU Computing Toolkit\CUDA\v13.5\bin;' + $env:PATH
    Get-NetTCPConnection -LocalPort 8093 -State Listen -ErrorAction SilentlyContinue | Select-Object -ExpandProperty OwningProcess -Unique | ForEach-Object { Stop-Process -Id $_ -Force -ErrorAction SilentlyContinue }
    $p = Start-Process -FilePath (Join-Path $repo 'outsides\llamacpp\build-cuda\bin\Release\llama-server.exe') `
        -ArgumentList @('-m', (Join-Path $repo 'GGUF_models\qwen2.5-coder-1.5b-instruct-q4_k_m.gguf'), '--host','127.0.0.1','--port','8093','--ctx-size','2048','--parallel','3','--threads','8','--n-gpu-layers','0','-dev','none') `
        -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $runDir 'coder.log') -RedirectStandardError (Join-Path $runDir 'coder.err.log')
    Log "coder started pid=$($p.Id)"
    if ($p) { $p.Dispose() }
}
function StartGw {
    # Start the ONE respawn wrapper (gateway_loop.ps1); it owns the gateway
    # child and reaps it on every exit, so restarts never leak process
    # handles or inherited listening sockets (the 2026-11-09 zombie pile).
    $wrap = Get-CimInstance Win32_Process -Filter "Name='powershell.exe'" |
        Where-Object { $_.CommandLine -like '*gateway_loop.ps1*' }
    if ($wrap) { Log "gateway wrapper already running pid=$($wrap.ProcessId)"; return }
    Get-Process phoenix_main -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
    $p = Start-Process -FilePath 'powershell' -ArgumentList '-NoProfile','-ExecutionPolicy','Bypass','-File',(Join-Path $repo 'build\tmp\gateway_loop.ps1') -WindowStyle Hidden -PassThru
    Log "gateway wrapper started pid=$($p.Id)"
    if ($p) { $p.Dispose() }
}
function HealthCheck {
    if (-not (Probe 'http://127.0.0.1:8082/health')) { Log '8B down -> restart'; Start8B; Start-Sleep 60 }
    if (-not (Probe 'http://127.0.0.1:8093/health')) { Log 'coder down -> restart'; StartCoder; Start-Sleep 60 }
    if (-not (GwPortUp)) {
        Log 'gateway port DOWN -> restart'
        StartGw; Start-Sleep 120
    } elseif (-not (ProbeGw)) {
        # 2026-11-21 incident: 6-20 s HTTP stalls (4-thread event loop saturation) made a single
        # short probe look like a dead gateway, so the supervisor restarted a HEALTHY process.
        # Port listening + slow response = STALL, not death: log only, let the wrapper's own
        # multi-failure liveness rule decide.
        Log 'gateway STALL (port listening, request slow) -> no restart'
    }
    $st = Join-Path $repo 'runtime_store\autonomy_state.json'
    if (Test-Path $st) {
        $sz = (Get-Item $st).Length
        if ($sz -gt 100MB) {
            $rot = Join-Path $repo ("runtime_store\autonomy_state.rot-" + (Get-Date -Format 'yyyyMMddHHmmss') + ".json")
            Copy-Item $st $rot -Force
            Log "state rotated ($([math]::Round($sz/1MB,1))MB) -> $rot"
        }
    }
}
function ChatMsg($msg, $sid) {
    $body = @{ message = $msg; sessionId = $sid; maxTokens = 200 } | ConvertTo-Json -Depth 5
    try {
        Invoke-RestMethod "$base/api/chat" -Method POST -Headers @{Authorization='Bearer local-verify'} `
            -ContentType 'application/json' -Body $body -TimeoutSec 90 | Out-Null
        return $true
    } catch { return $false }
}
function AssignMission($id, $goal) {
    try {
        $body = @{ id = $id; goal = $goal } | ConvertTo-Json
        Invoke-RestMethod "$base/api/mission/assign" -Method POST -Headers @{Authorization='Bearer local-verify'} `
            -ContentType 'application/json' -Body $body -TimeoutSec 20 | Out-Null
        return $true
    } catch { return $false }
}

# ---- the quantity-based phases -------------------------------------------
# train : 60 items (short self-mod + long completion missions + test
#         questions) -> roughly 2 hours of GPU work per round.
# test  : one MMLU eval (40 questions) -> one score record.
# The long missions complete during the train phase and drive adoptElite
# (the evolution), so evolution is exercised inside the train phase.
$shortGoals = @(
    'clarify the surpriseema expected behaviour in active_inference.cpp',
    'add a test for the empty vector in normalizeVector',
    'fix the mission pressure comment in mission_layer.md',
    'document the tokenizer stem fallback in emotion_system.hpp',
    'make the plannedEditCount lround comment exact',
    'add a guard for n<=0 in plannedEditCount'
)
$longGoals = @(
    'write a detailed 1500-character analysis of the active inference loop and its failure modes',
    'write a 2000-character tutorial on the replica trace format and the force identification'
)

Log 'quantity-based supervisor starting'
$phase = 'train'
$phaseDone = 0
$round = 0
$trainItems = 60
$testItems = 40
$item = 0
while ($true) {
    try {
        # follow the wrapper's rotated port
        if (Test-Path $portFile) { $p2 = (Get-Content $portFile -Raw).Trim(); if ($p2) { $base = "http://127.0.0.1:$p2" } }
        if ($item -eq 0 -or ($item % 5) -eq 0) { HealthCheck }
        switch ($phase) {
            'train' {
                $round++
                # Backpressure + recycle: missions do not auto-complete (the
                # 8B almost never emits {"done":true}), so keep at most 6
                # Running and retire the oldest ones via /api/mission/report
                # (goalAchieved=false) before assigning new work.  Without this
                # the running set grew to thousands and bloated the state.
                $running = 0
                $runIds = @()
                try {
                    $st = Invoke-RestMethod "$base/api/mission/status" -Headers @{Authorization='Bearer local-verify'} -TimeoutSec 10
                    $runIds = @($st.result.missions | Where-Object { $_.stats.mission.state -eq 1 } | ForEach-Object { $_.id })
                    $running = $runIds.Count
                } catch {}
                $oks = 0
                if ($running -ge 6) {
                    # retire the oldest (sorted by id round) to make room
                    $old = @($runIds | Sort-Object { [int](($_ -split '-')[1]) } | Select-Object -First ($running - 2))
                    $running = $running - $old.Count
                    foreach ($rid in $old) {
                        try {
                            Invoke-RestMethod "$base/api/mission/report" -Method POST -Headers @{Authorization='Bearer local-verify'} `
                                -ContentType 'application/json' -Body (@{missionId=$rid;goalAchieved=$false;summary="auto-retired"}|ConvertTo-Json) -TimeoutSec 15 | Out-Null
                        } catch {}
                    }
                }
                if ($running -lt 6) {
                    for ($b = 0; $b -lt 2; $b++) {
                        $n = $phaseDone + $b
                        $isLong = ($n % 5 -eq 4)   # every fifth item is a long mission
                        $goal = if ($isLong) { $longGoals[$n % $longGoals.Count] } else { $shortGoals[$n % $shortGoals.Count] }
                        # The iteration tag changes the field text so the expert
                        # re-arms (it trains on a CHANGED goal, throttled 5 min).
                        if (AssignMission "tr-$round-$n" "SELF-MOD: $goal [iter $round-$n]") { $oks++ }
                    }
                }
                try {
                    Invoke-RestMethod "$base/api/cognition/autonomy/loop" -Method POST -Headers @{Authorization='Bearer local-verify'} `
                        -ContentType 'application/json' -Body '{"action":"start"}' -TimeoutSec 20 | Out-Null
                } catch {}
                # Parallel chats (fill the remaining slots while the missions run).
                $jobs = @()
                for ($c = 0; $c -lt 1; $c++) {
                    $q = "Question $round-$c : what is $((($round * 60 + $c) % 20) + 1) times 3? Answer with the number."
                    $jobs += Start-Job -ScriptBlock {
                        param($m, $s)
                        try {
                            Invoke-RestMethod "$base/api/chat" -Method POST -Headers @{Authorization='Bearer local-verify'} `
                                -ContentType 'application/json' -Body (@{message=$m;sessionId=$s;maxTokens=200}|ConvertTo-Json) -TimeoutSec 90 | Out-Null
                        } catch {}
                    } -ArgumentList $q, "chat-$round-$c"
                }
                $jobs | Wait-Job -Timeout 30 | Out-Null
                $jobs | Remove-Job -Force
                $phaseDone += 2
                $item += 2
                Add-Content -Path $trainLog -Value ((Get-Date -Format 'yyyy-MM-dd HH:mm:ss') + " phase=train round=$round batch=2 assigned=$oks chats=3") -Encoding utf8
                if ($phaseDone -ge $trainItems) { Log "train phase complete ($phaseDone items)"; $phase = 'test'; $phaseDone = 0 }
            }
            'test' {
                try {
                    $out = & (Join-Path $repo 'Python314\python.exe') (Join-Path $repo 'tools\mmlu_subset_eval.py') --n $testItems 2>&1 | Out-String
                    $m = [regex]::Match($out, 'baseline mmlu subset: (\d+)/(\d+) = ([\d\.]+)')
                    if ($m.Success) {
                        $rec = @{ ts = (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'); correct = [int]$m.Groups[1].Value; total = [int]$m.Groups[2].Value; score = [double]$m.Groups[3].Value } | ConvertTo-Json -Compress
                        Add-Content -Path $mmluHist -Value $rec -Encoding utf8
                        Log "mmlu $($m.Value)"
                    } else { Log 'mmlu parse failed' }
                } catch { Log "mmlu err: $($_.Exception.Message)" }
                $phaseDone++
                $item++
                if ($phaseDone -ge 1) { $phase = 'train'; $phaseDone = 0 }
            }
        }
    } catch {
        Log "supervisor exception: $($_.Exception.Message)"
    }
}
































