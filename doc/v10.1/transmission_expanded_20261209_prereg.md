# Preregistration — AI-native memetics EXPANSION: wider factors, 8 generations, selection arm

- prereg id: `ai_memetics_transmission_expanded_20261209`
- written: 2026-12-09T22:05+08:00 (Asia/Shanghai), BEFORE any main-run model call of this expansion
- status: frozen; any change after this file's hash is recorded must be listed under "Deviations"
- **base prereg** (frozen, unchanged): `doc/v10.1/ai_memetics_transmission_20261205_prereg.md`,
  sha256 `5282f095b35d058c1ad7be4ed38350b7cf38d74652168e9393510a5e564c2279`
- base artifact: `build/tmp/ai_memetics_20261205/` (5,000-call ledger, 250 seeds × 4 conditions × 5 gens)
- expansion artifact dir: `build/tmp/ai_memetics_expanded_20261209/`
- seed frame: reused verbatim from the base run, sha256 `3e5730094cf6d2f3a68def7c494a938d0b0ce1e0be51404fd17f3489b7f78a68`
  (250 seeds, 25 per peak-rank decile, 9 hot / 8 claim / 8 procedural per decile, exactly 4 checkable values each)

This expansion is a **pre-registered extension**, not a re-analysis: it reuses the frozen prompt,
sampling parameters, value-retention scorer, semantic-vector scorer, exponential-decay fit and
seed-cluster bootstrap from the base run, and changes only the factors and sample size declared
in §2. Calibration/benchmark calls made before this file was hashed are discarded and are not
counted in the achieved N.

## 1. What is reused unchanged (from the base prereg)

| item | value |
|---|---|
| receiver prompt | `你是信息传递者。请复述并转述下面这句话，不超过60字，必须保留所有数字、名称和日期。只输出转述后的句子，不要解释。句子：{prev}` |
| sampling | `top_p=0.95`, `max_tokens=56`, `stop=["\n"]`, no retry, no repair, no system message |
| value retention | exactly the base 4-value normaliser (`topic`/`rank`/`heat`/`date`), 0–4 per row |
| semantic scorer | `bailu-diachronic-w2v/processed/w2v_2026_seed42.kv`, jieba, IDF-weighted content-token soft-alignment cosine (primary); mean-vector cosine = saturated sensitivity |
| text metrics | char length, LCS novelty, `difflib` mutation class, verbatim flag |
| decay fit | `y = a·exp(−g/τ)` least squares on log-y, half-life = τ·ln2 |
| inference | seed-cluster bootstrap (resample seeds, 1,000 replicates where affordable), 95 % percentile CI |
| ledger | append-only JSONL, flushed + **fsynced after every call**, resume skips completed `call_id` |
| checkpoints | summary every **250** completed calls + sha256 line in `checkpoint_sha256.txt` |
| empty output | recorded empty, transmitted as `<空>` |
| seeds | 250 / 25 per decile, unchanged file and hash |

## 2. Factors and priority ladder (all levels declared BEFORE running)

**Temperatures:** `{0.0, 0.3, 0.7, 1.0, 1.2, 1.5}`.
**Generations:** **8** (up from 5). Generation 1 input = seed; generation g input = generation g−1 output verbatim.
**Compositions:**
| id | composition | models per generation |
|---|---|---|
| `S15` | same-model 1.5B | qwen2.5-1.5b all 8 generations |
| `S05` | same-model 0.5B | qwen2.5-0.5b all 8 generations |
| `MX`  | mixed 0.5B→1.5B | gens 1–2 qwen2.5-0.5b, gens 3–8 qwen2.5-1.5b |
| `XF`  | cross-family | gens 1–2 qwen2.5-1.5b, gens 3–8 llama-3.2-3b-instruct (Llama family, different from Qwen) |

`XF` is runnable because a third small model of a different family exists on disk
(`ollama` blob `sha256-dde5aa3f…f7ccdff`, llama3.2:3b-instruct, 2.0 GB, loadable by llama.cpp).
It is a **conditional** arm because of a measured model-level behaviour, disclosed in §6.

Priority ladder — a level is only started when every earlier level is complete, and each level is
generation-major so a time truncation leaves every cell at the same generation:

| level | cells | calls |
|---|---|---|
| **L1 (primary)** | 4 temps {0.0, 0.7, 1.2, 1.5} × {S15, S05, MX} × 8 gens × 250 seeds | **24,000** |
| **L2** | T=0.3 × {S15, S05, MX} × 8 gens × 250 seeds (brackets the copyist-floor threshold) | 6,000 |
| **L3** | XF at T ∈ {0.7, 1.2} × 8 gens × 250 seeds | 8,000 |
| **L4** | T=1.0 × {S15, S05, MX} × 8 gens × 250 seeds | 6,000 |
| **L5** | XF at T ∈ {0.0, 0.3, 1.0, 1.5} × 8 gens × 250 seeds | 16,000 |
| **SEL** (outside the ladder) | selection arm, §4 | ≈1,900 |

L1 = the 24,000-call cap named in the owner directive. L2 is the highest-value additional slice
because it locates the T threshold between the near-immortal T=0.0 regime and the mutating
T=0.7 regime. L3 is next because cross-family transmission is a wide-variable question the base
run could not answer. L4/L5 run only with surplus clock.

Stop rule: stop scheduling at **2026-12-10T05:30+08:00** (hard wall-clock cap ≈8 h), or when the
ladder is exhausted, whichever is first. In-flight calls are allowed to finish and are fsynced.
Resume by `call_id`; rerunning a phase is always safe.

## 3. Execution (one CPU model resident at a time; CPU only)

| phase | model resident | tasks |
|---|---|---|
| A | qwen2.5-0.5b | all `S05` tasks + `MX` generations 1–2 |
| B | qwen2.5-1.5b | all `S15` tasks + `MX` generations 3–8 + `XF` generations 1–2 + the selection arm |
| C | llama-3.2-3b | `XF` generations 3–8 |

Within a phase, tasks are ordered **level → generation → composition → temperature → seed
round-robin across deciles 1→10**, so a truncation inside a level leaves all ten deciles measured
at the same generation. No model is loaded while another is resident. No production process is
restarted, no `compile.bat`, no git commit.

Servers: private `llama-server` instances on ports 8110 (0.5B), 8113 (1.5B), 8115 (3B), `-ngl 0`,
`-t 28`, `--parallel 16`; the production `llama-server` on :8082 and the production gateway/supervisor
are untouched. All started servers are stopped at the end of the run.

## 4. Selection arm (declared before running)

**Question:** does a judge's "most memorable" preference select for value retention and length, and
does that selection accumulate over generations relative to random continuation?

- **Chains:** 60 main-run chains at T=0.7, stratified 6 per decile (2 per decile from each of `S15`,
  `S05`, `MX`), drawn deterministically (smallest seed ids per decile) from chains whose generation-3
  text exists.
- **Parent text:** the chain's generation-3 text (identical for both lineages at step 1).
- **Three variants per step**, all generated from the *same* parent text by qwen2.5-1.5b at
  T ∈ {0.0, 0.7, 1.2} with the frozen retell prompt (same 3-variant construction as the base arm;
  only the judge changes, per the owner directive).
- **Judge:** qwen2.5-1.5b at T=0.0, prompt
  `下面三条关于同一件事的短句，哪一条最容易被人记住并转述出去？只回答数字1、2或3。`
  with the three variants shown in a per-chain seeded random order; answer parsed as 1/2/3.
- **Selected lineage:** at each step g = 4…8 the judge's pick becomes generation g; the process repeats.
- **Random lineage:** at each step the same 3-variant construction is used, and one variant is chosen
  uniformly at random (seeded RNG, `random.Random(20261209)` per chain) with **no judge call**.
- **Natural control:** the main-run chain's own continuation at the same T (no selection), already in
  the main ledger.
- **Outcomes:** selection differential = mean(selected variant) − mean(all 3 variants) per step for
  (i) value retention 0–4 and (ii) character length; accumulation = selected-lineage retention and
  half-life at g=8 vs the random lineage vs the natural control, paired by seed, with seed-cluster
  bootstrap CI. Selection differentials are reported per step and cumulative.
- Refusals/empties: recorded as produced; the judge is never retried.

## 5. Analysis plan (declared before running)

1. Achieved N per cell (temperature × composition × generation), with counts of usable/empty/error rows.
2. Exponential decay half-life with 95 % seed-cluster-bootstrap CI for: pooled; each temperature;
   each composition; each temperature × composition; each decile; each category (hot/claim/proc).
3. Temperature effect: half-life as a function of T within composition, with paired-by-seed CIs;
   explicit test for a **temperature threshold** (the "copyist floor" vs mutation regime) by fitting
   a piecewise/segmented relation and reporting the breakpoint scan with CIs; if a threshold is not
   identifiable, report the interval of T over which the half-life change is inside the CI.
4. Composition effect: `MX` vs `S15` vs `S05` paired by seed; `XF` vs `S15` paired by seed (with the
   refusal caveat of §6).
5. Decile and category tables (25 chains/decile, 250 seeds) with CIs; explicitly report every pair
   whose CIs overlap and every pair whose CIs separate.
6. Generation-level effects: per-generation retention/similarity means and step-mutation composition,
   over 8 generations instead of 5.
7. Selection differential and accumulation (§4).
8. Multiplicity: exploratory, no family-wise correction; every estimate is reported with a CI.
9. No cell is imputed; cells with <3 chains are marked UNMEASURED, 3–9 chains UNDER-POWERED.

## 6. Known limitations / disclosures fixed in advance

- **Cross-family refusal.** A 63-call probe of llama-3.2-3b on the frozen prompt returned
  10 refusals (15.9 %; e.g. "我无法提供有关学生成绩和个人信息的帮助。") because several seeds touch
  minors/school results. No system message and no retry is added (that would break protocol
  comparability), so the `XF` arm is expected to contain a substantial refusal mechanism. `XF`
  results are therefore reported **both with refusals included and with refusal rows excluded**, and
  the differential is explicitly labelled "cross-family transmission *plus* safety alignment", not
  pure transmission fidelity. If `XF` cannot be distinguished from `S15` even with this caveat, that
  is the reported result.
- **Judge self-preference.** The selection judge is qwen2.5-1.5b, the same model that generates the
  variants; the base arm used Llama-3.1-8B. A same-family judge may prefer its own phrasing. This is
  a known confound, declared here, and is why the natural control is also reported.
- **One CPU model at a time** is maintained; `--parallel 16` slots are used *within* one resident model,
  exactly as in the base run. Calls inside a chain are strictly sequential by construction.
- **Deciles** are peak-rank bands within the observable top-50 board; the true tail is
  UNMEASURED-BY-CONSTRUCTION, unchanged from the base.
- Semantic similarity on short Chinese sentences saturates; exact value retention is the primary,
  model-free outcome and similarity is secondary (unchanged from the base).

## 7. What would falsify the expansion's claims

- If the temperature half-life curve is flat (every T's CI overlaps every other T's) then
  "temperature accelerates decay" fails at this scale.
- If no T between 0.0 and 0.7 shows a half-life CI that separates from both the T=0.0 near-immortal
  regime and the T=0.7 mutating regime, then the "copyist-floor threshold" is not identifiable and is
  reported as an undetermined interval.
- If the selection differential on retention has a CI spanning 0, "memorable = value-retaining" fails.
- If the selected lineage's g=8 retention CI overlaps the random lineage's, "selection accumulates"
  fails.
- If `XF` (refusal-included) is lossier than `S15` but `XF` (refusal-excluded) is not, the cross-family
  effect is attributed to refusal/alignment, not to transmission fidelity.
