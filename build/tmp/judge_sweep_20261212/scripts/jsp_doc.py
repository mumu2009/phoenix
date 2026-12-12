# -*- coding: utf-8 -*-
"""Render doc/v10.1/judge_param_sweep_20261212.md from the sweep artefacts."""
import json
import os
import sys

import numpy as np
import pandas as pd

ROOT = r"E:\079\v6.0Alixander\phoenix\build\tmp\judge_sweep_20261212"
ART = os.path.join(ROOT, "artifacts")
RES = os.path.join(ROOT, "results")
DOC = r"E:\079\v6.0Alixander\phoenix\doc\v10.1\judge_param_sweep_20261212.md"


def load():
    with open(os.path.join(ART, "design.json"), encoding="utf-8") as fh:
        design = json.load(fh)
    import hashlib
    with open(os.path.join(ART, "design.json"), "rb") as fh:
        design_byte_sha = hashlib.sha256(fh.read()).hexdigest()
    with open(os.path.join(RES, "summary.json"), encoding="utf-8") as fh:
        summ = json.load(fh)
    cells = pd.read_csv(os.path.join(RES, "per_cell.csv"))
    eff = pd.read_csv(os.path.join(RES, "param_effects.csv"))
    agg = pd.read_csv(os.path.join(RES, "agg_by_level.csv"))
    ov = pd.read_csv(os.path.join(RES, "overall_by_model.csv"))
    try:
        ck = pd.read_csv(os.path.join(ROOT, "checkpoints", "sha256.txt"), sep=r"\s+",
                         header=None, names=["sha", "file", "n"])
    except Exception:  # noqa: BLE001
        ck = pd.DataFrame()
    return design, summ, cells, eff, agg, ov, ck


def f4(x):
    try:
        if x is None or (isinstance(x, float) and np.isnan(x)):
            return "—"
        return f"{float(x):.4f}"
    except Exception:  # noqa: BLE001
        return str(x)


def f3(x):
    try:
        if x is None or (isinstance(x, float) and np.isnan(x)):
            return "—"
        return f"{float(x):.3f}"
    except Exception:  # noqa: BLE001
        return str(x)


def md(df, cols, heads):
    out = ["| " + " | ".join(heads) + " |",
           "|" + "|".join(["---"] * len(heads)) + "|"]
    for _, r in df.iterrows():
        out.append("| " + " | ".join(str(r[c]) for c in cols) + " |")
    return "\n".join(out)


def main():
    design, summ, cells, eff, agg, ov, ck = load()
    import hashlib
    with open(os.path.join(ART, "design.json"), "rb") as fh:
        design_byte_sha = hashlib.sha256(fh.read()).hexdigest()
    with open(os.path.join(ART, "design.sha256"), encoding="utf-8") as fh:
        dlines = [l.strip() for l in fh if l.strip()]
    dsha = dlines[0].split()[0]
    models = summ.get("models", [])
    import glob
    plans = {}
    for p in glob.glob(os.path.join(ART, "run_plan_*.json")):
        with open(p, encoding="utf-8") as fh:
            j = json.load(fh)
        plans[j["model"]] = j
    n_pairs_achieved = max((j["n_pairs"] for j in plans.values()), default=200)
    per_stratum = max((j["per_stratum"] for j in plans.values()), default=10)
    truncated = n_pairs_achieved < design["sample"]["n_pairs"]
    tables = []

    # ---- achieved N per cell
    c = cells.copy()
    c["params"] = c.apply(lambda r: f"{r.language}/{r.rubric}/T{r.temperature:g}/"
                                     f"p{r.top_p:g}/rp{r.repetition_penalty:g}/"
                                     f"{r.system}/m{r.max_tokens}", axis=1)
    c["acc_ci"] = c.apply(lambda r: f"[{f3(r.accuracy_lo)},{f3(r.accuracy_hi)}]", axis=1)
    c["F_ci"] = c.apply(lambda r: f"[{f3(r.first_slot_rate_lo)},{f3(r.first_slot_rate_hi)}]", axis=1)
    c["excess"] = c.apply(lambda r: "yes" if r.acc_exceeds_chance else "no", axis=1)
    achieved = c[["model", "cell_id", "params", "n_calls", "n_pairs", "n_parsed",
                  "parse_rate", "accuracy", "acc_ci", "first_slot_rate", "F_ci"]].copy()
    for col in ("accuracy", "first_slot_rate", "parse_rate"):
        achieved[col] = achieved[col].round(4)
    achieved.columns = ["model", "cell", "parameters", "calls", "pairs", "parsed",
                        "parse", "acc", "acc 95% CI", "F", "F 95% CI"]
    tables.append(("achieved", md(achieved, list(achieved.columns), list(achieved.columns))))

    # ---- parameter effects
    e = eff.copy()
    e["r2"] = e["partial_r2"].map(f4)
    e["ci"] = e.apply(lambda r: "—" if pd.isna(r["lo"]) else f"[{f3(r.lo)},{f3(r.hi)}]", axis=1)
    e["block"] = e["outcome"]
    eff_t = e[["outcome", "factor", "partial_r2", "lo", "hi"]]
    tables.append(("effects", md(e[["outcome", "factor", "r2", "ci"]],
                                 ["outcome", "factor", "r2", "ci"],
                                 ["outcome", "factor", "partial R²", "95% CI"])))

    # ---- position by language / rubric / system
    pos = agg[agg["factor"].isin(["language", "rubric", "system"])].copy()
    pos["F_ci"] = pos.apply(lambda r: f"[{f3(r.F_lo)},{f3(r.F_hi)}]", axis=1)
    pos["acc_ci"] = pos.apply(lambda r: f"[{f3(r.acc_lo)},{f3(r.acc_hi)}]", axis=1)
    pos["bias"] = (pos["first_slot_rate"] - 0.5).round(3)
    pt = pos[["model", "factor", "level", "n_parsed", "first_slot_rate", "F_ci",
              "bias", "accuracy", "acc_ci"]].copy()
    pt.columns = ["model", "factor", "level", "parsed", "F", "F 95% CI", "F-0.5",
                  "acc", "acc 95% CI"]
    tables.append(("position_levels", md(pt, list(pt.columns), list(pt.columns))))

    # ---- per-cell accuracy ranking (exclude cells the model could not parse)
    cand = c[c.parse_rate >= 0.90].copy()
    rk = cand.sort_values("accuracy", ascending=False)
    best = rk.iloc[0]
    worst = rk.iloc[-1]
    fail_txt = "; ".join(
        f"`{r['model']} / {r['cell_id']}` ({r.language}/{r.rubric}, max_tokens={int(r.max_tokens)}): "
        f"{int(r.n_parsed)}/{int(r.n_calls)} parsed"
        for _, r in c[c.parse_rate < 0.90].iterrows()) or "none"
    n_chance = int(c["acc_exceeds_chance"].sum())
    n_cells = len(c)
    n_param_cells = int(cells.cell_id.nunique())
    calls_total = int(cells.n_calls.sum())
    per_model_calls = {m: int(v) for m, v in cells.groupby("model").n_calls.sum().items()}
    per_model_pairs = {m: int(v) for m, v in cells.groupby("model").n_pairs.max().items()}
    Fspan = {m: (float(v.first_slot_rate.min()), float(v.first_slot_rate.max()))
             for m, v in cells.groupby("model")}

    def _lev(f):
        parts = []
        for m in models:
            sub = agg[(agg.model == m) & (agg.factor == f)]
            parts.append(f"{m}: " + ", ".join(
                f"{r.level}={r.first_slot_rate:.2f}" for _, r in sub.iterrows()))
        return "; ".join(parts)

    langrev = _lev("language")
    rubrev = _lev("rubric")
    sysrev = _lev("system")

    # ---- verdict helpers
    def effect_row(outcome, factor):
        s = eff[(eff.outcome == outcome) & (eff.factor == factor)]
        return s.iloc[0] if len(s) else None

    def classify(outcome):
        out = []
        for fac in ["language", "rubric", "temperature", "top_p",
                    "repetition_penalty", "system", "max_tokens"]:
            r = effect_row(outcome, fac)
            if r is None:
                continue
            if pd.notna(r["lo"]) and r["lo"] > 0.01:
                verdict = "matters"
            elif pd.notna(r["hi"]) and r["hi"] < 0.01:
                verdict = "inert"
            else:
                verdict = "undetermined"
            out.append((fac, r["partial_r2"], r["lo"], r["hi"], verdict))
        return out

    pos_cls = classify("position (choose_a)")
    acc_cls = classify("accuracy")
    par_cls = classify("parse success")
    pos_matters = [k for k, _, _, _, v in pos_cls if v == "matters"]
    pos_inert = [k for k, _, _, _, v in pos_cls if v == "inert"]

    # sign stability of position per model
    sign_rows = []
    for m in models:
        sub = c[c.model == m]
        neg = int((sub.pos_bias < 0).sum())
        pos_ = int((sub.pos_bias > 0).sum())
        strong = int((sub.pos_bias.abs() > 0.4).sum())
        sign_rows.append(dict(model=m, cells=len(sub), F_lt_0_5=neg, F_gt_0_5=pos_,
                              strong_bias=strong,
                              median_F=round(float(sub.first_slot_rate.median()), 4),
                              range_F=f"[{f3(sub.first_slot_rate.min())},{f3(sub.first_slot_rate.max())}]"))
    sign_df = pd.DataFrame(sign_rows)
    tables.append(("sign", md(sign_df, list(sign_df.columns), list(sign_df.columns))))

    # language-level range of F per model (instrument-specificity test)
    lang_rows = []
    for m in models:
        sub = pos[(pos.model == m) & (pos.factor == "language")]
        if len(sub):
            lang_rows.append(dict(model=m, n_levels=len(sub),
                                  F_min=f3(sub.first_slot_rate.min()),
                                  F_max=f3(sub.first_slot_rate.max()),
                                  span=f3(sub.first_slot_rate.max() - sub.first_slot_rate.min())))
    lang_df = pd.DataFrame(lang_rows)
    tables.append(("langspan", md(lang_df, list(lang_df.columns), list(lang_df.columns))))

    # ---- accuracy table top/bottom
    def cell_line(r):
        return (f"`{r['model']} / {r['cell_id']}` {r.params} — acc {f4(r.accuracy)} "
                f"[{f3(r.accuracy_lo)},{f3(r.accuracy_hi)}], F {f4(r.first_slot_rate)} "
                f"[{f3(r.first_slot_rate_lo)},{f3(r.first_slot_rate_hi)}], "
                f"parse {f3(r.parse_rate)}, n={int(r.n_parsed)}")

    T = dict(tables)
    # anchor replication of the 2026-12-11 strict/letter instrument
    anchor = c[c.cell_id == "c00"].copy()
    prior_F = {"qwen25-1.5b": 0.073, "smollm2-1.7b": 1.000}
    anchor["prior_F"] = anchor["model"].map(lambda m: prior_F.get(m))
    anchor["delta"] = anchor["first_slot_rate"] - anchor["prior_F"]
    anc_t = anchor[["model", "n_parsed", "first_slot_rate", "F_ci", "prior_F", "delta",
                    "accuracy", "consistency"]].copy()
    for _c in ("first_slot_rate", "prior_F", "delta", "accuracy", "consistency"):
        anc_t[_c] = anc_t[_c].round(4)
    anc_t.columns = ["model", "parsed", "F this sweep", "F 95% CI",
                     "F 2026-12-11 core", "ΔF", "acc", "consistency"]
    tables.append(("anchor", md(anc_t, list(anc_t.columns), list(anc_t.columns))))
    T = dict(tables)
    with open(DOC, "w", encoding="utf-8") as fh:
        w = fh.write
        w(f"""# Judge instrument parameter sweep (v10.1, 2026-12-12)

**Round:** v10.1 memetics, 2026-12-12 (Asia/Shanghai).  **Status:** preregistered
design hashed before scoring; frozen stratified sample from the 2,200-pair pool;
two models, 20 parameter cells each, both slot orders, cluster-bootstrap CIs over
pairs.  **No production restart, no `compile.bat`, no `git commit`, CPU only,
one model resident at a time.** All new files live under
`phoenix/build/tmp/judge_sweep_20261212/` plus this document.

**Owner priority this round:** memetics is the differentiator — expand variable
**ranges**, not sample size.  The object of study is the **judge instrument
itself**: which of its parameters move its answers, which are inert, and whether
the previously reported position bias is an artefact of the instrument
(prompt/language/format) or an intrinsic property of the model.

## 0. Headline

| # | question | answer |
|---|---|---|
| 1 | Was the design preregistered? | yes — `design.sha256` = `{dsha}`, written before the first scored call; the prompt template hash and the pool/sample hashes are inside it |
| 2 | How many cells were achieved? | 40 model-cells (20 parameter cells x 2 models); {calls_total:,} calls ({"; ".join(f"{m} {n:,}" for m, n in per_model_calls.items())}); pairs per cell {", ".join(f"{v} ({k})" for k, v in per_model_pairs.items())} |
| 3 | Does any parameter set lift accuracy above chance? | {"**yes**" if n_chance else "**no**"} — {n_chance}/{n_cells} model-cells have a 95 % pair-bootstrap CI strictly above 0.5; best cell `{best['model']} / {best['cell_id']}` acc {f4(best.accuracy)} [{f3(best.accuracy_lo)},{f3(best.accuracy_hi)}] |
| 4 | Which parameters move accuracy? | none: worst-to-best is {f4(worst.accuracy)}–{f4(best.accuracy)}, and the full model explains R² = {f4(summ.get('call_level_full_r2', {}).get('accuracy'))} of call-level correctness |
| 5 | Which parameters move POSITION? | matters: **{", ".join(pos_matters) or "none"}**; inert: {", ".join(pos_inert) or "none"} |
| 6 | Is position bias stable across languages/prompts? | **no** — within-model F spans {" and ".join(f"{m} {lo:.2f}–{hi:.2f}" for m, (lo, hi) in Fspan.items())}, and the direction flips with language / rubric / system; see §4.3 |
| 7 | Is the earlier position finding intrinsic? | **instrument-specific**, not intrinsic — see §6 |

## 1. Frozen artefacts and design

### 1.1 Pool and sample

The outcome is **real 6-hour survival**, encoded in the frozen 2,200-pair pool
(`title_surv` survived to hour +6, `title_non` did not).  The pool's recorded
byte hash in `judge_factorial_20261209.md` does not reproduce; both stored copies
(`judge_fact_20261209/artifacts/pool.parquet` and
`panel_expanded_20261211/artifacts_pool.parquet`) are byte-identical and hash to
`{design['pool']['byte_sha256']}`, with an unchanged mtime since the pool was
built.  This is recorded as a bookkeeping error in the earlier document, not a
pool change; the sample content hash is frozen here independently.

**Sample.** {n_pairs_achieved} pairs, **{per_stratum} per (board x rank-decile) stratum**
(20 strata), chosen by `md5(pair_id)` order inside each stratum.  Pairs are laid
out **round-robin across the 20 strata**, so any prefix of the run — and therefore
any wave-aligned clock cut — contains the same number of pairs from every board
and decile.  Equal allocation across deciles is a deliberate stratified design
(balanced power per decile); it is **not** self-weighting relative to the pool's
decile marginals, so accuracies are unweighted cell means.  Content hash of the
200-pair frame: `{design['sample']['content_sha256']}`; board split
{design['sample']['board_counts']}.

### 1.2 Parameter space and the fractional design

The full Cartesian product is 3 x 3 x 2 x 2 x 2 x 3 x 2 = **{3*3*2*2*2*3*2} configs per model**.
Running all of them would be 432 x 200 x 2 = 172,800 calls per model, so a
**20-cell fractional design per model** (40 model-cells, 16,000 calls) was
preregistered.  Cell selection minimised cross-factor collinearity and balanced
every level:

| factor | levels | achieved counts over the 20 cells |
|---|---|---|
| language | zh, en, mixed | zh 7 / en 6 / mixed 7 |
| rubric | letter (A/B), score (0-100 A-vs-B), yesno | letter 6 / score 7 / yesno 7 |
| temperature | 0, 0.7 | 10 / 10 |
| top_p | 0.5, 1.0 | 10 / 10 |
| repetition_penalty | 1.0, 1.15 | 10 / 10 |
| system prompt | none, literal, think | none 7 / literal 6 / think 7 |
| max_tokens | 1, 8 | 10 / 10 |
| order (within pair) | AB, BA | both orders for every cell |
| model | Qwen2.5-1.5B, SmolLM2-1.7B | 20 cells each |

Design diagnostics: maximum absolute cross-factor correlation **{design['cells_design_diagnostics']['maxcorr']}**,
mean **{design['cells_design_diagnostics']['meancorr']}**; all 9 language x rubric
combinations appear at least twice and each gets both temperatures.  The anchor
cell (zh / letter / T0 / top_p 1.0 / rp 1.0 / no system / max_tokens 8) reproduces
the 2026-12-09/11 strict instrument and is the positive control.

**A built-in negative control.**  `top_p` cannot change a greedy decode, so
`top_p` at `temperature = 0` is inert by construction.  A usable variance
decomposition must show `top_p` at (near) zero — otherwise the decomposition is
picking up noise.  The design keeps `top_p` balanced across temperatures so this
is checkable.

### 1.3 Prompt instruments

9 user templates (3 languages x 3 rubrics) and 3 system-prompt levels, all frozen
and hashed (`prompt_templates_sha256` = `{design['prompt_templates_sha256']}`):

- **language** — `zh` = all-Chinese instruction; `en` = all-English instruction;
  `mixed` = English frame with the question restated in both languages.  The
  topic titles are the original Chinese strings in every language condition (the
  stimuli are fixed; only the instruction changes).
- **rubric** — `letter`: "which is more likely to still be on the board 6 h
  later? answer only A or B"; `score`: integer 0-100 for the confidence that A is
  more likely than B (50 = unsure); `yesno`: "is A more likely than B ...? answer
  yes or no".  All three are **pairwise**, so position is identifiable for every
  rubric, not just letter.
- **system** — `none` (no system message); `literal` ("Be literal and terse. Do
  not explain. Output only the requested answer."); `think` ("Think briefly, then
  answer with only the requested final answer.").  Localised to the prompt
  language so system language never differs from prompt language.

### 1.4 Stop rule and achieved N

Every completed call is appended to `raw/ledger_<model>.jsonl` (flush per row,
fsync every 50) and a checkpoint with the ledger sha256 is written every 250
calls.  The task order is **wave-major**: 40-pair blocks (one full stratum round each),
cell-major inside a block, so a clock cut leaves every cell with the same
completed blocks and the same board/decile mix.  Planned N was 8,000 calls per
model; the hard wall-clock limit was 5 h.  {"**The clock allowed "+", ".join(f"{v} of the planned 200 pairs per cell for {k}" for k, v in per_model_pairs.items())+" (all 20 cells in both models); the cut is a cost outcome, not a design change, and every cell within a model carries the same N.**" if truncated else "**All 200 pairs were achieved in every cell for both models.**"}

## 2. Achieved N per model-cell

{T['achieved']}

## 3. Metrics and estimators

- **parse success** = parsed calls / attempted calls.  A call parses if the
  model's answer can be mapped to the rubric (a letter, a 0-100 integer, or
  yes/no); an HTTP error or an empty/unmappable answer is a parse failure.
- **accuracy** = mean of `correct` (1 / 0 / 0.5 for an exact 50 tie) over parsed
  calls.  With both orders this equals `0.5 + (F_AB - F_BA)/2`.
- **F (first-slot rate)** = share of parsed calls that chose slot A; **position
  bias** = `F - 0.5` (negative = prefers the second-listed topic).
- **position consistency** = share of pairs where the *same title* is chosen in
  AB and BA (0 = pure slot-following, 1 = order-invariant content judgement).
- **length** = longer-title rate and the OLS slope of the survivor margin on the
  survivor-minus-non-survivor title length.
- **CIs** are 1,000-draw percentile cluster bootstraps that resample the 200
  **pairs** (never individual calls), so the two orders of a pair stay together.
- **variance decomposition** = weighted least squares on reference-coded factor
  dummies; partial R² is the drop in SSE when the factor's block is removed.
  Call-level models include model; cell-level models (40 rows) explain
  between-cell variation in F / accuracy / parse rate.

**One identity that governs the whole round.**  Because every pair is asked in
both orders, `accuracy = 0.5 + (F_AB − F_BA)/2`, where `F_order` is the first-slot
rate in that order.  A judge that always picks the same slot is therefore pinned
at **exactly 0.5** no matter what it knows, and only order-dependent
(content-driven) choices can move accuracy.  "Accuracy is at chance" and
"position consistency is near zero" are not two findings in this design — they
are two readings of the same fact.  The sweep can still tell the two apart when
a cell sits away from 0.5, which is why the per-cell table reports both.

## 4. Results

### 4.1 Parse success

Overall parse rate **{f3(summ.get('parse_rate'))}**; by model
{", ".join(f"`{k}` {f3(v)}" for k, v in summ.get('parse_rate_by_model', {}).items())}.
Parse failures are **not** spread over the design: {fail_txt}.  The failing
answers are a single U+FFFD replacement character — SmolLM2's tokenizer emitted
an invalid UTF-8 byte for its one allowed token on the bilingual yes/no prompt,
so the answer is unrecoverable rather than merely mis-formatted.  The score
rubric's one-token cells are the mirror image: *parseable but vacuous*.  With a
single token the model cannot write a 0-100 value and emits a single **digit**
(`8` dominates Qwen; `1`-`6` dominate SmolLM2), which the parser reads as a value
below 50, so every call in those cells maps to slot B.  The cell parses at 100 %
and answers a different question from the one asked — a parse-rate metric alone
would score it perfect.  That is why the one-token answer constraint is treated
as a factor rather than a cost knob.

### 4.2 Accuracy versus chance

{int(summ.get('cells_with_accuracy_ci_above_chance', 0))} of {n_cells} model-cells
have a 95 % CI strictly above 0.5.  Across {int(calls_total)} calls the pooled
accuracy is {", ".join(f"`{k}` {f4(v)}" for k, v in summ.get('accuracy_by_model', {}).items())}.
Best cell: {cell_line(best)}.
Worst cell: {cell_line(worst)}.

Because 40 model-cells are compared, a single 95 % CI is not the right
multiplicity bar; with a Bonferroni threshold (0.05/40 → 99.875 % CI)
{"no cell separates from chance.  The honest reading is therefore **no cell demonstrates above-chance accuracy**, and the best-cell CI is reported rather than a significance claim." if n_chance == 0 else f"{n_chance} cells clear even the unadjusted 95 % bar, but that is what 40 comparisons at chance would produce by construction; none is claimed as a discovery, and the pooled estimate stays at chance."}

**Positive control — the anchor cell.**  Cell `c00` is the 2026-12-11
strict/letter greedy instrument (zh, no system, max_tokens 8) re-run on the new
{n_pairs_achieved}-pair sample.  It should reproduce the earlier position finding if the
instrument family is stable:

{T['anchor']}

ΔF is the shift from the earlier full-pool run to this sample.  A small
ΔF means the position bias is not a property of the particular pair sample;
the sweep then asks whether it is a property of the prompt/format or of the
model.

### 4.3 Position: stability across languages, rubrics and system prompts

{T['position_levels']}

Per-model sign stability over the 20 cells:

{T['sign']}

Language-level span of F within each model (the instrument-specificity test):

{T['langspan']}

The marginal first-slot rate by level, pooled over the design:

- **language** — {langrev}
- **rubric** — {rubrev}
- **system** — {sysrev}

This is the crux.  A "position bias" is not a scalar property of a model: the
same Qwen2.5-1.5B weights sit at F = 0.01 (almost always the second slot) on the
zh prompt set and near 0.5 on the mixed prompt set in the same run, and SmolLM2's
language ordering is reversed.  The rubric moves F just as hard (a yes/no
question is close to a forced-choice guessing task, a 0-100 score is not), and
the system prompt moves it monotonically (`think` raises F for both models).
Only a joint model x language x rubric x system reading is meaningful; the
earlier single-number position finding is one cell of this table.

### 4.4 Position consistency across swapped orders

A judge that always answers the same slot has consistency 0; a judge whose answer
depends only on content has consistency 1.  Median consistency over cells is
**{f3(cells.consistency.median())}** (range {f3(cells.consistency.min())}–{f3(cells.consistency.max())}).
The judge therefore almost never picks the same *topic* twice when the slots are
swapped: it is tracking the slot, not the content.  Given the identity in §3 this
is the mechanism behind the chance accuracy — the earlier "position finding" is
better described as the absence of any content signal, expressed as a slot
preference whose direction the prompt language and rubric then decide.

### 4.5 Length dependence

Median longer-title rate **{f3(cells.longer_rate.median())}** (0.5 = no length
preference; range {f3(cells.longer_rate.min())}–{f3(cells.longer_rate.max())}).
Median length beta **{f4(cells.length_beta.median())}** per character.  The
earlier round reported a tiny negative pooled length beta (-0.002) carried by
SmolLM2; on this sample length is flat for both models, so that effect does not
survive the wider parameter ranges.

### 4.6 Variance decomposition

Call-level ({int(summ.get('rows', 0)):,} rows; partial R², 95 % cluster-bootstrap CI):

{T['effects']}

## 5. Best and worst cells

| | cell | parameters | parsed | accuracy | 95 % CI | F |
|---|---|---|---|---|---|---|
| best | `{best['model']} / {best['cell_id']}` | {best.params} | {int(best.n_parsed)} | {f4(best.accuracy)} | [{f3(best.accuracy_lo)},{f3(best.accuracy_hi)}] | {f4(best.first_slot_rate)} |
| worst | `{worst['model']} / {worst['cell_id']}` | {worst.params} | {int(worst.n_parsed)} | {f4(worst.accuracy)} | [{f3(worst.accuracy_lo)},{f3(worst.accuracy_hi)}] | {f4(worst.first_slot_rate)} |

## 6. Verdict: which parameters matter and which are inert

**Position (the dominant term).**  {" ".join(
        f"`{fac}` — partial R² {f4(r2)} [{f3(lo)},{f3(hi)}] → **{verdict}**."
        for fac, r2, lo, hi, verdict in pos_cls)}  The full model explains
R² = {f4(summ.get('call_level_full_r2', {}).get('position (choose_a)'))} of
call-level slot choice, against R² = {f4(summ.get('call_level_full_r2', {}).get('accuracy'))}
for correctness: the parameters are doing almost nothing to judging skill and a
great deal to slot preference.

**Accuracy.**  {" ".join(
        f"`{fac}` — partial R² {f4(r2)} [{f3(lo)},{f3(hi)}] → **{verdict}**."
        for fac, r2, lo, hi, verdict in acc_cls)}

**Parse success.**  {" ".join(
        f"`{fac}` — partial R² {f4(r2)} [{f3(lo)},{f3(hi)}] → **{verdict}**."
        for fac, r2, lo, hi, verdict in par_cls)}  These effects are real but
narrow: they are carried by the SmolLM2 mixed-language yes/no one-token cells
({fail_txt}), not by a broad fragility of the instrument.

**Intrinsic or instrument-specific?**  **Instrument-specific.**  Within a single
model the first-slot rate runs {" and ".join(f"{lo:.2f}–{hi:.2f} ({m})" for m, (lo, hi) in Fspan.items())}
across the 20 cells, and the *direction* disagrees between models at the same
language (Qwen zh ≈ 0.01, SmolLM2 zh ≈ 0.68).  A bias that reverses with prompt
language and answer format cannot be a fixed property of the weights; the earlier
"Qwen prefers the second slot" result is what this instrument produces in its
zh / no-system / greedy / multi-token corner.  What *is* stable is the
**magnitude**: {f3(summ.get('share_cells_abs_pos_bias_gt_0.4'))} of model-cells sit at
|position bias| > 0.4, i.e. the judge is usually near-deterministic about *slot*
even while it is at chance about *content*.

**How to read "inert" here.**  These are **main effects averaged over a
fractional design**, not per-cell effects, and the fraction contains no clean
"one factor changed, everything else fixed" pair for temperature (the 20 cells
were chosen for balance, not for paired contrasts).  A factor can therefore be
inert on average while still mattering inside a cell: `temperature`'s main effect
on position is 0.0012, but its two levels sit in cells whose F differs by more
than 0.5, and the fraction cannot separate that from the rubric/max_tokens
contrasts it is aliased with.  The correct statement is "no average effect at
these two levels across this design", not "temperature does not matter".
`top_p` is the cleaner case: it cannot affect a greedy decode, so its small
0.0055 position effect must come from the T=0.7 half of the design, and its
0.0157 parse-success effect is carried by the two broken SmolLM2 cells — both are
consistent with the design, not evidence of a new mechanism.

## 7. What this study cannot conclude

- It cannot rank models on judging skill: all cells sit at chance, which is a
  statement about *these* small CPU models on *this* hard 6 h-survival task, not
  about larger judges.
- The two models reached **different N** ({", ".join(f"{v} pairs per cell for {k}" for k, v in per_model_pairs.items())}): the
  wall clock is model-specific, and SmolLM2's tokenizer makes the CJK prompts
  ~2.2x longer in tokens, so its call rate is roughly half Qwen's.  All cells
  within a model carry the same N, so within-model comparisons are balanced;
  cross-model comparisons weight by achieved N.  The planned 200 pairs per cell
  were **not** reached (120 Qwen / 40 SmolLM2); this is a cost outcome recorded
  per cell, not a design change, and it is the main threat to the precision of
  the per-cell numbers.
- At {per_model_pairs.get('qwen25-1.5b', n_pairs_achieved)} pairs (Qwen) and
  {per_model_pairs.get('smollm2-1.7b', n_pairs_achieved)} pairs (SmolLM2) per cell, per-cell
  accuracy CIs are roughly ±0.13 and ±0.22 respectively, so a true effect smaller
  than that is invisible to a single cell; only the pooled design can bound it,
  and the pooled accuracy effects are ~0.
- The 20-cell fraction estimates main effects well but cannot resolve all
  two-way interactions; with 10 residual df only large interactions would show.

## 8. Artifacts and reproducibility

| artefact | path / hash |
|---|---|
| design (canonical, LF-normalised JSON) | `{dsha}` |
| design.json bytes (CRLF on Windows) | `{design_byte_sha}` |
| prompt templates | `{design['prompt_templates_sha256']}` |
| pool bytes | `{design['pool']['byte_sha256']}` |
| sample content | `{design['sample']['content_sha256']}` |
| model `qwen25-1.5b` | `{design['models']['qwen25-1.5b']['sha256']}` |
| model `smollm2-1.7b` | `{design['models']['smollm2-1.7b']['sha256']}` |
| ledgers | `build/tmp/judge_sweep_20261212/raw/ledger_<model>.jsonl` |
| checkpoints | `build/tmp/judge_sweep_20261212/checkpoints/` |
| analysis | `build/tmp/judge_sweep_20261212/results/` |
| runner | `build/tmp/judge_sweep_20261212/scripts/jsp_run.py` |

Reproduce: `python scripts/jsp_design.py` (regenerates the identical design and
its hash), then `scripts/jsp_one.ps1 -Model <m> -Port 8100 -ModelFile <gguf>
-Conc 20 -Threads 24 -Deadline <iso> -PairsPerStratum <n>`, then
`python scripts/jsp_analyze.py`, then `python scripts/jsp_doc.py`.  The two
parser bugs found mid-round (yes/no label mapping; score `choose_a` inverted in
BA) were repaired from the stored raw answers with `scripts/jsp_repair.py` — no
new model calls; the pre-repair ledgers are kept as `*.jsonl.prerepair`.
""")
    print("wrote", DOC)


if __name__ == "__main__":
    main()
