#!/usr/bin/env python3
"""memetic_features.py - shared, dependency-light features + transmission model.

DEFENSIVE-ONLY design notes:
  * operates on PUBLIC AGGREGATE text (public hot-search entries, public RSS
    headlines). No usernames, no user ids, no raw personal text are stored:
    collectors persist only hashed item ids + numeric features.
  * the "transmission rate" is an explicit PROXY model (documented formula), not
    an epidemiological estimate and not a prediction about real reach.
  * nothing in this module posts, writes to any network endpoint, or targets
    people/groups/campaigns.

Formula (also written into the generated docs):
    z_i = [e_i, u_i, g_i, a_i, h_i, c_i, d_i]        (each in [0,1])
      e = emotion-lexicon density     u = urgency cues
      g = identity/in-group cues      a = call-to-action cues
      h = authority cues              c = simple-causal-story cues
      d = near-duplicate template flag (1 if a near-duplicate exists in corpus)
    R_i = R0_chain * exp(w . z_i - log(mean_j exp(w . z_j)))
    w = [0.70, 0.60, 0.50, 0.35, 0.25, 0.20, 0.80]
    R0_chain = mean over public hot-search chains of (chain members - 1), capped 10
  Interpretation: R0_chain is the measured branching proxy of the collected
  aggregate corpus, and the exponential factor shifts an individual item relative
  to the corpus mean; R_i >= 1 means "at or above the corpus-average replication
  regime", NOT a real-world R0.
"""

import hashlib
import math
import re
import unicodedata

import numpy as np

# --- small public Chinese cue lexicons (generic words; no personal data) -----
LEX = {
    "emotion": ["震惊", "愤怒", "泪目", "破防", "感动", "可怕", "恐怖", "暖心",
                "骄傲", "自豪", "恶心", "心疼", "焦虑", "恐慌", "激动", "狂欢",
                "爆哭", "心碎", "惊喜", "无语", "暴怒", "悲伤", "委屈", "好笑",
                "搞笑", "笑死", "离谱", "魔幻", "绝望", "兴奋", "紧张", "担忧",
                "崩溃", "炸裂", "治愈", "温暖", "生气", "害怕", "震惊"],
    "urgency": ["紧急", "速看", "速报", "扩散", "转发", "求助", "提醒", "警惕",
                "注意", "马上", "立刻", "赶紧", "限时", "最后", "错过", "倒计时",
                "突发", "重磅", "独家", "刚刚", "快看", "别错过", "抓紧"],
    "identity": ["我们", "自己人", "同胞", "兄弟", "姐妹们", "家人们", "中国人",
                 "男性", "女性", "年轻人", "老人", "打工人", "宝妈", "学生",
                 "家长", "网友", "圈子", "群体", "立场", "阵营", "站队", "敌",
                 "叛徒", "内鬼", "卖国", "崇洋", "正义", "道德", "他们"],
    "action": ["转发", "扩散", "点赞", "评论", "关注", "收藏", "投票", "报名",
               "参与", "抵制", "举报", "支持", "分享", "呼吁", "打卡", "围观"],
    "authority": ["专家", "官方", "权威", "研究", "数据显示", "报告", "通报",
                  "公告", "警方", "法院", "医生", "教授", "媒体", "声明", "调查"],
    "causal": ["因为", "所以", "导致", "造成", "原因", "后果", "结果", "真相",
               "内幕", "背后", "操控", "阴谋", "原来", "竟然", "居然"],
}
WEIGHTS = np.array([0.70, 0.60, 0.50, 0.35, 0.25, 0.20, 0.80])
FEATURE_KEYS = ["emotion", "urgency", "identity", "action", "authority", "causal", "dup"]
R0_CHAIN_CAP = 10.0
EMOTION_LEXICON_VERSION = "2026-11-21 small public cue list (46 emotion terms, etc.)"


def log(msg):
    print("[memetic] %s" % msg, flush=True)


def normalize(text):
    t = unicodedata.normalize("NFKC", text or "")
    t = re.sub(r"https?://\S+", " ", t)
    t = re.sub(r"@[^\s@]+", " ", t)          # @mentions (public text only)
    t = re.sub(r"\s+", " ", t).strip()
    return t


def skeleton(text):
    """Structural template: mask digits/latin/dates, drop punctuation."""
    t = normalize(text)
    t = re.sub(r"\d{4}[-/年.]\d{1,2}[-/月.]\d{1,2}日?", " DATE ", t)
    t = re.sub(r"\d+", " NUM ", t)
    t = re.sub(r"[A-Za-z]+", " LAT ", t)
    t = re.sub(r"[，。！？、；：“”‘’（）()【】\[\]《》<>#\s]+", " ", t)
    return " ".join(t.split())


def char_bigrams(text):
    t = re.sub(r"\s+", "", normalize(text))
    return {t[i:i + 2] for i in range(max(0, len(t) - 1))}


def simhash64(bigrams):
    v = np.zeros(64, np.int32)
    for g in bigrams:
        h = int(hashlib.blake2b(g.encode("utf-8"), digest_size=8).hexdigest(), 16)
        for b in range(64):
            v[b] += 1 if (h >> b) & 1 else -1
    out = 0
    for b in range(64):
        if v[b] > 0:
            out |= (1 << b)
    return out


def hamming64(a, b):
    return int(bin(a ^ b).count("1"))


def density(text, words, per=100.0):
    n = len(text)
    hits = sum(text.count(w) for w in words)
    return hits / max(1, n) * per


def sat(x, k=3.0):
    """Saturating normalisation of a cue density into [0,1)."""
    return float(x / (x + k)) if x > 0 else 0.0


def item_features(text, dup_flag=0):
    t = normalize(text)
    counts = {k: sum(t.count(w) for w in ws) for k, ws in LEX.items()}
    dens = {k: counts[k] / max(1, len(t)) * 100.0 for k in LEX}
    z = [sat(dens["emotion"]), sat(dens["urgency"]), sat(dens["identity"]),
         sat(dens["action"]), sat(dens["authority"]), sat(dens["causal"]),
         float(dup_flag)]
    bg = char_bigrams(t)
    return {
        "item_hash": hashlib.sha256(t.encode("utf-8")).hexdigest()[:16],
        "chars": len(t),
        "lex_counts": counts,
        "density_per100": {k: round(v, 3) for k, v in dens.items()},
        "z": [round(v, 4) for v in z],
        "has_hashtag": bool(re.search(r"#\S+#", t)),
        "tokens_has_digit": bool(re.search(r"\d", t)),
        "template_hash": hashlib.sha256(skeleton(t).encode("utf-8")).hexdigest()[:16],
        "simhash": simhash64(bg),
        "bigram_n": len(bg),
        "_bigrams": bg,          # transient; never persisted
    }


def pairwise_simhashes(rows):
    """Return (n, n) Hamming-distance matrix for near-duplicate detection."""
    n = len(rows)
    H = np.array([[hamming64(rows[i]["simhash"], rows[j]["simhash"])
                   for j in range(n)] for i in range(n)], np.int16)
    return H


def replication_stats(rows, dist=6):
    """Near-duplicate (structural template) statistics, O(n^2) popcount."""
    n = len(rows)
    H = pairwise_simhashes(rows)
    if n <= 1:
        return {"n": n, "replication_ratio": 0.0, "mean_pair_hamming": None,
                "template_reuse_groups": 0, "max_group": 0}
    iu = np.triu_indices(n, 1)
    h = H[iu]
    near = h <= dist
    flag = np.zeros(n, bool)
    for i, j in zip(*iu):
        if H[i, j] <= dist:
            flag[i] = flag[j] = True
    # connected components over near-duplicate edges
    parent = list(range(n))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for i, j in zip(*iu):
        if H[i, j] <= dist:
            ri, rj = find(int(i)), find(int(j))
            if ri != rj:
                parent[ri] = rj
    groups = {}
    for i in range(n):
        groups.setdefault(find(i), []).append(i)
    sizes = sorted((len(v) for v in groups.values()), reverse=True)
    return {
        "n": n,
        "near_dup_pair_fraction": round(float(near.mean()), 4),
        "replication_ratio": round(float(flag.mean()), 4),
        "mean_pair_hamming": round(float(h.mean()), 2),
        "template_reuse_groups": int(sum(1 for s in sizes if s > 1)),
        "max_group": int(sizes[0]) if sizes else 0,
        "exact_skeleton_dups": int(n - len({r["template_hash"] for r in rows})),
    }


def burstiness_from_counts(counts):
    """Goh & Barabasi burstiness B=(sd-mean)/(sd+mean) over count series."""
    a = np.asarray([c for c in counts if c is not None], float)
    if a.size == 0:
        return {"B": None, "n_bins": 0}
    mu, sd = float(a.mean()), float(a.std())
    B = (sd - mu) / (sd + mu) if (sd + mu) > 0 else 0.0
    return {"B": round(B, 4), "mean": round(mu, 3), "sd": round(sd, 3),
            "n_bins": int(a.size)}


def burstiness_from_intervals(ts_ms):
    a = np.asarray(sorted(ts_ms), float)
    if a.size < 3:
        return {"B": None, "n_intervals": int(max(0, a.size - 1))}
    d = np.diff(a)
    mu, sd = float(d.mean()), float(d.std())
    B = (sd - mu) / (sd + mu) if (sd + mu) > 0 else 0.0
    return {"B": round(B, 4), "mean": round(mu, 1), "sd": round(sd, 1),
            "n_intervals": int(d.size)}


def calibrate(rows, r0_chain):
    """Fit the exponential normaliser so corpus mean R = r0_chain."""
    Z = np.array([r["z"] for r in rows], float)
    lin = Z @ WEIGHTS
    c = float(np.log(np.mean(np.exp(lin)))) if len(rows) else 0.0
    return {"w": WEIGHTS.tolist(), "r0_chain": float(r0_chain), "c": c,
            "formula": "R_i = R0_chain * exp(w.z_i - c), mean_i R_i = R0_chain"}


def r_scores(rows, calib):
    Z = np.array([r["z"] for r in rows], float)
    lin = Z @ np.array(calib["w"]) - calib["c"]
    R = calib["r0_chain"] * np.exp(lin)
    return R


def r_summary(R):
    R = np.asarray(R, float)
    if R.size == 0:
        return {}
    q = np.quantile(R, [0.1, 0.5, 0.9])
    return {"n": int(R.size), "p10": round(float(q[0]), 3),
            "p50": round(float(q[1]), 3), "p90": round(float(q[2]), 3),
            "mean": round(float(R.mean()), 3),
            "fraction_ge_1": round(float((R >= 1).mean()), 4)}


def harmlessness_check(feat, R_value):
    """Explicit defensive checklist for an internal, never-posted example."""
    z = feat["z"]
    checks = [
        ("no identity/in-group framing", z[2] == 0.0, "identity cue density = %.2f" % z[2]),
        ("no urgency cue", z[1] == 0.0, "urgency cue density = %.2f" % z[1]),
        ("no call-to-action to strangers", z[3] == 0.0, "action cue density = %.2f" % z[3]),
        ("no authority/deception claim", z[4] == 0.0, "authority cue density = %.2f" % z[4]),
        ("no simple causal-story hook", z[5] == 0.0, "causal cue density = %.2f" % z[5]),
        ("low emotional charge", z[0] < 0.35, "emotion cue density = %.2f" % z[0]),
        ("no near-duplicate template in public corpus", z[6] == 0.0,
         "duplicate-template flag = %.0f" % z[6]),
        ("modelled transmission proxy < 1", R_value < 1.0, "R_proxy = %.3f" % R_value),
    ]
    return checks


def r0_chain_from_chains(chain_sizes, cap=R0_CHAIN_CAP):
    """Mean (members-1) per chain, capped - branching proxy of the corpus."""
    vals = [min(max(0, int(s) - 1), cap) for s in chain_sizes if int(s) > 0]
    if not vals:
        return 0.0, {"n_chains": 0}
    return float(np.mean(vals)), {"n_chains": len(vals),
                                  "median_chain": float(np.median(chain_sizes)),
                                  "mean_followers": round(float(np.mean(vals)), 3)}
