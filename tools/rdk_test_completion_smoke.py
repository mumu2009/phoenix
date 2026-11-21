#!/usr/bin/env python3
import json
import urllib.request

body = {
    "prompt": "The capital of France is",
    "n_predict": 12,
    "temperature": 0.0,
    "cache_prompt": False,
}
data = json.dumps(body).encode("utf-8")
req = urllib.request.Request(
    "http://127.0.0.1:8082/completion",
    data=data,
    headers={"Content-Type": "application/json"},
    method="POST",
)
with urllib.request.urlopen(req, timeout=180) as resp:
    raw = resp.read().decode("utf-8", errors="replace")
print(raw[:800])
