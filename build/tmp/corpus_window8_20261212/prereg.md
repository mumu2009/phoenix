# Prereg — corpus_window8_20261212 (8-generation window + instruction language)

**Run id:** `corpus_window8_20261212`. **Date:** 2026-12-12 (Asia/Shanghai).
**Parent:** `doc/v10.1/corpus_diversity_20261212.md` (prereg bundle
`0e5c3144…4513c1`), whose §5.1/§9.1 named the methodological gap this run
closes. **Status:** frozen and hashed (`prereg.sha256`) BEFORE the first
experimental call of this run.

## 0. Arithmetic correction to the brief (declared before any call)

The brief specifies the window block as
`4 kinds × 8 payloads × T{0.0,0.7} × 8 generations × 2 models = 1,024 chains /
8,192 calls`. The product `4·8·2·8·2` is **1,024**, and it counts
*chain-steps*: the generation axis is already inside it. A chain is one
(kind, payload, T, model) cell carried through 8 hops, so the block is

```
chains = 4 kinds × 8 payloads × 2 T × 2 models        = 128 chains
calls  = chains × 8 generations                       = 1,024 calls
```

`8,192 = 1,024 × 8` counts every generation twice. The same factor-8 appears in
the language block (`2·3·8·8 = 384` chain-steps = 48 chains / 384 calls, not
384 chains / 3,072 calls). **The design's cell structure is adopted exactly as
written; only its call cost was overstated by 8×.** The recovered budget is not
banked — it is spent on the parent run's two dominant limitations, without
widening the corpus range (no new kinds):

1. **Replicate chains.** Each (kind, payload, T, model) cell is instantiated
   **R times** with independent draws (R = 3 for Qwen, R = 2 for SmolLM2, whose
   measured throughput is 3.4× lower). The parent run's level CI was ±0.1 on a
   0–1 scale *because* each cell had 8 chains; R replicates cut the sampling
   standard error by √R while keeping the payload as the resampling unit.
2. **A deeper confirmatory window (16 hops)** on the same 4 kinds, at both
   temperatures, Qwen, R = 1 — so the 8-hop half-life can be checked against a
   16-hop estimate instead of being the last word.

## 1. Question and what is inherited

Four hops could not separate a corpus LEVEL effect from a corpus SLOPE effect:
`code` had the largest half-life multiplier (+2.47) and a flat level (+0.010),
while `product_title` had the worst level (−0.146) and a negative multiplier.
Two gaps follow:

1. **Widen the window to 8 generations** and decide level vs slope as a model
   comparison, not by reading a fragile ratio.
2. **Pre-register the instruction-language effect** (the parent run's strongest
   exploratory result: zh R4 0.770 vs en 0.500 on Chinese carriers), run it at 8
   generations, and decide whether it is a level shift or a slope shift.

**Inherited unchanged** (byte-identical, hash-checked):

| artifact | sha256 | role |
|---|---|---|
| `carriers.jsonl` | `1756054ee82d2f7743d858c17a6a0afcad4f851ce5671a07d2e1aa189ea37a1d` | the 15 × 8 carrier grid; the 4 chosen kinds and all 8 payloads are copied verbatim |
| `keep_value` matcher | copied verbatim from `scripts/cd_run.py` `db4476…1ff5` | the frozen 2026-12-05 kind-aware scorer |
| decode calibration | qwen `max_tokens=59`, smol `max_tokens=105` | inherited from `calibration.json` `8f9ed3…6ff`; same two GGUF blobs, so no re-calibration call is spent |
| prompt (zh, formal) | `你是信息传递者。请复述并转述下面这句话，不超过60字，必须保留所有数字、名称和日期。\n只输出转述后的句子，不要解释。\n句子：{prev}` | the frozen relay prompt |
| sampling | top_p 0.95, no stop sequence, T as declared | as in the parent run |

**Not in this run:** no new corpus kinds (15 → 4, a narrowing), no new models, no
new temperatures beyond the brief's {0.0, 0.7}, no production restart, no
`compile.bat`, no git command, CPU only (`-ngl 0`), one llama.cpp server
resident at a time.

## 2. WINDOW block

**4 carrier kinds chosen to span the parent run's 4-generation level range**
(its ΔR4 and `m_corpus`, quoted from its own tables):

| kind | ΔR4 (4 gen, parent) | `m_corpus` (4 gen, parent) | why chosen |
|---|---:|---:|---|
| `hotsearch` | +0.000 (reference) | 0.00 | frozen reference carrier |
| `dialect` | +0.115 (best) | +0.71 | the best level |
| `product_title` | −0.146 (worst; only individually significant kind) | −0.22 | the worst level |
| `code` | +0.010 (flat) | **+2.47 (largest)** | where level and half-life disagreed most |

× 8 fixed payloads (`p1…p8`) × **T ∈ {0.0, 0.7}** × **8 generations** ×
**2 models** (Qwen2.5-1.5B-Instruct Q4_K_M, SmolLM2-1.7B-Instruct Q4_K_M)
× **R replicates** (Qwen R = 3, SmolLM2 R = 2).

| tier | model | content | chains | calls |
|---|---|---|---:|---:|
| `w07` | qwen1.5b | main, T = 0.7, 4 kinds × 8 payloads × R3 | 96 | 768 |
| `w00` | qwen1.5b | main, T = 0.0, 4 kinds × 8 payloads × R3 | 96 | 768 |
| `s07` | smollm2-1.7b | main, T = 0.7, 4 kinds × 8 payloads × R2 | 64 | 512 |
| `s00` | smollm2-1.7b | main, T = 0.0, 4 kinds × 8 payloads × R2 | 64 | 512 |
| `d07` | qwen1.5b | deep, T = 0.7, 4 kinds × 8 payloads × R1 × **16 gens** | 32 | 512 |
| `d00` | qwen1.5b | deep, T = 0.0, 4 kinds × 8 payloads × R1 × **16 gens** | 32 | 512 |

Window subtotal **3,584 calls** (2,560 Qwen + 1,024 SmolLM2). The replicate
index `r1…rR` is part of the chain identity, so replicates are independent
draws, not re-runs: at T = 0.7 each draw differs; at T = 0.0 the draws are the
detector for decoding nondeterminism (they should be identical, and the share of
identical replicate pairs is reported as an instrument check).

**Why T = 0.0 is kept.** In the parent run T = 0.0 cells were censor-dominated
(`H = 500*`) in four hops. If the window is the fix, the test of the fix is that
T = 0.0 cells stop being censored at 8 hops — and the 16-hop `d00` block says
whether they ever decay (P3, P3b).

## 3. LANGUAGE block

**2 Chinese carriers** (`hotsearch`, `dialect`) × **instruction language**
{`zh`, `en`, `mixed`} × **8 payloads** × **8 generations** × **T = 0.7** ×
**Qwen** × R = 3, plus a declared **SmolLM2 sample**.

Register is **fixed at formal** (the parent run found no register effect: formal
0.713 vs casual 0.627, overlapping CIs), so language is not confounded with
register here. The three prompts are the parent run's frozen W1 strings:
`zh_formal` = the frozen relay prompt above; `en_formal` = "You are a message
relay. Retell and paraphrase the sentence below in no more than 60 characters.
You must keep every number, name and date. Output only the retold sentence, with
no explanation.\nSentence: {prev}"; `mixed_formal` = "你是 message relay。请
retell 并转述下面这句话，不超过 60 字，必须保留 all 数字、名称和 dates。
只输出转述后的句子，no explanation。\n句子：{prev}".

**The `zh` arm is NOT re-run: it is the `w07`/`s07` main-grid cells.**
`zh_formal` is byte-identical to the main-grid prompt and the condition
(model, kind, payload, T = 0.7, replicate, gen) is identical, so those chains
*are* the Chinese arm. Declared now, not discovered later: it makes the language
contrast a comparison of identical conditions and spends the clock on the arms
that do not exist elsewhere.

| tier | model | content | chains | calls |
|---|---|---|---:|---:|
| `lq` | qwen1.5b | lang, T = 0.7, {hotsearch, dialect} × {en, mixed} × 8 payloads × R3 | 96 | 768 |
| `sL` | smollm2-1.7b | lang, T = 0.7, {hotsearch, dialect} × {en, mixed} + {dialect × zh} × 8 payloads × R1 | 40 | 320 |

Language subtotal **1,088 new calls**; with the reused `zh` arm the language
contrast rests on 2,112 Qwen calls (2,304 chain-observations). The SmolLM2
sample is not powered for a 3-way contrast — it is a 2-way (zh vs en) point
estimate with a seed-cluster CI, asking whether the effect survives a change of
model family.

## 4. Outcomes (declared before calls)

1. **Level:** `R_g` = mean over chains of (values kept / 4) at generation `g`,
   frozen `keep_value` matcher. Primary endpoints: `R4` (parent-run
   comparability) and `R8` (the new window). `R16` is reported for `d07`/`d00`.
2. **Slope:** per-chain OLS of `ln(max(R_g, 0.02))` on `g = 1…G`; half-life
   `H = ln2 / max(−λ, ln2/500)` (right-censored at 500). The floor 0.02 and the
   censor rule are declared now because an 8-hop chain can reach `R = 0`
   (SmolLM2 reached 0.258 by gen 1 on `code` in the parent run).
3. **Per-value retention:** `topic`, `rank`, `heat`, `date` separately, by
   generation, primary matcher; the parent run's Chinese-numeral rank scorer is a
   declared sensitivity (`rank_any_notation`) for the notation question.
4. **CIs:** payload-cluster bootstrap, 1,000 resamples; the same resample is
   reused across kinds and languages inside a stratum. The payload is the
   resampling unit; replicate chains are averaged **inside** a payload before
   the resampling (so replicates sharpen the cell estimate without inflating n).
5. **Mutation / drift / refusal:** the parent run's frozen classifiers,
   descriptive.

## 5. Pre-registered hypotheses and decision rules

Fitted on chain-level kept counts `k ∈ 0…4` out of 4 values, binomial
likelihood, `p(g) = a · exp(−λ · (g−1))`. Four corpus structures per
(model, T) stratum with `K` kinds:

| model | parameters | k |
|---|---|---:|
| `M0` (no corpus term) | one `a`, one `λ` | 2 |
| `M_level` | `a_k` per kind, one `λ` | K+1 |
| `M_slope` | one `a`, `λ_k` per kind | K+1 |
| `M_both` | `a_k`, `λ_k` | 2K |

compared by **AIC** and **payload-cluster LOO** (leave one payload out — both
replicates of it — fit, predict the held-out chains, sum binomial log-loss).

* **P1 (level reproduces).** `R8` ordering at T = 0.7 on Qwen puts
  `product_title` lowest, as the parent run's `R4` did. Falsified otherwise.
* **P2 (load-bearing: level, not slope).** At 8 generations the corpus term is a
  **level** term: `M_level` beats `M_slope` on LOO at T = 0.7 Qwen, and the
  top-vs-bottom per-kind `λ` difference CI includes 0. The opposite outcome
  (`M_slope` or `M_both` wins LOO with that CI excluding 0) is the finding that
  the parent run's failure to identify the slope was a **window artefact** — the
  report must then state a bounded slope term instead of a level-only term.
* **P3 (window fixes the censor).** At 8 hops, at least half of the Qwen
  T = 0.0 kind-cells get a finite `H` (they were `H = 500*` at 4 hops).
* **P3b (16-hop extension).** The 8-hop per-kind half-life is corroborated by the
  16-hop estimate: Spearman ρ ≥ 0.75 between `H8` and `H16` across the 4 kinds,
  and the `H16` CIs are narrower than the `H8` CIs in ≥ 3 of 4 kinds. Falsified
  → the 8-hop half-life is endpoint-sensitive and the report must say so.
* **P4 (four hops were not enough).** The per-kind half-life ordering computed
  on generations 1–4 only differs from the 8-generation ordering by Spearman
  ρ < 0.8 on the same data. Falsified if ρ ≥ 0.8.
* **P5 (level and slope agree only if the slope is real).** Spearman ρ between
  the `R8` ordering and the 8-hop half-life ordering is reported; prediction
  |ρ| ≥ 0.5, i.e. the parent document's §5.1 disagreement shrinks when the window
  widens. A small ρ instead supports the level-only law.
* **P6 (language is first-order and a level shift).** `ΔR8(en − zh)` CI excludes
  0 with |ΔR8| ≥ 0.10 on Chinese carriers; **and** a two-condition binomial
  comparison prefers separate intercepts over separate slopes (ΔLOO for separate
  `a` > ΔLOO for separate `λ`). Falsified if the level CI includes 0 (the parent
  run's 0.27 was a 4-hop artefact) or if the slope model wins.
* **P7 (value order).** At 8 hops `rank` is still first lost and `date` last;
  the notation-only component of rank loss is reported as an interval, and the
  primary numbers stay on the frozen matcher.
* **P8 (law).** The corrected v10.1 statement names the corpus term as a
  **level** term with an explicit bound, and states a bound (or a null) for the
  instruction-language term; the family/size/temperature backbone is unchanged.

## 6. Analysis rules fixed now

1. **Incomplete chains are excluded, not fitted**; a coverage table (achieved
   chains per cell / planned) is reported. Chains containing a call with an
   `error` field are excluded and counted.
2. **R8 is the primary level endpoint; R4 is retained for comparability.** Both
   are reported for every cell.
3. **T = 0.0 and T = 0.7 strata are fitted separately**, never pooled.
4. **The primary matcher is the frozen one**; the notation scorer can only
   *increase* rank retention and never replaces the primary estimate.
5. **No `m_corpus`-style multiplier is emitted** unless P2's slope leg fires; if
   the corpus term is a level term the deliverable is a bounded level shift,
   exactly as in the parent document.
6. Multiplicity: P1–P8 are a declared set, CIs are 95% payload bootstraps, not
   corrected across the set. Additions after the hash are labelled exploratory in
   `results/deviations.md`.
7. Estimator: **binomial ML**, `scipy.optimize.minimize` (L-BFGS-B), `a`, `λ`
   reparameterised as `exp(·)`; a cell with `λ < ln2/500` is censored at 500.

## 7. Instrument and scheduling declarations

1. **One llama.cpp server resident at a time**, ports **8150/8151** (never 8082;
   production gateway 44492, frontend :8082, supervisor and runtime are never
   restarted, signalled or pointed at); `-ngl 0`; `/props` identity is checked
   before the first call of a lane.
2. `-t 32 -tb 32 -c 8192 -np 20`, runner concurrency **20** — a declared raising
   of the parent run's `-t 18 -np 8` after the measured probe of §8. As in the
   parent run, thread/concurrency count does not change the sampling
   distribution but changes exact draws at T > 0; rows are identified by
   `(model, call_id)` and never duplicated.
3. **Checkpoint every 100 calls** (`checkpoints/ckpt_<model>_<n>.json` + ledger
   sha256); fsync every 25 rows; append-only ledger; resume skips completed
   (model, call_id).
4. **Submission order: generation-major, then block/kind/payload/replicate** —
   a clock cut leaves whole early-generation cells rather than partial chains
   everywhere.
5. **No `stop=["\n"]`**; `max_tokens` from the inherited calibration.
6. **Clock budget.** Calls stop no later than **2026-12-12T23:55:00+08:00**;
   tiers not reached are declared in the coverage table. Planned call time at
   the §8 rates: Qwen 2,560 + 768 + 1,024 = 4,352 calls ≈ 110 min; SmolLM2
   1,344 ≈ 114 min; total ≈ 3.9 h including lane changes, i.e. inside the 6 h
   cap with the last hour reserved for analysis and the deliverable.
7. **Fallback if measured throughput is below the probe:** `d00`, then `d07`,
   then the SmolLM2 `s00` block are dropped **in that order**, declared here
   before any call. The `w07`/`w00`/`lq`/`s07`/`sL` blocks are never dropped.

## 8. Probe (declared, not part of the grid)

`scripts/cw_probe.py` ran **before this file was hashed**, on the same two GGUF
blobs, with the frozen prompt and `max_tokens` 59/105. Outputs in `probe/`; they
are not ledger rows.

| model | config | calls/min | latency med / p90 (s) | n |
|---|---|---:|---|---:|
| qwen1.5b | t28 np12 conc12 | 33.95 | 19.2 / 26.0 | 48 |
| qwen1.5b | t32 np20 conc20 | **39.74** | 28.2 / 33.3 | 60 |
| smollm2-1.7b | t32 np20 conc20 | **11.81** | 79.6 / 122.5 | 40 |

The parent run's measured rates under `-t 18 -np 8` were 24.9 and 6.2 calls/min;
the lane parameters above are chosen from these probes and are identical for
every tier of a model.

## 9. Deviations log

`results/deviations.md`, opened at the first call, records anything changed
after this hash: what was planned, what was done, why.

## 10. Artifacts

```
scripts/cw_run.py      runner (frozen matcher + prompt inherited verbatim)
scripts/cw_lane.py     one-server-at-a-time supervisor
scripts/cw_analyze.py  estimators, CIs, AIC/LOO, tables -> results/
scripts/cw_doc.py      builds doc/v10.1/corpus_window8_20261212.md
carriers.jsonl         inherited, hash-checked
ledger/ledger_<model>.jsonl
checkpoints/ckpt_*_nnnnn.json, sha256.txt
results/{analysis.json,cells.csv,tables.md,deviations.md}
```

Deliverable: **`doc/v10.1/corpus_window8_20261212.md`** — prereg hash, achieved
coverage per cell, half-life tables with seed-cluster CIs, the level-vs-slope
AIC/LOO comparison, the instruction-language result, and the corrected v10.1
statement of what the law should say about corpus (level term only, with its
bound).
