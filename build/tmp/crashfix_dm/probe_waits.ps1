# Diagnostics for the stalled ONNX probe child: thread wait reasons, modules.
param(
    [string]$Filter = 'DeploymentMatrixLoadAll.AllGeneratedConfigsAreRunnable',
    [int]$WaitSec = 35,
    [string]$OutDir = 'build\tmp\crashfix_dm'
)
$ErrorActionPreference = 'Stop'
$Root = 'E:\079\v6.0Alixander\phoenix'
Set-Location $Root
New-Item -ItemType Directory -Force $OutDir | Out-Null
$stamp = Get-Date -Format 'yyyyMMdd_HHmmss'
$exe = Join-Path $Root 'build\tmp\w_buildspeed\gtest.parallel.exe'
$env:TMP = Join-Path $Root 'build\tmp'
$env:TEMP = $env:TMP
$p = Start-Process -FilePath $exe -ArgumentList @('--gtest_color=no', "--gtest_filter=$Filter") -WorkingDirectory $Root -PassThru -WindowStyle Hidden -RedirectStandardOutput (Join-Path $OutDir "waits_{0}.log" -f $stamp) -RedirectStandardError (Join-Path $OutDir "waits_{0}.err" -f $stamp)
$sw = [Diagnostics.Stopwatch]::StartNew()
while (-not $p.HasExited -and $sw.Elapsed.TotalSeconds -lt $WaitSec) { Start-Sleep -Milliseconds 500 }
if ($p.HasExited) { Write-Host ("EXITED code={0}" -f $p.ExitCode); exit 0 }
$all = @(Get-CimInstance Win32_Process)
$py = @($all | Where-Object { $_.Name -eq 'python.exe' -and $_.CommandLine -like '*import onnxruntime*' })
foreach ($q in $py) {
    Write-Host ("python PID={0} CMD=[{1}]" -f $q.ProcessId, $q.CommandLine)
    $proc = Get-Process -Id $q.ProcessId -ErrorAction SilentlyContinue
    if ($proc) {
        Write-Host ("  CPU={0} WorkingSet={1} Threads={2} Start={3}" -f $proc.CPU, $proc.WorkingSet64, $proc.Threads.Count, $proc.StartTime)
        $proc.Threads | ForEach-Object { Write-Host ("  thread {0} state={1} wait={2} start={3}" -f $_.Id, $_.ThreadState, $_.WaitReason, $_.StartAddress) }
        $proc.Modules | Where-Object { $_.ModuleName -match 'onnx|python|vcruntime' } | ForEach-Object { Write-Host ("  module {0} {1}" -f $_.ModuleName, $_.FileName) }
    }
}
$envDump = @"
PYTHONHOME=[$env:PYTHONHOME]
PYTHONPATH=[$env:PYTHONPATH]
PHOENIX_PYTHON=[$env:PHOENIX_PYTHON]
"@
Write-Host $envDump
try { & taskkill.exe /T /F /PID $p.Id 2>&1 | Out-Null } catch {}
exit 0
