import sys
sys.path.insert(0, r"d:\_phoenix\_079\v6.0Alixander\phoenix\tools")
import rdk_scope_deploy as d

c = d.connect()
sftp = c.open_sftp()
d.put(sftp, "tools/_tmp_rdk_ask_retry.py")
sftp.close()
cmd = (
    "nohup python3 /media/KINGSTON/v6.0Alixander/phoenix/tools/_tmp_rdk_ask_retry.py "
    "> /tmp/rdk_holes2c_ask_retry.log 2>&1 < /dev/null & echo ASK_PID=$!"
)
stdin, stdout, stderr = c.exec_command(cmd, timeout=30)
sys.stdout.write(stdout.read().decode("utf-8", "replace"))
c.close()
