@echo off
rem Sidecar build: v10.1 defect-1 ASR word-span contract test, then the
rem 4-class env-decomposer probe + the product-seam harness.
rem NEVER runs compile.bat / compile_next.bat; every output is unique to
rem build\tmp\audio_env_v2_20261122\ so parallel builders cannot collide.
rem Rebuild the JSONCPP sources locally (they are the conan *sources*, not a
rem linked lib) - the test must run the REAL gate parser, so jsoncpp is needed.
cd /d E:\079\v6.0Alixander\phoenix
set "ROOT=E:\079\v6.0Alixander\phoenix"
set "OUT=%ROOT%\build\tmp\audio_env_v2_20261122"
set "NL=%ROOT%\build\conan_home\p\nlohm1bed1ddc0a2fa\p\include"
set "JC=%ROOT%\build\conan_home\p\jsonc3cc8376579210\s\src"
set "LOG=%OUT%\build.log"
if exist "%LOG%" del /q "%LOG%"

echo [1/4] asr word-span contract test >> "%LOG%"
"C:\msys64\mingw64\bin\g++.exe" -std=c++20 -O2 -Wall -Wextra -Wno-unused-parameter ^
  -I"%ROOT%" -I"%NL%" -I"%JC%\include" ^
  -o "%OUT%\asr_words_spans_test_20261122.exe" ^
  tools\asr_words_spans_test.cpp audio_env_decomposer.cpp memetic_frame.cpp ^
  "%JC%\src\lib_json\json_reader.cpp" "%JC%\src\lib_json\json_value.cpp" ^
  "%JC%\src\lib_json\json_writer.cpp" >> "%LOG%" 2>&1
echo     EXIT=%errorlevel% >> "%LOG%"

echo [2/4] 4-class env probe >> "%LOG%"
"C:\msys64\mingw64\bin\g++.exe" -std=c++20 -O2 ^
  -I"%ROOT%" -I"%NL%" ^
  -o "%OUT%\audio_env_probe_v2_20261122.exe" ^
  tools\audio_env_decomp_probe.cpp audio_env_decomposer.cpp memetic_frame.cpp >> "%LOG%" 2>&1
echo     EXIT=%errorlevel% >> "%LOG%"

echo [3/4] product-seam unit harness >> "%LOG%"
"C:\msys64\mingw64\bin\g++.exe" -std=c++20 -O2 ^
  -I"%ROOT%" -I"%NL%" ^
  -I"%ROOT%\build\conan_home\p\eigen5481853932f72\p\include\eigen3" ^
  -o "%OUT%\audio_env_unit_harness_v2_20261122.exe" ^
  tools\audio_env_unit_harness.cpp audio_env_decomposer.cpp memetic_frame.cpp >> "%LOG%" 2>&1
echo     EXIT=%errorlevel% >> "%LOG%"

echo [4/4] attachAudio metadata type check (116_section_tail.inc block) >> "%LOG%"
"C:\msys64\mingw64\bin\g++.exe" -std=c++20 -O2 -Wall -Wextra ^
  -I"%NL%" ^
  -o "%OUT%\attach_audio_metadata_check_20261122.exe" ^
  tools\attach_audio_metadata_check.cpp >> "%LOG%" 2>&1
echo     EXIT=%errorlevel% >> "%LOG%"
echo done >> "%LOG%"
