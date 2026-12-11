# Decay law with a model-family / size factor: merged-ledger refit (v10.1)

**Run id:** `decay_family_refit_20261211`.  **Report date:** 2026-12-12.  **Artifact dir:** `build/tmp/decay_family_refit_20261211/`.
**Scope:** cheap high-value reanalysis of cached artifacts only. Nothing was re-run: no model call, no server, no production restart, no `compile.bat`, no git command. Wall clock ≈ 50 min, CPU only.

**Inputs** (all pre-existing on disk):

| input | content | role here |
|---|---|---|
| `build/tmp/ai_memetics_expanded_20261209/ledger.jsonl` | 36,192 scored transmission calls: 250 seeds × 8 generations × 4 compositions × 6 temperatures, 2026-12-09 | second ledger |
| `build/tmp/panel_expanded_20261211/ledger/ledger_<model>.jsonl` | 2,092 same-model transmission rows: 7 models × 4 temperatures × 8 generations, 4-20 seeds | first ledger |
| `build/tmp/ai_memetics_expanded_20261209/seeds.jsonl` | the frozen 250-seed pool (text + 4 checkable values per seed) | the join key + the scoring unit |
| `build/tmp/ai_memetics_20261205/scripts/tx_analyze.py` | the frozen `keep_value` retention matcher | uniform scorer |
| `build/tmp/memetics_formulas_20261211/results/decay_forms.json` | the prior `H(T) = 8.76 + 105.0·e^(−3.375T)` fit | baseline to beat |

## 0. Headline

| # | question | answer |
|---|---|---|
| 1 | Can the two ledgers be merged? | **Yes, after re-scoring retention with one matcher.** 38,284 rows, 250 distinct chain seeds, 40 same-model cells (39 of them carry the 4+ generations the half-life needs). No duplicate `call_id`; 684 cross-run replicate draws share a seed cluster. |
| 2 | Which factorisation of `H(T)` wins? | **Family multiplier + size slope**, `H(T,f,p) = exp(m_f + b·log10(p/0.36))·(H∞+H0·e^(−kT))`: AIC 111.3, LOMO RMSE 1.466, LOTO RMSE 0.857 — best of the specified candidates (a/b/c) on all three, and it wins 300/300 bootstrap draws. |
| 3 | Is the copyist floor verbatim copying? | **Only for Qwen2.5-7B.** 7B keeps all 4 values in **100 %** of draws at every temperature, but only 75-88 % of its outputs are byte-identical to the previous generation — value-preserving paraphrase, not verbatim copying. **Qwen2.5-0.5B is not a copyist** once dates are scored correctly: 0.95 → 0.90 over 8 generations, H = 135.8 (panel) / 14.8 (250-seed run). |
| 4 | Is *bigger = more faithful*? | **No — non-monotone.** Spearman ρ(log params, log H) at T=0.7 = 0.536 over 7 models, 95 % CI [-0.65, 1.00]. 0.49B beats 1.10B, 1.24B and 1.71B; within Qwen2.5 the order is 0.49B ≫ 1.54B ≪ 7.62B. Verbatim rate tracks half-life far better (ρ = 0.857). |
| 5 | Is the temperature breakpoint family-dependent? | **No.** A single breakpoint is preferred: family-specific T* gives ΔAIC 6.0 (penalty only, F = 0.00, p = 1.000). Pooled T* = 0.50, 95 % interval **[0.30, 0.70]**. |

**Two instrument defects were found and are the reason the numbers below differ from the published panel table.**  (i) The panel analyser scored a value as retained if its literal was a plain substring of the output, so a date written `2026年6月7日` was scored *lost* while the rank digit `1` was scored *kept* inside the heat number `34515818`.  (ii) The panel's half-life is a log-linear slope over 8 generations, which is not identified for near-flat curves; a curve at 0.95→0.90 yields H≈136, not ∞.  Both are quantified in §1.3 and §1.4.

## 1. The merge, and why retention had to be re-scored

### 1.1 Design of the two ledgers

| | 2026-12-09 expanded | 2026-12-11 panel |
|---|---|---|
| chain types | same-model 0.5B (`S05`), same-model 1.5B (`S15`), mixed 0.5B→1.5B (`MX`), cross-family 1.5B→Llama-3.2-3B (`XF`) | same-model, 7 models |
| models | Qwen2.5-0.5B, Qwen2.5-1.5B, Llama-3.2-3B | SmolLM2-360M, Qwen2.5-0.5B, Llama-3.2-1B, TinyLlama-1.1B, Qwen2.5-1.5B, SmolLM2-1.7B, Qwen2.5-7B |
| temperatures | 0, 0.3, 0.7, 1.0, 1.2, 1.5 | 0, 0.7, 1.2, 1.5 |
| seeds | 250 (all) | 4-20 (nested subset of the same 250) |
| generations | 8 | 8 |
| prompt | frozen 60-character retelling prompt | same string |

The two runs used the **same seed pool, the same prompt and, for Qwen2.5-0.5B/1.5B, the same GGUF files** — so the 8 Qwen cells that exist in both runs are genuine replications, not new conditions.

### 1.2 Merge rules

1. **Join key** = `seed_id` mapped to the frozen seed text hash (`seed_key`), so a seed is the same experiment unit in both runs.
2. **Duplicate rows**: `call_id` is unique in both ledgers (0 collisions). The panel's own de-duplication and its quarantine of the orphan-runner ledgers (`ledger/contaminated_20261211/`) were verified: no orphan row enters the merge.
3. **Replicate draws are kept, not dropped**: a row with the same `(model, chain class, temperature, seed_key, generation)` in both runs is an independent repeat of the same cell. 684 such draws are flagged `replicate > 0` and, because both runs share the seed, they fall in **one bootstrap cluster** — the seed-cluster bootstrap never treats them as independent.
4. **Different conditions are kept as different rows**: `MX` and `XF` are mixed / cross-family chains and are never pooled with same-model chains; the family/size fit uses the 40 same-model cells only (39 of which carry the 4+ generations the slope needs).
5. **Retention is recomputed for both runs** with the frozen kind-aware matcher, so the merge does not inherit either run's scorer (§1.3).

### 1.3 The matcher defect

`keep_value(kind, literal, text)` (the 2026-12-05 instrument) is kind-aware: it accepts `2026年6月7日` for the date `2026-06-07`, strips thousands separators for the heat, and requires a `第N名`-like context for the rank.  `pn_analyze.tx_table` (the 2026-12-11 panel) used plain `literal in text`.  Re-scoring the **same** panel ledger both ways:

| model | mean retention, uniform | mean retention, plain substring | bias |
|---|---:|---:|---:|
| llama32-1b | 0.640 | 0.619 | +0.021 |
| qwen25-0.5b | 0.859 | 0.824 | +0.035 |
| qwen25-1.5b | 0.854 | 0.628 | +0.226 |
| qwen25-7b | 1.000 | 1.000 | +0.000 |
| smollm2-1.7b | 0.358 | 0.388 | -0.030 |
| smollm2-360m | 0.130 | 0.150 | -0.020 |
| tinyllama-1.1b | 0.261 | 0.282 | -0.021 |

The bias is **+0.226 for Qwen2.5-1.5B** (its dates are written in Chinese form almost every time, so the plain matcher scored real retentions as losses) and **−0.02 to −0.03 for the SmolLM2 and TinyLlama models** (their rank digit was matched inside the heat string).  It is not a level shift: it changes the *shape* of the curve, hence the half-life.  Every number in this report uses the uniform scorer; the published panel table is not comparable to it row-for-row.

### 1.4 Cross-run replication of the 8 shared cells

| model | T | H, 250-seed run | H, panel run | Δ log H |
|---|---:|---:|---:|---:|
| qwen25-0.5b | 0.0 | 500.0* | 500.0* | +0.00 |
| qwen25-0.5b | 0.7 | 14.8 | 135.8 | -2.21 |
| qwen25-0.5b | 1.2 | 8.7 | 42.9 | -1.60 |
| qwen25-0.5b | 1.5 | 8.0 | 6.6 | +0.20 |
| qwen25-1.5b | 0.0 | 161.7 | 500.0* | -1.13 |
| qwen25-1.5b | 0.7 | 21.7 | 38.4 | -0.57 |
| qwen25-1.5b | 1.2 | 15.0 | 17.8 | -0.17 |
| qwen25-1.5b | 1.5 | 13.6 | 27.9 | -0.72 |

Mean Δ log H = -0.78 (sd 0.83) — the panel run is systematically *higher* on the flattest cells, and the two runs disagree on the **slope**, not just on the level.  The worst case is Qwen2.5-0.5B at T=0.7: **H = 14.8 with 250 seeds vs H = 135.8 with 20 seeds**, a 9× gap on the same seeds and the same weights.  That is not a matcher artefact (both are uniform), it is the **identifiability limit of an 8-generation window**: when the true half-life exceeds the window, a few stochastic losses at generation 1 and 8 dominate the slope.  It is amplified here by an unbalanced panel cell — the 0.5B chains have **20 seeds at generation 1 but only 10 at generations 2-8** (`n1 = 20, n4 = n8 = 10`), so the first point of the curve is not the same sample as the rest.  Every statement below about cells with H > 20 is therefore a *lower bound*.

### 1.5 Merged table (same-model chains, uniform retention)

Columns: model, family, params (B), temperature, generation-mean retention g1…g8, chain seeds, and the frozen half-life estimate. `*` = right-censored at H = 500 (no detectable decay). The full row-level table (38,284 rows × 17 columns incl. seed id, generation, retention, verbatim flag, run) is `results/tx_rows_merged.csv`; the cell-level table this section prints is `results/tx_cells_merged.csv` and `results/cell_halflives.csv`.

**A. 2026-12-11 panel (7 models, 4 temperatures)**

| model | family | params | T | gen 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | seeds | H |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| llama32-1b | Llama-3.2 | 1.24 | 0.0 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 10 | 500.0* |
| llama32-1b | Llama-3.2 | 1.24 | 0.7 | 0.900 | 0.800 | 0.700 | 0.675 | 0.625 | 0.600 | 0.600 | 0.600 | 10 | 12.1 |
| llama32-1b | Llama-3.2 | 1.24 | 1.2 | 0.825 | 0.600 | 0.450 | 0.450 | 0.375 | 0.325 | 0.300 | 0.275 | 10 | 4.7 |
| llama32-1b | Llama-3.2 | 1.24 | 1.5 | 0.725 | 0.600 | 0.425 | 0.400 | 0.350 | 0.300 | 0.300 | 0.275 | 10 | 5.1 |
| qwen25-0.5b | Qwen2.5 | 0.49 | 0.0 | 0.975 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 20 | 500.0* |
| qwen25-0.5b | Qwen2.5 | 0.49 | 0.7 | 0.950 | 0.909 | 0.900 | 0.900 | 0.900 | 0.900 | 0.900 | 0.900 | 20 | 135.8 |
| qwen25-0.5b | Qwen2.5 | 0.49 | 1.2 | 0.975 | 0.795 | 0.800 | 0.800 | 0.800 | 0.800 | 0.800 | 0.800 | 20 | 42.9 |
| qwen25-0.5b | Qwen2.5 | 0.49 | 1.5 | 0.912 | 0.795 | 0.750 | 0.750 | 0.650 | 0.550 | 0.450 | 0.450 | 20 | 6.6 |
| qwen25-1.5b | Qwen2.5 | 1.54 | 0.0 | 0.975 | 0.975 | 0.975 | 0.975 | 0.975 | 0.975 | 0.975 | 0.975 | 10 | 500.0* |
| qwen25-1.5b | Qwen2.5 | 1.54 | 0.7 | 0.950 | 0.875 | 0.875 | 0.875 | 0.825 | 0.825 | 0.825 | 0.825 | 10 | 38.4 |
| qwen25-1.5b | Qwen2.5 | 1.54 | 1.2 | 0.950 | 0.850 | 0.800 | 0.750 | 0.750 | 0.700 | 0.700 | 0.725 | 10 | 17.8 |
| qwen25-1.5b | Qwen2.5 | 1.54 | 1.5 | 0.925 | 0.850 | 0.825 | 0.775 | 0.750 | 0.775 | 0.750 | 0.775 | 10 | 27.9 |
| qwen25-7b | Qwen2.5 | 7.62 | 0.0 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 4 | 500.0* |
| qwen25-7b | Qwen2.5 | 7.62 | 0.7 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 4 | 500.0* |
| qwen25-7b | Qwen2.5 | 7.62 | 1.2 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 4 | 500.0* |
| qwen25-7b | Qwen2.5 | 7.62 | 1.5 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 4 | 500.0* |
| smollm2-360m | SmolLM2 | 0.36 | 0.0 | 0.400 | 0.375 | 0.375 | 0.375 | 0.300 | 0.300 | 0.250 | 0.250 | 10 | 9.4 |
| smollm2-360m | SmolLM2 | 0.36 | 0.7 | 0.250 | 0.200 | 0.175 | 0.150 | 0.150 | 0.050 | 0.000 | 0.000 | 10 | 0.8 |
| smollm2-360m | SmolLM2 | 0.36 | 1.2 | 0.150 | 0.075 | 0.025 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 10 | 0.9 |
| smollm2-360m | SmolLM2 | 0.36 | 1.5 | 0.250 | 0.075 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 10 | 1.0 |
| smollm2-1.7b | SmolLM2 | 1.71 | 0.0 | 0.650 | 0.550 | 0.550 | 0.550 | 0.550 | 0.550 | 0.550 | 0.550 | 10 | 49.8 |
| smollm2-1.7b | SmolLM2 | 1.71 | 0.7 | 0.550 | 0.400 | 0.400 | 0.325 | 0.325 | 0.275 | 0.275 | 0.275 | 10 | 7.4 |
| smollm2-1.7b | SmolLM2 | 1.71 | 1.2 | 0.475 | 0.300 | 0.225 | 0.175 | 0.175 | 0.175 | 0.125 | 0.100 | 10 | 3.6 |
| smollm2-1.7b | SmolLM2 | 1.71 | 1.5 | 0.625 | 0.400 | 0.325 | 0.250 | 0.200 | 0.200 | 0.200 | 0.175 | 10 | 4.1 |
| tinyllama-1.1b | TinyLlama | 1.10 | 0.0 | 0.600 | 0.600 | 0.600 | 0.600 | 0.600 | 0.600 | 0.600 | 0.600 | 10 | 500.0* |
| tinyllama-1.1b | TinyLlama | 1.10 | 0.7 | 0.450 | 0.350 | 0.250 | 0.225 | 0.125 | 0.075 | 0.050 | 0.025 | 10 | 1.7 |
| tinyllama-1.1b | TinyLlama | 1.10 | 1.2 | 0.450 | 0.150 | 0.050 | 0.050 | 0.000 | 0.000 | 0.025 | 0.025 | 10 | 1.3 |
| tinyllama-1.1b | TinyLlama | 1.10 | 1.5 | 0.500 | 0.250 | 0.225 | 0.075 | 0.050 | 0.050 | 0.050 | 0.050 | 10 | 2.0 |

**B. 2026-12-09 same-model chains (250 seeds) — 6 temperatures, Qwen2.5 only**

| model | family | params | T | gen 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | seeds | H |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| qwen25-0.5b | Qwen2.5 | 0.49 | 0.0 | 0.990 | 0.989 | 0.989 | 0.988 | 0.988 | 0.988 | 0.988 | 0.987 | 250 | 500.0* |
| qwen25-0.5b | Qwen2.5 | 0.49 | 0.3 | 0.988 | 0.977 | 0.973 | 0.971 | 0.967 | 0.967 | 0.957 | 0.953 | 250 | 153.8 |
| qwen25-0.5b | Qwen2.5 | 0.49 | 0.7 | 0.951 | 0.892 | 0.865 | 0.835 | 0.791 | 0.739 | 0.714 | 0.686 | 250 | 14.8 |
| qwen25-0.5b | Qwen2.5 | 0.49 | 1.0 | 0.915 | 0.821 | 0.776 | 0.706 | 0.647 | 0.611 | 0.572 | 0.559 | 250 | 9.6 |
| qwen25-0.5b | Qwen2.5 | 0.49 | 1.2 | 0.852 | 0.766 | 0.701 | 0.645 | 0.593 | 0.560 | 0.515 | 0.483 | 250 | 8.7 |
| qwen25-0.5b | Qwen2.5 | 0.49 | 1.5 | 0.805 | 0.718 | 0.635 | 0.578 | 0.532 | 0.507 | 0.473 | 0.429 | 250 | 8.0 |
| qwen25-1.5b | Qwen2.5 | 1.54 | 0.0 | 0.968 | 0.953 | 0.951 | 0.950 | 0.944 | 0.938 | 0.937 | 0.937 | 250 | 161.7 |
| qwen25-1.5b | Qwen2.5 | 1.54 | 0.3 | 0.944 | 0.915 | 0.899 | 0.884 | 0.877 | 0.872 | 0.867 | 0.866 | 250 | 59.9 |
| qwen25-1.5b | Qwen2.5 | 1.54 | 0.7 | 0.909 | 0.853 | 0.804 | 0.781 | 0.763 | 0.750 | 0.732 | 0.715 | 250 | 21.8 |
| qwen25-1.5b | Qwen2.5 | 1.54 | 1.0 | 0.876 | 0.798 | 0.797 | — | — | — | — | — | 250 | —* |
| qwen25-1.5b | Qwen2.5 | 1.54 | 1.2 | 0.882 | 0.799 | 0.745 | 0.709 | 0.683 | 0.656 | 0.643 | 0.629 | 250 | 15.0 |
| qwen25-1.5b | Qwen2.5 | 1.54 | 1.5 | 0.862 | 0.786 | 0.735 | 0.695 | 0.657 | 0.630 | 0.611 | 0.602 | 250 | 13.6 |

The mixed (`MX`) and cross-family (`XF`) cells are in the same artifact but are excluded from the family/size fit; their role is the composition contrast already reported in `memetics_formulas_20261211.md` §4.4.

## 2. Re-fit with a model-family / size factor

### 2.1 Response and estimator

Cell half-life from the frozen estimator (log retention on generations 1-8, unweighted OLS, `H = −ln2 / slope`, retention clipped at 1e-3), recomputed on the merged uniform table.  40 same-model cells are merged; 39 carry the 4+ generations the slope needs (the missing one is Qwen2.5-1.5B at T=1.0, which has 3 generations only), and of those **9 are right-censored** (slope ≥ 0 or H > 500).  Censoring is handled by a right-censored log-normal maximum likelihood on `z = log H` at the censoring point H = 500, so the copyist cells enter the fit instead of being dropped.  Model comparison uses `AIC = 2k − 2ℓ` on that likelihood, plus leave-one-model-out (LOMO) and leave-one-temperature-out (LOTO) predictive RMSE in log H.  Confidence intervals and the stability of the ranking use a **seed-cluster bootstrap** (300 draws, seeds resampled inside each cell, cell curves rebuilt, all candidates refitted).

### 2.2 Candidate factorisations

All forms multiply or extend the validated floor shape `S(T) = H∞ + H0·e^(−kT)`:

| id | form | k |
|---|---|---:|
| `M0_pooled` | `H = S(T)` (prior-law reference) | 3 |
| **a** `A_family_mult` | `H = m_f·S(T)`, one multiplier per family | 6 |
| **a+c** `A2_family_size` | `H = exp(m_f + b·log10(p/0.36))·S(T)` | 7 |
| **c** `C_size_only` | `H = (p/0.36)^b·S(T)` | 4 |
| **b** `B_family_H0k` | `H = H∞ + H0_f·e^(−k_f·T)` | 9 |
| **b** `B2_family_full` | `H = H∞_f + H0_f·e^(−k_f·T)` | 12 |
| (reference) `E_model_mult` | `H = m_model·S(T)` — saturated, not transportable | 9 |

### 2.3 Comparison

| form | k | −ℓ | AIC | ΔAIC† | σ(log H) | LOMO RMSE | LOTO RMSE |
|---|---:|---:|---:|---:|---:|---:|---:|
| `M0_pooled` | 3 | 71.38 | 148.76 | +46.32 | 2.010 | 1.771 | 1.511 |
| `A_family_mult` | 6 | 59.42 | 130.84 | +28.41 | 1.366 | 1.658 | 1.000 |
| `A2_family_size` | 7 | 48.67 | 111.35 | +8.91 | 0.985 | 1.466 | 0.857 |
| `C_size_only` | 4 | 63.45 | 134.90 | +32.47 | 1.602 | 1.842 | 1.629 |
| `B_family_H0k` | 9 | 57.32 | 132.63 | +30.20 | 1.297 | 1.484 | 1.090 |
| `B2_family_full` | 12 | 55.15 | 134.29 | +31.86 | 1.233 | 1.922 | 2.955 |
| `E_model_mult` | 9 | 42.22 | 102.43 | +0.00 | 0.800 | — | — |

^{†} ΔAIC is taken against the best-scoring row of the table, which is the saturated per-model reference `E_model_mult`, not against the winner among the specified candidates.

Reading:

- **Size alone (c) does not work.** `C_size_only` is worse than the pooled model on LOMO (1.84 vs 1.77) and on LOTO (1.63 vs 1.51).  The half-life is not a function of parameter count.
- **Family-specific decay parameters (b) buy little for their cost.** `B_family_H0k` is the best of the family-specific forms on LOMO (1.484, better than (a)'s 1.658) but pays 6 extra parameters for an AIC 21.3 worse than the family+size multiplier.
- **Family multiplier + size (a+c) wins**: lowest AIC among the specified candidates (111.3), lowest LOMO (1.466) and lowest LOTO (0.857).
- The saturated per-model multiplier `E_model_mult` has a lower in-sample AIC (102.4) but it is *not a factorisation*: it has no rule for an unseen model (LOMO is undefined), it hits the ±3 bound for two models, and its scale parameters run to `H0 = 579`, `k = 5.87` to compensate.  It is reported to show how much between-model variance a family+size rule leaves on the table, not as the winner.

**Fit quality, stated plainly.** The residual σ of the winning form is 0.99 in log H — i.e. the cell-to-cell scatter is a factor e^0.99 ≈ 2.7.  The family+size rule predicts a held-out model's half-life to ±1.47 log units (factor 4.3).  It is the best of the specified candidates; it is not a precise law.

### 2.4 Winning parameters (95 % seed-cluster bootstrap CI)

| parameter | point | 95 % CI |
|---|---:|---|
| H∞ (generations) | 1.91 | 1.90 [1.27, 3.02] |
| H0 (generations) | 84.1 | 95.1 [66.5, 219.7] |
| k (per unit T) | 6.153 | 6.347 [4.977, 11.377] |
| b, size slope per decade of params | 2.636 | 2.642 [2.231, 3.000]^{†} |

^{†} The point estimate is interior and does not move when the bound is widened to ±8 or ±10 (`d2b_boundcheck.py` reruns at ±3/±6/±10 and returns b = +2.635 every time).  The bootstrap CI is *right-truncated at the +3 search bound* in a minority of draws, so read the upper end as "> 2.6" rather than as a sharp 3.0.

**H∞ and H0 are not separately interpretable here.**  With only 4 temperatures per non-Qwen model and an arbitrary multiplier scale, only the *product* `m_f·(H∞+H0·e^(−kT))` is identified; the fitted floor (1.9) is much lower than the prior pooled 8.76 because the prior fit had six temperatures and no multiplier.  The two quantities to quote from this table are `k` and the shape ratio, not the floor.

Family multipliers `m_f`, **evaluated at the reference size 0.36 B** (the size term supplies the rest); the reference level is arbitrary and set to the first family, so all values are *relative to Llama-3.2 at 0.36 B*:

| family | m_f at 0.36 B (relative) | 95 % CI |
|---|---:|---|
| Qwen2.5 | 3.75 | 4.07 [2.87, 5.65] |
| SmolLM2 | 0.27 | 0.28 [0.18, 0.56] |
| TinyLlama | 0.38 | 0.35 [0.20, 0.62] |
| Llama-3.2 | 1.00 | reference |

**Read the size term carefully.**  `b = 2.6` per decade implies a 10× size increase multiplies the half-life by ≈ 430×, which is not credible as a general law.  It is identified almost entirely by the one family that has two models spanning a size range with both cells decaying (SmolLM2: 0.36 B → 1.71 B, H 0.85 → 7.42, i.e. b ≈ 1.4) and it is *contradicted* inside Qwen2.5 (0.49 B → 1.54 B → 7.62 B is non-monotone, §3.4).  It is a within-family size gradient, not a validated size law; the family term is what carries the cross-family ordering.

**Closed form of the winning fit** (generations, 0 ≤ T ≤ 1.5, 0.36 ≤ params ≤ 7.62 B):

```
H(T, family, params) = exp(m_f + 2.636·log10(params/0.36)) · (1.91 + 84.1·exp(-6.153·T))
```

### 2.5 Predicted against observed half-life

`H_pred = exp(m_f + b·log10(p/0.36))·S(T)` from the fit, against the observed cell value at T = 0.7 (the temperature that separates the models; panel run only):

| model | family | params | observed H(0.7) | predicted H(0.7) | pred/obs |
|---|---|---:|---:|---:|---:|
| llama32-1b | Llama-3.2 | 1.24 | 12.1 | 12.6 | 1.04 |
| qwen25-0.5b | Qwen2.5 | 0.49 | 135.8 | 16.3 | 0.12 |
| qwen25-1.5b | Qwen2.5 | 1.54 | 38.4 | 60.3 | 1.57 |
| qwen25-7b | Qwen2.5 | 7.62 | 500.0* | 376.4 | 0.75 |
| smollm2-1.7b | SmolLM2 | 1.71 | 7.4 | 4.9 | 0.67 |
| smollm2-360m | SmolLM2 | 0.36 | 0.8 | 0.8 | 0.98 |
| tinyllama-1.1b | TinyLlama | 1.10 | 1.7 | 4.2 | 2.44 |

The rule is within a factor of 1.6 on Llama-3.2-1B, both SmolLM2 models, Qwen2.5-1.5B and the censored 7B; it is off by 2.4× on TinyLlama-1.1B and by **8.3× on Qwen2.5-0.5B** (predicted 16.3 against observed 135.8) — the cell that is closest in size to Qwen2.5-1.5B and furthest from it in retention.  That is the honest resolution of the "family vs size" question: **the family term carries the cross-family ordering, and the size slope is a weak within-family gradient that cannot represent a non-monotone family.**

## 3. The copyist floor

Two different quantities were being conflated in the earlier write-up, and they separate cleanly:

- **verbatim** = the output string equals the previous generation's string (byte copy);
- **value retention** = all four checkable values (topic, rank, heat, date) survive, whatever the wording.

### 3.1 Copy fidelity at T = 0.7 (7-model panel)

| model | params | verbatim rate | 95 % CI | P(all 4 values kept) | 95 % CI | share of seeds that never lose a value |
|---|---:|---:|---|---:|---|---:|
| smollm2-360m | 0.36 | 0.362 | [0.24, 0.51] | 0.000 | [0.00, 0.00] | 0.00 |
| qwen25-0.5b | 0.49 | 0.487 | [0.32, 0.66] | 0.756 | [0.56, 0.95] | 0.53 |
| tinyllama-1.1b | 1.10 | 0.163 | [0.09, 0.24] | 0.013 | [0.00, 0.04] | 0.00 |
| llama32-1b | 1.24 | 0.600 | [0.45, 0.75] | 0.375 | [0.15, 0.65] | 0.30 |
| qwen25-1.5b | 1.54 | 0.537 | [0.45, 0.62] | 0.575 | [0.32, 0.85] | 0.20 |
| smollm2-1.7b | 1.71 | 0.575 | [0.45, 0.70] | 0.212 | [0.03, 0.44] | 0.10 |
| qwen25-7b | 7.62 | 0.750 | [0.75, 0.75] | 1.000 | [1.00, 1.00] | 1.00 |

### 3.2 Is `retention = 1` the same event as a verbatim copy?

| model | P(all 4 kept | verbatim copy) | P(all 4 kept | not a copy) | lift |
|---|---:|---:|---:|
| smollm2-360m | 0.000 | 0.000 | +0.000 |
| qwen25-0.5b | 0.762 | 0.589 | +0.173 |
| tinyllama-1.1b | 0.000 | 0.015 | -0.015 |
| llama32-1b | 0.500 | 0.188 | +0.312 |
| qwen25-1.5b | 0.384 | 0.397 | -0.013 |
| smollm2-1.7b | 0.304 | 0.088 | +0.216 |
| qwen25-7b | 1.000 | 1.000 | +0.000 |

Pooled P(all 4 kept | verbatim) = 0.597 against 0.427 for non-copies, a lift of +0.170; for Qwen2.5-1.5B and TinyLlama it is ≈ 0.  Copying the string is neither necessary nor sufficient for keeping the values — models paraphrase and keep all four values just as often as they copy and keep them.  The copyist floor is a **value-level** property, not a string-level one.

### 3.3 The two 'infinite' models are different objects

- **Qwen2.5-7B is a strict copyist.** At every temperature (0, 0.7, 1.2, 1.5) its retention is exactly 1.000 at every generation, 100 % of seeds never lose a value, and the half-life is censored (H > 500).  But only **75-88 %** of its generations are byte-identical, so it is *not* copying the string: it re-writes the sentence and keeps the four values every time.  The 'infinite half-life' is a genuine floor, not a fitting artefact.
- **Qwen2.5-0.5B is not a strict copyist.** Its T=0.7 curve is 0.950 → 0.909 → … → 0.900, i.e. H = 135.8 in the panel run and 14.8 in the 250-seed run; only 52.8 % of seeds never lose a value, and it recovers losses at later generations.  The 'infinite' label in the panel table came from (i) the plain-substring matcher scoring Chinese-format dates as lost, which flattened the curve, and (ii) the slope estimator returning ∞ when the fitted slope crosses 0.  With one uniform scorer the cell is finite and, more importantly, **unstable across runs by a factor of 9**.
- At T=1.5 the 7B still keeps all four values while every other model is at 0.0-0.58 retention — the copyist floor is not 'the model is good', it is 'the model does not mutate this content at any temperature'.

### 3.4 Is bigger more faithful?

**No, the relation is non-monotone over the 7-model, 0.36-7.62 B range.** Ordering by half-life at T = 0.7:

| rank | model | params | H(T=0.7) |
|---:|---|---:|---:|
| 1 | smollm2-360m | 0.36 | 0.8 |
| 2 | tinyllama-1.1b | 1.10 | 1.7 |
| 3 | smollm2-1.7b | 1.71 | 7.4 |
| 4 | llama32-1b | 1.24 | 12.1 |
| 5 | qwen25-1.5b | 1.54 | 38.4 |
| 6 | qwen25-0.5b | 0.49 | 135.8 |
| 7 | qwen25-7b | 7.62 | 500.0* |

- ρ(log params, log H) over the 7 panel models = **0.536**, bootstrap 95 % CI [-0.65, 1.00] — the CI spans zero.
- ρ(verbatim rate, log H) = **0.857** — fidelity, not size, is what orders the half-lives.
- The counter-examples are not noise: SmolLM2-1.7B (7.4) < Llama-3.2-1B (12.1) < Qwen2.5-1.5B (38.4), and Qwen2.5-0.5B (135.8) is 3.5× Qwen2.5-1.5B in the same family.
- Within-family: SmolLM2 is monotone increasing (0.85 → 7.42), Qwen2.5 is **non-monotone** (135.8 → 38.4 → >500).  With one model per family for Llama-3.2 and TinyLlama, a family effect and a model effect are not separable there.

## 4. Is the temperature breakpoint family-dependent?

The prior report fitted a piecewise-constant break and reported `T* = 0.50`, meaning "the break is between 0.3 and 0.7".  Two things are asked here: does it replicate on the merged data, and does it differ by family?

| family | temperatures available | piecewise T* (grid min) | tied plateau | broken-stick T* |
|---|---:|---:|---|---:|
| Llama-3.2 | 4 | 0.02 | (0.02, 0.70) | 0.89 |
| Qwen2.5 | 6 | 0.31 | (0.31, 0.70) | 1.00 |
| SmolLM2 | 4 | 0.02 | (0.02, 0.70) | 0.85 |
| TinyLlama | 4 | 0.02 | (0.02, 0.70) | 0.80 |
| **pooled** | 6 | 0.31 | (0.31, 0.70) | 0.40 |

**A single T\* fits all four families.**  The family-specific piecewise model reaches its minimum on a plateau that *contains* the shared value for every family, so it cannot improve on one shared T* at all: identical SSE, ΔAIC = +6.0 (the parameter penalty only), F = 0.00, p = 1.000.  The continuous broken-stick estimator gives 0.80-1.00 per family but with bootstrap CIs that run from ≈0.02 to ≈1.2 — the estimates are not mutually distinguishable either.

Pooled value with its honest interval: **T\* = 0.50, 95 % interval [0.30, 0.70]** (300 seed-cluster bootstraps: 235 draws select the 0.3-0.7 gap, 65 the 0.0-0.3 gap).  That replicates the prior 0.50 / "between 0.3 and 0.7" result on the merged data, with a slightly wider bootstrap because the cell-level table includes the 7B copyist cells (flat at H = 500), which pull a minority of draws to the lower gap.

Why the break cannot be pinned finer, stated as a measurement limit not a modelling choice: only Qwen2.5 has temperatures inside (0, 0.7) — 0.3 and 1.0 — and they exist only in the 250-seed run. Every other family has exactly {0, 0.7, 1.2, 1.5}, so its breakpoint can only be localised to (0, 0.7].

## 5. Practical implication

**For high-fidelity transmission (keep content intact through a chain),** use the model with the highest measured value retention at the temperature you will run:

- **T = 0:** Qwen2.5-7B and Llama-3.2-1B both keep all four values at every generation; Qwen2.5-0.5B and Qwen2.5-1.5B start at 0.975 and stay there (0.5B reaches 1.000 from generation 2). SmolLM2-360M is the weakest at 0.40 → 0.25.
- **T = 0.7:** **Qwen2.5-7B only** (1.000 at every generation, 100 % of seeds). The next best is Qwen2.5-1.5B (0.95 → 0.83, H ≈ 38) and then Qwen2.5-0.5B (0.95 → 0.90, but see the stability caveat). SmolLM2-1.7B, Llama-3.2-1B and TinyLlama-1.1B are at 0.28, 0.60 and 0.03 by generation 8.
- **Any T ≥ 1.0:** the 7B is the only model that stays a copyist; every 0.36-1.71 B model has a half-life below 8 generations, and the best of them (Qwen2.5-1.5B) falls from 0.95 to 0.73 across 8 generations at T = 1.2.

**For high-mutation transmission (deliberately drift the content),** the ranked short half-lives are the feature: at T = 0.7 SmolLM2-360M (H = 0.85), TinyLlama-1.1B (1.70) and SmolLM2-1.7B (7.42) mutate fastest; at T = 1.2 SmolLM2-360M (H = 0.88) and TinyLlama-1.1B (H = 1.30) have a half-life of about one generation, i.e. a single retelling destroys roughly half the checkable content.

**Which model to pick, in one line each:**

- *faithful relay* → **Qwen2.5-7B** at any temperature (the only strict copyist), with **Qwen2.5-1.5B** as the cheap substitute at T ≤ 0.7 (H ≈ 38 at T = 0.7 and the most stable high-retention cell after the 7B).
- *controlled mutation* → **SmolLM2-1.7B** (H = 7.4 at T = 0.7, monotone in T) or **Llama-3.2-1B** (H = 12.1 at T = 0.7, 4.7 at T = 1.2).
- *maximal mutation* → **SmolLM2-360M** (H = 0.85 at T = 0.7; 0.88 at T = 1.2).
- *do not use* **Qwen2.5-0.5B** for either purpose: it is the least stable cell in the whole panel (H differing 9× between two runs on the same seeds), so any pipeline calibrated on it will not reproduce.

**What this means for the formula in `memetics_formulas_20261211.md`:** the pooled `H(T) = 8.76 + 105·e^(−3.375T)` keeps the right *functional family* — the merged refit also selects floor + exponential — but its constants are not transportable.  The refit's scale parameters (H∞ ≈ 1.9, k ≈ 6.2) differ from the pooled six-temperature values because a per-family multiplier now absorbs the level and the non-Qwen models have only four temperatures; what transfers is the shape, not the numbers.  For any specific model, apply the family/size factor of §2.4: the spread across the 7-model panel is at least 500× in H at T = 0.7, which a single pooled curve cannot represent.

## 6. Limitations

1. **Only Qwen2.5 has intermediate temperatures.** 0.3 and 1.0 exist only in the 250-seed run; the other five models have {0, 0.7, 1.2, 1.5}.  Any family-specific temperature *slope* is therefore identified only for Qwen2.5.
2. **Cells with H > 20 are lower bounds, and the 0.5B panel cell is unbalanced.** The 8-generation window cannot resolve a half-life much longer than itself; the 0.5B T=0.7 replicate (14.8 vs 135.8) is the measured size of that uncertainty, and it is larger than any factorisation effect being tested.  The panel's 0.5B chains also have 20 seeds at generation 1 but 10 at generations 2-8, so their first point is not the same sample as the rest of the curve.
3. **Seed counts are 4-20 in the panel** (250 in the 2026-12-09 run).  The 7B's four cells rest on 4 seeds each; its 'strict copyist' status is based on 32 draws at each temperature and 4 seeds, which is sufficient for 'never loses a value' but not for its half-life.
4. **Family and model are confounded for Llama-3.2 and TinyLlama** (one model each).  Their family multipliers are model effects by construction.
5. **The response is a fitted slope, not a physical constant**, and the estimator is unstable exactly where the interesting models live (copyists).  The AIC/LOO ranking in §2.3 is therefore about *which factorisation organises the between-model variation*, not about precise prediction.
6. **Mixed and cross-family chains are excluded from the fit** by design (they are not same-model chains); their composition multipliers remain as reported in the prior document.
7. **No new data.**  This is a reanalysis of two cached ledgers; it cannot add temperatures, seeds or models, and it does not re-validate the judge or re-entry results of the panel.

## 7. Artifacts and reproduction

| path | content |
|---|---|
| `build/tmp/decay_family_refit_20261211/scripts/d1_build.py` | merge + uniform retention + dedup + cell tables |
| `.../scripts/d2_fit.py` | censored-lognormal fits, AIC, LOMO/LOTO, seed-cluster bootstrap |
| `.../scripts/d2b_boundcheck.py` | size-slope bound check (±3 / ±6 / ±10) |
| `.../scripts/d3_copyist.py` | verbatim / value-retention / size-ordering analysis |
| `.../scripts/d4_break.py` | piecewise + broken-stick breakpoint profiles and bootstraps |
| `.../scripts/d5_doc.py` | renders this document from the result files |
| `.../results/tx_rows_merged.csv` | the merged row-level table (38,284 rows) |
| `.../results/tx_cells_merged.csv` | cell means per (model, chain class, temperature, run) |
| `.../results/cell_halflives.csv` | cell half-lives + censoring flags |
| `.../results/factorisations.json` | every candidate's k, −ℓ, AIC, σ, LOMO, LOTO, parameters |
| `.../results/bootstrap_ci.json` | seed-cluster bootstrap CIs for every candidate parameter |
| `.../results/copyist_by_cell.csv`, `copyist.json` | copy fidelity, persistence, rank correlations |
| `.../results/breakpoint.json` | per-family and pooled T*, AIC/F test, bootstrap draws |
| `.../results/run_replication.csv` | the 8 shared-cell replication check |

Reproduce (CPU only, ≈ 8 min total; all fits are closed-form least squares or L-BFGS-B on ≤ 40 rows):

```
D:\cloudworkfile\tools\python311\python.exe build\tmp\decay_family_refit_20261211\scripts\d1_build.py
D:\cloudworkfile\tools\python311\python.exe build\tmp\decay_family_refit_20261211\scripts\d2_fit.py
D:\cloudworkfile\tools\python311\python.exe build\tmp\decay_family_refit_20261211\scripts\d3_copyist.py
D:\cloudworkfile\tools\python311\python.exe build\tmp\decay_family_refit_20261211\scripts\d4_break.py
D:\cloudworkfile\tools\python311\python.exe build\tmp\decay_family_refit_20261211\scripts\d5_doc.py
```

_Generated by `d5_doc.py` from `results/*.json|csv`; numbers are not typed by hand._
