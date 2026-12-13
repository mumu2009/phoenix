"""a4_formula.py -- formula robustness: refit the family/size decay law WITH the corpus
kind level term the 2026-12-12 corpus-diversity round measured.

Model (generations, T in [0, 1.5], params in B):

    H(T, f, p, kind) = level_kind * exp(m_f + b * log10(p/0.36)) * (Hinf + H0 * exp(-k T))

`level_kind` is 1 for the frozen hot-search carrier and m_c for the 15 carrier kinds of
corpus_diversity_20261212.  The question is not whether the kind level exists (that round
measured it); it is whether *adding it changes Hinf, H0, k or b* beyond their CIs -- i.e.
whether the decay SHAPE is corpus-invariant.

Data (both cached, row-level retention, uniform kind-aware matcher):
  * tx_rows_merged.csv   -- 7 models x 4-6 temperatures, same-model chains, two runs
  * rows_scored.jsonl    -- 15 carrier kinds x 2 models x 1-3 temperatures (corpus round)
Cells are rebuilt from the rows with the frozen estimator (log retention on generations
1..8, H = -ln2/slope, right-censored at H = 500) so both sources use one estimator.
Intervals: seed-cluster bootstrap (resample seeds/payloads inside each cell, rebuild the
curves, refit); 200 draws.

Output: results/formula_fits.json, results/formula_kind_multipliers.csv
"""
import os, json, warnings
import numpy as np
import pandas as pd
from scipy.optimize import minimize
from scipy.stats import norm

DEC = r"E:\079\v6.0Alixander\phoenix\build\tmp\decay_family_refit_20261211\results"
COR = r"E:\079\v6.0Alixander\phoenix\build\tmp\corpus_diversity_20261212\results"
OUT = r"E:\079\v6.0Alixander\phoenix\build\tmp\prop_resid_20261212"
H_CENS = 500.0
RNG = np.random.default_rng(20261212)
NDRAW = 200
warnings.filterwarnings("ignore", category=RuntimeWarning)


# ---------------------------------------------------------------- cell builder ---
def cell_H(y):
    y = np.asarray(y, float)
    ok = np.isfinite(y)
    g = np.arange(1, len(y) + 1)[ok]
    yy = np.clip(y[ok], 1e-3, None)
    if len(yy) < 4:
        return np.nan, True
    A = np.column_stack([np.ones(len(g)), g])
    beta, *_ = np.linalg.lstsq(A, np.log(yy), rcond=None)
    if beta[1] >= 0:
        return H_CENS, True
    H = -np.log(2) / beta[1]
    return (H_CENS, True) if H > H_CENS else (float(H), False)


def curves(df, seed_col="seed_id", gen_col="gen", ret_col="retention", scale=1.0):
    """{cell_id: {seed: array(8)}} from row-level retention."""
    out = {}
    for cid, g in df.groupby("cell_id", sort=False):
        d = {}
        for s, gg in g.groupby(seed_col, sort=False):
            v = np.full(8, np.nan)
            gg = gg[(gg[gen_col] >= 1) & (gg[gen_col] <= 8)]
            if len(gg):
                v[gg[gen_col].astype(int).values - 1] = \
                    gg[ret_col].astype(float).values / scale
            d[s] = v
        out[cid] = d
    return out


def cell_table(cv, meta):
    rows = []
    for cid, d in cv.items():
        y = np.nanmean(np.stack(list(d.values())), axis=0)
        H, cen = cell_H(y)
        if not np.isfinite(H):
            continue
        r = dict(meta[cid])
        r.update({"H": H, "censored": bool(cen), "n_seeds": len(d)})
        rows.append(r)
    return pd.DataFrame(rows)


def rebuild(cv, rng):
    out = {}
    for cid, d in cv.items():
        seeds = list(d.keys())
        pick = rng.integers(0, len(seeds), len(seeds))
        out[cid] = {f"{s}#{i}": d[seeds[s]] for i, s in enumerate(pick)}
    return out


# ------------------------------------------------------------------- the model ---
FAMS = ["Llama-3.2", "Qwen2.5", "SmolLM2", "TinyLlama"]


def design(df):
    return (df.family.map({f: i for i, f in enumerate(FAMS)}).values,
            np.log10(df.params_B.values),
            df.temperature.values,
            df.kind.values,
            (df.src == "corpus").values.astype(float))


def shape(T, Hinf, H0, k):
    return Hinf + H0 * np.exp(-k * np.asarray(T, float))


def make(name, kinds):
    nf = len(FAMS) - 1
    nk = len(kinds) - 1
    ki = {c: i for i, c in enumerate(kinds)}
    if name == "M0_pooled":
        def f(th, d):
            fi, lg, T, kind, run = d
            return np.log(shape(T, th[0], th[1], th[2]))
        return f, [8.0, 100.0, 3.0], [(0, None), (0.1, None), (0.05, 30)], \
            ["Hinf", "H0", "k"]
    if name == "A2_family_size":
        def f(th, d):
            fi, lg, T, kind, run = d
            m = np.concatenate([[0.0], th[3:3 + nf]])[fi]
            return (np.log(shape(T, th[0], th[1], th[2])) + m
                    + th[3 + nf] * (lg - np.log10(0.36)))
        return f, [8.0, 100.0, 3.0] + [0.0] * (nf + 1), \
            [(0, None), (0.1, None), (0.05, 30)] + [(-3, 3)] * nf + [(-1, 6)], \
            ["Hinf", "H0", "k"] + [f"m_{x}" for x in FAMS[1:]] + ["b_size"]
    has_run = name.startswith("A2K_run")

    def f(th, d):
        fi, lg, T, kind, run = d
        m = np.concatenate([[0.0], th[3:3 + nf]])[fi]
        z = (np.log(shape(T, th[0], th[1], th[2])) + m
             + th[3 + nf] * (lg - np.log10(0.36)))
        km = np.concatenate([[0.0], th[3 + nf + 1:3 + nf + 1 + nk]])
        z = z + km[np.array([ki[c] for c in kind])]
        if has_run:
            z = z + th[-1] * run
        return z
    init = [8.0, 100.0, 3.0] + [0.0] * (nf + 1) + [0.0] * nk
    bnd = [(0, None), (0.1, None), (0.05, 30)] + [(-3, 3)] * nf + [(-1, 6)] \
        + [(-2, 2)] * nk
    names = (["Hinf", "H0", "k"] + [f"m_{x}" for x in FAMS[1:]] + ["b_size"]
             + [f"mkind_{c}" for c in kinds[1:]])
    if has_run:
        init += [0.0]
        bnd += [(-3, 3)]
        names += ["run_corpus"]
    return f, init, bnd, names


def fit(name, df, kinds, restarts=4):
    logH, init, bounds, names = make(name, kinds)
    d = design(df)
    z = np.log(df.H.values)
    cen = df.censored.values.astype(bool)
    lc = np.log(H_CENS)

    def nll(p):
        mu = logH(p[:-1], d)
        s = np.exp(p[-1])
        if np.any(~np.isfinite(mu)):
            return 1e12
        ll = 0.0
        if np.any(~cen):
            r = (z[~cen] - mu[~cen]) / s
            ll += np.sum(-np.log(s) - 0.5 * np.log(2 * np.pi) - 0.5 * r ** 2)
        if np.any(cen):
            ll += np.sum(norm.logcdf((mu[cen] - lc) / s))
        return -ll

    p0 = np.array(init + [np.log(0.8)], float)
    bnd = bounds + [(np.log(0.02), np.log(6))]
    bnd = [(b[0] if b[0] is not None else -np.inf, b[1] if b[1] is not None else np.inf)
           for b in bnd]
    lo = np.array([b[0] for b in bnd[:-1]])
    hi = np.array([b[1] for b in bnd[:-1]])
    best = None
    for rs in range(restarts):
        x0 = p0.copy()
        if rs:
            x0[:-1] = np.clip(x0[:-1] + RNG.normal(0, 0.2, len(x0) - 1), lo, hi)
        r = minimize(nll, x0, method="L-BFGS-B", bounds=bnd,
                     options=dict(maxiter=3000, ftol=1e-11))
        if best is None or r.fun < best.fun:
            best = r
    k = len(best.x) - 1
    return dict(k=k, nll=float(best.fun), aic=float(2 * k + 2 * best.fun),
                sigma=float(np.exp(best.x[-1])), names=names,
                theta=dict(zip(names, map(float, best.x[:-1]))), x=best.x)


def fit_kind_k(df, kinds):
    """H = m_kind * (Hinf + H0 exp(-k_kind T)) on the Qwen2.5 arm (3 temperatures).

    Tests whether the carrier kind changes the decay RATE, not only the level."""
    T = df.temperature.values
    ki = {c: i for i, c in enumerate(kinds)}
    kk = np.array([ki[c] for c in df.kind])
    z = np.log(df.H.values)
    cen = df.censored.values.astype(bool)
    nk = len(kinds)

    def nll(p):
        Hinf, H0 = p[0], p[1]
        kmul = np.concatenate([[0.0], p[2:2 + nk - 1]])[kk]
        kv = p[2 + nk - 1:2 + nk - 1 + nk][kk]
        mu = np.log(Hinf + H0 * np.exp(-np.clip(kv, 0.05, 30) * T)) + kmul
        s = np.exp(p[-1])
        ll = 0.0
        if np.any(~cen):
            r = (z[~cen] - mu[~cen]) / s
            ll += np.sum(-np.log(s) - 0.5 * np.log(2 * np.pi) - 0.5 * r ** 2)
        if np.any(cen):
            ll += np.sum(norm.logcdf((mu[cen] - np.log(H_CENS)) / s))
        return -ll

    init = [8.0, 100.0] + [0.0] * (nk - 1) + [3.0] * nk + [np.log(0.8)]
    bnd = ([(0, None), (0.1, None)] + [(-2, 2)] * (nk - 1) + [(0.05, 30)] * nk
           + [(np.log(0.02), np.log(6))])
    r = minimize(nll, np.array(init), method="L-BFGS-B", bounds=bnd,
                 options=dict(maxiter=4000, ftol=1e-11))
    k = len(r.x) - 1
    return {"k": k, "nll": float(r.fun), "aic": float(2 * k + 2 * r.fun),
            "sigma": float(np.exp(r.x[-1]))}


def main():
    # ---- 1. family-panel cells ------------------------------------------------
    tx = pd.read_csv(os.path.join(DEC, "tx_rows_merged.csv"))
    tx = tx[tx.chain_class == "same-model"].copy()
    tx["kind"] = "hotsearch"
    tx["src"] = "panel"
    tx["cell_id"] = (tx.model + "|" + tx.temperature.map(lambda t: f"{t:.1f}")
                     + "|" + tx.source + "|" + tx["kind"])
    meta = {}
    for cid, g in tx.groupby("cell_id", sort=False):
        r = g.iloc[0]
        meta[cid] = dict(model=r.model, family=r.family, params_B=float(r.params_B),
                         temperature=float(r.temperature), kind=r["kind"],
                         src=r.src, source=r.source)
    cvA = curves(tx)
    A = cell_table(cvA, meta)
    print(f"panel cells: {len(A)} of {len(meta)} (censored {int(A.censored.sum())})",
          flush=True)

    pub = pd.read_csv(os.path.join(DEC, "cell_halflives.csv"))
    j = A.merge(pub, on=["model", "params_B", "temperature", "source"], how="left",
                suffixes=("", "_pub"))
    ok = np.isfinite(j.H_pub)
    dH = (j.H - j.H_pub).abs()[ok]
    print(f"panel H replication: n={int(ok.sum())} median |dH|={np.nanmedian(dH):.2f} "
          f"max={np.nanmax(dH):.1f}", flush=True)

    # ---- 2. corpus-kind cells -------------------------------------------------
    cr = pd.read_json(os.path.join(COR, "rows_scored.jsonl"), lines=True)
    cr = cr[(cr.phase == "main") & (cr.variant == "base")].copy()
    cr["params_B"] = cr.params_b.astype(float)
    cr["kind"] = cr.corpus.astype(str)
    cr["src"] = "corpus"
    cr["cell_id"] = (cr.model + "|" + cr.temperature.map(lambda t: f"{t:.1f}")
                     + "|" + cr["kind"])
    meta2 = {}
    for cid, g in cr.groupby("cell_id", sort=False):
        r = g.iloc[0]
        meta2[cid] = dict(model=r.model, family=r.family, params_B=float(r.params_B),
                          temperature=float(r.temperature), kind=r["kind"],
                          src=r.src, source="corpus")
    cvB = curves(cr, seed_col="payload", ret_col="kept", scale=4.0)
    B = cell_table(cvB, meta2)
    print(f"corpus cells: {len(B)} of {len(meta2)} (censored {int(B.censored.sum())}) "
          f"| kinds {B.kind.nunique()} | models {sorted(B.model.unique())}", flush=True)
    # The stored cells.csv is not machine-readable (its CI columns are unquoted lists,
    # which shifts every field), so the corpus replication is checked against the six
    # hot-search half-lives printed in corpus_diversity_20261212.md section 4.2.
    ref = {("qwen1.5b", 0.0): 73.93, ("qwen1.5b", 0.7): 20.78, ("qwen1.5b", 1.2): 9.46}
    dHc = []
    for (m_, t_), v in ref.items():
        q = B[(B.model == m_) & (B.kind == "hotsearch") & np.isclose(B.temperature, t_)]
        if len(q):
            dHc.append(abs(float(q.H.iloc[0]) - v))
    dHc = np.array(dHc)
    print(f"corpus H replication: n={len(dHc)} median |dH|={np.median(dHc):.2f} "
          f"max={np.max(dHc):.2f} | hotsearch qwen H="
          f"{B[(B.model=='qwen1.5b') & (B.kind=='hotsearch')].H.round(2).tolist()}",
          flush=True)

    U = pd.concat([A, B], ignore_index=True)
    U["kind"] = U["kind"].astype(str)
    kinds = ["hotsearch"] + sorted(c for c in U.kind.unique() if c != "hotsearch")
    print(f"union: {len(U)} cells, {len(kinds)} kinds, censored {int(U.censored.sum())}",
          flush=True)

    # ---- 3. fits --------------------------------------------------------------
    fits = {}
    for nm, df in (("M0_pooled", U), ("A2_family_size", U), ("A2K", U),
                   ("A2K_run", U), ("A2_family_size_panelonly", A)):
        fr = fit(nm, df, kinds)
        fits[nm] = {k: fr[k] for k in ("k", "nll", "aic", "sigma", "theta")}
        th = fr["theta"]
        print(f"{nm:26s} k={fr['k']:2d} nll={fr['nll']:8.2f} AIC={fr['aic']:8.2f} "
              f"sigma={fr['sigma']:.3f} Hinf={th['Hinf']:.2f} H0={th['H0']:.1f} "
              f"kdecay={th['k']:.2f} b={th.get('b_size', float('nan')):.2f}", flush=True)

    try:
        Q = U[(U.model == "qwen1.5b") & (U.src == "corpus")].copy()
        fits["A2K_indep_k_qwen"] = fit_kind_k(Q, kinds)
        print(f"kind-specific k (qwen arm): k={fits['A2K_indep_k_qwen']['k']} "
              f"AIC={fits['A2K_indep_k_qwen']['aic']:.2f}", flush=True)
    except Exception as e:
        print("kind-specific k failed:", e, flush=True)

    # ---- 4. seed-cluster bootstrap -------------------------------------------
    want = ("A2_family_size", "A2K", "A2K_run")
    draws = {nm: [] for nm in want}
    for d in range(NDRAW):
        Ad = cell_table(rebuild(cvA, RNG), meta)
        Bd = cell_table(rebuild(cvB, RNG), meta2)
        Ud = pd.concat([Ad, Bd], ignore_index=True)
        Ud["kind"] = Ud["kind"].astype(str)
        for nm in want:
            try:
                fr = fit(nm, Ud, kinds, restarts=2)
                draws[nm].append(fr["theta"])
            except Exception:
                pass
        if (d + 1) % 25 == 0:
            print(f"  bootstrap {d+1}/{NDRAW}", flush=True)

    out = {"panel_cells": int(len(A)), "corpus_cells": int(len(B)),
           "union_cells": int(len(U)), "n_kinds": len(kinds), "n_boot": NDRAW,
           "fits": fits,
           "replication": {"panel_median_abs_dH": float(np.nanmedian(dH)),
                           "panel_max_abs_dH": float(np.nanmax(dH)),
                           "corpus_median_abs_dH": float(np.nanmedian(dHc)),
                           "corpus_max_abs_dH": float(np.nanmax(dHc))}}
    ci = {}
    for nm, rows in draws.items():
        df = pd.DataFrame(rows)
        ci[nm] = {c: [float(np.nanpercentile(df[c], 2.5)),
                      float(np.nanpercentile(df[c], 97.5))] for c in df.columns}
    out["boot_ci"] = ci
    a = pd.DataFrame(draws["A2_family_size"])
    b = pd.DataFrame(draws["A2K_run"])
    if len(a) and len(b):
        out["delta_A2_to_A2Krun"] = {
            c: {"median": float(np.median(b[c] - a[c])),
                "ci": [float(np.nanpercentile(b[c] - a[c], 2.5)),
                       float(np.nanpercentile(b[c] - a[c], 97.5))]}
            for c in ("Hinf", "H0", "k", "b_size")}
    with open(os.path.join(OUT, "results", "formula_fits.json"), "w",
              encoding="utf-8") as f:
        json.dump(out, f, indent=1, ensure_ascii=False)

    th = fits["A2K_run"]["theta"]
    rows = []
    for c in kinds:
        nm = "mkind_" + c
        if c == "hotsearch":
            rows.append({"kind": c, "mult": 1.0, "lo": 1.0, "hi": 1.0})
            continue
        lo, hi = ci["A2K_run"].get(nm, [np.nan, np.nan])
        rows.append({"kind": c, "mult": float(np.exp(th[nm])),
                     "lo": float(np.exp(lo)), "hi": float(np.exp(hi))})
    pd.DataFrame(rows).to_csv(os.path.join(OUT, "results", "formula_kind_multipliers.csv"),
                              index=False)
    print(json.dumps({k: v for k, v in out.items()
                      if k in ("replication", "panel_cells", "corpus_cells",
                               "union_cells", "delta_A2_to_A2Krun")}, indent=1),
          flush=True)


if __name__ == "__main__":
    main()





