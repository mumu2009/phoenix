# tools/rows_288_window.ps1 - the 288-run rows confirmation, cut into 2 h windows.
#
# What it runs (pre-registered in doc/v10.1/rows_288_window_prereg_20261201.md):
#   24 memo missions x 4 reps x 3 arms (BOTH, ROWS, PROMPT) = 288 mission-runs.
#   The two decision arms are BOTH and PROMPT (24 x 4 x 2 = 192 runs); the ROWS
#   arm is the third, control-bearing arm that makes the bank 288.  Both sizes
#   are supported; the decision is always computed on -DecisionArms only.
#
# The unit of work is one frozen-rig arm run: `run_arm.ps1 -Arm <A> -Rep <n>`
# over a mission chunk (the rig has no per-mission flag, so the chunk is written
# into the staged iso as missions.json).  One unit at 8 missions x 1 mission-loop
# cycle measured 3.6-5.4 min wall on the frozen rig (mean 4.50 min = 33.75 s per
# mission-run), so 24 missions is ~13.5 min per (arm, rep) and ~54 min per arm:
# an arm fits inside a 2 h window, and the whole bank is ~2.7 h => 2 windows.
# If a unit is estimated above -ChunkBudgetMin, the chunk is split at mission
# boundaries (each chunk gets its own iso dir, so mission sets never collide).
#
# Everything is resumable: the ledger (rows_288_ledger.jsonl) is append-only and
# -Resume skips every unit already recorded as ok.  Scoring is re-derived from
# deliverables.json each time, so a resumed window cannot double-count.
#
# Windows PowerShell 5.1 compatible.  No compile, no production process, no
# git.  The rig's units backend is the frozen CPU one (127.0.0.1:5106, -ngl 0),
# so a window needs 0 MiB of VRAM; this script never starts or stops it.
param(
    [int]$Minutes = 110,
    [int]$HardStopMin = 115,
    [switch]$Resume,
    [switch]$DryRun,
    [switch]$Status,
    [switch]$Freeze,
    [switch]$Force,
    [switch]$Json,
    [string]$RigDir = '',
    [string]$WorkDir = '',
    [string]$MissionsFile = '',
    [string]$MatricesDir = '',
    [string]$Arms = 'BOTH,ROWS,PROMPT',
    [string]$DecisionArms = 'BOTH,PROMPT',
    [int]$Reps = 4,
    [int]$TargetTicks = 1,
    [int]$Port = 5127,
    [string]$ServerUrl = 'http://127.0.0.1:5106',
    [string]$Profile = 'rows_relevance_units',
    [int]$MissionsPerChunk = 0,
    [int]$ChunkBudgetMin = 100,
    [double]$PerMissionSec = 33.75,
    [int]$MissionsRequired = 24,
    [int]$Boot = 10000,
    [int]$Seed = 20261125,
    [int]$MaxUnits = 0,
    [switch]$AllowUnderpowered,
    [switch]$RequireFullReps,
    [switch]$NoServerCheck,
    [string]$ReplayPerMission = ''
)
$ErrorActionPreference = 'Stop'

$root = Split-Path -Parent $PSScriptRoot
if (-not (Test-Path -LiteralPath (Join-Path $root 'tools'))) { throw ('cannot resolve the repo root from ' + $PSScriptRoot) }
function Resolve-Under {
    param([string]$P, [string]$Base)
    if (-not $P) { return $P }
    if ([IO.Path]::IsPathRooted($P)) { return [IO.Path]::GetFullPath($P) }
    return [IO.Path]::GetFullPath((Join-Path $Base $P))
}
if (-not $RigDir) { $RigDir = Join-Path $root 'build\tmp\rows_relevance_20261125' }
if (-not $WorkDir) { $WorkDir = Join-Path $root 'build\tmp\rows_288_window' }
if (-not $MissionsFile) { $MissionsFile = Join-Path $RigDir 'missions.json' }
if (-not $MatricesDir) { $MatricesDir = Join-Path $RigDir 'matrices' }
$RigDir = Resolve-Under -P $RigDir -Base $root
$WorkDir = Resolve-Under -P $WorkDir -Base $root
$MissionsFile = Resolve-Under -P $MissionsFile -Base $root
$MatricesDir = Resolve-Under -P $MatricesDir -Base $root
if ($ReplayPerMission) { $ReplayPerMission = Resolve-Under -P $ReplayPerMission -Base $root }
$ledgerPath = Join-Path $WorkDir 'rows_288_ledger.jsonl'
$progressPath = Join-Path $WorkDir 'rows_288_progress.json'
$summaryPath = Join-Path $WorkDir 'rows_288_summary.json'
$csvPath = Join-Path $WorkDir 'rows_288_per_mission.csv'
$decisionPath = Join-Path $WorkDir 'rows_288_decision.md'
$runLog = Join-Path $WorkDir 'rows_288_window.log'
$schema = 'phoenix.rows288.window.v1'
$preregDecision = 'mission-cluster bootstrap 95% CI lower of (BOTH - PROMPT) > 0 => default-on justified'

function Write-Utf8All {
    param([string]$Path, [string]$Text)
    $dir = Split-Path -Parent $Path
    if ($dir -and -not (Test-Path -LiteralPath $dir)) { New-Item -ItemType Directory -Force -Path $dir | Out-Null }
    $enc = New-Object System.Text.UTF8Encoding($false)
    [IO.File]::WriteAllText($Path, $Text, $enc)
}
function Add-Utf8Line {
    param([string]$Path, [string]$Line)
    $dir = Split-Path -Parent $Path
    if ($dir -and -not (Test-Path -LiteralPath $dir)) { New-Item -ItemType Directory -Force -Path $dir | Out-Null }
    $enc = New-Object System.Text.UTF8Encoding($false)
    [IO.File]::AppendAllText($Path, ($Line + "`r`n"), $enc)
}
function Note {
    param([string]$Message, [string]$Level = 'INFO')
    $line = ('{0} [{1}] {2}' -f (Get-Date).ToString('o'), $Level, $Message)
    Write-Host $line
    try { Add-Utf8Line -Path $runLog -Line $line } catch { }
}
function Read-JsonFile {
    param([string]$Path)
    if (-not (Test-Path -LiteralPath $Path)) { return $null }
    try { return (Get-Content -LiteralPath $Path -Raw -Encoding utf8 | ConvertFrom-Json) } catch { return $null }
}
function Get-Percentile {
    param([double[]]$Sorted, [double]$P)
    if ($null -eq $Sorted -or $Sorted.Count -eq 0) { return 0.0 }
    if ($Sorted.Count -eq 1) { return $Sorted[0] }
    $pos = $P * ($Sorted.Count - 1)
    $lo = [int][math]::Floor($pos)
    $hi = [int][math]::Ceiling($pos)
    if ($lo -eq $hi) { return $Sorted[$lo] }
    $frac = $pos - $lo
    return $Sorted[$lo] + ($Sorted[$hi] - $Sorted[$lo]) * $frac
}
function Get-ClusterBootstrap {
    param([double[]]$Deltas, [int]$BootCount = 10000, [int]$SeedValue = 20261125)
    $n = $Deltas.Count
    $point = 0.0
    foreach ($d in $Deltas) { $point += $d }
    $point = $point / $n
    $rng = New-Object System.Random($SeedValue)
    $means = New-Object 'double[]' $BootCount
    $gt0 = 0
    $eq0 = 0
    for ($b = 0; $b -lt $BootCount; $b++) {
        $s = 0.0
        for ($i = 0; $i -lt $n; $i++) { $s += $Deltas[$rng.Next($n)] }
        $m = $s / $n
        $means[$b] = $m
        if ($m -gt 0) { $gt0++ }
        elseif ($m -eq 0) { $eq0++ }
    }
    [Array]::Sort($means)
    # Deltas are already in percentage points; the interval is in pp too.
    return [pscustomobject]@{
        clusters = $n
        boot = $BootCount
        seed = $SeedValue
        point_pp = [math]::Round($point, 2)
        ci_low_pp = [math]::Round((Get-Percentile $means 0.025), 2)
        ci_high_pp = [math]::Round((Get-Percentile $means 0.975), 2)
        median_pp = [math]::Round((Get-Percentile $means 0.5), 2)
        draws_gt0_frac = [math]::Round($gt0 / $BootCount, 4)
        draws_eq0_frac = [math]::Round($eq0 / $BootCount, 4)
    }
}

# ------------------------------------------------------------------ inputs
if (-not (Test-Path -LiteralPath $WorkDir)) { New-Item -ItemType Directory -Force -Path $WorkDir | Out-Null }
$notes = New-Object System.Collections.Generic.List[string]

if ($ReplayPerMission) {
    # Verification-only mode: feed a frozen per_mission.csv through the same
    # aggregation + cluster bootstrap used for the decision.  No GPU, no run.
    if (-not (Test-Path -LiteralPath $ReplayPerMission)) { throw ('no such csv: ' + $ReplayPerMission) }
    $rows = @(Import-Csv -LiteralPath $ReplayPerMission)
    $byMission = @{}
    foreach ($r in $rows) {
        $mid = [string]$r.mission
        if (-not $byMission.ContainsKey($mid)) { $byMission[$mid] = New-Object System.Collections.Generic.List[double] }
        $delta = ([double]$r.BOTH - [double]$r.PROMPT) * 100.0
        $byMission[$mid].Add($delta)
    }
    $deltas = New-Object 'double[]' $byMission.Count
    $i = 0
    foreach ($k in ($byMission.Keys | Sort-Object)) {
        $vals = $byMission[$k].ToArray()
        $sum = 0.0
        foreach ($v in $vals) { $sum += $v }
        $deltas[$i] = $sum / $vals.Count
        $i++
    }
    $bs = Get-ClusterBootstrap -Deltas $deltas -BootCount $Boot -SeedValue $Seed
    Write-Host ('REPLAY ' + $ReplayPerMission)
    Write-Host ('  missions(clusters) : ' + $bs.clusters)
    Write-Host ('  point (BOTH-PROMPT): {0} pp' -f $bs.point_pp)
    Write-Host ('  cluster CI         : [{0}, {1}] pp' -f $bs.ci_low_pp, $bs.ci_high_pp)
    Write-Host ('  draws > 0          : {0}   draws == 0: {1}' -f $bs.draws_gt0_frac, $bs.draws_eq0_frac)
    Write-Host ('  decision rule      : ' + $preregDecision)
    if ($bs.ci_low_pp -gt 0) { Write-Host '  VERDICT            : DEFAULT-ON JUSTIFIED' } else { Write-Host '  VERDICT            : NOT JUSTIFIED (CI lower <= 0)' }
    if ($Json) { $bs | ConvertTo-Json -Depth 6 }
    exit 0
}

$rigRunner = Join-Path $RigDir 'run_arm.ps1'
$missions = @(Read-JsonFile -Path $MissionsFile)
if ($missions.Count -eq 0) {
    if (Test-Path -LiteralPath $MissionsFile) {
        $raw = Get-Content -LiteralPath $MissionsFile -Raw -Encoding utf8
        $missions = @($raw | ConvertFrom-Json)
    }
}
$armList = @($Arms -split ',' | ForEach-Object { $_.Trim().ToUpperInvariant() } | Where-Object { $_ })
$decisionList = @($DecisionArms -split ',' | ForEach-Object { $_.Trim().ToUpperInvariant() } | Where-Object { $_ })

$missionIds = @($missions | ForEach-Object { [string]$_.id })
$profilePath = Join-Path $root ('config\research\' + $Profile + '.json')

# ------------------------------------------------------------------ ledger
function Get-LedgerRows {
    if (-not (Test-Path -LiteralPath $ledgerPath)) { return @() }
    $out = New-Object System.Collections.Generic.List[object]
    foreach ($line in (Get-Content -LiteralPath $ledgerPath -Encoding utf8)) {
        if (-not $line -or -not $line.Trim()) { continue }
        try { $out.Add(($line | ConvertFrom-Json)) } catch { }
    }
    return $out.ToArray()
}
function Get-DoneKeys {
    param($Rows)
    $done = @{}
    foreach ($r in @($Rows)) {
        if ([string]$r.status -ne 'ok') { continue }
        $key = ('{0}|{1}|{2}' -f $r.arm, $r.rep, $r.chunk)
        $done[$key] = $r
    }
    return $done
}
$ledgerRows = @(Get-LedgerRows)
$doneKeys = Get-DoneKeys -Rows $ledgerRows

# ------------------------------------------------------------------ plan
$perUnitMissions = $MissionsPerChunk
if ($perUnitMissions -le 0) { $perUnitMissions = $missionIds.Count }
$estPerUnitMin = [math]::Round(($perUnitMissions * $PerMissionSec) / 60.0, 2)
if ($estPerUnitMin -gt $ChunkBudgetMin -and $missionIds.Count -gt 1) {
    $perUnitMissions = [int][math]::Floor(($ChunkBudgetMin * 60.0) / $PerMissionSec)
    if ($perUnitMissions -lt 1) { $perUnitMissions = 1 }
    $estPerUnitMin = [math]::Round(($perUnitMissions * $PerMissionSec) / 60.0, 2)
}
$chunks = New-Object System.Collections.Generic.List[object]
$ci = 0
for ($start = 0; $start -lt $missionIds.Count; $start += $perUnitMissions) {
    $end = [math]::Min($start + $perUnitMissions - 1, $missionIds.Count - 1)
    $ids = @($missionIds[$start..$end])
    $chunks.Add([pscustomobject]@{ index = $ci; missions = $ids; count = $ids.Count })
    $ci++
}
$units = New-Object System.Collections.Generic.List[object]
foreach ($arm in $armList) {
    for ($rep = 1; $rep -le $Reps; $rep++) {
        foreach ($ch in $chunks) {
            $key = ('{0}|{1}|{2}' -f $arm, $rep, $ch.index)
            $units.Add([pscustomobject]@{
                    arm = $arm; rep = $rep; chunk = $ch.index; missions = $ch.missions
                    key = $key; done = $doneKeys.ContainsKey($key)
                })
        }
    }
}
$totalRuns = 0
foreach ($u in $units) { $totalRuns += $u.missions.Count }
$pending = @($units | Where-Object { -not $_.done })
$estTotalMin = [math]::Round($pending.Count * $estPerUnitMin, 1)
$estWindowCount = 0
if ($Minutes -gt 0) { $estWindowCount = [int][math]::Ceiling($estTotalMin / $Minutes) }

$rigExists = Test-Path -LiteralPath $rigRunner
$profileExists = Test-Path -LiteralPath $profilePath
$matricesExists = Test-Path -LiteralPath $MatricesDir
$underpowered = ($missionIds.Count -lt $MissionsRequired)

Write-Host ''
Write-Host '=========== ROWS-288 WINDOW PLAN ==========='
Write-Host ('  repo root        : ' + $root)
Write-Host ('  frozen rig       : {0} (run_arm.ps1 present={1})' -f $RigDir, $rigExists)
Write-Host ('  missions file    : {0}' -f $MissionsFile)
Write-Host ('  missions         : {0} (prereg needs {1}; underpowered={2})' -f $missionIds.Count, $MissionsRequired, $underpowered)
Write-Host ('  arms             : {0}   decision arms: {1}' -f ($armList -join ','), ($decisionList -join ','))
Write-Host ('  reps             : {0}   target ticks/rep: {1}' -f $Reps, $TargetTicks)
Write-Host ('  bank             : {0} mission-runs ({1} arms x {2} reps x {3} missions)' -f $totalRuns, $armList.Count, $Reps, $missionIds.Count)
Write-Host ('  units            : {0} total, {1} pending ({2} done)' -f $units.Count, $pending.Count, ($units.Count - $pending.Count))
Write-Host ('  chunking         : {0} missions/unit (~{1} min/unit by {2} s per mission-run)' -f $perUnitMissions, $estPerUnitMin, $PerMissionSec)
Write-Host ('  remaining effort : {0} min => {1} window(s) of {2} min' -f $estTotalMin, $estWindowCount, $Minutes)
Write-Host ('  units backend    : {0} (frozen CPU units server, -ngl 0, 0 MiB VRAM)' -f $ServerUrl)
Write-Host ('  work dir         : ' + $WorkDir)
Write-Host ('  decision rule    : ' + $preregDecision)
Write-Host '============================================'
Write-Host ''

$pre = New-Object System.Collections.Generic.List[string]
if (-not $rigExists) { $pre.Add('frozen rig run_arm.ps1 not found: ' + $rigRunner) }
if (-not $profileExists) { $pre.Add('rig profile not found: ' + $profilePath) }
if (-not $matricesExists) { $pre.Add('frozen row matrices not found: ' + $MatricesDir) }
if ($underpowered -and -not $AllowUnderpowered) { $pre.Add(('missions={0} < {1} required by the prereg (pass -AllowUnderpowered only for a pilot)' -f $missionIds.Count, $MissionsRequired)) }
foreach ($a in $armList) {
    if ($decisionList -contains $a) { continue }
    $notes.Add(('arm {0} is not a decision arm; it is recorded but not used in the verdict' -f $a))
}
foreach ($a in $decisionList) {
    if ($armList -notcontains $a) { $pre.Add(('decision arm {0} is not in -Arms' -f $a)) }
}
$serverOk = $false
if (-not $NoServerCheck) {
    try {
        $h = Invoke-RestMethod -Uri ($ServerUrl.TrimEnd('/') + '/health') -TimeoutSec 5 -ErrorAction Stop
        $serverOk = [bool]($h -and ([string]$h.status -eq 'ok'))
    } catch { $serverOk = $false }
    if (-not $serverOk) { $pre.Add(('units backend not healthy at {0}; start the frozen CPU units server first (0 MiB VRAM)' -f $ServerUrl)) }
}

if ($pre.Count -gt 0) {
    foreach ($p in $pre) { Note ('PRECONDITION ' + $p) 'ERROR' }
}

# ------------------------------------------------------------------ status
if ($Status) {
    $ok = @($ledgerRows | Where-Object { [string]$_.status -eq 'ok' })
    $bad = @($ledgerRows | Where-Object { [string]$_.status -ne 'ok' })
    $scored = 0
    foreach ($r in $ok) { $scored += @($r.per_mission).Count }
    Write-Host ''
    Write-Host 'ROWS-288 STATUS'
    Write-Host ('  ledger       : {0}' -f $ledgerPath)
    Write-Host ('  units done   : {0}/{1} (failed/aborted {2})' -f $ok.Count, $units.Count, $bad.Count)
    Write-Host ('  mission-runs scored: {0}/{1}' -f $scored, $totalRuns)
    $perArm = @{}
    foreach ($r in $ok) {
        $a = [string]$r.arm
        if (-not $perArm.ContainsKey($a)) { $perArm[$a] = 0 }
        $perArm[$a] = [int]$perArm[$a] + @($r.per_mission).Count
    }
    foreach ($k in ($perArm.Keys | Sort-Object)) { Write-Host ('    {0,-8} {1} mission-runs' -f $k, $perArm[$k]) }
    Write-Host ('  next pending : ' + $(if ($pending.Count -gt 0) { ('{0} rep{1} chunk{2} ({3} missions)' -f $pending[0].arm, $pending[0].rep, $pending[0].chunk, $pending[0].missions.Count) } else { 'none - bank complete' }))
    if (Test-Path -LiteralPath $summaryPath) { Write-Host ('  summary      : ' + $summaryPath) }
    if ($Json) { ([pscustomobject]@{ done_units = $ok.Count; total_units = $units.Count; scored_runs = $scored; total_runs = $totalRuns }) | ConvertTo-Json }
    exit 0
}

if ($DryRun) {
    Write-Host '---------------- DRYRUN (nothing executed) ----------------'
    Write-Host ('  would run    : {0} pending unit(s), ~{1} min, {2} unit(s) per window' -f $pending.Count, $estTotalMin, [int][math]::Floor($Minutes / [math]::Max(0.01, $estPerUnitMin)))
    $i = 0
    foreach ($u in $pending) {
        $i++
        if ($i -gt 6) { Write-Host ('    ... {0} more unit(s)' -f ($pending.Count - 6)); break }
        Write-Host ('    {0,-6} rep{1} chunk{2}: {3} missions ({4}..{5}) ~{6} min' -f $u.arm, $u.rep, $u.chunk, $u.missions.Count, $u.missions[0], $u.missions[$u.missions.Count - 1], $estPerUnitMin)
    }
    if ($pre.Count -gt 0) {
        Write-Host ''
        Write-Host '  WOULD REFUSE (this box has no frozen run artifacts / no units backend; -DryRun never fails on them):'
        $j = 0
        foreach ($p in $pre) { $j++; Write-Host ('    {0}. {1}' -f $j, $p) }
    } else {
        Write-Host '  preconditions: all green (a real run would proceed).'
    }
    if ($notes.Count -gt 0) { foreach ($n in $notes) { Write-Host ('  NOTE: ' + $n) } }
    Write-Host ('  would write  : {0}' -f $ledgerPath)
    Write-Host '  DRYRUN OK (no unit executed, no ledger row written)'
    exit 0
}

# ------------------------------------------------------------------ freeze
function Get-ScoredRows {
    param($Rows)
    $out = New-Object System.Collections.Generic.List[object]
    foreach ($r in @($Rows)) {
        if ([string]$r.status -ne 'ok') { continue }
        foreach ($pm in @($r.per_mission)) {
            $out.Add([pscustomobject]@{
                    mission = [string]$pm.mission
                    rep = [int]$r.rep
                    arm = [string]$r.arm
                    rate = [double]$pm.rate
                    strict_k = [int]$pm.strict_k
                    strict_n = [int]$pm.strict_n
                    chars = [int]$pm.chars
                    empty = [bool]$pm.empty
                })
        }
    }
    return $out.ToArray()
}
function Invoke-Freeze {
    param($Rows)
    $scored = @(Get-ScoredRows -Rows $Rows)
    $armsSeen = @($scored | ForEach-Object { $_.arm } | Sort-Object -Unique)
    $perArm = [ordered]@{}
    foreach ($a in $armsSeen) {
        $rs = @($scored | Where-Object { $_.arm -eq $a })
        $k = 0; $n = 0; $emptyN = 0
        foreach ($r in $rs) { $k += $r.strict_k; $n += $r.strict_n; if ($r.empty) { $emptyN++ } }
        $rate = 0.0
        if ($n -gt 0) { $rate = $k / $n }
        $perArm[$a] = [pscustomobject]@{
            mission_runs = $rs.Count
            strict_k = $k
            strict_n = $n
            strict_rate = [math]::Round($rate, 4)
            instrument_loss = $emptyN
            instrument_loss_frac = [math]::Round($emptyN / [math]::Max(1, $rs.Count), 4)
        }
    }
    # per (mission, rep) matrix and per-arm CSVs
    $csvLines = New-Object System.Collections.Generic.List[string]
    $csvLines.Add('mission,rep,' + (($armsSeen) -join ','))
    $missionsSeen = @($scored | ForEach-Object { $_.mission } | Sort-Object -Unique)
    foreach ($m in $missionsSeen) {
        $repsSeen = @($scored | Where-Object { $_.mission -eq $m } | ForEach-Object { $_.rep } | Sort-Object -Unique)
        foreach ($rp in $repsSeen) {
            $vals = New-Object System.Collections.Generic.List[string]
            foreach ($a in $armsSeen) {
                $hit = @($scored | Where-Object { $_.mission -eq $m -and $_.rep -eq $rp -and $_.arm -eq $a })
                if ($hit.Count -gt 0) { $vals.Add(('{0}' -f $hit[0].rate)) } else { $vals.Add('') }
            }
            $csvLines.Add(('{0},{1},{2}' -f $m, $rp, ($vals -join ',')))
        }
    }
    Write-Utf8All -Path $csvPath -Text (($csvLines -join "`r`n") + "`r`n")

    # cluster deltas for the pre-registered contrast
    $pair = @($decisionList)
    $cluster = New-Object System.Collections.Generic.List[object]
    if ($pair.Count -eq 2) {
        foreach ($m in $missionsSeen) {
            $deltas = New-Object System.Collections.Generic.List[double]
            $repsSeen = @($scored | Where-Object { $_.mission -eq $m } | ForEach-Object { $_.rep } | Sort-Object -Unique)
            foreach ($rp in $repsSeen) {
                $a1 = @($scored | Where-Object { $_.mission -eq $m -and $_.rep -eq $rp -and $_.arm -eq $pair[0] })
                $a2 = @($scored | Where-Object { $_.mission -eq $m -and $_.rep -eq $rp -and $_.arm -eq $pair[1] })
                if ($a1.Count -gt 0 -and $a2.Count -gt 0) { $deltas.Add(($a1[0].rate - $a2[0].rate) * 100.0) }
            }
            if ($deltas.Count -eq 0) { continue }
            if ($RequireFullReps -and $deltas.Count -lt $Reps) { continue }
            $sum = 0.0
            foreach ($d in $deltas) { $sum += $d }
            $cluster.Add([pscustomobject]@{ mission = $m; reps_used = $deltas.Count; delta_pp = [math]::Round($sum / $deltas.Count, 2) })
        }
    }
    $bs = $null
    if ($cluster.Count -ge 3) {
        $arr = New-Object 'double[]' $cluster.Count
        $ix = 0
        foreach ($c in $cluster) { $arr[$ix] = $c.delta_pp; $ix++ }
        $bs = Get-ClusterBootstrap -Deltas $arr -BootCount $Boot -SeedValue $Seed
    } elseif ($cluster.Count -gt 0) {
        $bs = [pscustomobject]@{ clusters = $cluster.Count; boot = 0; seed = $Seed; point_pp = 0; ci_low_pp = 0; ci_high_pp = 0; median_pp = 0; draws_gt0_frac = 0; draws_eq0_frac = 0 }
    }
    $verdict = 'NOT-EVALUABLE'
    if ($bs) {
        if ($bs.clusters -lt $MissionsRequired -and -not $AllowUnderpowered) { $verdict = 'NOT-EVALUABLE-UNDERPOWERED' }
        elseif ($bs.ci_low_pp -gt 0) { $verdict = 'DEFAULT-ON-JUSTIFIED' }
        else { $verdict = 'NOT-JUSTIFIED' }
    }
    $summary = [pscustomobject]@{
        schema = $schema
        frozen_at = (Get-Date).ToUniversalTime().ToString('o')
        missions_file = $MissionsFile
        missions = $missionsSeen.Count
        missions_required = $MissionsRequired
        arms = $armsSeen
        decision_arms = $pair
        reps = $Reps
        target_ticks = $TargetTicks
        units_ok = @($Rows | Where-Object { [string]$_.status -eq 'ok' }).Count
        mission_runs = $scored.Count
        per_arm = $perArm
        cluster = $cluster.ToArray()
        bootstrap = $bs
        decision_rule = $preregDecision
        verdict = $verdict
        ci_low_gt_0 = [bool]($bs -and $bs.ci_low_pp -gt 0)
        csv = $csvPath
    }
    Write-Utf8All -Path $summaryPath -Text ($summary | ConvertTo-Json -Depth 20)

    $md = New-Object System.Collections.Generic.List[string]
    $md.Add('# Rows-288 decision (frozen ' + (Get-Date).ToUniversalTime().ToString('o') + ')')
    $md.Add('')
    $md.Add('- rule: ' + $preregDecision)
    $md.Add(('- missions: {0} (required {1}), arms: {2}, reps planned: {3}, mission-runs: {4}' -f $missionsSeen.Count, $MissionsRequired, ($armsSeen -join ' '), $Reps, $scored.Count))
    $md.Add('')
    $md.Add('| arm | mission-runs | strict k/n | rate | instrument losses |')
    $md.Add('|---|---:|---:|---:|---:|')
    foreach ($a in $armsSeen) {
        $s = $perArm[$a]
        $md.Add(('| {0} | {1} | {2}/{3} | {4} | {5} ({6}) |' -f $a, $s.mission_runs, $s.strict_k, $s.strict_n, $s.strict_rate, $s.instrument_loss, $s.instrument_loss_frac))
    }
    if ($bs) {
        $md.Add('')
        $md.Add(('Point {0} pp, mission-cluster CI [{1}, {2}] pp, {3} clusters, {4} draws, seed {5}.' -f $bs.point_pp, $bs.ci_low_pp, $bs.ci_high_pp, $bs.clusters, $bs.boot, $bs.seed))
        $md.Add('')
        $md.Add('| mission | reps used | delta pp |')
        $md.Add('|---|---:|---:|')
        foreach ($c in $cluster) { $md.Add(('| {0} | {1} | {2} |' -f $c.mission, $c.reps_used, $c.delta_pp)) }
    }
    $md.Add('')
    $md.Add('**VERDICT: ' + $verdict + '**')
    Write-Utf8All -Path $decisionPath -Text (($md -join "`r`n") + "`r`n")

    Write-Host ''
    Write-Host '================ ROWS-288 SUMMARY ================'
    Write-Host ('  units ok      : {0}/{1}' -f $summary.units_ok, $units.Count)
    Write-Host ('  mission-runs  : {0}' -f $scored.Count)
    foreach ($a in $armsSeen) {
        $s = $perArm[$a]
        Write-Host ('  {0,-8}      : {1}/{2} = {3}  losses={4}' -f $a, $s.strict_k, $s.strict_n, $s.strict_rate, $s.instrument_loss)
    }
    if ($bs) {
        Write-Host ('  delta ({0}-{1}) : {2} pp, cluster CI [{3}, {4}] pp over {5} missions' -f $pair[0], $pair[1], $bs.point_pp, $bs.ci_low_pp, $bs.ci_high_pp, $bs.clusters)
    }
    Write-Host ('  VERDICT       : ' + $verdict)
    Write-Host ('  artifacts     : {0}' -f $summaryPath)
    Write-Host ('                  {0}' -f $decisionPath)
    Write-Host ('                  {0}' -f $csvPath)
    Write-Host '=================================================='
    return $summary
}

if ($Freeze) {
    if ($ledgerRows.Count -eq 0) { Write-Host 'no ledger rows yet: nothing to freeze.'; exit 0 }
    [void](Invoke-Freeze -Rows $ledgerRows)
    exit 0
}

# ------------------------------------------------------------------ run
if ($pre.Count -gt 0) {
    Note 'refusing the window: preconditions failed (fail-closed).' 'ERROR'
    exit 2
}
$existing = @($units | Where-Object { -not $_.done })
if ($existing.Count -eq 0) {
    Write-Host 'bank already complete in the ledger; freezing.'
    [void](Invoke-Freeze -Rows (Get-LedgerRows))
    exit 0
}
if ($ledgerRows.Count -gt 0 -and -not $Resume) {
    Write-Host ('A ledger already exists with {0} unit row(s). Re-run with -Resume to continue (or -Force ... not supported for the bank).' -f $ledgerRows.Count)
    Write-Host ('Ledger: ' + $ledgerPath)
    exit 0
}

Note ('=== rows-288 window start reps={0} arms={1} units_pending={2} budget={3}min hardstop={4}min ===' -f $Reps, ($armList -join ','), $existing.Count, $Minutes, $HardStopMin)

# stage the rig once: a copy of run_arm.ps1 with the repo root pinned and the
# arm dir flattened by one level (see below)
$stageDir = Join-Path $WorkDir 'rig'
if (-not (Test-Path -LiteralPath $stageDir)) { New-Item -ItemType Directory -Force -Path $stageDir | Out-Null }
$stagedRunner = Join-Path $stageDir 'run_arm.ps1'
$srcText = Get-Content -LiteralPath $rigRunner -Raw -Encoding utf8
# NOTE 2026-12-01: the pattern must be a single-quoted PowerShell string; a
# double-quoted one interpolates $root into the regex ("...\E:\079\..." is an
# invalid escape).  The replacement escapes '$' so .NET writes '$root' literally.
$rootPattern = '(?m)^[ \t]*\$root[ \t]*=[ \t]*''[^'']*''[ \t]*$'
$rootReplacement = ('$root = ' + "'" + $root + "'").Replace('$', '$$')
$patched = [regex]::Replace($srcText, $rootPattern, $rootReplacement)
$rootChanged = ($patched -ne $srcText)
# NOTE 2026-12-01: the shipped gateway resolves config/phoenix.json by walking
# at most 6 ancestors of its exe/cwd.  The rig's own `runs/<ARM>-r<rep>` layout
# is 5 deep under the repo, so it reaches the root; this tool's per-chunk iso
# dir added a 6th level and the gateway aborted ("Phoenix config not found").
# Drop the `runs` level in the STAGED COPY only (the frozen rig is untouched),
# keeping one iso dir per chunk so mission sets still never collide.
$armDirFrom = '$armDir = Join-Path $iso "runs\$armName"'
$armDirTo = '$armDir = Join-Path $iso $armName'
$armDirChanged = $patched.Contains($armDirFrom)
if ($armDirChanged) { $patched = $patched.Replace($armDirFrom, $armDirTo) }
$patchedCount = 0
if ($rootChanged) { $patchedCount++ }
if ($armDirChanged) { $patchedCount++ }
Write-Utf8All -Path $stagedRunner -Text $patched
$srcSha = (Get-FileHash -LiteralPath $rigRunner -Algorithm SHA256).Hash
$stagedSha = (Get-FileHash -LiteralPath $stagedRunner -Algorithm SHA256).Hash
$stageInfo = [pscustomobject]@{
    schema = 'phoenix.rows288.stage.v1'
    source = $rigRunner
    staged = $stagedRunner
    source_sha256 = $srcSha
    staged_sha256 = $stagedSha
    substitution = 'pinned $root to the resolved repo root and dropped the runs\ level from $armDir so the gateway root search reaches the repo; per-chunk iso dirs are unchanged'
    substitutions = $patchedCount
    root_rewritten = $rootChanged
    arm_dir_flattened = $armDirChanged
    staged_at = (Get-Date).ToUniversalTime().ToString('o')
}
Write-Utf8All -Path (Join-Path $stageDir 'stage.json') -Text ($stageInfo | ConvertTo-Json -Depth 10)
if ($patchedCount -eq 0) { Note 'staged run_arm.ps1 needed no substitution (already parameterized?)' 'WARN' }
else { Note ('staged run_arm.ps1: sha {0} -> {1} (root_rewritten={2}, arm_dir_flattened={3})' -f $srcSha.Substring(0, 12), $stagedSha.Substring(0, 12), $rootChanged, $armDirChanged) }

$sw = [Diagnostics.Stopwatch]::StartNew()
$hardStopSec = $HardStopMin * 60
$budgetSec = $Minutes * 60
$ran = 0
$failures = 0
foreach ($u in $pending) {
    $elapsed = $sw.Elapsed.TotalSeconds
    if ($elapsed -ge $budgetSec) { Note ('window budget ({0} min) reached; stopping before unit {1} rep{2}' -f $Minutes, $u.arm, $u.rep); break }
    if ($elapsed -ge $hardStopSec) { Note 'HARD STOP reached' 'WARN'; break }
    if ($MaxUnits -gt 0 -and $ran -ge $MaxUnits) { Note ('MaxUnits={0} reached' -f $MaxUnits); break }
    if (($elapsed + ($estPerUnitMin * 60)) -gt $hardStopSec) { Note ('not enough time for another unit ({0:F0}s left, {1} min needed); stopping cleanly' -f ($hardStopSec - $elapsed), $estPerUnitMin); break }

    # NOTE 2026-12-01: fail-closed cleanup of this bank's OWN leftover gateway.
    # A gateway that stalls in the mission plugin-offer stage can survive the
    # rig's Stop-Process; the next unit's /api/health check would then attach to
    # that OLD instance and never run.  Kill every phoenix_rel.exe under this
    # work dir only (production is phoenix_main.exe on other ports, never
    # touched) and wait for $Port to be free; refuse if a foreign process holds it.
    for ($cleanTry = 0; $cleanTry -lt 6; $cleanTry++) {
        $leftover = @(Get-Process -Name phoenix_rel -ErrorAction SilentlyContinue | Where-Object {
                $_.Path -and $_.Path.StartsWith($WorkDir, [StringComparison]::OrdinalIgnoreCase)
            })
        foreach ($lp in $leftover) { try { Stop-Process -Id $lp.Id -Force -ErrorAction Stop } catch { } }
        $holders = @(Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue | Select-Object -ExpandProperty OwningProcess -Unique)
        foreach ($hp in $holders) {
            $hproc = Get-Process -Id $hp -ErrorAction SilentlyContinue
            if ($hproc -and $hproc.Path -and $hproc.Path.StartsWith($WorkDir, [StringComparison]::OrdinalIgnoreCase)) {
                try { Stop-Process -Id $hp -Force -ErrorAction Stop } catch { }
            }
        }
        if ($leftover.Count -eq 0 -and $holders.Count -eq 0) { break }
        Start-Sleep -Seconds 2
    }
    if (@(Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue).Count -gt 0) {
        Note ('port {0} still held before unit {1} rep{2} chunk{3} by a non-bank process; refusing to attach' -f $Port, $u.arm, $u.rep, $u.chunk) 'ERROR'
        break
    }

    # derive the rig's iso name from this work dir (default work dir keeps the
    # documented 'rows_288_window\iso-<k>' name; a separate smoke work dir no
    # longer writes into the bank's iso tree)
    $isoName = (Split-Path -Leaf $WorkDir) + '\iso-' + $u.chunk
    $isoDir = Join-Path $WorkDir ('iso-' + $u.chunk)
    if (-not (Test-Path -LiteralPath $isoDir)) { New-Item -ItemType Directory -Force -Path $isoDir | Out-Null }
    $chunkMissions = @($missions | Where-Object { $u.missions -contains [string]$_.id })
    Write-Utf8All -Path (Join-Path $isoDir 'missions.json') -Text ($chunkMissions | ConvertTo-Json -Depth 10)
    if (-not (Test-Path -LiteralPath (Join-Path $isoDir 'matrices'))) {
        New-Item -ItemType Directory -Force -Path (Join-Path $isoDir 'matrices') | Out-Null
    }
    if (Test-Path -LiteralPath $MatricesDir) { Copy-Item (Join-Path $MatricesDir '*') (Join-Path $isoDir 'matrices') -Force -ErrorAction SilentlyContinue }
    $rigRelExe = Join-Path $RigDir 'phoenix_rel.exe'
    if ((Test-Path -LiteralPath $rigRelExe) -and -not (Test-Path -LiteralPath (Join-Path $isoDir 'phoenix_rel.exe'))) {
        Copy-Item -LiteralPath $rigRelExe -Destination (Join-Path $isoDir 'phoenix_rel.exe') -Force
    }

    $estThis = [math]::Round(($u.missions.Count * $PerMissionSec) / 60.0, 2)
    $timeoutMin = [int][math]::Ceiling($estThis * 3 + 10)
    if ($timeoutMin -lt 20) { $timeoutMin = 20 }
    if ($timeoutMin -gt 40) { $timeoutMin = 40 }
    Note ('unit arm={0} rep={1} chunk={2} missions={3} est={4}min timeout={5}min' -f $u.arm, $u.rep, $u.chunk, $u.missions.Count, $estThis, $timeoutMin)

    $t0 = Get-Date
    $shell = 'powershell.exe'
    $cmdCmd = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
    if (Test-Path -LiteralPath $cmdCmd) { $shell = $cmdCmd }
    $unitArgs = @(
        '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', ('"' + $stagedRunner + '"'),
        '-Arm', $u.arm, '-Rep', ([string]$u.rep), '-Port', ([string]$Port),
        '-TargetTicks', ([string]$TargetTicks), '-TimeoutMin', ([string]$timeoutMin),
        '-IsoName', ('"' + $isoName + '"'), '-ServerUrl', $ServerUrl, '-Profile', $Profile
    ) -join ' '
    # capture the unit shell's own stdout/stderr so a run_arm exception is not lost
    $unitLogDir = Join-Path $WorkDir 'logs'
    if (-not (Test-Path -LiteralPath $unitLogDir)) { New-Item -ItemType Directory -Force -Path $unitLogDir | Out-Null }
    $unitOut = Join-Path $unitLogDir ('unit-' + $u.arm + '-r' + $u.rep + '-c' + $u.chunk + '.out.log')
    $unitErr = Join-Path $unitLogDir ('unit-' + $u.arm + '-r' + $u.rep + '-c' + $u.chunk + '.err.log')
    $p = Start-Process -FilePath $shell -ArgumentList $unitArgs -WorkingDirectory $root -PassThru -WindowStyle Hidden -RedirectStandardOutput $unitOut -RedirectStandardError $unitErr
    $p.WaitForExit()
    $exit = $p.ExitCode
    $sec = [math]::Round(((Get-Date) - $t0).TotalSeconds, 1)
    # The staged runner is flattened by one level (see the stage block) so the
    # gateway's 6-ancestor config search still reaches the repo root.
    $armDir = Join-Path $isoDir ($u.arm + '-r' + $u.rep)
    $verify = Read-JsonFile -Path (Join-Path $armDir 'arm_verify.json')
    # NOTE 2026-12-01: Start-Process with redirected stdio can leave ExitCode
    # null in Windows PowerShell 5.1.  The rig's arm_verify.valid is the
    # authoritative gate (it checks ticks, delivery, crash, assignments); only
    # fall back to it when the shell did not report a code.
    if ($null -eq $exit) { $exit = if ($verify -and [bool]$verify.valid) { 0 } else { 1 } }
    $delivs = @(Read-JsonFile -Path (Join-Path $armDir 'deliverables.json'))

    $perMission = New-Object System.Collections.Generic.List[object]
    foreach ($mid in $u.missions) {
        $def = @($missions | Where-Object { [string]$_.id -eq $mid })[0]
        $text = ''
        foreach ($d in $delivs) {
            if ([string]$d.id -eq $mid) {
                if ($d.text -and $d.text.value) { $text = [string]$d.text.value }
                break
            }
        }
        if (-not $text) {
            $wp = Join-Path $armDir ('runtime_store\mission_workspace\' + $mid + '\deliverable.md')
            if (Test-Path -LiteralPath $wp) { $text = Get-Content -LiteralPath $wp -Raw -Encoding utf8 }
        }
        if (-not $text) { $text = '' }
        $strictK = 0
        $checks = @($def.checks)
        foreach ($c in $checks) {
            $v = [string]$c.value
            if ($v -and $text.ToLowerInvariant().Contains($v.ToLowerInvariant())) { $strictK++ }
        }
        $n = $checks.Count
        $rate = 0.0
        if ($n -gt 0) { $rate = $strictK / $n }
        $perMission.Add([pscustomobject]@{
                mission = $mid
                strict_k = $strictK
                strict_n = $n
                rate = [math]::Round($rate, 4)
                chars = $text.Length
                empty = [bool]($text.Length -eq 0)
                strict_bits = (($checks | ForEach-Object { $cv = [string]$_.value; if ($cv -and $text.ToLowerInvariant().Contains($cv.ToLowerInvariant())) { '1' } else { '0' } }) -join '')
            })
    }
    # NOTE 2026-12-01: must not be named $status: PowerShell is case-insensitive
    # and $status would resolve to the [switch]$Status parameter.
    $unitStatus = 'ok'
    if ($exit -ne 0) { $unitStatus = 'failed' }
    if ($null -eq $verify) { $unitStatus = 'failed' }
    if ($verify -and -not [bool]$verify.valid) { $unitStatus = 'failed' }
    if ($unitStatus -ne 'ok') { $failures++ }

    $row = [pscustomobject]@{
        schema = $schema
        ts = (Get-Date).ToUniversalTime().ToString('o')
        window_id = $env:COMPUTERNAME + '-' + (Get-Date).ToString('yyyyMMdd')
        arm = $u.arm
        rep = $u.rep
        chunk = $u.chunk
        missions = $u.missions
        target_ticks = $TargetTicks
        status = $unitStatus
        exit = $exit
        sec = $sec
        iso = $isoDir
        arm_dir = $armDir
        verify = [pscustomobject]@{
            valid = [bool]($verify -and $verify.valid)
            ticks_per_mission = $(if ($verify) { $verify.ticks_per_mission } else { $null })
            all_ticks_done = [bool]($verify -and $verify.all_ticks_done)
            delivery_rate = $(if ($verify) { $verify.delivery_rate } else { $null })
            run_sec = $(if ($verify) { $verify.run_sec } else { $null })
        }
        per_mission = $perMission.ToArray()
        sec_per_mission_run = [math]::Round($sec / [math]::Max(1, $u.missions.Count), 2)
    }
    Add-Utf8Line -Path $ledgerPath -Line ($row | ConvertTo-Json -Depth 12 -Compress)
    $ran++
    $got = 0
    foreach ($pm in $perMission) { $got += $pm.strict_k }
    $tot = 0
    foreach ($pm in $perMission) { $tot += $pm.strict_n }
    Note ('unit done arm={0} rep={1} chunk={2} status={3} exit={4} {5}s strict={6}/{7}' -f $u.arm, $u.rep, $u.chunk, $unitStatus, $exit, $sec, $got, $tot)
    # self-calibrate the per-mission-run estimate for the remaining units
    if ($u.missions.Count -gt 0) {
        $PerMissionSec = [math]::Round($sec / $u.missions.Count, 2)
        $estPerUnitMin = [math]::Round(($perUnitMissions * $PerMissionSec) / 60.0, 2)
        Note ('re-estimated: {0} s per mission-run => {1} min per {2}-mission unit' -f $PerMissionSec, $estPerUnitMin, $perUnitMissions)
    }
}

$allRows = @(Get-LedgerRows)
$okNow = @($allRows | Where-Object { [string]$_.status -eq 'ok' }).Count
$prog = [pscustomobject]@{
    schema = $schema
    updated_at = (Get-Date).ToUniversalTime().ToString('o')
    units_ok = $okNow
    units_total = $units.Count
    units_failed = @($allRows | Where-Object { [string]$_.status -ne 'ok' }).Count
    window_units_this_run = $ran
    window_minutes = [math]::Round($sw.Elapsed.TotalMinutes, 1)
    per_mission_sec = $PerMissionSec
    missions = $missionIds.Count
    missions_required = $MissionsRequired
    next = $(if ($okNow -ge $units.Count) { 'bank complete: run -Freeze' } else { 'resume with -Resume' })
}
Write-Utf8All -Path $progressPath -Text ($prog | ConvertTo-Json -Depth 10)

Note ('=== rows-288 window end: {0} unit(s) in {1:F1} min, failures={2} ===' -f $ran, $sw.Elapsed.TotalMinutes, $failures)
$remaining = $okNow
Write-Host ''
Write-Host ('ROWS-288 WINDOW DONE: {0} unit(s) this window; {1} unit row(s) ok in the ledger of {2} planned.' -f $ran, $remaining, $units.Count)
Write-Host ('Next: ' + $prog.next)
if ($remaining -ge $units.Count) {
    [void](Invoke-Freeze -Rows $allRows)
    exit 0
}
if ($failures -gt 0) { exit 1 }
exit 0
