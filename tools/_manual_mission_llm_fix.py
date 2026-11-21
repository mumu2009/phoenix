#!/usr/bin/env python3
import json, time, urllib.request, subprocess

B = "http://127.0.0.1:5080"

def post(path, obj, timeout=600):
    req = urllib.request.Request(
        B + path, data=json.dumps(obj).encode(),
        headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)

def get(path, timeout=60):
    with urllib.request.urlopen(B + path, timeout=timeout) as r:
        return json.load(r)

print("=== workspace unit ===")
print(subprocess.check_output(["/tmp/_test_workspace_cap"], text=True).strip())

print("=== chat ===")
t0 = time.time()
chat = post("/api/chat", {"text": "Reply with exactly: MISSION_LLM_OK", "sessionId": "mission-llm-fix"}, timeout=600)
print(f"elapsed={time.time()-t0:.1f}s ok={chat.get('ok')} reply={str((chat.get('result') or chat).get('reply') or (chat.get('result') or chat).get('text') or '')[:120]!r}")

print("=== mission ===")
try:
    post("/api/cognition/autonomy/loop", {"action": "stop"}, timeout=30)
except Exception as e:
    print("stop:", e)
a = post("/api/mission/assign", {
    "goal": "Write a short markdown note with two headings: Intro and Summary.",
    "enabled": True,
    "deadlineSec": 900,
    "ctxSize": 4096,
    "contextPack": "summary",
    "includeGnnSummary": False,
})
print("assign", a.get("ok"))
post("/api/cognition/autonomy/loop", {"action": "start", "intervalSec": 20, "maxStepsPerTick": 1})

best = 0
preview = ""
for i in range(10):
    time.sleep(60)
    ms = get("/api/mission/status")
    stats = (ms.get("result") or {}).get("stats") or {}
    mission = stats.get("mission") or {}
    d = mission.get("deliverable") or ""
    best = max(best, len(d))
    preview = d[-500:] if d else preview
    print(f"t={(i+1)*60}s len={len(d)} pressure={stats.get('pressure')}")
    if len(d) >= 40:
        break

print("PREVIEW:", preview.replace("\n", " | "))
# workspace files
out = subprocess.check_output(
    ["bash", "-lc", "find /media/KINGSTON/v6.0Alixander/phoenix/runtime_store/mission_workspace -name 'deliverable.md' -printf '%T+ %s %p\\n' 2>/dev/null | sort | tail -5"],
    text=True)
print("FILES:\n", out)
try:
    post("/api/cognition/autonomy/loop", {"action": "stop"}, timeout=120)
except Exception as e:
    print("final stop", e)

chat_ok = "MISSION_LLM_OK" in str(chat) or chat.get("ok")
print("SUMMARY chat_ok=", bool(chat_ok), "mission_grew=", best > 0, "best_len=", best)
if not chat_ok or best <= 0:
    raise SystemExit(1)
print("MANUAL_PASS")
