# Expanded CPU model panel: judge factorial, re-entry probe and same-model transmission

**Round:** v10.1 memetics, 2026-12-11 (Asia/Shanghai). **Status:** run complete as recorded below; pool, prompts, re-entry frame and transmission prompt are the frozen v10.1 instruments. **Constraints honoured:** CPU only, no production restart (gateway 44492 / supervisor 73556 untouched), no `compile.bat`, no `git commit`, no queueing on the production 8B at `:8082`, wall clock inside the 8 h cap, checkpoint every 250 calls. Artifacts under `phoenix/build/tmp/panel_expanded_20261211/`.

> ## ERRATUM (2026-12-12)
>
> **The half-life table in §5 was computed with the wrong retention matcher; its numbers are withdrawn and replaced.** The panel analyser (`pn_analyze.tx_table`) scored a value as retained if its literal was a plain substring of the output (`literal in text`), not with the frozen kind-aware `keep_value` matcher (`build/tmp/ai_memetics_20261205/scripts/tx_analyze.py`). It scored a date written `2026年6月7日` as *lost* and matched the rank digit inside the heat number as *kept*, which biases both the level and the shape of every curve (mean retention bias **+0.226** for Qwen2.5-1.5B). The corrected table (§5, current) re-scores the **same cached ledgers** with the uniform matcher and the frozen estimator.
>
> - **Qwen2.5-1.5B, T=0.7: H = 38.4** generations (was 28.47 in the withdrawn table).
> - **Qwen2.5-0.5B, T=0.7: H = 135.8, finite — not ∞.** The withdrawn `∞` came from the plain matcher flattening the curve and from the slope estimator returning ∞ when the fitted slope crosses zero.
> - **The same 0.5B cell, same seeds and weights, gives H = 14.8 on 250 seeds and H = 135.8 on 20 seeds — a 9× run-to-run gap.** Both are computed with the uniform matcher, so the gap is the identifiability limit of an 8-generation window, not a matcher artefact.
> - **Every H > 20 in this document is a lower bound** on the true half-life; `≥500*` marks right-censored cells (no detectable decay in the window).
> - Full reanalysis, corrected cell table and the family/size refit: [`decay_family_refit_20261211.md`](decay_family_refit_20261211.md) §1.4–§1.5, §3.3 and `build/tmp/decay_family_refit_20261211/results/cell_halflives.csv`.

## 0. Headline

| # | question | answer |
|---|---|---|
| 1 | How wide is the CPU panel? | **7 models, 4 families (Qwen2.5, Llama-3.2, SmolLM2, TinyLlama), 0.36B-7.6B**; Phi-3.5-mini and Llama-3.2-3B loaded but were excluded as instrument-infeasible (see §1.3) |
| 2 | How much data was re-scored? | **16,693 valid calls** across judge core + factorial + re-entry + transmission; full 2,200-pair core on 2 models (Qwen2.5-0.5B, Qwen2.5-1.5B), stratified subsets elsewhere (achieved N in §2) |
| 3 | Did the judges beat chance on real 6 h survival? | accuracy range **0.496-0.549** (chance 0.5); see §3.1 |
| 4 | Position / length bias | pooled position bias -0.080; length bias 0.016 per 10 chars (§3.2) |
| 5 | Re-entry content signal | per-model AUC in §4; **no model beats a history-only learner** (mean ΔAUC -0.018, every CI includes 0) |
| 6 | Same-model transmission half-life | **9.75** (median of the 6 finite cells; range 0.85-135.81) generations at T=0.7 — **corrected**; the 7B is censored (H ≥ 500) and excluded from the median; old value 8.28 / range 1.90-28.47 **[withdrawn]**. All H > 20 are lower bounds; full table §5 |
| 7 | Which effects are universal? | **0/4** declared sign effects replicate in sign across every model with CI excluding 0; **1/4** clear the 70 % majority bar (§6) |

## 1. Panel

| model | family | params_B | quant | bytes_GB | sha256 | licence | load_s |
|---|---|---|---|---|---|---|---|
| SmolLM2-360M | SmolLM2 | 0.360 | Q4_K_M | 0.271 | 2fa3f013dcdd7b99… | Apache-2.0 | 0.500 |
| Qwen2.5-0.5B | Qwen2.5 | 0.490 | Q4_K_M | 0.491 | 74a4da8c9fdbcd15… | Apache-2.0 | 0.900 |
| Llama-3.2-1B | Llama-3.2 | 1.240 | Q4_K_M | 0.808 | 3f5a22426976ab26… | Llama-3.2 Community Licence | 1.300 |
| TinyLlama-1.1B | TinyLlama | 1.100 | Q4_K_M | 0.669 | 9fecc3b3cd76bba8… | Apache-2.0 | 0.500 |
| Qwen2.5-1.5B | Qwen2.5 | 1.540 | Q4_K_M | 1.117 | 6a1a2eb6d15622bf… | Apache-2.0 | 0.900 |
| SmolLM2-1.7B | SmolLM2 | 1.710 | Q4_K_M | 1.056 | decd2598bc2c8ed0… | Apache-2.0 | 2.500 |
| Qwen2.5-7B | Qwen2.5 | 7.620 | Q4_K_M (split 2/2) | 3.993 | dfce12e3862a5283… | Apache-2.0 | 1.300 |


Full SHA-256 values are in `model_hashes.jsonl`; the 7B is a two-part split GGUF and the hash is over part 1 (part 2 is listed in the same file).

### 1.1 What each model ran

| model | core | factorial | reentry | transmission |
|---|---|---|---|---|
| SmolLM2-360M | 400 | 115 | 360 | 320 |
| Qwen2.5-0.5B | 4352 | 148 | 360 | 364 |
| Llama-3.2-1B | 400 | 145 | 360 | 320 |
| TinyLlama-1.1B | 1306 | 143 | 360 | 320 |
| Qwen2.5-1.5B | 4400 | 142 | 360 | 320 |
| SmolLM2-1.7B | 400 | 106 | 360 | 320 |
| Qwen2.5-7B | 317 | 0 | 67 | 128 |

Every model was downloaded/loaded **once**, all four experiments were run against that resident server, then the server was stopped before the next model. Model-resident seconds are in `load_times.jsonl`.

### 1.2 Families and coverage

| family | models | size range (B) |
|---|---|---|
| SmolLM2 | 2 | 0.36-1.71 |
| Qwen2.5 | 3 | 0.49-7.62 |
| Llama-3.2 | 1 | 1.24-1.24 |
| TinyLlama | 1 | 1.10-1.10 |

### 1.3 Measured exclusions (loaded, then dropped)

| model | load | measured decode | reason | sha256 |
|---|---|---|---|---|
| Phi-3.5-mini-instruct Q4_K_M (3.82B, MIT) | OK, 0.9 s | **0.46 tok/s** (2.18 s/token): a 1-token judge call costs minutes | cannot reach usable N inside the cap | `e4165e3a71af97f1…` |
| Llama-3.2-3B-Instruct Q4 (3.21B, Llama-3.2 licence) | OK, 10.9 s | **1.03 tok/s**: first judge calls exceeded 300 s | cannot reach usable N inside the cap | `dde5aa3fc5ffc171…` |

Both are reported as **instrument-cost exclusions, not load or parse failures**; their partial ledgers are quarantined under `ledger/contaminated_20261211/` (they also caught orphan-runner rows, see §7.4) and are not used.

## 2. Design and achieved N

Frozen instruments (unchanged from `judge_factorial_20261209.md` and `transmission_expanded_20261209_prereg.md`): the 2,200-pair pool, the four judge prompts × two formats, and the 60-character retelling prompt with its 4-value retention scorer.

| experiment | factor ranges | achieved |
|---|---|---|
| judge core | strict letter, T=0, both orders, rank deciles 1-10, both boards | 317-4400 calls/model; full pool on 2 models |
| judge factorial | T {0,0.3,0.7,1.0,1.3} × prompts {strict,rationale,short,few-shot-4} × formats {letter,numeric} × orders {AB,BA} | 106-148 calls/model; unparseable (prompt,format) cells skipped after a 24-call prefix |
| re-entry probe | frozen `reentry_{weibo,bili,lzy}_ext.parquet`; 6 h return target rebuilt from `hourly_raw`; 0-100 zero-shot score | 67-360 events/model (extended to ~352 for 6 models) |
| transmission | same-model 8-generation chains, T {0,0.7,1.2,1.5}, seeds decile-balanced | 128-364 calls/model |

### 2.1 Achieved N per model

| model | judge_core | judge_factorial | reentry | transmission | total |
|---|---|---|---|---|---|
| SmolLM2-360M | 400 | 115 | 360 | 320 | 1195 |
| Qwen2.5-0.5B | 4352 | 148 | 360 | 364 | 5224 |
| Llama-3.2-1B | 400 | 145 | 360 | 320 | 1225 |
| TinyLlama-1.1B | 1306 | 143 | 360 | 320 | 2129 |
| Qwen2.5-1.5B | 4400 | 142 | 360 | 320 | 5222 |
| SmolLM2-1.7B | 400 | 106 | 360 | 320 | 1186 |
| Qwen2.5-7B | 317 | 0 | 67 | 128 | 512 |


**Why some core runs are stratified.** The measured clean aggregate through the shared CPU (production `meme_cond_resident.py` alone held 16-24 of 56 threads) ranged from **0.3 to 3.2 calls/s**; a 2,200-pair × 2-order core is 4,400 calls, i.e. 23 min on a free fast model but many hours on the slow-tokenizer models or under production load. The core therefore runs the **full 2,200-pair pool** on the anchor model(s) named in §0/§2.1 and deterministic decile×board stratified subsets on the rest. Subsets are nested in the pool, so every model scores the same instrument with a different N; §3 reports CI that reflect N. The 7B's remaining stages are a **contention truncation** (0.03 calls/s under production load), not a failure.

## 3. Judge results

### 3.1 Per-model accuracy, position and length bias (core cell)

| model | n_calls | n_pairs | accuracy | acc_CI | parse_rate | share_slot_b | position_bias | pos_CI | length_bias_per_10chars | len_CI |
|---|---|---|---|---|---|---|---|---|---|---|
| Llama-3.2-1B | 400 | 200 | 0.500 | [0.452, 0.547] | 1.000 | 0.565 | -0.065 | [-0.113, -0.015] | 0.141 | [0.048, 0.238] |
| Qwen2.5-0.5B | 4352 | 2177 | 0.500 | [0.500, 0.500] | 1.000 | 1.000 | -0.500 | [-0.500, -0.500] | 0.000 | [0.000, 0.000] |
| Qwen2.5-1.5B | 4400 | 2200 | 0.496 | [0.488, 0.503] | 1.000 | 0.927 | -0.427 | [-0.436, -0.419] | -0.030 | [-0.046, -0.015] |
| Qwen2.5-7B | 317 | 161 | 0.549 | [0.473, 0.618] | 1.000 | 0.568 | -0.068 | [-0.101, -0.031] | -0.000 | [-0.113, 0.131] |
| SmolLM2-1.7B | 400 | 200 | 0.500 | [0.500, 0.500] | 1.000 | 0.000 | 0.500 | [0.500, 0.500] | 0.000 | [-0.000, 0.000] |
| SmolLM2-360M | 400 | 200 | 0.500 | [0.500, 0.500] | 1.000 | 0.000 | 0.500 | [0.500, 0.500] | 0.000 | [-0.000, 0.000] |
| TinyLlama-1.1B | 1290 | 651 | 0.502 | [0.500, 0.505] | 1.000 | 1.000 | -0.500 | [-0.500, -0.500] | 0.000 | [0.000, 0.000] |


Position bias = mean P(choose slot A) − 0.5 on the survivor-balanced pool (positive = first-slot preference). Length bias = OLS coefficient on (len(A)−len(B))/10 controlling for whether A is the survivor. CIs are pair-cluster bootstrap (1,000 draws). `share_slot_b` is the fraction of calls that answered B; a value near 1.0 means the model is **constant**, so its position bias is at the −0.5 floor and its length coefficient is not identified — that is a property of the model, not of the parser.

### 3.2 Variance decomposition (pooled factorial)

| term | value |
|---|---|
| calls in pooled factorial | 728 |
| R², main effects + model | 0.0272 |
| R², + model×position interaction | 0.1284 |
| partial R², model×position | **0.1012** |
| partial R², order (position) | 0.0202 |
| partial R², temperature (added last) | 0.0036 |
| partial R², prompt (added last) | 0.0013 |
| partial R², format (added last) | 0.0007 |

Within-model position partial R²: Llama-3.2-1B 0.034, Qwen2.5-0.5B 0.050, Qwen2.5-1.5B 0.281, SmolLM2-1.7B 0.098, SmolLM2-360M 0.151, TinyLlama-1.1B 0.147.

Reading: the design is dominated by **model × position**, not by temperature, prompt or format; position is not a pooled constant but a model-specific sign. The per-model direction is in §3.1.

### 3.3 Factorial cells (achieved, by prompt × format × temperature)

| prompt | format | temperature | models | calls | acc |
|---|---|---|---|---|---|
| fewshot4 | letter | 0.000 | 6 | 48 | 0.542 |
| fewshot4 | letter | 0.300 | 6 | 48 | 0.438 |
| fewshot4 | letter | 0.700 | 6 | 48 | 0.512 |
| fewshot4 | letter | 1.000 | 6 | 48 | 0.507 |
| fewshot4 | letter | 1.300 | 6 | 48 | 0.542 |
| fewshot4 | numeric | 0.000 | 6 | 48 | 0.572 |
| fewshot4 | numeric | 0.300 | 6 | 48 | 0.497 |
| fewshot4 | numeric | 0.700 | 6 | 48 | 0.478 |
| fewshot4 | numeric | 1.000 | 6 | 48 | 0.576 |
| fewshot4 | numeric | 1.300 | 6 | 48 | 0.510 |
| rationale | letter | 0.000 | 6 | 48 | 0.500 |
| rationale | letter | 0.300 | 6 | 48 | 0.442 |
| rationale | letter | 0.700 | 6 | 48 | 0.474 |
| rationale | letter | 1.000 | 6 | 41 | 0.646 |
| rationale | letter | 1.300 | 5 | 19 | 0.317 |
| strict | letter | 0.300 | 4 | 32 | 0.438 |
| strict | letter | 0.700 | 4 | 32 | 0.542 |
| strict | letter | 1.000 | 4 | 32 | 0.463 |
| strict | letter | 1.300 | 4 | 19 | 0.542 |


Cells a model cannot parse are detected on a 24-call prefix (parse rate < 0.25) and the remaining calls are skipped; the per-model achieved table is `results/judge_cells.csv`. No model failed to parse a letter cell outright; the exclusions are numeric cells for the English-only SmolLM2 tokenizers and rationale cells that never emit a final letter.


Per-model prompt comparison at T=0 (letter, mean accuracy over the factorial pair slice):

| model | fewshot4 | rationale |
|---|---|---|
| Llama-3.2-1B | 0.750 | 0.625 |
| Qwen2.5-0.5B | 0.500 | 0.500 |
| Qwen2.5-1.5B | 0.500 | 0.500 |
| SmolLM2-1.7B | 0.500 | 0.375 |
| SmolLM2-360M | 0.500 | 0.500 |
| TinyLlama-1.1B | 0.500 | 0.500 |

## 4. Re-entry / 6 h-survival content probe

| model | n | base_rate | auc_model | AUC_CI | auc_history | delta | d_CI | modal_share | n_distinct |
|---|---|---|---|---|---|---|---|---|---|
| Llama-3.2-1B | 352 | 0.432 | 0.484 | [0.427, 0.538] | 0.548 | -0.065 | [-0.147, 0.016] | 0.503 | 5.000 |
| Qwen2.5-0.5B | 352 | 0.432 | 0.500 | [0.492, 0.508] | 0.543 | -0.043 | [-0.106, 0.016] | 0.994 | 3.000 |
| Qwen2.5-1.5B | 352 | 0.432 | 0.494 | [0.470, 0.524] | 0.553 | -0.060 | [-0.140, 0.005] | 0.935 | 4.000 |
| Qwen2.5-7B | 66 | 0.470 | 0.521 | [0.407, 0.638] | 0.369 | 0.153 | [-0.069, 0.338] | 0.652 | 3.000 |
| SmolLM2-1.7B | 352 | 0.432 | 0.496 | [0.477, 0.513] | 0.551 | -0.055 | [-0.117, 0.005] | 0.972 | 2.000 |
| SmolLM2-360M | 348 | 0.434 | 0.512 | [0.499, 0.525] | 0.550 | -0.038 | [-0.096, 0.014] | 0.980 | 2.000 |


**One model fails the numeric format.** TinyLlama-1.1B returned no parseable 0-100 integer on **359/360** re-entry events (it answers in prose), so it has no re-entry AUC; this is a measured parse failure, not a missing run. All other models parsed >=93% of the extended sample.


Target: the topic is observed again within 6 absolute hours of the at-risk hour (censored unless all six following hours are board-observed), rebuilt from the frozen `hourly_raw` panel. Events are class-balanced by construction; AUC is therefore comparable across models. `auc_history` is a 5-fold out-of-fold logistic learner on the frozen history features (heat, rank, age, momentum, prior runs), i.e. the same information a platform baseline has. Δ is model − history with an event bootstrap CI (400 draws).


**Sample-size lesson (kept in the record).** The first pass scored only ~59 events/model (10 positives + 10 negatives per board) and produced two apparently significant positive deltas — Qwen2.5-1.5B **+0.187** [+0.047, +0.317] and SmolLM2-360M **+0.166** [+0.029, +0.306]. Extending every model to ~352 events removed both: the same cells are now **−0.060** [−0.140, +0.005] and **−0.038** [−0.096, +0.014]. The table above is the extended sample; the 59-event “signal” was small-sample noise, which is why the achieved N is reported everywhere.

Per-board AUC:

| model | board | n | base_rate | auc_model |
|---|---|---|---|---|
| Llama-3.2-1B | bili | 119 | 0.487 | 0.532 |
| Llama-3.2-1B | lzy | 115 | 0.417 | 0.503 |
| Llama-3.2-1B | weibo | 118 | 0.390 | 0.458 |
| Qwen2.5-0.5B | bili | 119 | 0.487 | 0.500 |
| Qwen2.5-0.5B | lzy | 115 | 0.417 | 0.500 |
| Qwen2.5-0.5B | weibo | 118 | 0.390 | 0.500 |
| Qwen2.5-1.5B | bili | 119 | 0.487 | 0.476 |
| Qwen2.5-1.5B | lzy | 115 | 0.417 | 0.522 |
| Qwen2.5-1.5B | weibo | 118 | 0.390 | 0.500 |
| Qwen2.5-7B | bili | 26 | 0.500 | 0.533 |
| Qwen2.5-7B | lzy | 20 | 0.500 | 0.450 |
| Qwen2.5-7B | weibo | 20 | 0.400 | 0.578 |
| SmolLM2-1.7B | bili | 119 | 0.487 | 0.491 |
| SmolLM2-1.7B | lzy | 115 | 0.417 | 0.476 |
| SmolLM2-1.7B | weibo | 118 | 0.390 | 0.521 |
| SmolLM2-360M | bili | 118 | 0.483 | 0.500 |
| SmolLM2-360M | lzy | 113 | 0.425 | 0.523 |
| SmolLM2-360M | weibo | 117 | 0.393 | 0.510 |

## 5. Same-model transmission chains (corrected)

**Corrected 2026-12-12** with the frozen `keep_value` matcher on the same cached panel ledger (see ERRATUM). Retention and verbatim are from `build/tmp/decay_family_refit_20261211/results/tx_cells_merged.csv`; H from `results/cell_halflives.csv`, with the 95 % seed-cluster bootstrap interval recomputed from the cached per-seed matrices (`results/panel_cell_halflives_ci.csv`, 300 draws).

| model | temperature | n_seeds | n_calls | retention_g1 | retention_g5 | retention_g8 | H | H_95%_CI | verbatim |
|---|---|---|---|---|---|---|---|---|---|
| Llama-3.2-1B | 0.000 | 10 | 80 | 1.000 | 1.000 | 1.000 | ≥500* | — | 0.988 |
| Llama-3.2-1B | 0.700 | 10 | 80 | 0.900 | 0.625 | 0.600 | 12.09 | [7.01, 26.91] | 0.600 |
| Llama-3.2-1B | 1.200 | 10 | 80 | 0.825 | 0.375 | 0.275 | 4.73 | [3.21, 8.42] | 0.188 |
| Llama-3.2-1B | 1.500 | 10 | 80 | 0.725 | 0.350 | 0.275 | 5.09 | [2.94, 9.09] | 0.188 |
| Qwen2.5-0.5B | 0.000 | 20 | 91 | 0.975 | 1.000 | 1.000 | ≥500* | — | 0.890 |
| Qwen2.5-0.5B | 0.700 | 20 | 91 | 0.950 | 0.900 | 0.900 | 135.81† | — (LB) | 0.747 |
| Qwen2.5-0.5B | 1.200 | 20 | 91 | 0.975 | 0.800 | 0.800 | 42.93† | — (LB) | 0.527 |
| Qwen2.5-0.5B | 1.500 | 20 | 91 | 0.912 | 0.650 | 0.450 | 6.56 | [2.69, 21.34] | 0.385 |
| Qwen2.5-1.5B | 0.000 | 10 | 80 | 0.975 | 0.975 | 0.975 | ≥500* | — | 0.838 |
| Qwen2.5-1.5B | 0.700 | 10 | 80 | 0.950 | 0.825 | 0.825 | 38.38† | — (LB) | 0.537 |
| Qwen2.5-1.5B | 1.200 | 10 | 80 | 0.950 | 0.750 | 0.725 | 17.84 | [9.71, 47.14] | 0.188 |
| Qwen2.5-1.5B | 1.500 | 10 | 80 | 0.925 | 0.750 | 0.775 | 27.93† | — (LB) | 0.300 |
| Qwen2.5-7B | 0.000 | 4 | 32 | 1.000 | 1.000 | 1.000 | ≥500* | — | 0.875 |
| Qwen2.5-7B | 0.700 | 4 | 32 | 1.000 | 1.000 | 1.000 | ≥500* | — | 0.750 |
| Qwen2.5-7B | 1.200 | 4 | 32 | 1.000 | 1.000 | 1.000 | ≥500* | — | 0.781 |
| Qwen2.5-7B | 1.500 | 4 | 32 | 1.000 | 1.000 | 1.000 | ≥500* | — | 0.812 |
| SmolLM2-1.7B | 0.000 | 10 | 80 | 0.650 | 0.550 | 0.550 | 49.79† | — (LB) | 0.787 |
| SmolLM2-1.7B | 0.700 | 10 | 80 | 0.550 | 0.325 | 0.275 | 7.42 | [3.15, 22.07] | 0.575 |
| SmolLM2-1.7B | 1.200 | 10 | 80 | 0.475 | 0.175 | 0.100 | 3.63 | [1.58, 6.44] | 0.412 |
| SmolLM2-1.7B | 1.500 | 10 | 80 | 0.625 | 0.200 | 0.175 | 4.14 | [2.09, 9.18] | 0.325 |
| SmolLM2-360M | 0.000 | 10 | 80 | 0.400 | 0.300 | 0.250 | 9.38 | [3.93, 36.49] | 0.625 |
| SmolLM2-360M | 0.700 | 10 | 80 | 0.250 | 0.150 | 0.000 | 0.85 | [0.68, 1.55] | 0.362 |
| SmolLM2-360M | 1.200 | 10 | 80 | 0.150 | 0.000 | 0.000 | 0.88 | [0.77, 1.51] | 0.175 |
| SmolLM2-360M | 1.500 | 10 | 80 | 0.250 | 0.000 | 0.000 | 0.97 | [0.88, 1.61] | 0.287 |
| TinyLlama-1.1B | 0.000 | 10 | 80 | 0.600 | 0.600 | 0.600 | ≥500* | — | 0.863 |
| TinyLlama-1.1B | 0.700 | 10 | 80 | 0.450 | 0.125 | 0.025 | 1.70 | [0.67, 3.27] | 0.163 |
| TinyLlama-1.1B | 1.200 | 10 | 80 | 0.450 | 0.000 | 0.025 | 1.30 | [0.64, 24.47] | 0.000 |
| TinyLlama-1.1B | 1.500 | 10 | 80 | 0.500 | 0.050 | 0.050 | 2.00 | [0.62, 4.78] | 0.050 |


Retention = fraction of the seed's four checkable values (topic, rank, heat, date) still present after g generations under the **frozen kind-aware `keep_value` matcher** (a date written `2026年6月7日` counts for `2026-06-07`; heat commas are optional; a rank requires a `第N名`-like context). Half-life = `−ln2 / slope` from an OLS fit of log retention on generations 1-8, retention clipped at 1e-3, right-censored at H = 500. CI = seed-cluster bootstrap (300 draws) over the cached per-seed matrices; `— (LB)` means no usable interval because **H > 20 is a lower bound on an 8-generation window**. `*` = right-censored at H ≥ 500; `†` = H > 20, lower bound. `verbatim` = exact copy of the previous generation's text. Each model is both generator and receiver, so every row is a same-model chain.

Retention by generation at T=0.7 (corrected):

| model | 1.0 | 2.0 | 3.0 | 4.0 | 5.0 | 6.0 | 7.0 | 8.0 |
|---|---|---|---|---|---|---|---|---|
| Llama-3.2-1B | 0.900 | 0.800 | 0.700 | 0.675 | 0.625 | 0.600 | 0.600 | 0.600 |
| Qwen2.5-0.5B | 0.950 | 0.909 | 0.900 | 0.900 | 0.900 | 0.900 | 0.900 | 0.900 |
| Qwen2.5-1.5B | 0.950 | 0.875 | 0.875 | 0.875 | 0.825 | 0.825 | 0.825 | 0.825 |
| Qwen2.5-7B | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |
| SmolLM2-1.7B | 0.550 | 0.400 | 0.400 | 0.325 | 0.325 | 0.275 | 0.275 | 0.275 |
| SmolLM2-360M | 0.250 | 0.200 | 0.175 | 0.150 | 0.150 | 0.050 | 0.000 | 0.000 |
| TinyLlama-1.1B | 0.450 | 0.350 | 0.250 | 0.225 | 0.125 | 0.075 | 0.050 | 0.025 |

### 5.1 [withdrawn] Original §5 table (plain-substring matcher; do not use)

Kept only as an audit trail. Every H and retention value below is **[withdrawn]**; the plain matcher scored Chinese-format dates as lost and rank digits inside the heat number as kept. Use the corrected table above.

| model | temperature | n_seeds | n_calls | retention_g1 | retention_g5 | retention_g8 | hl [withdrawn] | hl_CI [withdrawn] | verbatim | out_len |
|---|---|---|---|---|---|---|---|---|---|---|
| Llama-3.2-1B | 0.000 | 10 | 80 | 1.000 | 1.000 | 1.000 | ∞ [withdrawn] | n/a | 0.988 | 39.650 |
| Llama-3.2-1B | 0.700 | 10 | 80 | 0.875 | 0.575 | 0.550 | 10.53 | [4.98, 31.16] | 0.600 | 33.525 |
| Llama-3.2-1B | 1.200 | 10 | 80 | 0.825 | 0.325 | 0.250 | 4.36 | [2.86, 7.39] | 0.188 | 41.175 |
| Llama-3.2-1B | 1.500 | 10 | 80 | 0.700 | 0.325 | 0.300 | 5.99 | [3.73, 9.82] | 0.188 | 36.425 |
| Qwen2.5-0.5B | 0.000 | 20 | 91 | 0.850 | 1.000 | 1.000 | ∞ [withdrawn] | n/a | 0.890 | 40.154 |
| Qwen2.5-0.5B | 0.700 | 20 | 91 | 0.825 | 0.900 | 0.875 | ∞ [withdrawn] | n/a | 0.747 | 39.022 |
| Qwen2.5-0.5B | 1.200 | 20 | 91 | 0.850 | 0.800 | 0.800 | 232.02 | [22.70, 533.16] | 0.527 | 40.033 |
| Qwen2.5-0.5B | 1.500 | 20 | 91 | 0.775 | 0.650 | 0.425 | 6.93 | [5.87, 48.68] | 0.385 | 39.615 |
| Qwen2.5-1.5B | 0.000 | 10 | 80 | 0.725 | 0.725 | 0.725 | ∞ [withdrawn] | n/a | 0.838 | 39.112 |
| Qwen2.5-1.5B | 0.700 | 10 | 80 | 0.725 | 0.600 | 0.600 | 28.47 | [11.82, 237.03] | 0.537 | 39.675 |
| Qwen2.5-1.5B | 1.200 | 10 | 80 | 0.675 | 0.550 | 0.500 | 19.30 | [8.61, 144.39] | 0.188 | 38.312 |
| Qwen2.5-1.5B | 1.500 | 10 | 80 | 0.725 | 0.575 | 0.575 | 23.42 | [11.42, 81.72] | 0.300 | 38.013 |
| Qwen2.5-7B | 0.000 | 4 | 32 | 1.000 | 1.000 | 1.000 | ∞ [withdrawn] | n/a | 0.875 | 38.000 |
| Qwen2.5-7B | 0.700 | 4 | 32 | 1.000 | 1.000 | 1.000 | ∞ [withdrawn] | n/a | 0.750 | 37.938 |
| Qwen2.5-7B | 1.200 | 4 | 32 | 1.000 | 1.000 | 1.000 | ∞ [withdrawn] | n/a | 0.781 | 38.562 |
| Qwen2.5-7B | 1.500 | 4 | 32 | 1.000 | 1.000 | 1.000 | ∞ [withdrawn] | n/a | 0.812 | 38.406 |
| SmolLM2-1.7B | 0.000 | 10 | 80 | 0.675 | 0.575 | 0.600 | 95.19 | [18.29, 741.12] | 0.787 | 35.300 |
| SmolLM2-1.7B | 0.700 | 10 | 80 | 0.550 | 0.350 | 0.300 | 8.28 | [4.43, 24.97] | 0.575 | 35.862 |
| SmolLM2-1.7B | 1.200 | 10 | 80 | 0.475 | 0.200 | 0.125 | 4.05 | [2.35, 7.30] | 0.412 | 39.638 |
| SmolLM2-1.7B | 1.500 | 10 | 80 | 0.675 | 0.225 | 0.200 | 4.22 | [2.12, 9.38] | 0.325 | 30.825 |
| SmolLM2-360M | 0.000 | 10 | 80 | 0.425 | 0.325 | 0.275 | 10.12 | [4.49, 36.98] | 0.625 | 35.450 |
| SmolLM2-360M | 0.700 | 10 | 80 | 0.275 | 0.175 | 0.025 | 1.90 | [0.72, 5.19] | 0.362 | 32.025 |
| SmolLM2-360M | 1.200 | 10 | 80 | 0.175 | 0.025 | 0.000 | 0.95 | [0.77, 1.51] | 0.175 | 48.638 |
| SmolLM2-360M | 1.500 | 10 | 80 | 0.250 | 0.000 | 0.000 | 0.78 | [0.69, 1.55] | 0.287 | 33.737 |
| TinyLlama-1.1B | 0.000 | 10 | 80 | 0.625 | 0.625 | 0.625 | ∞ [withdrawn] | n/a | 0.863 | 38.100 |
| TinyLlama-1.1B | 0.700 | 10 | 80 | 0.450 | 0.125 | 0.050 | 2.06 | [0.86, 3.86] | 0.163 | 49.737 |
| TinyLlama-1.1B | 1.200 | 10 | 80 | 0.450 | 0.050 | 0.025 | 1.86 | [0.66, 3.76] | 0.000 | 108.900 |
| TinyLlama-1.1B | 1.500 | 10 | 80 | 0.525 | 0.050 | 0.050 | 1.90 | [0.61, 4.41] | 0.050 | 50.000 |

[withdrawn] retention by generation at T=0.7 (plain-substring matcher):

| model | 1.0 | 2.0 | 3.0 | 4.0 | 5.0 | 6.0 | 7.0 | 8.0 |
|---|---|---|---|---|---|---|---|---|
| Llama-3.2-1B | 0.875 | 0.775 | 0.675 | 0.625 | 0.575 | 0.575 | 0.550 | 0.550 |
| Qwen2.5-0.5B | 0.825 | 0.886 | 0.900 | 0.900 | 0.900 | 0.875 | 0.875 | 0.875 |
| Qwen2.5-1.5B | 0.725 | 0.650 | 0.650 | 0.650 | 0.600 | 0.600 | 0.600 | 0.600 |
| Qwen2.5-7B | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |
| SmolLM2-1.7B | 0.550 | 0.425 | 0.425 | 0.350 | 0.350 | 0.300 | 0.300 | 0.300 |
| SmolLM2-360M | 0.275 | 0.225 | 0.200 | 0.175 | 0.175 | 0.075 | 0.025 | 0.025 |
| TinyLlama-1.1B | 0.450 | 0.375 | 0.300 | 0.250 | 0.125 | 0.075 | 0.075 | 0.050 |

## 6. Cross-model universality matrix

An effect is counted **universal** when every model's CI excludes 0 and all signs agree; **majority** requires ≥70% of models on the same sign.

| effect | models | ci_excl0 | positive | negative | universal | majority | pooled_mean |
|---|---|---|---|---|---|---|---|
| accuracy_vs_chance | 7 | 0 | 0 | 0 | False | False | 0.007 |
| length_bias_10ch | 7 | 2 | 1 | 1 | False | False | 0.016 |
| position_bias | 7 | 7 | 2 | 5 | False | True | -0.080 |
| reentry_delta_vs_history | 6 | 0 | 0 | 0 | False | False | -0.018 |


Per-model values and CIs:

| model | accuracy_vs_chance | length_bias_10ch | position_bias | reentry_delta_vs_history | tx_half_life_T0.7 |
|---|---|---|---|---|---|
| Llama-3.2-1B | 0.000 | 0.141 | -0.065 | -0.065 | 12.090 |
| Qwen2.5-0.5B | 0.000 | 0.000 | -0.500 | -0.043 | 135.810† |
| Qwen2.5-1.5B | -0.004 | -0.030 | -0.427 | -0.060 | 38.380† |
| Qwen2.5-7B | 0.049 | -0.000 | -0.068 | 0.153 | ≥500* |
| SmolLM2-1.7B | 0.000 | 0.000 | 0.500 | -0.055 | 7.420 |
| SmolLM2-360M | 0.000 | 0.000 | 0.500 | -0.038 | 0.850 |
| TinyLlama-1.1B | 0.002 | 0.000 | -0.500 |  | 1.700 |


CI per cell is in `results/universality.csv`. **The `tx_half_life_T0.7` column was corrected on 2026-12-12** with the frozen matcher (see ERRATUM): the previously printed values (`inf` for Qwen2.5-0.5B and 7B, 28.470, 10.530, 8.283, 1.896, 2.059) are **[withdrawn]**; `†` = H > 20, lower bound; `*` = right-censored at H ≥ 500.

## 7. Batching / efficiency note

**One load per model, then every task.** Each model was started once (`llama-server`, `-ngl 0`, CPU, private port 8130/8133/8134), its judge core, re-entry probe, judge factorial and all transmission chains (four temperatures × 8 generations, 4-20 seeds per temperature) were run against that process, and only then was the process stopped and the next model loaded. This is the switch-cost minimisation the round asked for; no model was reloaded per experiment.

| model | load_s | calls | load_once_s | per_call_switch_s | saved_h |
|---|---|---|---|---|---|
| SmolLM2-360M | 0.500 | 1195 | 0.500 | 597.500 | 0.166 |
| Qwen2.5-0.5B | 0.900 | 5224 | 0.900 | 4701.600 | 1.306 |
| Llama-3.2-1B | 1.300 | 1225 | 1.300 | 1592.500 | 0.442 |
| TinyLlama-1.1B | 0.500 | 2129 | 0.500 | 1064.500 | 0.296 |
| Qwen2.5-1.5B | 0.900 | 5222 | 0.900 | 4699.800 | 1.305 |
| SmolLM2-1.7B | 2.500 | 1186 | 2.500 | 2965.000 | 0.823 |
| Qwen2.5-7B | 1.300 | 512 | 1.300 | 665.600 | 0.185 |


Measured: **7 loads, 7.9 s total** (mmap, so the number is the server's cold-start; first-token latency is not included). Had the harness reloaded the model for each task, the load cost would have been **4.5 h** at the measured per-model start-up times; the batched harness paid **0.1 min**. The real saving is larger because the OS page cache and the llama.cpp prompt cache stay warm across the model's own tasks (the factorial reuses the same pair titles).

**Throughput.** Clean aggregate through the shared CPU moved between **0.3 and 3.2 calls/s** with production load (the production `meme_cond_resident.py` alone held 16-24 of 56 threads and the production MMLU/ONNX services ran in bursts); the 3.2 calls/s figure is the clean 3-lane measurement, the 0.3 figure is the worst contention window. Measured single-server rates: Qwen2.5-0.5B ~2.0 calls/s, TinyLlama-1.1B ~0.5, Qwen2.5-7B ~0.31 clean / ~0.03 contended. The judge core is prefill-bound (a 170-190-token Chinese prompt at T=0 with a 6-token cap), the transmission stage is decode-bound (56 tokens at T>0), which is why the large models get fewer calls rather than longer cells.

**Cost controls used, all recorded:** (i) deterministic decile×board stratified subsets for the core on the slow models; (ii) a 24-call parseability gate for factorial cells; (iii) generation-major transmission scheduling so a deadline truncation leaves every seed and temperature at the same generation; (iv) three lanes rather than one-per-model after measuring that six resident servers collapse aggregate throughput to ~0.6 calls/s through memory-bandwidth contention.

### 7.4 One instrumentation incident (disclosed)

Killing a lane's supervisor did not kill its `pn_run.py` child on Windows; the orphan kept posting to a port that had been reused by another model, and two runners wrote the same ledger. Detected by ledger row counts that exceeded the server's measured rate; fixed by killing all children, quarantining the three affected ledgers (`ledger/contaminated_20261211/`), de-duplicating the rest by `call_id`, and adding a **server-identity guard** (`/props` model path must match the expected file before any call is written). No affected row enters the analysis.

## 8. Deviations and limitations

1. **Not every model sees all 2,200 pairs.** 2 model(s) do (Qwen2.5-0.5B, Qwen2.5-1.5B); the rest get deterministic stratified subsets (see §2.1). Statistical precision differs by model and is reported per model.

2. **Phi-3.5-mini and Llama-3.2-3B are measured exclusions**, not failures: both load and parse, but decode at 0.46 / 1.03 tok/s on this CPU build.

3. **Transmission seeds are 4-20 per model, not 250.** 250 × 4 temperatures × 8 generations is 8,000 calls per model; at the measured decode rates this is 6-20 h for the panel. Seed counts are reported; CIs are seed-cluster bootstraps and are correspondingly wide for the large models. The 7B's four cells rest on 4 seeds each and support only a censored lower bound (H ≥ 500). **Every half-life in §5 with H > 20 is a lower bound**: the same Qwen2.5-0.5B T=0.7 cell gives H = 14.8 on 250 seeds and 135.8 on 20 seeds — a 9× gap — so an 8-generation window cannot resolve the flattest cells.

4. **Re-entry target** is the 6 h return rebuilt from the frozen hourly panel; the stored frame's own `reentry` column is same-day and is kept only as a cross-check. The sample is class-balanced, so AUC is not the population prevalence.

5. **Model-level parse failure.** TinyLlama-1.1B cannot produce the numeric re-entry score (359/360 no_number) even though it parses the judge letter format at 100%; it is therefore excluded from the re-entry table and kept in the judge/transmission tables. SmolLM2 numeric judge cells also fail the parse gate (see §3.3).

6. **Production coexistence.** `meme_cond_resident.py` (production) used 16-24 of 56 threads throughout, and the production MMLU/ONNX services ran in bursts; the call rates quoted here are under that load, not idle-box numbers.

7. The judge factorial's pooled variance decomposition is on the observed incidence (partial cells), not a complete model×prompt×format population.

8. **The original §5 half-lives used the wrong retention matcher and are withdrawn** (ERRATUM and §5.1). Use the corrected §5 table and [`decay_family_refit_20261211.md`](decay_family_refit_20261211.md) for any half-life claim; no other number in this document depends on the retention matcher.

## 9. Artifacts

| path | content |
|---|---|
| `build/tmp/panel_expanded_20261211/ledger/ledger_<model>.jsonl` | one row per valid call, append-only, fsynced |
| `.../checkpoints/` | 250-call summaries + ledger SHA-256 chain |
| `.../model_hashes.jsonl` | exact file, bytes, SHA-256 per model |
| `.../panel_models.json` | per-model quant, family, licence, task budget |
| `.../load_times.jsonl` | measured cold-start per model |
| `.../results/*.csv`, `summary.json` | every table in this document |
| `.../scripts/pn_run.py`, `pn_lane.py`, `pn_analyze.py`, `pn_doc.py` | runner, lane supervisor, analysis, renderer |

_Generated from the achieved ledgers; numbers are read from `results/summary.json`, not typed by hand._

## 10. Appendix — exact model files and hashes

| model | file | bytes | sha256 |
|---|---|---|---|
| smollm2-360m | `SmolLM2-360M-Instruct-Q4_K_M.gguf` | 270,590,880 | `2fa3f013dcdd7b99f9b237717fa0b12d75bbb89984cc1274be1471a465bac9c2` |
| qwen25-0.5b | `qwen2.5-0.5b-instruct-q4_k_m.gguf` | 491,400,032 | `74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db` |
| llama32-1b | `Llama-3.2-1B-Instruct-Q4_K_M.gguf` | 807,694,368 | `3f5a22426976ab26cfe84dba63c1d08391717abb1af893e10f1b2968d862dcc1` |
| tinyllama-1.1b | `tinyllama-1.1b-chat-v1.0.Q4_K_M.gguf` | 668,788,096 | `9fecc3b3cd76bba89d504f29b616eedf7da85b96540e490ca5824d3f7d2776a0` |
| qwen25-1.5b | `qwen2.5-1.5b-instruct-q4_k_m.gguf` | 1,117,320,736 | `6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e` |
| smollm2-1.7b | `smollm2-1.7b-instruct-q4_k_m.gguf` | 1,055,609,536 | `decd2598bc2c8ed08c19adc3c8fdd461ee19ed5708679d1c54ef54a5a30d4f33` |
| qwen25-7b | `qwen2.5-7b-instruct-q4_k_m-00001-of-00002.gguf` | 3,993,201,344 | `dfce12e3862a5283ccfb88221b48480e58745165de856439950d0f22590580db` |
| qwen25-7b-part2 | `qwen2.5-7b-instruct-q4_k_m-00002-of-00002.gguf` | 689,872,288 | `539cf93f78e887edea1c04e2d7d8cdaca9d01dae9c9025bcb8accbe29df3d72a` |
| phi35-mini | `Phi-3.5-mini-instruct-Q4_K_M.gguf` | 2,393,232,672 | `e4165e3a71af97f1b4820da61079826d8752a2088e313af0c7d346796c38eff5` |
| llama32-3b | `llama32-3b-instruct-q4.gguf` | 2,019,377,376 | `dde5aa3fc5ffc17176b5e8bdc82f587b24b2678c6c66101bf7da77af9f7ccdff` |

All files are license-clear for research use: Qwen2.5 / SmolLM2 / TinyLlama are Apache-2.0, Llama-3.2 is the Llama-3.2 Community Licence, Phi-3.5-mini is MIT. The two excluded models are listed so their hashes are on the record even though they contribute no scores.
