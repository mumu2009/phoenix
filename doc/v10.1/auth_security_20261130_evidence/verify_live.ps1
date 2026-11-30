$ErrorActionPreference = 'Continue'
$live = 'E:\079\v6.0Alixander\tmp\auth_iso_live'
$fe = 'http://127.0.0.1:5381'; $gw = 'http://127.0.0.1:5396'
$log = "$live\logs\verify_live.log"
function W($m) { $line = "$(Get-Date -Format 'HH:mm:ss') $m"; Write-Output $line; Add-Content -Path $log -Value $line -Encoding utf8 }
function B64Url([byte[]]$b) { [Convert]::ToBase64String($b).TrimEnd('=').Replace('+','-').Replace('/','_') }
function New-Jwt([string]$secret, [string]$sub, [string]$role = 'admin') {
    $hdr = [Text.Encoding]::UTF8.GetBytes('{"alg":"HS256","typ":"JWT"}')
    $pl  = [Text.Encoding]::UTF8.GetBytes((@{ sub = $sub; role = $role } | ConvertTo-Json -Compress))
    $si = (B64Url $hdr) + '.' + (B64Url $pl)
    $hmac = [System.Security.Cryptography.HMACSHA256]::new([byte[]][Text.Encoding]::UTF8.GetBytes($secret))
    return $si + '.' + (B64Url $hmac.ComputeHash([Text.Encoding]::UTF8.GetBytes($si)))
}
function Req([string]$method, [string]$url, [string]$token = $null, [string]$body = $null) {
    $h = @{}; if ($token) { $h['Authorization'] = "Bearer $token" }
    try {
        if ($body) { $r = Invoke-WebRequest -Uri $url -Method $method -Headers $h -ContentType 'application/json' -Body $body -UseBasicParsing -TimeoutSec 20 -SkipHttpErrorCheck }
        else { $r = Invoke-WebRequest -Uri $url -Method $method -Headers $h -UseBasicParsing -TimeoutSec 20 -SkipHttpErrorCheck }
        return [pscustomobject]@{ code = [int]$r.StatusCode; body = [string]$r.Content }
    } catch { return [pscustomobject]@{ code = -1; body = $_.Exception.Message } }
}

W "=== LIVE-CONFIG ISOLATED INSTANCE (auth block taken verbatim from config/phoenix.json + w5_production_armed.json) ==="
W "fe=$fe gw=$gw"
$u = 'prodprobe_' + [DateTimeOffset]::UtcNow.ToUnixTimeSeconds()
$r = Req 'POST' "$fe/auth/register" $null (@{ username=$u; password='Pr0be!Passw0rd'; email="$u@example.invalid" } | ConvertTo-Json -Compress)
W "1) register '$u' -> $($r.code)"
$tok = ($r.body | ConvertFrom-Json).token
W "2) login/register token: segments=$($tok.Split('.').Count) prefix=$($tok.Substring(0,10))..."
$a = Req 'GET' "$fe/auth/me" $tok
W "3) fe/auth/me [new token] -> $($a.code)"
$b = Req 'GET' "$gw/api/mission/status" $tok
W "4) gw/api/mission/status [new token] -> $($b.code)"
$old = New-Jwt '' 'admin' 'admin'
$c = Req 'GET' "$fe/auth/me" $old
W "5) fe/auth/me [OLD empty-secret forged JWT] -> $($c.code)"
$d = Req 'GET' "$gw/api/mission/status" $old
W "6) gw/api/mission/status [OLD empty-secret forged JWT] -> $($d.code)  $($d.body -replace '\s+',' ')"
$e = Req 'GET' "$gw/api/mission/status"
W "7) gw/api/mission/status [no token] -> $($e.code)"
W "=== END ==="
