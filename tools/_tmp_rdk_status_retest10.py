#!/usr/bin/env python3
import json
import paramiko

c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect("192.168.0.107", username="sunrise", password="sunrise", timeout=30, banner_timeout=90, auth_timeout=90)
cmd = r"""
python3 - <<'PY'
import os, json, urllib.request
print('soak_alive', any('scope_isolation_soak' in open('/proc/%s/cmdline'%p).read().replace('\x00',' ') for p in os.listdir('/proc') if p.isdigit() and os.path.exists('/proc/%s/cmdline'%p)))
print('llama1033191', os.path.exists('/proc/1033191'))
print('gw1245948', os.path.exists('/proc/1245948'))
print('fe1245994', os.path.exists('/proc/1245994'))
print('soak1249232', os.path.exists('/proc/1249232'))
req=urllib.request.Request('http://127.0.0.1:5080/api/mission/status', headers={'Accept':'application/json','Authorization':'Bearer local-dev'})
with urllib.request.urlopen(req, timeout=20) as r:
    doc=json.loads(r.read().decode('utf-8','replace'))
res=doc.get('result') or {}
print('default', res.get('defaultMissionId'))
print('ids',[str(m.get('id')) for m in (res.get('missions') or []) if m.get('id')])
if os.path.exists('/tmp/rdk_scope_soak_3h_retest10.json'):
    d=json.load(open('/tmp/rdk_scope_soak_3h_retest10.json'))
    ks=['phase','t','missionId','engineeringStop','deliverableChars','ticksSeen','distinctBodies','leak','live']
    print('report', {k:d.get(k) for k in ks if k in d})
else:
    print('report missing')
print('loghead')
os.system('head -n 15 /tmp/rdk_scope_soak_3h_retest10.log')
PY
"""
_, stdout, stderr = c.exec_command(cmd, timeout=40)
print(stdout.read().decode("utf-8", "replace"))
err = stderr.read().decode("utf-8", "replace")
if err.strip():
    print("STDERR", err[-600:])
c.close()
