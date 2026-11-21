#!/usr/bin/env python3
"""Dual-host field assign + 20-min watcher (board and/or this PC).

Does NOT kill llama. Does NOT curl llama /health (--parallel 1 cancels
in-flight generate). Only talks to phoenix gateway HTTP.

Usage (from repo root, after closing the IDE agent to free RAM):

  python phoenix/tools/field_dual_run.py --board --assign --start-loop --hours 12
  python phoenix/tools/field_dual_run.py --local --assign --start-loop --hours 12
  python phoenix/tools/field_dual_run.py --board --local --assign --start-loop --hours 12

One llama --parallel 1 cannot serve two missions at once. Board and
local must each have their own phoenix + llama. Do not assign two
missions to the same host.
"""
from __future__ import annotations

import argparse
import json
import sys
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
PHOENIX = Path(__file__).resolve().parents[1]
DEFAULT_GOAL = PHOENIX / "test" / "intelligence" / "questionPrompt.txt"
LOG_DIR = PHOENIX / "runtime_store" / "field_dual_run"


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def http_json(
    method: str,
    url: str,
    payload: dict | None = None,
    token: str = "",
    timeout: float = 60.0,
) -> dict:
    data = None
    headers = {"Accept": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            if not raw.strip():
                return {"ok": True, "empty": True}
            return json.loads(raw)
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")[:800]
        return {"ok": False, "http": e.code, "error": body}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def phoenix_up(base: str, token: str) -> bool:
    # Phoenix gateway only. Never hit llama :8082/health.
    r = http_json("GET", f"{base}/api/health", token=token, timeout=8.0)
    if r.get("error") and "http" not in r:
        r = http_json("GET", f"{base}/health", token=token, timeout=8.0)
    # Reachable if we got a body or an HTTP status. Connection failures
    # only have an "error" string.
    return ("http" in r) or ("error" not in r)


def append_jsonl(path: Path, row: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")


def snapshot(base: str, token: str) -> dict:
    ms = http_json("GET", f"{base}/api/mission/status", token=token, timeout=20.0)
    lp = http_json(
        "POST",
        f"{base}/api/cognition/autonomy/loop",
        {"action": "status"},
        token=token,
        timeout=20.0,
    )
    au = http_json(
        "GET", f"{base}/api/cognition/autonomy/status", token=token, timeout=20.0
    )
    stats = (ms.get("result") or {}).get("stats") or {}
    mission = stats.get("mission") or ms.get("result") or {}
    if isinstance(mission, dict) and "mission" in mission:
        mission = mission.get("mission") or mission
    deliverable = ""
    if isinstance(mission, dict):
        deliverable = mission.get("deliverable") or ""
        if not isinstance(deliverable, str):
            deliverable = str(deliverable)
    loop = lp.get("result") or {}
    return {
        "t": utc_now(),
        "base": base,
        "mission_state": mission.get("state") if isinstance(mission, dict) else None,
        "mission_id": mission.get("id") if isinstance(mission, dict) else None,
        "pressure": stats.get("pressure"),
        "deliverable_chars": len(deliverable),
        "loop_running": loop.get("running"),
        "tick_count": loop.get("tickCount"),
        "iteration": (au.get("result") or {}).get("iteration"),
        "raw_err": None
        if ms.get("ok", True) is not False
        else (ms.get("error") or ms.get("http")),
    }


def assign_goal(base: str, token: str, goal: str, ctx: int) -> dict:
    payload = {
        "goal": goal,
        "ctxSize": ctx,
        "contextPack": "full_and_summary",
        "includeGnnSummary": True,
        "pressureMode": "asymptotic",
    }
    return http_json(
        "POST",
        f"{base}/api/mission/assign",
        payload,
        token=token,
        timeout=300.0,
    )


def start_loop(base: str, token: str) -> dict:
    cfg = http_json(
        "POST",
        f"{base}/api/cognition/autonomy/loop",
        {
            "action": "configure",
            "enabled": True,
            "intervalSec": 20,
            "maxStepsPerTick": 1,
            "deliberateMaxTokens": 640,
        },
        token=token,
        timeout=20.0,
    )
    st = http_json(
        "POST",
        f"{base}/api/cognition/autonomy/loop",
        {"action": "start"},
        token=token,
        timeout=20.0,
    )
    return {"configure": cfg, "start": st}


def run_host(name: str, base: str, args: argparse.Namespace, goal: str) -> None:
    log = LOG_DIR / f"{name}.jsonl"
    print(f"[{name}] base={base} log={log}", flush=True)
    if not phoenix_up(base, args.token):
        print(
            f"[{name}] phoenix gateway not reachable at {base}. "
            "Start phoenix yourself. Do not curl llama /health. Do not kill llama.",
            flush=True,
        )
        append_jsonl(
            log,
            {"t": utc_now(), "event": "gateway_down", "base": base},
        )
        return

    if args.assign:
        print(f"[{name}] assigning questionPrompt ({len(goal)} chars)", flush=True)
        r = assign_goal(base, args.token, goal, args.ctx)
        mid = ((r.get("result") or {}).get("mission") or {}).get("id", "?")
        print(f"[{name}] assigned {mid} ok={r.get('ok', True)}", flush=True)
        append_jsonl(
            log,
            {
                "t": utc_now(),
                "event": "assign",
                "mission_id": mid,
                "ok": r.get("ok", True),
                "err": r.get("error") or r.get("http"),
            },
        )
        if r.get("ok") is False:
            print(f"[{name}] assign failed: {r}", flush=True)
            return

    if args.start_loop:
        lr = start_loop(base, args.token)
        print(f"[{name}] loop start {json.dumps(lr, ensure_ascii=False)[:240]}", flush=True)
        append_jsonl(log, {"t": utc_now(), "event": "start_loop", "resp": lr})

    deadline = time.time() + args.hours * 3600.0
    interval = max(60, int(args.poll_min * 60))
    last_chars = -1
    stall = 0
    while time.time() < deadline:
        snap = snapshot(base, args.token)
        chars = int(snap.get("deliverable_chars") or 0)
        if last_chars >= 0 and chars == last_chars:
            stall += 1
        else:
            stall = 0
        last_chars = chars
        snap["event"] = "poll"
        snap["stall_polls"] = stall
        print(
            f"[{name}] {snap['t']} id={snap.get('mission_id')} "
            f"state={snap.get('mission_state')} ticks={snap.get('tick_count')} "
            f"deliv={chars} pressure={snap.get('pressure')} stall={stall}",
            flush=True,
        )
        append_jsonl(log, snap)
        # Protocol red flags (engineering stop, not model prior):
        if snap.get("raw_err"):
            print(f"[{name}] STOP? gateway error {snap['raw_err']}", flush=True)
        remain = deadline - time.time()
        if remain <= 0:
            break
        time.sleep(min(interval, remain))
    print(f"[{name}] watch done", flush=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--board", action="store_true")
    ap.add_argument("--local", action="store_true")
    ap.add_argument("--assign", action="store_true")
    ap.add_argument("--start-loop", action="store_true")
    ap.add_argument("--hours", type=float, default=12.0)
    ap.add_argument("--poll-min", type=float, default=20.0)
    ap.add_argument("--board-base", default="http://192.168.0.107:5080")
    ap.add_argument("--local-base", default="http://127.0.0.1:5080")
    ap.add_argument("--token", default="local-rdk-debug")
    ap.add_argument("--ctx", type=int, default=4096)
    ap.add_argument(
        "--goal-file",
        default=str(DEFAULT_GOAL),
        help="Must stay questionPrompt.txt for official 压测.",
    )
    args = ap.parse_args()
    if not args.board and not args.local:
        args.board = True

    goal_path = Path(args.goal_file)
    if not goal_path.is_file():
        print(f"missing goal file: {goal_path}", file=sys.stderr)
        return 2
    goal = goal_path.read_text(encoding="utf-8").strip()
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    print(
        f"goal={goal_path} chars={len(goal)} hours={args.hours} "
        f"poll_min={args.poll_min} log={LOG_DIR}",
        flush=True,
    )
    print(
        "rules: do not curl llama /health; do not kill llama; "
        "one mission per llama (--parallel 1).",
        flush=True,
    )

    threads: list[threading.Thread] = []
    if args.board:
        threads.append(
            threading.Thread(
                target=run_host,
                args=("board", args.board_base.rstrip("/"), args, goal),
                daemon=True,
            )
        )
    if args.local:
        threads.append(
            threading.Thread(
                target=run_host,
                args=("local", args.local_base.rstrip("/"), args, goal),
                daemon=True,
            )
        )
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
