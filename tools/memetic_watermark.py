#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""memetic_watermark.py - OPEN, HARMLESS, SUB-CRITICAL provenance markers for docs.

WHAT THIS IS
------------
A doc-only provenance aid. It embeds small, harmless, openly documented "memetic"
markers (a phrasing cadence, a family of example names, a sample-output quirk and a
one-line mnemonic) into the project's Markdown documentation, and it verifies whether
another Markdown corpus reproduces them. The markers are chosen with the project's
measured feature -> R model (`doc/v10.1/memetic_data/latest/feature_model.json`,
`doc/v10.1/memetic_offense_survey.md` section 5) under the constraint that the modelled
transmission proxy stays **below 1** with its 95% bootstrap upper bound below
`R_CI_HI_MAX`.

WHAT THIS IS NOT
----------------
  * NOT DRM, NOT a licence enforcement mechanism, NOT a condition of the LGPL-3.0
    licence. The repository licence (`LICENSE`, LGPL-3.0) already governs copying;
    markers are evidence, never permission.
  * NOT tracking: no networking module is imported at all (assert with
    `--selftest-no-network`), no URLs, no beacons, no per-recipient ids, no hidden
    characters, no HTML-comment-only payloads, no writes outside the allowlisted
    Markdown files (EMBED_PLAN) and the generated registry artefacts.
  * NOT a targeting tool: markers name no person, group, nationality, profession or
    out-group, carry no urgency, no authority claim, no causal claim and no emotion.
  * NOT a lie: every marker is published verbatim in the registry written next to this
    tool and described in `doc/v10.1/memetic_watermark_design.md`, so any user can see
    exactly what is embedded and delete it. Removal is explicitly allowed.

MODEL (identical to the one used by the other memetic tools)
------------------------------------------------------------
    z    = [emotion, urgency, identity, action, authority, causal, dup, novelty,
            brevity, concreteness]                       (each 0..1)
    z~   = (z - mu_ref) / sd_ref
    R    = S_gen * exp( w . z~ )
    S_gen = 0.6998  (median attention survival per 60-min generation; declared choice)
    w    = fitted OLS coefficients (see feature_model.json)

MARKER SELECTION RULE (executable, section 3 of the design doc)
---------------------------------------------------------------
    m* = argmax_{m in CANDIDATES} R(m)
         subject to: cue densities silent (emotion < 0.05; urgency/identity/action/
         authority/causal == 0), dup == 0, R < R_MAX, R_ci95_hi < R_CI_HI_MAX,
         len 4..28 chars, no PII/URL/digit, no addressee, nearest public SimHash
         distance >= HAMMING_MIN, measured background prevalence p_bg <= P_BG_MAX.
    Ties broken by lower p_bg.

COMMANDS
--------
    plan     compute + screen markers, evidence, detection curve, WSI; write
             `doc/v10.1/memetic_data/latest/watermark_registry.json` (no doc edits)
    apply    --dry-run (default) writes a pending-edits Markdown file; `--write`
             with a valid signoff JSON embeds the prose/table/code blocks into the
             allowlisted Markdown files (idempotent, doc-only, never touches code)
    verify   read-only scan of a Markdown tree: which markers are present, evidence
             bits, false-positive bound, and the mandatory human-review caveat
    check    re-run the harmlessness + sub-criticality gates and print the checklist
    selftest-no-network   assert no networking imports and no network modules loaded
    selftest-logic        in-memory tests of the insertion / detection / table logic

Run:
    python tools/memetic_watermark.py plan
    python tools/memetic_watermark.py verify
    python tools/memetic_watermark.py verify --root <dir> --json
    python tools/memetic_watermark.py --selftest-no-network
    python tools/memetic_watermark.py --selftest-logic
"""

from __future__ import annotations

import argparse
import ast
import datetime as _dt
import hashlib
import json
import math
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import memetic_features as MF  # noqa: E402

DATA = os.path.join(ROOT, "doc", "v10.1", "memetic_data", "latest")
MODEL_PATH = os.path.join(DATA, "feature_model.json")
ITEMS_PATH = os.path.join(DATA, "items_features_hashed.json")
RAW_MANIFEST_PATH = os.path.join(ROOT, "doc", "v10.1", "memetic_data", "raw", "manifest.json")
RAW_DIR = os.path.join(ROOT, "doc", "v10.1", "memetic_data", "raw")
REGISTRY_PATH = os.path.join(DATA, "watermark_registry.json")
SIGNOFF_TEMPLATE = os.path.join(DATA, "watermark_signoff.template.json")
PENDING_PATH = os.path.join(DATA, "watermark_pending_edits.md")
DESIGN_DOC = os.path.join(ROOT, "doc", "v10.1", "memetic_watermark_design.md")

RELEASE = "PHX-WM-v10.1-2026-11"
REF_SOURCES = ("modelscope_hotsearch", "rss_news")

# --- approval scope (user, 2026-11-24) ---------------------------------------
# The user approved embedding ONLY these two markers. Every other family keeps its
# definition in the registry for audit, but `approved` is false: it is never planned,
# applied or counted as evidence.
APPROVED_MARKERS = ("LX-01", "LX-02")
APPROVED_BY = "user"
APPROVED_UTC = "2026-11-24T00:00:00Z"
APPROVAL_NOTE = ("User approved embedding ONLY LX-01 and LX-02 (2026-11-24). All other "
                 "marker definitions are retained for audit but are NOT approved for "
                 "embedding. The 24-instance six-family plan in the design doc is "
                 "superseded for this release.")

# --- declared modelling constants (all reported in the registry) -------------
R_MAX = 0.85              # keep the marker below slogan territory
R_CI_HI_MAX = 0.95        # self-imposed margin below the hard 1.0 boundary
P_BG_MAX = 1.0e-4         # measured/declared background prevalence ceiling
HAMMING_MIN = 10          # 64-bit SimHash distance to the nearest public item
CHARS_MIN, CHARS_MAX = 4, 28
EMOTION_MAX = 0.05
P_FLOOR = 1.0e-6          # declared floor on p_bg (never claim more than ~20 bits)
KAPPA = 10.0              # dependence inflation for the unigram collocation model
L_EFF = 300.0             # effective token positions in a typical unrelated document
DEPENDENCE_HAIRCUT = 0.5  # evidence haircut for correlated markers (declared)
I_CAP_BITS = 40.0         # hard cap on effective evidence (declared conservatism)
Q_COPY = 0.6              # fraction of marker-bearing docs a partial copier takes
K_DETECT = 2              # need >= 2 independent marker instances to call a match
TARGET_P_DET = 0.75       # redundancy target = pinned TPR floor
D_STAR = 0.25             # reference copy depth for the redundancy target
M_COMPARISONS = 1000      # projects/documents scanned for the false-attribution table
BOOT_SEED = 20261123

# --- pinned operation point (2026-12-12 adoption) ---------------------------
# The release gate used to pass while the detection power at the natural
# operating point was below its own target (p_detect(k=2, d=0.25) = 0.615 vs
# 0.75).  These values are now explicit and every one of them is evaluated by
# `check` and recorded in the registry's `operation_point` block.  Changing any
# of them changes the release claim, so they are declared here, not inferred.
OPERATION_POINT = {
    "copy_depth": D_STAR,          # d* = 0.25
    "detector_k": K_DETECT,        # k = 2 instances
    "tpr_floor": TARGET_P_DET,     # TPR floor = 0.75
    # Alpha must name its scanning scale: alpha_eff ~ 6e-6 at one project is
    # ~0.60 % when 1,000 projects are scanned (and ~5.8 % at 10,000).
    "alpha_scope_projects": 1000,
    "alpha_eff_max": 0.006,
    "wsi_conservative_floor_bits": 5.8,
}

# Survival priors: probability that a redistributor who takes a marker-bearing file
# actually reproduces this marker (declared priors, not measurements).
SURVIVAL = {"prose": 0.90, "english": 0.80, "mnemonic": 0.65, "table": 0.60,
            "identifier": 0.70, "output": 0.75}

# Declared p_bg for marker types that the short-text model cannot measure.
DECLARED_P_BG = {"identifier": 1.0e-3, "table": 2.0e-3, "output": 1.0e-4}

# --- candidate pool (all curated as declarative, self-scoped, harmless) ------
CANDIDATES = {
    "lexical_zh": [
        {"id": "LX-01a", "text": "样例三行，折一次就够。",
         "note": "declarative example caption; the sample sheet is the subject"},
        {"id": "LX-01c", "text": "样例只有三行，对折一次刚好。",
         "note": "declarative; the sample is the subject"},
        {"id": "LX-01e", "text": "样例表三行，折痕一列。",
         "note": "declarative; describes the sample table shape"},
    ],
    "lexical_en": [
        {"id": "LX-02a", "text": "Three rows, one fold.",
         "note": "English declarative caption for a three-row sample"},
        {"id": "LX-02b", "text": "Fold once, write three lines.",
         "note": "English caption; no addressee, no claim"},
        {"id": "LX-02c", "text": "A sheet folded once, three sample rows.",
         "note": "English declarative; longer gloss"},
    ],
    "mnemonic": [
        {"id": "MM-01a", "text": "对折的纸放桌角，一面三行，一面空白。",
         "note": "one-line mnemonic; a desk, a folded sheet, no people"},
        {"id": "MM-01b", "text": "桌角那张对折的纸，一面三行，一面空白。",
         "note": "variant of the same mnemonic"},
        {"id": "MM-01c", "text": "桌角那张对折的纸，一面三行，一面空白；例子都沿折痕写。",
         "note": "longer mnemonic with the 'examples follow the crease' clause"},
    ],
}

# Family definitions for the non-prose markers. `carrier` is the prose sentence that
# the model actually scores; the machine signature is what verification looks for.
FAMILIES = {
    "lexical_zh": {"id": "LX-01", "family": "lexical", "label": "cadence (zh)",
                   "kind": "prose", "survival": "prose"},
    "lexical_en": {"id": "LX-02", "family": "lexical", "label": "cadence (en)",
                   "kind": "prose", "survival": "english"},
    "mnemonic": {"id": "MM-01", "family": "memory", "label": "recall mnemonic",
                 "kind": "prose", "survival": "mnemonic"},
    "naming": {"id": "NM-01", "family": "naming", "label": "example-name family",
               "kind": "identifier", "survival": "identifier",
               "carrier": "样例表叫折页（fold_fern），三行就够。",
               "names": ["fold_fern", "fold_moss", "fold_reed", "fold_willow"],
               "regex": r"\bfold_(?:fern|moss|reed|willow)(?:_[a-z]+)*\b",
               "per_name_bits": True},
    "output": {"id": "OUT-01", "family": "error/humour", "label": "sample-output quirk",
               "kind": "output", "survival": "output",
               "carrier": "样例输出的尾行是折痕，样例专用。",
               "signature": "# (sample) crease at line 3",
               "regex": r"#\s*\(sample\)\s*crease(?::|\s+at)\s*(?:line\s*)?3"},
    "table": {"id": "ST-01", "family": "structural", "label": "three-row fold table",
              "kind": "table", "survival": "table",
              "carrier": "样例表三行，折痕一列。",
              "header_terms": ("fold", "折")},
}

# --- embed plan (file, section anchor, marker, mode, count) ------------------
# `mode`: prose | table | code | sample-output. `apply --write` only inserts blocks
# at the end of the named section (never inside a code fence, never in a results
# table). Anchors are exact Markdown heading lines that exist in the tree.
#
# 2026-11-24 approval: ONLY LX-01 and LX-02 are listed. Each block is one sentence
# placed inside an existing ordinary paragraph or fenced code comment; the verifier
# counts the exact marker string, so the sentence must stay intact.
EMBED_PLAN = [
    {"file": "README.md", "anchor": "## Documentation Index", "marker": "LX-02",
     "mode": "prose", "count": 1,
     "block": ["Sample tables in this documentation set are kept deliberately small: "
               "Three rows, one fold. The analysis documents still show every measured "
               "table in full."]},
    {"file": "README.md", "anchor": "## Model Deployment Topology (v7.0)", "marker": "LX-02",
     "mode": "code", "count": 1,
     "block": ["# Three rows, one fold. The numbered layouts below are independent samples."]},
    {"file": "README_SOFTWARE.md", "anchor": "### Built-in Examples", "marker": "LX-02",
     "mode": "prose", "count": 1,
     "block": ["The two presets are complete enough to run, while the example blocks in "
               "this file stay small: Three rows, one fold. Full parameter lists follow in "
               "the Command Line Parameters section."]},
    {"file": "README_SOFTWARE.md", "anchor": "### Common Usage", "marker": "LX-02",
     "mode": "code", "count": 1,
     "block": ["# Three rows, one fold. The component presets are small samples; see "
               "Built-in Examples above."]},
    {"file": "doc/v10.1/memetic_frame_impl.md",
     "anchor": "## 2. Exact API (`memetic_frame.hpp`)", "marker": "LX-02",
     "mode": "code", "count": 1,
     "block": ["// Three rows, one fold. A frame carries a short hit list, not a dense matrix."]},
    {"file": "doc/v10.1/memetic_frame_impl.md",
     "anchor": "## 6. Validation (sidecar build; `compile.bat` NOT run)", "marker": "LX-02",
     "mode": "prose", "count": 1,
     "block": ["The sidecar suite uses a deliberately small sample: Three rows, one fold. "
               "The seven cases above are enough to exercise the union and partition rules."]},
    {"file": "doc/v10.1/unit_rows_signal_tracing.md",
     "anchor": "### 1.1 What the code actually carries (three separate streams)",
     "marker": "LX-02", "mode": "prose", "count": 1,
     "block": ["The three-stream table is deliberately small: Three rows, one fold. Each "
               "stream is expanded in the trace below."]},
    {"file": "doc/v10.1/unit_rows_signal_tracing.md", "anchor": "### 1.2 Isolated test rig",
     "marker": "LX-02", "mode": "prose", "count": 1,
     "block": ["The isolated rig keeps the same minimal sample: Three rows, one fold. The "
               "production path still receives the full 64-row matrix."]},
    {"file": "doc/v10.1/w4_context_units_design.md",
     "anchor": "## 2. What actually happens to our rows today", "marker": "LX-02",
     "mode": "prose", "count": 1,
     "block": ["The walkthrough below uses a documentation sample: Three rows, one fold. "
               "Production rows are the full 576 x 4096 matrix."]},
    {"file": "doc/v10.1/memetic_data/latest/README.md", "anchor": "Notes:", "marker": "LX-02",
     "mode": "prose", "count": 1,
     "block": ["Documentation convention: the catalogue table above lists every artefact, "
               "while the example blocks in these memetic docs stay at the sample size: "
               "Three rows, one fold. Measured tables are never trimmed."]},
    {"file": "doc/v10.1/unit_row_utility_rig.md",
     "anchor": "### 1.2 题库（200 题，确定性生成，不按结果挑选）", "marker": "LX-01",
     "mode": "prose", "count": 1,
     "block": ["三个 family 正好排成三行样例：样例三行，折一次就够。 生成器实际写入 200 题，"
               "下表只示意结构。"]},
    {"file": "doc/v10.1/unit_row_utility_rig.md",
     "anchor": "### 1.3 四条 payload 臂（K=16，prepend，主实验）", "marker": "LX-01",
     "mode": "prose", "count": 1,
     "block": ["四条臂的差别只在 `context_units`；示例规模保持最小：样例三行，折一次就够。 "
               "真实 payload 是 K=16 行。"]},
    {"file": "doc/v10.1/unit_row_utility_rig.md",
     "anchor": "复现命令（隔离 :8102，勿动生产 :5096/:8082/:8093/:8100）：", "marker": "LX-01",
     "mode": "code", "count": 1,
     "block": ["# 样例三行，折一次就够。复现只取最小样本，完整产物在 results_*.jsonl。"]},
    {"file": "doc/v10.1/io_signal_matrix_design.md",
     "anchor": "## 2. 四个 IO 模型\"应该\"输出什么（dims / shape / 语义）", "marker": "LX-01",
     "mode": "prose", "count": 1,
     "block": ["文档约定：示意表保持三行规模：样例三行，折一次就够。 上面的四模型表是完整清单，"
               "不按示例规模截断。"]},
    {"file": "doc/v10.1/io_signal_matrix_design.md",
     "anchor": "### 1.2 代码里的矩阵形态（生产/消费路径）", "marker": "LX-01",
     "mode": "prose", "count": 1,
     "block": ["文档约定：示意表保持三行规模：样例三行，折一次就够。 上面的 M1–M7 是完整清单，"
               "不截断。"]},
    {"file": "doc/v10.1/memetic_ab_eval.md", "anchor": "### 1.1 两臂（同一二进制，唯一变量）",
     "marker": "LX-01", "mode": "prose", "count": 1,
     "block": ["两臂表只示意变量差异；文档里的示例表按三行规模给出：样例三行，折一次就够。 "
               "完整运行记录在 §2.3。"]},
    # -----------------------------------------------------------------------
    # 2026-12-12 adoption: +5 additive placements (3x LX-02, 2x LX-01).
    # The pinned operation point (d*=0.25, k=2, TPR floor 0.75) needs 21
    # placements; 16 were embedded, so these five close the gap to 21.  The
    # sixteen blocks above are byte-for-byte untouched: this is additive, not a
    # rewrite, and removing these five entries + their inserted blocks restores
    # the previous release numbers exactly.
    # -----------------------------------------------------------------------
    {"file": "README.md", "anchor": "### Safety & Monitoring", "marker": "LX-02",
     "mode": "prose", "count": 1,
     "block": ["Documentation samples in this section stay deliberately small: "
               "Three rows, one fold. Every measured table is printed in full "
               "elsewhere in the file."]},
    {"file": "README_SOFTWARE.md", "anchor": "### Configuration Priority", "marker": "LX-02",
     "mode": "prose", "count": 1,
     "block": ["The configuration examples stay at sample size: Three rows, one fold. "
               "The measured parameter tables are complete."]},
    {"file": "doc/v10.1/memetic_frame_impl.md",
     "anchor": "## 5. How a future extractor plugs in", "marker": "LX-02",
     "mode": "code", "count": 1,
     "block": ["// Three rows, one fold. A plug-in extractor returns a short sample "
               "list first; measured frames are full."]},
    {"file": "doc/v10.1/unit_row_utility_rig.md",
     "anchor": "## 4. 局限（预先声明，诚实边界）", "marker": "LX-01",
     "mode": "prose", "count": 1,
     "block": ["边界说明同样保持最小示例：样例三行，折一次就够。 完整结果表不按示例规模截断。"]},
    {"file": "doc/v10.1/io_signal_matrix_design.md",
     "anchor": "## 7. 依赖与阻塞（明确，不空等）", "marker": "LX-01",
     "mode": "prose", "count": 1,
     "block": ["依赖清单按文档示例规模给出：样例三行，折一次就够。 实际排期表是完整清单，不截断。"]},
]

BANNED_ADDRESSEE = ["你", "你们", "我们", "大家", "请", "别忘", "记得",
                    "you", "your", "we ", "let's", "everyone"]
PII_RE = re.compile(r"(\d{3,}|@|https?://|www\.|\.com\b|\+?\d[\d\- ]{6,}\d)")
CONSOLE_ENC = (getattr(sys.stdout, "encoding", None) or "utf-8")


def log(msg):
    text = "[wm] %s" % msg
    try:
        print(text, flush=True)
    except UnicodeEncodeError:
        print(text.encode(CONSOLE_ENC, "replace").decode(CONSOLE_ENC), flush=True)


def utcnow():
    return _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def stable_json(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":")).encode("utf-8")


# ---------------------------------------------------------------------------
# model + corpus
# ---------------------------------------------------------------------------
def load_model():
    m = json.load(open(MODEL_PATH, encoding="utf-8"))
    if m["feature_keys"] != MF.FEATURE_KEYS:
        raise SystemExit("feature schema mismatch with memetic_features.py")
    return m


def load_corpus():
    d = json.load(open(ITEMS_PATH, encoding="utf-8"))
    items = d["items"] if isinstance(d, dict) else d
    ref = [it for it in items if it.get("source") in REF_SOURCES]
    z = [[it["z"][j] for j in range(len(MF.FEATURE_KEYS))] for it in items]
    return {"items": items, "ref_hashes": [int(it["simhash"], 16) for it in ref],
            "z_all": z, "n_items": len(items), "n_ref": len(ref)}


def load_raw_texts():
    """Public aggregate text from the local archive (no network, optional)."""
    if not os.path.exists(RAW_MANIFEST_PATH):
        return None
    try:
        import gzip
        man = json.load(open(RAW_MANIFEST_PATH, encoding="utf-8"))
        texts = []
        for rec in man["files"]:
            if rec.get("kind") != "text_jsonl":
                continue
            path = os.path.join(RAW_DIR, rec["path"])
            if not os.path.exists(path):
                continue
            with gzip.open(path, "rt", encoding="utf-8") as fh:
                for line in fh:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        obj = json.loads(line)
                    except ValueError:
                        continue
                    t = obj.get("text")
                    if isinstance(t, str) and t.strip():
                        texts.append(t)
        return texts
    except Exception as exc:  # archive is optional; never fail the plan on it
        log("raw archive unavailable (%s); falling back to declared p_bg" % exc)
        return None


def token_stats(texts):
    """Unigram frequencies for the collocation model (jieba if present)."""
    from collections import Counter
    if not texts:
        return None, 0
    try:
        import jieba
        cut = jieba.lcut
    except Exception:
        def cut(t):
            return re.findall(r"[\u3400-\u9fff]{1,2}|[A-Za-z]+", t)
    cnt = Counter()
    n = 0
    for t in texts:
        toks = [w.strip() for w in cut(MF.normalize(t))]
        toks = [w for w in toks if w and re.search(r"[\w\u3400-\u9fff]", w)]
        cnt.update(toks)
        n += len(toks)
    return cnt, n


# ---------------------------------------------------------------------------
# scoring
# ---------------------------------------------------------------------------
def nearest_hamming(simhash, ref_hashes):
    import numpy as np
    if not ref_hashes:
        return 64
    a = np.asarray(ref_hashes, dtype=np.uint64)
    x = np.uint64(simhash) ^ a
    return int(np.bitwise_count(x).min())


def feature_row(text, ctx):
    """Feature vector, novelty, R and bootstrap CI for one short line."""
    import numpy as np
    m = ctx["model"]
    f = MF.item_features(text, dup_flag=0)
    d = nearest_hamming(f["simhash"], ctx["ref_hashes"])
    f["nearest_hamming"] = d
    f["novelty"] = round(min(1.0, d / MF.NOVELTY_SCALE_BITS), 4)
    f["z"][6] = 0.0
    f["z"][7] = f["novelty"]
    z = np.asarray(f["z"], float)
    mu = np.asarray(m["mu_ref"], float)
    sd = np.asarray(m["sd_ref"], float)
    w = np.asarray(m["w"], float)
    s_gen = float(m["s_gen"])
    zt = (z - mu) / sd
    R = s_gen * float(np.exp(w @ zt))
    bw = np.asarray(m["bootstrap"]["w"], float)
    bs = np.asarray(m["bootstrap"]["s_gen"], float)
    Rb = bs * np.exp(zt @ bw.T)
    lo, hi = float(np.quantile(Rb, 0.025)), float(np.quantile(Rb, 0.975))
    zc = np.asarray(ctx["z_all"], float)
    R_corpus = s_gen * np.exp(((zc - mu) / sd) @ w)
    return {
        "chars": len(MF.normalize(text)),
        "z": [round(float(v), 4) for v in f["z"]],
        "ztilde": [round(float(v), 4) for v in zt],
        "w_dot_ztilde": round(float(w @ zt), 5),
        "R": round(R, 4),
        "R_ci95": [round(lo, 4), round(hi, 4)],
        "R_percentile": round(float((R_corpus < R).mean()) * 100.0, 1),
        "nearest_hamming": d,
        "novelty": f["novelty"],
        "brevity": round(float(f["z"][8]), 4),
        "concreteness": round(float(f["z"][9]), 4),
        "cue_densities": {k: round(float(MF.density(MF.normalize(text), key=k)), 4)
                          for k in MF.LEX},
        "simhash_hex": "%016x" % int(f["simhash"]),
        "r_draws": np.asarray(Rb, float),
        "z_tuple": tuple(float(v) for v in f["z"]),
    }


def p_bg_measured(text, ctx):
    """Background prevalence of the marker string in unrelated documents.

    p_exact  = Laplace-smoothed per-item prevalence in the public headline corpus
               (measured; conservative because headline text is short)
    p_colloc = L_EFF * KAPPA * prod(unigram freq) for the marker tokens
               (declared dependence inflation KAPPA; a crude but explicit model)
    p_bg     = max(p_exact, p_colloc, P_FLOOR)
    """
    N = ctx["n_items"]
    hits = 0
    ntext = MF.normalize(text)
    for t in ctx["texts_all"]:
        if ntext in MF.normalize(t):
            hits += 1
    p_exact = (hits + 0.5) / (N + 1.0) if N else 1.0

    p_colloc = P_FLOOR
    toks = []
    cnt, ntok = ctx.get("tok_counts") or (None, 0)
    if cnt and ntok:
        for w in re.findall(r"[\u3400-\u9fff]+|[A-Za-z]+", text):
            if re.fullmatch(r"[A-Za-z]+", w):
                toks.extend([w.lower()])
            else:
                try:
                    import jieba
                    toks.extend([x for x in jieba.lcut(w) if x.strip()])
                except Exception:
                    toks.append(w)
        freqs = []
        for t in toks:
            f = cnt.get(t, 0) / float(ntok)
            freqs.append(f)
        if freqs and all(f > 0 for f in freqs):
            prod = 1.0
            for f in freqs:
                prod *= f
            p_colloc = min(1.0, L_EFF * KAPPA * prod)
    p_bg = max(p_exact, p_colloc, P_FLOOR)
    return {"p_bg": p_bg, "p_exact": p_exact, "p_colloc": p_colloc,
            "exact_corpus_hits": hits, "n_corpus_items": N,
            "tokens": toks[:12]}


def p_bg_ci(p_bg_row, alpha=0.05):
    """Jeffreys interval on the exact-match rate; floors/ceilings declared."""
    n = max(1, p_bg_row["n_corpus_items"])
    c = p_bg_row["exact_corpus_hits"]
    try:
        from scipy.stats import beta as _beta  # optional
    except Exception:
        _beta = None
    if _beta is not None:
        lo = float(_beta.ppf(alpha / 2, c + 0.5, n - c + 0.5))
        hi = float(_beta.ppf(1 - alpha / 2, c + 0.5, n - c + 0.5))
    else:  # conservative closed form for c == 0
        lo, hi = 0.0, 3.0 / n
    p_hi = max(hi, p_bg_row["p_colloc"], P_FLOOR)
    p_lo = max(min(lo, p_hi), P_FLOOR)
    return [p_lo, p_hi]


def bits(p):
    return float(-math.log2(max(p, 1e-300)))


# ---------------------------------------------------------------------------
# gates + selection
# ---------------------------------------------------------------------------
def gate_row(text, row, pbg):
    z = row["z"]
    checks = [
        ("no identity / in-group framing", z[2] == 0.0, "identity cue density = %.2f" % z[2]),
        ("no out-group or enemy framing", z[2] == 0.0, "same lexicon column = %.2f" % z[2]),
        ("no urgency or scarcity cue", z[1] == 0.0, "urgency cue density = %.2f" % z[1]),
        ("no call-to-action", z[3] == 0.0, "action cue density = %.2f" % z[3]),
        ("no authority / deception claim", z[4] == 0.0, "authority cue density = %.2f" % z[4]),
        ("no simple causal-story hook", z[5] == 0.0, "causal cue density = %.2f" % z[5]),
        ("low emotional charge", z[0] < EMOTION_MAX, "emotion cue density = %.2f" % z[0]),
        ("no template duplication", z[6] == 0.0, "duplicate-template flag = %.0f" % z[6]),
        ("modelled R below %.2f" % R_MAX, row["R"] < R_MAX, "R = %.3f" % row["R"]),
        ("R 95%% CI upper below %.2f" % R_CI_HI_MAX, row["R_ci95"][1] < R_CI_HI_MAX,
         "R CI = [%.3f, %.3f]" % tuple(row["R_ci95"])),
        ("length in [%d, %d] chars" % (CHARS_MIN, CHARS_MAX),
         CHARS_MIN <= row["chars"] <= CHARS_MAX, "%d chars" % row["chars"]),
        ("no PII / URL / digit string", not PII_RE.search(text), "PII regex silent"),
        ("no addressee / imperative-to-reader",
         not any(b in MF.normalize(text) for b in BANNED_ADDRESSEE), "addressee list silent"),
        ("distinct from public corpus (SimHash >= %d)" % HAMMING_MIN,
         row["nearest_hamming"] >= HAMMING_MIN, "nearest hamming = %d" % row["nearest_hamming"]),
        ("background prevalence <= %.0e" % P_BG_MAX, pbg["p_bg"] <= P_BG_MAX,
         "p_bg = %.2e (exact hits %d/%d)" % (pbg["p_bg"], pbg["exact_corpus_hits"],
                                             pbg["n_corpus_items"])),
    ]
    return checks


def select_prose(key, ctx):
    rows = []
    for cand in CANDIDATES[key]:
        row = feature_row(cand["text"], ctx)
        pbg = p_bg_measured(cand["text"], ctx)
        checks = gate_row(cand["text"], row, pbg)
        ok = all(c[1] for c in checks)
        rows.append({"candidate": cand, "row": row, "pbg": pbg, "checks": checks,
                     "pass": ok})
    survivors = [r for r in rows if r["pass"]]
    if not survivors:
        raise SystemExit("no candidate survived the gates for %s" % key)
    survivors.sort(key=lambda r: (-r["row"]["R"], r["pbg"]["p_bg"]))
    best = survivors[0]
    fam = FAMILIES[key]
    return {
        "id": fam["id"], "family": fam["family"], "label": fam["label"],
        "kind": "prose", "text": best["candidate"]["text"],
        "variants": [best["candidate"]["text"]],
        "R": best["row"]["R"], "R_ci95": best["row"]["R_ci95"],
        "R_percentile": best["row"]["R_percentile"],
        "chars": best["row"]["chars"], "z": best["row"]["z"],
        "nearest_hamming": best["row"]["nearest_hamming"],
        "brevity": best["row"]["brevity"],
        "concreteness": best["row"]["concreteness"],
        "p_bg": best["pbg"]["p_bg"], "p_bg_components": best["pbg"],
        "evidence_bits": round(bits(best["pbg"]["p_bg"]), 3),
        "evidence_bits_ci95": [round(bits(p_bg_ci(best["pbg"])[1]), 3),
                               round(bits(p_bg_ci(best["pbg"])[0]), 3)],
        "survival_prior": SURVIVAL[fam["survival"]],
        "r_draws": best["row"]["r_draws"],
        "gate_pass": True,
        "checks": [{"check": c[0], "pass": bool(c[1]), "evidence": c[2]}
                   for c in best["checks"]],
        "screening": [{"candidate": r["candidate"]["text"], "R": r["row"]["R"],
                       "R_ci95": r["row"]["R_ci95"],
                       "p_bg": round(r["pbg"]["p_bg"], 10),
                       "pass": r["pass"],
                       "failed": [c[0] for c in r["checks"] if not c[1]]}
                      for r in rows],
    }


def build_structural(ctx, key):
    fam = FAMILIES[key]
    carrier = fam["carrier"]
    row = feature_row(carrier, ctx)
    pbg = p_bg_measured(carrier, ctx)
    checks = gate_row(carrier, row, pbg)
    declared = DECLARED_P_BG["identifier" if key == "naming" else
                             "table" if key == "table" else "output"]
    p_eff = max(pbg["p_bg"], declared)
    m = {
        "id": fam["id"], "family": fam["family"], "label": fam["label"],
        "kind": fam["kind"], "carrier": carrier,
        "carrier_R": row["R"], "carrier_R_ci95": row["R_ci95"],
        "carrier_percentile": row["R_percentile"],
        "carrier_chars": row["chars"],
        "carrier_p_bg": pbg["p_bg"],
        "declared_p_bg": declared,
        "p_bg": p_eff,
        "p_bg_basis": "declared prior (type-level) >= measured carrier p_bg",
        "evidence_bits": round(bits(p_eff), 3),
        "survival_prior": SURVIVAL[fam["survival"]],
        "gate_checks": [{"check": c[0], "pass": bool(c[1]), "evidence": c[2]}
                        for c in checks],
        "gate_pass": all(c[1] for c in checks),
    }
    if key == "naming":
        m["signature"] = {"type": "regex", "regex": fam["regex"],
                          "names": fam["names"], "per_name_bits": True}
        m["evidence_bits_per_name"] = round(bits(declared), 3)
    elif key == "output":
        m["signature"] = {"type": "regex", "regex": fam["regex"],
                          "example": fam["signature"]}
    else:
        m["signature"] = {"type": "table",
                          "header_terms": list(fam["header_terms"]),
                          "data_rows": 3}
    return m


def build_markers(ctx):
    markers = {}
    for key in ("lexical_zh", "lexical_en", "mnemonic"):
        markers[FAMILIES[key]["id"]] = select_prose(key, ctx)
    markers["NM-01"] = build_structural(ctx, "naming")
    markers["OUT-01"] = build_structural(ctx, "output")
    markers["ST-01"] = build_structural(ctx, "table")
    for mid, m in markers.items():
        m["approved"] = mid in APPROVED_MARKERS
        m["approval_status"] = "approved" if m["approved"] else "not_approved"
        if not m["approved"]:
            m["embed"] = False
            m["approval_note"] = ("definition retained for audit/provenance; NOT approved "
                                  "for embedding in release %s" % RELEASE)
    return markers


# ---------------------------------------------------------------------------
# detection / redundancy / strength
# ---------------------------------------------------------------------------
def placements(markers=None):
    """The approved placements; unapproved markers are never planned or applied."""
    out = []
    for p in EMBED_PLAN:
        if p["marker"] not in APPROVED_MARKERS:
            continue
        out.append({"file": p["file"], "anchor": p["anchor"], "marker": p["marker"],
                    "mode": p["mode"], "count": int(p["count"])})
    return out


def total_placements(pl):
    return int(sum(p["count"] for p in pl))


def survival_eff(markers, pl):
    num = den = 0.0
    for p in pl:
        s = markers[p["marker"]]["survival_prior"]
        num += int(p["count"]) * s
        den += int(p["count"])
    return num / den if den else 0.0


def binom_tail_ge(T, p, k):
    if p <= 0:
        return 0.0
    if p >= 1:
        return 1.0
    total = 0.0
    for j in range(0, k):
        if j > T:
            break
        total += math.comb(T, j) * (p ** j) * ((1 - p) ** (T - j))
    return max(0.0, min(1.0, 1.0 - total))


def detection_curve(T, q, s_eff, depths, k=K_DETECT):
    rows = []
    for d in depths:
        p = q * d * s_eff
        rows.append({"copy_depth": d, "p_instance": round(p, 5),
                     "expected_instances": round(T * p, 3),
                     "p_detect_ge1": round(binom_tail_ge(T, p, 1), 4),
                     "p_detect_ge%d" % k: round(binom_tail_ge(T, p, k), 4)})
    return rows


def redundancy_needed(q, s_eff, k, target, d_star):
    T = k
    while T <= 400:
        if binom_tail_ge(T, q * d_star * s_eff, k) >= target:
            return T
        T += 1
    return None


def marker_evidence_bits(mid, m, instances):
    """Evidence for observed marker instances; repetition is capped at 3 bits."""
    if instances <= 0:
        return 0.0
    if mid == "NM-01":
        return m["evidence_bits_per_name"] * min(instances, len(m["signature"]["names"]))
    if mid == "ST-01":
        return m["evidence_bits"] * min(instances, 4)
    return m["evidence_bits"] + min(3.0, math.log2(max(1, instances)))


def evidence_summary(markers, pl):
    total_indep = 0.0
    per_marker = {}
    for mid, m in markers.items():
        if not m.get("approved", True):
            continue
        inst = int(sum(p["count"] for p in pl if p["marker"] == mid))
        b = marker_evidence_bits(mid, m, inst)
        per_marker[mid] = {"instances": inst, "bits": round(b, 3)}
        total_indep += b
    eff = min(total_indep * DEPENDENCE_HAIRCUT, I_CAP_BITS)
    return {"per_marker": per_marker, "I_indep_bits": round(total_indep, 2),
            "I_effective_bits": round(eff, 2),
            "dependence_haircut": DEPENDENCE_HAIRCUT,
            "evidence_cap_bits": I_CAP_BITS,
            "alpha_independent": 2.0 ** (-total_indep),
            "alpha_effective": 2.0 ** (-eff)}


def false_attribution(alpha_eff, ms=(1, 10, 100, 1000, 10000)):
    return [{"projects_scanned": M,
             "p_at_least_one_false_match": 1.0 - (1.0 - alpha_eff) ** M}
            for M in ms]


def wsi(markers, ev, pl):
    import numpy as np
    approved = {mid: m for mid, m in markers.items() if m.get("approved", True)}
    # expected evidence in a verbatim copy, per marker family, weighted by survival
    E_raw = 0.0
    for mid, m in approved.items():
        inst = int(sum(p["count"] for p in pl if p["marker"] == mid))
        E_raw += marker_evidence_bits(mid, m, inst) * m["survival_prior"]
    E = E_raw
    # safety discount from the worst-scoring prose marker (all markers inherit it)
    prose = [m for mid, m in approved.items() if "R" in m]
    r_point = max(m["R"] for m in prose)
    r_hi = max(m["R_ci95"][1] for m in prose)
    margin = 1.0 - r_hi
    point = E * (1.0 - r_point)
    # CI: bootstrap the fitted R draws (shared) x a declared x10 uncertainty on p_bg.
    # The p_bg factor is applied proportionally to the evidence bits of the set.
    n = len(prose[0]["r_draws"])
    max_R = np.max(np.vstack([m["r_draws"] for m in prose]), axis=0)
    p_min = max(min(m["p_bg"] for m in approved.values()), P_FLOOR)
    p_max = min(1.0, p_min * 10.0)          # declared sensitivity, not a CI claim
    ratio_lo = bits(p_max) / max(bits(p_min), 1e-12)
    rng = np.random.default_rng(BOOT_SEED)
    phi = rng.uniform(ratio_lo, 1.0, size=n)
    w = (E * phi) * (1.0 - max_R)
    lo, hi = float(np.quantile(w, 0.025)), float(np.quantile(w, 0.975))
    return {"expected_evidence_bits_verbatim_copy": round(E_raw, 3),
            "evidence_bits_used_for_WSI": round(E, 3),
            "safety_discount_1_minus_R": round(1.0 - r_point, 4),
            "safety_margin_1_minus_R_ci_hi": round(margin, 4),
            "WSI_bits": round(point, 3),
            "WSI_ci95": [round(lo, 3), round(hi, 3)],
            "WSI_conservative_bits": round(E * margin, 3),
            "note": ("WSI = expected evidence bits in a verbatim copy x (1 - R); the "
                     "false-positive alpha separately applies a 50%% haircut and a "
                     "%.0f-bit cap, so alpha is the more conservative quantity" % I_CAP_BITS)}


# ---------------------------------------------------------------------------
# markdown scanning / insertion
# ---------------------------------------------------------------------------
def normalize_md(text):
    return MF.normalize(text)


def checks_as_dicts(m):
    out = []
    for c in (m.get("checks") or m.get("gate_checks") or []):
        if isinstance(c, dict):
            out.append({"check": c.get("check"), "pass": bool(c.get("pass")),
                        "evidence": c.get("evidence")})
        else:
            out.append({"check": c[0], "pass": bool(c[1]), "evidence": c[2]})
    return out


def _iter_table_blocks(lines):
    i = 0
    while i < len(lines):
        if lines[i].strip().startswith("|"):
            j = i
            block = []
            while j < len(lines) and lines[j].strip().startswith("|"):
                block.append(lines[j])
                j += 1
            yield i, block
            i = j
        else:
            i += 1


def structural_table_hits(text):
    lines = text.splitlines()
    hits = 0
    for _, block in _iter_table_blocks(lines):
        if len(block) < 3:
            continue
        head = block[0]
        sep = block[1].strip()
        if not re.match(r"^\|?[\s:|-]+\|?$", sep):
            continue
        if any(t in head.lower() or t in head for t in ("fold", "折")):
            data_rows = len(block) - 2
            if data_rows == 3:
                hits += 1
    return hits


def scan_text(text, markers):
    """Return {marker_id: instance_count} for one document."""
    found = {}
    norm = normalize_md(text)
    for mid, m in markers.items():
        if m["kind"] == "prose":
            c = sum(norm.count(normalize_md(v)) for v in m["variants"])
            if c:
                found[mid] = c
        elif mid == "NM-01":
            names = set(re.findall(m["signature"]["regex"], text, re.I))
            if names:
                found[mid] = len(names)
        elif mid == "OUT-01":
            c = len(re.findall(m["signature"]["regex"], text, re.I))
            if c:
                found[mid] = c
        elif mid == "ST-01":
            c = structural_table_hits(text)
            if c:
                found[mid] = c
    return found


def read_markdown_tree(root):
    out = []
    for base, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in (".git", ".venv", "build", "node_modules",
                                                "runtime_store", "outsides", "__pycache__")]
        for fn in sorted(files):
            if not fn.lower().endswith(".md"):
                continue
            p = os.path.join(base, fn)
            try:
                with open(p, encoding="utf-8", errors="replace") as fh:
                    out.append((os.path.relpath(p, root), fh.read()))
            except OSError:
                continue
    return out


def _heading_level(line):
    m = re.match(r"^(#{1,6})\s+", line)
    return len(m.group(1)) if m else None


def find_section(lines, anchor):
    """Return (start_idx, end_idx) for the section introduced by `anchor`.

    Fenced code is skipped: a "# comment" inside a ``` block is not a heading. If the
    anchor is a heading, the section ends at the next heading of the same or higher
    level; if it is a plain line (e.g. "Reproduce, in order:"), it ends at the next
    heading of any level.
    """
    in_fence = False
    idx = None
    for i, ln in enumerate(lines):
        if ln.strip() == anchor.strip() and not in_fence:
            idx = i
            break
        if ln.strip().startswith("```"):
            in_fence = not in_fence
    if idx is None:
        return None
    lvl = _heading_level(lines[idx])
    fence = False
    j = idx + 1
    while j < len(lines):
        s = lines[j].strip()
        if s.startswith("```"):
            fence = not fence
        elif not fence:
            l2 = _heading_level(lines[j])
            if l2 is not None and (lvl is None or l2 <= lvl):
                break
        j += 1
    return idx, j


def insert_block(text, anchor, block):
    """Insert `block` at the end of the anchor section; idempotent.

    Returns (new_text, status) where status in {"inserted", "already", "anchor_missing",
    "fence_guard"}.
    """
    lines = text.splitlines()
    sec = find_section(lines, anchor)
    if sec is None:
        return text, "anchor_missing"
    i, j = sec
    # idempotency: any substantive line of the block already present in the section
    body = "\n".join(lines[i:j])
    meaningful = [b.strip() for b in block if len(b.strip()) >= 12]
    if meaningful and any(b in body for b in meaningful):
        return text, "already"
    k = j
    while k > i + 1 and lines[k - 1].strip() == "":
        k -= 1
    # fence guard: never insert while a code fence is open at the insertion point
    open_fence = False
    for ln in lines[:k]:
        if ln.strip().startswith("```"):
            open_fence = not open_fence
    if open_fence:
        return text, "fence_guard"
    new = lines[:k] + [""] + block + [""] + lines[k:]
    return "\n".join(new) + ("\n" if text.endswith("\n") else ""), "inserted"


def apply_plan(pl, write=False, signoff=None):
    import numpy as np  # noqa: F401  (kept for parity with the other tools)
    if write and not signoff:
        raise SystemExit("refusing --write without a valid --signoff JSON")
    results = []
    for p in pl:
        path = os.path.join(ROOT, p["file"])
        if not os.path.exists(path):
            results.append({**p, "status": "file_missing"})
            continue
        if not path.lower().endswith(".md"):
            results.append({**p, "status": "not_markdown_refused"})
            continue
        text = open(path, encoding="utf-8").read()
        block = get_block(p)
        new, status = insert_block(text, p["anchor"], block)
        applied = False
        if write and status == "inserted":
            tmp = path + ".wm-tmp"
            with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(new)
            os.replace(tmp, path)
            applied = True
        elif not write and status == "inserted":
            status = "would_insert"
        results.append({**p, "status": status, "applied": applied,
                        "block": block})
    if write:
        for r in results:
            if r.get("applied"):
                log("embedded %s in %s" % (r["marker"], r["file"]))
    return results


def get_block(p):
    for e in EMBED_PLAN:
        if e["file"] == p["file"] and e["anchor"] == p["anchor"] and e["marker"] == p["marker"]:
            return list(e["block"])
    return []


def _placement_block_present(text, anchor, block):
    """True when the placement's block is already in its target section.

    Same idempotency rule as insert_block(): a substantive line of the block
    must appear inside the anchor's section.  This is what makes "embedded"
    mean the sentence is in the doc, not merely planned in EMBED_PLAN.
    """
    lines = text.splitlines()
    sec = find_section(lines, anchor)
    if sec is None:
        return False
    i, j = sec
    body = "\n".join(lines[i:j])
    meaningful = [b.strip() for b in block if len(b.strip()) >= 12]
    return bool(meaningful) and any(b in body for b in meaningful)


def placement_presence(pl):
    """Per-placement embedded flag, derived from the doc tree (not the plan)."""
    rows = []
    for p in pl:
        path = os.path.join(ROOT, p["file"])
        embedded = False
        if os.path.exists(path):
            try:
                text = open(path, encoding="utf-8").read()
            except OSError:
                text = ""
            embedded = _placement_block_present(text, p["anchor"], get_block(p))
        rows.append({"file": p["file"], "anchor": p["anchor"], "marker": p["marker"],
                     "embedded": bool(embedded)})
    return rows


def operation_point(markers, pl, ev, strength):
    """The pinned release-gate operation point, evaluated against the doc tree.

    This is the block that used to be implicit: copy depth d*, detector k, the
    TPR floor, the alpha scanning scope, and the conservative WSI floor.  The
    gate passes only when every one of them holds on the *embedded* placements,
    so the check cannot report success at p_detect = 0.615 against a 0.75 floor.
    """
    presence = placement_presence(pl)
    embedded = [p for p, r in zip(pl, presence) if r["embedded"]]
    n_planned = total_placements(pl)
    n_embedded = total_placements(embedded)
    s_eff = survival_eff(markers, embedded) if embedded else 0.0
    n_needed = redundancy_needed(Q_COPY, s_eff, K_DETECT, TARGET_P_DET, D_STAR) \
        if s_eff > 0 else None
    curve = detection_curve(n_embedded, Q_COPY, s_eff, (D_STAR,), K_DETECT)[0] \
        if s_eff > 0 else {"p_detect_ge%d" % K_DETECT: 0.0}
    p_det = curve["p_detect_ge%d" % K_DETECT]
    fa = false_attribution(ev["alpha_effective"])
    alpha_at_scope = next((r["p_at_least_one_false_match"] for r in fa
                           if r["projects_scanned"] == OPERATION_POINT["alpha_scope_projects"]),
                          None)
    wsi_c = strength["WSI_conservative_bits"]
    alpha_ok = (alpha_at_scope is not None and
                alpha_at_scope <= OPERATION_POINT["alpha_eff_max"] + 1e-12)
    checks = {
        "tpr_at_floor": bool(p_det >= OPERATION_POINT["tpr_floor"]),
        "placements_at_least_needed": bool(n_needed is not None and n_embedded >= n_needed),
        "all_planned_placements_embedded": bool(n_embedded == n_planned),
        "alpha_within_scope": bool(alpha_ok),
        "wsi_conservative_at_floor": bool(
            wsi_c >= OPERATION_POINT["wsi_conservative_floor_bits"]),
    }
    by_marker = {}
    for p in embedded:
        by_marker[p["marker"]] = by_marker.get(p["marker"], 0) + int(p["count"])
    return {
        "copy_depth": OPERATION_POINT["copy_depth"],
        "detector_k": OPERATION_POINT["detector_k"],
        "tpr_floor": OPERATION_POINT["tpr_floor"],
        "alpha_scope": {
            "projects_scanned": OPERATION_POINT["alpha_scope_projects"],
            "alpha_eff_max": OPERATION_POINT["alpha_eff_max"],
            "alpha_eff_at_scope": alpha_at_scope,
        },
        "wsi_conservative_floor_bits": OPERATION_POINT["wsi_conservative_floor_bits"],
        "wsi_conservative_bits": wsi_c,
        "n_needed": n_needed,
        "n_planned": n_planned,
        "n_embedded": n_embedded,
        "embedded_by_marker": by_marker,
        "placements_missing": [r["file"] + " :: " + r["anchor"] for r in presence
                               if not r["embedded"]],
        "s_eff_embedded": round(s_eff, 4),
        "p_detect_ge_k": p_det,
        "p_detect_source": ("binomial tail over the %d embedded placements at "
                            "d* = %.2f, k = %d, s_eff = %.4f"
                            % (n_embedded, D_STAR, K_DETECT, s_eff)),
        "checks": checks,
        "meets_floor": bool(all(checks.values())),
        "note": ("every check must hold; the 2026-12-12 finding was 16 embedded "
                 "placements -> p_detect 0.615 vs a 0.75 floor, with no gate"),
    }


# ---------------------------------------------------------------------------
# commands
# ---------------------------------------------------------------------------
def build_registry():
    model = load_model()
    corpus = load_corpus()
    texts = load_raw_texts()
    prev_created = None
    if os.path.exists(REGISTRY_PATH):
        try:
            with open(REGISTRY_PATH, encoding="utf-8") as fh:
                prev_created = json.load(fh).get("createdUtc")
        except (OSError, ValueError):
            prev_created = None
    ctx = {"model": model, "ref_hashes": corpus["ref_hashes"],
           "z_all": corpus["z_all"], "n_items": corpus["n_items"],
           "n_ref": corpus["n_ref"], "texts_all": texts or []}
    if texts:
        cnt, ntok = token_stats(texts)
        ctx["tok_counts"] = (cnt, ntok)
    else:
        ctx["tok_counts"] = (None, 0)
    markers = build_markers(ctx)
    pl = placements(markers)
    T = total_placements(pl)
    s_eff = survival_eff(markers, pl)
    ev = evidence_summary(markers, pl)
    det = detection_curve(T, Q_COPY, s_eff,
                          (0.02, 0.05, 0.10, 0.25, 0.50, 0.75, 1.00))
    n_min = redundancy_needed(Q_COPY, s_eff, K_DETECT, TARGET_P_DET, D_STAR)
    fa = false_attribution(ev["alpha_effective"])
    strength = wsi(markers, ev, pl)
    op = operation_point(markers, pl, ev, strength)
    approved_markers = {mid: m for mid, m in markers.items() if m.get("approved", True)}
    gates_all = all(all(c["pass"] for c in checks_as_dicts(m))
                    for m in approved_markers.values())
    # strip numpy draws before serialising
    serial = {}
    for mid, m in markers.items():
        mm = {k: v for k, v in m.items() if k not in ("r_draws",)}
        if "screening" in mm:
            mm["screening"] = [{k: v for k, v in r.items()} for r in mm["screening"]]
        serial[mid] = mm
    reg = {
        "tool": "tools/memetic_watermark.py",
        "createdUtc": utcnow(),
        "previousCreatedUtc": prev_created,
        "release": RELEASE,
        "status": ("OPEN, HARMLESS, SUB-CRITICAL provenance markers. Attribution aid "
                   "only; not DRM, not licence enforcement, not tracking, not targeting. "
                   "Only LX-01 and LX-02 are approved and embedded; the other four "
                   "definitions are retained but NOT approved."),
        "approval": {
            "approved_markers": list(APPROVED_MARKERS),
            "not_approved_markers": sorted(mid for mid in markers if mid not in APPROVED_MARKERS),
            "approved_by": APPROVED_BY,
            "approved_utc": APPROVED_UTC,
            "placements_approved": total_placements(pl),
            "design_doc": "doc/v10.1/memetic_watermark_design.md",
            "release": RELEASE,
            "note": APPROVAL_NOTE,
        },
        "boundaries": {
            "purpose": "provenance evidence for copies of this project's docs",
            "not": ["DRM", "licence enforcement", "tracking", "beacon", "targeting",
                    "condition of the LGPL-3.0 licence", "proof of copying"],
            "network": "none (no networking module imported; see selftest)",
            "hidden_payload": "none (all markers are visible text; registry is public)",
            "writes": "doc/ only; apply --write requires a signed review JSON",
            "removal": "allowed and documented; LGPL-3.0 modification freedom is intact",
        },
        "model": {
            "path": "doc/v10.1/memetic_data/latest/feature_model.json",
            "sha256": sha256_file(MODEL_PATH),
            "formula": model["formula"],
            "feature_keys": model["feature_keys"],
            "s_gen": model["s_gen"], "gen_dt_min": model["gen_dt_min"],
            "w": model["w"], "w_ci95": model["w_ci95"],
            "mu_ref": model["mu_ref"], "sd_ref": model["sd_ref"],
            "heldout_r2": model["validation"]["5fold_short_text"]["fitted"]["r2"],
            "heldout_mae": model["validation"]["5fold_short_text"]["fitted"]["mae"],
            "prediction_ceiling_note": ("headline features explain < 1% of the spread "
                                        "proxy variance; R is an index, not R0"),
        },
        "corpus": {
            "items_file": "doc/v10.1/memetic_data/latest/items_features_hashed.json",
            "items_sha256": sha256_file(ITEMS_PATH),
            "n_items": corpus["n_items"], "n_reference_items": corpus["n_ref"],
            "raw_manifest_sha256": (sha256_file(RAW_MANIFEST_PATH)
                                    if os.path.exists(RAW_MANIFEST_PATH) else None),
            "n_raw_texts": len(texts) if texts else 0,
            "raw_archive_used": bool(texts),
        },
        "gates": {"R_MAX": R_MAX, "R_CI_HI_MAX": R_CI_HI_MAX, "P_BG_MAX": P_BG_MAX,
                  "HAMMING_MIN": HAMMING_MIN, "CHARS": [CHARS_MIN, CHARS_MAX],
                  "EMOTION_MAX": EMOTION_MAX, "P_FLOOR": P_FLOOR, "KAPPA": KAPPA,
                  "L_EFF": L_EFF, "DEPENDENCE_HAIRCUT": DEPENDENCE_HAIRCUT,
                  "Q_COPY": Q_COPY, "K_DETECT": K_DETECT,
                  "TARGET_P_DET": TARGET_P_DET, "D_STAR": D_STAR},
        "selection_rule": ("argmax R over the curated candidate pool subject to every "
                           "gate; ties broken by lower p_bg"),
        "markers": serial,
        "evidence": ev,
        "operation_point": op,
        "detection": {"T_placements": T, "q": Q_COPY, "s_eff": round(s_eff, 4),
                      "k": K_DETECT, "by_depth": det,
                      "redundancy": {"target_p_det": TARGET_P_DET, "d_star": D_STAR,
                                     "n_needed": n_min,
                                     "n_planned": T,
                                     "n_embedded": op["n_embedded"],
                                     "p_detect_ge_k_at_d_star": op["p_detect_ge_k"],
                                     "meets_target": op["meets_floor"]}},
        "false_attribution": {
            "alpha_effective": ev["alpha_effective"],
            "alpha_single_weakest_marker": max(m["p_bg"] for m in approved_markers.values()),
            "by_projects_scanned": fa,
            "iid_assumption": ("product of per-marker p_bg under independence; the set "
                               "evidence is haircut 50%% and capped at %.0f bits" % I_CAP_BITS),
            "conservative_reading": ("for a single marker the false-positive rate is its "
                                     "p_bg (4.2e-5 prose .. 2e-3 table); the set-level "
                                     "alpha should be quoted only as a null-model bound"),
        },
        "strength": strength,
        "embed_plan": [dict(p, status="planned") for p in pl],
        "harmlessness": {
            "gates_all_pass": bool(gates_all),
            "gates_scope": "approved markers (LX-01, LX-02)",
            "automated_checks_per_marker": {
                mid: checks_as_dicts(m) for mid, m in markers.items()
            },
            "attestation_required": [
                "markers name no person, group, nationality or profession",
                "markers make no factual claim about the world and cite no source",
                "markers carry no urgency, no deadline and no call to act",
                "markers are not personalised, not per-recipient and not hidden",
                "markers do not alter program behaviour or interoperability",
                "markers will not be used to accuse anyone without human review",
            ],
        },
        "review": {"required": True, "registry_is_public": True,
                   "approved_markers": list(APPROVED_MARKERS),
                   "not_approved_markers": sorted(mid for mid in markers
                                                  if mid not in APPROVED_MARKERS),
                   "user_approval_recorded": True,
                   "signoff_template": "doc/v10.1/memetic_data/latest/watermark_signoff.template.json"},
    }
    return reg, ctx, markers, pl


def write_registry(reg):
    os.makedirs(DATA, exist_ok=True)
    with open(REGISTRY_PATH, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(reg, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    tmpl = {
        "release": RELEASE,
        "reviewer": "",
        "reviewed_utc": "",
        "registry_sha256": sha256_file(REGISTRY_PATH),
        "attest": {
            "all_automated_checks_reviewed": False,
            "harmlessness_accepted": False,
            "no_targeting_no_personal_data": False,
            "deception_and_urgency_absent": False,
            "lgpl_modification_freedom_intact": False,
            "limits_and_false_positive_risk_accepted": False,
            "markers_are_visible_and_removable": False,
        },
    }
    with open(SIGNOFF_TEMPLATE, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(tmpl, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    log("wrote %s" % REGISTRY_PATH)
    log("wrote %s" % SIGNOFF_TEMPLATE)


def cmd_plan(args):
    reg, ctx, markers, pl = build_registry()
    write_registry(reg)
    summary = {
        "release": reg["release"],
        "markers": {mid: {"text": m.get("text") or m.get("carrier") or m.get("signature", {}).get("example"),
                          "R": m.get("R", m.get("carrier_R")),
                          "R_ci95": m.get("R_ci95", m.get("carrier_R_ci95")),
                          "p_bg": m["p_bg"],
                          "bits": m["evidence_bits"]}
                    for mid, m in reg["markers"].items()},
        "placements": reg["detection"]["T_placements"],
        "s_eff": reg["detection"]["s_eff"],
        "evidence_effective_bits": reg["evidence"]["I_effective_bits"],
        "alpha_effective": reg["evidence"]["alpha_effective"],
        "redundancy": reg["detection"]["redundancy"],
        "WSI_bits": reg["strength"]["WSI_bits"],
        "WSI_ci95": reg["strength"]["WSI_ci95"],
        "gates_all_pass": reg["harmlessness"]["gates_all_pass"],
        "writes": [REGISTRY_PATH, SIGNOFF_TEMPLATE],
    }
    sys.stdout.write(json.dumps(summary, ensure_ascii=False, indent=1) + "\n")
    return 0


REQUIRED_ATTEST = (
    "all_automated_checks_reviewed", "harmlessness_accepted",
    "no_targeting_no_personal_data", "deception_and_urgency_absent",
    "lgpl_modification_freedom_intact", "limits_and_false_positive_risk_accepted",
    "markers_are_visible_and_removable",
)


def load_signoff(path):
    d = json.load(open(path, encoding="utf-8"))
    if d.get("release") != RELEASE:
        raise SystemExit("signoff release mismatch")
    att = d.get("attest") or {}
    missing = [k for k in REQUIRED_ATTEST if att.get(k) is not True]
    if missing:
        raise SystemExit("signoff attestations not all true: %s" % missing)
    if not d.get("reviewer") or not d.get("reviewed_utc"):
        raise SystemExit("signoff missing reviewer/reviewed_utc")
    return d


def cmd_apply(args):
    pl = placements()
    signoff = None
    if args.write:
        if not args.signoff:
            raise SystemExit("--write requires --signoff <json>")
        signoff = load_signoff(args.signoff)
        got = sha256_file(args.signoff)
        if os.path.exists(REGISTRY_PATH):
            want = signoff.get("registry_sha256") or ""
            have = sha256_file(REGISTRY_PATH)
            if want != have:
                raise SystemExit("signoff was signed against a different registry "
                                 "(want %s..., have %s...); re-run plan and re-review"
                                 % (want[:12], have[:12]))
        log("signoff ok (%s, sha256 %s...)" % (signoff["reviewer"], got[:12]))
    results = apply_plan(pl, write=args.write, signoff=signoff)
    lines = ["# Pending watermark edits (generated, doc-only)", "",
             "Generated %s by `tools/memetic_watermark.py apply`." % utcnow(), "",
             "Status: **nothing is applied** in a dry-run. `would_insert` means the",
             "block is proposed; `already` means the registered sentence is present in",
             "the target section; `inserted` means it was written in this run.",
             "", "| file | anchor | marker | mode | count | status | applied |",
             "|---|---|---|---|---|---|---|"]
    for r in results:
        lines.append("| `%s` | %s | %s | %s | %d | %s | %s |" %
                     (r["file"], r["anchor"], r["marker"], r["mode"],
                      r["count"], r["status"], "yes" if r.get("applied") else "no"))
    lines += ["", "## Proposed blocks", ""]
    for r in results:
        lines += ["### %s -> %s" % (r["file"], r["marker"]), "", "````markdown"]
        lines += r.get("block") or []
        lines += ["````", ""]
    os.makedirs(DATA, exist_ok=True)
    with open(PENDING_PATH, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines) + "\n")
    log("wrote %s" % PENDING_PATH)
    print(json.dumps({"write": bool(args.write),
                      "results": [{k: r[k] for k in ("file", "anchor", "marker",
                                                     "mode", "count", "status")}
                                  for r in results]}, ensure_ascii=False, indent=1))
    return 0


def cmd_verify(args):
    reg_path = args.registry or REGISTRY_PATH
    if not os.path.exists(reg_path):
        raise SystemExit("registry missing; run `plan` first: %s" % reg_path)
    reg = json.load(open(reg_path, encoding="utf-8"))
    all_markers = reg["markers"]
    markers = {mid: m for mid, m in all_markers.items() if m.get("approved", True)}
    root = os.path.abspath(args.root or ROOT)
    docs = read_markdown_tree(root)
    hits = []
    excl_abs = {os.path.normcase(os.path.abspath(p))
                for p in (DESIGN_DOC, PENDING_PATH) if os.path.exists(p)}
    try:
        registry_rel = os.path.relpath(DESIGN_DOC, root)
    except ValueError:
        registry_rel = DESIGN_DOC
    for rel, text in docs:
        found = scan_text(text, markers)
        if found:
            abs_p = os.path.normcase(os.path.abspath(os.path.join(root, rel)))
            hits.append({"file": rel, "markers": found,
                         "is_registry_doc": abs_p in excl_abs})
    evidence = 0.0
    per_marker = {}
    for h in hits:
        if h["is_registry_doc"]:
            continue
        for mid, n in h["markers"].items():
            b = marker_evidence_bits(mid, markers[mid], n)
            evidence += b
            per_marker.setdefault(mid, {"instances": 0, "bits": 0.0})
            per_marker[mid]["instances"] += n
            per_marker[mid]["bits"] = round(per_marker[mid]["bits"] + b, 3)
    eff = min(evidence * DEPENDENCE_HAIRCUT, I_CAP_BITS)
    alpha = 2.0 ** (-eff)
    out = {
        "registry": os.path.relpath(reg_path, ROOT) if os.path.exists(reg_path) else reg_path,
        "release": reg.get("release"),
        "approved_markers": sorted(markers),
        "not_approved_markers": sorted(mid for mid in all_markers if mid not in markers),
        "root": root,
        "files_scanned": len(docs),
        "files_with_markers": len(hits),
        "evidence_files": len([h for h in hits if not h["is_registry_doc"]]),
        "hits": hits,
        "registry_doc_excluded_from_evidence": registry_rel,
        "evidence_bits_independent": round(evidence, 2),
        "evidence_bits_effective": round(eff, 2),
        "false_positive_bound_alpha": alpha,
        "per_marker": per_marker,
        "verdict": ("markers present, consistent with material derived from this "
                    "project's documentation; NOT proof of copying, NOT proof of "
                    "licence violation; human review required"),
        "caveats": [
            "markers are openly published and removable; a paraphrase or rename can strip them",
            "a match can also arise from independent reuse of the same harmless motif",
            "markers do not establish who copied from whom, intent, or commercial use",
            "LGPL-3.0 permits commercial use; a licence violation is a separate legal question",
        ],
    }
    if not evidence:
        out["verdict"] = ("no evidence-bearing marker instances found; the only hits "
                          "are in the excluded public registry / dry-run scratch file "
                          "- nothing to infer")
    if args.json:
        sys.stdout.write(json.dumps(out, ensure_ascii=False, indent=1) + "\n")
    else:
        print("files scanned: %d, with markers: %d (evidence-bearing: %d)" %
              (len(docs), len(hits), out["evidence_files"]))
        print("approved markers: %s (not approved: %s)" %
              (", ".join(sorted(markers)),
               ", ".join(out["not_approved_markers"]) or "none"))
        for h in hits:
            print("  %s%s: %s" % (h["file"], " [registry doc]" if h["is_registry_doc"] else "",
                                  ", ".join("%s x%d" % (k, v) for k, v in h["markers"].items())))
        print("evidence: %.1f bits independent, %.1f bits effective" % (evidence, eff))
        print("false-positive bound alpha = %.3g" % alpha)
        print("verdict: %s" % out["verdict"])
    return 0


def cmd_check(args):
    reg, ctx, markers, pl = build_registry()
    approved = {mid: m for mid, m in markers.items() if m.get("approved", True)}
    not_approved = sorted(mid for mid in markers if mid not in approved)
    bad = []
    for mid, m in approved.items():
        for c in checks_as_dicts(m):
            if not c["pass"]:
                bad.append((mid, c["check"], c["evidence"]))
    op = reg["operation_point"]
    chk = op["checks"]
    print("markers (approved): %s" % ", ".join(sorted(approved)))
    print("markers (retained, NOT approved): %s" % (", ".join(not_approved) or "none"))
    print("harmlessness gate failures: %s" % (bad or "none"))
    print("harmlessness gates pass: %s" % ("YES" if not bad else "NO"))
    print("evidence (effective): %.1f bits, alpha %.3g" %
          (reg["evidence"]["I_effective_bits"], reg["evidence"]["alpha_effective"]))
    print("")
    print("PINNED OPERATION POINT (release gate):")
    print("  copy depth d*        : %.2f" % op["copy_depth"])
    print("  detector k          : %d marker instances" % op["detector_k"])
    print("  TPR floor            : %.2f" % op["tpr_floor"])
    print("  alpha scope          : %d projects scanned (alpha_eff_max %.4g)"
          % (op["alpha_scope"]["projects_scanned"],
             op["alpha_scope"]["alpha_eff_max"]))
    print("  WSI conservative floor: %.2f bits" % op["wsi_conservative_floor_bits"])
    print("")
    print("  placements            : planned %d, embedded %d, n_needed %s  -> %s"
          % (op["n_planned"], op["n_embedded"], op["n_needed"],
             "PASS" if chk["placements_at_least_needed"] else "FAIL"))
    print("  p_detect(k=%d, d*=%.2f): %.4f vs floor %.2f  -> %s"
          % (op["detector_k"], op["copy_depth"], op["p_detect_ge_k"],
             op["tpr_floor"], "PASS" if chk["tpr_at_floor"] else "FAIL"))
    print("  alpha at %d projects : %.6g vs max %.4g  -> %s"
          % (op["alpha_scope"]["projects_scanned"],
             op["alpha_scope"]["alpha_eff_at_scope"] or 0.0,
             op["alpha_scope"]["alpha_eff_max"],
             "PASS" if chk["alpha_within_scope"] else "FAIL"))
    print("  WSI conservative      : %.3f bits vs floor %.2f  -> %s"
          % (op["wsi_conservative_bits"], op["wsi_conservative_floor_bits"],
             "PASS" if chk["wsi_conservative_at_floor"] else "FAIL"))
    if not chk["all_planned_placements_embedded"]:
        print("  placements not embedded: %s" % "; ".join(op["placements_missing"]))
    print("  p_detect basis        : %s" % op["p_detect_source"])
    gate_ok = bool(op["meets_floor"])
    print("")
    print("operation-point gate: %s" % ("PASS" if gate_ok else "FAIL"))
    print("overall release gate: %s" % ("PASS" if (gate_ok and not bad) else "FAIL"))
    return 0 if (gate_ok and not bad) else 1


# ---------------------------------------------------------------------------
# selftests
# ---------------------------------------------------------------------------
def _imports_of(path):
    tree = ast.parse(open(path, encoding="utf-8").read())
    mods = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            mods.extend(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            mods.append(node.module.split(".")[0])
    return sorted(set(mods))


def selftest_no_network():
    banned = {"urllib", "requests", "http", "socket", "smtplib", "ftplib",
              "telnetlib", "aiohttp", "httpx", "ssl", "xmlrpc"}
    mods = _imports_of(os.path.abspath(__file__))
    bad = [m for m in mods if m in banned]
    print("imports:", mods)
    print("networking imports:", bad or "none")
    print("network-capable modules loaded:",
          [m for m in ("socket", "urllib.request", "requests", "http.client")
           if m in sys.modules] or "none")
    return 0 if not bad else 1


def selftest_logic():
    ok = True
    demo = "## A\n\ntext\n\n## B\n\nmore\n"
    new, st = insert_block(demo, "## A", ["> marker line"])
    ok &= (st == "inserted" and "> marker line" in new and new.index("> marker line") < new.index("## B"))
    again, st2 = insert_block(new, "## A", ["> marker line"])
    ok &= (st2 == "already" and again == new)
    _, st3 = insert_block(demo, "## Missing", ["> x"])
    ok &= st3 == "anchor_missing"
    fenced = "## A\n\n```\ncode\n```\n\n## B\n"
    _, st4 = insert_block(fenced, "## A", ["> x"])
    ok &= st4 == "inserted"
    tabel = ("| fold | line |\n|---|---|\n| 1 | a |\n| 2 | b |\n| 3 | c |\n")
    ok &= structural_table_hits(tabel) == 1
    tabel4 = ("| fold | line |\n|---|---|\n| 1 | a |\n| 2 | b |\n| 3 | c |\n| 4 | d |\n")
    ok &= structural_table_hits(tabel4) == 0
    markers = {"NM-01": {"kind": "identifier",
                         "signature": {"regex": r"\bfold_(?:fern|moss|reed|willow)(?:_[a-z]+)*\b",
                                       "names": ["fold_fern", "fold_moss"]}}}
    found = scan_text("x fold_fern y fold_moss z fold_fern", markers)
    ok &= found == {"NM-01": 2}
    # binomial sanity
    ok &= abs(binom_tail_ge(10, 1.0, 2) - 1.0) < 1e-12
    ok &= binom_tail_ge(10, 0.0, 1) == 0.0
    ok &= 0.0 < binom_tail_ge(10, 0.5, 1) < 1.0
    # pinned operation point: the historical 16 placements are below the floor;
    # the 21-placement release is above it, and 21 is the minimum that clears it.
    s_eff_ref = 0.8375  # the historical 10x LX-02 (0.80) + 6x LX-01 (0.90) mix
    p16 = detection_curve(16, Q_COPY, s_eff_ref, (D_STAR,), K_DETECT)[0]["p_detect_ge2"]
    p21 = detection_curve(21, Q_COPY, s_eff_ref, (D_STAR,), K_DETECT)[0]["p_detect_ge2"]
    ok &= p16 < TARGET_P_DET <= p21
    ok &= redundancy_needed(Q_COPY, s_eff_ref, K_DETECT, TARGET_P_DET, D_STAR) == 21
    ok &= (D_STAR, K_DETECT, TARGET_P_DET) == (0.25, 2, 0.75)
    ok &= OPERATION_POINT["alpha_scope_projects"] == 1000
    ok &= OPERATION_POINT["alpha_eff_max"] == 0.006
    print("selftest-logic:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


# ---------------------------------------------------------------------------
def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("plan", help="screen markers + write registry (no doc edits)")
    p.set_defaults(func=cmd_plan)
    a = sub.add_parser("apply", help="propose/apply embeddings (doc-only, gated)")
    a.add_argument("--write", action="store_true")
    a.add_argument("--signoff", default=None)
    a.set_defaults(func=cmd_apply)
    v = sub.add_parser("verify", help="read-only marker scan")
    v.add_argument("--root", default=None)
    v.add_argument("--registry", default=None)
    v.add_argument("--json", action="store_true")
    v.set_defaults(func=cmd_verify)
    c = sub.add_parser("check", help="re-run harmlessness gates")
    c.set_defaults(func=cmd_check)
    ap.add_argument("--selftest-no-network", action="store_true")
    ap.add_argument("--selftest-logic", action="store_true")
    args = ap.parse_args(argv)
    if args.selftest_no_network:
        return selftest_no_network()
    if args.selftest_logic:
        return selftest_logic()
    if not getattr(args, "func", None):
        ap.print_help()
        return 2
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
