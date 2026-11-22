# Deeper probe: walk the whole descendant tree of the stalled gtest and dump
# the stack of every descendant python (the ONNX probe child).
param(
    [string]$Filter = 'DeploymentMatrixLoadAll.AllGeneratedConfigsAreRunnable',
    [int]$WaitSec = 40,
    [string]$OutDir = 'build\tmp\crashfix_dm'
)
$ErrorActionPreference = 'Stop'
$Root = 'E:\079\v6.0Alixander\phoenix'
Set-Location $Root
New-Item -ItemType Directory -Force $OutDir | Out-Null
$stamp = Get-Date -Format 'yyyyMMdd_HHmmss'
$exe = Join-Path $Root 'build\tmp\w_buildspeed\gtest.parallel.exe'
$log = Join-Path $OutDir ("deep2_{0}.log" -f $stamp)
$env:TMP = Join-Path $Root 'build\tmp'
$env:TEMP = $env:TMP
$p = Start-Process -FilePath $exe -ArgumentList @('--gtest_color=no', "--gtest_filter=$Filter") -WorkingDirectory $Root -PassThru -WindowStyle Hidden -RedirectStandardOutput $log -RedirectStandardError ($log -replace '\.log$', '.err')
$sw = [Diagnostics.Stopwatch]::StartNew()
while (-not $p.HasExited -and $sw.Elapsed.TotalSeconds -lt $WaitSec) { Start-Sleep -Milliseconds 500 }
if ($p.HasExited) { Write-Host ("EXITED code={0}" -f $p.ExitCode); exit 0 }
Write-Host ("STALLED pid={0}" -f $p.Id)
$all = @(Get-CimInstance Win32_Process)
$desc = @($p.Id)
for ($depth = 0; $depth -lt 4; $depth++) {
    $next = @()
    foreach ($pr in $all) {
        if ($desc -contains $pr.ParentProcessId -and $desc -notcontains $pr.ProcessId) {
            $next += $pr.ProcessId
            Write-Host ("depth{0} PID={1} PPID={2} NAME={3} CMD=[{4}] PATH=[{5}]" -f $depth, $pr.ProcessId, $pr.ParentProcessId, $pr.Name, $pr.CommandLine, $pr.ExecutablePath)
        }
    }
    if ($next.Count -eq 0) { break }
    $desc += $next
}
$gdb = 'C:\msys64\mingw64\bin\gdb.exe'
& $gdb -p $p.Id -batch -ex 'set pagination off' -ex 'thread apply all bt 8' 2>&1 | Set-Content -Path (Join-Path $OutDir ("deep2_{0}.gtest.bt.txt" -f $stamp)) -Encoding utf8
foreach ($pr in $all) {
    if ($desc -contains $pr.ProcessId -and $pr.Name -match '^python') {
        Write-Host ("attach gdb to python {0}" -f $pr.ProcessId)
        & $gdb -p $pr.ProcessId -batch -ex 'set pagination off' -ex 'thread apply all bt 15' 2>&1 | Set-Content -Path (Join-Path $OutDir ("deep2_{0}.py{1}.bt.txt" -f $stamp, $pr.ProcessId)) -Encoding utf8
    }
}
try { & taskkill.exe /T /F /PID $p.Id 2>&1 | Out-Null } catch {}
exit 0
