# Tests for tools/code_bridge/supervisor_bridge_state.ps1 and the supervisor
# wiring.  Everything runs in a temp directory; production is never touched.
$ErrorActionPreference = 'Stop'
$here = $PSScriptRoot
$bridgeRoot = (Resolve-Path (Join-Path $here '..')).Path
$repo = (Resolve-Path (Join-Path $here '..\..\..')).Path
. (Join-Path $bridgeRoot 'supervisor_bridge_state.ps1')

$script:failures = 0
function Assert-True {
    param([bool]$Condition, [string]$Name)
    if ($Condition) { Write-Host "PASS $Name" }
    else { Write-Host "FAIL $Name"; $script:failures++ }
}

$td = Join-Path ([System.IO.Path]::GetTempPath()) ('bridge_state_test_' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Force -Path $td | Out-Null
try {
    $run = Join-Path $td 'long_run'
    $cb = Join-Path $run 'code_bridge'
    New-Item -ItemType Directory -Force -Path (Join-Path $cb 'tr-1-0') | Out-Null
    New-Item -ItemType Directory -Force -Path (Join-Path $cb 'tr-3-4') | Out-Null
    Set-Content -LiteralPath (Join-Path $cb 'tr-1-0\bridge_result.json') -Value '{"old":1}' -Encoding utf8

    # 1. legacy migration: lastRound from old tr-* dirs + archive-on-start
    $r1 = Initialize-BridgeRunState -RunDir $run
    Assert-True ($r1.Identity.lastRound -eq 3) 'legacy max round recovered (3)'
    Assert-True ([bool]$r1.ArchivePath -and (Test-Path -LiteralPath (Join-Path $r1.ArchivePath 'tr-1-0\bridge_result.json'))) 'old bridge dir archived intact'
    Assert-True ((Test-Path -LiteralPath $r1.Paths.BridgeDir) -and (@(Get-ChildItem -LiteralPath $r1.Paths.BridgeDir -Force).Count -eq 0)) 'fresh active bridge dir is empty'
    $archivedContent = Get-Content -LiteralPath (Join-Path $r1.ArchivePath 'tr-1-0\bridge_result.json') -Raw
    Assert-True ($archivedContent -match '"old":1') 'archived file content preserved'

    # 2. restart: saved lastRound is honored and new dirs are archived, not overwritten
    $r1.Identity = Save-BridgeRunIdentity -RunDir $run -Identity $r1.Identity -LastRound 4
    New-Item -ItemType Directory -Force -Path (Join-Path $r1.Paths.BridgeDir 'tr-4-7') | Out-Null
    Set-Content -LiteralPath (Join-Path $r1.Paths.BridgeDir 'tr-4-7\bridge_result.json') -Value '{"new":2}' -Encoding utf8
    $r2 = Initialize-BridgeRunState -RunDir $run
    Assert-True ($r2.Identity.lastRound -eq 4) 'restart keeps saved round 4'
    Assert-True ([bool]$r2.ArchivePath -and (Test-Path -LiteralPath (Join-Path $r2.ArchivePath 'tr-4-7\bridge_result.json'))) 'second start archives tr-4-7'
    Assert-True ($r2.ArchivePath -ne $r1.ArchivePath) 'archive paths are unique'
    $nextRound = [int]$r2.Identity.lastRound + 1
    Assert-True ($nextRound -eq 5) 'next round is 5, never tr-1-0 again'
    Assert-True ($r2.Identity.epoch -eq $r1.Identity.epoch) 'epoch persists across restart'

    # 2b. stale bridge_result/build/adoption in the active tree: restart must
    # archive all of them untouched and ownership must reject them as current.
    $staleRun = Join-Path $td 'stale_restart'
    $staleCb = Join-Path $staleRun 'code_bridge\tr-9-4'
    New-Item -ItemType Directory -Force -Path $staleCb | Out-Null
    $staleResult = Join-Path $staleCb 'bridge_result.json'
    $staleBuild = Join-Path $staleCb 'candidate_build.json'
    $staleAdopt = Join-Path $staleCb 'adoption.json'
    [System.IO.File]::WriteAllText($staleResult, (@{
        run_id = 'tr-9-4'; run_dir = $staleCb; status = 'edit_and_build_ok'
        build = @{ ok = $true; exe_sha256 = ('a' * 64) }
    } | ConvertTo-Json -Depth 6))
    [System.IO.File]::WriteAllText($staleBuild, (@{
        kind = 'code_bridge_candidate_build'; ok = $true; run_id = 'tr-9-4'
    } | ConvertTo-Json -Depth 6))
    [System.IO.File]::WriteAllText($staleAdopt, (@{
        kind = 'adoptElite_decision'; adopted = $true; status = 'adopted_for_merge_review'
    } | ConvertTo-Json -Depth 6))
    $hashesBefore = @{}
    foreach ($f in @($staleResult, $staleBuild, $staleAdopt)) {
        $hashesBefore[$f] = (Get-FileHash -LiteralPath $f -Algorithm SHA256).Hash
    }
    $staleObj = [pscustomobject]@{ run_id = 'tr-9-4'; run_dir = $staleCb }
    $rs = Initialize-BridgeRunState -RunDir $staleRun
    Assert-True ([bool]$rs.ArchivePath) 'stale active bridge tree archived on restart'
    Assert-True ($rs.Identity.lastRound -eq 9) 'stale max round recovered (9)'
    Assert-True (@(Get-ChildItem -LiteralPath $rs.Paths.BridgeDir -Force).Count -eq 0) 'fresh tree after stale restart is empty'
    foreach ($leaf in @('bridge_result.json', 'candidate_build.json', 'adoption.json')) {
        $archived = Join-Path (Join-Path $rs.ArchivePath 'tr-9-4') $leaf
        Assert-True (Test-Path -LiteralPath $archived) "stale $leaf preserved"
        $beforeKey = @($hashesBefore.Keys | Where-Object { $_ -like ('*\' + $leaf) })[0]
        Assert-True ((Get-FileHash -LiteralPath $archived -Algorithm SHA256).Hash -eq $hashesBefore[$beforeKey]) "stale $leaf bytes unchanged"
    }
    Assert-True (-not (Test-BridgeResultOwnedByRun -BridgeResult $staleObj -RunDir $staleRun -RunId 'tr-10-0')) 'stale bridge_result rejected for new round'
    $freshCb = Join-Path $rs.Paths.BridgeDir 'tr-10-0'
    $freshObj = [pscustomobject]@{ run_id = 'tr-10-0'; run_dir = $freshCb }
    Assert-True (Test-BridgeResultOwnedByRun -BridgeResult $freshObj -RunDir $staleRun -RunId 'tr-10-0') 'current bridge_result accepted'
    Assert-True (-not (Test-BridgeEvidenceOwnedByRun -Path $staleResult -RunDir $staleRun -RunId 'tr-10-0')) 'archived stale evidence is not current evidence'
    Assert-True (Test-BridgeEvidenceOwnedByRun -Path (Join-Path $freshCb 'candidate_build.json') -RunDir $staleRun -RunId 'tr-10-0') 'current-round evidence accepted'

    # 3. completed-goal ledger persists and selection skips completed goals
    $goals = @('goal A', 'goal B', 'goal C')
    $ledger = Get-BridgeGoalLedger -RunDir $run
    $sel = Select-BridgeGoal -Goals $goals -Ledger $ledger -Cursor 0
    Assert-True (-not $sel.Exhausted -and $sel.Goal -eq 'goal A' -and $sel.Index -eq 0) 'first selection is goal A'
    $ledger = Set-BridgeGoalCompleted -RunDir $run -Goal 'goal A' -Status 'mission_completed' -RunId 'tr-4-7' -Round 4 -Ledger $ledger
    $ledgerReload = Get-BridgeGoalLedger -RunDir $run
    Assert-True (Test-BridgeGoalCompleted -Ledger $ledgerReload -Goal 'goal A') 'completed goal persisted'
    Assert-True (-not (Test-BridgeGoalCompleted -Ledger $ledgerReload -Goal 'goal B')) 'uncompleted goal not in ledger'
    $sel2 = Select-BridgeGoal -Goals $goals -Ledger $ledgerReload -Cursor 0
    Assert-True ($sel2.Goal -eq 'goal B' -and $sel2.Index -eq 1) 'selection skips completed goal A'
    # Simulate another supervisor restart after goal A was persisted.
    $restartAfterLedger = Initialize-BridgeRunState -RunDir $run
    $ledgerReload = Get-BridgeGoalLedger -RunDir $run
    Assert-True (Test-BridgeGoalCompleted -Ledger $ledgerReload -Goal 'goal A') 'completed goal survives restart'
    Assert-True ((Select-BridgeGoal -Goals $goals -Ledger $ledgerReload -Cursor 0).Goal -eq 'goal B') 'post-restart selection still skips completed goal A'
    Assert-True ((Select-BridgeGoal -Goals $goals -Ledger $ledgerReload -Cursor 0).Goal -ne 'goal A') 'completed goal is never repeated after restart'
    $sel3 = Select-BridgeGoal -Goals $goals -Ledger $ledgerReload -Cursor $sel2.Cursor
    Assert-True ($sel3.Goal -eq 'goal C') 'selection continues to goal C'
    $ledgerReload = Set-BridgeGoalCompleted -RunDir $run -Goal 'goal B' -Status 'mission_completed' -Ledger $ledgerReload
    $ledgerReload = Set-BridgeGoalCompleted -RunDir $run -Goal 'goal C' -Status 'mission_completed' -Ledger $ledgerReload
    $sel4 = Select-BridgeGoal -Goals $goals -Ledger $ledgerReload -Cursor 0
    Assert-True ($sel4.Exhausted) 'all completed -> exhausted, no repeat'

    # 4. active (Running) goals can be skipped without being marked complete
    $fresh = @{ version = 1; goals = @{} }
    $skip = @{}
    $skip[(Get-BridgeGoalKey -Goal 'goal A')] = $true
    $selSkip = Select-BridgeGoal -Goals $goals -Ledger $fresh -Cursor 0 -SkipKeys $skip
    Assert-True ($selSkip.Goal -eq 'goal B') 'SkipKeys skips an already-Running goal'

    # 5. mission goal wrapper parsing
    $base = Get-BridgeGoalBaseFromMissionGoal -Goal 'SELF-MOD: make the comment exact [iter 4-7]'
    Assert-True ($base -eq 'make the comment exact') 'SELF-MOD wrapper stripped'
    Assert-True ((Get-BridgeGoalKey -Goal 'Goal  A') -eq (Get-BridgeGoalKey -Goal 'goal a')) 'goal keys normalize whitespace/case'

    # 6. supervisor copies are identical and wired to the new state/B hook
    $supTools = Get-Content -LiteralPath (Join-Path $repo 'tools\supervisor_longrun.ps1') -Raw
    $supTmp = Get-Content -LiteralPath (Join-Path $repo 'build\tmp\supervisor.ps1') -Raw
    Assert-True ($supTools -eq $supTmp) 'tools and build/tmp supervisor copies identical'
    foreach ($needle in @('Initialize-BridgeRunState', 'Save-BridgeRunIdentity',
                           'Select-BridgeGoal', 'Set-BridgeGoalCompleted',
                           'b_evaluation', 'Get-BridgeGoalLedger',
                           'Test-BridgeResultOwnedByRun', 'Test-BridgeEvidenceOwnedByRun')) {
        Assert-True ($supTools.Contains($needle)) "supervisor wires $needle"
    }
    # both copies must parse cleanly
    foreach ($p in @((Join-Path $repo 'tools\supervisor_longrun.ps1'),
                     (Join-Path $repo 'build\tmp\supervisor.ps1'),
                     (Join-Path $bridgeRoot 'supervisor_bridge_state.ps1'))) {
        $tokens = $null; $errs = $null
        [void][System.Management.Automation.Language.Parser]::ParseFile($p, [ref]$tokens, [ref]$errs)
        Assert-True ($errs.Count -eq 0) ("parse clean: " + (Split-Path $p -Leaf))
    }
} finally {
    Remove-Item -LiteralPath $td -Recurse -Force -ErrorAction SilentlyContinue
}
if ($script:failures -gt 0) {
    Write-Host "FAILED: $($script:failures) assertion(s)"
    exit 1
}
Write-Host 'ALL SUPERVISOR BRIDGE STATE TESTS PASSED'
exit 0
