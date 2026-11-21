#!/usr/bin/env python3
"""RDK report-wait peek. SSH only. No llama /health."""
import paramiko

c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect("192.168.0.107", username="sunrise", password="sunrise", timeout=30, banner_timeout=90, auth_timeout=90)
cmd = r"""
python3 - <<'PY'
import os
print('soak1249232', os.path.exists('/proc/1249232'))
print('llama1033191', os.path.exists('/proc/1033191'))
print('gw1245948', os.path.exists('/proc/1245948'))
print('--- report wait/cancel ---')
os.system("grep -n 'mission-report\\|abort-drain\\|file-edit\\|tokBudget' /tmp/phoenix_v8.log | tail -n 30")
print('--- soak log tail ---')
os.system('tail -n 20 /tmp/rdk_scope_soak_3h_retest10.log')
PY
"""
_, stdout, stderr = c.exec_command(cmd, timeout=40)
print(stdout.read().decode("utf-8", "replace"))
err = stderr.read().decode("utf-8", "replace")
if err.strip():
    print("STDERR", err[-400:])
c.close()
