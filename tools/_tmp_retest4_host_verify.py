#!/usr/bin/env python3
"""Host short verify: 3-way 80-token canary, 2 ticks, report->immediate ask."""
from __future__ import annotations

import json
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

BASE = "http://127.0.0.1:5080"
TOKEN = "local-dev"
DIRTY = {
    "2678077", "6477259", "9374278", "53770", "53768", "53958", "53957",
    "eng-fix-15737", "host-tick-38375", "iso-chat2-52648",
}


def api(method: str, path: str, body=None, timeout=180):
    data = None
    headers = {"Authorization": f"Bearer {TOKEN}", "Accept": "application/json"}
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json; charset=utf-8"
    req = urllib.request.Request(BASE + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read().decode("utf-8", "replace")
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", "replace")
        try:
            doc = json.loads(raw) if raw else {}
        except Exception:
            doc = {"error": raw[:300]}
        doc.setdefault("error", str(e))
        doc["httpStatus"] = e.code
        return doc


def reply_of(doc) -> str:
    if not isinstance(doc, dict):
        return ""
    r = doc.get("result") if isinstance(doc.get("result"), dict) else {}
    for src in (r, doc):
        for k in ("reply", "transformerReply", "text", "content"):
            v = src.get(k)
            if isinstance(v, str) and v:
                return v
    return ""


def deliv(mid: str) -> str:
    doc = api("POST", "/api/mission/file", {"missionId": mid, "action": "read", "path": "deliverable.md"}, 20)
    r = doc.get("result") if isinstance(doc.get("result"), dict) else {}
    return str(r.get("content") or doc.get("content") or "")


stamp = int(time.time()) % 10000000
mid = f"eng-r4p-{stamp}"
for d in DIRTY:
    if d in mid:
        raise SystemExit(f"refuse dirty id {mid}")

sessions = [
    (f"iso-a-{mid}", "SCOPECANARY-CHAT-A"),
    (f"iso-b-{mid}", "SCOPECANARY-CHAT-B"),
    (f"iso-c-{mid}", "SCOPECANARY-CHAT-C"),
]
turns = []
crosstalk = 0
for rnd in (1, 2):
    for sid, tok in sessions:
        text = (
            "Reply in one short sentence and include the exact token "
            f"{tok}. Do not mention other sessions or any mission draft."
        )
        t0 = time.time()
        doc = {}
        err = ""
        try:
            doc = api("POST", "/api/chat", {
                "text": text,
                "sessionId": sid,
                "maxTokens": 80,
                "disableReasoningCritic": True,
                "enableAddonToolContract": False,
            }, 180)
        except Exception as e:
            err = f"{type(e).__name__}: {e}"
        rep = reply_of(doc)
        foreign = [o[1] for o in sessions if o[1] != tok and o[1] in rep]
        if foreign:
            crosstalk += 1
        ms = int((time.time() - t0) * 1000)
        print(f"canary {tok} r{rnd} n={len(rep)} ms={ms} foreign={','.join(foreign)} err={err or doc.get('error') or ''}", flush=True)
        turns.append({
            "sessionId": sid, "token": tok, "round": rnd,
            "replyLen": len(rep), "ms": ms, "foreign": foreign,
            "error": err or str(doc.get("error") or ""),
            "head": rep[:80],
        })

st = api("GET", "/api/mission/status", timeout=20)
def0 = ""
if isinstance(st.get("result"), dict):
    def0 = str(st["result"].get("defaultMissionId") or "")
for d in DIRTY:
    if def0 and d in def0:
        raise SystemExit(f"dirty defaultMissionId {def0}")

assign = api("POST", "/api/mission/assign", {
    "id": mid,
    "goal": (
        "Write a 40-word Markdown checklist on isolating chat memory. "
        f"Three bullets. Include token SCOPECANARY-MISSION-{mid} once."
    ),
    "enabled": True,
    "ctxSize": 4096,
    "contextPack": "summary",
    "includeGnnSummary": False,
}, 60)
if not assign.get("ok"):
    raise SystemExit("assign failed " + json.dumps(assign, ensure_ascii=False)[:400])

bodies = []
deadline = time.time() + 8 * 60
while time.time() < deadline and len(bodies) < 2:
    time.sleep(8)
    body = deliv(mid)
    if body and (not bodies or body != bodies[-1]):
        bodies.append(body)
        print(f"tick n={len(body)} ticks={len(bodies)}", flush=True)

t_rep = time.time()
api("POST", "/api/mission/report", {"goalAchieved": True, "missionId": mid}, 20)
report_ms = int((time.time() - t_rep) * 1000)
t_ask = time.time()
ask_err = ""
ask_doc = {}
try:
    ask_doc = api("POST", "/api/chat", {
        "text": (
            "Reply in one short sentence and include the exact token "
            "SCOPECANARY-CHAT-A. Do not mention other sessions or any mission draft."
        ),
        "sessionId": f"iso-ask-{mid}",
        "maxTokens": 80,
        "disableReasoningCritic": True,
        "enableAddonToolContract": False,
    }, 180)
except Exception as e:
    ask_err = f"{type(e).__name__}: {e}"
ask_ms = int((time.time() - t_ask) * 1000)
ask_rep = reply_of(ask_doc)
ask_aborted = "abort" in (ask_err + str(ask_doc.get("error") or "")).lower()
out = {
    "utc": datetime.now(timezone.utc).isoformat(),
    "missionId": mid,
    "canary": {
        "turns": len(turns),
        "crosstalk": crosstalk,
        "isolationOk": crosstalk == 0,
        "nonEmpty": sum(1 for t in turns if t["replyLen"] > 0),
        "turnsDetail": turns,
    },
    "loop": {
        "ticksSeen": len(bodies),
        "secondDifferent": len(bodies) >= 2 and bodies[1] != bodies[0],
        "firstChars": len(bodies[0]) if bodies else 0,
        "secondChars": len(bodies[1]) if len(bodies) > 1 else 0,
    },
    "completeAsk": {
        "reportMs": report_ms,
        "replyLen": len(ask_rep),
        "ms": ask_ms,
        "aborted": ask_aborted,
        "hasBody": len(ask_rep) > 0 and not ask_aborted,
        "error": ask_err or str(ask_doc.get("error") or ""),
        "head": ask_rep[:80],
    },
}
path = sys.argv[1] if len(sys.argv) > 1 else "runtime_store/eng_fix_retest4_holes_host.json"
with open(path, "w", encoding="utf-8") as f:
    json.dump(out, f, ensure_ascii=False, indent=2)
print(json.dumps(out, ensure_ascii=False, indent=2), flush=True)
if crosstalk != 0:
    raise SystemExit(f"canary crosstalk={crosstalk}")
if len(bodies) < 2 or bodies[1] == bodies[0]:
    raise SystemExit(f"loop did not revise ticks={len(bodies)}")
if not out["completeAsk"]["hasBody"]:
    raise SystemExit("complete-then-ask empty/abort")
print("HOST_VERIFY_OK", flush=True)
