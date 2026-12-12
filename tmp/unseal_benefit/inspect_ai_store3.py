import json
import sqlite3

db = r"E:\079\v6.0Alixander\phoenix\runtime_store\ai_store.sqlite"
uri = "file:" + db.replace("\\", "/") + "?mode=ro&immutable=1"
con = sqlite3.connect(uri, uri=True, timeout=10)
cur = con.cursor()
print("session keys:")
for key, val in cur.execute("select key,value from kv_store where namespace='session' limit 20"):
    print(key, str(val)[:400])
print("\nenv/knowledge namespaces:")
for ns, n in cur.execute("select namespace,count(*) from kv_store group by namespace order by count(*) desc limit 20"):
    print(f"  {ns}: {n}")
con.close()
