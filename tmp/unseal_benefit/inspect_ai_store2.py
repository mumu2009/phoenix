import json
import sqlite3

db = r"E:\079\v6.0Alixander\phoenix\runtime_store\ai_store.sqlite"
uri = "file:" + db.replace("\\", "/") + "?mode=ro&immutable=1"
con = sqlite3.connect(uri, uri=True, timeout=10)
cur = con.cursor()
print("namespaces:")
for ns, n in cur.execute("select namespace,count(*) from kv_store group by namespace order by count(*) desc limit 40"):
    print(f"  {ns}: {n}")
print("\nemotion-like keys:")
q = cur.execute("select namespace,key,value from kv_store where key like '%emotion%' or namespace like '%emotion%' limit 5")
for ns, key, val in q:
    print(ns, key, str(val)[:500])
con.close()
