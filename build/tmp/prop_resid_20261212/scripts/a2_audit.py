"""a2_audit.py -- residual-covariate audit after the history+platform model (F+P).

Design mirrors p14_grid_expand.py / p3_grid.py exactly (same leak-free convention,
same alpha=200 train-standardised ridge, same date-cluster bootstrap, same R2 against
the train mean), but the question is different: the base model is F+P and every
candidate covariate is added to it ONE GROUP AT A TIME, so the reported quantity is a
*partial* R2 of that group given F+P -- not a leave-one-out drop from a saturated
design.  All bootstrap comparisons are paired: the added-model fit and the base fit
share the same draw matrix.

Blocks (all leak-free; `mom6_bwd` only, never `mom_k_rate`):
  F       = 16 F_common + mom6_bwd + mom6_missing            (18)
  P       = cat one-hot(13) + 5 labels + 4 hour + 4 dow      (26)
  base    = F + P                                            (44)
Candidate residual groups (added to base):
  length_chars, length_tokens, digit_density, punct_density, cjk_ratio,
  entity_count, emoji, hashtag, mention, weekend, rank_decile, prior_runs
Groups already inside F or P get a "partial R2 given the rest of F" row instead.

Outputs: results/audit_cells.json   one record per (board, split, horizon, target)
         results/audit_rows.csv     flat table of every (cell, group) delta R2 + CI
"""
import os, sys, json, time, argparse
import numpy as np
import pandas as pd

ACC = r"E:\079\v6.0Alixander\phoenix\build\tmp\prop_accel_20261209"
ROOT = r"E:\079\v6.0Alixander\phoenix\build\tmp\prop_resid_20261212"
sys.path.insert(0, os.path.join(ACC, "scripts"))
import p3_grid as G  # noqa: E402

SEED = 20261212
ALPHA = 200.0
DRAWS = 300

F_COMMON = ["ln_heat", "rank_mean", "ln_rank", "rank_min_so_far", "rank_delta", "j",
            "ln_age", "has_age", "ln_heat_rel", "prev_r1", "prev_r1_missing",
            "mean_r1_so_far", "frac_pos_so_far", "vol_r1", "n_min", "is_first"]
LABCOL = ["lab_bao", "lab_xin", "lab_fei", "lab_re", "lab_nuan"]

C_GROUPS = {
    "C_len": ["n_chars", "log_n_chars"],
    "C_digpunct": ["n_digits", "n_punct", "has_q", "has_excl", "has_quote",
                   "has_bracket", "has_comma", "has_colon", "has_space",
                   "has_numeral", "has_percent", "has_ellipsis", "has_quote_mark"],
    "C_cjk": ["n_cjk", "frac_cjk"],
    "C_textlab": ["has_xin", "has_bao", "has_fei", "has_wen", "has_ying",
                  "has_guan", "has_net"],
    "C_cue": ["cue_emo", "cue_emo_bin", "cue_act", "cue_act_bin", "cue_cur",
              "cue_cur_bin", "cue_sup", "cue_sup_bin", "cue_conf", "cue_conf_bin",
              "cue_id", "cue_id_bin", "cue_time", "cue_time_bin"],
    "C_ft": [f"ft_{i}" for i in range(32)],
}
# new single-column residual groups (from a1_covariates.py)
N_GROUPS = {
    "N_tok": ["log1p_n_tok"],
    "N_digdens": ["digit_density"],
    "N_puncdens": ["punct_density"],
    "N_cjkratio": ["frac_cjk"],
    "N_ent": ["log1p_n_ent"],
    "N_emoji": ["n_emoji"],
    "N_hashtag": ["n_hashtag"],
    "N_mention": ["n_mention"],
    "N_prior": ["log1p_n_prior", "is_first_run"],
}

SPEC = {
    "weibo": {"panel": "panel_weibo_ext", "horizons": [1, 3, 6, 12],
              "splits": {"W": ((20240501, 20241231), (20250101, 20250731)),
                         "B": ((20240501, 20250731), (20260501, 20261031))}},
    "bili": {"panel": "panel_bili_ext", "horizons": [1, 3, 6, 12],
             "splits": {"W": ((20220728, 20230630), (20230701, 20231231)),
                        "B": ((20220728, 20231231), (20240101, 20240209))}},
    "lzy": {"panel": "panel_lzy_ext", "horizons": [1, 3, 6, 12],
            "splits": {"W": ((20250512, 20250525), (20250526, 20250601)),
                       "B": ((20250512, 20250530), (20250531, 20250609))}},
}
SPLINE_FEATS = ["ln_heat", "prev_r1", "mean_r1_so_far", "vol_r1", "ln_heat_rel", "j"]


# --------------------------------------------------------------------- inputs ---
def load_content():
    c = pd.read_parquet(os.path.join(ACC, "panel", "topic_content_expanded.parquet"))
    return c.drop_duplicates("word").set_index("word")


def load_cov():
    t = pd.read_parquet(os.path.join(ROOT, "results", "topic_cov.parquet"))
    return t.drop_duplicates("word").set_index("word")


def add_prior_runs(df):
    """Number of earlier runs of the same topic (strictly before this run's start).

    Uses only information available at the run's first hour: the topic's previous run
    starts.  `is_first_run` is the indicator for zero prior runs."""
    first = (df.groupby("run_uid", sort=False)
               .agg(word=("word", "first"), t0=("t_abs", "min")).reset_index())
    first = first.sort_values(["word", "t0"], kind="stable")
    first["n_prior"] = first.groupby("word", sort=False).cumcount()
    df = df.merge(first[["run_uid", "n_prior"]], on="run_uid", how="left")
    df["n_prior"] = df["n_prior"].fillna(0.0)
    df["log1p_n_prior"] = np.log1p(df["n_prior"].values)
    df["is_first_run"] = (df["n_prior"].values == 0).astype(float)
    return df


# -------------------------------------------------------------------- design ---
def rank_decile(rank, train_mask):
    """Decile dummies with cut points taken on TRAIN rows only (p14_grid_expand rule)."""
    v = rank[train_mask]
    v = v[np.isfinite(v)]
    q = np.quantile(v, np.linspace(0, 1, 11)[1:-1]) if len(v) > 20 else np.array([0.5])
    dec = np.searchsorted(q, rank, side="right")
    out = np.zeros((len(rank), len(q) + 1))
    out[np.arange(len(rank)), np.clip(dec, 0, len(q))] = 1.0
    return out


def hinge(x, knots):
    return np.column_stack([np.maximum(x - k, 0.0) for k in knots])


def build_design(df, cmat, cov, tr_mask):
    blocks, names = {}, {}

    def add(name, arr, cols):
        arr = np.asarray(arr, dtype=np.float64)
        blocks[name] = arr.reshape(-1, 1) if arr.ndim == 1 else arr
        names[name] = list(cols)

    add("F_common", df[F_COMMON].to_numpy(np.float64), F_COMMON)
    add("F_mom6bwd", df["mom6_bwd"].to_numpy(np.float64), ["mom6_bwd"])
    add("F_mommiss", df["mom6_missing"].to_numpy(np.float64), ["mom6_missing"])
    add("P_lab", df[LABCOL].to_numpy(np.float64), LABCOL)
    hh = df["hour"].to_numpy(np.float64)
    dd = df["dow"].to_numpy(np.float64)
    add("P_hour", np.column_stack([np.sin(2 * np.pi * hh / 24), np.cos(2 * np.pi * hh / 24),
                                   np.sin(4 * np.pi * hh / 24), np.cos(4 * np.pi * hh / 24)]),
        ["h_sin1", "h_cos1", "h_sin2", "h_cos2"])
    add("P_dow", np.column_stack([np.sin(2 * np.pi * dd / 7), np.cos(2 * np.pi * dd / 7),
                                  np.sin(4 * np.pi * dd / 7), np.cos(4 * np.pi * dd / 7)]),
        ["d_sin1", "d_cos1", "d_sin2", "d_cos2"])
    oh, top = G.cat_onehot(df["cat"].fillna("").astype(str).to_numpy(), tr_mask)
    add("P_cat", oh, [f"cat_{c}" for c in top] + ["cat_other"])
    add("P_weekend", (dd >= 5).astype(np.float64), ["weekend"])
    rd = rank_decile(df["rank_mean"].to_numpy(np.float64), tr_mask)
    add("P_rankdec", rd, [f"rankdec{i}" for i in range(rd.shape[1])])

    ci = cmat.reindex(df["word"].to_numpy())
    miss = ci["n_chars"].notna().to_numpy()
    for g, cols in C_GROUPS.items():
        add(g, ci[cols].to_numpy(np.float64), cols)
    cv = cov.reindex(df["word"].to_numpy())
    for g, cols in N_GROUPS.items():
        # source per group: panel columns (prior runs), frozen content (frac_cjk),
        # else the new topic_cov table
        src = df if cols[0] in df.columns else (ci if cols[0] in ci.columns else cv)
        add(g, src[cols].to_numpy(np.float64), [f"n_{c}" for c in cols])

    Xs, gidx, pos = [], {}, 0
    for g in blocks:
        Xs.append(blocks[g])
        gidx[g] = list(range(pos, pos + blocks[g].shape[1]))
        pos += blocks[g].shape[1]
    return np.column_stack(Xs), gidx, names, miss, top


def idx_of(gidx, groups):
    out = []
    for g in groups:
        out += gidx[g]
    return sorted(out)


BASE = ["F_common", "F_mom6bwd", "F_mommiss", "P_cat", "P_lab", "P_hour", "P_dow"]
F_ONLY = ["F_common", "F_mom6bwd", "F_mommiss"]

RESID = [("length_chars", ["C_len"], 2),
         ("length_tokens", ["N_tok"], 1),
         ("digit_density", ["N_digdens"], 1),
         ("punct_density", ["N_puncdens"], 1),
         ("cjk_ratio", ["N_cjkratio"], 1),
         ("entity_count", ["N_ent"], 1),
         ("emoji", ["N_emoji"], 1),
         ("hashtag", ["N_hashtag"], 1),
         ("mention", ["N_mention"], 1),
         ("weekend", ["P_weekend"], 1),
         ("rank_decile", ["P_rankdec"], 10),
         ("prior_runs", ["N_prior"], 2)]
# groups already inside the base or inside F: partial R2 given the REST of that block
DROP_FROM_BASE = [("category", ["P_cat"]), ("label", ["P_lab"]),
                  ("hour_harm", ["P_hour"]), ("dow_harm", ["P_dow"])]
DROP_FROM_F = [("run_age", ["ln_age", "has_age"])]

CONTENT = [("C_len", ["C_len"]), ("C_digpunct", ["C_digpunct"]), ("C_cjk", ["C_cjk"]),
           ("C_textlab", ["C_textlab"]), ("C_cue", ["C_cue"]), ("C_ft", ["C_ft"]),
           ("C_surf_ext", ["N_tok", "N_digdens", "N_puncdens", "N_cjkratio", "N_ent"])]
DECOMP = [("sem_ft", ["C_ft"]),
          ("sem_cue", ["C_cue"]),
          ("surf_counts", ["C_len", "C_digpunct", "C_cjk"]),
          ("surf_textlab", ["C_textlab"]),
          ("surf_new", ["N_tok", "N_digdens", "N_puncdens", "N_cjkratio", "N_ent"]),
          ("surf_all", ["C_len", "C_digpunct", "C_cjk", "C_textlab", "N_tok",
                        "N_digdens", "N_puncdens", "N_cjkratio", "N_ent"]),
          ("sem_then_surf", ["C_ft", "C_len", "C_digpunct", "C_cjk", "C_textlab",
                             "N_tok", "N_digdens", "N_puncdens", "N_cjkratio", "N_ent"]),
          ("all_content", ["C_ft", "C_cue", "C_len", "C_digpunct", "C_cjk", "C_textlab",
                           "N_tok", "N_digdens", "N_puncdens", "N_cjkratio", "N_ent"])]


# ------------------------------------------------------------------- estimator ---
class Cell:
    def __init__(self, Xtr, Xte, ytr, yte, ctr, cte, alpha, draws, seed):
        self.alpha = alpha
        utr, ctr = np.unique(ctr, return_inverse=True)
        ute, cte = np.unique(cte, return_inverse=True)
        self.Gtr, ntr, otr, btr = G.cluster_gram(Xtr, ctr, len(utr))
        self.Gte, nte, ote, bte = G.cluster_gram(Xte, cte, len(ute))
        self.str_, self.qtr = G.cluster_xty(Xtr, ytr, len(utr), otr, btr)
        self.ste, self.qte = G.cluster_xty(Xte, yte, len(ute), ote, bte)
        self.Wtr, self.Wte = G.make_draws(len(utr), len(ute), draws, seed)
        self.S0 = self.Gtr.sum(axis=0)
        self.s0 = self.str_.sum(axis=0)
        self.G0te = self.Gte.sum(axis=0)
        self.s0te = self.ste.sum(axis=0)
        self.tss0 = float(self.qte.sum())
        self.Sd = np.tensordot(self.Wtr, self.Gtr, axes=(1, 0))
        self.sd = self.Wtr @ self.str_
        self.Gtd = np.tensordot(self.Wte, self.Gte, axes=(1, 0))
        self.std_ = self.Wte @ self.ste
        self.tssd = self.Wte @ self.qte

    def eval(self, idx):
        idx = np.asarray(idx, dtype=np.int64)
        k = len(idx)
        if k == 0 or self.tss0 <= 0:
            return np.nan, None
        b = G.ridge_solve(self.S0[np.ix_(idx, idx)], self.s0[idx], self.alpha)
        point = G.r2_point(b, self.G0te[np.ix_(idx, idx)], self.s0te[idx], self.tss0)
        S = self.Sd[:, idx][:, :, idx]
        s = self.sd[:, idx]
        Gt = self.Gtd[:, idx][:, :, idx]
        st = self.std_[:, idx]
        boots = np.full(S.shape[0], np.nan)
        eye = self.alpha * np.eye(k)
        for d in range(S.shape[0]):
            try:
                bd = np.linalg.solve(S[d] + eye, s[d])
            except np.linalg.LinAlgError:
                continue
            boots[d] = G.r2_point(bd, Gt[d], st[d], self.tssd[d])
        med = np.nanmedian(boots)
        return float(point), boots - med + point


def delta_ci(dp, b1, b0):
    if b1 is None or b0 is None:
        return float("nan"), float("nan"), float("nan")
    db = b1 - b0
    db = db - np.nanmedian(db) + dp
    lo, hi = np.nanpercentile(db, [2.5, 97.5])
    return float(dp), float(lo), float(hi)


def isotonic_gain(pred_tr, ytr, pred_te, yte, tss):
    from sklearn.isotonic import IsotonicRegression
    iso = IsotonicRegression(out_of_bounds="clip")
    iso.fit(pred_tr, ytr)
    sse = float(((yte - iso.predict(pred_te)) ** 2).sum())
    return float(1.0 - sse / tss) if tss > 0 else np.nan


def gbm_cell(Xtr, Xte, ytr, yte, tss, r2_base, gidx, seed=SEED):
    from sklearn.ensemble import HistGradientBoostingRegressor
    from sklearn.inspection import permutation_importance
    m = HistGradientBoostingRegressor(max_iter=250, learning_rate=0.07,
                                      max_leaf_nodes=31, min_samples_leaf=40,
                                      l2_regularization=1.0, early_stopping=False,
                                      random_state=seed)
    m.fit(Xtr, ytr)
    r2 = float(1.0 - ((yte - m.predict(Xte)) ** 2).sum() / tss)
    rng = np.random.default_rng(seed)
    sel = rng.choice(len(yte), size=min(4000, len(yte)), replace=False)
    pi = permutation_importance(m, Xte[sel], yte[sel], n_repeats=1, random_state=seed,
                                scoring="neg_mean_squared_error")
    imp = np.clip(pi.importances_mean, 0, None)
    group_of = {}
    for g, cols in gidx.items():
        for c in cols:
            group_of[c] = g
    gimp = {}
    for c, v in enumerate(imp):
        g = group_of.get(c, "?")
        gimp[g] = gimp.get(g, 0.0) + float(v)
    return {"r2": r2, "delta_vs_FP": float(r2 - r2_base),
            "group_importance": {k: float(v) for k, v in
                                 sorted(gimp.items(), key=lambda x: -x[1])}}


def run_cell(df, cmat, cov, board, split, h, tname, draws=DRAWS, gbm=False):
    (d0, d1), (t0, t1) = SPEC[board]["splits"][split]
    dates = df["date"].to_numpy()
    ycol = f"r{h}" if tname == "raw" else f"r{h}_idio"
    okcol = f"r{h}_ok" if tname == "raw" else f"r{h}_idio_ok"
    y_all = df[ycol].to_numpy(np.float64)
    ok = df[okcol].to_numpy(bool) & np.isfinite(y_all)
    rows = np.where(ok)[0]
    if len(rows) < 300:
        return None
    trm = (dates[rows] >= d0) & (dates[rows] <= d1)
    tem = (dates[rows] >= t0) & (dates[rows] <= t1)
    if trm.sum() < 150 or tem.sum() < 60:
        return None
    sub = df.iloc[rows]
    X, gidx, names, miss, top = build_design(sub, cmat, cov, trm)
    rows, trm, tem = rows[miss], trm[miss], tem[miss]
    X, y = X[miss], y_all[rows]
    if trm.sum() < 150 or tem.sum() < 60:
        return None
    Xtr, Xte = G.standardise(X[trm], X[tem])
    tmean = float(np.mean(y[trm]))
    ytr, yte = y[trm] - tmean, y[tem] - tmean
    tss = float((yte ** 2).sum())
    tvar = tss / max(1, len(yte))
    if tss <= 0 or tvar < 1e-6:
        return {"board": board, "split": split, "horizon": h, "target": tname,
                "n_train": int(trm.sum()), "n_test": int(tem.sum()),
                "identified": False, "rows": [],
                "note": "demeaned target is identically 0 (one pair per date-hour)"}
    cid = dates[rows]
    seed = SEED + h * 13 + ord(split) + {"weibo": 1, "bili": 2, "lzy": 3}[board] * 101
    cell = Cell(Xtr, Xte, ytr, yte, cid[trm], cid[tem], ALPHA, draws, seed)
    out = {"board": board, "split": split, "horizon": h, "target": tname,
           "n_train": int(trm.sum()), "n_test": int(tem.sum()),
           "n_dates_train": int(len(np.unique(cid[trm]))),
           "n_dates_test": int(len(np.unique(cid[tem]))),
           "tvar": float(tvar), "identified": True, "alpha": ALPHA, "draws": draws,
           "k_base": len(idx_of(gidx, BASE)), "miss_content": int((~miss).sum()),
           "y_test_mean": float(np.mean(y[tem])), "y_test_sd": float(np.sqrt(tvar)),
           "rows": []}

    r2_F, bF = cell.eval(idx_of(gidx, F_ONLY))
    r2_base, bB = cell.eval(idx_of(gidx, BASE))
    out["r2_F"] = r2_F
    out["r2_FP"] = r2_base
    out["r2_FP_ci"] = [float(x) for x in np.nanpercentile(bB, [2.5, 97.5])] if bB is not None else [None, None]

    def rec(name, kind, dp, lo, hi, extra=None):
        r = {"board": board, "split": split, "horizon": h, "target": tname,
             "group": name, "kind": kind, "dp": dp, "lo": lo, "hi": hi,
             "clears": bool(np.isfinite(lo) and dp >= 0.005 and lo > 0)}
        if extra:
            r.update(extra)
        out["rows"].append(r)

    for nm, gs, k in RESID:
        r2g, bg = cell.eval(idx_of(gidx, BASE + gs))
        rec(nm, "vsFP", *delta_ci(r2g - r2_base, bg, bB), {"k": k})
    fbase = idx_of(gidx, F_ONLY)
    for nm, gs in DROP_FROM_BASE:
        rest = [i for i in idx_of(gidx, BASE) if i not in set(idx_of(gidx, gs))]
        r2w, bw = cell.eval(rest)
        rec(nm, "dropBase", *delta_ci(r2_base - r2w, bB, bw),
            {"k": len(idx_of(gidx, gs))})
    for nm, cols in DROP_FROM_F:
        drop_idx = [fbase[i] for i in range(len(F_COMMON)) if F_COMMON[i] in cols]
        rest = [i for i in fbase if i not in set(drop_idx)]
        r2w, bw = cell.eval(rest)
        rec(nm, "dropF", *delta_ci(r2_F - r2w, bF, bw), {"k": len(drop_idx)})
    for nm, gs in CONTENT:
        idx = idx_of(gidx, BASE + gs)
        r2g, bg = cell.eval(idx)
        rec(nm, "content", *delta_ci(r2g - r2_base, bg, bB),
            {"k": len(idx) - len(idx_of(gidx, BASE))})
    for nm, gs in DECOMP:
        idx = idx_of(gidx, BASE + gs)
        r2g, bg = cell.eval(idx)
        rec(nm, "decomp", *delta_ci(r2g - r2_base, bg, bB),
            {"k": len(idx) - len(idx_of(gidx, BASE))})

    # ---- task 2: hinge-spline expansion (same rows, same draws, same seed) ------
    sub2 = df.iloc[rows]
    spl = np.column_stack([hinge(sub2[f].to_numpy(np.float64),
                                 np.nanquantile(sub2[f].to_numpy(np.float64)[trm],
                                                [0.1, 0.5, 0.9]))
                           for f in SPLINE_FEATS])
    Xs = np.column_stack([X, spl])
    Xtr_s, Xte_s = G.standardise(Xs[trm], Xs[tem])
    cell_s = Cell(Xtr_s, Xte_s, ytr, yte, cid[trm], cid[tem], ALPHA, draws, seed)
    nb = len(idx_of(gidx, BASE))
    spl_idx = list(range(nb, nb + spl.shape[1]))
    r2_s, b_s = cell_s.eval(spl_idx + idx_of(gidx, BASE))
    rec("splines_FP", "spline", *delta_ci(r2_s - r2_base, b_s, bB),
        {"k": int(spl.shape[1])})
    out["r2_FP_spline"] = r2_s
    # monotone recalibration of the base prediction (fitted on TRAIN predictions only)
    ai = idx_of(gidx, BASE)
    b_hat = G.ridge_solve(cell.S0[np.ix_(ai, ai)], cell.s0[ai], ALPHA)
    p_tr, p_te = Xtr[:, ai] @ b_hat, Xte[:, ai] @ b_hat
    iso_r2 = isotonic_gain(p_tr, ytr, p_te, yte, tss)
    out["r2_FP_isotonic"] = float(iso_r2)
    out["iso_gain"] = float(iso_r2 - r2_base)

    if gbm:
        out["gbm"] = gbm_cell(Xtr, Xte, ytr, yte, tss, r2_base, gidx)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--boards", default="weibo,bili,lzy")
    ap.add_argument("--draws", type=int, default=DRAWS)
    ap.add_argument("--gbm", action="store_true")
    ap.add_argument("--gbm_h", default="1,6,12")
    ap.add_argument("--gbm_t", default="raw")
    ap.add_argument("--out", default="audit_cells.json")
    a = ap.parse_args()
    t0 = time.time()
    cmat, cov = load_content(), load_cov()
    cells, rows = [], []
    for board in a.boards.split(","):
        df = add_prior_runs(pd.read_parquet(
            os.path.join(ACC, "panel", SPEC[board]["panel"] + ".parquet")))
        print(f"[{board}] panel {len(df)} rows", flush=True)
        for split in ("W", "B"):
            for h in SPEC[board]["horizons"]:
                for tname in ("raw", "idio"):
                    gb = a.gbm and h in set(int(x) for x in a.gbm_h.split(",")) and \
                        tname in a.gbm_t.split(",")
                    c = run_cell(df, cmat, cov, board, split, h, tname,
                                 draws=a.draws, gbm=gb)
                    if c is None:
                        print(f"  {board}/{split}/h{h}/{tname}: skipped", flush=True)
                        continue
                    cells.append(c)
                    rows += c.get("rows", [])
                    print(f"  {board}/{split}/h{h}/{tname}: n_te={c.get('n_test')} "
                          f"R2_FP={c.get('r2_FP')} spl={c.get('r2_FP_spline')} "
                          f"{time.time()-t0:.0f}s", flush=True)
                    pd.DataFrame(rows).to_csv(
                        os.path.join(ROOT, "results", "audit_rows.csv"), index=False)
                    with open(os.path.join(ROOT, "results", a.out), "w",
                              encoding="utf-8") as f:
                        json.dump(cells, f, indent=1)
    print(f"done {len(cells)} cells {time.time()-t0:.0f}s", flush=True)


if __name__ == "__main__":
    main()







