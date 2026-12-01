<#
.SYNOPSIS
    build_rental_update.ps1 -- build the 2026-12-01 DELTA update pack for an
    already-deployed rental box (base + -Full + 2026-11-30 supplement).

.DESCRIPTION
    The rental box already has:
      * phoenix_rental_20261126.7z        (base, 233 files)
      * phoenix_rental_20261126_full.7z   (additive, 1605 files)
      * phoenix_rental_supplement_20261130.zip (1596 files)
    but everything after 2026-11-30 23:14 is missing: the security build
    401DC684 -> warm-ONNX build FA34AE18, the warm service scripts, the mel-CNN
    speech encoder (7B08B973), the hardened supervisor/wrapper, the window
    scripts, the rows bank, the scheduler 0.85 default, the new docs and the
    regenerated rental config (rotated JWT secret + proxy auth + internal token).

    This builder diffs the CURRENT repo against the SHA256 lists those three
    archives shipped, so "delta" is content-defined: a file is shipped only if
    it is absent from the shipped index (NEW) or its bytes differ (CHANGED).
    Files whose content is identical are recorded as SAME and NOT copied.

    Output (default):
      build\tmp\rental_update_20261201\        staging tree, mirrors C:\phx
      build\tmp\rental_update_20261201.zip
      build\tmp\rental_update_20261201.report.md / .json

    Nothing outside build\tmp is written.  No compile, no git, no service is
    started or stopped, no production port is touched.

.PARAMETER OutDir
.PARAMETER ZipPath
.PARAMETER DryRun    Inventory + totals only; writes nothing.
.PARAMETER NoZip     Stage + hash lists, skip the archive.
.PARAMETER Help

.NOTES
    PowerShell 5.1 safe: no ??, no ternary, no -Parallel, no -AsHashtable.
    Exit: 0 ok, 2 layout/gap failure, 3 verification failure, 64 bad usage.
#>
[CmdletBinding()]
param(
    [string]$OutDir = '',
    [string]$ZipPath = '',
    [switch]$DryRun,
    [switch]$NoZip,
    [switch]$Quiet,
    [switch]$Help
)

$ErrorActionPreference = 'Stop'

if ($Help) { Get-Help $PSCommandPath -Full; exit 0 }

$script:BuildTmp = $PSScriptRoot                      # build\tmp
$script:Repo     = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$script:RsiRoot  = Join-Path (Split-Path -Parent $script:Repo) 'phoenix-rsi'
$script:Stamp    = '20261201'
$script:WorkDir  = Join-Path $PSScriptRoot 'rental_update_20261201_work'
$script:SrcDir   = Join-Path $PSScriptRoot 'rental_update_src'

if (-not $OutDir)  { $OutDir  = Join-Path $PSScriptRoot 'rental_update_20261201' }
elseif (-not [IO.Path]::IsPathRooted($OutDir)) { $OutDir = Join-Path $script:Repo $OutDir }
$OutDir = [IO.Path]::GetFullPath($OutDir)
if (-not $ZipPath) { $ZipPath = Join-Path $PSScriptRoot 'rental_update_20261201.zip' }
elseif (-not [IO.Path]::IsPathRooted($ZipPath)) { $ZipPath = Join-Path $script:Repo $ZipPath }
$ZipPath = [IO.Path]::GetFullPath($ZipPath)

$script:SevenZip = 'C:\Program Files\7-Zip\7z.exe'
$script:Limit5MB = 5 * 1024 * 1024
$script:MaxPackBytes = [int64]200 * 1024 * 1024

$script:Shipped = @{}       # lowercased '\'-separated dest -> sha256
$script:Records = New-Object System.Collections.ArrayList
$script:Skipped = New-Object System.Collections.ArrayList
$script:PolicySkipped = New-Object System.Collections.ArrayList
$script:Gaps    = New-Object System.Collections.ArrayList

$enc = New-Object System.Text.UTF8Encoding($false)

function Norm-Dest([string]$p) {
    if (-not $p) { return '' }
    return ($p -replace '/', '\').TrimStart('\').ToLowerInvariant()
}
function Get-Sha([string]$path) {
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) { return '' }
    return (Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash.ToLower()
}
function Format-Size([int64]$b) {
    if ($b -ge 1GB) { return ('{0:N2} GiB' -f ($b / 1GB)) }
    if ($b -ge 1MB) { return ('{0:N1} MiB' -f ($b / 1MB)) }
    if ($b -ge 1KB) { return ('{0:N1} KiB' -f ($b / 1KB)) }
    return ('{0} B' -f $b)
}

# ---------------------------------------------------------------------------
# 1. shipped index (what the box already has, by content)
# ---------------------------------------------------------------------------
function Import-ShaList([string]$path, [string]$label) {
    if (-not (Test-Path -LiteralPath $path)) {
        throw "shipped hash list missing: $path ($label) -- cannot define the delta"
    }
    $n = 0
    foreach ($line in [IO.File]::ReadAllLines($path)) {
        if ($line -match '^([0-9a-fA-F]{64})\s{1,2}(.+)$') {
            $script:Shipped[(Norm-Dest $Matches[2])] = $Matches[1].ToLowerInvariant()
            $n++
        }
    }
    return $n
}
$nBase = Import-ShaList (Join-Path $script:BuildTmp 'rental_package\SHA256SUMS.txt') 'base'
$nFull = Import-ShaList (Join-Path $script:BuildTmp 'rental_package_full\FULL_SHA256SUMS.txt') 'full'
$nSup  = Import-ShaList (Join-Path $script:BuildTmp 'rental_supplement_20261130\docs\supplement\SHA256SUMS.txt') 'supplement'

# ---------------------------------------------------------------------------
# 2. specs
# ---------------------------------------------------------------------------
function Add-File {
    param([string]$Source, [string]$Dest, [string]$Group, [string]$Why, [bool]$Required = $true)
    $src = $Source
    if (-not [IO.Path]::IsPathRooted($src)) { $src = Join-Path $script:Repo $src }
    $src = [IO.Path]::GetFullPath($src)
    if (-not (Test-Path -LiteralPath $src -PathType Leaf)) {
        [void]$script:Gaps.Add([pscustomobject]@{ Group = $Group; Dest = $Dest; Why = $Why; Required = $Required; Reason = 'source missing' })
        return
    }
    Add-Resolved -Source $src -Dest $Dest -Group $Group -Why $Why -Required $Required
}

function Add-Resolved {
    param([string]$Source, [string]$Dest, [string]$Group, [string]$Why, [bool]$Required = $true)
    # central policy guard: never ship RSI live state or config\backups snapshots
    if ($Dest -match $script:rsiStateRe -or $Dest -match '(?i)^config\\backups\\') {
        [void]$script:PolicySkipped.Add([pscustomobject]@{ Dest = $Dest; Reason = 'box-owned state / local snapshot' })
        return
    }
    $sha = Get-Sha $Source
    $len = [int64](Get-Item -LiteralPath $Source).Length
    $key = Norm-Dest $Dest
    $status = 'NEW'
    if ($script:Shipped.ContainsKey($key)) {
        if ($script:Shipped[$key] -eq $sha) { $status = 'SAME' } else { $status = 'CHANGED' }
    }
    $rec = [pscustomobject]@{
        Group = $Group; Source = $Source; Dest = $Dest; Bytes = $len
        Sha256 = $sha; Status = $status; Required = $Required; Why = $Why
    }
    if ($status -eq 'SAME') { [void]$script:Skipped.Add($rec) } else { [void]$script:Records.Add($rec) }
}

function Add-Tree {
    param([string]$SourceRoot, [string]$DestPrefix, [string]$Group, [string]$Why,
          [scriptblock]$Filter, [bool]$Required = $true)
    $root = $SourceRoot
    if (-not [IO.Path]::IsPathRooted($root)) { $root = Join-Path $script:Repo $root }
    $root = [IO.Path]::GetFullPath($root)
    if (-not (Test-Path -LiteralPath $root -PathType Container)) {
        [void]$script:Gaps.Add([pscustomobject]@{ Group = $Group; Dest = $DestPrefix; Why = $Why; Required = $Required; Reason = 'source dir missing' })
        return
    }
    $base = (Get-Item -LiteralPath $root).FullName.TrimEnd('\', '/')
    $files = @(Get-ChildItem -LiteralPath $root -Recurse -File -Force -ErrorAction SilentlyContinue | Sort-Object FullName)
    foreach ($f in $files) {
        $rel = $f.FullName.Substring($base.Length).TrimStart('\', '/')
        if ($Filter) { if (-not (& $Filter $f $rel)) { continue } }
        $dest = $DestPrefix.TrimEnd('\', '/') + '\' + $rel
        Add-Resolved -Source $f.FullName -Dest $dest -Group $Group -Why $Why -Required $Required
    }
}

# --- filters (same rules the 2026-11-30 supplement used) -------------------
$docExt = @('.md', '.txt', '.json', '.csv', '.tsv', '.jsonl', '.patch', '.sha256', '.html', '.css')
$docFilter = {
    param($f, $rel)
    if ($f.Length -ge $script:Limit5MB) { return $false }
    if ($docExt -notcontains $f.Extension.ToLowerInvariant()) { return $false }
    if ($rel -match '^v10\.1\\capability_bench\\(items|media)\\') { return $false }
    if ($rel -match '^v10\.1\\memetic_data\\' -and $f.Extension.ToLowerInvariant() -ne '.md') { return $false }
    return $true
}
$toolFilter = {
    param($f, $rel)
    return ((@('.py', '.ps1') -contains $f.Extension.ToLowerInvariant()) -and $f.Length -lt $script:Limit5MB)
}
$cfgSkip = @('phoenix.json', 'phoenix.rental.json', 'RENTAL_NOTES.md', 'edge_devices.env', 'edge_devices.json')
$cfgFilter = {
    param($f, $rel)
    if ($f.Length -ge $script:Limit5MB) { return $false }
    if ($cfgSkip -contains $f.Name) { return $false }
    # config\backups\ holds local experiment snapshots (authfix_/localflag_);
    # they are build-box history, not box configuration.
    if ($rel -match '^backups\\') { return $false }
    return $true
}
# RSI live state / box-tuned config never travels: the rental box owns its
# soak ledger, queue progress and its GPU-guard numbers (rsi_config.json was
# tuned for the 5070: gpu_guard=enforce, gpu_min_free_mb=1024,
# vram_safety_mb=1024).  Only CODE (rsi_*.ps1, eval gates, fixtures, doc) ships.
$rsiStateRe = '(?i)\\(heartbeat\.json|ledger\.jsonl|refusals\.jsonl|supervisor\.pid\.json|soak48\.json|queue\.json|rsi_config\.json)$'
$frontFilter = {
    param($f, $rel)
    return ($rel -match '^build\\')
}

# --- 2a. the binary that carries the warm-ONNX seam ------------------------
Add-File 'phoenix_main.exe' 'phoenix_main.exe' 'binaries' `
    'gateway+frontend, warm-ONNX build FA34AE18 (supersedes the shipped BC481D83 and the never-shipped security build 401DC684)'

# --- 2b. mel-CNN speech encoder: BOTH layouts ------------------------------
# The C++ resolves the encoder cwd-relative as
#   runtime_store/models/additive_jepa/<dir>/best.onnx  (audio_model.cpp resolveOnnxModelPath)
# and the base archive only ever shipped the flat models\onnx\ speech_encoder.onnx,
# which that resolver never reads.  Ship the real path AND refresh the flat
# base-archive name so either layout is current.
Add-File 'runtime_store\models\additive_jepa\speech_encoder\best.onnx' `
    'runtime_store\models\additive_jepa\speech_encoder\best.onnx' 'models' `
    'mel-CNN speech encoder (melcnn_v1, 7B08B973); the path audio_model.cpp actually resolves'
Add-File 'runtime_store\models\additive_jepa\speech_encoder\model.manifest.json' `
    'runtime_store\models\additive_jepa\speech_encoder\model.manifest.json' 'models' `
    'mel-CNN encoder manifest (input waveform 1x1x1x16000, output concept 128, top1_center 0.563)'
Add-File 'runtime_store\models\additive_jepa\speech_encoder\best.onnx' `
    'models\onnx\speech_encoder.onnx' 'models' `
    'same mel-CNN encoder under the base-archive name (replaces the legacy ECAADC84 one-shot encoder)'
Add-File 'runtime_store\models\additive_jepa\speech_encoder\model.manifest.json' `
    'models\onnx\speech_encoder.manifest.json' 'models' `
    'flat manifest next to models\onnx\speech_encoder.onnx'

# --- 2c. the hardened supervisor + warm-start wrapper ----------------------
# The base archive shipped no build\ tree at all; the box has no supervisor yet.
foreach ($f in @('gateway_loop.ps1', 'supervisor.ps1', 'supervisor_watchdog.ps1',
                 'supervisor_task_ops.ps1', 'phoenix_ops_auth.ps1')) {
    Add-File ('build\tmp\' + $f) ('build\tmp\' + $f) 'ops' `
        'hardened supervisor / respawn wrapper (+ signed internal-token helper); gateway_loop.ps1 starts the warm ONNX service inline'
}

# --- 2d. regenerated rental config (auth keys only; ports unchanged) --------
Add-File (Join-Path $script:WorkDir 'config\phoenix.json') 'config\phoenix.json' 'config' `
    'rental revision regenerated from the current repo config (58 overrides kept): rotated auth.jwtSecret, acceptLocalToken=false, proxyRequireAuth=true, internalTokenTtlSec=120; io.readiness unchanged' $false

# --- 2e. rows bank tooling -------------------------------------------------
Add-File 'build\tmp\rows_288_20261201\analyse_288.py' 'build\tmp\rows_288_20261201\analyse_288.py' 'rows' `
    'rows 288 window bank analyser (reads the per-mission ledger, emits summary/decision)' $false

# --- 2e2. scheduler 0.85 + its two helpers (they live in build\tmp\util_20261125) ---
Add-File 'build\tmp\util_20261125\scheduler.py' 'tools\scheduler.py' 'tools' `
    'tier-aware slice scheduler: utilisation ceiling default 0.85 (was 0.80)' $true
Add-File 'build\tmp\util_20261125\sampler.py' 'tools\sampler.py' 'tools' `
    'budget sampler used by scheduler.py' $false
Add-File 'build\tmp\util_20261125\tier_matrix.py' 'tools\tier_matrix.py' 'tools' `
    'tier matrix helper (scheduler/sampler dependency)' $false

# --- 2f. trees: tools, config, doc, RSI, dashboard UI ----------------------
Add-Tree 'tools' 'tools' 'tools' 'operator/probe scripts (text only, <5 MB)' $toolFilter $true
Add-Tree 'config' 'config' 'config' 'configs the reports/arms reference (minus the runtime phoenix.json and edge credentials)' $cfgFilter $false
Add-Tree 'doc' 'doc' 'doc' 'the full report set (text only, <5 MB)' $docFilter $false

$rsiToolFilter = { param($f, $rel) return ($f.Name -like 'rsi_*.ps1') }
Add-Tree (Join-Path $script:RsiRoot 'tools') 'phoenix-rsi\tools' 'rsi' `
    'RSI tools incl. rsi_window.ps1 (2-hour/day window protocol, resumable)' $rsiToolFilter $true
$rsiCore = @('rsi_common.ps1', 'rsi_supervisor.ps1', 'queue.example_children.json',
             'verifier_manifest.json', 'closed_questions.json',
             'Invoke-RsiStep.ps1', 'Run-RsiChild.ps1', 'spawn_children.ps1', 'README.md')
foreach ($f in $rsiCore) {
    Add-File (Join-Path $script:RsiRoot ('build\tmp\rsi\' + $f)) ('phoenix-rsi\build\tmp\rsi\' + $f) 'rsi' `
        'RSI supervisor core (dot-sourced by tools\*.ps1)' $false
}
foreach ($d in @('eval', 'scripts', 'fixtures')) {
    Add-Tree (Join-Path $script:RsiRoot ('build\tmp\rsi\' + $d)) ('phoenix-rsi\build\tmp\rsi\' + $d) 'rsi' `
        'RSI eval gates / drills / frozen fixtures (gates return status=skip without them)' $null $false
}
Add-Tree (Join-Path $script:RsiRoot 'doc') 'phoenix-rsi\doc' 'rsi-doc' 'RSI report set (text only)' $docFilter $false

Add-Tree '079project_frontend' '079project_frontend' 'ui' 'dashboard bundle served on :5081' $frontFilter $false

# --- 2g. audit-only: eval manifests / held-out sets (expected SAME) --------
Add-File 'runtime_store\models\audio_decomp\env_cmd4_20261122\eval_manifest.json' 'eval\audio_env\eval_manifest.json' 'eval-audit' 'W3 audio-env eval manifest' $false
Add-File 'runtime_store\models\audio_decomp\env_cpp_20261122\eval_manifest.json' 'eval\audio_env\eval_manifest_v1.json' 'eval-audit' 'v1 audio-env eval manifest' $false
Add-File 'build\tmp\summarytune\eval_cases.json' 'eval\summary\eval_cases.json' 'eval-audit' 'summary/emotion eval cases' $false
Add-File 'build\tmp\unit_row_rig\items.json' 'eval\unit_rows\items.json' 'eval-audit' 'unit-row rig items' $false
Add-File 'runtime_store\models\io_train2\20261117_2330\image\features_image.npz.held.npz' 'eval\image_head\features_image.held.npz' 'eval-audit' 'held image features' $false
Add-File 'runtime_store\models\io_train2\audio_fsc_20261118\features_held.npz' 'eval\image_head\features_audio_fsc.held.npz' 'eval-audit' 'held audio features' $false

# ---------------------------------------------------------------------------
# 3. totals
# ---------------------------------------------------------------------------
$packBytes = [int64](($script:Records | Measure-Object -Property Bytes -Sum).Sum)
if ($null -eq $packBytes) { $packBytes = 0 }
$packFiles = $script:Records.Count
$sameFiles = $script:Skipped.Count
$changedFiles = @($script:Records | Where-Object { $_.Status -eq 'CHANGED' }).Count
$newFiles = @($script:Records | Where-Object { $_.Status -eq 'NEW' }).Count
$missingRequired = @($script:Gaps | Where-Object { $_.Required })

# declared-coverage check: every item the owner listed as changed must appear
$declared = @(
    @{ Item = 'phoenix_main.exe (FA34AE18)';                        Re = '^phoenix_main\.exe$' },
    @{ Item = 'runtime_store speech_encoder best.onnx (7B08B973)';  Re = 'speech_encoder\\best\.onnx$' },
    @{ Item = 'speech_encoder model.manifest.json';                 Re = 'speech_encoder\\model\.manifest\.json$' },
    @{ Item = 'tools/start_warm_onnx.ps1';                          Re = '^tools\\start_warm_onnx\.ps1$' },
    @{ Item = 'tools/stop_warm_onnx.ps1';                           Re = '^tools\\stop_warm_onnx\.ps1$' },
    @{ Item = 'tools/test_warm_onnx_seam.py';                       Re = '^tools\\test_warm_onnx_seam\.py$' },
    @{ Item = 'tools/warm_onnx_service.py';                         Re = '^tools\\warm_onnx_service\.py$' },
    @{ Item = 'tools/warm_onnx_encoder.py';                         Re = '^tools\\warm_onnx_encoder\.py$' },
    @{ Item = 'tools/warm_onnx_client.py';                          Re = '^tools\\warm_onnx_client\.py$' },
    @{ Item = 'tools/rows_288_window.ps1 (rows bank)';              Re = '^tools\\rows_288_window\.ps1$' },
    @{ Item = 'phoenix-rsi/.../rsi_window.ps1';                     Re = 'rsi_window\.ps1$' },
    @{ Item = 'phoenix-rsi build/tmp/rsi supervisor core';          Re = '^phoenix-rsi\\build\\tmp\\rsi\\rsi_(common|supervisor)\.ps1$' },
    @{ Item = 'build/tmp/gateway_loop.ps1 (warm startup)';          Re = '^build\\tmp\\gateway_loop\.ps1$' },
    @{ Item = 'build/tmp/supervisor.ps1 (hardened)';                Re = '^build\\tmp\\supervisor\.ps1$' },
    @{ Item = 'build/tmp/supervisor_watchdog.ps1';                  Re = '^build\\tmp\\supervisor_watchdog\.ps1$' },
    @{ Item = 'build/tmp/supervisor_task_ops.ps1';                  Re = '^build\\tmp\\supervisor_task_ops\.ps1$' },
    @{ Item = 'scheduler 0.85 (tools/scheduler.py)';                Re = '^tools\\scheduler\.py$' },
    @{ Item = 'config/phoenix.json (auth/rereadiness)';             Re = '^config\\phoenix\.json$' },
    @{ Item = 'doc/v10.1 new reports';                              Re = '^doc\\v10\.1\\.+\.md$' },
    @{ Item = 'doc/v10.1 stability evidence S2_authfix';            Re = '^doc\\v10\.1\\stability_evidence\\' },
    @{ Item = 'eval manifests (audit: expected unchanged)';         Re = '^eval\\' }
)
$coverage = New-Object System.Collections.ArrayList
foreach ($d in $declared) {
    $hitPack = @($script:Records | Where-Object { $_.Dest -match $d.Re })
    $hitSame = @($script:Skipped | Where-Object { $_.Dest -match $d.Re })
    $state = 'MISSING'
    $n = 0
    if ($hitPack.Count -gt 0) { $state = 'IN PACK'; $n = $hitPack.Count }
    elseif ($hitSame.Count -gt 0) { $state = 'SAME (no-op)'; $n = $hitSame.Count }
    [void]$coverage.Add([pscustomobject]@{ Item = $d.Item; State = $state; N = $n })
}

# ---------------------------------------------------------------------------
# 4. print inventory
# ---------------------------------------------------------------------------
if (-not $Quiet) {
    Write-Host '=== phoenix 2026-12-01 rental DELTA pack ==='
    Write-Host ('repo            : {0}' -f $script:Repo)
    Write-Host ('shipped index   : {0} base + {1} full + {2} supplement = {3} unique paths' -f $nBase, $nFull, $nSup, $script:Shipped.Count)
    Write-Host ('mode            : {0}' -f $(if ($DryRun) { 'DRY RUN (nothing written)' } else { 'BUILD' }))
    Write-Host ''
    Write-Host 'DELTA (dest mirrors C:\phx)'
    Write-Host ('-' * 122)
    Write-Host ('{0,-6} {1,-8} {2,13} {3,-15} {4}' -f 'STATUS', 'GROUP', 'BYTES', 'SHA256[:12]', 'DEST')
    foreach ($r in @($script:Records | Sort-Object Group, Dest)) {
        $dest = $r.Dest
        if ($dest.Length -gt 72) { $dest = '...' + $dest.Substring($dest.Length - 69) }
        Write-Host ('{0,-6} {1,-8} {2,13} {3,-15} {4}' -f $r.Status, $r.Group, $r.Bytes, ($r.Sha256.Substring(0, 12)), $dest)
    }
    Write-Host ''
    Write-Host 'DECLARED-CHANGE COVERAGE'
    Write-Host ('-' * 122)
    foreach ($c in $coverage) {
        Write-Host ('{0,-9} {1,3}  {2}' -f $c.State, $c.N, $c.Item)
    }
}

Write-Host ''
Write-Host ('DELTA   : {0,4} files  {1,12} bytes  {2}   (NEW {3} / CHANGED {4})' -f $packFiles, $packBytes, (Format-Size $packBytes), $newFiles, $changedFiles)
Write-Host ('EXCLUDED: {0,4} files already byte-identical on the box (SAME)' -f $sameFiles)
Write-Host ('POLICY  : {0,4} box-owned files never shipped (RSI live state, config backups)' -f $script:PolicySkipped.Count)
Write-Host ('CAP     : 200.00 MiB = {0} bytes -> {1}' -f $script:MaxPackBytes, $(if ($packBytes -le $script:MaxPackBytes) { 'OK' } else { 'OVER CAP' }))
if ($script:Gaps.Count -gt 0) {
    Write-Host ''
    Write-Host 'GAPS:'
    foreach ($g in $script:Gaps) {
        $tag = 'optional'
        if ($g.Required) { $tag = 'REQUIRED' }
        Write-Host ('  [{0,-8}] {1}  <- {2}' -f $tag, $g.Dest, $g.Reason)
    }
}
$covMissing = @($coverage | Where-Object { $_.State -eq 'MISSING' })
if ($covMissing.Count -gt 0) {
    Write-Host ''
    Write-Host 'DECLARED ITEMS NOT FOUND:' -ForegroundColor Yellow
    foreach ($c in $covMissing) { Write-Host ('  * {0}' -f $c.Item) }
}

if ($DryRun) {
    Write-Host ''
    Write-Host 'DRY RUN complete: inventory + totals only, nothing written.'
    if ($packBytes -gt $script:MaxPackBytes) { exit 2 }
    if ($missingRequired.Count -gt 0) { exit 2 }
    exit 0
}

# ---------------------------------------------------------------------------
# 5. stage
# ---------------------------------------------------------------------------
if ($missingRequired.Count -gt 0) {
    Write-Host ''
    Write-Host ('[build_rental_update] refusing to build: {0} REQUIRED item(s) missing.' -f $missingRequired.Count) -ForegroundColor Red
    exit 2
}
if ($packBytes -gt $script:MaxPackBytes) {
    Write-Host '[build_rental_update] refusing to build: over the 200 MiB cap.' -ForegroundColor Red
    exit 2
}

if (Test-Path -LiteralPath $OutDir) { Remove-Item -LiteralPath $OutDir -Recurse -Force }
[void](New-Item -ItemType Directory -Path $OutDir -Force)

$copied = 0
foreach ($r in $script:Records) {
    $target = Join-Path $OutDir $r.Dest
    $dir = Split-Path -Parent $target
    if ($dir -and -not (Test-Path -LiteralPath $dir)) { [void](New-Item -ItemType Directory -Path $dir -Force) }
    Copy-Item -LiteralPath $r.Source -Destination $target -Force
    $h = Get-Sha $target
    if ($h -ne $r.Sha256) {
        Write-Host ('[build_rental_update] COPY VERIFY FAILED: {0}' -f $r.Dest) -ForegroundColor Red
        exit 3
    }
    $copied++
}

# pack-facing files (README / install / verify / restart helper)
if (-not (Test-Path -LiteralPath $script:SrcDir)) {
    Write-Host ('[build_rental_update] pack-facing source dir missing: {0}' -f $script:SrcDir) -ForegroundColor Red
    exit 2
}
foreach ($f in @(Get-ChildItem -LiteralPath $script:SrcDir -File | Sort-Object Name)) {
    $dst = Join-Path $OutDir $f.Name
    if ($f.Extension.ToLowerInvariant() -eq '.md') {
        $t = [IO.File]::ReadAllText($f.FullName)
        $t = $t.Replace('{{FILES}}', [string]$packFiles)
        $t = $t.Replace('{{BYTES}}', [string]$packBytes)
        $t = $t.Replace('{{SIZE}}', (Format-Size $packBytes))
        $t = $t.Replace('{{NEW}}', [string]$newFiles)
        $t = $t.Replace('{{CHANGED}}', [string]$changedFiles)
        $t = $t.Replace('{{SAME}}', [string]$sameFiles)
        $t = $t.Replace('{{BUILT}}', (Get-Date).ToUniversalTime().ToString('yyyy-MM-dd HH:mm:ssZ'))
        [IO.File]::WriteAllText($dst, $t, $enc)
    } else {
        Copy-Item -LiteralPath $f.FullName -Destination $dst -Force
    }
}

# ---------------------------------------------------------------------------
# 6. UPDATE_MANIFEST.json
# ---------------------------------------------------------------------------
$byGroup = @()
foreach ($g in @($script:Records | Group-Object Group | Sort-Object Name)) {
    $b = [int64](($g.Group | Measure-Object -Property Bytes -Sum).Sum)
    if ($null -eq $b) { $b = 0 }
    $byGroup += [ordered]@{ group = $g.Name; files = $g.Count; bytes = $b }
}
$manifest = [ordered]@{
    schema          = 'phoenix.rental_update.v1'
    stamp           = $script:Stamp
    generated_utc   = (Get-Date).ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ssZ')
    repo_root       = $script:Repo
    applies_to      = @('phoenix_rental_20261126.7z', 'phoenix_rental_20261126_full.7z', 'phoenix_rental_supplement_20261130.zip')
    shipped_index   = [ordered]@{ base = $nBase; full = $nFull; supplement = $nSup; unique = $script:Shipped.Count }
    totals          = [ordered]@{ files = $packFiles; bytes = $packBytes; new = $newFiles; changed = $changedFiles; same_excluded = $sameFiles; cap_bytes = $script:MaxPackBytes }
    groups          = $byGroup
    coverage        = @($coverage)
    files           = @($script:Records | Sort-Object Group, Dest | Select-Object Group, Dest, Bytes, Sha256, Status, Required, Why)
    excluded_same   = @($script:Skipped | Sort-Object Dest | Select-Object Group, Dest, Bytes, Sha256)
    gaps            = @($script:Gaps)
    staged_by_copy  = @(
        [ordered]@{ dest = 'runtime_store\models\additive_jepa\vision_encoder\best.onnx'; from = 'models\onnx\vision_encoder_128d.onnx'; sha256 = (Get-Sha (Join-Path $script:Repo 'runtime_store\models\additive_jepa\vision_encoder\best.onnx')); why = 'unchanged 54 MB encoder: the box already has identical bytes under the base-archive name' },
        [ordered]@{ dest = 'runtime_store\models\additive_jepa\vision_encoder\model.manifest.json'; from = 'models\onnx\vision_encoder_128d.manifest.json'; sha256 = (Get-Sha (Join-Path $script:Repo 'runtime_store\models\additive_jepa\vision_encoder\model.manifest.json')); why = 'same manifest' },
        [ordered]@{ dest = 'runtime_store\models\additive_jepa\speech_decoder\best.onnx'; from = 'models\onnx\speech_decoder.onnx'; sha256 = (Get-Sha (Join-Path $script:Repo 'runtime_store\models\additive_jepa\speech_decoder\best.onnx')); why = 'decoder intentionally unchanged (A5E68435)' },
        [ordered]@{ dest = 'runtime_store\models\additive_jepa\speech_decoder\model.manifest.json'; from = 'models\onnx\speech_decoder.manifest.json'; sha256 = (Get-Sha (Join-Path $script:Repo 'runtime_store\models\additive_jepa\speech_decoder\model.manifest.json')); why = 'same manifest' }
    )
    restart = 'ONE component-tree restart: stop the gateway/frontend/wrapper tree, start tools\start_warm_onnx.ps1 (sets AI_WARM_ONNX/AI_WARM_ONNX_URL), then start the stack. The new exe, the warm :5118 service and the mel-CNN encoder only load on a fresh process.'
    install = 'pwsh -File install_update.ps1 -Phase Pre ; 7z x rental_update_20261201.zip -oC:\phx -y ; pwsh -File install_update.ps1 -Phase Post ; pwsh -File verify_update.ps1'
    rollback = 'install_update.ps1 -Phase Pre backs up phoenix_main.exe, config\phoenix.json and both speech encoders into backup_update_20261201\; copy them back and restart.'
}
[IO.File]::WriteAllText((Join-Path $OutDir 'UPDATE_MANIFEST.json'), (($manifest | ConvertTo-Json -Depth 8) + "`n"), $enc)

# ---------------------------------------------------------------------------
# 7. SHA256SUMS.txt (self-contained: covers every file in this pack except the
#    list itself and its docs\ copy)
# ---------------------------------------------------------------------------
$allPack = @(Get-ChildItem -LiteralPath $OutDir -Recurse -File | Where-Object {
    $_.Name -ne 'SHA256SUMS.txt' -and $_.FullName -notmatch '\\docs\\update_20261201\\'
} | Sort-Object FullName)
$sums = @()
foreach ($f in $allPack) {
    $rel = $f.FullName.Substring($OutDir.Length).TrimStart('\')
    $sums += ('{0}  {1}' -f (Get-Sha $f.FullName), ($rel -replace '\\', '/'))
}
[IO.File]::WriteAllText((Join-Path $OutDir 'SHA256SUMS.txt'), (($sums -join "`n") + "`n"), $enc)
[void](New-Item -ItemType Directory -Path (Join-Path $OutDir 'docs\update_20261201') -Force)
[IO.File]::WriteAllText((Join-Path $OutDir 'docs\update_20261201\SHA256SUMS.txt'), (($sums -join "`n") + "`n"), $enc)

# ---------------------------------------------------------------------------
# 8. zip
# ---------------------------------------------------------------------------
$zipBytes = 0
if (-not $NoZip) {
    if (Test-Path -LiteralPath $ZipPath) { Remove-Item -LiteralPath $ZipPath -Force }
    if (Test-Path -LiteralPath $script:SevenZip) {
        & $script:SevenZip a -tzip -mx=9 -mmt=on -y $ZipPath ($OutDir + '\*') | Out-Null
        if ($LASTEXITCODE -ne 0) { Write-Host '[build_rental_update] 7z failed' -ForegroundColor Red; exit 3 }
    } else {
        Add-Type -AssemblyName System.IO.Compression.FileSystem
        [IO.Compression.ZipFile]::CreateFromDirectory($OutDir, $ZipPath, [IO.Compression.CompressionLevel]::Optimal, $true)
    }
    $zipBytes = (Get-Item -LiteralPath $ZipPath).Length
    $zipSha = Get-Sha $ZipPath
    [IO.File]::WriteAllText(($ZipPath + '.sha256'), ('{0}  {1}' -f $zipSha, (Split-Path -Leaf $ZipPath)), $enc)
}

# ---------------------------------------------------------------------------
# 9. report
# ---------------------------------------------------------------------------
$report = New-Object System.Text.StringBuilder
$null = $report.AppendLine('# 2026-12-01 rental delta pack -- build report')
$null = $report.AppendLine('')
$null = $report.AppendLine(('Generated {0}' -f (Get-Date).ToUniversalTime().ToString('yyyy-MM-dd HH:mm:ssZ')))
$null = $report.AppendLine('')
$null = $report.AppendLine(('* shipped index: base {0}, full {1}, supplement {2} -> {3} unique paths' -f $nBase, $nFull, $nSup, $script:Shipped.Count))
$null = $report.AppendLine(('* delta: {0} files / {1:N0} B ({2}); NEW {3}, CHANGED {4}' -f $packFiles, $packBytes, (Format-Size $packBytes), $newFiles, $changedFiles))
$null = $report.AppendLine(('* excluded as already identical: {0} files' -f $sameFiles))
if (-not $NoZip) {
    $null = $report.AppendLine(('* zip: {0} ({1:N0} B / {2})' -f $ZipPath, $zipBytes, (Format-Size $zipBytes)))
    $null = $report.AppendLine(('* zip sha256: {0}' -f (Get-Sha $ZipPath)))
}
$null = $report.AppendLine('')
$null = $report.AppendLine('| status | group | bytes | sha256 | dest |')
$null = $report.AppendLine('|---|---|---:|---|---|')
foreach ($r in @($script:Records | Sort-Object Group, Dest)) {
    $null = $report.AppendLine(('| {0} | {1} | {2:N0} | `{3}` | `{4}` |' -f $r.Status, $r.Group, $r.Bytes, $r.Sha256.Substring(0, 16), $r.Dest))
}
[IO.File]::WriteAllText((Join-Path $script:BuildTmp ('rental_update_' + $script:Stamp + '.report.md')), $report.ToString(), $enc)
[IO.File]::WriteAllText((Join-Path $script:BuildTmp ('rental_update_' + $script:Stamp + '.report.json')), (($manifest | ConvertTo-Json -Depth 8) + "`n"), $enc)

$final = Get-ChildItem -LiteralPath $OutDir -Recurse -File | Measure-Object Length -Sum
Write-Host ''
Write-Host ('STAGED {0} delta files into {1} (tree now {2} files, {3})' -f $copied, $OutDir, $final.Count, (Format-Size ([int64]$final.Sum))) -ForegroundColor Green
if (-not $NoZip) {
    Write-Host ('ZIP    {0}  {1:N0} B  ({2})' -f $ZipPath, $zipBytes, (Format-Size $zipBytes)) -ForegroundColor Green
    Write-Host ('SHA256 {0}' -f (Get-Sha $ZipPath)) -ForegroundColor Green
}
exit 0
