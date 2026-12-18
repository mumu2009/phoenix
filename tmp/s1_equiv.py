"""Equivalence check: /phx greedy stream vs the stock slot path (/completion),
same prompt, same model/flags, private CPU ports."""
import json, sys, urllib.request

P = "List the first 20 prime numbers, comma separated:\n2, 3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37, 41, 43, 47,"
N = 32

def post(port, path, body):
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}",
                                 data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=600) as r:
        return json.loads(r.read())

def phx(port):
    o = post(port, "/phx/generate", {"content": P, "max_tokens": N,
                                     "temperature": 0, "return_hidden": False,
                                     "decode_text": True})
    return o.get("tokens"), o.get("text")

def slot(port):
    o = post(port, "/completion", {"prompt": P, "n_predict": N,
                                   "temperature": 0, "cache_prompt": False})
    return o.get("content")

for port in (int(a) for a in sys.argv[1:]):
    toks, txt = phx(port)
    ref = slot(port)
    print(f"port {port}: phx_tokens={len(toks)}")
    print("  phx :", repr(txt))
    print("  slot:", repr(ref))
    print("  match:", txt == ref)
