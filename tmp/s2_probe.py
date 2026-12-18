"""v10.1 S2 probe (read-only): per-request latency of the same MMLU payload
against the direct llama-server :8082/v1 slot path and :8082/completion,
while production /phx traffic runs.  Bounded wall clock."""
import json, random, time, urllib.request, urllib.error

import pandas as pd

CSV = r"E:\079\v6.0Alixander\phoenix\build\tmp\mmlu.csv"
df = pd.read_csv(CSV)
sample = df.sample(n=3, random_state=20261108)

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

print("== slot path /v1/chat/completions, 40 s client timeout each ==", flush=True)
for i, (_, row) in enumerate(sample.iterrows()):
    q = (f"{row['Question']}\nA) {row['A']}\nB) {row['B']}\n"
         f"C) {row['C']}\nD) {row['D']}\nAnswer:")
    r = post("/v1/chat/completions", {
        "model": "llama3.1-8b",
        "messages": [{"role": "user", "content": q}],
        "max_tokens": 8, "temperature": 0}, 40)
    if r["ok"]:
        ch = r["obj"]["choices"][0]
        print(f"Q{i}: wall={r['wall']}s usage={r['obj'].get('usage')} "
              f"text={(ch['message']['content'] or '')[:16]!r}", flush=True)
    else:
        print(f"Q{i}: wall={r['wall']}s FAIL {r['err']}", flush=True)

print("== slot path /completion, 30 s timeout ==", flush=True)
r = post("/completion", {"prompt": "The capital of France is", "n_predict": 16,
                         "temperature": 0}, 30)
if r["ok"]:
    print(f"completion: wall={r['wall']}s text={(r['obj'].get('content') or '')[:24]!r}", flush=True)
else:
    print(f"completion: wall={r['wall']}s FAIL {r['err']}", flush=True)
