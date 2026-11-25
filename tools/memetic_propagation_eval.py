#!/usr/bin/env python3
"""memetic_propagation_eval.py - run the PRE-REGISTERED protocol.

OFFLINE ONLY.  CPU.  No network.  No production code.  No git.

Inputs : doc/v10.1/memetic_data/propagation/features_{ep1,ep2,s2}.npz
Outputs: doc/v10.1/memetic_data/propagation/results.json (+ console table)

Conventions frozen in doc/v10.1/memetic_propagation_prereg_v2.md:
  * EP1 primary: fanqie one-step rate, train < 2026-11-20, test >= 2026-11-20
  * EP2 secondary: pooled 3-board rate, train < 2026-11-16
  * R2 = 1 - SSE_test / SST_test(train mean)   (fixed baseline)
  * OLS for k <= 30, ridge(alpha=1) otherwise; train-only standardisation
  * CI = date-cluster bootstrap, 1000 draws, fixed predictions, seed 20261125
"""
import json
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROP = os.path.join(ROOT, "doc", "v10.1", "memetic_data", "propagation")
SEED = 20261125
N_BOOT = 1000
ALPHA = 1.0
MIN_K_OLS = 30


def log(m):
    print("[prop-eval] %s" % m, flush=True)


# ---------------------------------------------------------------------------
def fit_predict(Xtr, ytr, Xte, alpha=ALPHA):
    """OLS for k <= 30, ridge otherwise.  A rank-deficient standardised design
    (e.g. board dummies + all board x ln_v interactions) is fitted with ridge
    regardless of k: the OLS min-norm solution cancels only at the training
    configuration and explodes on slight extrapolation (recorded deviation D1).
    """
    mu, sd = Xtr.mean(0), Xtr.std(0)
    sd[sd == 0] = 1.0
    Ztr, Zte = (Xtr - mu) / sd, (Xte - mu) / sd
    ym = float(ytr.mean())
    yc = ytr - ym
    k = Ztr.shape[1]
    rank = np.linalg.matrix_rank(Ztr)
    if k <= MIN_K_OLS and rank == k:
        coef, *_ = np.linalg.lstsq(Ztr, yc, rcond=None)
        tag = "ols"
    else:
        A = Ztr.T @ Ztr + alpha * np.eye(k)
        coef = np.linalg.solve(A, Ztr.T @ yc)
        tag = "ridge" if k > MIN_K_OLS else "ridge(rank)"
    return Zte @ coef + ym, coef, mu, sd, tag


def r2_fixed(y, pred, base):
    sse = float(((y - pred) ** 2).sum())
    sst = float(((y - base) ** 2).sum())
    return 1.0 - sse / sst if sst > 0 else float("nan")


def rankdata(a):
    """average ranks (ties), no scipy dependency"""
    order = np.argsort(a, kind="mergesort")
    ranks = np.empty(len(a), dtype=float)
    ranks[order] = np.arange(1, len(a) + 1, dtype=float)
    # tie average
    s = np.sort(a)
    i = 0
    while i < len(s):
        j = i
        while j + 1 < len(s) and s[j + 1] == s[i]:
            j += 1
        if j > i:
            avg = 0.5 * (i + j) + 1.0
            mask = a == s[i]
            ranks[mask] = avg
        i = j + 1
    return ranks


def spearman(y, p):
    if len(y) < 3 or np.std(y) == 0 or np.std(p) == 0:
        return float("nan")
    ry, rp = rankdata(y), rankdata(p)
    ry = ry - ry.mean()
    rp = rp - rp.mean()
    d = np.sqrt((ry ** 2).sum() * (rp ** 2).sum())
    return float((ry * rp).sum() / d) if d > 0 else float("nan")


def auc_score(y, s):
    pos, neg = (s[y == 1]), (s[y == 0])
    if len(pos) == 0 or len(neg) == 0:
        return float("nan")
    r = rankdata(np.concatenate([pos, neg]))
    return float((r[:len(pos)].sum() - len(pos) * (len(pos) + 1) / 2.0)
                 / (len(pos) * len(neg)))


def boot_ci(y, pred, base, date_idx, n_boot=N_BOOT, metric="r2", rng=None):
    """date-cluster bootstrap: resample test prediction dates with replacement."""
    rng = rng or np.random.default_rng(SEED)
    ud = np.unique(date_idx)
    groups = [np.flatnonzero(date_idx == d) for d in ud]
    vals = []
    for _ in range(n_boot):
        pick = rng.integers(0, len(ud), len(ud))
        idx = np.concatenate([groups[k] for k in pick])
        if metric == "r2":
            v = r2_fixed(y[idx], pred[idx], base)
        elif metric == "spearman":
            v = spearman(y[idx], pred[idx])
        elif metric == "auc":
            v = auc_score(y[idx], pred[idx])
        else:
            raise ValueError(metric)
        vals.append(v)
    vals = np.asarray(vals, dtype=float)
    vals = vals[np.isfinite(vals)]
    if len(vals) < 50:
        return [float("nan"), float("nan")]
    return [float(np.percentile(vals, 2.5)), float(np.percentile(vals, 97.5))]


def boot_ci_paired(y, pred_a, pred_b, base, date_idx, n_boot=N_BOOT, rng=None):
    """CI of R2(a) - R2(b) with the same date resamples (paired)."""
    rng = rng or np.random.default_rng(SEED + 1)
    ud = np.unique(date_idx)
    groups = [np.flatnonzero(date_idx == d) for d in ud]
    vals = []
    for _ in range(n_boot):
        pick = rng.integers(0, len(ud), len(ud))
        idx = np.concatenate([groups[k] for k in pick])
        vals.append(r2_fixed(y[idx], pred_a[idx], base)
                    - r2_fixed(y[idx], pred_b[idx], base))
    vals = np.asarray(vals, dtype=float)
    vals = vals[np.isfinite(vals)]
    return [float(np.percentile(vals, 2.5)), float(np.percentile(vals, 97.5))]


def boot_ci_cluster(y, pred, base, groups, n_boot=N_BOOT, metric="r2", rng=None):
    """cluster bootstrap over an arbitrary group vector (e.g. item_id)."""
    rng = rng or np.random.default_rng(SEED + 7)
    ug = np.unique(groups)
    gidx = [np.flatnonzero(groups == g) for g in ug]
    vals = []
    for _ in range(n_boot):
        pick = rng.integers(0, len(ug), len(ug))
        idx = np.concatenate([gidx[k] for k in pick])
        vals.append(r2_fixed(y[idx], pred[idx], base) if metric == "r2"
                    else spearman(y[idx], pred[idx]))
    vals = np.asarray(vals, dtype=float)
    vals = vals[np.isfinite(vals)]
    if len(vals) < 50:
        return [float("nan"), float("nan")]
    return [float(np.percentile(vals, 2.5)), float(np.percentile(vals, 97.5))]


def p_sign(vals, ci):
    """"one-sided-ish" summary: share of bootstrap draws on one side of 0."""
    return float(max((np.array(ci) > 0).mean(), (np.array(ci) < 0).mean()))


# ---------------------------------------------------------------------------
BLOCKS = {"C": ["C"], "CK": ["C", "K"], "CKT": ["C", "K", "T"],
          "CKTG": ["C", "K", "T", "G"], "P": ["P"], "PF": ["P", "F"],
          "PF_C": ["P", "F", "C"], "PF_CKTG": ["P", "F", "C", "K", "T", "G"],
          "FULL": ["P", "F", "C", "K", "T", "G"], "F": ["F"]}


def endpoint(d, name, tag, y_key="y", cut=None):
    names = json.loads(str(d["names"]))
    y = d[y_key].astype(np.float64)
    if cut is None:
        tr = d["train"].astype(bool)
    else:
        tc = int(np.datetime64(cut, "D").astype(np.int64))
        tr = d["date_idx"].astype(np.int64) < tc
    base = float(y[tr].mean())
    didx = d["date_idx"][~tr]
    cols = {}
    off = 0
    for b in ["C", "K", "T", "G", "P", "F"]:
        if b in d:
            M = d[b].astype(np.float64)
            cols[b] = (M, names[b])
    res = {"endpoint": name, "tag": tag, "n_train": int(tr.sum()),
           "n_test": int((~tr).sum()), "base_train_mean": base,
           "y_train_sd": float(y[tr].std()), "y_test_sd": float(y[~tr].std()),
           "n_test_dates": int(len(np.unique(didx))), "models": {}}
    preds = {}
    for mname, blocks in BLOCKS.items():
        X = np.hstack([cols[b][0] for b in blocks])
        fn = sum([cols[b][1] for b in blocks], [])
        p, coef, mu, sd, estim = fit_predict(X[tr], y[tr], X[~tr])
        preds[mname] = p
        r2 = r2_fixed(y[~tr], p, base)
        sp = spearman(y[~tr], p)
        res["models"][mname] = {
            "blocks": blocks, "k": int(X.shape[1]), "estimator": estim,
            "r2": r2,
            "r2_ci": boot_ci(y[~tr], p, base, didx),
            "r2_ci_item_cluster": boot_ci_cluster(
                y[~tr], p, base, d["item_id"][~tr].astype(str)),
            "spearman": sp,
            "spearman_ci": boot_ci(y[~tr], p, base, didx, metric="spearman"),
            "resid_sd_test": float(np.std(y[~tr] - p)),
            "pred_sd_test": float(np.std(p)),
            "coef": {n: float(c) for n, c in zip(fn, coef)},
        }
    # pre-registered contrasts
    res["contrasts"] = {}
    for a, b in [("CKTG", "P"), ("CKTG", "PF"), ("FULL", "PF"),
                 ("PF_C", "PF"), ("PF", "CKTG"), ("P", "F"),
                 ("FULL", "P"), ("C", "CK"), ("CK", "CKTG")]:
        res["contrasts"]["%s_minus_%s" % (a, b)] = {
            "d_r2": res["models"][a]["r2"] - res["models"][b]["r2"],
            "ci": boot_ci_paired(y[~tr], preds[a], preds[b], base, didx),
        }
    full_r2 = res["models"]["FULL"]["r2"]
    d_content = res["contrasts"]["FULL_minus_PF"]["d_r2"]
    res["content_marginal"] = {
        "d_r2_CKTG_over_PF": d_content,
        "d_r2_C_over_PF": res["contrasts"]["PF_C_minus_PF"]["d_r2"],
        "share_of_full": (d_content / full_r2) if full_r2 > 0 else None,
        "share_of_full_C_over_PF": (
            res["contrasts"]["PF_C_minus_PF"]["d_r2"] / full_r2)
        if full_r2 > 0 else None,
    }
    res["content_share_of_full"] = (d_content / full_r2) if full_r2 > 0 else None
    res["platform_share_of_full"] = (
        res["contrasts"]["PF_minus_CKTG"]["d_r2"] / full_r2) if full_r2 > 0 else None
    # alpha sensitivity on the two wide sets
    res["alpha_sensitivity"] = {}
    for mname in ["CKTG", "FULL", "PF"]:
        blocks = BLOCKS[mname]
        X = np.hstack([cols[b][0] for b in blocks])
        row = {}
        for a in [0.1, 1.0, 10.0]:
            p, *_ = fit_predict(X[tr], y[tr], X[~tr], alpha=a)
            row[str(a)] = r2_fixed(y[~tr], p, base)
        res["alpha_sensitivity"][mname] = row
    return res, preds


def main():
    out = {"prereg_sha256": json.load(
        open(os.path.join(PROP, "prereg.sha256"), encoding="utf-8"))["sha256"],
        "seed": SEED, "n_boot": N_BOOT, "alpha": ALPHA}

    # ---------------- EP1 (primary) ----------------
    d1 = dict(np.load(os.path.join(PROP, "features_ep1.npz"), allow_pickle=True))
    ep1, preds1 = endpoint(d1, "EP1_fanqie_rate", "primary")
    # cold-start subset (S4): test pairs whose item is first seen on/after cut
    cold = d1["cold"].astype(bool)
    tr = d1["train"].astype(bool)
    sub = (~tr) & cold
    if sub.sum() > 30:
        y = d1["y"].astype(np.float64)
        base = float(y[tr].mean())
        didx = d1["date_idx"][sub]
        names = json.loads(str(d1["names"]))
        cols = {b: d1[b].astype(np.float64) for b in ["C", "K", "T", "G", "P", "F"]}
        row = {"n": int(sub.sum()), "n_dates": int(len(np.unique(didx)))}
        for mname in ["C", "CKTG", "PF", "FULL"]:
            blocks = BLOCKS[mname]
            X = np.hstack([cols[b] for b in blocks])
            p, *_ = fit_predict(X[tr], y[tr], X[sub])
            row[mname] = {"r2": r2_fixed(y[sub], p, base),
                          "spearman": spearman(y[sub], p),
                          "r2_ci": boot_ci(y[sub], p, base, didx),
                          "spearman_ci": boot_ci(y[sub], p, base, didx,
                                                 metric="spearman")}
        ep1["cold_start"] = row
    out["ep1"] = ep1

    # ---------------- EP2 (pooled, decomposition) ----------------
    d2 = dict(np.load(os.path.join(PROP, "features_ep2.npz"), allow_pickle=True))
    ep2, preds2 = endpoint(d2, "EP2_pooled_rate", "secondary")
    out["ep2"] = ep2

    # POST-HOC sensitivity EP2b (NOT a gate): pooled design restricted to the
    # post-2026-11-16 collector regime, cut at 2026-11-20.  EP2's own cut sits on
    # the fanqie board expansion, so its test window is a different population;
    # EP2b keeps the platform contrast but inside one regime.
    d2b = dict(d2)
    ep2b, _ = endpoint(d2b, "EP2b_pooled_in_regime", "posthoc_sensitivity",
                       cut="2026-11-20")
    ep2b["note"] = ("post-hoc sensitivity, added after seeing EP2 fail "
                    "transportability across the 2026-11-16 fanqie regime "
                    "change; row subset of features_ep2 (whose tok/wg corpus "
                    "statistics remain train-only on the earlier window)")
    out["ep2b"] = ep2b

    # dt==1 only robustness (S3): same protocol, one-day steps only
    dt = d1["dt"].astype(np.int64)
    keep = dt == 1
    if keep.sum() > 100:
        y = d1["y"].astype(np.float64)
        trk = tr & keep
        tek = (~tr) & keep
        base = float(y[trk].mean())
        didx = d1["date_idx"][tek]
        names = json.loads(str(d1["names"]))
        cols = {b: d1[b].astype(np.float64) for b in ["C", "K", "T", "G", "P", "F"]}
        row = {"n_train": int(trk.sum()), "n_test": int(tek.sum())}
        for mname in ["C", "CKTG", "PF", "FULL"]:
            X = np.hstack([cols[b] for b in BLOCKS[mname]])
            p, *_ = fit_predict(X[trk], y[trk], X[tek])
            row[mname] = {"r2": r2_fixed(y[tek], p, base),
                          "spearman": spearman(y[tek], p),
                          "r2_ci": boot_ci(y[tek], p, base, didx)}
        ep1["s3_dt1_only"] = row
    out["ep1"] = ep1
    d = dict(np.load(os.path.join(PROP, "features_s2.npz"), allow_pickle=True))
    y = d["y"].astype(np.float64)
    tr = d["train"].astype(bool)
    base = float(y[tr].mean())
    didx = d["date_idx"][~tr]
    cols = {b: d[b].astype(np.float64) for b in ["C", "K", "T", "G"]}
    s2 = {"endpoint": "S2_douyin_persistence", "n_train": int(tr.sum()),
          "n_test": int((~tr).sum()), "base_rate_train": base,
          "pos_test": int(y[~tr].sum()), "models": {}}
    for mname, blocks in [("C", ["C"]), ("CKTG", ["C", "K", "T", "G"])]:
        X = np.hstack([cols[b] for b in blocks])
        p, *_ = fit_predict(X[tr], y[tr], X[~tr])
        s2["models"][mname] = {"k": int(X.shape[1]),
                               "auc": auc_score(y[~tr], p),
                               "auc_ci": boot_ci(y[~tr], p, base, didx,
                                                 metric="auc"),
                               "spearman": spearman(y[~tr], p)}
    out["s2"] = s2

    out["generated_utc"] = __import__("datetime").datetime.now(
        __import__("datetime").timezone.utc).isoformat()
    with open(os.path.join(PROP, "results.json"), "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)

    def show(label, r):
        print("\n== %s  n_train=%d n_test=%d  y_train_sd=%.4f"
              % (label, r["n_train"], r["n_test"], r["y_train_sd"]))
        print("%-6s %7s %8s %-22s %8s %-20s" %
              ("model", "k", "R2", "R2 CI", "rho", "rho CI"))
        for m in ["C", "CK", "CKT", "CKTG", "P", "PF", "PF_C", "PF_CKTG",
                  "F", "FULL"]:
            v = r["models"][m]
            print("%-6s %7d %+8.4f [%+.4f,%+.4f] %+8.4f [%+.4f,%+.4f] %s "
                  "(item CI [%+.4f,%+.4f])" %
                  (m, v["k"], v["r2"], v["r2_ci"][0], v["r2_ci"][1],
                   v["spearman"], v["spearman_ci"][0], v["spearman_ci"][1],
                   v["estimator"], v["r2_ci_item_cluster"][0],
                   v["r2_ci_item_cluster"][1]))
        print("-- contrasts (paired date-cluster bootstrap)")
        for k, v in r["contrasts"].items():
            print("   %-18s dR2=%+.4f [%+.4f,%+.4f]" %
                  (k, v["d_r2"], v["ci"][0], v["ci"][1]))
        if r.get("content_share_of_full") is not None:
            print("   content_share=%.3f  platform_share=%.3f"
                  % (r["content_share_of_full"], r["platform_share_of_full"]))

    show("EP1 fanqie rate (PRIMARY)", ep1)
    show("EP2 pooled rate (SECONDARY)", ep2)
    show("EP2b pooled in-regime (POST-HOC)", ep2b)
    print("\nS2 douyin persistence: AUC C=%.4f %s  CKTG=%.4f %s" % (
        s2["models"]["C"]["auc"], s2["models"]["C"]["auc_ci"],
        s2["models"]["CKTG"]["auc"], s2["models"]["CKTG"]["auc_ci"]))
    log("wrote results.json")


if __name__ == "__main__":
    sys.exit(main())
