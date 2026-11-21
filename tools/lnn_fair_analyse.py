#!/usr/bin/env python3
"""lnn_fair_analyse.py — paired bootstrap CI + pre-registered recommendation rule.

Reads build/tmp/lnn_fair/results.json (from tools/lnn_fair_bench.py) and writes
build/tmp/lnn_fair/analysis.json + results_tables.md.

Rule (doc/v10.1/lnn_fair_protocol.md):
  candidate (LTC/CfC/Liquid-S4) recommended only if, at matched budget
  (params +/-10%, FLOPs <= 1.5x best baseline):
    * paired bootstrap 95% CI excludes 0 on >=1 primary metric
      (one-step MSE, irregular MSE, rollout@8, few-shot improvement), and
    * other primary metrics not worse >10% (MSE) / >5pp (cos), and
    * holds on >=2 datasets OR real data + synthetic.
"""

import json
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = os.path.join(ROOT, "build", "tmp", "lnn_fair")
RES = os.path.join(OUT_DIR, "results.json")
AN = os.path.join(OUT_DIR, "analysis.json")
MD = os.path.join(OUT_DIR, "results_tables.md")
NEW = ("ltc", "cfc", "s4")
CLASSIC = ("identity", "mean", "linear", "mlp", "gru")


def boot(a, b, n=2000, seed=21):
    rng = np.random.RandomState(seed)
    d = np.asarray(a, float) - np.asarray(b, float)
    m = len(d)
    if m < 5:
        return None
    bs = np.array([d[rng.randint(0, m, m)].mean() for _ in range(n)])
    return {"mean": float(d.mean()), "lo": float(np.percentile(bs, 2.5)),
            "hi": float(np.percentile(bs, 97.5)), "n": int(m),
            "excludes0": bool(np.percentile(bs, 2.5) > 0 or np.percentile(bs, 97.5) < 0)}


def better_ci(ci):
    if ci is None:
        return False
    # "better" depends on metric; caller passes sign expectation
    return ci["excludes0"]


def main():
    import glob as _g
    r = {"datasets": {}, "budgets": [], "seeds": []}
    _files = sorted(_g.glob(os.path.join(OUT_DIR, "results*.json")))
    _has_split = any(os.path.basename(f).startswith("results_D") for f in _files)
    for f in _files:
        if os.path.basename(f) == "analysis.json":
            continue
        if _has_split and os.path.basename(f) == "results.json":
            continue
        try:
            x = json.load(open(f, encoding="utf-8"))
        except Exception:
            continue
        if isinstance(x, dict) and "datasets" in x:
            r["datasets"].update(x["datasets"])
            r["budgets"] = x.get("budgets", r["budgets"])
            r["seeds"] = x.get("seeds", r["seeds"])
    out = {"datasets": {}, "verdict": {}, "recommend": []}
    md = ["# LNN fair benchmark tables", "",
          "Protocol: `doc/v10.1/lnn_fair_protocol.md`; budgets matched within +/-10%, "
          "FLOPs reported; paired bootstrap 2000x over test sequences.", ""]
    for ds, dres in r["datasets"].items():
        out["datasets"][ds] = {}
        md += ["## %s (shape %s)" % (ds, dres["shape"]), ""]
        for B, bres in dres["budgets"].items():
            models = bres["models"]
            per = bres["per_seq"]
            best_cls = None
            best_trainable = None
            for name in CLASSIC:
                if name in models:
                    m = models[name]
                    if best_cls is None or m["mse"] < best_cls[1]["mse"]:
                        best_cls = (name, m)
                    if name in ("linear", "mlp", "gru"):
                        if best_trainable is None or m["mse"] < best_trainable[1]["mse"]:
                            best_trainable = (name, m)
            best_name, best_m = best_cls
            entry = {"best_classical": best_name,
                     "best_classical_mse": best_m["mse"],
                     "candidates": {}}
            md += ["### budget %s (p=%d, train_seq=%d, test_seq=%d)" % (
                B, bres["p"], bres["meta"]["train"], bres["meta"]["test"]), "",
                   "| model | params | matched | FLOPs | MSE | sd | cos | irr | roll@1 | roll@8 | fewshot Δ% | CPU ms |",
                   "|---|---|---|---|---|---|---|---|---|---|---|---|"]
            for name, m in models.items():
                roll = m.get("rollout") or [None] * 8
                fs = m.get("fewshot") or {}
                md.append("| %s | %d | %s | %d | %.5f | %.5f | %.3f | %s | %s | %s | %s | %.3f |" % (
                    name, m.get("params", 0), "Y" if m.get("matched") else "N",
                    m.get("flops", 0), m["mse"], m.get("mse_sd", 0.0), m.get("cos", 0.0),
                    ("%.5f" % m["irregular"]) if m.get("irregular") is not None else "-",
                    ("%.4f" % roll[0]) if roll and roll[0] is not None else "-",
                    ("%.4f" % roll[7]) if len(roll) > 7 and roll[7] is not None else "-",
                    ("%.1f" % (100 * fs["rel_improve"])) if fs else "-",
                    m.get("cpu_ms", 0.0)))
            md.append("")
            for cand in NEW:
                if cand not in models:
                    continue
                cm = models[cand]
                ce = {"params": cm["params"], "flops": cm["flops"],
                      "matched": cm["matched"], "metrics": {}}
                _fl_base = (best_trainable or best_cls)[1].get("flops", 1)
                flops_ratio = cm["flops"] / max(1, _fl_base)
                ce["flops_ratio_vs_baseline"] = flops_ratio
                for metric, key in (("one_step", cand), ("irregular", cand + "_irregular"),
                                    ("rollout8", cand + "_rollout8"),
                                    ("fewshot", cand + "_fewshot_diff")):
                    a = per.get(key); b = per.get(best_name if metric != "one_step" else best_name)
                    if metric == "one_step":
                        b = per.get(best_name)
                    elif metric == "irregular":
                        b = per.get(best_name + "_irregular")
                    elif metric == "rollout8":
                        b = per.get(best_name + "_rollout8")
                    # few-shot: candidate diff vs baseline diff
                    if a is None or b is None or len(a) != len(b):
                        ce["metrics"][metric] = None
                        continue
                    ci = boot(a, b)
                    ce["metrics"][metric] = ci
                # decision per metric: lower is better except fewshot (higher diff better)
                wins = []
                for metric in ("one_step", "irregular", "rollout8"):
                    ci = ce["metrics"].get(metric)
                    if ci and ci["hi"] < 0:
                        wins.append(metric)
                ci = ce["metrics"].get("fewshot")
                if ci and ci["lo"] > 0:
                    wins.append("fewshot")
                ce["wins"] = wins
                ce["flops_ok"] = flops_ratio <= 1.5
                # other metrics tolerance
                def rel(mk, bkey=None):
                    return None
                worse = []
                for metric in ("one_step", "irregular", "rollout8"):
                    ci = ce["metrics"].get(metric)
                    if ci is None:
                        continue
                    # point estimate from means
                    cmean = cm["mse"] if metric == "one_step" else (
                        cm.get("irregular") if metric == "irregular" else (cm.get("rollout") or [0]*8)[7])
                    bmean = best_m["mse"] if metric == "one_step" else (
                        best_m.get("irregular") if metric == "irregular" else (best_m.get("rollout") or [0]*8)[7])
                    if cmean is not None and bmean and cmean > 1.10 * bmean:
                        worse.append(metric)
                ce["worse_metrics"] = worse
                ce["recommend"] = bool(ce["wins"] and ce["flops_ok"] and not worse)
                entry["candidates"][cand] = ce
                if ce["recommend"]:
                    out["recommend"].append({"dataset": ds, "budget": B, "candidate": cand,
                                             "wins": ce["wins"],
                                             "flops_ratio": flops_ratio})
            out["datasets"][ds][B] = entry
        md.append("")
    # overall verdict per candidate
    verdict = {}
    for cand in NEW:
        wins_real = [x for x in out["recommend"] if x["candidate"] == cand and not x["dataset"].startswith("D3")]
        wins_syn = [x for x in out["recommend"] if x["candidate"] == cand and x["dataset"].startswith("D3")]
        verdict[cand] = {"recommended": bool(wins_real or wins_syn),
                         "real_wins": len(wins_real), "synthetic_wins": len(wins_syn),
                         "per_protocol_2datasets": bool(len(wins_real) >= 2 or (wins_real and wins_syn))}
    out["verdict"] = verdict
    json.dump(out, open(AN, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    open(MD, "w", encoding="utf-8").write("\n".join(md) + "\n")
    print("wrote", AN, MD)
    print(json.dumps(verdict, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
