#!/usr/bin/env python3
"""Board short verify: new mission, >=3 ticks, not 1.1.1 fence-spin. <20min."""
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
    r"d:\_phoenix\_079\v6.0Alixander\phoenix\runtime_store\_tmp_ojunk_rdk.json",
)
DIRTY = {
    "2678077", "6477259", "9374278",
    "rdk-retest5-86498", "scope-retest5-86481",
    "eng-r4b2-85464", "eng-r4h2b-85782",
    "rdk-retest4-53957", "scope-retest4-53958",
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


def info_chars(body: str) -> int:
    return sum(ch.isalpha() for ch in (body or ""))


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


def deliv(mid: str) -> str:
    doc = api("POST", "/api/mission/file",
              {"missionId": mid, "action": "read", "path": "deliverable.md"}, 20)
    r = doc.get("result") if isinstance(doc.get("result"), dict) else {}
    return str(r.get("content") or doc.get("content") or "")


def main() -> int:
    stamp = int(time.time()) % 100000
    mid = f"ojunk-rdk-{stamp}{random.randint(10, 99)}"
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
    canary = f"SCOPECANARY-MISSION-{mid}"
    goal = (
        "Write a 40-word Markdown checklist on isolating chat memory. "
        f"Three bullets. Include token {canary} once."
    )
    assign = api("POST", "/api/mission/assign", {
        "id": mid,
        "goal": goal,
        "enabled": True,
        "ctxSize": 4096,
        "contextPack": "summary",
        "includeGnnSummary": False,
    }, 60)
    if not assign.get("ok"):
        print(f"assign failed {assign}", flush=True)
        return 3
    bodies = []
    deadline = time.time() + 18 * 60
    t0 = time.time()
    while time.time() < deadline and len(bodies) < 3:
        time.sleep(12)
        body = deliv(mid)
        if body and (not bodies or body != bodies[-1]):
            bodies.append(body)
            print(
                f"tick#{len(bodies)} chars={len(body)} info={info_chars(body)} "
                f"onesJunk={is_ones_junk(body)} head={body[:80]!r}",
                flush=True,
            )
    last = bodies[-1] if bodies else ""
    ones = [is_ones_junk(b) for b in bodies]
    grew_ones_only = (
        len(bodies) >= 2
        and all(ones)
        and all(len(bodies[i]) > len(bodies[i - 1]) for i in range(1, len(bodies)))
        and info_chars(last) < 8
    )
    has_prose = info_chars(last) >= 20 or (canary in last)
    out = {
        "utc": datetime.now(timezone.utc).isoformat(),
        "base": BASE,
        "missionId": mid,
        "elapsedSec": round(time.time() - t0, 1),
        "ticksSeen": len(bodies),
        "chars": [len(b) for b in bodies],
        "infoChars": [info_chars(b) for b in bodies],
        "onesJunkPerTick": ones,
        "lastHead": last[:160],
        "lastHasCanary": canary in last,
        "hasProse": has_prose,
        "grewOnesOnly": grew_ones_only,
        "pass": len(bodies) >= 3 and has_prose and not grew_ones_only and not is_ones_junk(last),
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    print(json.dumps(out, ensure_ascii=False, indent=2), flush=True)
    if not out["pass"]:
        print("RDK_ONES_JUNK_FAIL", flush=True)
        return 1
    print("RDK_ONES_JUNK_OK", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
