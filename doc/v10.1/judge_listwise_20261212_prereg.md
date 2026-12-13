# Judge instrument, round 2 — listwise / abstain / anchors (preregistration)

**Round:** v10.1 memetics, 2026-12-13 (Asia/Shanghai).  **Status:** preregistered —
this file and the design are frozen and hashed before the first scored call.
Continues `doc/v10.1/judge_param_sweep_20261212.md`, which found accuracy inert
across pairwise letter/score/yes-no, 40 model-cells, 6,400 calls.

**No production restart (gateway 3384), no `compile.bat`, no `git commit`, CPU
only, one model resident at a time, wall clock <= 5 h.**  Artifacts live under
`phoenix/build/tmp/judge_listwise_20261213/` (the round runs on 2026-12-13; the
deliverable keeps the requested file name `judge_listwise_20261212.md`).

## 0. Frozen hashes

| artefact | sha256 |
|---|---|
| design (canonical, LF-normalised JSON) | `5a517b33545267e2eea8f60ab35d99deaf2aeb7362d7cd8302c535492c0d8ee8` |
| design.json bytes | `5a517b33545267e2eea8f60ab35d99deaf2aeb7362d7cd8302c535492c0d8ee8` |
| prompt templates (`jl_prompts.py`) | `6f4eb0b040f7e763ccf25205d9eff79f1f488ed8d24f0fb83b46de13232ed61a` |
| listwise items (400) | `4b97ff13532db3ae10b6ca11cf5d0a12303825908c6eea50584282d0fc707304` |
| anchors (4) | `a5fa25965c6e548e52757c980d09529e294048ff501b527f77641df3b8ed42ac` |
| tasks qwen25-1.5b (4,320 calls) | `a628ee0b2816619d3d32192c3a870639ca0e74fd902fddc79ce3715e33d3ee9b` |
| tasks smollm2-1.7b (840 calls) | `ad732238bc984d80cdf26ce030b13109acff2427202774a5e528f23dd65584f7` |
| pair sample (frozen 2026-12-12) | `ca6fcfd1c48bef6b8e46c034d3daf05bf3b0ea0fa198d7be48cc73d74aef2b0a` |
| pool bytes | `164e5b9ef4a75f6de8257d96d2986722840685a88897fa5b73f2c7f539de5688` |
| model qwen25-1.5b | `6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e` |
| model smollm2-1.7b | `decd2598bc2c8ed08c19adc3c8fdd461ee19ed5708679d1c54ef54a5a30d4f33` |

Design created 2026-12-13T01:15:05Z; first scored call after this file is written.

## 1. Question

The previous round could not move accuracy with *pairwise* instruments.  This
round asks whether the judge can be made to express content knowledge at all by
changing the **task shape**: listwise ranking instead of forced-choice pairs,
an explicit abstention option, outcome-labelled few-shot anchors, and the
format/reasoning/language of the ranking request.

The judge is the *instrument under study*, not the product.  If every cell is at
chance, that is a statement about these 1.5–1.7 B CPU models on this hard task.

## 2. Outcome and items

The outcome is **real 6-hour survival** in the frozen pool (`title_surv`
survived to +6 h, `title_non` did not).  All stimuli come from the frozen
200-pair stratified sample and, for anchors, from the rest of the same pool.

### 2.1 Listwise items

- 10 items per (board x rank-decile) stratum for N=3 and 10 for N=5 → **200 items
  per N** (20 strata x 10).
- An item is a list of N candidates drawn from **one stratum**, mixing survivors
  and non-survivors: k survivors and N−k non-survivors, with k alternating
  ceil(N/2)/floor(N/2) between consecutive items.  Therefore the chance top-1
  survivor rate is exactly **0.5**, and every item has the same number of
  cross-label candidate pairs (N=3: 2, N=5: 6).
- Candidate labels are **list positions 1..N**; the layout is fixed by
  `md5(seed|N|board|decile|p|item|title)`, independently of the labels.  A
  position-following judge therefore scores at chance on both agreement and
  top-1 by construction.
- Ground truth is the total preorder "every survivor outranks every
  non-survivor".  Within-label pairs are ties and are **excluded** from tau.
- Topics may recur across lists inside a stratum (the stratum holds only 20
  topic instances); a topic never repeats inside one list.  This is a documented
  limitation, not a design variable.

### 2.2 Pairwise items

The unchanged letter instrument from the previous round, on the frozen 200-pair
sample (both orders), for the tie/abstain, score and anchor cells; and on the
**same candidate pairs that the listwise items contain**, for the comparator.

### 2.3 Anchors

Four **real pool pairs with real 6-hour outcomes**, disjoint from every evaluated
item, selected deterministically from the pool outside the 200-pair sample
(2 bilibili + 2 weibo).  The anchor list is **nested and fixed**: level m shows
the first m anchors.  Answer position is balanced by construction (survivor in A
for m=1,3; in B for m=2,4), so any slot bias the anchors induce is visible in
the per-level first-slot rate.

## 3. Cells (frozen)

Qwen2.5-1.5B is primary and runs every cell; SmolLM2-1.7B runs a preregistered
subset (identical instrument, fewer items).  Planned calls:

| cell | kind | factors | Qwen | SmolLM2 |
|---|---|---|---|---|
| `lw3_en_direct` | listwise N=3 | en, numbered lines, direct | 200 items | 60 |
| `lw5_en_direct` | listwise N=5 | en, numbered lines, direct | 200 | 60 |
| `lw3_zh_direct` | listwise N=3 | zh vs en (language cell) | 200 | — |
| `lw3_en_json` | listwise N=3 | JSON vs numbered lines | 200 | — |
| `lw5_en_json` | listwise N=5 | JSON vs numbered lines | 200 | — |
| `lw5_en_cot` | listwise N=5 | think-then-answer vs direct | 200 | — |
| `pair_tie_en` | pairwise + tie | abstain option on/off (2 orders) | 400 | 160 |
| `pair_anchor_en` | pairwise + anchors | m = 0/1/2/4, nested (2 orders) | 800 (100 pairs) | 320 (80 pairs, m=0/4) |
| `pair_score_en` | pairwise 0-100 | score vs letter | 400 | — |
| `pair_cmp_lw3` | pairwise | same cross-label pairs as `lw3` items, 2 orders | 800 | 240 |
| `pair_cmp_lw5` | pairwise | same pairs as a 60-item `lw5` subset, 2 orders | 720 | — |

Total planned: **4,320 calls (Qwen) + 840 (SmolLM2)**.  Sampling: greedy
(temperature 0), top_p 1.0, repeat_penalty 1.0, repeat_last_n -1, **no system
message** in any cell, answer parsed from text.  `max_tokens` is fixed per cell
(16/24 for direct N=3/N=5, 40/56 for JSON, 200 for CoT, 4–6 for pairs).

## 4. Analysis plan (preregistered)

1. **Primary listwise metric — pairwise agreement** over cross-label candidate
   pairs (chance 0.5).  `tau = 2*agreement - 1`.  Reported per cell with a
   1,000-draw percentile **cluster bootstrap over list items**.
2. **Top-1**: share of lists whose rank-1 candidate is a survivor; chance = 0.5
   by construction.  Also report per-position top-1.
3. **Position bias**: P(rank-1 = position p) vs 1/N, mean assigned rank per
   position vs (N+1)/2, and agreement split by whether a survivor sits at
   position 1.
4. **Pairwise accuracy** over both orders (chance 0.5), with the same bootstrap
   over pairs; first-slot rate F and `accuracy = 0.5 + (F_AB − F_BA)/2`.
5. **Abstention**: tie rate with cluster CI; accuracy on non-abstained pairs;
   abstention AUC = P(abstain | forced-follow-up wrong) ranked against
   P(abstain | forced-follow-up right), where a tie answer triggers **exactly one
   forced A/B call** on the same pair and order (the only runtime-generated
   calls in this design; they are diagnostics, not chance tests).  AUC > 0.5 means
   the judge abstains more when it would have been wrong.
6. **Anchor dose-response**: accuracy at m = 0,1,2,4 (nested anchors), slope from
   item-level WLS with bootstrap CI, and a separate check of the per-level
   first-slot rate (did the anchors merely move the slot?).
7. **Variance decomposition**: call-level WLS on correctness/agreement with
   factor dummies (design cell, list size, format, reasoning, language, anchor
   count, tie option); partial R² per factor with cluster-bootstrap CI.  The
   listwise cells are a 6-of-16 fraction of the 2^4 (size/format/reasoning/
   language) design, so these are main effects averaged over an unbalanced
   fraction, reported as such.
8. **Multiplicity**: the Bonferroni family is **every primary chance test in the
   chance table** (model x cell x metric); K is stated in the results doc and the
   adjusted interval is reported next to the 95 % one.  Holm-adjusted p-values
   are reported for the same family.
9. **Continuity with round 1**: the pairwise letter cells are the same instrument
   and sample as round 1's `c00`/`c07`-family cells, so the pairwise comparator
   doubles as a replication check.

## 5. Stop rule and achieved N

One model resident at a time.  Each completed call is appended to
`raw/ledger_<model>.jsonl` (flush per row, fsync every 50) and a checkpoint with
the ledger sha256 is written every 250 calls.  Task order is round-major (one
stratum round per block), cell-major inside a round, so a clock cut leaves every
cell with the same completed rounds.  The run stops at the earlier of all frozen
tasks complete or the per-model wall-clock deadline (Qwen 12:05, SmolLM2 12:50).
Achieved N is reported per cell; a short cell is a cost outcome, not a design
change.

## 6. Predictions staked before scoring

1. Listwise agreement will be at chance (|tau| < 0.1) in the direct cells, and
   the ranking will be **position-determined** (a near-fixed permutation of
   positions 1..N rather than content).
2. JSON and numbered-lines will parse differently but agree in substance;
   CoT will not lift accuracy.
3. The tie option will be used rarely by Qwen; abstention AUC will not exceed
   0.5 by a Bonferroni-clean margin.
4. Anchors 0→4 will not move pairwise accuracy above chance, and the per-level
   first-slot rate will track the anchor answer composition if the model is
   slot-following rather than outcome-conditioned.
5. The pairwise comparator on the same candidate pairs will sit at chance,
   reproducing round 1.

A confirmed prediction is still a null result; the deliverable reports the
effect sizes and CIs, not only the verdict.
