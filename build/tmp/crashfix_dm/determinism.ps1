# Before/after determinism evidence for the /phx-process_token crash.
# BEFORE = pre-gate binary (build-gcc/bin/llama-server-units2.exe, copied to
#          build/tmp/token_crash/bin/llama-server-phx-before.exe)
# AFTER  = gate build from build/tmp/token_crash/llama_build
# Each run: start a private sidecar llama-server (never a production port),
# wait for /health, run tools/phx_split_race_repro.py, then record the server
# process exit code.  Unique ports per binary; no production process is touched.
param(
    [string]$BeforeExe = 'build\tmp\token_crash\bin\llama-server-phx-before.exe',
    [string]$AfterExe = 'build\tmp\token_crash\bin\llama-server-phx-after.exe',
    [string]$Model = 'GGUF_models\tinyllama-1.1b-chat-v1.0.Q4_K_M.gguf',
    [int]$BeforeRuns = 3,
    [int]$AfterRuns = 2,
    [int]$Seconds = 45,
    [string]$OutDir = 'build\tmp\token_crash\determinism'
)
$ErrorActionPreference = 'Stop'
$Root = 'E:\079\v6.0Alixander\phoenix'
Set-Location $Root
New-Item -ItemType Directory -Force $OutDir | Out-Null
$env:TMP = Join-Path $Root 'build\tmp'
$env:TEMP = $env:TMP

function Run-One([string]$exe, [int]$port, [string]$label) {
    $out = Join-Path $OutDir ("$label`_$port.out.log")
    $err = Join-Path $OutDir ("$label`_$port.err.log")
    $args = @('-m', $Model, '--host', '127.0.0.1', '--port', "$port", '-c', '2048', '-ngl', '0', '--parallel', '3', '--no-webui')
    $p = Start-Process -FilePath $exe -ArgumentList $args -WorkingDirectory $Root -PassThru -WindowStyle Hidden -RedirectStandardOutput $out -RedirectStandardError $err
    $ready = $false
    for ($i = 0; $i -lt 120; $i++) {
        Start-Sleep -Milliseconds 500
        try { $h = Invoke-RestMethod -Uri "http://127.0.0.1:$port/health" -TimeoutSec 2; if ($h.status -eq 'ok') { $ready = $true; break } } catch {}
        if ($p.HasExited) { break }
    }
    if (-not $ready) {
        Write-Host ("[{0}] sidecar did not become ready (exit={1})" -f $label, $(if ($p.HasExited) { $p.ExitCode } else { 'running' }))
        if (-not $p.HasExited) { & taskkill.exe /T /F /PID $p.Id 2>&1 | Out-Null }
        return [pscustomobject]@{ label = $label; port = $port; ready = $false; server_exit = $null; verdict = $null }
    }
    $json = Join-Path $OutDir ("$label`_$port.repro.json")
    $reproOut = & python tools\phx_split_race_repro.py --port $port --seconds $Seconds --workers 2 --json-out $json 2>&1
    $reproExit = $LASTEXITCODE
    $verdict = 'UNKNOWN'
    if (Test-Path $json) { $verdict = (Get-Content $json -Raw | ConvertFrom-Json).verdict }
    $serverExit = $null
    if ($p.WaitForExit(15000)) { $serverExit = $p.ExitCode } else { & taskkill.exe /T /F /PID $p.Id 2>&1 | Out-Null; $serverExit = 'killed-by-harness' }
    Write-Host ("[{0}] repro_exit={1} verdict={2} server_exit={3} err_log={4}" -f $label, $reproExit, $verdict, $serverExit, $err)
    return [pscustomobject]@{ label = $label; port = $port; ready = $true; repro_exit = $reproExit; verdict = $verdict; server_exit = $serverExit; json = $json; err = $err }
}

$results = @()
for ($i = 1; $i -le $BeforeRuns; $i++) { $results += Run-One $BeforeExe (18330 + $i) "before_r$i" }
for ($i = 1; $i -le $AfterRuns; $i++) { $results += Run-One $AfterExe (18340 + $i) "after_r$i" }
$results | ConvertTo-Json -Depth 4 | Set-Content (Join-Path $OutDir 'summary.json') -Encoding utf8
$results | Format-Table -AutoSize | Out-String | Write-Host
