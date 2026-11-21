#!/usr/bin/env python3
# Historical soak helper name only (Helios was a one-off stress label, not a product).
import json
import urllib.request
from pathlib import Path

base = "http://192.168.0.107:5080"
goal = (Path(__file__).resolve().parents[1] / "test/intelligence/questionPrompt.txt").read_text(
    encoding="utf-8"
).strip()
payload = {
    "goal": goal,
    "ctxSize": 4096,
    "contextPack": "full_and_summary",
    "includeGnnSummary": True,
    "pressureMode": "asymptotic",
}
req = urllib.request.Request(
    f"{base}/api/mission/assign",
    data=json.dumps(payload).encode("utf-8"),
    headers={"Content-Type": "application/json"},
    method="POST",
)
with urllib.request.urlopen(req, timeout=300) as resp:
    r = json.loads(resp.read().decode("utf-8", errors="replace"))
mid = ((r.get("result") or {}).get("mission") or {}).get("id", "?")
print("assigned", mid)
if not r.get("ok", True):
    print(json.dumps(r, ensure_ascii=False)[:800])
    raise SystemExit(1)
