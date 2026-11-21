#!/usr/bin/env python3
import json
import time
import urllib.request

payload = {
    "text": "Reply with the single word pong.",
    "sessionId": "eng-real-local-1",
    "maxTokens": 16,
    "disableReasoningCritic": True,
    "enableAddonToolContract": False,
}
req = urllib.request.Request(
    "http://127.0.0.1:5080/api/chat",
    data=json.dumps(payload).encode(),
    headers={
        "Content-Type": "application/json",
        "Authorization": "Bearer local-dev",
        "Accept": "application/json",
    },
)
t0 = time.time()
try:
    with urllib.request.urlopen(req, timeout=120) as r:
        body = r.read().decode("utf-8", "replace")
    ms = int((time.time() - t0) * 1000)
    j = json.loads(body)
    reply = ""
    if isinstance(j.get("result"), dict):
        reply = str(j["result"].get("reply") or "")
    reply = reply or str(j.get("reply") or "")
    print(
        "ok",
        j.get("ok"),
        "ms",
        ms,
        "chars",
        len(reply),
        "err",
        j.get("error"),
        "head",
        repr(reply[:120]),
    )
except Exception as e:
    print("FAIL", int((time.time() - t0) * 1000), type(e).__name__, e)
