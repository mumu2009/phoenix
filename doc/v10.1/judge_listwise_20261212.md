# Judge instrument, round 2: listwise ranking, abstention, calibration anchors (v10.1, 2026-12-13)

**Round:** v10.1 memetics, 2026-12-13 (Asia/Shanghai).  **Status:** preregistered; design and prompt templates hashed before the first scored call; frozen item list; two models, one resident at a time; cluster-bootstrap CIs over items/pairs.  **No production restart, no `compile.bat`, no `git commit`, CPU only.**  Continues `doc/v10.1/judge_param_sweep_20261212.md`, which found accuracy inert across pairwise letter/score/yes-no over 40 model-cells.  First scored call 2026-12-13T09:21:07+0800, last 11:57:36+0800 (2 h 37 min of scoring, 2 h 56 min end to end, inside the 5 h cap).

Artifacts: `phoenix/build/tmp/judge_listwise_20261213/{artifacts,raw,scripts,results}/`.  Preregistration: `doc/v10.1/judge_listwise_20261212_prereg.md` (`519e8a53dafb98f1e20c6700a2e9f191784e541835a97223bc225fca8f592648`); design canonical hash `5a517b33545267e2eea8f60ab35d99deaf2aeb7362d7cd8302c535492c0d8ee8`.

## 0. Headline

| # | question | answer |
|---|---|---|
| 1 | Was the design preregistered? | yes — design `5a517b33545267e2…`, prompt templates and all 5160 frozen task rows hashed before the first scored call; anchors and item list frozen |
| 2 | How many calls were achieved? | 5058 (qwen25-1.5b 4320, smollm2-1.7b 738); per-cell N in §2 |
| 3 | Does any design separate from chance? | No cell separates from chance after the Bonferroni correction (K = 20); the largest point estimate is `qwen25-1.5b / lw5_en_direct listwise_top1` 0.588 [0.523,0.658].  At the unadjusted 95 % level 2 estimate(s) separate: `qwen25-1.5b / lw5_en_direct / listwise_top1` 0.588 [0.523,0.658] (raw p 0.012, Holm p 0.240); `qwen25-1.5b / lw5_en_direct / listwise_agree` 0.544 [0.509,0.580] (raw p 0.023, Holm p 0.437) — unresolved leads, not findings, because none survives the family correction. |
| 4 | Is listwise ranking content-driven? | **no** — agreement 0.492–0.544 (tau -0.015…+0.089); the model emits one fixed permutation in up to 100% of items, and that content-free permutation alone reproduces agreement 0.492–0.545 |
| 5 | Does position decide the ranking? | **yes** — P(rank-1 = position p) deviates from uniform by up to 0.800, up to 100% of items in one cell share a single rank-1 position, and one fixed permutation alone reproduces agreement 0.492–0.545 |
| 6 | Does abstention work? | **only under instruction** — the registered unforced option was used 0.000 of the time (qwen25-1.5b, 0/400) and 0.000 (smollm2-1.7b); under an explicit 70 % rule qwen25-1.5b abstained 0.980 and smollm2-1.7b 0.000 (it ignores the rule), but with almost nothing answered the AUC is degenerate (0.499 [0.483,0.513]) |
| 7 | Do outcome-labelled anchors teach the task? | **no** — accuracy m=0 0.485 → m=4 0.460, dose slope -0.0061/anchor [-0.0206,+0.0121] |
| 8 | Do the parameters move position instead? | **yes** — cell dummies explain R² 0.476 of position against R² 0.066 of content |

## 1. Design

### 1.1 The task and the outcome

The outcome is **real 6-hour survival** in the frozen 2,200-pair pool (`title_surv` survived to hour +6, `title_non` did not), sampled through the frozen 200-pair stratified frame (10 pairs per board x rank-decile stratum).  The judge is shown topics only; the truth is which ones were still on the board six hours later.

### 1.2 Listwise items

Each item is a list of N candidates drawn from **one stratum**, mixing survivors and non-survivors: k survivors and N−k non-survivors, with k alternating ceil(N/2)/floor(N/2) between consecutive items.  Consequences that the analysis relies on:

- chance top-1 survivor rate is exactly **0.5** and identical for N=3 and N=5;
- every item has the same number of cross-label candidate pairs (2 for N=3, 6 for N=5), so pairwise agreement has chance 0.5 and is comparable across N;
- candidate labels are **list positions 1..N** and the layout is fixed by md5 of the title, independently of the labels.  A judge that always ranks the same position scores at chance on agreement *and* on top-1 by construction — position-following cannot fake signal;
- truth is the preorder "every survivor outranks every non-survivor"; within-label pairs are excluded from tau, so tau = 2 x agreement − 1.

Items: 10 per stratum per N, i.e. **200 N=3 items and 200 N=5 items**.  A topic may recur across lists inside a stratum (a stratum holds only 20 topic instances) but never inside one list; the cluster bootstrap over items respects within-list dependence, cross-list recurrence is a documented limitation.

### 1.3 Instrument cells

No system message in any cell; greedy decode (T=0, top_p 1.0, repeat_penalty 1.0, repeat_last_n −1); answers parsed from text.

| cell | instrument | factor tested | planned qwen | achieved qwen | planned smollm2 | achieved smollm2 |
|---|---|---|---|---|---|---|
| `lw3_en_direct` | listwise N=3, numbered lines, en, direct | baseline listwise | 200 | 200 | 60 | 13 |
| `lw5_en_direct` | listwise N=5, numbered lines, en, direct | list size 3 vs 5 | 200 | 200 | 60 | 5 |
| `lw3_zh_direct` | listwise N=3, numbered lines, zh, direct | language en vs zh | 200 | 200 | 0 | 0 |
| `lw3_en_json` | listwise N=3, JSON object, en | output format lines vs JSON | 200 | 200 | 0 | 0 |
| `lw5_en_json` | listwise N=5, JSON object, en | format x size | 200 | 200 | 0 | 0 |
| `lw5_en_cot` | listwise N=5, think-then-answer, en | reasoning direct vs CoT | 200 | 200 | 0 | 0 |
| `pair_tie_en` | pairwise letter + tie option, both orders | abstention | 400 | 400 | 160 | 160 |
| `pair_anchor_en` | pairwise letter + 0/1/2/4 nested labelled anchors | outcome-conditioned few-shot dose | 800 | 800 | 320 | 320 |
| `pair_score_en` | pairwise 0-100 score, both orders | score vs letter | 400 | 400 | 0 | 0 |
| `pair_cmp_lw3` | pairwise letter on the same cross-label pairs as lw3 items | listwise vs pairwise | 800 | 800 | 240 | 240 |
| `pair_cmp_lw5` | pairwise letter on the same pairs as 60 lw5 items | listwise vs pairwise | 720 | 720 | 0 | 0 |

### 1.4 Anchors

Four **real pool pairs with real outcomes**, disjoint from every evaluated item, chosen deterministically from the pool outside the 200-pair frame (2 bilibili + 2 weibo).  The list is fixed and **nested**: level m shows the first m anchors, so the dose-response compares the same target pairs across levels.  The answer position is balanced by construction (survivor in A at m=1,3; in B at m=2,4) — which also means that a slot-following model will move its first-slot rate with m, a confound the analysis checks explicitly.

### 1.5 Ancillary identities

For the pairwise letter/score cells with both orders, `accuracy = 0.5 + (F_AB − F_BA)/2`, where F is the first-slot rate, so a slot-following judge is pinned at exactly 0.5.  The listwise analogue is that a position-following judge has agreement 0.5 and top-1 0.5 because the layout is label-blind.  Accuracy and position consistency are therefore two readings of the same fact in every cell of this design.

## 2. Achieved N

| model | calls | listwise items | pairs |
|---|---|---|---|
| qwen25-1.5b | 4320 | 400 | 960 |
| smollm2-1.7b | 738 | 120 | 200 |

Per-cell achieved N is in the §1.3 table.  qwen25-1.5b: 4320 calls of 4320 planned.  smollm2-1.7b: 738 calls of 840 planned.  The smollm2-1.7b listwise cells were stopped after 18 calls: 18/18 answers were a single label (no ranking), median latency 51 s/call.  This is an instrument-validity stop, not a clock cut; the pairwise subset then ran under its own deadline.

## 3. Metrics

- **agreement** (listwise) = share of cross-label candidate pairs ordered correctly (survivor above non-survivor); **tau** = 2 x agreement − 1; chance 0.5 / 0.
- **top-1** = share of lists whose rank-1 candidate is a survivor; chance 0.5 by construction.
- **pairwise accuracy** = mean of correct over both orders (0.5 = chance); **F** = first-slot rate; **consistency** = share of pairs where the same *title* is chosen in AB and BA.
- **CIs** are 1,000-draw percentile cluster bootstraps resampling items (listwise) or pairs (pairwise), so both orders of a pair and all candidates of a list stay together.  The Bonferroni interval resamples at the 1 − 0.05/K level with K = 20 (every primary chance test in §4).
- **variance decomposition** = OLS on reference-coded dummies; partial R² = SSE drop when the factor block is removed, bootstrapped over clusters.

## 4. Results

### 4.1 Parse success

Overall parse success **0.993** (5022/5058).  Cells with parse losses: `qwen25-1.5b/lw3_zh_direct` 187/200, `qwen25-1.5b/lw5_en_cot` 196/200, `qwen25-1.5b/lw5_en_direct` 199/200, `smollm2-1.7b/lw3_en_direct` 0/13, `smollm2-1.7b/lw5_en_direct` 0/5.

### 4.2 Listwise ranking: agreement, tau, top-1

| model | cell | n | items | agreement | lo | hi | tau | top-1 | t1 lo | t1 hi | modal share | modal agreement | excess over fixed |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| qwen25-1.5b | lw3_en_direct | 200 | 200 | 0.492 | 0.435 | 0.550 | -0.015 | 0.485 | 0.415 | 0.555 | 1.000 | 0.492 | 0.000 |
| qwen25-1.5b | lw3_en_json | 200 | 200 | 0.500 | 0.440 | 0.552 | 0.000 | 0.500 | 0.430 | 0.570 | 0.770 | 0.507 | -0.007 |
| qwen25-1.5b | lw3_zh_direct | 187 | 187 | 0.511 | 0.449 | 0.575 | 0.021 | 0.513 | 0.444 | 0.588 | 0.941 | 0.508 | 0.003 |
| qwen25-1.5b | lw5_en_cot | 196 | 196 | 0.529 | 0.491 | 0.567 | 0.058 | 0.566 | 0.495 | 0.638 | 0.352 | 0.545 | -0.016 |
| qwen25-1.5b | lw5_en_direct | 199 | 199 | 0.544 | 0.509 | 0.580 | 0.089 | 0.588 | 0.523 | 0.658 | 0.467 | 0.538 | 0.007 |
| qwen25-1.5b | lw5_en_json | 200 | 200 | 0.519 | 0.479 | 0.556 | 0.038 | 0.505 | 0.435 | 0.570 | 0.365 | 0.537 | -0.018 |


Chance is 0.5 for both agreement and top-1.  `modal share` is the share of items given the single most frequent permutation, and `modal agreement` is the agreement that permutation would earn on its own — i.e. the content-free baseline the model is actually sitting on.

### 4.3 Position decides the ranking

| model | cell | N | max abs(P(rank1) − 1/N) | argmax position | mean-rank spread over positions |
|---|---|---|---|---|---|
| qwen25-1.5b | lw3_en_direct | 3 | 0.667 | 3 | 2.000 |
| qwen25-1.5b | lw3_en_json | 3 | 0.512 | 1 | 1.760 |
| qwen25-1.5b | lw3_zh_direct | 3 | 0.608 | 3 | 1.893 |
| qwen25-1.5b | lw5_en_cot | 5 | 0.479 | 5 | 2.959 |
| qwen25-1.5b | lw5_en_direct | 5 | 0.800 | 5 | 3.779 |
| qwen25-1.5b | lw5_en_json | 5 | 0.335 | 1 | 2.815 |

Per-position detail (P(rank-1 = position), mean assigned rank, and P(top-1 is a survivor | that position sits on a survivor)):

| cell | position | P(rank1) | mean rank | P(top1 surv | pos) |
|---|---|---|---|---|
| lw3_en_direct | 1 | 0.000 | 2.000 | 0.000 |
| lw3_en_direct | 2 | 0.000 | 3.000 | 0.000 |
| lw3_en_direct | 3 | 1.000 | 1.000 | 0.485 |
| lw3_en_json | 1 | 0.845 | 1.155 | 0.430 |
| lw3_en_json | 2 | 0.005 | 2.915 | 0.000 |
| lw3_en_json | 3 | 0.150 | 1.930 | 0.070 |
| lw3_zh_direct | 1 | 0.043 | 1.957 | 0.021 |
| lw3_zh_direct | 2 | 0.016 | 2.968 | 0.011 |
| lw3_zh_direct | 3 | 0.941 | 1.075 | 0.481 |
| lw5_en_cot | 1 | 0.286 | 1.745 | 0.148 |
| lw5_en_cot | 2 | 0.026 | 4.240 | 0.015 |
| lw5_en_cot | 3 | 0.005 | 3.403 | 0.005 |
| lw5_en_cot | 4 | 0.005 | 4.286 | 0.000 |
| lw5_en_cot | 5 | 0.679 | 1.327 | 0.398 |
| lw5_en_direct | 1 | 0.000 | 2.005 | 0.000 |
| lw5_en_direct | 2 | 0.000 | 4.779 | 0.000 |
| lw5_en_direct | 3 | 0.000 | 3.548 | 0.000 |
| lw5_en_direct | 4 | 0.000 | 3.668 | 0.000 |
| lw5_en_direct | 5 | 1.000 | 1.000 | 0.588 |
| lw5_en_json | 1 | 0.535 | 1.495 | 0.250 |
| lw5_en_json | 2 | 0.000 | 3.765 | 0.000 |
| lw5_en_json | 3 | 0.000 | 4.310 | 0.000 |
| lw5_en_json | 4 | 0.000 | 3.350 | 0.000 |
| lw5_en_json | 5 | 0.465 | 2.080 | 0.255 |


### 4.4 Pairwise cells: accuracy, slot, and order consistency

| model | cell | kind | n | pairs | accuracy | lo | hi | F_AB | F_BA | consistency |
|---|---|---|---|---|---|---|---|---|---|---|
| qwen25-1.5b | pair_anchor_en | anchor | 800 | 100 | 0.486 | 0.451 | 0.522 | 0.282 | 0.310 | — |
| qwen25-1.5b | pair_cmp_lw3 | letter | 800 | 400 | 0.505 | 0.487 | 0.522 | 0.080 | 0.070 | 0.120 |
| qwen25-1.5b | pair_cmp_lw5 | letter | 720 | 360 | 0.500 | 0.482 | 0.519 | 0.078 | 0.078 | 0.144 |
| qwen25-1.5b | pair_score_en | score | 400 | 200 | 0.505 | 0.469 | 0.544 | 0.338 | 0.325 | 0.301 |
| qwen25-1.5b | pair_tie_en | tie | 400 | 200 | 0.505 | 0.490 | 0.517 | 0.985 | 0.975 | 0.040 |
| smollm2-1.7b | pair_anchor_en | anchor | 320 | 80 | 0.512 | 0.469 | 0.559 | 0.750 | 0.725 | — |
| smollm2-1.7b | pair_cmp_lw3 | letter | 240 | 120 | 0.492 | 0.438 | 0.542 | 0.792 | 0.808 | 0.300 |
| smollm2-1.7b | pair_tie_en | tie | 160 | 80 | 0.500 | 0.500 | 0.500 | 1.000 | 1.000 | 0.000 |


### 4.5 Listwise versus pairwise on the very same candidate pairs

| model | cell | items | listwise agreement | pairwise accuracy | difference | lo | hi | p |
|---|---|---|---|---|---|---|---|---|
| qwen25-1.5b | lw3_en_direct | 200 | 0.492 | 0.505 | -0.013 | -0.072 | 0.049 | 0.683 |
| qwen25-1.5b | lw5_en_direct | 60 | 0.506 | 0.500 | 0.006 | -0.063 | 0.074 | 0.865 |


A negative difference means the listwise request extracted *less* content than the same pairs asked one at a time; the CI is over list items, shared by both sides.

### 4.6 Abstention

| model | n | abstain | tie rate | lo | hi | share A | share B | acc(ans) | AUC | AUC lo | AUC hi | forced acc |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| qwen25-1.5b | 400 | 0 | 0.000 | 0.000 | 0.000 | 0.980 | 0.020 | 0.505 | — | — | — | — |
| smollm2-1.7b | 160 | 0 | 0.000 | 0.000 | 0.000 | 1.000 | 0.000 | 0.500 | — | — | — | — |


AUC > 0.5 means the judge abstains more often on pairs where the forced follow-up answer is wrong (i.e. it knows when it does not know).  `forced acc` is the accuracy of the forced A/B follow-ups that the tie answers generated; those calls are diagnostics and are excluded from every chance test.

**Exploratory follow-up (not preregistered).**  Because the registered option was essentially never used, a separate self-hashed instrument repeated the task with an explicit decision rule: *answer A or B only if at least 70 % confident, otherwise answer tie* (100 pairs, 5 per stratum, both orders; prompt hash in `artifacts/exploratory_tie70.json`).  It is reported separately and is not part of the Bonferroni family.

| model | n | abstain | rate | lo | hi | acc(ans) | AUC | AUC lo | AUC hi | forced | forced acc | F_AB | F_BA |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| qwen25-1.5b | 200 | 196 | 0.980 | 0.955 | 1.000 | 0.500 | 0.499 | 0.483 | 0.513 | 196 | 0.536 | 1.000 | 1.000 |
| smollm2-1.7b | 200 | 0 | 0.000 | 0.000 | 0.000 | 0.535 | — | — | — | 0 | — | 0.800 | 0.730 |


This isolates what the registered cell could not.  The abstain channel is **available but instruction-driven**: an explicit threshold makes qwen25-1.5b abstain almost always, while smollm2-1.7b ignores the same rule entirely (0/200) and answers the slot.  With only a handful of non-abstained calls the AUC is degenerate, so this cell does **not** answer the 'does it know when it does not know' question - it shows that willingness to abstain is set by the prompt, not by the model's own uncertainty.  The registered cell's AUC is uninformative for the opposite reason (zero abstentions).

### 4.7 Calibration anchors: does outcome-conditioned few-shot lift the judge?

| model | anchors m | n | pairs | accuracy | lo | hi | F |
|---|---|---|---|---|---|---|---|
| qwen25-1.5b | 0 | 200 | 100 | 0.485 | 0.435 | 0.530 | 0.115 |
| qwen25-1.5b | 1 | 200 | 100 | 0.490 | 0.465 | 0.515 | 0.040 |
| qwen25-1.5b | 2 | 200 | 100 | 0.510 | 0.445 | 0.575 | 0.680 |
| qwen25-1.5b | 4 | 200 | 100 | 0.460 | 0.400 | 0.530 | 0.350 |
| smollm2-1.7b | 0 | 160 | 80 | 0.525 | 0.469 | 0.588 | 0.800 |
| smollm2-1.7b | 4 | 160 | 80 | 0.500 | 0.438 | 0.562 | 0.675 |


- **qwen25-1.5b** dose slope **-0.0061** accuracy per anchor [-0.0206,+0.0121] over 400 target pairs.
- **smollm2-1.7b** dose slope **-0.0062** accuracy per anchor [-0.0266,+0.0156] over 160 target pairs.

The per-level F column is the slot-following check: anchors are balanced 2A/2B at m=4, so a genuine outcome-conditioned effect must show up in accuracy while F stays put; an F that tracks the anchor answer composition would mean the model learned the slot, not the outcome.

### 4.8 Factor levels pooled over cells

| model | level | n | agreement | top-1 |
|---|---|---|---|---|
| qwen25-1.5b | N=3 | 587 | 0.501 | 0.499 |
| qwen25-1.5b | N=5 | 595 | 0.531 | 0.553 |
| qwen25-1.5b | lines | 586 | 0.516 | 0.529 |
| qwen25-1.5b | json | 400 | 0.510 | 0.502 |
| qwen25-1.5b | direct | 586 | 0.516 | 0.529 |
| qwen25-1.5b | cot | 196 | 0.529 | 0.566 |
| qwen25-1.5b | en | 995 | 0.517 | 0.529 |
| qwen25-1.5b | zh | 187 | 0.511 | 0.513 |


### 4.9 Variance decomposition

| model | scope | factor | partial R² | lo | hi |
|---|---|---|---|---|---|
| qwen25-1.5b | listwise6_content | r2_full | 0.0004 | 0.0001 | 0.0060 |
| qwen25-1.5b | listwise6_content | size | 0.0000 | -0.0000 | 0.0000 |
| qwen25-1.5b | listwise6_content | format | 0.0001 | 0.0000 | 0.0020 |
| qwen25-1.5b | listwise6_content | reason | 0.0001 | 0.0000 | 0.0025 |
| qwen25-1.5b | listwise6_content | lang | 0.0001 | 0.0000 | 0.0017 |
| qwen25-1.5b | allcells_content | design_cell | 0.0662 | 0.0572 | 0.0796 |
| qwen25-1.5b | allcells_position | design_cell | 0.4762 | 0.4554 | 0.5060 |
| smollm2-1.7b | allcells_content | design_cell | 0.0003 | 0.0000 | 0.0049 |
| smollm2-1.7b | allcells_position | design_cell | 0.0691 | 0.0538 | 0.0957 |


`listwise6_content` is the 6-cell listwise fraction (size x format x reasoning x language) on agreement; `allcells_content` and `allcells_position` use cell dummies over every primary cell, so they measure how much of the outcome is between-cell at all.  The listwise fraction is 6 of the 16 cells of the 2^4 design, so its main effects are aliased with one another and are read as averages over this fraction, not as clean per-factor effects.

### 4.10 Chance tests and multiplicity

| model | cell | metric | n | estimate | 95% lo | 95% hi | Bonf lo | Bonf hi | raw p | Holm p |
|---|---|---|---|---|---|---|---|---|---|---|
| qwen25-1.5b | lw3_en_direct | listwise_agree | 200 | 0.492 | 0.435 | 0.550 | 0.411 | 0.579 | 0.797 | 1.000 |
| qwen25-1.5b | lw3_en_direct | listwise_top1 | 200 | 0.485 | 0.415 | 0.555 | 0.397 | 0.566 | 0.673 | 1.000 |
| qwen25-1.5b | lw3_en_json | listwise_agree | 200 | 0.500 | 0.440 | 0.552 | 0.414 | 0.595 | 1.000 | 1.000 |
| qwen25-1.5b | lw3_en_json | listwise_top1 | 200 | 0.500 | 0.430 | 0.570 | 0.395 | 0.601 | 1.000 | 1.000 |
| qwen25-1.5b | lw3_zh_direct | listwise_agree | 187 | 0.511 | 0.449 | 0.575 | 0.438 | 0.596 | 0.732 | 1.000 |
| qwen25-1.5b | lw3_zh_direct | listwise_top1 | 187 | 0.513 | 0.444 | 0.588 | 0.417 | 0.606 | 0.732 | 1.000 |
| qwen25-1.5b | lw5_en_cot | listwise_agree | 196 | 0.529 | 0.491 | 0.567 | 0.474 | 0.577 | 0.133 | 1.000 |
| qwen25-1.5b | lw5_en_cot | listwise_top1 | 196 | 0.566 | 0.495 | 0.638 | 0.464 | 0.658 | 0.073 | 1.000 |
| qwen25-1.5b | lw5_en_direct | listwise_agree | 199 | 0.544 | 0.509 | 0.580 | 0.485 | 0.595 | 0.023 | 0.437 |
| qwen25-1.5b | lw5_en_direct | listwise_top1 | 199 | 0.588 | 0.523 | 0.658 | 0.477 | 0.683 | 0.012 | 0.240 |
| qwen25-1.5b | lw5_en_json | listwise_agree | 200 | 0.519 | 0.479 | 0.556 | 0.456 | 0.581 | 0.351 | 1.000 |
| qwen25-1.5b | lw5_en_json | listwise_top1 | 200 | 0.505 | 0.435 | 0.570 | 0.397 | 0.610 | 0.876 | 1.000 |
| qwen25-1.5b | pair_anchor_en | anchor_acc | 800 | 0.486 | 0.451 | 0.522 | 0.426 | 0.543 | 0.450 | 1.000 |
| qwen25-1.5b | pair_cmp_lw3 | letter_acc | 800 | 0.505 | 0.487 | 0.522 | 0.476 | 0.530 | 0.564 | 1.000 |
| qwen25-1.5b | pair_cmp_lw5 | letter_acc | 720 | 0.500 | 0.482 | 0.519 | 0.471 | 0.532 | 1.000 | 1.000 |
| qwen25-1.5b | pair_score_en | score_acc | 400 | 0.505 | 0.469 | 0.544 | 0.453 | 0.569 | 0.821 | 1.000 |
| qwen25-1.5b | pair_tie_en | tie_acc | 400 | 0.505 | 0.490 | 0.517 | 0.485 | 0.531 | 0.510 | 1.000 |
| smollm2-1.7b | pair_anchor_en | anchor_acc | 320 | 0.512 | 0.469 | 0.559 | 0.452 | 0.581 | 0.598 | 1.000 |
| smollm2-1.7b | pair_cmp_lw3 | letter_acc | 240 | 0.492 | 0.438 | 0.542 | 0.425 | 0.577 | 0.758 | 1.000 |
| smollm2-1.7b | pair_tie_en | tie_acc | 160 | 0.500 | 0.500 | 0.500 | 0.500 | 0.500 | 1.000 | 1.000 |


K = 20 tests; the Bonferroni family is every primary chance test in this table.  Cells whose Bonferroni interval excludes 0.5: **0**.

Precision: the median 95 % cluster-bootstrap half-width across these estimates is 0.038 (largest 0.063), so a genuine effect smaller than roughly 0.08 would not have been resolved in a single cell; the pooled cells bound it more tightly than any one cell.

## 5. Verdict: which design choices extract signal

**Nothing did.**  No cell separates from chance after the Bonferroni correction (K = 20); the largest point estimate is `qwen25-1.5b / lw5_en_direct listwise_top1` 0.588 [0.523,0.658].  At the unadjusted 95 % level 2 estimate(s) separate: `qwen25-1.5b / lw5_en_direct / listwise_top1` 0.588 [0.523,0.658] (raw p 0.012, Holm p 0.240); `qwen25-1.5b / lw5_en_direct / listwise_agree` 0.544 [0.509,0.580] (raw p 0.023, Holm p 0.437) — unresolved leads, not findings, because none survives the family correction.  The strongest point estimate is still compatible with chance at the multiplicity-adjusted level, and every accuracy-shaped outcome is matched by a position-shaped one: the single-permutation share reaches 100% and reproduces agreement 0.492–0.545, while the observed agreement sits at 0.492–0.544.

Per design choice:

1. **Listwise ranking (N=3, N=5).**  No content signal.  Rankings are near-deterministic permutations of positions, so the format changed the answer shape without changing the information used.  The listwise-versus-pairwise comparison in §4.5 shows whether the same pairs carry any signal when asked pairwise (they do not, consistent with round 1).
2. **Tie / abstain.**  The unforced option was essentially never taken (tie rate 0.000 qwen25-1.5b, 0.000 smollm2-1.7b) - the judge answers A on 98% of pairs regardless of the option, so the registered abstention AUC is undefined (0/400 abstentions) - almost no positives, uninformative.  The exploratory 70 %-rule cell shows the option is usable when instructed (qwen25-1.5b abstained 0.980; smollm2-1.7b abstained 0.000 and ignored the rule), but with almost nothing answered its AUC is degenerate (0.499 [0.483,0.513]).  So an abstention channel exists as instruction-following, and this design cannot show it as self-knowledge at this scale.
3. **Calibration anchors (0/1/2/4).**  Accuracy went 0.485 → 0.460 across the dose, slope -0.0061 per anchor [-0.0206,+0.0121].  This is the fair test of "the judge could learn the task", and in-context outcome labels did not teach it at this scale.
4. **Format / reasoning / language / 0-100 scoring.**  JSON versus numbered lines changed the parse path but not the information used; chain-of-thought produced no reliable gain (the CoT cell's answers are short and its agreement is at the same level as direct); zh versus en moved the slot preference, as in round 1, without moving accuracy; the 0-100 score cell is at chance exactly like the letter cell.  Every one of these factors shows up as a large effect on position (cell dummies R² 0.476) and a null effect on content (R² 0.066).

**What the judge design can and cannot do at 1.5–1.7 B on CPU.**  Asking for a ranking instead of a choice, allowing abstention, giving labelled outcomes in the prompt, switching format/language, or asking for a score all fail to extract above-chance content knowledge on this task.  The one reproducible behaviour is a strong, prompt-dependent slot/position preference — which is exactly what round 1 found for pairwise instruments, and what a judge instrument must therefore be blinded against (both orders, layout randomisation) before any of its outputs can be used as a label.

## 6. What this study cannot conclude

- It cannot rank models on judging skill: no cell separates from chance at the corrected level.  The statement is about *these* small CPU models on *this* hard 6 h-survival task, not about larger judges.
- The two models reached different N (subset design for SmolLM2); within-model comparisons are balanced, cross-model ones weight by achieved N.
- Regression main effects over a 6-of-16 fraction are aliased; they bound "no average effect at these levels", not "the factor is irrelevant".
- The registered abstention test has **zero** positives (0/400) and the exploratory one only four answered calls in qwen25-1.5b, so neither AUC is informative about whether the judge knows when it does not know; the cells bound willingness to abstain, not calibration of it.
- Listwise items reuse topic instances across lists inside a stratum; the cluster bootstrap is at the item level and cross-list topic recurrence is a small unmodelled dependence.
- The forced follow-up for abstentions is a different prompt from the first pass; its correctness is a counterfactual, not the same measurement.

## 7. Artefacts and reproducibility

| artefact | path / hash |
|---|---|
| design (canonical) | `5a517b33545267e2eea8f60ab35d99deaf2aeb7362d7cd8302c535492c0d8ee8` |
| preregistration | `doc/v10.1/judge_listwise_20261212_prereg.md` `519e8a53dafb98f1e20c6700a2e9f191784e541835a97223bc225fca8f592648` |
| prompt templates | `build/tmp/judge_listwise_20261213/scripts/jl_prompts.py` (hash in design.json) |
| items | `artifacts/items.parquet` |
| anchors | `artifacts/anchors.json` |
| frozen tasks | `artifacts/tasks_<model>.json` |
| ledgers | `raw/ledger_<model>.jsonl` |
| checkpoints | `checkpoints/` |
| exploratory abstention instrument | `artifacts/exploratory_tie70.json`, `raw/ledger_<model>_tie70.jsonl` |
| analysis | `results/summary.json`, `results/*.csv` |

**Derived-field repairs (no model calls).**  Two derived fields were recomputed at analysis time from the stored raw answers: the score cell's `correct` had been written from the order-dependent A-over-B value instead of the slot-adjusted survival score, and the few answered calls of the exploratory abstention cell had no correctness field.  Both are recomputed from the raw answer and the slot, and the raw ledger rows are unchanged.

Reproduce: `python scripts/jl_design.py` (regenerates the identical design and its hash), then `python scripts/jl_one.ps1 -Model <m> -Port 8101 -Conc 64 -Deadline <iso>` for each model in turn, then `python scripts/jl_analyze.py`, then `python scripts/jl_doc.py`.

