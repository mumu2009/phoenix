"""S1: same-prompt 64-token /phx comparison across private ports."""
import json, sys, time, urllib.request

P = "Write a short paragraph about the ocean and the weather:"
N = 64

def post(port, path, body, timeout=600):
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}",
                                 data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=timeout) as r:
        o = json.loads(r.read())
    return o, time.time() - t0

for port in (int(a) for a in sys.argv[1:]):
    rows = []
    for rep in range(2):
        o, wall = post(port, "/phx/generate", {"content": P, "max_tokens": N,
                                               "temperature": 0, "return_hidden": False,
                                               "decode_text": True})
        n = o.get("n_tokens", 0)
        rows.append((n, wall, n / wall))
        print(f"port {port} rep{rep}: n={n} wall={wall:.2f}s tps={n/wall:.3f} "
              f"jacobi_rej={o.get('jacobi_rejected')}", flush=True)
    print(f"port {port} mean n={sum(r[0] for r in rows)/len(rows):.1f} "
          f"mean wall={sum(r[1] for r in rows)/len(rows):.2f}s "
          f"mean tps={sum(r[2] for r in rows)/len(rows):.3f}", flush=True)
    o, wall = post(port, "/completion", {"prompt": P, "n_predict": N,
                                         "temperature": 0, "cache_prompt": False})
    t = o.get("timings", {})
    print(f"port {port} /completion: pred_per_second={t.get('predicted_per_second')} "
          f"prompt_n={t.get('prompt_n')} prompt_ms={t.get('prompt_ms')} "
          f"predicted_n={t.get('predicted_n')}", flush=True)
