#!/usr/bin/env python3
import json, urllib.request, time, sys

B = "http://127.0.0.1:5080"

def post(path, obj, timeout=120):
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

print("=== 1) frontend process count / bind ===")
import subprocess
out = subprocess.check_output(["bash", "-lc", "pgrep -af 'phoenix_main' ; ss -lntp | grep -E '5080|5081' | head -20"], text=True)
print(out)

print("=== 2) mission assign with context pack options ===")
a = post("/api/mission/assign", {
    "goal": "Write a 3-bullet summary of why sliding-window context packing helps small LLMs.",
    "enabled": True,
    "deadlineSec": 600,
    "ctxSize": 4096,
    "contextPack": "full_and_summary",
    "includeGnnSummary": True,
    "maxReplicas": 2,
})
print("assign ok=", a.get("ok"), "keys=", list((a.get("result") or {}).keys())[:12])
st = get("/api/mission/status")
res = st.get("result") or {}
print("status contextPack=", res.get("contextPack"), "ctxSize=", res.get("ctxSize"), "gnn=", res.get("includeGnnSummary"))

print("=== 3) start autonomy loop briefly ===")
loop = post("/api/autonomy/loop", {"action": "start", "intervalSec": 8, "maxStepsPerTick": 2})
print("loop", loop.get("ok"), loop.get("result") or loop)

print("waiting 45s for deliberator...")
time.sleep(45)
st2 = get("/api/mission/status")
stats = (st2.get("result") or {}).get("stats") or {}
mission = stats.get("mission") or {}
deliverable = mission.get("deliverable") or ""
print("deliverable_len=", len(deliverable))
print("deliverable_preview=", deliverable[:500].replace("\n", " | "))

print("=== 4) chat smoke ===")
chat = post("/api/chat", {
    "text": "Reply with exactly one short sentence: context packing is useful because?",
    "sessionId": "ctxpack-manual-1",
}, timeout=300)
print("chat ok=", chat.get("ok"), "reply=", str(chat.get("reply") or chat.get("text") or chat)[:400])

print("=== 5) stop loop ===")
post("/api/autonomy/loop", {"action": "stop"})
print("DONE")
