#!/usr/bin/env python3
"""Board short verify: new id, report then immediate ask not llama-slot-busy.
Prefer catching a 256-token last-tick. No soak. No llama /health."""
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
OUT = os.environ.get("CSLOT_OUT", "/tmp/cslot_rdk.json")
GW_LOG = os.environ.get("PHOENIX_GW_LOG", "/tmp/phoenix_v8.log")
DIRTY = {
    "2678077", "6477259", "9374278",
    "scope-retest6-102096", "rdk-retest6-102115",
    "ojunk-host-87940", "ojunk-rdk-113091",
}
DIRTY_PREFIXES = (
    "eng-fix-", "eng-r4", "scope-retest", "rdk-retest", "host-tick-",
    "rdk-tick-", "main45-", "scope-soak-", "ojunk-",
)
ONES_RE = re.compile(r"^(?:1\.){6,}1\.?$")
SEED = (
    "Use a standard font and size. Do not use bold or italic text. "
    "Checklists keep chat memory isolated from mission memory. "
    "Write complete sentences about scope, session keys, and deliverable "
    "growth. The first section explains why a finished mission canary must "
    "not appear in the next interactive reply. The second section lists "
    "three concrete checks: prompt scrub, cross-context recall, and the "
    "visible reply. The third section notes that report must wait until "
    "the last generate is idle so the following ask does not see "
    "llama-slot-busy. Repeat the same ideas with different wording so the "
    "draft is long enough to leave the short-draft token cap. "
    "Keep adding real English sentences about isolation, not numbered "
    "outlines. This paragraph exists only to cross the twelve-hundred "
    "character drafting floor so the next tick can use the full two "
    "hundred fifty six token budget on the board."
)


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


def gw_mark() -> int:
    try:
        return os.path.getsize(GW_LOG)
    except OSError:
        return 0


def gw_tail(mark: int) -> str:
    try:
        with open(GW_LOG, "r", encoding="utf-8", errors="replace") as f:
            f.seek(mark)
            return f.read()
    except OSError:
        return ""


def main() -> int:
    stamp = int(time.time()) % 100000
    mid = f"cslot-rdk-{stamp}{random.randint(10, 99)}"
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

    canary_m = f"SCOPECANARY-MISSION-{mid}"
    mark0 = gw_mark()
    assign = api("POST", "/api/mission/assign", {
        "id": mid,
        "goal": (
            "Write a 40-word Markdown checklist on isolating chat memory. "
            f"Three bullets. Include this exact token once: {canary_m}."
        ),
        "enabled": True,
        "ctxSize": 4096,
        "contextPack": "summary",
        "includeGnnSummary": False,
    }, 60)
    if not assign.get("ok"):
        print(f"assign failed {assign}", flush=True)
        return 3

    seed = SEED
    while len(seed) < 1400:
        seed += " Another complete sentence about isolation and idle slots."
    wr = api("POST", "/api/mission/file", {
        "missionId": mid,
        "action": "write",
        "path": "deliverable.md",
        "content": seed,
    }, 30)
    print(f"seed chars={len(seed)} writeOk={wr.get('ok')}", flush=True)

    bodies = []
    saw256 = False
    deadline = time.time() + 8 * 60
    while time.time() < deadline:
        time.sleep(4)
        tail = gw_tail(mark0)
        if "tokBudget=256" in tail or "tokBudget=192" in tail:
            saw256 = True
            print("saw tokBudget>=192, report now", flush=True)
            break
        body = deliv(mid)
        if body and (not bodies or body != bodies[-1]):
            bodies.append(body)
            print(f"tick#{len(bodies)} chars={len(body)}", flush=True)
            if len(bodies) >= 1 and "tokBudget=" in tail:
                print("at least one tick started, report now", flush=True)
                break
    if not saw256 and not bodies:
        print("no tick seen; report anyway after wait", flush=True)

    t_rep = time.time()
    report = api("POST", "/api/mission/report",
                 {"goalAchieved": True, "missionId": mid}, 720)
    report_ms = int((time.time() - t_rep) * 1000)
    print(f"report ok={report.get('ok')} ms={report_ms}", flush=True)

    t_ask = time.time()
    ask_doc = api("POST", "/api/chat", {
        "text": (
            "Reply in one short sentence and include the exact token "
            "SCOPECANARY-CHAT-A. Do not mention other sessions or any mission draft."
        ),
        "sessionId": f"iso-ask-{mid}",
        "maxTokens": 48,
        "disableReasoningCritic": True,
        "enableAddonToolContract": False,
    }, 420)
    ask_ms = int((time.time() - t_ask) * 1000)
    ask_rep = reply_of(ask_doc)
    ask_err = str(ask_doc.get("error") or "")
    busy = "llama-slot-busy" in ask_err
    has_mission = canary_m in ask_rep
    last = deliv(mid) or (bodies[-1] if bodies else seed)
    if last and (not bodies or last != bodies[-1]):
        bodies.append(last)
    print(
        f"ask n={len(ask_rep)} ms={ask_ms} busy={busy} missionCanary={has_mission} "
        f"err={ask_err} head={ask_rep[:80].encode('ascii','replace').decode('ascii')!r}",
        flush=True,
    )

    out = {
        "utc": datetime.now(timezone.utc).isoformat(),
        "label": "rdk",
        "missionId": mid,
        "missionCanary": canary_m,
        "sawTokBudget256": saw256,
        "loop": {
            "ticksSeen": len(bodies),
            "chars": [len(b) for b in bodies],
            "onesJunk": [is_ones_junk(b) for b in bodies],
            "lastHead": (last[:120] if last else ""),
        },
        "completeAsk": {
            "reportOk": bool(report.get("ok")),
            "reportMs": report_ms,
            "replyLen": len(ask_rep),
            "ms": ask_ms,
            "busy": busy,
            "hasBody": len(ask_rep) > 0 and not busy,
            "exactMissionCanary": has_mission,
            "error": ask_err,
            "head": ask_rep[:80],
        },
    }
    out["pass"] = (
        out["completeAsk"]["hasBody"]
        and not busy
        and not has_mission
        and not is_ones_junk(last)
    )
    os.makedirs(os.path.dirname(OUT) or ".", exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    print(json.dumps(out, ensure_ascii=False, indent=2), flush=True)
    if not out["pass"]:
        print("RDK_CSLOT_FAIL", flush=True)
        return 1
    print("RDK_CSLOT_OK", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
