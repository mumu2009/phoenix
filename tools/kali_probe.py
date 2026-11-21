import paramiko
client = paramiko.SSHClient()
client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
import os
HOST = os.environ.get('KALI_HOST', '127.0.0.1')
USER = os.environ.get('KALI_USER', 'kali')
PASS = os.environ.get('KALI_PASS', '')
if not PASS:
    raise SystemExit('set KALI_PASS env var')
client.connect(HOST, username=USER, password=PASS, timeout=10, allow_agent=False, look_for_keys=False)

def run(cmd, timeout=60):
    stdin, stdout, stderr = client.exec_command(cmd, timeout=timeout)
    o = stdout.read().decode(errors='ignore')
    e = stderr.read().decode(errors='ignore')
    status = stdout.channel.recv_exit_status()
    return status, o, e

print('=== /opt/ijepa_build tree ===')
s, o, e = run('find /opt/ijepa_build -maxdepth 3 -type d 2>/dev/null | head -30')
print(o); print(e if e else '')

print('=== bpu_convert2.sh head 60 (typical compile script) ===')
s, o, e = run('head -60 /home/kali/bpu_convert2.sh 2>&1')
print(o); print(e if e else '')

print('=== deep find hb_mapper / horizon toolchain ===')
s, o, e = run('find / -type f \\( -name hb_mapper -o -name hb_cc -o -name hb_perf -o -name horizon_nn \\) 2>/dev/null | head -10', timeout=90)
print(o if o else '(none in 90s)');

print('=== pip3 horizon package list ===')
s, o, e = run('pip3 list 2>/dev/null | grep -iE "horizon|hb_|jepa|bpu|onnx|calibration" | head -20')
print(o);

print('=== /opt/microsoft tree ===')
s, o, e = run('find /opt/microsoft -maxdepth 5 -type d 2>/dev/null | head -20')
print(o);

client.close()
