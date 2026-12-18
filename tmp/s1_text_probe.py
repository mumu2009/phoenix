"""v10.1 S1: capture a deterministic (temperature 0) /phx token stream so the
fused sidecar can be checked for byte-identical greedy output."""
import argparse, json, urllib.request

ap = argparse.ArgumentParser()
ap.add_argument("--port", type=int, default=8199)
ap.add_argument("--max-tokens", type=int, default=48)
args = ap.parse_args()

PROMPT = ("You are a memetics judge. Two titles from the same Weibo board are shown. "
          "Pick the one that survived six hours. Answer with a single letter.\n"
          "A) the quiet harbour at dawn after the storm\n"
          "B) ten thousand people watched this happen yesterday\nAnswer:")

req = urllib.request.Request(f"http://127.0.0.1:{args.port}/phx/generate",
                             data=json.dumps({"content": PROMPT,
                                              "max_tokens": args.max_tokens,
                                              "temperature": 0,
                                              "return_hidden": False,
                                              "decode_text": True}).encode(),
                             headers={"Content-Type": "application/json"})
with urllib.request.urlopen(req, timeout=600) as r:
    o = json.loads(r.read())
print(json.dumps({"n": o.get("n_tokens"), "tokens": o.get("tokens"),
                  "text": o.get("text")}, ensure_ascii=False))
