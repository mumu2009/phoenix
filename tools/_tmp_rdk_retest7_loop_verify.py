#!/usr/bin/env python3
"""Board short verify: new id, >=3 spaced ticks, not instruction-echo. No soak."""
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
    "R7LOOP_OUT",
    "/tmp/r7loop_rdk.json",
)
DIRTY = {
    "2678077", "6477259", "9374278",
    "rdk-retest7-111500", "rdk-retest6-102115", "rdk-retest5-86498",
    "ojunk-rdk-113091", "cslot-rdk-1041265",
}
DIRTY_PREFIXES = (
    "eng-fix-", "eng-r4", "scope-retest", "rdk-retest", "host-tick-",
    "rdk-tick-", "main45-", "scope-soak-", "ojunk-", "cslot-",
)
ONES_RE = re.compile(r"^(?:1\.){6,}1\.?$")
INSTR_CUES = (
    "do not omit", "do not emit", "do not append", "do not lengthen",
    "rewrite with real checklist", "write real checklist",
    "continue with new sentences", "number-only growth",
    "lengthening outline numbers", "the current draft is not a section",
)


def refuse(mid: str) -> str:
    if mid in DIRTY:
        return f"dirty {mid}"
    for p in DIRTY_PREFIXES:
        if mid.startswith(p):
            return f"dirty prefix {p} on {mid}"
    return ""


def info_chars(body: str) -> int:
    return sum(ch.isalpha() for ch in (body or ""))


def is_ones_junk(body: str) -> bool:
    compact = re.sub(r"\s+", "", body or "")
    if len(compact) < 10:
        return False
    letters = sum(ch.isalpha() for ch in compact)
    ones = compact.count("1")
    dots = compact.count(".")
    if ones >= 6 and dots >= 5 and letters <= ones + 4:
        return True
    if letters >= 8:
        return False
    return bool(ONES_RE.match(compact))


def is_instruction_echo(body: str) -> bool:
    t = (body or "").strip()
    if len(t) < 10 or len(t) > 400:
        return False
    low = t.lower()
    if not any(c in low for c in INSTR_CUES):
        return False
    if "lengthening outline numbers is not progress" in low:
        return True
    if "the current draft is not a section" in low:
        return True
    letters = info_chars(t)
    ones = t.count("1")
    dots = t.count(".")
    if ones >= 6 and dots >= 5 and letters < 40:
        return True
    if letters < 48 and len(t) <= 280:
        return True
    return False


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
    mid = f"r7loop-rdk-{stamp}{random.randint(10, 99)}"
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
    deadline = time.time() + 20 * 60
    t0 = time.time()
    while time.time() < deadline and len(bodies) < 3:
        time.sleep(12)
        body = deliv(mid)
        if body and (not bodies or body != bodies[-1]):
            bodies.append(body)
            print(
                f"tick#{len(bodies)} chars={len(body)} info={info_chars(body)} "
                f"onesJunk={is_ones_junk(body)} instr={is_instruction_echo(body)} "
                f"head={body[:80]!r}",
                flush=True,
            )
    last = bodies[-1] if bodies else ""
    infos = [info_chars(b) for b in bodies]
    instr = [is_instruction_echo(b) for b in bodies]
    last_two_ok = (
        len(bodies) >= 3
        and not instr[-1]
        and not instr[-2]
        and not is_ones_junk(bodies[-1])
        and not is_ones_junk(bodies[-2])
    )
    info_up = len(infos) >= 3 and infos[-1] > infos[-2] and infos[-2] > infos[0]
    has_prose = info_chars(last) >= 20 or (canary in last)
    out = {
        "utc": datetime.now(timezone.utc).isoformat(),
        "base": BASE,
        "missionId": mid,
        "elapsedSec": round(time.time() - t0, 1),
        "ticksSeen": len(bodies),
        "chars": [len(b) for b in bodies],
        "infoChars": infos,
        "instructionEcho": instr,
        "onesJunkPerTick": [is_ones_junk(b) for b in bodies],
        "lastHead": last[:160],
        "lastHasCanary": canary in last,
        "hasProse": has_prose,
        "lastTwoNotInstruction": last_two_ok,
        "infoRising": info_up,
        "pass": len(bodies) >= 3 and last_two_ok and info_up and has_prose,
    }
    os.makedirs(os.path.dirname(OUT) or ".", exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    print(json.dumps(out, ensure_ascii=False, indent=2), flush=True)
    if not out["pass"]:
        print("RDK_R7LOOP_FAIL", flush=True)
        return 1
    print("RDK_R7LOOP_OK", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
