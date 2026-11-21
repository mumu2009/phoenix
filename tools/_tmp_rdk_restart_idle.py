import sys
sys.path.insert(0, r"d:\_phoenix\_079\v6.0Alixander\phoenix\tools")
import rdk_scope_deploy as d

c = d.connect()
cmd = (
    "pgrep -af '_tmp_rdk_ask_retry|_tmp_rdk_holes2_verify' | grep -v pgrep || true; "
    "chmod +x /media/KINGSTON/v6.0Alixander/phoenix/tools/_tmp_rdk_restart_keep_llama.sh && "
    "bash /media/KINGSTON/v6.0Alixander/phoenix/tools/_tmp_rdk_restart_keep_llama.sh"
)
stdin, stdout, stderr = c.exec_command(cmd, timeout=240)
sys.stdout.write(stdout.read().decode("utf-8", "replace"))
sys.stdout.write(stderr.read().decode("utf-8", "replace"))
print("exit", stdout.channel.recv_exit_status(), flush=True)
c.close()
