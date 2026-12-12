import json
import sqlite3
import sys

db = r"E:\079\v6.0Alixander\phoenix\runtime_store\frontend_world_model.sqlite"
uri = "file:" + db.replace("\\", "/") + "?mode=ro&immutable=1"
con = sqlite3.connect(uri, uri=True, timeout=10)
cur = con.cursor()
print("tables:")
for (name, sql) in cur.execute("select name, sql from sqlite_master where type='table'"):
    n = cur.execute(f'select count(*) from "{name}"').fetchone()[0]
    print(f"  {name}: rows={n} sql={sql[:200]}")
con.close()
