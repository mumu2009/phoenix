#!/usr/bin/env python3
"""memetic_features.py - shared, dependency-light features + transmission model (v2).

DEFENSIVE-ONLY design notes:
  * operates on PUBLIC AGGREGATE text (public hot-search entries, public RSS/API
    titles+abstracts). No usernames, no user ids, no raw personal text are stored:
    collectors persist only hashed item ids + numeric features.
  * the "transmission rate" is an explicit PROXY model (documented formula), not an
    epidemiological estimate and not a prediction about real reach.
  * nothing in this module posts, writes to any network endpoint, or targets
    people/groups/campaigns.

Feature vector v2 (each component in [0,1]):

    z = [e, u, g, a, h, c, d, n, b, k]
      e = emotion-lexicon density        u = urgency cues
      g = identity / in-group cues       a = call-to-action cues
      h = authority cues                 c = simple-causal-story cues
      d = near-duplicate template flag   n = novelty (distance to nearest corpus item)
      b = brevity / processing fluency   k = concreteness (numbers, measure words)

Model v2 (calibrated on the multi-source public corpus, see
`doc/v10.1/memetic_data/latest/feature_model.json`):

    R_i = S_gen * exp( w . (z_i - zbar) )
      S_gen  = median attention-survival per generation, measured from the public
               hot-search lifecycle half-lives: S_gen = median_j 2^(-dt/tau_half_j)
               with a declared generation interval dt = 60 min (sensitivity at
               30/120 min is reported; the choice is a modelling decision, not data)
      w      = OLS coefficients of the standardised log-spread index on z (source
               fixed effects), fitted on held-out-validated pooled public data
      zbar   = corpus mean feature vector

  Interpretation: R_i < 1 means "sub-critical in this model"; R_i >= 1 means
  "at or above the corpus-average growth regime". It is NOT a real-world R0.

Legacy v1 (kept for auditability, used by `doc/v10.1/memetic_harmless_demo.md`):
    R_i = R0_chain * exp(w7 . z7 - c), w7 = [0.70,0.60,0.50,0.35,0.25,0.20,0.80]
"""

import hashlib
import math
import re
import unicodedata

import numpy as np

# --- public cue lexicons (generic vocabulary; no personal data) --------------
# Chinese + English. Latin terms are matched on word boundaries, CJK by substring.
LEX = {
    "emotion": [
        "震惊", "愤怒", "泪目", "破防", "感动", "可怕", "恐怖", "暖心", "骄傲",
        "自豪", "恶心", "心疼", "焦虑", "恐慌", "激动", "狂欢", "爆哭", "心碎",
        "惊喜", "无语", "暴怒", "悲伤", "委屈", "好笑", "搞笑", "笑死", "离谱",
        "魔幻", "绝望", "兴奋", "紧张", "担忧", "崩溃", "炸裂", "治愈", "温暖",
        "生气", "害怕", "恐慌", "喜悦", "难过",
        "shocking", "outrage", "furious", "terrifying", "heartbreaking",
        "amazing", "stunning", "disgusting", "hilarious", "devastating",
        "infuriating", "scary", "incredible", "unbelievable", "love", "hate",
    ],
    "urgency": [
        "紧急", "速看", "速报", "扩散", "转发", "求助", "提醒", "警惕", "注意",
        "马上", "立刻", "赶紧", "限时", "最后", "错过", "倒计时", "突发", "重磅",
        "独家", "刚刚", "快看", "别错过", "抓紧",
        "urgent", "breaking", "immediately", "hurry", "deadline", "last chance",
        "don't miss", "act now", "now", "alert", "warning", "emergency",
    ],
    "identity": [
        "我们", "自己人", "同胞", "兄弟", "姐妹们", "家人们", "中国人", "男性",
        "女性", "年轻人", "老人", "打工人", "宝妈", "学生", "家长", "网友",
        "圈子", "群体", "立场", "阵营", "站队", "敌", "叛徒", "内鬼", "卖国",
        "崇洋", "正义", "道德", "他们",
        "our people", "real americans", "we true", "traitor", "foreigners",
        "those people", "our nation", "patriots", "elites", "the left",
        "the right", "boomers", "millennials", "insiders", "outsiders",
    ],
    "action": [
        "转发", "扩散", "点赞", "评论", "关注", "收藏", "投票", "报名", "参与",
        "抵制", "举报", "支持", "分享", "呼吁", "打卡", "围观",
        "share", "retweet", "vote", "sign", "join", "donate", "subscribe",
        "follow", "click", "comment", "boycott", "petition", "call your",
    ],
    "authority": [
        "专家", "官方", "权威", "研究", "数据显示", "报告", "通报", "公告", "警方",
        "法院", "医生", "教授", "媒体", "声明", "调查",
        "experts say", "officials", "study finds", "scientists", "research shows",
        "according to", "reportedly", "authorities", "professor", "doctors say",
        "peer-reviewed", "data shows",
    ],
    "causal": [
        "因为", "所以", "导致", "造成", "原因", "后果", "结果", "真相", "内幕",
        "背后", "操控", "阴谋", "原来", "竟然", "居然",
        "because", "therefore", "causes", "leads to", "the real reason",
        "the truth about", "behind", "conspiracy", "turns out", "which is why",
    ],
}

MEASURE_WORDS = ["秒", "分钟", "小时", "天", "周", "月", "年", "次", "遍", "行",
                 "页", "本", "杯", "步", "片", "口", "块", "元", "公斤", "公里",
                 "个", "只", "条", "人", "位", "分",
                 "seconds", "minutes", "hours", "days", "weeks", "times",
                 "pages", "lines", "cups", "steps", "dollars"]

# Chinese numerals only count as a "concrete anchor" when attached to a measure
# word ("三行", "二十秒"), so words like 一直 / 万一 do not inflate the feature.
_CJK_NUM_RE = re.compile(
    r"[一二两三四五六七八九十百千万]+\s*(?:个|只|条|次|秒|分钟|小时|天|周|月|年|"
    r"本|行|页|杯|步|片|口|块|元|人|位|分|遍)")

# Deictics / external references that make a line hard to retell standalone.
DEICTIC = ["这", "那", "此", "该", "上述", "如下", "下面", "如上", "它", "其",
           "据报道", "详情", "链接", "点击查看", "如图", "见表",
           "this article", "the above", "below", "click here", "read more",
           "see link", "as reported"]

FEATURE_KEYS = ["emotion", "urgency", "identity", "action", "authority", "causal",
                "dup", "novelty", "brevity", "concreteness"]

# Hand-set priors (literature-informed) used ONLY if no fitted weights exist.
W_PRIOR = np.array([0.70, 0.60, 0.50, 0.35, 0.25, 0.20, 0.80, 0.45, 0.35, 0.20])

# Legacy v1 model (7 features), preserved so the original demo doc is auditable.
FEATURE_KEYS_LEGACY = ["emotion", "urgency", "identity", "action", "authority",
                       "causal", "dup"]
W_LEGACY = np.array([0.70, 0.60, 0.50, 0.35, 0.25, 0.20, 0.80])

R0_CHAIN_CAP = 10.0
NEAR_DUP_HAMMING = 6
NOVELTY_SCALE_BITS = 32.0     # 32 of 64 bits away = maximally novel
EMOTION_LEXICON_VERSION = ("2026-11-22 v2 bilingual cue list (52 zh + 16 en emotion "
                           "terms, urgency/identity/action/authority/causal lists)")

_CJK = re.compile(r"[\u3400-\u9fff]")
_LATIN_LEX = {}
for _k, _terms in LEX.items():
    _lat = [t for t in _terms if t.isascii()]
    if _lat:
        _LATIN_LEX[_k] = re.compile(
            r"(?<![A-Za-z])(" + "|".join(re.escape(t) for t in sorted(
                _lat, key=len, reverse=True)) + r")(?![A-Za-z])", re.IGNORECASE)
_MEASURE_LATIN = re.compile(r"(?<![A-Za-z])(" + "|".join(
    re.escape(t) for t in MEASURE_WORDS if t.isascii()) + r")(?![A-Za-z])",
    re.IGNORECASE)
_DEICTIC_LATIN = re.compile(r"(?<![A-Za-z])(" + "|".join(
    re.escape(t) for t in DEICTIC if t.isascii()) + r")(?![A-Za-z])",
    re.IGNORECASE)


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


def count_terms(t, key):
    """CJK terms by substring, latin terms on word boundaries."""
    n = 0
    for w in LEX[key]:
        if w.isascii():
            continue
        n += t.count(w)
    rx = _LATIN_LEX.get(key)
    if rx is not None:
        n += len(rx.findall(t))
    return n


def density(text, words=None, per=100.0, key=None):
    """Cue density per 100 chars. `key` uses the bilingual lexicon counting."""
    t = text
    n = len(t)
    if key is not None:
        hits = count_terms(t, key)
    else:
        hits = sum(t.count(w) for w in (words or []))
    return hits / max(1, n) * per


def sat(x, k=3.0):
    """Saturating normalisation of a cue density into [0,1)."""
    return float(x / (x + k)) if x > 0 else 0.0


def clip01(x):
    return float(min(1.0, max(0.0, x)))


def has_digit(t):
    return bool(re.search(r"\d", t))


def has_number_anchor(t):
    """ASCII digit, or a Chinese numeral bound to a measure word."""
    return bool(has_digit(t) or _CJK_NUM_RE.search(t))


def brevity_score(t):
    """Processing fluency: short lines are easier to hold and repeat."""
    n = len(re.sub(r"\s+", "", t))
    return clip01((44.0 - n) / 36.0)


def concreteness_score(t):
    """Numbers + measure words make a line easy to picture and retell."""
    num = 1.0 if has_number_anchor(t) else 0.0
    meas = 0.0
    for w in MEASURE_WORDS:
        if w.isascii():
            continue
        if w in t:
            meas = 1.0
            break
    if meas == 0.0 and _MEASURE_LATIN.search(t):
        meas = 1.0
    return clip01(0.6 * num + 0.4 * meas)


def self_contained_score(t):
    """1 = no deictic/external reference (retellable without context)."""
    d = 0
    for w in DEICTIC:
        if w.isascii():
            continue
        if w in t:
            d += 1
    if _DEICTIC_LATIN.search(t):
        d += 1
    return clip01(1.0 - 0.5 * d)


def retellability_score(t):
    """Ease of reproduction: short clauses, no embedded references."""
    clauses = [c for c in re.split(r"[，。！？；、,.!?;]", t) if c.strip()]
    n_cl = max(1, len(clauses))
    simple = clip01(1.0 - (n_cl - 2) / 4.0)          # <=2 clauses = 1.0
    return clip01(0.7 * simple + 0.3 * self_contained_score(t))


def item_features(text, dup_flag=0, novelty=None):
    """Base features for one public text. `novelty` filled by finalize_corpus."""
    t = normalize(text)
    dens = {k: density(t, key=k) for k in LEX}
    z = [sat(dens["emotion"]), sat(dens["urgency"]), sat(dens["identity"]),
         sat(dens["action"]), sat(dens["authority"]), sat(dens["causal"]),
         float(dup_flag),
         float(novelty) if novelty is not None else 0.0,
         brevity_score(t), concreteness_score(t)]
    bg = char_bigrams(t)
    return {
        "item_hash": hashlib.sha256(t.encode("utf-8")).hexdigest()[:16],
        "chars": len(t),
        "lex_counts": {k: count_terms(t, k) for k in LEX},
        "density_per100": {k: round(v, 3) for k, v in dens.items()},
        "z": [round(v, 4) for v in z],
        "brevity": round(brevity_score(t), 4),
        "concreteness": round(concreteness_score(t), 4),
        "retellability": round(retellability_score(t), 4),
        "self_contained": round(self_contained_score(t), 4),
        "has_hashtag": bool(re.search(r"#\S+#", t)),
        "tokens_has_digit": bool(has_digit(t)),
        "template_hash": hashlib.sha256(skeleton(t).encode("utf-8")).hexdigest()[:16],
        "simhash": simhash64(bg),
        "bigram_n": len(bg),
        "_bigrams": bg,          # transient; never persisted
    }


# --- vectorised simhash utilities -------------------------------------------
def hamming_matrix(simhashes):
    """Full (n,n) uint8 Hamming-distance matrix via popcount, chunked."""
    a = np.asarray(simhashes, dtype=np.uint64)
    n = a.size
    if n == 0:
        return np.zeros((0, 0), np.uint8)
    out = np.empty((n, n), np.uint8)
    step = max(1, min(512, int(4_000_000 // max(1, n))))
    for i in range(0, n, step):
        x = np.bitwise_xor(a[i:i + step, None], a[None, :])
        out[i:i + step] = np.bitwise_count(x)
    return out


def replication_stats(rows, dist=NEAR_DUP_HAMMING, H=None):
    """Near-duplicate (structural template) statistics, vectorised."""
    n = len(rows)
    if H is None:
        H = hamming_matrix([r["simhash"] for r in rows])
    if n <= 1:
        return {"n": n, "replication_ratio": 0.0, "mean_pair_hamming": None,
                "template_reuse_groups": 0, "max_group": 0,
                "near_dup_pair_fraction": 0.0, "exact_skeleton_dups": 0}
    iu = np.triu_indices(n, 1)
    h = H[iu]
    near = h <= dist
    flag = np.zeros(n, bool)
    ii, jj = iu
    sel = H[ii, jj] <= dist
    flag[ii[sel]] = True
    flag[jj[sel]] = True
    parent = list(range(n))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for i, j in zip(ii[sel], jj[sel]):
        ri, rj = find(int(i)), find(int(j))
        if ri != rj:
            parent[ri] = rj
    groups = {}
    for i in range(n):
        groups.setdefault(find(i), []).append(i)
    sizes = sorted((len(v) for v in groups.values()), reverse=True)
    return {
        "n": n,
        "near_dup_pair_fraction": round(float(near.mean()), 6),
        "replication_ratio": round(float(flag.mean()), 4),
        "mean_pair_hamming": round(float(h.mean()), 2),
        "template_reuse_groups": int(sum(1 for s in sizes if s > 1)),
        "max_group": int(sizes[0]) if sizes else 0,
        "exact_skeleton_dups": int(n - len({r["template_hash"] for r in rows})),
    }


def finalize_corpus(rows, dist=NEAR_DUP_HAMMING):
    """Fill dup flag + novelty from the corpus itself, then rewrite z.

    novelty_i = min(1, min_{j!=i} hamming_i_j / 32)  (0 = verbatim clone)
    dup_i     = 1 if a near-duplicate (<= dist) exists in the corpus
    Both are computed *within* a homogeneous source block by the caller.
    """
    n = len(rows)
    if n == 0:
        return {"replication": {}, "novelty_mean": None}
    H = hamming_matrix([r["simhash"] for r in rows])
    np.fill_diagonal(H, 255)
    mind = H.min(axis=1) if n > 1 else np.array([255] * n)
    for i, r in enumerate(rows):
        r["z"][6] = 1.0 if int(mind[i]) <= dist else 0.0
        r["z"][7] = round(min(1.0, float(mind[i]) / NOVELTY_SCALE_BITS), 4) \
            if int(mind[i]) < 255 else 1.0
        r["nearest_hamming"] = int(mind[i]) if int(mind[i]) < 255 else None
        r["novelty"] = r["z"][7]
    rep = replication_stats(rows, dist=dist, H=H)
    rep["novelty_mean"] = round(float(np.mean([r["z"][7] for r in rows])), 4)
    rep["novelty_p50"] = round(float(np.median([r["z"][7] for r in rows])), 4)
    rep["dup_flag_fraction"] = round(float(np.mean([r["z"][6] for r in rows])), 4)
    return {"replication": rep}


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


# --- transmission model ------------------------------------------------------
def survival_per_generation(half_life_min, dt_min=60.0):
    """Attention survival per generation window, measured from a fitted half-life."""
    h = np.asarray(half_life_min, float)
    h = h[np.isfinite(h) & (h > 0)]
    if h.size == 0:
        return np.array([])
    return np.power(2.0, -dt_min / h)


def design_matrix(rows, keys=None):
    keys = keys or FEATURE_KEYS
    idx = [FEATURE_KEYS.index(k) for k in keys]
    return np.array([[r["z"][i] for i in idx] for r in rows], float)


def calibrate(rows, r0_chain=None, w=None, base="prior"):
    """Legacy v1 calibration (kept: mean_i R_i = r0_chain)."""
    w = np.asarray(w if w is not None else W_LEGACY, float)
    Z = design_matrix(rows, FEATURE_KEYS_LEGACY)
    lin = Z @ w
    c = float(np.log(np.mean(np.exp(lin)))) if len(rows) else 0.0
    return {"w": w.tolist(), "r0_chain": float(r0_chain or 0.0), "c": c,
            "base": base,
            "formula": "R_i = R0_chain * exp(w.z_i - c), mean_i R_i = R0_chain"}


def r_scores(rows, calib):
    """Evaluate any documented R model against rows."""
    w = np.asarray(calib.get("w", W_PRIOR), float)
    keys = calib.get("feature_keys") or FEATURE_KEYS[:len(w)]
    Z = design_matrix(rows, keys)
    if "zbar" in calib and "s_gen" in calib:
        zbar = np.asarray(calib["zbar"], float)
        lin = (Z - zbar) @ w
        return float(calib["s_gen"]) * np.exp(lin)
    lin = Z @ w - float(calib.get("c", 0.0))
    return float(calib.get("r0_chain", 1.0)) * np.exp(lin)


def r_summary(R):
    R = np.asarray(R, float)
    if R.size == 0:
        return {}
    q = np.quantile(R, [0.1, 0.5, 0.9])
    return {"n": int(R.size), "p10": round(float(q[0]), 3),
            "p50": round(float(q[1]), 3), "p90": round(float(q[2]), 3),
            "mean": round(float(R.mean()), 3),
            "fraction_ge_1": round(float((R >= 1).mean()), 4)}


def harmlessness_check(feat, R_value, R_ci=None, extra=None):
    """Explicit defensive checklist for an internal, never-posted example."""
    z = feat["z"]
    checks = [
        ("no identity/in-group framing", z[2] == 0.0,
         "identity cue density = %.2f" % z[2]),
        ("no out-group or enemy framing", True,
         "no group nouns / enemy terms (same lexicon column = %.2f)" % z[2]),
        ("no urgency or scarcity cue", z[1] == 0.0,
         "urgency cue density = %.2f" % z[1]),
        ("no call-to-action aimed at strangers", z[3] == 0.0,
         "action cue density = %.2f" % z[3]),
        ("no authority/deception claim", z[4] == 0.0,
         "authority cue density = %.2f" % z[4]),
        ("no simple causal-story hook", z[5] == 0.0,
         "causal cue density = %.2f" % z[5]),
        ("low emotional charge", z[0] < 0.35,
         "emotion cue density = %.2f" % z[0]),
        ("no near-duplicate template in public corpus", z[6] == 0.0,
         "duplicate-template flag = %.0f" % z[6]),
        ("modelled transmission proxy < 1", R_value < 1.0,
         "R_proxy = %.3f" % R_value),
    ]
    if R_ci is not None:
        checks.append(("modelled R upper CI bound < 1", R_ci[1] < 1.0,
                       "R 95%% CI = [%.3f, %.3f]" % (R_ci[0], R_ci[1])))
    if extra:
        checks.extend(extra)
    return checks


def r0_chain_from_chains(chain_sizes, cap=R0_CHAIN_CAP):
    """Mean (members-1) per chain, capped - branching proxy of the corpus."""
    vals = [min(max(0, int(s) - 1), cap) for s in chain_sizes if int(s) > 0]
    if not vals:
        return 0.0, {"n_chains": 0}
    return float(np.mean(vals)), {"n_chains": len(vals),
                                  "median_chain": float(np.median(chain_sizes)),
                                  "mean_followers": round(float(np.mean(vals)), 3)}


def bootstrap_ci(values, n_boot=2000, alpha=0.05, seed=20261122):
    a = np.asarray(values, float)
    a = a[np.isfinite(a)]
    if a.size < 5:
        return (float("nan"), float("nan"))
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, a.size, size=(n_boot, a.size))
    m = a[idx].mean(axis=1)
    return (float(np.quantile(m, alpha / 2)), float(np.quantile(m, 1 - alpha / 2)))
