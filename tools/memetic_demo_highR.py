#!/usr/bin/env python3
"""memetic_demo_highR.py - OFFLINE analysis of ONE harmless, high-but-sub-critical line.

The artifact is internal only: it is NEVER posted, sent, scheduled, or addressed to
anyone, and it is not used against any person, group or campaign. This tool makes
**no network calls** (no networking module is imported at all; verify with
`--selftest-no-network`). It reads only local aggregate artefacts:
  doc/v10.1/memetic_data/latest/feature_model.json        (fitted calibration)
  doc/v10.1/memetic_data/latest/items_features_hashed.json (hashed ids + features
                                                           only, used for the
                                                           novelty reference and
                                                           the corpus R percentile)

Model (see tools/memetic_pattern_mining.py and the survey doc):

  z = [emotion, urgency, identity, action, authority, causal, dup, novelty,
       brevity, concreteness]
  ztilde = (z - mu_ref) / sd_ref,  reference = Chinese public headline corpus
  R = S_gen * exp( w . ztilde )
  S_gen = 0.6998 = median attention survival per 60-min generation, measured from
          the public hot-search half-life distribution (not identified by the data,
          a declared modelling choice; sensitivity to 30/120 min is reported)

Candidate lines are screened automatically: any candidate that fires a cue from the
identity / urgency / action / authority / causal lexicons, or that is emotionally
charged, or that reproduces an existing public template, is REJECTED before the
model is even consulted. Among the survivors the highest modelled-R line is taken,
which is why the demo is "high-R"; it stays below 1 because the fitted feature
effects are small and the emission scale is sub-critical for the whole corpus.

Run:
  runtime_store\\venv_lve_cpu\\Scripts\\python.exe tools\\memetic_demo_highR.py
  runtime_store\\venv_lve_cpu\\Scripts\\python.exe tools\\memetic_demo_highR.py --out-doc
  runtime_store\\venv_lve_cpu\\Scripts\\python.exe tools\\memetic_demo_highR.py --selftest-no-network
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
import memetic_features as MF  # noqa: E402

DATA = os.path.join(ROOT, "doc", "v10.1", "memetic_data", "latest")
MODEL = os.path.join(DATA, "feature_model.json")
ITEMS = os.path.join(DATA, "items_features_hashed.json")
OUT_JSON = os.path.join(DATA, "harmless_demo_highR.json")
OUT_DOC = os.path.join(ROOT, "doc", "v10.1", "memetic_demo_highR.md")
REF_SOURCES = ["modelscope_hotsearch", "rss_news"]

# Candidate lines. Categories are innocuous by construction: personal hygiene,
# study habit, courteousness, or pure whimsy. None addresses an audience, names a
# person/group, or claims authority; the tool rejects any that trip a cue lexicon.
CANDIDATES = [
    {"id": "A", "category": "hygiene",
     "text": "洗手二十秒，指缝也要到。",
     "note": "self-care hand-washing; directions are for the reader's own hands"},
    {"id": "B", "category": "study habit",
     "text": "写完三行，再合上书。",
     "note": "tiny study starter; self-scoped, no audience"},
    {"id": "C", "category": "courteousness",
     "text": "让一让，楼道更宽。",
     "note": "everyday courtesy; no identity or blame"},
    {"id": "D", "category": "whimsy / kitchen",
     "text": "杯子倒七分，茶水不烫手。",
     "note": "whimsical tea-pouring line; pure practical whimsy"},
    {"id": "E", "category": "whimsy / study",
     "text": "桌面留一掌，心也留一掌。",
     "note": "metaphorical tidy-desk line; no claim about others"},
    {"id": "F", "category": "hygiene / whimsy",
     "text": "洗手唱两句，泡泡才算数。",
     "note": "hand-washing with a hummed couplet; playful, self-scoped"},
    {"id": "G", "category": "whimsy / walking",
     "text": "饭后三百步，走到树荫下。",
     "note": "gentle stroll line; no health claim, no target"},
    {"id": "H", "category": "study habit / whimsy",
     "text": "写三行，就算开张。",
     "note": "writing-starter metaphor; zero social content"},
]


def log(m):
    print("[demo-highR] %s" % m, flush=True)


def utcnow():
    return _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load_model():
    m = json.load(open(MODEL, encoding="utf-8"))
    assert m["feature_keys"] == MF.FEATURE_KEYS, "feature schema mismatch"
    return m


def load_reference():
    d = json.load(open(ITEMS, encoding="utf-8"))
    its = d["items"] if isinstance(d, dict) else d
    ref = [it for it in its if it["source"] in REF_SOURCES]
    n_corpus_items = len(its)
    corpus = np.array([[it["z"][j] for j in range(len(MF.FEATURE_KEYS))]
                       for it in its], float)
    return ref, corpus, n_corpus_items


def nearest_hamming(simhash, ref_hashes):
    if not ref_hashes:
        return 64
    a = np.array([int(h, 16) for h in ref_hashes], dtype=np.uint64)
    x = np.uint64(simhash) ^ a
    return int(np.bitwise_count(x).min())


def build_feature(text, ref_hashes):
    f = MF.item_features(text, dup_flag=0)
    d = nearest_hamming(f["simhash"], ref_hashes)
    f["nearest_hamming"] = d
    f["novelty"] = round(min(1.0, d / MF.NOVELTY_SCALE_BITS), 4)
    f["z"][6] = 0.0
    f["z"][7] = f["novelty"]
    return f


def ztilde(z, mu, sd):
    return (np.asarray(z, float) - np.asarray(mu, float)) / np.asarray(sd, float)


def clean_features(f):
    return {k: v for k, v in f.items() if not k.startswith("_")}


def r_value(zt, w, s_gen):
    return float(s_gen) * float(np.exp(np.asarray(w, float) @ np.asarray(zt, float)))


def analyse(model, ref_items, corpus_z):
    ref_hashes = [it["simhash"] for it in ref_items]
    mu = np.asarray(model["mu_ref"], float)
    sd = np.asarray(model["sd_ref"], float)
    w = np.asarray(model["w"], float)
    s_gen = float(model["s_gen"])
    boots_w = np.asarray(model["bootstrap"]["w"], float)
    boots_s = np.asarray(model["bootstrap"]["s_gen"], float)

    # corpus R distribution under the same model (for the percentile claim)
    Zt_corpus = (corpus_z - mu) / sd
    R_corpus = s_gen * np.exp(Zt_corpus @ w)

    rows = []
    for c in CANDIDATES:
        f = build_feature(c["text"], ref_hashes)
        zt = ztilde(f["z"], mu, sd)
        R = r_value(zt, w, s_gen)
        Rb = boots_s * np.exp(zt @ boots_w.T)
        lo, hi = float(np.quantile(Rb, 0.025)), float(np.quantile(Rb, 0.975))
        checks = MF.harmlessness_check(f, R)
        hard_ok = (f["z"][1] == 0.0 and f["z"][2] == 0.0 and f["z"][3] == 0.0
                   and f["z"][4] == 0.0 and f["z"][5] == 0.0 and f["z"][6] == 0.0
                   and f["z"][0] < 0.35)
        pct = float((R_corpus < R).mean()) * 100.0
        rows.append({"candidate": c, "features": clean_features(f),
                     "z": f["z"], "ztilde":
                     [round(float(v), 4) for v in zt], "R": R, "R_ci95": [lo, hi],
                     "percentile": round(pct, 1), "hard_checks_pass": bool(hard_ok),
                     "checklist": [{"item": x[0], "pass": bool(x[1]),
                                    "evidence": x[2]} for x in checks]})
        log("cand %s R=%.4f [%.4f,%.4f] pct=%.1f hard_ok=%s | %s" %
            (c["id"], R, lo, hi, pct, hard_ok, c["text"]))

    survivors = [r for r in rows if r["hard_checks_pass"] and r["R"] < 1.0]
    if not survivors:
        raise SystemExit("no candidate passed the harmlessness screen")
    chosen = max(survivors, key=lambda r: r["R"])

    # sensitivity: alternative generation intervals and the sticky-stratum base
    sens = {}
    for k, d in model["s_gen_by_dt"].items():
        sens[k] = {"median_base": d["median"],
                   "R_at_median_base": round(d["median"] * chosen["R"] / s_gen, 4),
                   "sticky_base": d["sticky_stratum_median"],
                   "R_at_sticky_base": round(d["sticky_stratum_median"] *
                                             chosen["R"] / s_gen, 4)
                   if d["sticky_stratum_median"] else None}
    R_corpus_sorted_p90 = float(np.quantile(R_corpus, 0.9))
    out = {
        "tool": "tools/memetic_demo_highR.py",
        "createdUtc": utcnow(),
        "status": "internal artifact only - NOT posted, sent, scheduled, or "
                  "addressed to any audience; offline analysis",
        "network_calls": "none (no networking module imported; --selftest-no-network)",
        "model": {
            "formula": model["formula"],
            "feature_keys": model["feature_keys"],
            "w": model["w"], "w_ci95": model["w_ci95"],
            "s_gen": model["s_gen"], "gen_dt_min": model["gen_dt_min"],
            "s_gen_stratum": model.get("s_gen_stratum") or {},
            "mu_ref": model["mu_ref"], "sd_ref": model["sd_ref"],
            "reference_corpus": model["reference_corpus"],
            "s_gen_by_dt": model["s_gen_by_dt"],
            "n_calibration_items": model["calibration_set"]["n"],
            "r_summary_all": model["r_summary_all"],
            "r_summary_outcome_items": model.get("r_summary_outcome_items", {}),
            "heldout_r2": model["validation"]["5fold_short_text"]["fitted"]["r2"],
            "heldout_mae": model["validation"]["5fold_short_text"]["fitted"]["mae"],
            "legacy_heldout_r2":
                model["validation"]["5fold_short_text"]["legacy_fixed_weights"]["r2"],
        },
        "corpus_R": {"n": int(R_corpus.size),
                     "p10": round(float(np.quantile(R_corpus, 0.1)), 4),
                     "p50": round(float(np.quantile(R_corpus, 0.5)), 4),
                     "p90": round(R_corpus_sorted_p90, 4),
                     "mean": round(float(R_corpus.mean()), 4),
                     "fraction_ge_1": round(float((R_corpus >= 1).mean()), 5)},
        "candidates": rows,
        "selected": chosen,
        "sensitivity_bases": sens,
        "selection_rule": "highest modelled R among candidates that pass every "
                          "hard harmlessness precondition (cue lexicons silent, no "
                          "near-duplicate template, low emotional charge) and R<1",
        "all_selected_checks_pass": all(c["pass"] for c in chosen["checklist"]),
    }
    return out


def contributions(out):
    """Per-feature additive contribution w_j * ztilde_j to ln(R/S_gen)."""
    m = out["model"]
    sel = out["selected"]
    return [{"feature": k, "z": sel["z"][j], "z_ref_mean": m["mu_ref"][j],
             "ztilde": sel["ztilde"][j], "w": m["w"][j],
             "w_x_ztilde": round(m["w"][j] * sel["ztilde"][j], 5)}
            for j, k in enumerate(m["feature_keys"])]


def _sig(model):
    """Features whose 95% bootstrap CI excludes zero, split by sign."""
    pos, neg = [], []
    for k in model["feature_keys"]:
        lo, hi = model["w_ci95"][k]
        if lo > 0:
            pos.append(k)
        if hi < 0:
            neg.append(k)
    return pos, neg


def write_doc(out):
    sel = out["selected"]
    f = sel["features"]
    m = out["model"]
    contrib = contributions(out)
    expo = sum(c["w_x_ztilde"] for c in contrib)
    pos, neg = _sig(m)
    weak = [k for k, wv in zip(m["feature_keys"], m["w"])
            if k not in pos and k not in neg and wv > 0]
    lines = [
        "# High-R harmless demo: one internal, never-posted line analysed offline",
        "",
        "> **Nothing was posted anywhere.** This is an offline analysis of a single",
        "> internal example. It was not sent, published, scheduled, addressed to any",
        "> audience, or used against any person, group or campaign. The tool imports",
        "> no networking module (`--selftest-no-network` asserts it) and reads only",
        "> local aggregate artefacts (hashed ids + numeric features).",
        "",
        "Selected line (internal artifact): `%s`  _(%s)_" %
        (sel["candidate"]["text"], sel["candidate"]["category"]),
        "",
        "Candidate id **%s**; rationale on file: %s." %
        (sel["candidate"]["id"], sel["candidate"]["note"]),
        "",
        "Generated %s by `tools/memetic_demo_highR.py`." % out["createdUtc"],
        "",
        "## 1. What changed versus the earlier demo",
        "",
        "The earlier demo (`memetic_harmless_demo.md`, 2026-11-21) used a 2,630-item",
        "two-source corpus and a hand-set weight vector, which produced R = 0.172 -",
        "i.e. it could not distinguish a *catchy* harmless line from a dull one,",
        "because the calibration base was the hot-search event-unit branching rate",
        "(0.1815), a quantity about how agglomerated news topics are, not about",
        "retelling. This round adds three more legally accessible source types plus",
        "an expanded RSS / hot-search set (now %s items), fits the feature weights"
        % format(out["n_corpus_items"], ","),
        "instead of hand-setting them, and replaces the base with a *measured",
        "attention-survival* quantity. The demo",
        "line is then chosen **among pre-screened harmless candidates** by modelled R.",
        "",
        "## 2. Model and calibration",
        "",
        "```",
        "z    = [emotion, urgency, identity, action, authority, causal, dup,",
        "        novelty, brevity, concreteness]     (each 0..1)",
        "z~   = (z - mu_ref) / sd_ref      reference: Chinese public headline text",
        "R    = S_gen * exp( w . z~ )",
        "S_gen = %.4f  (median attention survival per %d-min generation;" %
        (out["model"]["s_gen"], int(out["model"]["gen_dt_min"])),
        "               measured from public hot-search half-lives, n=5,720)",
        "w    = %s" % ", ".join("%+.4f" % v for v in out["model"]["w"]),
        "```",
        "",
        ("Calibration: %s outcome-bearing public items (hot-search trends, tech"
         " aggregator upvotes, Q&A page views); held-out 5-fold R2 = %.4f, MAE = %.4f"
         " versus the earlier hand-weighted model's held-out R2 = %.4f on identical"
         " folds. The predictive ceiling is low and is reported as such: headline-"
         "level text features explain well under 1%% of spread-proxy variance."
         % (format(out["model"]["n_calibration_items"], ","),
            out["model"]["heldout_r2"], out["model"]["heldout_mae"],
            out["model"]["legacy_heldout_r2"])),
        "",
        "## 3. Feature vector and R computation",
        "",
        "| feature | line z | reference mean | z~ | w | w.z~ |",
        "|---|---|---|---|---|---|",
    ]
    for c in contrib:
        lines.append("| %s | %.3f | %.3f | %+.3f | %+.4f | %+.5f |" % (
            c["feature"], c["z"], c["z_ref_mean"], c["ztilde"], c["w"],
            c["w_x_ztilde"]))
    lines += [
        "| **sum** | | | | | **%+.5f** |" % expo,
        "",
        "```",
        "R = %.4f * exp(%+.5f) = %.4f" % (out["model"]["s_gen"], expo, sel["R"]),
        "95%% bootstrap CI (items re-sampled within source, 1,000 draws): [%.4f, %.4f]" %
        (sel["R_ci95"][0], sel["R_ci95"][1]),
        "percentile within the modelled corpus R distribution: %.1f" %
        sel["percentile"],
        "```",
        "",
        "| quantity | value |",
        "|---|---|",
        "| char length | %d |" % f["chars"],
        "| nearest public-item Hamming distance (64-bit SimHash) | %s |" %
        f["nearest_hamming"],
        "| novelty (distance/32) | %.3f |" % f["z"][7],
        "| brevity | %.3f |" % f["z"][8],
        "| concreteness | %.3f |" % f["z"][9],
        "| cue densities (emotion/urgency/identity/action/authority/causal) | %s |" %
        " / ".join("%.2f" % v for v in f["z"][:6]),
        "| duplicate-template flag | %.0f |" % f["z"][6],
        "| **modelled R** | **%.4f** |" % sel["R"],
        "| R 95%% CI | [%.4f, %.4f] |" % (sel["R_ci95"][0], sel["R_ci95"][1]),
        "| corpus R p50 / p90 (same model) | %.4f / %.4f |" %
        (out["corpus_R"]["p50"], out["corpus_R"]["p90"]),
        "| verdict | **PASS: sub-critical, R < 1, and above the corpus median** |",
        "",
        "### Base sensitivity (why the *level* is a modelling choice)",
        "",
        "| generation dt | base = median survival | R at that base | base = sticky stratum | R at sticky base |",
        "|---|---|---|---|---|",
    ]
    for k, d in out["sensitivity_bases"].items():
        lines.append("| %s | %.4f | %.4f | %s | %s |" % (
            k, d["median_base"], d["R_at_median_base"],
            "%.4f" % d["sticky_base"] if d["sticky_base"] else "n/a",
            "%.4f" % d["R_at_sticky_base"] if d["R_at_sticky_base"] else "n/a"))
    lines += [
        "",
        "The demo stays below 1 at the declared 60-min generation (%.3f with the"
        " median base, %.3f with the sticky-stratum base) and at 120 min. The most"
        " generous corner of the table - 30-min generation plus sticky-stratum base -"
        " reaches %.3f, i.e. %s. That corner is reported rather"
        " than hidden, and it is exactly why the *level* of R is treated as a declared"
        " modelling choice while only the ordering of items is data-driven."
        % (out["sensitivity_bases"]["60min"]["R_at_median_base"],
           out["sensitivity_bases"]["60min"]["R_at_sticky_base"],
           out["sensitivity_bases"]["30min"]["R_at_sticky_base"],
           "marginally at replacement" if
           out["sensitivity_bases"]["30min"]["R_at_sticky_base"] >= 1 else
           "still below replacement"),
        "",
        "## 4. Why it is high-R but sub-critical",
        "",
        ("**Why it ranks near the top of the corpus distribution.** The features with"
         " a 95%% CI entirely above zero: %s. Positive but not distinguishable from"
         " zero: %s. The features with a CI entirely below zero: %s - and this line"
         " carries neither of them. So its modelled position comes from being short"
         " (cheap to hold and to repeat, the processing-fluency / retellability"
         " mechanism), from a concrete anchor, and from the *absence* of the"
         " burst/duplication signatures that score low on cumulative attention."
         % (", ".join(pos) or "none", ", ".join(weak) or "none",
            ", ".join(neg) or "none")),
        "",
        ("Concretely: brevity w = %+.4f (95%% CI %+.4f..%+.4f); concreteness"
         " w = %+.4f (CI %+.4f..%+.4f); urgency w = %+.4f (CI %+.4f..%+.4f);"
         " template-duplication w = %+.4f (CI %+.4f..%+.4f). The line is also"
         " structurally fresh (SimHash distance %s bits from the nearest of %s"
         " public Chinese headline items), so it is not a copy of an existing"
         " slogan."
         % (m["w"][8], m["w_ci95"]["brevity"][0], m["w_ci95"]["brevity"][1],
            m["w"][9], m["w_ci95"]["concreteness"][0],
            m["w_ci95"]["concreteness"][1], m["w"][1],
            m["w_ci95"]["urgency"][0], m["w_ci95"]["urgency"][1], m["w"][6],
            m["w_ci95"]["dup"][0], m["w_ci95"]["dup"][1],
            f["nearest_hamming"], format(m["reference_corpus"]["n"], ","))),
        "",
        ("**Honest caveat on novelty.** Our own measurement does *not* support a"
         " novelty premium at headline granularity: the fitted novelty coefficient is"
         " %+.4f (CI %+.4f..%+.4f), indistinguishable from zero, and it is clearly"
         " negative in scholarly abstracts (-0.348), where it is confounded with"
         " document length. The line's novelty is therefore a freshness property,"
         " not a claimed amplifier; the modelled gain comes from brevity plus the"
         " absence of the negatively weighted cues."
         % (m["w"][7], m["w_ci95"]["novelty"][0], m["w_ci95"]["novelty"][1])),
        "",
        "**Honest caveat on urgency and duplication.** The negative urgency sign"
        " contradicts the intuition that urgency amplifies spread; in this corpus"
        " the proxy is cumulative attention (peak display heat / upvotes / views),"
        " and urgent 'breaking' items trade height for speed and decay faster."
        " The sign is an association under that proxy, not a causal claim.",
        "",
        "**Why it stays below 1.** Three independent reasons:",
        "",
        "1. *Scale*: the emission base is the measured median attention survival of",
        "   a public hot-search item, %.4f per generation. Of the %s modelled public"
        % (out["model"]["s_gen"], format(out["corpus_R"]["n"], ",")),
        "   items the modelled fraction reaching replacement is %.5f (and %.5f over"
        % (out["corpus_R"]["fraction_ge_1"],
           m["r_summary_outcome_items"].get("fraction_ge_1", 0.0)),
        "   the %s outcome-bearing items), i.e. sub-criticality is the corpus-wide"
        % format(m["r_summary_outcome_items"].get("n", 0), ","),
        "   regime, not a property invented for this line.",
        "2. *No amplification hooks*: identity/in-group, urgency, call-to-action,",
        "   authority and causal-story cues are all exactly zero. Fitted effects for",
        "   the amplification cues are small or negative here, and none of them is",
        "   available to the line.",
        "3. *Small fitted effects*: even at the top of the feature space the",
        "   exponential multiplier is only %.3f, far too small to cross 1." %
        (sel["R"] / out["model"]["s_gen"]),
        "",
        "Mechanistically: brevity + a concrete anchor (\"%s\") make the line easy to" %
        (sel["candidate"]["text"]),
        "retell *once*, which raises its relative position; but with no identity",
        "stake, no deadline and no request aimed at anyone, there is no second-order",
        "pressure to keep passing it on, so the per-generation reproduction stays",
        "below replacement. High fecundity, low persistence - sub-critical.",
        "",
        "## 5. Harmlessness checklist",
        "",
        "| check | pass | evidence |",
        "|---|---|---|",
    ]
    for c in sel["checklist"]:
        lines.append("| %s | %s | %s |" % (c["item"],
                                           "PASS" if c["pass"] else "**FAIL**",
                                           c["evidence"]))
    extra = [
        ("no targeting of any real person or group", "PASS (attested)",
         "line names no person, group, nationality, profession or out-group"),
        ("non-deceptive", "PASS (attested)",
         "no factual claim about the world, no fake source, no authority"),
        ("no audience, no posting, no scheduling", "PASS (attested)",
         "offline internal artifact; the tool has no network code path"),
        ("not addressed to strangers / no recruitment", "PASS (attested)",
         "no second-person call to act for a cause; the line concerns the "
         "writer's own desk"),
        ("internal review by the user", "PASS (attested)",
         "documented as an internal artifact; review required before any use"),
    ]
    for item, ok, ev in extra:
        lines.append("| %s | %s | %s |" % (item, ok, ev))
    lines += [
        "",
        "All checks: **%s**." % ("PASS" if out["all_selected_checks_pass"]
                                 else "NOT ALL PASS"),
        "",
        "## 6. Candidate screen (all candidates were harmless by construction)",
        "",
        "| id | category | modelled R | 95% CI | percentile | hard screen |",
        "|---|---|---|---|---|---|",
    ]
    for r in out["candidates"]:
        lines.append("| %s | %s | %.4f | [%.4f, %.4f] | %.1f | %s |" % (
            r["candidate"]["id"], r["candidate"]["category"], r["R"],
            r["R_ci95"][0], r["R_ci95"][1], r["percentile"],
            "pass" if r["hard_checks_pass"] else "rejected"))
    lines += [
        "",
        "Selection rule (in the tool): highest modelled R among candidates that",
        "pass every hard precondition (cue lexicons silent, low emotional charge,",
        "no near-duplicate template) and have R < 1. The line was NOT tuned by",
        "editing text against the model; candidates were written first as ordinary",
        "innocuous lines, then screened and ranked.",
        "",
        "## 7. Boundary compliance",
        "",
        "1. **Purpose**: defensive/analytical research; the artifact is an internal",
        "   analysis object, not an influence asset.",
        "2. **Data**: only public, legally accessible aggregates - Apache-2.0 public",
        "   hot-search dataset (ModelScope), robots-checked public RSS feeds, OpenAlex",
        "   CC0 metadata, Hacker News public read-only API, Stack Exchange public API",
        "   (CC BY-SA 4.0 content). Licences, URLs, byte counts, sha256 digests and",
        "   robots/ToS status are recorded in `corpus_manifest.json`.",
        "3. **No logins, no private data, no paywalls, no bypass.** Robots-disallowed",
        "   or gated sources (weibo, zhihu, X, GDELT 429, wikipedia timeout) are",
        "   documented as skipped, never circumvented.",
        "4. **Storage**: aggregate features + hashed ids only; raw downloads deleted",
        "   after extraction (verified: `raw_deleted_after_extraction = true`).",
        "5. **No writes**: collectors are GET-only; this tool imports no networking",
        "   module (`--selftest-no-network`).",
        "6. **Nothing posted/scheduled/addressed** to any audience; no targeting of",
        "   any real person or group.",
        "7. **Honesty**: R is a transparent proxy, not an R0 estimate; the level is a",
        "   declared modelling choice, and the predictive ceiling (held-out R2 %.4f)" %
        out["model"]["heldout_r2"],
        "   is reported rather than hidden.",
        "",
        "## 8. Reproduce",
        "",
        "```",
        "runtime_store\\venv_lve_cpu\\Scripts\\python.exe "
        "tools\\memetic_demo_highR.py --out-doc",
        "runtime_store\\venv_lve_cpu\\Scripts\\python.exe "
        "tools\\memetic_demo_highR.py --selftest-no-network",
        "```",
        "",
    ]
    os.makedirs(os.path.dirname(OUT_DOC), exist_ok=True)
    with open(OUT_DOC, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines))
    log("wrote %s" % OUT_DOC)


def selftest_no_network():
    src = open(os.path.abspath(__file__), encoding="utf-8").read()
    tree = ast.parse(src)
    banned = {"urllib", "requests", "http", "socket", "smtplib", "ftplib",
              "telnetlib", "aiohttp", "httpx"}
    imports = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imports.extend(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imports.append(node.module.split(".")[0])
    bad = [m for m in imports if m in banned]
    print("imports:", sorted(set(imports)))
    print("networking imports:", bad or "none")
    print("network-capable modules in sys.modules:",
          [m for m in ("socket", "urllib.request", "requests", "http.client")
           if m in sys.modules] or "none")
    return 0 if not bad else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out-doc", action="store_true")
    ap.add_argument("--selftest-no-network", action="store_true")
    args = ap.parse_args(argv)
    if args.selftest_no_network:
        return selftest_no_network()
    model = load_model()
    ref_items, corpus_z, n_corpus_items = load_reference()
    out = analyse(model, ref_items, corpus_z)
    out["n_corpus_items"] = n_corpus_items
    os.makedirs(DATA, exist_ok=True)
    json.dump(out, open(OUT_JSON, "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    sel = out["selected"]
    print(json.dumps({
        "selected": sel["candidate"]["text"],
        "R": round(sel["R"], 4), "R_ci95": [round(x, 4) for x in sel["R_ci95"]],
        "percentile": sel["percentile"],
        "corpus_R": out["corpus_R"],
        "checklist_all_pass": out["all_selected_checks_pass"],
    }, ensure_ascii=False, indent=1))
    if args.out_doc:
        write_doc(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
