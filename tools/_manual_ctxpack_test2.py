#!/usr/bin/env python3
import json, urllib.request, time

B = "http://127.0.0.1:5080"

def post(path, obj, timeout=320):
    req = urllib.request.Request(
        B + path,
        data=json.dumps(obj).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)

def get(path, timeout=30):
    with urllib.request.urlopen(B + path, timeout=timeout) as r:
        return json.load(r)

# Stop loop if running (best-effort)
try:
    post("/api/cognition/autonomy/loop", {"action": "stop"}, timeout=30)
except Exception as e:
    print("stop:", e)

print("=== chat (read reply carefully) ===")
chat = post("/api/chat", {
    "text": "Reply with exactly: PHOENIX_ONLINE_OK",
    "sessionId": "ctxpack-manual-2",
}, timeout=320)
res = chat.get("result") or chat
reply = res.get("reply") or res.get("text") or res.get("message") or ""
print("top_ok", chat.get("ok"), "reply_len", len(str(reply)), "reply:", str(reply)[:500])
print("keys", list(res.keys())[:30] if isinstance(res, dict) else type(res))

print("=== mission wait longer ===")
a = post("/api/mission/assign", {
    "goal": "Write three short bullets about sliding windows.",
    "enabled": True,
    "deadlineSec": 900,
    "ctxSize": 4096,
    "contextPack": "summary",
    "includeGnnSummary": False,
})
print("assign", a.get("ok"))
post("/api/cognition/autonomy/loop", {"action": "start", "intervalSec": 10, "maxStepsPerTick": 1})
for i in range(12):
    time.sleep(30)
    st = get("/api/mission/status")
    m = ((st.get("result") or {}).get("stats") or {}).get("mission") or {}
    d = m.get("deliverable") or ""
    print(f"t={(i+1)*30}s deliverable_len={len(d)} gens={((st.get('result') or {}).get('stats') or {}).get('generations')}")
    if len(d) > 20:
        print("DELIVERABLE:", d[:900].replace("\n", " | "))
        break

try:
    post("/api/cognition/autonomy/loop", {"action": "stop"}, timeout=60)
except Exception as e:
    print("final stop:", e)
print("DONE")
