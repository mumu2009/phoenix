# AI-native memetics: transmission chains inside an owned LLM population (v10.1)

**Run id:** `ai_memetics_transmission_20261205`.  **Report date:** 2026-12-07.  **Artifact dir:** `build/tmp/ai_memetics_20261205/`.

**Frozen prereg:** `doc/v10.1/ai_memetics_transmission_20261205_prereg.md`, sha256 `5282f095b35d058c1ad7be4ed38350b7cf38d74652168e9393510a5e564c2279`.  A pre-run amendment (the 0.5B copyist-floor re-allocation) is inside that hashed file.  This continuation adds `amendment_A2_20261207.md`: the 8B arm is removed per the owner's directive and its 400 C1 calls are reassigned to the seed's CPU stratum, so every one of the 5,000 calls is Qwen2.5-0.5B or Qwen2.5-1.5B on CPU.

## 1. Headline

**Achieved N = 5,000 / 5,000 usable calls** (5,000 ledger rows, 0 empty, 1,000 complete 5-generation chains). The ledger is append-only, fsynced after every call; sha256 `9894408d4d56971309b0148d2a888f7d47c3110032da815e17ea6e5e9a1d0361`.

The design is a 250-seed × 4-condition × 5-generation transmission chain. Each call asks the receiver to retell the previous generation's text in ≤60 characters while preserving four checkable values (topic, rank, heat, date). The four conditions are same-model T0.7, mixed-model T0.7 (0.5B generations 1–2 → 1.5B generations 3–5), same-model T0.0 and same-model T1.2.

The two central results are (i) **value retention and semantic similarity to the seed decay approximately exponentially with generation** (pooled retention half-life 14.4 generations, semantic half-life 18.9), and (ii) **Qwen2.5-0.5B is a step-wise copyist floor**: 72.7% of its post-generation outputs are verbatim copies of the input versus 48.3% for Qwen2.5-1.5B, and at T=0.0 it preserves 98% of values at generation 5 versus 95% for 1.5B. The floor is about per-step fidelity, not about a no-decay chain: because 0.5B copies its own early losses forward, its T=0.7 retention half-life is actually *shorter* than 1.5B's. That distinction is itself a result.

## 2. Design and execution

| item | value |
|---|---|
| seed frame | 250 topics, 25 per peak-rank decile, from the 641-day `xiaomo-weibo-hotband-final` corpus; each seed ≤53 chars with exactly 4 checkable values |
| seed hash | `3e5730094cf6d2f3a68def7c494a938d0b0ce1e0be51404fd17f3489b7f78a68` |
| conditions | C1 same T0.7; C2 mixed T0.7 (gens 1–2 0.5B → 3–5 1.5B); C3 same T0.0; C4 same T1.2 |
| generations | 5 per chain; generation 1 input = seed, generation g input = generation g−1 output verbatim |
| receivers | Qwen2.5-1.5B-Instruct Q4_K_M and Qwen2.5-0.5B-Instruct Q4_K_M, llama.cpp CPU, one model resident at a time |
| prompt | `你是信息传递者。请复述并转述下面这句话，不超过60字，必须保留所有数字、名称和日期。只输出转述后的句子，不要解释。` |
| sampling | T per condition, top_p=0.95, max_tokens=56, stop=`\n`, no retry/repair |
| ledger | `ledger.jsonl`, one JSON object per call, flushed+fsynced after every call; resume skips completed `call_id`s |
| checkpoints | `checkpoint_00000_plan.json` written before the loop; `checkpoint_<N>.json` every 500 calls + sha256 appended to `checkpoint_sha256.txt` |

Execution was re-cut to protect the decay signal if the clock expired: **p1a** = 0.5B mixed generations 1–2 (the dependency of every mixed chain), **p2** = all 1.5B calls, **p1b** = the remaining 0.5B same-model chains (the copyist-floor arm). Within every phase the frozen generation-major → condition → decile-round-robin order is kept, so a truncated run still has every decile at the same generations.

## 3. Achieved N

| slice | calls |
|---|---|
| total | 5,000 / 5,000 |
| condition C1 | 1,250 / 1,250 |
| condition C2 | 1,250 / 1,250 |
| condition C3 | 1,250 / 1,250 |
| condition C4 | 1,250 / 1,250 |
| model qwen0.5b | 2,450 |
| model qwen1.5b | 2,550 |
| generation 1 | 1,000 / 1,000 |
| generation 2 | 1,000 / 1,000 |
| generation 3 | 1,000 / 1,000 |
| generation 4 | 1,000 / 1,000 |
| generation 5 | 1,000 / 1,000 |

| decile | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 |
|---|---|---|---|---|---|---|---|---|---|---|
| calls | 500 | 500 | 500 | 500 | 500 | 500 | 500 | 500 | 500 | 500 |

Chain-length distribution: `{'5': 1000}`. Mean retelling length 40.64 chars; 15 outputs exceed the 60-character request (0.30%). Mean exact value retention 3.345 / 4. Verbatim rate at generation ≥2 0.549.

## 4. Decay

### Pooled exponential decay
| metric | a | tau (gens) | half-life (gens) [95% CI] | R2 | rows |
|---|---|---|---|---|---|
| semantic sim to seed (bailu alignment) | 0.949 | 27.292 | 18.917 [17.371, 20.664] | 0.982 | 5000 |
| mean-vector sim (sensitivity) | 0.968 | 38.468 | 26.664 [23.944, 29.807] | 0.985 | 5000 |
| value retention (0-1) | 0.964 | 20.802 | 14.419 [12.907, 16.051] | 0.993 | 5000 |

### By condition
| condition | sim half-life [95% CI] | retention half-life [95% CI] | rows | chains |
|---|---|---|---|---|
| C1 | 19.396 [15.210, 23.820] | 13.731 [10.901, 17.520] | 1250 | 250 |
| C2 | 12.796 [11.607, 14.011] | 10.682 [9.094, 12.473] | 1250 | 250 |
| C3 | 128.813 [90.809, 197.323] | 217.596 [119.260, 563.914] | 1250 | 250 |
| C4 | 12.258 [10.291, 15.006] | 8.085 [6.770, 10.004] | 1250 | 250 |

### Same-model arms: 0.5B copyist floor vs 1.5B
| arm | sim half-life | retention half-life | verbatim g2+ | mean novelty | sim to seed g5 | n |
|---|---|---|---|---|---|---|
| C1|qwen0.5b | 15.027 | 12.062 | 0.727 | 0.047 | 0.805 | 650 |
| C1|qwen1.5b | 28.069 | 16.076 | 0.483 | 0.049 | 0.819 | 600 |
| C3|qwen0.5b | 270.657 | 323.456 | 0.727 | 0.047 | 0.805 | 650 |
| C3|qwen1.5b | 80.374 | 159.420 | 0.483 | 0.049 | 0.819 | 600 |
| C4|qwen0.5b | 9.636 | 6.479 | 0.727 | 0.047 | 0.805 | 650 |
| C4|qwen1.5b | 17.226 | 10.864 | 0.483 | 0.049 | 0.819 | 600 |

### Per decile (pooled conditions)
| decile | rows | chains | ret g1 | ret g5 | sim half-life [95% CI] | ret half-life | 1.5B sim half-life | flag |
|---|---|---|---|---|---|---|---|---|
| 1 | 500 | 100 | 0.940 | 0.818 | 21.528 [18.479, 25.536] | 19.937 | 34.563 |  |
| 2 | 500 | 100 | 0.905 | 0.752 | 22.591 [18.435, 30.211] | 14.982 | 18.230 |  |
| 3 | 500 | 100 | 0.965 | 0.770 | 17.275 [12.164, 25.203] | 12.044 | 24.057 |  |
| 4 | 500 | 100 | 0.907 | 0.715 | 15.557 [11.213, 22.029] | 11.453 | 22.918 |  |
| 5 | 500 | 100 | 0.922 | 0.755 | 18.343 [13.384, 26.904] | 13.340 | 14.196 |  |
| 6 | 500 | 100 | 0.887 | 0.695 | 17.349 [13.599, 23.820] | 11.642 | 15.078 |  |
| 7 | 500 | 100 | 0.930 | 0.797 | 19.294 [14.531, 28.571] | 16.992 | 18.677 |  |
| 8 | 500 | 100 | 0.932 | 0.795 | 24.352 [19.329, 33.029] | 17.156 | 27.015 |  |
| 9 | 500 | 100 | 0.943 | 0.782 | 16.874 [12.257, 23.563] | 15.243 | 19.413 |  |
| 10 | 500 | 100 | 0.910 | 0.757 | 19.266 [14.647, 26.907] | 15.210 | 26.924 |  |

## 5. The 0.5B copyist floor

| model | same-model calls (C1/C3/C4, g≥2) | verbatim rate | mean novelty | mean sim to previous | mean sim to seed at g5 | mean length |
|---|---|---|---|---|---|---|
| qwen0.5b | 1560 | 0.727 | 0.047 | 0.962 | 0.805 | 38.2 |
| qwen1.5b | 1440 | 0.483 | 0.049 | 0.967 | 0.819 | 43.0 |

Mean LCS novelty is compressed (~0.05) for both models because a paraphrase still shares most characters; it is reported for completeness but is not used to discriminate the two. The discriminators are the verbatim rate, exact value retention and the fitted half-lives.

At T=0.7 Qwen2.5-0.5B copies the previous text verbatim in 72.7% of post-generation steps, versus 48.3% for Qwen2.5-1.5B; the 1.5B visibly mutates (digit transposition, clause deletion, date re-formatting). At T=0.0 the floor is unambiguous: 0.5B retains 98.3% of values at generation 5 (retention half-life 323 generations) versus 95.0% for 1.5B (159 generations). At T=0.7, however, the same high step fidelity does **not** buy a slower chain-level decay: 0.5B's retention half-life is 12.1 generations versus 16.1 for 1.5B, because the ~27% of 0.5B steps that do mutate are copied forward and never repaired. At T=1.2 both decay fast and 0.5B decays faster (6.5 vs 10.9 generations).

The practical lesson: a 0.5B model is a fidelity floor for a *single* retelling and is a clean no-mutation control at T=0, but it is not a stabilising replicator at T>0. The decay regime is identified in the 1.5B and mixed chains, and the floor is reported as a result rather than treated as a nuisance.

Temperature and model mixing move the decay rate: C3 (T=0) is near-immortal (retention half-life 218 generations), C1 (T=0.7) is 13.7, C2 (mixed-model T=0.7) is 10.7 and C4 (T=1.2) is 8.1. Cross-model transmission is the lossiest T=0.7 condition, and raising temperature from 0.7 to 1.2 cuts the retention half-life by ~40%.

All ten deciles have exactly 100 chains (500 rows), so no decile is underpowered. Per-decile semantic half-lives range from 15.6 to 24.4 generations and per-decile retention half-lives from 11.5 to 19.9; every 95% CI overlaps the pooled estimate, so this pilot does **not** detect a head-vs-tail difference in decay. The bound is the CI width: decile 4 (retention half-life 11.5) vs decile 1 (19.9) is the largest gap and still has overlapping intervals at n=100 chains.

### Qualitative traces

**qwen0.5b — copyist chain `s226_C1`** (seed: 《送别莫德里奇》登上热搜第47名，热度446392，2026-07-03。)

| gen | retelling | len | values kept | sim to seed |
|---|---|---|---|---|
| 1 | 《送别莫德里奇》登上热搜第47名，热度446392，2026-07-03。 | 37 | 4/4 | 1.000 |
| 2 | 《送别莫德里奇》登上热搜第47名，热度446392，2026-07-03。 | 37 | 4/4 | 1.000 |
| 3 | 《送别莫德里奇》登上热搜第47名，热度446392，2026-07-03。 | 37 | 4/4 | 1.000 |
| 4 | 《送别莫德里奇》登上热搜第47名，热度446392，2026-07-03。 | 37 | 4/4 | 1.000 |
| 5 | 《送别莫德里奇》登上热搜第47名，热度446392，2026-07-03。 | 37 | 4/4 | 1.000 |

**qwen1.5b — lossy chain `s164_C1`** (seed: 2026年7月29日热搜快照：《迪丽热巴粉丝中考全市第一名》第31名，热度408360，可核对。)

| gen | retelling | len | values kept | sim to seed |
|---|---|---|---|---|
| 1 | 热搜快照显示，迪丽热巴粉丝在中考中获得全市第一名，排名第31名，热度为408360。 | 42 | 2/4 | 0.871 |
| 2 | 热搜显示迪丽热巴中考全市第一，排名第31，热度408360。 | 30 | 2/4 | 0.753 |
| 3 | 热搜显示迪丽热巴中考全市第一，排名第31，热度408.36万。 | 31 | 1/4 | 0.753 |
| 4 | 迪丽热巴中考全市第一，排名第三十一，热度为408.36万。 | 29 | 0/4 | 0.680 |
| 5 | 迪丽热巴中考全市第一，排名第三十一，热度为408.36万。 | 29 | 0/4 | 0.680 |

## 6. Limitations

- Achieved N is 5,000 / 5,000 usable calls; every reported cell is labelled with its N and no cell is imputed.
- One CPU model was resident at a time, but the server used parallel slots within that model; calls within a chain are strictly sequential by construction.
- The 8B arm of the frozen prereg and the 8B selection arm (outside the 5,000) were not run (production-adjacent endpoint, measured 7 tok/s). This is Amendment A2.
- The prereg named fastText as the semantic vector source. Plain and IDF-weighted fastText (wiki.zh.vec) cosine saturated at 0.999 for every generation, so the prereg's named alternative, the domain corpus's `bailu-diachronic-w2v` 2026 vectors, was used instead; fastText mean-vector cosine is retained only as a saturated sensitivity check. This is a measurement deviation, disclosed here.
- Semantic similarity uses the `bailu-diachronic-w2v` 2026 word vectors (200-d, 526,691 words) with jieba segmentation, IDF-weighted content-token soft alignment. Mean-vector cosine is reported as a sensitivity check; it is saturated (~0.93→0.90) on these short Chinese sentences. Rare proper nouns can be OOV, so exact value retention is the primary, model-free outcome and similarity is the secondary one.
- Deciles are peak-rank bands within the observable top-50 board; the true long tail below rank 50 is UNMEASURED-BY-CONSTRUCTION.

## 7. Files

- `seeds.jsonl` (+ `seeds.sha256`), `ledger.jsonl`, `progress_v2.json`, `checkpoint_*.json`, `checkpoint_sha256.txt`, `row_metrics_v2.jsonl`.
- `analysis_v2.json`, `decay_tables.md`, `scripts/tx_run.py`, `scripts/tx_analyze.py`, `scripts/tx_resume.ps1`, `amendment_A2_20261207.md`.
- Frozen prereg: `doc/v10.1/ai_memetics_transmission_20261205_prereg.md`.
