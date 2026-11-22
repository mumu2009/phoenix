# Concurrent-suite isolation proof: N copies of the SAME gtest binary run the
# fixed-path EmotionSystem suites simultaneously in one working directory.
# Before the fix (fixed test_lifecycle_*.db names) the copies collide on
# Windows and fail with "filesystem error: cannot remove ... file in use".
# After the fix (per-test ScopedTempDir) all copies pass.
param(
    [Parameter(Mandatory = $true)][string]$Exe,
    [string]$Label = 'run',
    [int]$Copies = 4,
    [string]$OutDir = 'build\tmp\crashfix_dm'
)
$ErrorActionPreference = 'Stop'
$Root = 'E:\079\v6.0Alixander\phoenix'
Set-Location $Root
$stamp = Get-Date -Format 'yyyyMMdd_HHmmss'
$runDir = Join-Path (Join-Path $Root $OutDir) ("iso_{0}_{1}" -f $Label, $stamp)
New-Item -ItemType Directory -Force $runDir | Out-Null
# ONE shared working directory on purpose: that is the condition that broke.
$work = $Root

$env:TMP = Join-Path $Root 'build\tmp'
$env:TEMP = $env:TMP
$filter = 'EmotionSystemLifecycle.*:EmotionSystemProcessMessage.*:EmotionSystemGetContext.*:EmotionSystemGetState.*:EmotionSystemTest.*'
$procs = @()
for ($i = 0; $i -lt $Copies; $i++) {
    $out = Join-Path $runDir ("c{0}.log" -f $i)
    $err = Join-Path $runDir ("c{0}.err" -f $i)
    $p = Start-Process -FilePath $Exe -ArgumentList @('--gtest_color=no', '--gtest_brief=0', "--gtest_filter=$filter", "--gtest_output=json:$($out -replace '\.log$', '.json')") -WorkingDirectory $work -PassThru -WindowStyle Hidden -RedirectStandardOutput $out -RedirectStandardError $err
    $procs += $p
}
$ok = 0
foreach ($p in $procs) {
    if ($p.WaitForExit(600000)) {
        if ($p.ExitCode -eq 0) { $ok++ }
        Write-Host ("pid={0} exit={1}" -f $p.Id, $p.ExitCode)
    } else {
        Write-Host ("pid={0} TIMEOUT" -f $p.Id)
        & taskkill.exe /F /T /PID $p.Id 2>&1 | Out-Null
    }
}
$fails = 0
$removeErrors = 0
foreach ($f in Get-ChildItem $runDir -Filter 'c*.log') {
    $t = [string](Get-Content $f.FullName -Raw)
    $fails += ([regex]::Matches($t, '\[  FAILED  \]')).Count
    $removeErrors += ([regex]::Matches($t, 'cannot remove')).Count
}
Write-Host ("SUMMARY label={0} copies={1} copies_exit0={2}/{3} failed_test_lines={4} cannot_remove_hits={5} dir={6}" -f `
    $Label, $Copies, $ok, $Copies, $fails, $removeErrors, $runDir)
