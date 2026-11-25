#!/usr/bin/env python3
"""memetic_propagation_gen.py - generation-guidance demo for the propagation
model (pre-registration s7).

OFFLINE ONLY.  CPU.  No network.  No production code.  No git.

What it does
  1. refits the pre-registered EP1 models (FULL = P+F+C+K+T+G, and the auxiliary
     content-only C+K model) on the EP1 train window;
  2. scores 50 candidate texts in a FIXED platform context, so that every
     difference between two scores is a content difference;
  3. reports the predicted-rate distribution and the total spread of the content
     contribution (how far any text edit could possibly move the prediction);
  4. applies 5 hand edits and reports before/after predicted rate against the
     pre-registered usefulness gate (|delta| > 1 SE of the test residual).

Text provenance (stated per line in the output JSON):
  * `project`  - the 8 candidate lines already in the repository
                 (tools/memetic_demo_highR.py CANDIDATES, rendered there on
                 2026-11-22).  These are the only LLM/author-written meme
                 candidates that exist in-repo.
  * `rendered` - 42 lines emitted offline by this file's frame renderer, which
                 fills the project's subject/act/cue slot grammar
                 (memetic_frame.hpp's "one frame = a set of meme hits" idea,
                 rendered as text).  They are NOT model output; they exist so
                 that the demo has n=50 and are labelled as such everywhere.
"""
import json
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
PROP = os.path.join(ROOT, "doc", "v10.1", "memetic_data", "propagation")
import memetic_propagation_features as F  # noqa: E402

SEED = 20261125
BOARD = "fanqie_rank"


# ---------------------------------------------------------------------------
# 50 candidate texts
# ---------------------------------------------------------------------------
PROJECT_LINES = [
    ("洗手二十秒，指缝也要到。", "hygiene"),
    ("睡前把手机放远一点。", "sleep hygiene"),
    ("今天走两站路。", "exercise"),
    ("喝口水，再回消息。", "self-care"),
    ("把明天要穿的衣服先摆好。", "routine"),
    ("先写一行，剩下的明天再说。", "writing"),
    ("刷牙时顺便踮脚三十下。", "micro-exercise"),
    ("写三行，就算开张。", "study habit"),
]

SUBJECTS = ["打工人", "年轻人", "学生", "宝妈", "程序员", "老师", "家长", "网友",
            "刚毕业的人", "夜班的人", "考研的人", "新手司机", "独居的人", "外卖员"]
ACTS = ["学游泳", "背单词", "存钱", "早起", "做饭", "跑步", "换工作", "带娃",
        "修电脑", "整理房间", "记账", "种花"]
CUES = ["为什么", "到底", "真相", "原来", "没想到", "居然", "终于", "千万别",
        "一定要", "最", "第一次", "全网"]
PLACES = ["出租屋", "公司", "地铁上", "深夜", "周末", "雨天", "菜市场", "自习室"]


def render_lines(n=42, seed=SEED):
    rng = np.random.default_rng(seed)
    out, seen = [], set()
    while len(out) < n:
        s = SUBJECTS[rng.integers(len(SUBJECTS))]
        a = ACTS[rng.integers(len(ACTS))]
        c = CUES[rng.integers(len(CUES))]
        p = PLACES[rng.integers(len(PLACES))]
        form = rng.integers(4)
        if form == 0:
            t = "%s%s都在%s%s" % (s, c, p, a)
        elif form == 1:
            t = "%s%s%s？" % (s, c, a)
        elif form == 2:
            t = "%s：%s%s" % (c, s, a)
        else:
            t = "%s%s，%s%s" % (s, p, c, a)
        if t in seen:
            continue
        seen.add(t)
        out.append(t)
    return out


# ---------------------------------------------------------------------------
# edit operators (the generator interface, s7)
# ---------------------------------------------------------------------------
def edit_add_curiosity(t):
    return t if "？" in t or any(c in t for c in ("为什么", "怎么", "到底")) \
        else t.rstrip("。") + "，到底为什么？"


def edit_add_number(t):
    import re
    has_num = re.search(r"[0-9０-９]|万|亿|千|百|个[一二三四五六七八九十]", t)
    return t if has_num else "3个" + t


def edit_shorten(t):
    return t[:max(4, int(len(t) * 0.65))]


def edit_add_emotion(t):
    return t.rstrip("。") + "，看完破防了"


def edit_add_imperative(t):
    return "千万别错过：" + t


EDITS = [
    ("curiosity_gap", edit_add_curiosity),
    ("concrete_number", edit_add_number),
    ("brevity", edit_shorten),
    ("emotion_cue", edit_add_emotion),
    ("action_cue", edit_add_imperative),
]


# ---------------------------------------------------------------------------
def content_blocks(texts, ep1):
    """Build C,K,T,G for new texts with the EP1 train-only corpus statistics."""
    tr = ep1["train"].astype(bool)
    train_texts = [str(t) for t, m in zip(ep1["text"], tr) if m]
    all_texts = train_texts + list(texts)
    mask = np.array([True] * len(train_texts) + [False] * len(texts))
    C, nC = F.surface_features(all_texts)
    K, nK = F.cue_features(all_texts)
    T, nT, vocab = F.token_block(all_texts, mask)
    G, nG = F.graph_block(all_texts, mask, vocab)
    ntr = len(train_texts)
    return (C[ntr:], K[ntr:], T[ntr:], G[ntr:]), (nC, nK, nT, nG)


def fit_ep1(ep1, blocks, alpha=1.0):
    y = ep1["y"].astype(np.float64)
    tr = ep1["train"].astype(bool)
    X = np.hstack([ep1[b].astype(np.float64) for b in blocks])
    mu, sd = X[tr].mean(0), X[tr].std(0)
    sd[sd == 0] = 1.0
    Z = (X - mu) / sd
    ym = float(y[tr].mean())
    Ztr = Z[tr]
    A = Ztr.T @ Ztr + alpha * np.eye(Ztr.shape[1])
    coef = np.linalg.solve(A, Ztr.T @ (y[tr] - ym))
    pred = Z @ coef + ym
    resid = y[~tr] - pred[~tr]
    names = json.loads(str(ep1["names"]))
    fn = sum([names[b] for b in blocks], [])
    return {"coef": coef, "mu": mu, "sd": sd, "ym": ym, "names": fn,
            "resid_sd": float(np.std(resid)),
            "r2": 1.0 - float(((y[~tr] - pred[~tr]) ** 2).sum())
            / float(((y[~tr] - ym) ** 2).sum()),
            "pred": pred}


def platform_context(ep1, n):
    """A FIXED, documented platform slot so scores differ only by content.

    Context = every platform (P) and history (F) feature at its EP1-TRAIN MEAN,
    i.e. z = 0 on those blocks, so the base prediction is the train mean rate and
    any difference between two texts is purely a content effect.
    """
    tr = ep1["train"].astype(bool)
    P_tr = ep1["P"].astype(np.float64)[tr]
    F_tr = ep1["F"].astype(np.float64)[tr]
    P = np.tile(P_tr.mean(0), (n, 1))
    Fm = np.tile(F_tr.mean(0), (n, 1))
    return P, Fm


def score(model, blocks_new, P, Fm, texts_meta, clip=None):
    C, K, T, G = blocks_new
    parts = {"P": P, "F": Fm, "C": C, "K": K, "T": T, "G": G}
    keys = [b for b in model["blocks"]]
    X = np.hstack([parts[b] if parts[b].shape[0] == P.shape[0] else
                   np.zeros((P.shape[0], parts[b].shape[1])) for b in keys])
    Z = (X - model["mu"]) / model["sd"]
    if clip is not None:
        Z = np.clip(Z, -clip, clip)
    return Z, Z @ model["coef"] + model["ym"]


def main():
    ep1 = dict(np.load(os.path.join(PROP, "features_ep1.npz"), allow_pickle=True))
    y = ep1["y"].astype(np.float64)
    tr = ep1["train"].astype(bool)

    full = fit_ep1(ep1, ["P", "F", "C", "K", "T", "G"])
    full["blocks"] = ["P", "F", "C", "K", "T", "G"]
    aux = fit_ep1(ep1, ["C", "K"])
    aux["blocks"] = ["C", "K"]

    project = [t for t, _ in PROJECT_LINES]
    rendered = render_lines(42)
    texts = project + rendered
    prov = ["project"] * len(project) + ["rendered"] * len(rendered)
    (C, K, T, G), dims = content_blocks(texts, ep1)
    P, Fm = platform_context(ep1, len(texts))

    Zf, pf = score(full, (C, K, T, G), P, Fm, texts)
    Za, pa = score(aux, (C, K, T, G), P, Fm, texts)
    _, pfc = score(full, (C, K, T, G), P, Fm, texts, clip=3.0)

    # content contribution = prediction minus the same-row prediction with all
    # content features set to their TRAIN MEAN (z=0)
    Zc = Zf.copy()
    cidx = [i for i, n in enumerate(full["names"]) if n.split(":")[0] in
            ("n_chars", "log_n_chars", "n_digits", "n_punct", "n_latin",
             "frac_cjk", "has_q", "has_excl", "has_quote", "has_bracket",
             "has_comma", "has_colon", "has_space", "has_numeral", "cue", "tok",
             "wg")]
    Zc[:, cidx] = 0.0
    contrib = (Zf @ full["coef"] + full["ym"]) - (Zc @ full["coef"] + full["ym"])

    # ---- 5 edits, chosen across the score distribution (quantiles 0.1..0.9) ----
    order = np.argsort(pf)
    qs = [0.10, 0.30, 0.50, 0.70, 0.90]
    picks = [int(order[min(len(order) - 1, int(q * (len(order) - 1)))])
             for q in qs]
    edit_rows = []
    for k, i in enumerate(picks):
        name, fn = EDITS[k % len(EDITS)]
        before, after = texts[i], fn(texts[i])
        (C2, K2, T2, G2), _ = content_blocks([after], ep1)
        _, p2 = score(full, (C2, K2, T2, G2), P[i:i + 1], Fm[i:i + 1], [after])
        _, p2c = score(full, (C2, K2, T2, G2), P[i:i + 1], Fm[i:i + 1], [after],
                       clip=3.0)
        _, p2a = score(aux, (C2, K2, T2, G2), P[i:i + 1], Fm[i:i + 1], [after])
        d = float(p2[0] - pf[i])
        edit_rows.append({
            "index": int(i), "provenance": prov[i],
            "edit": name, "before": before, "after": after,
            "chars_before": len(before), "chars_after": len(after),
            "chars_changed_frac": round(
                1.0 - __import__("difflib").SequenceMatcher(
                    None, before, after).ratio(), 3),
            "rate_before": float(pf[i]), "rate_after": float(p2[0]),
            "delta": d,
            "delta_over_resid_sd": float(abs(d) / full["resid_sd"]),
            "passes_usefulness_gate": bool(abs(d) > full["resid_sd"]),
            "rate_before_clip3": float(pfc[i]),
            "rate_after_clip3": float(p2c[0]),
            "delta_clip3": float(p2c[0] - pfc[i]),
            "aux_rate_before": float(pa[i]), "aux_rate_after": float(p2a[0]),
            "aux_delta": float(p2a[0] - pa[i]),
        })
    n_gate = sum(1 for r in edit_rows if r["passes_usefulness_gate"])

    # ---- extrapolation diagnostic on the 50 texts ----
    content_cols = [i for i, n in enumerate(full["names"]) if
                    n.split(":")[0] in ("n_chars", "log_n_chars", "n_digits",
                                       "n_punct", "n_latin", "frac_cjk",
                                       "has_q", "has_excl", "has_quote",
                                       "has_bracket", "has_comma", "has_colon",
                                       "has_space", "has_numeral", "cue", "tok",
                                       "wg")]
    zc = np.abs(Zf[:, content_cols])
    zdiag = {
        "max_abs_z": float(zc.max()),
        "n_cells_abs_z_gt_3": int((zc > 3).sum()),
        "cell_share_abs_z_gt_3": float((zc > 3).mean()),
        "n_texts_with_any_abs_z_gt_3": int((zc > 3).any(1).sum()),
        "n_texts": int(len(texts)),
        "note": ("a |z|>3 content cell is outside the EP1-train range, i.e. the "
                 "content coefficient there is extrapolated"),
    }

    # ---- knob table: how much a real text can move the prediction ----
    knob_defs = {
        "framing_curiosity": ["has_q", "cue:cur_bin", "cue:cur_count"],
        "emotion": ["cue:emo_count", "cue:emo_bin"],
        "action_cue": ["cue:act_count", "cue:act_bin"],
        "length": ["n_chars", "log_n_chars"],
        "tension": ["cue:sup_count", "cue:conf_count", "cue:num_count"],
        "concreteness": ["has_numeral", "n_digits", "cue:num_count"],
    }
    knobs = {}
    for kname, feats in knob_defs.items():
        js = [i for i, n in enumerate(full["names"]) if n in feats]
        if not js:
            continue
        b = full["coef"][js]
        sub = Zf[:, js]
        knobs[kname] = {
            "features": [full["names"][j] for j in js],
            "coef_sum_abs": float(np.abs(b).sum()),
            "pred_contribution_spread_p95_p05": float(
                np.percentile(sub @ b, 95) - np.percentile(sub @ b, 5)),
            "sign_of_net_coef": float(np.sign(b.sum())),
        }

    # ---- knob coefficients with a train date-cluster bootstrap CI ----
    # Estimated on the auxiliary content-only model (C+K, 30 features) so the
    # sign of each knob is not buried under 240 token/graph columns.
    rng = np.random.default_rng(SEED)
    tr_dates = np.unique(ep1["date_idx"][tr])
    tr_idx = np.flatnonzero(tr)
    tr_groups = [np.flatnonzero((ep1["date_idx"] == dd) & tr) for dd in tr_dates]
    Xaux = np.hstack([ep1[b].astype(np.float64) for b in ["C", "K"]])
    draws = {k: [] for k in knob_defs}
    yv = ep1["y"].astype(np.float64)
    for _ in range(400):
        pick = rng.integers(0, len(tr_dates), len(tr_dates))
        idx = np.concatenate([tr_groups[k] for k in pick])
        mu, sd = Xaux[idx].mean(0), Xaux[idx].std(0)
        sd[sd == 0] = 1.0
        Z = (Xaux[idx] - mu) / sd
        yz = yv[idx] - yv[idx].mean()
        A = Z.T @ Z + 1.0 * np.eye(Z.shape[1])
        cf = np.linalg.solve(A, Z.T @ yz)
        for kname, feats in knob_defs.items():
            js = [i for i, n in enumerate(aux["names"]) if n in feats]
            draws[kname].append(float(cf[js].sum()) if js else 0.0)
    knob_ci = {}
    for kname, vals in draws.items():
        v = np.asarray(vals)
        knob_ci[kname] = {
            "mean": float(v.mean()),
            "ci95": [float(np.percentile(v, 2.5)), float(np.percentile(v, 97.5))],
            "excludes_zero": bool(np.percentile(v, 2.5) > 0
                                  or np.percentile(v, 97.5) < 0),
            "interpretation": ("rise in predicted log-rate per 1 sd of the "
                               "knob index, train date-cluster bootstrap"),
        }

    out = {
        "prereg_sha256": json.load(
            open(os.path.join(PROP, "prereg.sha256"), encoding="utf-8"))["sha256"],
        "model": {
            "primary": {"blocks": full["blocks"], "k": len(full["names"]),
                        "alpha": 1.0, "r2_test": full["r2"],
                        "resid_sd_test": full["resid_sd"]},
            "auxiliary": {"blocks": aux["blocks"], "k": len(aux["names"]),
                          "alpha": 1.0, "r2_test": aux["r2"],
                          "resid_sd_test": aux["resid_sd"]},
        },
        "fixed_platform_context": {
            "board": BOARD, "rule": "median of every EP1-train P and F feature",
            "consequence": ("two scores differ only by text; the absolute level "
                            "is 'a median fanqie book on its 3rd day', not a "
                            "prediction for a specific item"),
        },
        "n_texts": len(texts),
        "provenance_counts": {"project": len(project), "rendered": len(rendered)},
        "score_distribution": {
            "primary": {"mean": float(pf.mean()), "sd": float(pf.std()),
                        "p05": float(np.percentile(pf, 5)),
                        "p50": float(np.percentile(pf, 50)),
                        "p95": float(np.percentile(pf, 95)),
                        "min": float(pf.min()), "max": float(pf.max())},
            "auxiliary": {"mean": float(pa.mean()), "sd": float(pa.std()),
                          "p05": float(np.percentile(pa, 5)),
                          "p50": float(np.percentile(pa, 50)),
                          "p95": float(np.percentile(pa, 95))},
            "project_only_mean": float(pf[:len(project)].mean()),
            "rendered_only_mean": float(pf[len(project):].mean()),
        },
        "content_contribution": {
            "mean": float(contrib.mean()), "sd": float(contrib.std()),
            "p05": float(np.percentile(contrib, 5)),
            "p95": float(np.percentile(contrib, 95)),
            "range_p95_p05": float(np.percentile(contrib, 95)
                                   - np.percentile(contrib, 5)),
            "resid_sd": full["resid_sd"],
            "range_over_resid_sd": float(
                (np.percentile(contrib, 95) - np.percentile(contrib, 5))
                / full["resid_sd"]),
        },
        "knobs": knobs,
        "knob_ci_content_only_model": knob_ci,
        "edits": edit_rows,
        "n_edits_passing_gate": n_gate,
        "extrapolation": zdiag,
        "score_distribution_clip3": {
            "mean": float(pfc.mean()), "sd": float(pfc.std()),
            "p05": float(np.percentile(pfc, 5)),
            "p95": float(np.percentile(pfc, 95)),
            "range": float(pfc.max() - pfc.min())},
        "top5_texts": [{"text": texts[i], "rate": float(pf[i])}
                       for i in order[::-1][:5]],
        "bottom5_texts": [{"text": texts[i], "rate": float(pf[i])}
                          for i in order[:5]],
        "scores_all": [{"text": t, "provenance": p, "rate": float(s),
                        "aux_rate": float(a)}
                       for t, p, s, a in zip(texts, prov, pf, pa)],
        "generated_utc": __import__("datetime").datetime.now(
            __import__("datetime").timezone.utc).isoformat(),
    }
    with open(os.path.join(PROP, "gen_demo.json"), "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)

    print("resid_sd=%.5f  content range(p95-p05)=%.5f  ratio=%.2f"
          % (full["resid_sd"], out["content_contribution"]["range_p95_p05"],
             out["content_contribution"]["range_over_resid_sd"]))
    print("edits passing the usefulness gate: %d/5" % n_gate)
    print("extrapolation: max|z|=%.1f  texts with |z|>3: %d/%d"
          % (zdiag["max_abs_z"], zdiag["n_texts_with_any_abs_z_gt_3"],
             zdiag["n_texts"]))
    print("\n%-18s %-10s %9s %9s %9s" % ("edit", "prov", "before", "after",
                                         "delta/resid"))
    for r in edit_rows:
        print("%-18s %-10s %+9.5f %+9.5f %9.2f  %s -> %s" % (
            r["edit"], r["provenance"], r["rate_before"], r["rate_after"],
            r["delta_over_resid_sd"], r["before"], r["after"]))
    print("\nknobs (content contribution spread, p95-p05):")
    for k, v in knobs.items():
        ci = knob_ci[k]
        print("  %-20s spread %.6f  coef|sum| %.4f  boot mean %+.5f "
              "[%+.5f,%+.5f]%s" % (
                  k, v["pred_contribution_spread_p95_p05"], v["coef_sum_abs"],
                  ci["mean"], ci["ci95"][0], ci["ci95"][1],
                  "  *" if ci["excludes_zero"] else ""))
    print("\nscore distribution (primary): %s" %
          json.dumps(out["score_distribution"]["primary"], ensure_ascii=False))


if __name__ == "__main__":
    sys.exit(main())
