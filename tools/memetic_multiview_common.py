#!/usr/bin/env python3
"""memetic_multiview_common.py - shared, offline-only helpers for the multi-view
(memetic) analysis: data join, within-source standardisation, bootstrap CIs, and
fast block-wise cross-validated R^2 / Shapley decomposition.

DEFENSIVE research only; no network code in this module. It reads:
  * `doc/v10.1/memetic_data/latest/items_features_hashed.json` (hashed ids +
    numeric structural features/outcomes), and
  * the preserved raw public corpus `doc/v10.1/memetic_data/raw/` (text +
    provenance), through `tools/memetic_raw_archive.py`.

Statistical conventions (kept identical to `tools/memetic_pattern_mining.py` so
tables are comparable):
  y  = log1p(measured per-source spread proxy), standardised WITHIN source;
  X  = each view's features, standardised WITHIN source;
  CIs = percentile bootstrap over items (seeded), plus a source-cluster
        bootstrap that resamples sources and then items.
All correlations are associational, not causal.
"""

import json
import math
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import memetic_features as MF  # noqa: E402
import memetic_raw_archive as RA  # noqa: E402

DATA = os.path.join(ROOT, "doc", "v10.1", "memetic_data", "latest")
ITEMS = os.path.join(DATA, "items_features_hashed.json")
RAW_ROOT = RA.DEFAULT_ROOT
SEED = 20261122
CURRENT_YEAR = 2026

# outcome-bearing sources used for the spread regressions (RSS is a one-snapshot
# replication proxy and stays excluded, exactly as in memetic_pattern_mining.py)
REG_SOURCES = ["modelscope_hotsearch", "hackernews_stories", "stackexchange_q",
               "openalex_works"]
STRUCT_FEATURES = list(MF.FEATURE_KEYS)      # 10 structural text features

VIEW_NAMES = ["structural", "word_graph", "meme_graph"]


def log(tag, m):
    print("[%s] %s" % (tag, m), flush=True)


def load_hashed_items(path=ITEMS):
    with open(path, "r", encoding="utf-8") as f:
        d = json.load(f)
    items = d["items"] if isinstance(d, dict) else d
    return {it["item_hash"]: it for it in items}, items


def load_raw_items(root=RAW_ROOT, sources=None):
    """Read the preserved raw archive -> {item_hash: record} (verified digests)."""
    out = {}
    for rec in RA.iter_records(root=root, verify=True):
        if sources and rec.get("source") not in sources:
            continue
        if not rec.get("item_hash"):
            continue
        out[rec["item_hash"]] = rec
    return out


def outcome_of(rec):
    """Measured per-source spread proxy (OpenAlex age-normalised to a rate)."""
    name, v = rec.get("outcome_name"), rec.get("outcome")
    if v is None:
        return name, None
    try:
        v = float(v)
    except (TypeError, ValueError):
        return name, None
    if not np.isfinite(v):
        return name, None
    if name == "openalex_citations":
        year = int(rec.get("pub_year") or rec.get("year") or CURRENT_YEAR)
        age = max(1, CURRENT_YEAR - year)
        return "openalex_cite_rate", float(v) / age
    return name, v


def matched_items(hashed, raw, sources=None):
    """Item-level JOIN of the hashed structural corpus with the raw archive."""
    sources = sources or REG_SOURCES
    rows, missing_raw, missing_hashed, no_outcome = [], 0, 0, 0
    for h, it in hashed.items():
        if it["source"] not in sources:
            continue
        rec = raw.get(h)
        if rec is None:
            missing_raw += 1
            continue
        name, v = outcome_of(rec)
        if v is None:
            no_outcome += 1
            continue
        rows.append({
            "item_hash": h, "source": it["source"], "text": rec.get("text") or "",
            "outcome_name": name, "outcome": v,
            "y": math.log1p(max(0.0, v)),
            "struct": [float(x) for x in it["z"]],
        })
    for h in raw:
        if h not in hashed:
            missing_hashed += 1
    diag = {"n_matched": len(rows), "missing_raw": missing_raw,
            "raw_not_in_hashed": missing_hashed, "no_outcome": no_outcome,
            "raw_items": len(raw), "hashed_items": len(hashed)}
    return rows, diag


def standardise(rows, key_in, key_out, names=None, y_key="y", y_out="y_t"):
    """Standardise y and the feature block WITHIN source (in place)."""
    for s in sorted({r["source"] for r in rows}):
        idx = [i for i, r in enumerate(rows) if r["source"] == s]
        Y = np.array([rows[i][y_key] for i in idx], float)
        X = np.array([rows[i][key_in] for i in idx], float)
        ym, ys = float(Y.mean()), float(Y.std() or 1.0)
        xm, xs = X.mean(axis=0), X.std(axis=0)
        xs[xs == 0] = 1.0
        for k, i in enumerate(idx):
            rows[i][y_out] = (rows[i][y_key] - ym) / ys
            rows[i][key_out] = [float((rows[i][key_in][j] - xm[j]) / xs[j])
                               for j in range(X.shape[1])]
    return {"n_features": len(rows[0][key_in]) if rows else 0,
            "feature_names": names or []}


def X_of(rows, key):
    return np.array([r[key] for r in rows], float)


def y_of(rows, key="y_t"):
    return np.array([r[key] for r in rows], float)


def pearson(x, y):
    x = np.asarray(x, float)
    y = np.asarray(y, float)
    if x.size < 3 or x.std() == 0 or y.std() == 0:
        return float("nan")
    return float(np.corrcoef(x, y)[0, 1])


def rankdata(a):
    a = np.asarray(a, float)
    order = np.argsort(a, kind="mergesort")
    r = np.empty_like(order, float)
    r[order] = np.arange(a.size, dtype=float)
    s = np.sort(a, kind="mergesort")
    i = 0
    while i < s.size:
        j = i
        while j + 1 < s.size and s[j + 1] == s[i]:
            j += 1
        if j > i:
            r[order[i:j + 1]] = (i + j) / 2.0
        i = j + 1
    return r


def spearman(x, y):
    return pearson(rankdata(x), rankdata(y))


def boot_corr(x, y, n_boot=800, seed=SEED):
    x = np.asarray(x, float)
    y = np.asarray(y, float)
    if x.size < 5:
        return (float("nan"), float("nan"))
    rng = np.random.default_rng(seed)
    vals = []
    for _ in range(n_boot):
        idx = rng.integers(0, x.size, x.size)
        v = pearson(x[idx], y[idx])
        if np.isfinite(v):
            vals.append(v)
    if len(vals) < 20:
        return (float("nan"), float("nan"))
    return (float(np.quantile(vals, 0.025)), float(np.quantile(vals, 0.975)))


def cluster_boot_corr(rows, j, key="X_t", y_key="y_t", n_boot=500, seed=SEED):
    """Resample sources, then items within source (cluster bootstrap)."""
    rng = np.random.default_rng(seed)
    srcs = sorted({r["source"] for r in rows})
    by = {s: [r for r in rows if r["source"] == s] for s in srcs}
    vals = []
    for _ in range(n_boot):
        xs, ys = [], []
        for pi in rng.choice(len(srcs), len(srcs), replace=True):
            grp = by[srcs[int(pi)]]
            for i in rng.integers(0, len(grp), len(grp)):
                xs.append(grp[i][key][j])
                ys.append(grp[i][y_key])
        v = pearson(np.array(xs), np.array(ys))
        if np.isfinite(v):
            vals.append(v)
    if len(vals) < 20:
        return (float("nan"), float("nan"))
    return (float(np.quantile(vals, 0.025)), float(np.quantile(vals, 0.975)))


def feature_table(rows, names, key="X_t", y_key="y_t", n_boot=800, cluster=True,
                  round_to=4):
    """Pooled within-source correlations + both bootstraps + per-source r."""
    X, y = X_of(rows, key), y_of(rows, y_key)
    out = {}
    srcs = sorted({r["source"] for r in rows})
    for j, k in enumerate(names):
        lo, hi = boot_corr(X[:, j], y, n_boot=n_boot)
        clo, chi = (cluster_boot_corr(rows, j, key=key, y_key=y_key)
                    if cluster else (float("nan"), float("nan")))
        d = {"mean": round(float(np.mean(X[:, j])), round_to),
             "sd": round(float(np.std(X[:, j])), round_to),
             "pearson_r": _r(pearson(X[:, j], y)),
             "spearman_rho": _r(spearman(X[:, j], y)),
             "ci95_item_boot": [_r(lo), _r(hi)],
             "ci95_source_cluster_boot": [_r(clo), _r(chi)],
             "per_source": {}}
        for s in srcs:
            sub = [r for r in rows if r["source"] == s]
            xs = np.array([r[key][j] for r in sub], float)
            ys = np.array([r[y_key] for r in sub], float)
            r = pearson(xs, ys)
            lo2, hi2 = boot_corr(xs, ys, n_boot=max(300, n_boot // 2))
            d["per_source"][s] = {"n": len(sub), "r": _r(r),
                                  "ci95": [_r(lo2), _r(hi2)]}
        out[k] = d
    return out


def _r(v):
    if v is None or (isinstance(v, float) and not np.isfinite(v)):
        return None
    return round(float(v), 4)


def cross_corr(rows, names_a, key_a, names_b, key_b, max_pairs=8):
    """Cross-view correlation summary (mean |r| + strongest pairs)."""
    A, B = X_of(rows, key_a), X_of(rows, key_b)
    pairs, abs_sum, n = [], 0.0, 0
    for i, ka in enumerate(names_a):
        for j, kb in enumerate(names_b):
            r = pearson(A[:, i], B[:, j])
            if not np.isfinite(r):
                continue
            pairs.append({"a": ka, "b": kb, "r": round(float(r), 4)})
            abs_sum += abs(r)
            n += 1
    pairs.sort(key=lambda d: -abs(d["r"]))
    return {"mean_abs_r": round(abs_sum / max(1, n), 4),
            "n_pairs": n, "top_pairs": pairs[:max_pairs]}


# --- cross-validated block models ------------------------------------------
def stratified_folds(sources, k=5, seed=SEED):
    """Fold id per row: round-robin within source so every fold has all sources."""
    rng = np.random.default_rng(seed)
    fold = np.empty(len(sources), int)
    for s in sorted(set(sources)):
        idx = np.array([i for i, x in enumerate(sources) if x == s])
        perm = rng.permutation(idx)
        fold[perm] = np.arange(perm.size) % k
    return fold


def _normal_eq(X, y):
    return X.T @ X, X.T @ y


def cv_r2_subsets(blocks, y, fold, subsets, ridge_rel=1e-2):
    """Out-of-fold R^2 for every feature-block subset, via precomputed normal eqs.

    `ridge_rel` is a numerical stabiliser expressed RELATIVE to the training Gram
    diagonal (`ridge = ridge_rel * n_train`), because the blocks are standardised
    and several graph features are strongly collinear; a vanishing absolute ridge
    lets near-collinear subsets produce exploding test predictions.
    """
    X = np.hstack(blocks)
    col_starts = np.cumsum([0] + [b.shape[1] for b in blocks])
    sub_idx = {s: np.concatenate([np.arange(col_starts[b], col_starts[b + 1])
                                  for b in s]).astype(int) if s else np.array([], int)
               for s in subsets}
    k = int(fold.max()) + 1
    preds = {s: np.zeros(len(y)) for s in subsets}
    for f in range(k):
        te = fold == f
        tr = ~te
        n_tr = int(tr.sum())
        ridge = ridge_rel * max(1, n_tr)
        G, b = _normal_eq(X[tr], y[tr])
        for s in subsets:
            idx = sub_idx[s]
            if idx.size == 0:                     # intercept-only model
                preds[s][te] = y[tr].mean()
                continue
            Gs = G[np.ix_(idx, idx)] + ridge * np.eye(idx.size)
            bs = np.linalg.solve(Gs, b[idx])
            preds[s][te] = X[te][:, idx] @ bs
    return {s: r2_mae(y, preds[s])[0] for s in subsets}, preds


def r2_mae(y, yhat):
    y = np.asarray(y, float)
    yhat = np.asarray(yhat, float)
    sse = float(np.sum((y - yhat) ** 2))
    sst = float(np.sum((y - y.mean()) ** 2)) or 1.0
    return 1.0 - sse / sst, float(np.mean(np.abs(y - yhat)))


def shapley_from_subsets(r2, n_blocks):
    """Exact Shapley values of the set function r2(S) over `n_blocks` players.

    Uses the Shapley weights |S|!(n-|S|-1)!/n! so the efficiency identity
    sum_i phi_i = r2(all) - r2(empty) holds exactly.
    """
    from itertools import combinations
    from math import factorial
    players = tuple(range(n_blocks))
    n = n_blocks
    vals = {}
    for p in players:
        others = [q for q in players if q != p]
        total = 0.0
        for m in range(len(others) + 1):
            w = factorial(m) * factorial(n - m - 1) / factorial(n)
            for comb in combinations(others, m):
                a = tuple(sorted(comb))
                b = tuple(sorted(comb + (p,)))
                total += w * (r2[b] - r2[a])
        vals[p] = total
    return vals


def all_subsets(n_blocks):
    from itertools import combinations
    out = [()]
    for m in range(1, n_blocks + 1):
        out.extend(combinations(range(n_blocks), m))
    return out


def bootstrap_by_source(sources, seed=SEED):
    """Indices of a within-source bootstrap resample (sources kept complete)."""
    rng = np.random.default_rng(seed)
    idx = []
    for s in sorted(set(sources)):
        grp = np.array([i for i, x in enumerate(sources) if x == s])
        idx.extend(grp[rng.integers(0, grp.size, grp.size)])
    return np.array(idx, int)


def write_json(path, obj):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    log("write", os.path.relpath(path, ROOT))
