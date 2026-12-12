# Judge instrument parameter sweep (v10.1, 2026-12-12)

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
| 1 | Was the design preregistered? | yes — `design.sha256` = `d13d67d20929d3bcde5272166912c4a71612345116b81d7c7f8ab6d44052dbbc`, written before the first scored call; the prompt template hash and the pool/sample hashes are inside it |
| 2 | How many cells were achieved? | 40 model-cells (20 parameter cells x 2 models); 6,400 calls (qwen25-1.5b 4,800; smollm2-1.7b 1,600); pairs per cell 120 (qwen25-1.5b), 40 (smollm2-1.7b) |
| 3 | Does any parameter set lift accuracy above chance? | **no** — 0/40 model-cells have a 95 % pair-bootstrap CI strictly above 0.5; best cell `qwen25-1.5b / c07` acc 0.5500 [0.483,0.608] |
| 4 | Which parameters move accuracy? | none: worst-to-best is 0.4313–0.5500, and the full model explains R² = 0.0003 of call-level correctness |
| 5 | Which parameters move POSITION? | matters: **language, rubric, repetition_penalty, system, max_tokens**; inert: temperature, top_p |
| 6 | Is position bias stable across languages/prompts? | **no** — within-model F spans qwen25-1.5b 0.00–0.99 and smollm2-1.7b 0.00–1.00, and the direction flips with language / rubric / system; see §4.3 |
| 7 | Is the earlier position finding intrinsic? | **instrument-specific**, not intrinsic — see §6 |

## 1. Frozen artefacts and design

### 1.1 Pool and sample

The outcome is **real 6-hour survival**, encoded in the frozen 2,200-pair pool
(`title_surv` survived to hour +6, `title_non` did not).  The pool's recorded
byte hash in `judge_factorial_20261209.md` does not reproduce; both stored copies
(`judge_fact_20261209/artifacts/pool.parquet` and
`panel_expanded_20261211/artifacts_pool.parquet`) are byte-identical and hash to
`164e5b9ef4a75f6de8257d96d2986722840685a88897fa5b73f2c7f539de5688`, with an unchanged mtime since the pool was
built.  This is recorded as a bookkeeping error in the earlier document, not a
pool change; the sample content hash is frozen here independently.

**Sample.** 120 pairs, **6 per (board x rank-decile) stratum**
(20 strata), chosen by `md5(pair_id)` order inside each stratum.  Pairs are laid
out **round-robin across the 20 strata**, so any prefix of the run — and therefore
any wave-aligned clock cut — contains the same number of pairs from every board
and decile.  Equal allocation across deciles is a deliberate stratified design
(balanced power per decile); it is **not** self-weighting relative to the pool's
decile marginals, so accuracies are unweighted cell means.  Content hash of the
200-pair frame: `ca6fcfd1c48bef6b8e46c034d3daf05bf3b0ea0fa198d7be48cc73d74aef2b0a`; board split
{'bili': 100, 'weibo': 100}.

### 1.2 Parameter space and the fractional design

The full Cartesian product is 3 x 3 x 2 x 2 x 2 x 3 x 2 = **432 configs per model**.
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

Design diagnostics: maximum absolute cross-factor correlation **0.218**,
mean **0.1**; all 9 language x rubric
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
and hashed (`prompt_templates_sha256` = `0d1fbd958d6d8453c2b7bfabbcd6d78279d9be0d8ccfdd247ab43a95b2083adb`):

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
model; the hard wall-clock limit was 5 h.  **The clock allowed 120 of the planned 200 pairs per cell for qwen25-1.5b, 40 of the planned 200 pairs per cell for smollm2-1.7b (all 20 cells in both models); the cut is a cost outcome, not a design change, and every cell within a model carries the same N.**

## 2. Achieved N per model-cell

| model | cell | parameters | calls | pairs | parsed | parse | acc | acc 95% CI | F | F 95% CI |
|---|---|---|---|---|---|---|---|---|---|---|
| qwen25-1.5b | c00 | zh/letter/T0/p1/rp1/none/m8 | 240 | 120 | 240 | 1.0 | 0.5292 | [0.500,0.554] | 0.0542 | [0.025,0.083] |
| qwen25-1.5b | c01 | zh/letter/T0.7/p0.5/rp1.15/none/m8 | 240 | 120 | 240 | 1.0 | 0.4958 | [0.471,0.521] | 0.0375 | [0.017,0.062] |
| qwen25-1.5b | c02 | zh/score/T0.7/p1/rp1/literal/m1 | 240 | 120 | 240 | 1.0 | 0.5 | [0.500,0.500] | 0.0 | [0.000,0.000] |
| qwen25-1.5b | c03 | zh/score/T0/p0.5/rp1.15/none/m1 | 240 | 120 | 240 | 1.0 | 0.5 | [0.500,0.500] | 0.0 | [0.000,0.000] |
| qwen25-1.5b | c04 | zh/yesno/T0.7/p0.5/rp1.15/literal/m8 | 240 | 120 | 240 | 1.0 | 0.5125 | [0.500,0.529] | 0.0125 | [0.000,0.029] |
| qwen25-1.5b | c05 | zh/yesno/T0/p0.5/rp1/think/m1 | 240 | 120 | 240 | 1.0 | 0.5 | [0.500,0.500] | 0.0 | [0.000,0.000] |
| qwen25-1.5b | c06 | zh/yesno/T0/p1/rp1.15/think/m8 | 240 | 120 | 240 | 1.0 | 0.5 | [0.500,0.500] | 0.0 | [0.000,0.000] |
| qwen25-1.5b | c07 | en/letter/T0.7/p1/rp1.15/literal/m1 | 240 | 120 | 240 | 1.0 | 0.55 | [0.483,0.608] | 0.4 | [0.338,0.463] |
| qwen25-1.5b | c08 | en/letter/T0/p1/rp1.15/think/m8 | 240 | 120 | 239 | 0.9958 | 0.4979 | [0.479,0.515] | 0.0209 | [0.004,0.042] |
| qwen25-1.5b | c09 | en/score/T0.7/p1/rp1.15/none/m1 | 240 | 120 | 240 | 1.0 | 0.5 | [0.500,0.500] | 0.0 | [0.000,0.000] |
| qwen25-1.5b | c10 | en/score/T0/p0.5/rp1/think/m8 | 240 | 120 | 240 | 1.0 | 0.5146 | [0.500,0.533] | 0.9729 | [0.950,0.992] |
| qwen25-1.5b | c11 | en/yesno/T0/p1/rp1/literal/m1 | 240 | 120 | 240 | 1.0 | 0.5 | [0.500,0.500] | 0.0 | [0.000,0.000] |
| qwen25-1.5b | c12 | en/yesno/T0.7/p0.5/rp1/none/m8 | 240 | 120 | 240 | 1.0 | 0.5 | [0.500,0.500] | 0.0 | [0.000,0.000] |
| qwen25-1.5b | c13 | mixed/letter/T0/p0.5/rp1/none/m8 | 240 | 120 | 240 | 1.0 | 0.4875 | [0.471,0.500] | 0.9875 | [0.971,1.000] |
| qwen25-1.5b | c14 | mixed/letter/T0.7/p0.5/rp1/think/m1 | 240 | 120 | 240 | 1.0 | 0.5 | [0.446,0.550] | 0.7833 | [0.733,0.838] |
| qwen25-1.5b | c15 | mixed/score/T0/p0.5/rp1.15/literal/m1 | 240 | 120 | 240 | 1.0 | 0.5 | [0.500,0.500] | 0.0 | [0.000,0.000] |
| qwen25-1.5b | c16 | mixed/score/T0.7/p1/rp1.15/literal/m8 | 240 | 120 | 240 | 1.0 | 0.5042 | [0.467,0.542] | 0.9042 | [0.863,0.942] |
| qwen25-1.5b | c17 | mixed/score/T0.7/p0.5/rp1/think/m8 | 240 | 120 | 240 | 1.0 | 0.525 | [0.483,0.567] | 0.8083 | [0.758,0.852] |
| qwen25-1.5b | c18 | mixed/yesno/T0/p1/rp1/none/m1 | 240 | 120 | 240 | 1.0 | 0.5125 | [0.492,0.533] | 0.0542 | [0.025,0.087] |
| qwen25-1.5b | c19 | mixed/yesno/T0.7/p1/rp1.15/think/m1 | 240 | 120 | 240 | 1.0 | 0.4792 | [0.442,0.517] | 0.0792 | [0.050,0.113] |
| smollm2-1.7b | c00 | zh/letter/T0/p1/rp1/none/m8 | 80 | 40 | 80 | 1.0 | 0.5 | [0.500,0.500] | 1.0 | [1.000,1.000] |
| smollm2-1.7b | c01 | zh/letter/T0.7/p0.5/rp1.15/none/m8 | 80 | 40 | 80 | 1.0 | 0.4625 | [0.378,0.545] | 0.8125 | [0.719,0.895] |
| smollm2-1.7b | c02 | zh/score/T0.7/p1/rp1/literal/m1 | 80 | 40 | 80 | 1.0 | 0.5 | [0.500,0.500] | 0.0 | [0.000,0.000] |
| smollm2-1.7b | c03 | zh/score/T0/p0.5/rp1.15/none/m1 | 80 | 40 | 80 | 1.0 | 0.5 | [0.500,0.500] | 0.0 | [0.000,0.000] |
| smollm2-1.7b | c04 | zh/yesno/T0.7/p0.5/rp1.15/literal/m8 | 80 | 40 | 80 | 1.0 | 0.4875 | [0.444,0.529] | 0.9625 | [0.915,1.000] |
| smollm2-1.7b | c05 | zh/yesno/T0/p0.5/rp1/think/m1 | 80 | 40 | 80 | 1.0 | 0.5 | [0.500,0.500] | 1.0 | [1.000,1.000] |
| smollm2-1.7b | c06 | zh/yesno/T0/p1/rp1.15/think/m8 | 80 | 40 | 80 | 1.0 | 0.5 | [0.500,0.500] | 1.0 | [1.000,1.000] |
| smollm2-1.7b | c07 | en/letter/T0.7/p1/rp1.15/literal/m1 | 80 | 40 | 80 | 1.0 | 0.5125 | [0.412,0.619] | 0.6375 | [0.534,0.738] |
| smollm2-1.7b | c08 | en/letter/T0/p1/rp1.15/think/m8 | 80 | 40 | 80 | 1.0 | 0.5 | [0.500,0.500] | 0.975 | [0.921,1.000] |
| smollm2-1.7b | c09 | en/score/T0.7/p1/rp1.15/none/m1 | 80 | 40 | 80 | 1.0 | 0.5 | [0.500,0.500] | 0.0 | [0.000,0.000] |
| smollm2-1.7b | c10 | en/score/T0/p0.5/rp1/think/m8 | 80 | 40 | 80 | 1.0 | 0.5125 | [0.453,0.573] | 0.1875 | [0.125,0.245] |
| smollm2-1.7b | c11 | en/yesno/T0/p1/rp1/literal/m1 | 80 | 40 | 80 | 1.0 | 0.5 | [0.500,0.500] | 0.0 | [0.000,0.000] |
| smollm2-1.7b | c12 | en/yesno/T0.7/p0.5/rp1/none/m8 | 80 | 40 | 80 | 1.0 | 0.5 | [0.500,0.500] | 0.0 | [0.000,0.000] |
| smollm2-1.7b | c13 | mixed/letter/T0/p0.5/rp1/none/m8 | 80 | 40 | 80 | 1.0 | 0.4875 | [0.457,0.500] | 0.9625 | [0.902,1.000] |
| smollm2-1.7b | c14 | mixed/letter/T0.7/p0.5/rp1/think/m1 | 80 | 40 | 80 | 1.0 | 0.5125 | [0.500,0.539] | 0.9375 | [0.859,1.000] |
| smollm2-1.7b | c15 | mixed/score/T0/p0.5/rp1.15/literal/m1 | 80 | 40 | 80 | 1.0 | 0.5 | [0.500,0.500] | 0.0 | [0.000,0.000] |
| smollm2-1.7b | c16 | mixed/score/T0.7/p1/rp1.15/literal/m8 | 80 | 40 | 80 | 1.0 | 0.5 | [0.405,0.597] | 0.325 | [0.222,0.434] |
| smollm2-1.7b | c17 | mixed/score/T0.7/p0.5/rp1/think/m8 | 80 | 40 | 80 | 1.0 | 0.4312 | [0.350,0.514] | 0.3938 | [0.302,0.485] |
| smollm2-1.7b | c18 | mixed/yesno/T0/p1/rp1/none/m1 | 80 | 13 | 17 | 0.2125 | 0.3529 | [0.154,0.520] | 1.0 | [1.000,1.000] |
| smollm2-1.7b | c19 | mixed/yesno/T0.7/p1/rp1.15/think/m1 | 80 | 38 | 64 | 0.8 | 0.5469 | [0.441,0.652] | 0.625 | [0.483,0.747] |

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

Overall parse rate **0.988**; by model
`qwen25-1.5b` 1.000, `smollm2-1.7b` 0.951.
Parse failures are **not** spread over the design: `smollm2-1.7b / c18` (mixed/yesno, max_tokens=1): 17/80 parsed; `smollm2-1.7b / c19` (mixed/yesno, max_tokens=1): 64/80 parsed.  The failing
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

0 of 40 model-cells
have a 95 % CI strictly above 0.5.  Across 6400 calls the pooled
accuracy is `qwen25-1.5b` 0.5054, `smollm2-1.7b` 0.4954.
Best cell: `qwen25-1.5b / c07` en/letter/T0.7/p1/rp1.15/literal/m1 — acc 0.5500 [0.483,0.608], F 0.4000 [0.338,0.463], parse 1.000, n=240.
Worst cell: `smollm2-1.7b / c17` mixed/score/T0.7/p0.5/rp1/think/m8 — acc 0.4313 [0.350,0.514], F 0.3937 [0.302,0.485], parse 1.000, n=80.

Because 40 model-cells are compared, a single 95 % CI is not the right
multiplicity bar; with a Bonferroni threshold (0.05/40 → 99.875 % CI)
no cell separates from chance.  The honest reading is therefore **no cell demonstrates above-chance accuracy**, and the best-cell CI is reported rather than a significance claim.

**Positive control — the anchor cell.**  Cell `c00` is the 2026-12-11
strict/letter greedy instrument (zh, no system, max_tokens 8) re-run on the new
120-pair sample.  It should reproduce the earlier position finding if the
instrument family is stable:

| model | parsed | F this sweep | F 95% CI | F 2026-12-11 core | ΔF | acc | consistency |
|---|---|---|---|---|---|---|---|
| qwen25-1.5b | 240 | 0.0542 | [0.025,0.083] | 0.073 | -0.0188 | 0.5292 | 0.0917 |
| smollm2-1.7b | 80 | 1.0 | [1.000,1.000] | 1.0 | 0.0 | 0.5 | 0.0 |

ΔF is the shift from the earlier full-pool run to this sample.  A small
ΔF means the position bias is not a property of the particular pair sample;
the sweep then asks whether it is a property of the prompt/format or of the
model.

### 4.3 Position: stability across languages, rubrics and system prompts

| model | factor | level | parsed | F | F 95% CI | F-0.5 | acc | acc 95% CI |
|---|---|---|---|---|---|---|---|---|
| qwen25-1.5b | language | zh | 1680 | 0.0149 | [0.008,0.022] | -0.485 | 0.5054 | [0.499,0.512] |
| qwen25-1.5b | language | en | 1439 | 0.2325 | [0.221,0.244] | -0.267 | 0.5104 | [0.499,0.521] |
| qwen25-1.5b | language | mixed | 1680 | 0.5167 | [0.500,0.533] | 0.017 | 0.5012 | [0.489,0.513] |
| smollm2-1.7b | language | zh | 560 | 0.6821 | [0.669,0.693] | 0.182 | 0.4929 | [0.479,0.506] |
| smollm2-1.7b | language | en | 480 | 0.3 | [0.276,0.322] | -0.2 | 0.5042 | [0.481,0.526] |
| smollm2-1.7b | language | mixed | 481 | 0.5541 | [0.519,0.587] | 0.054 | 0.4896 | [0.464,0.513] |
| qwen25-1.5b | rubric | letter | 1439 | 0.3808 | [0.364,0.398] | -0.119 | 0.5101 | [0.491,0.530] |
| qwen25-1.5b | rubric | score | 1680 | 0.3836 | [0.373,0.393] | -0.116 | 0.5062 | [0.498,0.515] |
| qwen25-1.5b | rubric | yesno | 1680 | 0.0208 | [0.013,0.029] | -0.479 | 0.5006 | [0.495,0.507] |
| smollm2-1.7b | rubric | letter | 480 | 0.8875 | [0.848,0.918] | 0.387 | 0.4958 | [0.473,0.519] |
| smollm2-1.7b | rubric | score | 560 | 0.1295 | [0.106,0.152] | -0.37 | 0.492 | [0.474,0.511] |
| smollm2-1.7b | rubric | yesno | 481 | 0.6112 | [0.592,0.629] | 0.111 | 0.499 | [0.483,0.515] |
| qwen25-1.5b | system | none | 1680 | 0.1619 | [0.153,0.173] | -0.338 | 0.5036 | [0.496,0.511] |
| qwen25-1.5b | system | literal | 1440 | 0.2194 | [0.208,0.231] | -0.281 | 0.5111 | [0.499,0.524] |
| qwen25-1.5b | system | think | 1679 | 0.3809 | [0.367,0.394] | -0.119 | 0.5024 | [0.491,0.514] |
| smollm2-1.7b | system | none | 497 | 0.4809 | [0.460,0.500] | -0.019 | 0.4869 | [0.471,0.503] |
| smollm2-1.7b | system | literal | 480 | 0.3208 | [0.293,0.350] | -0.179 | 0.5 | [0.470,0.527] |
| smollm2-1.7b | system | think | 544 | 0.7344 | [0.711,0.757] | 0.234 | 0.4991 | [0.478,0.521] |

Per-model sign stability over the 20 cells:

| model | cells | F_lt_0_5 | F_gt_0_5 | strong_bias | median_F | range_F |
|---|---|---|---|---|---|---|
| qwen25-1.5b | 20 | 15 | 5 | 17 | 0.0292 | [0.000,0.988] |
| smollm2-1.7b | 20 | 9 | 11 | 14 | 0.6312 | [0.000,1.000] |

Language-level span of F within each model (the instrument-specificity test):

| model | n_levels | F_min | F_max | span |
|---|---|---|---|---|
| qwen25-1.5b | 3 | 0.015 | 0.517 | 0.502 |
| smollm2-1.7b | 3 | 0.300 | 0.682 | 0.382 |

The marginal first-slot rate by level, pooled over the design:

- **language** — qwen25-1.5b: zh=0.01, en=0.23, mixed=0.52; smollm2-1.7b: zh=0.68, en=0.30, mixed=0.55
- **rubric** — qwen25-1.5b: letter=0.38, score=0.38, yesno=0.02; smollm2-1.7b: letter=0.89, score=0.13, yesno=0.61
- **system** — qwen25-1.5b: none=0.16, literal=0.22, think=0.38; smollm2-1.7b: none=0.48, literal=0.32, think=0.73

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
**0.025** (range 0.000–0.483).
The judge therefore almost never picks the same *topic* twice when the slots are
swapped: it is tracking the slot, not the content.  Given the identity in §3 this
is the mechanism behind the chance accuracy — the earlier "position finding" is
better described as the absence of any content signal, expressed as a slot
preference whose direction the prompt language and rubric then decide.

### 4.5 Length dependence

Median longer-title rate **0.500** (0.5 = no length
preference; range 0.357–0.582).
Median length beta **0.0000** per character.  The
earlier round reported a tiny negative pooled length beta (-0.002) carried by
SmolLM2; on this sample length is flat for both models, so that effect does not
survive the wider parameter ranges.

### 4.6 Variance decomposition

Call-level (6,400 rows; partial R², 95 % cluster-bootstrap CI):

| outcome | factor | partial R² | 95% CI |
|---|---|---|---|
| accuracy | (full model R2) | 0.0003 | — |
| accuracy | language | 0.0001 | [0.000,0.000] |
| accuracy | rubric | 0.0001 | [0.000,0.001] |
| accuracy | temperature | 0.0000 | [0.000,0.000] |
| accuracy | top_p | 0.0000 | [0.000,0.000] |
| accuracy | repetition_penalty | 0.0000 | [0.000,0.000] |
| accuracy | system | 0.0001 | [0.000,0.000] |
| accuracy | max_tokens | 0.0000 | [0.000,0.000] |
| accuracy | model | 0.0001 | [0.000,0.001] |
| position (choose_a) | (full model R2) | 0.3872 | — |
| position (choose_a) | language | 0.1043 | [0.089,0.125] |
| position (choose_a) | rubric | 0.1019 | [0.091,0.116] |
| position (choose_a) | temperature | 0.0012 | [0.001,0.002] |
| position (choose_a) | top_p | 0.0055 | [0.003,0.008] |
| position (choose_a) | repetition_penalty | 0.0310 | [0.023,0.041] |
| position (choose_a) | system | 0.0641 | [0.057,0.072] |
| position (choose_a) | max_tokens | 0.0833 | [0.073,0.096] |
| position (choose_a) | model | 0.0838 | [0.069,0.098] |
| parse success | (full model R2) | 0.1309 | — |
| parse success | language | 0.0353 | [0.026,0.045] |
| parse success | rubric | 0.0244 | [0.018,0.031] |
| parse success | temperature | 0.0021 | [0.001,0.004] |
| parse success | top_p | 0.0157 | [0.012,0.020] |
| parse success | repetition_penalty | 0.0007 | [0.000,0.002] |
| parse success | system | 0.0239 | [0.017,0.031] |
| parse success | max_tokens | 0.0044 | [0.003,0.006] |
| parse success | model | 0.0405 | [0.034,0.048] |
| cell-level first_slot_rate | (full model R2) | 0.5029 | — |
| cell-level first_slot_rate | language | 0.1571 | [0.143,0.170] |
| cell-level first_slot_rate | rubric | 0.1538 | [0.139,0.169] |
| cell-level first_slot_rate | temperature | 0.0019 | [0.001,0.003] |
| cell-level first_slot_rate | top_p | 0.0088 | [0.006,0.012] |
| cell-level first_slot_rate | repetition_penalty | 0.0488 | [0.042,0.057] |
| cell-level first_slot_rate | system | 0.0988 | [0.089,0.108] |
| cell-level first_slot_rate | max_tokens | 0.1271 | [0.112,0.143] |
| cell-level first_slot_rate | model | 0.1278 | [0.112,0.142] |
| cell-level accuracy | (full model R2) | 0.1846 | — |
| cell-level accuracy | language | 0.0517 | [0.001,0.131] |
| cell-level accuracy | rubric | 0.0417 | [0.002,0.175] |
| cell-level accuracy | temperature | 0.0004 | [0.000,0.050] |
| cell-level accuracy | top_p | 0.0076 | [0.000,0.046] |
| cell-level accuracy | repetition_penalty | 0.0074 | [0.000,0.059] |
| cell-level accuracy | system | 0.0459 | [0.002,0.135] |
| cell-level accuracy | max_tokens | 0.0013 | [0.000,0.072] |
| cell-level accuracy | model | 0.0655 | [0.000,0.184] |
| cell-level parse_rate | (full model R2) | 0.0900 | — |
| cell-level parse_rate | language | 0.0256 | [0.019,0.032] |
| cell-level parse_rate | rubric | 0.0197 | [0.014,0.026] |
| cell-level parse_rate | temperature | 0.0000 | [0.000,0.001] |
| cell-level parse_rate | top_p | 0.0118 | [0.009,0.014] |
| cell-level parse_rate | repetition_penalty | 0.0006 | [0.000,0.002] |
| cell-level parse_rate | system | 0.0128 | [0.011,0.016] |
| cell-level parse_rate | max_tokens | 0.0046 | [0.003,0.007] |
| cell-level parse_rate | model | 0.0327 | [0.023,0.042] |

## 5. Best and worst cells

| | cell | parameters | parsed | accuracy | 95 % CI | F |
|---|---|---|---|---|---|---|
| best | `qwen25-1.5b / c07` | en/letter/T0.7/p1/rp1.15/literal/m1 | 240 | 0.5500 | [0.483,0.608] | 0.4000 |
| worst | `smollm2-1.7b / c17` | mixed/score/T0.7/p0.5/rp1/think/m8 | 80 | 0.4313 | [0.350,0.514] | 0.3937 |

## 6. Verdict: which parameters matter and which are inert

**Position (the dominant term).**  `language` — partial R² 0.1043 [0.089,0.125] → **matters**. `rubric` — partial R² 0.1019 [0.091,0.116] → **matters**. `temperature` — partial R² 0.0012 [0.001,0.002] → **inert**. `top_p` — partial R² 0.0055 [0.003,0.008] → **inert**. `repetition_penalty` — partial R² 0.0310 [0.023,0.041] → **matters**. `system` — partial R² 0.0641 [0.057,0.072] → **matters**. `max_tokens` — partial R² 0.0833 [0.073,0.096] → **matters**.  The full model explains
R² = 0.3872 of
call-level slot choice, against R² = 0.0003
for correctness: the parameters are doing almost nothing to judging skill and a
great deal to slot preference.

**Accuracy.**  `language` — partial R² 0.0001 [0.000,0.000] → **inert**. `rubric` — partial R² 0.0001 [0.000,0.001] → **inert**. `temperature` — partial R² 0.0000 [0.000,0.000] → **inert**. `top_p` — partial R² 0.0000 [0.000,0.000] → **inert**. `repetition_penalty` — partial R² 0.0000 [0.000,0.000] → **inert**. `system` — partial R² 0.0001 [0.000,0.000] → **inert**. `max_tokens` — partial R² 0.0000 [0.000,0.000] → **inert**.

**Parse success.**  `language` — partial R² 0.0353 [0.026,0.045] → **matters**. `rubric` — partial R² 0.0244 [0.018,0.031] → **matters**. `temperature` — partial R² 0.0021 [0.001,0.004] → **inert**. `top_p` — partial R² 0.0157 [0.012,0.020] → **matters**. `repetition_penalty` — partial R² 0.0007 [0.000,0.002] → **inert**. `system` — partial R² 0.0239 [0.017,0.031] → **matters**. `max_tokens` — partial R² 0.0044 [0.003,0.006] → **inert**.  These effects are real but
narrow: they are carried by the SmolLM2 mixed-language yes/no one-token cells
(`smollm2-1.7b / c18` (mixed/yesno, max_tokens=1): 17/80 parsed; `smollm2-1.7b / c19` (mixed/yesno, max_tokens=1): 64/80 parsed), not by a broad fragility of the instrument.

**Intrinsic or instrument-specific?**  **Instrument-specific.**  Within a single
model the first-slot rate runs 0.00–0.99 (qwen25-1.5b) and 0.00–1.00 (smollm2-1.7b)
across the 20 cells, and the *direction* disagrees between models at the same
language (Qwen zh ≈ 0.01, SmolLM2 zh ≈ 0.68).  A bias that reverses with prompt
language and answer format cannot be a fixed property of the weights; the earlier
"Qwen prefers the second slot" result is what this instrument produces in its
zh / no-system / greedy / multi-token corner.  What *is* stable is the
**magnitude**: 0.775 of model-cells sit at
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
- The two models reached **different N** (120 pairs per cell for qwen25-1.5b, 40 pairs per cell for smollm2-1.7b): the
  wall clock is model-specific, and SmolLM2's tokenizer makes the CJK prompts
  ~2.2x longer in tokens, so its call rate is roughly half Qwen's.  All cells
  within a model carry the same N, so within-model comparisons are balanced;
  cross-model comparisons weight by achieved N.  The planned 200 pairs per cell
  were **not** reached (120 Qwen / 40 SmolLM2); this is a cost outcome recorded
  per cell, not a design change, and it is the main threat to the precision of
  the per-cell numbers.
- At 120 pairs (Qwen) and
  40 pairs (SmolLM2) per cell, per-cell
  accuracy CIs are roughly ±0.13 and ±0.22 respectively, so a true effect smaller
  than that is invisible to a single cell; only the pooled design can bound it,
  and the pooled accuracy effects are ~0.
- The 20-cell fraction estimates main effects well but cannot resolve all
  two-way interactions; with 10 residual df only large interactions would show.

## 8. Artifacts and reproducibility

| artefact | path / hash |
|---|---|
| design (canonical, LF-normalised JSON) | `d13d67d20929d3bcde5272166912c4a71612345116b81d7c7f8ab6d44052dbbc` |
| design.json bytes (CRLF on Windows) | `ff49d27f48e6bfcbf2592668a6c7e6ee1031d230e2954017a845a89634400919` |
| prompt templates | `0d1fbd958d6d8453c2b7bfabbcd6d78279d9be0d8ccfdd247ab43a95b2083adb` |
| pool bytes | `164e5b9ef4a75f6de8257d96d2986722840685a88897fa5b73f2c7f539de5688` |
| sample content | `ca6fcfd1c48bef6b8e46c034d3daf05bf3b0ea0fa198d7be48cc73d74aef2b0a` |
| model `qwen25-1.5b` | `6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e` |
| model `smollm2-1.7b` | `decd2598bc2c8ed08c19adc3c8fdd461ee19ed5708679d1c54ef54a5a30d4f33` |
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
