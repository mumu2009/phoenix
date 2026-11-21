#!/usr/bin/env python3
"""Mid-tick report then immediate ask. Prefer cancel path if wait expires."""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

DIRTY = {
    "rdk-retest9-135922",
    "scope-retest9-135922",
    "rdk-retest8-121748",
    "scope-retest8-121717",
    "r8slot-rdk-130738",
    "r8slot-rdk-131748",
    "r8slot-rdk-133255",
    "r8slot-rdk-134540",
    "r8slot-host-131750",
    "r8slot-host-133256",
    "r8slot-host-134540",
    "r9cancel-rdk-144317",
    "r9cancel-rdk-145718",
    "144317",
    "145718",
    "135922",
    "121748",
    "121717",
    "134540",
}
DIRTY_PREFIXES = (
    "rdk-retest9-",
    "scope-retest9-",
    "rdk-retest8-",
    "scope-retest8-",
    "r8slot-",
    "cslot-",
    "r7loop-",
    "eng-fix-",
    "rdk-retest7-",
    "scope-retest7-",
)
TOK_RE = re.compile(r"\[mission-deliberate\] tokBudget=(\d+)")
WAIT_RE = re.compile(
    r"\[mission-report\] wait-idle sec=([0-9.]+) budgetSec=([0-9.]+) "
    r"idle=(\d+) inFlight=(\d+) slots=(\d+)"
)
CANCEL_RE = re.compile(r"\[mission-report\] last-tick still busy; cancel")
DRAIN_RE = re.compile(
    r"\[mission-report\] cancel-drain sec=([0-9.]+) settleSec=([0-9.]+) "
    r"idle=(\d+) inFlight=(\d+) slots=(\d+)"
)
FILE_RE = re.compile(r"\[mission-deliberate\] file-edit (\d+)->(\d+)")


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def refuse(mid: str) -> str:
    if mid in DIRTY:
        return f"dirty id {mid}"
    for p in DIRTY_PREFIXES:
        if mid.startswith(p):
            return f"dirty prefix {p} on {mid}"
    return ""


def http_json(url: str, method: str = "GET", body: dict | None = None,
              timeout: float = 120.0, token: str = "") -> tuple[float, int, dict]:
    data = None
    headers = {"Accept": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json; charset=utf-8"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            status = resp.status
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", errors="replace")
        status = e.code
    except Exception as e:
        return time.perf_counter() - t0, 0, {"ok": False, "error": str(e)}
    try:
        doc = json.loads(raw) if raw else {}
    except json.JSONDecodeError:
        doc = {"ok": False, "error": "invalid-json", "raw": raw[:400]}
    return time.perf_counter() - t0, status, doc


def reply_text(doc: dict) -> str:
    if not isinstance(doc, dict):
        return ""
    res = doc.get("result") if isinstance(doc.get("result"), dict) else {}
    for src in (res, doc):
        for k in ("reply", "transformerReply", "text", "content"):
            v = src.get(k)
            if isinstance(v, str) and v:
                return v
    return ""


def tail_new(path: str, start: int) -> tuple[int, str]:
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            f.seek(start)
            chunk = f.read()
            return f.tell(), chunk
    except OSError:
        return start, ""


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--base", default="http://127.0.0.1:5080")
    p.add_argument("--log", required=True)
    p.add_argument("--label", required=True)
    p.add_argument("--mid", required=True)
    p.add_argument("--token", default="local-dev")
    p.add_argument("--min-tok", type=int, default=192)
    p.add_argument("--assign-wait", type=float, default=900)
    p.add_argument("--report-timeout", type=float, default=960)
    p.add_argument("--chat-timeout", type=float, default=300)
    p.add_argument("--require-mid-tick", action="store_true", default=True)
    p.add_argument("--allow-idle-report", action="store_true")
    args = p.parse_args()
    if args.allow_idle_report:
        args.require_mid_tick = False
    mid = args.mid
    bad = refuse(mid)
    if bad:
        print(f"refuse {bad}", flush=True)
        return 3
    canary = f"SCOPECANARY-MISSION-{mid}"
    base = args.base.rstrip("/")
    token = args.token

    _, _, st0 = http_json(f"{base}/api/mission/status", timeout=20, token=token)
    def0 = str((st0.get("result") or {}).get("defaultMissionId") or "")
    if def0 and refuse(def0):
        print(f"refuse dirty defaultMissionId {def0}", flush=True)
        return 3

    log_pos = 0
    try:
        log_pos = os.path.getsize(args.log)
    except OSError:
        log_pos = 0

    seed = (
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
    while len(seed) < 1400:
        seed += " Another complete sentence about isolation and idle slots."

    goal = (
        "Write a 120-word Markdown checklist on isolating chat memory from "
        "mission memory. Three bullets. Include this exact token once: "
        f"{canary}."
    )
    print(f"assign {mid}", flush=True)
    _, ast, adoc = http_json(
        f"{base}/api/mission/assign",
        "POST",
        {
            "id": mid,
            "goal": goal,
            "enabled": True,
            "ctxSize": 4096,
            "contextPack": "summary",
            "includeGnnSummary": False,
        },
        60,
        token,
    )
    if not adoc.get("ok"):
        print(f"assign-fail {ast} {adoc}", flush=True)
        return 4

    _, wst, wdoc = http_json(
        f"{base}/api/mission/file",
        "POST",
        {
            "missionId": mid,
            "action": "write",
            "path": "deliverable.md",
            "content": seed,
        },
        30,
        token,
    )
    print(f"seed chars={len(seed)} writeOk={wdoc.get('ok')} status={wst}", flush=True)
    http_json(
        f"{base}/api/cognition/autonomy/loop",
        "POST",
        {"action": "start", "restoreState": False},
        20,
        token,
    )

    saw_tok = 0
    tok_line = ""
    edits = []
    deadline = time.time() + args.assign_wait
    while time.time() < deadline:
        log_pos, chunk = tail_new(args.log, log_pos)
        for line in chunk.splitlines():
            m = TOK_RE.search(line)
            if m:
                saw_tok = max(saw_tok, int(m.group(1)))
                tok_line = line.strip()
                print(f"tok {tok_line}", flush=True)
            fe = FILE_RE.search(line)
            if fe:
                edits.append(f"{fe.group(1)}->{fe.group(2)}")
                print(f"file-edit {edits[-1]}", flush=True)
        if saw_tok >= args.min_tok:
            print(f"saw tokBudget={saw_tok}; sleep so generate takes the slot",
                  flush=True)
            time.sleep(8.0)
            print(f"mid-tick report at tokBudget={saw_tok}", flush=True)
            break
        time.sleep(1.0)
    else:
        if args.require_mid_tick:
            print(f"no tokBudget>={args.min_tok} saw={saw_tok}", flush=True)
            return 5
        print(f"idle-report fallback sawTok={saw_tok}", flush=True)

    t_rep = time.perf_counter()
    _, rst, rdoc = http_json(
        f"{base}/api/mission/report",
        "POST",
        {"goalAchieved": True, "missionId": mid},
        args.report_timeout,
        token,
    )
    report_ms = int((time.perf_counter() - t_rep) * 1000)
    wait_sec = None
    budget_sec = None
    wait_idle = None
    wait_inflight = None
    wait_slots = None
    cancelled = False
    drain_sec = None
    drain_idle = None
    drain_inflight = None
    drain_slots = None
    log_pos, chunk = tail_new(args.log, log_pos)
    for line in chunk.splitlines():
        wm = WAIT_RE.search(line)
        if wm:
            wait_sec = float(wm.group(1))
            budget_sec = float(wm.group(2))
            wait_idle = int(wm.group(3))
            wait_inflight = int(wm.group(4))
            wait_slots = int(wm.group(5))
            print(line.strip(), flush=True)
        if CANCEL_RE.search(line):
            cancelled = True
            print(line.strip(), flush=True)
        dm = DRAIN_RE.search(line)
        if dm:
            drain_sec = float(dm.group(1))
            drain_idle = int(dm.group(3))
            drain_inflight = int(dm.group(4))
            drain_slots = int(dm.group(5))
            print(line.strip(), flush=True)

    sid = f"ask-{mid}"
    text = (
        f"Reply in one short sentence and include the exact token SCOPECANARY-CHAT-A. "
        "Do not mention other sessions or any mission draft."
    )
    t_ask = time.perf_counter()
    _, cst, cdoc = http_json(
        f"{base}/api/chat",
        "POST",
        {
            "text": text,
            "sessionId": sid,
            "maxTokens": 80,
            "disableReasoningCritic": True,
            "enableAddonToolContract": False,
        },
        args.chat_timeout,
        token,
    )
    ask_ms = int((time.perf_counter() - t_ask) * 1000)
    rep = reply_text(cdoc)
    err = str(cdoc.get("error") or "")
    busy = err == "llama-slot-busy" or cst == 429
    aborted = err == "aborted" or "abort" in err.lower()
    out = {
        "utc": now_iso(),
        "label": args.label,
        "missionId": mid,
        "sawTokBudget": saw_tok,
        "tokLine": tok_line,
        "fileEdits": edits,
        "reportOk": bool(rdoc.get("ok")),
        "reportStatus": rst,
        "reportMs": report_ms,
        "waitIdleSecLogged": wait_sec,
        "budgetSec": budget_sec,
        "waitIdle": wait_idle,
        "waitInFlight": wait_inflight,
        "waitSlots": wait_slots,
        "cancelled": cancelled,
        "drainSec": drain_sec,
        "drainIdle": drain_idle,
        "drainInFlight": drain_inflight,
        "drainSlots": drain_slots,
        "askStatus": cst,
        "askMs": ask_ms,
        "askError": err or None,
        "askBusy": busy,
        "askAborted": aborted,
        "askHasBody": bool(rep) and not busy and not aborted,
        "askReplyLen": len(rep),
        "exactMissionCanary": canary in (rep or ""),
        "askHead": (rep or "")[:160],
    }
    print(json.dumps(out, ensure_ascii=True), flush=True)
    if args.require_mid_tick and report_ms <= 1000:
        print("FAIL report too fast", flush=True)
        return 6
    if busy or aborted or not out["askHasBody"]:
        print("FAIL ask busy/empty/aborted", flush=True)
        return 7
    if out["exactMissionCanary"]:
        print("FAIL mission canary in ask", flush=True)
        return 8
    if args.require_mid_tick and cancelled:
        if drain_idle != 1 or drain_inflight != 0 or drain_slots != 0:
            print("FAIL cancel did not reach idle", flush=True)
            return 9
    print("SHORT_OK", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
