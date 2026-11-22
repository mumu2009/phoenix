#!/usr/bin/env python3
"""memetic_word_gnn.py - WORD-level graph view of the public memetic corpus.

WHY (the gap this closes)
-------------------------
The earlier rounds measured only *item-level structural/textual* features (cue
densities, brevity, SimHash novelty, template duplication).  Those describe a
line in isolation and cannot see the *lexical neighbourhood* an item plugs into:
whether it uses words that sit at the centre of the discourse graph, whether it
bridges communities, and how far its vocabulary is from the words that
accompany high-propagation items.  This tool builds that view.

METHOD (deterministic, public aggregate text only)
--------------------------------------------------
1. Tokenise each archived public text.  Chinese uses `jieba` when available;
   otherwise a documented fallback (CJK character bigrams + latin words).
2. Vocabulary = tokens with document frequency >= `--min-df` (default 2).
3. Edges = within-item token co-occurrence (sliding window `--window`, default
   2), weighted by positive PMI (PPMI) on the co-occurrence table; edges with
   raw count < `--min-edge-count` (default 1; the count>=2 variant is kept as the
   graph-density sensitivity, `multiview_word_mincount2.json`).
4. Graphs are built **per source** (genre-appropriate; primary view) and
   **pooled** across sources (robustness / cross-genre sensitivity).
5. Communities = connected components of the strong-tie subgraph (edges at or
   above the q-quantile weight), with q chosen from {0.5,0.7,0.8,0.9,0.95} by
   maximum weighted modularity per graph (reported); weak ties are exactly what
   the bridge features measure.
6. Per-item PREDICTIVE graph features (13):
     w_deg_mean / w_deg_max              log weighted degree of the item's words
     w_pr_mean / w_pr_max                log PageRank of its words
     w_comm_entropy / w_comm_top_share   how spread its words are across communities
     w_bridge_mean / w_bridge_max        Guimera-Amaral participation coefficient
     w_cluster_mean                      local clustering (sampled-neighbour estimate)
     w_hubdist_mean / w_hubdist_min      hops to HUB words (top-1% PageRank;
     w_hubdist_unreach                   unsupervised, so no outcome leakage)
     w_tok_cov                           fraction of its tokens present in the graph
   The user-requested "path length to high-propagation terms" is computed too, but
   its seeds are *defined by the outcome* (words of top-decile items), which makes
   it circular for prediction.  It is reported as a DESCRIPTIVE table
   (`w_hotdist_*`) and excluded from the predictive join - the hub-distance
   features are the non-circular analogue used in the join.
7. Correlations with the same measured spread proxies and the same bootstraps as
   `tools/memetic_pattern_mining.py`: y = log1p(proxy) standardised within
   source, features standardised within source; percentile item bootstrap and a
   source-cluster bootstrap (resample sources, then items).

HONEST LIMITS
-------------
* Co-occurrence is not transmission: a word graph measures *lexical association
  in a cross-section of public text*, not who passed what to whom.
* The graph is built from the same items whose outcomes are analysed, so graph
  features are descriptive of the observed corpus, not an out-of-sample signal.
  The join tool therefore reports held-out R^2 deltas, not in-sample fits.
* Clustering is a sampled-neighbour estimate (documented in the output JSON) for
  tractability on ~10^4-10^5 node graphs; bridge-ness is the exact participation
  coefficient.

DEFENSIVE BOUNDARY
------------------
Public aggregate text only; no usernames/user ids/comments; no targeting;
nothing posted.  No network code in this tool (`--selftest-no-network` asserts
it); it reads the local raw archive + hashed feature artefact.

Run
---
  runtime_store\\venv_lve_cpu\\Scripts\\python.exe tools\\memetic_word_gnn.py
  runtime_store\\venv_lve_cpu\\Scripts\\python.exe tools\\memetic_word_gnn.py --selftest
  runtime_store\\venv_lve_cpu\\Scripts\\python.exe tools\\memetic_word_gnn.py --selftest-no-network
"""

import argparse
import ast
import datetime as _dt
import json
import os
import re
import sys
from collections import Counter

import numpy as np
import scipy.sparse as sp
from scipy.sparse.csgraph import connected_components

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import memetic_multiview_common as C  # noqa: E402

OUT = os.path.join(C.DATA, "multiview_word.json")
OUT_ITEMS = os.path.join(C.DATA, "multiview_word_items.json")
TOKEN_CACHE = os.path.join(ROOT, "tmp", "memetic_tokens_cache.json.gz")

WORD_FEATURES = [
    "w_deg_mean", "w_deg_max", "w_pr_mean", "w_pr_max",
    "w_comm_entropy", "w_comm_top_share",
    "w_bridge_mean", "w_bridge_max", "w_cluster_mean",
    "w_hubdist_mean", "w_hubdist_min", "w_hubdist_unreach",
    "w_tok_cov",
]

# Descriptive only: these use seeds defined by the measured outcome itself
# (top-decile items), so correlating them with that outcome is circular.  They
# answer "where do high-propagation items sit in the word graph", NOT "does graph
# position predict spread".  They are therefore EXCLUDED from the predictive join.
DESCRIPTIVE_FEATURES = ["w_hotdist_mean", "w_hotdist_min", "w_hotdist_unreach"]

FEATURE_DOC = {
    "w_deg_mean": "mean log1p weighted degree of the item's words",
    "w_deg_max": "max log1p weighted degree (does the item lean on hub words)",
    "w_pr_mean": "mean log1p normalised PageRank of its words",
    "w_pr_max": "max log1p normalised PageRank",
    "w_comm_entropy": "entropy of its words over strong-tie communities / log K",
    "w_comm_top_share": "share of its words in its single largest community",
    "w_bridge_mean": "mean Guimera-Amaral participation coefficient (cross-community ties)",
    "w_bridge_max": "max participation coefficient",
    "w_cluster_mean": "mean sampled local clustering coefficient (low = structural hole)",
    "w_hubdist_mean": "mean hop distance to hub words (top-1% PageRank; unsupervised)",
    "w_hubdist_min": "min hop distance to a hub word (unsupervised)",
    "w_hubdist_unreach": "fraction of its words with no path to any hub word",
    "w_tok_cov": "fraction of its tokens present in the vocabulary graph",
}

DESCRIPTIVE_DOC = {
    "w_hotdist_mean": "mean hop distance to high-propagation seed words "
                      "(seeds = words of top-decile outcome items IN SAMPLE)",
    "w_hotdist_min": "min hop distance to a high-propagation seed word",
    "w_hotdist_unreach": "fraction of its words with no path to a seed word",
    "caveat": "seeds are defined by the same outcome, so these correlations are "
              "DESCRIPTIVE and circular for prediction; they are not in the join",
}

# HTML-entity artefacts that survive NFKC normalisation of RSS/API text
# (&quot; -> "quot" after tokenisation); they are markup, not words.
ARTIFACTS = {"quot", "amp", "nbsp", "lt", "gt", "ldquo", "rdquo", "lsquo",
             "rsquo", "hellip", "mdash", "ndash", "apos", "copy", "reg",
             "http", "https", "www", "com"}

_CJK = re.compile(r"[\u3400-\u9fff]")
_LATIN = re.compile(r"[a-z][a-z0-9+\-.#']*")
_PUNCT = re.compile(r"^[\W_]+$", re.UNICODE)

STOP = set("""
的 了 在 是 和 与 及 或 就 都 也 而 其 这 那 此 该 有 我 你 他 她 它 们 我们 你们
他们 咱们 自己 一个 一些 一种 这个 那个 这些 那些 什么 怎么 如何 为什么 因为 所以
但是 但 如果 虽然 还是 可以 可能 已经 正在 将要 被 把 给 对 从 到 向 于 为 以 之 者
所 上 下 中 内 外 前 后 时 时候 年 月 日 方面 问题 情况 进行 通过 对于 关于 以及 并且
或者 不是 没有 就是 这样 那样 其中 这里 那里 目前 现在 今天 昨天 明天 消息 报道 记者
网友 新闻 表示 认为 觉得 知道 看到 发现 需要 应该 已经 一直 还是 只是 真是 真的 非常
十分 比较 更加 最 更 很 太 又 再 还 只 才 已 未 无 不 没 别 让 使 叫 说 看 想 做 用
吗 呢 吧 啊 呀 哦 嗯 哈 么 着 过 地 得 啦 嘛 呗 哟 哇 呵 咦 哎 唉 喂 嗨 万 亿 咱
""".split())

STOP_EN = set("""
a an the and or but if then than that this these those of to in for on with at by
from as is are was were be been being it its it's we you they he she i our your
their they're we're don't doesn't isn't aren't not no nor so such very more most
other some any all can could will would should may might must do does did done
have has had having about into over under between after before during new news
""".split())


# ---------------------------------------------------------------------------
# tokenisation
# ---------------------------------------------------------------------------
def _make_tokeniser():
    try:
        import jieba
        jieba.setLogLevel(60)

        def tok(text):
            raw = jieba.lcut(text)
            return _clean(raw)
        return tok, {"backend": "jieba", "version": getattr(jieba, "__version__", "?")}
    except Exception:                                     # noqa: BLE001
        def tok(text):
            raw = []
            for m in _LATIN.finditer(text.lower()):
                raw.append(m.group(0))
            # CJK: character bigrams over each CJK run (documented fallback)
            for run in re.findall(r"[\u3400-\u9fff]+", text):
                if len(run) == 1:
                    raw.append(run)
                else:
                    raw.extend(run[i:i + 2] for i in range(len(run) - 1))
            return _clean(raw)
        return tok, {"backend": "char_bigram_fallback", "version": None}


def _clean(raw):
    out = []
    for t in raw:
        t = (t or "").strip().lower()
        if not t or _PUNCT.match(t):
            continue
        if _CJK.search(t):
            if len(t) > 8 or t in STOP:
                continue
            out.append(t)
        else:
            if len(t) < 2 or t in STOP_EN or t in ARTIFACTS or t.isdigit():
                continue
            out.append(t)
    return out


def tokenise_all(texts, max_tokens):
    tok, info = _make_tokeniser()
    docs = []
    for t in texts:
        docs.append(tok(t)[:max_tokens])
    info["max_tokens_per_item"] = max_tokens
    info["stopwords"] = {"zh": len(STOP), "en": len(STOP_EN)}
    return docs, info


# ---------------------------------------------------------------------------
# graph construction
# ---------------------------------------------------------------------------
def build_graph(docs, min_df=2, window=2, min_edge_count=2, label=""):
    """Return dict with CSR graph, vocab, doc token ids and graph statistics."""
    df = Counter()
    for toks in docs:
        df.update(set(toks))
    vocab = {t: i for i, t in enumerate(sorted(t for t, c in df.items()
                                              if c >= min_df))}
    V = len(vocab)
    if V < 3:
        return {"label": label, "n_nodes": V, "n_edges": 0, "empty": True,
                "vocab": vocab, "docs": [[-1] * len(d) for d in docs], "A": None}
    doc_ids = [[vocab[t] for t in toks if t in vocab] for toks in docs]

    keys = []
    for ids in doc_ids:
        L = len(ids)
        if L < 2:
            continue
        a0 = np.asarray(ids, np.int64)
        for off in range(1, min(window, L - 1) + 1):
            a = a0[:-off]
            b = a0[off:]
            lo = np.minimum(a, b)
            hi = np.maximum(a, b)
            keys.append(lo * V + hi)
    if not keys:
        return {"label": label, "n_nodes": V, "n_edges": 0, "empty": True,
                "vocab": vocab, "docs": doc_ids, "A": None}
    uniq, cnt = np.unique(np.concatenate(keys), return_counts=True)
    keep = cnt >= min_edge_count
    uniq, cnt = uniq[keep], cnt[keep].astype(np.float64)
    if uniq.size == 0:
        return {"label": label, "n_nodes": V, "n_edges": 0, "empty": True,
                "vocab": vocab, "docs": doc_ids, "A": None}
    a = (uniq // V).astype(np.int64)
    b = (uniq % V).astype(np.int64)

    total = float(cnt.sum())
    rowsum = (np.bincount(a, weights=cnt, minlength=V)
              + np.bincount(b, weights=cnt, minlength=V))
    with np.errstate(divide="ignore", invalid="ignore"):
        pmi = np.log((cnt / total) / ((rowsum[a] / total) * (rowsum[b] / total)))
    ppmi = np.maximum(pmi, 0.0)
    pos = ppmi > 0
    a, b, w = a[pos], b[pos], ppmi[pos]
    A = sp.coo_matrix((np.concatenate([w, w]),
                       (np.concatenate([a, b]), np.concatenate([b, a]))),
                      shape=(V, V)).tocsr()
    return {"label": label, "n_nodes": V, "n_edges": int(A.nnz // 2),
            "empty": False, "vocab": vocab, "docs": doc_ids, "A": A}


def pagerank(A, alpha=0.85, iters=60, tol=1e-10):
    n = A.shape[0]
    deg = np.asarray(A.sum(axis=1)).ravel()
    deg[deg == 0] = 1.0
    P = sp.diags(1.0 / deg) @ A
    r = np.full(n, 1.0 / n)
    for _ in range(iters):
        rn = alpha * (P.T @ r) + (1.0 - alpha) / n
        if np.abs(rn - r).sum() < tol:
            r = rn
            break
        r = rn
    return r


def strong_tie_communities(A, q=0.5):
    """Communities = components of the subgraph of edges >= q-quantile weight."""
    n = A.shape[0]
    coo = A.tocoo()
    m = coo.row < coo.col
    w = coo.data[m]
    if w.size == 0:
        return np.arange(n), 0
    thr = float(np.quantile(w, q))
    keep = (coo.data >= thr) & m
    S = sp.coo_matrix((np.ones(int(keep.sum())), (coo.row[keep], coo.col[keep])),
                      shape=(n, n)).tocsr()
    S = ((S + S.T) > 0).astype(np.int8)
    _, labels = connected_components(S, directed=False)
    return labels, int(labels.max()) + 1


def modularity(A, labels, k):
    """Weighted modularity of a partition (one-pass, no self-loops in A)."""
    coo = A.tocoo()
    m = coo.row < coo.col
    w = coo.data[m]
    if w.size == 0 or k == 0:
        return 0.0
    rs, cs = coo.row[m], coo.col[m]
    tw = float(w.sum()) or 1.0
    inside = labels[rs] == labels[cs]
    e_c = np.bincount(labels[rs][inside], weights=w[inside], minlength=k) / tw
    a_c = (np.bincount(labels[rs], weights=w, minlength=k)
           + np.bincount(labels[cs], weights=w, minlength=k)) / (2.0 * tw)
    return float(np.sum(e_c - a_c ** 2))


def community_partition(A, q_grid=(0.5, 0.7, 0.8, 0.9, 0.95)):
    """Strong-tie components at the resolution q that maximises weighted modularity.

    The resolution is chosen from a small fixed grid by modularity, not by hand, and
    the chosen q is reported.  (At q = median, PPMI graphs of short headlines have a
    giant component with modularity ~ 0, which makes community features meaningless;
    the grid fixes that in a documented, deterministic way.)
    """
    best = None
    for q in q_grid:
        labels, k = strong_tie_communities(A, q=q)
        Q = modularity(A, labels, k)
        if best is None or Q > best[3] + 1e-12:
            best = (labels, k, q, Q)
    labels, k, q, Q = best
    return labels, k, q, Q


def participation(A, labels, n_comm):
    """Guimera-Amaral participation coefficient per node (weighted)."""
    n = A.shape[0]
    if n_comm == 0:
        return np.zeros(n)
    C = sp.csr_matrix((np.ones(n), (np.arange(n), labels)),
                      shape=(n, n_comm))
    M = (A @ C).tocsr()
    k = np.asarray(A.sum(axis=1)).ravel()
    k[k == 0] = 1.0
    sq = np.asarray(M.multiply(M).sum(axis=1)).ravel()
    return np.clip(1.0 - sq / (k * k), 0.0, 1.0)


def sampled_clustering(A, max_neighbors=20, seed=C.SEED):
    """Local clustering estimate: connected pairs among up to 20 neighbours."""
    n = A.shape[0]
    A = A.tocsr()
    indptr, indices = A.indptr, A.indices
    adj = [set(indices[indptr[i]:indptr[i + 1]].tolist()) for i in range(n)]
    out = np.full(n, np.nan)
    for i in range(n):
        nb = sorted(adj[i])
        if len(nb) < 2:
            continue
        if len(nb) > max_neighbors:
            sel = np.linspace(0, len(nb) - 1, max_neighbors).astype(int)
            nb = [nb[k] for k in sel]
        pairs = 0
        linked = 0
        for x in range(len(nb)):
            sx = adj[nb[x]]
            for y in range(x + 1, len(nb)):
                pairs += 1
                if nb[y] in sx:
                    linked += 1
        out[i] = linked / pairs if pairs else np.nan
    return out


def bfs_multi(A, seeds, max_dist=12):
    """Hop distance from every node to the nearest seed (unweighted BFS)."""
    n = A.shape[0]
    dist = np.full(n, -1, np.int16)
    seeds = np.asarray(sorted(set(int(s) for s in seeds if 0 <= s < n)), np.int64)
    if seeds.size == 0:
        return dist
    dist[seeds] = 0
    frontier = seeds
    indptr, indices = A.indptr, A.indices
    for d in range(1, max_dist + 1):
        if frontier.size == 0:
            break
        starts = indptr[frontier]
        ends = indptr[frontier + 1]
        pos = np.concatenate([np.arange(s, e) for s, e in zip(starts, ends)]) \
            if frontier.size else np.array([], np.int64)
        nxt = np.unique(indices[pos]) if pos.size else np.array([], np.int64)
        nxt = nxt[dist[nxt] < 0]
        if nxt.size == 0:
            break
        dist[nxt] = d
        frontier = nxt
    return dist


def graph_metrics(G, seed_token_ids, doc_len, clustering=True):
    """All per-node quantities needed by the item features."""
    A = G["A"]
    n = A.shape[0]
    if G.get("empty") or n == 0:
        return {"empty": True}
    deg = np.asarray(A.sum(axis=1)).ravel()
    pr = pagerank(A)
    labels, k, q_star, modularity_val = community_partition(A)
    part = participation(A, labels, k)
    clust = sampled_clustering(A) if clustering else np.full(n, np.nan)
    hubs = np.argsort(-pr)[:max(20, int(0.01 * n))]
    hub = bfs_multi(A, hubs.tolist())
    hot = bfs_multi(A, seed_token_ids)
    sizes = np.bincount(labels)
    gs = {
        "label": G["label"], "n_nodes": int(n), "n_edges": int(A.nnz // 2),
        "mean_weighted_degree": round(float(deg.mean()), 3),
        "density": round(float(A.nnz / max(1, n * (n - 1))), 8),
        "n_communities": int(k),
        "community_q": q_star,
        "community_rule": "strong-tie components; q selected by max modularity",
        "modularity_strong_tie": round(float(modularity_val), 4),
        "giant_community_share": round(float(sizes.max() / max(1, n)), 4),
        "singleton_community_share": round(float((sizes == 1).sum() / max(1, n)), 4),
        "clustering_defined_frac": round(float(np.isfinite(clust).mean()), 4),
        "n_hot_seed_words": int(len(set(int(s) for s in seed_token_ids))),
        "hot_reachable_frac": round(float((hot >= 0).mean()), 4),
        "n_hub_words": int(hubs.size),
        "hub_reachable_frac": round(float((hub >= 0).mean()), 4),
        "doc_token_coverage": round(float(np.mean(
            [len(ids) / max(1, L) for ids, L in zip(G["docs"], doc_len)])), 4),
    }
    return {"empty": False, "wdeg": deg, "pr": pr, "labels": labels, "n_comm": k,
            "part": part, "clust": clust, "hubs": hubs, "hot": hot, "hub": hub,
            "stats": gs, "n_nodes": n, "pagerank_norm": pr * n}


def _graph_dist_feats(ids, dist, n_tokens):
    """mean / min / unreachable-fraction for an item's words against a BFS field."""
    d = dist[ids].astype(float)
    reach = d[d >= 0]
    maxd = float(dist.max()) + 1.0 if dist.max() >= 0 else 1.0
    return [
        float(reach.mean()) if reach.size else maxd + 1.0,
        float(reach.min()) if reach.size else maxd + 1.0,
        float((d < 0).mean()),
    ]


def item_features(ids, M, doc_len, n_tokens):
    """The 13 PREDICTIVE per-item word-graph features (unsupervised hub distances)."""
    ids = np.asarray([i for i in ids if i >= 0], int)
    out = np.zeros(len(WORD_FEATURES))
    if ids.size == 0 or M.get("empty"):
        return out
    deg = np.log1p(M["wdeg"][ids])
    pr = np.log1p(M["pagerank_norm"][ids])
    lab = M["labels"][ids]
    cnt = np.bincount(lab)
    p = cnt / cnt.sum()
    H = float(-(p * np.log(p + 1e-12)).sum())
    Hs = H / np.log(len(cnt)) if len(cnt) > 1 else 0.0
    part = M["part"][ids]
    cl = M["clust"][ids]
    cl_ok = cl[np.isfinite(cl)]
    hubf = _graph_dist_feats(ids, M["hub"], n_tokens)
    vals = [
        deg.mean(), deg.max(), pr.mean(), pr.max(),
        Hs, float(p.max()),
        part.mean(), part.max(),
        float(cl_ok.mean()) if cl_ok.size else -1.0,
        hubf[0], hubf[1], hubf[2],
        ids.size / max(1, n_tokens),
    ]
    for i, v in enumerate(vals):
        out[i] = float(v) if np.isfinite(v) else 0.0
    return out


def descriptive_features(ids, M, n_tokens):
    """Descriptive-only feature (outcome-defined seeds); excluded from the join."""
    ids = np.asarray([i for i in ids if i >= 0], int)
    if ids.size == 0 or M.get("empty"):
        return [0.0] * len(DESCRIPTIVE_FEATURES)
    return _graph_dist_feats(ids, M["hot"], n_tokens)


# ---------------------------------------------------------------------------
# corpus assembly
# ---------------------------------------------------------------------------
def load_corpus(raw_root=None):
    raw = C.load_raw_items(root=raw_root or C.RAW_ROOT)
    hashed, _ = C.load_hashed_items()
    rows, diag = C.matched_items(hashed, raw)
    # corpus for graph building: every archived text item (RSS included)
    docs = [(h, r.get("source"), r.get("text") or "") for h, r in raw.items()
            if (r.get("text") or "").strip()]
    docs.sort()
    return rows, docs, diag


def build_views(docs, rows, tok_docs, args):
    """Build per-source + pooled graphs, compute item features for each row."""
    idx_by_hash = {h: i for i, (h, _s, _t) in enumerate(docs)}
    srcs = sorted({s for _h, s, _t in docs})
    out = {"graphs": {}, "source_rows": {}, "pooled": None}
    # per-source graphs
    for s in srcs:
        ids = [i for i, (_h, ss, _t) in enumerate(docs) if ss == s]
        sub_docs = [tok_docs[i] for i in ids]
        G = build_graph(sub_docs, min_df=args.min_df, window=args.window,
                        min_edge_count=args.min_edge_count, label=s)
        has_out = s in C.REG_SOURCES
        seeds = []
        if has_out:
            sub_rows = [r for r in rows if r["source"] == s]
            if sub_rows:
                q = np.quantile([r["outcome"] for r in sub_rows], 0.9)
                hot_hashes = {r["item_hash"] for r in sub_rows if r["outcome"] >= q}
                for k, i in enumerate(ids):
                    if docs[i][0] in hot_hashes:
                        seeds.extend(G["docs"][k])
        M = graph_metrics(G, seeds, [len(t) for t in sub_docs])
        out["graphs"][s] = M.get("stats") if not M.get("empty") else {
            "label": s, "n_nodes": G["n_nodes"], "n_edges": 0, "empty": True}
        out["source_rows"][s] = {"idx": ids, "M": M, "graph": G,
                                 "pos": {di: k for k, di in enumerate(ids)}}

    # pooled graph (all sources)
    Gp = build_graph(tok_docs, min_df=args.min_df, window=args.window,
                     min_edge_count=args.min_edge_count, label="pooled")
    # pooled seeds: top-decile items within EACH source (no cross-platform leak)
    seeds_p = []
    if rows:
        for s in C.REG_SOURCES:
            sub_rows = [r for r in rows if r["source"] == s]
            if not sub_rows:
                continue
            q = np.quantile([r["outcome"] for r in sub_rows], 0.9)
            hot_hashes = {r["item_hash"] for r in sub_rows if r["outcome"] >= q}
            for i, (h, _s, _t) in enumerate(docs):
                if h in hot_hashes:
                    seeds_p.extend(Gp["docs"][i])
        q = np.quantile([r["outcome"] for r in rows], 0.9)
        all_hot = {r["item_hash"] for r in rows if r["outcome"] >= q}
        for i, (h, _s, _t) in enumerate(docs):
            if h in all_hot:
                seeds_p.extend(Gp["docs"][i])
    Mp = graph_metrics(Gp, seeds_p, [len(t) for t in tok_docs])
    out["pooled"] = {"M": Mp, "graph": Gp,
                     "stats": Mp.get("stats") if not Mp.get("empty") else
                     {"label": "pooled", "n_nodes": Gp["n_nodes"], "n_edges": 0,
                      "empty": True}}
    out["graphs"]["pooled"] = out["pooled"]["stats"]

    # per-row features: source graph (primary) + pooled graph (sensitivity)
    for r in rows:
        i = idx_by_hash.get(r["item_hash"])
        if i is None:
            r["word"] = [0.0] * len(WORD_FEATURES)
            r["word_pooled"] = [0.0] * len(WORD_FEATURES)
            r["word_desc"] = [0.0] * len(DESCRIPTIVE_FEATURES)
            continue
        key = r["source"]
        gs = out["source_rows"].get(key)
        if gs and not gs["M"].get("empty"):
            k = gs["pos"].get(i)
            if k is not None:
                r["word"] = item_features(gs["graph"]["docs"][k], gs["M"],
                                          len(tok_docs[i]), len(tok_docs[i])).tolist()
                r["word_desc"] = descriptive_features(
                    gs["graph"]["docs"][k], gs["M"], len(tok_docs[i]))
            else:
                r["word"] = [0.0] * len(WORD_FEATURES)
                r["word_desc"] = [0.0] * len(DESCRIPTIVE_FEATURES)
        else:
            r["word"] = [0.0] * len(WORD_FEATURES)
            r["word_desc"] = [0.0] * len(DESCRIPTIVE_FEATURES)
        if not Mp.get("empty"):
            r["word_pooled"] = item_features(Gp["docs"][i], Mp,
                                             len(tok_docs[i]),
                                             len(tok_docs[i])).tolist()
        else:
            r["word_pooled"] = [0.0] * len(WORD_FEATURES)
    return out


# ---------------------------------------------------------------------------
# main analysis
# ---------------------------------------------------------------------------
def analyse(args):
    rows, docs, join_diag = load_corpus(args.raw_root)
    if not rows:
        raise SystemExit("no matched items - is the raw archive present?")
    log("rows=%d docs=%d join=%s" % (len(rows), len(docs), join_diag))
    texts = [t for _h, _s, t in docs]
    tok_docs, tok_info = tokenise_all(texts, args.max_tokens)
    log("tokenised %d docs (backend=%s, mean tokens=%.1f)" %
        (len(tok_docs), tok_info["backend"],
         float(np.mean([len(t) for t in tok_docs]))))

    views = build_views(docs, rows, tok_docs, args)
    C.standardise(rows, "struct", "struct_t")
    C.standardise(rows, "word", "word_t")
    C.standardise(rows, "word_pooled", "word_pooled_t")
    C.standardise(rows, "word_desc", "word_desc_t")

    prim = C.feature_table(rows, WORD_FEATURES, key="word_t",
                           n_boot=args.n_boot)
    pooled_tbl = C.feature_table(rows, WORD_FEATURES, key="word_pooled_t",
                                 n_boot=args.n_boot)
    desc = C.feature_table(rows, DESCRIPTIVE_FEATURES, key="word_desc_t",
                           n_boot=args.n_boot)
    xview = C.cross_corr(rows, C.STRUCT_FEATURES, "struct_t", WORD_FEATURES,
                         "word_t")
    log("primary features: %d | cross-view mean|r| vs structural=%.3f" %
        (len(prim), xview["mean_abs_r"]))

    for k, d in prim.items():
        log("  %-18s r=%+.3f [%+.3f,%+.3f] cluster[%s,%s]" % (
            k, d["pearson_r"] or 0, d["ci95_item_boot"][0] or 0,
            d["ci95_item_boot"][1] or 0,
            d["ci95_source_cluster_boot"][0], d["ci95_source_cluster_boot"][1]))
    for k, d in desc.items():
        log("  desc %-15s r=%+.3f (outcome-defined seeds; descriptive only)" %
            (k, d["pearson_r"] or 0))

    src_stats = {}
    for s in sorted({r["source"] for r in rows}):
        sub = [r for r in rows if r["source"] == s]
        src_stats[s] = {"n": len(sub), "source_graph": views["graphs"].get(s),
                        "pooled_graph": views["graphs"]["pooled"]}

    report = {
        "schema": "memetic_multiview_word_v1",
        "tool": "tools/memetic_word_gnn.py",
        "createdUtc": _dt.datetime.now(_dt.timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ"),
        "purpose": "word-level co-occurrence graph view of public aggregate memetic "
                   "corpus (defensive research; no targeting, nothing posted)",
        "tokeniser": tok_info,
        "config": {"min_df": args.min_df, "window": args.window,
                   "min_edge_count": args.min_edge_count,
                   "max_tokens_per_item": args.max_tokens,
                   "community_rule": "strong-tie components; resolution q in "
                                     "{0.5,0.7,0.8,0.9,0.95} selected by maximum "
                                     "weighted modularity (per graph)",
                   "seed_words": "hub words = top-1% PageRank (unsupervised, used by "
                                  "the predictive features); top-decile-outcome item "
                                  "words are used only by the descriptive hot-distance "
                                  "fields and are excluded from the join",
                   "hot_reach_max_hops": 12,
                   "clustering": "sampled up to 20 neighbours per node (estimate)"},
        "join": join_diag,
        "graphs": views["graphs"],
        "features": prim,
        "features_pooled_graph": pooled_tbl,
        "features_descriptive_hot_seeds": desc,
        "feature_doc": FEATURE_DOC,
        "descriptive_doc": DESCRIPTIVE_DOC,
        "cross_view_vs_structural": xview,
        "per_source": src_stats,
        "item_file": os.path.relpath(OUT_ITEMS, ROOT).replace("\\", "/"),
        "notes": [
            "co-occurrence is lexical association in a cross-section, not transmission",
            "per-source graphs are the primary view; the pooled graph is a sensitivity check",
            "predictive features use UNSUPERVISED hub distances (top-1% PageRank words); "
            "the outcome-defined high-propagation-seed distances are reported separately "
            "as descriptive only (circular for prediction) and are excluded from the join",
            "graph built from the same public items whose outcomes are analysed; the join "
            "tool reports held-out R^2 deltas, not these in-sample associations",
            "features standardised within source; CIs are item and source-cluster bootstraps",
        ],
    }
    C.write_json(OUT, report)
    C.write_json(OUT_ITEMS, {
        "schema": "memetic_multiview_items_v1",
        "view": "word_graph",
        "tool": report["tool"], "createdUtc": report["createdUtc"],
        "feature_names": WORD_FEATURES,
        "feature_names_pooled": WORD_FEATURES,
        "feature_names_descriptive": DESCRIPTIVE_FEATURES,
        "n_items": len(rows),
        "items": [{"item_hash": r["item_hash"], "source": r["source"],
                   "outcome_name": r["outcome_name"], "outcome": r["outcome"],
                   "y": r["y"], "X": [round(float(v), 6) for v in r["word"]],
                   "X_pooled": [round(float(v), 6) for v in r["word_pooled"]],
                   "X_descriptive": [round(float(v), 6) for v in r["word_desc"]]}
                  for r in rows],
    })
    return 0


def log(m):
    print("[word-gnn] %s" % m, flush=True)


# ---------------------------------------------------------------------------
# self-tests
# ---------------------------------------------------------------------------
def selftest():
    docs = [["机器", "学习", "数据"], ["机器", "学习", "模型"], ["数据", "模型", "训练"],
            ["学习", "训练", "算法"], ["咖啡", "写作", "习惯"], ["咖啡", "桌边"]]
    G = build_graph(docs, min_df=1, window=2, min_edge_count=1, label="toy")
    assert not G["empty"] and G["A"].shape[0] >= 5
    M = graph_metrics(G, seed_token_ids=G["docs"][0], doc_len=[3] * len(docs))
    assert not M["empty"]
    feats = item_features(G["docs"][0], M, 3, 3)
    assert feats.shape == (len(WORD_FEATURES),) and np.isfinite(feats).all()
    assert 0.0 <= feats[12] <= 1.0
    A = G["A"]
    assert abs(A - A.T).nnz == 0, "graph must be symmetric"
    empty = build_graph([["x"], ["y"]], min_df=2, window=2, min_edge_count=2)
    assert empty["empty"], "no shared vocabulary -> empty graph"
    print("selftest OK: nodes=%d edges=%d communities=%d feats=%s" %
          (M["stats"]["n_nodes"], M["stats"]["n_edges"],
           M["stats"]["n_communities"], np.round(feats[:5], 3).tolist()))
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
    print("network-capable modules in sys.modules (may be pulled in transitively "
          "by numpy/scipy; no call is made):",
          [m for m in ("socket", "urllib.request", "requests", "http.client")
           if m in sys.modules] or "none")
    return 0 if not bad else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--raw-root", default=None)
    ap.add_argument("--min-df", type=int, default=2)
    ap.add_argument("--window", type=int, default=2)
    ap.add_argument("--min-edge-count", type=int, default=1)
    ap.add_argument("--max-tokens", type=int, default=200)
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
