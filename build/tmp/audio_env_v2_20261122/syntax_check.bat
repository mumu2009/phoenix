@echo off
rem Syntax-check ONLY the product TUs touched by this round (v10.1 defects 1+2).
rem Sidecar only: -fsyntax-only, no objects, no phoenix_main.exe, never compile.bat.
rem Uses the same conan include set as build\tmp\audio_env_probe_20261122\inc.rsp.
cd /d E:\079\v6.0Alixander\phoenix
set OUT=E:\079\v6.0Alixander\phoenix\build\tmp\audio_env_v2_20261122
set LOG=%OUT%\syntax_check.log
if exist "%LOG%" del /q "%LOG%"
set DEFS=-std=c++20 -fsyntax-only -DAI_EXTERNAL_BACKEND_COMPAT=1 -DAI_EXTERNAL_LEARNER_BRIDGE=1 -DHAVE_SQLITE -DPHOENIX_EDGE_IMAGE_ENABLED=1 -DPHOENIX_EDGE_SPEECH_ENABLED=1
set INC=@E:\079\v6.0Alixander\phoenix\build\tmp\audio_env_v2_20261122\inc_one_line.rsp

echo [check] speak_io.cpp (defect 1 producer, HAVE_VOSK off path) >> "%LOG%"
"C:\msys64\mingw64\bin\g++.exe" %DEFS% %INC% speak_io.cpp >> "%LOG%" 2>&1
echo     EXIT=%errorlevel% >> "%LOG%"

echo [check] audio_env_decomposer.cpp (N-class load + gate parser) >> "%LOG%"
"C:\msys64\mingw64\bin\g++.exe" %DEFS% %INC% audio_env_decomposer.cpp >> "%LOG%" 2>&1
echo     EXIT=%errorlevel% >> "%LOG%"

echo [check] external_mixed_modal_io.cpp (env wiring call site) >> "%LOG%"
"C:\msys64\mingw64\bin\g++.exe" %DEFS% %INC% external_mixed_modal_io.cpp >> "%LOG%" 2>&1
echo     EXIT=%errorlevel% >> "%LOG%"

echo [check] main.cpp (contains 116_section_tail.inc attachAudio seam) >> "%LOG%"
"C:\msys64\mingw64\bin\g++.exe" %DEFS% %INC% main.cpp >> "%LOG%" 2>&1
echo     EXIT=%errorlevel% >> "%LOG%"
echo done >> "%LOG%"
