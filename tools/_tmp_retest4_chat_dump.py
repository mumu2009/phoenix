#!/usr/bin/env python3
import json
import sys
import time
import urllib.request

base = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:5080"
sid = sys.argv[2] if len(sys.argv) > 2 else "iso-dump-r4b"
payload = {
    "text": (
        "Reply in one short sentence and include the exact token "
        "SCOPECANARY-CHAT-A. Do not mention other sessions or any mission draft."
    ),
    "sessionId": sid,
    "maxTokens": 80,
    "disableReasoningCritic": True,
    "enableAddonToolContract": False,
}
req = urllib.request.Request(
    base + "/api/chat",
    data=json.dumps(payload).encode(),
    headers={
        "Content-Type": "application/json",
        "Authorization": "Bearer local-dev",
        "Accept": "application/json",
    },
)
t0 = time.time()
with urllib.request.urlopen(req, timeout=180) as r:
    raw = r.read().decode("utf-8", "replace")
ms = int((time.time() - t0) * 1000)
j = json.loads(raw)
res = j.get("result") if isinstance(j.get("result"), dict) else {}
reply = str(res.get("reply") or j.get("reply") or "")
tr = str(res.get("transformerReply") or "")
err = j.get("error") or res.get("error")
print(
    json.dumps(
        {
            "ok": j.get("ok"),
            "ms": ms,
            "rawN": len(raw),
            "replyN": len(reply),
            "trN": len(tr),
            "error": err,
            "resultKeys": sorted(res.keys())[:40],
            "head": reply[:120],
            "trHead": tr[:120],
        },
        ensure_ascii=False,
    )
)
