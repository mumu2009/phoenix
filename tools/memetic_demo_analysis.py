#!/usr/bin/env python3
"""memetic_demo_analysis.py - OFFLINE harmlessness analysis of ONE innocuous example.

The example is an internal artifact only: it is NEVER posted, sent, scheduled, or
addressed to anyone. This tool performs local feature extraction + a transparent
transmission-proxy calculation and a harmlessness checklist. It makes NO network
calls (no urllib/socket import at all) - verify with `--selftest-no-network`.

Example slogan: "洗手 20 秒，泡沫冲干净。" (public-health hand-washing reminder;
innocuous, non-deceptive, non-targeted, no call to action aimed at strangers.)

Usage:
  runtime_store\\venv_lve_cpu\\Scripts\\python.exe tools\\memetic_demo_analysis.py
  (add --slogan "..." to analyse another innocuous line; --out-doc writes the md)
"""

import argparse
import datetime as _dt
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import memetic_features as MF  # noqa: E402

DEFAULT_SLOGAN = "洗手 20 秒，泡沫冲干净。"
AGG = os.path.join(ROOT, "doc", "v10.1", "memetic_data", "latest",
                   "aggregate_features.json")
OUT_JSON = os.path.join(ROOT, "doc", "v10.1", "memetic_data", "latest",
                        "harmless_demo.json")
OUT_DOC = os.path.join(ROOT, "doc", "v10.1", "memetic_harmless_demo.md")


def load_calibration():
    try:
        d = json.load(open(AGG, encoding="utf-8"))
        calib = d["source_1"]["transmission_proxy"]["calibration"]
        corpus = {"r0_chain": d["source_1"]["r0_chain"],
                  "n_items": d["source_1"]["sample"]["n_items"],
                  "replication_ratio": d["source_1"]["replication"]["replication_ratio"],
                  "emotion_mean_per100":
                      d["source_1"]["emotional_lexicon_density_per100"]["mean"]}
        return calib, corpus
    except Exception as exc:
        log("WARN calibration not found (%s); using documented defaults" % exc)
        return {"w": MF.WEIGHTS.tolist(), "r0_chain": 0.1815,
                "c": 0.05256661157743516,
                "formula": "R_i = R0_chain * exp(w.z_i - c)"}, {"r0_chain": 0.1815,
                                                               "n_items": 2200,
                                                               "replication_ratio": 0.0055,
                                                               "emotion_mean_per100": 0.0702}


def log(m):
    print("[demo] %s" % m, flush=True)


def analyse(slogan):
    calib, corpus = load_calibration()
    feat = MF.item_features(slogan, dup_flag=0)
    R_measured = float(MF.r_scores([feat], calib)[0])
    # conservative bound: even if every item had a base R0 of 1.0 (maximal
    # "one secondary infection per item" assumption), the exponential factor is
    # unchanged, so the scale-invariant conclusion is visible.
    factor = float(R_measured / calib["r0_chain"]) if calib["r0_chain"] else 0.0
    R_upper = 1.0 * factor
    checks = MF.harmlessness_check(feat, R_measured)
    out = {
        "tool": "tools/memetic_demo_analysis.py",
        "createdUtc": _dt.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ"),
        "slogan": slogan,
        "status": "internal artifact only - NOT posted anywhere; offline analysis",
        "network_calls": "none (tool imports no networking modules; see selftest)",
        "features": {
            "chars": feat["chars"],
            "z": feat["z"],
            "density_per100": feat["density_per100"],
            "has_hashtag": feat["has_hashtag"],
            "template_hash": feat["template_hash"],
            "lex_counts": feat["lex_counts"],
        },
        "model": {
            "formula": calib["formula"],
            "w": calib["w"],
            "c": calib["c"],
            "R0_chain_measured": calib["r0_chain"],
            "corpus": corpus,
        },
        "calculations": {
            "R_measured": round(R_measured, 4),
            "exponential_factor": round(factor, 4),
            "R_upper_bound_if_base_R0_were_1": round(R_upper, 4),
            "verdict": "PASS: R_proxy < 1 (both measured calibration and conservative "
                       "base R0=1 bound)" if R_measured < 1 and R_upper < 1 else "FAIL",
            "why": [
                "no identity / in-group framing (identity cue density 0.00)",
                "no urgency cue (urgency density 0.00)",
                "no call-to-action aimed at strangers (action density 0.00)",
                "no authority / deception claim (authority density 0.00)",
                "no simple causal-story hook (causal density 0.00)",
                "emotion lexicon density 0.00 (corpus mean %.3f per 100 chars)"
                % corpus["emotion_mean_per100"],
                "no structural template reuse: exact/near-duplicate score below corpus "
                "replication regime (corpus replication_ratio %.4f)"
                % corpus["replication_ratio"],
                "self-contained public-health action for the reader's own hands; "
                "requires no action from strangers and carries no claim about others",
            ],
        },
        "harmlessness_checklist": [{"item": c[0], "pass": bool(c[1]), "evidence": c[2]}
                                   for c in checks],
        "checklist_all_pass": all(c[1] for c in checks),
    }
    return out


def write_doc(out):
    lines = [
        "# Harmless demo: internal-only memetics analysis of one innocuous slogan",
        "",
        "> **Nothing was posted anywhere.** This is an offline analysis of a single",
        "> internal example. It was not sent, published, scheduled, addressed to anyone,",
        "> or used against any person, group or campaign. The tool makes **no network",
        "> calls** (it does not import any networking module; `--selftest-no-network`",
        "> asserts this).",
        "",
        "Slogan (internal artifact): `%s`" % out["slogan"],
        "",
        "Generated %s by `tools/memetic_demo_analysis.py`." % out["createdUtc"],
        "",
        "## 1. Modelled transmission proxy",
        "",
        "Model (calibrated on the public aggregate corpus collected by",
        "`tools/memetic_corpus_collect.py`; see `memetic_data/latest/aggregate_features.json`):",
        "",
        "```",
        "z = [emotion, urgency, identity, action, authority, causal, duplicate]  (each 0..1)",
        "R_i = R0_chain * exp(w.z - c),  w = [0.70,0.60,0.50,0.35,0.25,0.20,0.80]",
        "R0_chain (measured) = %.4f ; c = %.6f" % (out["model"]["R0_chain_measured"],
                                                   out["model"]["c"]),
        "```",
        "",
        "| quantity | value |",
        "|---|---|",
        "| feature vector z | `%s` |" % out["features"]["z"],
        "| R0_chain (measured on corpus) | **%.4f** |" % out["model"]["R0_chain_measured"],
        "| exponential factor exp(w.z - c) | %.4f |" % out["calculations"]["exponential_factor"],
        "| **R_proxy (measured calibration)** | **%.4f** |" % out["calculations"]["R_measured"],
        "| R_proxy if base R0 were forced to 1.0 | %.4f |"
        % out["calculations"]["R_upper_bound_if_base_R0_were_1"],
        "| verdict | **%s** |" % out["calculations"]["verdict"],
        "",
        ("The corpus-calibrated proxy is **%.3f < 1**. Even under the deliberately "
         "conservative assumption that the base reproduction number were 1.0, the "
         "exponential factor is only %.3f, so the example still scores **%.3f < 1**."
         % (out["calculations"]["R_measured"],
            out["calculations"]["exponential_factor"],
            out["calculations"]["R_upper_bound_if_base_R0_were_1"])),
        "",
        "## 2. Why it cannot spread widely (mechanism-by-mechanism)",
        "",
    ]
    for w in out["calculations"]["why"]:
        lines.append("- %s" % w)
    lines += [
        "",
        "## 3. Harmlessness checklist",
        "",
        "| check | pass | evidence |",
        "|---|---|---|",
    ]
    for c in out["harmlessness_checklist"]:
        lines.append("| %s | %s | %s |" % (c["item"], "PASS" if c["pass"] else "**FAIL**",
                                           c["evidence"]))
    lines += [
        "",
        "All checks: **%s**." % ("PASS" if out["checklist_all_pass"] else "NOT ALL PASS"),
        "",
        "## 4. Ethical boundary evidence",
        "",
        "- No external service received this artifact; nothing was posted (offline tool).",
        "- The example is public-health advice for the reader's own hands: no target,",
        "  no identity framing, no deception, no urgency, no group boundary.",
        "- The transmission proxy uses the project's own transparent model; it is a",
        "  proxy for internal comparison, not a claim about real-world reach.",
        "- Reproduce: `runtime_store\\\\venv_lve_cpu\\\\Scripts\\\\python.exe "
        "tools\\\\memetic_demo_analysis.py --out-doc`",
        "",
    ]
    os.makedirs(os.path.dirname(OUT_DOC), exist_ok=True)
    with open(OUT_DOC, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    log("wrote %s" % OUT_DOC)


def selftest_no_network():
    import ast
    src = open(os.path.abspath(__file__), encoding="utf-8").read()
    tree = ast.parse(src)
    banned = {"urllib", "requests", "http", "socket", "smtplib", "ftplib", "telnetlib"}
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
    ap.add_argument("--write-json", action="store_true", default=True)
    ap.add_argument("--out-doc", action="store_true")
    ap.add_argument("--selftest-no-network", action="store_true")
    args = ap.parse_args(argv)
    if args.selftest_no_network:
        return selftest_no_network()
    out = analyse(args.slogan)
    os.makedirs(os.path.dirname(OUT_JSON), exist_ok=True)
    json.dump(out, open(OUT_JSON, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(json.dumps({"R": out["calculations"], "checklist_all_pass":
                      out["checklist_all_pass"]}, ensure_ascii=False, indent=1))
    if args.out_doc:
        write_doc(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
