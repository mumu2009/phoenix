import sys
sys.path.insert(0, r"d:\_phoenix\_079\v6.0Alixander\phoenix\tools")
import rdk_scope_deploy as d

c = d.connect()
cmd = (
    "pgrep -af 'iso-ping|scope_isolation|soak' | grep -v pgrep || true; "
    "nohup python3 /media/KINGSTON/v6.0Alixander/phoenix/tools/_tmp_rdk_holes2_verify.py "
    "> /tmp/rdk_holes2c_verify.log 2>&1 < /dev/null & echo VERIFY_PID=$!"
)
stdin, stdout, stderr = c.exec_command(cmd, timeout=30)
sys.stdout.write(stdout.read().decode("utf-8", "replace"))
sys.stdout.write(stderr.read().decode("utf-8", "replace"))
c.close()
