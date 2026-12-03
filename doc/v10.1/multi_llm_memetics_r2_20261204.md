# Multi-LLM memetics panel — round 2 (v10.1, 2026-12-04)

**Status.** Pre-registered and hashed before the first scored pair (`prereg_r2.md`,
sha256 `cd9f7d9ccfe32b3bf5b477383493dd274c0671215409be1ff16c728b71183424`), executed
sequentially, analysed. No production restart (gateway 42828, supervisor 19740 untouched),
no `compile.bat`, no `git commit`. The 8B ran on the pre-existing GPU endpoint :8082 (never
restarted); the two CPU models ran one at a time on private servers and **every server this
round started was stopped at the end** (:8110 and :8113 are down; :8082, :8093, :8100 are the
pre-existing services and were left alone). Round 2 replaces round 1's absolute 0–10 rubric.

## 0. Headline

| question | answer |
|---|---|
| Does pairwise forced choice fix the constant-answer collapse? | **Partly.** 3/3 models now emit continuous per-item logit margins with 98–99% of the letter mass captured and zero unparsed answers. But the 0.5B is still degenerate in a new way: 95.6% of its forced answers are the letter `B`. |
| Do these models rank two topics by realised 6 h survival? | **No.** Accuracy 0.482 [0.425, 0.540] (8B), 0.492 [0.455, 0.532] (1.5B), 0.500 [0.500, 0.500] (0.5B) vs a 0.5 chance line. |
| Do they rank by realised 6 h growth? | **No.** 0.505 [0.425, 0.590], 0.480 [0.430, 0.530], 0.500. |
| Do they add anything over heat history? | **No, and they are far worse.** The heat-history baseline gets 0.830 [0.775, 0.880] on the same survival pairs and 0.910 [0.850, 0.960] on the same growth pairs. Every Δ is negative with bootstrap p ≈ 0. |
| Do the three models agree on the same pairs? | **Essentially not.** κ = 0.040 / −0.048 on outcome pairs; the one positive κ (0.414, 1.5B vs 0.5B) is an artefact of both collapsing onto one letter. |
| Is the 0–100 probability still the wrong instrument? | **Yes, at every size tested.** The 8B returns 98 on 99/100 pairs, the 1.5B 85 on 99/100, the 0.5B 0 on 83/100. |
| What does the 8B's margin actually encode? | **Text length.** d_wlen std β = +0.330 [+0.234, +0.427], partial R² = 0.127 of the margin; it picks the longer topic 65.8% of the time, and "longer wins" is *anti*-correlated with the truth (0.425). |

**One-sentence verdict.** Pairwise forced choice with log-probability scoring does what it was
designed to do — it yields a continuous, parseable, per-item measurement where the absolute
rubric returned constants — and that measurement shows the panel carries **no usable signal**
about 6 h survival or growth: all three models sit at chance, none approaches the heat-history
baseline on the same pairs, the two small models remain degenerate (100% escape use; 95.6%
single-letter bias), and the only reliable structure in the strongest model's confidence is a
length heuristic that points the wrong way.

## 1. Pre-registration

| artefact | sha256 (16) |
|---|---|
| `prereg_r2.md` | `cd9f7d9ccfe32b3b` |
| `artifacts/plan.parquet` (1,200 judgements) | `fc24ca14699c1cb0` |
| `artifacts/pairs.parquet` (650 pairs) | `3ea320e3836f514c` |
| `scripts/r2_prompts.py` (frozen templates) | `29809da689c62c8a` |

Full hashes in `artifacts/prereg_r2.sha256` and `artifacts/plan_stats.json`. Two design points
were fixed *before* the hash, on disclosed 12-pair instrument calibration (§9): (i) letter-token
probability mass is recoverable from `n_probs=200`; (ii) listing `T` ("too close") as an answer
option made the 1.5B answer `T` on 12/12 pairs, so the primary arms are forced A/B and the escape
is measured in two dedicated arms instead. That decision is vindicated at scale: see §6.

**AI judges are not ground truth.** Every number below describes what these models say about
topic text and how it relates to a platform heat counter. The heat counter is not exposure;
agreement between models is not validity; a judge can be reliably wrong.

## 2. Panel served

| model | endpoint | device | params | quant | judgements | p50 latency | mean captured mass | unparsed |
|---|---|---|---|---|---|---|---|---|
| `llama31-8b` | :8082 (pre-existing) | GPU GTX 1660 SUPER | 8 B | Q4_K_M | 1,200 | 1.07 s | 0.998 | 0 |
| `qwen25coder-1.5b` | :8113 (private, CPU) | CPU 8 threads, 1 slot | 1.5 B | Q4_K_M | 1,200 | 1.48 s | 0.983 | 0 |
| `qwen25-0.5b` | :8110 (private, CPU) | CPU 8 threads, 1 slot | 0.5 B | Q4_K_M | 1,200 | 0.62 s | 0.984 | 0 |

Excluded, with reasons carried over from round 1 rather than re-tested: **Granite-3.1-1B-A400M**
(:8100) — round-1 raw completions were gibberish (`final inc incpet try try…`) on this
llama.cpp build, so it was never queried; **TinyLlama-1.1B-chat** — 0.17–0.23 calls/s in round 1,
which cannot finish 1,200 judgements inside the budget. Round 1's fourth model (SmolLM2-360M)
was dropped to fit the three-model gate structure and the 3 h budget.

Execution was strictly sequential (8B → 1.5B → 0.5B); the CPU servers were started, used, and
stopped one at a time. Total judging time 82 min (8B 28.5, 1.5B 36.8, 0.5B 16.3).

## 3. Design in one paragraph

650 pairs were resampled deterministically (seed 20261205) from round 1's frozen 1,000-topic
frame, which carries real outcomes from minute-level Weibo data: `keep6` = the topic is still on
the board (top 50) six hours later, `g6` = log heat growth over six hours. 200 pairs are
discordant (one survivor, one non-survivor; same date in 145), 100 are both survivors with
materially different growth (median Δg6 = 0.174), 100 are unlabelled "catchier" pairs, 100 are
identical-text controls (same topic in both slots), 100 re-run the discordant pairs **with** the
`T` escape, and 50 pair a real topic with a topic the model itself wrote. Every pair except the
identical-text control was scored in both orders: 1,200 judgements per model. Each judgement is
one `/completion` call on the model's own chat template with `n_predict=1, temperature=0,
n_probs=200, logprobs=true`; the answer is the `argmax` over the summed probability of all
single-letter `A`/`B`/`T` tokens and the **margin** is `ln p(A) − ln p(B)` on that
renormalised mass.

## 4. Accuracy: at chance, and nowhere near the baseline

| task | model | accuracy | 95% CI | baseline | baseline 95% CI | Δ | paired p |
|---|---|---|---|---|---|---|---|
| survival (`A_OUT`, 200 pairs) | *baseline* | **0.830** | [0.775, 0.880] | — | — | — | — |
| | llama31-8b | 0.482 | [0.425, 0.540] | 0.830 | [0.775, 0.880] | −0.347 | ≤ 0.0001 |
| | qwen25coder-1.5b | 0.492 | [0.455, 0.532] | 0.830 | [0.775, 0.880] | −0.337 | ≤ 0.0001 |
| | qwen25-0.5b | 0.500 | [0.500, 0.500] | 0.830 | [0.775, 0.880] | −0.330 | ≤ 0.0001 |
| growth (`A_GRW`, 100 pairs) | *baseline* | **0.910** | [0.850, 0.960] | — | — | — | — |
| | llama31-8b | 0.505 | [0.425, 0.590] | 0.910 | [0.850, 0.960] | −0.405 | ≤ 0.0001 |
| | qwen25coder-1.5b | 0.480 | [0.430, 0.530] | 0.910 | [0.850, 0.960] | −0.430 | ≤ 0.0001 |
| | qwen25-0.5b | 0.500 | [0.500, 0.500] | 0.910 | [0.850, 0.960] | −0.410 | ≤ 0.0001 |

Cluster bootstrap (10,000 draws over pairs); `p` is the two-sided paired bootstrap on
model − baseline and is clamped at 1/10,000. The baseline is an out-of-fold (GroupKFold by
topic) logistic/ridge fit on the *same* 1,000-topic frame using only heat history
(`ln_heat, ln_rank, prev_r1, j, ln_age, hour, mean_r1_so_far, frac_pos_so_far, vol_r1,
mom_k_rate`, category one-hots) — it never sees the judged text. All three Δ are negative.

**Pre-registered gates:**

| model | beats chance (survival) | beats chance (growth) | adds over heat history | usable instrument | forced-arm modal share |
|---|---|---|---|---|---|
| llama31-8b | **no** | **no** | no | yes | 0.539 (`B`) |
| qwen25coder-1.5b | **no** | **no** | no | yes | 0.640 (`A`) |
| qwen25-0.5b | **no** | **no** | no | yes (formally) | **0.956 (`B`)** |

The 0.5B passes the letter of the pre-registered instrument gate (it is not literally constant
across 1,200 rows) but is functionally degenerate: 95.6% of its forced answers are `B`, and its
exact 0.500 accuracy on both tasks is that letter prior averaged over balanced order swaps, not
judgement. Every accuracy claim about the 0.5B should be read as "a fixed answer scored against a
balanced design".

## 5. Where the signal actually lives: length, not heat

The 8B's margin is not noise — it is a very strong length effect. Per-model OLS of `margin` on
slot-A-minus-slot-B differences (standardised β, cluster-robust by pair):

| factor | llama31-8b | qwen25coder-1.5b | qwen25-0.5b | verdict |
|---|---|---|---|---|
| `d_wlen` | **+0.330 [+0.234, +0.427]** | +0.053 [+0.008, +0.099] | −0.076 [−0.101, −0.051] | model-specific (sign flips) |
| `d_has_punct` | +0.041 [+0.015, +0.068] | +0.015 [+0.005, +0.026] | +0.007 [−0.003, +0.017] | same direction, not universal |
| `d_has_digit` | +0.066 [−0.039, +0.171] | +0.001 [−0.043, +0.045] | +0.032 [+0.012, +0.053] | not universal |
| `d_ln_heat` | +0.065 [−0.100, +0.230] | +0.055 [−0.024, +0.134] | +0.012 [−0.033, +0.058] | not significant |
| `d_ln_rank` | +0.116 [−0.031, +0.264] | +0.038 [−0.034, +0.109] | −0.002 [−0.045, +0.040] | model-specific |
| `d_prev_r1` | +0.054 [−0.032, +0.140] | +0.025 [−0.021, +0.071] | −0.020 [−0.042, +0.002] | model-specific |
| `d_j` | −0.014 [−0.108, +0.080] | −0.013 [−0.056, +0.030] | +0.000 [−0.020, +0.021] | not significant |
| `same_catg` | −0.009 [−0.054, +0.036] | −0.045 [−0.137, +0.046] | −0.005 [−0.104, +0.094] | not significant |

**No factor is universal** under the pre-registered rule (all three same sign, every CI
excluding 0). Length is the one factor with two significant models, and they disagree on sign:
the 8B and 1.5B prefer the longer title, the 0.5B prefers the shorter one.

The mechanism behind the null is visible directly:

| quantity | value |
|---|---|
| 8B picks the longer topic | 0.658 |
| "longer wins" accuracy vs the real survival label | **0.425** |
| "longer wins" accuracy vs the real growth label | **0.460** |
| Spearman(8B margin, baseline survival-score difference) | +0.037 |
| Spearman(1.5B margin, baseline survival-score difference) | +0.040 |

So the strongest model's confidence is driven by a feature that is *anti*-correlated with the
outcome, and its margin barely tracks the heat-history score at all. This is the sharpest
result of the round: the 8B is not failing to answer — it is answering a different question
("which headline is longer / more elaborate") and that question is the wrong one here.

The pooled regression (all models, model dummies, n = 2,400, cluster-robust by pair) has
R² = 0.660, of which the **model block alone is 0.656** — i.e. after model identity is
absorbed, the text and heat features together explain almost nothing (length 0.0036, heat
history 0.0002, category 0.00003).

## 6. Escape behaviour: well calibrated at 8B, collapsed at 1.5B/0.5B

`T` was offered on the 100 discordant pairs (`E_ESC`) and on the 100 identical-text controls
(`C_POS`, same topic in both slots):

| model | T rate, real pairs | T rate, identical text | accuracy on non-T real pairs |
|---|---|---|---|
| llama31-8b | 0.000 | **0.760** | 0.435 |
| qwen25coder-1.5b | **1.000** | **1.000** | — (0 decided) |
| qwen25-0.5b | **1.000** | **0.980** | — (0 decided) |

This is a genuinely informative dissociation. The 8B uses the escape exactly where it belongs —
76% "too close" on identical text, 0% on real pairs — which is the first evidence in either round
that any model in this panel understands the task's decision structure. The two small models say
"too close" for *everything*, turning the escape into the same kind of constant answer the
absolute rubric produced in round 1. Any design that offers a "can't tell" option to a sub-1.5B
model on this host should assume it will take it.

## 7. Position and letter bias

| model | P(A \| order AB) | P(A \| order BA) | first-slot rate | content-consistent pairs | P(A), identical text | P(B), identical text |
|---|---|---|---|---|---|---|
| llama31-8b | 0.460 | 0.495 | 0.483 | **0.705** | 0.200 | 0.040 |
| qwen25coder-1.5b | 0.535 | 0.550 | 0.493 | **0.305** | 0.000 | 0.000 |
| qwen25-0.5b | 0.000 | 0.000 | 0.500 | **0.000** | 0.000 | 0.020 |

Content-consistency (same topic chosen after the order swap) is the honest measure of whether a
model is reading the topics at all: 70.5% for the 8B, 30.5% for the 1.5B, 0% for the 0.5B. The
8B's residual letter bias is visible only when content is identical (A:B = 5:1), which is why the
both-orders design is essential: on real pairs its first-slot rate is 0.483, i.e. no net position
bias. The 1.5B is mostly position noise (only 30% consistent), and the 0.5B is a pure letter
prior.

## 8. Agreement

| model pair | outcome pairs (A_OUT+A_GRW+E_ESC, n=400) | catchy pairs (n=100) |
|---|---|---|
| 8B vs 1.5B | κ = 0.040, raw 0.398 | κ = −0.048, raw 0.360 |
| 8B vs 0.5B | κ = −0.048, raw 0.410 | κ = −0.017, raw 0.560 |
| 1.5B vs 0.5B | κ = 0.414, raw 0.608 | κ = −0.003, raw 0.240 |

The 1.5B/0.5B κ = 0.414 is **not** agreement about topics: it is two degenerate answerers sharing
a letter prior (and the 1.5B's `T` collapse on the escape arm). On the unlabelled "catchier"
pairs — where there is no shared ground truth to be right or wrong about — the same pair agrees at
κ = −0.003. Cross-model agreement on the substantive task is therefore ≈ 0.

## 9. Margin calibration

| model | AUC(\|margin\| → correct) | acc, smallest \|margin\| quartile | acc, largest \|margin\| quartile |
|---|---|---|---|
| llama31-8b | 0.497 | 0.380 | 0.480 |
| qwen25coder-1.5b | 0.575 | 0.480 | 0.680 |
| qwen25-0.5b | — (undefined) | 0.000 | 0.000 |

The one place a real reliability signal appears is the 1.5B: when its logit margin is in the top
quartile of confidence, its discrete accuracy rises to 0.68 (from 0.48 at the bottom). The 8B
shows no such relationship — being more confident does not make it more often right, consistent
with its confidence encoding length rather than outcome. The 0.5B cannot be calibrated because
its margin is a constant letter prior.

## 10. The absolute 0–100 arm still saturates

| model | parsed | distinct values | SD | modal value | modal share | Spearman vs logit margin |
|---|---|---|---|---|---|---|
| llama31-8b | 1.00 | 2 | 1.09 | **98** | 0.99 | −0.061 |
| qwen25coder-1.5b | 1.00 | 2 | 0.50 | **85** | 0.99 | −0.009 |
| qwen25-0.5b | 1.00 | 3 | 17.17 | **0** | 0.83 | −0.068 |

This is the round-1 defect reproduced with a different scale (0–100 instead of 0–10) on all three
models, including the 8B: the model that produces a usable continuous logit margin produces
99% one number when asked for a probability. The absolute number is not merely coarse — it is
uncorrelated with the model's own logit margin (Spearman ≈ −0.01 to −0.07). **Absolute scales are
the wrong instrument for this panel at every size tested, not just for small models.**

## 11. Generated-text preference and the generator arm

`P(generated topic chosen)` over 50 pairs × 2 orders: 8B 0.470, 1.5B 0.500, 0.5B 0.500. There is
no self/generated-text preference above chance. The 8B's generated titles are plausible hot-search
strings (e.g. 「中国网红李宇春恋情曝光」, 「张雨绮疑似复制谭晶歌曲风格遭指控」). **The 0.5B's
generator is defective**: its "topics" echo the instruction template (「个字以内，含具体的人名、
事件或数字之一」, 「个汉字以内的数字：99数字：718999数字：990」), so its `D_GEN` arm compares
instruction fragments against real topics and that row carries no information.

## 12. Verdicts against the pre-registered gates

1. **Beats chance.** No model, on either task. All three CIs include 0.5; the 0.5B's is exactly
   {0.5}.
2. **Adds over heat history.** No model. Every Δ is strongly negative (p ≤ 0.0001), so the
   correct statement is not "no evidence of increment" but "significantly worse than a
   heat-history model on the same pairs".
3. **Universal effect.** None. Length is the only factor significant in two models and the two
   disagree in sign; heat-history features are significant in none.
4. **Instrument usability.** Improved but not solved: continuous margins with ~99% captured mass
   and zero parse failures for all three models, yet two of three remain degenerate in some
   channel (100% escape use for 1.5B/0.5B; 95.6% single letter for the 0.5B).

**What round 2 establishes.** Forced-choice + log-probability scoring is a working *measurement*
instrument on this host — it is fast (0.6–1.5 s/judgement), parse-free, continuous per item, and
order-swappable — and it converts round 1's "the models said nothing" into a precise negative:
these models have **no text-only signal about 6 h hot-search survival or growth**; the strongest
one's confidence is a length prior that is anti-correlated with the outcome; and the heat-history
baseline on the same pairs is enormously better (0.83 / 0.91 pair accuracy). That is a real
result about the panel and the task, not a failure to measure.

## 13. Limitations and deviations

1. **Judge ≠ truth; heat ≠ exposure.** The anchor is a platform ordinal counter, not
   impressions; a text effect and an algorithmic-amplification effect remain indistinguishable.
2. **Deliberately asymmetric comparison.** The models see topic text only, while the baseline
   sees heat history. That is the question of interest (does text add over history?) but it is
   not a fair fight, and the negative result should not be read as "these models cannot reason
   about virality" in a setting where they were shown the heat.
3. **Sample size.** 200 survival pairs ⇒ ±0.06 on accuracy. A true effect of 0.55 would be
   detectable; an effect of 0.52 would not.
4. **Choice-based sample**, 800 survivors / 200 non-survivors: pair accuracy is balanced by
   construction, prevalence is not estimated.
5. **Three models, three lineages** (Llama-3.1, Qwen2.5-Coder, Qwen2.5); the "universality" gate
   is over three models, not three independent families.
6. **The two escape arms use a different template** (with `T`) from the primary forced arms, so
   `E_ESC` is not a like-for-like prompt comparison with `A_OUT`; it is a separate measurement of
   escape behaviour.
7. **The 0.5B generator is broken** (§11), and its forced answers are a letter prior.
8. **Deviation A1 (recorded, not analysis-changing).** An orchestration wrapper (`chain_r2.ps1`)
   hung in Windows PowerShell 5.1 on `Invoke-WebRequest` before launching the 1.5B; the 1.5B arm
   was restarted from zero and no judgements were lost or modified.
9. **Analysis-code defect found and fixed before reporting.** A label-mapping bug made the
   per-pair correctness for swapped-order rows inverted; it surfaced as a 0.000 accuracy for a
   model that always answers `B` (impossible under a balanced design) and was fixed before the
   tables were produced. All accuracy numbers here are post-fix and are replicated by a
   one-line row-level check (`choice == positive slot`, per row, using each row's own label).
10. **Host contention.** The machine runs a production resident service and 56 logical CPUs;
    only one private model process ran at a time and 8 threads were used, so the latencies are
    not best-case throughput measurements.

## 14. Reproduction

```powershell
cd E:\079\v6.0Alixander\phoenix\build\tmp\multi_llm_r2_20261204
# servers (all stopped at the end of the round)
..\multi_llm_20261204\servers\llama-server-cpu-units.exe -m ..\..\..\GGUF_models\qwen2.5-coder-1.5b-instruct-q4_k_m.gguf -ngl 0 -c 1024 -np 1 -t 8 --port 8113 --alias qwen25coder-1.5b
..\multi_llm_20261204\servers\llama-server-cpu-units.exe -m models\qwen2.5-0.5b-instruct-q4_k_m.gguf -ngl 0 -c 1024 -np 1 -t 8 --port 8110 --alias qwen25-0.5b
# 8B phase used the pre-existing :8082 unchanged
E:\Anaconda\python.exe -X utf8 scripts\p1_pairs.py
E:\Anaconda\python.exe -X utf8 scripts\r2_run.py llama31-8b
E:\Anaconda\python.exe -X utf8 scripts\r2_run.py qwen25coder-1.5b
E:\Anaconda\python.exe -X utf8 scripts\r2_run.py qwen25-0.5b
E:\Anaconda\python.exe -X utf8 scripts\p5_analysis.py     # results_r2.json
E:\Anaconda\python.exe -X utf8 scripts\p6_tables.py        # tables_r2.md
```

Artifacts: `artifacts/` — `prereg_r2.md` + `.sha256`, `plan.parquet`, `pairs.parquet`,
`plan_stats.json`, `raw/` (every judgement, checkpointed JSONL per model, plus `_gen` and `_num`),
`results_r2.json`, `tables_r2.md`.
