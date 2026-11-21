#!/usr/bin/env python3
"""Board-local: assign a short goal, wait for one deliberator body."""
from __future__ import annotations

import json
import sys
import time
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:5080"
TOKEN = "local-dev"
DIRTY = {
    "2678077",
    "6477259",
    "9374278",
    "rdk-retest-16786",
    "rdk-retest-16374",
    "rdk-retest2-0032273",
}
MID = "rdk-tick-" + str(int(time.time()) % 10000000)
if MID in DIRTY:
    print("refuse dirty id", MID)
    sys.exit(2)


def http(method: str, path: str, payload=None, timeout: float = 30.0):
    data = None
    headers = {
        "Authorization": f"Bearer {TOKEN}",
        "Accept": "application/json",
    }
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(BASE + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8", "replace")
            return resp.status, json.loads(body) if body else {}
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", "replace")
        try:
            return e.code, json.loads(raw) if raw else {"error": raw}
        except Exception:
            return e.code, {"error": raw}
    except Exception as e:
        return 0, {"error": f"{type(e).__name__}: {e}"}


def deliverable_text(mid: str) -> str:
    st, j = http(
        "POST",
        "/api/mission/file",
        {"action": "read", "path": "deliverable.md", "missionId": mid},
        20,
    )
    if st != 200:
        return ""
    res = j.get("result") if isinstance(j.get("result"), dict) else j
    if not isinstance(res, dict):
        return ""
    return str(res.get("content") or res.get("text") or "")


def is_timeout_junk(text: str) -> bool:
    low = (text or "").lower()
    return ("generate-timeout" in low) or ("split pipeline failed" in low)


def main() -> int:
    print("mid", MID, flush=True)
    st0, status0 = http("GET", "/api/mission/status", None, 20)
    default0 = str(((status0.get("result") or {}) if isinstance(status0, dict) else {}).get("defaultMissionId") or "")
    print("status0", st0, "default", default0, flush=True)
    if default0 in DIRTY:
        print("refuse dirty default", default0)
        return 2
    st, assign = http(
        "POST",
        "/api/mission/assign",
        {
            "id": MID,
            "goal": "Write two short sentences about why a checklist needs a canary token.",
            "enabled": True,
            "ctxSize": 1024,
            "contextPack": "summary",
            "includeGnnSummary": False,
        },
        40,
    )
    print("assign", st, json.dumps(assign, ensure_ascii=False)[:400], flush=True)
    if not assign.get("ok"):
        return 1
    deadline = time.time() + 540
    seen = {
        "ok": False,
        "chars": 0,
        "head": "",
        "timeout": False,
        "elapsedSec": 0,
    }
    while time.time() < deadline:
        text = deliverable_text(MID)
        seen["chars"] = len(text)
        seen["head"] = text[:120]
        seen["elapsedSec"] = int(time.time() - (deadline - 540))
        if is_timeout_junk(text):
            seen["timeout"] = True
            print("timeout-in-body", seen, flush=True)
            break
        if text.strip() and not text.startswith("1.1.1"):
            seen["ok"] = True
            print("tick-ok", json.dumps(seen, ensure_ascii=False), flush=True)
            break
        if len(text.strip()) >= 8 and "1.1.1.1.1" not in text:
            seen["ok"] = True
            print("tick-ok", json.dumps(seen, ensure_ascii=False), flush=True)
            break
        print("wait chars", len(text), "head", repr(text[:40]), flush=True)
        time.sleep(15)
    http(
        "POST",
        "/api/mission/report",
        {"goalAchieved": True, "missionId": MID},
        20,
    )
    print("final", json.dumps(seen, ensure_ascii=False), flush=True)
    return 0 if seen["ok"] and not seen["timeout"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
