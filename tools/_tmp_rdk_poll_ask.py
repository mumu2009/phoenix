import sys
sys.path.insert(0, r"d:\_phoenix\_079\v6.0Alixander\phoenix\tools")
import rdk_scope_deploy as d

c = d.connect()
cmd = (
    "echo ===ask-log===; cat /tmp/rdk_holes2c_ask_retry.log; "
    "echo ===json===; cat /media/KINGSTON/v6.0Alixander/phoenix/runtime_store/eng_fix_retest4_holes2_rdk_ask.json 2>/dev/null || true; "
    "echo ===ps===; pgrep -af '_tmp_rdk_ask_retry|_tmp_rdk_holes2_verify' || true; "
    "echo ===llama===; pgrep -af llama-server | head -2"
)
stdin, stdout, stderr = c.exec_command(cmd, timeout=40)
sys.stdout.write(stdout.read().decode("utf-8", "replace"))
c.close()
