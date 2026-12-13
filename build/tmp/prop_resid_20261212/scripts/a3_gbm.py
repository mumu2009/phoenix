"""a3_gbm.py -- GBM check on the residual question (task 1 importance + task 2 non-linearity).

For a fixed set of cells, fit HistGradientBoosting on
  (a) the base design  F+P                (44 columns)
  (b) base + every candidate covariate     (134 columns)
and report test R2 (against the train mean, so it is comparable to the ridge numbers),
the R2 gain over the base ridge, and permutation importance aggregated to feature groups.
Permutation importance is on 4,000 test rows with one repeat: enough to rank groups,
not enough to resolve two similar ones -- stated in the doc.

Output: results/gbm_cells.json
"""
import os, sys, json, time, argparse
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.inspection import permutation_importance

ROOT = r"E:\079\v6.0Alixander\phoenix\build\tmp\prop_resid_20261212"
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import a2_audit as A  # noqa: E402

SEED = 20261212
CELLS = [("weibo", "B", 1), ("weibo", "B", 6), ("weibo", "B", 12),
         ("weibo", "W", 1), ("weibo", "W", 6),
         ("bili", "B", 1), ("bili", "B", 6), ("bili", "B", 12),
         ("bili", "W", 1), ("bili", "W", 6),
         ("lzy", "B", 1), ("lzy", "B", 6)]


def gbm(Xtr, ytr, Xte, yte, tss, seed=SEED, iters=200):
    m = HistGradientBoostingRegressor(max_iter=iters, learning_rate=0.08,
                                      max_leaf_nodes=31, min_samples_leaf=40,
                                      l2_regularization=1.0, early_stopping=False,
                                      random_state=seed)
    m.fit(Xtr, ytr)
    pred = m.predict(Xte)
    return m, float(1.0 - ((yte - pred) ** 2).sum() / tss)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="gbm_cells.json")
    a = ap.parse_args()
    t0 = time.time()
    cmat, cov = A.load_content(), A.load_cov()
    out = []
    for board, split, h in CELLS:
        df = A.add_prior_runs(pd.read_parquet(
            os.path.join(A.ACC, "panel", A.SPEC[board]["panel"] + ".parquet")))
        (d0, d1), (t0_, t1) = A.SPEC[board]["splits"][split]
        dates = df["date"].to_numpy()
        y_all = df[f"r{h}"].to_numpy(np.float64)
        ok = df[f"r{h}_ok"].to_numpy(bool) & np.isfinite(y_all)
        rows = np.where(ok)[0]
        trm = (dates[rows] >= d0) & (dates[rows] <= d1)
        tem = (dates[rows] >= t0_) & (dates[rows] <= t1)
        sub = df.iloc[rows]
        X, gidx, names, miss, top = A.build_design(sub, cmat, cov, trm)
        rows, trm, tem = rows[miss], trm[miss], tem[miss]
        X, y = X[miss], y_all[rows]
        Xtr, Xte = A.G.standardise(X[trm], X[tem])
        tmean = float(np.mean(y[trm]))
        ytr, yte = y[trm] - tmean, y[tem] - tmean
        tss = float((yte ** 2).sum())
        bi = A.idx_of(gidx, A.BASE)
        rec = {"board": board, "split": split, "horizon": h,
               "n_train": int(trm.sum()), "n_test": int(tem.sum()),
               "k_base": len(bi), "k_full": X.shape[1]}
        m1, r2_base = gbm(Xtr[:, bi], ytr, Xte[:, bi], yte, tss)
        rec["gbm_r2_base"] = r2_base
        rec["gbm_r2_base_delta_vs_ridge"] = r2_base
        m2, r2_full = gbm(Xtr, ytr, Xte, yte, tss)
        rec["gbm_r2_full"] = r2_full
        rec["gbm_extra_covariates"] = float(r2_full - r2_base)
        rng = np.random.default_rng(SEED)
        sel = rng.choice(len(yte), size=min(4000, len(yte)), replace=False)
        pi = permutation_importance(m2, Xte[sel], yte[sel], n_repeats=1,
                                    random_state=SEED, scoring="neg_mean_squared_error")
        imp = np.clip(pi.importances_mean, 0, None)
        group_of = {}
        for g, cols in gidx.items():
            for c in cols:
                group_of[c] = g
        gimp = {}
        for c, v in enumerate(imp):
            g = group_of.get(c, "?")
            gimp[g] = gimp.get(g, 0.0) + float(v)
        tot = sum(gimp.values()) or 1.0
        rec["importance"] = {k: {"abs": round(v, 5), "share": round(v / tot, 4)}
                             for k, v in sorted(gimp.items(), key=lambda x: -x[1])}
        out.append(rec)
        print(f"{board}/{split}/h{h}: ridge_base={rec.get('ridge_r2_FP')} "
              f"gbm_base={r2_base:.4f} gbm_full={r2_full:.4f} "
              f"extra={r2_full - r2_base:+.4f} | top: "
              f"{list(rec['importance'])[:4]} {time.time()-t0:.0f}s", flush=True)
        with open(os.path.join(ROOT, "results", a.out), "w", encoding="utf-8") as f:
            json.dump(out, f, indent=1)


if __name__ == "__main__":
    main()
