import json
import sys
sys.path.insert(0, r"d:\_phoenix\_079\v6.0Alixander\phoenix\tools")
import rdk_scope_deploy as d

c = d.connect()
sftp = c.open_sftp()
remote = "/media/KINGSTON/v6.0Alixander/phoenix/runtime_store/eng_fix_retest4_holes2_rdk.json"
with sftp.open(remote, "r") as f:
    raw = f.read()
if isinstance(raw, bytes):
    raw = raw.decode("utf-8")
print(raw)
local = r"d:\_phoenix\_079\v6.0Alixander\phoenix\runtime_store\eng_fix_retest4_holes2_rdk.json"
with open(local, "w", encoding="utf-8") as f:
    f.write(raw)
sftp.close()
c.close()
