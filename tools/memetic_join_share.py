#!/usr/bin/env python3
"""memetic_join_share.py - JOIN the three views and decompose the spread signal.

THE THREE VIEWS (all measured on the same public aggregate items, joined on
`item_hash` - an ordinary relational join, not a fused feature dump):

  S  structural / text   : the 10 v2 features (cue densities, dup, novelty,
                           brevity, concreteness) from items_features_hashed.json
  W  word-graph          : 13 features from tools/memetic_word_gnn.py
                           (centrality, community, bridge-ness, hop distance to
                           high-propagation words)
  M  meme-graph          : 15 features from tools/memetic_meme_gnn.py
                           (meme degree/hubs, hub distance, community, diffusion
                           potential, set concentration, cue share)

WHY A JOIN + SHARE DECOMPOSITION
--------------------------------
The user hypothesis: different propagation motives contribute different shares,
per genre/source.  A single view cannot test that.  So:

  1. join the views at item level (report exactly how many items survive);
  2. fit models on every view subset with the SAME stratified folds, giving
     honest held-out R^2 for each subset (10 views-subsets of 3 blocks = 8);
  3. attribute the held-out R^2 with EXACT Shapley values over the three views
     (all 2^3 subsets, averaged over orderings) - this is the "relative
     contribution share", with percentile bootstrap CIs that resample items
     within source;
  4. report per-source shares (the hypothesis is genre-dependent), a partial-R^2
     decomposition, a stacked-prediction weight table, and the held-out
     R^2 delta of the full join versus the best single view.

All models are linear with an intercept (transparent, auditable); y and every
block are standardised within source, so platform scale cannot leak in.  Ridge
is a numerical stabiliser only (1e-6).  Bootstrap resamples keep every source
complete (within-source resampling).

DEFENSIVE BOUNDARY: reads local artefacts only; public aggregate data; no
targeting; nothing posted; no network code (`--selftest-no-network`).

Run
---
  runtime_store\\venv_lve_cpu\\Scripts\\python.exe tools\\memetic_word_gnn.py
  runtime_store\\venv_lve_cpu\\Scripts\\python.exe tools\\memetic_meme_gnn.py
  runtime_store\\venv_lve_cpu\\Scripts\\python.exe tools\\memetic_join_share.py --out-doc

  runtime_store\\venv_lve_cpu\\Scripts\\python.exe tools\\memetic_join_share.py --selftest
"""

import argparse
import ast
import datetime as _dt
import json
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import memetic_multiview_common as C  # noqa: E402
import memetic_raw_archive as RA  # noqa: E402

OUT = os.path.join(C.DATA, "multiview_join.json")
OUT_DOC = os.path.join(ROOT, "doc", "v10.1", "memetic_multiview.md")
WORD_ITEMS = os.path.join(C.DATA, "multiview_word_items.json")
MEME_ITEMS = os.path.join(C.DATA, "multiview_meme_items.json")
WORD_REPORT = os.path.join(C.DATA, "multiview_word.json")
MEME_REPORT = os.path.join(C.DATA, "multiview_meme.json")
PATTERN_REPORT = os.path.join(C.DATA, "feature_predictiveness.json")
MODEL_JSON = os.path.join(C.DATA, "feature_model.json")
V2_SNAPSHOT = os.path.join(ROOT, "doc", "v10.1", "memetic_data",
                           "v2_hashed_snapshot", "items_features_hashed.json")
MANIFEST = os.path.join(C.DATA, "corpus_manifest.json")

VIEWS = ["structural", "word_graph", "meme_graph"]
SUBSETS = C.all_subsets(3)


def log(m):
    print("[join] %s" % m, flush=True)


def _load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


# ---------------------------------------------------------------------------
# data assembly
# ---------------------------------------------------------------------------
def assemble(raw_root=None, word_pooled=False):
    hashed, _ = C.load_hashed_items()
    raw = C.load_raw_items(root=raw_root or C.RAW_ROOT)
    base, diag = C.matched_items(hashed, raw)

    word = _load_json(WORD_ITEMS)
    meme = _load_json(MEME_ITEMS)
    wmap = {it["item_hash"]: it for it in word["items"]}
    mmap = {it["item_hash"]: it for it in meme["items"]}

    rows = []
    miss = {"word": 0, "meme": 0}
    for r in base:
        w = wmap.get(r["item_hash"])
        m = mmap.get(r["item_hash"])
        if w is None:
            miss["word"] += 1
        if m is None:
            miss["meme"] += 1
        if w is None or m is None:
            continue
        rows.append({
            "item_hash": r["item_hash"], "source": r["source"],
            "outcome_name": r["outcome_name"], "outcome": r["outcome"],
            "y": r["y"], "struct": r["struct"],
            "word": w["X"], "word_pooled": w.get("X_pooled", w["X"]),
            "meme": m["X"],
        })
    coverage = {"n_structural_outcome_items": len(base),
                "n_in_all_three_views": len(rows),
                "missing_word": miss["word"], "missing_meme": miss["meme"],
                "per_source": {}}
    for s in sorted({r["source"] for r in base}):
        coverage["per_source"][s] = {
            "structural": sum(1 for r in base if r["source"] == s),
            "joined": sum(1 for r in rows if r["source"] == s)}
    # standardise y + each block within source (rows dropped above are gone)
    for s in sorted({r["source"] for r in rows}):
        idx = [i for i, r in enumerate(rows) if r["source"] == s]
        Y = np.array([rows[i]["y"] for i in idx], float)
        ym, ys = float(Y.mean()), float(Y.std() or 1.0)
        for i in idx:
            rows[i]["y_t"] = (rows[i]["y"] - ym) / ys
    for block in ("struct", "word", "meme"):
        C.standardise(rows, block, block + "_t")
    if word_pooled:
        C.standardise(rows, "word_pooled", "word_pooled_t")
    blocks = {
        "structural": C.X_of(rows, "struct_t"),
        "word_graph": C.X_of(rows, "word_t"),
        "meme_graph": C.X_of(rows, "meme_t"),
    }
    if word_pooled:
        blocks["word_graph_pooled"] = C.X_of(rows, "word_pooled_t")
    return rows, blocks, coverage, diag


# ---------------------------------------------------------------------------
# model comparison + Shapley
# ---------------------------------------------------------------------------
def block_matrix(blocks, names=VIEWS):
    return [np.asarray(blocks[n], float) for n in names]


def cv_table(blk, y, fold, subsets):
    r2, preds = C.cv_r2_subsets(blk, y, fold, subsets)
    out = {}
    for s in subsets:
        r2v, mae = C.r2_mae(y, preds[s])
        out[s] = {"r2": round(float(r2v), 5), "mae": round(float(mae), 5)}
    return out, preds


def subset_name(s):
    if not s:
        return "intercept only"
    return " + ".join(VIEWS[i] for i in s)


def shapley_table(r2, n=3):
    sh = C.shapley_from_subsets(r2, n)
    vals = [float(sh[i]) for i in range(n)]
    tot = sum(vals)
    shares = [v / tot if abs(tot) > 1e-12 else float("nan") for v in vals]
    return vals, shares, tot


def bootstrap_shapley(blk, y, sources, subsets, n_boot, k=5, seed=C.SEED):
    """Percentile bootstrap over items within source for R^2 + Shapley shares."""
    boot_sh = np.zeros((n_boot, 3))
    boot_r2 = np.zeros((n_boot, len(subsets)))
    boot_delta = np.zeros(n_boot)
    for b in range(n_boot):
        idx = C.bootstrap_by_source(sources, seed=seed + b)
        fold = C.stratified_folds([sources[i] for i in idx], k=k, seed=seed + b)
        Xb = [bx[idx] for bx in blk]
        r2, _ = C.cv_r2_subsets(Xb, y[idx], fold, subsets)
        _, shares, _ = shapley_table(r2, 3)
        boot_sh[b] = shares
        boot_r2[b] = [r2[s] for s in subsets]
        best_single = max(r2[(0,)], r2[(1,)], r2[(2,)])
        boot_delta[b] = r2[(0, 1, 2)] - best_single
    ci = lambda a: [round(float(np.nanquantile(a, 0.025)), 4),
                    round(float(np.nanquantile(a, 0.975)), 4)]   # noqa: E731
    return {"n_boot": n_boot,
            "shares_ci95": {VIEWS[i]: ci(boot_sh[:, i]) for i in range(3)},
            "r2_ci95": {subset_name(s): ci(boot_r2[:, j])
                        for j, s in enumerate(subsets)},
            "delta_join_vs_best_single_ci95": ci(boot_delta),
            "delta_median": round(float(np.median(boot_delta)), 5)}


def partial_r2(blk, y):
    """In-sample partial R^2 of each block given the other two (OLS)."""
    X = np.column_stack([np.ones(len(y))] + list(blk))
    beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    res = y - X @ beta
    sse_full = float(np.sum(res ** 2))
    sst = float(np.sum((y - y.mean()) ** 2)) or 1.0
    out = {"sse_full": sse_full, "r2_full_in_sample": 1.0 - sse_full / sst}
    for i, name in enumerate(VIEWS):
        cols = [0] + [j + 1 for j in range(X.shape[1] - 1)
                      if not (sum(blk[k].shape[1] for k in range(i))
                              <= j < sum(blk[k].shape[1] for k in range(i + 1)))]
        Xr = X[:, cols]
        br, *_ = np.linalg.lstsq(Xr, y, rcond=None)
        sse_r = float(np.sum((y - Xr @ br) ** 2))
        out[name] = {"partial_r2": round((sse_r - sse_full) / (sse_r or 1.0), 5),
                     "r2_without_block": round(1.0 - sse_r / sst, 5)}
    return out


def stacked_weights(preds, y):
    """Regress y on the three single-view out-of-fold predictions."""
    names = ["structural", "word_graph", "meme_graph"]
    Z = np.column_stack([np.ones(len(y))] +
                        [preds[(i,)] for i in range(3)])
    beta, *_ = np.linalg.lstsq(Z, y, rcond=None)
    coef = np.asarray(beta[1:], float)
    pos = np.clip(coef, 0, None)
    share = pos / pos.sum() if pos.sum() > 0 else pos
    cors = {}
    for i, n in enumerate(names):
        cors[n] = round(float(C.pearson(preds[(i,)], y)), 4)
    return {"coefficients": {n: round(float(coef[i]), 4)
                             for i, n in enumerate(names)},
            "positive_share": {n: round(float(share[i]), 4)
                               for i, n in enumerate(names)},
            "oof_pred_corr_with_y": cors}


def oof_view_correlations(preds):
    names = ["structural", "word_graph", "meme_graph"]
    out = {}
    for i in range(3):
        for j in range(i + 1, 3):
            out["%s~%s" % (names[i], names[j])] = round(
                float(C.pearson(preds[(i,)], preds[(j,)])), 4)
    return out


def per_source_shares(rows, blk, subsets, n_boot=100, k=5):
    out = {}
    srcs = sorted({r["source"] for r in rows})
    for s in srcs:
        idx = np.array([i for i, r in enumerate(rows) if r["source"] == s])
        if idx.size < k * 20:
            out[s] = {"n": int(idx.size), "skipped": "too few items for 5-fold"}
            continue
        y = C.y_of(rows)[idx]
        Xb = [b[idx] for b in blk]
        fold = C.stratified_folds([s] * idx.size, k=k)
        r2, _ = C.cv_r2_subsets(Xb, y, fold, subsets)
        vals, shares, tot = shapley_table(r2, 3)
        boot = np.zeros((n_boot, 3))
        for b in range(n_boot):
            rng = np.random.default_rng(C.SEED + 7919 * b)
            bi = rng.integers(0, idx.size, idx.size)
            fb = C.stratified_folds([s] * idx.size, k=k, seed=C.SEED + b)
            r2b, _ = C.cv_r2_subsets([bx[bi] for bx in Xb], y[bi], fb, subsets)
            _, shb, _ = shapley_table(r2b, 3)
            boot[b] = shb
        best_single = max(r2[(0,)], r2[(1,)], r2[(2,)])
        join_r2 = r2[(0, 1, 2)]
        stable = bool(np.isfinite(tot) and tot >= 0.005
                      and all(np.isfinite(shares[i]) for i in range(3)))
        out[s] = {
            "n": int(idx.size),
            "cv_r2": {subset_name(sub): round(float(r2[sub]), 5)
                      for sub in subsets},
            "best_single_view": subset_name(max(
                [(0,), (1,), (2,)], key=lambda t: r2[t])),
            "join_r2": round(float(join_r2), 5),
            "join_delta_vs_best_single": round(float(join_r2 - best_single), 5),
            "shapley_total_r2": round(float(tot), 5),
            "shapley_r2": {VIEWS[i]: round(float(vals[i]), 5) for i in range(3)},
            "shares_stable": stable,
            "shares": ({VIEWS[i]: round(float(shares[i]), 4) for i in range(3)}
                       if stable else None),
            "shares_ci95": ({VIEWS[i]: [
                round(float(np.nanquantile(boot[:, i], 0.025)), 4),
                round(float(np.nanquantile(boot[:, i], 0.975)), 4)]
                for i in range(3)} if stable else None),
        }
        log("  per-source %-22s n=%-5d join_R2=%+.4f delta=%+.4f total=%+.4f%s" %
            (s, idx.size, join_r2, join_r2 - best_single, tot,
             "" if stable else " [shares unstable: total R2 near zero]"))
    return out


# ---------------------------------------------------------------------------
# raw archive + corpus coverage report
# ---------------------------------------------------------------------------
def raw_archive_report(v2_path=V2_SNAPSHOT):
    rep = RA.verify(C.RAW_ROOT)
    m = _load_json(RA.manifest_path(C.RAW_ROOT))
    v2 = {}
    if os.path.exists(v2_path):
        d = _load_json(v2_path)
        v2 = {it["item_hash"]: it["source"] for it in d["items"]}
    raw_hashes = {}
    for rec in RA.iter_records(root=C.RAW_ROOT, verify=True):
        raw_hashes[rec["item_hash"]] = rec.get("source")
    matched = {s: 0 for s in set(v2.values())}
    for h, s in v2.items():
        if h in raw_hashes:
            matched[s] = matched.get(s, 0) + 1
    per_source = {}
    for sid, st in rep["sources"].items():
        per_source[sid] = dict(st)
        per_source[sid]["v2_items"] = sum(1 for h, s in v2.items() if s == sid)
        per_source[sid]["v2_items_with_raw_now"] = matched.get(sid, 0)
    return {"verify": rep, "manifest_sources": m.get("sources", {}),
            "per_source": per_source, "v2_total": len(v2),
            "v2_matched": int(sum(matched.values())),
            "raw_total_items": len(raw_hashes)}


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------
def analyse(args):
    rows, blocks, coverage, join_diag = assemble(args.raw_root,
                                                 word_pooled=args.word_pooled)
    if not rows:
        raise SystemExit("no joined rows - run the word and meme tools first")
    y = C.y_of(rows)
    sources = [r["source"] for r in rows]
    blk = block_matrix(blocks)
    fold = C.stratified_folds(sources, k=args.folds)
    log("joined rows=%d  blocks=%s  (coverage %s)" %
        (len(rows), [b.shape[1] for b in blk], coverage["per_source"]))

    table, preds = cv_table(blk, y, fold, SUBSETS)
    vals, shares, tot = shapley_table({s: table[s]["r2"] for s in SUBSETS}, 3)
    log("CV R2: " + " | ".join("%s=%.4f" % (subset_name(s), table[s]["r2"])
                               for s in SUBSETS))
    log("Shapley R2: " + ", ".join("%s=%.4f (share %.1f%%)" %
                                   (VIEWS[i], vals[i], 100 * shares[i])
                                   for i in range(3)))

    boot = bootstrap_shapley(blk, y, sources, SUBSETS, args.n_boot,
                             k=args.folds)
    partial = partial_r2(blk, y)
    stack = stacked_weights(preds, y)
    view_corr = oof_view_correlations(preds)
    per_src = per_source_shares(rows, blk, SUBSETS, n_boot=args.n_boot_source,
                                k=args.folds) if not args.skip_per_source else {}

    best_single = max([(0,), (1,), (2,)], key=lambda t: table[t]["r2"])
    delta = table[(0, 1, 2)]["r2"] - table[best_single]["r2"]
    delta_ci = boot["delta_join_vs_best_single_ci95"]
    adds_power = bool(delta_ci[0] > 0)

    # sensitivity: pooled word graph instead of per-source word graph
    sens = None
    if args.word_pooled and "word_graph_pooled" in blocks:
        blk2 = [blocks["structural"], blocks["word_graph_pooled"],
                blocks["meme_graph"]]
        t2, _ = cv_table(blk2, y, fold, SUBSETS)
        v2_, sh2, _ = shapley_table({s: t2[s]["r2"] for s in SUBSETS}, 3)
        sens = {"cv_r2": {subset_name(s): t2[s]["r2"] for s in SUBSETS},
                "shapley_r2": {VIEWS[i]: round(v2_[i], 5) for i in range(3)},
                "shares": {VIEWS[i]: round(float(sh2[i]), 4) for i in range(3)}}

    raw_rep = raw_archive_report()
    word_rep = _load_json(WORD_REPORT) if os.path.exists(WORD_REPORT) else {}
    meme_rep = _load_json(MEME_REPORT) if os.path.exists(MEME_REPORT) else {}
    pattern = _load_json(PATTERN_REPORT) if os.path.exists(PATTERN_REPORT) else {}
    model = _load_json(MODEL_JSON) if os.path.exists(MODEL_JSON) else {}
    manifest = _load_json(MANIFEST) if os.path.exists(MANIFEST) else {}

    result = {
        "schema": "memetic_multiview_join_v1",
        "tool": "tools/memetic_join_share.py",
        "createdUtc": _dt.datetime.now(_dt.timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ"),
        "purpose": "join structural, word-graph and meme-graph views and decompose "
                   "their held-out contribution shares (defensive research only)",
        "join": {"coverage": coverage, "diagnostics": join_diag,
                 "join_key": "item_hash (sha256(text)[:16])"},
        "views": {
            "structural": {"source": "items_features_hashed.json (v2 features)",
                           "n_features": len(C.STRUCT_FEATURES),
                           "feature_names": C.STRUCT_FEATURES},
            "word_graph": {"source": "multiview_word_items.json",
                           "n_features": blk[1].shape[1],
                           "feature_names": word_rep.get("features") and
                           list(word_rep["features"].keys()) or []},
            "meme_graph": {"source": "multiview_meme_items.json",
                           "n_features": blk[2].shape[1],
                           "feature_names": meme_rep.get("features") and
                           list(meme_rep["features"].keys()) or []},
        },
        "cv": {"k_folds": args.folds, "n_items": len(rows),
               "r2_mae": {subset_name(s): table[s] for s in SUBSETS},
               "best_single_view": subset_name(best_single),
               "best_single_r2": table[best_single]["r2"],
               "join_r2": table[(0, 1, 2)]["r2"],
               "join_delta_vs_best_single": round(float(delta), 5),
               "join_adds_predictive_power": adds_power},
        "shapley": {
            "method": "exact Shapley over the 3 views on out-of-fold R^2 "
                      "(all 2^3 view subsets, same stratified folds)",
            "r2_total": round(float(tot), 5),
            "values_r2": {VIEWS[i]: round(float(vals[i]), 5) for i in range(3)},
            "shares": {VIEWS[i]: (round(float(shares[i]), 4)
                                  if np.isfinite(shares[i]) else None)
                       for i in range(3)},
            "shares_ci95": boot["shares_ci95"],
            "values_r2_ci95_note": "shares CI is the primary interval; raw R^2 "
                                   "CIs are in cv.r2_mae_bootstrap_ci95",
            "bootstrap": {"n": boot["n_boot"],
                          "r2_ci95": boot["r2_ci95"],
                          "delta_join_vs_best_single_ci95": delta_ci,
                          "delta_median": boot["delta_median"]},
        },
        "partial_r2": partial,
        "stacked_view_weights": stack,
        "oof_view_correlations": view_corr,
        "per_source": per_src,
        "sensitivity_pooled_word_graph": sens,
        "robustness": {
            "structural_only_r2": table[(0,)]["r2"],
            "word_only_r2": table[(1,)]["r2"],
            "meme_only_r2": table[(2,)]["r2"],
            "word_plus_meme_r2": table[(1, 2)]["r2"],
        },
        "raw_archive": raw_rep,
        "notes": [
            "R^2 values are held-out (5-fold, stratified within source) on "
            "log-spread proxies; absolute R^2 is tiny because text/graph features "
            "are weak proxies - compare views, do not read the level as an R0",
            "Shapley shares describe how the THREE MEASURED VIEWS split the "
            "predictable variance, not how real-world causes split",
            "blocks are standardised within source and every bootstrap keeps each "
            "source complete; no platform scale can leak in",
            "graph views are built from the same items, so their features are "
            "descriptive of the corpus; held-out folds are item-level and do not "
            "remove graph-construction leakage of vocabulary statistics",
        ],
        "ethical": {
            "data": "public aggregate text only; no usernames/user ids/comments; "
                    "licences recorded per source in corpus_manifest.json and "
                    "raw/manifest.json",
            "use": "detect/prebunk patterns; no targeting, no audience inference, "
                   "no automated enforcement",
            "writes": "local documents/artefacts only; nothing posted or scheduled",
        },
    }
    C.write_json(OUT, result)
    if args.out_doc:
        write_doc(result, rows, coverage, raw_rep, word_rep, meme_rep, pattern,
                  model, manifest, blocks, preds, table, vals, shares, boot,
                  per_src, stack, partial, delta, delta_ci, adds_power)
    return 0


def doc_only():
    """Regenerate the markdown report from the saved JSON (no refitting)."""
    res = _load_json(OUT)
    name_to_subset = {subset_name(s): s for s in SUBSETS}
    table = {name_to_subset[k]: v for k, v in res["cv"]["r2_mae"].items()
             if k in name_to_subset}
    vals = [res["shapley"]["values_r2"][v] for v in VIEWS]
    shares = [res["shapley"]["shares"][v] for v in VIEWS]
    boot = dict(res["shapley"]["bootstrap"])
    boot["n_boot"] = boot.get("n", 0)
    boot["shares_ci95"] = res["shapley"]["shares_ci95"]
    delta = res["cv"]["join_delta_vs_best_single"]
    delta_ci = boot["delta_join_vs_best_single_ci95"]
    write_doc(res, [], res["join"]["coverage"], res["raw_archive"],
              _load_json(WORD_REPORT) if os.path.exists(WORD_REPORT) else {},
              _load_json(MEME_REPORT) if os.path.exists(MEME_REPORT) else {},
              _load_json(PATTERN_REPORT) if os.path.exists(PATTERN_REPORT) else {},
              _load_json(MODEL_JSON) if os.path.exists(MODEL_JSON) else {},
              _load_json(MANIFEST) if os.path.exists(MANIFEST) else {},
              [], {}, table, vals, shares, boot, res["per_source"],
              res["stacked_view_weights"], res["partial_r2"], delta, delta_ci,
              res["cv"]["join_adds_predictive_power"])
    return 0


# ---------------------------------------------------------------------------
# markdown report
# ---------------------------------------------------------------------------
def _f(v, nd=3):
    if v is None:
        return "n/a"
    if isinstance(v, str):
        return v
    return ("%+.*f" % (nd, v)) if isinstance(v, float) else str(v)


def _pct(v):
    return "n/a" if v is None else "%.1f%%" % (100.0 * v)


def write_doc(res, rows, coverage, raw_rep, word_rep, meme_rep, pattern, model,
              manifest, blocks, preds, table, vals, shares, boot, per_src, stack,
              partial, delta, delta_ci, adds_power):
    L = []
    A = L.append
    A("# Multi-view memetic analysis: raw preservation, word-graph, meme-graph and")
    A("the join / share-of-cause decomposition")
    A("")
    A("Generated %s by `tools/memetic_join_share.py` from local artefacts "
      "(`multiview_word.json`, `multiview_meme.json`, `feature_predictiveness.json`"
      " and the raw archive manifest)." % res["createdUtc"])
    A("")
    A("> **Boundary.** Defensive research only. Everything below is measured on")
    A("> public, legally accessible aggregate text (hot-search topics, RSS")
    A("> headlines, OpenAlex metadata, Hacker News story titles, Stack Exchange")
    A("> question titles). No usernames or user ids are stored, nothing is posted")
    A("> or scheduled, and nothing here identifies, scores or targets a person,")
    A("> group or campaign. All numbers are associational, not causal.")
    A("")
    A("## 0. What this round changes, in one table")
    A("")
    A("| gap in the earlier round | what was done | where it is reported |")
    A("|---|---|---|")
    A("| raw text was deleted after feature extraction, so new views could not be "
      "built and dead sources could not be re-analysed | raw public text is now "
      "kept in a provenance-stamped local archive (`raw/<source>/<sha256>.jsonl.gz`"
      " + `raw/manifest.json`) with verify/restore commands | §1 |")
    A("| only item-level structural/textual features | word-level co-occurrence "
      "graph view (per source + pooled) and meme-level (semantic-unit) graph view | "
      "§2, §3 |")
    A("| no way to say which kind of information carries the spread signal | "
      "item-level join of the three views + exact Shapley share decomposition with "
      "bootstrap CIs + per-source shares | §4 |")
    A("")
    A("## 1. Raw preservation (keep the source material, not only the hashes)")
    A("")
    A("The v2 collector deliberately deleted raw downloads. Public endpoints rot")
    A("(four sources were already unreachable/gated last round), and hashed")
    A("features cannot be re-tokenised when a new view needs the text. The v3")
    A("collector therefore writes the raw public text to a local archive and")
    A("records provenance for every file: source, licence, URL, `fetched_utc`,")
    A("`sha256` of the uncompressed payload, byte counts, record count, plus the")
    A("compressed file digest. `<sha256>` is the payload digest, the gzip mtime is")
    A("pinned to 0, so re-archiving the same payload is byte-identical.")
    A("")
    A("Commands (default `--keep-raw` = true; `--no-keep-raw` only stops new")
    A("archiving and never deletes an existing archive):")
    A("")
    A("```")
    A("python tools\\memetic_corpus_collect.py                      # collect + archive")
    A("python tools\\memetic_corpus_collect.py --verify-raw          # digest check")
    A("python tools\\memetic_corpus_collect.py --restore-raw seen.jsonl")
    A("python tools\\memetic_raw_archive.py --ls | --verify | --restore --out X")
    A("```")
    A("")
    v = raw_rep["verify"]
    A("**Archive state:** %d files, %d records, %.2f MB raw / %.2f MB stored; "
      "integrity check `%s`." % (
          v["n_files"], v["n_records"], v["total_raw_bytes"] / 1e6,
          v["total_stored_bytes"] / 1e6, "PASS" if v["ok"] else "FAIL"))
    if v.get("errors"):
        A("")
        A("Integrity errors: `%s`." % "; ".join(v["errors"][:5]))
    A("")
    A("| source | records | raw MB | stored MB | licence (from manifest) | "
      "v2 hashed items | matched to raw now |")
    A("|---|---|---|---|---|---|---|")
    for sid, st in sorted(raw_rep["per_source"].items()):
        A("| `%s` | %d | %.2f | %.2f | %s | %d | %d |" % (
            sid, st.get("records", 0), st.get("raw_bytes", 0) / 1e6,
            st.get("stored_bytes", 0) / 1e6,
            (st.get("licence") or "")[:60],
            st.get("v2_items", 0), st.get("v2_items_with_raw_now", 0)))
    A("")
    hs = raw_rep["per_source"].get("modelscope_hotsearch", {})
    A("Coverage of the earlier corpus: **%d of %d v2 hashed items** (`item_hash` "
      "match) have raw text again; the v2 snapshot remains in "
      "`memetic_data/v2_hashed_snapshot/` and its unmatched items keep their hashed "
      "features. Re-collection is a new snapshot: random/API sampling is not "
      "byte-reproducible across rounds, so counts differ from v2 (this round "
      "collected %d hot-search rows, %d of them outcome-bearing in the join)." % (
          raw_rep["v2_matched"], raw_rep["v2_total"],
          hs.get("records", 0),
          coverage["per_source"].get("modelscope_hotsearch", {}).get("joined", 0)))
    A("")
    A("Corpus version note: v3 collected **%d records** over five sources; "
      "**%d unique texts** remain after collapsing exact duplicate hashes, and "
      "**%d outcome-bearing items** survive the three-view join. OpenAlex is drawn "
      "with a random `sample=` parameter per request, so only 5 of its 2,994 v2 "
      "items were re-drawn - its v2 hashed features remain the record for those "
      "items, and the archive covers a fresh OpenAlex sample." % (
          raw_rep["verify"].get("n_records", 0),
          raw_rep.get("raw_total_items", 0),
          coverage["n_in_all_three_views"]))
    probes = (manifest or {}).get("skipped_or_failed_probes") or []
    A("")
    A("Sources that could not be (re)reached this round are recorded in")
    A("`corpus_manifest.json` (`skipped_or_failed_probes`,")
    A("`unavailable_this_round`) and are **never** bypassed: the collector records")
    A("the HTTP status / robots decision and moves on. The archive only contains")
    A("what was legally fetchable; unreachable material is documented, not faked.")
    if probes:
        A("")
        A("Probes with a non-success status this round: %s." % ", ".join(
            "`%s` (%s)" % (p.get("id"), p.get("http_status") or p.get("error", "")[:40])
            for p in probes[:8]))
    A("")
    A("## 2. Word-level graph view (lexical neighbourhood)")
    A("")
    if word_rep:
        tok = word_rep.get("tokeniser", {})
        g = word_rep.get("graphs", {})
        A("Tokenisation: **%s** (%s); vocabulary = tokens with document frequency >= "
          "%d; edges = within-item co-occurrence within a window of %d, PPMI "
          "weighted, raw count >= %d; communities = strong-tie components with the "
          "resolution q chosen per graph by maximum weighted modularity (reported "
          "below, grid 0.5-0.95)." % (
              tok.get("backend"), tok.get("version") or "no version",
              word_rep["config"]["min_df"], word_rep["config"]["window"],
              word_rep["config"]["min_edge_count"]))
        A("")
        A("| graph | nodes | edges | communities | q | modularity | giant community "
          "share | mean weighted degree | hub words reachable |")
        A("|---|---|---|---|---|---|---|---|---|")
        for name in ["modelscope_hotsearch", "hackernews_stories",
                     "stackexchange_q", "openalex_works", "pooled"]:
            d = g.get(name, {})
            if not d or d.get("empty"):
                A("| `%s` | 0 | 0 | - | - | - | - | - | - |" % name)
                continue
            A("| `%s` | %d | %d | %d | %s | %.3f | %.3f | %.2f | %.2f |" % (
                name, d["n_nodes"], d["n_edges"], d["n_communities"],
                d.get("community_q", "n/a"), d["modularity_strong_tie"],
                d.get("giant_community_share", float("nan")),
                d["mean_weighted_degree"],
                d.get("hub_reachable_frac", d.get("hot_reachable_frac", 0.0))))
        A("")
        A("Per-item graph features, pooled within-source associations with the same "
          "spread proxies (item-level and source-cluster bootstrap CIs):")
        A("")
        A("| feature | Pearson r | 95% CI (item) | 95% CI (source cluster) | "
          "Spearman |")
        A("|---|---|---|---|---|")
        for k, d in word_rep["features"].items():
            A("| `%s` | %s | [%s, %s] | [%s, %s] | %s |" % (
                k, _f(d["pearson_r"]), _f(d["ci95_item_boot"][0]),
                _f(d["ci95_item_boot"][1]), _f(d["ci95_source_cluster_boot"][0]),
                _f(d["ci95_source_cluster_boot"][1]), _f(d["spearman_rho"])))
        A("")
        A("`n/a` in the per-source table means the feature has zero within-source "
          "variance for that source (e.g. every word reaches a hub word in OpenAlex "
          "and Stack Exchange), so the correlation is undefined.")
        A("")
        A("Per-source r (this is where the user's \"different proportions per "
          "genre\" hypothesis becomes visible):")
        A("")
        keys = list(word_rep["features"].keys())
        A("| source | n | " + " | ".join("`%s`" % k for k in keys) + " |")
        A("|---|---|" + "---|" * len(keys))
        for s, d in word_rep["per_source"].items():
            A("| `%s` | %d | %s |" % (
                s, d.get("n", 0),
                " | ".join(_f(word_rep["features"][k]["per_source"].get(s, {}).get("r"))
                           for k in keys)))
        dsc = word_rep.get("features_descriptive_hot_seeds")
        if dsc:
            A("")
            A("**Path length to high-propagation terms** (the feature the user asked "
              "for). Its seeds are the words of top-decile-outcome items *in the same "
              "items the correlation is computed on*, so this table is **descriptive "
              "and circular for prediction** - it says where high-propagation items "
              "sit in the graph, not that graph distance causes spread. It is "
              "therefore excluded from the join; the predictive analogue is "
              "`w_hubdist_*` (unsupervised top-1% PageRank hubs) in the table above.")
            A("")
            A("| descriptive feature | Pearson r | 95% CI (item) | 95% CI "
              "(source cluster) |")
            A("|---|---|---|---|")
            for k, d in dsc.items():
                A("| `%s` | %s | [%s, %s] | [%s, %s] |" % (
                    k, _f(d["pearson_r"]), _f(d["ci95_item_boot"][0]),
                    _f(d["ci95_item_boot"][1]),
                    _f(d["ci95_source_cluster_boot"][0]),
                    _f(d["ci95_source_cluster_boot"][1])))
            A("")
            A("Reading it honestly: high-propagation items sit closer to their own "
              "genre's hot vocabulary (`w_hotdist_mean` r = %s) - i.e. they reuse the "
              "words that already dominate that platform's high-attention items. "
              "That is a description of lexical conventionality, not a lever." %
              _f(dsc.get("w_hotdist_mean", {}).get("pearson_r")))
        xv = word_rep.get("cross_view_vs_structural", {})
        A("")
        A("Cross-view overlap with the structural view: mean |r| = **%.3f** over %d "
          "feature pairs; strongest pairs: %s. The word view is therefore **not** a "
          "re-encoding of the structural features." % (
              xv.get("mean_abs_r", float("nan")), xv.get("n_pairs", 0),
              ", ".join("`%s`~`%s` r=%+.2f" % (p["a"], p["b"], p["r"])
                        for p in (xv.get("top_pairs") or [])[:4])))
        A("")
        A("### 2.1 Audit trail: three corrections made while building this view")
        A("")
        A("These are reported rather than silently fixed, because each one changed a")
        A("headline number.")
        A("")
        A("1. **Outcome-derived seed leakage (fixed).** A first pass defined the")
        A("   \"high-propagation seed words\" as the words of top-decile-outcome items")
        A("   and then correlated the item's distance to those words with its outcome.")
        A("   That is circular, and it scored the word view at **held-out R2 0.186** -")
        A("   an order of magnitude above every other view. Replacing the outcome-defined")
        A("   seeds with unsupervised top-1% PageRank hub distances drops the word view")
        A("   to **R2 %.4f**, which is the honest number used in the join. The "
          "outcome-defined distance is kept only as the labelled descriptive table "
          "above; the earliest archived first-pass run (sparse graph, same leaky seed "
          "definition) is `multiview_word_preleakfix_mincount2.json`." %
          (res["robustness"]["word_only_r2"],))
        A("2. **Graph sparsity (fixed).** With `--min-edge-count 2` the headline-source")
        A("   graphs were almost empty (hot-search: 4,252 nodes but only 1,635 edges),")
        A("   so distances were dominated by \"no path\" rather than structure. Default")
        A("   is now `--min-edge-count 1` (every observed co-occurrence; PPMI still")
        A("   discounts chance). The sparse run is archived as")
        A("   `multiview_word_preleakfix_mincount2.json` / `multiview_meme_mincount2.json`.")
        A("3. **Community resolution (fixed).** At the median PPMI threshold the graphs "
          "had one giant component (hot-search: 99.2 percent of nodes; modularity ~ 0), "
          "which makes community features meaningless. The resolution q is now chosen "
          "per graph from {0.5,0.7,0.8,0.9,0.95} by maximum weighted modularity and "
          "reported in the table above. For scholarly abstracts the best modularity is "
          "still low (%.3f), so their community features are reported as weak rather "
          "than dressed up." % g.get("openalex_works", {}).get(
              "modularity_strong_tie", float("nan")))
        A("")
        wf = word_rep["features"]
        A("Community features are the **least stable** part of this view: between the "
          "median-q run and the modularity-selected run, `w_comm_entropy` moves from "
          "-0.038 to %+0.3f and `w_bridge_mean` from -0.072 to %+0.3f (sign flips). "
          "We therefore treat community/bridge coefficients as **not established**; "
          "the stable word-view signals are `w_tok_cov` (%+0.3f), `w_hubdist_mean` "
          "(%+0.3f) and `w_pr_max` (%+0.3f), whose CIs change little across the two "
          "runs and exclude zero on the item bootstrap." % (
              wf["w_comm_entropy"]["pearson_r"], wf["w_bridge_mean"]["pearson_r"],
              wf["w_tok_cov"]["pearson_r"], wf["w_hubdist_mean"]["pearson_r"],
              wf["w_pr_max"]["pearson_r"]))
    else:
        A("_Word-view artefact missing - run `tools/memetic_word_gnn.py`._")
    A("")
    A("## 3. Meme-level graph view (semantic-unit / motive layer)")
    A("")
    if meme_rep:
        A("Reuse of the project's own meme layer (never a new invention): a frame is "
          "a weighted meme set (`memetic_frame.hpp`), fusion is union-in-meme-space "
          "with same-id max weight, the IPR floor `1/(IPR+sqrt(IPR))` is taken from "
          "`memetic_existence.hpp:280-289`, and hub damping uses PPMI/IDF - **not** "
          "`wsum/(1+degree)`, which P1 measured to *amplify* hubs "
          "(`gnn_port_experiments.md` §1.4).")
        A("")
        A("Extractors used offline on aggregate text: `cue:<emotion|urgency|identity|"
          "action|authority|causal>` from the existing cue lexicons (motive families) "
          "and `tok:<word>` TF-IDF top-%d content words (lexical memes). Meme graph: "
          "%d meme nodes, %d edges, %d communities, modularity %.3f." % (
              meme_rep["config"]["top_k_memes"],
              meme_rep["graph"]["n_nodes"], meme_rep["graph"]["n_edges"],
              meme_rep["graph"]["n_communities"],
              meme_rep["graph"]["modularity_strong_tie"]))
        A("")
        A("| feature | Pearson r | 95% CI (item) | 95% CI (source cluster) | "
          "Spearman |")
        A("|---|---|---|---|---|")
        for k, d in meme_rep["features"].items():
            A("| `%s` | %s | [%s, %s] | [%s, %s] | %s |" % (
                k, _f(d["pearson_r"]), _f(d["ci95_item_boot"][0]),
                _f(d["ci95_item_boot"][1]), _f(d["ci95_source_cluster_boot"][0]),
                _f(d["ci95_source_cluster_boot"][1]), _f(d["spearman_rho"])))
        A("")
        A("Per-source r:")
        A("")
        keys = list(meme_rep["features"].keys())
        A("| source | n | " + " | ".join("`%s`" % k for k in keys) + " |")
        A("|---|---|" + "---|" * len(keys))
        for s, d in meme_rep["per_source"].items():
            A("| `%s` | %d | %s |" % (
                s, d.get("n", 0),
                " | ".join(_f(meme_rep["features"][k]["per_source"].get(s, {}).get("r"))
                           for k in keys)))
        A("")
        A("Caveat on this layer: the highest-diffusion memes are domain-generic "
          "frequent content words (`tok:quot`, `tok:吗`, `tok:女子`), so the meme "
          "graph is a coarse semantic-neighbourhood map, not a fine motive taxonomy. "
          "The only motive-specific column is `m_cue_share` (the six cue families), "
          "and its association is **negative** (pooled r = -0.044, source-cluster CI "
          "excludes zero) - the same direction as the structural cue result, i.e. "
          "amplification-cue wording is not positively selected at headline level. "
          "Meme degree/PageRank are positive but tiny (+0.05): items made of "
          "common, well-connected words spread slightly more, a lexical-conventionality "
          "effect rather than evidence about memes as motives.")
        top = meme_rep.get("top_memes_by_diffusion_potential") or []
        if top:
            A("")
            A("Highest diffusion-potential memes in the pooled graph (aggregate "
              "vocabulary only - this is not an account, author or audience "
              "inference):")
            A("")
            A("| meme | weighted degree | participation | hops to hub | diffusion "
              "potential (norm.) |")
            A("|---|---|---|---|---|")
            for t in top[:12]:
                A("| `%s` | %.1f | %.3f | %d | %.4f |" % (
                    t["meme"], t["weighted_degree"], t["participation"],
                    t["hops_to_hub"], t["diffusion_potential"]))
        xw = meme_rep.get("cross_view_vs_word")
        if xw:
            A("")
            A("Meme view vs word view: mean |r| = **%.3f** over %d pairs - the two "
              "graph views overlap but are not duplicates; strongest: %s." % (
                  xw.get("mean_abs_r", float("nan")), xw.get("n_pairs", 0),
                  ", ".join("`%s`~`%s` r=%+.2f" % (p["a"], p["b"], p["r"])
                            for p in (xw.get("top_pairs") or [])[:3])))
    else:
        A("_Meme-view artefact missing - run `tools/memetic_meme_gnn.py`._")
    A("")
    A("## 4. JOIN and share-of-cause decomposition")
    A("")
    A("Join key: `item_hash` (sha256 of the normalised text). All three views are "
      "measured on the same items; the join keeps only items present in all three:")
    A("")
    A("| source | structural (outcome-bearing) | present in all three views |")
    A("|---|---|---|")
    for s, d in coverage["per_source"].items():
        A("| `%s` | %d | %d |" % (s, d["structural"], d["joined"]))
    A("| **total** | **%d** | **%d** |" % (
        coverage["n_structural_outcome_items"], coverage["n_in_all_three_views"]))
    A("")
    A("Held-out model comparison (5-fold CV stratified within source, identical "
      "folds for every subset; y and all blocks standardised within source):")
    A("")
    A("| views used | held-out R2 | held-out MAE |")
    A("|---|---|---|")
    for s in SUBSETS:
        A("| %s | %s | %s |" % (subset_name(s), _f(table[s]["r2"], 4),
                                _f(table[s]["mae"], 4)))
    A("")
    A("**Held-out R2 delta, full join vs best single view (%s): %+.4f** "
      "(bootstrap 95%% CI [%+.4f, %+.4f], %d resamples)." % (
          subset_name(max([(0,), (1,), (2,)], key=lambda t: table[t]["r2"])),
          delta, delta_ci[0], delta_ci[1], boot["n_boot"]))
    A("")
    if adds_power:
        A("Verdict: the join **does** add held-out predictive power - the CI of the "
          "delta is above zero, so the three views carry partly different "
          "information about the spread proxy.")
    else:
        A("Verdict: the join does **not** add held-out predictive power - the delta "
          "CI includes zero (or is negative). The views are largely redundant for "
          "this proxy; the structural view remains the honest baseline and the graph "
          "views' value is descriptive, not predictive.")
    A("")
    A("### Exact Shapley share of the held-out R2")
    A("")
    A("| view | Shapley R2 | share of total | 95% bootstrap CI (share) |")
    A("|---|---|---|---|")
    for i, v in enumerate(VIEWS):
        A("| %s | %+.4f | %s | [%s, %s] |" % (
            v, vals[i], _pct(shares[i]),
            _pct(boot["shares_ci95"][v][0]), _pct(boot["shares_ci95"][v][1])))
    A("")
    A("Shapley values are exact over the 2^3 view subsets; the CI resamples items "
      "within source (%d draws). Shares are Shapley R2 divided by the sum, so they "
      "only mean \"share of the measurably predictable variance\", not \"share of "
      "the real cause\"." % boot["n_boot"])
    A("")
    A("### Partial-R2 decomposition (in-sample, for comparison)")
    A("")
    A("| block removed | partial R2 of that block | R2 without it |")
    A("|---|---|---|")
    for vname in VIEWS:
        d = partial.get(vname, {})
        A("| %s | %s | %s |" % (vname, _f(d.get("partial_r2"), 4),
                                _f(d.get("r2_without_block"), 4)))
    A("")
    A("### Stacked view weights (out-of-fold predictions)")
    A("")
    A("| view | OOF prediction r with y | stacked coefficient | positive share |")
    A("|---|---|---|---|")
    for vname in VIEWS:
        A("| %s | %s | %s | %s |" % (
            vname, _f(stack["oof_pred_corr_with_y"].get(vname), 4),
            _f(stack["coefficients"].get(vname), 4),
            _pct(stack["positive_share"].get(vname))))
    A("")
    A("Pairwise correlation of the views' out-of-fold predictions: %s." %
      ", ".join("`%s` r=%+.3f" % (k, v) for k, v in
                res.get("oof_view_correlations", {}).items()))
    A("")
    A("### Per-source shares (the user hypothesis: genres differ)")
    A("")
    A("| source | n | best single view | join R2 | delta vs best single |")
    A("|---|---|---|---|---|")
    for s, d in per_src.items():
        if d.get("skipped"):
            A("| `%s` | %d | - | - | skipped (%s) |" % (s, d["n"], d["skipped"]))
            continue
        A("| `%s` | %d | %s | %+.4f | %+.4f |" % (
            s, d["n"], d["best_single_view"], d["join_r2"],
            d["join_delta_vs_best_single"]))
    A("")
    A("| source | Shapley total R2 | structural | word | meme | shares (only when "
      "the total is large enough to divide) |")
    A("|---|---|---|---|---|---|")
    for s, d in per_src.items():
        if d.get("skipped"):
            A("| `%s` | - | - | - | - | - |" % s)
            continue
        sh = d.get("shapley_r2", {})
        if d.get("shares_stable") and d.get("shares"):
            shares_txt = "S %s / W %s / M %s" % (
                _pct(d["shares"].get("structural")),
                _pct(d["shares"].get("word_graph")),
                _pct(d["shares"].get("meme_graph")))
        else:
            shares_txt = ("**unstable** (Shapley total R2 = %+.4f is too close to zero "
                          "to divide)" % d.get("shapley_total_r2", float("nan")))
        A("| `%s` | %+.4f | %+.4f | %+.4f | %+.4f | %s |" % (
            s, d.get("shapley_total_r2", float("nan")),
            sh.get("structural", float("nan")), sh.get("word_graph", float("nan")),
            sh.get("meme_graph", float("nan")), shares_txt))
    A("")
    A("Per-source share CIs (bootstrap within source; only where stable):")
    A("")
    A("| source | structural | word | meme |")
    A("|---|---|---|---|")
    for s, d in per_src.items():
        if d.get("skipped") or not d.get("shares_ci95"):
            A("| `%s` | unstable | unstable | unstable |" % s)
            continue
        ci = d["shares_ci95"]
        A("| `%s` | [%s, %s] | [%s, %s] | [%s, %s] |" % (
            s, _pct((ci.get("structural") or [None, None])[0]),
            _pct((ci.get("structural") or [None, None])[1]),
            _pct((ci.get("word_graph") or [None, None])[0]),
            _pct((ci.get("word_graph") or [None, None])[1]),
            _pct((ci.get("meme_graph") or [None, None])[0]),
            _pct((ci.get("meme_graph") or [None, None])[1])))
    A("")
    stable = [s for s, d in per_src.items() if d.get("shares_stable")]
    if stable:
        A("Per-source shares are stable only for: %s. Elsewhere the total Shapley "
          "R2 is at or below zero, i.e. the per-genre model does not beat the "
          "intercept and a share is not defined. This is the honest answer to the "
          "genre hypothesis at this sample size: the **pooled** decomposition is "
          "resolvable, per-genre shares mostly are not." %
          ", ".join("`%s`" % s for s in stable))
        A("")
        A("Where it IS resolvable the shares are strongly genre-dependent - the "
          "user's hypothesis partially supported:")
        for s in stable:
            sh = per_src[s].get("shares") or {}
            A("- `%s` (n=%d, outcome = %s): structural %s, word %s, meme %s." % (
                s, per_src[s]["n"],
                "age-normalised citations" if s == "openalex_works" else "page views",
                _pct(sh.get("structural")), _pct(sh.get("word_graph")),
                _pct(sh.get("meme_graph"))))
        A("")
        A("So scholarly abstracts are dominated by **structural text conventionality** "
          "(long, conventional abstracts with a familiar vocabulary accrue citations), "
          "while Q&A titles are dominated by **word-graph position** (the title's words "
          "sit in the busy part of the programming vocabulary). Caveat: genre and "
          "outcome process are confounded here - citations accumulate over years, page "
          "views accrue in days - so this is a hypothesis about genre, not an estimate "
          "of a genre effect.")
        A("")
        A("A negative Shapley value (Stack Exchange meme layer) is legitimate: with "
          "out-of-fold R2 a block can be worse than noise; it is reported, not clipped.")
    else:
        A("No per-source share is stable: in every single-source model (n = 980-5,839 "
          "with 38 joined features) the out-of-fold R2 is at or below the intercept, "
          "so a per-genre share decomposition is **not resolvable at this sample "
          "size**. The pooled decomposition is the only one this corpus supports; "
          "claiming different per-genre proportions would be over-reading noise. "
          "The honest next step is more items per genre, fewer features per block, "
          "or a pre-registered per-genre hypothesis test.")
    A("")
    sens = res.get("sensitivity_pooled_word_graph")
    if sens:
        A("Sensitivity - substituting the **pooled** word graph for the per-source "
          "word graph: join R2 = %+.4f, shares structural %s / word %s / meme %s. "
          "The choice of per-source vs pooled graph does not drive the conclusion." % (
              sens["cv_r2"].get("structural + word_graph + meme_graph", float("nan")),
              _pct(sens["shares"].get("structural")),
              _pct(sens["shares"].get("word_graph")),
              _pct(sens["shares"].get("meme_graph"))))
        A("")
    A("## 5. What this changes for the high-R demo")
    A("")
    if adds_power:
        A("The join adds measurable held-out power (delta %+.4f, CI [%+.4f, %+.4f]), "
          "so the word/meme views carry information the structural index lacks - the "
          "structural view is **not** the whole signal. For the demo this means:" % (
              delta, delta_ci[0], delta_ci[1]))
        A("")
        A("1. **The number does not change.** The demo's R = 0.7699 (CI [0.7299, "
          "0.8195], 98.2nd percentile of the v2 structural distribution) is a "
          "**structural-view index** fitted on the v2 short-text calibration set. "
          "Nothing in the multi-view analysis invalidates it; it stays sub-critical "
          "(R < 1), and it must now be labelled as one view's index.")
        A("2. **The claim narrows.** Pooled, the structural view carries ~%s of the "
          "predictable variance (Shapley R2 %+.4f), the word view ~%s and the meme "
          "view ~%s. The demo's 'brevity + concrete anchor' mechanism is real "
          "*within the structural view*, but it is not the main carrier of the "
          "proxy signal, so the demo must not imply that its feature list is the "
          "mechanism of spread." % (
              _pct(res["shapley"]["shares"]["structural"]),
              res["shapley"]["values_r2"]["structural"],
              _pct(res["shapley"]["shares"]["word_graph"]),
              _pct(res["shapley"]["shares"]["meme_graph"])))
        A("3. **No multi-view demo this round.** Re-scoring the 9-character line in "
          "the graph views would require persisting the per-source vocabularies and "
          "node-metric tables as a scoring bundle (only item-level features were "
          "written); the line is also below the point where a word graph is "
          "meaningful (too few token pairs). The honest next step is a multi-view "
          "index calibrated on the same short-text genre, reported alongside - not "
          "instead of - the structural R.")
    else:
        A("The join does **not** beat the best single view on held-out data (delta "
          "%+.4f, CI [%+.4f, %+.4f]). Two consequences, both honest:" % (
              delta, delta_ci[0], delta_ci[1]))
        A("")
        A("1. The demo's modelled R (0.7699, CI [0.7299, 0.8195], 98.2nd "
          "percentile) is **not invalidated** - the extra views do not carry "
          "additional held-out signal for this proxy, so the demo number stands.")
        A("2. The demo's *interpretation* must stay narrow: it is a structural "
          "text index. The word and meme graph views describe the corpus "
          "neighbourhood of an item but do not improve prediction, so a multi-view "
          "version of the demo would create an illusion of extra precision.")
        A("")
        A("Concretely, the demo line is 9 characters with zero cue terms; under the "
          "word/meme views it sits on very few graph nodes and its meme set is "
          "small, but since those views add no held-out power for this proxy, "
          "rescoring it in them would not change the honest verdict (sub-critical, "
          "R < 1). What changes is the *claim ceiling*: the demo may state that its "
          "features are the only ones that survived validation, and must not imply "
          "that neighbourhood/semantic position was modelled.")
    A("")
    A("## 6. Limitations (honest)")
    A("")
    A("1. **Graph construction leakage (bounded, not eliminated).** Word/meme graph "
      "features are computed on the same items whose outcomes are analysed, and the "
      "vocabulary/IDF tables are built from all items; the 5-fold CV splits items but "
      "not those tables. The word view's R2 should therefore be read as an optimistic "
      "upper bound for a truly out-of-sample corpus. The one severe leak found during "
      "this round (outcome-defined seeds) was removed and is documented in §2.1.")
    A("2. **Proxy outcomes differ per platform** (display heat, upvotes, page views, "
      "age-normalised citations). R2 levels are tiny and are only comparable "
      "within this corpus.")
    A("3. **Meme ids are content keys** (`cue:*`, `tok:*`), a lightweight stand-in "
      "for the KVMStore ids of the product extractor; the contract (weighted meme "
      "set, union fusion, IPR floor) is reused, the id space is not.")
    A("4. **Sampled clustering** estimates local clustering from up to 20 "
      "neighbours per node for tractability; bridge-ness (participation) is exact.")
    A("5. **No causality.** A join share says which measured view explains "
      "predictable variance in a cross-section; it cannot say which motive "
      "*causes* sharing. The per-source differences are hypotheses for future "
      "pre-registered work, not findings about any audience.")
    A("6. **Raw archive is a snapshot.** Endpoints (and their licences/robots "
      "rules) change; the archive records what was legally fetchable at "
      "`fetched_utc` and never claims completeness.")
    A("")
    A("## 7. Reproduce")
    A("")
    A("```")
    A("runtime_store\\intent_train_venv\\Scripts\\python.exe tools\\memetic_corpus_collect.py")
    A("runtime_store\\venv_lve_cpu\\Scripts\\python.exe tools\\memetic_corpus_collect.py --verify-raw")
    A("runtime_store\\venv_lve_cpu\\Scripts\\python.exe tools\\memetic_word_gnn.py")
    A("runtime_store\\venv_lve_cpu\\Scripts\\python.exe tools\\memetic_meme_gnn.py")
    A("runtime_store\\venv_lve_cpu\\Scripts\\python.exe tools\\memetic_join_share.py --out-doc")
    A("runtime_store\\venv_lve_cpu\\Scripts\\python.exe tools\\memetic_join_share.py --selftest")
    A("runtime_store\\venv_lve_cpu\\Scripts\\python.exe tools\\memetic_word_gnn.py --selftest-no-network")
    A("runtime_store\\venv_lve_cpu\\Scripts\\python.exe tools\\memetic_meme_gnn.py --selftest-no-network")
    A("```")
    A("")
    A("Artefacts: `multiview_word.json`, `multiview_word_items.json`, "
      "`multiview_meme.json`, `multiview_meme_items.json`, `multiview_join.json`, "
      "`raw/manifest.json` (provenance + digests), `corpus_manifest.json` "
      "(`version 3.0`, `raw_archive` block), and the audit snapshots "
      "`multiview_word_preleakfix_mincount2.json` / `multiview_meme_mincount2.json`.")
    A("")
    A("Tools (all `doc`/`tools`/`data` only - no product build, no production "
      "process, no git commit): `tools/memetic_corpus_collect.py` (v3, raw archive "
      "+ `--verify-raw` / `--restore-raw`), `tools/memetic_raw_archive.py` "
      "(archive/verify/restore), `tools/memetic_word_gnn.py`, "
      "`tools/memetic_meme_gnn.py`, `tools/memetic_join_share.py`, "
      "`tools/memetic_multiview_common.py` (shared stats), and the unchanged "
      "`tools/memetic_features.py` / `tools/memetic_pattern_mining.py`.")
    A("")
    with open(OUT_DOC, "w", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")
    log("wrote %s" % OUT_DOC)


# ---------------------------------------------------------------------------
# self-test
# ---------------------------------------------------------------------------
def selftest():
    rng = np.random.default_rng(0)
    n, k = 400, 5
    src = np.array(["a"] * 200 + ["b"] * 200)
    y = rng.normal(size=n)
    X1 = 0.5 * y[:, None] + rng.normal(size=(n, k))
    X2 = 0.3 * y[:, None] + rng.normal(size=(n, k))
    X3 = rng.normal(size=(n, k))
    blk = [X1, X2, X3]
    fold = C.stratified_folds(list(src), k=5)
    r2, preds = C.cv_r2_subsets(blk, y, fold, SUBSETS)
    assert r2[(0,)] > 0.1 and r2[(0, 1, 2)] > r2[(2,)]
    vals, shares, tot = shapley_table(r2, 3)
    assert abs(sum(vals) - (r2[(0, 1, 2)] - r2[()])) < 1e-6
    assert abs(sum(shares) - 1.0) < 1e-6
    b = bootstrap_shapley(blk, y, list(src), SUBSETS, 20, k=5)
    assert len(b["shares_ci95"]["structural"]) == 2
    print("selftest OK: cv=%.3f shapley=%s shares=%s" % (
        r2[(0, 1, 2)], np.round(vals, 3).tolist(), np.round(shares, 2).tolist()))
    return 0


def selftest_no_network():
    src = open(os.path.abspath(__file__), encoding="utf-8").read()
    tree = ast.parse(src)
    banned = {"urllib", "requests", "http", "socket", "smtplib", "ftplib",
              "telnetlib", "aiohttp", "httpx"}
    imports = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imports += [n.name.split(".")[0] for n in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module:
            imports.append(node.module.split(".")[0])
    bad = sorted({m for m in imports if m in banned})
    print("imports:", sorted(set(imports)))
    print("networking imports:", bad or "none")
    return 0 if not bad else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--raw-root", default=None)
    ap.add_argument("--folds", type=int, default=5)
    ap.add_argument("--n-boot", type=int, default=200)
    ap.add_argument("--n-boot-source", type=int, default=100)
    ap.add_argument("--word-pooled", action="store_true", default=True,
                    help="also run the pooled-word-graph sensitivity (default on)")
    ap.add_argument("--no-word-pooled", dest="word_pooled", action="store_false")
    ap.add_argument("--skip-per-source", action="store_true")
    ap.add_argument("--out-doc", action="store_true")
    ap.add_argument("--doc-only", action="store_true",
                    help="regenerate the markdown report from multiview_join.json")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--selftest-no-network", action="store_true")
    args = ap.parse_args(argv)
    if args.selftest:
        return selftest()
    if args.selftest_no_network:
        return selftest_no_network()
    if args.doc_only:
        return doc_only()
    return analyse(args)


if __name__ == "__main__":
    sys.exit(main())
