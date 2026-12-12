import sqlite3

db = r"E:\079\v6.0Alixander\phoenix\runtime_store\ai_store.sqlite"
uri = "file:" + db.replace("\\", "/") + "?mode=ro&immutable=1"
con = sqlite3.connect(uri, uri=True, timeout=10)
cur = con.cursor()
for (name, sql) in cur.execute("select name, sql from sqlite_master where type='table'"):
    try:
        n = cur.execute(f'select count(*) from "{name}"').fetchone()[0]
    except Exception as e:
        n = f"err:{e}"
    print(f"{name}: rows={n} sql={sql[:180]}")
con.close()
