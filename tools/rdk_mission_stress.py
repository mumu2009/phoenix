#!/usr/bin/env python3
"""Mission lifecycle stress test with content-quality checks.

Assigns Helios (or custom goal), polls status, prints deliverable growth AND
samples of new text so we can verify output is real prose (not cache/meta/JSON).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

# Line-buffer stdout when piped (PowerShell Tee-Object).
if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(line_buffering=True, encoding="utf-8", errors="replace")
    except Exception:
        pass


def get(url: str, timeout: float = 60.0) -> dict:
    req = urllib.request.Request(url, method="GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", errors="replace"))


def post(url: str, payload: dict, timeout: float = 300.0) -> dict:
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url, data=data, method="POST", headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", errors="replace"))


META_PREFIXES = (
    "[cache]", "[llm-error]", "[auto-verify]", "[auto-complete]",
    "[tool:", "[parse-fail]", "[plan-refused]", "[box]",
)


def classify_tail(text: str) -> str:
    t = (text or "").strip()
    if not t:
        return "empty"
    for p in META_PREFIXES:
        if t.startswith(p):
            return f"meta:{p}"
    if t.startswith("{") and "}" in t[:200]:
        return "json-like"
    if t.startswith("**deliverable.md**") or t.startswith("```markdown"):
        return "wrapper"
    if re.search(r"^###\s+Chapter\b", t, re.M):
        return "heading-chaos"
    if re.search(r"^#+\s", t, re.M):
        return "markdown-heading"
    if re.search(r"\bChapter\s+\d+", t, re.I):
        return "chapter"
    if "Helios" in t or "Mars" in t:
        return "on-topic"
    non_ascii = sum(1 for c in t if ord(c) > 127)
    if len(t) >= 40 and non_ascii * 8 >= len(t):
        return "off-topic-lang"
    if re.search(r"szeptember|katedrális|történelem|Notre-Dame", t):
        return "off-topic-lang"
    if "root cause" in t.lower() and "key components" in t.lower():
        return "generic-boilerplate"
    if re.search(r"\[project name\]", t, re.I) or (
        re.search(r"\bModeling\b", t) and re.search(r"placeholder|project name", t, re.I)
    ):
        return "generic-boilerplate"
    # degenerate repetition heuristic
    words = t.split()
    if len(words) >= 8 and len(set(words)) <= max(3, len(words) // 4):
        return "degenerate-repeat"
    return "prose"


def main() -> int:
    ap = argparse.ArgumentParser(description="RDK mission stress + content audit")
    ap.add_argument("--host", default="192.168.0.107")
    ap.add_argument("--port", type=int, default=5080)
    ap.add_argument("--minutes", type=float, default=45.0)
    ap.add_argument("--poll-sec", type=float, default=30.0)
    ap.add_argument("--goal-file", default="test/intelligence/questionPrompt.txt")
    ap.add_argument("--ctx-size", type=int, default=4096)
    ap.add_argument(
        "--gnn",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="include GNN diffusion prior as optional modifier (default: on)",
    )
    ap.add_argument("--skip-assign", action="store_true")
    ap.add_argument("--warmup-min", type=float, default=20.0,
                    help="minutes before treating zero-growth as failure")
    ap.add_argument("--tick-budget-min", type=float, default=22.0,
                    help="expected max minutes per deliberator tick on RDK")
    ap.add_argument(
        "--abort-on-quality",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="stop immediately on off-topic / boilerplate / wrapper / "
             "heading-chaos / seam-repeat (default: on)",
    )
    args = ap.parse_args()

    base = f"http://{args.host}:{args.port}"
    goal_path = Path(__file__).resolve().parents[1] / args.goal_file
    goal = goal_path.read_text(encoding="utf-8").strip() if goal_path.is_file() else args.goal_file

    tick_stall_polls = max(20, int(args.tick_budget_min * 60 / args.poll_sec) + 4)

    print(f"=== stress test host={args.host} minutes={args.minutes} gnn={args.gnn} ===")

    if not args.skip_assign:
        payload = {
            "goal": goal,
            "ctxSize": args.ctx_size,
            "contextPack": "full_and_summary",
            "includeGnnSummary": bool(args.gnn),
            "pressureMode": "asymptotic",
        }
        print(f"[assign] goal_chars={len(goal)}")
        try:
            r = post(f"{base}/api/mission/assign", payload, timeout=300.0)
            mid = (r.get("result") or {}).get("mission", {}).get("id", "?")
            print(f"[assign] ok mission_id={mid}")
        except Exception as e:
            print(f"[assign] FAILED: {e}")
            return 1

    warmup_deadline = time.time() + args.warmup_min * 60.0
    deadline = time.time() + args.minutes * 60.0
    print(
        f"[watch] warmup={args.warmup_min}min total={args.minutes}min "
        f"poll={args.poll_sec}s tick_budget={args.tick_budget_min}min "
        f"(stall_polls={tick_stall_polls})"
    )
    last_iter = None
    last_ticks = None
    last_deliv = ""
    last_plan = ""
    stall_iter = 0
    stall_growth = 0
    growth_events = 0
    plan_events = 0
    samples: list[str] = []
    recent_chunk_lcs: list[str] = []
    quality_abort = False
    seeded = False

    def read_workspace_file(path: str) -> str:
        try:
            r = post(f"{base}/api/mission/file", {"action": "read", "path": path}, timeout=30.0)
        except Exception:
            return ""
        if not isinstance(r, dict):
            return ""
        body = r.get("content")
        if not isinstance(body, str):
            body = ((r.get("result") or {}) if isinstance(r.get("result"), dict) else {}).get("content", "")
        return body if isinstance(body, str) else ""

    while time.time() < deadline:
        try:
            ms = get(f"{base}/api/mission/status")
            au = get(f"{base}/api/cognition/autonomy/status")
            lp = post(f"{base}/api/cognition/autonomy/loop", {"action": "status"})
        except Exception as e:
            print(f"[poll] {e}")
            time.sleep(args.poll_sec)
            continue

        stats = (ms.get("result") or {}).get("stats") or {}
        mission = stats.get("mission") or {}
        deliverable = mission.get("deliverable") or ""
        file_deliv = read_workspace_file("deliverable.md")
        if len(file_deliv) > len(deliverable):
            deliverable = file_deliv
        plan_text = read_workspace_file("plan.md")
        iteration = (au.get("result") or {}).get("iteration")
        loop = lp.get("result") or {}
        running = loop.get("running")
        ticks = loop.get("tickCount")
        mid = (ms.get("result") or {}).get("defaultMissionId", "?")

        if not seeded:
            last_deliv = deliverable
            last_plan = plan_text
            seeded = True
            print(
                f"[seed] mission={mid} deliv={len(deliverable)} "
                f"plan={len(plan_text)} (skip counting existing body as growth)"
            )

        if last_iter is not None and iteration == last_iter:
            stall_iter += 1
        else:
            stall_iter = 0
        last_iter = iteration

        if last_ticks is not None and ticks == last_ticks:
            pass  # stall_growth tracks deliverable only
        last_ticks = ticks

        if plan_text and plan_text != last_plan:
            plan_events += 1
            print(f"[plan +{len(plan_text) - len(last_plan)}] plan.md now {len(plan_text)} chars")
            print(f"[plan body] {plan_text[:400]!r}")
            last_plan = plan_text

        grew = len(deliverable) - len(last_deliv)
        if grew > 0:
            growth_events += 1
            new_chunk = deliverable[len(last_deliv):]
            kind = classify_tail(new_chunk[-400:] if len(new_chunk) > 400 else new_chunk)
            prev_tail = last_deliv[-80:] if last_deliv else ""
            if (
                kind == "prose"
                and prev_tail
                and len(new_chunk) >= 40
                and new_chunk[:40] in last_deliv[-400:]
            ):
                kind = "seam-repeat"
            samples.append(kind)
            print(
                f"[growth +{grew}] kind={kind} | tail={new_chunk[-180:]!r}"
            )
            last_deliv = deliverable
            stall_growth = 0
            if args.abort_on_quality and kind in (
                "off-topic-lang",
                "generic-boilerplate",
                "wrapper",
                "heading-chaos",
                "seam-repeat",
                "degenerate-repeat",
            ):
                print(f"[FAIL] quality={kind} — stopping immediately")
                quality_abort = True
                break
            recent_chunk_lcs.append(new_chunk.lower())
            recent_chunk_lcs = recent_chunk_lcs[-3:]
            if (
                args.abort_on_quality
                and len(recent_chunk_lcs) == 3
                and all("knowledge base" in c for c in recent_chunk_lcs)
            ):
                print("[FAIL] quality=same-section-spin — last 3 chunks stay on knowledge base")
                samples.append("same-section-spin")
                quality_abort = True
                break
        else:
            stall_growth += 1

        print(
            f"mission={mid} iter={iteration} running={running} ticks={ticks} "
            f"state={mission.get('state')} deliv={len(deliverable)} "
            f"plan={len(plan_text)} stall_iter={stall_iter} stall_growth={stall_growth}"
        )

        past_warmup = time.time() > warmup_deadline
        if past_warmup and not running and len(deliverable) < 500:
            print("[FAIL] loop stopped with almost no deliverable after warmup")
            break
        if (
            past_warmup
            and not running
            and stall_iter >= tick_stall_polls
            and len(deliverable) < 2000
        ):
            print("[FAIL] loop idle too long without meaningful deliverable")
            break
        if stall_growth >= tick_stall_polls and running:
            print(
                f"[WARN] deliverable unchanged for ~{args.tick_budget_min}min "
                f"while loop still running (LLM may be inferring)"
            )
        elif stall_growth >= tick_stall_polls and not running:
            print("[WARN] deliverable stalled and loop not running")

        time.sleep(args.poll_sec)

    print("\n=== SUMMARY ===")
    print(f"final_deliverable_chars={len(last_deliv)}")
    print(f"growth_events={growth_events}")
    print(f"plan_events={plan_events}")
    print(f"content_kinds={samples}")
    if last_plan:
        print(f"final_plan:\n{last_plan}")
    else:
        print("final_plan: (empty — model did not self-outline)")
    if last_deliv:
        print(f"final_tail:\n{last_deliv[-1500:]}")
    else:
        print("final_tail: (empty)")

    ok = len(last_deliv) >= 650 and (
        growth_events >= 2 or (growth_events >= 1 and plan_events >= 1)
    )
    degenerate = samples.count("degenerate-repeat")
    if degenerate >= max(1, growth_events // 2) and growth_events:
        print(f"[QUALITY] too many degenerate-repeat chunks ({degenerate})")
        ok = False
    off = samples.count("off-topic-lang")
    if off > 0:
        print(f"[QUALITY] off-topic language drift chunks ({off})")
        ok = False
    generic = samples.count("generic-boilerplate")
    if generic > 0:
        print(f"[QUALITY] generic-boilerplate chunks ({generic})")
        ok = False
    for bad in ("wrapper", "heading-chaos", "seam-repeat", "same-section-spin"):
        n = samples.count(bad)
        if n > 0:
            print(f"[QUALITY] {bad} chunks ({n})")
            ok = False
    if quality_abort:
        print("[QUALITY] aborted on first quality failure")
        ok = False
    print(f"verdict={'PASS' if ok else 'NEEDS_DEBUG'}")
    return 0 if ok else 2


if __name__ == "__main__":
    sys.exit(main())
