#!/usr/bin/env python3
"""Host short verify: serial A/B canary + second tick still grows. No soak."""
from __future__ import annotations

import json
import os
import random
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

BASE = os.environ.get("PHOENIX_BASE", "http://127.0.0.1:5080")
TOKEN = os.environ.get("PHOENIX_TOKEN", "local-dev")
OUT = os.environ.get(
    "ONES_JUNK_OUT",
    r"d:\_phoenix\_079\v6.0Alixander\phoenix\runtime_store\_tmp_ojunk_host.json",
)
DIRTY = {
    "2678077", "6477259", "9374278",
    "rdk-retest5-86498", "scope-retest5-86481",
    "eng-r4b2-85464", "eng-r4h2b-85782",
}
DIRTY_PREFIXES = (
    "eng-fix-", "eng-r4", "scope-retest", "rdk-retest", "host-tick-",
    "rdk-tick-", "main45-", "scope-soak-",
)
ONES_RE = re.compile(r"^(?:1\.){6,}1\.?$")


def refuse(mid: str) -> str:
    if mid in DIRTY:
        return f"dirty {mid}"
    for p in DIRTY_PREFIXES:
        if mid.startswith(p):
            return f"dirty prefix {p} on {mid}"
    return ""


def is_ones_junk(body: str) -> bool:
    compact = re.sub(r"\s+", "", body or "")
    if len(compact) < 10:
        return False
    letters = sum(ch.isalpha() for ch in compact)
    if letters >= 8:
        return False
    return bool(ONES_RE.match(compact)) or (
        set(compact) <= set("1.") and compact.count("1") >= 6 and compact.count(".") >= 5
    )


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


def main() -> int:
    stamp = int(time.time()) % 100000
    mid = f"ojunk-host-{stamp}{random.randint(10, 99)}"
    if refuse(mid):
        print(f"refuse {mid}", flush=True)
        return 2
    st0 = api("GET", "/api/mission/status", timeout=20)
    def0 = ""
    if isinstance(st0.get("result"), dict):
        def0 = str(st0["result"].get("defaultMissionId") or "")
    if def0 and refuse(def0):
        print(f"dirty defaultMissionId {def0}", flush=True)
        return 2

    sessions = [
        (f"iso-a-{mid}", "SCOPECANARY-CHAT-A"),
        (f"iso-b-{mid}", "SCOPECANARY-CHAT-B"),
    ]
    turns = []
    crosstalk = 0
    empty = 0
    for sid, tok in sessions:
        text = (
            "Reply in one short sentence and include the exact token "
            f"{tok}. Do not mention other sessions or any mission draft."
        )
        t0 = time.time()
        doc = api("POST", "/api/chat", {
            "text": text,
            "sessionId": sid,
            "maxTokens": 80,
            "disableReasoningCritic": True,
            "enableAddonToolContract": False,
        }, 180)
        reply = reply_of(doc)
        ms = int((time.time() - t0) * 1000)
        foreign = [o for _, o in sessions if o != tok and o in reply]
        if foreign:
            crosstalk += 1
        if not reply:
            empty += 1
        print(f"canary {tok} n={len(reply)} ms={ms} foreign={foreign}", flush=True)
        turns.append({
            "sessionId": sid, "token": tok, "replyLen": len(reply), "ms": ms,
            "foreign": foreign, "head": reply[:80],
        })
        time.sleep(2)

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
        print(f"assign failed {assign}", flush=True)
        return 3

    bodies = []
    deadline = time.time() + 12 * 60
    while time.time() < deadline and len(bodies) < 2:
        time.sleep(6)
        body = deliv(mid)
        if body and (not bodies or body != bodies[-1]):
            bodies.append(body)
            print(
                f"tick#{len(bodies)} chars={len(body)} onesJunk={is_ones_junk(body)} "
                f"head={body[:80]!r}",
                flush=True,
            )

    out = {
        "utc": datetime.now(timezone.utc).isoformat(),
        "missionId": mid,
        "canary": {
            "turns": len(turns),
            "crosstalk": crosstalk,
            "empty": empty,
            "isolationOk": crosstalk == 0 and empty == 0,
            "turnsDetail": turns,
        },
        "loop": {
            "ticksSeen": len(bodies),
            "secondDifferent": len(bodies) >= 2 and bodies[1] != bodies[0],
            "firstChars": len(bodies[0]) if bodies else 0,
            "secondChars": len(bodies[1]) if len(bodies) > 1 else 0,
            "onesJunk": [is_ones_junk(b) for b in bodies],
            "lastHead": (bodies[-1][:120] if bodies else ""),
        },
        "pass": (
            crosstalk == 0 and empty == 0 and len(bodies) >= 2
            and bodies[1] != bodies[0]
            and not is_ones_junk(bodies[-1])
        ),
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    print(json.dumps(out, ensure_ascii=False, indent=2), flush=True)
    if not out["pass"]:
        print("HOST_ONES_JUNK_FAIL", flush=True)
        return 1
    print("HOST_ONES_JUNK_OK", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
