#!/usr/bin/env python3
import json, time, urllib.request

B = "http://127.0.0.1:5080"

def post(path, obj, timeout=60):
    req = urllib.request.Request(B+path, data=json.dumps(obj).encode(),
        headers={"Content-Type":"application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)

def get(path, timeout=30):
    with urllib.request.urlopen(B+path, timeout=timeout) as r:
        return json.load(r)

# stop best-effort
for _ in range(3):
    try:
        post("/api/cognition/autonomy/loop", {"action": "stop"}, timeout=20)
        break
    except Exception as e:
        print("stop retry", e)
        time.sleep(5)

a = post("/api/mission/assign", {
    "goal": "Write three short markdown sections: Intro, Method, Result.",
    "enabled": True,
    "deadlineSec": 600,
    "ctxSize": 4096,
    "contextPack": "summary",
    "includeGnnSummary": False,
})
print("assign", a.get("ok"))
post("/api/cognition/autonomy/loop", {"action": "start", "intervalSec": 15, "maxStepsPerTick": 1})
print("loop started, waiting...")
for i in range(12):
    time.sleep(50)
    ms = get("/api/mission/status")
    r = ms.get("result") or {}
    stats = r.get("stats") or {}
    mission = stats.get("mission") or {}
    d = mission.get("deliverable") or ""
    print(f"t={(i+1)*50}s len={len(d)} state={mission.get('state')} pressure={stats.get('pressure')}")
    if len(d) > 80:
        print("TAIL:", d[-500:].replace("\n", " | "))
        break
try:
    post("/api/cognition/autonomy/loop", {"action": "stop"}, timeout=90)
except Exception as e:
    print("stop end", e)
print("DONE len_final_check")
