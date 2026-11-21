#!/usr/bin/env python3
"""Poll RDK mission/autonomy status while a lifecycle task runs.

Usage (PowerShell, from repo):
  python phoenix/tools/rdk_mission_watch.py --host 192.168.0.107 --minutes 25

Assigns the Helios prompt (or --goal-file), then prints iteration / deliverable
growth every poll interval so we can spot stalls (frozen iteration, zero output).
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path


def get(url: str, timeout: float = 15.0) -> dict:
    req = urllib.request.Request(url, method="GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", errors="replace"))


def post(url: str, payload: dict, timeout: float = 60.0) -> dict:
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url, data=data, method="POST", headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", errors="replace"))


def main() -> int:
    ap = argparse.ArgumentParser(description="RDK mission lifecycle watcher")
    ap.add_argument("--host", default="192.168.0.107")
    ap.add_argument("--port", type=int, default=5081)
    ap.add_argument("--minutes", type=float, default=25.0)
    ap.add_argument("--poll-sec", type=float, default=12.0)
    ap.add_argument("--goal-file", default="test/intelligence/questionPrompt.txt")
    ap.add_argument("--ctx-size", type=int, default=4096, choices=[4096, 16384])
    ap.add_argument("--gnn", action="store_true", help="include GNN summary in pack")
    ap.add_argument("--skip-assign", action="store_true")
    args = ap.parse_args()

    base = f"http://{args.host}:{args.port}"
    goal_path = Path(__file__).resolve().parents[1] / args.goal_file
    goal = goal_path.read_text(encoding="utf-8").strip() if goal_path.is_file() else args.goal_file

    if not args.skip_assign:
        payload = {
            "goal": goal,
            "ctxSize": args.ctx_size,
            "contextPack": "full_and_summary",
            "includeGnnSummary": bool(args.gnn),
            "pressureMode": "asymptotic",
        }
        print(f"[assign] POST {base}/api/mission/assign goal_chars={len(goal)} gnn={args.gnn}")
        try:
            r = post(f"{base}/api/mission/assign", payload, timeout=120.0)
            print(json.dumps(r, ensure_ascii=False)[:500])
        except urllib.error.HTTPError as e:
            print(f"[assign] HTTP {e.code}: {e.read().decode('utf-8', errors='replace')[:400]}")
            return 1
        except Exception as e:
            print(f"[assign] failed: {e}")
            return 1

    deadline = time.time() + args.minutes * 60.0
    last_iter = None
    last_deliv = 0
    stall_ticks = 0

    print(f"[watch] polling every {args.poll_sec}s for {args.minutes} min")
    while time.time() < deadline:
        try:
            ms = get(f"{base}/api/mission/status")
            au = get(f"{base}/api/cognition/autonomy/status")
            lp = post(f"{base}/api/cognition/autonomy/loop", {"action": "status"}, timeout=30.0)
        except Exception as e:
            print(f"[poll] error: {e}")
            time.sleep(args.poll_sec)
            continue

        stats = (ms.get("result") or {}).get("stats") or {}
        mission = stats.get("mission") or {}
        deliverable = mission.get("deliverable") or ""
        iteration = (au.get("result") or {}).get("iteration")
        loop = lp.get("result") or {}
        running = loop.get("running")
        tick_count = loop.get("tickCount")

        deliv_len = len(deliverable)
        if last_iter is not None and iteration == last_iter:
            stall_ticks += 1
        else:
            stall_ticks = 0
        last_iter = iteration

        grew = deliv_len - last_deliv
        last_deliv = deliv_len

        print(
            f"iter={iteration} loop_running={running} ticks={tick_count} "
            f"state={mission.get('state')} pressure={stats.get('pressure')} "
            f"deliverable_chars={deliv_len} (+{grew}) stall_polls={stall_ticks}"
        )
        if stall_ticks >= 5 and deliv_len == 0:
            print("[warn] iteration frozen with zero deliverable — check loop thread / llama-server")
        if deliv_len > 0 and grew > 0:
            print(f"[ok] deliverable preview: {deliverable[-200:]!r}")

        time.sleep(args.poll_sec)

    print("[done]")
    return 0


if __name__ == "__main__":
    sys.exit(main())
