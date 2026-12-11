"""f1_cells.py -- build the CELL TABLE for the propagation-law symbolic regression.

A "cell" is (board, split, horizon, rank-decile, hour-bin).  Inside a cell the target is
the leak-free out-of-sample R2 of the ridge propagation model, i.e. the same estimator the
2026-12-09 leak audit calls `clean|F+P` (F_common + mom6_bwd + F_mommiss + P_cat + P_lab +
P_hour + P_dow), trained on the split's train window and scored against the TRAIN MEAN of
the target.  Restricting that R2 to a cell is just SSE_cell / SST_cell on the test rows of
that cell, so no extra fitting is needed: one ridge solve per (board, split, horizon)
serves all 40 cells of that slice.

That gives ~40 (board,split,h) slices x 10 deciles x 4 hour bins = ~1.5k cells, which is
enough rows for genetic-programming symbolic regression.

Output: results/cells.csv  (one row per cell)
        results/cells_meta.json
"""
import os, sys, json, time
import numpy as np
import pandas as pd

ROOT = r"E:\079\v6.0Alixander\phoenix\build\tmp\prop_accel_20261209"
OUT = r"E:\079\v6.0Alixander\phoenix\build\tmp\memetics_formulas_20261211"
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import p3_grid as G            # noqa: E402
import p14_grid_expand as P    # noqa: E402

os.makedirs(os.path.join(OUT, "results"), exist_ok=True)
ALPHA = 200.0
MIN_CELL_TRAIN = 200
MIN_CELL_TEST = 200
HOUR_BINS = 4
BLOCK_FP = ["F_common", "F_mom6bwd", "F_mommiss", "P_cat", "P_lab", "P_hour", "P_dow"]
BLOCK_F = ["F_common", "F_mom6bwd", "F_mommiss"]


def ridge(Xtr, ytr, Xte, idx, alpha=ALPHA):
    Xtr_s, Xte_s = G.standardise(Xtr[:, idx], Xte[:, idx])
    Gtr = Xtr_s.T @ Xtr_s
    s = Xtr_s.T @ ytr
    b = np.linalg.solve(Gtr + alpha * np.eye(Gtr.shape[0]), s)
    return Xte_s @ b


def board_cells(board, cmat, rows_out):
    spec = P.SPEC[board]
    if board == "okdata":
        panel, _, _ = P.build_okdata_panel()
    else:
        panel = pd.read_parquet(os.path.join(ROOT, "panel",
                                             f"{spec['panel']}.parquet"))
    dates = panel["date"].to_numpy()
    hour = panel["hour"].to_numpy()
    hbin = np.clip((hour // (24 // HOUR_BINS)).astype(int), 0, HOUR_BINS - 1)
    for split in ("W", "B"):
        (d0, d1), (t0, t1) = spec["splits"][split]
        tr_mask = (dates >= d0) & (dates <= d1)
        te_mask = (dates >= t0) & (dates <= t1)
        X, miss, gidx, names, top = P.design(panel, cmat, tr_mask,
                                             skip_hour=not spec["hour_time"])
        dec = P.rank_decile(panel["rank_mean"].to_numpy(dtype=np.float64), tr_mask)
        dec_lab = dec.argmax(axis=1) + 1
        iFP = P.block_idx(gidx, BLOCK_FP)
        iF = P.block_idx(gidx, BLOCK_F)
        for h in spec["horizons"]:
            col = f"r{h}"
            if col not in panel.columns:
                continue
            okc = f"r{h}_ok"
            y = panel[col].to_numpy(dtype=np.float64)
            gate = (panel[okc].to_numpy() & miss & np.isfinite(y)
                    & (tr_mask | te_mask))
            sub = np.where(gate)[0]
            trm, tem = tr_mask[sub], te_mask[sub]
            if trm.sum() < 2000 or tem.sum() < 1000:
                print(f"  skip {board}/{split}/h{h}: n_tr={trm.sum()} n_te={tem.sum()}",
                      flush=True)
                continue
            Xs = X[sub]
            yv = y[sub]
            tmean = float(np.nanmean(yv[trm]))
            ytr = yv[trm] - tmean
            yte = yv[tem] - tmean
            p_fp = ridge(Xs[trm], ytr, Xs[tem], iFP)
            p_f = ridge(Xs[trm], ytr, Xs[tem], iF)
            ssr_fp = (yte - p_fp) ** 2
            ssr_f = (yte - p_f) ** 2
            ss = yte ** 2
            # secondary outcome: idiosyncratic rate, same design
            ic = f"r{h}_idio"
            icok = f"r{h}_idio_ok"
            yi = (panel[ic].to_numpy(dtype=np.float64)
                  if ic in panel.columns else np.full(len(panel), np.nan))
            oki = (panel[icok].to_numpy() if icok in panel.columns
                   else np.zeros(len(panel), bool))
            ssr_fp_i = np.full(int(tem.sum()), np.nan)
            ss_i = np.full(int(tem.sum()), np.nan)
            if np.isfinite(yi[sub]).any():
                ok2 = np.isfinite(yi[sub]) & oki[sub]
                g2 = tr_mask[sub] & ok2
                if g2.sum() > 500:
                    ti_mean = float(np.nanmean(yi[sub][g2]))
                    pi = ridge(Xs[g2], yi[sub][g2] - ti_mean, Xs[tem], iFP)
                    yt = yi[sub][tem] - ti_mean
                    ssr_fp_i = (yt - pi) ** 2
                    ss_i = yt ** 2
            d_te = dec_lab[sub][tem]
            hb_te = hbin[sub][tem]
            hr_te = hour[sub][tem]
            # per-cell accumulation
            key = d_te.astype(np.int64) * 100 + hb_te.astype(np.int64)
            for k in np.unique(key):
                m = key == k
                nt = int(m.sum())
                if nt < MIN_CELL_TEST:
                    continue
                dcell = int(d_te[m][0])
                hcell = int(hb_te[m][0])
                # train support of the same cell
                dtr = dec_lab[sub][trm]
                hb_tr = hbin[sub][trm]
                ntr = int(((dtr == dcell) & (hb_tr == hcell)).sum())
                if ntr < MIN_CELL_TRAIN:
                    continue
                ss_c = float(ss[m].sum())
                if ss_c <= 0:
                    continue
                ssi_c = float(np.nansum(ss_i[m]))
                ssri_c = float(np.nansum(ssr_fp_i[m]))
                y_idio = (float(1.0 - ssri_c / ssi_c)
                          if ssi_c > 0 and np.isfinite(ssi_c) else np.nan)
                rows_out.append(dict(
                    board=board, split=split, horizon=h, regime=1 if split == "B" else 0,
                    decile=dcell, hour_bin=hcell, hour_mean=float(hr_te[m].mean()),
                    n_test=nt, n_train=ntr, log_n=float(np.log(nt)),
                    y_raw_rate=float(1.0 - ssr_fp[m].sum() / ss_c),
                    y_idio_rate=y_idio,
                    r2_hist=float(1.0 - ssr_f[m].sum() / ss_c),
                    r2_full_train=float(1.0 - ssr_fp.sum() / ss.sum()),
                ))
            print(f"  {board}/{split}/h{h}: slices done ({time.time()-T0:.0f}s)", flush=True)


def main():
    global T0
    T0 = time.time()
    cmat = P.load_content()
    rows = []
    for board in ("weibo", "bili", "lzy", "okdata"):
        try:
            board_cells(board, cmat, rows)
        except Exception as e:  # noqa: BLE001
            print(f"  FAILED {board}: {e!r}", flush=True)
    df = pd.DataFrame(rows)
    # hour harmonics of the cell's mean hour
    hh = df["hour_mean"].to_numpy()
    df["h_sin1"] = np.sin(2 * np.pi * hh / 24)
    df["h_cos1"] = np.cos(2 * np.pi * hh / 24)
    df["h_sin2"] = np.sin(4 * np.pi * hh / 24)
    df["h_cos2"] = np.cos(4 * np.pi * hh / 24)
    for b in ("weibo", "bili", "lzy", "okdata"):
        df[f"b_{b}"] = (df["board"] == b).astype(float)
    p = os.path.join(OUT, "results", "cells.csv")
    df.to_csv(p, index=False)
    meta = {"n_cells": int(len(df)),
            "boards": sorted(df["board"].unique().tolist()),
            "horizons": sorted(int(x) for x in df["horizon"].unique()),
            "hour_bins": HOUR_BINS, "alpha": ALPHA,
            "min_cell_test": MIN_CELL_TEST, "min_cell_train": MIN_CELL_TRAIN,
            "block_leak_free": "F_common + mom6_bwd + F_mommiss + P_cat + P_lab + P_hour + P_dow",
            "leaky_column": "mom_k_rate (NOT used anywhere in this table)",
            "secs": round(time.time() - T0, 1)}
    json.dump(meta, open(os.path.join(OUT, "results", "cells_meta.json"), "w",
                         encoding="utf-8"), indent=1, ensure_ascii=False)
    print("wrote", p, len(df), "cells", meta["secs"], "s", flush=True)
    print(df.groupby(["board", "split", "horizon"]).size().to_string(), flush=True)


if __name__ == "__main__":
    main()
