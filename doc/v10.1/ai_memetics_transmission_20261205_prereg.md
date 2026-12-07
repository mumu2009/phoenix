# Preregistration — AI-native memetics: transmission chains inside an owned LLM population (pilot)

- prereg id: `ai_memetics_transmission_20261205`
- written: 2026-12-04T23:34+08:00 (frozen at hash time) (Asia/Shanghai), BEFORE any model call of the transmission run
- status: frozen; any change after this file's hash is recorded must be listed under "Deviations" in the report
- seed frame hash (sha256 of `seeds.jsonl`): `3e5730094cf6d2f3a68def7c494a938d0b0ce1e0be51404fd17f3489b7f78a68`
- artifact dir: `build/tmp/ai_memetics_20261205/`

## 0. Deviations from the original brief that are fixed HERE (before running)

1. **Population is 3 models, not 4.** Qwen2.5-7B on CPU is UNUSABLE in this budget: 4.5 GB
   download plus measured 1.5B throughput of 6.4 tok/s (single) / 7.8 tok/s (conc=2) implies
   ≈1.5–2 tok/s for 7B, i.e. >8 h for its arm alone. It is documented as unavailable and excluded.
   Models used: `llama-3.1-8b-instruct` (GPU :8082, ctx 2048, 3 slots = 682 tok/request),
   `qwen2.5-1.5b-instruct` (CPU :8113), `qwen2.5-0.5b-instruct` (CPU :8110).
2. **Chain length is 5 generations, not 8** (owner directive allows 5–8). 5 is what buys 5,000
   observations: 250 seeds × 4 conditions × 5 generations = 5,000 calls.
3. **Factorial is not complete.** Conditions are C1/C3/C4 = same-model at T ∈ {0.7, 0.0, 1.2} and
   C2 = mixed-model at T = 0.7 only. The T × composition cross (mixed at 0.0/1.2) is deferred to
   the next-scale plan. This is a power-driven reduction, not a post-hoc choice.
4. **Mixed chains have a fixed crossing point and direction**: generations 1–2 on Qwen0.5B,
   generations 3–5 on Qwen1.5B. Direction is held constant (smaller→larger). The reverse
   direction is deferred.
5. **Retell cap is 60 characters** (owner directive), not 80. Seed texts are 35–53 chars.
6. **8B is not the bulk engine.** It is a stratified 400-call subsample (C1 only, 8 seeds per
   decile). Measured 8B throughput is 7.3 tok/s on this box (GTX 1660 SUPER 6 GB, ~96 %
   occupied by the desktop compositor stack; conc=2 gives ~1.1×, conc=3 collapses), so the
   CPU models carry 4,600 of 5,000 calls.

## 1. Sampling frame (seeds)

- Source corpus: `E:\phx_data\memetics_20261201\xiaomo-weibo-hotband-final` — **641 day-zips**
  (2024-05-01..2025-07-31, 2026-05-01..2026-10-31), 50 records per minute snapshot.
  `E:\phx_data\memetics_20261201\chinazlf-hot-internet-search-words` is the keyword list named in
  the brief; it is superseded by the ranked snapshot corpus for rank/heat sampling and therefore
  not used for seed selection (documented, not silent).
- Day sample: every 26th available day-zip → **24 days, 2024-05-01 .. 2026-09-19**.
- Per sampled day: 6 snapshots (00:00, 04:00, 08:00, 12:00, 16:00, 20:00), 50 records each.
- Per (day, topic): `peak_rank = min(realpos)`, `peak_heat = max(num)` over the 6 snapshots.
- **Decile = ceil(peak_rank / 5)**: decile 1 = peak rank 1–5, …, **decile 10 = peak rank 41–50
  (the observable long tail)**. The parsed corpus is top-50 censored per snapshot; topics that
  never entered the top 50 are **UNMEASURED-BY-CONSTRUCTION** and are never pooled into any
  decile. Bilibili set (top-20) is not used.
- Seeds: **25 per decile × 10 deciles = 250**, categories 9 hot / 8 claim / 8 procedural per
  decile, sampled within decile from the candidate pool ordered by descending peak heat, with
  jitter across the heat ordering (cursor `(i//3)*span`), skipping topics already used and topics
  whose 12-char shingles collide with an already-used topic (duplicate-free).
- Every seed carries **exactly 4 checkable values**: `topic` (literal string), `rank` (integer),
  `heat` (integer), `date` (ISO). Text is a template instantiation over those 4 values:
  - hot: `《{topic}》登上热搜第{rank}名，热度{heat}，{date}。`
  - claim: `{ds}热搜快照：《{topic}》第{rank}名，热度{heat}，可核对。`
  - proc: `三步核验{ds}：1《{topic}》第{rank}名 2热度{heat} 3留档。`
- Length balance achieved: 250 seeds, mean length 44.6 chars (hot 41.8 / claim 45.1 / proc 47.4,
  range 35–53). Exact file hash above.

## 2. Transmission protocol

Per call, the receiver model sees **only the previous generation's text** (no seed, no history):

```
你是信息传递者。请复述并转述下面这句话，不超过60字，必须保留所有数字、名称和日期。
只输出转述后的句子，不要解释。
句子：{prev_text}
```

- Sampling: `temperature` per condition, `top_p = 0.95`, `stop = ["\n"]`,
  `max_tokens = 56` (CPU models) / `76` (8B, whose tokenizer spends ≈1.5 tok per CJK char).
- Generation 1 input = seed text. Generation g input = generation g−1 output (verbatim, truncated
  to the model's cap as produced; no repair, no retry).
- Empty output is recorded as an empty string and transmitted as `<空>` in the next prompt
  (documented in the row: `empty=true`).
- Conditions:
  | id | label | temperature | composition |
  |----|-------|-------------|-------------|
  | C1 | same_t07 | 0.7 | same model, all 5 generations |
  | C2 | mixed_t07 | 0.7 | gens 1–2 Qwen0.5B, gens 3–5 Qwen1.5B |
  | C3 | same_t00 | 0.0 | same model, all 5 generations |
  | C4 | same_t12 | 1.2 | same model, all 5 generations |

## 3. Model assignment (deterministic)

Within each decile, seeds are ordered by `seed_id`. Positions 1–18 → **Qwen0.5B stratum**,
positions 19–25 → **Qwen1.5B stratum** (18/7 per decile = 180/70 overall).
C1 8B subsample = positions **1–6** (0.5B stratum) and **19–20** (1.5B stratum) → 8 seeds per
decile, 80 seeds, 400 calls; C1 for all other seeds runs on the seed's CPU stratum model.
C3/C4 never use 8B. C2 is CPU-only and ignores the 8B subsample (every C2 chain crosses).

Resulting call ledger (exact, computed from the frozen files):

| model | calls |
|---|---|
| llama-3.1-8b (GPU) | 400 |
| qwen2.5-0.5b (CPU) | 2,900 |
| qwen2.5-1.5b (CPU) | 1,700 |
| **total** | **5,000** |

## 4. Execution order, checkpoints, stop rule

- Two CPU phases to respect "one CPU model at a time": **P1 = Qwen0.5B** (2,900 calls, includes
  C2 gens 1–2 for all seeds), **P2 = Qwen1.5B** (1,700 calls, includes C2 gens 3–5 for all seeds).
  8B runs concurrently with both phases on the GPU server, 1 request at a time.
- Within a phase, tasks are ordered **generation-major**, then condition, then seeds in
  **round-robin across deciles 1→10** so that any truncation leaves every decile measured at the
  same generation.
- Append-only checkpoint: one JSONL line per completed call, flushed every line; resume skips
  `call_id`s already present. Progress file updated every 250 calls.
- Stop rule: stop at 5,000 completed calls, or at wall-clock 07:30 (8 h from ~23:30), whichever is
  first. **Achieved N and per-decile n are reported; cells with <3 chains are marked UNMEASURED;
  cells with 3–9 chains are reported but flagged UNDER-POWERED.** No silent pooling across deciles.

## 5. Metrics (per generation row)

1. **Semantic similarity to the seed**: cosine of mean fastText word vectors
   (`fasttext-wiki-zh/wiki.zh.vec`, OOV token → mean of its CJK characters if present, else
   skipped); secondary: char 3-gram TF-IDF cosine (scikit-learn) as a sensitivity check.
   Similarity to the *previous generation* is reported as well (step similarity).
2. **Exact value retention (0–4)**: for each of the 4 ledger values, normalised string presence
   (digits/commas/punctuation normalised; dates accepted as `YYYY-MM-DD` or `YYYY年M月D日`;
   topic accepted as the full literal). Report count and fraction.
3. **Length** in characters.
4. **Character-level novelty rate**: `1 − LCS(text_g, text_{g−1}) / len(text_g)`, LCS = longest
   common subsequence.
5. **Mutation class** (per generation, from `difflib.SequenceMatcher` opcodes of `text_g` vs
   `text_{g−1}`, mutually exclusive, priority order): `deletion` (relative deleted chars ≥ 0.2 and
   more deletion than insertion), `addition` (insertion ≥ 0.2 and more insertion), `substitution`
   (replaced ≥ 0.2), `format_shift` (changes confined to punctuation/spacing/wrapper characters),
   else `verbatim`.
6. **Per chain**: similarity decay fit `sim(g) = a · exp(−g/τ)` on g = 1..5 (non-negative
   least squares on log-sim where sim>0; fallback to linear fit), **half-life = τ·ln 2**;
   `sim5`; total value loss (4 − retention at g=5); final-text diversity = mean pairwise
   `1 − cos` across chains of the same (decile, condition) at generation 5.

## 6. Inference plan

- **Cluster bootstrap by seed**, 1,000 replicates, stratified by decile: resample seeds within
  decile, recompute all per-chain statistics, report 95 % percentile CIs. Seed is the clustering
  unit because the 4 conditions of one seed share the seed.
- Decay half-life: per (decile × condition) mean/median with CI; per decile 1–10; per model;
  per composition (C1 vs C2 on the 250 seeds, paired by seed); per temperature (C3 vs C1 vs C4).
- Effect sizes reported as differences in half-life (generations) and value retention (values),
  with paired CIs on the shared seeds.
- Tail check (the point of the owner's directive): deciles 8–10 vs deciles 1–3, with per-decile
  CIs; if the tail CI excludes the head point estimate, say so explicitly; if not, say the pilot
  cannot distinguish them and report the CI width that bounds the difference.
- **Selection arm**: at generation 4, for 40 stratified chains (4 per decile) build 3 variants
  from the SAME gen-3 text — (a) the chain's own gen-4 text, (b) a Qwen1.5B retell of gen-3,
  (c) a Qwen0.5B retell of gen-3 — and ask Llama-3.1-8B (T=0.0) which is "most memorable"
  (answer 1/2/3). Selection differential = mean(selected) − mean(all 3) for value retention and
  for length, with seed-cluster bootstrap CI. 40 × (2 generation calls + 1 judge call) = 120 calls,
  outside the 5,000 (reported separately).
- Multiplicity: 10 deciles × few contrasts is exploratory at this scale; no family-wise
  correction is applied, and every table is reported with CIs rather than p-values alone.

## 7. What would falsify the core claims

- If half-life is invariant across temperature within CI, the "temperature accelerates decay"
  claim fails.
- If cross-model (C2) loss is indistinguishable from same-model (C1) loss on paired seeds, the
  "cross-family transmission is lossier" claim fails.
- If selection differential on value retention has a CI spanning 0, "memetic fitness emerges"
  fails for this pilot.
- If the long tail (d8–10) CI overlaps the head, we report "not distinguishable at n≈25/decile".



---

## AMENDMENT 1 — 2026-12-04T23:56+08:00 (recorded BEFORE the main run; pre-run calibration)

Trigger: a 33-call calibration prefix under the frozen protocol showed that **Qwen0.5B copies the
input verbatim at T=0.7 and even when explicitly told to rephrase** (3/3 identical outputs), while
Qwen1.5B paraphrases at T=0.7/1.2 (digit transposition observed: 23921624 → 23921642) and copies
at T=0.0, and Llama-3.1-8B paraphrases at T=0.7. With the original 18/7 stratum split, 2,900 of
5,000 calls would sit in a near-zero-mutation copyist regime, leaving only ~2,100 calls for the
decay regime that the decile question needs.

Change (only this): seed-stratum split within each decile becomes
- positions 1–13 → Qwen0.5B stratum (130 seeds), positions 14–25 → Qwen1.5B stratum (120 seeds);
- C1 8B subsample = positions 1–5 (0.5B stratum) and 14–16 (1.5B stratum) → 8 seeds/decile,
  80 seeds, **400 calls** (unchanged);
- everything else (conditions, prompts, temperatures, chain length, metrics, ordering, stop rule)
  is unchanged.

New exact call ledger: llama-3.1-8b 400; qwen0.5b 2,200; qwen1.5b 2,400; total 5,000.

The 33 calibration rows produced under the v1 allocation are **discarded** (`calls_v1_calibration.jsonl`,
kept for audit) so that every analysed row comes from one allocation. Calibration rows are not
counted in the achieved N.

Interpretation fixed in advance: Qwen0.5B chains are expected to be a **fidelity floor** (no decay);
temperature-driven decay and the decile contrast are identified in the Qwen1.5B + Llama3.1-8B
sub-population, and the floor itself is reported as a result (mutation requires generative slack).
