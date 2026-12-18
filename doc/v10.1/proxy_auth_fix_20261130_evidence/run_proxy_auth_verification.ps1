# run_proxy_auth_verification.ps1 - isolated evidence for v10.1 SECURITY FINDING B.
#
# Runs the REAL product binary (build/tmp/proxyfix_build/phoenix_proxyfix.exe)
# as two throw-away instances with their own ports/stores:
#
#   A  proxyfix_iso         gateway 5596 / frontend 5581  acceptLocalToken=true
#   B  proxyfix_iso_strict  gateway 5696 / frontend 5681  acceptLocalToken=false
#
# and proves:
#   (a) no-auth GET /api/mission/status through the proxy            -> 401
#   (b) valid session (register/login JWT) through the proxy         -> 200
#   (c) forged local-attacker-123 through the proxy                  -> 401
#       (+ direct gateway rejects it when acceptLocalToken=false)
#   (d) signed internal token (real build/tmp/phoenix_ops_auth.ps1)  -> 200
#   (e) supervisor/wrapper health gate stays green against the fake 401
#       case (legacy local-verify -> 401) and never reaches 3/3 STALL
#
# Production ports (5096/5081) and processes are never touched.  The instances
# are stopped by pid in the finally block.  The script never writes
# recycle.request and never uses compile.bat.
param(
    [string]$Repo = 'E:\079\v6.0Alixander\phoenix',
    [int]$GatewayPortA = 5596,
    [int]$FrontendPortA = 5581,
    [int]$GatewayPortB = 5696,
    [int]$FrontendPortB = 5681,
    [string]$LogDir = ''
)
$ErrorActionPreference = 'Continue'
$evidence = Split-Path -Parent $PSCommandPath
if (-not $LogDir) { $LogDir = $evidence }
$logPath = Join-Path $LogDir 'verify_proxy_auth.log'
$script:lines = New-Object System.Collections.Generic.List[string]
$script:pass = 0
$script:fail = 0
$script:procs = New-Object System.Collections.Generic.List[int]

function Say($msg) {
    Write-Host $msg
    $script:lines.Add($msg)
}

function Result($name, $ok, $detail) {
    if ($ok) { $script:pass++ } else { $script:fail++ }
    Say (('{0}  {1,-62} {2}' -f ($(if ($ok) { 'PASS' } else { 'FAIL' })), $name, $detail))
}

function Req([string]$method, [string]$url, $headers = $null, $body = $null) {
    $p = @{
        Uri                = $url
        Method             = $method
        TimeoutSec         = 30
        SkipHttpErrorCheck = $true
        UseBasicParsing    = $true
    }
    if ($headers -and $headers.Count -gt 0) { $p.Headers = $headers }
    if ($body) { $p.Body = $body; $p.ContentType = 'application/json' }
    $r = Invoke-WebRequest @p
    return [pscustomobject]@{ Code = [int]$r.StatusCode; Body = [string]$r.Content }
}

function BodyErr($resp) {
    try { return (($resp.Body | ConvertFrom-Json).error) } catch { return '' }
}

function WaitHttp([string]$url, [int]$seconds) {
    $deadline = (Get-Date).AddSeconds($seconds)
    while ((Get-Date) -lt $deadline) {
        try {
            $r = Invoke-WebRequest -Uri $url -TimeoutSec 3 -SkipHttpErrorCheck -UseBasicParsing
            if ([int]$r.StatusCode -ge 200 -and [int]$r.StatusCode -lt 300) { return $true }
        } catch {}
        Start-Sleep -Milliseconds 500
    }
    return $false
}

function AssertFreePort([int]$port) {
    $busy = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
    if ($busy) { throw "port $port is already in use; refusing to run isolated test" }
}

function Start-Instance([string]$root, [int]$gwPort, [int]$fePort, [string]$tag) {
    $exe = Join-Path $root 'phoenix_main.exe'
    $env:CONTROLLER_PORT = "$gwPort"
    $env:AI_FRONTEND_ENABLED = 'false'
    $env:AI_FRONTEND_SUBPROCESS = 'false'
    $env:AI_DISABLE_WATCHDOG = '1'
    $env:AI_RESEARCH_PROFILE = ''
    $env:AI_AUTH_ACCEPT_LOCAL_TOKEN = $(if ($tag -eq 'B') { 'false' } else { 'true' })
    $gwOut = Join-Path $root 'gateway.out.log'
    $gwErr = Join-Path $root 'gateway.err.log'
    $gw = Start-Process -FilePath $exe -ArgumentList '--disable-watchdog=1' -WorkingDirectory $root `
        -WindowStyle Hidden -PassThru -RedirectStandardOutput $gwOut -RedirectStandardError $gwErr
    $script:procs.Add($gw.Id)
    Say "started $tag gateway pid=$($gw.Id) port=$gwPort"

    $env:FRONTEND_PORT = "$fePort"
    $env:AI_API_BASE = "http://127.0.0.1:$gwPort"
    $feOut = Join-Path $root 'frontend.out.log'
    $feErr = Join-Path $root 'frontend.err.log'
    $fe = Start-Process -FilePath $exe -ArgumentList '--frontend-only=1' -WorkingDirectory $root `
        -WindowStyle Hidden -PassThru -RedirectStandardOutput $feOut -RedirectStandardError $feErr
    $script:procs.Add($fe.Id)
    Say "started $tag frontend pid=$($fe.Id) port=$fePort"

    if (-not (WaitHttp "http://127.0.0.1:$gwPort/api/health" 180)) {
        Say "GATEWAY DID NOT BECOME HEALTHY ($tag, port $gwPort); gateway.err.log tail:"
        Get-Content $gwErr -Tail 20 -ErrorAction SilentlyContinue | ForEach-Object { Say "  $_" }
        throw "gateway $tag not healthy"
    }
    if (-not (WaitHttp "http://127.0.0.1:$fePort/auth/config" 180)) {
        Say "FRONTEND DID NOT BECOME HEALTHY ($tag, port $fePort); frontend.err.log tail:"
        Get-Content $feErr -Tail 20 -ErrorAction SilentlyContinue | ForEach-Object { Say "  $_" }
        throw "frontend $tag not healthy"
    }
    Say "$tag healthy (gateway :$gwPort, frontend :$fePort)"
}

function Register-User([int]$fePort, [string]$tag, [string]$prefix) {
    $u = "$prefix$([DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds())"
    $body = @{ username = $u; password = 'ProxyFix!12345'; email = "$u@example.invalid" } | ConvertTo-Json -Compress
    $r = Req 'POST' "http://127.0.0.1:$fePort/auth/register" $null $body
    $token = ''
    if ($r.Code -eq 200) { try { $token = [string](($r.Body | ConvertFrom-Json).token) } catch {} }
    return [pscustomobject]@{ Username = $u; Token = $token; Code = $r.Code }
}

function Simulate-SupervisorProbe([string]$url, $headers, [int]$iterations = 5) {
    # Mirrors supervisor.ps1 HealthCheck: 3 consecutive failed probes within the
    # window => recycle.request.  Deliberately does NOT write any file.
    $stall = 0
    $windowStart = $null
    $recycle = $false
    for ($i = 0; $i -lt $iterations; $i++) {
        $ok = $false
        try {
            if ($headers -and $headers.Count -gt 0) {
                Invoke-RestMethod $url -Headers $headers -TimeoutSec 6 | Out-Null
            } else {
                Invoke-RestMethod $url -TimeoutSec 6 | Out-Null
            }
            $ok = $true
        } catch { $ok = $false }
        if ($ok) {
            $stall = 0
            $windowStart = $null
        } else {
            if ($null -eq $windowStart) { $windowStart = Get-Date }
            $stall++
            if ($stall -ge 3) { $recycle = $true; break }
        }
    }
    return [pscustomobject]@{ stallCount = $stall; recycle = $recycle }
}

# ---------------------------------------------------------------------------
Say "=== v10.1 Finding B isolated verification $(Get-Date -Format o)"
Say "repo=$Repo"
Say "gateway A/B = $GatewayPortA/$GatewayPortB, frontend A/B = $FrontendPortA/$FrontendPortB"

$py = Join-Path $Repo 'Python314\python.exe'
& $py (Join-Path $evidence 'prepare_proxyfix_iso.py') 2>&1 | ForEach-Object { Say $_ }
if ($LASTEXITCODE -ne 0) { Say 'prepare failed'; exit 1 }

# Real ops-script credential path (the migration artifact itself).
$opsHelper = Join-Path $Repo 'build\tmp\phoenix_ops_auth.ps1'
if (-not (Test-Path $opsHelper)) { Say "missing ops helper $opsHelper"; exit 1 }
. $opsHelper
$settings = Get-PhoenixAuthSettings $Repo
if (-not $settings.Secret) { Say 'auth.jwtSecret unavailable; cannot mint internal token'; exit 1 }
$internalHeader = Get-PhoenixAuthHeaders $Repo
$internalToken = ([string]$internalHeader.Authorization).Substring(7)
$expiredToken = New-PhoenixInternalToken -Secret $settings.Secret -TtlSec 60 -Subject 'ops-expired' -NowUnixSec ([DateTimeOffset]::UtcNow.ToUnixTimeSeconds() - 3600)
$wrongAudToken = New-PhoenixInternalToken -Secret $settings.Secret -TtlSec 120 -Subject 'ops-wrong-aud' -Audience 'gateway'
$wrongKeyToken = New-PhoenixInternalToken -Secret ([string]::new([char]'a', 64)) -TtlSec 120 -Subject 'ops-wrong-key'

$rootA = Join-Path 'E:\079\v6.0Alixander\tmp' 'proxyfix_iso'
$rootB = Join-Path 'E:\079\v6.0Alixander\tmp' 'proxyfix_iso_strict'

try {
    foreach ($p in @($GatewayPortA, $FrontendPortA, $GatewayPortB, $FrontendPortB)) { AssertFreePort $p }
    Start-Instance $rootA $GatewayPortA $FrontendPortA 'A'
    Start-Instance $rootB $GatewayPortB $FrontendPortB 'B'

    # ---------------- instance A: default flag (staged rollout) -------------
    Say ''
    Say '--- Instance A (acceptLocalToken=true, the staged default) ---'
    $feA = "http://127.0.0.1:$FrontendPortA"
    $gwA = "http://127.0.0.1:$GatewayPortA"

    $r = Req 'GET' "$feA/api/health"
    Result 'A /api/health via proxy, no auth' ($r.Code -eq 200) "code=$($r.Code)"
    $r = Req 'GET' "$feA/auth/config"
    $proxyAuthCfg = ''
    try { $proxyAuthCfg = [string](($r.Body | ConvertFrom-Json).proxyRequireAuth) } catch {}
    Result 'A /auth/config via proxy, no auth' ($r.Code -eq 200 -and $proxyAuthCfg -eq 'True') "code=$($r.Code) proxyRequireAuth=$proxyAuthCfg"

    $user = Register-User $FrontendPortA 'A' 'proxyfix_a_'
    Result 'A register -> JWT issued' ($user.Code -eq 200 -and $user.Token.Length -gt 40) "code=$($user.Code) user=$($user.Username) tokenLen=$($user.Token.Length)"
    $userHdr = @{ Authorization = "Bearer $($user.Token)" }
    $r = Req 'GET' "$feA/auth/me" $userHdr
    Result 'A /auth/me with session' ($r.Code -eq 200) "code=$($r.Code)"
    $r = Req 'GET' "$gwA/api/mission/status" $userHdr
    Result 'A gateway /api/mission/status with session' ($r.Code -eq 200) "code=$($r.Code)"

    # (a) the finding itself
    $r = Req 'GET' "$feA/api/mission/status"
    Result '(a) proxy /api/mission/status, NO auth -> 401' ($r.Code -eq 401 -and (BodyErr $r) -eq 'unauthorized') "code=$($r.Code) error=$(BodyErr $r) body=$($r.Body.Substring(0,[Math]::Min(120,$r.Body.Length)))"
    $r = Req 'GET' "$gwA/api/mission/status"
    Result '    gateway /api/mission/status, NO auth -> 401' ($r.Code -eq 401) "code=$($r.Code) error=$(BodyErr $r)"

    # (b) valid session through the proxy
    $r = Req 'GET' "$feA/api/mission/status" $userHdr
    Result '(b) proxy /api/mission/status, valid session -> 200' ($r.Code -eq 200) "code=$($r.Code)"

    # (c) forged local-* through the proxy (finding B exploit string)
    $forged = @{ Authorization = 'Bearer local-attacker-123' }
    $r = Req 'GET' "$feA/api/mission/status" $forged
    $err = BodyErr $r
    Result '(c) proxy /api/mission/status, forged local-attacker-123 -> 401' ($r.Code -eq 401) "code=$($r.Code) error=$err"
    $r = Req 'GET' "$feA/api/mission/status" @{ Authorization = 'Bearer local-verify' }
    Result '    proxy forged local-verify -> 401' ($r.Code -eq 401) "code=$($r.Code) error=$(BodyErr $r)"
    # documented legacy window while the flag is still true: gateway is bound to
    # loopback and still prefix-trusts local-* from a loopback peer.
    $r = Req 'GET' "$gwA/api/mission/status" $forged
    Result 'A gateway direct local-* accepted while flag=true (legacy window)' ($r.Code -eq 200) "code=$($r.Code)"

    # (d) internal signed token on instance A
    $r = Req 'GET' "$feA/api/mission/status" @{ Authorization = "Bearer $internalToken" }
    Result '(d) proxy /api/mission/status, internal token -> 200' ($r.Code -eq 200) "code=$($r.Code)"
    $r = Req 'GET' "$gwA/api/mission/status" @{ Authorization = "Bearer $internalToken" }
    Result '    gateway /api/mission/status, internal token -> 200' ($r.Code -eq 200) "code=$($r.Code)"

    $r = Req 'GET' "$feA/api/mission/status" @{ Authorization = "Bearer $expiredToken" }
    Result '    proxy, EXPIRED internal token -> 401' ($r.Code -eq 401) "code=$($r.Code) error=$(BodyErr $r)"
    $r = Req 'GET' "$feA/api/mission/status" @{ Authorization = "Bearer $wrongAudToken" }
    Result '    proxy, internal token wrong audience -> 401' ($r.Code -eq 401) "code=$($r.Code) error=$(BodyErr $r)"
    $r = Req 'GET' "$gwA/api/mission/status" @{ Authorization = "Bearer $wrongKeyToken" }
    Result '    gateway, internal token wrong key -> 401' ($r.Code -eq 401) "code=$($r.Code) error=$(BodyErr $r)"

    # ---------------- instance B: acceptLocalToken=false --------------------
    Say ''
    Say '--- Instance B (acceptLocalToken=false, the post-flip target) ---'
    $feB = "http://127.0.0.1:$FrontendPortB"
    $gwB = "http://127.0.0.1:$GatewayPortB"

    $r = Req 'GET' "$feB/api/health"
    Result 'B /api/health via proxy, no auth -> 200 (allowlist)' ($r.Code -eq 200) "code=$($r.Code)"
    $r = Req 'GET' "$feB/auth/config"
    Result 'B /auth/config no auth -> 200 (login path open)' ($r.Code -eq 200) "code=$($r.Code)"

    $userB = Register-User $FrontendPortB 'B' 'proxyfix_b_'
    $userBHdr = @{ Authorization = "Bearer $($userB.Token)" }
    $r = Req 'GET' "$feB/api/mission/status" $userBHdr
    Result '(b) strict instance: valid session via proxy -> 200' ($r.Code -eq 200) "code=$($r.Code) user=$($userB.Username)"
    $r = Req 'POST' "$feB/auth/login" $null (@{ username = $userB.Username; password = 'ProxyFix!12345' } | ConvertTo-Json -Compress)
    Result 'B /auth/login no auth -> 200 + token' ($r.Code -eq 200 -and $r.Body -match '"token"') "code=$($r.Code)"
    $r = Req 'GET' "$feB/api/mission/status"
    Result '(a) strict instance: proxy no auth -> 401' ($r.Code -eq 401) "code=$($r.Code) error=$(BodyErr $r)"
    $r = Req 'GET' "$feB/api/mission/status" $forged
    Result '(c) strict instance: proxy forged local-* -> 401' ($r.Code -eq 401) "code=$($r.Code) error=$(BodyErr $r)"
    $r = Req 'GET' "$gwB/api/mission/status" $forged
    Result '(c) strict gateway: forged local-* -> 401' ($r.Code -eq 401) "code=$($r.Code) error=$(BodyErr $r)"
    $r = Req 'GET' "$gwB/api/mission/status" @{ Authorization = 'Bearer local-verify' }
    Result '    strict gateway: legacy local-verify -> 401 (fake-401 case)' ($r.Code -eq 401) "code=$($r.Code) error=$(BodyErr $r)"
    $r = Req 'GET' "$gwB/api/health"
    Result '    strict gateway: /api/health no auth -> 200' ($r.Code -eq 200) "code=$($r.Code)"

    # (d) ops-script credential path with the flag OFF
    $r = Req 'GET' "$gwB/api/mission/status" @{ Authorization = "Bearer $internalToken" }
    Result '(d) strict gateway: signed internal token -> 200 (ops path)' ($r.Code -eq 200) "code=$($r.Code)"
    $r = Req 'GET' "$feB/api/mission/status" @{ Authorization = "Bearer $internalToken" }
    Result '    strict proxy: signed internal token -> 200' ($r.Code -eq 200) "code=$($r.Code)"

    # ---------------- (e) probe / STALL-loop simulation ---------------------
    Say ''
    Say '--- (e) supervisor & wrapper health gate vs fake 401 ---'
    $supervisor = Join-Path $Repo 'build\tmp\supervisor.ps1'
    $wrapper = Join-Path $Repo 'build\tmp\gateway_loop.ps1'
    $supText = Get-Content -LiteralPath $supervisor -Raw
    $wrapText = Get-Content -LiteralPath $wrapper -Raw
    Result 'supervisor.ps1 no longer sends local-verify' (-not ($supText -match "Authorization='Bearer\s+local")) 'static scan'
    Result 'gateway_loop.ps1 no longer sends local-verify' (-not ($wrapText -match "Authorization='Bearer\s+local")) 'static scan'
    Result 'supervisor probe uses /api/health' ($supText -match '\$script:base/api/health') 'static scan'
    Result 'gateway_loop Healthy uses /api/health' ($wrapText -match 'http://127\.0\.0\.1:\$port/api/health') 'static scan'
    Result 'supervisor protected calls use Get-PhoenixAuthHeaders' ($supText -match 'Get-PhoenixAuthHeaders') 'static scan'
    Result 'ops helper exists' (Test-Path $opsHelper) $opsHelper

    # The old probe (gateway bound to exactly the fake-401 case) would STALL 3/3.
    $legacy = Simulate-SupervisorProbe "$gwB/api/mission/status" @{ Authorization = 'Bearer local-verify' } 5
    Result 'LEGACY probe against fake 401 -> 3/3 STALL (hazard reproduced)' ($legacy.recycle -eq $true) "stallCount=$($legacy.stallCount) recycle=$($legacy.recycle)"
    # The migrated health probe never depends on the flag/token.
    $health = Simulate-SupervisorProbe "$gwB/api/health" $null 5
    Result '(e) migrated health probe -> 0 STALL, no recycle' ($health.stallCount -eq 0 -and -not $health.recycle) "stallCount=$($health.stallCount) recycle=$($health.recycle)"
    # The migrated protected ops calls use the signed internal token.
    $opsProbe = Simulate-SupervisorProbe "$gwB/api/mission/status" @{ Authorization = "Bearer $internalToken" } 5
    Result '(e) migrated ops probe (internal token) -> 0 STALL' ($opsProbe.stallCount -eq 0 -and -not $opsProbe.recycle) "stallCount=$($opsProbe.stallCount) recycle=$($opsProbe.recycle)"

    Say ''
    Say "=== RESULT: $script:pass passed, $script:fail failed"
}
catch {
    Say "FATAL: $($_.Exception.Message)"
    $script:fail++
}
finally {
    foreach ($procId in $script:procs) {
        try { Stop-Process -Id $procId -Force -ErrorAction SilentlyContinue } catch {}
    }
    Start-Sleep -Seconds 2
    Say "stopped pids: $($script:procs -join ', ')"
    $script:lines | Set-Content -LiteralPath $logPath -Encoding utf8
    Say "log written: $logPath"
}
exit $(if ($script:fail -eq 0) { 0 } else { 1 })
