# Rollback for doc/v10.1/ops_hardening.md (2026-11-23 ops hardening).
# Restores the exact pre-edit bytes from the backup manifest.  Does NOT restart
# any process: a script rollback is only active after the PhoenixSupervisor
# task + gateway wrapper are restarted (see doc/v10.1/ops_hardening.md §6).
#
# Usage:
#   powershell -NoProfile -ExecutionPolicy Bypass -File build\tmp\ops_hardening_20261123\rollback.ps1            # restore
#   powershell -NoProfile -ExecutionPolicy Bypass -File build\tmp\ops_hardening_20261123\rollback.ps1 -DryRun     # show only
[CmdletBinding()]
param(
    [switch]$DryRun
)
$ErrorActionPreference = 'Stop'
$root = 'E:\079\v6.0Alixander\phoenix'
$base = Join-Path $root 'build\tmp\ops_hardening_20261123'
$stamp = (Get-Content -LiteralPath (Join-Path $base 'backup_stamp.txt') -Raw).Trim()
$bk = Join-Path $base ("backup\" + $stamp)
if (-not (Test-Path $bk)) { throw "backup dir missing: $bk" }

# backup flat name -> live relative path
$map = [ordered]@{
    'build__tmp__supervisor.ps1'                      = 'build\tmp\supervisor.ps1'
    'tools__supervisor_longrun.ps1'                   = 'tools\supervisor_longrun.ps1'
    'build__tmp__gateway_loop.ps1'                    = 'build\tmp\gateway_loop.ps1'
    'main_hub_parts__000_section_before_config.inc'   = 'main_hub_parts\000_section_before_config.inc'
    'main_hub_parts__111_class_gatewayserver.inc'     = 'main_hub_parts\111_class_gatewayserver.inc'
}
$manifest = Get-Content -LiteralPath (Join-Path $bk 'MANIFEST.txt') | Where-Object { $_ -match '^[\w\\\.]+__' }
$expected = @{}
foreach ($line in $manifest) {
    $parts = $line -split "`t"
    if ($parts.Count -ge 2 -and $parts[1] -match 'sha256=([0-9A-Fa-f]+)') { $expected[$parts[0]] = $matches[1] }
}

$failed = 0
foreach ($flat in $map.Keys) {
    $src = Join-Path $bk $flat
    $dstRel = $map[$flat]
    $dst = Join-Path $root $dstRel
    if (-not (Test-Path $src)) { Write-Warning "backup missing: $src"; $failed++; continue }
    $bkHash = (Get-FileHash -LiteralPath $src -Algorithm SHA256).Hash
    if ($expected.ContainsKey($dstRel) -and $expected[$dstRel] -ne $bkHash) {
        Write-Warning "backup hash mismatch for $dstRel (manifest=$($expected[$dstRel]) file=$bkHash)"
        $failed++
        continue
    }
    Write-Output ("ROLLBACK {0} <- {1} (sha256={2})" -f $dstRel, $flat, $bkHash.Substring(0, 12))
    if ($DryRun) { continue }
    Copy-Item -LiteralPath $src -Destination $dst -Force
    $newHash = (Get-FileHash -LiteralPath $dst -Algorithm SHA256).Hash
    if ($newHash -ne $bkHash) { Write-Warning "post-copy hash mismatch: $dst"; $failed++ }
}

if ($DryRun) {
    Write-Output 'DRY RUN ONLY: nothing written.'
} elseif ($failed -eq 0) {
    Write-Output ''
    Write-Output 'Rollback bytes restored.  Activation is NOT automatic:'
    Write-Output '  scripts : restart the PhoenixSupervisor scheduled task + gateway wrapper'
    Write-Output '  C++     : rebuild the image and reinstall it (gateway restart)'
    Write-Output 'See doc/v10.1/ops_hardening.md section 6.'
} else {
    Write-Error "rollback finished with $failed problem(s); inspect above."
}
