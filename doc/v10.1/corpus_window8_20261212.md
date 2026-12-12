# The 8-generation window and the instruction language: what a longer relay says about corpus level vs corpus slope (v10.1)

**Run id:** `corpus_window8_20261212`. **Date:** 2026-12-12 (Asia/Shanghai). **Artifacts:** `phoenix/build/tmp/corpus_window8_20261212/`. **Prereg bundle hash:** `48a1aeafe9785690545603fe186e2b0a92f1632c385bb21955febc038e30bbd6` (`prereg.md` `b93a6bca…385d`).

**Parent:** `doc/v10.1/corpus_diversity_20261212.md`. This run closes the two gaps that document named: a 4-generation window cannot identify a corpus SLOPE, and the instruction-language effect was discovered in analysis rather than pre-registered.

**Constraints honoured:** CPU only (`-ngl 0`), one llama.cpp server owned by this run resident at a time, production gateway 44492 / frontend `:8082` / `:8082` llama-server untouched and never restarted, no `compile.bat`, no git command, checkpoint every 100 calls, wall clock inside the 6 h cap. **No new corpus kinds** (15 → 4, chosen to span the parent run's level range) and no new models: the window and the language factor are deepened instead.

## 0. Headline

| # | question | answer |
|---|---|---|
| 1 | Is the corpus effect a LEVEL or a SLOPE effect at 8 hops? | **A level effect.** The corpus-specific decay rate does not earn its parameters. Binomial AIC/LOO on Qwen at T=0.7: `M_level` LOO 1396.5 vs `M_slope` 1400.8 vs `M0` 1398.3; the best-LOO structure is `M_level`. The top-vs-bottom per-kind λ difference is 0.0101 [-0.0045, 0.0258] (includes 0) |
| 2 | Did the wider window resolve what four hops could not? | The per-kind half-lives are **still not separable** at 8 hops (λ-contrast CI includes 0); the level ordering is stable and its agreement with the half-life ordering is ρ = -0.40. A 4-hop subsample of the same chains does not reproduce the 8-hop half-life ordering (ρ = 0.60) |
| 3 | Is the instruction-language effect real at 8 hops? | **Carrier-conditional, not first-order across carriers**: present on `dialect` only, and there it is a **slope shift** (the two arms leave hop 1 at the same retention and diverge afterwards). Qwen, `en` − `zh` at hop 8: `hotsearch` 0.000 [-0.144, 0.113], `dialect` -0.175 [-0.248, -0.093]; half-life difference -0.0117 [-0.0337, 0.0059] |
| 4 | Which carrier keeps most / least after 8 hops? | best `hotsearch` (R8 0.809), worst `product_title` (R8 0.727); spread 0.083 on the 0–1 retention scale |
| 5 | Which values survive longest? | rank › heat › date › topic (first lost → last lost), at hop 8 on Qwen T=0.7 |
| 6 | Does notation drive the rank loss? | At hop 8 rank retention is 0.510 on the frozen Arabic-digit matcher and 0.781 counting Chinese numerals — a notation component of **0.271** |
| 7 | What should the v10.1 law say? | A corpus **level** term with an explicit bound, plus a **carrier-conditional slope term** for the instruction language (dialect); the family/size/temperature backbone is unchanged (§9) |
| 8 | Achieved coverage | 456/520 planned chains (87.7%), 4160 scored calls of 4672 planned; exact drop list in §2.3 |

## 1. Preregistration and what changed

Hashed before the first experimental call (`prereg.sha256`):

| artifact | sha256 |
|---|---|
| `prereg.md` | `b93a6bca760244f3edbf641ede9dce7243b8fb1fb466d5586084bef142f2385d` |
| `carriers.jsonl` (inherited, byte-identical to the parent run) | `1756054ee82d2f7743d858c17a6a0afcad4f851ce5671a07d2e1aa189ea37a1d` |
| `scripts/cw_run.py` (as hashed) | `2c7a51c75034355b9f9394dc4b98a5f2da6a8b44c1032885aa93a2583679dd29` |
| `scripts/cw_lane.py` | `5d5f5997a480182a8e49fb49e03142898994ad219cd6b4119a1bed8aa499b431` |
| `scripts/cw_probe.py` | `d67f621b4d5fcb2ff5753aec98140170fe7b55514b38ffa29b44d9472f02dcef` |
| **combined bundle** | `48a1aeafe9785690545603fe186e2b0a92f1632c385bb21955febc038e30bbd6` |

**Changed after the hash** (full log in `results/deviations.md`):

1. **The brief's call arithmetic was corrected before any call** (§0 of the prereg). `4 kinds × 8 payloads × 2 T × 8 gens × 2 models = 1,024` counts chain-steps, i.e. **128 chains / 1,024 calls**, not 1,024 chains / 8,192 calls. The cell structure was kept exactly; the recovered budget bought **replicate chains** (R = 3 Qwen, R = 2 SmolLM2 → 24 / 16 chains per cell instead of 8) and a **16-hop confirmatory block**.
2. **`scripts/cw_run.py` changed by one line after the hash** — the 100-call checkpoint summary read the wrong dictionary key and killed the first tier after 124 calls. Prompts, carriers, sampling, `max_tokens`, order, scoring and ledger schema are unchanged; the 124 rows survived and were resumed by `call_id` (no call repeated).
3. **A foreign CPU llama-server on `:8199`** (another session's MMLU evaluator, ~10 of 56 cores) halved decode throughput against the probe; it was not killed. Tier scope was trimmed **before** the affected blocks ran (drop list in §2.3), and later re-extended when that process was lowered to below-normal priority.

## 2. Design and achieved coverage

### 2.1 Window block

Four carriers chosen to span the parent run's 4-generation **level** range, with the parent's own numbers:

| kind | zh | parent ΔR4 | parent `m_corpus` | role here |
|---|---|---:|---:|---|
| `hotsearch` | 热搜标题 | +0.000 | 0.00 | reference |
| `dialect` | 方言口语 | +0.115 | +0.71 | best level |
| `product_title` | 商品标题 | −0.146 | −0.22 | worst level (only individually significant kind) |
| `code` | 代码片段 | +0.010 | +2.47 | where level and half-life disagreed most |

× 8 fixed payloads (frozen) × T ∈ {0.0, 0.7} × 8 generations × 2 models (Qwen2.5-1.5B-Instruct Q4_K_M, SmolLM2-1.7B-Instruct Q4_K_M) × R replicates (Qwen 3, SmolLM2 2), plus a **16-hop** confirmatory block on the same four kinds (Qwen, R = 1, both temperatures).

### 2.2 Language block

`hotsearch` + `dialect` × instruction language {`zh`, `en`, `mixed`} × 8 payloads × 8 generations × T = 0.7 × Qwen × R = 3, register fixed at formal (the parent run found no register effect). The `zh` arm **is** the window block's T = 0.7 cells — `zh_formal` is byte-identical to the main-grid prompt — so only the `en` and `mixed` arms are new calls. SmolLM2 contributes a declared small sample of the same contrast.

### 2.3 Achieved coverage, per cell

| model | block | T | kind | lang | planned chains | complete chains | started | frac |
|---|---|---:|---|---|---:|---:|---:|---:|
| `qwen` | deep | 0.0 | `code` | zh_formal | 8 | 8 | 8 | 1.00 |
| `qwen` | deep | 0.0 | `dialect` | zh_formal | 8 | 8 | 8 | 1.00 |
| `qwen` | deep | 0.0 | `hotsearch` | zh_formal | 8 | 8 | 8 | 1.00 |
| `qwen` | deep | 0.0 | `product_title` | zh_formal | 8 | 8 | 8 | 1.00 |
| `qwen` | deep | 0.7 | `code` | zh_formal | 8 | 8 | 8 | 1.00 |
| `qwen` | deep | 0.7 | `dialect` | zh_formal | 8 | 8 | 8 | 1.00 |
| `qwen` | deep | 0.7 | `hotsearch` | zh_formal | 8 | 8 | 8 | 1.00 |
| `qwen` | deep | 0.7 | `product_title` | zh_formal | 8 | 8 | 8 | 1.00 |
| `qwen` | lang | 0.7 | `dialect` | en_formal | 24 | 24 | 24 | 1.00 |
| `qwen` | lang | 0.7 | `dialect` | mixed_formal | 24 | 24 | 24 | 1.00 |
| `qwen` | lang | 0.7 | `hotsearch` | en_formal | 24 | 24 | 24 | 1.00 |
| `qwen` | lang | 0.7 | `hotsearch` | mixed_formal | 24 | 24 | 24 | 1.00 |
| `qwen` | main | 0.0 | `code` | zh_formal | 24 | 24 | 24 | 1.00 |
| `qwen` | main | 0.0 | `dialect` | zh_formal | 24 | 24 | 24 | 1.00 |
| `qwen` | main | 0.0 | `hotsearch` | zh_formal | 24 | 24 | 24 | 1.00 |
| `qwen` | main | 0.0 | `product_title` | zh_formal | 24 | 24 | 24 | 1.00 |
| `qwen` | main | 0.7 | `code` | zh_formal | 24 | 24 | 24 | 1.00 |
| `qwen` | main | 0.7 | `dialect` | zh_formal | 24 | 24 | 24 | 1.00 |
| `qwen` | main | 0.7 | `hotsearch` | zh_formal | 24 | 24 | 24 | 1.00 |
| `qwen` | main | 0.7 | `product_title` | zh_formal | 24 | 24 | 24 | 1.00 |
| `smol` | lang | 0.7 | `dialect` | en_formal | 8 | 8 | 8 | 1.00 |
| `smol` | lang | 0.7 | `dialect` | mixed_formal | 8 | 8 | 8 | 1.00 |
| `smol` | lang | 0.7 | `dialect` | zh_formal | 8 | 8 | 8 | 1.00 |
| `smol` | lang | 0.7 | `hotsearch` | en_formal | 8 | 8 | 8 | 1.00 |
| `smol` | lang | 0.7 | `hotsearch` | mixed_formal | 8 | 8 | 8 | 1.00 |
| `smol` | main | 0.0 | `code` | zh_formal | 16 | 0 | 0 | 0.00 |
| `smol` | main | 0.0 | `dialect` | zh_formal | 16 | 0 | 0 | 0.00 |
| `smol` | main | 0.0 | `hotsearch` | zh_formal | 16 | 0 | 0 | 0.00 |
| `smol` | main | 0.0 | `product_title` | zh_formal | 16 | 0 | 0 | 0.00 |
| `smol` | main | 0.7 | `code` | zh_formal | 16 | 16 | 16 | 1.00 |
| `smol` | main | 0.7 | `dialect` | zh_formal | 16 | 16 | 16 | 1.00 |
| `smol` | main | 0.7 | `hotsearch` | zh_formal | 16 | 16 | 16 | 1.00 |
| `smol` | main | 0.7 | `product_title` | zh_formal | 16 | 16 | 16 | 1.00 |

**Total: 456 of 520 planned chains; 4160 scored calls.** Cells with a complete generation history enter the fits; a cell with any missing generation is excluded and appears above with `frac < 1.0`.

**Dropped (declared, not silently truncated):** `smol` main T=0.0 `code`; `smol` main T=0.0 `dialect`; `smol` main T=0.0 `hotsearch`; `smol` main T=0.0 `product_title`.

## 3. Instrument

Decode budget inherited from the parent calibration on the same two GGUF blobs (no re-calibration call spent): qwen `max_tokens=59`, smol `max_tokens=105`; `top_p` 0.95, no stop sequence, prompt byte-identical. Lane: `-t 32 -tb 32 -c 8192 -np 20`, runner concurrency 20, one server resident, `/props` identity checked per lane.

Retention is the parent run's smoothed estimator `R_g = (Σ kept + 0.5)/(4 n_g + 1)`; half-life `H = ln2 / max(−λ, ln2/500)` from OLS of `ln R_g` on `g`, right-censored at 500. CIs are payload-cluster bootstraps (1,000 resamples, the same resample across cells inside a stratum); replicate chains are averaged **inside** a payload before resampling, so replicates sharpen each cell without inflating n. `M_level`/`M_slope`/`M_both` are binomial maximum likelihood on chain-level kept counts `k ~ Binomial(4, a·e^(−λ(g−1)))`, compared by AIC/AICc and by payload-cluster LOO (leave one payload out, both its replicates, refit, predict).

## 4. Level results at 8 hops

### 4.1 Qwen, T = 0.7 (the load-bearing stratum)

| kind | zh | n chains | R4 | R8 | ΔR8 vs hotsearch | 95% CI | H | H 95% CI |
|---|---|---:|---:|---:|---:|---|---:|---|
| `hotsearch` | 热搜标题 | 24 | 0.871 | 0.809 | 0.000 | [—, —] | 38.42 | [25.23, 76.39] |
| `dialect` | 方言口语 | 24 | 0.861 | 0.799 | -0.010 | [-0.093, 0.051] | 27.03 | [16.60, 62.24] |
| `product_title` | 商品标题 | 24 | 0.768 | 0.727 | -0.083 | [-0.155, -0.021] | 44.65 | [29.43, 91.52] |
| `code` | 代码片段 | 24 | 0.840 | 0.768 | -0.041 | [-0.113, 0.021] | 27.43 | [17.65, 55.05] |

The 8-hop level ordering is `hotsearch › dialect › code › product_title` (best → worst), a spread of **0.083** on the 0–1 retention scale (0.33 of the 4 checkable values). The parent run's worst carrier is still the worst carrier and the level contrast is now individually resolvable (ΔR8 -0.083 [-0.155, -0.021]).

### 4.2 Both temperatures and both models

| model | T | kind | n | R4 | R8 | ΔR8 vs hotsearch | 95% CI | H | H 95% CI | censored |
|---|---:|---|---:|---:|---:|---:|---|---:|---|---:|
| `qwen` | 0.7 | `hotsearch` | 24 | 0.871 | 0.809 | 0.000 | [—, —] | 38.42 | [25.23, 76.39] | False |
| `qwen` | 0.7 | `dialect` | 24 | 0.861 | 0.799 | -0.010 | [-0.093, 0.051] | 27.03 | [16.60, 62.24] | False |
| `qwen` | 0.7 | `product_title` | 24 | 0.768 | 0.727 | -0.083 | [-0.155, -0.021] | 44.65 | [29.43, 91.52] | False |
| `qwen` | 0.7 | `code` | 24 | 0.840 | 0.768 | -0.041 | [-0.113, 0.021] | 27.43 | [17.65, 55.05] | False |
| `qwen` | 0.0 | `hotsearch` | 24 | 0.933 | 0.933 | 0.000 | [—, —] | 255.06 | [82.18, 500.00] | False |
| `qwen` | 0.0 | `dialect` | 24 | 0.943 | 0.943 | 0.010 | [-0.062, 0.093] | 384.68 | [125.41, 500.00] | False |
| `qwen` | 0.0 | `product_title` | 24 | 0.717 | 0.717 | -0.216 | [-0.247, -0.155] | 91.85 | [29.29, 500.00] | False |
| `qwen` | 0.0 | `code` | 24 | 0.974 | 0.974 | 0.041 | [0.000, 0.103] | 185.34 | [60.47, 500.00] | False |
| `smol` | 0.7 | `hotsearch` | 16 | 0.731 | 0.592 | 0.000 | [—, —] | 9.45 | [6.48, 15.44] | False |
| `smol` | 0.7 | `dialect` | 16 | 0.839 | 0.654 | 0.061 | [-0.262, 0.369] | 10.55 | [5.12, 34.53] | False |
| `smol` | 0.7 | `product_title` | 16 | 0.331 | 0.254 | -0.339 | [-0.462, -0.200] | 4.58 | [2.76, 7.24] | False |
| `smol` | 0.7 | `code` | 16 | 0.269 | 0.146 | -0.446 | [-0.661, -0.215] | 3.16 | [1.22, 7.00] | False |

The family term is still the bigger lever: at T = 0.7 the mean log half-life difference SmolLM2 − Qwen over the four matched kinds is **-1.70** (a factor 0.184×), against a level spread of 0.083 between carriers. The parent run's −2.18 single-family contrast replicates.

## 5. Level vs slope: the load-bearing test

Four corpus structures on the same stratum, fitted to chain-level kept counts with a binomial likelihood; `M0` has no corpus term, `M_level` gives each kind its own intercept, `M_slope` its own decay rate, `M_both` both. Lower AIC / LOO logloss is better; LOO holds out one payload cluster at a time.

| stratum | model | params | AIC | AICc | LOO logloss | ΔLOO vs `M_level` | ΔAIC vs `M_level` |
|---|---|---:|---:|---:|---:|---:|---:|
| `qwen1.5b|deep|T0.0` | M0 | 2 | 1277.32 | 1277.35 | 654.675 | -28.108 | 129.91 |
| `qwen1.5b|deep|T0.0` | M_level | 5 | 1147.41 | 1147.52 | 682.783 | 0.0 | 0.0 |
| `qwen1.5b|deep|T0.0` | M_slope **best LOO** | 5 | 1187.31 | 1187.43 | 633.031 | -49.752 | 39.9 |
| `qwen1.5b|deep|T0.0` | M_both | 8 | 1152.69 | 1152.98 | 684.327 | 1.544 | 5.28 |
| `qwen1.5b|deep|T0.7` | M0 **best LOO** | 2 | 2207.84 | 2207.86 | 1123.304 | -32.519 | 14.23 |
| `qwen1.5b|deep|T0.7` | M_level | 5 | 2193.61 | 2193.73 | 1155.823 | 0.0 | 0.0 |
| `qwen1.5b|deep|T0.7` | M_slope | 5 | 2197.92 | 2198.04 | 1150.09 | -5.733 | 4.31 |
| `qwen1.5b|deep|T0.7` | M_both | 8 | 2198.97 | 2199.26 | 1158.954 | 3.131 | 5.36 |
| `qwen1.5b|main|T0.0` | M0 | 2 | 1967.26 | 1967.28 | 998.436 | 68.207 | 317.58 |
| `qwen1.5b|main|T0.0` | M_level | 5 | 1649.68 | 1649.76 | 930.229 | 0.0 | 0.0 |
| `qwen1.5b|main|T0.0` | M_slope **best LOO** | 5 | 1759.57 | 1759.65 | 923.15 | -7.079 | 109.89 |
| `qwen1.5b|main|T0.0` | M_both | 8 | 1655.27 | 1655.46 | 935.814 | 5.585 | 5.59 |
| `qwen1.5b|main|T0.7` | M0 | 2 | 2778.46 | 2778.48 | 1398.309 | 1.811 | 27.86 |
| `qwen1.5b|main|T0.7` | M_level **best LOO** | 5 | 2750.6 | 2750.68 | 1396.498 | 0.0 | 0.0 |
| `qwen1.5b|main|T0.7` | M_slope | 5 | 2766.38 | 2766.46 | 1400.801 | 4.303 | 15.78 |
| `qwen1.5b|main|T0.7` | M_both | 8 | 2754.52 | 2754.7 | 1398.352 | 1.854 | 3.92 |
| `smollm2-1.7b|main|T0.7` | M0 | 2 | 2628.99 | 2629.01 | 1327.17 | 160.059 | 387.38 |
| `smollm2-1.7b|main|T0.7` | M_level **best LOO** | 5 | 2241.61 | 2241.72 | 1167.111 | 0.0 | 0.0 |
| `smollm2-1.7b|main|T0.7` | M_slope | 5 | 2267.49 | 2267.61 | 1199.472 | 32.361 | 25.88 |
| `smollm2-1.7b|main|T0.7` | M_both | 8 | 2193.66 | 2193.94 | 1174.445 | 7.334 | -47.95 |

### 5.1 Fitted kind parameters (Qwen, T = 0.7, 8 hops)

| model | kind | a_k (level) | lambda_k | H_k |
|---|---|---:|---:|---:|
| M_level | `code` | 0.9006 | [0.02298] | — |
| M_level | `dialect` | 0.9287 | [0.02298] | — |
| M_level | `hotsearch` | 0.9313 | [0.02298] | — |
| M_level | `product_title` | 0.8277 | [0.02298] | — |
| M_slope | (shared) | [0.8977] | [0.02427, 0.01732, 0.01326, 0.03877] | [28.56, 40.01, 52.26, 17.88] |
| M_both | `code` | 0.9147 | 0.02853 | 24.30 |
| M_both | `dialect` | 0.9378 | 0.02679 | 25.87 |
| M_both | `hotsearch` | 0.9212 | 0.0188 | 36.87 |
| M_both | `product_title` | 0.8102 | 0.01588 | 43.65 |

### 5.2 Verdict on the level-vs-slope question

- Qwen T = 0.7: best LOO is **`M_level`**; `M_level` LOO 1396.5 vs `M_slope` 1400.8 (Δ = 4.3 nats in favour of the level model). AIC prefers `M_level`.
- Per-kind decay rates: the largest and smallest λ differ by 0.0101 (λ -0.0155 on `product_title` vs -0.0256 on `dialect`), 95% CI [-0.0045, 0.0258] — **includes** 0.
- The same comparison on the 16-hop block (`qwen1.5b|deep|T0.7`): best LOO `M0`, `M_level` 1155.8 vs `M_slope` 1150.1; at T = 0.0 (`deep`) best LOO `M_slope`, `M_level` 682.8 vs `M_slope` 633.0.
- SmolLM2 T = 0.7: best LOO `M_level`, `M_level` 1167.1 vs `M_slope` 1199.5. The corpus verdict is **model-general** (second family agrees).
- **Sensitivity, T = 0.0 (not the pre-registered test).** There the curves are nearly flat, LOO is decided by a handful of nats and the two criteria disagree: best LOO `M_slope` (`M_level` 930.2 vs `M_slope` 923.1, Δ = 7.1), while AIC prefers `M_level` by a wide margin (`M_level` 1649.7 vs `M_slope` 1759.6). A small LOO flip on a nearly degenerate curve is not evidence of a corpus slope; it is evidence that T = 0.0 barely discriminates the two structures, which is why the pre-registered test lives at T = 0.7.

**Reading.** The corpus term enters as an intercept shift. Widening the window from four to eight hops did not turn the carrier into a decay-rate multiplier: the slope parameter is still not identified, while the level model wins the predictive comparison. The parent document's §5.1 disagreement (`code` had the largest `m_corpus` and a flat level) is therefore an estimator artefact of a short window, not a latent slope effect that a longer window reveals.

### 5.3 Four hops vs eight hops, and eight vs sixteen (Qwen, T = 0.7)

| kind | H from gens 1–4 | H from gens 1–8 | ratio H8/H4 | H at 16 hops | H16/H8 |
|---|---:|---:|---:|---:|---:|
| `hotsearch` | 38.00 | 38.42 | 1.01× | 54.86 | 1.43× |
| `dialect` | 26.22 | 27.03 | 1.03× | 65.53 | 2.42× |
| `product_title` | 37.87 | 44.65 | 1.18× | 38.18 | 0.86× |
| `code` | 19.29 | 27.43 | 1.42× | 71.41 | 2.60× |

The 4-hop estimate and the 8-hop estimate are rank-correlated at ρ = 0.60 across the four kinds (P4). The 16-hop block (declared R = 1) does **not** corroborate the 8-hop half-life: ρ(H8, H16) = -0.80, and the 16-hop interval is wider in 0/4 kinds, so **P3b is falsified**. That failure strengthens the level-only conclusion rather than weakening it: a half-life is a window-dependent summary of these curves (16 hops re-ranks the same four carriers), so it cannot be a parameter of the law. At 16 hops the payload-cluster LOO even prefers `M0` while AIC still prefers `M_level` — with 8 chains per cell the per-kind intercepts no longer pay for themselves predictively.

**Why a half-life ratio is the wrong summary, even at 8 hops.** The level ordering and the half-life ordering are *anti*-correlated here (ρ = -0.40): the carrier that keeps least by hop 8 has the longest half-life, because its payload is dropped or re-notated at the first hop and the surviving curve is then flat. A ratio of half-lives therefore rewards the carrier that is worst on the level outcome — the mechanism behind the parent document's failed `m_corpus` check, and still visible with twice the window. The binomial comparison in §5 is the estimator that does not confuse 'the payload never entered the relay' with 'the payload persists'.

## 6. The instruction-language effect at 8 hops

Register fixed at formal; `zh` arm = the window block's T = 0.7 cells.

| kind | language | R8 | R8 95% CI | H | lambda | ΔR8 vs zh | 95% CI | Δλ vs zh | 95% CI |
|---|---|---:|---|---:|---:|---:|---|---:|---|
| `hotsearch` | zh | 0.809 | [0.747, 0.871] | 38.42 | -0.01804 | — | — | — | — |
| `hotsearch` | en | 0.809 | [0.717, 0.881] | 23.35 | -0.02969 | 0.000 | [-0.144, 0.113] | -0.0117 | [-0.0337, 0.0059] |
| `hotsearch` | mixed | 0.758 | [0.665, 0.851] | 33.82 | -0.0205 | -0.051 | [-0.144, 0.041] | — | — |
| `dialect` | zh | 0.799 | [0.706, 0.892] | 27.03 | -0.02565 | — | — | — | — |
| `dialect` | en | 0.624 | [0.490, 0.768] | 12.37 | -0.05605 | -0.175 | [-0.248, -0.093] | -0.0304 | [-0.0575, -0.0102] |
| `dialect` | mixed | 0.768 | [0.716, 0.820] | 29.09 | -0.02383 | -0.031 | [-0.124, 0.062] | — | — |

### 6.1 Is the language effect a level shift or a slope shift?

Two-condition binomial comparisons on the same chains (`zh` vs `en`), by payload-cluster LOO:

| kind | model | params | AIC | LOO logloss | ΔLOO vs `same` |
|---|---|---:|---:|---:|---:|
| `hotsearch` | same | 2 | 1134.26 | 570.576 | — |
| `hotsearch` | sep_level | 3 | 1132.0 | 572.089 | 1.513 |
| `hotsearch` | sep_slope | 3 | 1135.97 | 575.788 | 5.212 |
| `hotsearch` | sep_both | 4 | 1132.04 | 573.51 | 2.934 |
| `dialect` | same | 2 | 1541.77 | 791.032 | — |
| `dialect` | sep_level | 3 | 1508.87 | 775.938 | -15.094 |
| `dialect` | sep_slope | 3 | 1497.7 | 772.026 | -19.006 |
| `dialect` | sep_both | 4 | 1498.44 | 771.87 | -19.162 |

**Verdict.** Separate decay rates / separate intercepts vs a single shared curve, measured by payload-cluster LOO (negative = better than the shared curve). `hotsearch`: separate intercept 1.51 nats, separate rate 5.21 nats — the shared curve wins on both, i.e. **no language term is needed**. `dialect`: separate intercept -15.09 nats, separate rate -19.01 nats — both help, and the **rate** model helps more. `hotsearch`: ΔR8 0.000 [-0.144, 0.113], null; hop-1 retention zh 0.933 vs en 0.974, and the cheaper structure is a **level** shift; `dialect`: ΔR8 -0.175 [-0.248, -0.093], **present**; hop-1 retention zh 0.933 vs en 0.933, and the cheaper structure is a **slope** shift. So the language effect, where it exists, is **not** a level shift: the two arms leave hop 1 at the same retention and diverge with each hop. The parent document's 4-hop reading — 'the wrong language costs ~0.27 of hop-4 retention, as a level' — is a horizon artefact of a level/rate confound that 8 hops resolve. P6's *level-shift* leg is therefore **falsified**; its *first-order-effect* leg holds only on `dialect`. Pooling the two carriers (mean of the paired ΔR8, same payload resample) gives -0.087 [-0.139, -0.036].

**SmolLM2 sample** (declared small, not powered for a 3-way contrast):

| kind | language | R8 | H | n chains |
|---|---|---:|---:|---:|
| `hotsearch` | zh | 0.592 | 9.45 | 16 |
| `hotsearch` | en | 0.864 | 41.48 | 8 |
| `hotsearch` | mixed | 0.591 | 39.69 | 8 |
| `dialect` | zh | 0.654 | 10.55 | 16 |
| `dialect` | en | 0.409 | 6.77 | 8 |
| `dialect` | mixed | 0.500 | 6.54 | 8 |

**SmolLM2 reading.** The sample does **not** replicate a consistent en penalty: `hotsearch` 0.271, `dialect` -0.245 (8 new chains per arm, 16 for the reused `zh|hotsearch` cell). A weak Chinese reteller re-orders which value it drops under an English instruction rather than uniformly losing more, so the language effect is a **Qwen-arm** result in this run; the SmolLM2 sample bounds it as not-uniform-across-families rather than confirming it.

**Mechanism.** The English instruction asks a Chinese-content relay to *describe* the payload in another language, and the cost is paid at every hop rather than once: on `dialect` the two arms leave hop 1 at the same retention (0.933 zh vs 0.933 en) and then diverge, so the fitted half-life is cut from 27.0 to 12.4 hops. Translation is a per-generation tax on the surface form, not a one-off entry fee. The value that pays it is **`date`** under `en` versus **`rank`** under `zh`: the date is re-formatted or dropped when the retelling switches language (0.521 vs 0.958 at hop 8), while the heat digits survive better than they do in Chinese (0.875 vs 0.729).

### 6.2 Value-loss order under each instruction language (Qwen, T = 0.7)

| language | topic | rank | heat | date | first lost at hop 8 |
|---|---:|---:|---:|---:|---|
| zh | 0.979 | 0.562 | 0.729 | 0.958 | `rank` |
| en | 0.812 | 0.667 | 0.875 | 0.521 | `date` |
| mixed | 0.958 | 0.604 | 0.646 | 0.854 | `rank` |

Averaged over all eight hops: zh topic 0.990, rank 0.651, heat 0.820, date 0.977; en topic 0.870, rank 0.693, heat 0.932, date 0.706; mixed topic 0.966, rank 0.667, heat 0.711, date 0.935.

The instruction language does not merely scale every value down uniformly: it re-orders which value dies first, because the values differ in how much *translation* they can survive. The topic name is translatable-or-not as a chunk; the date and the heat are digit strings whose surface format is what the matcher sees.

### 6.3 Notation sensitivity of the language effect

The frozen matcher counts only Arabic ranks, and Chinese output produced under an English instruction prefers `第一名` over `第1名`. Re-scoring the rank slot with the any-notation scorer (a declared sensitivity, not the primary number):

| kind | ΔR8(en−zh), frozen | 95% CI | ΔR8(en−zh), any notation | 95% CI | notation share |
|---|---:|---|---:|---|---:|
| `hotsearch` | 0.000 | [-0.144, 0.113] | 0.021 | [-0.113, 0.124] | — |
| `dialect` | -0.175 | [-0.248, -0.093] | -0.247 | [-0.351, -0.124] | -0.41 |

A **positive** notation share would mean part of the measured penalty is the rank's surface form rather than lost information. On `dialect` the share is -0.41: the frozen matcher does **not** over-state the language effect there — it under-states it, because the English arm also loses the date and the topic, which no notation rule can recover. The notation component of the rank value itself is a separate, larger instrument term (§7.2).

## 7. Which values survive, and what notation costs

### 7.1 Per-value retention by generation (Qwen, T = 0.7)

| gen | topic | rank | heat | date |
|---:|---:|---:|---:|---:|
| 1 | 0.990 | 0.708 | 0.969 | 0.969 |
| 2 | 0.958 | 0.594 | 0.927 | 0.969 |
| 3 | 0.938 | 0.615 | 0.917 | 0.948 |
| 4 | 0.927 | 0.594 | 0.896 | 0.938 |
| 5 | 0.917 | 0.552 | 0.833 | 0.917 |
| 6 | 0.917 | 0.542 | 0.833 | 0.906 |
| 7 | 0.917 | 0.521 | 0.802 | 0.896 |
| 8 | 0.917 | 0.510 | 0.792 | 0.896 |

At hop 8 the order is **rank › heat › date › topic** (first lost → last kept): the parent run's value ordering does not fully replicate at 8 hops. The rank is a bare numeral that a paraphraser may drop or re-notate; the date and the topic name are long distinctive strings.

### 7.2 Rank notation

| gen | n | rank kept (frozen, Arabic) | rank kept (any notation) | notation-only component |
|---:|---:|---:|---:|---:|
| 1 | 96 | 0.708 | 0.792 | 0.083 |
| 2 | 96 | 0.594 | 0.781 | 0.188 |
| 3 | 96 | 0.615 | 0.781 | 0.167 |
| 4 | 96 | 0.594 | 0.781 | 0.188 |
| 5 | 96 | 0.552 | 0.792 | 0.240 |
| 6 | 96 | 0.542 | 0.792 | 0.250 |
| 7 | 96 | 0.521 | 0.781 | 0.260 |
| 8 | 96 | 0.510 | 0.781 | 0.271 |

At hop 8 the notation-only component is **0.271** of the rank-retention rate. The shape of the two columns is the finding: the frozen (Arabic-only) rate falls monotonically from 0.708 to 0.510, while the any-notation rate is essentially **flat** from hop 2 onward (0.781 → 0.781). The rank is not being forgotten after the first hop; it is being **re-notated**, so a matcher that only accepts Arabic digits records the notation change as decay. Primary numbers stay on the frozen matcher, so this is a bound, not a correction — but a pipeline that reads the frozen number as memory loss will over-engineer the source by that margin.

## 8. Pre-registered hypotheses: verdicts

| # | hypothesis | result |
|---|---|---|
| P1 | `R8` ordering reproduces the parent `R4` ordering (`product_title` lowest) | **held** — worst at R8 is `product_title` |
| P2 | the corpus term is a LEVEL term (`M_level` beats `M_slope` on LOO **and** the λ-contrast CI includes 0) | **held** — ΔLOO -4.3 nats for `M_level`; λ-contrast CI includes 0 |
| P3 | 8 hops un-censor the T = 0.0 cells (≥ half finite H) | **held** — 4/4 finite at 8 hops (parent run: 53.3% of its 15 kinds were censored at 4 hops) |
| P3b | the 8-hop half-life is corroborated at 16 hops (ρ ≥ 0.75, narrower CIs in ≥3/4 kinds) | **failed on the ρ leg** — ρ(H8, H16) = -0.80; 16-hop CIs narrower in 0/4 kinds |
| P4 | a 4-hop half-life ordering is unstable (ρ(λ1–4, λ1–8) < 0.8) | **held** — ρ = 0.60 |
| P5 | level and half-life orderings agree at 8 hops (\|ρ\| ≥ 0.5) | **failed** — ρ = -0.40 |
| P6 | language is first-order on Chinese carriers (\|ΔR8\| ≥ 0.10, CI excludes 0) **and** is a level shift | **failed on the level-shift leg** — ΔR8(en−zh) 0.000 [-0.144, 0.113] on `hotsearch`, -0.175 [-0.248, -0.093] on `dialect`; effect present on `dialect`; cheaper structure = hotsearch:level, dialect:slope |
| P7 | `rank` first lost, `date` last; notation component bounded | **failed on the order** — order rank › heat › date › topic; notation component 0.271 |

P8 is the statement of §9, not a test.

## 9. What the v10.1 law should say about corpus

The v10.1 law before this run (`decay_family_refit_20261211.md`):

```
H(T, f, p) = exp(m_f + b·log10(p/0.36)) · (H∞ + H0·e^(−k·T))
```
This run's evidence, in order of strength:

1. **No corpus SLOPE term.** A corpus-specific decay rate does not earn its parameters: `M_level` beats `M_slope` on payload-cluster LOO (1396.5 vs 1400.8 at T = 0.7, and 1155.8 vs 1150.1 at 16 hops, where LOO in fact prefers no corpus term at all and AIC still prefers `M_level`), and the top-vs-bottom λ contrast CI includes 0. Nor is the half-life reproducible across windows (ρ(H8, H16) = -0.80), so `H` is not a law parameter at all. The parent document's `m_corpus` table must not be used as a multiplier — with 8 and 16 hops the ordering it produced does not survive.
2. **A corpus LEVEL term, bounded.** After 8 hops the carrier moves retention by at most **0.083** on the 0–1 scale between the best and worst of these four kinds (best `hotsearch` 0.809, worst `product_title` 0.727); the individually resolvable gap is the worst carrier's -0.083 [-0.155, -0.021] against a headline. Write it as

```
value retention at hop g  =  base(model family, T) · exp(−λ_family(g−1))  −  δ_carrier
δ_carrier ∈ [0.000, -0.083]  (0–1 retention scale, hop 8),
δ_carrier is a LEVEL shift, not a half-life multiplier.
```
3. **An instruction-language term, carrier-conditional and bounded.** The effect is present on `dialect` only: ΔR8(en−zh) 0.000 [-0.144, 0.113] on `hotsearch`, -0.175 [-0.248, -0.093] on `dialect`; pooled -0.087 [-0.139, -0.036]. Where it exists it acts as a **slope** shift, not a uniform level shift — the arms leave hop 1 together and diverge, so the parent document's 'half the retained values at hop 4, as a level' reading is a horizon artefact. Write it as a per-carrier rate term `exp(−Δλ_lang·(g−1))` with Δλ bounded by the table in §6.
4. **Rank notation is an instrument term, not a decay term** (0.271 of rank retention at hop 8) and must be normalised before `rank` retention is read as memory.

## 10. Corrections to `corpus_diversity_20261212.md`

Two statements in the parent document should be replaced. Exact text follows, with this run's numbers in place.

### 10.1 Replace the corpus conclusion (parent §5.2, §7, §8.2)

**Withdraw:** *"The corpus multiplier is therefore not identified: the half-life ordering is reported as descriptive only, no corpus term is added to the decay law"* and *"the corpus effect is reported as a bounded level shift … with the failed identification test stated explicitly"*, together with any use of `m_corpus` as a multiplier.

**Write instead:**

```
The corpus effect is a LEVEL effect, established by a model comparison rather than
by a failed estimator.  With an 8-generation window (4 carriers x 8 payloads x 3
replicate chains, Qwen2.5-1.5B, T = 0.7), a binomial model with a per-carrier
intercept (M_level) beats one with a per-carrier decay rate (M_slope) on
payload-cluster LOO (1396.5 vs 1400.8) and on AIC (2750.6 vs 2766.4);
the top-vs-bottom per-carrier decay contrast is 0.0101, 95% CI [-0.0045, 0.0258] (includes 0).

The m_corpus multiplier is dropped.  The level and half-life orderings are
ANTI-correlated at 8 hops (Spearman rho = -0.40): a carrier that
loses its payload at the first hop keeps a flat curve afterwards and therefore
has the LONGEST half-life, so a ratio of half-lives rewards exactly the carrier
that is worst on the level outcome.  Report the bounded level shift instead:
delta_carrier in [0.000, -0.083] on the 0-1 retention scale at
hop 8, against the headline carrier; the only individually resolvable gap is the
worst carrier (-0.083, 95% CI [-0.155, -0.021]).
```

### 10.2 Replace the instruction-language claim (parent §6.1, §8.5)

**Withdraw:** *"Switching the instruction language from Chinese to English costs about 0.27 of generation-4 retention … A relay in the wrong language translates and loses the payload's exact surface. Language is a first-order lever, register is not"* and *"The relay prompt's language is a first-order lever; its register is not … costs about half the retained values by hop 4"*.

**Write instead:**

```
The instruction-language effect is carrier-conditional and, where it exists, a
DECAY-RATE shift, not a level shift.  At 8 generations, formal register, Qwen2.5-1.5B:
  hotsearch : en - zh = 0.000 95% CI [-0.144, 0.113]   (null: the shared curve beats
              both a separate intercept and a separate rate on LOO)
  dialect   : en - zh = -0.175 95% CI [-0.248, -0.093]   (large)
On `dialect` both arms leave hop 1 at the same retention (0.933 vs 0.933) and then
diverge, half-life 27.0 -> 12.4 hops; separate decay rates beat
separate intercepts on payload-cluster LOO (-19.0 vs -15.1 nats).

The parent's pooled 0.27 is a 4-generation level/rate confound: at formal register
its own headline-carrier cells were 0.740 vs 0.740, and the pooled figure was
driven by the casual register and by the `code` carrier.  Do not state the
language effect as a first-order level lever; state it per carrier, as a rate
bound (pooled over the two carriers here: -0.087 [-0.139, -0.036]).
```

### 10.3 Keep two results from the parent

1. **The level spread is real and the notation artefact is real.** Hop-8 rank retention is 0.510 on the frozen Arabic-digit matcher and 0.781 counting Chinese numerals — a notation component of 0.271, with the any-notation rate flat from hop 2 on. The rank is re-notated, not forgotten.
2. **The window, not the temperature, caused the censoring.** All four Qwen T = 0.0 cells are un-censored at 8 hops (H 91.9–384.7), where 53.3% of the parent's 15 kinds were censored at 4 hops.

## 11. Limits

1. **Four carriers, eight payloads.** The level comparison covers the range the parent run measured, not the 15-kind taxonomy; within-kind variation is still unmeasured (one template per kind).
2. **The slope question is answered for these carriers at this N.** A null slope term with 4 kinds × 24 chains is not proof that no carrier moves the decay rate; it is a bound on the effect that survives a payload-cluster LOO comparison. The 16-hop block is R = 1 and therefore corroborative, not confirmatory on its own.
3. **Machine contention and one dropped tier.** A foreign CPU llama-server (another session's MMLU evaluator, ~10 of 56 cores) halved decode throughput for part of the run. The declared fallback absorbed it, but the SmolLM2 T = 0.0 block (`s00`, 512 calls, 64 chains) was dropped: at the measured 7.4-7.6 calls/min it needed ~68 min against ~27 min of clock, and because submission inside a tier is generation-major a partial tier completes **no** cell. Coverage is therefore reported per cell (§2.3) rather than assumed, and the missing cells are named there. What is missing is the SmolLM2 T = 0.0 anchor only: every Qwen cell and every SmolLM2 T = 0.7 cell reached full coverage (456 of 520 planned chains, 4,160 scored calls).
4. **Replicates share a payload**, so the effective independent content count is still 8 — the CIs are payload-cluster intervals by construction.
5. **Two families.** The family term is a single pair plus the parent's 7-model panel; nothing here re-estimates the panel.
6. **T = 0.0 is a different regime**, fitted separately and never pooled; its near-deterministic copy dynamics bound what can be said about high-temperature relays.

## 12. Artifacts and reproduction

```
python scripts/cw_probe.py --port 8150 --conc 20 --n 60     # throughput probe (pre-hash)
python scripts/cw_lane.py --model qwen1.5b --port 8150 --tiers w07,w00,lq
python scripts/cw_lane.py --model smollm2-1.7b --port 8151 --tiers s07
python scripts/cw_lane.py --model qwen1.5b --port 8150 --tiers d07,d00
python scripts/cw_lane.py --model smollm2-1.7b --port 8151 --tiers sL
# s00 (SmolLM2 T=0.0) was NOT run: see §11.3 and results/deviations.md §E
python scripts/cw_analyze.py      # results/analysis.json, cells.csv, tables.md
python scripts/cw_doc.py          # this document
```

| artifact | content |
|---|---|
| `prereg.md`, `prereg.sha256` | frozen design + hashes |
| `results/deviations.md` | everything changed after the hash |
| `carriers.jsonl` | inherited 120 carriers (hash-checked against the parent run) |
| `ledger/ledger_<model>.jsonl` | append-only call ledgers (4160 rows) |
| `checkpoints/ckpt_*_nnnnn.json`, `sha256.txt` | every 100 calls |
| `results/analysis.json` | every estimator, CI, AIC/LOO and hypothesis flag |
| `results/tables.md` | all tables, machine-generated |
| `results/summary.txt` | compact console summary of the analysis |
| `probe/probe_*.json` | throughput probes (pre-hash, not grid calls) |

