import json, urllib.request
P = ("You are a memetics judge. Two titles from the same Weibo board are shown. "
     "Pick the one that survived six hours. Answer with a single letter.\n"
     "A) the quiet harbour at dawn after the storm\n"
     "B) ten thousand people watched this happen yesterday\nAnswer:")
req = urllib.request.Request("http://127.0.0.1:8197/completion",
    data=json.dumps({"prompt": P, "n_predict": 48, "temperature": 0,
                     "cache_prompt": False}).encode(),
    headers={"Content-Type": "application/json"})
with urllib.request.urlopen(req, timeout=300) as r:
    o = json.loads(r.read())
print(json.dumps({"tokens": o.get("tokens_predicted"), "text": o.get("content"),
                  "timings": o.get("timings")}, ensure_ascii=False))
