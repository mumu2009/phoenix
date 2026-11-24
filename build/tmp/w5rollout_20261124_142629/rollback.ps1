# rollback.ps1 - window-5 production rollout rollback (20261124_142629)
#
# Restores the exact pre-rollout state:
#   * config/phoenix.json              sha F3278E0F9AC99083BC8C107F5EB092F981664533EA10972A855221F3EF25499A
#   * build\tmp\gateway_loop.ps1       sha 8EB7A5218F4CCE7978AA6A2B9AB18CE68C3DD17C46DE53F67586FFD0CF36E6C0
#   * phoenix_main.exe                 sha 10D60071EFEB0A4EB5B76E28F0B97D61ED094CE26B8DA1663F1C822BDDF64FAA
#   * :8082 llama-server.exe           sha 6E2E86F834D23E8D95990E559DC81709FF398A3572A3BBDD0262EC19C36D9595
#   * restart via Scheduled Task PhoenixSupervisor
#
# Safety: stops only pids recorded in runtime_store\long_run (gateway_child.json,
# gateway_wrapper.pid) and the :5081/:8082 listener owners.  NEVER kills by image
# name.  :8093/:8100 are never stopped.
$ErrorActionPreference = 'Stop'
$repo = 'E:\079\v6.0Alixander\phoenix'
$here = $PSScriptRoot
$bk = Join-Path $here 'backup'
$L = Join-Path $here 'rollback_execution.txt'
function W($s) { Add-Content -LiteralPath $L -Value $s -Encoding utf8; Write-Host $s }
function Alive($id) { return [bool](Get-Process -Id $id -ErrorAction SilentlyContinue) }
W ("=== ROLLBACK " + (Get-Date -Format o) + " ===")
$runDir = Join-Path $repo 'runtime_store\long_run'
$childFile = Join-Path $runDir 'gateway_child.json'
$wrapperPidFile = Join-Path $runDir 'gateway_wrapper.pid'

# 1. stop the scheduled task and the supervisor instance
$child = $null
if (Test-Path $childFile) { try { $child = Get-Content $childFile -Raw | ConvertFrom-Json } catch {} }
$wrapperPid = 0
if (Test-Path $wrapperPidFile) { try { $wrapperPid = [int]((Get-Content $wrapperPidFile -Raw).Trim()) } catch {} }
$gwPid = if ($child -and $child.pid) { [int]$child.pid } else { 0 }
W "recorded gateway pid=$gwPid wrapper pid=$wrapperPid"
Stop-ScheduledTask -TaskName 'PhoenixSupervisor' -ErrorAction SilentlyContinue
Start-Sleep -Seconds 2
foreach ($id in @($gwPid, $wrapperPid)) {
    if ($id -gt 0 -and (Alive $id)) { W "stopping recorded pid=$id"; Stop-Process -Id $id -Force -ErrorAction SilentlyContinue }
}
$fePid = @(Get-NetTCPConnection -LocalPort 5081 -State Listen -ErrorAction SilentlyContinue | Select-Object -ExpandProperty OwningProcess -Unique)
foreach ($id in $fePid) { if ($id -gt 0) { W "stopping :5081 listener pid=$id"; Stop-Process -Id $id -Force -ErrorAction SilentlyContinue } }
Start-Sleep -Seconds 2

# 2. restore files (verify hashes)
$restore = @(
    @{ src = (Join-Path $bk 'phoenix_main.exe'); dst = (Join-Path $repo 'phoenix_main.exe'); sha = '10D60071EFEB0A4EB5B76E28F0B97D61ED094CE26B8DA1663F1C822BDDF64FAA' },
    @{ src = (Join-Path $bk 'phoenix.json'); dst = (Join-Path $repo 'config\phoenix.json'); sha = 'F3278E0F9AC99083BC8C107F5EB092F981664533EA10972A855221F3EF25499A' },
    @{ src = (Join-Path $bk 'gateway_loop.ps1'); dst = (Join-Path $repo 'build\tmp\gateway_loop.ps1'); sha = '8EB7A5218F4CCE7978AA6A2B9AB18CE68C3DD17C46DE53F67586FFD0CF36E6C0' }
)
foreach ($r in $restore) {
    $h = (Get-FileHash -LiteralPath $r.src -Algorithm SHA256).Hash
    if ($h -ne $r.sha) { throw "backup sha mismatch for $($r.src): $h" }
    Copy-Item -LiteralPath $r.src -Destination $r.dst -Force
    $h2 = (Get-FileHash -LiteralPath $r.dst -Algorithm SHA256).Hash
    if ($h2 -ne $r.sha) { throw "restored sha mismatch for $($r.dst)" }
    W "restored $($r.dst) sha=$h2"
}

# 3. restore :8082 old binary (shared build-cuda path)
$cudaPath = Join-Path $repo 'outsides\llamacpp\build-cuda\bin\Release\llama-server.exe'
$oldDst = Join-Path $bk 'llama-server-8082-before.exe'
$cur8082 = @(Get-NetTCPConnection -LocalPort 8082 -State Listen -ErrorAction SilentlyContinue | Select-Object -ExpandProperty OwningProcess -Unique)
foreach ($id in $cur8082) { if ($id -gt 0) { W "stopping :8082 listener pid=$id"; Stop-Process -Id $id -Force -ErrorAction SilentlyContinue } }
Start-Sleep -Seconds 2
if (Test-Path -LiteralPath $cudaPath) {
    $curSha = (Get-FileHash -LiteralPath $cudaPath -Algorithm SHA256).Hash
    if ($curSha -ne '6E2E86F834D23E8D95990E559DC81709FF398A3572A3BBDD0262EC19C36D9595') {
        $aside = $cudaPath + '.units-rollback-' + (Get-Date -Format 'yyyyMMdd_HHmmss')
        Move-Item -LiteralPath $cudaPath -Destination $aside -Force
        W "moved current :8082 image aside -> $aside"
    }
}
Copy-Item -LiteralPath $oldDst -Destination $cudaPath -Force
$h8082 = (Get-FileHash -LiteralPath $cudaPath -Algorithm SHA256).Hash
if ($h8082 -ne '6E2E86F834D23E8D95990E559DC81709FF398A3572A3BBDD0262EC19C36D9595') { throw 'restored :8082 sha mismatch' }
W "restored :8082 image sha=$h8082"
$model = Join-Path $repo 'GGUF_models\blobs\sha256-667b0c1932bc6ffc593ed1d03f895bf2dc8dc6df21db3042284a6f4416b06a29'
$cu = 'C:\Program Files\NVIDIA GPU Computing Toolkit\CUDA\v13.5\bin\x64;C:\Program Files\NVIDIA GPU Computing Toolkit\CUDA\v13.5\bin'
$env:PATH = "$cu;$repo;$env:PATH"
$srvArgs = @('-m', $model, '--host', '127.0.0.1', '--port', '8082', '--ctx-size', '2048', '--parallel', '3', '--threads', '8', '--n-gpu-layers', '99')
$p = Start-Process -FilePath $cudaPath -ArgumentList $srvArgs -WorkingDirectory $repo -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $here 'rollback_8082.out.log') -RedirectStandardError (Join-Path $here 'rollback_8082.err.log')
W "restarted :8082 old binary pid=$($p.Id)"
$ok = $false
for ($i = 0; $i -lt 120; $i++) { try { if ((Invoke-RestMethod 'http://127.0.0.1:8082/health' -TimeoutSec 3).status -eq 'ok') { $ok = $true; break } } catch {}; Start-Sleep 1 }
W "8082 healthy=$ok"

# 4. restart via scheduled task and verify
Start-ScheduledTask -TaskName 'PhoenixSupervisor'
$gw = $false
for ($i = 0; $i -lt 150; $i++) { try { if ((Invoke-RestMethod 'http://127.0.0.1:5096/api/health' -TimeoutSec 5).ok -eq $true) { $gw = $true; break } } catch {}; Start-Sleep 2 }
W "gateway healthy=$gw"
W ("config sha=" + (Get-FileHash -LiteralPath (Join-Path $repo 'config\phoenix.json') -Algorithm SHA256).Hash)
W ("gateway image sha=" + (Get-FileHash -LiteralPath (Join-Path $repo 'phoenix_main.exe') -Algorithm SHA256).Hash)
W ("8082 image sha=" + (Get-FileHash -LiteralPath $cudaPath -Algorithm SHA256).Hash)
$ch = Get-Content $childFile -Raw -ErrorAction SilentlyContinue
W ("gateway_child.json=" + $ch)
if (-not ($ok -and $gw)) { throw 'ROLLBACK HEALTH CHECK FAILED' }
W 'ROLLBACK OK'
