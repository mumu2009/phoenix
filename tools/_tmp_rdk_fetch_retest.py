#!/usr/bin/env python3
"""Fetch onboard retest soak log/json. Never hits llama /health."""
from __future__ import annotations

import json
import sys

import paramiko

cmd = r"""
pgrep -x llama-server || true
pgrep -c -f phoenix_main || true
pgrep -af 'scope_isolation|phoenix_main.gw' || true
echo '---log---'
tail -n 20 /tmp/rdk_scope_soak_3h_retest2.log || true
echo '---json---'
if [ -f /tmp/rdk_scope_soak_3h_retest2.json ]; then
  python3 -c "import json; d=json.load(open('/tmp/rdk_scope_soak_3h_retest2.json')); print(json.dumps({k:d.get(k) for k in ['retest','phase','t','missionId','engineeringStop','deliverableChars','canarySeen','leak','immediateAsk','chatCounts','live','verdict'] if k in d}, ensure_ascii=False))"
else
  echo no-json
fi
echo '---mem---'
free -h | head -n 3
pgrep -x llama-server || true
echo '---ports---'
ss -lnt | grep -E ':5080|:5081|:8082' || true
"""


def main() -> int:
    dest = r"d:\_phoenix\_079\v6.0Alixander\phoenix\runtime_store\rdk_scope_soak_3h_retest2.json"
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect("192.168.0.107", username="sunrise", password="sunrise", timeout=30, banner_timeout=90)
    try:
        _, stdout, stderr = c.exec_command(cmd, timeout=40)
        out = stdout.read().decode("utf-8", errors="replace")
        err = stderr.read().decode("utf-8", errors="replace")
        sys.stdout.write(out)
        if err.strip():
            sys.stderr.write(err)
        sftp = c.open_sftp()
        try:
            sftp.get("/tmp/rdk_scope_soak_3h_retest2.json", dest)
            print("fetched", dest)
        except OSError:
            print("no remote json yet")
        finally:
            sftp.close()
    finally:
        c.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
