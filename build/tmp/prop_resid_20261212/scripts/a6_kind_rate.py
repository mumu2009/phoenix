"""Nested tests on the qwen corpus arm: is the carrier effect a LEVEL or a RATE?

(a) shared shape + kind level      (17 params)  AIC 139.2
(b) per-kind k, NO kind level      (18 params)
(c) per-kind k + kind level        (31 params)  AIC 109.0
"""
import os, json, sys
import numpy as np
import pandas as pd
from scipy.optimize import minimize
from scipy.stats import norm

sys.path.insert(0, r'scripts')
import a4_formula as A4

cr = pd.read_json(os.path.join(A4.COR, "rows_scored.jsonl"), lines=True)
cr = cr[(cr.phase == "main") & (cr.variant == "base")].copy()
cr["params_B"] = cr.params_b.astype(float)
cr["kind"] = cr.corpus.astype(str)
cr["src"] = "corpus"
cr["cell_id"] = cr.model + "|" + cr.temperature.map(lambda t: "%.1f" % t) + "|" + cr["kind"]
meta = {}
for cid, g in cr.groupby("cell_id", sort=False):
    r = g.iloc[0]
    meta[cid] = dict(model=r.model, family=r.family, params_B=float(r.params_B),
                     temperature=float(r.temperature), kind=r["kind"], src="corpus",
                     source="corpus")
B = A4.cell_table(A4.curves(cr, seed_col="payload", ret_col="kept", scale=4.0), meta)
Q = B[B.model == "qwen1.5b"].copy()
kinds = ["hotsearch"] + sorted(c for c in Q.kind.unique() if c != "hotsearch")
ki = {c: i for i, c in enumerate(kinds)}
kk = np.array([ki[c] for c in Q.kind])
T = Q.temperature.values
z = np.log(Q.H.values)
cen = Q.censored.values.astype(bool)
nk = len(kinds)


def make(level, rate):
    npl = (nk - 1) if level else 0
    npr = nk if rate else 0

    def nll(p):
        Hinf, H0, k0 = p[0], p[1], p[2]
        q = 3
        lev = np.zeros(len(T))
        if level:
            lev = np.concatenate([[0.0], p[q:q + nk - 1]])[kk]
            q += nk - 1
        if rate:
            kv = p[q:q + nk][kk]
            q += nk
        else:
            kv = np.full(len(T), k0)
        mu = np.log(Hinf + H0 * np.exp(-np.clip(kv, 0.05, 30) * T)) + lev
        s = np.exp(p[-1])
        ll = 0.0
        if np.any(~cen):
            r = (z[~cen] - mu[~cen]) / s
            ll += np.sum(-np.log(s) - 0.5 * np.log(2 * np.pi) - 0.5 * r ** 2)
        if np.any(cen):
            ll += np.sum(norm.logcdf((mu[cen] - np.log(500.0)) / s))
        return -ll

    init = [8.0, 100.0, 3.0] + [0.0] * npl + [3.0] * npr + [np.log(0.8)]
    bnd = ([(0, None), (0.1, None), (0.05, 30)] + [(-2, 2)] * npl + [(0.05, 30)] * npr
           + [(np.log(0.02), np.log(6))])
    best = None
    rng = np.random.default_rng(20261212)
    for rs in range(6):
        x0 = np.array(init, float)
        if rs:
            lo = np.array([b[0] if b[0] is not None else -50.0 for b in bnd[:-1]])
            hi = np.array([b[1] if b[1] is not None else 50.0 for b in bnd[:-1]])
            x0[:-1] = np.clip(x0[:-1] + rng.normal(0, .2, len(x0) - 1), lo, hi)
        r = minimize(nll, x0, method="L-BFGS-B", bounds=bnd,
                     options=dict(maxiter=4000, ftol=1e-11))
        if best is None or r.fun < best.fun:
            best = r
    k = len(best.x) - 1
    return dict(level=level, rate=rate, k=k, nll=float(best.fun),
                aic=float(2 * k + 2 * best.fun), sigma=float(np.exp(best.x[-1])),
                Hinf=float(best.x[0]), H0=float(best.x[1]), k0=float(best.x[2]))


res = {}
for name, (lev, rate) in {"shared_k+level": (True, False),
                          "perkind_k_no_level": (False, True),
                          "shape_only": (False, False),
                          "perkind_k+level": (True, True)}.items():
    res[name] = make(lev, rate)
    r = res[name]
    print("%-22s k=%2d nll=%8.3f AIC=%8.3f sigma=%.3f Hinf=%.2f H0=%.1f"
          % (name, r['k'], r['nll'], r['aic'], r['sigma'], r['Hinf'], r['H0']))
base = res["shape_only"]["aic"]
for n, r in res.items():
    print("  dAIC vs shape_only: %-22s %+7.2f" % (n, r["aic"] - base))
json.dump(res, open(r'results\formula_kind_rate_test.json', 'w', encoding='utf-8'),
          indent=1)

