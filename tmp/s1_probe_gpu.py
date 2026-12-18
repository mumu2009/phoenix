"""v10.1 S1 probe: production :8082 slot-path decode rate (server-reported
timings, so queue wait is excluded) while the /phx gate is live.  Bounded."""
import json, time, urllib.request

def post(path, body, timeout):
    req = urllib.request.Request("http://127.0.0.1:8082" + path,
                                 data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            obj = json.loads(r.read())
        return {"ok": True, "wall": round(time.time() - t0, 2), "obj": obj}
    except Exception as e:
        return {"ok": False, "wall": round(time.time() - t0, 2), "err": repr(e)[:120]}

body = {"prompt": "Continue this list with numbers, one per line:\n1\n2\n3\n",
        "n_predict": 32, "temperature": 0, "cache_prompt": False}
r = post("/completion", body, 90)
print(json.dumps({k: v for k, v in r.items() if k != "obj"}, indent=1))
if r["ok"]:
    o = r["obj"]
    print("timings:", json.dumps(o.get("timings"), indent=1))
    print("tokens:", o.get("tokens_predicted"), "content:", (o.get("content") or "")[:40].replace("\n", "|"))
