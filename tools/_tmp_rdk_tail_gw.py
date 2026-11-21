import sys
sys.path.insert(0, r"d:\_phoenix\_079\v6.0Alixander\phoenix\tools")
import rdk_scope_deploy as d

c = d.connect()
cmd = (
    "echo ===gw-tail===; tail -n 25 /tmp/phoenix_v8.log; "
    "echo ===ask-ps===; pgrep -af ask_retry || true"
)
stdin, stdout, stderr = c.exec_command(cmd, timeout=30)
sys.stdout.write(stdout.read().decode("utf-8", "replace"))
c.close()
