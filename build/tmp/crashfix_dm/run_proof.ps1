# Focused proof: the exact s01 shard test set from the failing 2026-11-22
# 00:19:19 run, executed by the sharded runner three times with NATIVE sharding
# (tests of one suite are spread across shard processes, which is the strongest
# test for the per-test-directory isolation fix), plus one run each of the two
# shard filters (s05, s07) that stalled for two hours.
param(
    [string]$Exe = 'build\tmp\crashfix_dm\gtest_build\gtest.crashfix2.exe',
    [int]$Runs = 3,
    [string]$OutDir = 'build\tmp\crashfix_dm\proof'
)
$ErrorActionPreference = 'Stop'
$Root = 'E:\079\v6.0Alixander\phoenix'
Set-Location $Root
$runner = Join-Path $Root 'tools\run_gtest_parallel.ps1'
$exeAbs = Join-Path $Root $Exe

$s01 = 'MathAddonTest.*:EmotionPluginManagerLifecycle.*:PluginOnRequest.*:EmotionSystemLifecycle.*:ContextEntryTest.*:TokenizerTest.*:EmotionStateStability.*:EmotionAnalyzerCombineEmotions.*:V51RuntimeProcess.*:TokenCounterEstimateEntries.*:AddonManagerAddBuiltin.*:FullSystemIntegrationTest.*:ImageEncoderVariantTest.*:SummonSelect.*:WorkspaceSandbox.*:ActiveInferenceProtocol.*:PluginConfigManagerTest.*:MissionPressureTest.*:ProductMonitorDb.*'
$s05 = 'MissionUnitWorkflow.*:AddonSystemTest.*:SummaryModelTest.*:ContextCacheTest.*:PluginOnUnload.*:ReinforcementLearnerLifecycle.*:ContextCacheLifecycle.*:EmotionSystemGetContext.*:ModelLifecycleDeployTarget.*:EmotionSystemProcessMessage.*:Database079ModuleTest.*:EmotionAnalyzerTest.*:HardEmbedTest.*:DeploymentMatrixEndToEnd.*:SelfMindTest.*:AttentionSinkManager.*:SemanticSlicer.*:MathAddonCreation.*:McpTransport.*:MissionWorkspaceTest.*:ProjectionBound.*'
$s07 = 'ComputerShellAddonTest.*:ModernContextManagerLifecycle.*:GnnGALearnerLatest.*:BugShooterSpecTest.*:BackendRuntimeSpecTest.*:EmotionTensorFromJson.*:GnnGALearnerEvolve.*:EmotionAnalyzerAnalyzeAudio.*:ContextEntryToJson.*:PluginOnWriteData.*:PluginOnResponse.*:PluginOnReadData.*:PrimalSensationTest.*:ReinforcementLearnerRefreshTests.*:SignalMatrixUnitTest.*:LoggerCXXInstance.*:ContextCompressor.*:DeploymentMatrixLoadAll.*:MissionEvolutionEdgeCases.*:UnitQueryIO.*'

for ($i = 1; $i -le $Runs; $i++) {
    Write-Host ("=== s01-equivalent native sharded run {0}/{1} ===" -f $i, $Runs)
    & pwsh -NoProfile -File $runner -Shards 8 -ShardMode native -Filter $s01 -Executable $exeAbs -OutDir $OutDir -TimeoutSec 2400
    Write-Host ("=== s01 run {0} exit={1} ===" -f $i, $LASTEXITCODE)
}
foreach ($pair in @(@('s05', $s05), @('s07', $s07))) {
    $name = $pair[0]; $filter = $pair[1]
    Write-Host ("=== {0}-equivalent full shard run (single process, exact original filter) ===" -f $name)
    & pwsh -NoProfile -File $runner -Shards 1 -ShardMode suite -Filter $filter -Executable $exeAbs -OutDir $OutDir -TimeoutSec 2400
    Write-Host ("=== {0} exit={1} ===" -f $name, $LASTEXITCODE)
}
