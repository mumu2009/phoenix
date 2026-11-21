@echo off
cd /d "E:\079\v6.0Alixander\phoenix"
set GTEST_TOTAL_SHARDS=8& set GTEST_SHARD_INDEX=7
"E:\079\v6.0Alixander\phoenix\build\tmp\w_buildspeed\gtest.parallel.exe" --gtest_color=no --gtest_output=json:"E:\079\v6.0Alixander\phoenix\build\tmp\w_buildspeed\gtest_shards_20261122_001850\s07.json" --gtest_filter="*Autonomy*:*Mission*:*Study*:*Population*:*Summon*:*Memetic*:*TinyExpert*:*Expert*" > "E:\079\v6.0Alixander\phoenix\build\tmp\w_buildspeed\gtest_shards_20261122_001850\s07.log" 2>&1
exit /b %errorlevel%
