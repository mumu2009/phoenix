# d7_panel_ci.py -- regenerate the 2026-12-11 panel half-life table with the
# frozen keep_value matcher and seed-cluster bootstrap CIs.
#
# Cached artifacts only: reads the per-seed x per-gen retention matrices written by
# d1_build.py (uniform kind-aware matcher) and the corrected cell table.  No model call.
import os
import numpy as np
import pandas as pd

ROOT = r"E:\079\v6.0Alixander\phoenix"
RES = os.path.join(ROOT, "build", "tmp", "decay_family_refit_20261211", "results")
H_CENS = 500.0
NB = 300


def cell_H(y):
    """Frozen estimator: OLS of log retention on generation 1-8; H=-ln2/slope."""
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
    if H > H_CENS:
        return H_CENS, True
    return float(H), False


cells = pd.read_csv(os.path.join(RES, "cell_halflives.csv"))
panel = cells[cells.source == "run_20261211"].copy().reset_index(drop=True)
celltab = pd.read_csv(os.path.join(RES, "tx_cells_merged.csv"))
celltab = celltab[(celltab.source == "run_20261211") &
                  (celltab.chain_class == "same-model")].copy()

npz = np.load(os.path.join(RES, "cell_seed_matrices.npz"), allow_pickle=True)
mats = {}
for k in npz.files:
    src, model, fam, par, cc, T = k.split("|")
    if src == "run_20261211" and cc == "same-model":
        mats[(model, float(T))] = npz[k]

rng = np.random.default_rng(20261212)
rows = []
for _, r in panel.iterrows():
    M = mats[(r.model, float(r.temperature))]
    h0, c0 = cell_H(np.nanmean(M, axis=0))
    assert abs(h0 - r.H) < 6e-3, (r.model, r.temperature, h0, r.H)  # csv is 2 dp
    hs, cs = [], []
    for _ in range(NB):
        idx = rng.integers(0, M.shape[0], M.shape[0])
        h, c = cell_H(np.nanmean(M[idx], axis=0))
        hs.append(h)
        cs.append(c)
    hs = np.asarray(hs, float)
    lo, hi = np.percentile(hs, [2.5, 97.5])
    rows.append(dict(model=r.model, family=r.family, params_B=r.params_B,
                     temperature=r.temperature, n_seeds=int(M.shape[0]),
                     H=round(float(r.H), 2), censored=bool(r.censored),
                     H_lo=round(float(lo), 2), H_hi=round(float(hi), 2),
                     boot_censored_share=round(float(np.mean(cs)), 3)))

out = pd.DataFrame(rows)
out.to_csv(os.path.join(RES, "panel_cell_halflives_ci.csv"), index=False)

# markdown rows joined with corrected retention g1/g5/g8 and verbatim
t = celltab.set_index(["model", "temperature"])
print("| model | temperature | n_seeds | n_calls | retention_g1 | retention_g5 | "
      "retention_g8 | H | H_95%_CI | verbatim |")
print("|---|---|---|---|---|---|---|---|---|---|")
for _, r in out.iterrows():
    c = t.loc[(r.model, r.temperature)]
    ci = "n/a" if r.H > 20 else f"[{r.H_lo:.2f}, {r.H_hi:.2f}]"
    star = "*" if r.censored else ""
    print(f"| {r.model} | {r.temperature:.1f} | {r.n_seeds} | {int(c.n_rows)} | "
          f"{c.y1:.3f} | {c.y5:.3f} | {c.y8:.3f} | {r.H:.2f}{star} | {ci} | "
          f"{c.verbatim:.3f} |")

finite07 = out[(out.temperature == 0.7) & (~out.censored)].H.sort_values()
print("\nT=0.7 finite median:", round(float(np.median(finite07)), 2),
      "range", float(finite07.min()), float(finite07.max()),
      "n =", len(finite07))
print("wrote", os.path.join(RES, "panel_cell_halflives_ci.csv"))
