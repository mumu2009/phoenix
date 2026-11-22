@echo off
cd /d "E:\079\v6.0Alixander\phoenix"
set GTEST_TOTAL_SHARDS=8& set GTEST_SHARD_INDEX=4
"E:\079\v6.0Alixander\phoenix\build\tmp\crashfix_dm\gtest_build\gtest.crashfix2.exe" --gtest_color=no --gtest_output=json:"E:\079\v6.0Alixander\phoenix\build\tmp\crashfix_dm\proof\gtest_shards_20261122_110017\s04.json" --gtest_filter="MathAddonTest.*:EmotionPluginManagerLifecycle.*:PluginOnRequest.*:EmotionSystemLifecycle.*:ContextEntryTest.*:TokenizerTest.*:EmotionStateStability.*:EmotionAnalyzerCombineEmotions.*:V51RuntimeProcess.*:TokenCounterEstimateEntries.*:AddonManagerAddBuiltin.*:FullSystemIntegrationTest.*:ImageEncoderVariantTest.*:SummonSelect.*:WorkspaceSandbox.*:ActiveInferenceProtocol.*:PluginConfigManagerTest.*:MissionPressureTest.*:ProductMonitorDb.*" > "E:\079\v6.0Alixander\phoenix\build\tmp\crashfix_dm\proof\gtest_shards_20261122_110017\s04.log" 2>&1
exit /b %errorlevel%
