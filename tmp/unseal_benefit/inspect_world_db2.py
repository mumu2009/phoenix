import json
import sqlite3

db = r"E:\079\v6.0Alixander\phoenix\runtime_store\frontend_world_model.sqlite"
uri = "file:" + db.replace("\\", "/") + "?mode=ro&immutable=1"
con = sqlite3.connect(uri, uri=True, timeout=10)
cur = con.cursor()
print("namespaces:")
for ns, n in cur.execute("select namespace,count(*) from kv_store group by namespace order by count(*) desc"):
    print(f"  {ns}: {n}")
print("\nprediction keys sample:")
for ns, key, val in cur.execute(
    "select namespace,key,value from kv_store where namespace like '%prediction%' or key like '%prediction%' limit 5"
):
    print(ns, key, str(val)[:800])
print("\nany non-world namespaces sample:")
for ns, key, val in cur.execute("select namespace,key,value from kv_store limit 3"):
    print(ns, key, str(val)[:300])
con.close()
