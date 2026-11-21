import sys
sys.path.insert(0, r"d:\_phoenix\_079\v6.0Alixander\phoenix\tools")
import rdk_scope_deploy as d

c = d.connect()
sftp = c.open_sftp()
d.put(sftp, "main_hub_parts/111_class_gatewayserver.inc")
sftp.close()
cmd = (
    "export RDK_REBUILD_MAIN=1; "
    "nohup bash /media/KINGSTON/v6.0Alixander/phoenix/tools/_tmp_rdk_inc_rebuild_scope.sh "
    "> /tmp/rdk_rebuild_holes2d.log 2>&1 < /dev/null & echo PID=$!"
)
stdin, stdout, stderr = c.exec_command(cmd, timeout=30)
sys.stdout.write(stdout.read().decode("utf-8", "replace"))
c.close()
