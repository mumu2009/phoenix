$ErrorActionPreference = 'Continue'
$iso = 'E:\079\v6.0Alixander\tmp\auth_iso'
$fe  = 'http://127.0.0.1:5181'
$gw  = 'http://127.0.0.1:5196'
$log = "$iso\logs\verify.log"
function W($m) { $line = "$(Get-Date -Format 'HH:mm:ss') $m"; Write-Output $line; Add-Content -Path $log -Value $line -Encoding utf8 }

function B64Url([byte[]]$b) {
    [Convert]::ToBase64String($b).TrimEnd('=').Replace('+','-').Replace('/','_')
}
function New-Jwt([string]$secret, [string]$sub, [string]$role = 'admin') {
    $hdr = [Text.Encoding]::UTF8.GetBytes('{"alg":"HS256","typ":"JWT"}')
    $pl  = [Text.Encoding]::UTF8.GetBytes((@{ sub = $sub; role = $role } | ConvertTo-Json -Compress))
    $signingInput = (B64Url $hdr) + '.' + (B64Url $pl)
    $key = [byte[]][Text.Encoding]::UTF8.GetBytes($secret)
    $hmac = [System.Security.Cryptography.HMACSHA256]::new($key)
    $sig = $hmac.ComputeHash([Text.Encoding]::UTF8.GetBytes($signingInput))
    return $signingInput + '.' + (B64Url $sig)
}

function Req([string]$method, [string]$url, [string]$token = $null, [string]$body = $null) {
    $h = @{}
    if ($token) { $h['Authorization'] = "Bearer $token" }
    try {
        if ($body) {
            $r = Invoke-WebRequest -Uri $url -Method $method -Headers $h -ContentType 'application/json' -Body $body -UseBasicParsing -TimeoutSec 20 -SkipHttpErrorCheck
        } else {
            $r = Invoke-WebRequest -Uri $url -Method $method -Headers $h -UseBasicParsing -TimeoutSec 20 -SkipHttpErrorCheck
        }
        return [pscustomobject]@{ code = [int]$r.StatusCode; body = [string]$r.Content }
    } catch {
        return [pscustomobject]@{ code = -1; body = $_.Exception.Message }
    }
}

W "=== ISOLATED AUTH VERIFICATION (instance: $iso, fe=$fe gw=$gw) ==="
$cfg = Get-Content "$iso\config\phoenix.json" -Raw | ConvertFrom-Json
$sec = $cfg.auth.jwtSecret
$fp = ([BitConverter]::ToString([Security.Cryptography.SHA256]::Create().ComputeHash([Text.Encoding]::UTF8.GetBytes($sec)))).Replace('-','').Substring(0,16)
W ("config auth: jwtSecret length={0} sha256[:16]={1}; preferLocalToken={2} allowLocalTokenFallback={3} acceptLocalToken={4} userDb={5}" -f `
   $sec.Length, $fp, $cfg.auth.preferLocalToken, $cfg.auth.allowLocalTokenFallback, $cfg.auth.acceptLocalToken, $cfg.auth.userDb)

$c1 = Req 'GET' "$fe/auth/config"
W "1) GET fe/auth/config -> $($c1.code)  $($c1.body -replace '\s+',' ')"

$user = 'authiso_' + [DateTimeOffset]::UtcNow.ToUnixTimeSeconds()
$email = "$user@example.invalid"
$c2 = Req 'POST' "$fe/auth/register" $null (@{ username=$user; password='Pr0be!Passw0rd'; email=$email } | ConvertTo-Json -Compress)
W "2) POST fe/auth/register ('$user', isolated store) -> $($c2.code)"
$reg = $c2.body | ConvertFrom-Json
$token = $reg.token
if (-not $token) { W "FATAL: no token: $($c2.body)"; exit 2 }
W ("   issued token prefix='{0}...' length={1} segments={2}" -f $token.Substring(0,[Math]::Min(12,$token.Length)), $token.Length, ($token.Split('.').Count))

$c3 = Req 'GET' "$fe/auth/me" $token
W "3) GET fe/auth/me  [NEW-secret token] -> $($c3.code)  $($c3.body -replace '\s+',' ')"
$c4 = Req 'GET' "$gw/api/mission/status" $token
W "4) GET gw/api/mission/status  [NEW-secret token] -> $($c4.code)"
$c5 = Req 'GET' "$gw/api/mission/status"
W "5) GET gw/api/mission/status  [no token] -> $($c5.code)  $($c5.body -replace '\s+',' ')"

$oldTok = New-Jwt '' 'attacker' 'admin'
$c6 = Req 'GET' "$fe/auth/me" $oldTok
W "6) GET fe/auth/me  [JWT signed with OLD empty secret] -> $($c6.code)  $($c6.body -replace '\s+',' ')"
$c7 = Req 'GET' "$gw/api/mission/status" $oldTok
W "7) GET gw/api/mission/status  [JWT signed with OLD empty secret] -> $($c7.code)  $($c7.body -replace '\s+',' ')"

$devTok = New-Jwt 'dev-secret-change-me' 'attacker' 'admin'
$c8 = Req 'GET' "$gw/api/mission/status" $devTok
W "8) GET gw/api/mission/status  [built-in default 'dev-secret-change-me' JWT] -> $($c8.code)"

$wrongTok = New-Jwt ('x'*64) 'attacker' 'admin'
$c9 = Req 'GET' "$gw/api/mission/status" $wrongTok
W "9) GET gw/api/mission/status  [wrong 64-char secret JWT] -> $($c9.code)"

$c10 = Req 'GET' "$fe/auth/me" 'local-attacker-123'
W "10) GET fe/auth/me  [forged 'local-attacker-123'] -> $($c10.code)  (frontend has no such in-memory session)"
$c11 = Req 'GET' "$gw/api/mission/status" 'local-attacker-123'
W "11) GET gw/api/mission/status  ['local-attacker-123'] -> $($c11.code)  [SEPARATE FINDING: gateway trusts the 'local-' prefix]"
$c12 = Req 'GET' "$fe/api/mission/status"
W "12) GET fe/api/mission/status  [no Authorization; proxy injects 'local-dev'] -> $($c12.code)  [SEPARATE FINDING]"
W "=== END ==="
