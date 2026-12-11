"""f2_decay.py -- closed-form transmission decay law H(T, composition).

Data: build/tmp/ai_memetics_expanded_20261209/row_metrics_expanded.jsonl  (36,192 scored
transmission calls, 250 seeds x 8 generations x 4 compositions x 6 temperatures, fractional
coverage).  Nothing is re-run; this only refits the frozen decay model and then fits
candidate closed forms to the half-life surface.

Stage 1 (per cell): y_g = mean over seeds of retention/4 at generation g (and, separately,
sim_prev).  Frozen decay model: log y_g = log a - g/tau, g = 1..8, unweighted least squares
on log-y.  Half-life H = tau * ln 2.

Stage 2 (surface): candidate H(T) forms fitted across the 6 temperatures, per composition
and pooled with a composition offset in log H.  Model comparison by leave-one-temperature-out
(log-H RMSE).  All intervals: seed-cluster bootstrap (resample the 250 seeds, refit stage 1
AND stage 2 on the same draws, 95 % percentile).

All grid searches are vectorised (the first draft used Python loops and was ~100x slower).

Output: results/decay_forms.json
"""
import os, sys, json, time
import numpy as np

ROOT = r"E:\079\v6.0Alixander\phoenix\build\tmp\ai_memetics_expanded_20261209"
OUT = r"E:\079\v6.0Alixander\phoenix\build\tmp\memetics_formulas_20261211"
SRC = os.path.join(ROOT, "row_metrics_expanded.jsonl")
NBOOT = 1000
SEED = 20261211
COMPS = ["S15", "S05", "MX", "XF"]
TEMPS = [0.0, 0.3, 0.7, 1.0, 1.2, 1.5]
H_OBS = 8.0          # generations observed; H >> 8 is a lower bound, not a measurement

T_GRID_INV = np.arange(-6.0, 0.0, 0.004)
K_GRID = np.arange(0.05, 8.0, 0.005)
TS_GRID = None       # built per fit from the observed temperatures
TC_GRID = np.arange(0.10, 3.0, 0.01)
Q_GRID = np.arange(0.4, 8.0, 0.02)


# ------------------------------------------------------------------ stage 1 ---
def load():
    rows = []
    with open(SRC, encoding="utf-8") as f:
        for line in f:
            d = json.loads(line)
            rows.append((d["seed_id"], d["composition"], float(d["temperature"]),
                         int(d["gen"]), float(d["retention"]) / 4.0,
                         float(d.get("sim_prev", "nan"))))
    return rows


def index_arrays(rows):
    seeds = sorted({r[0] for r in rows})
    comps = sorted({r[1] for r in rows})
    temps = sorted({r[2] for r in rows})
    sidx = {s: i for i, s in enumerate(seeds)}
    ci = {c: i for i, c in enumerate(comps)}
    ti = {t: i for i, t in enumerate(temps)}
    nS, nC, nT = len(seeds), len(comps), len(temps)
    ret = np.full((nS, nC, nT, 8), np.nan)
    sim = np.full((nS, nC, nT, 8), np.nan)
    for s, c, t, g, y, sp in rows:
        ret[sidx[s], ci[c], ti[t], g - 1] = y
        sim[sidx[s], ci[c], ti[t], g - 1] = sp
    return seeds, comps, temps, ret, sim


def fit_halflife(curve):
    g = np.arange(1, len(curve) + 1, dtype=float)
    m = np.isfinite(curve) & (curve > 1e-6)
    if m.sum() < 4:
        return np.nan, np.nan
    x, ly = g[m], np.log(curve[m])
    A = np.column_stack([np.ones_like(x), -x])
    coef, *_ = np.linalg.lstsq(A, ly, rcond=None)
    inv_tau = float(coef[1])
    if inv_tau <= 1e-12:
        return np.inf, float(np.exp(coef[0]))
    return float(np.log(2.0) / inv_tau), float(np.exp(coef[0]))


def cell_curves(arr, w):
    ww = w[:, None, None, None]
    num = np.nansum(arr * ww, axis=0)
    den = np.nansum(np.isfinite(arr) * ww, axis=0)
    with np.errstate(invalid="ignore", divide="ignore"):
        return num / den


def half_lives(curves):
    nC, nT = curves.shape[0], curves.shape[1]
    H = np.full((nC, nT), np.nan)
    for i in range(nC):
        for j in range(nT):
            H[i, j] = fit_halflife(curves[i, j])[0]
    return H


# ------------------------------------------------------------------ stage 2 ---
def _prep(T, H):
    T = np.asarray(T, float)
    H = np.asarray(H, float)
    m = np.isfinite(H) & (H > 0)
    return T[m], np.log(H[m]), H[m], m


def fit_form(name, T, H):
    t, y, Hr, m = _prep(T, H)
    n = len(t)
    npar = {"exp": 2, "inv": 2, "pow": 2, "floor": 3, "hill": 3, "piece": 3}[name]
    if n < npar + 1:
        return None
    try:
        if name == "exp":
            A = np.column_stack([np.ones(n), -t])
            c, *_ = np.linalg.lstsq(A, y, rcond=None)
            return {"H0": float(np.exp(c[0])), "k": float(c[1])}
        if name == "pow":
            A = np.column_stack([np.ones(n), -np.log(np.maximum(t, 1e-6))])
            c, *_ = np.linalg.lstsq(A, y, rcond=None)
            return {"a": float(np.exp(c[0])), "b": float(c[1])}
        if name == "inv":
            T0 = T_GRID_INV[T_GRID_INV < t.min() - 1e-3]
            if len(T0) == 0:
                return None
            Z = np.log(np.maximum(t[None, :] - T0[:, None], 1e-9))
            c = np.mean(y[None, :] - Z, axis=1)
            sse = np.sum((y[None, :] - c[:, None] - Z) ** 2, axis=1)
            j = int(np.argmin(sse))
            return {"T0": float(T0[j]), "c": float(np.exp(c[j]))}
        if name == "floor":
            E = np.exp(-K_GRID[:, None] * t[None, :])          # (K, n)
            ey = np.exp(y)
            s11 = float(n)
            s12 = E.sum(axis=1)
            s22 = (E * E).sum(axis=1)
            t1 = float(ey.sum())
            t2 = E @ ey
            det = s11 * s22 - s12 ** 2
            ok = np.abs(det) > 1e-12
            a = np.where(ok, (s22 * t1 - s12 * t2) / np.where(ok, det, 1), -1.0)
            b = np.where(ok, (s11 * t2 - s12 * t1) / np.where(ok, det, 1), -1.0)
            base = a[:, None] + b[:, None] * E
            good = (a > 1e-9) & (b > 1e-9) & np.all(base > 1e-9, axis=1)
            if not good.any():
                return None
            sse = np.sum((y[None, :] - np.log(np.maximum(base, 1e-12))) ** 2, axis=1)
            sse = np.where(good, sse, np.inf)
            j = int(np.argmin(sse))
            return {"Hinf": float(a[j]), "H0": float(b[j]), "k": float(K_GRID[j])}
        if name == "hill":
            # (nTc, nq, n) grid, fully broadcast
            R = np.maximum(t, 1e-6)[None, None, :] / TC_GRID[:, None, None]
            P = np.power(R, Q_GRID[None, :, None])
            G = 1.0 / (1.0 + P)
            LG = np.log(np.maximum(G, 1e-12))
            c = np.mean(y[None, None, :] - LG, axis=2)
            sse = np.sum((y[None, None, :] - c[:, :, None] - LG) ** 2, axis=2)
            ij = np.unravel_index(int(np.argmin(sse)), sse.shape)
            return {"Hmax": float(np.exp(c[ij])), "Tc": float(TC_GRID[ij[0]]),
                    "q": float(Q_GRID[ij[1]])}
        if name == "piece":
            # only breaks BETWEEN adjacent temperatures are identifiable, so the grid is
            # the midpoints of adjacent temperatures -- this keeps the bootstrap
            # distribution of T* over distinct values instead of collapsing on a
            # continuous grid that the step objective cannot distinguish.
            Ts = 0.5 * (np.unique(np.round(t, 6))[:-1] + np.unique(np.round(t, 6))[1:])
            if len(Ts) == 0:
                return None
            lo = t[None, :] < Ts[:, None]
            hi = ~lo
            nlo = lo.sum(axis=1)
            nhi = hi.sum(axis=1)
            okg = (nlo > 0) & (nhi > 0)
            ey = np.exp(y)
            s_lo = (lo * ey[None, :]).sum(axis=1) / np.maximum(nlo, 1)
            s_hi = (hi * ey[None, :]).sum(axis=1) / np.maximum(nhi, 1)
            pred = np.where(lo, s_lo[:, None], s_hi[:, None])
            sse = np.sum((y[None, :] - np.log(np.maximum(pred, 1e-12))) ** 2, axis=1)
            sse = np.where(okg, sse, np.inf)
            j = int(np.argmin(sse))
            return {"Tstar": float(Ts[j]), "H1": float(s_lo[j]), "H2": float(s_hi[j])}
    except Exception:  # noqa: BLE001
        return None
    return None


NPAR = {"exp": 2, "inv": 2, "pow": 2, "floor": 3, "hill": 3, "piece": 3}
FORMS = list(NPAR)


def predict(name, p, T):
    T = np.asarray(T, float)
    if p is None:
        return None
    with np.errstate(invalid="ignore"):
        if name == "exp":
            return p["H0"] * np.exp(-p["k"] * T)
        if name == "inv":
            return p["c"] / np.maximum(T - p["T0"], 1e-6)
        if name == "pow":
            return p["a"] * np.power(np.maximum(T, 1e-6), -p["b"])
        if name == "floor":
            return p["Hinf"] + p["H0"] * np.exp(-p["k"] * T)
        if name == "hill":
            return p["Hmax"] / (1.0 + np.power(np.maximum(T, 1e-6) / p["Tc"], p["q"]))
        if name == "piece":
            return np.where(T < p["Tstar"], p["H1"], p["H2"])
    return None


def score(name, T, H):
    T = np.asarray(T, float)
    H = np.asarray(H, float)
    p = fit_form(name, T, H)
    if p is None:
        return None
    pred = predict(name, p, T)
    m = np.isfinite(H) & (H > 0) & np.isfinite(pred) & (pred > 0)
    if m.sum() < 3:
        return None
    ly, lp = np.log(H[m]), np.log(pred[m])
    rmse = float(np.sqrt(np.mean((ly - lp) ** 2)))
    r2log = float(1 - np.sum((ly - lp) ** 2) / np.sum((ly - ly.mean()) ** 2))
    # arithmetic (H-space) metrics: reported for completeness, but NOT used to rank
    # forms, because a single large-H point (T=0, H>100) dominates the arithmetic SSE.
    e_h = pred[m] - H[m]
    r2_h = float(1 - np.sum(e_h ** 2) / np.sum((H[m] - H[m].mean()) ** 2))
    rmse_h = float(np.sqrt(np.mean(e_h ** 2)))
    # leave-one-temperature-out in log space
    errs = []
    for i in range(len(T)):
        if not m[i]:
            continue
        tr = m.copy()
        tr[i] = False
        if tr.sum() < NPAR[name]:
            continue
        pp = fit_form(name, T[tr], H[tr])
        if pp is None:
            continue
        pr = float(np.asarray(predict(name, pp, np.array([T[i]])))[0])
        if pr > 0:
            errs.append(np.log(pr) - np.log(H[i]))
    loo = float(np.sqrt(np.mean(np.square(errs)))) if errs else np.nan
    return {"params": p, "rmse_log": rmse, "r2_log": r2log,
            "r2_H": r2_h, "rmse_H": rmse_h, "loo_rmse_log": loo,
            "loo_n": len(errs), "n": int(m.sum()), "npar": NPAR[name]}


def main():
    t0 = time.time()
    rows = load()
    seeds, comps, temps, ret, sim = index_arrays(rows)
    nS = len(seeds)
    Tarr = np.array(temps, float)
    w0 = np.ones(nS)
    curves = cell_curves(ret, w0)
    curves_sim = cell_curves(sim, w0)
    H0 = half_lives(curves)
    Hs0 = half_lives(curves_sim)
    Hpool = np.array([fit_halflife(np.nanmean(curves[:, j, :], axis=0))[0]
                      for j in range(len(temps))], float)
    Hpool_sim = np.array([fit_halflife(np.nanmean(curves_sim[:, j, :], axis=0))[0]
                          for j in range(len(temps))], float)

    cells = []
    for i, c in enumerate(comps):
        for j, T in enumerate(temps):
            cells.append({"composition": c, "temperature": T,
                          "H_retention": float(H0[i, j]),
                          "H_sim": float(Hs0[i, j]),
                          "identified": bool(np.isfinite(H0[i, j]) and H0[i, j] < 4 * H_OBS),
                          "curve_retention": [None if not np.isfinite(x) else float(x)
                                              for x in curves[i, j]]})
    print("\n== retention half-life by cell ==")
    for i, c in enumerate(comps):
        print(f"  {c}: " + "  ".join(f"T={temps[j]:.1f}:{H0[i,j]:8.2f}"
                                     for j in range(len(temps))))
    print("  POOLED: " + "  ".join(f"T={temps[j]:.1f}:{Hpool[j]:8.2f}"
                                   for j in range(len(temps))))

    # ---- bootstrap -----------------------------------------------------------
    rng = np.random.default_rng(SEED)
    boot_H = {c: [] for c in list(comps) + ["POOLED"]}
    boot_forms = {c: {f: [] for f in FORMS} for c in list(comps) + ["POOLED"]}
    for b in range(NBOOT):
        w = rng.multinomial(nS, np.ones(nS) / nS).astype(float)
        cb = cell_curves(ret, w)
        Hb = half_lives(cb)
        for i, c in enumerate(comps):
            boot_H[c].append(Hb[i].tolist())
            for f in FORMS:
                boot_forms[c][f].append(fit_form(f, Tarr, Hb[i]))
        hpool = np.array([fit_halflife(np.nanmean(cb[:, j, :], axis=0))[0]
                          for j in range(len(temps))], float)
        boot_H["POOLED"].append(hpool.tolist())
        for f in FORMS:
            boot_forms["POOLED"][f].append(fit_form(f, Tarr, hpool))
        if (b + 1) % 200 == 0:
            print(f"  bootstrap {b+1}/{NBOOT} ({time.time()-t0:.0f}s)", flush=True)

    out_forms = {}
    for c in list(comps) + ["POOLED"]:
        Hc = Hpool if c == "POOLED" else H0[comps.index(c)]
        res = {}
        for f in FORMS:
            s = score(f, Tarr, np.asarray(Hc, float))
            if s is None:
                continue
            draws = [d for d in boot_forms[c][f] if d is not None]
            ci = {}
            for k in s["params"]:
                vals = np.array([d[k] for d in draws if k in d and np.isfinite(d[k])],
                                float)
                ci[k] = ([float(np.percentile(vals, 2.5)),
                          float(np.percentile(vals, 97.5))] if len(vals) > 30
                         else [None, None])
            s["ci"] = ci
            s["n_boot"] = len(draws)
            res[f] = s
        bh = np.array(boot_H[c], float)
        res["_H_by_T"] = {"H_point": [float(x) for x in np.asarray(Hc, float)],
                          "H_ci": [[float(np.nanpercentile(bh[:, j], 2.5)),
                                    float(np.nanpercentile(bh[:, j], 97.5))]
                                   for j in range(len(temps))]}
        out_forms[c] = res
        brk = [d["Tstar"] for d in boot_forms[c]["piece"] if d is not None]
        if brk:
            u, n_ = np.unique(np.round(brk, 6), return_counts=True)
            res["piece_break_distribution"] = {
                "grid": [float(x) for x in u],
                "share": [float(x / n_.sum()) for x in n_]}

    # ---- pooled shape x composition multiplier ------------------------------
    # H(T, C) = m_C * g(T),  m_C = exp(mean_T [log H_C(T) - log g(T)])
    pfloor = out_forms["POOLED"]["floor"]["params"]
    gT = predict("floor", pfloor, Tarr)
    mult, mult_ci = {}, {}
    for i, c in enumerate(comps):
        m_ = np.isfinite(H0[i]) & (H0[i] > 0)
        if m_.sum() == 0:
            mult[c] = None
            mult_ci[c] = [None, None]
            continue
        mult[c] = float(np.exp(np.mean(np.log(H0[i][m_]) - np.log(gT[m_]))))
        bh = np.array(boot_H[c], float)
        draws = []
        for row in bh:
            mm = np.isfinite(row) & (row > 0)
            if mm.sum() == 0:
                continue
            draws.append(np.exp(np.mean(np.log(row[mm]) - np.log(gT[mm]))))
        draws = np.array(draws, float)
        mult_ci[c] = ([float(np.percentile(draws, 2.5)),
                       float(np.percentile(draws, 97.5))] if len(draws) > 30
                      else [None, None])
    out_forms["_composition_multiplier"] = {
        "form": "H(T,C) = m_C * (Hinf + H0*exp(-k*T))", "m": mult, "m_ci": mult_ci}

    json.dump({"temps": temps, "comps": comps, "cells": cells,
               "H_pooled_retention": Hpool.tolist(),
               "H_pooled_sim": Hpool_sim.tolist(),
               "forms": out_forms, "n_boot": NBOOT,
               "obs_window_generations": H_OBS,
               "secs": round(time.time() - t0, 1)},
              open(os.path.join(OUT, "results", "decay_forms.json"), "w",
                   encoding="utf-8"), indent=1, ensure_ascii=False)

    print("\n== pooled model comparison (log-H) ==")
    for f in FORMS:
        s = out_forms["POOLED"].get(f)
        if not s:
            continue
        print(f"  {f:6s} R2log={s['r2_log']:+.4f} rmse={s['rmse_log']:.4f} "
              f"LOO={s['loo_rmse_log']:.4f} {s['params']} ci={s['ci']}")
    print(f"\nsaved ({time.time()-t0:.0f}s)", flush=True)


if __name__ == "__main__":
    main()
