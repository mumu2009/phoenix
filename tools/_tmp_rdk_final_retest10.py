#!/usr/bin/env python3
"""Confirm RDK soak exited; llama kept. No /health."""
import os
import paramiko

c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect("192.168.0.107", username="sunrise", password="sunrise", timeout=30, banner_timeout=90, auth_timeout=90)
sftp = c.open_sftp()
sftp.get(
    "/tmp/rdk_scope_soak_3h_retest10.json",
    os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "runtime_store",
        "rdk_scope_soak_3h_retest10.json",
    ),
)
sftp.close()
cmd = r"""
python3 - <<'PY'
import os
print('soak1249232', os.path.exists('/proc/1249232'))
print('llama1033191', os.path.exists('/proc/1033191'))
print('gw1245948', os.path.exists('/proc/1245948'))
print('fe1245994', os.path.exists('/proc/1245994'))
print('any_soak', any('scope_isolation_soak' in open('/proc/%s/cmdline'%p,'rb').read().decode('utf-8','replace') for p in os.listdir('/proc') if p.isdigit() and os.path.exists('/proc/%s/cmdline'%p)))
os.system("grep -n 'mission-report\\|abort-drain\\|file-edit' /tmp/phoenix_v8.log | tail -n 20")
PY
"""
_, stdout, stderr = c.exec_command(cmd, timeout=40)
print(stdout.read().decode("utf-8", "replace"))
err = stderr.read().decode("utf-8", "replace")
if err.strip():
    print("STDERR", err[-400:])
c.close()
