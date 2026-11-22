@echo off
cd /d "E:\079\v6.0Alixander\phoenix"
"E:\079\v6.0Alixander\phoenix\build\tmp\crashfix_dm\gtest_build\gtest.crashfix.exe" --gtest_color=no --gtest_output=json:"E:\079\v6.0Alixander\phoenix\build\tmp\crashfix_dm\shards\gtest_shards_20261122_103316\s01.json" --gtest_filter="MathAddonTest.*:ContextPluginSubsystem.*:PluginOnStop.*:EmotionStateTest.*:PlatformManagerSelfTest.*:EmotionSystemProcessMessage.*:EmotionWeightMapperTest.*:EmotionTensorFromJson.*:SpiderAutonomyManagerTest.*:PluginOnReadData.*:GnnGALearnerLatest.*:PluginLifecycleTest.*:PromptSplitTest.*:ExploreWidth.*:LoggingPolicy.*:LoggerCXXInstance.*:InstinctJson.*:Subprocess.*:McpTransport.*" > "E:\079\v6.0Alixander\phoenix\build\tmp\crashfix_dm\shards\gtest_shards_20261122_103316\s01.log" 2>&1
exit /b %errorlevel%
