@echo off
setlocal EnableExtensions
chcp 65001 >nul
cd /d "%~dp0"

rem User steps:
rem 1. Put this bat in the extracted Odin root folder.
rem 2. Make sure phoenix_main.exe is next to this bat.
rem 3. Make sure GGUF_models is in the same folder.
rem 4. Run this bat and input 079.
rem Note: the repo runtime flag is "llamacpp".

echo.
if defined ODIN_INTERNAL_NAME (
    set "INTERNAL_NAME=%ODIN_INTERNAL_NAME%"
    echo 这个软件的内部名称是什么: %INTERNAL_NAME%
) else (
    set /p "INTERNAL_NAME=这个软件的内部名称是什么: "
)

if /I not "%INTERNAL_NAME%"=="079" (
    echo.
    echo [ERROR] Authorization failed.
    pause
    exit /b 1
)

if /I "%ODIN_ONECLICK_DRY_RUN%"=="1" (
    echo .\phoenix_main.exe --port=5080 --study-port=5081 --frontend-enabled=true --http-log=false --frontend-http-log=false --using-ollama=false --transformer-mode=llamacpp --external-auto-launch=true --llamacpp-base-url=http://127.0.0.1:8082 --gguf-models-dir=GGUF_models
    exit /b 0
)

rem Process isolation: stop ONLY this workspace's own phoenix_main/bug_shooter.
rem A global taskkill /IM here used to kill other lines' gateways (A5/A1.4/B).
if exist "tools\stop_own_processes.ps1" (
  powershell -NoProfile -ExecutionPolicy Bypass -File "tools\stop_own_processes.ps1" -Root "%CD%" -Name phoenix_main.exe,bug_shooter.exe >nul 2>&1
) else (
  echo [WARN] tools\stop_own_processes.ps1 not found; not stopping any process (no global taskkill).
)

rem v10.1 maintenance 2026-12-01: warm ONNX encoder (bounded, fail-open).
rem Start the helper DETACHED (no pipe/wait: the service is long-lived), then
rem opt in optimistically. If the helper fails, the C++ seam fails open to the
rem shipped one-shot runner, so this can never block or break startup.
start "" /b powershell -NoProfile -ExecutionPolicy Bypass -File "tools\start_warm_onnx.ps1" -Quiet
set "AI_WARM_ONNX=1"
set "AI_WARM_ONNX_URL=http://127.0.0.1:5118"

.\phoenix_main.exe --port=5080 --study-port=5081 --frontend-enabled=true --http-log=false --frontend-http-log=false --using-ollama=false --transformer-mode=llamacpp --external-auto-launch=true --llamacpp-base-url=http://127.0.0.1:8082 --gguf-models-dir=GGUF_models