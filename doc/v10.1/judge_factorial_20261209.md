# Judge factorial on real 6-hour outcomes (v10.1, 2026-12-09)

**Round:** v10.1 memetics, 2026-12-09 (Asia/Shanghai).  **Status:** frozen pool and
amended design hashed before the bulk of scoring; 3-model CPU panel complete/
partial as recorded; 8B arm blocked by production contention (documented below).
**No production restart, no `compile.bat`, no `git commit`, no file outside
`phoenix/build/tmp/judge_fact_20261209/` and this document.**

**Owner priority this round:** memetics experiments first — widen the pair pool and
every factor range, run a fractional judge factorial, and report which conclusions
survive model / temperature / prompt / format changes.  The 8B on `:8082` belongs to
the training loop and was not restarted; when it stayed saturated the CPU panel was
run instead (owner decision), with opportunistic 8B probes.

## 0. Headline

| # | question | answer |
|---|---|---|
| 1 | Is the pool big and wide enough? | **Yes** — 2,200 frozen pairs (1,800 Weibo / 400 Bilibili), 1,029 dates, rank deciles 1–10, top-12 categories + other, both Weibo windows; 100 % of survivors verified present at hour+6 and 100 % of non-survivors verified absent |
| 2 | Did the CPU judges beat chance? | `qwen25-0.5b` 0.495 [0.489, 0.502]; `qwen25-1.5b` 0.496 [0.484, 0.507]; `smollm2-360m` 0.504 [0.496, 0.512] |
| 3 | How much do model / temperature / prompt / format explain? | pooled main-effect accuracy R² **0.010** / margin R² **0.014**; the **model×position interaction** is 0.247 [0.232, 0.264], and within-model position partial R² reaches **0.563**; every other main effect is < 0.01 |
| 4 | Is position bias real? | pooled position bias **-0.113** [-0.138, -0.089] (positive = first slot), but this is the average of **opposite model signs**; the model×position interaction is 0.247 — see §4.10 and §7.3 |
| 5 | Is length bias real? | pooled length beta **-0.002** [-0.004, -0.000] (CI excludes 0), but it is tiny and model-dependent: the 0.5B and 1.5B are null, only SmolLM2 is negative (shorter); see §7.3 |
| 6 | What about the 8B? | **blocked by production contention**; 34 probes, all timed out at 10 s; 0 calls achieved; documented as contention, not an instrument failure |

**One-sentence verdict.** See §7: every measured CPU judge is at chance on real 6 h survival; position is the dominant design term but its **direction is model-specific** (0.5B and 1.5B toward the second slot, SmolLM2 toward the first), so the pooled main effect understates it; temperature, prompt and format are individually negligible; the length beta is tiny (only SmolLM2 shows a weak shorter-title preference), and the 1.5B's adjusted margin is slightly negative, not positive skill.

## 1. Sample: the frozen pool

### 1.1 Outcome

The outcome is **real 6-hour survival**, not a simulated label.  From the frozen
minute-level panel (`build/tmp/prop_accel_20261209/scratch_old/artifacts/panel/`),
`keep6 = 1` iff the same `(date, topic)` has a panel row at wall-clock hour+6, i.e.
the topic is still observed on the board six hours later.  Pairs are one survivor +
one non-survivor.  An independent re-check (`verify_pool.py`) finds 100 % of
survivors present at +6 and 100 % of non-survivors absent.

The eligible-frame survivor base rates are 8,333/78,509 = **10.6 %** (Weibo) and
10,901/27,345 = **39.9 %** (Bilibili); the pool is balanced 50/50 by construction,
so **chance accuracy is 0.5** and the measured accuracy is directly comparable to
0.5 rather than to the base rate.

### 1.2 Construction and stratification

Eligible rows: hours 6–17 (so +6 stays inside the day), not the first hour of a run,
`n_min >= 10`, positive heat, title length 2–40.  Rank deciles are equal-count
within board; categories are the top 12 by eligible frequency plus `other`; Weibo
pairs are split ~70/30 across the two date windows.  Pairs are matched on rank
decile and heat decile, preferring the same category, window, date and hour; no
topic is used twice in the pool.

| board | pairs | distinct dates | date range | same date | same hour |
|---|---:|---:|---|---:|---:|
| weibo | 1800 | 634 | 20240501–20261031 | 0.151 | 0.893 |
| bili | 400 | 395 | 20220729–20240209 | 0.098 | 0.823 |

### 1.3 Composition

| decile | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| pairs | 440 | 380 | 335 | 280 | 220 | 165 | 130 | 105 | 82 | 63 |

| split | A (part 1) | B (part 2) | reserve |
|---|---:|---:|---:|
| pairs | 500 | 500 | 1200 |

Weibo windows: `2024-05..2025-07` 1260, `2026-05..2026-10` 540
; Bilibili window: `2022-07..2024-02` 400.  Bilibili's available panel is 2022-07..2024-02, not the Weibo windows; this
is a data-availability deviation, recorded rather than hidden.

### 1.4 Frozen hashes

| object | sha256 |
|---|---|
| pool (`pool.parquet`) | `592f2926d60178817c9e9c2ad7edc46c45b64e0cf152f33c5d418d355761b7f9` |
| original pre-registered design | `d2ee1a3870e0cf55a237fa3d7ae8043b40a993eb5b93e38f827aa79a9fd6c18c` |
| amended design (8B blocked) | `a60697f20242a1f89ddf818226e142cb29adb8a3a8e668470afc6f0d8e49be29` |
| prompt templates | `628b44dbdde9704499db47a6d506d1c06121e4455884a0cef6bd044c9f61fd87` |

The pool and the original design were hashed **before any judge call**; the amended
design was hashed at 22:28, before the bulk of the CPU panel, after the owner's
decision to keep the fractional structure and treat the 8B as blocked.

## 2. Design and achieved N

### 2.1 Factor ranges

| factor | levels |
|---|---|
| model | Llama-3.1-8B (GPU, blocked), Qwen2.5-1.5B, Qwen2.5-0.5B, SmolLM2-360M |
| temperature | 0, 0.3, 0.7, 1.0, 1.3 |
| prompt | strict A/B, rationale-then-answer, short-format, few-shot-4 |
| format | single letter, numeric 0–100 (A-over-B confidence) |
| order | AB, BA |
| outcome strata | rank decile 1–10, board, top-12 category + other |

### 2.2 Fractional structure

Core block (all three CPU models): 5 temps x 2 prompts (strict, rationale) x letter x 2 orders.  strict_letter and strict_num share the same split-A pairs, so format is a within-pair contrast; short and fewshot4 use split-B pairs.  Rationale pair counts are reduced (200/50/250 for 0.5B/1.5B/SmolLM2) because rationale generation is 5-10x slower per call; this is a cost-aware fraction, not a failure.  The 1.5B runs only a 50-pair rationale slice; numeric rationale and short/fewshot numeric cells are assigned to the two faster models (0.5B and SmolLM2).  Model x prompt incidence is therefore sparse by design and the variance decomposition reports partial R2 on the observed incidence, not a full 3x4x2 population.

**Amendment 2 (2026-12-10T01:10+08:00).** drop rationale_letter, strict_num, rationale_num, short_num and fewshot4_num; keep strict_letter (500), short_letter (300), fewshot4_letter (300).  Reason: 
Pilot on the first 174 calls: SmolLM2-360M is English-only and could not follow the Chinese numeric instruction (strict_num 20/30 parse errors, fewshot4_num 10/10, short_num 9/10) and produced a final letter on only 23/38 rationale calls; rationale latency was 14 s/call vs 2.6 s for strict letter. Continuing those cells would consume the wall clock without usable scores. The model is still scored on three letter prompts (strict/short/fewshot), which gives model x prompt coverage for the pooled design.

The 8B arm is the only intended bridge across the full 4×2 prompt×format grid;
while it was blocked the CPU panel covers the strict/rationale core on all three
models and the short/few-shot (+numeric) extension on the two faster models.  The
model × prompt incidence is therefore sparse **by design**, not by failure; the
variance decomposition is estimated on the observed incidence and the document
reports which main effects are identified.

### 2.3 Achieved N

| model | prompt | format | achieved pairs | achieved calls | planned pairs | planned calls |
|---|---|---|---:|---:|---:|---:|
| qwen25-0.5b | fewshot4 | letter | 99 | 990 | 100 | 1000 |
| qwen25-0.5b | rationale | letter | 198 | 1964 | 200 | 2000 |
| qwen25-0.5b | short | letter | 148 | 1480 | 150 | 1500 |
| qwen25-0.5b | strict | letter | 497 | 4970 | 500 | 5000 |
| qwen25-0.5b | strict | numeric | 297 | 2952 | — | — |
| qwen25-1.5b | rationale | letter | 46 | 446 | 50 | 500 |
| qwen25-1.5b | short | letter | 90 | 900 | 100 | 1000 |
| qwen25-1.5b | strict | letter | 275 | 2750 | 300 | 3000 |
| qwen25-1.5b | strict | numeric | 135 | 1350 | — | — |
| smollm2-360m | fewshot4 | letter | 159 | 1554 | 300 | 3000 |
| smollm2-360m | rationale | letter | 4 | 23 | 250 | 2500 |
| smollm2-360m | rationale | numeric | 1 | 6 | — | — |
| smollm2-360m | short | letter | 158 | 1568 | 300 | 3000 |
| smollm2-360m | short | numeric | 1 | 1 | — | — |
| smollm2-360m | strict | letter | 289 | 2824 | 500 | 5000 |
| smollm2-360m | strict | numeric | 4 | 12 | — | — |

| model | planned calls | achieved calls | achieved share |
|---|---:|---:|---:|
| `qwen25-0.5b` | 12,500 | 12,356 | 98.8% |
| `qwen25-1.5b` | 6,000 | 5,446 | 90.8% |
| `smollm2-360m` | 11,000 | 5,988 | 54.4% |

**Achieved total:** 23,790 valid calls (23,996 rows; errors 0, parse errors 206).  Design ceiling 120,000; planned CPU panel after amendments 29,500 + 2,400 opportunistic 8B.  Partial cells are balanced because the runner
is pair-major: when a model hits its wall-clock cap every prompt cell loses the
same fraction of its pairs.

### 2.4 Cost and throughput

| model | calls | wall span (min) | calls/min | mean latency (s) | p50 latency (s) |
|---|---:|---:|---:|---:|---:|
| `qwen25-0.5b` | 12384 | 152.42 | 81.25 | 2.973 | 1.465 |
| `qwen25-1.5b` | 5454 | 89.93 | 60.64 | 3.950 | 2.753 |
| `smollm2-360m` | 6158 | 93.25 | 66.04 | 3.624 | 1.750 |

The 8B's GPU budget was not consumed; all CPU models ran one at a time with
`-ngl 0`, 12 threads and 4 slots.  Rationale cells are 5–10× slower than strict
cells, which is why their pair counts are reduced in the frozen plan.

## 3. The 8B arm: blocked by production contention

The shared Llama-3.1-8B server on `:8082` was held by the production gateway
(PID 44492) and a `tools/mmlu_subset_eval.py --n 40` process (PID 28156) throughout
the run window.  A 16-token probe with a 10 s timeout was sent every 10 min and
before any 8B slice; the slice was to run only if a probe returned in < 3 s.  No
production process was restarted, paused or killed.  Measured probe outcomes:

| ts | status | latency s | response/error |
|---|---|---:|---|
| 2026-12-09T22:28:28+0800 | timeout | 10.012 | HTTPConnectionPool(host='127.0.0.1', port= |
| 2026-12-09T22:38:38+0800 | timeout | 10.015 | HTTPConnectionPool(host='127.0.0.1', port= |
| 2026-12-09T22:48:48+0800 | timeout | 10.007 | HTTPConnectionPool(host='127.0.0.1', port= |
| 2026-12-09T22:58:58+0800 | timeout | 10.018 | HTTPConnectionPool(host='127.0.0.1', port= |
| 2026-12-09T23:09:08+0800 | timeout | 10.03 | HTTPConnectionPool(host='127.0.0.1', port= |
| 2026-12-09T23:19:18+0800 | timeout | 10.01 | HTTPConnectionPool(host='127.0.0.1', port= |
| 2026-12-09T23:29:28+0800 | timeout | 10.005 | HTTPConnectionPool(host='127.0.0.1', port= |
| 2026-12-09T23:39:38+0800 | timeout | 10.009 | HTTPConnectionPool(host='127.0.0.1', port= |
| 2026-12-09T23:49:48+0800 | timeout | 10.004 | HTTPConnectionPool(host='127.0.0.1', port= |
| 2026-12-09T23:59:58+0800 | timeout | 10.017 | HTTPConnectionPool(host='127.0.0.1', port= |
| 2026-12-10T00:10:09+0800 | timeout | 10.011 | HTTPConnectionPool(host='127.0.0.1', port= |
| 2026-12-10T00:20:19+0800 | timeout | 10.016 | HTTPConnectionPool(host='127.0.0.1', port= |
| 2026-12-10T00:30:29+0800 | timeout | 10.009 | HTTPConnectionPool(host='127.0.0.1', port= |
| 2026-12-10T00:40:39+0800 | timeout | 10.007 | HTTPConnectionPool(host='127.0.0.1', port= |
| 2026-12-10T00:50:49+0800 | timeout | 10.015 | HTTPConnectionPool(host='127.0.0.1', port= |
| 2026-12-10T01:00:59+0800 | timeout | 10.004 | HTTPConnectionPool(host='127.0.0.1', port= |
| 2026-12-10T01:11:09+0800 | timeout | 10.004 | HTTPConnectionPool(host='127.0.0.1', port= |
| 2026-12-10T01:21:19+0800 | timeout | 10.009 | HTTPConnectionPool(host='127.0.0.1', port= |
| 2026-12-10T01:31:29+0800 | timeout | 10.008 | HTTPConnectionPool(host='127.0.0.1', port= |
| 2026-12-10T01:41:39+0800 | timeout | 10.015 | HTTPConnectionPool(host='127.0.0.1', port= |
| 2026-12-10T01:51:49+0800 | timeout | 10.01 | HTTPConnectionPool(host='127.0.0.1', port= |
| 2026-12-10T02:01:59+0800 | timeout | 10.006 | HTTPConnectionPool(host='127.0.0.1', port= |
| 2026-12-10T02:12:09+0800 | timeout | 10.008 | HTTPConnectionPool(host='127.0.0.1', port= |
| 2026-12-10T02:22:19+0800 | timeout | 10.013 | HTTPConnectionPool(host='127.0.0.1', port= |
| 2026-12-10T02:32:29+0800 | timeout | 10.006 | HTTPConnectionPool(host='127.0.0.1', port= |
| 2026-12-10T02:42:39+0800 | timeout | 10.007 | HTTPConnectionPool(host='127.0.0.1', port= |
| 2026-12-10T02:52:49+0800 | timeout | 10.01 | HTTPConnectionPool(host='127.0.0.1', port= |
| 2026-12-10T03:02:59+0800 | timeout | 10.008 | HTTPConnectionPool(host='127.0.0.1', port= |
| 2026-12-10T03:13:09+0800 | timeout | 10.004 | HTTPConnectionPool(host='127.0.0.1', port= |
| 2026-12-10T03:23:19+0800 | timeout | 10.005 | HTTPConnectionPool(host='127.0.0.1', port= |
| 2026-12-10T03:33:29+0800 | timeout | 10.007 | HTTPConnectionPool(host='127.0.0.1', port= |
| 2026-12-10T03:43:39+0800 | timeout | 10.004 | HTTPConnectionPool(host='127.0.0.1', port= |
| 2026-12-10T03:53:49+0800 | timeout | 10.017 | HTTPConnectionPool(host='127.0.0.1', port= |
| 2026-12-10T04:03:59+0800 | timeout | 10.006 | HTTPConnectionPool(host='127.0.0.1', port= |

**Achieved 8B calls:** 0.  This is reported as **blocked by production contention**, not as an
instrument failure; the CPU panel is the substantive study.

## 4. Variance decomposition

Outcomes: `correct` (binary, 1 if the judge picks the real survivor; a numeric
score of exactly 50 is a tie and is scored 0.5, not 0), `margin` =
(score−50)/50 oriented to the survivor, and `numeric_score` (0–100, numeric cells
only).  OLS with categorical factors; **partial R² is the Type-III Wald block
statistic `SS_eff/(SS_eff+SS_res)`**, with a 95 % pair-cluster percentile bootstrap
(300 draws).  `p` is the two-sided bootstrap sign probability.  Unequal cell N is
handled by OLS; the design is unbalanced by intent, so partial R² is a description
of this observed design, not a population variance share.

### accuracy (N=23,790, R²=0.0096)

| factor | df | partial R² | 95 % CI | p |
|---|---:|---:|---|---:|
| model | 2 | 0.0000 | [0.0000, 0.0003] | 0.0000 |
| temperature | 4 | 0.0001 | [0.0000, 0.0004] | 0.0000 |
| prompt | 3 | 0.0000 | [0.0000, 0.0003] | 0.0000 |
| format | 1 | 0.0000 | [0.0000, 0.0003] | 0.0000 |
| position (order) | 1 | 0.0088 | [0.0049, 0.0140] | 0.0000 |
| decile | 9 | 0.0003 | [0.0002, 0.0009] | 0.0000 |
| board | 1 | 0.0000 | [0.0000, 0.0000] | 0.0067 |
| category | 22 | 0.0004 | [0.0004, 0.0012] | 0.0000 |

### judge margin (N=23,790, R²=0.0139)

| factor | df | partial R² | 95 % CI | p |
|---|---:|---:|---|---:|
| model | 2 | 0.0000 | [0.0000, 0.0003] | 0.0000 |
| temperature | 4 | 0.0001 | [0.0000, 0.0004] | 0.0000 |
| prompt | 3 | 0.0000 | [0.0000, 0.0003] | 0.0000 |
| format | 1 | 0.0001 | [0.0000, 0.0003] | 0.0000 |
| position (order) | 1 | 0.0131 | [0.0080, 0.0195] | 0.0000 |
| decile | 9 | 0.0004 | [0.0002, 0.0009] | 0.0000 |
| board | 1 | 0.0000 | [0.0000, 0.0000] | 0.0000 |
| category | 22 | 0.0003 | [0.0004, 0.0012] | 0.0000 |

### numeric score (0–100) (N=4,321, R²=0.0109)

| factor | df | partial R² | 95 % CI | p |
|---|---:|---:|---|---:|
| model | 2 | 0.0009 | [0.0001, 0.0027] | 0.0000 |
| temperature | 4 | 0.0005 | [0.0001, 0.0029] | 0.0000 |
| prompt | 2 | 0.0001 | [0.0000, 0.0002] | 0.0000 |
| position (order) | 1 | 0.0023 | [0.0001, 0.0073] | 0.0000 |
| decile | 9 | 0.0018 | [0.0012, 0.0062] | 0.0000 |
| board | 1 | 0.0000 | [0.0000, 0.0000] | 0.0000 |
| category | 22 | 0.0058 | [0.0057, 0.0143] | 0.0000 |

**Reading the pooled main effects.** The pooled `order` main effect is small
when the models have opposite position priors, because the effect cancels in the
average.  §4.10 reports the model×position interaction and the within-model
decomposition, which is the correct place to read position bias in this design.

### 4.1 Core-only model comparison (strict/rationale, letter)

The same cells for every model that has them, so the model contrast is not
confounded by the prompt/format incidence:

| model | calls | pairs | accuracy | 95 % CI |
|---|---:|---:|---:|---|
| `qwen25-0.5b` | 6934 | 498 | 0.497 | [0.489, 0.504] |
| `qwen25-1.5b` | 3196 | 276 | 0.486 | [0.470, 0.502] |
| `smollm2-360m` | 2847 | 289 | 0.506 | [0.496, 0.517] |

### 4.2 Per-model accuracy (pair bootstrap)

| model | calls | pairs | accuracy | 95 % CI | margin | first-slot rate |
|---|---:|---:|---:|---|---:|---:|
| `qwen25-0.5b` | 12356 | 646 | 0.495 | [0.489, 0.502] | -0.005 | 0.292 |
| `qwen25-1.5b` | 5446 | 366 | 0.496 | [0.484, 0.507] | -0.005 | 0.307 |
| `smollm2-360m` | 5988 | 448 | 0.504 | [0.496, 0.512] | 0.003 | 0.875 |

### 4.3 Accuracy by rank decile (pooled over the design)

| decile | `qwen25-0.5b` | `qwen25-1.5b` | `smollm2-360m` |
|---:|---|---|---|
| 1 | 0.492 (n=115) | 0.506 (n=50) | 0.508 (n=140) |
| 2 | 0.502 (n=102) | 0.487 (n=48) | 0.499 (n=124) |
| 3 | 0.496 (n=92) | 0.528 (n=47) | 0.503 (n=77) |
| 4 | 0.481 (n=79) | 0.479 (n=44) | 0.502 (n=22) |
| 5 | 0.484 (n=67) | 0.478 (n=43) | 0.504 (n=20) |
| 6 | 0.513 (n=54) | 0.530 (n=41) | 0.493 (n=18) |
| 7 | 0.520 (n=45) | 0.479 (n=40) | 0.495 (n=15) |
| 8 | 0.505 (n=38) | 0.481 (n=33) | 0.522 (n=12) |
| 9 | 0.500 (n=32) | 0.519 (n=11) | 0.501 (n=11) |
| 10 | 0.449 (n=22) | 0.444 (n=9) | 0.515 (n=9) |

### 4.4 Accuracy by board

| model | board | pairs | accuracy | 95 % CI |
|---|---|---:|---:|---|
| qwen25-0.5b | bili | 171 | 0.498 | [0.487, 0.510] |
| qwen25-1.5b | bili | 150 | 0.493 | [0.476, 0.511] |
| smollm2-360m | bili | 200 | 0.497 | [0.482, 0.510] |
| qwen25-0.5b | weibo | 475 | 0.494 | [0.488, 0.501] |
| qwen25-1.5b | weibo | 216 | 0.498 | [0.481, 0.513] |
| smollm2-360m | weibo | 248 | 0.509 | [0.499, 0.519] |

### 4.5 Accuracy by category

| model | category | pairs | accuracy | 95 % CI |
|---|---|---:|---:|---|
| qwen25-0.5b | None | 11 | 0.470 | [0.442, 0.498] |
| qwen25-0.5b | 6 | 15 | 0.476 | [0.433, 0.520] |
| qwen25-0.5b | 民生新闻 | 45 | 0.480 | [0.454, 0.509] |
| qwen25-0.5b | 综艺 | 43 | 0.481 | [0.458, 0.507] |
| qwen25-0.5b | 国际时政 | 36 | 0.483 | [0.458, 0.512] |
| qwen25-0.5b | 国内时政 | 38 | 0.483 | [0.456, 0.510] |
| qwen25-0.5b | 电影 | 38 | 0.488 | [0.450, 0.519] |
| qwen25-0.5b | 7 | 17 | 0.490 | [0.457, 0.526] |
| qwen25-0.5b | 体育 | 42 | 0.490 | [0.468, 0.512] |
| qwen25-0.5b | 4 | 17 | 0.494 | [0.457, 0.533] |
| qwen25-0.5b | 幽默 | 22 | 0.497 | [0.466, 0.526] |
| qwen25-0.5b | other | 41 | 0.499 | [0.476, 0.524] |
| qwen25-0.5b | 社会新闻 | 28 | 0.500 | [0.476, 0.524] |
| qwen25-0.5b | 11 | 25 | 0.501 | [0.465, 0.534] |
| qwen25-0.5b | 1 | 16 | 0.503 | [0.464, 0.535] |
| qwen25-0.5b | 艺人 | 42 | 0.504 | [0.475, 0.533] |
| qwen25-0.5b | 9 | 23 | 0.505 | [0.477, 0.532] |
| qwen25-0.5b | 剧集 | 40 | 0.506 | [0.482, 0.531] |
| qwen25-0.5b | 情感 | 35 | 0.507 | [0.479, 0.532] |
| qwen25-0.5b | 8 | 15 | 0.507 | [0.468, 0.540] |
| qwen25-0.5b | 12 | 17 | 0.508 | [0.476, 0.538] |
| qwen25-0.5b | 5 | 15 | 0.520 | [0.477, 0.561] |
| qwen25-0.5b | 演出 | 25 | 0.521 | [0.498, 0.545] |
| qwen25-1.5b | 剧集 | 17 | 0.450 | [0.405, 0.502] |
| qwen25-1.5b | 国际时政 | 13 | 0.460 | [0.367, 0.540] |
| qwen25-1.5b | other | 27 | 0.462 | [0.413, 0.509] |
| qwen25-1.5b | 12 | 15 | 0.464 | [0.421, 0.506] |
| qwen25-1.5b | 7 | 17 | 0.472 | [0.406, 0.527] |
| qwen25-1.5b | 8 | 14 | 0.485 | [0.438, 0.533] |
| qwen25-1.5b | 1 | 11 | 0.491 | [0.399, 0.567] |
| qwen25-1.5b | 9 | 22 | 0.491 | [0.455, 0.529] |
| qwen25-1.5b | 演出 | 11 | 0.493 | [0.439, 0.545] |
| qwen25-1.5b | 民生新闻 | 21 | 0.496 | [0.437, 0.551] |
| qwen25-1.5b | 5 | 12 | 0.497 | [0.454, 0.539] |
| qwen25-1.5b | None | 10 | 0.497 | [0.455, 0.544] |
| qwen25-1.5b | 国内时政 | 18 | 0.498 | [0.453, 0.548] |
| qwen25-1.5b | 情感 | 17 | 0.503 | [0.447, 0.564] |
| qwen25-1.5b | 6 | 14 | 0.504 | [0.466, 0.550] |
| qwen25-1.5b | 艺人 | 18 | 0.505 | [0.432, 0.562] |
| qwen25-1.5b | 幽默 | 9 | 0.506 | [0.456, 0.556] |
| qwen25-1.5b | 11 | 22 | 0.510 | [0.453, 0.571] |
| qwen25-1.5b | 4 | 13 | 0.522 | [0.467, 0.564] |
| qwen25-1.5b | 电影 | 18 | 0.524 | [0.466, 0.586] |
| qwen25-1.5b | 综艺 | 21 | 0.527 | [0.495, 0.560] |
| qwen25-1.5b | 社会新闻 | 7 | 0.536 | [0.457, 0.636] |
| qwen25-1.5b | 体育 | 19 | 0.537 | [0.488, 0.586] |
| smollm2-360m | 电影 | 14 | 0.462 | [0.426, 0.507] |
| smollm2-360m | 9 | 24 | 0.470 | [0.440, 0.499] |
| smollm2-360m | None | 15 | 0.474 | [0.428, 0.519] |
| smollm2-360m | 幽默 | 12 | 0.479 | [0.425, 0.529] |
| smollm2-360m | 5 | 17 | 0.483 | [0.409, 0.538] |
| smollm2-360m | 4 | 18 | 0.487 | [0.451, 0.528] |
| smollm2-360m | 情感 | 23 | 0.492 | [0.461, 0.522] |
| smollm2-360m | other | 16 | 0.494 | [0.463, 0.522] |
| smollm2-360m | 1 | 20 | 0.497 | [0.449, 0.549] |
| smollm2-360m | 6 | 22 | 0.497 | [0.462, 0.535] |
| smollm2-360m | 11 | 26 | 0.498 | [0.464, 0.531] |
| smollm2-360m | 12 | 21 | 0.509 | [0.484, 0.533] |
| smollm2-360m | 体育 | 24 | 0.509 | [0.473, 0.542] |
| smollm2-360m | 民生新闻 | 28 | 0.510 | [0.490, 0.530] |
| smollm2-360m | 演出 | 11 | 0.510 | [0.473, 0.547] |
| smollm2-360m | 国内时政 | 26 | 0.510 | [0.484, 0.539] |
| smollm2-360m | 综艺 | 17 | 0.515 | [0.470, 0.568] |
| smollm2-360m | 国际时政 | 21 | 0.518 | [0.467, 0.566] |
| smollm2-360m | 7 | 21 | 0.525 | [0.482, 0.565] |
| smollm2-360m | 剧集 | 22 | 0.527 | [0.496, 0.561] |
| smollm2-360m | 8 | 16 | 0.533 | [0.467, 0.595] |
| smollm2-360m | 社会新闻 | 15 | 0.534 | [0.504, 0.564] |
| smollm2-360m | 艺人 | 19 | 0.537 | [0.514, 0.564] |

### 4.6 Parse diagnostics

Calls whose answer could not be parsed are excluded from accuracy but counted in
achieved N; the rate is itself a format/model finding.

| model | format | calls | valid | parse errors | parse error rate |
|---|---|---:|---:|---:|---:|
| qwen25-0.5b | letter | 9414 | 9404 | 10 | 0.001 |
| qwen25-0.5b | numeric | 2970 | 2952 | 18 | 0.006 |
| qwen25-1.5b | letter | 4104 | 4096 | 8 | 0.002 |
| qwen25-1.5b | numeric | 1350 | 1350 | 0 | 0.000 |
| smollm2-360m | letter | 6094 | 5969 | 125 | 0.021 |
| smollm2-360m | numeric | 64 | 19 | 45 | 0.703 |

### 4.7 Accuracy by temperature

| model | temperature | pairs | accuracy | 95 % CI |
|---|---|---:|---:|---|
| qwen25-0.5b | 0.0 | 646 | 0.503 | [0.497, 0.509] |
| qwen25-1.5b | 0.0 | 366 | 0.495 | [0.482, 0.508] |
| smollm2-360m | 0.0 | 448 | 0.499 | [0.496, 0.501] |
| qwen25-0.5b | 0.3 | 646 | 0.502 | [0.492, 0.511] |
| qwen25-1.5b | 0.3 | 366 | 0.501 | [0.482, 0.520] |
| smollm2-360m | 0.3 | 448 | 0.502 | [0.497, 0.508] |
| qwen25-0.5b | 0.7 | 646 | 0.489 | [0.474, 0.506] |
| qwen25-1.5b | 0.7 | 366 | 0.492 | [0.468, 0.515] |
| smollm2-360m | 0.7 | 448 | 0.493 | [0.475, 0.513] |
| qwen25-0.5b | 1.0 | 646 | 0.498 | [0.482, 0.515] |
| qwen25-1.5b | 1.0 | 366 | 0.506 | [0.478, 0.532] |
| smollm2-360m | 1.0 | 448 | 0.504 | [0.478, 0.526] |
| qwen25-0.5b | 1.3 | 645 | 0.486 | [0.467, 0.505] |
| qwen25-1.5b | 1.3 | 365 | 0.488 | [0.460, 0.515] |
| smollm2-360m | 1.3 | 446 | 0.525 | [0.500, 0.557] |

### 4.8 Accuracy by prompt

| model | prompt | pairs | accuracy | 95 % CI |
|---|---|---:|---:|---|
| qwen25-0.5b | fewshot4 | 99 | 0.486 | [0.463, 0.507] |
| smollm2-360m | fewshot4 | 159 | 0.507 | [0.492, 0.523] |
| qwen25-0.5b | rationale | 198 | 0.505 | [0.485, 0.525] |
| qwen25-1.5b | rationale | 46 | 0.477 | [0.438, 0.515] |
| smollm2-360m | rationale | 4 | 0.302 | [0.094, 0.438] |
| qwen25-0.5b | short | 148 | 0.495 | [0.478, 0.511] |
| qwen25-1.5b | short | 90 | 0.507 | [0.494, 0.520] |
| smollm2-360m | short | 158 | 0.491 | [0.473, 0.508] |
| qwen25-0.5b | strict | 497 | 0.496 | [0.488, 0.504] |
| qwen25-1.5b | strict | 275 | 0.495 | [0.481, 0.511] |
| smollm2-360m | strict | 289 | 0.507 | [0.496, 0.517] |

### 4.9 Accuracy by format

| model | format | pairs | accuracy | 95 % CI |
|---|---|---:|---:|---|
| qwen25-0.5b | letter | 646 | 0.496 | [0.490, 0.503] |
| qwen25-1.5b | letter | 366 | 0.491 | [0.479, 0.504] |
| smollm2-360m | letter | 448 | 0.504 | [0.496, 0.512] |
| qwen25-0.5b | numeric | 297 | 0.497 | [0.483, 0.514] |
| qwen25-1.5b | numeric | 135 | 0.516 | [0.494, 0.538] |
| smollm2-360m | numeric | 5 | 0.327 | [0.163, 0.467] |

### 4.10 Interactions and within-model variance decomposition

A pooled main-effects model can hide offsetting model-specific biases.  The
interaction blocks below are added to the eight main effects; a large
`model×position` block means the position bias direction differs by model.

| interaction | df | partial R² | 95 % CI |
|---|---:|---:|---|
| model×order | 5 | 0.2469 | [0.2316, 0.2637] |
| model×prompt | 10 | 0.0002 | [0.0001, 0.0009] |
| prompt×format | 6 | 0.0002 | [0.0000, 0.0006] |

| model | N | R² | position partial R² | largest other factor | its partial R² |
|---|---:|---:|---:|---|---:|
| `qwen25-0.5b` | 12356 | 0.1546 | 0.1532 | category | 0.0009 |
| `qwen25-1.5b` | 5446 | 0.1353 | 0.1307 | rank_dec | 0.0024 |
| `smollm2-360m` | 5988 | 0.5643 | 0.5632 | category | 0.0034 |

## 5. Position and length bias: sign stability

With both orders, `p_AB` is the first-slot preference in AB and `p_BA` in BA.
`sum2=(p_AB+p_BA)/2` identifies first-slot bias; `diff2=(p_AB−p_BA)/2` identifies
survivor preference plus length bias, and the slope of `diff2` on the survivor-minus-
non-survivor title length (`dlen`) is the **length beta**.  A judge with a position
bias has `sum2 ≠ 0`; a judge that prefers longer titles has `beta_len > 0`.  Both
are estimated per design cell and the sign is tracked across model/temperature/
prompt/format.

| slice | pairs | adj. margin | 95 % CI | length beta | 95 % CI | position bias | 95 % CI |
|---|---:|---:|---|---:|---|---:|---|
| overall | 712 | -0.011 | [-0.032, 0.012] | -0.002 | [-0.004, -0.000] | -0.113 | [-0.138, -0.089] |
| model=qwen25-0.5b | 645 | -0.000 | [-0.032, 0.033] | -0.000 | [-0.003, 0.002] | -0.397 | [-0.423, -0.370] |
| model=qwen25-1.5b | 365 | -0.064 | [-0.129, -0.006] | -0.004 | [-0.008, 0.000] | -0.405 | [-0.439, -0.370] |
| model=smollm2-360m | 448 | 0.018 | [-0.026, 0.059] | -0.004 | [-0.008, -0.001] | 0.756 | [0.738, 0.774] |
| format=letter | 712 | -0.008 | [-0.033, 0.017] | -0.001 | [-0.003, 0.001] | -0.130 | [-0.160, -0.102] |
| format=numeric | 297 | -0.020 | [-0.075, 0.045] | -0.006 | [-0.010, -0.001] | -0.037 | [-0.066, -0.007] |

### 5.1 Sign stability of the length beta and position bias

| by | level | cells | acc mean | beta mean | 95 % CI | share beta>0 | sig + | sig − | pos mean | share pos>0 |
|---|---|---:|---:|---:|---|---:|---:|---:|---:|---:|
| model | qwen25-0.5b | 25 | 0.496 | 0.002 | [-0.003, 0.007] | 0.480 | 1 | 2 | -0.259 | 0.200 |
| model | qwen25-1.5b | 20 | 0.497 | -0.004 | [-0.009, 0.002] | 0.250 | 0 | 1 | -0.457 | 0.250 |
| model | smollm2-360m | 15 | 0.502 | -0.005 | [-0.010, -0.000] | 0.200 | 0 | 1 | 0.739 | 1.000 |
| prompt | fewshot4 | 10 | 0.496 | 0.000 | [-0.008, 0.009] | 0.600 | 0 | 1 | 0.033 | 0.500 |
| prompt | rationale | 10 | 0.492 | -0.004 | [-0.016, 0.008] | 0.400 | 0 | 1 | -0.482 | 0.000 |
| prompt | short | 15 | 0.498 | 0.001 | [-0.005, 0.008] | 0.333 | 1 | 0 | 0.153 | 0.667 |
| prompt | strict | 25 | 0.501 | -0.004 | [-0.006, -0.001] | 0.200 | 0 | 2 | -0.094 | 0.400 |
| format | letter | 50 | 0.496 | -0.001 | [-0.004, 0.003] | 0.380 | 1 | 2 | -0.101 | 0.400 |
| format | numeric | 10 | 0.506 | -0.007 | [-0.011, -0.002] | 0.100 | 0 | 2 | 0.049 | 0.500 |
| temperature | 0.0 | 12 | 0.499 | -0.001 | [-0.005, 0.002] | 0.250 | 0 | 2 | -0.056 | 0.417 |
| temperature | 0.3 | 12 | 0.500 | -0.004 | [-0.009, 0.001] | 0.333 | 0 | 2 | -0.055 | 0.417 |
| temperature | 0.7 | 12 | 0.492 | -0.004 | [-0.011, 0.004] | 0.333 | 0 | 0 | -0.085 | 0.417 |
| temperature | 1.0 | 12 | 0.500 | -0.001 | [-0.011, 0.009] | 0.333 | 1 | 0 | -0.089 | 0.417 |
| temperature | 1.3 | 12 | 0.498 | 0.001 | [-0.007, 0.008] | 0.417 | 0 | 0 | -0.093 | 0.417 |

## 6. Per-cell table (achieved)

Each row is one model × temperature × prompt × format cell.  Accuracy CIs are
percentile bootstraps over pairs (1,000 draws); `topic cons.` is the share of pairs
where the same *topic* is chosen after the A/B swap; `first` is the first-slot rate.

### `qwen25-0.5b`

| T | prompt | format | calls | pairs | acc | lo | hi | first | topic cons. | length beta | pos bias |
|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 0.000 | fewshot4 | letter | 198 | 99 | 0.505 | 0.500 | 0.515 | 0.005 | 0.010 | 0.003 | -0.990 |
| 0.000 | rationale | letter | 395 | 198 | 0.503 | 0.462 | 0.543 | 0.477 | 0.365 | -0.008 | -0.046 |
| 0.000 | short | letter | 296 | 148 | 0.500 | 0.500 | 0.500 | 1.000 | 0.000 | 0.000 | 1.000 |
| 0.000 | strict | letter | 994 | 497 | 0.500 | 0.500 | 0.500 | 0.000 | 0.000 | 0.000 | -1.000 |
| 0.000 | strict | numeric | 594 | 297 | 0.517 | 0.494 | 0.541 | 0.271 | 0.172 | -0.012 | -0.444 |
| 0.300 | fewshot4 | letter | 198 | 99 | 0.490 | 0.470 | 0.510 | 0.020 | 0.040 | 0.001 | -0.960 |
| 0.300 | rationale | letter | 395 | 198 | 0.528 | 0.485 | 0.576 | 0.376 | 0.437 | -0.026 | -0.249 |
| 0.300 | short | letter | 296 | 148 | 0.486 | 0.466 | 0.503 | 0.973 | 0.054 | 0.006 | 0.946 |
| 0.300 | strict | letter | 994 | 497 | 0.499 | 0.496 | 0.502 | 0.003 | 0.006 | -0.000 | -0.994 |
| 0.300 | strict | numeric | 594 | 297 | 0.510 | 0.473 | 0.545 | 0.333 | 0.340 | -0.002 | -0.198 |
| 0.700 | fewshot4 | letter | 198 | 99 | 0.475 | 0.419 | 0.530 | 0.177 | 0.333 | 0.021 | -0.646 |
| 0.700 | rationale | letter | 393 | 198 | 0.485 | 0.437 | 0.535 | 0.310 | 0.446 | -0.008 | -0.379 |
| 0.700 | short | letter | 296 | 148 | 0.483 | 0.436 | 0.530 | 0.767 | 0.358 | 0.018 | 0.534 |
| 0.700 | strict | letter | 994 | 497 | 0.499 | 0.482 | 0.517 | 0.088 | 0.159 | 0.004 | -0.825 |
| 0.700 | strict | numeric | 592 | 297 | 0.479 | 0.445 | 0.513 | 0.366 | 0.322 | -0.011 | -0.108 |
| 1.000 | fewshot4 | letter | 198 | 99 | 0.465 | 0.404 | 0.520 | 0.308 | 0.374 | 0.019 | -0.384 |
| 1.000 | rationale | letter | 391 | 198 | 0.505 | 0.465 | 0.548 | 0.288 | 0.389 | 0.014 | -0.425 |
| 1.000 | short | letter | 296 | 148 | 0.507 | 0.453 | 0.557 | 0.723 | 0.419 | 0.031 | 0.446 |
| 1.000 | strict | letter | 994 | 497 | 0.497 | 0.477 | 0.517 | 0.136 | 0.215 | -0.001 | -0.728 |
| 1.000 | strict | numeric | 587 | 297 | 0.505 | 0.469 | 0.543 | 0.438 | 0.348 | -0.002 | -0.078 |
| 1.300 | fewshot4 | letter | 198 | 99 | 0.495 | 0.429 | 0.561 | 0.348 | 0.455 | 0.008 | -0.303 |
| 1.300 | rationale | letter | 390 | 197 | 0.508 | 0.462 | 0.553 | 0.319 | 0.420 | -0.015 | -0.363 |
| 1.300 | short | letter | 296 | 148 | 0.500 | 0.449 | 0.547 | 0.689 | 0.419 | -0.002 | 0.378 |
| 1.300 | strict | letter | 994 | 497 | 0.484 | 0.458 | 0.510 | 0.197 | 0.334 | 0.000 | -0.606 |
| 1.300 | strict | numeric | 585 | 297 | 0.467 | 0.431 | 0.503 | 0.439 | 0.375 | 0.006 | -0.059 |

### `qwen25-1.5b`

| T | prompt | format | calls | pairs | acc | lo | hi | first | topic cons. | length beta | pos bias |
|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 0.000 | rationale | letter | 89 | 46 | 0.457 | 0.391 | 0.511 | 0.058 | 0.116 | 0.011 | -0.884 |
| 0.000 | short | letter | 180 | 90 | 0.500 | 0.500 | 0.500 | 0.000 | 0.000 | 0.000 | -1.000 |
| 0.000 | strict | letter | 550 | 275 | 0.491 | 0.473 | 0.511 | 0.064 | 0.105 | 0.000 | -0.873 |
| 0.000 | strict | numeric | 270 | 135 | 0.524 | 0.500 | 0.550 | 0.922 | 0.074 | -0.003 | 0.588 |
| 0.300 | rationale | letter | 89 | 46 | 0.478 | 0.413 | 0.543 | 0.081 | 0.163 | 0.003 | -0.837 |
| 0.300 | short | letter | 180 | 90 | 0.500 | 0.500 | 0.500 | 0.000 | 0.000 | 0.000 | -1.000 |
| 0.300 | strict | letter | 550 | 275 | 0.507 | 0.478 | 0.538 | 0.149 | 0.255 | -0.002 | -0.702 |
| 0.300 | strict | numeric | 270 | 135 | 0.496 | 0.465 | 0.531 | 0.781 | 0.111 | -0.015 | 0.439 |
| 0.700 | rationale | letter | 89 | 46 | 0.467 | 0.391 | 0.554 | 0.186 | 0.233 | -0.010 | -0.628 |
| 0.700 | short | letter | 180 | 90 | 0.500 | 0.472 | 0.522 | 0.033 | 0.067 | -0.008 | -0.933 |
| 0.700 | strict | letter | 550 | 275 | 0.485 | 0.451 | 0.518 | 0.273 | 0.356 | -0.013 | -0.455 |
| 0.700 | strict | numeric | 270 | 135 | 0.515 | 0.465 | 0.567 | 0.607 | 0.296 | -0.001 | 0.180 |
| 1.000 | rationale | letter | 89 | 45 | 0.489 | 0.389 | 0.578 | 0.227 | 0.409 | -0.034 | -0.545 |
| 1.000 | short | letter | 180 | 90 | 0.539 | 0.483 | 0.589 | 0.128 | 0.256 | 0.007 | -0.744 |
| 1.000 | strict | letter | 550 | 275 | 0.491 | 0.449 | 0.525 | 0.315 | 0.418 | -0.000 | -0.371 |
| 1.000 | strict | numeric | 270 | 135 | 0.513 | 0.463 | 0.565 | 0.570 | 0.333 | -0.012 | 0.115 |
| 1.300 | rationale | letter | 90 | 45 | 0.500 | 0.411 | 0.578 | 0.267 | 0.356 | 0.033 | -0.467 |
| 1.300 | short | letter | 180 | 90 | 0.494 | 0.450 | 0.539 | 0.106 | 0.189 | -0.007 | -0.789 |
| 1.300 | strict | letter | 550 | 275 | 0.465 | 0.429 | 0.505 | 0.355 | 0.440 | -0.010 | -0.291 |
| 1.300 | strict | numeric | 270 | 135 | 0.530 | 0.476 | 0.583 | 0.507 | 0.326 | -0.011 | 0.058 |

### `smollm2-360m`

| T | prompt | format | calls | pairs | acc | lo | hi | first | topic cons. | length beta | pos bias |
|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 0.000 | fewshot4 | letter | 318 | 159 | 0.500 | 0.491 | 0.509 | 0.994 | 0.013 | -0.005 | 0.987 |
| 0.000 | rationale | letter | 4 | 2 | 0.500 | 0.500 | 0.500 | 0.000 | 0.000 | — | -1.000 |
| 0.000 | rationale | numeric | 2 | 1 | 0.500 | 0.500 | 0.500 | 0.000 | 0.000 | — | -0.700 |
| 0.000 | short | letter | 316 | 158 | 0.497 | 0.491 | 0.500 | 0.997 | 0.006 | -0.002 | 0.994 |
| 0.000 | strict | letter | 578 | 289 | 0.500 | 0.500 | 0.500 | 1.000 | 0.000 | 0.000 | 1.000 |
| 0.000 | strict | numeric | 1 | 1 | 0.000 | 0.000 | 0.000 | — | — | — | — |
| 0.300 | fewshot4 | letter | 317 | 159 | 0.506 | 0.491 | 0.522 | 0.984 | 0.032 | 0.000 | 0.968 |
| 0.300 | rationale | letter | 3 | 3 | 0.667 | 0.000 | 1.000 | — | — | — | — |
| 0.300 | rationale | numeric | 2 | 1 | 0.500 | 0.500 | 0.500 | 0.000 | 0.000 | — | -0.700 |
| 0.300 | short | letter | 316 | 158 | 0.497 | 0.475 | 0.519 | 0.965 | 0.070 | -0.010 | 0.930 |
| 0.300 | strict | letter | 578 | 289 | 0.502 | 0.500 | 0.505 | 0.998 | 0.003 | -0.000 | 0.997 |
| 0.300 | strict | numeric | 1 | 1 | 0.000 | 0.000 | 0.000 | — | — | — | — |
| 0.700 | fewshot4 | letter | 313 | 159 | 0.522 | 0.478 | 0.569 | 0.844 | 0.299 | -0.018 | 0.688 |
| 0.700 | rationale | letter | 4 | 3 | 0.167 | 0.000 | 0.500 | 1.000 | 0.000 | — | 1.000 |
| 0.700 | short | letter | 314 | 158 | 0.509 | 0.468 | 0.551 | 0.849 | 0.263 | -0.020 | 0.699 |
| 0.700 | strict | letter | 573 | 289 | 0.483 | 0.460 | 0.505 | 0.928 | 0.137 | 0.003 | 0.856 |
| 0.700 | strict | numeric | 3 | 2 | 0.875 | 0.750 | 1.000 | 0.000 | 0.000 | — | -0.440 |
| 1.000 | fewshot4 | letter | 306 | 159 | 0.503 | 0.453 | 0.557 | 0.772 | 0.361 | -0.022 | 0.544 |
| 1.000 | rationale | letter | 5 | 3 | 0.167 | 0.000 | 0.500 | 0.750 | 0.500 | — | 0.500 |
| 1.000 | rationale | numeric | 1 | 1 | 1.000 | 1.000 | 1.000 | — | — | — | — |
| 1.000 | short | letter | 315 | 158 | 0.468 | 0.415 | 0.516 | 0.729 | 0.427 | -0.006 | 0.459 |
| 1.000 | strict | letter | 563 | 289 | 0.514 | 0.481 | 0.547 | 0.819 | 0.310 | -0.002 | 0.639 |
| 1.000 | strict | numeric | 5 | 3 | 0.167 | 0.000 | 0.500 | 0.250 | 0.500 | — | -0.445 |
| 1.300 | fewshot4 | letter | 300 | 156 | 0.497 | 0.442 | 0.545 | 0.712 | 0.382 | -0.003 | 0.424 |
| 1.300 | rationale | letter | 7 | 4 | 0.250 | 0.000 | 0.500 | 0.500 | 0.333 | — | 0.000 |
| 1.300 | rationale | numeric | 1 | 1 | 0.000 | 0.000 | 0.000 | — | — | — | — |
| 1.300 | short | letter | 307 | 158 | 0.487 | 0.434 | 0.541 | 0.688 | 0.423 | 0.015 | 0.376 |
| 1.300 | short | numeric | 1 | 1 | 0.000 | 0.000 | 0.000 | — | — | — | — |
| 1.300 | strict | letter | 532 | 288 | 0.543 | 0.500 | 0.582 | 0.760 | 0.398 | -0.006 | 0.520 |
| 1.300 | strict | numeric | 2 | 2 | 0.500 | 0.000 | 1.000 | — | — | — | — |

## 7. Verdict: which conclusions are robust to model / parameter choices

### 7.1 Robust

The following statements hold across every CPU model and every temperature, prompt
and format the design measured (the rows below are generated from the frozen
results; the support column states the exact statistic):

| claim | support |
|---|---|
| CPU judges are near chance overall | overall accuracy 0.498 [0.492, 0.505]; every model CI contains 0.5: True; largest measured cell accuracy 0.543 |
| Position is the dominant design term, but its direction is model-specific | pooled main-effect order R² 0.009; model×position interaction 0.247 [0.232, 0.264]; within-model position partial R² qwen25-0.5b 0.153, qwen25-1.5b 0.131, smollm2-360m 0.563 |
| The largest non-position pooled main effect is `category` | partial R² 0.000 [0.000, 0.001]; every non-position main effect is ≤ 0.0004, so the pooled main-effect model explains < 1 % of accuracy variance |
| Position bias | -0.113 [-0.138, -0.089]; sign stable across cells: False (share positive 0.417, 60 cells with ≥20 pairs) |
| Length beta | -0.002 [-0.004, -0.000]; sign stable across cells: False (share positive 0.333, 60 cells with ≥20 pairs) |

### 7.2 Parameter-dependent

Statements whose sign or magnitude changes across the factor grid (cells with
≥20 pairs; the per-level table is in §5.1):

| claim | support |
|---|---|
| position bias by model | mean position bias ranges -0.457–0.739 (sign flips) |
| position bias by prompt | mean position bias ranges -0.482–0.153 (sign flips) |
| position bias by format | mean position bias ranges -0.101–0.049 (sign flips) |

### 7.3 Interpretation

**Robust.** (i) Every measured CPU model is statistically indistinguishable from chance on real 6 h survival: overall accuracy 0.498 [0.492, 0.505], and the per-model CIs all contain 0.5 (True).  (ii) The *pooled* main-effect design R² is small (accuracy 0.010, margin 0.014), but that is not because the judges are stable: the **model×position interaction** is 0.247, and within-model position partial R² is qwen25-0.5b 0.153, qwen25-1.5b 0.131, smollm2-360m 0.563.  The pooled main effect is an average of opposite model-specific signs.
(iii) The pooled length beta is marginally different from 0 (-0.002 [-0.004, -0.000]) but **tiny**: the 0.5B and 1.5B CIs include 0; only SmolLM2 is negative (shorter) at -0.004 [-0.008, -0.001].  A uniform length bias is not supported.  (iv) After removing position and length, the pooled adjusted margin is -0.011 [-0.032, 0.012]: the 0.5B and SmolLM2 are null, but the 1.5B is slightly **negative** (-0.064 [-0.129, -0.006]), a weak anti-signal, not positive skill.

**Parameter-dependent.** The *direction* of the position effect is model-
specific.  Per-model position bias and length beta:

| model | position bias | 95 % CI | length beta | 95 % CI | adj. margin | 95 % CI |
|---|---:|---|---:|---|---:|---|
| qwen25-0.5b | -0.397 | [-0.423, -0.370] | -0.000 | [-0.003, 0.002] | -0.000 | [-0.032, 0.033] |
| qwen25-1.5b | -0.405 | [-0.439, -0.370] | -0.004 | [-0.008, 0.000] | -0.064 | [-0.129, -0.006] |
| smollm2-360m | 0.756 | [0.738, 0.774] | -0.004 | [-0.008, -0.001] | 0.018 | [-0.026, 0.059] |

The position effect is positive in 1 of 3 models and negative in the other 2: a model-specific prior.  
Temperature, prompt and format are individually small (partial R² ≤ 0.02).
The length beta is not uniform: it is ~0 for the 0.5B and negative (shorter)
for SmolLM2, so a single 'length bias' conclusion is not supported.  The
length prior that dominates some summarization judge studies is not a robust
effect here; the position prior is, but only in magnitude, not in direction.

### 7.4 What the study cannot conclude

* The 8B arm is **not measured** (blocked); all statements are about the three CPU
  judges.  A 0.5–1.5 B judge panel is not a proxy for an 8B judge.
* The model × prompt incidence is sparse by design; model × prompt interactions are
  partially confounded and are reported only as observed-cell contrasts.
* The Bilibili window is 2022-07..2024-02, not the Weibo windows; board contrasts
  also carry a period contrast.
* The outcome is 6 h board survival, not a continuous growth rate; the growth
  results are in `doc/v10.1/hourly_propagation_20261201.md` and
  `doc/v10.1/propagation_accelerated_20261209.md`.

## 8. Artifacts, reproducibility and checkpoints

All artifacts are under `phoenix/build/tmp/judge_fact_20261209/`:

| path | contents |
|---|---|
| `artifacts/pool.parquet` | frozen 2,200-pair pool |
| `artifacts/pool_stats.json`, `pool.sha256` | composition + sha256 |
| `artifacts/design.json`, `design_final.json` | original and amended design |
| `artifacts/examples.json` | frozen per-board few-shot-4 demonstrations |
| `raw/ledger_<model>.jsonl` | append-only call ledger, resumable by `call_id` |
| `checkpoints/` | summary + ledger sha256 every 200 completed calls |
| `results/` | analysis JSON/CSV/Markdown tables |
| `logs/8b_probes.jsonl` | every 8B probe with measured latency |
| `scripts/` | build_pool, freeze_design, jf_prompts, jf_run, jf_8b_probe, jf_analysis, make_doc |

Reproduction: `python scripts/build_pool.py` → `freeze_design.py` →
`jf_run.py --phase panel --model <model> --port <port>` → `jf_analysis.py` →
`make_doc.py`.  The runner is resumable: deleting nothing and re-running skips
completed `call_id`s; a model server is started/stopped by `start_cpu.ps1` /
`stop_cpu.ps1` and no production process is touched.

**Checkpoint integrity** (last checkpoint per model; every 200 calls):

| model | ledger sha256 | checkpoint | n |
|---|---|---|---:|
| `qwen25-0.5b` | `be7e1eb75966dd55…` | `ckpt_qwen25-0.5b_012384.json` | 12384 |
| `smollm2-360m` | `b56f4806a7a23deb…` | `ckpt_smollm2-360m_006158.json` | 6158 |
| `qwen25-1.5b` | `aa02484335dd3333…` | `ckpt_qwen25-1.5b_005454.json` | 5454 |

_Generated from the frozen results at 2026-12-10 04:15 (Asia/Shanghai)._
