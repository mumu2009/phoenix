# Sidecar probe: run one DeploymentMatrix test and capture a stack if it stalls.
# Never touches the live gateway/llama-servers. Unique work dir + unique log names.
param(
    [string]$Filter = 'DeploymentMatrixLoadAll.AllGeneratedConfigsAreRunnable',
    [int]$WaitSec = 180,
    [string]$OutDir = 'build\tmp\crashfix_dm'
)
$ErrorActionPreference = 'Stop'
$Root = 'E:\079\v6.0Alixander\phoenix'
Set-Location $Root
New-Item -ItemType Directory -Force $OutDir | Out-Null
$stamp = Get-Date -Format 'yyyyMMdd_HHmmss'
$exe = Join-Path $Root 'build\tmp\w_buildspeed\gtest.parallel.exe'
$log = Join-Path $OutDir ("probe_{0}_{1}.log" -f ($Filter -replace '[^A-Za-z0-9]', '_'), $stamp)
$bt  = Join-Path $OutDir ("probe_{0}_{1}.bt.txt" -f ($Filter -replace '[^A-Za-z0-9]', '_'), $stamp)
$env:TMP = Join-Path $Root 'build\tmp'
$env:TEMP = $env:TMP
$p = Start-Process -FilePath $exe -ArgumentList @('--gtest_color=no', "--gtest_filter=$Filter", '--gtest_output=json:' + ($log -replace '\.log$', '.json')) -WorkingDirectory $Root -PassThru -WindowStyle Hidden -RedirectStandardOutput $log -RedirectStandardError ($log -replace '\.log$', '.err')
$sw = [Diagnostics.Stopwatch]::StartNew()
while (-not $p.HasExited -and $sw.Elapsed.TotalSeconds -lt $WaitSec) { Start-Sleep -Milliseconds 500 }
if ($p.HasExited) {
    Write-Host ("EXITED after {0:N1}s code={1} log={2}" -f $sw.Elapsed.TotalSeconds, $p.ExitCode, $log)
    exit 0
}
Write-Host ("STILL RUNNING after {0}s pid={1}; attaching gdb" -f $WaitSec, $p.Id)
$gdb = 'C:\msys64\mingw64\bin\gdb.exe'
& $gdb -p $p.Id -batch -ex 'set pagination off' -ex 'thread apply all bt' 2>&1 | Set-Content -Path $bt -Encoding utf8
Write-Host ("gdb dump -> {0}" -f $bt)
# Kill only the probe process we started.
try { & taskkill.exe /T /F /PID $p.Id 2>&1 | Out-Null } catch {}
exit 0
