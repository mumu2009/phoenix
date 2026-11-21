# Host ablation launcher. PowerShell only. Args go to python as-is.
# No args => --run. Do not use cmd/bat.
#
#   .\host_ablation.ps1
#   .\host_ablation.ps1 --run
#   .\host_ablation.ps1 --check
#   .\host_ablation.ps1 --run --hours-per 2 --max-workers 0
#
# --run / -Run / --check / -Check all work.
# Never curl llama /health. Never taskkill by image name.

$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$env:PYTHONIOENCODING = "utf-8"

$Phoenix = Split-Path -Parent $PSScriptRoot
$Repo = Split-Path -Parent $Phoenix
$PyScript = Join-Path $PSScriptRoot "host_ablation.py"

$py = $env:PHOENIX_PYTHON
if (-not $py) {
    foreach ($c in @(
        (Join-Path $Repo ".venv\Scripts\python.exe"),
        (Join-Path $Phoenix "Python314\python.exe")
    )) {
        if (Test-Path $c) { $py = $c; break }
    }
}
if (-not $py) { $py = "python" }

function Convert-AblationArg([string]$a) {
    switch ($a.ToLowerInvariant()) {
        "-run" { return "--run" }
        "--run" { return "--run" }
        "-check" { return "--check" }
        "--check" { return "--check" }
        "-why" { return "--why" }
        "--why" { return "--why" }
        "-list" { return "--list" }
        "--list" { return "--list" }
        "-summarize" { return "--summarize" }
        "--summarize" { return "--summarize" }
        "-stopllama" { return "--stop-llama" }
        "-stop-llama" { return "--stop-llama" }
        "--stop-llama" { return "--stop-llama" }
        default { return $a }
    }
}

$norm = @()
foreach ($a in $args) {
    $norm += ,(Convert-AblationArg ([string]$a))
}
if ($norm.Count -eq 0) { $norm = @("--run") }

Write-Host ("python {0} {1}" -f $PyScript, ($norm -join " "))
Write-Host ("logs: {0}" -f (Join-Path $Phoenix "runtime_store\ablation_host"))
Write-Host "Single llama + single phoenix. CPU threads = cores-2. No args = --run."
& $py $PyScript @norm
exit $LASTEXITCODE
