# Start 3h isolation soak on RDK via SSH (hits 127.0.0.1:5081 on the board).
param(
  [double]$MissionMinutes = 90,
  [double]$AskMinutes = 90
)
$ErrorActionPreference = 'Stop'
$Phoenix = Split-Path -Parent $PSScriptRoot
$ReportHost = Join-Path $Phoenix 'runtime_store\rdk_scope_soak_3h.json'
$mid = 'rdk-scope-' + [int]((Get-Date).ToUniversalTime() - [datetime]'1970-01-01').TotalSeconds % 10000000
Write-Host ("rdk soak mission={0}" -f $mid)
$remoteReport = '/tmp/rdk_scope_soak_3h.json'
$cmd = @(
  "python3 /media/KINGSTON/v6.0Alixander/phoenix/tools/scope_isolation_soak.py",
  "--base http://127.0.0.1:5081",
  "--token ''",
  "--mission-minutes $MissionMinutes",
  "--ask-minutes $AskMinutes",
  "--poll-sec 50",
  "--chat-timeout 240",
  "--max-tokens 64",
  "--report $remoteReport",
  "--label rdk",
  "--mission-id $mid"
) -join ' '
python (Join-Path $PSScriptRoot 'rdk_scope_deploy.py') soak $cmd
python -c @"
import paramiko, os
c=paramiko.SSHClient(); c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect('192.168.0.107', username='sunrise', password='sunrise', timeout=30)
s=c.open_sftp()
s.get('/tmp/rdk_scope_soak_3h.json', r'$ReportHost')
s.close(); c.close()
print('fetched', r'$ReportHost')
"@
if (-not (Test-Path $ReportHost)) { throw 'missing host report copy' }
Get-Content $ReportHost -TotalCount 20
