# Start onboard RDK 3h isolation soak via SSH. Never /health llama. Never kill 1033191.
$ErrorActionPreference = 'Stop'
$Phoenix = Split-Path -Parent $PSScriptRoot
$mid = 'rdk-retest4-' + [int]((Get-Date).ToUniversalTime() - [datetime]'1970-01-01').TotalSeconds % 10000000
foreach ($dirty in @('2678077','6477259','9374278','rdk-retest3-39325','rdk-retest4-53768','rdk-tick-38571','iso-rdk-53200')) {
  if ($mid -eq $dirty -or $mid.StartsWith('eng-fix-') -or $mid.StartsWith('rdk-tick-') -or $mid.StartsWith('rdk-retest3-')) {
    throw "refuse dirty id $mid"
  }
}
Write-Host ("rdk soak mission={0}" -f $mid)
$py = @'
import os, sys, time
import paramiko
HOST = "192.168.0.107"
users = [("sunrise", "sunrise"), ("root", "root")]
LOCAL = r"__PHOENIX__"
REMOTE = "/media/KINGSTON/v6.0Alixander/phoenix"
MID = "__MID__"
files = [
    "tools/scope_isolation_soak.py",
    "tools/_tmp_start_rdk_scope_soak.sh",
]

def connect():
    last = None
    for user, pw in users:
        for i in range(4):
            try:
                c = paramiko.SSHClient()
                c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
                c.connect(HOST, username=user, password=pw, timeout=25, banner_timeout=60, auth_timeout=60)
                print(f"ssh-ok user={user}", flush=True)
                return c
            except Exception as e:
                last = e
                print(f"ssh-fail {user} {i} {type(e).__name__}: {e}", flush=True)
                time.sleep(3)
    raise last

def run(c, cmd, timeout=90):
    print(f"ssh-run {cmd}", flush=True)
    _, stdout, stderr = c.exec_command(cmd, timeout=timeout)
    out = stdout.read().decode("utf-8", "replace")
    err = stderr.read().decode("utf-8", "replace")
    rc = stdout.channel.recv_exit_status()
    sys.stdout.write(out)
    if err:
        sys.stderr.write(err)
    print(f"ssh-rc {rc}", flush=True)
    return rc, out

c = connect()
# probe: llama stay, no leftover soak, new gw present
rc, text = run(c, (
    "echo PIDS=$(pgrep -x llama-server | tr '\\n' ' '); "
    "echo PORTS=$(ss -lnt | grep -E ':5080|:5081|:8082' | awk '{print $4}' | tr '\\n' ' '); "
    "echo GW=$(ls -l --time-style=long-iso /tmp/phoenix_main.gw 2>/dev/null); "
    "echo PHOENIX=$(pgrep -af phoenix_main | grep -v grep || true); "
    "echo SOAK=$(pgrep -af scope_isolation_soak | grep -v grep || true); "
    "echo DEF=$(python3 -c \"import json,urllib.request; "
    "r=urllib.request.urlopen('http://127.0.0.1:5080/api/mission/status', timeout=15); "
    "d=json.load(r); print((d.get('result') or {}).get('defaultMissionId',''))\" 2>/dev/null || echo fail)"
))
if "1033191" not in text:
    print("REFUSE: llama 1033191 not in pids; leave whatever is alive", flush=True)
# upload soak scripts only
sftp = c.open_sftp()
for rel in files:
    local = os.path.join(LOCAL, rel.replace("/", os.sep))
    remote = f"{REMOTE}/{rel}"
    print(f"put {rel}", flush=True)
    sftp.put(local, remote)
sftp.close()
# refuse leftover dirty soak; start new
rc, _ = run(c, (
    "if pgrep -af scope_isolation_soak | grep -v grep >/dev/null; then "
    "echo leftover-soak; pgrep -af scope_isolation_soak | grep -v grep; exit 4; fi; "
    f"bash {REMOTE}/tools/_tmp_start_rdk_scope_soak.sh {MID}"
), timeout=60)
c.close()
sys.exit(0 if rc == 0 else rc)
'@
$py = $py.Replace('__PHOENIX__', $Phoenix).Replace('__MID__', $mid)
$tmp = Join-Path $Phoenix 'runtime_store\_tmp_start_rdk_retest4.py'
Set-Content -LiteralPath $tmp -Value $py -Encoding UTF8
python $tmp
if ($LASTEXITCODE -ne 0) { throw "rdk soak start failed rc=$LASTEXITCODE" }
Write-Host ("rdk soak started mid={0} report=/tmp/rdk_scope_soak_3h_retest4.json" -f $mid)
