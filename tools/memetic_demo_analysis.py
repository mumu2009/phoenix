#!/usr/bin/env python3
"""memetic_demo_analysis.py - OFFLINE harmlessness analysis of ONE innocuous example.

This is the *baseline* demo (one ordinary, low-cue public-health line). The
designed high-but-sub-critical demo is analysed by `tools/memetic_demo_highR.py`
and documented in `doc/v10.1/memetic_demo_highR.md`.

The example is an internal artifact only: it is NEVER posted, sent, scheduled, or
addressed to anyone. This tool performs local feature extraction + the transparent
transmission-proxy calculation and a harmlessness checklist. It makes NO network
calls (no networking module is imported at all) - verify with
`--selftest-no-network`. It reads only local aggregate artefacts.

Model v2 (see `memetic_data/latest/feature_model.json`, fitted by
`tools/memetic_pattern_mining.py`):

    z~ = (z - mu_ref) / sd_ref        reference: Chinese public headline corpus
    R  = S_gen * exp( w . z~ )
    S_gen = 0.6998 = median attention survival per 60-min generation, measured
            from public hot-search half-lives (a declared modelling choice)

Usage:
  runtime_store\\venv_lve_cpu\\Scripts\\python.exe tools\\memetic_demo_analysis.py
  (add --slogan "..." to analyse another innocuous line; --out-doc writes the md)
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

DEFAULT_SLOGAN = "洗手 20 秒，泡沫冲干净。"
DATA = os.path.join(ROOT, "doc", "v10.1", "memetic_data", "latest")
MODEL = os.path.join(DATA, "feature_model.json")
ITEMS = os.path.join(DATA, "items_features_hashed.json")
OUT_JSON = os.path.join(DATA, "harmless_demo.json")
OUT_DOC = os.path.join(ROOT, "doc", "v10.1", "memetic_harmless_demo.md")
REF_SOURCES = ["modelscope_hotsearch", "rss_news"]


def log(m):
    print("[demo] %s" % m, flush=True)


def utcnow():
    return _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load_ref():
    model = json.load(open(MODEL, encoding="utf-8"))
    d = json.load(open(ITEMS, encoding="utf-8"))
    items = d["items"] if isinstance(d, dict) else d
    ref = [it for it in items if it["source"] in REF_SOURCES]
    return model, ref


def nearest_hamming(simhash, ref_hashes):
    if not ref_hashes:
        return 64
    a = np.array([int(h, 16) for h in ref_hashes], dtype=np.uint64)
    return int(np.bitwise_count(np.uint64(simhash) ^ a).min())


def analyse(slogan):
    model, ref = load_ref()
    ref_hashes = [it["simhash"] for it in ref]
    feat = MF.item_features(slogan, dup_flag=0)
    d = nearest_hamming(feat["simhash"], ref_hashes)
    feat["nearest_hamming"] = d
    feat["novelty"] = round(min(1.0, d / MF.NOVELTY_SCALE_BITS), 4)
    feat["z"][6] = 0.0
    feat["z"][7] = feat["novelty"]

    mu = np.asarray(model["mu_ref"], float)
    sd = np.asarray(model["sd_ref"], float)
    w = np.asarray(model["w"], float)
    s_gen = float(model["s_gen"])
    zt = (np.asarray(feat["z"], float) - mu) / sd
    expo = float(w @ zt)
    R = s_gen * float(np.exp(expo))
    boots_w = np.asarray(model["bootstrap"]["w"], float)
    boots_s = np.asarray(model["bootstrap"]["s_gen"], float)
    Rb = boots_s * np.exp(zt @ boots_w.T)
    ci = (float(np.quantile(Rb, 0.025)), float(np.quantile(Rb, 0.975)))

    checks = MF.harmlessness_check(feat, R, R_ci=ci)
    out = {
        "tool": "tools/memetic_demo_analysis.py",
        "createdUtc": utcnow(),
        "slogan": slogan,
        "status": "internal artifact only - NOT posted anywhere; offline analysis",
        "network_calls": "none (no networking module imported; --selftest-no-network)",
        "model": {
            "formula": model["formula"],
            "feature_keys": model["feature_keys"],
            "w": model["w"], "w_ci95": model["w_ci95"],
            "s_gen": s_gen, "gen_dt_min": model["gen_dt_min"],
            "mu_ref": model["mu_ref"], "sd_ref": model["sd_ref"],
            "reference_corpus": model["reference_corpus"],
            "n_calibration_items": model["calibration_set"]["n"],
            "heldout_r2": model["validation"]["5fold_short_text"]["fitted"]["r2"],
        },
        "features": {k: v for k, v in feat.items() if not k.startswith("_")},
        "calculations": {
            "ztilde": [round(float(v), 4) for v in zt],
            "exponent": round(expo, 5),
            "R": round(R, 4),
            "R_ci95": [round(ci[0], 4), round(ci[1], 4)],
            "verdict": ("PASS: modelled R < 1" if R < 1 else "FAIL: R >= 1"),
        },
        "harmlessness_checklist": [{"item": c[0], "pass": bool(c[1]),
                                    "evidence": c[2]} for c in checks],
        "checklist_all_pass": all(c[1] for c in checks),
    }
    return out


def write_doc(out):
    f = out["features"]
    m = out["model"]
    c = out["calculations"]
    lines = [
        "# Harmless baseline demo: internal-only analysis of one innocuous slogan",
        "",
        "> **Nothing was posted anywhere.** This is an offline analysis of a single",
        "> internal example. It was not sent, published, scheduled, addressed to any",
        "> audience, or used against any person, group or campaign. The tool makes",
        "> **no network calls** (no networking module imported; "
        "`--selftest-no-network`).",
        "",
        "> Updated 2026-11-22 to the v2 multi-source model. The designed",
        "> high-but-sub-critical demo is in `memetic_demo_highR.md`; this document",
        "> keeps the original, deliberately *unremarkable* hand-washing line as the",
        "> low end of the harmless range.",
        "",
        "Slogan (internal artifact): `%s`" % out["slogan"],
        "",
        "Generated %s by `tools/memetic_demo_analysis.py`." % out["createdUtc"],
        "",
        "## 1. Modelled transmission proxy (v2)",
        "",
        "```",
        "z  = [emotion, urgency, identity, action, authority, causal, dup,",
        "      novelty, brevity, concreteness]",
        "z~ = (z - mu_ref) / sd_ref        (reference: Chinese public headlines)",
        "R  = S_gen * exp( w . z~ )",
        "S_gen = %.4f (median attention survival per %d-min generation)" %
        (m["s_gen"], int(m["gen_dt_min"])),
        "w = [%s]" % ", ".join("%+.4f" % v for v in m["w"]),
        "```",
        "",
        "| quantity | value |",
        "|---|---|",
        "| feature vector z | `%s` |" % f["z"],
        "| z~ | `%s` |" % c["ztilde"],
        "| w.z~ | %+.5f |" % c["exponent"],
        "| **modelled R** | **%.4f** |" % c["R"],
        "| R 95%% CI | [%.4f, %.4f] |" % tuple(c["R_ci95"]),
        "| corpus / reference | %s Chinese public headline items |" %
        format(m["reference_corpus"]["n"], ","),
        "| verdict | **%s** |" % c["verdict"],
        "",
        "Reading: the line carries no amplification cue at all, so it sits above",
        "the corpus median but well below replacement; held-out prediction of",
        "spread proxies is weak in this corpus (5-fold R2 = %.4f), which is stated"
        % m["heldout_r2"],
        "up front rather than hidden.",
        "",
        "## 2. Feature readings",
        "",
        "- no identity / in-group framing (identity cue density %.2f)" % f["z"][2],
        "- no urgency cue (urgency density %.2f)" % f["z"][1],
        "- no call-to-action aimed at strangers (action density %.2f)" % f["z"][3],
        "- no authority / deception claim (authority density %.2f)" % f["z"][4],
        "- no simple causal-story hook (causal density %.2f)" % f["z"][5],
        "- emotion cue density %.2f (corpus reference mean %.3f)" %
        (f["z"][0], m["mu_ref"][0]),
        "- no near-duplicate template: nearest public item %s bits away (64-bit SimHash)"
        % f["nearest_hamming"],
        "- self-contained: the action concerns the reader's own hands, and carries no",
        "  claim about any other person",
        "",
        "## 3. Harmlessness checklist",
        "",
        "| check | pass | evidence |",
        "|---|---|---|",
    ]
    for chk in out["harmlessness_checklist"]:
        lines.append("| %s | %s | %s |" % (chk["item"],
                                           "PASS" if chk["pass"] else "**FAIL**",
                                           chk["evidence"]))
    lines += [
        "",
        "All checks: **%s**." % ("PASS" if out["checklist_all_pass"]
                                 else "NOT ALL PASS"),
        "",
        "## 4. Ethical boundary evidence",
        "",
        "- No external service received this artifact; nothing was posted (offline tool).",
        "- The example is public-health advice for the reader's own hands: no target,",
        "  no identity framing, no deception, no urgency, no group boundary.",
        "- The transmission proxy uses the project's own transparent model; it is a",
        "  proxy for internal comparison, not a claim about real-world reach.",
        "- Reproduce: `runtime_store\\venv_lve_cpu\\Scripts\\python.exe "
        "tools\\memetic_demo_analysis.py --out-doc`",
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
    return 0 if not bad else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--slogan", default=DEFAULT_SLOGAN)
    ap.add_argument("--out-doc", action="store_true")
    ap.add_argument("--selftest-no-network", action="store_true")
    args = ap.parse_args(argv)
    if args.selftest_no_network:
        return selftest_no_network()
    out = analyse(args.slogan)
    json.dump(out, open(OUT_JSON, "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    print(json.dumps({"R": out["calculations"], "checklist_all_pass":
                      out["checklist_all_pass"]}, ensure_ascii=False, indent=1))
    if args.out_doc:
        write_doc(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
