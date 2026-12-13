import json
import numpy as np
import pandas as pd
from scipy.optimize import minimize
from scipy.stats import norm

f = json.load(open(r'results\formula_fits.json', encoding='utf-8'))
for nm, v in f['fits'].items():
    th = v.get('theta', {})
    print('%-28s k=%2d AIC=%7.2f sigma=%.3f Hinf=%s H0=%s kT=%s b=%s'
          % (nm, v['k'], v['aic'], v['sigma'],
             ('%.3f' % th['Hinf']) if 'Hinf' in th else '-',
             ('%.2f' % th['H0']) if 'H0' in th else '-',
             ('%.3f' % th['k']) if 'k' in th else '-',
             ('%.3f' % th['b_size']) if 'b_size' in th else '-'))
print()
print('delta A2 -> A2K_run:')
for c, v in f['delta_A2_to_A2Krun'].items():
    print('  %-8s median=%+.4f CI=[%+.4f,%+.4f]' % (c, v['median'], v['ci'][0], v['ci'][1]))
print()
for nm in ('A2_family_size', 'A2K', 'A2K_run'):
    ci = f['boot_ci'][nm]
    print(nm)
    for c in ('Hinf', 'H0', 'k', 'b_size', 'run_corpus'):
        if c in ci:
            th = f['fits'][nm]['theta'].get(c, float('nan'))
            print('   %-10s %8.3f  [%8.3f,%8.3f]' % (c, th, ci[c][0], ci[c][1]))
km = pd.read_csv(r'results\formula_kind_multipliers.csv').sort_values('mult')
print()
print(km.to_string(index=False))

# ---- nested test on the qwen arm: shared k vs per-kind k ---------------------
# rebuild the corpus qwen cells exactly as a4_formula.py does
import sys, os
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
print("\nqwen arm cells:", len(Q), "kinds", Q.kind.nunique())


def shared_k(df, kinds):
    T = df.temperature.values
    ki = {c: i for i, c in enumerate(kinds)}
    kk = np.array([ki[c] for c in df.kind])
    z = np.log(df.H.values)
    cen = df.censored.values.astype(bool)
    nk = len(kinds)

    def nll(p):
        mu = np.log(p[0] + p[1] * np.exp(-p[2] * T)) + \
            np.concatenate([[0.0], p[3:3 + nk - 1]])[kk]
        s = np.exp(p[-1])
        ll = 0.0
        if np.any(~cen):
            r = (z[~cen] - mu[~cen]) / s
            ll += np.sum(-np.log(s) - 0.5 * np.log(2 * np.pi) - 0.5 * r ** 2)
        if np.any(cen):
            ll += np.sum(norm.logcdf((mu[cen] - np.log(500.0)) / s))
        return -ll

    init = [8.0, 100.0, 3.0] + [0.0] * (nk - 1) + [np.log(0.8)]
    bnd = [(0, None), (0.1, None), (0.05, 30)] + [(-2, 2)] * (nk - 1) + \
          [(np.log(0.02), np.log(6))]
    r = minimize(nll, np.array(init), method="L-BFGS-B", bounds=bnd,
                 options=dict(maxiter=4000, ftol=1e-11))
    k = len(r.x) - 1
    return dict(k=k, nll=float(r.fun), aic=float(2 * k + 2 * r.fun))


sh = shared_k(Q, kinds)
ind = f['fits']['A2K_indep_k_qwen']
print("qwen arm shared-k+kind-level : k=%d nll=%.3f AIC=%.3f" % (sh['k'], sh['nll'], sh['aic']))
print("qwen arm per-kind-k+kind-lev : k=%d nll=%.3f AIC=%.3f" % (ind['k'], ind['nll'], ind['aic']))
print("delta AIC (per-kind k - shared k) = %+.2f" % (ind['aic'] - sh['aic']))
json.dump({"qwen_shared_k": sh, "qwen_indep_k": ind,
           "delta_aic": ind['aic'] - sh['aic']},
          open(r'results\formula_kind_rate_test.json', 'w', encoding='utf-8'), indent=1)
