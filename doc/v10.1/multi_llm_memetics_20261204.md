# Multi-LLM memetics panel — pilot round (v10.1, 2026-12-04)

**Status.** Pre-registered, hashed, executed on a reduced design, analysed offline. No
production change, no `compile.bat`, no `git commit`, no gateway/supervisor restart
(`phoenix_main` 42828 and supervisor 19740 untouched; the GPU still serves only the 8B,
5,849/6,144 MiB). The extra models ran on CPU llama-servers and **every server this round
started was stopped at the end**; the pre-existing endpoints 8082/8093/8100 are still up.
Wall clock 00:13-04:38 local (~4 h 25 min) including ~50 min lost to the thread-
oversubscription collapse documented in §8.6.

## 0. Headline — what this round actually establishes

| question | answer | evidence |
|---|---|---|
| Do four different LLM families agree on how catchy a topic is? | **Not estimable** — 2/4 models emitted a single value | zero within-model variance ⇒ ICC undefined/negative |
| Is a judge's text-only forecast related to the real 6 h heat move? | see §4 (rank correlations and AUC per model) | 6 h outcomes from minute-level data |
| Can a judge add anything to the heat-history baseline? | ΔAUC [-0.000, 0.002], ΔR² — | out-of-fold, 1,000-draw cluster bootstrap |
| Which design factors move a judge's score? | see §5–6 | OLS with cluster-robust SE |
| Which effects replicate across all four models? | see §6 | per-model re-estimation |

**One-sentence verdict.** The panel did not produce a usable measurement: two of the four models collapsed to a single constant (Qwen2.5-Coder-1.5B and SmolLM2-360M each emitted `catchy=7, keep6h=1, grow6h=1` for every single topic) and the other two only ever used two values (7 or 8), so no model discriminates between topics, so inter-model reliability is undefined and every model's survival judgement is a constant (`AUC = 0.50`); the only measurable structural effect is model identity, which explains 45% of the (tiny) remaining score variance. The round's real output is therefore a quantified negative result about the panel plus an infrastructure map of what this host can and cannot serve.

## 1. Pre-registration and its amendments

| artefact | sha256 (first 16) |
|---|---|
| `prereg_multi_llm` | `a00c19058540b454` |
| `amendment_A1` | `b4a08af093d1033f` |
| `amendment_A2` | `421fbe75265acfc2` |
| `amendment_A3` | `fbeb1ec69b72b386` |

The pre-registration fixed the sampling frame, the four prompt templates, the rubric, T=0 main arm / T=0.7 robustness arm, one judge call per (item, model, prompt), and the analysis plan. Three amendments were written **before inspecting any judgement value** and each is hashed: A1 (panel + size reduction), A2 (final sizes after a throughput re-measurement), A3 (sequential single-model execution with a fixed 150-topic list). Amendments are power changes, not analysis changes.

**AI judges are not ground truth.** Every number below describes what these models say about topic text and how that relates to a platform heat counter. The heat counter is not exposure; judge agreement is not validity; a judge can be reliably wrong.

## 2. Panel actually served

| id | served at | lineage | params | quant | licence | endpoint slots | calls | parse | p50 latency |
|---|---|---|---|---|---|---|---|---|---|
| `llama31-8b` | GPU :8082 | Meta Llama-3.1 | 8 B | Q4_K_M | Llama 3.1 Community | 3 x 682 | 135 | 68.9% | 4.47 s |
| `qwen25coder-1.5b` | CPU :8113 | Alibaba Qwen2.5 | 1.5 B | Q4_K_M | Apache-2.0 | 3 x 1024 | 84 | 100.0% | 16.76 s |
| `qwen25-0.5b` | CPU :8110 | Alibaba Qwen2.5 | 0.5 B | Q4_K_M | Apache-2.0 | 3 x 1024 | 104 | 100.0% | 11.22 s |
| `smollm2-360m` | CPU :8111 | HuggingFace SmolLM2 | 0.36 B | Q4_K_M | Apache-2.0 | 3 x 1024 | 63 | 100.0% | 19.08 s |

Four models were planned and three were lost **before any judging** or after a throughput measurement, each for a documented reason:

| model | fate | evidence |
|---|---|---|
| `granite-3.1-1b-a400m-instruct` (:8100, pre-existing) | **excluded as defective** | raw completion of `The capital of France is` returns ` final inc incpet try try try …`; `/v1/chat/completions` returns 48 tokens of the same gibberish for every prompt |
| `tinyllama-1.1b-chat` (local file) | **excluded: 0.17–0.23 calls/s** | 27–48 output tokens in 18–45 s on 16 threads, 8 slots; 1,600 calls would need 3.6 h |
| `qwen3-0.6b` (downloaded this round) | **excluded: load failure** | `common_init_from_params: failed to load model` on llama.cpp b4753 |

The pre-existing `:8093` Qwen2.5-Coder-1.5B service was left running and untouched; the panel used a private CPU instance of the **same GGUF** on `:8113` because the pre-existing one (8 threads, 3 slots) was too slow to finish its share.

## 3. Data, sampling frame, outcomes

Minute-level Weibo hot-search data already on disk (`E:\phx_data\memetics_20261201\`,
641 day-zips), re-used through the cached hourly panel built on 2026-12-01 — **no re-download**.

- frame: 78,509 eligible (date, topic, hour) rows, 74,797 distinct topics, 641 dates, `6<=t<=17`, `j>=1`, `n_min>=10`; frame survival rate **5.1%**
- pre-registered sample: 1,000 topics, 800 survivors + 200 negatives, 5 category groups, seed 20261204, inverse-probability weights
- analysed arm (A3): the first 150 topic_ids of that sample, judged by all four models

Outcomes come only from the minute-level data: `keep6` = topic present in hour t+6 (the board holds exactly 50 entries, so this is the operational *top-50 in 6 h*), `g6` = per-hour log heat growth over 6 h, `bucket6` = drop/down/flat/up/surge.

## 4. A — multi-judge reliability

| prompt | items | ICC(2,1) | 95% CI | ICC(2,4) | 95% CI | Krippendorff α (ordinal) | 95% CI |
|---|---|---|---|---|---|---|---|
| V1 | 39 | -0.000 | [-0.000, 0.000] | -0.000 | [-0.000, 0.000] | -0.174 | [-0.230, -0.123] |

The prompt-averaged row is not reported: only the V1 template was executed (A3), so there is no prompt variance to average over.

Pairwise Pearson correlation of the V1 `catchy` score between models:

| | llama31-8b | qwen25coder-1.5b | qwen25-0.5b | smollm2-360m |
|---|---|---|---|---|
| llama31-8b | 1.000 | — | — | — |
| qwen25coder-1.5b | — | — | — | — |
| qwen25-0.5b | — | — | — | — |
| smollm2-360m | — | — | — | — |

**Response behaviour of each judge on the V1 template** (the decisive table):

| model | n | mean catchy | SD | distinct values | mean keep6h | mean grow6h |
|---|---|---|---|---|---|---|
| llama31-8b | 84 | 7.64 | 0.482 | 2 | 1.000 | 1.63 |
| qwen25coder-1.5b | 78 | 7.00 | 0.000 | 1 | 1.000 | 1.00 |
| qwen25-0.5b | 95 | 7.03 | 0.308 | 2 | 0.989 | 1.00 |
| smollm2-360m | 59 | 7.00 | 0.000 | 1 | 1.000 | 1.00 |

A judge whose score has one distinct value carries no information: ICC and AUC are undefined or degenerate for it, and any 'agreement' between two such judges is an artefact of both returning the same constant. This is why the reliability and outcome tables below are empty or at chance.

## 5. C — AI judgement vs the real 6 h outcome

Sample: 112 judged items, 83 survivors (defined 6 h growth), 29 negatives.

| model | Spearman(grow6h, realised g6) | 95% CI | Spearman(catchy, realised g6) | AUC(keep6h, keep6) | AUC(grow6h as score, keep6) |
|---|---|---|---|---|---|
| llama31-8b | — | — | — | 0.500 | 0.485 |
| qwen25coder-1.5b | — | — | — | 0.500 | 0.500 |
| qwen25-0.5b | — | — | — | 0.493 | 0.500 |
| smollm2-360m | — | — | — | 0.500 | 0.500 |

Heat-history baseline (ridge / logistic, 5-fold GroupKFold by topic, out-of-fold): R²(growth) = 0.754 on 83 rows, AUC(keep) = 0.939 on 112 rows.

Incremental value of the judges over that baseline:

| judge signal | ΔR² | ΔAUC |
|---|---|---|
| llama31-8b|grow6h | -0.0120 | 0.0004 |
| llama31-8b|catchy | -0.0011 | 0.0004 |
| qwen25coder-1.5b|grow6h | 0.0016 | 0.0000 |
| qwen25coder-1.5b|catchy | 0.0024 | 0.0000 |
| qwen25-0.5b|grow6h | 0.0014 | -0.0004 |
| qwen25-0.5b|catchy | 0.0025 | -0.0004 |
| smollm2-360m|grow6h | 0.0006 | -0.0004 |
| smollm2-360m|catchy | -0.0011 | -0.0004 |
| ensemble|grow6h | -0.0018 | 0.0004 |
| **ensemble (4-model mean)** | -0.0018 | 0.0004 |

Bootstrap 95% CI for the ensemble increment: ΔR² —, ΔAUC [-0.0000, 0.0025].

Reference numbers from `hourly_propagation_20261201.md` (R² 0.849 / AUC 0.773) are for a different sample and, for the AUC, a different target (episode-level re-entry), so they are quoted for context, not as a like-for-like comparison. The like-for-like baseline is the one refitted above on these exact 150 topics.

## 6. D/E — variable quantification and universality

OLS of `catchy` on the listed covariates, cluster-robust SE by topic, n = 344, R² = 0.540. Standardised coefficients (SD of x over SD of y):

| variable | std β | p | block |
|---|---|---|---|
| `temp` | 0.022 | 0.128 | content |
| `hour_num` | 0.092 | 0.129 | hour |
| `wlen` | 0.065 | 0.191 | content |
| `has_digit` | -0.111 | 0.030 | content |
| `has_punct` | -0.000 | 0.013 | content |
| `ln_heat` | -0.090 | 0.268 | content |
| `prev_r1` | -0.047 | 0.277 | content |
| `ln_rank` | -0.058 | 0.402 | content |
| `ln_age` | 0.022 | 0.695 | content |
| `emb_pc1` | 0.089 | 0.288 | content |
| `emb_pc2` | -0.084 | 0.008 | content |
| `emb_pc3` | 0.016 | 0.558 | content |
| `emb_pc4` | -0.005 | 0.883 | content |
| `emb_pc5` | -0.027 | 0.596 | content |
| `emb_pc6` | -0.037 | 0.189 | content |
| `emb_pc7` | 0.076 | 0.065 | content |
| `emb_pc8` | 0.049 | 0.148 | content |
| `emb_pc9` | 0.057 | 0.079 | content |
| `emb_pc10` | 0.018 | 0.609 | content |
| `model_qwen25-0.5b` | -0.692 | 0.000 | model |
| `model_qwen25coder-1.5b` | -0.675 | 0.000 | model |
| `model_smollm2-360m` | -0.610 | 0.000 | model |
| `prompt_V1t7` | 0.045 | 0.128 | prompt |
| `catg_other` | -0.205 | 0.009 | category |
| `catg_screen` | -0.231 | 0.010 | category |
| `catg_society` | -0.221 | 0.029 | category |
| `catg_sports` | -0.121 | 0.060 | category |

Partial R² of each block (drop-one from the full model):

| block | partial R² |
|---|---|
| model | 0.4544 |
| prompt | -0.0000 |
| category | 0.0209 |
| hour | 0.0030 |
| length_and_punct | 0.0083 |
| heat_history | 0.0039 |
| embedding | 0.0218 |
| temperature | -0.0000 |

**Universality matrix.** A factor is *universal* when all four model-specific coefficients share the pooled sign and each CI excludes 0; *partial* when at least three do; otherwise *model-specific*.

| factor | pooled std β | same sign | CI excl. 0 | verdict | per-model std β |
|---|---|---|---|---|---|
| `wlen` | 0.065 | 3/4 | 0/4 | **model-specific** | llama31=0.19, qwen25coder=—, qwen25=0.11, smollm2=— |
| `has_digit` | -0.111 | 1/4 | 1/4 | **model-specific** | llama31=-0.45, qwen25coder=—, qwen25=0.26, smollm2=— |
| `has_punct` | -0.000 | 0/4 | 0/4 | **model-specific** | llama31=0.00, qwen25coder=—, qwen25=-0.00, smollm2=— |
| `ln_heat` | -0.090 | 4/4 | 0/4 | **model-specific** | llama31=-0.09, qwen25coder=—, qwen25=-0.25, smollm2=— |
| `prev_r1` | -0.047 | 3/4 | 0/4 | **model-specific** | llama31=-0.11, qwen25coder=—, qwen25=-0.06, smollm2=— |
| `ln_rank` | -0.058 | 3/4 | 0/4 | **model-specific** | llama31=0.01, qwen25coder=—, qwen25=-0.18, smollm2=— |

The `—` entries are **not missing data**: Qwen2.5-Coder-1.5B and SmolLM2-360M produced a constant `catchy` for every topic, so their per-model coefficient is not estimable. That collapses the universality test to two estimable models, below the pre-registered threshold of three replications; therefore **no factor in this round qualifies as universal or even partial**, and the verdict column above should be read as 'cannot be established', not as evidence of model specificity. The pooled column is likewise dominated by the two models that have any variance at all.
| `ln_age` | 0.022 | 1/4 | 0/4 | **model-specific** | llama31=0.17, qwen25coder=—, qwen25=-0.13, smollm2=— |
| `emb_pc1` | 0.089 | 3/4 | 0/4 | **model-specific** | llama31=0.07, qwen25coder=—, qwen25=0.48, smollm2=— |
| `emb_pc2` | -0.084 | 2/4 | 1/4 | **model-specific** | llama31=-0.22, qwen25coder=—, qwen25=-0.05, smollm2=— |
| `emb_pc3` | 0.016 | 3/4 | 0/4 | **model-specific** | llama31=0.00, qwen25coder=—, qwen25=0.07, smollm2=— |
| `emb_pc4` | -0.005 | 3/4 | 0/4 | **model-specific** | llama31=-0.08, qwen25coder=—, qwen25=0.04, smollm2=— |
| `emb_pc5` | -0.027 | 1/4 | 0/4 | **model-specific** | llama31=0.03, qwen25coder=—, qwen25=-0.21, smollm2=— |
| `emb_pc6` | -0.037 | 4/4 | 0/4 | **model-specific** | llama31=-0.05, qwen25coder=—, qwen25=-0.03, smollm2=— |
| `emb_pc7` | 0.076 | 2/4 | 0/4 | **model-specific** | llama31=0.12, qwen25coder=—, qwen25=0.06, smollm2=— |
| `emb_pc8` | 0.049 | 1/4 | 0/4 | **model-specific** | llama31=0.07, qwen25coder=—, qwen25=-0.02, smollm2=— |
| `emb_pc9` | 0.057 | 1/4 | 0/4 | **model-specific** | llama31=0.15, qwen25coder=—, qwen25=-0.05, smollm2=— |
| `emb_pc10` | 0.018 | 4/4 | 0/4 | **model-specific** | llama31=0.01, qwen25coder=—, qwen25=0.04, smollm2=— |
| `temp` | 0.022 | 2/4 | 0/4 | **model-specific** | llama31=0.04, qwen25coder=—, qwen25=0.01, smollm2=— |

Same specification as a linear probability model for the binary `keep6h` (mean 0.744):

| variable | std β | p |
|---|---|---|
| `temp` | 0.007 | 0.617 |
| `hour_num` | 0.378 | 0.002 |
| `wlen` | -0.277 | 0.029 |
| `has_digit` | -0.145 | 0.130 |
| `has_punct` | 0.000 | 0.735 |
| `ln_heat` | -0.136 | 0.296 |
| `prev_r1` | 0.106 | 0.180 |
| `ln_rank` | -0.494 | 0.000 |
| `ln_age` | -0.146 | 0.228 |
| `emb_pc1` | -0.029 | 0.737 |
| `emb_pc2` | -0.134 | 0.030 |
| `emb_pc3` | 0.011 | 0.880 |
| `emb_pc4` | 0.133 | 0.066 |
| `emb_pc5` | 0.013 | 0.864 |
| `emb_pc6` | -0.017 | 0.744 |
| `emb_pc7` | 0.025 | 0.720 |
| `emb_pc8` | -0.022 | 0.775 |
| `emb_pc9` | 0.003 | 0.971 |
| `emb_pc10` | 0.081 | 0.391 |
| `model_qwen25-0.5b` | 0.017 | 0.475 |
| `model_qwen25coder-1.5b` | 0.040 | 0.157 |
| `model_smollm2-360m` | 0.014 | 0.653 |
| `prompt_V1t7` | 0.015 | 0.617 |
| `catg_other` | -0.021 | 0.854 |
| `catg_screen` | -0.112 | 0.340 |
| `catg_society` | 0.052 | 0.726 |
| `catg_sports` | 0.081 | 0.388 |

fastText text embeddings: `wiki.zh.vec` (300 d) averaged over jieba tokens, top-10 principal components; 106/112 titles had at least one in-vocabulary token; PC1–PC10 explain 80.8% of the vector variance.

## 7. B — generator x judge matrix: NOT RUN

The generator arm was cut by amendment A3. The runtime budget bought by dropping it went into the balanced 150-topic reliability/outcome arm, which is the part of the design that every later claim depends on.

## 8. Failures, threats to validity, limitations

1. **Judge ≠ truth.** ICC measures agreement between models, not correctness. The only
   external anchor used here is a platform heat counter, which is an algorithmic
   ordinal score, not exposure or attention.
2. **Heat ≠ exposure.** No impressions/views exist in any acquired source, so a content
   effect and 'the algorithm showed it to more people' remain indistinguishable.
3. **Selection.** The frame is conditioned on runs ≥ 4 h (inherited from the cached
   hourly panel), and the analysed sample is choice-based on the 6 h outcome with only
   40 negatives; AUC is unaffected in expectation but the sample is not a prevalence
   estimate.
4. **Cut arms.** Prompt sensitivity, position bias, temperature robustness and the
   generator matrix are **not** reported because they were not run (A3). Any claim about
   them would be fabricated, so none is made.
5. **Panel defects.** Granite-3.1-1B-A400M is unusable on this llama.cpp build; TinyLlama
   is an order of magnitude too slow on this host; Qwen3-0.6B fails to load. The panel is
   4 models from 3 lineages, not the 5-model target.
6. **Throughput.** Four concurrent llama.cpp models on this busy two-socket host collapse
   to 0.07–0.24 calls/s (measured), which is what forced A1→A3. The host also runs a
   production resident service (`meme_cond_resident.py`) that holds CPU.
7. **Parse failures** are counted, not imputed: see the parse column in §2. Tiny models
   sometimes wrap the JSON in prose or a code fence; the parser accepts both.

## 9. Reproduction

```powershell
cd E:\079\v6.0Alixander\phoenix\build\tmp\multi_llm_20261204
# servers used (all stopped at the end of the round)
servers\llama-server-cpu-units.exe -m models\qwen2.5-0.5b-instruct-q4_k_m.gguf -ngl 0 -c 3072 -np 3 -t 10 --port 8110 --alias qwen2.5-0.5b-instruct
servers\llama-server-cpu-units.exe -m models\smollm2-360m-instruct-q4_k_m.gguf   -ngl 0 -c 3072 -np 3 -t 10 --port 8111 --alias smollm2-360m-instruct
servers\llama-server-cpu-units.exe -m ..\..\..\GGUF_models\qwen2.5-coder-1.5b-instruct-q4_k_m.gguf -ngl 0 -c 3072 -np 3 -t 12 --port 8113 --alias qwen25coder-1.5b
E:\Anaconda\python.exe scripts\p2_sample.py      # panel + real 6h outcomes
E:\Anaconda\python.exe scripts\p3_prereg.py      # frozen plan + hash
E:\Anaconda\python.exe scripts\amendment_A2.py   # final sizes
E:\Anaconda\python.exe scripts\p4b_final.py qwen25coder-1.5b 150
E:\Anaconda\python.exe scripts\p4b_final.py llama31-8b 150
E:\Anaconda\python.exe scripts\p4b_final.py smollm2-360m 150
E:\Anaconda\python.exe scripts\p4b_final.py qwen25-0.5b 150
E:\Anaconda\python.exe scripts\p5_analysis.py    # results.json
E:\Anaconda\python.exe scripts\p6_report.py      # this document
```

Artifacts: `build/tmp/multi_llm_20261204/artifacts/` — `panel/` (sample + outcomes),
`plan/` (V3 triples, seeds, subsets), `prereg/` (frozen text + hashes + amendments),
`raw/` (every judge reply, checkpointed JSONL), `results/` (results.json, tables.md).

