#!/usr/bin/env python3
"""Board short verify: assign, wait for last-tick, report, immediate ask. No canary."""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

BASE = "http://127.0.0.1:5080"
TOKEN = "local-dev"
DIRTY = {
    "2678077", "6477259", "9374278", "53770", "53768", "53958", "53957",
    "eng-fix-15737", "host-tick-38375", "iso-chat2-52648",
    "eng-r4-77761", "eng-r4b-79290", "eng-r4-78936",
    "eng-r4h2-81080", "eng-r4h2b-82407", "eng-r4b2-82619",
    "eng-r4b2-83818", "eng-r4h2b-83886",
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
    except Exception as e:
        return {"error": str(e)}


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
    doc = api("POST", "/api/mission/file",
              {"missionId": mid, "action": "read", "path": "deliverable.md"}, 20)
    r = doc.get("result") if isinstance(doc.get("result"), dict) else {}
    return str(r.get("content") or doc.get("content") or "")


stamp = int(time.time()) % 10000000
mid = f"eng-r4b2-{stamp}"
for d in DIRTY:
    if d in mid:
        raise SystemExit(f"refuse dirty id {mid}")

st0 = api("GET", "/api/mission/status", timeout=20)
def0 = ""
if isinstance(st0.get("result"), dict):
    def0 = str(st0["result"].get("defaultMissionId") or "")
for d in DIRTY:
    if def0 and d in def0:
        raise SystemExit(f"dirty defaultMissionId {def0}")

assign = api("POST", "/api/mission/assign", {
    "id": mid,
    "goal": f"Write a 40-word Markdown checklist on isolating chat memory. Three bullets. Include token SCOPECANARY-MISSION-{mid} once.",
    "enabled": True,
    "ctxSize": 4096,
    "contextPack": "summary",
    "includeGnnSummary": False,
}, 60)
if not assign.get("ok"):
    raise SystemExit(f"assign failed {assign}")

# Let the first tick enter llama, then report while it may still be in flight.
time.sleep(40)
t_rep = time.time()
report = api("POST", "/api/mission/report",
             {"goalAchieved": True, "missionId": mid}, 180)
report_ms = int((time.time() - t_rep) * 1000)

t_ask = time.time()
ask = api("POST", "/api/chat", {
    "text": "Reply in one short sentence and include the exact token SCOPECANARY-CHAT-A. Do not mention other sessions or any mission draft.",
    "sessionId": f"iso-ask-{mid}",
    "maxTokens": 80,
    "disableReasoningCritic": True,
    "enableAddonToolContract": False,
}, 300)
ask_ms = int((time.time() - t_ask) * 1000)
ask_reply = reply_of(ask)
err = str(ask.get("error") or "")
aborted = "abort" in err.lower()
has_body = bool(ask_reply) and not aborted
body = deliv(mid)

out = {
    "utc": datetime.now(timezone.utc).isoformat(),
    "missionId": mid,
    "tickSeen": len(body) > 0,
    "delivChars": len(body),
    "reportOk": bool(report.get("ok")),
    "reportMs": report_ms,
    "hasBody": has_body,
    "replyLen": len(ask_reply),
    "askMs": ask_ms,
    "aborted": aborted,
    "error": err,
}
print(json.dumps(out, ensure_ascii=False, indent=2))
path = "/media/KINGSTON/v6.0Alixander/phoenix/runtime_store/eng_fix_retest4_holes2_rdk.json"
try:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
except Exception:
    pass
if not has_body:
    raise SystemExit("BOARD_ASK_EMPTY")
print("BOARD_VERIFY_OK")
