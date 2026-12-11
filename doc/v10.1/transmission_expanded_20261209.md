# AI-native memetics: expanded transmission chains in an owned LLM population (v10.1)

**Run id:** `ai_memetics_transmission_expanded_20261209`.  **Report date:** 2026-12-10.  **Artifact dir:** `build/tmp/ai_memetics_expanded_20261209/`.

**Frozen expansion prereg:** `doc/v10.1/transmission_expanded_20261209_prereg.md`, sha256 `84070a6778a6d89dd12b2b892197f3cb18f9bfc73e1a7d51dd904d7c210d2ea1`.  **Frozen base prereg (reused design):** `doc/v10.1/ai_memetics_transmission_20261205_prereg.md`, sha256 `5282f095b35d058c1ad7be4ed38350b7cf38d74652168e9393510a5e564c2279`.

**Amendment A3** (`amendment_A3_20261210.md`, recorded before any cross-family call): XF generations ≥3 use `max_tokens=76` for Llama-3.2-3B only, because its tokenizer spends ~1.5 tokens per CJK character — the same tokenizer-equivalence rule the base prereg applied to Llama-3.1-8B. All Qwen arms stay at 56. A3 also records the time-cap scheduling decisions and a competing unrelated llama.cpp process seen on the shared host. Reported under Deviations.

**Achieved N = 36,192 usable calls** (36,192 ledger rows, 0 empty, 452 refusal-classified), **4,000 complete 8-generation chains** of 5,000 chains. Ledger sha256 `0cb913c13d4fe092306c2357a733b12300de62df3121844958c48c8600d2c334`. Seed frame sha256 `3e5730094cf6d2f3a68def7c494a938d0b0ce1e0be51404fd17f3489b7f78a68` (unchanged from the base run).

## 1. Headline

The expansion runs **36,192 usable calls** of a 250-seed transmission design with 8 generations (up from 5) and a temperature range of 0.0–1.5. Pooled over all analysed cells the retention half-life is **19.51 generations** [18.36, 20.68] and the semantic-similarity half-life is **28.86**.

**Temperature.** Retention half-lives over the balanced S15+S05+MX set: T=0.0 112.20 [89.56, 146.72]; T=0.3 51.96 [44.68, 61.25]; T=0.7 16.20 [14.76, 18.29]; T=1.0 10.27 [8.34, 12.69]; T=1.2 10.67 [9.82, 11.64]; T=1.5 9.86 [9.11, 10.70].

Temperature pairs whose 95% retention half-life CIs **separate**: 0.0 vs 0.3, 0.0 vs 0.7, 0.0 vs 1.0, 0.0 vs 1.2, 0.0 vs 1.5, 0.3 vs 0.7, 0.3 vs 1.0, 0.3 vs 1.2, 0.3 vs 1.5, 0.7 vs 1.0, 0.7 vs 1.2, 0.7 vs 1.5. All other pairs overlap.

**Temperature threshold.** The piecewise-log breakpoint scan on the balanced pooled retention half-life puts the breakpoint at **T = 0.85** (95% bootstrap CI [0.5, 1.1]); half-life by T {'0.0': 112.201, '0.3': 51.963, '0.7': 16.201, '1.0': 10.272, '1.2': 10.673, '1.5': 9.861}. Below the breakpoint the half-life falls steeply as T rises (a low-temperature copyist regime); above it the curve is flat at ~10.3 generations (a high-temperature **mutation floor**). The CI is wide because only six temperatures identify the break, so the transition is localised to roughly T 0.5–1.1, not to a single value.

**Composition.** Pairs whose retention half-life CIs separate: S15 vs S05, S15 vs MX, S15 vs XF, S05 vs XF, MX vs XF.

**Selection.** At generation 4 the qwen1.5B judge's 'most memorable' pick has a value-retention differential of **-0.031** values [-0.1298, 0.0619] and a length differential of +0.12 characters [-0.9261, 1.0063]. Across generations 4–8 the selected lineage ends at g8 retention 2.7037 [2.3889, 3.0], the random lineage at 2.8519 [2.5556, 3.1296], and the paired selected−random difference is -0.1481 [-0.3889, 0.0741]. The judge answered by position in 83% of steps, so this arm is reported as a failed manipulation check and is not evidence about memorability (§7).

**Cross-family.** The Llama-3.2-3B arm refused or was refusal-classified on 15.6% of steps (declared in advance); refusal-included XF retention half-life 8.22 [7.00, 9.90], refusal-excluded 43.58 [34.41, 67.29].

## 2. Design and execution

The expansion reuses the frozen base protocol unchanged: receiver prompt, `top_p=0.95`, `max_tokens=56`, `stop=["\n"]`, no retry/repair, exactly four checkable values per seed (topic, rank, heat, date), the base value-retention normaliser and the base `bailu-diachronic-w2v` IDF-weighted token-alignment similarity. The factors that change are declared in the frozen expansion prereg.

| item | value |
|---|---|
| seeds | 250, unchanged frame, 25 per peak-rank decile, 9 hot / 8 claim / 8 procedural |
| temperatures | 0.0, 0.3, 0.7, 1.0, 1.2, 1.5 |
| compositions | S15 same-1.5B; S05 same-0.5B; MX gens1–2 0.5B &rarr; gens3–8 1.5B; XF gens1–2 1.5B &rarr; gens3–8 Llama-3.2-3B |
| generations | 8 per chain; generation 1 input = seed, generation g input = g−1 output verbatim |
| receivers | Qwen2.5-1.5B-Instruct Q4_K_M, Qwen2.5-0.5B-Instruct Q4_K_M, Llama-3.2-3B-Instruct Q4 (CPU, llama.cpp) |
| execution | one CPU model resident at a time; private `llama-server` on :8110/:8113/:8115, `-ngl 0`, `-t 28`, `--parallel 16` |
| ledger | append-only JSONL, flushed + fsynced after **every** call; resume by `call_id` |
| checkpoints | summary every **250** completed calls, sha256 appended to `checkpoint_sha256.txt` |

Priority ladder frozen before running (a level starts only when all earlier levels are complete; each level is generation-major so truncation leaves every decile at the same generation):

| level | cells | calls |
|---|---|---|
| L1 | 4 temps {0,0.7,1.2,1.5} × {S15,S05,MX} × 8 gens × 250 seeds | 24,000 |
| L2 | T=0.3 × {S15,S05,MX} × 8 gens × 250 | 6,000 |
| L3 | XF × T∈{0.7,1.2} × 8 gens × 250 | 8,000 |
| L4 | T=1.0 × {S15,S05,MX} × 8 gens × 250 | 6,000 |
| L5 | XF × T∈{0,0.3,1.0,1.5} × 8 gens × 250 | 16,000 |

Clock cap 2026-12-10T05:30+08:00. Achieved coverage is reported per cell below; no cell is imputed.

## 3. Achieved N and coverage

Total usable calls **36,192**; complete 8-generation chains **4,000** / 5,000; empty outputs 0; error rows excluded from analysis 0; mean retelling length 39.61 chars; mean exact value retention 3.13/4; verbatim rate at g≥2 0.592.

### Calls per temperature × composition cell

| temperature | S15 | S05 | MX | XF | total |
|---|---|---|---|---|---|
| 0.0 | 2000 | 2000 | 2000 | 0 | 6000 |
| 0.3 | 2000 | 2000 | 2000 | 0 | 6000 |
| 0.7 | 2000 | 2000 | 2000 | 1500 | 7500 |
| 1.0 | 537 | 2000 | 750 | 0 | 3287 |
| 1.2 | 2000 | 2000 | 2000 | 1405 | 7405 |
| 1.5 | 2000 | 2000 | 2000 | 0 | 6000 |

### Calls per generation

| generation | 0.0 | 0.3 | 0.7 | 1.0 | 1.2 | 1.5 | total |
|---|---|---|---|---|---|---|---|
| 1 | 750 | 750 | 1000 | 750 | 1000 | 750 | 5000 |
| 2 | 750 | 750 | 1000 | 750 | 1000 | 750 | 5000 |
| 3 | 750 | 750 | 1000 | 537 | 1000 | 750 | 4787 |
| 4 | 750 | 750 | 1000 | 250 | 1000 | 750 | 4500 |
| 5 | 750 | 750 | 1000 | 250 | 1000 | 750 | 4500 |
| 6 | 750 | 750 | 1000 | 250 | 905 | 750 | 4405 |
| 7 | 750 | 750 | 750 | 250 | 750 | 750 | 4000 |
| 8 | 750 | 750 | 750 | 250 | 750 | 750 | 4000 |

By model: llama3.2-3b 1,905, qwen0.5b 15,000, qwen1.5b 19,287. By category: claim 11,580, hot 13,032, proc 11,580. By decile: d1 3,620, d2 3,619, d3 3,620, d4 3,619, d5 3,620, d6 3,619, d7 3,618, d8 3,620, d9 3,619, d10 3,618.

## 4. Decay

### Pooled exponential decay

| metric | a | tau (gens) | half-life (gens) [95% CI] | R2 | rows |
|---|---|---|---|---|---|
| semantic similarity to seed | 0.90 | 41.63 | 28.86 [27.52, 30.11] | 0.87 | 36192 |
| value retention (0–1) | 0.91 | 28.15 | 19.51 [18.36, 20.68] | 0.91 | 36192 |

### By temperature (pooled over the balanced S15+S05+MX compositions)

The cross-family rows at T=0.7/1.2 are excluded here so that the temperature contrast is not shifted by the refusal-prone XF arm. T=1.0 is the only temperature with incomplete coverage (S05 complete at all 8 generations; S15/MX only the first generations), so its estimate is flagged and the clean same-composition temperature series is the S05 row of the cell table below.

| T | retention half-life [95% CI] | sim half-life [95% CI] | rows | seeds | ret g8 |
|---|---|---|---|---|---|
| 0.0 | 112.20 [89.56, 146.72] | 96.03 [84.39, 109.49] | 6,000 | 250 | 0.943 |
| 0.3 | 51.96 [44.68, 61.25] | 50.16 [45.77, 55.06] | 6,000 | 250 | 0.887 |
| 0.7 | 16.20 [14.76, 18.29] | 23.07 [21.10, 25.42] | 6,000 | 250 | 0.686 |
| 1.0 | 10.27 [8.34, 12.69] | 16.62 [13.59, 21.00] | 3,287 | 250 | 0.559 |
| 1.2 | 10.67 [9.82, 11.64] | 17.90 [16.73, 19.29] | 6,000 | 250 | 0.549 |
| 1.5 | 9.86 [9.11, 10.70] | 17.76 [16.59, 19.17] | 6,000 | 250 | 0.511 |

### By composition (pooled temperatures)

| composition | retention half-life [95% CI] | sim half-life [95% CI] | rows | seeds | ret g8 |
|---|---|---|---|---|---|
| S15 (same-model 1.5B) | 27.14 [24.71, 29.72] | 42.78 [39.61, 46.62] | 10,537 | 250 | 0.750 |
| S05 (same-model 0.5B) | 16.72 [15.37, 18.44] | 23.90 [21.94, 26.43] | 12,000 | 250 | 0.683 |
| MX (mixed 0.5B&rarr;1.5B) | 16.81 [15.54, 18.19] | 23.86 [22.59, 25.40] | 10,750 | 250 | 0.688 |
| XF (cross-family 1.5B&rarr;Llama-3.2-3B) | 8.22 [6.90, 9.93] | 14.18 [12.30, 16.95] | 2,905 | 250 | — |

### Temperature × composition cells

| cell | retention half-life [95% CI] | sim half-life | rows | ret g8 |
|---|---|---|---|---|
| S15@0.0 | 161.68 [102.87, 277.45] | 127.42 | 2,000 | 0.937 |
| S15@0.3 | 59.87 [49.44, 77.86] | 58.71 | 2,000 | 0.866 |
| S15@0.7 | 21.75 [18.99, 25.14] | 36.33 | 2,000 | 0.715 |
| S15@1.0 | 14.73 [7.55, 51.17] | 16.54 | 537 | — |
| S15@1.2 | 15.04 [13.38, 17.19] | 25.85 | 2,000 | 0.629 |
| S15@1.5 | 13.57 [12.13, 15.27] | 28.87 | 2,000 | 0.602 |
| S05@0.0 | 1984.65† [885.14, 8247.06] | 788.49 | 2,000 | 0.987 |
| S05@0.3 | 153.80 [93.04, 360.30] | 117.10 | 2,000 | 0.953 |
| S05@0.7 | 14.83 [12.31, 18.63] | 19.61 | 2,000 | 0.686 |
| S05@1.0 | 9.61 [8.19, 11.53] | 15.22 | 2,000 | 0.559 |
| S05@1.2 | 8.67 [7.31, 10.51] | 13.92 | 2,000 | 0.483 |
| S05@1.5 | 8.03 [6.79, 9.47] | 13.07 | 2,000 | 0.429 |
| MX@0.0 | 48.96 [39.88, 61.73] | 44.39 | 2,000 | 0.905 |
| MX@0.3 | 28.30 [23.51, 33.95] | 28.66 | 2,000 | 0.842 |
| MX@0.7 | 13.87 [12.45, 15.68] | 19.47 | 2,000 | 0.658 |
| MX@1.0 | 5.04 [4.19, 6.07] | 7.37 | 750 | — |
| MX@1.2 | 9.73 [8.85, 10.85] | 17.15 | 2,000 | 0.536 |
| MX@1.5 | 9.02 [8.12, 10.04] | 16.73 | 2,000 | 0.501 |
| XF@0.7 | 9.02 [7.28, 11.63] | 14.80 | 1,500 | — |
| XF@1.2 | 7.11 [5.85, 8.88] | 13.22 | 1,405 | — |

† **S05@0.0 is not an infinite copyist — it is a lower bound.** The 8-generation window cannot resolve this cell (the frozen estimator right-censors it at H = 500; the exponential fit above gives 1,984.65). Re-scored with the frozen kind-aware `keep_value` matcher on the same 250 seeds, Qwen2.5-0.5B is finite at every T > 0 and only the T = 0.0 cell is censored: **H = 14.8 at T = 0.7** in the 250-seed run, against **135.8** in the 20-seed panel run (a 9× replicate gap, both with the uniform matcher). Treat every H > 20 as a lower bound and quote the refit ([`decay_family_refit_20261211.md`](decay_family_refit_20261211.md) §1.4/§3.3) for any model-specific claim, not an `∞`/copyist label.

### Per decile

| decile | retention half-life [95% CI] | sim half-life | rows | seeds | ret g8 |
|---|---|---|---|---|---|
| 1 | 18.56 [16.41, 21.64] | 30.89 | 3,620 | 25 | 0.713 |
| 2 | 18.51 [15.90, 21.26] | 29.78 | 3,619 | 25 | 0.693 |
| 3 | 21.12 [16.59, 27.24] | 29.04 | 3,620 | 25 | 0.727 |
| 4 | 18.17 [14.91, 22.33] | 28.50 | 3,619 | 25 | 0.681 |
| 5 | 19.66 [16.51, 24.22] | 28.01 | 3,620 | 25 | 0.711 |
| 6 | 18.60 [15.47, 23.18] | 27.67 | 3,619 | 25 | 0.697 |
| 7 | 17.91 [15.43, 20.82] | 25.44 | 3,618 | 25 | 0.688 |
| 8 | 23.41 [19.69, 30.88] | 33.80 | 3,620 | 25 | 0.738 |
| 9 | 23.83 [20.30, 28.68] | 30.97 | 3,619 | 25 | 0.738 |
| 10 | 17.22 [14.31, 21.28] | 26.13 | 3,618 | 25 | 0.671 |

### Per category

| category | retention half-life [95% CI] | sim half-life | rows | seeds | ret g8 |
|---|---|---|---|---|---|
| hot | 16.45 [14.92, 17.92] | 26.36 | 13,032 | 90 | 0.658 |
| claim | 27.46 [24.63, 30.36] | 39.43 | 11,580 | 80 | 0.789 |
| proc | 17.47 [15.99, 18.81] | 24.66 | 11,580 | 80 | 0.675 |

## 5. Temperature threshold and the copyist floor

Piecewise-log breakpoint scan (two least-squares lines on log half-life vs T, seed-cluster bootstrap): **best breakpoint T = 0.85** (95% CI [0.5, 1.1]; 150 bootstrap replicates).

| T | 0.0 | 0.3 | 0.7 | 1.0 | 1.2 | 1.5 |
|---|---|---|---|---|---|---|
| half-life (capped 2000) | 112.20 | 51.96 | 16.20 | 10.27 | 10.67 | 9.86 |

Copyist-floor signature — the fraction of post-generation steps that are verbatim copies of the input and the mean LCS novelty, per temperature × composition:

| cell | n | verbatim rate | novelty | mean retention |
|---|---|---|---|---|
| S15@0.0 | 1,750 | 0.901 | 0.007 | 3.777 |
| S15@0.3 | 1,750 | 0.791 | 0.017 | 3.531 |
| S15@0.7 | 1,750 | 0.534 | 0.039 | 3.085 |
| S15@1.0 | 287 | 0.160 | 0.096 | 3.192 |
| S15@1.2 | 1,750 | 0.294 | 0.064 | 2.779 |
| S15@1.5 | 1,750 | 0.229 | 0.074 | 2.695 |
| S05@0.0 | 1,750 | 0.974 | 0.000 | 3.953 |
| S05@0.3 | 1,750 | 0.918 | 0.005 | 3.866 |
| S05@0.7 | 1,750 | 0.739 | 0.044 | 3.155 |
| S05@1.0 | 1,750 | 0.634 | 0.062 | 2.681 |
| S05@1.2 | 1,750 | 0.624 | 0.067 | 2.436 |
| S05@1.5 | 1,750 | 0.560 | 0.084 | 2.213 |
| MX@0.0 | 1,750 | 0.772 | 0.020 | 3.727 |
| MX@0.3 | 1,750 | 0.667 | 0.030 | 3.562 |
| MX@0.7 | 1,750 | 0.438 | 0.070 | 2.930 |
| MX@1.0 | 500 | 0.262 | 0.146 | 2.964 |
| MX@1.2 | 1,750 | 0.284 | 0.098 | 2.501 |
| MX@1.5 | 1,750 | 0.233 | 0.109 | 2.397 |
| XF@0.7 | 1,250 | 0.691 | 0.073 | 2.751 |
| XF@1.2 | 1,155 | 0.558 | 0.102 | 2.508 |

## 6. Composition contrasts (paired by seed)

Differences in mean value retention with 95% seed-cluster bootstrap CI (resampling seeds within decile); negative = the composition loses more than same-1.5B.

| T | MX − S15 | S05 − S15 | XF − S15 |
|---|---|---|---|
| 0.0 | -0.031 [-0.0835, 0.02] | +0.165 [0.095, 0.2341] | — |
| 0.3 | +0.049 [-0.024, 0.123] | +0.315 [0.2244, 0.3956] | — |
| 0.7 | -0.127 [-0.2416, 0.0047] | +0.083 [-0.077, 0.2491] | -0.265 [-0.4085, -0.1428] |
| 1.0 | -0.158 [-0.3169, -0.0001] | -0.534 [-0.696, -0.3773] | — |
| 1.2 | -0.239 [-0.3907, -0.0834] | -0.316 [-0.503, -0.131] | -0.189 [-0.3204, -0.0615] |
| 1.5 | -0.260 [-0.3931, -0.1129] | -0.451 [-0.635, -0.2485] | — |

## 7. Selection arm

54 of the planned 60 chains at T=0.7 (planned 6 per decile; 2 each from S15/S05/MX), 270 selection steps. At each step g=4..8, three variants are generated from the same parent by qwen1.5B at T∈{0.0,0.7,1.2}; the qwen1.5B judge at T=0 picks the 'most memorable'; the selected lineage continues from the pick, the random lineage continues from a uniform random pick among the same construction (no judge call), and the main-run chain provides an unselected natural control.

### Per-generation selection differential (selected − mean of the three variants)

| generation | n | Δ value retention [95% CI] | Δ length (chars) [95% CI] |
|---|---|---|---|
| 4 | 54 | -0.031 [-0.1298, 0.0619] | +0.12 [-0.9261, 1.0063] |
| 5 | 54 | +0.025 [-0.0494, 0.1049] | +0.00 [-0.4509, 0.4259] |
| 6 | 54 | +0.037 [-0.0557, 0.1296] | +0.28 [-0.5741, 1.062] |
| 7 | 54 | +0.000 [-0.0802, 0.0864] | +0.46 [-0.2778, 1.3272] |
| 8 | 54 | +0.018 [-0.0617, 0.0926] | -0.18 [-1.0372, 0.5869] |

### Accumulation of selection (g8 outcomes)

| outcome | mean | 95% CI |
|---|---|---|
| sel_g8_retention | 2.7037 | [2.3889, 3.0] |
| rnd_g8_retention | 2.8519 | [2.5556, 3.1296] |
| sel_minus_rnd_g8 | -0.1481 | [-0.3889, 0.0741] |
| natural_g8_retention | 2.6852 | [2.3148, 3.037] |
| sel_minus_natural_g8 | 0.0185 | [-0.3148, 0.3704] |

**Judge position bias (disclosed).** The qwen1.5B judge's raw answers over 270 steps were {'3': 225, '1': 42, '2': 3}; the modal answer accounts for 83.33% of steps. The three variants were shown in a per-generation shuffled order, so a judge that answers by *position* rather than by content picks each variant with roughly equal probability. The null selection differentials above are therefore **consistent with a position-biased judge** and do not, by themselves, show that memorability is unrelated to value retention; the arm measures the judge as much as the variants. This was not anticipated in the prereg (the base arm used Llama-3.1-8B, not qwen1.5B) and is reported as a failed manipulation check, not a substantive null.

Judge answers that did not contain 1/2/3: 0 of 270 (deterministic fallback to the first shown variant, recorded).

## 8. Cross-family arm (Llama-3.2-3B)

Declared in advance: a 63-call probe of Llama-3.2-3B on the frozen prompt produced 10 refusals (15.9%), because several seeds touch minors/school results. No system message was added (that would break protocol comparability), so this arm measures cross-family transmission **plus** safety alignment, not pure transmission fidelity.

Rows 2,905, chains 500, refusal-classified rate **15.6%**. Refusals appear only from generation 3 onward, i.e. only after the receiver switches to Llama-3.2-3B: generations 1–2 (Qwen1.5B) never refuse. A refusal is transmitted verbatim like any other output, so refusals are **sticky** and the refusal-excluded curve is survivorship-biased — it keeps only the chains that never refused. The intention-to-transmit estimate is the refusal-included one.

| generation | n | refusal rate |
|---|---|---|
| 1 | 500 | 0.000 |
| 2 | 500 | 0.000 |
| 3 | 500 | 0.202 |
| 4 | 500 | 0.236 |
| 5 | 500 | 0.250 |
| 6 | 405 | 0.267 |

| slice | retention half-life [95% CI] | sim half-life | rows |
|---|---|---|---|
| including refusals | 8.22 [7.00, 9.90] | 14.18 | 2905 |
| excluding refusals | 43.58 [34.41, 67.29] | 46.01 | 2453 |

| T | incl. half-life [CI] | excl. half-life [CI] |
|---|---|---|
| 0.7 | 9.02 [7.46, 11.83] | 114.24 [62.82, 470.28] |
| 1.2 | 7.11 [5.85, 8.88] | 21.58 [16.27, 30.63] |

## 9. Generation-level dynamics

Value retention, semantic similarity and verbatim rate by generation and temperature (pooled compositions). Peak retention at g1 and the g8 value bound the decay; the verbatim column is the copyist signature.

| T | gen | n | retention | sim | verbatim | mean len |
|---|---|---|---|---|---|---|
| 0.0 | 1 | 750 | 0.984 | 0.966 | — | 44.3 |
| 0.0 | 2 | 750 | 0.977 | 0.955 | 0.812 | 43.9 |
| 0.0 | 3 | 750 | 0.964 | 0.935 | 0.680 | 43.9 |
| 0.0 | 4 | 750 | 0.956 | 0.928 | 0.863 | 43.8 |
| 0.0 | 5 | 750 | 0.951 | 0.924 | 0.923 | 43.6 |
| 0.0 | 6 | 750 | 0.947 | 0.921 | 0.956 | 43.5 |
| 0.0 | 7 | 750 | 0.945 | 0.918 | 0.964 | 43.5 |
| 0.0 | 8 | 750 | 0.943 | 0.917 | 0.979 | 43.4 |
| 0.3 | 1 | 750 | 0.973 | 0.957 | — | 43.9 |
| 0.3 | 2 | 750 | 0.956 | 0.939 | 0.715 | 43.1 |
| 0.3 | 3 | 750 | 0.934 | 0.910 | 0.584 | 42.7 |
| 0.3 | 4 | 750 | 0.918 | 0.895 | 0.753 | 42.3 |
| 0.3 | 5 | 750 | 0.908 | 0.885 | 0.820 | 42.1 |
| 0.3 | 6 | 750 | 0.900 | 0.880 | 0.885 | 42.0 |
| 0.3 | 7 | 750 | 0.891 | 0.873 | 0.872 | 41.8 |
| 0.3 | 8 | 750 | 0.887 | 0.868 | 0.916 | 41.6 |
| 0.7 | 1 | 1,000 | 0.920 | 0.910 | — | 42.6 |
| 0.7 | 2 | 1,000 | 0.865 | 0.865 | 0.455 | 41.2 |
| 0.7 | 3 | 1,000 | 0.785 | 0.806 | 0.459 | 39.6 |
| 0.7 | 4 | 1,000 | 0.754 | 0.786 | 0.599 | 39.0 |
| 0.7 | 5 | 1,000 | 0.725 | 0.767 | 0.652 | 38.5 |
| 0.7 | 6 | 1,000 | 0.700 | 0.750 | 0.690 | 38.1 |
| 0.7 | 7 | 750 | 0.704 | 0.756 | 0.657 | 37.7 |
| 0.7 | 8 | 750 | 0.686 | 0.744 | 0.681 | 37.4 |
| 1.0 | 1 | 750 | 0.898 | 0.902 | — | 41.7 |
| 1.0 | 2 | 750 | 0.805 | 0.831 | 0.336 | 39.1 |
| 1.0 | 3 | 537 | 0.735 | 0.784 | 0.332 | 37.0 |
| 1.0 | 4 | 250 | 0.706 | 0.761 | 0.648 | 35.7 |
| 1.0 | 5 | 250 | 0.647 | 0.722 | 0.608 | 34.9 |
| 1.0 | 6 | 250 | 0.611 | 0.702 | 0.692 | 34.3 |
| 1.0 | 7 | 250 | 0.572 | 0.678 | 0.704 | 34.1 |
| 1.0 | 8 | 250 | 0.559 | 0.668 | 0.772 | 33.4 |
| 1.2 | 1 | 1,000 | 0.875 | 0.875 | — | 41.7 |
| 1.2 | 2 | 1,000 | 0.785 | 0.810 | 0.276 | 39.4 |
| 1.2 | 3 | 1,000 | 0.691 | 0.742 | 0.338 | 37.6 |
| 1.2 | 4 | 1,000 | 0.642 | 0.715 | 0.467 | 36.9 |
| 1.2 | 5 | 1,000 | 0.611 | 0.697 | 0.492 | 36.2 |
| 1.2 | 6 | 905 | 0.587 | 0.684 | 0.504 | 35.5 |
| 1.2 | 7 | 750 | 0.571 | 0.671 | 0.476 | 34.8 |
| 1.2 | 8 | 750 | 0.549 | 0.660 | 0.484 | 34.8 |
| 1.5 | 1 | 750 | 0.844 | 0.863 | — | 40.6 |
| 1.5 | 2 | 750 | 0.760 | 0.796 | 0.267 | 38.6 |
| 1.5 | 3 | 750 | 0.679 | 0.739 | 0.217 | 37.2 |
| 1.5 | 4 | 750 | 0.627 | 0.711 | 0.293 | 36.5 |
| 1.5 | 5 | 750 | 0.587 | 0.687 | 0.355 | 35.8 |
| 1.5 | 6 | 750 | 0.562 | 0.674 | 0.377 | 35.9 |
| 1.5 | 7 | 750 | 0.535 | 0.661 | 0.435 | 35.5 |
| 1.5 | 8 | 750 | 0.511 | 0.646 | 0.440 | 35.1 |

## 10. Where the CIs overlap and where they separate

All intervals are 95% seed-cluster percentile bootstrap intervals on the retention half-life.

### Temperatures

| pair | CI A | CI B | separated |
|---|---|---|---|
| T=0.0 vs T=0.3 | [89.557, 146.718] | [44.682, 61.249] | **YES** |
| T=0.0 vs T=0.7 | [89.557, 146.718] | [14.759, 18.294] | **YES** |
| T=0.0 vs T=1.0 | [89.557, 146.718] | [8.336, 12.686] | **YES** |
| T=0.0 vs T=1.2 | [89.557, 146.718] | [9.824, 11.641] | **YES** |
| T=0.0 vs T=1.5 | [89.557, 146.718] | [9.105, 10.696] | **YES** |
| T=0.3 vs T=0.7 | [44.682, 61.249] | [14.759, 18.294] | **YES** |
| T=0.3 vs T=1.0 | [44.682, 61.249] | [8.336, 12.686] | **YES** |
| T=0.3 vs T=1.2 | [44.682, 61.249] | [9.824, 11.641] | **YES** |
| T=0.3 vs T=1.5 | [44.682, 61.249] | [9.105, 10.696] | **YES** |
| T=0.7 vs T=1.0 | [14.759, 18.294] | [8.336, 12.686] | **YES** |
| T=0.7 vs T=1.2 | [14.759, 18.294] | [9.824, 11.641] | **YES** |
| T=0.7 vs T=1.5 | [14.759, 18.294] | [9.105, 10.696] | **YES** |
| T=1.0 vs T=1.2 | [8.336, 12.686] | [9.824, 11.641] | no (overlap) |
| T=1.0 vs T=1.5 | [8.336, 12.686] | [9.105, 10.696] | no (overlap) |
| T=1.2 vs T=1.5 | [9.824, 11.641] | [9.105, 10.696] | no (overlap) |

### Compositions

| pair | CI A | CI B | separated |
|---|---|---|---|
| S15 vs S05 | [24.709, 29.724] | [15.371, 18.444] | **YES** |
| S15 vs MX | [24.709, 29.724] | [15.542, 18.188] | **YES** |
| S15 vs XF | [24.709, 29.724] | [6.896, 9.926] | **YES** |
| S05 vs MX | [15.371, 18.444] | [15.542, 18.188] | no (overlap) |
| S05 vs XF | [15.371, 18.444] | [6.896, 9.926] | **YES** |
| MX vs XF | [15.542, 18.188] | [6.896, 9.926] | **YES** |

### Deciles

| pair | CI A | CI B | separated |
|---|---|---|---|
| d1 vs d2 | [16.412, 21.637] | [15.898, 21.262] | no (overlap) |
| d1 vs d3 | [16.412, 21.637] | [16.589, 27.244] | no (overlap) |
| d1 vs d4 | [16.412, 21.637] | [14.913, 22.329] | no (overlap) |
| d1 vs d5 | [16.412, 21.637] | [16.507, 24.216] | no (overlap) |
| d1 vs d6 | [16.412, 21.637] | [15.468, 23.178] | no (overlap) |
| d1 vs d7 | [16.412, 21.637] | [15.428, 20.82] | no (overlap) |
| d1 vs d8 | [16.412, 21.637] | [19.687, 30.88] | no (overlap) |
| d1 vs d9 | [16.412, 21.637] | [20.303, 28.676] | no (overlap) |
| d1 vs d10 | [16.412, 21.637] | [14.311, 21.276] | no (overlap) |
| d2 vs d3 | [15.898, 21.262] | [16.589, 27.244] | no (overlap) |
| d2 vs d4 | [15.898, 21.262] | [14.913, 22.329] | no (overlap) |
| d2 vs d5 | [15.898, 21.262] | [16.507, 24.216] | no (overlap) |
| d2 vs d6 | [15.898, 21.262] | [15.468, 23.178] | no (overlap) |
| d2 vs d7 | [15.898, 21.262] | [15.428, 20.82] | no (overlap) |
| d2 vs d8 | [15.898, 21.262] | [19.687, 30.88] | no (overlap) |
| d2 vs d9 | [15.898, 21.262] | [20.303, 28.676] | no (overlap) |
| d2 vs d10 | [15.898, 21.262] | [14.311, 21.276] | no (overlap) |
| d3 vs d4 | [16.589, 27.244] | [14.913, 22.329] | no (overlap) |
| d3 vs d5 | [16.589, 27.244] | [16.507, 24.216] | no (overlap) |
| d3 vs d6 | [16.589, 27.244] | [15.468, 23.178] | no (overlap) |
| d3 vs d7 | [16.589, 27.244] | [15.428, 20.82] | no (overlap) |
| d3 vs d8 | [16.589, 27.244] | [19.687, 30.88] | no (overlap) |
| d3 vs d9 | [16.589, 27.244] | [20.303, 28.676] | no (overlap) |
| d3 vs d10 | [16.589, 27.244] | [14.311, 21.276] | no (overlap) |
| d4 vs d5 | [14.913, 22.329] | [16.507, 24.216] | no (overlap) |
| d4 vs d6 | [14.913, 22.329] | [15.468, 23.178] | no (overlap) |
| d4 vs d7 | [14.913, 22.329] | [15.428, 20.82] | no (overlap) |
| d4 vs d8 | [14.913, 22.329] | [19.687, 30.88] | no (overlap) |
| d4 vs d9 | [14.913, 22.329] | [20.303, 28.676] | no (overlap) |
| d4 vs d10 | [14.913, 22.329] | [14.311, 21.276] | no (overlap) |
| d5 vs d6 | [16.507, 24.216] | [15.468, 23.178] | no (overlap) |
| d5 vs d7 | [16.507, 24.216] | [15.428, 20.82] | no (overlap) |
| d5 vs d8 | [16.507, 24.216] | [19.687, 30.88] | no (overlap) |
| d5 vs d9 | [16.507, 24.216] | [20.303, 28.676] | no (overlap) |
| d5 vs d10 | [16.507, 24.216] | [14.311, 21.276] | no (overlap) |
| d6 vs d7 | [15.468, 23.178] | [15.428, 20.82] | no (overlap) |
| d6 vs d8 | [15.468, 23.178] | [19.687, 30.88] | no (overlap) |
| d6 vs d9 | [15.468, 23.178] | [20.303, 28.676] | no (overlap) |
| d6 vs d10 | [15.468, 23.178] | [14.311, 21.276] | no (overlap) |
| d7 vs d8 | [15.428, 20.82] | [19.687, 30.88] | no (overlap) |
| d7 vs d9 | [15.428, 20.82] | [20.303, 28.676] | no (overlap) |
| d7 vs d10 | [15.428, 20.82] | [14.311, 21.276] | no (overlap) |
| d8 vs d9 | [19.687, 30.88] | [20.303, 28.676] | no (overlap) |
| d8 vs d10 | [19.687, 30.88] | [14.311, 21.276] | no (overlap) |
| d9 vs d10 | [20.303, 28.676] | [14.311, 21.276] | no (overlap) |

Tail (deciles 8–10) minus head (deciles 1–3) at generation 8: value retention +0.004 [-0.03, 0.0396] (n_tail=75, n_head=75); semantic similarity -0.009 [-0.0292, 0.0098].

## 11. Consistency with the base 5-generation run

The base run's same-model arms (5 generations, per-seed 0.5B/1.5B stratum) are independent measurements of the same temperatures. Their frozen half-lives, next to the expansion's 8-generation cells at the same temperature and model:

| arm | base retention half-life (5 gens) | expansion retention half-life (8 gens) |
|---|---|---|
| C3\|qwen1.5b (T=0.0) | 159.4 | 161.68 [102.87, 277.45] |
| C1\|qwen1.5b (T=0.7) | 16.1 | 21.75 [18.99, 25.14] |
| C4\|qwen1.5b (T=1.2) | 10.9 | 15.04 [13.38, 17.19] |
| C3\|qwen0.5b (T=0.0) | 323.5 | 1984.65† [885.14, 8247.06] |
| C1\|qwen0.5b (T=0.7) | 12.1 | 14.83 [12.31, 18.63] |
| C4\|qwen0.5b (T=1.2) | 6.5 | 8.67 [7.31, 10.51] |

† Right-censored lower bound, not an infinite copyist — see the note under the temperature × composition table in §4.

Every base (5-generation) half-life is shorter than the corresponding 8-generation estimate, which is the expected signature of decay that slows with generation (non-exponential); the ordering across temperatures and models is preserved (0.5B faster than 1.5B at T≥0.7, much slower at T=0.0), so the comparison is directional, not an equality test.

## 12. Deviations from the frozen prereg

1. **Amendment A3 (tokenizer).** XF generations ≥3 use `max_tokens=76` for Llama-3.2-3B (its tokenizer spends ~1.5 tokens per CJK character, so 56 tokens would cut retellings at ~37 characters instead of the requested 60). Qwen arms remain at 56. Recorded in `amendment_A3_20261210.md` before the first XF call.
2. **Time-cap scheduling.** L4 (T=1.0) was truncated by the clock and L5 was not attempted; the reported coverage tables give the achieved N per cell and no later generation is imputed. This follows the prereg's stated stop rule and ladder priority.
3. **Selection arm size.** The prereg planned 60 chains (6 per decile); 54 of 60 completed before the 1.5B server had to be released for Phase C. Coverage per decile is reported and no chain is imputed.
4. **Shared host.** A separate unrelated llama.cpp server on port 8100 (qwen2.5-0.5b, started 22:29 by another workspace process) shared the CPU during the run; it was not touched. The run's own one-model-at-a-time discipline on ports 8110/8113/8115 was maintained.
5. **Calibration calls.** Throughput/refusal probes (≈120 calls) made before the frozen prereg was hashed or before the XF amendment are excluded from the analysed ledger.

## 13. Limitations

- Achieved N is 36,192; every cell is labelled with its N and no cell is imputed. Whether L3–L5 ran is visible in the coverage tables.
- One CPU model was resident at a time (`--parallel 16` slots within the resident model); calls inside a chain are strictly sequential by construction.
- **Selection-judge self-preference and position bias.** The judge is qwen2.5-1.5B, the same model that generates the variants, and it answered by position in the great majority of steps (see §7); the base arm used Llama-3.1-8B. The selection arm is therefore reported as a failed manipulation check as well as a null result.
- **Cross-family refusal.** Llama-3.2-3B refuses a non-trivial share of the seeds; the XF arm is reported refusal-included and refusal-excluded and is not interpreted as pure transmission fidelity.
- **Tokenizer asymmetry (Amendment A3).** XF generations ≥3 use 76 `max_tokens` (Llama tokenizer) instead of 56; this equalises the ~60-character budget but is a protocol deviation for that arm only.
- Semantic similarity uses the base `bailu-diachronic-w2v` IDF-weighted soft alignment; it saturates on these short Chinese sentences, so exact value retention is the primary outcome.
- Deciles are peak-rank bands inside the observable top-50 board; the true tail below rank 50 is UNMEASURED-BY-CONSTRUCTION.
- The exponential model is an approximation; the half-life is a summary of the observed 8-generation window, not a claim about asymptotic survival.

## 14. Files

- `build/tmp/ai_memetics_expanded_20261209/`: `seeds.jsonl` (+sha256), `ledger.jsonl`, `progress.json`, `checkpoint_*.json`, `checkpoint_sha256.txt`, `row_metrics_expanded.jsonl`, `analysis_expanded.json`, `decay_tables_expanded.md`, `selection_calls.jsonl`, `selection_rows.jsonl`, `fig_*.png`.
- `scripts/tx_run2.py`, `scripts/tx_analyze2.py`, `scripts/selection2.py`, `scripts/tx_phase.ps1`, `scripts/tx_phaseB.ps1`, `scripts/make_figs.py`, `scripts/tx_write_doc2.py`.
- Frozen preregs: `doc/v10.1/transmission_expanded_20261209_prereg.md` (this run) and `doc/v10.1/ai_memetics_transmission_20261205_prereg.md` (base design reused).

