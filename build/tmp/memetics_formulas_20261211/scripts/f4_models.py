"""f4_models.py -- symbolic regression for the propagation law + neural / GBM check.

Input : results/cells.csv (built by f1_cells.py): one row per board x split x horizon x
        rank-decile x hour-bin, target = leak-free out-of-sample R2 of the F+P ridge.
Target: y_raw_rate.
Features (all leak-free; the leaky `mom_k_rate` column is never touched):
        b_weibo, b_bili, b_lzy       board indicators
        h_s      = horizon/12        normalised horizon
        lgn      = (log n - 8)/2     normalised log cell size
        regime   = 1 if split B (2026 / forward extrapolation) else 0
        dec      = (decile - 5.5)/4.5  normalised rank decile
        hs1, hc1, hs2, hc2           hour harmonics of the cell's mean hour
        hist     = r2_hist           history-block strength (F-only cell R2)

TWO split schemes, because cells inside one (board, split, horizon) slice are correlated:
  RANDOM  -- half the CELLS at random, stratified by board (the literal protocol requested)
  GROUPED -- half the SLICES (board|split|horizon) are held out entirely, so no test cell
             shares a slice with any training cell (the honest generalisation test)
3 repeats each, fixed seeds.  Every model in a row of the comparison table sees exactly the
same train and test cells.

Symbolic regression: gplearn with function_set = add/sub/mul/div/sqrt/log/exp.  gplearn 0.4.3
ships no `exp`, so a clipped exp is registered before use.  A small configuration search
(parsimony x init depth x metric) is scored on an inner 25 % holdout of the TRAINING cells
only, then the winner is refit on the full training half.

Output: results/models.json, results/cells_used.csv
"""
import os, sys, json, time, warnings
import numpy as np
import pandas as pd

warnings.filterwarnings("ignore")
OUT = r"E:\079\v6.0Alixander\phoenix\build\tmp\memetics_formulas_20261211"
from sklearn.ensemble import HistGradientBoostingRegressor          # noqa: E402
from sklearn.neural_network import MLPRegressor                     # noqa: E402
from sklearn.linear_model import LinearRegression                   # noqa: E402
from sklearn.preprocessing import StandardScaler                    # noqa: E402
from gplearn.genetic import SymbolicRegressor                       # noqa: E402
import gplearn.functions as GF                                      # noqa: E402

if "exp" not in GF._function_map:
    GF._function_map["exp"] = GF.make_function(
        function=lambda x: np.exp(np.clip(x, -20.0, 20.0)), name="exp",
        arity=1, wrap=True)
import gplearn.genetic as GG                                        # noqa: E402
GG._function_map = GF._function_map

FEATS = ["b_weibo", "b_bili", "b_lzy", "h_s", "lgn", "regime", "dec",
         "hs1", "hc1", "hs2", "hc2", "hist"]
FUNCS = ("add", "sub", "mul", "div", "sqrt", "log", "exp")
NSPLIT = 3
SEED = 20261211
SR_CONFIGS = [
    # gplearn adds parsimony_coefficient * program_length to the fitness, so for an MSE
    # fitness of order 1e-2 the coefficient must be ~1e-5..1e-3 or every program loses to
    # a constant (a 0.03 grid collapsed to "0.383" in the first attempt).  The grid
    # brackets that scale and also tries the MAE metric, whose fitness scale is ~1e-1.
    {"parsimony_coefficient": 1e-5, "init_depth": (1, 4), "metric": "mse"},
    {"parsimony_coefficient": 1e-4, "init_depth": (1, 4), "metric": "mse"},
    {"parsimony_coefficient": 1e-3, "init_depth": (1, 4), "metric": "mse"},
    {"parsimony_coefficient": 5e-4, "init_depth": (1, 4),
     "metric": "mean absolute error"},
]
SR_POP = 1200
SR_GEN = 20
# a deliberately parsimony-constrained arm: depth <= 3 and a parsimony coefficient that is
# ~1 % of the fitness scale, so the result is a law a human can read, at the cost of fit.
# Its held-out R2 is what "an interpretable symbolic law" is actually worth on this target.
# (depth <= 2 was tried first and collapsed to a constant: a 2-deep expression carries no
# information here, which is itself part of the result.)
COMPACT_CFG = {"parsimony_coefficient": 1e-4, "init_depth": (1, 3), "metric": "mse"}


def prep(df):
    d = df.copy()
    d["h_s"] = d["horizon"] / 12.0
    d["lgn"] = (d["log_n"] - 8.0) / 2.0
    d["dec"] = (d["decile"] - 5.5) / 4.5
    d["hist"] = d["r2_hist"]
    for a, b in (("hs1", "h_sin1"), ("hc1", "h_cos1"), ("hs2", "h_sin2"),
                 ("hc2", "h_cos2")):
        d[a] = d[b]
    return d


def r2(y, p):
    y = np.asarray(y, float)
    p = np.asarray(p, float)
    ss = np.sum((y - y.mean()) ** 2)
    return float(1 - np.sum((y - p) ** 2) / ss) if ss > 0 else np.nan


# ------------------------------------------------------------------ baselines --
def fit_invh(h, y):
    A = np.column_stack([np.ones(len(h)), 1.0 / h])
    coef, *_ = np.linalg.lstsq(A, y, rcond=None)
    return coef


def pred_invh(c, h):
    return c[0] + c[1] / np.asarray(h, float)


def fit_exph(h, y):
    best = None
    for b in np.exp(np.linspace(np.log(0.02), np.log(80.0), 3000)):
        e = np.exp(-b / h)
        a = float(e @ y / (e @ e))
        sse = float(np.sum((y - a * e) ** 2))
        if best is None or sse < best[0]:
            best = (sse, a, b)
    return {"a": best[1], "b": best[2]}


def pred_exph(p, h):
    return p["a"] * np.exp(-p["b"] / np.asarray(h, float))


def sr_fit(X, y, seed, cfg):
    sr = SymbolicRegressor(
        population_size=SR_POP, generations=SR_GEN, tournament_size=20,
        p_crossover=0.7, p_subtree_mutation=0.15, p_hoist_mutation=0.05,
        p_point_mutation=0.10, p_point_replace=0.10, function_set=FUNCS,
        const_range=(-2.0, 2.0), max_samples=0.9, verbose=0,
        random_state=seed, n_jobs=1, **cfg)
    sr.fit(X, y)
    return sr


def sr_select(Xtr, ytr, seed):
    """Pick a gplearn configuration on an inner 25 % holdout of the training cells."""
    rng = np.random.default_rng(seed + 991)
    m = rng.random(len(ytr)) < 0.75
    if m.sum() < 80 or (~m).sum() < 40:
        m = np.ones(len(ytr), bool)
    best, best_s = None, -np.inf
    for cfg in SR_CONFIGS:
        try:
            sr = sr_fit(Xtr[m], ytr[m], seed, cfg)
            s = r2(ytr[~m], sr.predict(Xtr[~m])) if (~m).sum() >= 40 else 0.0
        except Exception:  # noqa: BLE001
            s = -np.inf
        if s > best_s:
            best_s, best = s, cfg
    return best, best_s


# ------------------------------------------------------------------ the run ----
def run_scheme(df, X, y, boards, slices, scheme, nsplit, t0, res):
    rng = np.random.default_rng(SEED + (0 if scheme == "random" else 7717))
    rows = []
    for s in range(nsplit):
        if scheme == "random":
            tr = np.zeros(len(df), bool)
            for b in np.unique(boards):
                idx = np.where(boards == b)[0]
                perm = rng.permutation(idx)
                tr[perm[:len(perm) // 2]] = True
        else:
            us = np.unique(slices)
            pick = rng.permutation(us)
            test_slices = set(pick[:len(us) // 2].tolist())
            tr = ~np.isin(slices, list(test_slices))
        te = ~tr
        Xtr, Xte, ytr, yte = X[tr], X[te], y[tr], y[te]
        ht, hv = df["horizon"].to_numpy()[tr], df["horizon"].to_numpy()[te]
        row = {"n_train": int(tr.sum()), "n_test": int(te.sum())}
        row["constant"] = r2(yte, np.full(te.sum(), ytr.mean()))
        c1 = fit_invh(ht, ytr)
        row["inv_h"] = r2(yte, pred_invh(c1, hv))
        p2 = fit_exph(ht, ytr)
        row["exp_h"] = r2(yte, pred_exph(p2, hv))
        lr = LinearRegression().fit(Xtr, ytr)
        row["ols"] = r2(yte, lr.predict(Xte))
        gbm = HistGradientBoostingRegressor(
            max_iter=400, learning_rate=0.06, max_leaf_nodes=15,
            min_samples_leaf=8, l2_regularization=1.0, random_state=SEED + s)
        gbm.fit(Xtr, ytr)
        row["gbm"] = r2(yte, gbm.predict(Xte))
        sc = StandardScaler().fit(Xtr)
        mlp = MLPRegressor(hidden_layer_sizes=(32, 16), activation="relu",
                           solver="adam", alpha=1e-3, learning_rate_init=5e-3,
                           max_iter=4000, random_state=SEED + s, tol=1e-7)
        mlp.fit(sc.transform(Xtr), ytr)
        row["mlp"] = r2(yte, mlp.predict(sc.transform(Xte)))
        cfg, inner = sr_select(Xtr, ytr, SEED + s)
        sr = sr_fit(Xtr, ytr, SEED + s, cfg)
        row["sr"] = r2(yte, sr.predict(Xte))
        row["sr_train"] = r2(ytr, sr.predict(Xtr))
        src = sr_fit(Xtr, ytr, SEED + s + 5, COMPACT_CFG)
        row["sr_compact"] = r2(yte, src.predict(Xte))
        row["sr_compact_train"] = r2(ytr, src.predict(Xtr))
        rows.append(row)
        res["runs"].append({"scheme": scheme, "split": s, "cfg": cfg,
                            "inner_r2": float(inner), "row": row,
                            "expr": str(sr._program),
                            "length": int(sr._program.length_),
                            "expr_compact": str(src._program),
                            "length_compact": int(src._program.length_),
                            "ols_coef": dict(zip(FEATS, [float(v) for v in lr.coef_])),
                            "invh": {"a": float(c1[0]), "b": float(-c1[1])},
                            "exph": p2})
        print(f"  [{scheme} {s}] " + " ".join(f"{k}={row[k]:+.4f}" for k in
                                              ("inv_h", "exp_h", "ols", "gbm", "mlp",
                                               "sr", "sr_compact"))
              + f"  ({time.time()-t0:.0f}s)", flush=True)
        print(f"      SR[{cfg['parsimony_coefficient']},{cfg['init_depth']},"
              f"{cfg['metric']}]: {res['runs'][-1]['expr']}", flush=True)
        print(f"      SR_COMPACT: {src._program}", flush=True)
    summ = {}
    for k in ("constant", "inv_h", "exp_h", "ols", "gbm", "mlp", "sr", "sr_compact"):
        v = np.array([r[k] for r in rows], float)
        summ[k] = {"mean_r2_test": float(np.mean(v)), "sd": float(np.std(v)),
                   "min": float(np.min(v)), "max": float(np.max(v))}
    res["summary"][scheme] = summ
    res["gaps"][scheme] = {
        "gbm_minus_sr": summ["gbm"]["mean_r2_test"] - summ["sr"]["mean_r2_test"],
        "mlp_minus_sr": summ["mlp"]["mean_r2_test"] - summ["sr"]["mean_r2_test"],
        "ols_minus_sr": summ["ols"]["mean_r2_test"] - summ["sr"]["mean_r2_test"],
        "compact_minus_best_baseline": summ["sr_compact"]["mean_r2_test"] - max(
            summ["inv_h"]["mean_r2_test"], summ["exp_h"]["mean_r2_test"]),
        "gbm_minus_compact": summ["gbm"]["mean_r2_test"]
                             - summ["sr_compact"]["mean_r2_test"],
        "sr_minus_best_baseline": summ["sr"]["mean_r2_test"] - max(
            summ["inv_h"]["mean_r2_test"], summ["exp_h"]["mean_r2_test"])}
    return rows


def main():
    t0 = time.time()
    df = prep(pd.read_csv(os.path.join(OUT, "results", "cells.csv")))
    df = df[df["board"].isin(["weibo", "bili", "lzy"])].reset_index(drop=True)
    df.to_csv(os.path.join(OUT, "results", "cells_used.csv"), index=False)
    X = df[FEATS].to_numpy(float)
    y = df["y_raw_rate"].to_numpy(float)
    boards = df["board"].to_numpy()
    slices = (df["board"] + "|" + df["split"] + "|"
              + df["horizon"].astype(str)).to_numpy()
    print(f"cells={len(df)} boards={pd.Series(boards).value_counts().to_dict()} "
          f"slices={len(np.unique(slices))}", flush=True)
    res = {"features": FEATS, "target": "y_raw_rate",
           "scaling": {"h_s": "horizon/12", "lgn": "(log n - 8)/2",
                       "dec": "(decile - 5.5)/4.5"},
           "gplearn": {"function_set": list(FUNCS), "population": SR_POP, "generations": SR_GEN, "configs": len(SR_CONFIGS)},
           "n_cells": int(len(df)), "runs": [], "summary": {}, "gaps": {}}
    for scheme in ("random", "grouped"):
        res["summary"][scheme] = {}
        res["gaps"][scheme] = {}
        run_scheme(df, X, y, boards, slices, scheme, NSPLIT, t0, res)
    # extra grouped repeats using the remaining slices (a second, disjoint grouping)
    res["secs"] = round(time.time() - t0, 1)
    json.dump(res, open(os.path.join(OUT, "results", "models.json"), "w",
                        encoding="utf-8"), indent=1, ensure_ascii=False)
    for scheme in ("random", "grouped"):
        print(f"\n== {scheme} split: held-out R2, mean over {NSPLIT} repeats ==")
        for k, s in res["summary"][scheme].items():
            print(f"  {k:10s} {s['mean_r2_test']:+.4f} sd={s['sd']:.4f} "
                  f"[{s['min']:+.4f},{s['max']:+.4f}]")
        print("  gaps:", {k: round(v, 4) for k, v in res["gaps"][scheme].items()})
    print(f"saved ({time.time()-t0:.0f}s)", flush=True)


if __name__ == "__main__":
    main()
