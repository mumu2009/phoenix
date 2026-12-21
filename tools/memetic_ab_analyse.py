#!/usr/bin/env python3
"""memetic_ab_analyse.py — analyse the isolated memetic A/B arms.

Reads   : <root>/OFF-r*/  and  <root>/ON-r*/   (memetic_ab_run.ps1 layout)
Parses  : logs/stdout.log (+ runtime_debug.log/gateway.log), mission_workspace,
          final_status.json, outline-*.json, status.jsonl
Writes  : <root>/summary.json, <root>/per_mission.csv
Prints  : per-arm tables + paired comparison + honest verdict.

Attribution rule (verified on prior run logs):
  a `[io-decomp] meme producer ...` / `[io-decomp] unit-rows from memeSet ...`
  block belongs to the mission named by the NEXT `[mission-genome] scope=<id>`
  line.  OFF arms emit no such lines (flag-gated byte-identical legacy path).
"""

import csv
import json
import math
import os
import re
import statistics as st
import sys
from collections import defaultdict

PRODUCER_RE = re.compile(r"\[io-decomp\] meme producer id=(?P<id>\S+) hits=(?P<hits>\d+) top=(?P<top>[^\s\[]+)")
ROWS_RE = re.compile(r"\[io-decomp\] unit-rows from memeSet n=(?P<n>\d+) dim=(?P<dim>\d+)")
GENOME_RE = re.compile(r"\[mission-genome\] scope=(?P<scope>\S+)")
MEME_ID_RE = re.compile(r"^meme_[0-9A-Fa-f]{40}$")


def read_lines(paths):
    out = []
    for p in paths:
        if not os.path.isfile(p):
            continue
        try:
            with open(p, "r", encoding="utf-8", errors="replace") as f:
                for line in f:
                    out.append(line.rstrip("\n"))
        except OSError:
            pass
    return out


def read_verify(arm_dir):
    vp = os.path.join(arm_dir, "arm_verify.json")
    if os.path.isfile(vp):
        try:
            return json.load(open(vp, encoding="utf-8-sig"))
        except Exception:
            pass
    # fallback for runs made before the verify file existed
    logs = os.path.join(arm_dir, "logs")
    c = []
    for n in ("stdout.log", "gateway.log", "runtime_debug.log"):
        p = os.path.join(logs, n)
        if os.path.isfile(p):
            c = open(p, encoding="utf-8", errors="replace").read().splitlines()
            if c:
                break
    def cnt(pat):
        return sum(1 for l in c if pat in l)
    return {"derived": True,
            "banner_lines": cnt("[io-decomp] enabled"),
            "producer_lines": cnt("[io-decomp] meme producer"),
            "rows_lines": cnt("unit-rows from memeSet"),
            "genome_lines": cnt("[mission-genome]"),
            "decomp_lines_total": cnt("[io-decomp]")}


def rep_index(name):
    import re as _re
    m = _re.search(r"-r(\d+)$", name)
    return int(m.group(1)) if m else 0


def pick_arms(root):
    import os as _os
    out = {}
    for name in ("OFF", "ON"):
        ds = [d for d in _os.listdir(root) if d.upper().startswith((name + "-r").upper())]
        ds = sorted(ds, key=rep_index)
        if not ds:
            continue
        # latest rep is primary; keep earlier ON reps as supplementary
        out[name + "_all"] = [_os.path.join(root, d) for d in ds]
        out[name] = _os.path.join(root, ds[-1])
    return out


def parse_arm(arm_dir):
    mission_ids = {"mab-%02d" % i for i in range(8)}
    logs = os.path.join(arm_dir, "logs")
    # Pick ONE primary log (stdout.log in this harness) to avoid double-counting
    # duplicate lines that the app may also mirror into gateway.log/runtime_debug.log.
    cand = [os.path.join(logs, n) for n in ("stdout.log", "gateway.log", "runtime_debug.log")]
    best, best_n = None, -1
    for p in cand:
        if not os.path.isfile(p):
            continue
        try:
            n = sum(1 for _ in open(p, "r", encoding="utf-8", errors="replace"))
        except OSError:
            continue
        score = n
        if score > best_n:
            best, best_n = p, score
    lines = read_lines([best] if best else [])
    events = defaultdict(lambda: {"ticks": 0, "hits": [], "rows": [], "tops": []})
    pending = []
    for line in lines:
        m = PRODUCER_RE.search(line)
        if m:
            pending.append(("producer", m.groupdict()))
            continue
        m = ROWS_RE.search(line)
        if m:
            pending.append(("rows", m.groupdict()))
            continue
        m = GENOME_RE.search(line)
        if m:
            scope = m.group("scope")
            if scope in mission_ids:
                ev = events[scope]
                ev["ticks"] += 1
                for kind, d in pending:
                    if kind == "producer":
                        ev["hits"].append(int(d["hits"]))
                        ev["tops"].append(d["top"])
                    else:
                        ev["rows"].append(int(d["n"]))
            pending = []
    # deliverables
    deliv_dir = None
    for cand in (os.path.join(arm_dir, "cwd", "runtime_store", "mission_workspace"),
                 os.path.join(arm_dir, "mission_workspace"),
                 os.path.join(arm_dir, "state", "mission_workspace")):
        if os.path.isdir(cand):
            deliv_dir = cand
            break
    missions = {}
    for mid in sorted(mission_ids):
        path = os.path.join(deliv_dir, mid, "deliverable.md") if deliv_dir else None
        text = ""
        if path and os.path.isfile(path):
            text = open(path, "r", encoding="utf-8", errors="replace").read()
        missions[mid] = {"deliverable": text, **events.get(mid, {"ticks": 0, "hits": [], "rows": [], "tops": []})}
    final = {}
    fp = os.path.join(arm_dir, "final_status.json")
    if os.path.isfile(fp):
        try:
            final = json.load(open(fp, encoding="utf-8-sig"))
        except Exception:
            final = {}
    outlines = {}
    for i in range(8):
        op = os.path.join(arm_dir, "outline-%02d.json" % i)
        if os.path.isfile(op):
            try:
                outlines[i] = json.load(open(op, encoding="utf-8-sig"))
            except Exception:
                pass
    final_missions = {}
    try:
        for m in (final.get("result", {}) or {}).get("missions", []) or []:
            mid = m.get("id")
            st = m.get("stats", {}) or {}
            mm = st.get("mission", {}) or {}
            if mid:
                final_missions[mid] = {
                    "deliverable": mm.get("deliverable") or "",
                    "state": mm.get("state"),
                    "workMs": st.get("workMs") or mm.get("workMs"),
                }
    except Exception:
        final_missions = {}
    return {"dir": arm_dir, "missions": missions, "final": final,
            "final_missions": final_missions, "outlines": outlines}


# ---------------------------------------------------------------------------
# deterministic blind rubric (no LLM)
# ---------------------------------------------------------------------------

STOP = set("a an the and or of to in on for with without by from as at is are was were be been "
           "it its this that these those you your we our they their he she his her not no but "
           "do does did can could should would may might will write explain describe summarise "
           "summarize give list step steps section sections words word short".split())


def keywords(goal):
    toks = re.findall(r"[a-z]{4,}", goal.lower())
    return [t for t in toks if t not in STOP]


def rubric(text, goal):
    if not text:
        return {"score": 0.0, "chars": 0, "paras": 0, "headings": 0,
                "repetition": 1.0, "kw_coverage": 0.0, "done": False}
    chars = len(text)
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    paras = len([l for l in lines if not l.startswith("#") and len(l) > 40])
    headings = len([l for l in lines if l.startswith("#")]) + \
        len([l for l in lines if re.match(r"^(\d+[.)]|[IVX]+\.)\s+\S", l)])
    sents = [s for s in re.split(r"[.!?]\s+", text.lower()) if len(s) > 15]
    words = re.findall(r"[a-z']+", text.lower())
    fours = [tuple(words[i:i + 4]) for i in range(max(0, len(words) - 3))]
    rep = 1.0 - (len(set(fours)) / len(fours)) if fours else 0.0
    kws = keywords(goal)
    cov = sum(1 for k in kws if k in text.lower()) / max(1, len(kws))
    done = ("[done]" in text.lower()) or ("[DONE]" in text)
    score = 0.0
    score += 2.0 if chars >= 800 else (1.0 if chars >= 400 else 0.0)
    score += 1.0 if chars >= 1200 else 0.0
    score += 2.0 if headings >= 3 else (1.0 if headings >= 1 else 0.0)
    score += 1.0 if headings >= 6 else 0.0
    score += 2.0 if paras >= 5 else (1.0 if paras >= 2 else 0.0)
    score += 1.0 if rep <= 0.35 else 0.0
    score += 1.0 if cov >= 0.4 else 0.0
    score += 1.0 if done else 0.0
    return {"score": round(min(10.0, score), 2), "chars": chars, "paras": paras,
            "headings": headings, "repetition": round(rep, 3),
            "kw_coverage": round(cov, 3), "done": done}


GOALS = [
    "Write a 1200-word structured guide to the nitrogen cycle, with sections and examples.",
    "Explain how TCP congestion control works, with a short history and three concrete cases.",
    "Write a 1200-word briefing on the history of the Byzantine theme system, with sources.",
    "Describe the gut microbiome and dopamine synthesis in 1200 words, structured with headings.",
    "Write a 1200-word tutorial on Kalman filters with derivation steps and a worked example.",
    "Summarise the TLS 1.3 handshake (RFC 8446) in 1200 words with a step list.",
    "Write a 1200-word review of the Dunning-Kruger replication record, with caveats.",
    "Explain the invention of the printing press and its effects, 1200 words, with sections.",
]


# ---------------------------------------------------------------------------
# statistics
# ---------------------------------------------------------------------------

def mean(xs):
    xs = [x for x in xs if x is not None]
    return st.mean(xs) if xs else None


def sd(xs):
    xs = [x for x in xs if x is not None]
    return st.stdev(xs) if len(xs) > 1 else 0.0


def bootstrap_ci(diffs, n=2000, seed=7):
    import random
    rng = random.Random(seed)
    if not diffs:
        return [None, None]
    ds = []
    for _ in range(n):
        ds.append(st.mean([diffs[rng.randrange(len(diffs))] for _ in diffs]))
    ds.sort()
    return [round(ds[int(0.025 * n)], 3), round(ds[int(0.975 * n)], 3)]


def sign_test(diffs):
    pos = sum(1 for d in diffs if d > 0)
    neg = sum(1 for d in diffs if d < 0)
    n = pos + neg
    if n == 0:
        return 1.0, pos, neg
    k = min(pos, neg)
    tail = sum(math.comb(n, i) for i in range(0, k + 1)) / (2 ** n)
    return round(min(1.0, 2 * tail), 4), pos, neg


def arm_metrics(arm):
    rows = []
    for i, mid in enumerate(sorted(arm["missions"])):
        m = arm["missions"][mid]
        fm = (arm.get("final_missions") or {}).get(mid, {})
        text = m["deliverable"]
        if len(fm.get("deliverable") or "") > len(text):
            text = fm["deliverable"]
        r = rubric(text, GOALS[i])
        # outline metrics (result.outline is a numbered string).  o_overlap is
        # an OUTLINE-SIDE goal-keyword manipulation check, not deliverable
        # adherence; keep the old key as an alias for older JSON consumers.
        o_items, o_overlap = 0, None
        try:
            o = arm.get("outlines", {}).get(i, {})
            outline_txt = ((o.get("result", {}) or {}).get("outline") or "")
            lines = [l.strip() for l in outline_txt.splitlines() if re.match(r"^\d+[.)]\s", l.strip())]
            o_items = len(lines)
            if lines:
                kws = keywords(GOALS[i])
                o_overlap = round(sum(1 for l in lines if any(k in l.lower() for k in kws)) / len(lines), 3)
        except Exception:
            pass
        hits = m["hits"] or []
        rows_n = m["rows"] or []
        tops = m["tops"] or []
        jac = (sum(1 for a, b in zip(tops, tops[1:]) if a == b) / (len(tops) - 1)) if len(tops) > 1 else None
        rows.append({
            "mission": mid, "idx": i,
            "ticks": m["ticks"],
            "producer_lines": len(hits),
            "hits_mean": round(mean(hits), 2) if hits else None,
            "hits_p50": sorted(hits)[len(hits) // 2] if hits else None,
            "hits_max": max(hits) if hits else None,
            "rows_mean": round(mean(rows_n), 2) if rows_n else None,
            "rows_gt0_rate": round(sum(1 for n in rows_n if n > 0) / len(rows_n), 3) if rows_n else None,
            "distinct_top": len(set(tops)),
            "top1_jaccard": round(jac, 3) if jac is not None else None,
            "top_ids": tops, "hit_list": hits,
            "resolvable_rate": round(sum(1 for t in tops if MEME_ID_RE.match(t)) / len(tops), 3) if tops else None,
            **r,
            "chars_per_tick": round(r["chars"] / max(1, m["ticks"]), 1) if m["ticks"] else None,
            "workMs": fm.get("workMs"),
            "state": fm.get("state"),
            "outline_items": o_items,
            "outline_overlap": o_overlap,
            "outline_goal_keyword_overlap": o_overlap,
        })
    return rows


def summarise(arm, rows):
    def agg(key):
        vals = [r[key] for r in rows if r.get(key) is not None]
        return {"mean": round(mean(vals), 3) if vals else None, "sd": round(sd(vals), 3) if vals else None, "n": len(vals)}
    return {
        "dir": arm["dir"],
        "producer_active": any(r["producer_lines"] for r in rows),
        "ticks": agg("ticks"), "hits_mean": agg("hits_mean"), "hits_p50": agg("hits_p50"),
        "rows_mean": agg("rows_mean"), "rows_gt0_rate": agg("rows_gt0_rate"),
        "distinct_top": agg("distinct_top"), "top1_jaccard": agg("top1_jaccard"),
        "resolvable_rate": agg("resolvable_rate"),
        "chars": agg("chars"), "rubric": agg("score"), "paras": agg("paras"),
        "headings": agg("headings"), "repetition": agg("repetition"),
        "kw_coverage": agg("kw_coverage"), "done_rate": round(sum(1 for r in rows if r["done"]) / len(rows), 3),
        "chars_per_tick": agg("chars_per_tick"), "outline_items": agg("outline_items"),
        "outline_overlap": agg("outline_overlap"),
        "outline_goal_keyword_overlap": agg("outline_goal_keyword_overlap"),
        "workMs": agg("workMs"),
    }


def paired(a_rows, b_rows, keys):
    out = {}
    for k in keys:
        da = [r[k] for r in a_rows]
        db = [r[k] for r in b_rows]
        diffs = [round(x - y, 4) for x, y in zip(da, db) if x is not None and y is not None]
        if not diffs:
            out[k] = {"n": 0, "mean_diff": None, "ci95": [None, None], "sign_p": None}
            continue
        p, pos, neg = sign_test(diffs)
        out[k] = {"n": len(diffs), "mean_a": round(mean(da), 3), "mean_b": round(mean(db), 3),
                  "mean_diff": round(mean(diffs), 3), "sd_diff": round(sd(diffs), 3),
                  "ci95": bootstrap_ci(diffs), "sign_p": p, "pos": pos, "neg": neg}
    return out


def u_proxies(arm):
    """Text-side surrogates for U1/U3; U2 via mission-cluster NMI; U4 unsupported."""
    import random
    seq = []
    rows = []
    for i, mid in enumerate(sorted(arm["missions"])):
        m = arm["missions"][mid]
        seq.extend([(mid, t, n) for t, n in zip(m["tops"], m["rows"])])
        rows.append((mid, m["hits"], m["rows"], m["tops"]))
    out = {"U1_top_persistence": None, "U1_majority": None, "U1_chance": None,
           "U3_delta_accuracy": None, "U2_nmi_cluster": None, "U4": "unsupported"}
    # U1: predict next top id from previous within a mission
    hits = tot = 0
    all_top = [t for (_, m) in arm["missions"].items() for t in m["tops"]]
    freq = defaultdict(int)
    for t in all_top:
        freq[t] += 1
    majority = max(freq, key=freq.get) if freq else None
    maj = maj_tot = 0
    for mid, m in arm["missions"].items():
        for a, b in zip(m["tops"], m["tops"][1:]):
            tot += 1
            hits += 1 if a == b else 0
            maj_tot += 1
            maj += 1 if b == majority else 0
    if tot:
        out["U1_top_persistence"] = round(hits / tot, 3)
        out["U1_majority"] = round(maj / maj_tot, 3)
        out["U1_chance"] = round(1.0 / max(1, len(set(all_top))), 3)
    # U3: forward vs reversed tick pairs: feature = (Δrows sign, Δhits sign), rule accuracy
    pairs = []
    for mid, m in arm["missions"].items():
        for t in range(len(m["rows"]) - 1):
            da = m["rows"][t + 1] - m["rows"][t]
            db = m["hits"][t + 1] - m["hits"][t] if t + 1 < len(m["hits"]) else 0
            pairs.append((da, db))
    if pairs:
        # a trivial "time arrow": set size grows more often than it shrinks?
        grow = sum(1 for da, _ in pairs if da > 0)
        shrink = sum(1 for da, _ in pairs if da < 0)
        total = grow + shrink
        out["U3_delta_accuracy"] = round(max(grow, shrink) / total, 3) if total else None
        out["U3_note"] = "proxy only: imbalance of row-count changes; not a trained classifier"
    # U2: NMI between mission label and KMeans clusters over per-tick feature vectors
    try:
        import numpy as np
        from sklearn.cluster import KMeans
        from sklearn.metrics import normalized_mutual_info_score as nmi
        feats, labels = [], []
        for i, mid in enumerate(sorted(arm["missions"])):
            m = arm["missions"][mid]
            for t in range(min(len(m["rows"]), len(m["hits"]))):
                feats.append([m["rows"][t], m["hits"][t],
                              len(m["tops"][t]) if t < len(m["tops"]) else 0])
                labels.append(i)
        if len(set(labels)) > 1 and len(feats) >= 8:
            X = np.asarray(feats, float)
            k = min(8, len(feats))
            cl = KMeans(n_clusters=k, random_state=7, n_init=10).fit_predict(X)
            out["U2_nmi_cluster"] = round(float(nmi(labels, cl)), 3)
            out["U2_note"] = "NMI(mission, kmeans over per-tick (rows,hits)) — environment-separability surrogate"
    except Exception as exc:  # noqa: BLE001
        out["U2_note"] = "unavailable: %s" % exc
    return out


def main():
    root = sys.argv[1] if len(sys.argv) > 1 else "runtime_store/memetic_eval/20261121T1228"
    root = os.path.abspath(root)
    picked = pick_arms(root)
    arms, verifies = {}, {}
    for name in ("OFF", "ON"):
        ds = picked.get(name + "_all") or []
        if not ds:
            print("missing arm", name)
            continue
        # prefer the newest dir whose verify is valid (or has no verify file at all)
        chosen = None
        for d in reversed(ds):
            # never treat an in-progress arm dir (no final_status / empty stdout) as data
            fs = os.path.join(d, "final_status.json")
            so = os.path.join(d, "logs", "stdout.log")
            if not (os.path.isfile(fs) and os.path.isfile(so) and os.path.getsize(so) > 0):
                continue
            v = read_verify(d)
            valid = v.get("valid", None)
            if valid is True or valid is None:
                chosen = d
                verifies[name] = v
                break
        if chosen is None:
            chosen = ds[-1]
            verifies[name] = read_verify(chosen)
        arms[name] = parse_arm(chosen)
        arms[name]["verify"] = verifies[name]
        supp = []
        for d in ds:
            if os.path.abspath(d) == os.path.abspath(chosen):
                continue
            v = read_verify(d)
            supp.append({"dir": os.path.abspath(d), "verify": v,
                         "producer_lines": v.get("producer_lines")})
        if supp:
            arms[name]["supplementary"] = supp
    rows, summaries, uprox = {}, {}, {}
    for name, arm in arms.items():
        rows[name] = arm_metrics(arm)
        summaries[name] = summarise(arm, rows[name])
        uprox[name] = u_proxies(arm)
    complete = {}
    for name in summaries:
        mm = summaries[name]
        v = verifies.get(name, {})
        ok = bool((mm["chars"]["mean"] or 0) > 0 and (mm["ticks"]["mean"] or 0) > 0)
        if name == "ON":
            ok = ok and (v.get("banner_lines", 0) >= 1) and (v.get("producer_lines", 0) >= 1)
        if name == "OFF":
            ok = ok and (v.get("decomp_lines_total", 0) == 0)
        complete[name] = ok
    keys = ["ticks", "hits_mean", "rows_mean", "distinct_top", "top1_jaccard",
            "chars", "chars_per_tick", "score", "paras", "headings", "repetition",
            "kw_coverage", "outline_items", "outline_overlap",
            "outline_goal_keyword_overlap"]
    comp = (paired(rows["ON"], rows["OFF"], keys)
            if ("ON" in rows and "OFF" in rows and complete.get("ON") and complete.get("OFF")) else {})
    supp_paired = {}
    try:
        if "OFF" in rows:
            for d in (picked.get("ON_all") or []):
                if arms.get("ON") and os.path.abspath(d) == os.path.abspath(arms["ON"]["dir"]):
                    continue
                fs = os.path.join(d, "final_status.json")
                so = os.path.join(d, "logs", "stdout.log")
                if not (os.path.isfile(fs) and os.path.isfile(so) and os.path.getsize(so) > 0):
                    continue
                a2 = parse_arm(d)
                r2 = arm_metrics(a2)
                if (mean([x["chars"] for x in r2]) or 0) <= 0:
                    continue
                supp_paired[os.path.basename(d)] = {
                    "verify": read_verify(d),
                    "paired_vs_OFF": paired(r2, rows["OFF"], keys),
                }
    except Exception as exc:  # noqa: BLE001
        supp_paired = {"_error": str(exc)}

    on_rows = rows.get("ON", [])
    all_tops = [t for r in on_rows for t in (r.get("top_ids") or [])]
    from collections import Counter as _C
    top_counts = _C(all_tops)
    coverage = {
        "missions_with_producer": sum(1 for r in on_rows if r["producer_lines"] > 0),
        "producer_coverage": round(sum(1 for r in on_rows if r["producer_lines"] > 0) / max(1, len(on_rows)), 3),
        "producer_lines_total": sum(r["producer_lines"] for r in on_rows),
        "distinct_top_ids_global": len(set(all_tops)),
        "dominant_top_share": round(max(top_counts.values()) / len(all_tops), 3) if all_tops else None,
        "distinct_hits_values": sorted(set(x for r in on_rows for x in (r.get("hit_list") or []))),
        "missions_with_rows": sum(1 for r in on_rows if (r.get("rows_mean") or 0) > 0),
    }
    summary = {
        "root": root,
        "coverage_evidence": coverage,
        "complete_arms": complete,
        "verify": verifies,
        "supplementary_runs": {n: a.get("supplementary") for n, a in arms.items() if a.get("supplementary")},
        "supplementary_paired": supp_paired,
        "arms": summaries,
        "proxies": uprox,
        "paired_ON_vs_OFF": comp,
        "goals": GOALS,
        "per_mission": rows,
        "caveats": [
            "n=8 missions per arm (paired by identical goal), 1 repetition per arm; "
            "no run-to-run replication -> arm effect cannot be separated from run noise.",
            "OFF arm by design emits no [io-decomp] lines; coverage metrics are ON-only.",
            "Reports/U1-U3 are text-side surrogates: missions are text-only, so the media "
            "576x4096 channel and media U1-U4 are not exercised -> U4 marked unsupported.",
            "Producer attribution uses the next [mission-genome] scope= line (verified pattern).",
        ],
    }
    with open(os.path.join(root, "summary.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
    with open(os.path.join(root, "per_mission.csv"), "w", encoding="utf-8", newline="") as f:
        cols = ["arm", "mission", "idx", "ticks", "producer_lines", "hits_mean", "hits_p50",
                "hits_max", "rows_mean", "rows_gt0_rate", "distinct_top", "top1_jaccard",
                "resolvable_rate", "score", "chars", "paras", "headings",
                "repetition", "kw_coverage", "done"]
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        for name in rows:
            for r in rows[name]:
                w.writerow({k: r.get(k) for k in cols} | {"arm": name})

    print("== per-arm summary ==")
    for name, s in summaries.items():
        print("%-3s producer_active=%s ticks=%s hits_mean=%s rows_mean=%s distinct_top=%s "
              "top1_jac=%s resolvable=%s chars=%s rubric=%s"
              % (name, s["producer_active"], s["ticks"], s["hits_mean"], s["rows_mean"],
                 s["distinct_top"], s["top1_jaccard"], s["resolvable_rate"],
                 s["chars"], s["rubric"]))
    print("\n== proxies ==")
    for name, p in uprox.items():
        print(name, json.dumps(p, ensure_ascii=False))
    print("\n== paired ON - OFF ==")
    for k, v in comp.items():
        print("%-12s %s" % (k, json.dumps(v, ensure_ascii=False)))
    print("\nsummary:", os.path.join(root, "summary.json"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
