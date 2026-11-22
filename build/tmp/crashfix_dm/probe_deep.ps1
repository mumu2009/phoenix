# When the DeploymentMatrix test stalls, dump the gtest stack AND the stack of
# the python/cmd child the ONNX probe spawned.  Read-only diagnostics.
param(
    [string]$Filter = 'DeploymentMatrixLoadAll.AllGeneratedConfigsAreRunnable',
    [int]$WaitSec = 45,
    [string]$OutDir = 'build\tmp\crashfix_dm'
)
$ErrorActionPreference = 'Stop'
$Root = 'E:\079\v6.0Alixander\phoenix'
Set-Location $Root
New-Item -ItemType Directory -Force $OutDir | Out-Null
$stamp = Get-Date -Format 'yyyyMMdd_HHmmss'
$exe = Join-Path $Root 'build\tmp\w_buildspeed\gtest.parallel.exe'
$log = Join-Path $OutDir ("deep_{0}.log" -f $stamp)
$env:TMP = Join-Path $Root 'build\tmp'
$env:TEMP = $env:TMP
$p = Start-Process -FilePath $exe -ArgumentList @('--gtest_color=no', "--gtest_filter=$Filter") -WorkingDirectory $Root -PassThru -WindowStyle Hidden -RedirectStandardOutput $log -RedirectStandardError ($log -replace '\.log$', '.err')
$sw = [Diagnostics.Stopwatch]::StartNew()
while (-not $p.HasExited -and $sw.Elapsed.TotalSeconds -lt $WaitSec) { Start-Sleep -Milliseconds 500 }
if ($p.HasExited) { Write-Host ("EXITED code={0}" -f $p.ExitCode); exit 0 }
Write-Host ("STALLED pid={0}" -f $p.Id)
$gdb = 'C:\msys64\mingw64\bin\gdb.exe'
& $gdb -p $p.Id -batch -ex 'set pagination off' -ex 'thread apply all bt 6' 2>&1 | Set-Content -Path (Join-Path $OutDir ("deep_{0}.gtest.bt.txt" -f $stamp)) -Encoding utf8
$kids = @(Get-CimInstance Win32_Process | Where-Object { $_.ParentProcessId -eq $p.Id })
foreach ($k in $kids) {
    Write-Host ("child PID={0} NAME={1} CMD=[{2}] PATH={3}" -f $k.ProcessId, $k.Name, $k.CommandLine, $k.ExecutablePath)
}
$py = @(Get-CimInstance Win32_Process | Where-Object { $_.Name -match '^python' -and $_.ParentProcessId -in @($kids | ForEach-Object ProcessId) })
foreach ($q in $py) {
    Write-Host ("python PID={0} CMD=[{1}] PATH={2}" -f $q.ProcessId, $q.CommandLine, $q.ExecutablePath)
    & $gdb -p $q.ProcessId -batch -ex 'set pagination off' -ex 'thread apply all bt 12' 2>&1 | Set-Content -Path (Join-Path $OutDir ("deep_{0}.py{1}.bt.txt" -f $stamp, $q.ProcessId)) -Encoding utf8
}
try { & taskkill.exe /T /F /PID $p.Id 2>&1 | Out-Null } catch {}
exit 0
