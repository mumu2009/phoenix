#!/usr/bin/env python3
"""memetic_meme_gnn.py - MEME-level (semantic-unit) graph view of the corpus.

WHAT A "MEME" IS HERE (reuse of the project's own meme layer)
-------------------------------------------------------------
The project's meme layer (`memetic_frame.hpp`: a frame is a weighted set of meme
hits, union in meme space, per-extractor partition of unity; hub damping /
typical-set rules in `gnn_port_experiments.md`; IPR floor from
`memetic_existence.hpp:280-289`) needs an extractor.  `meme_producer.cpp`'s
TextMemeProducer maps text to meme ids with alpha-quality weights; the meme ids
themselves live in KVMStore.  For an offline aggregate-text study we reuse the
same *contract* with a lightweight, documented extractor:

  extractor "cue"     : ids `cue:<emotion|urgency|identity|action|authority|causal>`
                        from the existing cue lexicons in `memetic_features.py`;
                        weight = share of cue hits (partition of unity).
  extractor "lexical" : ids `tok:<word>` from TF-IDF over the corpus (top-k
                        salient content words per item);
                        weight = share of TF-IDF mass (partition of unity).

Merge follows `fuseMemeSets`: union in meme space, same meme id takes the MAX
weight (no double count).  The IPR floor from `memetic_existence.hpp:280-289`
(`IPR = 1/sum p^2`, `floor = 1/(IPR + sqrt(IPR))`) drops over-concentrated
weights before the graph is built.  Hub damping is done by PPMI/IDF, *not* by
`wsum/(1+degree)` - that formula was measured to AMPLIFY hubs in P1
(`gnn_port_experiments.md` §1.4) and is deliberately not reused.

GRAPH
-----
Nodes = memes seen in >= `--min-df` items.  Edges = co-occurrence of two memes in
the same item, PPMI-weighted (count >= `--min-edge-count`, default 1; count>=2 is
kept as the graph-density sensitivity).  Meme-level
properties: weighted degree, PageRank (hub-ness), hop distance to hub memes,
community (strong-tie components), participation (bridging), and a documented
diffusion-potential score

    dp_m = pr_norm_m * (0.5 + participation_m) * log1p(weighted_degree_m)

i.e. prominence x cross-community reach x volume.  The 15 per-item features
aggregate those over the item's meme set (degree, hub distance, community
entropy, bridging, diffusion potential, set size, concentration, cue share).

Correlations use the same proxies, within-source standardisation and bootstraps
as `memetic_pattern_mining.py` / `memetic_word_gnn.py`.

DEFENSIVE BOUNDARY: public aggregate text only (no usernames, no comments, no
targeting, nothing posted).  No network code (`--selftest-no-network` asserts it).
Reports aggregate meme statistics, never an author or an audience.

Run
---
  runtime_store\\venv_lve_cpu\\Scripts\\python.exe tools\\memetic_meme_gnn.py
  runtime_store\\venv_lve_cpu\\Scripts\\python.exe tools\\memetic_meme_gnn.py --selftest
"""

import argparse
import ast
import datetime as _dt
import json
import math
import os
import sys
from collections import Counter

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import memetic_features as MF  # noqa: E402
import memetic_multiview_common as C  # noqa: E402
import memetic_word_gnn as WG  # noqa: E402

OUT = os.path.join(C.DATA, "multiview_meme.json")
OUT_ITEMS = os.path.join(C.DATA, "multiview_meme_items.json")
WORD_ITEMS = os.path.join(C.DATA, "multiview_word_items.json")

CUE_IDS = ["emotion", "urgency", "identity", "action", "authority", "causal"]

MEME_FEATURES = [
    "m_deg_mean", "m_deg_max", "m_pr_mean", "m_pr_max",
    "m_hubdist_mean", "m_hubdist_min", "m_comm_entropy", "m_comm_top_share",
    "m_bridge_mean", "m_diffpot_mean", "m_diffpot_max",
    "m_set_size", "m_hub_share", "m_weight_entropy", "m_cue_share",
]

FEATURE_DOC = {
    "m_deg_mean": "mean log1p weighted degree of the item's memes",
    "m_deg_max": "max log1p weighted degree (hub meme reliance)",
    "m_pr_mean": "mean log1p normalised PageRank of its memes",
    "m_pr_max": "max log1p normalised PageRank",
    "m_hubdist_mean": "mean hops from its memes to hub memes",
    "m_hubdist_min": "min hops from its memes to a hub meme",
    "m_comm_entropy": "entropy of its memes over strong-tie meme communities / log K",
    "m_comm_top_share": "share of its memes in its single largest community",
    "m_bridge_mean": "mean participation coefficient of its memes",
    "m_diffpot_mean": "mean diffusion potential of its memes",
    "m_diffpot_max": "max diffusion potential",
    "m_set_size": "number of memes surviving the IPR floor",
    "m_hub_share": "weight mass on hub memes (top 1% PageRank)",
    "m_weight_entropy": "normalised entropy of its meme weights (low = one dominant meme)",
    "m_cue_share": "weight mass on cue memes (the six motive families)",
}


def log(m):
    print("[meme-gnn] %s" % m, flush=True)


# ---------------------------------------------------------------------------
# meme extraction (lightweight, documented stand-in for TextMemeProducer)
# ---------------------------------------------------------------------------
def compute_idf(docs, min_df=2):
    df = Counter()
    n = 0
    for toks in docs:
        if not toks:
            continue
        n += 1
        df.update(set(toks))
    idf = {t: math.log((1.0 + n) / (1.0 + c)) + 1.0 for t, c in df.items()
           if c >= min_df}
    return idf, n


def extract_memes(tokens, idf, k=6, ipr_floor=True):
    """Item text -> [(meme_id, weight, extractor)] using the fuse+IPR contract."""
    hits = {}
    # extractor 1: cue memes from the existing lexicons
    cue = {}
    for cat in CUE_IDS:
        n = MF.count_terms(" ".join(tokens), cat)
        if n > 0:
            cue["cue:" + cat] = float(n)
    tot = sum(cue.values())
    cue = {m: v / tot for m, v in cue.items()} if tot > 0 else {}

    # extractor 2: lexical memes (TF-IDF)
    tf = Counter(tokens)
    scored = {}
    for t, c in tf.items():
        w = idf.get(t)
        if w is None:
            continue
        scored["tok:" + t] = (1.0 + math.log(c)) * w
    top = sorted(scored.items(), key=lambda kv: (-kv[1], kv[0]))[:k]
    tot2 = sum(v for _m, v in top)
    lex = {m: v / tot2 for m, v in top} if tot2 > 0 else {}

    # fuse: union in meme space, same id -> max weight (no double count)
    for m, w in cue.items():
        hits[m] = max(hits.get(m, 0.0), w)
    for m, w in lex.items():
        hits[m] = max(hits.get(m, 0.0), w)
    if not hits:
        return []
    if ipr_floor and len(hits) > 1:
        p = np.array(list(hits.values()), float)
        ipr = 1.0 / float(np.sum(p ** 2))
        floor = 1.0 / (ipr + math.sqrt(ipr))
        kept = {m: w for m, w in hits.items() if w >= floor}
        hits = kept or hits
    tot3 = sum(hits.values())
    out = [(m, w / tot3) for m, w in hits.items()]
    out.sort(key=lambda kv: (-kv[1], kv[0]))
    return out


# ---------------------------------------------------------------------------
# meme graph metrics
# ---------------------------------------------------------------------------
def meme_graph_metrics(G, seed_ids):
    M = WG.graph_metrics(G, seed_ids, [len(d) for d in G["docs"]])
    if M.get("empty"):
        return M
    M["vocab"] = G["vocab"]
    n = G["A"].shape[0]
    deg = np.log1p(M["wdeg"])
    dp = M["pagerank_norm"] * (0.5 + M["part"]) * deg
    M["dp"] = dp
    M["dp_norm"] = dp / (dp.max() or 1.0)
    hubs = M["hubs"]
    hubs = hubs[:max(10, int(0.01 * n))]
    M["hot"] = WG.bfs_multi(G["A"], hubs)
    M["hub_set"] = set(int(h) for h in hubs)
    return M


def item_meme_features(memes, M, doc_tokens):
    out = np.zeros(len(MEME_FEATURES))
    if not memes or M.get("empty"):
        return out
    vocab = M["vocab"]
    ids, ws = [], []
    for m, w in memes:
        i = vocab.get(m)
        if i is not None:
            ids.append(i)
            ws.append(w)
    if not ids:
        return out
    ids = np.asarray(ids, int)
    ws = np.asarray(ws, float)
    ws = ws / (ws.sum() or 1.0)
    deg = np.log1p(M["wdeg"][ids])
    pr = np.log1p(M["pagerank_norm"][ids])
    lab = M["labels"][ids]
    cnt = np.bincount(lab)
    p = cnt / cnt.sum()
    H = float(-(p * np.log(p + 1e-12)).sum())
    Hs = H / np.log(len(cnt)) if len(cnt) > 1 else 0.0
    hot = M["hot"][ids].astype(float)
    reach = hot[hot >= 0]
    maxd = float(M["hot"].max()) + 1.0 if M["hot"].max() >= 0 else 1.0
    hub_mass = float(sum(w for i, w in zip(ids, ws) if int(i) in M["hub_set"]))
    wH = float(-(ws * np.log(ws + 1e-12)).sum())
    wHs = wH / math.log(len(ws)) if len(ws) > 1 else 0.0
    cue_mass = float(sum(w for m, w in memes if str(m).startswith("cue:")))
    vals = [
        deg.mean(), deg.max(), pr.mean(), pr.max(),
        float(reach.mean()) if reach.size else maxd + 1.0,
        float(reach.min()) if reach.size else maxd + 1.0,
        Hs, float(p.max()), float(np.mean(M["part"][ids])),
        float(np.mean(M["dp_norm"][ids])), float(np.max(M["dp_norm"][ids])),
        float(len(ids)), hub_mass, wHs, cue_mass,
    ]
    for i, v in enumerate(vals):
        out[i] = float(v) if np.isfinite(v) else 0.0
    return out


# ---------------------------------------------------------------------------
# corpus + analysis
# ---------------------------------------------------------------------------
def load_corpus(raw_root=None):
    raw = C.load_raw_items(root=raw_root or C.RAW_ROOT)
    hashed, _ = C.load_hashed_items()
    rows, diag = C.matched_items(hashed, raw)
    docs = [(h, r.get("source"), r.get("text") or "") for h, r in raw.items()
            if (r.get("text") or "").strip()]
    docs.sort()
    return rows, docs, diag


def build_meme_view(docs, rows, tok_docs, args):
    idf, n_docs = compute_idf(tok_docs, min_df=args.min_df)
    sets = []
    for toks in tok_docs:
        sets.append(extract_memes(toks, idf, k=args.top_k))
    # pooled meme graph
    seqs = [[m for m, _w in s] for s in sets]
    Gp = WG.build_graph(seqs, min_df=args.min_df, window=args.window,
                        min_edge_count=args.min_edge_count, label="pooled_memes")
    # hub seeds = top-decile outcome items (within source) mapped to their memes
    seed_ids = []
    if rows:
        idx_by_hash = {h: i for i, (h, _s, _t) in enumerate(docs)}
        for s in C.REG_SOURCES:
            sub = [r for r in rows if r["source"] == s]
            if not sub:
                continue
            q = np.quantile([r["outcome"] for r in sub], 0.9)
            for r in sub:
                if r["outcome"] < q:
                    continue
                i = idx_by_hash.get(r["item_hash"])
                if i is None:
                    continue
                for m, _w in sets[i]:
                    j = Gp["vocab"].get(m)
                    if j is not None:
                        seed_ids.append(j)
    Mp = meme_graph_metrics(Gp, seed_ids)
    return {"sets": sets, "idf": idf, "n_docs": n_docs, "pooled": {"G": Gp, "M": Mp},
            "idx_by_hash": {h: i for i, (h, _s, _t) in enumerate(docs)}}


def analyse(args):
    rows, docs, join_diag = load_corpus(args.raw_root)
    if not rows:
        raise SystemExit("no matched items - is the raw archive present?")
    log("rows=%d docs=%d join=%s" % (len(rows), len(docs), join_diag))
    tok_docs, tok_info = WG.tokenise_all([t for _h, _s, t in docs],
                                         args.max_tokens)
    view = build_meme_view(docs, rows, tok_docs, args)
    Gp, Mp = view["pooled"]["G"], view["pooled"]["M"]
    if Mp.get("empty"):
        raise SystemExit("meme graph empty - corpus too small for min_df=%d" %
                         args.min_df)

    for r in rows:
        i = view["idx_by_hash"].get(r["item_hash"])
        memes = view["sets"][i] if i is not None else []
        r["meme"] = item_meme_features(memes, Mp, tok_docs[i] if i is not None else [])
        r["meme_set_size_raw"] = len(memes)
    C.standardise(rows, "struct", "struct_t")
    C.standardise(rows, "meme", "meme_t")
    tbl = C.feature_table(rows, MEME_FEATURES, key="meme_t", n_boot=args.n_boot)
    xv_struct = C.cross_corr(rows, C.STRUCT_FEATURES, "struct_t", MEME_FEATURES,
                             "meme_t")
    for k, d in tbl.items():
        log("  %-17s r=%+.3f [%+.3f,%+.3f]" % (
            k, d["pearson_r"] or 0, d["ci95_item_boot"][0] or 0,
            d["ci95_item_boot"][1] or 0))

    # cross-view vs the word view (if the word tool has run)
    xv_word = None
    if os.path.exists(WORD_ITEMS):
        try:
            with open(WORD_ITEMS, encoding="utf-8") as f:
                wd = json.load(f)
            wmap = {it["item_hash"]: it["X"] for it in wd["items"]}
            extra = []
            for r in rows:
                if r["item_hash"] in wmap:
                    extra.append(r)
                    r["word_tmp"] = wmap[r["item_hash"]]
            if extra:
                C.standardise(extra, "word_tmp", "word_tmp_t")
                xv_word = C.cross_corr(extra, MEME_FEATURES, "meme_t",
                                       wd["feature_names"], "word_tmp_t")
                xv_word["n_items"] = len(extra)
        except Exception as exc:                          # noqa: BLE001
            log("word-view join skipped: %s" % exc)

    # top memes by diffusion potential (aggregate vocabulary, no authors)
    top = []
    if not Mp.get("empty"):
        inv = {v: k for k, v in Gp["vocab"].items()}
        order = np.argsort(-Mp["dp_norm"])[:args.top_memes]
        for i in order:
            top.append({"meme": inv.get(int(i)), "weighted_degree": round(
                float(Mp["wdeg"][i]), 3), "pagerank": round(
                float(Mp["pagerank_norm"][i]) / max(1, Gp["n_nodes"]), 8),
                "participation": round(float(Mp["part"][i]), 4),
                "hops_to_hub": int(Mp["hot"][i]),
                "diffusion_potential": round(float(Mp["dp_norm"][i]), 6)})

    report = {
        "schema": "memetic_multiview_meme_v1",
        "tool": "tools/memetic_meme_gnn.py",
        "createdUtc": _dt.datetime.now(_dt.timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ"),
        "purpose": "meme-level (semantic-unit) graph view of public aggregate "
                   "memetic corpus (defensive research; no targeting, nothing posted)",
        "meme_layer": {
            "reused_contracts": [
                "memetic_frame.hpp: a frame is a weighted meme set; fuseMemeSets "
                "union-in-meme-space with same-id max weight; per-extractor "
                "partition of unity",
                "memetic_existence.hpp:280-289: IPR floor = 1/(IPR+sqrt(IPR))",
                "gnn_port_experiments.md: PPMI/IDF for hub damping; wsum/(1+degree) "
                "measured to amplify hubs and NOT reused",
            ],
            "extractors": {
                "cue": "cue:<emotion|urgency|identity|action|authority|causal> "
                       "from memetic_features.py lexicons",
                "lexical": "tok:<word> TF-IDF top-k content words",
            },
            "weights": "union max weight, IPR floor, normalised (annotation weights)",
        },
        "tokeniser": tok_info,
        "config": {"min_df": args.min_df, "window": args.window,
                   "min_edge_count": args.min_edge_count, "top_k_memes": args.top_k,
                   "max_tokens_per_item": args.max_tokens,
                   "ipr_floor": True,
                   "diffusion_potential": "pr_norm * (0.5 + participation) * log1p(degree)"},
        "join": join_diag,
        "graph": Mp.get("stats"),
        "n_memes_pooled": int(Gp["n_nodes"]),
        "features": tbl,
        "feature_doc": FEATURE_DOC,
        "cross_view_vs_structural": xv_struct,
        "cross_view_vs_word": xv_word,
        "top_memes_by_diffusion_potential": top,
        "per_source": {
            s: {"n": sum(1 for r in rows if r["source"] == s)}
            for s in sorted({r["source"] for r in rows})},
        "item_file": os.path.relpath(OUT_ITEMS, ROOT).replace("\\", "/"),
        "notes": [
            "meme ids are content keys (cue families + salient words), not KVMStore "
            "ids; the contract (weighted meme set, union fusion, IPR floor) is reused",
            "co-occurrence is lexical/semantic association in a cross-section, not "
            "observed transmission",
            "graph is built from the same public items whose outcomes are analysed; "
            "held-out R^2 deltas are reported by the join tool",
            "aggregate meme statistics only - no author, group or audience inference",
        ],
    }
    C.write_json(OUT, report)
    C.write_json(OUT_ITEMS, {
        "schema": "memetic_multiview_items_v1",
        "view": "meme_graph",
        "tool": report["tool"], "createdUtc": report["createdUtc"],
        "feature_names": MEME_FEATURES,
        "n_items": len(rows),
        "items": [{"item_hash": r["item_hash"], "source": r["source"],
                   "outcome_name": r["outcome_name"], "outcome": r["outcome"],
                   "y": r["y"],
                   "X": [round(float(v), 6) for v in r["meme"]],
                   "meme_set_size": int(r["meme_set_size_raw"])}
                  for r in rows],
    })
    return 0


# ---------------------------------------------------------------------------
# self-tests
# ---------------------------------------------------------------------------
def selftest():
    idf = {"机器": 1.2, "学习": 1.1, "数据": 1.0, "咖啡": 1.5, "写作": 1.4}
    m = extract_memes(["机器", "学习", "数据", "学习"], idf, k=4)
    assert m and abs(sum(w for _x, w in m) - 1.0) < 1e-6
    assert any(x.startswith("tok:") for x, _w in m)
    cues = extract_memes(["震惊", "紧急", "转发"], idf, k=2)
    assert any(x.startswith("cue:") for x, _w in cues), cues
    docs = [["机器", "学习", "数据"], ["机器", "学习"], ["咖啡", "写作"],
            ["震惊", "紧急"], ["数据", "学习"], ["咖啡", "写作", "习惯"]]
    sets = [extract_memes(d, idf, k=4) for d in docs]
    G = WG.build_graph([[x for x, _w in s] for s in sets], min_df=1,
                       window=2, min_edge_count=1, label="toy_memes")
    assert not G["empty"]
    M = meme_graph_metrics(G, seed_ids=[G["vocab"].get("tok:机器", 0)])
    f = item_meme_features(sets[0], M, docs[0])
    assert f.shape == (len(MEME_FEATURES),) and np.isfinite(f).all()
    assert 0 <= f[MEME_FEATURES.index("m_set_size")] <= 20
    print("selftest OK: memes=%d set_sizes=%s feats=%s" %
          (G["n_nodes"], [len(s) for s in sets[:3]], np.round(f[:4], 3).tolist()))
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
    ap.add_argument("--min-df", type=int, default=2)
    ap.add_argument("--window", type=int, default=2)
    ap.add_argument("--min-edge-count", type=int, default=1)
    ap.add_argument("--top-k", type=int, default=6)
    ap.add_argument("--max-tokens", type=int, default=200)
    ap.add_argument("--top-memes", type=int, default=20)
    ap.add_argument("--n-boot", type=int, default=800)
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--selftest-no-network", action="store_true")
    args = ap.parse_args(argv)
    if args.selftest:
        return selftest()
    if args.selftest_no_network:
        return selftest_no_network()
    return analyse(args)


if __name__ == "__main__":
    sys.exit(main())
