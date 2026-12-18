"""Equivalence: /phx (fused) vs /completion (stock) vs /phx (old split),
greedy, short horizon (12 tokens), four distinct prompts."""
import json, sys, urllib.request

PROMPTS = [
    "The capital of France is",
    "Translate 'good morning' into German:",
    "What is 17 * 6? Answer with the number only:",
    "Name three primary colours:",
]
N = 12

def post(port, path, body):
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}",
                                 data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=600) as r:
        return json.loads(r.read())

def phx(port, p):
    o = post(port, "/phx/generate", {"content": p, "max_tokens": N,
                                     "temperature": 0, "return_hidden": False,
                                     "decode_text": True})
    return o.get("text") or ""

def slot(port, p):
    o = post(port, "/completion", {"prompt": p, "n_predict": N,
                                   "temperature": 0, "cache_prompt": False})
    return o.get("content") or ""

for port in (int(a) for a in sys.argv[1:]):
    exact = 0
    print(f"== port {port} ==")
    for p in PROMPTS:
        a, b = phx(port, p), slot(port, p)
        ok = a == b
        exact += ok
        print(f"  {'MATCH ' if ok else 'DIFF  '} {p!r}")
        if not ok:
            # first differing character
            i = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
            print(f"         phx [{i}:]={a[max(0,i-8):i+18]!r}")
            print(f"        slot [{i}:]={b[max(0,i-8):i+18]!r}")
    print(f"  exact {exact}/{len(PROMPTS)}")
