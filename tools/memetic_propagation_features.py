#!/usr/bin/env python3
"""memetic_propagation_features.py - build the pre-registered feature blocks.

OFFLINE ONLY.  CPU.  No network.  No production code.  No git.

Reads : doc/v10.1/memetic_data/propagation/panel.parquet
Writes: doc/v10.1/memetic_data/propagation/features_{ep1,ep2,s2}.npz
        doc/v10.1/memetic_data/propagation/features_meta.json

Protocol: doc/v10.1/memetic_propagation_prereg_v2.md (sha256 recorded in
prereg.sha256).  Feature blocks frozen there:
    C  surface content (14)
    K  cue: lexicons (8 groups x count+binary = 16)
    T  tok: 200 char-bigram indicators
    G  wg: 10 word-graph features (corpus stats from TRAIN items only)
    P  platform / exposure
    F  propagation structure / history
No target-side information is used: the gap to the next observation is used only
to normalise the target, never as a predictor.
"""
import hashlib
import json
import os
import re
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROP = os.path.join(ROOT, "doc", "v10.1", "memetic_data", "propagation")
SEED = 20261125

CUT_EP1 = pd.Timestamp("2026-11-20")   # train: predict-date <  cut
CUT_EP2 = pd.Timestamp("2026-11-16")
CUT_S2 = pd.Timestamp("2026-11-09")
N_TOK = 200
N_WG_NODES = 300
WG_MIN_DF = 20          # bigram must appear in >= 20 train items to be a token
WG_EDGE_MIN = 3         # edge if co-occurrence in >= 3 train items

# ---------------------------------------------------------------------------
# cue: lexicons -- hand-written stand-ins, NOT a Chinese meme extractor.
# Every feature derived from these is prefixed cue: (pre-registration s4).
# ---------------------------------------------------------------------------
CUES = {
    "emo": ["震惊", "震怒", "愤怒", "暴怒", "崩溃", "泪目", "破防", "窒息", "离谱",
            "无语", "笑哭", "心疼", "恐怖", "可怕", "惊呆", "傻眼", "上头", "心酸",
            "暖心", "感动", "尴尬", "抓狂", "恐慌", "焦虑", "绝望", "狂喜", "炸裂"],
    "act": ["速看", "快看", "一定要", "千万别", "赶紧", "记得", "收藏", "注意",
            "警惕", "教你", "别再", "马上", "立刻", "抓紧", "学会", "试试",
            "必备", "必看", "请", "务必", "建议"],
    "cur": ["为什么", "怎么", "到底", "真相", "原来", "竟然", "居然", "没想到",
            "背后", "原因", "是什么", "如何", "凭什么", "谁在", "揭秘", "内幕",
            "意味着什么", "有多", "能否"],
    "sup": ["最", "第一", "首次", "首个", "唯一", "历史", "顶级", "空前", "罕见",
            "首次出现", "之最", "破纪录", "全网", "顶流"],
    "conf": ["不", "没", "别", "拒", "怒", "怼", "反转", "争议", "回应", "辟谣",
             "质疑", "打脸", "翻车", "冲突", "对立", "骂", "吵", "分裂", "抵制"],
    "id": ["我们", "他们", "90后", "00后", "打工人", "女生", "男生", "年轻人",
           "家长", "学生", "老师", "医生", "程序员", "宝妈", "老人", "孩子",
           "中国人", "网友", "普通人"],
    "time": ["今天", "今日", "刚刚", "现在", "明天", "昨天", "年底", "最后",
             "已经", "终于", "即将", "今年", "本月", "本周", "凌晨", "深夜",
             "一小时", "秒"],
    "num": ["一", "二", "三", "四", "五", "六", "七", "八", "九", "十", "百",
            "千", "万", "亿", "零", "两"],
}

CJK = re.compile(r"[\u4e00-\u9fff]")
DIGIT = re.compile(r"[0-9０-９]")
PUNCT = re.compile(r"[，。！？、；：“”‘’（）《》【】…—\-·,.!?;:\"'()\[\]<>/\\|~`@#$%^&*+=_]")
LATIN = re.compile(r"[A-Za-z]")
BIGRAM_STOP = set(" \t\n")


def log(m):
    print("[prop-feat] %s" % m, flush=True)


# ---------------------------------------------------------------------------
# text features
# ---------------------------------------------------------------------------
def surface_features(texts):
    rows = []
    for t in texts:
        n = len(t)
        cjk = len(CJK.findall(t))
        rows.append([
            n, np.log1p(n), len(DIGIT.findall(t)), len(PUNCT.findall(t)),
            len(LATIN.findall(t)), cjk / max(n, 1),
            1.0 if "？" in t or "?" in t else 0.0,
            1.0 if "！" in t or "!" in t else 0.0,
            1.0 if any(q in t for q in "“”「」\"'") else 0.0,
            1.0 if any(q in t for q in "【】[]") else 0.0,
            1.0 if any(q in t for q in "，、,;；") else 0.0,
            1.0 if any(q in t for q in "：:") else 0.0,
            1.0 if " " in t else 0.0,
            1.0 if re.search(r"[一二三四五六七八九十百千万亿零两0-9]", t) else 0.0,
        ])
    names = ["n_chars", "log_n_chars", "n_digits", "n_punct", "n_latin",
             "frac_cjk", "has_q", "has_excl", "has_quote", "has_bracket",
             "has_comma", "has_colon", "has_space", "has_numeral"]
    return np.asarray(rows, dtype=np.float64), names


def cue_features(texts):
    rows, names = [], []
    for g in CUES:
        names += ["cue:%s_count" % g, "cue:%s_bin" % g]
    for t in texts:
        r = []
        for g, words in CUES.items():
            c = sum(t.count(w) for w in words)
            r += [float(c), 1.0 if c > 0 else 0.0]
        rows.append(r)
    return np.asarray(rows, dtype=np.float64), names


def bigrams(t):
    t = "".join(ch for ch in t if ch not in BIGRAM_STOP)
    return {t[i:i + 2] for i in range(len(t) - 1)}


def token_block(texts, train_mask):
    """top-N_TOK char bigrams by TRAIN document frequency; binary indicators."""
    from collections import Counter
    df = Counter()
    sets = [bigrams(t) for t in texts]
    for s, tr in zip(sets, train_mask):
        if tr:
            for b in s:
                df[b] += 1
    cand = [(b, c) for b, c in df.items() if c >= WG_MIN_DF]
    cand.sort(key=lambda x: (-x[1], x[0]))
    vocab = [b for b, _ in cand[:N_TOK]]
    idx = {b: i for i, b in enumerate(vocab)}
    X = np.zeros((len(texts), len(vocab)), dtype=np.float64)
    for i, s in enumerate(sets):
        for b in s:
            j = idx.get(b)
            if j is not None:
                X[i, j] = 1.0
    return X, ["tok:%s" % b for b in vocab], vocab


def graph_block(texts, train_mask, vocab):
    """wg: word-graph features; graph built on TRAIN items only."""
    n = len(texts)
    names = ["wg:n_nodes", "wg:n_edges", "wg:edge_node_ratio",
             "wg:hub_exposure", "wg:max_degree", "wg:mean_degree",
             "wg:mean_clustering", "wg:max_core", "wg:mean_idf",
             "wg:density"]
    X = np.zeros((n, len(names)), dtype=np.float64)
    if len(vocab) < 3:
        return X, names
    idx = {b: i for i, b in enumerate(vocab)}
    V = len(vocab)
    B = np.zeros((n, V), dtype=np.float64)
    for i, t in enumerate(texts):
        for b in bigrams(t):
            j = idx.get(b)
            if j is not None:
                B[i, j] = 1.0
    Btr = B[train_mask]
    co = Btr.T @ Btr
    A = (co >= WG_EDGE_MIN).astype(np.float64)
    np.fill_diagonal(A, 0.0)
    deg = A.sum(1)
    tot_deg = deg.sum()
    # local clustering
    A2 = A @ A
    tri = (A * A2).sum(1)          # 2 * triangles per node
    denom = deg * (deg - 1.0)
    clust = np.where(denom > 0, tri / np.maximum(denom, 1e-9), 0.0)
    # degenerate k-core
    core = np.zeros(V, dtype=np.int64)
    alive = deg.copy()
    k = 0
    while True:
        k += 1
        changed = True
        while changed:
            changed = False
            keep = (alive >= k) | (core >= k)
            newalive = np.where(keep, alive, 0.0)
            if not np.array_equal(newalive, alive):
                alive, changed = newalive, True
        members = alive >= k
        if members.sum() == 0:
            break
        core[members] = k
    idf = -np.log(np.maximum(Btr.mean(0), 1e-12))
    for i in range(n):
        nodes = B[i] > 0
        m = int(nodes.sum())
        if m == 0:
            continue
        sub = A[np.ix_(nodes, nodes)]
        e = sub.sum() / 2.0
        d = deg[nodes]
        X[i] = [m, e, e / max(m, 1), (d.sum() / max(tot_deg, 1e-9)),
                d.max(), d.mean(), clust[nodes].mean(), core[nodes].max(),
                idf[nodes].mean(), (2 * e) / max(m * (m - 1.0), 1.0)]
    return X, names


# ---------------------------------------------------------------------------
# panel -> pair table
# ---------------------------------------------------------------------------
def pairs_table(panel):
    p = panel[panel["board"].isin(["fanqie_rank", "modelscope_datasets",
                                   "douyin_hot"])].copy()
    p = p.sort_values(["board", "item_id", "date"])
    g = p.groupby(["board", "item_id"], sort=False)
    p["next_date"] = g["date"].shift(-1)
    p["next_v"] = g["primary"].shift(-1)
    p["dt"] = (p["next_date"] - p["date"]).dt.days
    p["step"] = g.cumcount()
    p["prev_v"] = g["primary"].shift(1)
    p["prev_r"] = (np.log(p["primary"].where(p["primary"] > 0))
                   - np.log(p["prev_v"].where(p["prev_v"] > 0))) / \
                  (p["date"] - p["date"].shift(1)).dt.days
    p["first_date"] = g["date"].transform("min")
    p["v_first"] = g["primary"].transform("first")
    p = p.dropna(subset=["next_v"])
    p = p[(p["primary"] > 0) & (p["next_v"] > 0) & (p["dt"] <= 3)].copy()
    p["r"] = np.log(p["next_v"] / p["primary"]) / p["dt"]
    p["absr"] = p["r"].abs()
    n_before = len(p)
    p = p[p["absr"] <= 1.0].copy()
    log("pairs: %d kept, %d dropped by |r|>1 validity rule"
        % (len(p), n_before - len(p)))
    return p


def history_features(pt):
    """Rates of strictly earlier steps for the same item (known at time t)."""
    q = pt.sort_values(["board", "item_id", "date"]).reset_index(drop=True)
    g = q.groupby(["board", "item_id"], sort=False)["r"]
    prev_r = g.shift(1)
    mean_r = g.transform(lambda s: s.shift(1).expanding().mean())
    frac_pos = g.transform(
        lambda s: (s > 0).astype(float).shift(1).expanding().mean())
    return (prev_r.to_numpy(dtype=float), mean_r.to_numpy(dtype=float),
            frac_pos.to_numpy(dtype=float))


def build_endpoint(pt, name, cut, extra=None):
    pt = pt.sort_values(["board", "item_id", "date"]).reset_index(drop=True)
    tr_mask = (pt["date"] < cut).to_numpy()
    texts = pt["text"].tolist()
    C, nC = surface_features(texts)
    K, nK = cue_features(texts)
    T, nT, vocab = token_block(texts, tr_mask)
    G, nG = graph_block(texts, tr_mask, vocab)

    # ---- P: platform / exposure (train-only levels) ----
    boards = ["douyin_hot", "fanqie_rank", "modelscope_datasets"]
    Bo = np.zeros((len(pt), 3))
    for j, b in enumerate(boards):
        Bo[:, j] = (pt["board"] == b).to_numpy().astype(float)
    lv = np.log(pt["primary"].to_numpy())
    rank = pt["rank"].to_numpy(dtype=float)
    has_rank = (~np.isnan(rank)).astype(float)
    base_rank = rank[tr_mask] if tr_mask.any() else rank
    fill = np.nanmedian(base_rank) if np.isfinite(base_rank).any() else 0.0
    rank_f = np.where(np.isnan(rank), fill, rank)
    meta = pt["meta"].fillna("").astype(str)
    top = meta[tr_mask].value_counts().head(12).index.tolist() if tr_mask.any() \
        else meta.value_counts().head(12).index.tolist()
    Mo = np.zeros((len(pt), len(top) + 1))
    for j, m in enumerate(top):
        Mo[:, j] = (meta == m).to_numpy().astype(float)
    Mo[:, -1] = (~meta.isin(top)).to_numpy().astype(float)
    dow = pt["date"].dt.dayofweek.to_numpy(dtype=float)
    wk = (dow >= 5).astype(float)
    inter = Bo * lv[:, None]
    P = np.hstack([Bo, lv[:, None], rank_f[:, None], has_rank[:, None], Mo,
                   dow[:, None], wk[:, None], inter])
    nP = (["P:board_%s" % b for b in boards] +
          ["P:ln_v", "P:rank", "P:has_rank"] +
          ["P:meta_%s" % m for m in top] + ["P:meta_other"] +
          ["P:dow", "P:is_weekend"] +
          ["P:board_x_lnv_%s" % b for b in boards])

    # ---- F: propagation structure / history ----
    age = (pt["date"] - pt["first_date"]).dt.days.to_numpy(dtype=float)
    nobs = (pt.groupby(["board", "item_id"], sort=False).cumcount()
            .to_numpy(dtype=float) + 1.0)
    prev_r_raw, mean_r_raw, frac_pos_raw = history_features(pt)
    has_prev = (~np.isnan(prev_r_raw)).astype(float)
    prev_r = np.nan_to_num(prev_r_raw)
    mean_r = np.nan_to_num(mean_r_raw)
    frac_pos = np.nan_to_num(frac_pos_raw)
    dlog = np.log(pt["primary"].to_numpy() / pt["v_first"].to_numpy())
    sec = pt["secondary"].to_numpy(dtype=float)
    has_sec = (~np.isnan(sec)).astype(float)
    secr = np.where(has_sec > 0, sec / pt["primary"].to_numpy(), 0.0)
    is_first = (nobs <= 1).astype(float)
    F = np.column_stack([age, nobs, dlog, prev_r, has_prev, mean_r, frac_pos,
                         secr, has_sec, is_first])
    nF = ["F:age_days", "F:n_obs_so_far", "F:dlog_v", "F:prev_r",
          "F:has_prev", "F:mean_r_so_far", "F:frac_pos_so_far",
          "F:sec_over_primary", "F:has_secondary", "F:is_first_obs"]

    y = pt["r"].to_numpy(dtype=float)
    y_level = np.log(pt["next_v"].to_numpy(dtype=float))
    out = dict(C=C, K=K, T=T, G=G, P=P, F=F, y=y, y_level=y_level,
               dt=pt["dt"].to_numpy(dtype=np.int64),
               train=tr_mask.astype(np.int8),
               date_idx=pt["date"].values.astype("datetime64[D]").astype(np.int64),
               board=np.array([boards.index(b) for b in pt["board"]]),
               names=json.dumps({"C": nC, "K": nK, "T": nT, "G": nG,
                                 "P": nP, "F": nF}, ensure_ascii=False),
               item_id=pt["item_id"].astype(str).to_numpy(),
               text=pt["text"].astype(str).to_numpy())
    if extra is not None:
        out.update(extra)
    np.savez_compressed(os.path.join(PROP, "features_%s.npz" % name), **out)
    log("%s: n=%d train=%d test=%d  blocks C%d K%d T%d G%d P%d F%d"
        % (name, len(y), int(tr_mask.sum()), int((~tr_mask).sum()),
           C.shape[1], K.shape[1], T.shape[1], G.shape[1], P.shape[1], F.shape[1]))
    return {"endpoint": name, "n": int(len(y)),
            "n_train": int(tr_mask.sum()), "n_test": int((~tr_mask).sum()),
            "dims": {"C": C.shape[1], "K": K.shape[1], "T": T.shape[1],
                     "G": G.shape[1], "P": P.shape[1], "F": F.shape[1]},
            "y_mean": float(y.mean()), "y_sd": float(y.std()),
            "n_items": int(pt["item_id"].nunique())}


def main():
    panel = pd.read_parquet(os.path.join(PROP, "panel.parquet"))
    pt = pairs_table(panel)
    pt = pt.sort_values(["board", "item_id", "date"]).reset_index(drop=True)

    info = {}
    info["ep1"] = build_endpoint(pt[pt["board"] == "fanqie_rank"],
                                 "ep1", CUT_EP1)
    info["ep2"] = build_endpoint(pt, "ep2", CUT_EP2)

    # cold-start mask for EP1 (item first seen on/after the EP1 test cut)
    f = pt[pt["board"] == "fanqie_rank"]
    cold = (f["first_date"] >= CUT_EP1).to_numpy().astype(np.int8)
    d = dict(np.load(os.path.join(PROP, "features_ep1.npz"), allow_pickle=True))
    d["cold"] = cold
    np.savez_compressed(os.path.join(PROP, "features_ep1.npz"), **d)
    info["ep1"]["n_cold_test"] = int(((d["train"] == 0) & (cold == 1)).sum())

    # ---- S2: douyin next-day persistence ----
    p = panel[panel["board"] == "douyin_hot"].copy()
    p = p.sort_values(["item_id", "date"])
    g = p.groupby("item_id", sort=False)
    nd = g["date"].shift(-1)
    p["reapp"] = ((nd - p["date"]).dt.days == 1).astype(float)
    p["first_date"] = g["date"].transform("min")
    p["step"] = g.cumcount()
    p["prev_v"] = g["primary"].shift(1)
    p["v_first"] = g["primary"].transform("first")
    p = p.sort_values(["item_id", "date"]).reset_index(drop=True)
    tr = (p["date"] < CUT_S2).to_numpy()
    texts = p["text"].tolist()
    C, nC = surface_features(texts)
    K, nK = cue_features(texts)
    T, nT, vocab = token_block(texts, tr)
    G, nG = graph_block(texts, tr, vocab)
    y = p["reapp"].to_numpy(dtype=float)
    np.savez_compressed(
        os.path.join(PROP, "features_s2.npz"),
        C=C, K=K, T=T, G=G, y=y, train=tr.astype(np.int8),
        date_idx=p["date"].values.astype("datetime64[D]").astype(np.int64),
        names=json.dumps({"C": nC, "K": nK, "T": nT, "G": nG},
                         ensure_ascii=False),
        item_id=p["item_id"].astype(str).to_numpy(),
        text=p["text"].astype(str).to_numpy())
    info["s2"] = {"endpoint": "s2_douyin_persistence", "n": int(len(y)),
                  "n_train": int(tr.sum()), "n_test": int((~tr).sum()),
                  "base_rate": float(y.mean()),
                  "pos_test": int(y[~tr].sum()),
                  "dims": {"C": C.shape[1], "K": K.shape[1],
                           "T": T.shape[1], "G": G.shape[1]}}
    log("s2: n=%d train=%d test=%d base_rate=%.4f"
        % (len(y), tr.sum(), (~tr).sum(), y.mean()))

    # ---- sub-day (6-7 h) rate, the only sub-daily pairs in the source ----
    subday = {}
    sp = os.path.join(PROP, "panel_subday.parquet")
    if os.path.exists(sp):
        sd = pd.read_parquet(sp)
        subday = {"rows": int(len(sd)),
                  "days": int(sd["date"].nunique()),
                  "boards": sd["board"].value_counts().to_dict()}
        sd2 = sd.groupby(["board", "date"])["snapshot"].agg(["min", "max"])
        gaps = (sd2["max"] - sd2["min"]).dt.total_seconds() / 3600.0
        subday["gaps_hours"] = sorted(round(float(x), 2) for x in gaps.unique())
    info["subday"] = subday

    import datetime
    info["prereg_sha256"] = json.load(
        open(os.path.join(PROP, "prereg.sha256"), encoding="utf-8"))["sha256"]
    info["generated_utc"] = datetime.datetime.now(
        datetime.timezone.utc).isoformat()
    info["feature_script_sha256"] = hashlib.sha256(
        open(os.path.abspath(__file__), "rb").read()).hexdigest()
    with open(os.path.join(PROP, "features_meta.json"), "w",
              encoding="utf-8") as fh:
        json.dump(info, fh, ensure_ascii=False, indent=1)
    log("wrote features_meta.json")


if __name__ == "__main__":
    sys.exit(main())
