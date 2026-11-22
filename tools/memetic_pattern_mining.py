#!/usr/bin/env python3
"""memetic_pattern_mining.py - which measured features predict higher spread?

DEFENSIVE analysis only. Reads the aggregate corpus produced by
`tools/memetic_corpus_collect.py` (`memetic_data/latest/items_features_hashed.json`:
hashed ids + numeric features/outcomes only, no raw text) and reports:

  1. per-source and pooled *within-source* feature -> spread associations with
     bootstrap CIs, including a public heterogeneity table across genres;
  2. a fitted feature -> R model with held-out validation (5-fold CV and
     leave-one-source-out R2 / MAE) compared on identical folds with the earlier
     hand-weighted v1 model (7 features, fixed weights, no fitting);
  3. a calibration block (`feature_model.json`) consumed offline by
     `tools/memetic_demo_highR.py` (no network access in that tool).

Transmission proxies are per-source *measured* signals, NOT real repost counts:
  hotsearch_peak       display heat on a public hot-search table (platform-ranked)
  openalex_citations   downstream scholarly reuse (age-normalised rate)
  hn_points            upvotes on a public tech aggregator
  se_views             question page views on a public Q&A API
  rss_feed_replication cross-feed headline near-duplication (one-snapshot RSS makes
                       this near-degenerate -> EXCLUDED from outcome regressions,
                       kept in the corpus for replication statistics only)

Statistical design (documented so the demo's number is auditable):
  * y and z are standardised WITHIN source, so coefficients are within-source
    effects and cross-platform scale differences cannot leak into them;
  * the primary calibration set is the SHORT-TEXT public-discourse genre
    (hot-search social trends + tech aggregator + Q&A titles), because that is the
    genre a slogan competes in; scholarly abstracts are a different reuse process
    (citations accrue over years) and are used as an out-of-domain check, not as
    calibration data;
  * model:  R_i = S_gen * exp( b . ztilde_i )
      S_gen = median attention survival per generation from the measured public
              hot-search half-life distribution, S_gen = median_j 2^(-dt/tau_half_j),
              dt = 60 min declared (sensitivity 30/120 min reported)
      ztilde_i = (z_i - mu_ref) / sigma_ref, reference = Chinese public headline
              text distribution (hot-search + RSS, n=7,038)

Run:
  runtime_store\\intent_train_venv\\Scripts\\python.exe tools\\memetic_pattern_mining.py
"""

import argparse
import datetime as _dt
import json
import math
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import memetic_features as MF  # noqa: E402

DATA = os.path.join(ROOT, "doc", "v10.1", "memetic_data", "latest")
ITEMS = os.path.join(DATA, "items_features_hashed.json")
AGG = os.path.join(DATA, "aggregate_features.json")
OUT_MODEL = os.path.join(DATA, "feature_model.json")
OUT_REPORT = os.path.join(DATA, "feature_predictiveness.json")
OUT_MD = os.path.join(DATA, "feature_predictiveness.md")

GEN_DT_MIN = 60.0
SHORT_TEXT = ["modelscope_hotsearch", "hackernews_stories", "stackexchange_q"]
SCHOLARLY = ["openalex_works"]
REG_SOURCES = SHORT_TEXT + SCHOLARLY
REF_SOURCES = ["modelscope_hotsearch", "rss_news"]      # Chinese headline reference
FEATURES = MF.FEATURE_KEYS
SEED = 20261122


def log(m):
    print("[mine] %s" % m, flush=True)


def utcnow():
    return _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load_items():
    d = json.load(open(ITEMS, encoding="utf-8"))
    return d["items"] if isinstance(d, dict) else d


def outcome_value(it, current_year=2026):
    name, v = it.get("outcome_name"), it.get("outcome")
    if v is None or not np.isfinite(v):
        return name, None
    if name == "openalex_citations":
        age = max(1, current_year - int(it.get("pub_year") or current_year))
        return "openalex_cite_rate", float(v) / age
    return name, float(v)


def build_frame(items, mu_ref, sd_ref):
    rows = []
    for it in items:
        if it["source"] not in REG_SOURCES:
            continue
        name, v = outcome_value(it)
        if v is None:
            continue
        rows.append({"source": it["source"], "z": list(it["z"]),
                     "y": math.log1p(max(0.0, v)), "outcome_name": name,
                     "raw_outcome": v, "out_half_min": it.get("out_half_min"),
                     "out_active_years": it.get("out_active_years")})
    # standardise y and z within source
    for s in sorted({r["source"] for r in rows}):
        idx = [i for i, r in enumerate(rows) if r["source"] == s]
        Y = np.array([rows[i]["y"] for i in idx])
        Z = np.array([rows[i]["z"] for i in idx])
        ym, ys = float(Y.mean()), float(Y.std() or 1.0)
        zm = Z.mean(axis=0)
        zs = Z.std(axis=0)
        zs[zs == 0] = 1.0
        for i in idx:
            rows[i]["y_t"] = (rows[i]["y"] - ym) / ys
            rows[i]["z_t"] = [float((rows[i]["z"][j] - zm[j]) / zs[j])
                              for j in range(len(FEATURES))]
            rows[i]["z_ref"] = [float((rows[i]["z"][j] - mu_ref[j]) / sd_ref[j])
                                for j in range(len(FEATURES))]
        log("source %-22s n=%-5d log-y mean %7.3f sd %6.3f  zsd %s" %
            (s, len(idx), ym, ys, np.round(zs, 2).tolist()))
    return rows


def Z_of(rows, kind="t"):
    """kind: 't' = standardised within source (associations), 'ref' = standardised
    against the Chinese headline reference (model scale), 'raw' = raw z."""
    key = {"t": "z_t", "ref": "z_ref", "raw": "z"}[kind]
    return np.array([r[key] for r in rows], float)


def y_of(rows):
    return np.array([r["y_t"] for r in rows], float)


def pearson(x, y):
    x = np.asarray(x, float)
    y = np.asarray(y, float)
    if x.size < 3 or x.std() == 0 or y.std() == 0:
        return float("nan")
    return float(np.corrcoef(x, y)[0, 1])


def rankdata(a):
    a = np.asarray(a, float)
    order = np.argsort(a, kind="mergesort")
    r = np.empty_like(order, float)
    r[order] = np.arange(a.size, dtype=float)
    s = np.sort(a, kind="mergesort")
    i = 0
    while i < s.size:
        j = i
        while j + 1 < s.size and s[j + 1] == s[i]:
            j += 1
        if j > i:
            r[order[i:j + 1]] = (i + j) / 2.0
        i = j + 1
    return r


def spearman(x, y):
    return pearson(rankdata(x), rankdata(y))


def boot_corr(x, y, n_boot=800, seed=SEED):
    x = np.asarray(x, float)
    y = np.asarray(y, float)
    rng = np.random.default_rng(seed)
    vals = [pearson(x[idx], y[idx]) for idx in
            (rng.integers(0, x.size, x.size) for _ in range(n_boot))]
    vals = np.array([v for v in vals if np.isfinite(v)])
    if vals.size < 20:
        return (float("nan"), float("nan"))
    return (float(np.quantile(vals, 0.025)), float(np.quantile(vals, 0.975)))


def cluster_boot_corr(rows, j, n_boot=500, seed=SEED):
    rng = np.random.default_rng(seed)
    srcs = sorted({r["source"] for r in rows})
    by = {s: [r for r in rows if r["source"] == s] for s in srcs}
    vals = []
    for _ in range(n_boot):
        xs, ys = [], []
        for pi in rng.choice(len(srcs), len(srcs), replace=True):
            grp = by[srcs[int(pi)]]
            for i in rng.integers(0, len(grp), len(grp)):
                xs.append(grp[i]["z_t"][j])
                ys.append(grp[i]["y_t"])
        vals.append(pearson(np.array(xs), np.array(ys)))
    vals = np.array([v for v in vals if np.isfinite(v)])
    return (float(np.quantile(vals, 0.025)), float(np.quantile(vals, 0.975)))


def design(rows, with_fe=True, kind="t"):
    srcs = sorted({r["source"] for r in rows})
    cols = [np.ones(len(rows))]
    Z = Z_of(rows, kind=kind)
    for j in range(Z.shape[1]):
        cols.append(Z[:, j])
    if with_fe:
        for s in srcs[1:]:
            cols.append(np.array([1.0 if r["source"] == s else 0.0 for r in rows]))
    return np.column_stack(cols), srcs


def ols(X, y):
    beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    resid = y - X @ beta
    n, k = X.shape
    XtX_inv = np.linalg.pinv(X.T @ X)
    meat = X.T @ (X * (resid ** 2)[:, None])
    cov = XtX_inv @ meat @ XtX_inv * (n / max(1, n - k))
    se = np.sqrt(np.clip(np.diag(cov), 1e-12, None))
    return beta, se, resid


def r2_mae(y_true, y_pred):
    y_true = np.asarray(y_true, float)
    y_pred = np.asarray(y_pred, float)
    sse = float(np.sum((y_true - y_pred) ** 2))
    sst = float(np.sum((y_true - y_true.mean()) ** 2)) or 1.0
    return 1.0 - sse / sst, float(np.mean(np.abs(y_true - y_pred)))


def kfold_cv(rows, k=5, seed=SEED):
    rng = np.random.default_rng(seed)
    n = len(rows)
    order = rng.permutation(n)
    folds = np.array_split(order, k)
    y = y_of(rows)
    Zraw = Z_of(rows, kind="raw")
    pred = np.zeros(n)
    pred_leg = np.zeros(n)
    for f in folds:
        tr = np.setdiff1d(order, f)
        Xtr, _ = design([rows[i] for i in tr], with_fe=False)
        beta, _se, _ = ols(Xtr, y[tr])
        Xte, _ = design([rows[i] for i in f], with_fe=False)
        pred[f] = Xte @ beta
        pred_leg[f] = Zraw[f][:, :7] @ MF.W_LEGACY
    return {"fitted": dict(zip(("r2", "mae"), r2_mae(y, pred))),
            "legacy_fixed_weights": dict(zip(("r2", "mae"), r2_mae(y, pred_leg))),
            "n": n, "folds": k}


def loso_cv(rows):
    y = y_of(rows)
    Zraw = Z_of(rows, kind="raw")
    out = {}
    for s in sorted({r["source"] for r in rows}):
        te = np.array([i for i, r in enumerate(rows) if r["source"] == s])
        tr = np.array([i for i, r in enumerate(rows) if r["source"] != s])
        Xtr, _ = design([rows[i] for i in tr], with_fe=False)
        beta, _se, _ = ols(Xtr, y[tr])
        Xte, _ = design([rows[i] for i in te], with_fe=False)
        pred = Xte @ beta
        leg = Zraw[te][:, :7] @ MF.W_LEGACY
        r2f, maef = r2_mae(y[te], pred)
        r2l, mael = r2_mae(y[te], leg)
        out[s] = {"n_test": int(te.size), "r2_fitted": round(r2f, 4),
                  "mae_fitted": round(maef, 4),
                  "r2_legacy": round(r2l, 4), "mae_legacy": round(mael, 4)}
        log("LOSO %-22s n=%-5d r2_fitted=%+.4f r2_legacy=%+.4f" %
            (s, te.size, r2f, r2l))
    return out


def survival_stats(halves, dt):
    s = MF.survival_per_generation(halves, dt)
    if s.size == 0:
        return {}
    hi_cut = float(np.quantile(halves, 0.75))
    hi = s[np.asarray(halves, float) >= hi_cut]
    return {"median": round(float(np.median(s)), 4),
            "mean": round(float(s.mean()), 4),
            "p25": round(float(np.quantile(s, 0.25)), 4),
            "p75": round(float(np.quantile(s, 0.75)), 4),
            "p90": round(float(np.quantile(s, 0.90)), 4),
            "sticky_stratum_median": round(float(np.median(hi)), 4) if hi.size else None,
            "n": int(s.size)}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--n-boot", type=int, default=1000)
    args = ap.parse_args(argv)

    items = load_items()
    ref_items = [it for it in items if it["source"] in REF_SOURCES]
    Zref0 = np.array([it["z"] for it in ref_items], float)
    mu_ref = Zref0.mean(axis=0)
    sd_ref = Zref0.std(axis=0)
    sd_ref[sd_ref == 0] = 1.0
    rows_all = build_frame(items, mu_ref, sd_ref)
    log("outcome-bearing rows: %d (short-text %d / scholarly %d)" %
        (len(rows_all), sum(r["source"] in SHORT_TEXT for r in rows_all),
         sum(r["source"] in SCHOLARLY for r in rows_all)))

    # ---- 1. associations (pooled within-source + per source) ----------------
    corr = {}
    Zt, y = Z_of(rows_all), y_of(rows_all)
    for j, k in enumerate(FEATURES):
        r = pearson(Zt[:, j], y)
        lo, hi = boot_corr(Zt[:, j], y)
        clo, chi = cluster_boot_corr(rows_all, j)
        corr[k] = {"pearson_r": round(r, 4) if np.isfinite(r) else None,
                   "ci95_item_boot": [round(lo, 4), round(hi, 4)],
                   "ci95_source_cluster_boot": [round(clo, 4), round(chi, 4)],
                   "spearman_rho": round(spearman(Zt[:, j], y), 4),
                   "mean_raw": round(float(np.mean([r0["z"][j] for r0 in rows_all])), 4),
                   "frac_nonzero": round(float(np.mean(
                       [r0["z"][j] > 0 for r0 in rows_all])), 4)}
        log("assoc %-13s r=%+.3f [%+.3f,%+.3f] rho=%+.3f nonzero=%.2f" %
            (k, r, lo, hi, corr[k]["spearman_rho"], corr[k]["frac_nonzero"]))

    per_source = {}
    for s in sorted({r["source"] for r in rows_all}):
        sub = [r for r in rows_all if r["source"] == s]
        per_source[s] = {"n": len(sub)}
        Zs, ys = Z_of(sub), y_of(sub)
        for j, k in enumerate(FEATURES):
            r = pearson(Zs[:, j], ys)
            lo, hi = boot_corr(Zs[:, j], ys, n_boot=500)
            per_source[s][k] = {"r": round(r, 4) if np.isfinite(r) else None,
                                "ci95": [round(lo, 4), round(hi, 4)]}

    # ---- 2. primary calibration on short-text genre ------------------------
    rows_short = [r for r in rows_all if r["source"] in SHORT_TEXT]
    rows_schol = [r for r in rows_all if r["source"] in SCHOLARLY]
    Xs, srcs_s = design(rows_short, with_fe=True)
    ys = y_of(rows_short)
    beta_s, se_s, _ = ols(Xs, ys)
    w_primary = beta_s[1:1 + len(FEATURES)]
    w_primary_se = se_s[1:1 + len(FEATURES)]
    r2_primary_in = r2_mae(ys, Xs @ beta_s)[0]

    Xall, srcs_all = design(rows_all, with_fe=True)
    ball, seall, _ = ols(Xall, y_of(rows_all))
    w_all = ball[1:1 + len(FEATURES)]

    Xsch, _ = design(rows_schol, with_fe=False)
    bsch, _, _ = ols(Xsch, y_of(rows_schol))
    w_schol = bsch[1:1 + len(FEATURES)]

    cv_short = kfold_cv(rows_short)
    loso_short = loso_cv(rows_short)
    loso_all = loso_cv(rows_all)
    # out-of-domain check: short-text fit -> scholarly test (features only)
    Xte, _ = design(rows_schol, with_fe=False)
    pred_schol = beta_s[0] + Xte[:, 1:] @ beta_s[1:1 + len(FEATURES)]
    r2_ood, mae_ood = r2_mae(y_of(rows_schol), pred_schol)
    log("out-of-domain (fit short-text -> test scholarly): r2=%+.4f mae=%.4f" %
        (r2_ood, mae_ood))

    # ---- 3. reference distribution + survival base --------------------------
    halves = np.array([r["out_half_min"] for r in rows_all
                       if r.get("out_half_min")], float)
    s_gen_blk = survival_stats(halves, GEN_DT_MIN)
    s_gen = float(s_gen_blk.get("median") or float("nan"))
    s_gen_by_dt = {"%dmin" % dt: survival_stats(halves, dt)
                   for dt in (30, 60, 120)}
    log("S_gen(%.0f min) median=%.4f sticky=%.4f (n=%d)" %
        (GEN_DT_MIN, s_gen, s_gen_blk.get("sticky_stratum_median") or -1, halves.size))

    # ---- 4. bootstrap of (w_primary, S_gen) for the demo CI -----------------
    by = {s: [i for i, r in enumerate(rows_short) if r["source"] == s]
          for s in srcs_s}
    rng = np.random.default_rng(SEED)
    boots_b, boots_s = [], []
    for _ in range(args.n_boot):
        idx = []
        for s in srcs_s:
            grp = by[s]
            if grp:
                idx.extend(rng.choice(grp, len(grp), replace=True))
        idx = np.array(idx)
        Xb, _ = design([rows_short[i] for i in idx], with_fe=False)
        try:
            bb, _se, _ = ols(Xb, ys[idx])
            boots_b.append(bb[1:1 + len(FEATURES)])
        except Exception:
            continue
        hb = rng.choice(halves, halves.size, replace=True)
        boots_s.append(float(np.median(MF.survival_per_generation(hb, GEN_DT_MIN))))
    boots_b = np.array(boots_b, float)
    boots_s = np.array(boots_s, float)
    log("bootstrap draws w=%s s_gen=%s" % (boots_b.shape, boots_s.shape))

    w_ci = {k: [round(float(np.quantile(boots_b[:, j], 0.025)), 4),
                round(float(np.quantile(boots_b[:, j], 0.975)), 4)]
            for j, k in enumerate(FEATURES)}

    # modelled R distribution over the outcome-bearing corpus
    Zcorp = np.array([it["z"] for it in items], float)
    Zcorp_ref = (Zcorp - mu_ref) / sd_ref
    R_corpus = s_gen * np.exp(Zcorp_ref @ w_primary)
    rsum_corpus = MF.r_summary(R_corpus)
    R = s_gen * np.exp(Z_of(rows_all, kind="ref") @ w_primary)
    rsum = MF.r_summary(R)
    R_short = s_gen * np.exp(Z_of(rows_short, kind="ref") @ w_primary)
    rsum_short = MF.r_summary(R_short)

    model = {
        "tool": "tools/memetic_pattern_mining.py",
        "createdUtc": utcnow(),
        "formula": "R_i = S_gen * exp( w . ztilde_i ),  ztilde = (z - mu_ref)/sd_ref",
        "feature_keys": FEATURES,
        "s_gen": round(s_gen, 6),
        "gen_dt_min": GEN_DT_MIN,
        "s_gen_stratum": s_gen_blk,
        "s_gen_by_dt": s_gen_by_dt,
        "mu_ref": [round(float(v), 6) for v in mu_ref],
        "sd_ref": [round(float(v), 6) for v in sd_ref],
        "reference_corpus": {
            "sources": REF_SOURCES, "n": len(ref_items),
            "note": "Chinese headline corpus used for the z-scale; hot-search "
                    "items are 85% of it"},
        "w": [round(float(v), 6) for v in w_primary],
        "w_hc1_se": [round(float(v), 6) for v in w_primary_se],
        "w_ci95": w_ci,
        "w_pooled_all_sources": [round(float(v), 6) for v in w_all],
        "w_scholarly_only": [round(float(v), 6) for v in w_schol],
        "calibration_set": {"sources": SHORT_TEXT, "n": len(rows_short),
                            "in_sample_r2": round(r2_primary_in, 4)},
        "validation": {"5fold_short_text": cv_short,
                       "leave_one_source_out_short_text": loso_short,
                       "leave_one_source_out_all": loso_all,
                       "short_text_fit_test_scholarly": {
                           "r2": round(r2_ood, 4), "mae": round(mae_ood, 4),
                           "n_test": len(rows_schol)}},
        "r_summary_all": rsum_corpus,
        "r_summary_outcome_items": rsum,
        "r_summary_short_text": rsum_short,
        "bootstrap": {"n": int(boots_b.shape[0]),
                      "w": [[round(float(v), 6) for v in row] for row in boots_b],
                      "s_gen": [round(float(v), 6) for v in boots_s]},
        "notes": [
            "y and z standardised within source; w are within-source effects pooled "
            "over the short-text genre with source fixed effects (HC1 SE)",
            "S_gen is a declared modelling choice (generation = 60 min); the level "
            "of R is NOT identified by these data, only relative ordering is",
            "measured proxies differ per platform (display heat / upvotes / views / "
            "citations); rows are not comparable as absolute quantities",
            "scholarly abstracts are out-of-domain for slogans and are NOT used to "
            "fit the demo calibration",
        ],
    }
    report = {"tool": model["tool"], "createdUtc": model["createdUtc"],
              "n_items": len(rows_all),
              "n_short_text": len(rows_short), "n_scholarly": len(rows_schol),
              "correlations": corr, "per_source": per_source,
              "validation": model["validation"],
              "model": {k: model[k] for k in
                        ("formula", "s_gen", "s_gen_by_dt", "mu_ref", "sd_ref",
                         "w", "w_ci95", "w_hc1_se", "w_pooled_all_sources",
                         "w_scholarly_only", "r_summary_all",
                         "r_summary_outcome_items", "r_summary_short_text")}}
    json.dump(model, open(OUT_MODEL, "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    json.dump(report, open(OUT_REPORT, "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    write_md(report, model)
    log("wrote %s" % OUT_MODEL)
    return 0


def write_md(report, model):
    c = report["correlations"]
    lines = ["# Measured feature -> spread associations and calibrated R model", "",
             "Generated %s by `tools/memetic_pattern_mining.py`." %
             report["createdUtc"], "",
             "Outcome-bearing items: **%d** (%d short-text / %d scholarly) from"
             " `items_features_hashed.json` (hashed ids + numeric features only)." %
             (report["n_items"], report["n_short_text"], report["n_scholarly"]),
             "",
             "y = log1p(measured per-source spread proxy), standardised within"
             " source; z standardised within source. Correlations are"
             " **associational**, not causal.", "",
             "## Pooled within-source associations", "",
             "| feature | raw mean | nonzero | Pearson r | 95% CI (item boot) |"
             " 95% CI (source-cluster boot) | Spearman rho |",
             "|---|---|---|---|---|---|---|"]
    for k, v in c.items():
        lines.append("| %s | %.3f | %.2f | %s | [%s, %s] | [%s, %s] | %s |" % (
            k, v["mean_raw"], v["frac_nonzero"], _f(v["pearson_r"]),
            _f(v["ci95_item_boot"][0]), _f(v["ci95_item_boot"][1]),
            _f(v["ci95_source_cluster_boot"][0]),
            _f(v["ci95_source_cluster_boot"][1]), _f(v["spearman_rho"])))
    keys = list(c.keys())
    lines += ["", "## Per-source associations (r)", "",
              "| source | n | " + " | ".join(keys) + " |",
              "|---|---|" + "---|" * len(keys)]
    for s, d in report["per_source"].items():
        lines.append("| %s | %d | %s |" % (s, d["n"], " | ".join(
            _f(d[k]["r"]) for k in keys)))
    lines += ["", "## Calibrated model", "", "```",
              "R_i = S_gen * exp( w . ztilde_i ),   ztilde = (z - mu_ref) / sd_ref",
              "S_gen = %.4f   (generation dt = %d min, median attention survival)" %
              (model["s_gen"], model["gen_dt_min"]),
              "reference corpus: %s (n=%d)" % (
                  "+".join(model["reference_corpus"]["sources"]),
                  model["reference_corpus"]["n"])]
    lines.append("w = [%s]" % ", ".join("%+.4f" % w for w in model["w"]))
    lines += ["```", "", "| feature | w | HC1 SE | 95% CI |", "|---|---|---|---|"]
    for j, k in enumerate(model["feature_keys"]):
        lines.append("| %s | %+.4f | %.4f | [%+.4f, %+.4f] |" % (
            k, model["w"][j], model["w_hc1_se"][j],
            model["w_ci95"][k][0], model["w_ci95"][k][1]))
    v = model["validation"]
    cv = v["5fold_short_text"]
    lines += ["", "## Held-out validation (short-text calibration set)", "",
              "| test | fitted R2 | fitted MAE | legacy v1 R2 | legacy v1 MAE |",
              "|---|---|---|---|---|",
              "| 5-fold CV | %.4f | %.4f | %.4f | %.4f |" % (
                  cv["fitted"]["r2"], cv["fitted"]["mae"],
                  cv["legacy_fixed_weights"]["r2"],
                  cv["legacy_fixed_weights"]["mae"]),
              "| short-text fit -> scholarly test | %.4f | %.4f | - | - |" % (
                  v["short_text_fit_test_scholarly"]["r2"],
                  v["short_text_fit_test_scholarly"]["mae"])]
    for s, d in v["leave_one_source_out_short_text"].items():
        lines.append("| leave-out %s | %.4f | %.4f | %.4f | %.4f |" % (
            s, d["r2_fitted"], d["mae_fitted"], d["r2_legacy"], d["mae_legacy"]))
    rs = model["r_summary_all"]
    lines += ["", "Modelled R over all %d corpus items (reference scaling): p10 %.3f"
              " / p50 %.3f / p90 %.3f, mean %.3f, fraction >= 1: %.5f." % (
                  rs.get("n"), rs.get("p10"), rs.get("p50"), rs.get("p90"),
                  rs.get("mean"), rs.get("fraction_ge_1")),
              "", "Generation-interval sensitivity: " + "; ".join(
                  "%s median %.3f (sticky stratum %.3f)" % (
                      k, d["median"], d.get("sticky_stratum_median") or float("nan"))
                  for k, d in model["s_gen_by_dt"].items()) + "."]
    open(OUT_MD, "w", encoding="utf-8").write("\n".join(lines) + "\n")
    log("wrote %s" % OUT_MD)


def _f(v):
    return "n/a" if v is None else ("%+.3f" % v)


if __name__ == "__main__":
    sys.exit(main())
