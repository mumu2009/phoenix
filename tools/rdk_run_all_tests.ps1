# Run full test matrix: host gtest + RDK api_regression + RDK ui_e2e.
param(
    [string]$RdkHost = "192.168.0.107",
    [switch]$SkipGtest,
    [switch]$SkipApiRegression,
    [switch]$SkipUiE2e,
    [switch]$RestartRdkTestStack
)

$PhoenixRoot = Split-Path $PSScriptRoot -Parent
Set-Location $PhoenixRoot

Write-Host "=== [1/4] Host gtest ===" -ForegroundColor Cyan
if (-not $SkipGtest) {
    if (-not (Test-Path ".\gtest_runner.exe")) {
        throw "gtest_runner.exe missing; run compile_gtest.bat first"
    }
    & ".\gtest_runner.exe" --gtest_color=yes
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

if ($RestartRdkTestStack) {
    Write-Host "=== [2/4] Restart RDK in PHOENIX_TEST_MODE ===" -ForegroundColor Cyan
    python "$PhoenixRoot\..\x5_runner.py" put "$PhoenixRoot\tools\rdk_test_env.sh" "/media/KINGSTON/v6.0Alixander/phoenix/tools/rdk_test_env.sh"
    python "$PhoenixRoot\..\x5_runner.py" put "$PhoenixRoot\tools\rdk_runtime_snapshot.sh" "/media/KINGSTON/v6.0Alixander/phoenix/tools/rdk_runtime_snapshot.sh"
    python "$PhoenixRoot\..\x5_runner.py" put "$PhoenixRoot\tools\rdk_netboot_build_and_run.sh" "/media/KINGSTON/v6.0Alixander/phoenix/tools/rdk_netboot_build_and_run.sh"
    python "$PhoenixRoot\..\x5_runner.py" run "pkill -9 phoenix_main; pkill -9 llama-server; sleep 2; cd /media/KINGSTON/v6.0Alixander/phoenix && PHOENIX_TEST_MODE=1 NETBOOT_HOST=192.168.0.104 bash tools/rdk_netboot_build_and_run.sh"
}

Write-Host "=== [3/4] RDK chat bench (manual content check) ===" -ForegroundColor Cyan
python "$PhoenixRoot\tools\rdk_chat_bench.py" --base "http://${RdkHost}:5080" --timeout 120
if ($LASTEXITCODE -ne 0) {
    Write-Host "[WARN] bench reported issues; continuing regression" -ForegroundColor Yellow
}

if (-not $SkipApiRegression) {
    Write-Host "=== [4/4] API regression against RDK ===" -ForegroundColor Cyan
    powershell -ExecutionPolicy Bypass -File "$PhoenixRoot\test-tools\api_regression.ps1" `
        -BaseUrl "http://${RdkHost}:5080" `
        -AuthBaseUrl "http://${RdkHost}:5081" `
        -RdkMode `
        -RequestTimeoutSec 120 `
        -StepTimeoutSec 300 `
        -WarmupTimeoutSec 120 `
        -SkipExtendedChecks
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

if (-not $SkipUiE2e) {
    Write-Host "=== [5/5] UI E2E (user simulation) ===" -ForegroundColor Cyan
    $env:PHOENIX_UI_URL = "http://${RdkHost}:5081"
    python "$PhoenixRoot\test-tools\ui_e2e_test.py"
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

Write-Host "=== ALL TESTS COMPLETE ===" -ForegroundColor Green
