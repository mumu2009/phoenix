"""v10.1 S2: CPU-served (private :8199) per-question latency for the MMLU
payload, plus a decode tok/s measurement on the same slot path."""
import json, time, urllib.request

import pandas as pd

CSV = r"E:\079\v6.0Alixander\phoenix\build\tmp\mmlu.csv"
BASE = "http://127.0.0.1:8199"
df = pd.read_csv(CSV)
sample = df.sample(n=2, random_state=20261108)

def post(path, body, timeout=180):
    req = urllib.request.Request(BASE + path, data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            obj = json.loads(r.read())
        return True, round(time.time() - t0, 2), obj
    except Exception as e:
        return False, round(time.time() - t0, 2), repr(e)[:120]

for i, (_, row) in enumerate(sample.iterrows()):
    q = (f"{row['Question']}\nA) {row['A']}\nB) {row['B']}\n"
         f"C) {row['C']}\nD) {row['D']}\nAnswer:")
    ok, wall, obj = post("/v1/chat/completions", {
        "model": "llama3.1-8b",
        "messages": [{"role": "user", "content": q}],
        "max_tokens": 8, "temperature": 0})
    if ok:
        u = obj.get("usage", {})
        print(f"Q{i}: wall={wall}s prompt={u.get('prompt_tokens')} "
              f"completion={u.get('completion_tokens')} "
              f"text={(obj['choices'][0]['message']['content'] or '')[:16]!r}", flush=True)
    else:
        print(f"Q{i}: wall={wall}s FAIL {obj}", flush=True)

ok, wall, obj = post("/completion", {"prompt": "The capital of France is",
                                     "n_predict": 32, "temperature": 0})
if ok:
    n = obj.get("tokens_predicted", 0)
    print(f"decode: wall={wall}s tokens={n} tps={round(n / wall, 2)}", flush=True)
else:
    print(f"decode FAIL {wall}s {obj}", flush=True)
