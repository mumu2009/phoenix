# Capture the child process tree when a DeploymentMatrix test stalls in the
# ONNX-runtime probe.  Read-only diagnostics; unique logs.
param(
    [string]$Filter = 'DeploymentMatrixLoadAll.AllGeneratedConfigsAreRunnable',
    [int]$WaitSec = 60,
    [string]$OutDir = 'build\tmp\crashfix_dm'
)
$ErrorActionPreference = 'Stop'
$Root = 'E:\079\v6.0Alixander\phoenix'
Set-Location $Root
New-Item -ItemType Directory -Force $OutDir | Out-Null
$stamp = Get-Date -Format 'yyyyMMdd_HHmmss'
$exe = Join-Path $Root 'build\tmp\w_buildspeed\gtest.parallel.exe'
$log = Join-Path $OutDir ("tree_{0}.log" -f $stamp)
$tree = Join-Path $OutDir ("tree_{0}.txt" -f $stamp)
$env:TMP = Join-Path $Root 'build\tmp'
$env:TEMP = $env:TMP
$p = Start-Process -FilePath $exe -ArgumentList @('--gtest_color=no', "--gtest_filter=$Filter") -WorkingDirectory $Root -PassThru -WindowStyle Hidden -RedirectStandardOutput $log -RedirectStandardError ($log -replace '\.log$', '.err')
$sw = [Diagnostics.Stopwatch]::StartNew()
while (-not $p.HasExited -and $sw.Elapsed.TotalSeconds -lt $WaitSec) { Start-Sleep -Milliseconds 500 }
if ($p.HasExited) { Write-Host ("EXITED code={0}" -f $p.ExitCode); exit 0 }
$lines = @()
$procs = Get-CimInstance Win32_Process | Where-Object { $_.Name -match 'python|cmd|gtest' }
foreach ($pr in $procs) {
    $lines += ("PID={0} PPID={1} NAME={2} CMD={3}" -f $pr.ProcessId, $pr.ParentProcessId, $pr.Name, ($pr.CommandLine -replace "`r?`n", ' '))
}
$lines | Set-Content -Path $tree -Encoding utf8
Write-Host ("STALLED pid={0}; process tree -> {1}" -f $p.Id, $tree)
Get-Content $tree | Write-Host
& 'C:\msys64\mingw64\bin\gdb.exe' -p $p.Id -batch -ex 'set pagination off' -ex 'thread apply all bt 8' 2>&1 | Set-Content -Path ($tree -replace '\.txt$', '.bt.txt') -Encoding utf8
try { & taskkill.exe /T /F /PID $p.Id 2>&1 | Out-Null } catch {}
exit 0
