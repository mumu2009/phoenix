#!/usr/bin/env python3
import json, urllib.request, time, subprocess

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

print("FE:", subprocess.check_output(["bash","-lc","pgrep -af '/tmp/phoenix_main' | grep -v bash"], text=True))

print("=== CHAT ===")
t0 = time.time()
chat = post("/api/chat", {"text": "Reply with exactly: PHOENIX_ONLINE_OK", "sessionId": "ctxpack-chat-only"}, timeout=360)
dt = time.time() - t0
res = chat.get("result") or {}
reply = res.get("reply") or res.get("text") or ""
if not reply and isinstance(res.get("result"), dict):
    reply = res["result"].get("reply") or ""
# nested sometimes
if not reply:
    # dump interesting fields
    for k in ("reply", "message", "content", "output"):
        if k in res:
            reply = res[k]
            break
print(f"elapsed={dt:.1f}s top_ok={chat.get('ok')} reply={str(reply)[:300]!r}")
if not reply:
    print("full_keys", list(res.keys())[:40])
    print("snippet", json.dumps(chat)[:800])

print("=== MISSION assign + loop ===")
a = post("/api/mission/assign", {
    "goal": "Write three short bullets about sliding windows for LLMs.",
    "enabled": True,
    "deadlineSec": 900,
    "ctxSize": 4096,
    "contextPack": "full_and_summary",
    "includeGnnSummary": True,
})
print("assign", a.get("ok"), "status opts", {k: (get('/api/mission/status').get('result') or {}).get(k) for k in ('contextPack','ctxSize','includeGnnSummary')})
post("/api/cognition/autonomy/loop", {"action": "start", "intervalSec": 12, "maxStepsPerTick": 1})
for i in range(10):
    time.sleep(40)
    st = get("/api/mission/status")
    stats = (st.get("result") or {}).get("stats") or {}
    m = stats.get("mission") or {}
    d = m.get("deliverable") or ""
    print(f"t={(i+1)*40}s len={len(d)} gens={stats.get('generations')} pressure={stats.get('pressure')}")
    if len(d) > 30:
        print("DELIVERABLE:", d[:1000].replace("\n", " | "))
        break
    # also check workspace file
    try:
        out = subprocess.check_output(["bash","-lc","find runtime_store/mission_workspace -name deliverable.md -printf '%p %s\\n' 2>/dev/null | head"], text=True, cwd="/media/KINGSTON/v6.0Alixander/phoenix")
        print("files:", out.strip())
        if out.strip():
            path = out.strip().split()[0]
            with open("/media/KINGSTON/v6.0Alixander/phoenix/"+path if not path.startswith("/") else path, "r", errors="ignore") as f:
                txt = f.read()
            print("file_len", len(txt), "preview", txt[:400].replace("\n"," | "))
            if len(txt) > 30:
                break
    except Exception as e:
        print("ws_err", e)

try:
    post("/api/cognition/autonomy/loop", {"action": "stop"}, timeout=90)
except Exception as e:
    print("stop", e)
print("DONE")
