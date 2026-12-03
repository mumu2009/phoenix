# AI judges for hot-search propagation — three-round synthesis (v10.1, 2026-12-04)

**Status.** Synthesis of rounds 1–4 of the multi-LLM memetics study. Round 4 executed
today: one private Qwen2.5-7B-Instruct Q4_K_M server on CPU (`-ngl 0`, 12 threads,
ctx 3072, `:8112`), started for this round and **stopped at the end**; the pre-existing
GPU 8B endpoint `:8082` and the services on `:8093`/`:8100` were never restarted or
queried for judgements. No production restart (gateway 42828, supervisor 34904), no
`compile.bat`, no `git commit`. Round-2/3 artefacts are read-only inputs; the round-4
pair plan re-uses the round-2 one byte-identically (`plan.parquet` sha256
`fc24ca14699c1cb0…`, `r2_prompts.py` sha256 `29809da689c62c8a…`).

**What this document is.** Not a new experiment. It consolidates four hashed
pre-registrations into one claim set, states where the evidence is thin, quantifies
the variables that were actually varied, and gives the engineering conclusion for
Phoenix. Every number below is traceable to a round document or to
`build/tmp/multi_llm_r4_20261204/artifacts/`.

**AI judges are not ground truth; heat is not exposure.** Every "accuracy" here is
agreement with a platform ordinal heat counter, not with attention, and the counter
itself is the thing a propagation model is supposed to predict. The correct reading of
a judge at chance is "no measurable relation to the outcome", not "cannot reason about
virality".

## 0. The answer in one page

| question | answer | evidence |
|---|---|---|
| Can a text-only LLM judge rank two topics by 6 h hot-search survival? | **No, at every size and in every family tested** | §4: 0.470–0.500 pair accuracy, 0.36 B–8 B, 3 lineages, 3 instruments |
| Is the failure a small-model artefact? | **No.** The 7.6 B Qwen2.5-Instruct is at 0.470 [0.390, 0.545], the same place as the 8 B Llama-3.1 (0.482/0.455) | §5 |
| Does a judge add anything over heat history? | **No — it is far worse.** Baseline 0.830–0.910 (pair accuracy) and 0.880 on the round-4 subset; every Δ is negative with bootstrap p ≤ 0.0001 | §4 |
| Can it be rescued by in-context calibration? | **Text-only calibration: no.** 16 text examples → 0.495–0.520 (chance, letter prior). **Feature-aided: once.** 8B 16 examples + 3 heat features → 0.615, still −0.265 below baseline; on the 7B the same arm gives +0.060 (CI −0.05 to +0.17), i.e. no significant gain | §3.3, §5.5 |
| Is any design factor universal across models? | **No.** Model identity explains 45–66% of what judges say; length is the only repeated content effect and its sign flips across models; even the heat-feature gain replicates in one model and not the other | §6, §7 |
| What is the usable signal for Phoenix? | **The heat-history model.** LLM judges are not a usable signal; the only arm in four rounds where AI rose above chance was the arm where the AI was handed the platform features, and it stayed below the baseline and did not replicate | §8 |

**One-sentence verdict.** Across 0.36 B–8 B parameters, three lineages and three
instruments, no text-only LLM judge shows usable signal about 6 h hot-search
survival or growth; the heat-history baseline beats every judge by 0.26–0.44 pair
accuracy; the single intervention that ever moved a judge above chance — giving it the
baseline's own heat features — left the 8B below the baseline and did not replicate on
the 7B, so AI adds value only when it is *given* the platform features, only as an
interpreter of them, and never enough to replace the baseline.

## 1. The practical question, and what would have counted as yes

Phoenix's memetics work needs a per-topic decision: which of two topics is more likely
to still be on the board six hours later (`keep6` = present in hour t+6; the board
holds exactly 50 entries, so this is the operational top-50-in-6-h), and which will
grow faster (`g6` = log heat growth over 6 h). The incumbent is a logistic/ridge model
on **heat history only** (`ln_heat, ln_rank, prev_r1, j, ln_age, hour` plus
run-to-date aggregates and category one-hots).

The question this study asks is narrow and pre-registered: *does a model that reads the
topic text add anything over that?* Four gates were fixed in advance:

1. **G1 beats chance** — accuracy 95% CI lower bound > 0.5.
2. **G2 beats the baseline** — paired Δ = judge − baseline > 0 with CI lower > 0.
3. **G3 instrument usable** — parseable, not a constant, captured letter mass > 0.90.
4. **G4 universal** — the same factor replicates across all models with the same sign.

No round produced a pre-registered positive claim against G1+G2. The rounds therefore
report a quantified negative, which is the honest output.

## 2. The panel actually served (4 sizes, 3 lineages, 5 models over four rounds)

| id | lineage | params | quant | device / endpoint | rounds | usable |
|---|---|---|---|---|---|---|
| `llama31-8b` | Meta Llama-3.1-Instruct | 8.0 B | Q4_K_M | GPU GTX 1660 SUPER, pre-existing `:8082` | 1, 2, 3 | yes |
| `qwen25-7b` | Alibaba Qwen2.5-Instruct | **7.62 B** | Q4_K_M | CPU, `-ngl 0`, 12 threads, ctx 3072, `:8112` | **4** | yes |
| `qwen25coder-1.5b` | Alibaba Qwen2.5-Coder | 1.5 B | Q4_K_M | CPU 8 threads | 1, 2 | yes |
| `qwen25-0.5b` | Alibaba Qwen2.5-Instruct | 0.5 B | Q4_K_M | CPU 8/10 threads | 1, 2 | yes (degenerate) |
| `smollm2-360m` | HuggingFace SmolLM2 | 0.36 B | Q4_K_M | CPU 10 threads | 1 | yes (degenerate) |

Excluded, each for a documented reason: **Granite-3.1-1B-A400M** (`:8100`) emits
gibberish on this llama.cpp build; **TinyLlama-1.1B-chat** does 0.17–0.23 calls/s and
cannot finish a round; **Qwen3-0.6B** fails to load on llama.cpp b4753.

The panel therefore spans **four size classes** (0.36 B, 0.5 B, 1.5 B, ~8 B) and **three
lineages** (Llama-3.1, Qwen2.5, SmolLM2), with two models at the ~8 B size class from
different families (Meta Llama-3.1-Instruct and Alibaba Qwen2.5-Instruct; round 2's
1.5 B was the Qwen2.5-Coder variant).

Two facts about this panel matter for the interpretation:

- It is **not one panel run at four sizes**. Round 1 ran 4 models on 150 topics with an
  absolute rubric; round 2 ran 3 models on 650 pairs; round 3 ran **one** model (the 8B)
  with in-context calibration; round 4 ran **one new** model (the 7B) on the round-2
  pairwise instrument. Cross-round comparisons are therefore between *runs*, and only
  the same-pairs table in §4 is strictly apples-to-apples.
- **The 7B is not "bigger than the 8B".** Qwen2.5-7B-Instruct is 7.62 B and Llama-3.1-8B
  is 8.0 B: it is larger than the 0.5–1.5 B models and slightly smaller than the 8B,
  in a different family. The round-4 claim is therefore "a different family at
  ~8 B scale", not "a bigger model".

## 3. The instrument evolution: absolute → pairwise+logprob → in-context

### 3.1 Round 1 — absolute rubric (0–10)

One call per (topic, model, prompt); the model returns JSON with `catchy` (0–10),
`keep6h`, `grow6h`. Result: **two of four models emitted the identical JSON for every
topic** (`catchy=7, keep6h=1, grow6h=1`), and the other two only ever used 7 or 8.
Distinct values per model: 2 / 1 / 2 / 1. ICC ≈ −0.000; every outcome AUC = 0.500.

Lesson: an absolute scale invites collapse, and a constant answer is not repairable by
analysis — a judge that always says "7" carries zero bits. The round's only measurable
structure was *model identity* (45% of the tiny remaining variance).

### 3.2 Round 2 — pairwise forced choice + log-probability margin

Instead of asking for a number, show two topics and force `A` or `B`, then read the
model's own first-token distribution: sum the probability mass of all single-letter
`A`/`B`/`T` tokens, renormalise, take `argmax` as the answer and
`margin = ln p(A) − ln p(B)` as a continuous per-item measurement. Every pair in both
orders; 1,200 judgements per model; `n_predict=1, T=0, n_probs=200`.

What it fixed: zero parse failures, ~98–99% captured letter mass, continuous margins,
order-swappable. What it did not fix: **predictive validity**. 8B 0.482 [0.425, 0.540],
1.5B 0.492 [0.455, 0.532], 0.5B 0.500 on 200 survival pairs, against a heat-history
baseline of 0.830 [0.775, 0.880]. And it introduced two new degeneracies: the 0.5B
answered `B` on 95.6% of forced pairs, and both 1.5B and 0.5B answered `T` ("too
close") on 100% of the pairs where the escape was offered.

The sharpest finding of the round: the 8B's confidence was a **length prior**
(β(`d_wlen`) = +0.330 [+0.234, +0.427], partial R² 0.127; picks the longer topic 65.8%
of the time) and "longer wins" is *anti*-correlated with the survival label (0.425).
The model was not failing to answer; it was answering a different question.

### 3.3 Round 3 — in-context calibration (8/16 shot), and the heat-feature arm

Three calibrated arms on the 8B, all text-only except (d):

| arm | accuracy | 95% CI | P(A)¹ | position consistency | β(`d_wlen`) | Δ vs zero-shot |
|---|---|---|---|---|---|---|
| a live zero-shot | 0.4625 | [0.402, 0.525] | 0.47/0.545 | 0.735 | +0.330 | — |
| b 8-shot | 0.520 | [0.485, 0.555] | **0.940** | 0.120 | +0.096 | +0.08 (CI includes 0) |
| c 16-shot + traps | 0.495 | [0.485, 0.500] | **0.995** | 0.010 | +0.132 | +0.06 (CI includes 0) |
| d 16-shot + heat features | **0.615** | [0.555, 0.675] | 0.635 | 0.430 | −0.004 | **+0.175 [0.07, 0.28], p=0.001** |

¹ Arm (a): P(A|AB) / P(A|BA). Arms (b)–(d): share of A answers (the modal letter), which is what the letter-prior discussion refers to.

Text-only calibration **removed the length shortcut and replaced it with a letter
prior** — 94% and 99.5% `A` — which under a balanced two-order design is exactly 0.5.
Giving the model the baseline's three heat features for the judged pair was the only
intervention that produced above-chance behaviour, and it still trailed the 0.880
baseline by −0.265. The oracle over the three arms (correct if any arm is correct) was
0.735, so even perfect arm selection would not have closed the gap.

### 3.4 What the instrument sequence establishes

| instrument | measures | failure mode | cost |
|---|---|---|---|
| absolute 0–10 / 0–100 | a self-reported number | collapses to a constant (99% one value even for the 8B) | 1 call |
| pairwise + logprob margin | a forced comparison with continuous confidence | works as a measurement, carries no signal; letter/position/length priors | 1 call, ~0.6–1.5 s (small models) |
| in-context calibration | behaviour change under examples | removes one shortcut, installs another; only feature-augmented arm moves | 3.4–6.0 s/row |

The instrument problem was **solved** in round 2; the predictive problem was not, and
round 3 shows the two are independent: a perfectly valid instrument can measure a
judge that has nothing to say.

## 4. One table: accuracy vs baseline, all rounds and models

Pair accuracy is the share of pairs where the model's choice matches the realised 6 h
outcome (both orders averaged). Round 1's metric was an AUC on single items under an
absolute rubric and is **not** directly comparable; it is included and flagged.

| round | instrument / estimand | model | n | accuracy (or AUC) | 95% CI | chance | baseline (same rows) | Δ vs baseline | gate |
|---|---|---|---|---|---|---|---|---|---|
| 1 | absolute 0–10, AUC(keep6h→keep6) | llama31-8b | 112 items | 0.500 (AUC) | — | 0.50 | 0.939 (AUC)¹ | — | G1 fail |
| 1 | absolute 0–10, AUC(keep6h→keep6) | qwen25coder-1.5b | 112 | 0.500 | — | 0.50 | 0.939¹ | — | G1 fail |
| 1 | absolute 0–10, AUC(keep6h→keep6) | qwen25-0.5b | 112 | 0.493 | — | 0.50 | 0.939¹ | — | G1 fail |
| 1 | absolute 0–10, AUC(keep6h→keep6) | smollm2-360m | 112 | 0.500 | — | 0.50 | 0.939¹ | — | G1 fail |
| 2 | pairwise, A_OUT | llama31-8b | 200 pairs | 0.482 | [0.425, 0.540] | 0.50 | 0.830 | −0.347 (p≤1e-4) | G1/G2 fail |
| 2 | pairwise, A_OUT | qwen25coder-1.5b | 200 | 0.492 | [0.455, 0.532] | 0.50 | 0.830 | −0.337 | G1/G2 fail |
| 2 | pairwise, A_OUT | qwen25-0.5b | 200 | 0.500 | [0.500, 0.500] | 0.50 | 0.830 | −0.330 | G1/G2 fail |
| 2 | pairwise, A_GRW | llama31-8b | 100 | 0.505 | [0.425, 0.590] | 0.50 | 0.910 | −0.405 | G1/G2 fail |
| 2 | pairwise, A_GRW | qwen25coder-1.5b | 100 | 0.480 | [0.430, 0.530] | 0.50 | 0.910 | −0.430 | G1/G2 fail |
| 2 | pairwise, A_GRW | qwen25-0.5b | 100 | 0.500 | — | 0.50 | 0.910 | −0.410 | G1/G2 fail |
| **4** | **pairwise zero-shot, A_OUT (same 100 pairs as R3)** | **qwen25-7b** | **100 pairs / 200 rows** | **0.470** | **[0.390, 0.545]** | **0.50** | **0.880** | **−0.410 [−0.510, −0.310], p=1e-4** | **G1/G2 fail, G3 pass** |
| 3 | in-context a live | llama31-8b | 100 pairs / 200 rows | 0.4625 | [0.402, 0.525] | 0.50 | 0.880 | −0.418 | G1/G2 fail |
| 3 | in-context b 8-shot | llama31-8b | 100 | 0.520 | [0.485, 0.555] | 0.50 | 0.880 | −0.360 | G1/G2 fail |
| 3 | in-context c 16-shot | llama31-8b | 100 | 0.495 | [0.485, 0.500] | 0.50 | 0.880 | −0.385 | G1/G2 fail |
| 3 | in-context d +heat | llama31-8b | 100 | **0.615** | [0.555, 0.675] | 0.50 | 0.880 | −0.265 [−0.345, −0.180] | G1 pass, G2 fail |
| 4 | arm d (+heat, 50 balanced pairs) | qwen25-7b | 50 | 0.550 [0.480, 0.620] | 0.50 | 0.880 | −0.370 [−0.470, −0.260] | G1 fail (p=0.24), G2 fail |

¹ The round-1 baseline AUC (0.939) is on the 112-item absolute-rubric sample and a
different target specification than the round-2/3 pair baseline; it is quoted for
context only. The like-for-like baseline is the one refitted on the same pairs.

**Same-100-pair re-scoring** (the only fully apples-to-apples slice): the round-2
models re-scored on the round-3/4 subset give 8B **0.455**, 1.5B **0.495**, 0.5B
**0.500**; the round-3 arms give a **0.440**, b **0.520**, c **0.495**, d **0.615**;
the round-4 7B gives **0.470**. The baseline on that subset is **0.880 [0.810, 0.940]**.
So on identical pairs, four different judges and five different model/arm
configurations span 0.44–0.62 against a fixed 0.88. The 7B's feature-aided arm, on its
own 50-pair subset (zero-shot 0.490 there), reaches 0.550 — the same order of magnitude
and the same distance from 0.88.

## 5. Round 4: the 7B judge, in detail

### 5.1 Server and instrument

Qwen2.5-7B-Instruct Q4_K_M, 2 split GGUF shards, 4.68 GB total, downloaded from
ModelScope (repo `Qwen/Qwen2.5-7B-Instruct-GGUF`) with **both shards' SHA-256 verified
against the repo metadata** (`dfce12e3862a5283…` / `539cf93f78e887ed…`,
`artifacts/model_manifest.json`). One private `llama-server` (b4753), `-ngl 0`,
12 threads, `-c 3072`, `-np 1`, `:8112`, sequential (model load 9.5 s,
`/props` reports `total_slots: 1`, model params 7.62 B). The round-2 templates, chat-template rendering, scoring payload
(`n_predict=1, T=0, n_probs=200, logprobs=true, cache_prompt=false`) and answer
extraction are byte-identical to round 2.

Measured (this contended host, 56 logical CPUs, ~25% background load):
**prefill 23.3 tok/s, single-token decode ≈ 50 tok/s, p50 4.46 s/judgement,
p90 4.78 s**; 200 judgements in 15.1 min. The arm-d prompt (543 tokens) costs 22.5 s
(100 rows in 34.0 min). Download took 401 s (≈ 11.7 MB/s). Total round-4 wall clock
≈ 1 h 15 min including model download, server start, the primary arm and arm d.

### 5.2 Instrument quality: usable, not degenerate

| metric | value |
|---|---|
| rows / pairs | 200 / 100 (both orders) |
| unparsed | 0 |
| mean captured letter mass | 0.99999 |
| distinct answers | 2 (`A`, `B`) |
| modal share | 0.670 (`B`) |
| letters | A 66 / B 134 |
| first-slot rate | 0.47 (no net position bias) |
| content consistency across order swap | 0.640 |
| κ vs order-adjusted label | **−0.060** |
| accuracy (pair-averaged) | **0.470 [0.390, 0.545]** |
| accuracy, AB rows only / BA rows only | 0.300 / 0.640 |

The 7B is a **functioning instrument**: it reads the pair, answers one letter, and its
score is continuous. It is also, like every model before it, **not a predictor**: the
pair-averaged accuracy is at chance, κ against the truth is −0.06, and the AB/BA
asymmetry (0.30 vs 0.64) shows that its answers are dominated by a letter prior rather
than by the labels — under a balanced two-order design that asymmetry is exactly what
cancels to 0.5.

### 5.3 The length prior is back, weaker, and still wrong

| quantity | 7B (round 4) | 8B (round 2/3) |
|---|---|---|
| picks the longer title | 0.579 | 0.658–0.679 |
| β(`d_wlen`) on margin | **+0.262 (se 0.086, p = 0.003)** | +0.330 [+0.234, +0.427] |
| Spearman(margin, `d_wlen`) | +0.284 | +0.33 (partial R² 0.127) |
| "longer wins" accuracy on the same pairs | **0.485** | 0.425 |
| AUC(\|margin\| → correct) | 0.401 | 0.497 |
| accuracy by \|margin\| quartile | 0.56 / 0.16 / 0.16 / 0.32 | 0.38 / 0.42 / 0.45 / 0.48 |
| β(`d_ln_heat`) on margin | −0.108 (p = 0.56) | +0.065 (n.s.) |

So the 7B repeats the 8B's signature: its confidence is a length effect, that effect is
mildly *anti*-correlated with the outcome, and being more confident does not make it
more often right (AUC 0.401, non-monotone quartiles). The 7B's length effect is about
25% weaker than the 8B's, and — unlike the 8B — it has a real (though still
non-significant) tilt away from heat, i.e. it weakly prefers the *less* hot topic.

### 5.4 Agreement with the other judges: one real κ, and it is a shared bias

| model pair (same 100 pairs, pair-level content choice) | κ | raw agreement |
|---|---|---|
| qwen25-7b vs llama31-8b | **+0.332** | 0.690 |
| qwen25-7b vs qwen25coder-1.5b | +0.004 | 0.490 |
| qwen25-7b vs qwen25-0.5b | +0.000 | 0.700 |
| llama31-8b vs 1.5b / 0.5b / 1.5b vs 0.5b | +0.011 / 0.000 / 0.000 | 0.50–0.59 |

This is the first substantial cross-model κ in the study, and it is **not** evidence of
shared insight. On the 95 pairs where the two topics differ in length, the two models
both chose the longer title on 48.4% of them; when they both do, they agree 84.8% of
the time; when they do not, they agree 53.1%. Their margins correlate at ρ = 0.418.
The κ is the length heuristic, measured twice. On the substantive task both remain at
chance, and their shared answer is the one that is anti-correlated with the outcome.

Note the discrepancy with round 2's published κ: 1.5B vs 0.5B was +0.414 there, over
400 outcome rows including the escape arm, and it is **0.000** on these 100 A_OUT
pairs. Round 2 already identified the +0.414 as an artefact of two degenerate answerers
sharing a letter/escape prior; the same-pairs recomputation confirms it.

### 5.5 Arm d (heat features in the prompt) — 50 balanced pairs, the 8B result does not replicate

The frozen round-3 arm-d prompt (16 labelled examples plus `ln_heat`, current rank and
1 h trend for the judged pair) was scored with the 7B. Throughput made the full 100-pair
arm d infeasible inside the 2.5 h cap (543-token prompts at 23 tok/s → 22.5 s/row), so
it was reduced **before any arm-d accuracy was computed** to the first 50 `A_OUT`
pairs, both orders, 100 rows (`artifacts/deviations.md` D1). The prompt, examples,
features and scoring path are byte-identical to round 3; only the model and the pair
count differ.

| quantity | 7B arm d | 7B zero-shot, same 50 pairs | 8B arm d (round 3, 100 pairs) |
|---|---|---|---|
| accuracy (pair-averaged) | **0.550** [0.480, 0.620] | 0.490 [0.380, 0.600] | **0.615** [0.555, 0.675] |
| p vs chance 0.5 | 0.240 | 0.921 | — |
| Δ vs baseline 0.880 | **−0.370 [−0.470, −0.260], p = 1e-4** | −0.430 [−0.560, −0.290] | −0.265 [−0.345, −0.180] |
| Δ vs own zero-shot | **+0.060 [−0.050, +0.170], p = 0.337** | — | **+0.175 [+0.070, +0.280], p = 0.001** |
| modal letter / share | B / 0.830 | B / 0.670 | A / 0.635 |
| κ vs label | +0.100 | −0.060 | +0.230 |
| position consistency | 0.300 | 0.640 | 0.430 |
| picks longer / β(`d_wlen`) | 0.585 / +0.089 | 0.579 / +0.262 | 0.521 / +0.045 |
| margin vs `d_wlen` (Spearman) | +0.121 | +0.284 | — |
| AUC(\|margin\| → correct) | 0.403 | 0.401 | — |
| mean captured / unparsed | 1.000 / 0 | 1.000 / 0 | 0.951 / 0 |

**This does not replicate round 3.** For the 8B, arm d was the one arm that rose
significantly above its own zero-shot (+0.175, p = 0.001). For the 7B the point estimate
rises by only +0.06 (CI −0.05 to +0.17) and remains 0.37 below the baseline; its accuracy
is still statistically indistinguishable from chance (p = 0.24), and its ordering
consistency falls from 0.64 to 0.30 while the letter prior hardens to 83% `B`. What
increased is the answer bias, not the judgement. The one intervention that had worked
on the 8B does not generalise across families — so the honest synthesis claim is not
"give the judge the features and it works", it is "the only arm in four rounds where a
judge rose above chance was the arm where it was handed the platform features, and that
rise did not replicate at 7.62 B".

The comparison is also mildly unfair to the 7B in one direction (50 pairs, ±0.10 CI) and
to the 8B in another (682-token slot, compact `|>` example format); neither changes the
conclusion, which is the sign and the size of the gap to the baseline.

## 6. The quantified variable matrix

What actually moved a judge's answer, with the strongest evidence available. "Effect"
is on the judge's score/margin, not on the outcome.

| variable | evidence | effect | universality |
|---|---|---|---|
| **model identity** | R1 OLS, partial R² = **0.454** of `catchy`; R2 pooled margin OLS R² = 0.660 of which the model block alone is **0.656**; R4 7B margins correlate with 8B at ρ = 0.418 | dominant: different models answer differently by construction | every model differs; not a signal |
| **text length** | R2 8B β = **+0.330** [+0.234, +0.427], partial R² 0.127, picks longer 0.658; R4 7B β = +0.262, picks longer 0.579; R2 1.5B +0.053, 0.5B **−0.076** | strong in 2 of 4 models, sign flips in a third | **not universal**; removed by calibration (R3 β ≤ 0.132) |
| **position / order** | first-slot rate 0.483 (8B), 0.493 (1.5B), 0.500 (0.5B), 0.47 (7B); content consistency 0.705 / 0.305 / 0.000 / 0.640 | no net bias in the zero-shot arms; R3 arm d is first-slot biased (0.615) | instrument property, not model property |
| **letter prior** | 0.5B 95.6% `B` (R2); R3 b 94.0% `A`, c 99.5% `A`; R4 7B 67.0% `B`, 8B 53.9% `B` | a single letter wins under forced choice, and under a balanced two-order design yields exactly 0.5 | **the most universal failure mode**; an artefact of the instrument |
| **temperature** | all primary data T = 0; R1's T = 0.7 arm was cut; R3 majority vote untested | **not tested** | no claim |
| **prompt identity / format** | R1 prompt block partial R² = −0.0000 (V1 vs V1-t7); R3 changed the format to compact `|>` to fit 682 tokens and states the format is the likely cause of the letter prior | none where isolated; format confounded in R3 | unknown for format |
| **heat features in the prompt** | R3 arm d 0.615 vs 0.44 zero-shot (Δ +0.175 [0.07, 0.28], p = 0.001), still −0.265 vs 0.880; R4 arm d **+0.060 [−0.05, +0.17], p = 0.34**, −0.370 vs 0.880 | **the only variable ever observed to move a judge above chance** — in one model, not the other | **not universal** (8B yes, 7B no) |
| **category** | R1 partial R² 0.021; R2 pooled 0.00003 | small structural effect on what is said | model-specific |
| **embedding PCs** | R1 10 PCs of fastText-wiki.zh, partial R² 0.022 | small; no predictive use | model-specific |

The matrix has one recurring shape: variables that describe **how the model talks**
(model identity, letter prior, length, format) explain most of the variance in judge
behaviour, while variables that describe **the platform** (heat history) explain none
of it unless they are explicitly put into the prompt — and then they explain the
model's answer, not the outcome.

## 7. The universality verdict

Under the pre-registered rule (same sign across all models, every CI excluding 0):

- **No content factor is universal** in any round. Length is the only factor
  significant in more than one model and the 0.5B has the opposite sign; heat-history
  features are significant in none of the zero-shot arms.
- **No judge is universally at chance in the same way**: 0.5B is a letter prior, 1.5B
  is position noise plus escape-collapse, 8B is a length prior, 7B is a weaker length
  prior plus a letter tilt. The *failure* is universal; its mechanism is model-specific.
- **Not even the one positive effect replicates.** The 8B's feature-aided arm (+0.175,
  p = 0.001) does not reproduce on the 7B (+0.060, CI −0.05 to +0.17), so "giving the
  judge the platform features" is a model-specific, not a universal, intervention.
- **Model identity is the only variable that replicates** — as a difference between
  models, not as an effect that points at the outcome.

The strongest agreement observed anywhere in the study is 7B ↔ 8B κ = 0.332, and §5.4
shows it is a shared length heuristic (84.8% agreement when both pick the longer title,
53.1% otherwise). Agreement on a wrong heuristic is not convergent validity. The
correct summary is: **for this task, this panel has no cross-model signal to be
universal about.**

## 8. The practical conclusion for Phoenix

1. **LLM judges are not a usable signal for hot-search propagation.** At 0.36 B, 0.5 B,
   1.5 B, 7.62 B and 8 B, across Llama, Qwen2.5-Instruct and Qwen2.5-Coder, under three
   instruments, no judge beats chance, and every zero-shot judge is 0.33–0.44
   pair-accuracy below the incumbent. Shipping one would strictly degrade the ranking.
2. **The simple heat-history model dominates.** It is out-of-fold, deterministic, cheap
   (seconds, CPU, no model download) and reaches 0.830 (200 pairs) / 0.880 (100 pairs)
   on survival and 0.910 on growth. Its inputs are exactly the platform state that a
   text-only judge cannot see. It is the signal; the judge is not.
3. **AI adds value only when it is GIVEN the platform features — and even then it stays
   below the baseline.** The 8B arm d is the existence proof: +0.175 over zero-shot,
   p = 0.001, and still −0.265 behind the 0.88 baseline, with an oracle over arms at
   0.735. The 7B hand-check is the caution: the same prompt with the same features gave
   +0.060 (CI −0.05 to +0.17) and hardened a letter prior instead of improving the
   judgement. The model can *echo* the features it is handed, sometimes; it does not add
   text information over them, and it never beat them. If Phoenix wants an LLM in the
   loop, the defensible roles are explanation, feature annotation, or headline
   generation — not the propagation score.
4. **If a judge is ever re-tested, keep the instrument and the gates.** Pairwise forced
   choice, both orders, `cache_prompt=false`, letter-mass renormalisation, a paired
   bootstrap against the *same-pairs* baseline, and the four pre-registered gates. Never
   an absolute 0–10/0–100 scale: 99% of answers collapse to one number even at 8 B.
5. **Cost, for the record.** 4.68 GB download (401 s), 7.6 B CPU server at 23 tok/s
   prefill, 4.5 s per judgement, 15 min per 200 judgements on a contended host. A
   production judge would cost vastly more than the baseline for less accuracy.
6. **What would change this verdict** — in order of expected value: (a) exposure or
   impression data, which is the variable the heat counter confounds; (b) a judge with
   tool access to the platform state, which is arm d taken seriously and currently
   capped below the baseline; (c) fine-tuning a small model on platform outcomes with a
   date-split and a held-out test, which is a different research programme. Buying a
   larger text-only model is **not** on that list: the 7.62 B result is the direct test,
   and it failed the same way the 8 B did.

## 9. Limitations, stated plainly

1. **One 8B, one 7B.** The panel is 5 models over four rounds, but only one model per
   family and two models near 8 B. "Scale does not rescue the judge" is supported at
   0.36–8 B; "no model of any kind can do this" is **not** supported.
2. **The 7B is not larger than the 8B** (7.62 B vs 8.0 B). It is larger than the
   sub-1.5 B models and from a different family; family and size are confounded in every
   cross-round comparison.
3. **Small n.** 100–200 pairs; CIs ±0.06–0.08. A true accuracy of 0.55 would have been
   detectable, 0.52 would not. The negative is precise about "no large effect", not
   about "exactly chance".
4. **Heat ≠ exposure.** No impressions or views exist in any acquired source, so a
   content effect and "the algorithm showed it to more people" remain indistinguishable.
   The baseline predicts an ordinal counter, not attention.
5. **The anchor is the incumbent, not the truth.** The baseline is a predictive model
   with its own errors; "beats the baseline" is the operational gate, not a causal one.
6. **Choice-based sample** (800 survivors / 200 non-survivors): pair accuracy is
   balanced by construction; prevalence is not estimated.
7. **Round-3 slot constraint.** The 682-token 8B slot forced a compact example format;
   the format is a plausible cause of the letter prior and cannot be separated from
   "calibration" (R3 §2). The 7B, with 3072 tokens, is the first judge to see the arm-d
   prompt without truncation.
8. **Round-4 arm d is reduced** to the first 50 balanced pairs (100 rows) for budget, so
   its CI is ±0.10 and the 7B arm-d comparison is noisier than the 8B's; the reduction
   was made before any arm-d accuracy was computed (D1).
9. **Temperature and majority vote are untested.** R1's T = 0.7 arm and R3's majority
   vote were cut for budget; no claim is made about either.
10. **Judges can be reliably wrong; κ measures agreement, not validity.** The one
    substantial κ in the study (7B–8B) is a shared heuristic, which is exactly the
    failure mode agreement statistics cannot detect on their own.
11. **Round 1's "universality" was over two estimable models, not four**, because two
    emitted constants; its per-factor verdicts are "cannot be established", not
    "model-specific".
12. **One host, one quantisation, one prompt family.** All models ran Q4_K_M on one
    Windows host with heavy background load; latencies are not best-case and other
    quantisations were not tested.

## 10. Reproduction (round 4)

```powershell
cd E:\079\v6.0Alixander\phoenix\build\tmp\multi_llm_r4_20261204
E:\Anaconda\python.exe -X utf8 -u scripts\dl_7b.py            # 2 shards, sha256 verified
powershell -File scripts\start_server.ps1                      # :8112, -ngl 0 -c 3072 -np 1 -t 12
E:\Anaconda\python.exe -X utf8 -u scripts\probe_7b.py         # tok/s + latency
E:\Anaconda\python.exe -X utf8 -u scripts\r4_run.py           # 200 rows, zero-shot, cache off
E:\Anaconda\python.exe -X utf8 -u scripts\r4_arm_d.py 50      # 100 rows, 50 pairs both orders
E:\Anaconda\python.exe -X utf8 -u scripts\r4_analysis.py      # results_r4.json + tables_r4.md
E:\Anaconda\python.exe -X utf8 -u scripts\r4_extra.py         # extra_r4.json
# server stopped at the end (see §11); :8082/:8093/:8100 never touched
```

## 11. Artefacts

`build/tmp/multi_llm_r4_20261204/`:

- `artifacts/prereg_r4.md` (+ `prereg_r4.sha256`), `artifacts/deviations.md` (D1: arm-d
  reduction, written before scoring)
- `artifacts/model_manifest.json` (both shards, SHA-256 verified against ModelScope)
- `artifacts/raw/qwen25-7b.jsonl` (200 primary judgements), `qwen25-7b_armd.jsonl`
- `artifacts/results_r4.json`, `tables_r4.md`, `extra_r4.json`
- `artifacts/throughput.json`; `logs/` (download, server, runs)
- `scripts/` (frozen runner, arm d, analysis, extras, download, probe)

Round-1/2/3 artefacts remain under `build/tmp/multi_llm_20261204/`,
`multi_llm_r2_20261204/`, `multi_llm_r3_20261204/`.
