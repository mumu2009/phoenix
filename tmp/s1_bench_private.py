"""v10.1 S1: /phx/generate decode tok/s on a private server port, straight
(split path) vs /completion (single-graph slot path) - same model, same flags.
Also counts the inp_out_ids warning delta in the server log."""
import json, sys, time, urllib.request

PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8199
LOG = sys.argv[2] if len(sys.argv) > 2 else ""
PROMPT = ("You are a memetics judge. Two titles from the same Weibo board are shown. "
          "Pick the one that survived six hours. Answer with a single letter.\n"
          "A) the quiet harbour at dawn after the storm\n"
          "B) ten thousand people watched this happen yesterday\nAnswer:")

def post(path, body, timeout=300):
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}" + path,
                                 data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=timeout) as r:
        obj = json.loads(r.read())
    return obj, time.time() - t0

def logsize():
    try:
        return __import__("os").path.getsize(LOG)
    except Exception:
        return 0

def warn_delta(before):
    if not LOG:
        return None
    try:
        with open(LOG, "rb") as f:
            f.seek(before)
            b = f.read()
        return b.count(b"is not created")
    except Exception:
        return None

out = {}
for rep in range(2):
    b = logsize()
    obj, wall = post("/phx/generate", {"content": PROMPT, "max_tokens": 48,
                                       "temperature": 0, "return_hidden": False,
                                       "decode_text": True})
    n = obj.get("n_tokens", 0)
    w = warn_delta(b)
    print(f"/phx rep{rep}: tokens={n} wall={wall:.2f}s tps={n/wall:.2f} "
          f"warn={w} jacobi_rounds={obj.get('jacobi_rounds')}", flush=True)
    out[f"phx{rep}"] = {"tokens": n, "wall": round(wall, 2), "tps": round(n / wall, 2), "warn": w}

b = logsize()
obj, wall = post("/completion", {"prompt": "Continue this list with numbers, one per line:\n1\n2\n3\n",
                                 "n_predict": 48, "temperature": 0})
n = obj.get("tokens_predicted", 0)
t = obj.get("timings", {})
print(f"/completion: tokens={n} wall={wall:.2f}s tps={n/wall:.2f} "
      f"pred_per_s={t.get('predicted_per_second')} prompt_per_s={t.get('prompt_per_second')} "
      f"warn={warn_delta(b)}", flush=True)
out["completion"] = {"tokens": n, "wall": round(wall, 2), "tps": round(n / wall, 2),
                     "predicted_per_second": t.get("predicted_per_second"),
                     "warn": warn_delta(b)}
print(json.dumps(out, indent=1))
