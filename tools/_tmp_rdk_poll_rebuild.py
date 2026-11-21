import sys
sys.path.insert(0, r"d:\_phoenix\_079\v6.0Alixander\phoenix\tools")
import rdk_scope_deploy as d

c = d.connect()
cmd = (
    "echo ===rebuild===; tail -n 40 /tmp/rdk_rebuild_holes2d.log; "
    "echo ===llama===; pgrep -af llama-server; "
    "echo ===mem===; awk '/MemAvailable/{print}' /proc/meminfo; "
    "echo ===procs===; pgrep -af 'g\\+\\+|cc1plus|phoenix_main' | head -20"
)
stdin, stdout, stderr = c.exec_command(cmd, timeout=40)
sys.stdout.write(stdout.read().decode("utf-8", "replace"))
sys.stdout.write(stderr.read().decode("utf-8", "replace"))
c.close()
