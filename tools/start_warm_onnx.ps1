# tools/start_warm_onnx.ps1 - bounded, fail-open starter for the warm ONNX service.
#
# v10.1 maintenance 2026-12-01 (doc/v10.1/maintenance_20261201_prep.md).
#
# Called from:
#   - build\tmp\gateway_loop.ps1   (production wrapper, in-process dot-call)
#   - start_079_oneclick.bat      (legacy one-click, -EmitEnv consumed by cmd)
#   - the maintenance window / tests (standalone; prints JSON)
#
# Guarantees:
#   * BOUNDED: waits at most -BootTimeoutSec (default 20 s) for /health.
#   * FAIL-OPEN: never throws and never kills a process it did not start; on
#     any failure it sets AI_WARM_ONNX=0 and exits 1, which leaves the shipped
#     one-shot ONNX runner in charge.
#   * IDEMPOTENT: a healthy service for the same model is reused, so gateway
#     respawns do not reload the 54 MB encoder.
#   * LOOPBACK ONLY: 127.0.0.1, private port (default 5118).  No production
#     port is used.
param(
    [string]$Model = '',
    [int]$Port = 0,
    [int]$Threads = 0,
    [int]$BootTimeoutSec = 0,
    [string]$Python = '',
    [switch]$EmitEnv,
    [switch]$Quiet
)

$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
if (-not $Model) {
    if ($env:AI_WARM_ONNX_MODEL) { $Model = $env:AI_WARM_ONNX_MODEL }
    else { $Model = Join-Path $repo 'runtime_store\models\additive_jepa\vision_encoder\best.onnx' }
}
if ($Port -le 0) {
    $Port = 5118
    if ($env:AI_WARM_ONNX_PORT) { try { $Port = [int]$env:AI_WARM_ONNX_PORT } catch {} }
}
if ($Threads -le 0) {
    $Threads = 16
    if ($env:AI_WARM_ONNX_THREADS) { try { $Threads = [int]$env:AI_WARM_ONNX_THREADS } catch {} }
}
if ($BootTimeoutSec -le 0) {
    $BootTimeoutSec = 20
    if ($env:AI_WARM_ONNX_BOOT_TIMEOUT_SEC) {
        try { $BootTimeoutSec = [int]$env:AI_WARM_ONNX_BOOT_TIMEOUT_SEC } catch {}
    }
}
$runDir = Join-Path $repo 'runtime_store\long_run'
$pidFile = Join-Path $runDir 'warm_onnx.pid'
$outLog = Join-Path $runDir 'warm_onnx_service.out.log'
$errLog = Join-Path $runDir 'warm_onnx_service.err.log'
$service = Join-Path $repo 'tools\warm_onnx_service.py'
$url = ('http://127.0.0.1:{0}' -f $Port)
$envOk = '0'

function Emit([string]$line) {
    if ($EmitEnv) { Write-Output $line }
}
function Health {
    try {
        return Invoke-RestMethod -Uri ($url + '/health') -TimeoutSec 2 -ErrorAction Stop
    } catch { return $null }
}
function Publish([string]$state) {
    if ($Quiet) { return }
    if ($state -eq 'ok') {
        Write-Output (ConvertTo-Json @{ ok = $true; enabled = $true; url = $url;
                                       model = $Model; pid = $script:svcPid } -Compress)
    } else {
        Write-Output (ConvertTo-Json @{ ok = $false; enabled = $false;
                                       reason = $script:failReason } -Compress)
    }
}

$script:svcPid = 0
$script:failReason = ''
try {
    if (-not (Test-Path -LiteralPath $runDir)) {
        New-Item -ItemType Directory -Force -Path $runDir | Out-Null
    }
    if (-not (Test-Path -LiteralPath $service)) {
        throw "service script missing: $service"
    }
    if (-not (Test-Path -LiteralPath $Model)) {
        throw "model missing: $Model"
    }
    $Model = (Resolve-Path -LiteralPath $Model).Path

    # ---- reuse an already-warm service for the same model ------------------
    $h = Health
    if ($h -and $h.ok) {
        if ($h.model -and ($h.model -ne $Model)) {
            # Process isolation: the warm service on this shared port may have
            # been started by another line.  Never stop it automatically; fail
            # open to the one-shot ONNX path instead.
            throw ("port {0} already serves a different warm model ({1} != {2}); shared service left running; one-shot ONNX fallback stays active" -f $Port, $h.model, $Model)
        } else {
            $script:svcPid = [int]$h.pid
            $env:AI_WARM_ONNX = '1'
            $env:AI_WARM_ONNX_URL = $url
            $envOk = '1'
            try {
                @{ pid = $script:svcPid; port = $Port; model = $Model;
                   url = $url; reused = $true; owner = 'warm_onnx_service';
                   workspace = $repo; at = (Get-Date).ToString('o') } |
                    ConvertTo-Json -Compress | Set-Content -LiteralPath $pidFile -Encoding utf8
            } catch { }
            if (-not $Quiet) { Write-Output ("[warm-onnx] reused pid={0} port={1}" -f $script:svcPid, $Port) }
            Emit 'AI_WARM_ONNX=1'
            Emit ('AI_WARM_ONNX_URL=' + $url)
            exit 0
        }
    } elseif ($h) {
        throw "port $Port answers but /health is not the warm ONNX service"
    }

    # ---- locate python (numpy + onnxruntime are required) ------------------
    $py = $Python
    if (-not $py -and $env:AI_WARM_ONNX_PYTHON) { $py = $env:AI_WARM_ONNX_PYTHON }
    if (-not $py) {
        $candidate = Join-Path $repo 'Python314\python.exe'
        if (Test-Path -LiteralPath $candidate) { $py = $candidate }
    }
    if (-not $py) {
        $cmd = Get-Command python -ErrorAction SilentlyContinue
        if ($cmd) { $py = $cmd.Source }
    }
    if (-not $py) { throw 'python interpreter not found' }

    # ---- start once (detached, hidden, own log files) ----------------------
    $argList = @(
        ('"' + $service + '"'),
        '--host', '127.0.0.1',
        '--port', ([string]$Port),
        '--threads', ([string]$Threads),
        '--model', ('"' + $Model + '"')
    )
    if (-not $Quiet) {
        Write-Output ("[warm-onnx] starting {0} pid=... port={1} model={2}" -f $py, $Port, $Model)
    }
    $proc = Start-Process -FilePath $py -ArgumentList $argList -WorkingDirectory $repo `
        -WindowStyle Hidden -PassThru -RedirectStandardOutput $outLog `
        -RedirectStandardError $errLog -ErrorAction Stop
    $script:svcPid = [int]$proc.Id

    # ---- bounded health wait ----------------------------------------------
    $deadline = (Get-Date).AddSeconds($BootTimeoutSec)
    $h = $null
    while ((Get-Date) -lt $deadline) {
        Start-Sleep -Milliseconds 250
        $h = Health
        if ($h -and $h.ok) { break }
        if ($proc.HasExited) { throw ("service exited rc={0} (see {1})" -f $proc.ExitCode, $errLog) }
    }
    if (-not ($h -and $h.ok)) {
        throw ("service not healthy within {0}s (see {1})" -f $BootTimeoutSec, $errLog)
    }

    $env:AI_WARM_ONNX = '1'
    $env:AI_WARM_ONNX_URL = $url
    $envOk = '1'
    try {
        @{ pid = $script:svcPid; port = $Port; model = $Model; url = $url;
           reused = $false; owner = 'warm_onnx_service';
           workspace = $repo; at = (Get-Date).ToString('o') } |
            ConvertTo-Json -Compress | Set-Content -LiteralPath $pidFile -Encoding utf8
    } catch { }
    if (-not $Quiet) {
        Write-Output ("[warm-onnx] ready pid={0} port={1} sessionLoadMs={2}" -f `
            $script:svcPid, $Port, $h.sessionLoadMs)
    }
    Emit 'AI_WARM_ONNX=1'
    Emit ('AI_WARM_ONNX_URL=' + $url)
    exit 0
} catch {
    $script:failReason = $_.Exception.Message
    $env:AI_WARM_ONNX = '0'
    if (-not $Quiet) {
        Write-Output ("[warm-onnx] unavailable: {0}; one-shot ONNX fallback stays active" -f $script:failReason)
    }
    Emit 'AI_WARM_ONNX=0'
    exit 1
}
