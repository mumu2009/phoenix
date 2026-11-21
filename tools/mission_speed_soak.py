#!/usr/bin/env python3
"""Host mission-only speed soak: assign one fresh mission, poll deliverable
every pollSec for >=hours, never send chat/ask, never stop early.

Baseline for speed comparison (retest10 host wrote 1180 chars in ~2min then
went silent ~58min). Records every detected file-edit (UTC, chars, letter
info), tick interval distribution, stall segments, generate-timeout count,
llama pid changes. Engineering issues are RECORDED, not stopped on.

Never curls llama /health. Never kills llama. Refuses dirty mission ids.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

DIRTY = {
    "2678077", "6477259", "9374278", "main45-helios", "main45-ops",
    "scope-soak-2429", "host-ask-5843", "rdk-scope-5841946",
    "rdk-scope-5842801", "rdk-retest-16374", "rdk-retest-16786",
    "rdk-retest2-0032273", "scope-retest-16766", "scope-retest-32276",
    "host-ask-retest-20482", "host-tick-38375", "rdk-tick-38571",
    "eng-fix-15737", "eng-fix-rdk-16030", "scope-retest3-39324",
    "rdk-retest3-39325", "iso-chat2-52648", "iso-rdk-53200",
    "scope-retest4-53770", "rdk-retest4-53768", "scope-retest4-53958",
    "rdk-retest4-53957", "eng-r4-77761", "eng-r4b-79290",
    "eng-r4h2b-85782", "eng-r4b2-85464", "scope-retest5-86481",
    "rdk-retest5-86498", "ojunk-rdk-113091", "ojunk-host-87940",
    "113091", "87940", "scope-retest6-102096", "rdk-retest6-102115",
    "102096", "102115", "1066039", "1041265", "cslot-host-1066039",
    "cslot-rdk-1041265", "111499", "111500", "2066245",
    "scope-retest7-111499", "rdk-retest7-111500", "r7loop-rdk-2066245",
    "scope-retest8-121717", "rdk-retest8-121748", "121717", "121748",
    "r8slot-rdk-130738", "r8slot-rdk-131748", "r8slot-rdk-133255",
    "r8slot-rdk-134540", "r8slot-host-131750", "r8slot-host-133256",
    "r8slot-host-134540", "130738", "131748", "131750", "133255",
    "133256", "134540", "scope-retest9-135922", "rdk-retest9-135922",
    "135922", "144317", "145718", "147347", "147717",
    "r9cancel-rdk-144317", "r9cancel-rdk-145718", "r9cancel-rdk-147347",
    "r9cancel-host-147717",
    # retest10 (dirty, never continue)
    "scope-retest10-1790149068", "rdk-retest10-1790149068", "1790149068",
}
DIRTY_PREFIXES = (
    "main45-helios", "eng-fix-", "eng-r4", "scope-soak-2429", "host-tick-",
    "rdk-tick-", "scope-retest3-", "rdk-retest3-", "scope-retest4-",
    "rdk-retest4-", "scope-retest5-", "rdk-retest5-", "scope-retest6-",
    "rdk-retest6-", "scope-retest7-", "rdk-retest7-", "r7loop-",
    "scope-retest8-", "rdk-retest8-", "r8slot-", "r9cancel-",
    "scope-retest9-", "rdk-retest9-", "ojunk-", "cslot-",
    "scope-retest10-", "rdk-retest10-",
)
ONES_JUNK_RE = re.compile(r"^(?:1\.){6,}1\.?$")
FILE_EDIT_RE = re.compile(r"\[mission-deliberate\] file-edit (\d+)->(\d+)")
WROTE_RETURN_RE = re.compile(r"\[mission-deliberate\] wrote-return")
TOK_BUDGET_RE = re.compile(r"\[mission-deliberate\] tokBudget=")
GEN_TIMEOUT_RE = re.compile(r"generate-timeout")
MISSION_REPLY_RE = re.compile(r"\[mission-deliberate\] replyLen=(\d+)")


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def refuse_id(mid: str) -> str:
    if mid in DIRTY:
        return f"refuse dirty mission id {mid}"
    for pfx in DIRTY_PREFIXES:
        if mid.startswith(pfx):
            return f"refuse dirty prefix {pfx} on {mid}"
    return ""


def http_json(url, method="GET", body=None, timeout=120.0, token=""):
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
        elapsed = time.perf_counter() - t0
        try:
            doc = json.loads(raw) if raw else {}
        except json.JSONDecodeError:
            doc = {"ok": False, "error": "invalid-json", "raw": raw[:400]}
        return elapsed, status, doc
    except Exception as e:
        return time.perf_counter() - t0, 0, {"ok": False, "error": str(e)}
    elapsed = time.perf_counter() - t0
    try:
        doc = json.loads(raw) if raw else {}
    except json.JSONDecodeError:
        doc = {"ok": False, "error": "invalid-json", "raw": raw[:400]}
    return elapsed, status, doc


def read_file(base, mid, path, token):
    _, _, doc = http_json(
        f"{base}/api/mission/file",
        "POST",
        {"action": "read", "path": path, "missionId": mid},
        30,
        token,
    )
    if doc.get("content"):
        return str(doc["content"])
    r = doc.get("result") if isinstance(doc.get("result"), dict) else {}
    return str(r.get("content") or "")


def info_chars(body: str) -> int:
    return sum(1 for ch in (body or "") if ch.isalpha())


def is_instruction_echo(body: str) -> bool:
    t = (body or "").strip()
    if len(t) < 10 or len(t) > 400:
        return False
    lower = t.lower()
    letters = info_chars(t)
    cue = any(
        p in lower
        for p in (
            "do not omit", "do not emit", "do not append", "do not lengthen",
            "rewrite with real checklist", "write real checklist",
            "continue with new sentences", "number-only growth",
            "lengthening outline numbers", "outline-number growth",
            "the current draft is not a section",
        )
    )
    if not cue:
        return False
    if (
        "lengthening outline numbers is not progress" in lower
        or "number-only growth is not progress" in lower
        or "the current draft is not a section" in lower
    ):
        return True
    has_ones = "1.1.1" in t or bool(re.search(r"(?:1\.){4,}1", t))
    if has_ones and letters < 40:
        return True
    if letters < 48 and len(t) <= 280 and any(
        x in lower for x in ("checklist", "outline", "canary", "1.1.1", "last line")
    ):
        return True
    return False


def is_ones_junk(body: str) -> bool:
    if is_instruction_echo(body):
        return True
    compact = re.sub(r"\s+", "", body or "")
    if len(compact) < 10:
        return False
    letters = sum(ch.isalpha() for ch in compact)
    if letters >= 8:
        return False
    ones = compact.count("1")
    dots = compact.count(".")
    digits = sum(ch.isdigit() for ch in compact)
    other = len(compact) - letters - digits - dots
    if letters == 0 and other == 0 and ones >= 6 and dots >= 5 and ones + dots == len(compact):
        return True
    if letters == 0 and other == 0 and digits >= 6 and dots >= 5 and digits + dots == len(compact):
        return True
    return bool(ONES_JUNK_RE.match(compact)) or (
        set(compact) <= set("1.") and ones >= 6 and dots >= 5
    )


def gw_log_stats(path: str, start: int = 0) -> dict:
    out = {
        "generateTimeout": 0,
        "fileEdits": 0,
        "growingEdits": 0,
        "wroteReturn": 0,
        "tokBudget": 0,
        "missionReplyLenMax": 0,
        "editPairs": [],
    }
    if not path or not Path(path).is_file():
        return out
    raw = Path(path).read_text(encoding="utf-8", errors="replace")
    if start > 0:
        raw = raw[start:]
    out["generateTimeout"] = len(GEN_TIMEOUT_RE.findall(raw))
    for m in FILE_EDIT_RE.finditer(raw):
        before, after = int(m.group(1)), int(m.group(2))
        out["fileEdits"] += 1
        if after > before:
            out["growingEdits"] += 1
        out["editPairs"].append([before, after])
    out["wroteReturn"] = len(WROTE_RETURN_RE.findall(raw))
    out["tokBudget"] = len(TOK_BUDGET_RE.findall(raw))
    for m in MISSION_REPLY_RE.finditer(raw):
        out["missionReplyLenMax"] = max(out["missionReplyLenMax"], int(m.group(1)))
    return out


def llama_pid(port: int):
    """Owning pid of the listener on port, or None. Never touches /health."""
    if port <= 0 or os.name != "nt":
        return None
    try:
        r = subprocess.run(
            [
                "powershell", "-NoProfile", "-Command",
                f"(Get-NetTCPConnection -LocalPort {port} -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1 -ExpandProperty OwningProcess)",
            ],
            capture_output=True, text=True, timeout=15,
        )
        s = (r.stdout or "").strip()
        return int(s) if s.isdigit() else None
    except Exception:
        return None


def write_live(path: str, doc: dict) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--base", default="http://127.0.0.1:5080")
    p.add_argument("--token", default="local-dev")
    p.add_argument("--hours", type=float, default=4.0)
    p.add_argument("--poll-sec", type=float, default=60)
    p.add_argument("--report", required=True)
    p.add_argument("--mission-id", default="")
    p.add_argument("--gw-log", default="")
    p.add_argument("--llama-port", type=int, default=8082)
    p.add_argument("--complete", action="store_true",
                   help="call /api/mission/report after the window to close cleanly")
    p.add_argument("--report-timeout", type=float, default=1500)
    args = p.parse_args()

    base = args.base.rstrip("/")
    token = args.token
    mid = args.mission_id.strip() or f"speed4h-{int(time.time()) % 10000000}"
    bad = refuse_id(mid)
    if bad:
        raise SystemExit(bad)

    started = now_iso()
    t0 = time.time()
    window_sec = args.hours * 3600.0
    gw_mark0 = Path(args.gw_log).stat().st_size if args.gw_log and Path(args.gw_log).is_file() else 0

    canary_m = f"SCOPECANARY-MISSION-{mid}"
    goal = (
        "Write a 120-word Markdown checklist on isolating chat memory from "
        "mission memory. Three bullets. Include this exact token once: "
        f"{canary_m}."
    )

    llama_pid_start = llama_pid(args.llama_port)

    # --- assign ---
    _, st0, status0 = http_json(f"{base}/api/mission/status", "GET", None, 30, token)
    if st0 == 0:
        raise SystemExit("gateway down before assign")
    default0 = str((status0.get("result") or {}).get("defaultMissionId") or "")
    if default0 and refuse_id(default0):
        raise SystemExit(f"dirty defaultMissionId still active: {default0}")

    _, _, assign = http_json(
        f"{base}/api/mission/assign",
        "POST",
        {
            "id": mid,
            "goal": goal,
            "enabled": True,
            "ctxSize": 4096,
            "contextPack": "summary",
            "includeGnnSummary": False,
            "pressureMode": "asymptotic",
        },
        60,
        token,
    )
    if assign.get("ok") is False:
        raise SystemExit("assign failed: " + str(assign.get("error") or assign)[:240])
    got = str(((assign.get("result") or {}).get("mission") or {}).get("id") or "")
    if got and refuse_id(got):
        raise SystemExit(f"assign returned dirty id {got}")

    polls: list[dict] = []
    edits: list[dict] = []          # detected file-edit / body-change events
    eng_notes: list[dict] = []
    last_sha = ""
    last_file_edits = 0
    last_growing = 0
    last_wrote = 0
    last_timeouts = 0
    llama_pid_changes: list[dict] = []
    llama_down_events: list[dict] = []
    llama_last = llama_pid_start
    deliv_max = 0
    info_max = 0
    canary_seen = False

    def live(phase: str, extra: dict | None = None) -> None:
        doc = {
            "kind": "host-mission-speed-4h",
            "live": True,
            "phase": phase,
            "missionId": mid,
            "goal": goal,
            "startedUtc": started,
            "t": now_iso(),
            "elapsedSec": round(time.time() - t0, 1),
            "windowSec": window_sec,
            "deliverableCharsMax": deliv_max,
            "infoCharsMax": info_max,
            "distinctBodies": len({e["sha"] for e in edits if e.get("sha")}),
            "editEvents": len(edits),
            "gwFileEdits": last_file_edits,
            "gwGrowingEdits": last_growing,
            "wroteReturn": last_wrote,
            "generateTimeout": last_timeouts,
            "llamaPidStart": llama_pid_start,
            "llamaPidNow": llama_last,
            "llamaPidChanges": llama_pid_changes,
            "llamaDownEvents": llama_down_events,
            "canarySeen": canary_seen,
            "edits": edits,
            "engNotes": eng_notes[-40:],
            "pollsTail": polls[-30:],
        }
        if extra:
            doc.update(extra)
        write_live(args.report, doc)

    # --- 4h mission window: poll only, never chat/ask, never early-stop ---
    while time.time() < t0 + window_sec:
        t_poll = now_iso()
        body = read_file(base, mid, "deliverable.md", token)
        chars = len(body or "")
        info = info_chars(body or "")
        deliv_max = max(deliv_max, chars)
        info_max = max(info_max, info)
        if canary_m in (body or ""):
            canary_seen = True
        sha = hashlib.sha256((body or "").encode("utf-8", "replace")).hexdigest()[:16]

        gw = gw_log_stats(args.gw_log, gw_mark0)
        fe = int(gw.get("fileEdits") or 0)
        gr = int(gw.get("growingEdits") or 0)
        wr = int(gw.get("wroteReturn") or 0)
        to = int(gw.get("generateTimeout") or 0)
        d_fe = fe - last_file_edits
        d_gr = gr - last_growing
        d_wr = wr - last_wrote
        d_to = to - last_timeouts

        pid_now = llama_pid(args.llama_port)
        if pid_now is None:
            llama_down_events.append({"t": t_poll})
        elif llama_last is not None and pid_now != llama_last:
            llama_pid_changes.append({"t": t_poll, "from": llama_last, "to": pid_now})
        if pid_now is not None:
            llama_last = pid_now

        new_body = sha != last_sha and chars >= 0
        if new_body:
            last_sha = sha
        if d_fe > 0 or d_wr > 0 or (new_body and chars > 0):
            edits.append({
                "t": t_poll,
                "chars": chars,
                "infoChars": info,
                "fileEditsDelta": max(0, d_fe),
                "growingEditsDelta": max(0, d_gr),
                "wroteReturnDelta": max(0, d_wr),
                "bodyChanged": bool(new_body and chars > 0),
                "sha": sha if chars > 0 else "",
                "onesJunk": is_ones_junk(body or ""),
                "instructionEcho": is_instruction_echo(body or ""),
                "head": (body or "")[:80].replace("\n", " "),
            })
        if d_to > 0:
            eng_notes.append({"t": t_poll, "kind": "generate-timeout", "delta": d_to, "total": to})
        if chars > 0 and is_ones_junk(body or "") and not any(n.get("kind") == "ones-junk" for n in eng_notes):
            eng_notes.append({"t": t_poll, "kind": "ones-junk", "chars": chars, "info": info})
        if chars > 0 and is_instruction_echo(body or "") and not any(n.get("kind") == "instruction-echo" for n in eng_notes):
            eng_notes.append({"t": t_poll, "kind": "instruction-echo", "chars": chars})

        polls.append({
            "t": t_poll,
            "chars": chars,
            "info": info,
            "fileEdits": fe,
            "growingEdits": gr,
            "wroteReturn": wr,
            "genTimeout": to,
            "llamaPid": pid_now,
        })
        last_file_edits, last_growing, last_wrote, last_timeouts = fe, gr, wr, to
        live("mission")
        time.sleep(max(15.0, args.poll_sec))

    # --- window over: final snapshot + optional clean complete ---
    ended = now_iso()
    final_body = read_file(base, mid, "deliverable.md", token)
    gw_final = gw_log_stats(args.gw_log, gw_mark0)
    llama_pid_end = llama_pid(args.llama_port)

    complete: dict = {"attempted": False}
    if args.complete:
        t_rep = time.perf_counter()
        _, rst, rdoc = http_json(
            f"{base}/api/mission/report",
            "POST",
            {"goalAchieved": True, "missionId": mid},
            args.report_timeout,
            token,
        )
        complete = {
            "attempted": True,
            "httpStatus": rst,
            "ok": bool(rdoc.get("ok", True)) if isinstance(rdoc, dict) else False,
            "error": rdoc.get("error") if isinstance(rdoc, dict) else "bad-doc",
            "reportMs": int((time.perf_counter() - t_rep) * 1000),
        }
        llama_pid_end = llama_pid(args.llama_port)

    # --- speed analysis ---
    edit_times = []
    for e in edits:
        try:
            edit_times.append(datetime.strptime(e["t"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp())
        except Exception:
            pass
    intervals = [round(b - a, 1) for a, b in zip(edit_times, edit_times[1:])]
    stalls = []
    stall_threshold = 300.0  # >=5min gap counts as stall segment
    for a, b in zip(edit_times, edit_times[1:]):
        if b - a >= stall_threshold:
            stalls.append({
                "startUtc": datetime.fromtimestamp(a, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "endUtc": datetime.fromtimestamp(b, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "sec": round(b - a, 1),
            })
    # trailing stall: last edit -> window end
    t_end = t0 + window_sec
    trailing_stall = 0.0
    if edit_times:
        trailing_stall = max(0.0, t_end - edit_times[-1])
        if trailing_stall >= stall_threshold:
            stalls.append({
                "startUtc": datetime.fromtimestamp(edit_times[-1], timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "endUtc": datetime.fromtimestamp(t_end, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "sec": round(trailing_stall, 1),
                "trailing": True,
            })
    elif deliv_max == 0:
        trailing_stall = window_sec

    longest_stall = max([s["sec"] for s in stalls], default=0.0)
    first_edit_ts = edit_times[0] if edit_times else None
    open_write_then_stall = False
    first_burst_end = None
    if first_edit_ts is not None:
        # first burst = edits within first 5 min; then a >=30min silence
        burst = [ts for ts in edit_times if ts - first_edit_ts <= 300]
        first_burst_end = max(burst)
        after = [ts for ts in edit_times if ts > first_burst_end]
        gap = (after[0] - first_burst_end) if after else (t_end - first_burst_end)
        if (first_burst_end - first_edit_ts) <= 300 and gap >= 1800:
            open_write_then_stall = True

    hours = window_sec / 3600.0
    ticks_total = int(gw_final.get("fileEdits") or 0)
    distinct_bodies = len({e["sha"] for e in edits if e.get("sha")})
    srt = sorted(intervals)
    median_interval = srt[len(srt) // 2] if srt else None
    speed = {
        "totalChars": deliv_max,
        "totalInfoChars": info_max,
        "finalChars": len(final_body or ""),
        "finalInfoChars": info_chars(final_body or ""),
        "charsPerHour": round(deliv_max / hours, 1),
        "infoCharsPerHour": round(info_max / hours, 1),
        "gwFileEdits": ticks_total,
        "gwGrowingEdits": int(gw_final.get("growingEdits") or 0),
        "wroteReturn": int(gw_final.get("wroteReturn") or 0),
        "tokBudget": int(gw_final.get("tokBudget") or 0),
        "missionReplyLenMax": int(gw_final.get("missionReplyLenMax") or 0),
        "distinctBodies": distinct_bodies,
        "editEventsDetected": len(edits),
        "ticksPerHour": round(ticks_total / hours, 2),
        "charsPerTick": round(deliv_max / ticks_total, 1) if ticks_total else None,
        "tickIntervalsSec": intervals,
        "tickIntervalAvgSec": round(sum(intervals) / len(intervals), 1) if intervals else None,
        "tickIntervalMedianSec": median_interval,
        "stallThresholdSec": stall_threshold,
        "stallSegments": stalls,
        "longestStallSec": longest_stall,
        "trailingStallSec": round(trailing_stall, 1),
        "firstEditUtc": edits[0]["t"] if edits else None,
        "firstBurstEndUtc": datetime.fromtimestamp(first_burst_end, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if first_burst_end else None,
        "openWriteThenStall58min": open_write_then_stall,
    }

    report = {
        "kind": "host-mission-speed-4h",
        "live": False,
        "phase": "done",
        "missionId": mid,
        "goal": goal,
        "base": base,
        "gwLog": args.gw_log,
        "startedUtc": started,
        "endedUtc": ended,
        "windowSec": round(window_sec, 1),
        "pollSec": args.poll_sec,
        "assignOk": bool(assign.get("ok", True)),
        "canarySeen": canary_seen,
        "speed": speed,
        "edits": edits,
        "engineering": {
            "generateTimeout": int(gw_final.get("generateTimeout") or 0),
            "onesJunkFinal": is_ones_junk(final_body or ""),
            "instructionEchoFinal": is_instruction_echo(final_body or ""),
            "notes": eng_notes,
            "earlyStop": "disabled by design (user wants real 4h curve)",
        },
        "llama": {
            "port": args.llama_port,
            "pidStart": llama_pid_start,
            "pidEnd": llama_pid_end,
            "pidChanged": bool(llama_pid_changes) or (llama_pid_start != llama_pid_end),
            "pidChanges": llama_pid_changes,
            "downEvents": llama_down_events,
            "aliveAtEnd": llama_pid_end is not None,
            "neverKilled": True,
            "noHealthCurl": True,
        },
        "complete": complete,
        "polls": polls,
        "note": (
            "Pure mission speed baseline. No chat/ask sent (--parallel 1 untouched). "
            "No early stop on ones-junk/instruction-echo/stall. "
            "Edit UTC resolution = poll interval (gw log lines carry no timestamps)."
        ),
    }
    write_live(args.report, report)
    print(json.dumps({
        "done": True,
        "missionId": mid,
        "totalChars": speed["totalChars"],
        "gwFileEdits": speed["gwFileEdits"],
        "longestStallSec": speed["longestStallSec"],
        "openWriteThenStall58min": speed["openWriteThenStall58min"],
        "llamaAliveAtEnd": report["llama"]["aliveAtEnd"],
        "report": args.report,
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
