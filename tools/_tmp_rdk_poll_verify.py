import sys
sys.path.insert(0, r"d:\_phoenix\_079\v6.0Alixander\phoenix\tools")
import rdk_scope_deploy as d

c = d.connect()
cmd = (
    "echo ===verify-log===; tail -n 40 /tmp/rdk_holes2c_verify.log; "
    "echo ===llama===; pgrep -af llama-server | head -3; "
    "echo ===gw===; grep -E 'tokBudget|file-edit|wrote-return|report|model_' /tmp/phoenix_v8.log | tail -n 30"
)
stdin, stdout, stderr = c.exec_command(cmd, timeout=40)
sys.stdout.write(stdout.read().decode("utf-8", "replace"))
sys.stdout.write(stderr.read().decode("utf-8", "replace"))
c.close()
