import sys
sys.path.insert(0, r"d:\_phoenix\_079\v6.0Alixander\phoenix\tools")
import rdk_scope_deploy as d

c = d.connect()
cmd = (
    "echo ===vlog===; cat /tmp/rdk_holes2d_verify.log; "
    "echo ===ps===; pgrep -af holes2_verify | grep -v pgrep || true; "
    "echo ===gw===; grep -E 'tokBudget|wrote-return|report|model_|replyLen|/api/chat' /tmp/phoenix_v8.log | tail -n 25; "
    "echo ===llama===; pgrep -af llama-server | head -1"
)
stdin, stdout, stderr = c.exec_command(cmd, timeout=40)
sys.stdout.write(stdout.read().decode("utf-8", "replace"))
c.close()
