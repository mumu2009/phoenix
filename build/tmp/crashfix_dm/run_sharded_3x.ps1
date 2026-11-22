# Repeat the exact 16-shard suite-group run (the configuration whose s05/s07
# stalled for 2 h and whose s01 failed 5 EmotionSystemLifecycle tests) three
# times against the fixed sidecar binary.
param(
    [string]$Exe = 'build\tmp\crashfix_dm\gtest_build\gtest.crashfix.exe',
    [int]$Runs = 3,
    [int]$Shards = 16,
    [string]$OutDir = 'build\tmp\crashfix_dm\shards'
)
$ErrorActionPreference = 'Stop'
$Root = 'E:\079\v6.0Alixander\phoenix'
Set-Location $Root
$runner = Join-Path $Root 'tools\run_gtest_parallel.ps1'
$exeAbs = Join-Path $Root $Exe
for ($i = 1; $i -le $Runs; $i++) {
    Write-Host ("=== sharded run {0}/{1} ({2} shards, suite groups) ===" -f $i, $Runs, $Shards)
    & pwsh -NoProfile -File $runner -Shards $Shards -ShardMode suite -Executable $exeAbs -OutDir $OutDir -TimeoutSec 1200
    Write-Host ("=== run {0} exit={1} ===" -f $i, $LASTEXITCODE)
}
