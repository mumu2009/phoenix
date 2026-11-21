import json, urllib.request
base = "http://192.168.0.107:5080"
req = urllib.request.Request(
    f"{base}/api/mission/file",
    data=json.dumps({"action": "read", "path": "deliverable.md"}).encode(),
    headers={"Content-Type": "application/json"},
    method="POST",
)
with urllib.request.urlopen(req, timeout=30) as r:
    d = json.loads(r.read().decode("utf-8", errors="replace"))
body = d.get("content") or (d.get("result") or {}).get("content") or ""
print(f"len={len(body)}")
print(body)
