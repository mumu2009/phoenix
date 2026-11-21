import sys
sys.path.insert(0, r"d:\_phoenix\_079\v6.0Alixander\phoenix\tools")
import rdk_scope_deploy as d

c = d.connect()
cmd = (
    "echo ===verify-ps===; pgrep -af '_tmp_rdk_holes2_verify' || true; "
    "echo ===log-bytes===; wc -c /tmp/rdk_holes2c_verify.log /tmp/phoenix_v8.log; "
    "echo ===recent-gw===; tail -n 20 /tmp/phoenix_v8.log; "
    "echo ===json===; cat /media/KINGSTON/v6.0Alixander/phoenix/runtime_store/eng_fix_retest4_holes2_rdk.json 2>/dev/null || true"
)
stdin, stdout, stderr = c.exec_command(cmd, timeout=40)
sys.stdout.write(stdout.read().decode("utf-8", "replace"))
sys.stdout.write(stderr.read().decode("utf-8", "replace"))
c.close()
