# Restart-safe supervisor state for the ShortGoal code bridge.
#
# The supervisor used to keep $round in memory only and reused
# runtime_store/long_run/code_bridge/tr-1-0 after every restart, overwriting
# the previous candidate's evidence.  This module makes the run identity
# persistent and archives the old bridge tree on startup.  It also owns the
# completed-goal ledger so the static shortGoals/longGoals cycles skip goals
# that already completed.
#
# Every path is derived from -RunDir (normally runtime_store/long_run of the
# lane repo), so tests can point it at a temp directory and never touch a
# production tree.

function Get-BridgeStatePaths {
    param([Parameter(Mandatory = $true)][string]$RunDir)
    $full = [System.IO.Path]::GetFullPath($RunDir)
    return [pscustomobject]@{
        RunDir      = $full
        BridgeDir   = (Join-Path $full 'code_bridge')
        ArchiveRoot = (Join-Path $full 'code_bridge_archive')
        Identity    = (Join-Path $full 'supervisor_identity.json')
        Ledger      = (Join-Path $full 'completed_goals.json')
    }
}

function Read-BridgeJsonFile {
    param([Parameter(Mandatory = $true)][string]$Path)
    if (-not (Test-Path -LiteralPath $Path)) { return $null }
    $raw = Get-Content -LiteralPath $Path -Raw -ErrorAction Stop
    if (-not $raw -or -not $raw.Trim()) { return $null }
    return ($raw | ConvertFrom-Json -ErrorAction Stop)
}

function Write-BridgeJsonAtomic {
    param(
        [Parameter(Mandatory = $true)][string]$Path,
        [Parameter(Mandatory = $true)]$Object
    )
    $dir = Split-Path -Parent $Path
    if ($dir -and -not (Test-Path -LiteralPath $dir)) {
        New-Item -ItemType Directory -Force -Path $dir -ErrorAction Stop | Out-Null
    }
    $tmp = $Path + '.tmp.' + $PID + '.' + ([guid]::NewGuid().ToString('N').Substring(0, 8))
    $json = $Object | ConvertTo-Json -Depth 12
    [System.IO.File]::WriteAllText($tmp, $json + "`n", (New-Object System.Text.UTF8Encoding($false)))
    Move-Item -LiteralPath $tmp -Destination $Path -Force -ErrorAction Stop
}

function Get-BridgeGoalKey {
    param([Parameter(Mandatory = $true)][string]$Goal)
    $norm = (($Goal -replace '\s+', ' ').Trim()).ToLowerInvariant()
    $sha = [System.Security.Cryptography.SHA256]::Create()
    try {
        $bytes = $sha.ComputeHash([System.Text.Encoding]::UTF8.GetBytes($norm))
    } finally {
        $sha.Dispose()
    }
    return (($bytes | ForEach-Object { $_.ToString('x2') }) -join '')
}

function Get-BridgeGoalBaseFromMissionGoal {
    # The supervisor assigns "SELF-MOD: <goal> [iter R-N]".  The ledger stores
    # the plain goal text, so strip the supervisor's wrapper.
    param([string]$Goal)
    if (-not $Goal) { return '' }
    $g = $Goal.Trim()
    if ($g -match '^SELF-MOD:\s*(.*?)\s*\[iter [^\]]+\]\s*$') { return $Matches[1].Trim() }
    if ($g -match '^SELF-MOD:\s*(.*)$') { return $Matches[1].Trim() }
    return $g
}

function Save-BridgeRunIdentity {
    param(
        [Parameter(Mandatory = $true)][string]$RunDir,
        [Parameter(Mandatory = $true)]$Identity,
        [Parameter(Mandatory = $true)][int]$LastRound
    )
    $now = (Get-Date -Format 'o')
    $obj = [pscustomobject]@{
        version       = 1
        epoch         = [string]$Identity.epoch
        lastRound     = $LastRound
        createdAt     = [string]$Identity.createdAt
        lastStartedAt = [string]$Identity.lastStartedAt
        lastUpdatedAt = $now
    }
    Write-BridgeJsonAtomic -Path (Get-BridgeStatePaths -RunDir $RunDir).Identity -Object $obj
    return $obj
}

function Initialize-BridgeRunState {
    # 1. Scan the currently active bridge dir for legacy tr-<round>-* ids and
    #    advance lastRound past them (migration from the pre-ledger layout).
    # 2. Load or create the persistent identity (epoch + lastRound).
    # 3. Archive a non-empty code_bridge dir under code_bridge_archive so old
    #    run artifacts are never overwritten, then start with a fresh dir.
    param([Parameter(Mandatory = $true)][string]$RunDir)
    $paths = Get-BridgeStatePaths -RunDir $RunDir
    if (-not (Test-Path -LiteralPath $paths.RunDir)) {
        New-Item -ItemType Directory -Force -Path $paths.RunDir -ErrorAction Stop | Out-Null
    }

    $legacyRound = 0
    if (Test-Path -LiteralPath $paths.BridgeDir) {
        foreach ($d in @(Get-ChildItem -LiteralPath $paths.BridgeDir -Directory -Force -ErrorAction SilentlyContinue)) {
            if ($d.Name -match '^tr-(\d+)-') {
                $r = [int]$Matches[1]
                if ($r -gt $legacyRound) { $legacyRound = $r }
            }
        }
    }

    $identity = $null
    if (Test-Path -LiteralPath $paths.Identity) {
        $loaded = Read-BridgeJsonFile -Path $paths.Identity
        if ($null -eq $loaded -or -not $loaded.epoch) {
            throw "supervisor_identity.json is corrupt or missing epoch: $($paths.Identity)"
        }
        $identity = $loaded
    }
    if ($null -eq $identity) {
        $identity = [pscustomobject]@{
            version       = 1
            epoch         = ((Get-Date -Format 'yyyyMMdd_HHmmss') + '_pid' + $PID)
            lastRound     = $legacyRound
            createdAt     = (Get-Date -Format 'o')
            lastStartedAt = (Get-Date -Format 'o')
            lastUpdatedAt = (Get-Date -Format 'o')
        }
    } else {
        $savedRound = 0
        try { $savedRound = [int]$identity.lastRound } catch { $savedRound = 0 }
        if ($legacyRound -gt $savedRound) { $savedRound = $legacyRound }
        $identity = [pscustomobject]@{
            version       = 1
            epoch         = [string]$identity.epoch
            lastRound     = $savedRound
            createdAt     = [string]$identity.createdAt
            lastStartedAt = (Get-Date -Format 'o')
            lastUpdatedAt = [string]$identity.lastUpdatedAt
        }
    }

    $archivePath = $null
    if (Test-Path -LiteralPath $paths.BridgeDir) {
        $children = @(Get-ChildItem -LiteralPath $paths.BridgeDir -Force -ErrorAction SilentlyContinue)
        if ($children.Count -gt 0) {
            if (-not (Test-Path -LiteralPath $paths.ArchiveRoot)) {
                New-Item -ItemType Directory -Force -Path $paths.ArchiveRoot -ErrorAction Stop | Out-Null
            }
            $base = 'code_bridge_' + (Get-Date -Format 'yyyyMMdd_HHmmss') + '_' + $identity.epoch
            $dest = Join-Path $paths.ArchiveRoot $base
            $n = 1
            while (Test-Path -LiteralPath $dest) {
                $dest = Join-Path $paths.ArchiveRoot ($base + '_' + $n)
                $n++
            }
            try {
                Move-Item -LiteralPath $paths.BridgeDir -Destination $dest -ErrorAction Stop
                $archivePath = $dest
            } catch {
                # An independently running CodeBridge may still hold the bridge
                # directory. Do not make supervisor startup fail because of it.
                $archivePath = $null
            }
        }
    }
    if (-not (Test-Path -LiteralPath $paths.BridgeDir)) {
        New-Item -ItemType Directory -Force -Path $paths.BridgeDir -ErrorAction Stop | Out-Null
    }

    $identity = Save-BridgeRunIdentity -RunDir $RunDir -Identity $identity -LastRound ([int]$identity.lastRound)
    return [pscustomobject]@{
        Identity    = $identity
        ArchivePath = $archivePath
        Paths       = $paths
    }
}

function Test-BridgePathWithinRoot {
    param(
        [Parameter(Mandatory = $true)][string]$Path,
        [Parameter(Mandatory = $true)][string]$Root
    )
    if (-not $Path -or -not $Root) { return $false }
    try {
        $full = [System.IO.Path]::GetFullPath($Path)
        $rootFull = [System.IO.Path]::GetFullPath($Root).TrimEnd([char[]]@('\', '/'))
        if ($full.Equals($rootFull, [System.StringComparison]::OrdinalIgnoreCase)) { return $true }
        return $full.StartsWith($rootFull + [System.IO.Path]::DirectorySeparatorChar,
            [System.StringComparison]::OrdinalIgnoreCase)
    } catch { return $false }
}

function Test-BridgeResultOwnedByRun {
    # A bridge_result.json is only accepted when its run_id and run_dir point at
    # THIS round's code_bridge/<id> directory.  A stale result surviving a
    # restart (or passed in from an archived run) can therefore never be
    # mistaken for a successful new candidate.
    param(
        [Parameter(Mandatory = $true)]$BridgeResult,
        [Parameter(Mandatory = $true)][string]$RunDir,
        [Parameter(Mandatory = $true)][string]$RunId
    )
    try {
        if (-not $BridgeResult.run_id -or [string]$BridgeResult.run_id -ne $RunId) { return $false }
        if (-not $BridgeResult.run_dir) { return $false }
        $expected = Join-Path (Join-Path $RunDir 'code_bridge') $RunId
        $actualFull = [System.IO.Path]::GetFullPath([string]$BridgeResult.run_dir)
        $expectedFull = [System.IO.Path]::GetFullPath($expected)
        return $actualFull.Equals($expectedFull, [System.StringComparison]::OrdinalIgnoreCase)
    } catch { return $false }
}

function Test-BridgeEvidenceOwnedByRun {
    # Build/B evidence must live under the current round's active directory,
    # never under an archive or a previous round.
    param(
        [Parameter(Mandatory = $true)][string]$Path,
        [Parameter(Mandatory = $true)][string]$RunDir,
        [Parameter(Mandatory = $true)][string]$RunId
    )
    $expected = Join-Path (Join-Path $RunDir 'code_bridge') $RunId
    return (Test-BridgePathWithinRoot -Path $Path -Root $expected)
}

function Get-BridgeGoalLedger {
    param([Parameter(Mandatory = $true)][string]$RunDir)
    $paths = Get-BridgeStatePaths -RunDir $RunDir
    $ledger = @{ version = 1; goals = @{} }
    if (Test-Path -LiteralPath $paths.Ledger) {
        $raw = Get-Content -LiteralPath $paths.Ledger -Raw -ErrorAction Stop
        if ($raw -and $raw.Trim()) {
            try {
                $j = $raw | ConvertFrom-Json -ErrorAction Stop
            } catch {
                throw "completed_goals.json is corrupt: $($paths.Ledger): $($_.Exception.Message)"
            }
            if ($j.goals) {
                foreach ($prop in $j.goals.PSObject.Properties) {
                    $ledger.goals[$prop.Name] = $prop.Value
                }
            }
        }
    }
    return $ledger
}

function Test-BridgeGoalCompleted {
    param(
        [Parameter(Mandatory = $true)]$Ledger,
        [Parameter(Mandatory = $true)][string]$Goal
    )
    $key = Get-BridgeGoalKey -Goal $Goal
    return ($Ledger.goals.ContainsKey($key))
}

function Set-BridgeGoalCompleted {
    param(
        [Parameter(Mandatory = $true)][string]$RunDir,
        [Parameter(Mandatory = $true)][string]$Goal,
        [Parameter(Mandatory = $true)][string]$Status,
        [string]$Evidence = '',
        [string]$RunId = '',
        [int]$Round = 0,
        $Ledger = $null
    )
    if ($null -eq $Ledger) { $Ledger = Get-BridgeGoalLedger -RunDir $RunDir }
    $key = Get-BridgeGoalKey -Goal $Goal
    $Ledger.goals[$key] = [pscustomobject]@{
        goal         = $Goal
        status       = $Status
        evidence     = $Evidence
        run_id       = $RunId
        round        = $Round
        completed_at = (Get-Date -Format 'o')
    }
    $paths = Get-BridgeStatePaths -RunDir $RunDir
    Write-BridgeJsonAtomic -Path $paths.Ledger -Object $Ledger
    return $Ledger
}

function Select-BridgeGoal {
    # Return the next goal that is neither completed in the ledger nor in the
    # optional SkipKeys set (goals already Running in a mission slot).
    param(
        [Parameter(Mandatory = $true)][string[]]$Goals,
        [Parameter(Mandatory = $true)]$Ledger,
        [int]$Cursor = 0,
        [hashtable]$SkipKeys = $null
    )
    $count = @($Goals).Count
    if ($count -eq 0) {
        return [pscustomobject]@{ Exhausted = $true; Index = -1; Goal = $null; Cursor = 0 }
    }
    $start = (($Cursor % $count) + $count) % $count
    for ($i = 0; $i -lt $count; $i++) {
        $idx = ($start + $i) % $count
        $g = [string]$Goals[$idx]
        if (Test-BridgeGoalCompleted -Ledger $Ledger -Goal $g) { continue }
        if ($null -ne $SkipKeys -and $SkipKeys.ContainsKey((Get-BridgeGoalKey -Goal $g))) { continue }
        return [pscustomobject]@{
            Exhausted = $false
            Index     = $idx
            Goal      = $g
            Cursor    = (($idx + 1) % $count)
        }
    }
    return [pscustomobject]@{ Exhausted = $true; Index = -1; Goal = $null; Cursor = $start }
}
