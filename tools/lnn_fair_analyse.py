#!/usr/bin/env python3
"""lnn_fair_analyse.py - paired source-level bootstrap + pre-registered verdict.

Reads build/tmp/lnn_fair/results_D{1,2,3,4}.json (tools/lnn_fair_bench.py) and
implements doc/v10.1/lnn_fair_protocol.md (v2) section 5:

  candidate (LTC/CfC/Liquid-S4) is recommended only if, at a budget where
  trainable params are within +/-10% of B and FLOPs/step <= 1.5x the best
  trainable classical baseline (linear/MLP/GRU):
    * paired bootstrap over SOURCES (clip/wav/sequence) 95% CI excludes 0 on
      >=1 primary metric in the better direction, and
    * every other primary metric is within tolerance (MSE/rollout <= +10%,
      cosine >= -5pp, few-shot rel-improvement >= -5pp), and
    * the same candidate is recommended on >=2 datasets including >=1 real
      dataset (D1/D2/D3), and
    * cross-seed sd/mean <= 0.25.
  Synthetic-only (D4) or single-real-dataset wins are reported but NOT
  recommended / NOT implemented.

Writes build/tmp/lnn_fair/analysis.json and build/tmp/lnn_fair/results_tables.md.
"""

from __future__ import annotations

import glob
import json
import os

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "build", "tmp", "lnn_fair")
AN = os.path.join(OUT, "analysis.json")
MD = os.path.join(OUT, "results_tables.md")
CAND = ("ltc", "cfc", "s4")
REAL = ("D1", "D2", "D3")
ORDER = ("identity", "mean", "linear", "mlp", "gru", "trans", "ltc", "cfc", "s4")
N_BOOT = 2000


def boot_source(cand, base, src_ids, n=N_BOOT, seed=21):
    """95% CI of mean(cand - base) resampling sources (not windows/frames)."""
    cand = np.asarray(cand, float)
    base = np.asarray(base, float)
    src_ids = np.asarray(src_ids)
    if len(cand) == 0 or len(base) == 0:
        return None
    m = min(len(cand), len(base))
    cand, base, src_ids = cand[:m], base[:m], src_ids[:m]
    uniq = np.unique(src_ids)
    cm = np.array([cand[src_ids == s].mean() for s in uniq])
    bm = np.array([base[src_ids == s].mean() for s in uniq])
    d = cm - bm
    if len(d) < 3 or np.allclose(d, 0):
        return {"mean": float(d.mean()), "lo": float(d.mean()), "hi": float(d.mean()),
                "n_sources": int(len(d)), "excludes0": False, "zero": True}
    rng = np.random.RandomState(seed)
    bs = np.array([d[rng.randint(0, len(d), len(d))].mean() for _ in range(n)])
    lo, hi = float(np.percentile(bs, 2.5)), float(np.percentile(bs, 97.5))
    return {"mean": float(d.mean()), "lo": lo, "hi": hi,
            "n_sources": int(len(d)), "excludes0": bool(lo > 0 or hi < 0)}


def get(res, arch, key, default=None):
    m = res.get("models", {}).get(arch)
    if m is None:
        return default
    return m.get(key, default)


def best_classic(res):
    """Best reference OR trainable classical model by native MSE.

    The product's current predictor class is identity/ridge, so a candidate
    must beat identity/mean too - not merely the weakest trainable baseline.
    """
    best = None
    for a in ("identity", "mean", "linear", "mlp", "gru"):
        m = res["models"].get(a)
        if m and m.get("mse") is not None:
            if best is None or m["mse"] < best[1]["mse"]:
                best = (a, m)
    return best


def best_trainable(res):
    best = None
    for a in ("linear", "mlp", "gru"):
        m = res["models"].get(a)
        if m and m.get("matched") and m.get("mse") is not None:
            if best is None or m["mse"] < best[1]["mse"]:
                best = (a, m)
    return best


def metric_value(m, key):
    if key == "native":
        return m.get("mse")
    if key == "irregular":
        return m.get("irregular")
    if key == "rollout_last":
        return roll_last(m)
    if key == "fewshot":
        return m.get("fewshot_rel")
    return None


def best_by_metric(res):
    """Best classical model PER METRIC (identity/mean included).

    A single native-MSE baseline is not enough: a candidate could 'win'
    rollout against a baseline that is itself poor at rollout.  The fair
    comparison is against the best classical value on the same axis.
    """
    out = {}
    for key, higher in (("native", False), ("irregular", False),
                        ("rollout_last", False), ("fewshot", True)):
        best = None
        for a in ("identity", "mean", "linear", "mlp", "gru"):
            m = res["models"].get(a)
            v = metric_value(m, key) if m else None
            if v is None:
                continue
            if best is None or (v > best[1] if higher else v < best[1]):
                best = (a, float(v), m)
        out[key] = best
    return out


def roll_last(m):
    r = (m or {}).get("rollout")
    return float(r[-1]) if r else None


def per_source_arrays(res, arch):
    ps = res.get("per_source", {}).get(arch, {})
    srcs = np.asarray(res.get("sources_test", []))
    out = {}
    for k in ("native", "irregular", "rollout_last"):
        v = np.asarray(ps.get(k, []), float)
        out[k] = (v, srcs[:len(v)])
    fs = np.asarray(ps.get("fewshot_diff", []), float)
    fsi = np.asarray(ps.get("fewshot_idx", []), int)
    test_idx = np.asarray(res.get("test_idx", []), int)
    srcs = np.asarray(res.get("sources_test", []))
    if len(fsi) and len(test_idx):
        g2p = {int(g): i for i, g in enumerate(test_idx)}
        fsrc = np.array([srcs[g2p[int(g)]] for g in fsi if int(g) in g2p])
    else:
        fsrc = np.array([])
    out["fewshot"] = (fs, fsrc)
    return out


def tolerance(cand, base):
    bad = []
    for k in ("mse", "irregular"):
        cv, bv = cand.get(k), base.get(k)
        if cv is not None and bv:
            if cv > 1.10 * bv:
                bad.append("%s %.3g>1.1x%.3g" % (k, cv, bv))
    cr, br = roll_last(cand), roll_last(base)
    if cr is not None and br:
        if cr > 1.10 * br:
            bad.append("rollout %.3g>1.1x%.3g" % (cr, br))
    if cand.get("cos") is not None and base.get("cos") is not None:
        if cand["cos"] < base["cos"] - 0.05:
            bad.append("cos %.3f<%.3f-5pp" % (cand["cos"], base["cos"]))
    cf, bf = cand.get("fewshot_rel"), base.get("fewshot_rel")
    if cf is not None and bf is not None:
        if cf < bf - 0.05:
            bad.append("fewshot %.3f<%.3f-5pp" % (cf, bf))
    return bad


def fmt_ci(c):
    if c is None:
        return "-"
    return "%+.4f [%+.4f,%+.4f]%s" % (c["mean"], c["lo"], c["hi"],
                                      "*" if c["excludes0"] else "")


def analyse_file(path):
    r = json.load(open(path, encoding="utf-8"))
    ds = r.get("dataset")
    if not ds:
        return None
    out = {"file": os.path.basename(path), "dataset": ds,
           "data": r.get("data", {}), "budgets": {}}
    for B, res in r.get("budgets_res", {}).items():
        models = res.get("models", {})
        bt = best_trainable(res)
        bc = best_classic(res)
        entry = {"p": res.get("p"), "explained": res.get("explained"),
                 "best_baseline": bc[0] if bc else None,
                 "best_baseline_mse": bc[1]["mse"] if bc else None,
                 "best_trainable": bt[0] if bt else None,
                 "best_trainable_mse": bt[1]["mse"] if bt else None,
                 "candidates": {}, "best_overall": None, "best_matched": None,
                 "models_table": {a: {k: m.get(k) for k in
                                      ("params", "matched", "flops", "mse", "mse_sd",
                                       "cos", "irregular", "rollout", "fewshot_rel",
                                       "cpu_ms", "train_s")}
                                  for a, m in models.items()}}
        # best overall (any model, incl. unmatched references) and best matched
        best_all = None
        best_matched = None
        for a in ORDER:
            m = models.get(a)
            if m and m.get("mse") is not None:
                if best_all is None or m["mse"] < best_all[1]["mse"]:
                    best_all = (a, m)
                if m.get("matched") and (best_matched is None or
                                         m["mse"] < best_matched[1]["mse"]):
                    best_matched = (a, m)
        entry["best_overall"] = {"arch": best_all[0] if best_all else None,
                                 "mse": best_all[1]["mse"] if best_all else None}
        entry["best_matched"] = {"arch": best_matched[0] if best_matched else None,
                                 "mse": best_matched[1]["mse"] if best_matched else None}
        if bc is None:
            out["budgets"][B] = entry
            continue
        # Win/tolerance is judged against the best classical value PER METRIC
        # (identity/mean included).  The FLOPs reference is the best *trainable*
        # classic (identity has 0 FLOPs and cannot define an equal-compute budget).
        bmeta = best_by_metric(res)
        entry["baseline_by_metric"] = {k: (v[0], v[1]) if v else None
                                       for k, v in bmeta.items()}
        ft = bt[1] if bt else None
        flops_ref_name = bt[0] if bt else None
        flops_ref = (ft.get("flops") if ft else None) or None
        for cand in CAND:
            cm = models.get(cand)
            if not cm:
                continue
            ps_c = per_source_arrays(res, cand)
            metrics = {}
            for key, ckey, basekey in (("one_step", "native", "native"),
                                       ("irregular", "irregular", "irregular"),
                                       ("rollout_last", "rollout_last", "rollout_last")):
                base = bmeta.get(basekey)
                ca, cs = ps_c[ckey]
                if base is None or len(ca) == 0:
                    metrics[key] = None
                    continue
                ba, bs = per_source_arrays(res, base[0])[ckey]
                metrics[key] = boot_source(ca, ba, cs)
            base = bmeta.get("fewshot")
            ca, cs = ps_c["fewshot"]
            if base is not None and len(ca) and len(per_source_arrays(res, base[0])["fewshot"][0]):
                ba, bs = per_source_arrays(res, base[0])["fewshot"]
                metrics["fewshot"] = boot_source(ca, ba, cs)
            else:
                metrics["fewshot"] = None
            wins = []
            for k in ("one_step", "irregular", "rollout_last"):
                ci = metrics.get(k)
                if ci and ci["excludes0"] and ci["hi"] < 0:
                    wins.append(k)
            ci = metrics.get("fewshot")
            if ci and ci["excludes0"] and ci["lo"] > 0:
                wins.append("fewshot")
            # tolerance: every metric vs that metric's best classical value
            bad = []
            for key, label, cval, bkey in (
                    ("native", "mse", cm.get("mse"), "native"),
                    ("irregular", "irregular", cm.get("irregular"), "irregular"),
                    ("rollout_last", "rollout", roll_last(cm), "rollout_last")):
                base = bmeta.get(bkey)
                if cval is not None and base is not None and base[1]:
                    if cval > 1.10 * base[1]:
                        bad.append("%s %.3g>1.1x%.3g(%s)" % (label, cval, base[1], base[0]))
            base_native = bmeta.get("native")
            if base_native is not None and cm.get("cos") is not None:
                if cm["cos"] < base_native[2].get("cos", -1) - 0.05:
                    bad.append("cos %.3f<%.3f-5pp" % (cm["cos"], base_native[2].get("cos")))
            base_fs = bmeta.get("fewshot")
            if base_fs is not None and cm.get("fewshot_rel") is not None:
                if cm["fewshot_rel"] < base_fs[1] - 0.05:
                    bad.append("fewshot %.3f<%.3f-5pp" % (cm["fewshot_rel"], base_fs[1]))
            flops_ratio = (cm.get("flops", 0) / flops_ref) if flops_ref else None
            params_ok = bool(cm.get("matched"))
            flops_ok = (flops_ratio is not None and flops_ratio <= 1.5)
            budget_ok = params_ok and flops_ok
            rel_sd = (cm.get("mse_sd", 0.0) / cm["mse"]) if cm.get("mse") else 0.0
            seed_ok = rel_sd <= 0.25
            rec = bool(wins and not bad and budget_ok and seed_ok)
            entry["candidates"][cand] = {
                "params": cm.get("params"), "matched": params_ok,
                "flops": cm.get("flops"), "flops_ratio": flops_ratio,
                "flops_ref": flops_ref_name, "flops_ok": flops_ok,
                "budget_ok": budget_ok,
                "needs_flops_matched": bool(params_ok and not flops_ok),
                "mse": cm.get("mse"), "mse_sd": cm.get("mse_sd"),
                "cos": cm.get("cos"), "irregular": cm.get("irregular"),
                "rollout_last": roll_last(cm), "fewshot_rel": cm.get("fewshot_rel"),
                "seed_rel_sd": rel_sd, "seed_ok": seed_ok,
                "metrics": metrics, "wins": wins, "tolerance_bad": bad,
                "recommend": rec,
            }
        out["budgets"][B] = entry
    return out


def main():
    files = sorted(glob.glob(os.path.join(OUT, "results_D?.json")))
    if not files:
        raise SystemExit("no results_D*.json in %s" % OUT)
    analysis = {"protocol": "doc/v10.1/lnn_fair_protocol.md (v2)",
                "files": [os.path.basename(f) for f in files],
                "datasets": {}, "recommend": [], "verdict": {}}
    md = ["# LNN fair benchmark tables (budget-matched, v2)", "",
          "Protocol: `doc/v10.1/lnn_fair_protocol.md`. Params matched within +/-10%; "
          "FLOPs/step reported. Paired bootstrap 2000x over **sources** (clip/wav/sequence), "
          "95% CI; `*` = CI excludes 0. `roll` = rollout at last horizon step.",
          ""]
    for f in files:
        one = analyse_file(f)
        if not one:
            continue
        ds = one["dataset"]
        analysis["datasets"][ds] = one
        d = one["data"]
        md += ["## %s (%s)" % (ds, d.get("name", "")), "",
               "shape/data: %s" % {k: d.get(k) for k in
                                   ("n_seq", "T", "d_in", "source_kind", "n_sources")
                                   if d.get(k) is not None}, ""]
        for B, e in one["budgets"].items():
            models = e.get("models_table", {})
            md += ["### budget %s (p=%s, explained=%.3f, best baseline incl. identity=%s, best trainable=%s)" % (
                B, e["p"], e.get("explained") or 0.0, e["best_baseline"],
                e["best_trainable"]), "",
                   "| model | params | matched | FLOPs | MSE | sd | cos | irr | roll | fewshot Δ% | CPU ms | train s |",
                   "|---|---|---|---|---|---|---|---|---|---|---|---|"]
            for a in ORDER:
                m = models.get(a)
                if not m:
                    continue
                fs = m.get("fewshot_rel")
                md.append("| %s | %s | %s | %s | %.5f | %.5f | %.3f | %.5f | %s | %s | %.3f | %.1f |" % (
                    a, m.get("params", 0), "Y" if m.get("matched") else "-",
                    m.get("flops", 0), m.get("mse", 0.0), m.get("mse_sd", 0.0),
                    m.get("cos", 0.0), m.get("irregular", 0.0),
                    ("%.4f" % roll_last(m)) if roll_last(m) is not None else "-",
                    ("%+.1f" % (100 * fs)) if fs is not None else "-",
                    m.get("cpu_ms", 0.0), m.get("train_s", 0.0)))
            md += [""]
            if e.get("best_overall", {}).get("arch"):
                md += ["best overall by one-step MSE (incl. unmatched references): **%s** (%.5f); "
                       "best params-matched model: **%s** (%.5f). D4 counts as synthetic in the verdict." % (
                           e["best_overall"]["arch"], e["best_overall"]["mse"],
                           e.get("best_matched", {}).get("arch"),
                           e.get("best_matched", {}).get("mse") or -1.0), ""]
            if e["candidates"]:
                md += ["| candidate | params | FLOPs/base | wins (CI) | tolerance issues | budget ok | seed sd/mean | recommended |",
                       "|---|---|---|---|---|---|---|---|"]
                for cand, ce in e["candidates"].items():
                    wins = ", ".join(ce["wins"]) if ce["wins"] else "-"
                    cistr = "; ".join("%s %s" % (k, fmt_ci(ce["metrics"].get(k)))
                                      for k in ("one_step", "irregular", "rollout_last", "fewshot")
                                      if ce["metrics"].get(k))
                    if cistr:
                        wins += " :: " + cistr
                    md.append("| %s | %s | %s | %s | %s | %s | %.3f | %s |" % (
                        cand, ce["params"],
                        ("%.2fx" % ce["flops_ratio"]) if ce["flops_ratio"] else "-",
                        wins, ", ".join(ce["tolerance_bad"]) or "-",
                        "Y" if ce["budget_ok"] else ("flops %.2fx -> needs flops-matched" %
                                                     ce["flops_ratio"] if ce["needs_flops_matched"] else "N"),
                        ce["seed_rel_sd"], "YES" if ce["recommend"] else "no"))
                    if ce["recommend"]:
                        analysis["recommend"].append({"dataset": ds, "budget": B,
                                                      "candidate": cand,
                                                      "wins": ce["wins"]})
                md += [""]
        md += [""]
    # global verdict per candidate
    for cand in CAND:
        recs = [x for x in analysis["recommend"] if x["candidate"] == cand]
        ds_rec = sorted(set(x["dataset"] for x in recs))
        real = [x for x in ds_rec if x in REAL]
        analysis["verdict"][cand] = {
            "recommended": bool(len(ds_rec) >= 2 and len(real) >= 1),
            "datasets_with_recommendation": ds_rec,
            "real_datasets_with_recommendation": real,
            "synthetic_only": bool(ds_rec and not real),
            "single_dataset_only": bool(len(ds_rec) == 1),
            "n_recommendations": len(recs),
        }
    md += ["## Verdict", "",
           "Rule: recommend only if a candidate is recommended on >=2 datasets with >=1 "
           "real dataset (D1/D2/D3), budget-matched and cross-seed stable.", "",
           "| candidate | recommended | real datasets | all datasets | note |", "|---|---|---|---|---|"]
    for cand, v in analysis["verdict"].items():
        note = "synthetic-only, no integration" if v["synthetic_only"] else (
            "single dataset, needs more data" if v["single_dataset_only"] else "")
        md.append("| %s | %s | %s | %s | %s |" % (
            cand, "YES" if v["recommended"] else "no",
            ", ".join(v["real_datasets_with_recommendation"]) or "-",
            ", ".join(v["datasets_with_recommendation"]) or "-", note))
    json.dump(analysis, open(AN, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    open(MD, "w", encoding="utf-8").write("\n".join(md) + "\n")
    print("wrote", AN, MD)
    print(json.dumps(analysis["verdict"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
