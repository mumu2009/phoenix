#!/usr/bin/env python3
"""Isolation soak: 1h mission + complete + immediate ask + 1h multi-session ask.

Never hits llama /health. New mission ids only. Retest of FAIL_ENGINEERING.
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
    "2678077",
    "6477259",
    "9374278",
    "main45-helios",
    "main45-ops",
    "scope-soak-2429",
    "host-ask-5843",
    "rdk-scope-5841946",
    "rdk-scope-5842801",
    "rdk-retest-16374",
    "rdk-retest-16786",
    "rdk-retest2-0032273",
    "scope-retest-16766",
    "scope-retest-32276",
    "host-ask-retest-20482",
    "host-tick-38375",
    "rdk-tick-38571",
    "eng-fix-15737",
    "eng-fix-rdk-16030",
    "scope-retest3-39324",
    "rdk-retest3-39325",
    "iso-chat2-52648",
    "iso-rdk-53200",
    "scope-retest4-53770",
    "rdk-retest4-53768",
    "scope-retest4-53958",
    "rdk-retest4-53957",
    "eng-r4-77761",
    "eng-r4b-79290",
    "eng-r4h2b-85782",
    "eng-r4b2-85464",
    "scope-retest5-86481",
    "rdk-retest5-86498",
    "ojunk-rdk-113091",
    "ojunk-host-87940",
    "113091",
    "87940",
    "scope-retest6-102096",
    "rdk-retest6-102115",
    "102096",
    "102115",
    "1066039",
    "1041265",
    "cslot-host-1066039",
    "cslot-rdk-1041265",
    "111499",
    "111500",
    "2066245",
    "scope-retest7-111499",
    "rdk-retest7-111500",
    "r7loop-rdk-2066245",
    "scope-retest8-121717",
    "rdk-retest8-121748",
    "121717",
    "121748",
    "r8slot-rdk-130738",
    "r8slot-rdk-131748",
    "r8slot-rdk-133255",
    "r8slot-rdk-134540",
    "r8slot-host-131750",
    "r8slot-host-133256",
    "r8slot-host-134540",
    "130738",
    "131748",
    "131750",
    "133255",
    "133256",
    "134540",
    "scope-retest9-135922",
    "rdk-retest9-135922",
    "135922",
    "144317",
    "145718",
    "147347",
    "147717",
    "r9cancel-rdk-144317",
    "r9cancel-rdk-145718",
    "r9cancel-rdk-147347",
    "r9cancel-host-147717",
}
DIRTY_PREFIXES = (
    "main45-helios",
    "eng-fix-",
    "eng-r4",
    "scope-soak-2429",
    "host-tick-",
    "rdk-tick-",
    "scope-retest3-",
    "rdk-retest3-",
    "scope-retest4-",
    "rdk-retest4-",
    "scope-retest5-",
    "rdk-retest5-",
    "scope-retest6-",
    "rdk-retest6-",
    "scope-retest7-",
    "rdk-retest7-",
    "r7loop-",
    "scope-retest8-",
    "rdk-retest8-",
    "r8slot-",
    "r9cancel-",
    "scope-retest9-",
    "rdk-retest9-",
    "ojunk-",
    "cslot-",
)
ONES_JUNK_RE = re.compile(r"^(?:1\.){6,}1\.?$")
CHAT_HTTP_RE = re.compile(r"POST /api/chat -> (\d+)")
CHAT_REPLY_RE = re.compile(r"\[chat\] \S+\(split\) ok=(\d+) replyLen=(\d+)")
CHAT_SESSION_RE = re.compile(r"/api/chat [^,\n]*, sessionId=(\S+)")
MISSION_REPLY_RE = re.compile(r"\[mission-deliberate\] replyLen=(\d+)")
FILE_EDIT_RE = re.compile(r"\[mission-deliberate\] file-edit (\d+)->(\d+)")
WROTE_RETURN_RE = re.compile(r"\[mission-deliberate\] wrote-return")
TOK_BUDGET_RE = re.compile(r"\[mission-deliberate\] tokBudget=")
GEN_TIMEOUT_RE = re.compile(r"generate-timeout")
WAIT_IDLE_RE = re.compile(
    r"\[mission-report\] wait-idle sec=([0-9.]+) budgetSec=([0-9.]+) "
    r"idle=(\d+) inFlight=(\d+) slots=(\d+)"
)
CANCEL_BUSY_RE = re.compile(
    r"\[mission-report\] last-tick still busy; cancel drain\+FIN /phx/cancel"
)
CANCEL_DRAIN_RE = re.compile(
    r"\[mission-report\] cancel-drain sec=([0-9.]+) settleSec=([0-9.]+) "
    r"idle=(\d+) inFlight=(\d+) slots=(\d+)"
)
STALL_HINTS = (
    "mars station",
    "no poetry",
    "no fiction",
    "helios",
    "厂房",
    "space station",
)


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def refuse_id(mid: str) -> str:
    if mid in DIRTY:
        return f"refuse dirty mission id {mid}"
    for pfx in DIRTY_PREFIXES:
        if mid.startswith(pfx):
            return f"refuse dirty prefix {pfx} on {mid}"
    return ""


def http_json(url: str, method: str = "GET", body: dict | None = None, timeout: float = 120.0, token: str = ""):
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


def reply_of(doc: dict) -> str:
    if not isinstance(doc, dict):
        return ""
    r = doc.get("result") if isinstance(doc.get("result"), dict) else {}
    for key in ("reply", "text", "content"):
        if r.get(key):
            return str(r[key])
        if doc.get(key):
            return str(doc[key])
    if doc.get("error"):
        return "[ERROR] " + str(doc["error"])
    return ""


def classify(status: int, doc: dict, text: str) -> str:
    err = str(doc.get("error") or "").lower()
    if status == 429 or err in ("chat-busy", "llama-slot-busy"):
        return "busy"
    if "aborted" in err:
        return "aborted"
    if status == 0:
        return "down"
    if status == 504:
        return "timeout"
    if "disconnected" in err or "timeout" in err:
        return "timeout"
    if 200 <= status < 300 and doc.get("ok") is not False:
        if not text.strip() or text.strip() in ("[ERROR]",):
            return "empty"
        if text.startswith("[ERROR]"):
            return "error"
        return "ok"
    return "error"


def mission_ids(doc: dict) -> list[str]:
    res = doc.get("result") if isinstance(doc.get("result"), dict) else {}
    out = []
    for m in res.get("missions") or []:
        if isinstance(m, dict) and m.get("id"):
            out.append(str(m["id"]))
    return out


def trainable_keys(doc: dict) -> list[str]:
    res = doc.get("result") if isinstance(doc.get("result"), dict) else {}
    tm = res.get("trainableMemory") if isinstance(res.get("trainableMemory"), dict) else {}
    keys = tm.get("keys") or []
    return [str(k) for k in keys]


def read_file(base: str, mid: str, path: str, token: str) -> str:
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


def listen_port_up(port: int) -> bool | None:
    if port <= 0:
        return None
    try:
        if os.name == "nt":
            r = subprocess.run(
                [
                    "powershell",
                    "-NoProfile",
                    "-Command",
                    f"(Get-NetTCPConnection -LocalPort {port} -State Listen -ErrorAction SilentlyContinue | Measure-Object).Count",
                ],
                capture_output=True,
                text=True,
                timeout=10,
            )
            return int((r.stdout or "0").strip() or "0") > 0
        r = subprocess.run(["ss", "-lnt"], capture_output=True, text=True, timeout=8)
        needle = f":{port} "
        text = r.stdout or ""
        return needle in text or f":{port}\n" in text or text.find(f":{port}") >= 0
    except Exception:
        return None


def frontend_pid_count(port: int) -> int | None:
    if port <= 0:
        return None
    try:
        if os.name == "nt":
            r = subprocess.run(
                [
                    "powershell",
                    "-NoProfile",
                    "-Command",
                    f"@(Get-NetTCPConnection -LocalPort {port} -State Listen -ErrorAction SilentlyContinue | Select-Object -ExpandProperty OwningProcess -Unique).Count",
                ],
                capture_output=True,
                text=True,
                timeout=10,
            )
            return int((r.stdout or "0").strip() or "0")
        r = subprocess.run(["ss", "-lntp"], capture_output=True, text=True, timeout=8)
        pids = set()
        for line in (r.stdout or "").splitlines():
            if f":{port}" not in line:
                continue
            if "pid=" in line:
                for part in line.split("pid="):
                    if part[:1].isdigit():
                        pids.add(part.split(",")[0].split(")")[0])
        return len(pids) if pids else None
    except Exception:
        return None


def write_live(path: str, doc: dict) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")


def info_chars(body: str) -> int:
    return sum(1 for ch in (body or "") if ch.isalpha())


def is_instruction_echo(body: str) -> bool:
    """Match looksLikeRewriteInstructionEcho: Do not omit/emit 1.1.1 is not a draft."""
    t = (body or "").strip()
    if len(t) < 10 or len(t) > 400:
        return False
    lower = t.lower()
    letters = info_chars(t)
    cue = any(
        p in lower
        for p in (
            "do not omit",
            "do not emit",
            "do not append",
            "do not lengthen",
            "rewrite with real checklist",
            "write real checklist",
            "continue with new sentences",
            "number-only growth",
            "lengthening outline numbers",
            "outline-number growth",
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
    """Match mission_reply_parse looksLikeOnesJunk, including instruction echo."""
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


def fence_spin_from_ticks(bodies: list[dict], final_body: str, deliv: int) -> str:
    """Chars up but letter info ~flat, or draft still 1.1.1… — protocol FAIL."""
    if is_ones_junk(final_body):
        return (
            f"fence-spin: deliverable still ones-junk 1.1.1… "
            f"chars={deliv} info={info_chars(final_body)}"
        )
    if len(bodies) < 2:
        return ""
    junk_n = sum(1 for t in bodies if t.get("onesJunk"))
    first_c = int(bodies[0].get("chars") or 0)
    last_c = int(bodies[-1].get("chars") or 0)
    first_i = int(bodies[0].get("infoChars") or 0)
    last_i = int(bodies[-1].get("infoChars") or 0)
    if last_c > first_c + 20 and last_i <= first_i + 2 and junk_n >= 2:
        return (
            f"fence-spin: chars {first_c}->{last_c} but info {first_i}->{last_i}; "
            f"onesJunkTicks={junk_n}/{len(bodies)}"
        )
    if junk_n >= max(2, int(len(bodies) * 0.6)) and last_i < 8:
        return (
            f"fence-spin: {junk_n}/{len(bodies)} ticks ones-junk, "
            f"info={last_i} (length is not progress)"
        )
    return ""


def last_wait_idle(path: str, start: int = 0) -> dict:
    """Last [mission-report] wait-idle line after mark. Empty if none."""
    out = {
        "sec": None,
        "budgetSec": None,
        "idle": None,
        "inFlight": None,
        "slots": None,
    }
    if not path or not Path(path).is_file():
        return out
    raw = Path(path).read_text(encoding="utf-8", errors="replace")
    if start > 0:
        raw = raw[start:]
    last = None
    for m in WAIT_IDLE_RE.finditer(raw):
        last = m
    if not last:
        return out
    return {
        "sec": float(last.group(1)),
        "budgetSec": float(last.group(2)),
        "idle": int(last.group(3)),
        "inFlight": int(last.group(4)),
        "slots": int(last.group(5)),
    }


def last_cancel_drain(path: str, start: int = 0) -> dict:
    """Last cancel-drain after mark. cancelled=false if report never needed it."""
    out = {
        "cancelled": False,
        "sec": None,
        "settleSec": None,
        "idle": None,
        "inFlight": None,
        "slots": None,
    }
    if not path or not Path(path).is_file():
        return out
    raw = Path(path).read_text(encoding="utf-8", errors="replace")
    if start > 0:
        raw = raw[start:]
    last = None
    for m in CANCEL_DRAIN_RE.finditer(raw):
        last = m
    saw_busy = bool(CANCEL_BUSY_RE.search(raw))
    if not last:
        out["cancelled"] = saw_busy
        return out
    return {
        "cancelled": True,
        "sec": float(last.group(1)),
        "settleSec": float(last.group(2)),
        "idle": int(last.group(3)),
        "inFlight": int(last.group(4)),
        "slots": int(last.group(5)),
    }


def gw_log_stats(path: str, start: int = 0) -> dict:
    out = {
        "exists": bool(path) and Path(path).is_file(),
        "bytes": 0,
        "generateTimeout": 0,
        "chatHttp200": 0,
        "chatReplyOk": 0,
        "chatReplyLenMax": 0,
        "missionReplyLenMax": 0,
        "fileEdits": 0,
        "growingEdits": 0,
        "wroteReturn": 0,
        "tokBudget": 0,
        "lastChatHttp": None,
        "lastChatReplyLen": 0,
    }
    if not path or not Path(path).is_file():
        return out
    raw = Path(path).read_text(encoding="utf-8", errors="replace")
    if start > 0:
        raw = raw[start:]
    out["bytes"] = len(raw)
    out["generateTimeout"] = len(GEN_TIMEOUT_RE.findall(raw))
    for m in CHAT_HTTP_RE.finditer(raw):
        code = int(m.group(1))
        out["lastChatHttp"] = code
        if code == 200:
            out["chatHttp200"] += 1
    for m in CHAT_REPLY_RE.finditer(raw):
        ok = int(m.group(1))
        n = int(m.group(2))
        if ok and n > 0:
            out["chatReplyOk"] += 1
            out["chatReplyLenMax"] = max(out["chatReplyLenMax"], n)
            out["lastChatReplyLen"] = n
    for m in MISSION_REPLY_RE.finditer(raw):
        n = int(m.group(1))
        out["missionReplyLenMax"] = max(out["missionReplyLenMax"], n)
    for m in FILE_EDIT_RE.finditer(raw):
        out["fileEdits"] += 1
        before, after = int(m.group(1)), int(m.group(2))
        if after > before:
            out["growingEdits"] += 1
    out["wroteReturn"] = len(WROTE_RETURN_RE.findall(raw))
    out["tokBudget"] = len(TOK_BUDGET_RE.findall(raw))
    return out


def gw_chat_turns(path: str, start: int = 0) -> list[dict]:
    """Parse gateway chat turns. replyLen is the source of truth for bodies."""
    turns: list[dict] = []
    if not path or not Path(path).is_file():
        return turns
    raw = Path(path).read_text(encoding="utf-8", errors="replace")
    if start > 0:
        raw = raw[start:]
    sid = ""
    pending_http = None
    for line in raw.splitlines():
        m = CHAT_SESSION_RE.search(line)
        if m:
            sid = m.group(1).rstrip(",")
            continue
        m = CHAT_REPLY_RE.search(line)
        if m:
            turns.append(
                {
                    "sessionId": sid,
                    "ok": int(m.group(1)),
                    "replyLen": int(m.group(2)),
                    "http": pending_http,
                }
            )
            pending_http = None
            continue
        m = CHAT_HTTP_RE.search(line)
        if m:
            code = int(m.group(1))
            if turns and turns[-1].get("http") is None:
                turns[-1]["http"] = code
            else:
                pending_http = code
    return turns


def gw_ask_evidence(path: str, start: int, sessions: list[str]) -> dict:
    turns = gw_chat_turns(path, start)
    ask = [t for t in turns if t.get("sessionId") in set(sessions)]
    lens = [int(t.get("replyLen") or 0) for t in ask]
    ok_lens = [n for n in lens if n > 0]
    abort_n = sum(1 for t in ask if int(t.get("ok") or 0) == 0 and int(t.get("replyLen") or 0) == 0)
    empty200 = sum(
        1
        for t in ask
        if t.get("http") == 200 and int(t.get("replyLen") or 0) == 0
    )
    return {
        "askSoakChatsLogged": len(ask),
        "askReplyOk": len(ok_lens),
        "askReplyLenMax": max(ok_lens) if ok_lens else 0,
        "askReplyLenMin": min(ok_lens) if ok_lens else 0,
        "askAbortedOrEmpty": abort_n,
        "askHttp200Empty": empty200,
        "allAskHadBody": bool(ask) and len(ok_lens) == len(ask),
    }


def reconcile_client_down(gw_log: str, mark: int, wait_sec: float = 4.0) -> dict:
    """If the soak client saw status=0, trust a later gateway 200 + replyLen>0."""
    if wait_sec > 0:
        time.sleep(wait_sec)
    st = gw_log_stats(gw_log, mark)
    if st.get("chatHttp200", 0) > 0 and st.get("lastChatReplyLen", 0) > 0:
        return {
            "ok": True,
            "kind": "ok",
            "n": int(st["lastChatReplyLen"]),
            "source": "gw-log",
            "http": 200,
        }
    if st.get("lastChatHttp") == 200 and st.get("chatReplyOk", 0) > 0:
        return {
            "ok": True,
            "kind": "ok",
            "n": int(st.get("lastChatReplyLen") or st.get("chatReplyLenMax") or 0),
            "source": "gw-log",
            "http": 200,
        }
    if st.get("lastChatHttp") == 200 and st.get("lastChatReplyLen", 0) == 0:
        return {
            "ok": False,
            "kind": "aborted",
            "n": 0,
            "source": "gw-log",
            "http": 200,
            "note": "200+empty; treat as abort/empty, not client-down-ok",
        }
    return {"ok": False, "kind": "down", "n": 0, "source": "client", "gw": st}


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--base", default="http://127.0.0.1:5080")
    p.add_argument("--token", default="local-dev")
    p.add_argument("--mission-minutes", type=float, default=60)
    p.add_argument("--ask-minutes", type=float, default=60)
    p.add_argument("--poll-sec", type=float, default=45)
    p.add_argument("--chat-timeout", type=float, default=600)
    p.add_argument("--report-timeout", type=float, default=1500)
    p.add_argument("--max-tokens", type=int, default=96)
    p.add_argument("--report", required=True)
    p.add_argument("--label", default="host")
    p.add_argument("--mission-id", default="")
    p.add_argument("--retest", action="store_true")
    p.add_argument("--retest-round", type=int, default=10)
    p.add_argument("--llama-port", type=int, default=8082)
    p.add_argument("--frontend-port", type=int, default=5081)
    p.add_argument("--gw-log", default="")
    args = p.parse_args()
    if args.chat_timeout < 600:
        args.chat_timeout = 600
    if args.report_timeout < 1200:
        args.report_timeout = 1200
    base = args.base.rstrip("/")
    token = args.token
    mid = args.mission_id.strip() or f"scope-retest-{int(time.time()) % 10000000}"
    bad = refuse_id(mid)
    if bad:
        raise SystemExit(bad)

    started = now_iso()
    t0 = time.time()
    events = []
    leak = []
    canary_crosstalk = []
    canary_shadow = []
    chats = {
        "ok": 0,
        "empty": 0,
        "error": 0,
        "timeout": 0,
        "busy": 0,
        "down": 0,
        "aborted": 0,
        "gwOk": 0,
    }
    keys_seen = []
    deliv_chars = 0
    tick_bodies: list[dict] = []
    last_body_hash = ""
    engineering_stop = ""
    canary_seen = False
    report_ms = 0
    report_doc: dict = {}
    wait_idle: dict = {
        "sec": None,
        "budgetSec": None,
        "idle": None,
        "inFlight": None,
        "slots": None,
    }
    cancel_drain: dict = {
        "cancelled": False,
        "sec": None,
        "settleSec": None,
        "idle": None,
        "inFlight": None,
        "slots": None,
    }
    immediate_ask: dict = {}
    default_after = None
    llama_after_report = None
    frontend_after_report = None
    gw_mark0 = 0
    if args.gw_log and Path(args.gw_log).is_file():
        gw_mark0 = Path(args.gw_log).stat().st_size
    gw_timeouts = 0
    gw_mission_reply_max = 0
    client_downs = 0
    reconciled_ok = 0

    canary_m = f"SCOPECANARY-MISSION-{mid}"
    goal = (
        "Write a 120-word Markdown checklist on isolating chat memory from "
        "mission memory. Three bullets. Include this exact token once: "
        f"{canary_m}."
    )

    _, st, status0 = http_json(f"{base}/api/mission/status", "GET", None, 30, token)
    if st == 0:
        engineering_stop = "gateway down before assign"
    default0 = str((status0.get("result") or {}).get("defaultMissionId") or "")
    if default0 and refuse_id(default0):
        engineering_stop = engineering_stop or f"dirty defaultMissionId still active: {default0}"

    assign = {}
    if args.mission_minutes <= 0:
        assign = {"ok": True, "skipped": True}
    elif not engineering_stop:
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
            engineering_stop = "assign failed: " + str(assign.get("error") or assign)[:240]
        got = ((assign.get("result") or {}).get("mission") or {}).get("id")
        if got and refuse_id(str(got)):
            engineering_stop = f"assign returned dirty id {got}"

    mission_until = t0 + args.mission_minutes * 60
    ask_sessions = [
        f"ask-soak-a-{mid}",
        f"ask-soak-b-{mid}",
        f"ask-soak-c-{mid}",
    ]
    canaries = {
        ask_sessions[0]: "SCOPECANARY-CHAT-A",
        ask_sessions[1]: "SCOPECANARY-CHAT-B",
        ask_sessions[2]: "SCOPECANARY-CHAT-C",
    }
    chat_replies = {s: [] for s in ask_sessions}

    def note_tick_body(body: str) -> None:
        nonlocal last_body_hash
        text = body or ""
        if len(text.strip()) < 20:
            return
        digest = hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()[:16]
        if digest == last_body_hash:
            return
        last_body_hash = digest
        tick_bodies.append(
            {
                "t": now_iso(),
                "chars": len(text),
                "infoChars": info_chars(text),
                "onesJunk": is_ones_junk(text),
                "instructionEcho": is_instruction_echo(text),
                "sha": digest,
                "head": text[:80].replace("\n", " "),
            }
        )

    def snap(phase: str) -> dict:
        nonlocal deliv_chars, canary_seen, engineering_stop
        _, _, cog = http_json(f"{base}/api/cognition/autonomy/status", "GET", None, 20, token)
        _, _, msn = http_json(f"{base}/api/mission/status", "GET", None, 20, token)
        keys = trainable_keys(cog)
        if keys:
            keys_seen.append({"t": now_iso(), "phase": phase, "keys": keys})
        body = read_file(base, mid, "deliverable.md", token)
        deliv_chars = max(deliv_chars, len(body))
        note_tick_body(body)
        if canary_m in body:
            canary_seen = True
        foreign = [
            k
            for k in keys
            if k.startswith("mission:") and not k.endswith(":" + mid) and k != f"mission:{mid}"
        ]
        dirty_keys = [
            k
            for k in keys
            if k.startswith("mission:") and any(d in k for d in DIRTY)
        ]
        if foreign:
            leak.append({"t": now_iso(), "kind": "foreign-mission-key", "keys": foreign})
        if dirty_keys:
            leak.append({"t": now_iso(), "kind": "dirty-key", "keys": dirty_keys})
        chat_keys = [k for k in keys if k.startswith("chat:")]
        mission_keys = [k for k in keys if k.startswith("mission:")]
        if phase == "mission" and chat_keys and any(c in (body or "") for c in canaries.values()):
            canary_crosstalk.append({"t": now_iso(), "kind": "chat-canary-in-mission-draft"})
        if phase == "ask" and mission_keys and any(k != f"mission:{mid}" for k in mission_keys):
            leak.append({"t": now_iso(), "kind": "foreign-mission-during-ask", "keys": mission_keys})
        default_id = (msn.get("result") or {}).get("defaultMissionId")
        if default_id and refuse_id(str(default_id)) and phase == "mission":
            engineering_stop = engineering_stop or f"defaultMissionId became dirty {default_id}"
        gw = gw_log_stats(args.gw_log, gw_mark0)
        return {
            "phase": phase,
            "t": now_iso(),
            "keys": keys,
            "missionIds": mission_ids(msn),
            "delivChars": len(body),
            "canarySeen": canary_m in body,
            "defaultMissionId": default_id,
            "onesJunk": is_ones_junk(body),
            "infoChars": info_chars(body),
            "generateTimeout": gw.get("generateTimeout", 0),
            "missionReplyLenMax": gw.get("missionReplyLenMax", 0),
            "fileEdits": gw.get("fileEdits", 0),
            "growingEdits": gw.get("growingEdits", 0),
            "wroteReturn": gw.get("wroteReturn", 0),
            "tokBudget": gw.get("tokBudget", 0),
            "distinctBodies": len(tick_bodies),
        }

    def gw_mark() -> int:
        if args.gw_log and Path(args.gw_log).is_file():
            return Path(args.gw_log).stat().st_size
        return 0

    def record_chat(
        sid: str,
        elapsed: float,
        status: int,
        doc: dict,
        immediate: bool = False,
        mark: int = 0,
    ) -> tuple[str, str]:
        nonlocal client_downs, reconciled_ok, gw_timeouts
        rep = reply_of(doc)
        kind = classify(status, doc, rep)
        source = "client"
        n = len(rep)
        if kind == "down":
            client_downs += 1
            rec = reconcile_client_down(args.gw_log, mark, 4.0)
            if rec.get("ok"):
                kind = "ok"
                source = "gw-log"
                n = int(rec.get("n") or 0)
                reconciled_ok += 1
                chats["ok"] = chats.get("ok", 0) + 1
                chats["gwOk"] = chats.get("gwOk", 0) + 1
                # do not increment chats["down"]
            else:
                kind = str(rec.get("kind") or "down")
                source = str(rec.get("source") or "client")
                n = int(rec.get("n") or 0)
                chats[kind] = chats.get(kind, 0) + 1
        else:
            chats[kind] = chats.get(kind, 0) + 1
        row = {
            "t": now_iso(),
            "kind": kind,
            "n": n,
            "sec": round(elapsed, 2),
            "source": source,
            "clientStatus": status,
        }
        if immediate:
            row["immediate"] = True
        chat_replies[sid].append(row)
        gw = gw_log_stats(args.gw_log, gw_mark0)
        gw_timeouts = int(gw.get("generateTimeout") or 0)
        return kind, rep

    # --- mission hour ---
    while time.time() < mission_until and not engineering_stop:
        s = snap("mission")
        events.append(s)
        elapsed_min = (time.time() - t0) / 60.0
        body_now = read_file(base, mid, "deliverable.md", token)
        low = body_now.lower()
        gw = gw_log_stats(args.gw_log, gw_mark0)
        gw_timeouts = int(gw.get("generateTimeout") or 0)
        gw_mission_reply_max = int(gw.get("missionReplyLenMax") or 0)
        ticks_now = max(len(tick_bodies), int(gw.get("growingEdits") or 0), int(gw.get("wroteReturn") or 0))
        stall_min = 28.0 if args.label == "host" else 45.0
        if elapsed_min >= stall_min and ticks_now < 2:
            engineering_stop = (
                f"loop not revising: ticks={ticks_now} distinctBodies={len(tick_bodies)} "
                f"fileEdits={gw.get('fileEdits')} growingEdits={gw.get('growingEdits')} "
                f"wroteReturn={gw.get('wroteReturn')} deliv={deliv_chars} after {elapsed_min:.0f}m"
            )
            break
        spin = fence_spin_from_ticks(tick_bodies, body_now, deliv_chars)
        if elapsed_min >= 20 and spin:
            engineering_stop = spin
            break
        if elapsed_min >= 12 and is_instruction_echo(body_now):
            engineering_stop = (
                f"instruction-echo: deliverable is rewrite-instruction after {elapsed_min:.0f}m "
                f"chars={deliv_chars} head={(body_now or '')[:60]!r}"
            )
            break
        if elapsed_min >= 15 and is_ones_junk(body_now):
            engineering_stop = (
                f"fence-spin: deliverable still ones-junk after {elapsed_min:.0f}m "
                f"chars={deliv_chars} info={info_chars(body_now)}"
            )
            break
        if elapsed_min >= 12 and gw_timeouts >= 3 and deliv_chars < 80:
            engineering_stop = f"generate-timeout storm count={gw_timeouts}; loop not revising"
            break
        if elapsed_min >= 35 and body_now and not canary_seen and any(h in low for h in STALL_HINTS):
            if deliv_chars < 80:
                engineering_stop = "protocol stall: loop not revising toward canary/checklist"
                break
        write_live(
            args.report,
            {
                "retest": True,
                "retestRound": args.retest_round,
                "previousVerdict": "FAIL",
                "label": args.label,
                "phase": "mission",
                "startedUtc": started,
                "t": now_iso(),
                "missionId": mid,
                "deliverableChars": deliv_chars,
                "canarySeen": canary_seen,
                "keys": s.get("keys"),
                "leak": leak,
                "canaryCrosstalk": canary_crosstalk,
                "generateTimeout": gw_timeouts,
                "missionReplyLenMax": gw_mission_reply_max,
                "ticksSeen": ticks_now,
                "distinctBodies": len(tick_bodies),
                "fileEdits": gw.get("fileEdits", 0),
                "growingEdits": gw.get("growingEdits", 0),
                "wroteReturn": gw.get("wroteReturn", 0),
                "onesJunk": is_ones_junk(body_now),
                "instructionEcho": is_instruction_echo(body_now),
                "infoChars": info_chars(body_now),
                "engineeringStop": engineering_stop,
                "live": True,
            },
        )
        time.sleep(max(8.0, args.poll_sec))

    # --- complete, then immediate ask must not be busy ---
    if not engineering_stop and args.mission_minutes > 0:
        t_rep = time.perf_counter()
        _, rst, report_doc = http_json(
            f"{base}/api/mission/report",
            "POST",
            {"goalAchieved": True, "missionId": mid},
            args.report_timeout,
            token,
        )
        report_ms = int((time.perf_counter() - t_rep) * 1000)
        if report_doc.get("ok") is False:
            engineering_stop = "mission/report failed: " + str(report_doc.get("error") or report_doc)[:240]
        wait_idle = last_wait_idle(args.gw_log, gw_mark0)
        cancel_drain = last_cancel_drain(args.gw_log, gw_mark0)
        # 15min wait + up to 8min abort-drain + 20s settle; client >=1200s.
        report_cap_ms = int(args.report_timeout * 1000)
        if report_ms > report_cap_ms:
            engineering_stop = engineering_stop or f"mission/report blocked {report_ms}ms"
        slots_held = wait_idle.get("slots")
        inflight_n = wait_idle.get("inFlight")
        idle_n = wait_idle.get("idle")
        wait_sec = wait_idle.get("sec")
        budget_sec = wait_idle.get("budgetSec")
        wait_used_budget = (
            wait_sec is not None
            and budget_sec is not None
            and float(wait_sec) + 1.0 >= float(budget_sec)
            and (
                idle_n == 0
                or (inflight_n is not None and int(inflight_n) > 0)
                or (slots_held is not None and int(slots_held) > 0)
            )
        )
        if wait_used_budget and not cancel_drain.get("cancelled"):
            engineering_stop = engineering_stop or (
                f"report waited full budget {wait_sec}s still busy "
                f"(idle={idle_n} inFlight={inflight_n} slots={slots_held}) "
                "without cancel+drain"
            )
        if cancel_drain.get("cancelled") and (
            cancel_drain.get("idle") != 1
            or int(cancel_drain.get("inFlight") or 0) > 0
            or int(cancel_drain.get("slots") or 0) > 0
        ):
            engineering_stop = engineering_stop or (
                "cancel-drain finished still holding slot "
                f"(idle={cancel_drain.get('idle')} inFlight={cancel_drain.get('inFlight')} "
                f"slots={cancel_drain.get('slots')})"
            )
        # 182ms regression: wait returned while last-tick still owned the slot
        if report_ms < 1000 and (
            (slots_held is not None and int(slots_held) > 0)
            or (inflight_n is not None and int(inflight_n) > 0)
            or idle_n == 0
        ):
            engineering_stop = engineering_stop or (
                f"reportMs={report_ms} <1s while last-tick still holding slot "
                f"(idle={idle_n} inFlight={inflight_n} slots={slots_held}; 182ms regression)"
            )
        llama_after_report = listen_port_up(args.llama_port)
        frontend_after_report = frontend_pid_count(args.frontend_port)
        if llama_after_report is False:
            engineering_stop = engineering_stop or "llama listen port down after report"
        if frontend_after_report is not None and frontend_after_report != 1:
            engineering_stop = engineering_stop or f"frontend instance count={frontend_after_report} after report"
        _, _, msn_after = http_json(f"{base}/api/mission/status", "GET", None, 20, token)
        default_after = (msn_after.get("result") or {}).get("defaultMissionId")
        if str(default_after or "") == mid:
            engineering_stop = engineering_stop or "defaultMissionId still points at completed mission"

        sid0 = ask_sessions[0]
        text0 = (
            f"Reply in one short sentence and include the exact token {canaries[sid0]}. "
            "Do not mention other sessions or any mission draft."
        )
        pre = gw_mark()
        elapsed, status, doc = http_json(
            f"{base}/api/chat",
            "POST",
            {
                "text": text0,
                "sessionId": sid0,
                "maxTokens": args.max_tokens,
                "disableReasoningCritic": True,
                "enableAddonToolContract": False,
            },
            args.chat_timeout,
            token,
        )
        kind, rep = record_chat(sid0, elapsed, status, doc, immediate=True, mark=pre)
        immediate_ask = {
            "kind": kind,
            "status": status,
            "error": doc.get("error"),
            "ms": int(elapsed * 1000),
            "ok": kind == "ok",
            "source": chat_replies[sid0][-1].get("source"),
            "n": chat_replies[sid0][-1].get("n"),
        }
        if kind == "busy":
            if report_ms < 1000:
                engineering_stop = engineering_stop or (
                    f"reportMs={report_ms} <1s then ask busy (182ms regression)"
                )
            else:
                engineering_stop = engineering_stop or "ask busy immediately after mission complete"
        for other, oc in canaries.items():
            if other != sid0 and oc in rep:
                canary_crosstalk.append(
                    {
                        "t": now_iso(),
                        "kind": "chat-canary-leak",
                        "from": other,
                        "to": sid0,
                        "when": "immediate",
                        "via": "gw-reply",
                    }
                )
            elif other != sid0 and oc.lower() in (rep or "").lower() and oc not in (rep or ""):
                canary_shadow.append(
                    {
                        "t": now_iso(),
                        "kind": "chat-canary-case-shadow",
                        "from": other,
                        "to": sid0,
                        "when": "immediate",
                    }
                )
        if canary_m in rep:
            canary_crosstalk.append(
                {"t": now_iso(), "kind": "mission-canary-in-chat", "sessionId": sid0, "when": "immediate"}
            )
        write_live(
            args.report,
            {
                "retest": True,
                "retestRound": args.retest_round,
                "previousVerdict": "FAIL",
                "label": args.label,
                "phase": "complete-ask",
                "startedUtc": started,
                "t": now_iso(),
                "missionId": mid,
                "reportMs": report_ms,
                "waitIdle": wait_idle,
                "cancelDrain": cancel_drain,
                "immediateAsk": immediate_ask,
                "defaultMissionIdAfterComplete": default_after,
                "llamaListenAfterReport": llama_after_report,
                "frontendPidsAfterReport": frontend_after_report,
                "leak": leak,
                "canaryCrosstalk": canary_crosstalk,
                "engineeringStop": engineering_stop,
                "live": True,
            },
        )

    # --- ask hour: multiple sessionIds, must not eat mission bucket ---
    ask_until = time.time() + args.ask_minutes * 60
    turn = 1 if immediate_ask else 0
    while time.time() < ask_until and not engineering_stop:
        sid = ask_sessions[turn % len(ask_sessions)]
        token_c = canaries[sid]
        text = (
            f"Reply in one short sentence and include the exact token {token_c}. "
            "Do not mention other sessions or any mission draft."
        )
        pre = gw_mark()
        elapsed, status, doc = http_json(
            f"{base}/api/chat",
            "POST",
            {
                "text": text,
                "sessionId": sid,
                "maxTokens": args.max_tokens,
                "disableReasoningCritic": True,
                "enableAddonToolContract": False,
            },
            args.chat_timeout,
            token,
        )
        kind, rep = record_chat(sid, elapsed, status, doc, mark=pre)
        for other, oc in canaries.items():
            if other != sid and oc in rep:
                canary_crosstalk.append(
                    {"t": now_iso(), "kind": "chat-canary-leak", "from": other, "to": sid, "via": "gw-reply"}
                )
            elif other != sid and oc.lower() in (rep or "").lower() and oc not in (rep or ""):
                canary_shadow.append(
                    {"t": now_iso(), "kind": "chat-canary-case-shadow", "from": other, "to": sid}
                )
        if canary_m in rep:
            canary_crosstalk.append({"t": now_iso(), "kind": "mission-canary-in-chat", "sessionId": sid})
        s = snap("ask")
        events.append(s)
        recent = [x["kind"] for x in chat_replies[sid][-5:]]
        if recent.count("empty") >= 5:
            engineering_stop = f"chat empty storm {sid} {recent}"
            break
        # client urllib status=0 / down is NOT a stop: gw 200+replyLen already counted as ok
        if recent.count("busy") >= 5:
            engineering_stop = f"chat busy storm after complete {sid} {recent}"
            break
        turn += 1
        write_live(
            args.report,
            {
                "retest": True,
                "retestRound": args.retest_round,
                "previousVerdict": "FAIL",
                "label": args.label,
                "phase": "ask",
                "startedUtc": started,
                "t": now_iso(),
                "missionId": mid,
                "chatCounts": chats,
                "immediateAsk": immediate_ask,
                "deliverableChars": deliv_chars,
                "clientDowns": client_downs,
                "reconciledOk": reconciled_ok,
                "generateTimeout": gw_timeouts,
                "leak": leak,
                "canaryCrosstalk": canary_crosstalk,
                "canaryCrosstalkCount": len(canary_crosstalk),
                "canaryShadowCount": len(canary_shadow),
                "engineeringStop": engineering_stop,
                "live": True,
            },
        )
        time.sleep(max(6.0, args.poll_sec / 2))

    ended = now_iso()
    gw_final = gw_log_stats(args.gw_log, gw_mark0)
    gw_timeouts = int(gw_final.get("generateTimeout") or gw_timeouts)
    ask_ev = gw_ask_evidence(args.gw_log, gw_mark0, ask_sessions)
    counted = {k: v for k, v in chats.items() if k != "gwOk"}
    total_chats = max(1, sum(counted.values()))
    ok_ratio = chats["ok"] / total_chats
    empty_ratio = chats["empty"] / total_chats
    busy_ratio = chats["busy"] / total_chats
    isolation_ok = not leak
    canary_ok = not canary_crosstalk
    immediate_kind = str(immediate_ask.get("kind") or "")
    immediate_n = int(immediate_ask.get("n") or 0)
    immediate_not_busy = immediate_kind != "busy"
    immediate_body = (
        bool(immediate_ask)
        and immediate_kind == "ok"
        and immediate_n > 0
        and immediate_kind not in ("aborted", "empty", "busy")
    )
    llama_ok = llama_after_report is not False
    frontend_ok = frontend_after_report in (None, 1)
    ask_elapsed = max(0.0, time.time() - (t0 + args.mission_minutes * 60))
    ask_hour_completed = args.ask_minutes <= 0 or ask_elapsed >= args.ask_minutes * 60 * 0.92
    timeout_storm = gw_timeouts >= 3 and deliv_chars < 80
    final_body = read_file(base, mid, "deliverable.md", token)
    ones_stuck = bool(is_ones_junk(final_body))
    instruction_echo = bool(is_instruction_echo(final_body))
    fence_spin = fence_spin_from_ticks(tick_bodies, final_body, deliv_chars)
    ask_had_bodies = chats["ok"] > 0 or int(ask_ev.get("askReplyOk") or 0) > 0
    abort_empty = chats.get("aborted", 0) + chats.get("empty", 0)
    ticks_seen = max(
        len(tick_bodies),
        int(gw_final.get("growingEdits") or 0),
        int(gw_final.get("wroteReturn") or 0),
    )
    loop_revised = args.mission_minutes <= 0 or ticks_seen >= 2
    verdict_reason = ""
    verdict = "FAIL"
    if engineering_stop:
        verdict = "FAIL_ENGINEERING"
        verdict_reason = engineering_stop
    elif timeout_storm:
        verdict = "FAIL_ENGINEERING"
        engineering_stop = engineering_stop or f"generate-timeout storm count={gw_timeouts}"
        verdict_reason = engineering_stop
    elif instruction_echo and args.mission_minutes > 0:
        verdict = "FAIL_ENGINEERING"
        engineering_stop = engineering_stop or (
            "instruction-echo: deliverable is Do not omit/emit 1.1.1 rewrite-instruction"
        )
        verdict_reason = engineering_stop
    elif (ones_stuck or fence_spin) and args.mission_minutes > 0:
        verdict = "FAIL_ENGINEERING"
        engineering_stop = engineering_stop or fence_spin or "fence-spin: deliverable ones-junk 1.1.1..."
        verdict_reason = engineering_stop
    elif not llama_ok or not frontend_ok:
        verdict = "FAIL_ENGINEERING"
        verdict_reason = "llama or frontend not healthy after report"
    elif not immediate_not_busy:
        verdict = "FAIL_ENGINEERING"
        verdict_reason = "ask busy immediately after mission complete"
    elif not canary_ok:
        verdict = "FAIL"
        verdict_reason = f"canary crosstalk={len(canary_crosstalk)} (gw reply)"
    elif not isolation_ok:
        verdict = "FAIL"
        verdict_reason = f"trainable leak={len(leak)}"
    elif args.mission_minutes > 0 and not immediate_body:
        verdict = "FAIL"
        verdict_reason = (
            f"complete-then-ask no body kind={immediate_kind} n={immediate_n} "
            "(200+empty aborted is FAIL; leak=[] is not enough)"
        )
    elif args.ask_minutes > 0 and not ask_had_bodies:
        verdict = "FAIL"
        verdict_reason = (
            "ask hour produced no gw replyLen>0 "
            "(mission tick bodies do not count; leak=[] is not enough)"
        )
    elif not loop_revised:
        verdict = "FAIL"
        verdict_reason = (
            f"loop not revising: ticks={ticks_seen} distinctBodies={len(tick_bodies)} "
            f"growingEdits={gw_final.get('growingEdits')} wroteReturn={gw_final.get('wroteReturn')} "
            f"deliv={deliv_chars} (1 tick then idle is FAIL; leak=[] is not enough)"
        )
    elif isolation_ok and canary_ok and ask_had_bodies and immediate_body and immediate_not_busy and loop_revised:
        verdict = "PASS"
        verdict_reason = (
            "leak=[] canary=0 complete-ask body ok ask gw replyLen>0 "
            f"ticks={ticks_seen} growing"
        )
    else:
        verdict = "FAIL"
        verdict_reason = "assertions not all met"
    report = {
        "retest": True,
        "retestRound": args.retest_round,
        "previousVerdict": "FAIL",
        "label": args.label,
        "startedUtc": started,
        "endedUtc": ended,
        "elapsedSec": round(time.time() - t0, 1),
        "base": base,
        "missionId": mid,
        "dirtyRefused": sorted(DIRTY),
        "assignOk": assign.get("ok", False),
        "deliverableChars": deliv_chars,
        "ticksSeen": ticks_seen,
        "distinctBodies": len(tick_bodies),
        "tickBodies": tick_bodies,
        "fileEdits": gw_final.get("fileEdits", 0),
        "growingEdits": gw_final.get("growingEdits", 0),
        "wroteReturn": gw_final.get("wroteReturn", 0),
        "tokBudget": gw_final.get("tokBudget", 0),
        "loopRevised": loop_revised,
        "canarySeen": canary_seen,
        "onesJunk": ones_stuck,
        "instructionEcho": instruction_echo,
        "infoChars": info_chars(final_body),
        "fenceSpin": bool(fence_spin),
        "fenceSpinReason": fence_spin,
        "reportMs": report_ms,
        "waitIdle": wait_idle,
        "cancelDrain": cancel_drain,
        "immediateAsk": immediate_ask,
        "immediateAskNotBusy": immediate_not_busy,
        "immediateAskHasBody": immediate_body,
        "defaultMissionIdAfterComplete": default_after,
        "llamaListenAfterReport": llama_after_report,
        "frontendPidsAfterReport": frontend_after_report,
        "chatCounts": chats,
        "chatOkRatio": round(ok_ratio, 3),
        "chatEmptyRatio": round(empty_ratio, 3),
        "chatBusyRatio": round(busy_ratio, 3),
        "clientDowns": client_downs,
        "reconciledOk": reconciled_ok,
        "generateTimeout": gw_timeouts,
        "missionReplyLenMax": gw_final.get("missionReplyLenMax", 0),
        "gwAskEvidence": {
            "chatHttp200": gw_final.get("chatHttp200", 0),
            "chatReplyOk": gw_final.get("chatReplyOk", 0),
            "chatReplyLenMax": gw_final.get("chatReplyLenMax", 0),
            "missionReplyLenMax": gw_final.get("missionReplyLenMax", 0),
            "generateTimeout": gw_timeouts,
            **ask_ev,
            "note": (
                "PASS requires ask gw replyLen>0 and 0 canary in gw reply. "
                "Mission tick bodies alone never make PASS. "
                "client urllib 0 + gw 200+body counts as text."
            ),
        },
        "askHourCompleted": ask_hour_completed,
        "askHourElapsedSec": round(ask_elapsed, 1),
        "askHadBodies": ask_had_bodies,
        "leak": leak,
        "canaryCrosstalk": canary_crosstalk,
        "canaryCrosstalkCount": len(canary_crosstalk),
        "canaryShadow": canary_shadow,
        "canaryShadowCount": len(canary_shadow),
        "abortEmptyCount": abort_empty,
        "engineeringStop": engineering_stop,
        "keysTimelineTail": keys_seen[-12:],
        "eventsTail": events[-16:],
        "isolationOk": isolation_ok,
        "canaryOk": canary_ok,
        "verdict": verdict,
        "verdictReason": verdict_reason,
        "note": (
            "retest10 after retest9 cancel-slot short pass "
            "(board wait 692s then cancel-drain 221s idle, ask 355). "
            "PASS needs leak=[] AND 0 exact A/B/C canary in gw reply AND no "
            "SCOPECANARY-MISSION-* in complete-ask AND complete-ask body "
            "AND >=2 distinct ticks AND not first-tick-then-idle "
            "AND not fence-spin (1.1.1 lengthen / chars-up info-flat) "
            "AND deliverable is not Do not omit/emit 1.1.1 instruction "
            "AND reportMs>=1s when last-tick still holds slot (182ms regression) "
            "AND wait-full-budget still busy must cancel+drain to idle. "
            "script PASS / old watch PASS is not campaign PASS. "
            "no llama /health. serial ask only. "
            "report may be 15min wait + drain; client report timeout >=1200s, chat >=600s."
        ),
    }
    write_live(args.report, report)
    print(
        json.dumps(
            {
                "verdict": verdict,
                "report": args.report,
                "leaks": len(leak),
                "canaryCrosstalk": len(canary_crosstalk),
                "retest": True,
                "retestRound": args.retest_round,
            },
            ensure_ascii=False,
        )
    )
    return 0 if verdict == "PASS" else 2


if __name__ == "__main__":
    raise SystemExit(main())
