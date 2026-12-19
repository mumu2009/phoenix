@echo off
rem C20 merged C17/C18 application-lineage path -- dedicated offline target.
rem Not part of compile.bat / compile_gtest.bat; no host startup hook.
setlocal
cd /d "%~dp0..\.."
if not exist "build\tmp\c20" mkdir "build\tmp\c20"
echo [C20] building merged offline tool...
g++ -std=c++20 -O2 -Wall -Wextra -Wno-unused-function -I . ^
  -o "build\tmp\c20\meme_lineage_application_side_table.exe" ^
  "research\meme_lineage_c20\meme_lineage_application_side_table.cpp" ^
  "memetic_frame.cpp" "memetic_generator.cpp" > "build\tmp\c20\build_c20_offline.log" 2>&1
if errorlevel 1 (
  echo [C20] build FAILED; see build\tmp\c20\build_c20_offline.log
  type "build\tmp\c20\build_c20_offline.log"
  exit /b 1
)
echo [C20] build OK
echo [C20] running real-data C20 test...
python "research\meme_lineage_c20\meme_lineage_c20_merge_test.py" ^
  --exe "build\tmp\c20\meme_lineage_application_side_table.exe" ^
  --out-dir "build\tmp\c20\test_out"
if errorlevel 1 (
  echo [C20] test FAILED
  exit /b 1
)
echo [C20] build/test OK
endlocal
