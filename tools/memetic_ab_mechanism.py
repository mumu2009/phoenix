#!/usr/bin/env python3
"""memetic_ab_mechanism.py - mechanism (non-quality) metrics for the memetic A/B.

Reads one or more arm directories produced by build/tmp/memetic_ab_run*.ps1:
  <arm>/logs/stdout.log            (producer / tick / rows / genome lines)
  <arm>/meme_sets/<scope>.jsonl    (v2 full FrameMemeSet artifacts, optional)
  <arm>/mission_workspace/mab-XX/deliverable.md  (ticks fallback)

Mechanism metrics (the things the degenerate v1 failed):
  coverage       : missions with a producer tick, ticks with a set / genome ticks
  hits           : distribution (mean/p50/min/max/distinct values)
  specificity    : distinct top ids per mission, global distinct, dominant share,
                   within-mission top1 Jaccard, cross-mission top1 Jaccard,
                   cross-mission top5 set Jaccard, mean weight entropy / top share

Usage: python tools/memetic_ab_mechanism.py <arm_dir> [<arm_dir> ...] [--json out.json]
"""
import json
import math
import os
import re
import statistics as st
import sys
from collections import Counter, defaultdict

PRODUCER = re.compile(r"\[io-decomp\] meme producer id=(?P<id>\S+) hits=(?P<hits>\d+) top=(?P<top>\S+)")
TICK = re.compile(r"\[io-decomp\] meme producer tick scope=(?P<scope>\S+) tick=(?P<tick>\d+) hits=(?P<hits>\d+) top=(?P<top>\S+)")
ROWS = re.compile(r"\[io-decomp\] unit-rows from memeSet n=(?P<n>\d+) dim=(?P<dim>\d+)")
GENOME = re.compile(r"\[mission-genome\] scope=(?P<scope>\S+)")
MISSION = re.compile(r"^mab-\d+$")


def read_lines(arm):
    logs = os.path.join(arm, "logs")
    for n in ("stdout.log", "gateway.log", "runtime_debug.log"):
        p = os.path.join(logs, n)
        if os.path.isfile(p) and os.path.getsize(p) > 0:
            try:
                return open(p, "r", encoding="utf-8", errors="replace").read().splitlines()
            except OSError:
                pass
    return []


def load_sets(arm):
    """scope -> [ {tick, hits:[...]} ] from meme_sets/*.jsonl."""
    out = {}
    d = os.path.join(arm, "meme_sets")
    if not os.path.isdir(d):
        return out
    for name in sorted(os.listdir(d)):
        if not name.endswith(".jsonl"):
            continue
        scope = name[:-6]
        rows = []
        try:
            for line in open(os.path.join(d, name), "r", encoding="utf-8", errors="replace"):
                line = line.strip()
                if not line:
                    continue
                try:
                    rows.append(json.loads(line))
                except ValueError:
                    continue
        except OSError:
            continue
        out[scope] = rows
    return out


def entropy(weights):
    s = sum(weights)
    if s <= 0:
        return 0.0
    h = 0.0
    for w in weights:
        p = w / s
        if p > 0:
            h -= p * math.log2(p)
    return h


def jaccard(a, b):
    if not a and not b:
        return 1.0
    return len(a & b) / max(1, len(a | b))


def analyse(arm):
    lines = read_lines(arm)
    sets = load_sets(arm)
    # log events
    mission_ticks = defaultdict(int)       # genome lines per mission
    tick_events = defaultdict(list)        # v2 tick lines
    pending_producer = []                  # v1 fallback attribution
    producer_by_mission = defaultdict(list)
    rows_by_mission = defaultdict(list)
    for line in lines:
        m = TICK.search(line)
        if m:
            scope = m.group("scope")
            if MISSION.match(scope):
                tick_events[scope].append(
                    {"tick": int(m.group("tick")), "hits": int(m.group("hits")),
                     "top": m.group("top")})
            continue
        m = PRODUCER.search(line)
        if m:
            pending_producer.append({"hits": int(m.group("hits")), "top": m.group("top")})
            continue
        m = ROWS.search(line)
        if m:
            pending_producer.append({"rows": int(m.group("n")), "dim": int(m.group("dim"))})
            continue
        m = GENOME.search(line)
        if m:
            scope = m.group("scope")
            if MISSION.match(scope):
                mission_ticks[scope] += 1
                for ev in pending_producer:
                    if "top" in ev:
                        producer_by_mission[scope].append(ev)
                    elif "rows" in ev:
                        rows_by_mission[scope].append(ev["rows"])
                pending_producer = []
    missions = sorted(m for m in mission_ticks if MISSION.match(m))
    if not missions:
        missions = sorted(s for s in sets if MISSION.match(s))
    # merge artifacts + log ticks per mission
    per_mission = {}
    for mid in missions:
        ticks = mission_ticks.get(mid, 0)
        art = sets.get(mid, [])
        if art:
            hit_counts = [len(r.get("hits") or []) for r in art]
            tops = [(r.get("hits") or [{}])[0].get("memeId", "-") if (r.get("hits") or []) else "-"
                    for r in art]
            weights_per_tick = [[float(h.get("weight", 0.0)) for h in (r.get("hits") or [])]
                                for r in art]
            top_sets = [set(h.get("memeId") for h in (r.get("hits") or [])[:5]) for r in art]
            coverage_ticks = len(art)
        else:
            ev = tick_events.get(mid) or [{"hits": h["hits"], "top": h["top"]}
                                          for h in producer_by_mission.get(mid, [])]
            hit_counts = [e["hits"] for e in ev]
            tops = [e["top"] for e in ev]
            weights_per_tick = []
            top_sets = []
            coverage_ticks = len(ev)
        distinct_tops = len(set(t for t in tops if t != "-"))
        jac = (sum(1 for a, b in zip(tops, tops[1:]) if a == b) / (len(tops) - 1)) if len(tops) > 1 else None
        top1 = Counter(t for t in tops if t != "-").most_common(1)[0][0] if distinct_tops else None
        per_mission[mid] = {
            "genome_ticks": ticks,
            "ticks_with_set": coverage_ticks,
            "coverage_rate": round(coverage_ticks / ticks, 3) if ticks else None,
            "hits": hit_counts,
            "hits_mean": round(st.mean(hit_counts), 2) if hit_counts else None,
            "distinct_top": distinct_tops,
            "top1": top1,
            "within_top1_jaccard": round(jac, 3) if jac is not None else None,
            "top1_share_mean": round(st.mean([max(w) if w else 0.0 for w in weights_per_tick]), 3)
            if weights_per_tick else None,
            "entropy_mean": round(st.mean([entropy(w) for w in weights_per_tick]), 3)
            if weights_per_tick else None,
            "top_sets": [sorted(s) for s in top_sets],
        }
    # global specificity
    all_tops = [pm["top1"] for pm in per_mission.values() if pm["top1"]]
    top_counts = Counter(all_tops)
    pairs = [(a, b) for i, a in enumerate(all_tops) for b in all_tops[i + 1:]]
    cross_top1 = (sum(1 for a, b in pairs if a == b) / len(pairs)) if pairs else None
    cross_top5 = None
    if all(pm["top_sets"] for pm in per_mission.values()):
        tp = []
        mids = list(per_mission)
        for i, a in enumerate(mids):
            for b in mids[i + 1:]:
                sa = set(per_mission[a]["top_sets"][0]) if per_mission[a]["top_sets"] else set()
                sb = set(per_mission[b]["top_sets"][0]) if per_mission[b]["top_sets"] else set()
                tp.append(jaccard(sa, sb))
        cross_top5 = round(st.mean(tp), 3) if tp else None
    hits_all = [h for pm in per_mission.values() for h in pm["hits"]]
    summary = {
        "arm_dir": os.path.abspath(arm),
        "missions": len(per_mission),
        "missions_with_any_set": sum(1 for pm in per_mission.values() if pm["ticks_with_set"] > 0),
        "missions_with_any_hits": sum(1 for pm in per_mission.values() if any(h > 0 for h in pm["hits"])),
        "ticks_with_sets_total": sum(pm["ticks_with_set"] for pm in per_mission.values()),
        "genome_ticks_total": sum(pm["genome_ticks"] for pm in per_mission.values()),
        "tick_coverage": round(sum(pm["ticks_with_set"] for pm in per_mission.values())
                               / max(1, sum(pm["genome_ticks"] for pm in per_mission.values())), 3),
        "hits_mean": round(st.mean(hits_all), 2) if hits_all else None,
        "hits_p50": sorted(hits_all)[len(hits_all) // 2] if hits_all else None,
        "hits_min": min(hits_all) if hits_all else None,
        "hits_max": max(hits_all) if hits_all else None,
        "distinct_hit_values": sorted(set(hits_all)),
        "distinct_top_global": len(top_counts),
        "dominant_top_share": round(max(top_counts.values()) / len(all_tops), 3) if all_tops else None,
        "cross_mission_top1_jaccard": round(cross_top1, 3) if cross_top1 is not None else None,
        "cross_mission_top5_jaccard": cross_top5,
        "per_mission": per_mission,
    }
    return summary


def fmt(s):
    print("arm:", os.path.basename(s["arm_dir"]))
    print("  missions_with_sets=%d/8  ticks_with_sets=%d/%d  tick_coverage=%s"
          % (s["missions_with_any_set"], s["ticks_with_sets_total"],
             s["genome_ticks_total"], s["tick_coverage"]))
    print("  hits mean/p50/min/max=%s/%s/%s/%s  distinct_hit_values=%s"
          % (s["hits_mean"], s["hits_p50"], s["hits_min"], s["hits_max"],
             s["distinct_hit_values"]))
    print("  distinct_top_global=%s  dominant_top_share=%s  cross_mission_top1_jaccard=%s  cross_mission_top5_jaccard=%s"
          % (s["distinct_top_global"], s["dominant_top_share"],
             s["cross_mission_top1_jaccard"], s["cross_mission_top5_jaccard"]))
    for mid, pm in s["per_mission"].items():
        print("    %s ticks=%d sets=%d cov=%s hits=%s distinct_top=%s within_jac=%s top1_share=%s ent=%s"
              % (mid, pm["genome_ticks"], pm["ticks_with_set"], pm["coverage_rate"],
                 pm["hits"][:8], pm["distinct_top"], pm["within_top1_jaccard"],
                 pm["top1_share_mean"], pm["entropy_mean"]))


def main():
    argv = sys.argv[1:]
    jout = None
    if "--json" in argv:
        i = argv.index("--json")
        jout = argv[i + 1]
        argv = argv[:i] + argv[i + 2:]
    args = [a for a in argv if not a.startswith("--")]
    if not args:
        print(__doc__)
        return 2
    out = {"arms": [analyse(a) for a in args]}
    for s in out["arms"]:
        fmt(s)
    if jout:
        json.dump(out, open(jout, "w", encoding="utf-8"), indent=1)
        print("wrote", jout)
    return 0


if __name__ == "__main__":
    sys.exit(main())
