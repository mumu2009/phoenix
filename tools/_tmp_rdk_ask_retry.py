#!/usr/bin/env python3
"""Immediate ask after complete. Retry; never assign. Prove slot is free."""
import json
import time
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:5080"
TOKEN = "local-dev"


def api(body, timeout=300):
    headers = {
        "Authorization": f"Bearer {TOKEN}",
        "Accept": "application/json",
        "Content-Type": "application/json; charset=utf-8",
    }
    req = urllib.request.Request(
        BASE + "/api/chat",
        data=json.dumps(body).encode(),
        headers=headers,
        method="POST",
    )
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
        return doc
    except Exception as e:
        return {"error": str(e)}


def reply_of(doc):
    if not isinstance(doc, dict):
        return ""
    r = doc.get("result") if isinstance(doc.get("result"), dict) else {}
    for src in (r, doc):
        for k in ("reply", "transformerReply", "text", "content"):
            v = src.get(k)
            if isinstance(v, str) and v:
                return v
    return ""


out_turns = []
for i in range(3):
    t0 = time.time()
    doc = api({
        "text": "Reply in one short sentence and include the exact token SCOPECANARY-CHAT-A. Do not mention other sessions or any mission draft.",
        "sessionId": f"iso-ask-retry-{int(time.time())}-{i}",
        "maxTokens": 48,
        "disableReasoningCritic": True,
        "enableAddonToolContract": False,
    }, 300)
    reply = reply_of(doc)
    ms = int((time.time() - t0) * 1000)
    rec = {
        "attempt": i + 1,
        "n": len(reply),
        "ms": ms,
        "error": str(doc.get("error") or ""),
        "head": reply[:80],
    }
    print(json.dumps(rec, ensure_ascii=False), flush=True)
    out_turns.append(rec)
    if reply:
        break
    time.sleep(2)

path = "/media/KINGSTON/v6.0Alixander/phoenix/runtime_store/eng_fix_retest4_holes2_rdk_ask.json"
with open(path, "w", encoding="utf-8") as f:
    json.dump({"turns": out_turns, "ok": any(t["n"] > 0 for t in out_turns)}, f, indent=2)
if not any(t["n"] > 0 for t in out_turns):
    raise SystemExit("ASK_RETRY_EMPTY")
print("ASK_RETRY_OK", flush=True)
