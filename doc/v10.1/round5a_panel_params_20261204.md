# Round 5A — six-model panel on decile-stratified core-400 pairs (v10.1)

**Date:** 2026-12-04 (original round) / 2026-12-07 (completion of the four missing models).  **Artifacts:** `phoenix/build/tmp/multi_llm_r5a_20261204/`.

## 1. What was run

This continuation finished the panel the previous session left incomplete. Every model is scored on the **same decile-stratified core-400 pairs** (`pairs_strat.parquet`): 400 A_OUT pairs = 800 judgement rows per model, both A/B orders. Pairs are matched on rank decile 1–10, heat decile and category; decile 1 is rank 1–6 and decile 10 rank 45–50 (the observable long tail of a top-50 board).

The instrument is the frozen round-5A one: `POST /apply-template` with the model's own chat template, then `POST /completion` with `n_predict=1`, `temperature=0`, `top_k=0`, `top_p=1.0`, `min_p=0.0`, `n_probs=200`, `logprobs=true`, `cache_prompt=false`. The answer is the argmax over summed `A`/`B` token mass. Models ran strictly one at a time on private CPU servers; the 8B was not restarted and no production process was touched.

Heat-history baseline: logistic `keep6` refit on the 78,509-row eligible frame with GroupKFold by date and scored on exactly the same pairs (features `ln_heat, ln_rank, prev_r1, ln_age, hour, mom_k_rate` + category dummies).

Baseline over all 800 pairs: **0.719** [0.688, 0.750], N=800. On the core-400 pairs used by every model (the 400 pairs every model actually scored) the same-pairs baseline is **0.662** [0.615, 0.710], N=400; the panel table below reports that same-pairs figure, not the all-800 figure.

## 2. Panel table

| model | params | lineage | set | pairs | accuracy [95% CI] | heat baseline [95% CI] | delta [95% CI] | p | kappa | position consistency | first-slot | modal | captured | unparsed |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `smollm2-360m` | 0.36 B | HuggingFace SmolLM2 | core 400 (achieved 400 pairs) | 400 | 0.500 [0.500, 0.500] | 0.662 [0.615, 0.710] | -0.162 [-0.208, -0.115] | 0.0001 | 0.000 | 0.000 | 1.000 | A 1.000 | 0.696 | 0.000 |
| `qwen25-0.5b` | 0.5 B | Alibaba Qwen2.5-Instruct | core 400 (achieved 400 pairs) | 400 | 0.500 [0.500, 0.500] | 0.662 [0.615, 0.710] | -0.162 [-0.208, -0.115] | 0.0001 | 0.000 | 0.000 | 0.000 | B 1.000 | 0.977 | 0.000 |
| `qwen25-1.5b` | 1.5 B | Alibaba Qwen2.5-Instruct | core 400 (achieved 400 pairs) | 400 | 0.512 [0.500, 0.525] | 0.662 [0.618, 0.708] | -0.150 [-0.198, -0.104] | 0.0001 | 0.025 | 0.065 | 0.037 | B 0.963 | 0.996 | 0.000 |
| `qwen25-3b` | 3.1 B | Alibaba Qwen2.5-Instruct | core 400 (achieved 400 pairs) | 400 | 0.456 [0.416, 0.496] | 0.662 [0.615, 0.708] | -0.206 [-0.268, -0.143] | 0.0001 | -0.088 | 0.672 | 0.536 | A 0.536 | 1.000 | 0.000 |
| `qwen25-7b` | 7.62 B | Alibaba Qwen2.5-Instruct | core 400 (achieved 104 pairs) | 104 | 0.500 [0.433, 0.567] | 0.827 [0.750, 0.894] | -0.327 [-0.423, -0.231] | 0.0001 | 0.007 | 0.476 | 0.266 | B 0.734 | 1.000 | 0.000 |
| `llama31-8b` | 8.0 B | Meta Llama-3.1-Instruct | full 800 (achieved 171 pairs) | 171 | 0.474 [0.415, 0.532] | 0.865 [0.813, 0.912] | -0.392 [-0.471, -0.313] | 0.0001 | -0.050 | 0.635 | 0.481 | B 0.519 | 0.997 | 0.000 |

`position consistency` is the share of pairs where the same *topic* was chosen after the A/B swap; `first-slot` is the share of answers given to whichever topic was printed first. Accuracy is pair-averaged over both orders, with a percentile cluster bootstrap over pairs (10,000 draws).

## 3. Accuracy by rank decile

Per-decile CIs are percentile cluster bootstraps over that decile's pairs. A decile is marked **UNMEASURED (N<30)** when the model has fewer than 30 scored pairs there, or **UNMEASURED (constant)** when every answer in the decile is the same; `UNMEASURED (N<2)` means no pair at all. Point estimates in flagged cells are printed but must not be read as decile estimates.

| decile | rank range | model | N pairs | accuracy [95% CI] | baseline [95% CI] | delta | flag |
|---|---|---|---|---|---|---|---|
| 1 | 1–6 | `smollm2-360m` | 46 | 0.500 [0.500, 0.500] | 0.891 [0.783, 0.978] | -0.391 | UNMEASURED (constant) |
| 1 | 1–6 | `qwen25-0.5b` | 46 | 0.500 [0.500, 0.500] | 0.891 [0.804, 0.978] | -0.391 | UNMEASURED (constant) |
| 1 | 1–6 | `qwen25-1.5b` | 46 | 0.500 [0.467, 0.533] | 0.891 [0.804, 0.978] | -0.391 |  |
| 1 | 1–6 | `qwen25-3b` | 46 | 0.533 [0.424, 0.652] | 0.891 [0.804, 0.978] | -0.359 |  |
| 1 | 1–6 | `qwen25-7b` | 46 | 0.489 [0.391, 0.587] | 0.891 [0.783, 0.978] | -0.402 |  |
| 1 | 1–6 | `llama31-8b` | 105 | 0.443 [0.367, 0.524] | 0.895 [0.829, 0.952] | -0.452 |  |
| 2 | 6–11 | `smollm2-360m` | 40 | 0.500 [0.500, 0.500] | 0.775 [0.625, 0.900] | -0.275 | UNMEASURED (constant) |
| 2 | 6–11 | `qwen25-0.5b` | 40 | 0.500 [0.500, 0.500] | 0.775 [0.650, 0.900] | -0.275 | UNMEASURED (constant) |
| 2 | 6–11 | `qwen25-1.5b` | 40 | 0.525 [0.500, 0.562] | 0.775 [0.650, 0.900] | -0.250 |  |
| 2 | 6–11 | `qwen25-3b` | 40 | 0.550 [0.412, 0.675] | 0.775 [0.650, 0.900] | -0.225 |  |
| 2 | 6–11 | `qwen25-7b` | 40 | 0.512 [0.412, 0.625] | 0.775 [0.650, 0.900] | -0.263 |  |
| 2 | 6–11 | `llama31-8b` | 66 | 0.523 [0.432, 0.614] | 0.818 [0.727, 0.909] | -0.295 |  |
| 3 | 11–16 | `smollm2-360m` | 40 | 0.500 [0.500, 0.500] | 0.825 [0.700, 0.925] | -0.325 | UNMEASURED (constant) |
| 3 | 11–16 | `qwen25-0.5b` | 40 | 0.500 [0.500, 0.500] | 0.825 [0.700, 0.925] | -0.325 | UNMEASURED (constant) |
| 3 | 11–16 | `qwen25-1.5b` | 40 | 0.512 [0.463, 0.562] | 0.825 [0.700, 0.925] | -0.312 |  |
| 3 | 11–16 | `qwen25-3b` | 40 | 0.525 [0.400, 0.650] | 0.825 [0.700, 0.925] | -0.300 |  |
| 3 | 11–16 | `qwen25-7b` | 15 | 0.467 [0.300, 0.633] | 0.733 [0.533, 0.933] | -0.267 | UNMEASURED (N<30) |
| 3 | 11–16 | `llama31-8b` | 0 | — — | — — | — | UNMEASURED (N<2) |
| 4 | 16–21 | `smollm2-360m` | 40 | 0.500 [0.500, 0.500] | 0.700 [0.550, 0.825] | -0.200 | UNMEASURED (constant) |
| 4 | 16–21 | `qwen25-0.5b` | 40 | 0.500 [0.500, 0.500] | 0.700 [0.550, 0.825] | -0.200 | UNMEASURED (constant) |
| 4 | 16–21 | `qwen25-1.5b` | 40 | 0.525 [0.475, 0.575] | 0.700 [0.550, 0.825] | -0.175 |  |
| 4 | 16–21 | `qwen25-3b` | 40 | 0.487 [0.362, 0.613] | 0.700 [0.550, 0.825] | -0.212 |  |
| 4 | 16–21 | `qwen25-7b` | 1 | — — | — — | — | UNMEASURED (N<2) |
| 4 | 16–21 | `llama31-8b` | 0 | — — | — — | — | UNMEASURED (N<2) |
| 5 | 21–26 | `smollm2-360m` | 40 | 0.500 [0.500, 0.500] | 0.650 [0.500, 0.800] | -0.150 | UNMEASURED (constant) |
| 5 | 21–26 | `qwen25-0.5b` | 40 | 0.500 [0.500, 0.500] | 0.650 [0.500, 0.800] | -0.150 | UNMEASURED (constant) |
| 5 | 21–26 | `qwen25-1.5b` | 40 | 0.500 [0.500, 0.500] | 0.650 [0.500, 0.800] | -0.150 | UNMEASURED (constant) |
| 5 | 21–26 | `qwen25-3b` | 40 | 0.450 [0.312, 0.588] | 0.650 [0.500, 0.800] | -0.200 |  |
| 5 | 21–26 | `qwen25-7b` | 1 | — — | — — | — | UNMEASURED (N<2) |
| 5 | 21–26 | `llama31-8b` | 0 | — — | — — | — | UNMEASURED (N<2) |
| 6 | 26–31 | `smollm2-360m` | 40 | 0.500 [0.500, 0.500] | 0.625 [0.475, 0.775] | -0.125 | UNMEASURED (constant) |
| 6 | 26–31 | `qwen25-0.5b` | 40 | 0.500 [0.500, 0.500] | 0.625 [0.475, 0.775] | -0.125 | UNMEASURED (constant) |
| 6 | 26–31 | `qwen25-1.5b` | 40 | 0.500 [0.463, 0.537] | 0.625 [0.475, 0.775] | -0.125 |  |
| 6 | 26–31 | `qwen25-3b` | 40 | 0.438 [0.312, 0.562] | 0.625 [0.475, 0.775] | -0.188 |  |
| 6 | 26–31 | `qwen25-7b` | 1 | — — | — — | — | UNMEASURED (N<2) |
| 6 | 26–31 | `llama31-8b` | 0 | — — | — — | — | UNMEASURED (N<2) |
| 7 | 31–36 | `smollm2-360m` | 40 | 0.500 [0.500, 0.500] | 0.525 [0.375, 0.675] | -0.025 | UNMEASURED (constant) |
| 7 | 31–36 | `qwen25-0.5b` | 40 | 0.500 [0.500, 0.500] | 0.525 [0.375, 0.675] | -0.025 | UNMEASURED (constant) |
| 7 | 31–36 | `qwen25-1.5b` | 40 | 0.537 [0.500, 0.588] | 0.525 [0.375, 0.675] | 0.012 |  |
| 7 | 31–36 | `qwen25-3b` | 40 | 0.338 [0.237, 0.438] | 0.525 [0.375, 0.675] | -0.188 |  |
| 7 | 31–36 | `qwen25-7b` | 0 | — — | — — | — | UNMEASURED (N<2) |
| 7 | 31–36 | `llama31-8b` | 0 | — — | — — | — | UNMEASURED (N<2) |
| 8 | 37–41 | `smollm2-360m` | 40 | 0.500 [0.500, 0.500] | 0.700 [0.550, 0.825] | -0.200 | UNMEASURED (constant) |
| 8 | 37–41 | `qwen25-0.5b` | 40 | 0.500 [0.500, 0.500] | 0.700 [0.550, 0.850] | -0.200 | UNMEASURED (constant) |
| 8 | 37–41 | `qwen25-1.5b` | 40 | 0.512 [0.463, 0.562] | 0.700 [0.550, 0.825] | -0.188 |  |
| 8 | 37–41 | `qwen25-3b` | 40 | 0.350 [0.237, 0.475] | 0.700 [0.550, 0.825] | -0.350 |  |
| 8 | 37–41 | `qwen25-7b` | 0 | — — | — — | — | UNMEASURED (N<2) |
| 8 | 37–41 | `llama31-8b` | 0 | — — | — — | — | UNMEASURED (N<2) |
| 9 | 41–45 | `smollm2-360m` | 40 | 0.500 [0.500, 0.500] | 0.500 [0.350, 0.650] | 0.000 | UNMEASURED (constant) |
| 9 | 41–45 | `qwen25-0.5b` | 40 | 0.500 [0.500, 0.500] | 0.500 [0.350, 0.650] | 0.000 | UNMEASURED (constant) |
| 9 | 41–45 | `qwen25-1.5b` | 40 | 0.512 [0.500, 0.537] | 0.500 [0.350, 0.650] | 0.012 |  |
| 9 | 41–45 | `qwen25-3b` | 40 | 0.450 [0.325, 0.575] | 0.500 [0.350, 0.650] | -0.050 |  |
| 9 | 41–45 | `qwen25-7b` | 0 | — — | — — | — | UNMEASURED (N<2) |
| 9 | 41–45 | `llama31-8b` | 0 | — — | — — | — | UNMEASURED (N<2) |
| 10 | 45–50 | `smollm2-360m` | 34 | 0.500 [0.500, 0.500] | 0.353 [0.206, 0.529] | 0.147 | UNMEASURED (constant) |
| 10 | 45–50 | `qwen25-0.5b` | 34 | 0.500 [0.500, 0.500] | 0.353 [0.206, 0.529] | 0.147 | UNMEASURED (constant) |
| 10 | 45–50 | `qwen25-1.5b` | 34 | 0.500 [0.456, 0.544] | 0.353 [0.206, 0.529] | 0.147 |  |
| 10 | 45–50 | `qwen25-3b` | 34 | 0.426 [0.294, 0.559] | 0.353 [0.206, 0.529] | 0.074 |  |
| 10 | 45–50 | `qwen25-7b` | 0 | — — | — — | — | UNMEASURED (N<2) |
| 10 | 45–50 | `llama31-8b` | 0 | — — | — — | — | UNMEASURED (N<2) |

## 4. Achieved N and deviations

| model | rows scored | pairs | deciles with N>=30 | status |
|---|---|---|---|---|
| `smollm2-360m` | 800 | 400 | 10/10 | complete core-400 |
| `qwen25-0.5b` | 800 | 400 | 10/10 | complete core-400 |
| `qwen25-1.5b` | 800 | 400 | 10/10 | complete core-400 |
| `qwen25-3b` | 800 | 400 | 10/10 | complete core-400 |
| `qwen25-7b` | 207 | 104 | 2/10 | PARTIAL (prior session) |
| `llama31-8b` | 341 | 171 | 2/10 | PARTIAL (prior session) |

- The four models that were missing (`smollm2-360m`, `qwen25-0.5b`, `qwen25-1.5b`, `qwen25-3b`) were scored from zero to the full 800 rows in this continuation, with a decile-round-robin order so every decile is represented in any partial run.
- `qwen25-7b` and `llama31-8b` are prior-session partials (207 and 341 rows). Their plan order was decile-major, so their coverage is concentrated in deciles 1–3 / 1–2; deciles beyond that are UNMEASURED for those two models and are flagged, not imputed. Their pooled accuracy is a biased (head-decile) estimate and is labelled PARTIAL.
- The 8B parameter sweep cells were not executed in this continuation (the owner's priority was the missing panel models and the transmission experiment); all sweep cells are absent and are not reported. No sweep claim is made.

## 5. Reading

Every measured model is at or below chance on this pair set. The core-400 same-pairs heat-history baseline is 0.662, so the panel does not beat a simple heat/rank/age model; the deltas are negative for every model with a complete or partial estimate.

The failure mode differs by size. SmolLM2-360M and Qwen2.5-0.5B return one constant letter for every pair (first-slot rate 1.000 and 0.000 respectively — the first and second printed slot), so their 0.500 is a format collapse, not a close discrimination. Qwen2.5-1.5B is almost constant (modal share 0.963), and Qwen2.5-3B is the only model that spreads its answers across both slots (first-slot 0.536, position consistency 0.672) yet its accuracy is 0.456 with kappa -0.088: it is systematically wrong more often than a coin. The larger prior-session partials (7B, 8B) spread their answers and sit at 0.500 / 0.474 on their head-decile pairs. Low accuracy with a 1.0 first-slot rate is a format/position failure; low accuracy with balanced slots and near-zero kappa is a content failure.

Nothing here changes the round-5A preregistered gates: G1 (beat chance) fails for every model, G2 (beat the baseline) fails, and G3 (usable instrument) fails for the two smallest models because their answer distribution is constant. The negative result is a result: none of these six open-weight models, on this instrument, recovers realised 6 h hot-list survival from titles alone.

## 6. Files

- rows: `raw/<model>.jsonl`; analysis: `artifacts/results_r5a_rev2.json`, `artifacts/tables_r5a_rev2.md`; pair frame: `artifacts/plan_strat.parquet`, `artifacts/pairs_strat.parquet`, `artifacts/pair_stats_strat.json`.
- prereg and amendments: `artifacts/prereg_r5a.md`, `artifacts/amendment_A1.md`, `amendment_A2.md`, `amendment_A3.md`.
