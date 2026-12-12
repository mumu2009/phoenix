param(
    [Parameter(Mandatory=$true)][string]$Model,
    [Parameter(Mandatory=$true)][int]$Port,
    [Parameter(Mandatory=$true)][string]$ModelFile,
    [int]$Conc = 10,
    [int]$Threads = 14,
    [int]$Ctx = 8192,
    [string]$Deadline = "2026-12-12T19:30:00+08:00",
    [int]$MaxSeconds = 0,
    [int]$PairsPerStratum = 10,
    [string]$Only = ""
)
$ErrorActionPreference = "Stop"
$root = "E:\079\v6.0Alixander\phoenix\build\tmp\judge_sweep_20261212"
$srv  = "E:\079\v6.0Alixander\phoenix\outsides\llamacpp\build-gcc\bin\llama-server.exe"
$py   = "E:\079\v6.0Alixander\phoenix\runtime_store\intent_train_venv\Scripts\python.exe"
$out  = Join-Path $root "logs\srv_${Model}_$Port.out.log"
$err  = Join-Path $root "logs\srv_${Model}_$Port.err.log"
if (-not (Test-Path $ModelFile)) { throw "model missing: $ModelFile" }
Push-Location $root
$proc = Start-Process -FilePath $srv -ArgumentList @(
    "-m", $ModelFile, "-ngl", "0", "-t", "$Threads", "-tb", "$Threads",
    "-c", "$Ctx", "-np", "$Conc", "--host", "127.0.0.1", "--port", "$Port",
    "--alias", $Model, "--no-warmup"
) -RedirectStandardOutput $out -RedirectStandardError $err -PassThru -WindowStyle Hidden
$proc.Id | Set-Content -Encoding ascii (Join-Path $root "logs\srv_${Model}_$Port.pid")
$t0 = Get-Date
$ok = $false
for ($i = 0; $i -lt 300; $i++) {
    Start-Sleep -Milliseconds 700
    if ($proc.HasExited) { Write-Host "SERVER EXITED code=$($proc.ExitCode)"; Get-Content $err -Tail 25; exit 2 }
    try {
        $r = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/health" -TimeoutSec 2
        if ($r.status -eq "ok") { $ok = $true; break }
    } catch { }
}
if (-not $ok) { Write-Host "health TIMEOUT"; Get-Content $err -Tail 40; exit 3 }
Write-Host ("health OK after {0:N1}s model={1} port={2} conc={3}" -f ((Get-Date)-$t0).TotalSeconds, $Model, $Port, $Conc)
$args = @("scripts\jsp_run.py", "--model", $Model, "--port", "$Port", "--conc", "$Conc", "--deadline", $Deadline, "--pairs-per-stratum", "$PairsPerStratum")
if ($MaxSeconds -gt 0) { $args += @("--max-seconds", "$MaxSeconds") }
& $py @args
$rc = $LASTEXITCODE
try { $proc.CloseMainWindow() | Out-Null } catch { }
Start-Sleep -Milliseconds 500
if (-not $proc.HasExited) { Stop-Process -Id $proc.Id -Force -ErrorAction SilentlyContinue }
Start-Sleep -Milliseconds 500
Pop-Location
Write-Host "runner rc=$rc; server stopped"
exit $rc
