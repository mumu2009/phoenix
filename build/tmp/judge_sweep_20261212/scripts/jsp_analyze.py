# -*- coding: utf-8 -*-
"""Analysis for the 2026-12-12 judge parameter sweep.

Reads design.json + the two model ledgers and writes results/*.csv and
results/summary.json.  All CIs are percentile cluster-bootstrap CIs over the
200 frozen pairs (B=1000), so calls that share a pair are never treated as
independent.

Metric definitions
  parse_rate     parsed calls / attempted calls in the cell
  accuracy       mean of correct (1/0/0.5 for a 50 tie) over parsed calls;
                 with both orders this equals 0.5 + (F_AB - F_BA)/2
  F              first-slot rate = mean(choose_a) over parsed calls
  pos_bias       F - 0.5  (negative = prefers the second slot)
  consistency    share of pairs where the same TITLE is chosen in AB and BA
  longer_rate    share of parsed calls whose chosen title is longer
  length_beta    OLS slope of margin (score_surv-50)/50 on dlen (chars)
"""
import json
import os

import numpy as np
import pandas as pd

ROOT = r"E:\079\v6.0Alixander\phoenix\build\tmp\judge_sweep_20261212"
ART = os.path.join(ROOT, "artifacts")
RAW = os.path.join(ROOT, "raw")
RES = os.path.join(ROOT, "results")
os.makedirs(RES, exist_ok=True)

BOOT = int(os.environ.get("JSP_BOOT", "1000"))
RNG = np.random.default_rng(20261212)

FACTORS = [("language", ["en", "mixed"]),
           ("rubric", ["score", "yesno"]),
           ("temperature", [0.7]),
           ("top_p", [1.0]),
           ("repetition_penalty", [1.15]),
           ("system", ["literal", "think"]),
           ("max_tokens", [1])]
# reference levels: language zh, rubric letter, temperature 0, top_p 0.5,
# repetition_penalty 1.0, system none, max_tokens 8
LEVEL_ORDER = {"language": ["zh", "en", "mixed"], "rubric": ["letter", "score", "yesno"],
               "system": ["none", "literal", "think"], "temperature": [0.0, 0.7],
               "top_p": [0.5, 1.0], "repetition_penalty": [1.0, 1.15],
               "max_tokens": [1, 8]}


def design_matrix(df, with_model=True):
    cols = [np.ones(len(df))]
    names = ["intercept"]
    for f, levels in FACTORS:
        for lv in levels:
            cols.append((df[f].values == lv).astype(float))
            names.append(f"{f}={lv}")
    if with_model:
        cols.append((df["model"].values == "smollm2-1.7b").astype(float))
        names.append("model=smollm2-1.7b")
    return np.column_stack(cols), names


def blocks_from_names(names):
    blocks = []
    for f, _ in FACTORS:
        idxs = [i for i, n in enumerate(names) if n.startswith(f + "=")]
        if idxs:
            blocks.append((f, idxs))
    midx = [i for i, n in enumerate(names) if n.startswith("model=")]
    if midx:
        blocks.append(("model", midx))
    return blocks


def wls_r2(X, y, w):
    XtW = X.T * w
    XtWX = XtW @ X
    XtWy = XtW @ y
    beta = np.linalg.pinv(XtWX) @ XtWy
    pred = X @ beta
    ybar = np.sum(w * y) / np.sum(w)
    sse = np.sum(w * (y - pred) ** 2)
    sst = np.sum(w * (y - ybar) ** 2)
    if sst < 1e-10:
        return np.nan, sse
    return 1.0 - sse / sst, sse


def partial_r2(X, y, w, blocks):
    r2f, sse_full = wls_r2(X, y, w)
    if not np.isfinite(r2f):
        return {label: 0.0 for label, _ in blocks}
    out = {}
    for label, idxs in blocks:
        keep = [i for i in range(X.shape[1]) if i not in idxs]
        _, sse_red = wls_r2(X[:, keep], y, w)
        if sse_red < 1e-10:
            out[label] = 0.0
        else:
            out[label] = max(0.0, (sse_red - sse_full) / sse_red)
    return out


def full_r2(X, y, w):
    return wls_r2(X, y, w)[0]


def load_ledgers(models):
    frames = []
    for m in models:
        p = os.path.join(RAW, f"ledger_{m}.jsonl")
        if not os.path.exists(p):
            continue
        rows = []
        with open(p, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
        if rows:
            d = pd.DataFrame(rows)
            d["model"] = m
            frames.append(d)
    if not frames:
        return pd.DataFrame()
    df = pd.concat(frames, ignore_index=True)
    s = pd.to_numeric(df["score_surv"], errors="coerce")
    df["correct"] = np.where(s > 50, 1.0, np.where(s < 50, 0.0, np.where(s == 50, 0.5, np.nan)))
    df["ok"] = df["error"].fillna("").eq("") & s.notna()
    df["choose_a"] = np.where(df["ok"], pd.to_numeric(df["choose_a"], errors="coerce"), np.nan)
    df["score_surv"] = s
    df["margin"] = (s - 50.0) / 50.0
    return df


def boot_pair_weights(pair_index):
    n = len(pair_index)
    return np.bincount(RNG.integers(0, n, n), minlength=n).astype(float)


def cell_metrics(df, pair_index):
    models = sorted(df.model.unique())
    # only observed (model, cell) combinations: models can be at different
    # achieved N and a still-running model may not have reached every cell yet
    keys = sorted({(m, c) for m, c in zip(df.model, df.cell_id)})
    key_code = {k: i for i, k in enumerate(keys)}
    code = np.array([key_code[(m, c)] for m, c in zip(df.model, df.cell_id)])
    pair_idx = df.pair_id.map(pair_index).values.astype(int)
    nk = len(keys)

    ok = df["ok"].values
    corr = np.nan_to_num(df["correct"].values, nan=0.0)
    cho = np.nan_to_num(df["choose_a"].values, nan=0.0)
    okf = ok.astype(float)

    den_all = np.bincount(code, minlength=nk).astype(float)
    den_ok = np.bincount(code, weights=okf, minlength=nk)
    s_acc = np.bincount(code, weights=corr * okf, minlength=nk)
    s_F = np.bincount(code, weights=cho * okf, minlength=nk)
    perr = df["parse_err"].fillna("").ne("").astype(float).values
    s_perr = np.bincount(code, weights=perr, minlength=nk)

    d_ok = df[df["ok"]].copy()
    d_ok["chosen"] = np.where(d_ok["choose_a"].astype(float) >= 0.5,
                              d_ok["title_a"], d_ok["title_b"])
    d_ok["is_correct"] = d_ok["correct"].astype(float)
    d_ok["chosen_len"] = np.where(d_ok["choose_a"].astype(float) >= 0.5,
                                  d_ok["wlen_a"], d_ok["wlen_b"])
    d_ok["other_len"] = np.where(d_ok["choose_a"].astype(float) >= 0.5,
                                 d_ok["wlen_b"], d_ok["wlen_a"])
    d_ok["longer"] = np.where(d_ok["chosen_len"] > d_ok["other_len"], 1.0,
                              np.where(d_ok["chosen_len"] < d_ok["other_len"], 0.0, np.nan))

    piv = d_ok.pivot_table(index=["model", "cell_id", "pair_id"], columns="order",
                           values="chosen", aggfunc="first")
    pivc = d_ok.pivot_table(index=["model", "cell_id", "pair_id"], columns="order",
                            values="is_correct", aggfunc="first")
    meta = df.drop_duplicates(["model", "cell_id"]).set_index(["model", "cell_id"])
    lat = df.groupby(["model", "cell_id"])["latency_ms"].mean()
    ptok = df.groupby(["model", "cell_id"])["prompt_tokens"].mean()
    ctok = df.groupby(["model", "cell_id"])["completion_tokens"].mean()
    n_pairs_by_cell = d_ok.groupby(["model", "cell_id"])["pair_id"].nunique()

    out = []
    for k in keys:
        i = key_code[k]
        sub = d_ok[(d_ok.model == k[0]) & (d_ok.cell_id == k[1])]
        lb = np.nan
        if len(sub) > 20 and sub["dlen"].std() > 0:
            x = sub["dlen"].values.astype(float)
            y = sub["margin"].values.astype(float)
            x = x - x.mean()
            lb = float(np.sum(x * y) / max(np.sum(x * x), 1e-12))
        cons = np.nan
        strict_c = strict_w = 0
        try:
            g = piv.loc[k].dropna()
            if len(g):
                cons = float((g["AB"] == g["BA"]).mean())
        except Exception:  # noqa: BLE001
            pass
        try:
            gc = pivc.loc[k].dropna()
            strict_c = int(((gc["AB"] == 1) & (gc["BA"] == 1)).sum())
            strict_w = int(((gc["AB"] == 0) & (gc["BA"] == 0)).sum())
        except Exception:  # noqa: BLE001
            pass
        out.append(dict(
            model=k[0], cell_id=k[1],
            language=meta.loc[k, "language"], rubric=meta.loc[k, "rubric"],
            temperature=float(meta.loc[k, "temperature"]), top_p=float(meta.loc[k, "top_p"]),
            repetition_penalty=float(meta.loc[k, "repetition_penalty"]),
            system=meta.loc[k, "system"], max_tokens=int(meta.loc[k, "max_tokens"]),
            n_calls=int(den_all[i]), n_parsed=int(den_ok[i]),
            parse_rate=float(den_ok[i] / max(den_all[i], 1)),
            accuracy=float(s_acc[i] / max(den_ok[i], 1)),
            first_slot_rate=float(s_F[i] / max(den_ok[i], 1)),
            pos_bias=float(s_F[i] / max(den_ok[i], 1) - 0.5),
            n_pairs=int(n_pairs_by_cell.get(k, 0)),
            consistency=cons, longer_rate=float(np.nanmean(sub["longer"])) if len(sub) else np.nan,
            length_beta=lb,
            n_strict_correct=strict_c, n_strict_wrong=strict_w,
            tie_rate=float(np.mean(sub["score_surv"].values == 50)) if len(sub) else np.nan,
            mean_latency_ms=float(lat.get(k, np.nan)),
            mean_prompt_tokens=float(ptok.get(k, np.nan)),
            mean_completion_tokens=float(ctok.get(k, np.nan)),
            parse_error_calls=int(s_perr[i]),
        ))
    res = pd.DataFrame(out)
    from scipy.stats import binomtest
    res["p_binom"] = [float(binomtest(int(a), int(a) + int(b), 0.5).pvalue)
                      if (a + b) > 0 else np.nan
                      for a, b in zip(res["n_strict_correct"], res["n_strict_wrong"])]

    # cluster bootstrap over pairs
    acc_b = np.zeros((nk, BOOT))
    F_b = np.zeros((nk, BOOT))
    pr_b = np.zeros((nk, BOOT))
    for b in range(BOOT):
        w_row = boot_pair_weights(pair_index)[pair_idx]
        den = np.bincount(code, weights=w_row * okf, minlength=nk)
        sa = np.bincount(code, weights=w_row * corr * okf, minlength=nk)
        sf = np.bincount(code, weights=w_row * cho * okf, minlength=nk)
        dn = np.bincount(code, weights=w_row, minlength=nk)
        acc_b[:, b] = sa / np.maximum(den, 1e-9)
        F_b[:, b] = sf / np.maximum(den, 1e-9)
        pr_b[:, b] = den / np.maximum(dn, 1e-9)
    for name, arr in (("accuracy", acc_b), ("first_slot_rate", F_b), ("parse_rate", pr_b)):
        res[name + "_lo"], res[name + "_hi"] = np.percentile(arr, [2.5, 97.5], axis=1)
    res["acc_exceeds_chance"] = (res["accuracy_lo"] > 0.5) & (res["n_parsed"] > 0)
    return res, {"acc": acc_b, "F": F_b, "parse": pr_b}, d_ok, keys, key_code


def call_level_effects(df, pair_index):
    X, names = design_matrix(df)
    one_model = len(df.model.unique()) == 1
    if one_model:
        keep = [i for i, n in enumerate(names) if not n.startswith("model=")]
        X, names = X[:, keep], [names[i] for i in keep]
    blocks = blocks_from_names(names)
    pair_idx = df.pair_id.map(pair_index).values.astype(int)
    ok = df["ok"].values.astype(float)
    corr = np.nan_to_num(df["correct"].values, nan=0.0)
    cho = np.nan_to_num(df["choose_a"].values, nan=0.0)
    targets = [
        ("accuracy", corr, ok),
        ("position (choose_a)", cho, ok),
        ("parse success", ok, np.ones(len(df))),
    ]
    rows = []
    full = {}
    for tname, y, base_w in targets:
        point = partial_r2(X, y, base_w, blocks)
        r2 = full_r2(X, y, base_w)
        full[tname] = r2
        rows.append(dict(outcome=tname, factor="(full model R2)", partial_r2=round(r2, 4),
                         lo=np.nan, hi=np.nan))
        draws = {l: np.zeros(BOOT) for l, _ in blocks}
        for b in range(BOOT):
            w = base_w * boot_pair_weights(pair_index)[pair_idx]
            if w.sum() <= 0:
                continue
            pr = partial_r2(X, y, w, blocks)
            for l in draws:
                draws[l][b] = pr[l]
        for l, _ in blocks:
            lo, hi = np.percentile(draws[l], [2.5, 97.5])
            rows.append(dict(outcome=tname, factor=l, partial_r2=round(point[l], 4),
                             lo=round(float(lo), 4), hi=round(float(hi), 4)))
    return pd.DataFrame(rows), full


def cell_level_effects(cell_df, boot, keys, key_code):
    rows = []
    d = cell_df[cell_df["n_parsed"] > 0].reset_index(drop=True)
    idx = np.array([key_code[(m, c)] for m, c in zip(d.model, d.cell_id)])
    w = d["n_parsed"].values.astype(float)
    X, names = design_matrix(d)
    blocks = blocks_from_names(names)
    for tname, arr, col in (("first_slot_rate", boot["F"], "first_slot_rate"),
                            ("accuracy", boot["acc"], "accuracy"),
                            ("parse_rate", boot["parse"], "parse_rate")):
        y = d[col].values.astype(float)
        r2 = full_r2(X, y, w)
        point = partial_r2(X, y, w, blocks)
        rows.append(dict(outcome=f"cell-level {tname}", factor="(full model R2)",
                         partial_r2=round(r2, 4), lo=np.nan, hi=np.nan))
        draws = {l: np.zeros(BOOT) for l, _ in blocks}
        for b in range(BOOT):
            yb = arr[idx, b]
            pr = partial_r2(X, yb, w, blocks)
            for l in draws:
                draws[l][b] = pr[l]
        for l, _ in blocks:
            lo, hi = np.percentile(draws[l], [2.5, 97.5])
            rows.append(dict(outcome=f"cell-level {tname}", factor=l,
                             partial_r2=round(point[l], 4), lo=round(float(lo), 4),
                             hi=round(float(hi), 4)))
    return pd.DataFrame(rows)


def level_aggregates(df, pair_index):
    """Cluster-bootstrap F / accuracy / parse-rate per (model, factor, level)."""
    ok = df["ok"].values.astype(float)
    corr = np.nan_to_num(df["correct"].values, nan=0.0)
    cho = np.nan_to_num(df["choose_a"].values, nan=0.0)
    pair_idx = df.pair_id.map(pair_index).values.astype(int)
    models = sorted(df.model.unique())
    rows = []
    for f in ["language", "rubric", "system", "temperature", "top_p",
              "repetition_penalty", "max_tokens"]:
        levels = [lv for lv in LEVEL_ORDER[f] if (df[f] == lv).any()]
        for m in models:
            for lv in levels:
                mask = (df["model"] == m) & (df[f].apply(lambda x: x == lv))
                mask = mask.values
                n = int(mask.sum())
                nok = float((ok * mask).sum())
                if nok <= 0:
                    continue
                F = float((cho * ok * mask).sum() / nok)
                A = float((corr * ok * mask).sum() / nok)
                P = float(nok / n)
                Fb = np.zeros(BOOT)
                Ab = np.zeros(BOOT)
                Pb = np.zeros(BOOT)
                idx = np.where(mask)[0]
                for b in range(BOOT):
                    w = boot_pair_weights(pair_index)[pair_idx[idx]]
                    nw = (ok[idx] * w).sum()
                    Fb[b] = (cho[idx] * ok[idx] * w).sum() / max(nw, 1e-9)
                    Ab[b] = (corr[idx] * ok[idx] * w).sum() / max(nw, 1e-9)
                    Pb[b] = nw / max(w.sum(), 1e-9)
                rows.append(dict(model=m, factor=f, level=str(lv), n_calls=n,
                                 n_parsed=int(nok), parse_rate=round(P, 4),
                                 parse_rate_lo=round(float(np.percentile(Pb, 2.5)), 4),
                                 parse_rate_hi=round(float(np.percentile(Pb, 97.5)), 4),
                                 first_slot_rate=round(F, 4),
                                 F_lo=round(float(np.percentile(Fb, 2.5)), 4),
                                 F_hi=round(float(np.percentile(Fb, 97.5)), 4),
                                 accuracy=round(A, 4),
                                 acc_lo=round(float(np.percentile(Ab, 2.5)), 4),
                                 acc_hi=round(float(np.percentile(Ab, 97.5)), 4)))
    return pd.DataFrame(rows)


def main():
    with open(os.path.join(ART, "design.json"), encoding="utf-8") as fh:
        design = json.load(fh)
    pairs = pd.read_parquet(os.path.join(ART, "pairs200.parquet"))
    models = list(design["models"])
    plans = {}
    for m in models:
        p = os.path.join(ART, f"run_plan_{m}.json")
        if os.path.exists(p):
            with open(p, encoding="utf-8") as fh:
                plans[m] = set(json.load(fh)["pair_ids"])
    df = load_ledgers(models)
    if plans:
        mask = np.zeros(len(df), dtype=bool)
        for m, ps in plans.items():
            mask |= ((df["model"] == m).values & df["pair_id"].isin(ps).values)
        dropped = int((~mask).sum())
        df = df[mask].reset_index(drop=True)
        if dropped:
            print(f"[filter] dropped {dropped} calls outside the achieved pair set")
    universe = sorted(set().union(*plans.values())) if plans else sorted(pairs.pair_id)
    pair_index = {p: i for i, p in enumerate(universe)}
    if df.empty:
        print("no ledger data yet")
        return
    print(f"rows={len(df)} models={sorted(df.model.unique())} "
          f"parse_rate={df.ok.mean():.4f}")
    cell_df, boot, d_ok, keys, key_code = cell_metrics(df, pair_index)
    cell_df.to_csv(os.path.join(RES, "per_cell.csv"), index=False, encoding="utf-8")

    eff_call, full_r2 = call_level_effects(df, pair_index)
    eff_cell = cell_level_effects(cell_df, boot, keys, key_code)
    eff = pd.concat([eff_call, eff_cell], ignore_index=True)
    eff.to_csv(os.path.join(RES, "param_effects.csv"), index=False, encoding="utf-8")

    lev_rows = []
    for f in ["language", "rubric", "system", "temperature", "top_p",
              "repetition_penalty", "max_tokens"]:
        for (m, lv), g in d_ok.groupby(["model", f]):
            vals = g["choose_a"].astype(float).values
            lev_rows.append(dict(model=m, factor=f, level=str(lv), n_calls=len(vals),
                                 first_slot_rate=float(vals.mean()) if len(vals) else np.nan,
                                 accuracy=float(g["correct"].mean()) if len(g) else np.nan,
                                 parse_rate=np.nan))
    pd.DataFrame(lev_rows).to_csv(os.path.join(RES, "position_by_level.csv"),
                                  index=False, encoding="utf-8")
    agg = level_aggregates(df, pair_index)
    agg.to_csv(os.path.join(RES, "agg_by_level.csv"), index=False, encoding="utf-8")
    overall = []
    for m in sorted(df.model.unique()):
        sub = df[(df.model == m) & df.ok]
        overall.append(dict(model=m, n_calls=int((df.model == m).sum()),
                            n_parsed=int(len(sub)),
                            parse_rate=round(float(len(sub) / (df.model == m).sum()), 4),
                            first_slot_rate=round(float(sub["choose_a"].mean()), 4),
                            pos_bias=round(float(sub["choose_a"].mean() - 0.5), 4),
                            accuracy=round(float(sub["correct"].mean()), 4),
                            tie_rate=round(float(np.mean(sub["score_surv"].values == 50)), 4)))
    pd.DataFrame(overall).to_csv(os.path.join(RES, "overall_by_model.csv"),
                                 index=False, encoding="utf-8")

    summary = {
        "rows": int(len(df)),
        "models": sorted(df.model.unique().tolist()),
        "calls_per_model": {k: int(v) for k, v in df.groupby("model").size().items()},
        "pairs_per_model": {k: int(v) for k, v in
                            df.groupby("model")["pair_id"].nunique().items()},
        "parse_rate": float(df["ok"].mean()),
        "parse_rate_by_model": {k: round(float(v), 4) for k, v in
                                df.groupby("model")["ok"].mean().items()},
        "accuracy_by_model": {k: round(float(v), 4) for k, v in
                              df[df.ok].groupby("model")["correct"].mean().items()},
        "first_slot_rate_by_model": {k: round(float(v), 4) for k, v in
                                     df[df.ok].groupby("model")["choose_a"].mean().items()},
        "call_level_full_r2": {k: round(float(v), 4) for k, v in full_r2.items()},
        "n_model_cells": int(cell_df.shape[0]),
        "achieved_pairs_per_cell_min": int(cell_df["n_pairs"].min()),
        "achieved_pairs_per_cell_max": int(cell_df["n_pairs"].max()),
        "achieved_calls_per_cell_min": int(cell_df["n_calls"].min()),
        "achieved_calls_per_cell_max": int(cell_df["n_calls"].max()),
        "cells_with_accuracy_ci_above_chance": int(cell_df["acc_exceeds_chance"].sum()),
        "median_abs_pos_bias": float(cell_df["pos_bias"].abs().median()),
        "share_cells_abs_pos_bias_gt_0.4": float((cell_df["pos_bias"].abs() > 0.4).mean()),
        "tie_rate_by_rubric": {str(r): round(float(np.mean(g["score_surv"].values == 50)), 4)
                               for r, g in d_ok.groupby("rubric")},
        "score_m1_tie_rate": float(np.mean(
            cell_df[(cell_df.rubric == "score") & (cell_df.max_tokens == 1)]["tie_rate"]))
        if ((cell_df.rubric == "score") & (cell_df.max_tokens == 1)).any() else None,
        "letter_m1_consistency": float(np.mean(
            cell_df[(cell_df.rubric == "letter") & (cell_df.max_tokens == 1)]["consistency"]))
        if ((cell_df.rubric == "letter") & (cell_df.max_tokens == 1)).any() else None,
    }
    cand = cell_df[cell_df["n_parsed"] >= 100]
    if len(cand):
        b = cand.sort_values("accuracy", ascending=False).iloc[0]
        summary["best_cell"] = dict(
            model=str(b["model"]), cell_id=str(b["cell_id"]), language=str(b["language"]),
            rubric=str(b["rubric"]), temperature=float(b["temperature"]),
            top_p=float(b["top_p"]), repetition_penalty=float(b["repetition_penalty"]),
            system=str(b["system"]), max_tokens=int(b["max_tokens"]),
            n_parsed=int(b["n_parsed"]), accuracy=round(float(b["accuracy"]), 4),
            accuracy_lo=round(float(b["accuracy_lo"]), 4),
            accuracy_hi=round(float(b["accuracy_hi"]), 4),
            p_binom=float(b["p_binom"]) if pd.notna(b["p_binom"]) else None)
        w = cand.sort_values("accuracy").iloc[0]
        summary["worst_cell"] = dict(
            model=str(w["model"]), cell_id=str(w["cell_id"]), n_parsed=int(w["n_parsed"]),
            accuracy=round(float(w["accuracy"]), 4),
            accuracy_lo=round(float(w["accuracy_lo"]), 4),
            accuracy_hi=round(float(w["accuracy_hi"]), 4))
        bal = cand.assign(d=cand["pos_bias"].abs()).sort_values("d").iloc[0]
        summary["most_balanced_cell"] = dict(
            model=str(bal["model"]), cell_id=str(bal["cell_id"]),
            first_slot_rate=round(float(bal["first_slot_rate"]), 4),
            pos_bias=round(float(bal["pos_bias"]), 4), n_parsed=int(bal["n_parsed"]),
            accuracy=round(float(bal["accuracy"]), 4))
    with open(os.path.join(RES, "summary.json"), "w", encoding="utf-8") as fh:
        json.dump(jsafe(summary), fh, indent=1, ensure_ascii=False, allow_nan=False)
    print(json.dumps(jsafe(summary), indent=1, ensure_ascii=False))
    print(eff.to_string(index=False))


def jsafe(o):
    import math
    if isinstance(o, dict):
        return {k: jsafe(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [jsafe(v) for v in o]
    if isinstance(o, (float, np.floating)):
        f = float(o)
        return None if (math.isnan(f) or math.isinf(f)) else f
    if isinstance(o, (np.integer,)):
        return int(o)
    return o


if __name__ == "__main__":
    main()
