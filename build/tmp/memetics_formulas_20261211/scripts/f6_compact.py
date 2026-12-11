"""f6_compact.py -- what a *readable* propagation law is actually worth.

Symbolic regression's best-scoring program (§3.6) is unreadable.  Its parsimony-constrained arm
collapses to a single monotone transform of one feature (history-block strength), which is itself
the interesting result: the cell-level leak-free R² is very nearly a function of the history block
alone.  This script makes that quantitative by fitting a small ladder of closed forms -- from
"constant" to "quadratic in history strength" to "additive in five interpretable terms" -- on the
same RANDOM and GROUPED cell splits that f4_models.py used, and reporting held-out R² for all 3
repeats of each scheme.

Output: results/compact_laws.json
"""
import os, json
import numpy as np
import pandas as pd
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LinearRegression

OUT = r"E:\079\v6.0Alixander\phoenix\build\tmp\memetics_formulas_20261211"
SEED = 20261211
NSPLIT = 3


def r2(y, p):
    y = np.asarray(y, float)
    p = np.asarray(p, float)
    ss = np.sum((y - y.mean()) ** 2)
    return float(1 - np.sum((y - p) ** 2) / ss)


def make_splits(df):
    boards = df["board"].to_numpy()
    slices = (df["board"] + "|" + df["split"] + "|"
              + df["horizon"].astype(str)).to_numpy()
    out = {}
    rng = np.random.default_rng(SEED)
    rand = []
    for s in range(NSPLIT):
        tr = np.zeros(len(df), bool)
        for b in np.unique(boards):
            idx = np.where(boards == b)[0]
            perm = rng.permutation(idx)
            tr[perm[:len(perm) // 2]] = True
        rand.append(tr)
    out["random"] = rand
    rng = np.random.default_rng(SEED + 7717)
    grp = []
    for s in range(NSPLIT):
        us = np.unique(slices)
        pick = rng.permutation(us)
        test_slices = set(pick[:len(us) // 2].tolist())
        grp.append(~np.isin(slices, list(test_slices)))
    out["grouped"] = grp
    return out


def laws(df):
    """name -> (form string, fit(Xtr,ytr) -> (pred_tr, pred_te, callable_on_new_df))"""
    h = df["horizon"].to_numpy(float)
    hist = df["r2_hist"].to_numpy(float)
    lgn = ((df["log_n"] - 8.0) / 2.0).to_numpy(float)
    dec = ((df["decile"] - 5.5) / 4.5).to_numpy(float)
    reg = df["regime"].to_numpy(float)
    cols = {"hist": hist, "inv_h": 1.0 / h, "lgn": lgn, "regime": reg, "dec": dec}

    def factory(names, label):
        def fit(tr):
            X = np.column_stack([cols[n] for n in names])
            lr = LinearRegression().fit(X[tr], y[tr])
            return lr.predict(X[tr]), lr.predict(X[~tr]), dict(
                zip(names, [float(c) for c in lr.coef_])) | {"intercept":
                                                             float(lr.intercept_)}
        return (label, names, fit)

    def quad_fit(tr):
        X = np.column_stack([hist, hist ** 2])
        lr = LinearRegression().fit(X[tr], y[tr])
        return (lr.predict(X[tr]), lr.predict(X[~tr]),
                {"hist": float(lr.coef_[0]), "hist2": float(lr.coef_[1]),
                 "intercept": float(lr.intercept_)})

    def iso_fit(tr):
        iso = IsotonicRegression(out_of_bounds="clip").fit(hist[tr], y[tr])
        return (iso.predict(hist[tr]), iso.predict(hist[~tr]), {})

    def const_fit(tr):
        m = y[tr].mean()
        return np.full(tr.sum(), m), np.full((~tr).sum(), m), {"mean": float(m)}

    return {
        "constant": (const_fit, "y = mean"),
        "linear_hist": (factory(["hist"], "y = a + b*hist")[2],
                        "y = a + b*hist"),
        "quad_hist": (quad_fit, "y = a + b*hist + c*hist^2"),
        "hist_plus_inv_h": (factory(["hist", "inv_h"], "")[2], "y = a + b*hist + c*(1/h)"),
        "four_term": (factory(["hist", "inv_h", "lgn", "regime"], "")[2],
                      "y = a + b*hist + c*(1/h) + d*lgn + e*regime"),
        "five_term": (factory(["hist", "inv_h", "lgn", "regime", "dec"], "")[2],
                      "y = a + b*hist + c*(1/h) + d*lgn + e*regime + f*dec"),
        "isotonic_hist": (iso_fit, "y = g(hist), g monotone non-decreasing (isotonic)"),
    }


def main():
    df = pd.read_csv(os.path.join(OUT, "results", "cells_used.csv"))
    global y
    y = df["y_raw_rate"].to_numpy(float)
    sp = make_splits(df)
    L = laws(df)
    res = {"laws": {}, "n_cells": int(len(df)), "splits": {}}
    for scheme, splits in sp.items():
        res["splits"][scheme] = []
        for s, tr in enumerate(splits):
            res["splits"][scheme].append({"n_train": int(tr.sum()),
                                          "n_test": int((~tr).sum())})
            for name, (fit, form) in L.items():
                ptr, pte, coef = fit(tr)
                res["laws"].setdefault(name, {"form": form, "runs": {}})["runs"].setdefault(
                    scheme, []).append({"r2_train": r2(y[tr], ptr),
                                        "r2_test": r2(y[~tr], pte), "coef": coef})
    for name, v in res["laws"].items():
        for scheme, runs in v["runs"].items():
            v[f"{scheme}_mean"] = float(np.mean([r["r2_test"] for r in runs]))
            v[f"{scheme}_sd"] = float(np.std([r["r2_test"] for r in runs]))
    json.dump(res, open(os.path.join(OUT, "results", "compact_laws.json"), "w",
                        encoding="utf-8"), indent=1, ensure_ascii=False)
    for scheme in ("random", "grouped"):
        print(f"\n== {scheme} ==")
        for k, v in sorted(res["laws"].items(), key=lambda kv: -kv[1][f"{scheme}_mean"]):
            r0 = v["runs"][scheme][0]
            print(f"  {k:20s} R2={v[f'{scheme}_mean']:+.4f} sd={v[f'{scheme}_sd']:.4f}  "
                  f"train={r0['r2_train']:+.4f}")
            print(f"      {v['form']}")
            if r0["coef"]:
                print("      coef:", {a: round(b, 4) for a, b in r0["coef"].items()})


if __name__ == "__main__":
    main()
