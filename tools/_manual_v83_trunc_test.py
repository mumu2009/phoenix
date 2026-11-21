#!/usr/bin/env python3
"""Manual + standardized checks for v8.3 truncate fix on RDK."""
import json, time, urllib.request, subprocess, os, tempfile

B = "http://127.0.0.1:5080"

def post(path, obj, timeout=360):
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

print("=== A) system ===")
st = get("/api/system/status")
print("codename", st.get("codename"), "version-ish keys", list(st.keys())[:8])

print("=== B) workspace 400KiB (already unit-tested; re-check binary feature) ===")
out = subprocess.check_output(["/tmp/_test_workspace_cap"], text=True)
print(out.strip())
assert "PASS" in out

print("=== C) chat ===")
t0 = time.time()
chat = post("/api/chat", {"text": "Reply with exactly: V83_TRUNC_OK", "sessionId": "v83-trunc"}, timeout=360)
dt = time.time() - t0
res = chat.get("result") or chat
reply = res.get("reply") or res.get("text") or ""
print(f"elapsed={dt:.1f}s ok={chat.get('ok')} reply={str(reply)[:200]!r}")

print("=== D) mission assign + loop (wait for deliverable growth) ===")
try:
    post("/api/cognition/autonomy/loop", {"action": "stop"}, timeout=30)
except Exception as e:
    print("stop:", e)
a = post("/api/mission/assign", {
    "goal": "Write a structured outline with at least 5 markdown sections about sliding windows.",
    "enabled": True,
    "deadlineSec": 900,
    "ctxSize": 4096,
    "contextPack": "full_and_summary",
    "includeGnnSummary": True,
})
print("assign", a.get("ok"))
post("/api/cognition/autonomy/loop", {"action": "start", "intervalSec": 12, "maxStepsPerTick": 1})

best = 0
preview = ""
for i in range(8):
    time.sleep(45)
    ms = get("/api/mission/status")
    stats = (ms.get("result") or {}).get("stats") or {}
    mission = stats.get("mission") or {}
    d = mission.get("deliverable") or ""
    best = max(best, len(d))
    preview = d[-400:] if d else preview
    print(f"t={(i+1)*45}s deliverable_len={len(d)} gens={stats.get('generations')} pressure={stats.get('pressure')}")
    if len(d) >= 400:
        break

print("PREVIEW_TAIL:", preview.replace("\n", " | "))
try:
    post("/api/cognition/autonomy/loop", {"action": "stop"}, timeout=60)
except Exception as e:
    print("final stop:", e)

print("=== E) frontend single process ===")
print(subprocess.check_output(["bash", "-lc", "pgrep -af '/tmp/phoenix_main' | grep -v bash"], text=True))

ok_chat = "V83_TRUNC_OK" in str(reply) or (chat.get("ok") and len(str(reply)) > 0)
ok_mission = best > 0
print("SUMMARY chat_ok=", ok_chat, "mission_grew=", ok_mission, "best_len=", best)
if not ok_chat or not ok_mission:
    raise SystemExit(1)
print("MANUAL_PASS")
