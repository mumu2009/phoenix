# Preregistration: transmission variables round 2 - topology, payload type, decoding knobs, cross-lingual round trip, multi-receiver convergence (v10.1)

**Run id:** `transmission_vars2_20261212`. **Frozen:** 2026-12-13, before the first experimental call. **Artifact dir:** `phoenix/build/tmp/transmission_vars2_20261212/`.

**Parent documents:** `doc/v10.1/transmission_expanded_20261209.md` (8-generation instrument, value-retention estimator, temperature/composition results), `doc/v10.1/decay_family_refit_20261211.md` (right-censoring and the H>20 lower-bound rule), `doc/v10.1/corpus_diversity_20261212.md` (corpus level term), `doc/v10.1/corpus_window8_20261212.md` (the 8-hop window and the level-vs-slope lesson).

## 0. Why this run, and what it is not

Every previous transmission run varied the **carrier content** (topic category, corpus kind, register, instruction language) at a fixed relay topology and fixed decoding. This run holds the eight-generation relay fixed and varies five things that were never varied:

1. **chain topology** - line vs star (3 parallel receivers) vs branching tree vs convergent (3 relays merged into 1);
2. **payload type** - numeric/date-dense, named entities, tabular/JSON, procedural steps, narrative;
3. **decoding knobs in the relay** - `top_p` 0.9/1.0 (base 0.95), `repeat_penalty` 1.15 (base 1.0), output cap 40/80/120 (base 59), explicit "copy exactly" and strict-paraphrase instructions (base = paraphrase with value retention);
4. **cross-lingual round trip** - zh -> en -> zh inside one chain vs zh-only vs en-only;
5. **multi-receiver convergence** - 3 independent transmissions per hop merged by an LLM judge vs a single chain, with majority-vote and oracle best-of-3 decompositions that cost no calls.

It is **not** a scale-up of sample size per cell. The brief was explicit: widen the *variable ranges*, not n per cell. Cells are deliberately small (8 payloads per cell); the inferential target is the sign and CI-separability of factor contrasts, not precise cell half-lives.

## 1. Constraints honoured (declared before running)

* CPU only (`-ngl 0`); one llama.cpp server owned by this run, resident one model at a time; private ports **8160** (Qwen2.5-1.5B-Instruct Q4_K_M) and **8161** (SmolLM2-1.7B-Instruct Q4_K_M).
* The production gateway (3384) and the production llama-server (15268, `:8082`) are **never touched, never restarted, never signalled**. Other sessions' servers (`:8100`, `:8101`, `:8199`) are left alone; their CPU use is a declared throughput confound, logged in `results/deviations.md`.
* No `compile.bat`, no git command.
* Checkpoint every **100** completed calls (`checkpoints/`, sha256 chain in `checkpoints/sha256.txt`).
* Wall clock <= 6 h from 2026-12-13T09:11+08:00 (hard stop 15:11); the run stops submitting new calls at **14:05** (Qwen lane) / **14:20** (SmolLM2 lane) to leave time for analysis and the document.
* Total planned calls **3,824** (Qwen 3,184 + SmolLM2 640), inside the 6k-8k ceiling; the ceiling is a cap, not a target. Any tier not reached is reported as *not run*, never imputed.

## 2. Instrument inherited unchanged

From `corpus_window8_20261212` / `corpus_diversity_20261212`, byte-identical where it applies:

* zh relay prompt: `你是信息传递者。请复述并转述下面这句话，不超过60字，必须保留所有数字、名称和日期。\n只输出转述后的句子，不要解释。\n句子：{prev}`
* en relay prompt (the frozen `en_formal` string of the parent run);
* no stop sequence; `temperature = 0.7` in every cell except none (this run does not vary temperature; the knob block varies `top_p`, `repeat_penalty`, cap and instruction instead);
* one row per call appended to an append-only JSONL ledger, flushed per row, fsynced every 25 rows, resume by `call_id`;
* calibration inherited from the parent run on the same GGUF blobs (no re-calibration call spent): Qwen `max_tokens=59`, SmolLM2 `max_tokens=105`. Exceptions, declared: merge calls use 90 tokens; the cap-knob cells use 40/80/120; the translate hops use the model's calibrated cap (59/105) because a translation of a 40-60 character input fits it.

## 3. Design

### 3.1 Payload sets (frozen in `payloads.jsonl`, hash in section 8)

Every payload carries exactly **four checkable values, one of each frozen kind**:

| kind | matcher |
|---|---|
| `num` | digit string, comma/full-width-comma removed, `(?<!\d)LIT(?!\d)` |
| `date` | frozen 2026-12-05 date matcher (ISO + Chinese + slash/dot forms) |
| `entity` | whitespace-normalised exact containment (person or organisation) |
| `key` | whitespace-normalised exact containment (code, object, project name) |

The four-kind palette is **constant across payload styles** so that the per-kind loss order is identified independently of the style factor. Styles differ in framing and in the number of *distractor* values around the four targets - which is the variable of interest ("which value types are lost first, and does the surrounding value density matter?").

`payloads.jsonl` contains 56 payloads:

| set | styles | payloads | used by |
|---|---|---|---|
| `pt` | numeric, entities, tabular, procedural, narrative | 5 x 8 = 40 | payload-type block; SmolLM2 payload subset |
| `mix` | mixed notice (2 per style, fixed 8) | 8 | topology block, convergence block, decoding-knob block |
| `xl` | cross-lingual, zh + en renderings of the same 4 values | 8 | cross-lingual block |

Cross-lingual values are **script-neutral by construction**: digits, a Latin-script person name, and a Latin-script code. This makes the same literals checkable before and after a language switch, so a value lost in transit is a real information loss rather than a transliteration-scorer artefact. Declared limitation: a model that transliterates "Marco Ruiz" into Chinese characters scores the entity as lost; that is a measured property of cross-lingual transmission, not a matcher bug, and it applies symmetrically to all three xl arms.

### 3.2 Topology definitions (the call arithmetic that makes them comparable)

| topology | per hop | hops | calls / payload / replicate | what the trajectory means |
|---|---|---:|---:|---|
| `line` | 1 parent -> 1 child | 8 | 8 | the frozen single chain |
| `star` | 1 parent -> 3 children; the lineage continues through the child that **kept the most values** (ties -> branch a) | 8 | 24 | parallel receivers + deterministic best-of-3 selection; both the selected lineage and the 3-child population are scored |
| `tree` | full binary fan-out, each receiver spawns 2 | **4** | 15 (1+2+4+8) | population spread, depth-capped because depth 8 is 255 nodes/payload; only the common-hop-4 contrast is read |
| `convergent` | 3 independent children from the parent + 1 LLM merge; the merged text is the next hop's parent | 8 | 32 (24+8) | ensemble/merge topology |

The tree depth cap is a **declared structural limitation**: a topology effect on the 8-hop half-life can only be estimated for `line`, `star` and `convergent`; the tree enters the topology contrast at hop 4, where all four arms have data. The star's continuation rule is deterministic and scoring-based, so the selected lineage is a *selection* process, not an unbiased single chain; this is stated in every table that reports `star_lin`.

### 3.3 Cells, replicates, and planned calls

| tier | block | cells | payloads | reps | hops | planned calls |
|---|---|---|---:|---:|---:|---:|
| `pt` | payload type (Qwen) | 5 styles | 8 | 3 | 8 | 960 |
| `topo` | topology + convergence (Qwen) | 4 arms (+4 derived) | 8 | 2 | 8 (tree 4) | 1,264 |
| `xl` | cross-lingual (Qwen) | 3 arms | 8 | 2 | 8 | 384 |
| `knob` | decoding knobs (Qwen) | 9 (base + 8) | 8 | 1 | 8 | 576 |
| `s_pt` | payload type (SmolLM2) | 5 styles | 8 | 1 | 8 | 320 |
| `s_topo` | line vs star (SmolLM2) | 2 arms | 8 | 1 | 8 | 256 |
| `s_knob` | copy-exact (SmolLM2) | 1 cell | 8 | 1 | 8 | 64 |
| **total** | | | | | | **3,824** |

Knob cells: `base` (top_p 0.95, rep_pen 1.0, cap 59, paraphrase-with-retention), `topp90`, `topp100`, `rp115`, `cap40`, `cap80`, `cap120`, `copy_exact` (逐字复制), `para_strict` (completely different wording, no copied phrase, values kept).

Cross-lingual arms and per-hop schedule:

| arm | hop 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 |
|---|---|---|---|---|---|---|---|---|
| `zh8` | zh relay | zh | zh | zh | zh | zh | zh | zh |
| `en8` | en relay | en | en | en | en | en | en | en |
| `rt` | zh relay | zh | **translate zh->en** | en relay | en | **translate en->zh** | zh relay | zh |

Priority ladder (a level starts only when the earlier levels are complete; within a tier tasks are **generation-major** so a clock cut leaves every cell at the same hop): `pt` -> `topo` -> `xl` -> `knob` -> `s_pt` -> `s_topo` -> `s_knob`.

## 4. Hypotheses (directional, declared before data)

* **H1 topology.** The convergent (merge) topology has the **longest** retention half-life of the 8-hop arms, because the merge step recovers values lost by any one relay; `line` and `star` do not separate (star's selected lineage is one of three samples of the same parent, and selection at 3-way is weak). Tree vs line at hop 4: no directional claim (population vs lineage mean, different estimand). H1 is falsified if the conv-vs-line ΔH CI includes 0.
* **H2 payload type.** Numeric/date-dense framing has the **longest** half-life and narrative the shortest, because narrative paraphrase has the most degrees of freedom; tabular/JSON sits in between. Within payloads, the per-kind loss order is predicted `num` (most robust) > `date` > `key` > `entity` (names are the most substitutable). This ordering is the four-kind analogue of the parent run's rank > heat > date > topic.
* **H3 decoding knobs.** `copy_exact` has the longest half-life of the knob cells (near-copyist regime); `cap40` the shortest (truncation destroys trailing values); `topp90`, `topp100`, `rp115`, `cap80`, `cap120` are expected to be **inert** (CI includes 0) at this sample size. A significant `rp115` or `top_p` effect would be a surprise worth reporting.
* **H4 cross-lingual.** The round trip **degrades**, it does not recover: translation is information-destroying, so `R6` (after back-translation) is close to `R5` (before it), not to `R2`; net round-trip loss exceeds the same-hop loss of `zh8` (excess loss > 0). `en8` is not predicted to differ strongly from `zh8` (the payload values are script-neutral, so the English leg is not intrinsically lossier); any en8-vs-zh8 gap measures language, not translation.
* **H5 convergence.** LLM merge beats the single chain at hop 8 (positive ΔR8) and beats the **majority-vote** and **3-relay-mean** references; the oracle best-of-3 is the upper bound and is not expected to be attained. "Ensemble gain" is the merge-minus-single-chain difference, reported per call spent (merge costs 4 calls/hop vs 1).
* **H6 decay-law membership.** For each factor, the level-vs-slope comparison decides membership: a factor whose LOO-best model is `M_level` enters the decay law as a **level** term (bounded intercept); `M_slope` as a **slope** term; `M0` or a contrast CI that includes 0 means the factor is **inert** and stays out of the law. The prior lesson (corpus = level, instruction language = carrier-conditional slope) is the template; this run tests whether topology or decoding behaviour belongs to either class.

## 5. Analysis plan (frozen; the script is hashed)

1. **Estimator.** Retention `R_g = (sum kept + 0.5) / (4 n_g + 1)` per cell and hop, where `n_g` is the number of scored child observations at hop `g` (replicates sum inside a cell; for `star_pop` and `tree` the 3/2 children are separate observations). Half-life `H = ln2 / max(-slope(ln R_g ~ g), ln2/500)`, OLS over hops 1..G, right-censored at 500, `R^2` reported.
2. **CIs.** Payload-cluster bootstrap, 1,000 resamples, the same resample across the cells of one factor (paired contrasts). Percentile 95% intervals. A variable is **real** if its paired contrast CI excludes 0.
3. **Level vs slope.** Binomial MLE on the chain-level kept counts `k ~ Binomial(4 n, a_c exp(-lambda_c (g-1)))` with `M0` (1+1), `M_level` (C+1), `M_slope` (1+C), `M_both` (2C) parameters; compared by AIC, AICc and **payload-cluster LOO deviance** (leave one payload out, refit, predict its held-out counts). The LOO-best structure is the decision.
4. **Value-kind loss order.** Per-kind retention by hop, pooled over the 5 pt styles; hop-8 per-kind values with payload-bootstrap CIs; paired per-kind differences against the best kind; first-lost order = ascending hop-8 retention.
5. **Topology.** `line` / `star_lin` / `conv_merge` half-lives over 8 hops; `star_pop` and `tree` at the common hop 4; ΔR4 and ΔR8 against `line` with paired bootstrap CIs; mutation rate per topology = rate at which a value present in the parent is absent in a given child, plus sibling disagreement rate (from the 3- and 2-child groups).
6. **Knobs.** Per-cell R8 and H; ΔR8 and ΔH against `base`; truncation rate (`finish_reason == length`) and mean output length per cap cell.
7. **Cross-lingual.** R at hops 2, 3, 5, 6, 8 by arm; `zh2en_loss = R2 - R3`, `en2zh_change = R6 - R5` (positive = recovery), `net_roundtrip_loss = R2 - R6`; excess loss vs `zh8` at the same hops, with bootstrap CIs; R8 arm contrasts.
8. **Convergence.** Hop-wise `merge`, `relay` (3-child mean), `majority` (value present in >= 2 of 3 texts, computed from stored texts, no calls), `best` (oracle max of 3, no calls), and `line` (single chain). Hop-8 contrasts merge-vs-line, merge-vs-relay, merge-vs-majority, merge-vs-best, merge-vs-zh8-style control where applicable; gain per call.
9. **Achieved N** per cell is reported; cells with a missing generation are excluded from fits and marked, never imputed.
10. No multiplicity correction (the parent runs used the same convention); the number of contrasts is reported so the reader can apply their own.

## 6. Stopping and deviation rules

* The run stops submitting at the declared clock deadline; in-flight calls drain and are written.
* A tier that is cut is reported with its achieved hop coverage; no cell is completed by imputation.
* Any change after the hash (bug fix, host contention, tokenizer cap change, tier reordering) is logged in `results/deviations.md` with the timestamp and the affected calls, and reported in the document's Deviations section.
* A 40-call throughput probe is run before the first experimental call and logged to `probe/`; it is instrument calibration and is not analysed as a cell.

## 7. What would make this run uninformative (declared in advance)

* Median relay output collapsing to empty or to a fixed refusal on a payload type (checked in the first 100 calls; if a style refuses > 20% of the time, that is reported as a payload-type property, not silently dropped).
* Throughput below 10 calls/min sustained, which would truncate tiers; the truncated coverage is then the honest result.
* `repeat_penalty` not accepted by this llama-server build (the runner would fall back to the default and the rp115 cell would become a silent duplicate of base). A 400 error or a byte-identical distribution in the first 10 rp115 calls is checked against base before the cell is analysed; if unsupported, the cell is dropped and declared.

## 8. Frozen bundle (hashed before the first experimental call)

`prereg.sha256` contains sha256 of: `prereg.md`, `payloads.jsonl`, `scripts/vs2_payloads.py`, `scripts/vs2_run.py`, `scripts/vs2_analyze.py`, `scripts/vs2_lane.py`, `scripts/vs2_selftest.py`, plus the combined bundle hash. The analysis script was validated on a synthetic ledger with known decay parameters (`scripts/vs2_selftest.py`: recovers the half-life ordering, selects `M_slope` when only slopes differ, decomposes the round trip) before the hash.
