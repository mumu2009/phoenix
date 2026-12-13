# Transmission variables round 2: topology, payload type, decoding knobs, cross-lingual round trip and multi-receiver convergence (v10.1)

**Run id:** `transmission_vars2_20261212`. **Date:** 2026-12-13 (Asia/Shanghai). **Artifacts:** `phoenix/build/tmp/transmission_vars2_20261212/`.

**Prereg bundle:** `53b8edeb0480b11db3065010eda513e79036520890cad2b3b25a82474335272d` (`prereg.md` = `e5ba2f77c0cd…accdee`), frozen before the first scored call; six logged deviations in `results/deviations.md` (lane config, a replicate trim under co-tenant load, two pre-scoring bug fixes, one scorer extension, one server crash during the SmolLM2 lane).

**Parents:** [`transmission_expanded_20261209.md`](transmission_expanded_20261209.md) (8-generation relay, retention estimator, temperature/composition results), [`decay_family_refit_20261211.md`](decay_family_refit_20261211.md) (right-censoring), [`corpus_diversity_20261212.md`](corpus_diversity_20261212.md) (corpus level term), [`corpus_window8_20261212.md`](corpus_window8_20261212.md) (the 8-hop window and the level-vs-slope lesson).

**Constraints honoured:** CPU only (`-ngl 0`); one private llama.cpp server owned by this run, one model resident at a time; production gateway 3384 and production llama-server 15268 (`:8082`) untouched and never restarted; no `compile.bat`; no git command; checkpoint every 100 calls; wall clock inside the 6 h cap (first call 09:39, last call **12:41**, analysis and write-up well inside the 15:11 cap). Co-tenant servers (`:8100`, `:8101`, `:8199`) were left alone; their CPU use is the declared throughput confound.

## 0. Headline

| # | question | answer |
|---|---|---|
| 1 | Does chain topology change retention half-life or mutation rate? | **Not when the relay is a copyist; yes when it mutates.** On Qwen every topology sits at the retention ceiling (line R8 0.946, star lineage 0.985, convergent merge 0.946, tree hop 4 0.979) and no 8-hop contrast separates (star_pop−line +0.048 [0.003, 0.111] is the single marginal one, one of five); mutation rate 0.26% (star) / 0.45% (tree). On **SmolLM2**, which actually decays (R8 0.68 single chain), the same best-of-3 star selection is worth **+0.151 [0.030, 0.333]** at hop 8. The topology effect is mediated by the mutation rate, so topology has **no term of its own** in the decay law |
| 2 | Does payload type change retention? | **Yes, a slope effect on both models, with a model-specific ordering.** Qwen: numeric and tabular decay (ΔR8 numeric−narrative −0.094 [−0.200, −0.015]; tabular −0.078 [−0.169, −0.015]), narrative/procedural at ceiling; LOO-best `M_slope`. SmolLM2: narrative is worst (R8 0.26, H 4.6) and entities best (R8 0.80, H 35.0; ΔR8 +0.555 [0.212, 0.849]); tabular is a *level* effect (starts at 0.50 and stays). Which style is worst depends on the model's failure mode |
| 3 | Which value types are lost first? | Qwen, hop 8: **key (0.932) < entity (0.944) < date (0.969) < num (0.982)**. Paired differences against `num` touch 0 (entity −0.037 [−0.099, 0.000]; key −0.049 [−0.111, 0.000]), so the order is a consistent ranking, not four separable contrasts. Loss is concentrated in the numeric/tabular styles (entity 0.79 / key 0.85 in `numeric`); in the cross-lingual block the entity collapses to 0.03 after a round trip |
| 4 | Which decoding knobs matter? | **`repeat_penalty=1.15` only, and it hurts**: R8 0.742 vs base 0.955, ΔR8 −0.220 [−0.394, −0.061], ΔH −261 [−483, −45]. `top_p` 0.90/1.00, output caps 40/80/120, `copy_exactly` and strict paraphrase are all inert on Qwen (every CI includes 0). The caps never bind (mean output 36 characters), so the cap variable was tested but not exercised. On lossy SmolLM2, `copy_exactly` is worth +0.18 (CI [−0.24, 0.55], n = 8, suggestive only) |
| 5 | Does a zh→en→zh round trip recover or degrade? | **Degrade, with no recovery.** Round-trip R8 0.700 vs zh-only 0.854 (Δ −0.153 [−0.231, −0.077]); net round-trip loss 0.199 [0.092, 0.292]; the loss happens on the **en→zh** leg (R6−R5 −0.198 [−0.261, −0.123]), not on zh→en (0.000 [−0.039, 0.046]). English-only transmission is *more* faithful than Chinese-only (+0.124 [0.061, 0.200]) |
| 6 | Does an ensemble of 3 relays + merge recover values? | **No, not in the copyist regime.** Merge R8 0.947 vs line 0.946 (Δ +0.001 [−0.046, 0.046]); merge = majority vote = oracle best-of-3 at hop 8; at hop 1 the merge is marginally *below* the relay mean (−0.005). The ensemble costs 4× the calls per hop for no measurable gain. (Best-of-3 *selection* is a different topology and does help SmolLM2, §11.) |
| 7 | What belongs in the decay law? | **Slope terms** for payload type (model-conditional ordering) and for cross-lingual round trips. **Not** topology, `top_p`, output cap (40–120) or copy/paraphrase instruction. `repeat_penalty=1.15` is not a law term but an **instrument hazard** (it destroys values by penalising the repeated value tokens) |
| 8 | Achieved coverage | **3,192 / 3,192 planned calls**, every tier complete: Qwen 2,552, SmolLM2 640 (3,192 scored rows, 0 errors, 0 empty). One aborted-attempt row excluded, 174 rows rescored under D5 |

## 1. What was varied, and what was held fixed

Previous transmission runs varied **carrier content** at a fixed relay topology and fixed decoding. This run fixes the 8-generation relay and varies five things that had never been varied:

| family | levels | cells | question |
|---|---|---|---|
| T - chain topology | line, star (3 receivers, best-of-3 continuation), tree (binary fan-out), convergent (3 relays + LLM merge) | 4 (+4 derived) | shape of the transmission graph vs half-life and mutation rate |
| P - payload type | numeric/date-dense, named entities, tabular/JSON, procedural, narrative | 5 | which value styles survive, which value kinds go first |
| K - decoding knobs | top_p 0.90 / 1.00, repeat_penalty 1.15, caps 40 / 80 / 120, copy-exactly, strict paraphrase (base: 0.95, 1.0, 59, paraphrase-with-retention) | 9 | which sampler and instruction settings move retention |
| L - cross-lingual | zh-only, en-only, zh→en→zh round trip inside one chain | 3 | does a round trip recover values or destroy them |
| C - convergence | LLM merge of 3 relays vs single chain (+ majority vote and oracle best-of-3, computed from stored texts at zero call cost) | 2 + 3 derived | does an ensemble of relays recover values |

Held fixed: the frozen zh/en relay prompts (byte-identical to the parent run), `temperature=0.7`, no stop sequence, four checkable values per payload, the frozen kind-aware matcher family, the smoothed retention estimator, and 8 payload clusters per cell. Sample size per cell was deliberately **not** raised: the brief was to widen the variable ranges.

## 2. Design

### 2.1 Payloads and value kinds

Every payload carries exactly four checkable values, one of each frozen kind, so the per-kind loss order is identified independently of the style factor:

| kind | matcher | example |
|---|---|---|
| `num` | digit string, separators removed, digit-bounded | 37 / 845 / 412 |
| `date` | ISO, Chinese, slash, dot (frozen 2026-12-05) plus English month names (deviation D5) | 2026-05-12 / May 12, 2026 |
| `entity` | whitespace-normalised exact containment | 陈默 / Marco Ruiz |
| `key` | whitespace-normalised exact containment | KX-7 / 消毒液 / 4号炉 |

56 payloads frozen in `payloads.jsonl` (hash `0e293fe8…f606`): 40 payload-type payloads (5 styles × 8; each style embeds the four target values in a different framing and distractor density), 8 neutral notice payloads for topology/convergence/knob blocks, and 8 script-neutral cross-lingual payloads rendered in zh and en with the same Latin entity, Latin code, digits and date.

### 2.2 Topologies

| topology | per hop | hops | calls / payload / rep |
|---|---|---:|---:|
| `line` | 1 parent → 1 child | 8 | 8 |
| `star` | 1 parent → 3 children; lineage continues through the child that kept the most values (ties → branch a) | 8 | 24 |
| `tree` | full binary fan-out, each receiver spawns 2 | 4 | 15 (1+2+4+8) |
| `convergent` | 3 independent children + 1 LLM merge; merged text is the next parent | 8 | 32 (24+8) |

The tree is depth-capped at 4 hops by construction (depth 8 is 255 nodes/payload); it enters the topology contrast at the common hop 4. `star_lin` (selected lineage) and `star_pop` (all three children) are reported separately because the continuation rule is a deterministic selection step, not an unbiased chain.

### 2.3 Prompts added by this run (frozen, hashed)

* copy-exactly: `你是信息传递者。请逐字复制下面这句话，一字不改，不要增删，不要解释。\n只输出复制后的句子。\n句子：{prev}`
* strict paraphrase: `你是信息传递者。请用与原文完全不同的措辞改写下面这句话，不要照抄原句中的任何连续短语，但必须保留所有数字、名称和日期。不超过60字。只输出改写的句子。\n句子：{prev}`
* translate zh→en and en→zh (keep all numbers, names, dates; output only the translation)
* merge: `下面是同一信息的三个转述版本。请合并成一个版本：保留三个版本中出现过的所有数字、名称和日期，不得添加任何新信息，不超过60字。只输出合并后的句子。`

The base zh and en relay prompts, the matcher family, `max_tokens` calibration (Qwen 59, SmolLM2 105; merge calls 90) and the ledger schema are inherited unchanged.

### 2.4 Cells and achieved calls

| tier | block | cells | payloads | reps | hops | planned | achieved |
|---|---|---|---:|---:|---:|---:|---:|
| `pt` | payload type (Qwen) | 5 | 8 | 2 | 8 | 640 | 640 |
| `topo` | topology + convergence (Qwen) | 4 (+4 derived) | 8 | 2 line/conv, 1 star/tree | 8 (tree 4) | 952 | 952 |
| `xl` | cross-lingual (Qwen) | 3 | 8 | 2 | 8 | 384 | 384 |
| `knob` | decoding knobs (Qwen) | 9 | 8 | 1 | 8 | 576 | 576 |
| `s_pt` | payload type (SmolLM2) | 5 | 8 | 1 | 8 | 320 | 320 |
| `s_topo` | line vs star (SmolLM2) | 2 | 8 | 1 | 8 | 256 | 256 |
| `s_knob` | copy-exact (SmolLM2) | 1 | 8 | 1 | 8 | 64 | 64 |
| **total** | | | | | | **3,192** | **3,192** |

SmolLM2 is reported separately (§11): it is a full 640-call block but a different model with a different failure mode, and pooling it would confound the model with the variables.

**Achieved N per cell** (scored rows after the frozen-task filter; the one orphan from the aborted attempt is excluded): `pt` 128 per style (numeric/entities/tabular/procedural/narrative); `topo` line 128, star 192 (3 branches x 8 payloads x 8 hops), tree 120 (15 nodes), convergent 512 (384 relays + 128 merges); `xl` 128 per arm; `knob` 64 per cell (9 cells); `s_pt` 64 per style; `s_topo` line 64 / star 192; `s_knob` 64.

## 3. Instrument

Lane: `-ngl 0 -t 16 -tb 16 -c 6144 -np 12`, runner concurrency 12, one server resident. Qwen2.5-1.5B-Instruct Q4_K_M on `:8160`; SmolLM2-1.7B-Instruct Q4_K_M on `:8161`. Ledger append-only JSONL, flushed per row, fsynced every 25 rows, resume by `call_id`, checkpoint every 100 calls (`checkpoints/sha256.txt`, 25+ checkpoints).

Throughput: the prereg lane (`-t 32 -np 20`) measured 11.9 calls/min under co-tenant load; three probes selected `-t 16 -np 12` (30.4 calls/min in the probe window, 15–38 calls/min sustained). Achieved per-tier wall clock: `pt` 27.2 min, `topo` 40.7, `xl` 14.6, `knob` 20.6, `s_pt` 38.5 (SmolLM2, 11.7-call/min lane). Mean Qwen call latency 30.4 s, mean output 33 completion tokens, mean relay length 40.4 characters. **3,192 scored rows, 0 empty, 0 error, 0 refusal-like, 0 length-truncated in Qwen.** Verbatim rate (output identical to parent, hop ≥ 2): **Qwen 67.8%**, SmolLM2 68.6% - the Qwen relay is a near-copyist on this payload set at T=0.7 (SmolLM2 is not: its retention falls to 0.47 by hop 8), which is the single most important interpretive fact for every result below.

Retention per call is the frozen kind-aware matcher (0–4 values kept). Cell retention is `R_g = (sum kept + 0.5)/(4 n_g + 1)`; half-life `H = ln2 / max(-slope(ln R_g ~ g), ln2/500)` on hops 1..G, right-censored at 500, payload-cluster bootstrap CIs (1,000 resamples, same resample across cells of a factor).

## 4. Topology: shape does not matter when nothing is being lost

| cell | R1 | R4 | R8 | H [95% CI] | R² |
|---|---:|---:|---:|---|---:|
| `line` | 0.962 | 0.946 | 0.946 | 500 [169, 500] | 0.33 |
| `star_lin` (selected lineage) | 0.985 | 0.985 | 0.985 | 500 [500, 500] | — |
| `star_pop` (3 children) | 0.985 | 0.995 | 0.995 | 500 [369, 500] | 0.02 |
| `tree` (population, 4 hops) | 0.985 | 0.979 | — | 452 [62, 500] | 0.32 |
| `conv_merge` | 0.962 | 0.962 | 0.946 | 226 [74, 500] | 0.76 |
| `conv_relay` (3 children) | 0.977 | 0.966 | 0.946 | 159 [69, 500] | 0.93 |

Paired payload-cluster contrasts (positive = more values kept than `line`):

| contrast | hop | mean | 95% CI | excludes 0 |
|---|---:|---:|---|---|
| star_pop − line | 8 | +0.048 | [0.0025, 0.111] | marginal |
| star_lin − line | 8 | +0.038 | [−0.008, 0.101] | no |
| conv_merge − line | 8 | −0.000 | [−0.046, 0.046] | no |
| conv_merge − line | 4 | +0.015 | [0.000, 0.046] | marginal |
| tree − line | 4 | +0.032 | [−0.002, 0.068] | no |
| ΔH star_lin − line | — | +78 | [0, 331] | no |
| ΔH conv_merge − line | — | −140 | [−426, 325] | no |
| ΔH tree − line | — | −69 | [−431, 327] | no |

**Mutation rate** (conditional on the parent having the value): star 64 sibling groups, 768 child-values, **0.26%** lost; tree 56 groups, 442 child-values, **0.45%** lost; sibling disagreement 0.8% / 0.9%. Three parallel receivers of the same parent almost always all keep all four values.

**Reading.** Every topology sits at or near 4/4 values for all eight hops, so the topology factor has no room to act. Two cautions on the only positive numbers: `star_pop` is measured from the **selected** parent (the best-kept child of the previous hop), so its marginal +0.048 is a selection artefact, not a property of a star graph - `star_lin`, the actual lineage, is only +0.038 [−0.008, 0.101]. The convergent merge (no selection) is indistinguishable from the line (−0.000 [−0.046, 0.046]) and is mildly *harmful* at the first hop (−0.005 vs the relay mean: the merge can drop a value that one of its three inputs kept). The family-level LOO best structure is `M_both` (617.4) against `M_slope` 619.4, `M0` 640.5 - a 2-unit difference on 952 calls, i.e. no structural evidence for a topology slope term. **No topology term in the decay law.**

**But the topology null is regime-conditional.** On SmolLM2 (§11), where the same eight-hop relay does decay (single chain R8 0.68), the identical star construction with best-of-3 selection raises the lineage to R8 0.83: **+0.151 [0.030, 0.333]**. The star did not become a better topology; the mutation rate gave selection something to select. Topology is a protocol lever whose value scales with the mutation rate, not a term in the decay law.

## 5. Payload type (Qwen): numeric and tabular framing decay, the rest do not

| style | R1 | R4 | R8 | H [95% CI] | R² |
|---|---:|---:|---:|---|---:|
| `numeric` | 0.977 | 0.900 | 0.900 | 66.5 [31.1, 310.5] | 0.68 |
| `tabular` | 0.992 | 0.931 | 0.915 | 60.9 [26.0, 500] | 0.75 |
| `entities` | 0.992 | 0.992 | 0.977 | 310.5 [101.9, 500] | 0.57 |
| `procedural` | 0.992 | 0.992 | 0.992 | 500 [500, 500] | — |
| `narrative` | 0.992 | 0.992 | 0.992 | 500 [500, 500] | — |

| contrast vs narrative | mean | 95% CI | excludes 0 |
|---|---:|---|---|
| numeric − narrative | −0.094 | [−0.200, −0.015] | **YES** |
| tabular − narrative | −0.078 | [−0.169, −0.015] | **YES** |
| entities − narrative | −0.016 | [−0.046, 0.000] | no |
| procedural − narrative | 0.000 | [0.000, 0.000] | no |

Level-vs-slope: `M_slope` LOO **297.7**, `M_both` 299.9, `M_level` 301.9, `M0` 330.0. Fitted per-style λ (`M_both`): tabular 0.0165, numeric 0.0134, entities 0.001, procedural 0.000, narrative 0.000. **Payload type is a slope effect**: the styles leave hop 1 together and diverge, exactly the signature the corpus-window8 run taught us to distinguish from a level shift.

**Which value kinds go first.** Pooled over the five styles, hop 8:

| kind | R8 [95% CI] | paired diff vs `num` [95% CI] |
|---|---|---|
| `num` | 0.982 [0.957, 0.994] | — |
| `date` | 0.969 [0.932, 0.994] | −0.012 [−0.062, 0.025] |
| `entity` | 0.944 [0.870, 0.994] | −0.037 [−0.099, 0.000] |
| `key` | 0.932 [0.870, 0.982] | −0.049 [−0.111, 0.000] |

Order, first lost → last lost: **key → entity → date → num**. Numbers and dates are the most robust; codes/labels and person names are the first casualties. The paired CIs touch zero, so this is a consistent ranking rather than four separable contrasts; it is the four-kind analogue of the parent run's rank/heat/date/topic ordering, not a replication of it (different kinds).

The style × kind table shows where the loss actually happens - it is not spread evenly:

| style (R8) | num | date | entity | key |
|---|---:|---:|---:|---:|
| `numeric` | 0.971 | 0.912 | **0.794** | **0.853** |
| `tabular` | 0.912 | 0.912 | 0.912 | **0.853** |
| `entities` | 0.971 | 0.971 | 0.971 | 0.912 |
| `procedural` | 0.971 | 0.971 | 0.971 | 0.971 |
| `narrative` | 0.971 | 0.971 | 0.971 | 0.971 |

Numeric framing buries the target `entity` among distractor numbers and it is the first thing paraphrased away (0.794); tabular framing is reformatted into prose and the `key` label is the first casualty (0.853). In narrative and procedural framing nothing is lost at all. So the payload-type effect is **an interaction between framing and the kind of value being carried**, not a uniform "some payloads are harder" effect.

**SmolLM2 flips the ranking.** On the model that does not copy, narrative is the worst payload (R8 0.26, H 4.6 [1.7, 10.7]) and entities the best (R8 0.80, H 35.0 [14.4, 155.3]); tabular starts at 0.50 and stays there, i.e. it is a **level** effect rather than a slope effect. The payload-type factor is real on both models, but *which* style is worst is model-conditional: Qwen loses entity/key values to structural framing, SmolLM2 loses everything to narrative paraphrase. A payload slope term therefore has to be stated as model-conditional in its ordering, not as a universal ranking (§11).

## 6. Decoding knobs: one real hazard, three inert dials

| cell | R1 | R4 | R8 | H [95% CI] | mean chars |
|---|---:|---:|---:|---|---:|
| `base` (0.95 / 1.0 / 59 / paraphrase-keep) | 0.985 | 0.955 | 0.955 | 266 [86, 500] | 36.3 |
| `topp90` | 0.985 | 0.955 | 0.955 | 155 [50, 500] | 36.0 |
| `topp100` | 0.955 | 0.955 | 0.955 | 500 [500, 500] | 35.9 |
| `rp115` (repeat_penalty 1.15) | 0.864 | 0.803 | **0.742** | **28.7 [12.7, 120.3]** | 44.3 |
| `cap40` | 0.985 | 0.985 | 0.985 | 500 [500, 500] | 36.5 |
| `cap80` | 0.955 | 0.955 | 0.955 | 500 [500, 500] | 36.7 |
| `cap120` | 0.985 | 0.955 | 0.955 | 124 [40, 500] | 35.9 |
| `copy_exact` | 0.985 | 0.985 | 0.985 | 500 [500, 500] | 37.6 |
| `para_strict` | 0.985 | 0.955 | 0.955 | 124 [40, 500] | 42.4 |

| contrast vs base | ΔR8 | 95% CI | excludes 0 |
|---|---:|---|---|
| `rp115` | **−0.220** | [−0.394, −0.061] | **YES** |
| `topp90` | 0.000 | [0.000, 0.000] | no |
| `topp100` | 0.000 | [0.000, 0.000] | no |
| `cap40` | +0.032 | [0.000, 0.091] | no |
| `cap80` | 0.000 | [0.000, 0.000] | no |
| `cap120` | +0.003 | [−0.061, 0.091] | no |
| `copy_exact` | +0.032 | [0.000, 0.091] | no |
| `para_strict` | 0.000 | [−0.091, 0.091] | no |

`ΔH` for `rp115` is −261 [−483, −45]; every other ΔH CI includes 0.

**Reading.**

* **`repeat_penalty=1.15` is a value-destroying knob.** It costs a value already at hop 1 (0.864 vs 0.985) and a quarter of the remaining values by hop 8. The mechanism is direct: the penalty discourages repeating the *exact* tokens the task asks the relay to preserve (numbers, names, codes), so the model paraphrases them away. This is the first decoding knob in this line of work with an effect size comparable to the temperature family. It should not be used in a value-preserving relay.
* **`top_p` 0.90/1.00 is inert** at T=0.7 on this payload set (both identical to base).
* **The output-cap range never binds.** Mean relay output is 36 characters ≈ 20-25 tokens, well below 40, so the `cap40` cell is not truncated at all (truncation rate 0.0% in every cap cell). The cap variable was *declared and tested* but the chosen range did not exercise it; a cap of 20-25 tokens (not 40-120) would be the manipulation that bites. We report the range as inert **and non-binding**, not as evidence that truncation is harmless.
* **Instructions are inert here** because the base relay is already a near-copyist (verbatim rate 74% in this block): `copy_exact` cannot improve on ceiling, and `para_strict` (mean length 42.4 characters, the longest of the block) does not lose values either. This is a real null: at T=0.7 the model already copies, so telling it to copy (or not to copy) changes little. On SmolLM2, which does paraphrase, `copy_exact` is worth +0.18 (CI [−0.24, 0.55], n = 8; §11.3) - the instruction effect is regime-conditional in the expected direction.
* Family model comparison prefers `M0` (LOO 386.8 vs `M_slope` 407.8), i.e. the knob family as a whole does not warrant eight extra slope parameters - because eight of the nine cells are inert and only `rp115` moved. The evidence for `rp115` is the pre-declared paired contrast, not the family model.

## 7. Cross-lingual round trip: degradation, no recovery

| arm | R1 | R2 | R3 | R5 | R6 | R8 | H [95% CI] |
|---|---:|---:|---:|---:|---:|---:|---|
| `zh8` (all zh) | 0.946 | 0.915 | 0.885 | 0.854 | 0.854 | 0.854 | 49.6 [28.9, 134.7] |
| `en8` (all en) | 0.992 | 0.992 | 0.977 | 0.977 | 0.977 | 0.977 | 310.5 [101.9, 500] |
| `rt` (zh,zh,→en,en,en,→zh,zh,zh) | 0.946 | 0.915 | 0.915 | 0.915 | **0.715** | 0.700 | 14.3 [10.2, 22.8] |

| quantity | value [95% CI] |
|---|---|
| `zh8` − `en8` at R8 | −0.124 [−0.200, −0.061] |
| `rt` − `zh8` at R8 | −0.153 [−0.231, −0.077] |
| zh→en translation loss (R3 − R2) | 0.000 [−0.039, 0.046] |
| en→zh back-translation change (R6 − R5) | **−0.198 [−0.261, −0.123]** |
| net round-trip loss (R2 − R6) | **0.199 [0.092, 0.292]** |
| excess loss vs `zh8` over the same hops | **0.137 [0.023, 0.231]** |
| per-arm λ (`M_both`) | `rt` 0.0391, `zh8` 0.0166, `en8` 0.0031 |

Level-vs-slope: `M_slope` LOO **434.2**, `M_both` 444.1, `M_level` 458.2, `M0` 468.8. A cross-lingual slope term earns its parameters.

**Reading.** The round trip **does not recover** anything: R6 falls to 0.715 and stays there (R8 0.700). The damage is not on the zh→en leg - relative to its own hop 2 the translation is value-neutral (R3 − R2 = 0.000) and relative to the Chinese-only arm it is actually *better* at the same hop (0.915 vs 0.885, because English preserves the Latin literals while Chinese transliterates them). The damage is on the **en→zh leg**, where the values survive as Latin-script literals and are then transliterated (`Marco Ruiz` → `马可·鲁兹`, `Sara Haddad` → `萨拉·哈达德`) and scored as lost. This is the same mechanism that makes the all-Chinese arm worse than the all-English arm (−0.124): a Chinese relay rewrites foreign names into Chinese characters, an English relay keeps them. The loss is script conversion, not translation of meaning - numbers, dates and codes survive every leg.

The kind decomposition localises the damage to one value type:

| arm | num | date | entity | key |
|---|---:|---:|---:|---:|
| `zh8` | 0.971 | 0.912 | 0.559 | 0.912 |
| `en8` | 0.971 | 0.971 | 0.912 | 0.971 |
| `rt` | 0.912 | 0.971 | **0.029** | 0.853 |

Numbers, dates and codes survive the round trip almost intact; the **named entity collapses from 0.56 (zh-only) to 0.03** once the chain returns to Chinese. This is the clearest single result of the run: a zh→en→zh round trip is safe for quantities and codes and fatal for foreign names.

Declared limitation: the entity matcher requires the exact Latin literal, so a transliteration is scored as a loss. That is the *intended* measurement (a downstream Chinese reader no longer has the searchable name), and it applies symmetrically to every arm; but it means the cross-lingual result is a statement about **script preservation**, not about meaning loss.

## 8. Convergence and mutation: an ensemble cannot recover what was not lost

| hop (mean values kept of 4) | merge (LLM) | relay mean (3) | majority vote | oracle best-of-3 | single line |
|---:|---:|---:|---:|---:|---:|
| 1 | 3.875 | 3.917 | 3.938 | 3.938 | 3.875 |
| 4 | 3.875 | 3.875 | 3.875 | 3.875 | 3.875 |
| 6 | 3.812 | 3.812 | 3.812 | 3.812 | 3.812 |
| 8 | 3.812 | 3.792 | 3.812 | 3.812 | 3.812 |

| contrast (hop 8) | mean | 95% CI | excludes 0 |
|---|---:|---|---|
| merge − single line | +0.001 | [−0.046, 0.046] | no |
| merge − majority vote | 0.000 | [0.000, 0.000] | no |
| merge − oracle best-of-3 | 0.000 | [0.000, 0.000] | no |
| merge − relay mean | +0.001 | [−0.005, 0.011] | no |
| merge − relay mean (hop 4) | −0.005 | [−0.005, −0.004] | numerically, trivially |

**Reading.** At three relays per hop the LLM merge, the value-wise majority vote and the oracle best-of-3 all reach the same 0.953 at hop 8, and none beats the single chain by more than 0.001. The ensemble hypothesis is not supported *in this regime*: when 99% of individual transmissions keep 4/4 values there is no information for a merge to recover, and the merge is a fourth LLM call that can itself drop a value (hence the tiny negative hop-4 contrast). With 4× the calls per hop, this is a strictly dominated topology here. Whether a merge helps at a higher mutation rate was **not** tested - the SmolLM2 mutating regime got the best-of-3 star, not the merge (§11.2), and there selection (not merging) is what pays.

## 9. Level vs slope: what belongs in the decay law

The level-vs-slope decision uses the binomial MLE `k ~ Binomial(4n, a_c exp(-λ_c(g-1)))` with payload-cluster LOO deviance (lower is better; 1,000-bootstrap numbers differ only in the fourth decimal):

| factor | `M0` | `M_level` | `M_slope` | `M_both` | LOO-best | reading |
|---|---:|---:|---:|---:|---|---|
| payload type | 330.0 | 301.9 | **297.7** | 299.9 | **M_slope** | slope term |
| cross-lingual | 468.8 | 458.2 | **434.2** | 444.1 | **M_slope** | slope term |
| topology | 640.5 | 635.0 | 619.4 | **617.4** | M_both (by 2 units) | no term |
| decoding knobs | **386.8** | 437.9 | 407.8 | 436.6 | **M0** | no family term |

Per-cell λ from `M_both` makes the same point directly: payload type tabular 0.0165 / numeric 0.0134 vs narrative and procedural 0.000; cross-lingual `rt` 0.0391 vs `zh8` 0.0166 vs `en8` 0.0031; topology 0.000–0.006; knobs at or near 0.000 for eight cells and 0.0237 for `rp115`.

### Updated statement of the decay law (v10.1 addendum)

The transmission decay law currently reads: a family/size/temperature backbone, a **corpus level** term (bounded intercept) and a **carrier-conditional slope** term for the instruction language. This run adds:

1. **Payload-type slope term.** Numeric/date-dense and tabular/JSON framing carry a slope penalty (λ +0.013 to +0.017 generations⁻¹; empirical fitted half-life 61–67 generations, against narrative at the 500 censoring bound). Directional, pre-registered, CI-separated from narrative. The mechanism is the framing × value-kind interaction in §5: structural reformatting and numeric distractors foreground the entity/key values that get paraphrased away first.
2. **Cross-lingual round-trip slope term.** A chain that leaves its script and returns accumulates a slope penalty (λ 0.039 vs 0.017 zh-only); the excess net loss over the same hops is 0.137 [0.023, 0.231]. The term is specific to the **en→zh** conversion (script conversion of Latin literals), not to translation direction in general - zh→en costs nothing measurable.
3. **`repeat_penalty ≥ 1.15` is an instrument hazard, not a law term.** It changes the transmission process itself (λ 0.024 vs 0.004) by penalising the repeated value tokens. It belongs in the *protocol* (do not use it for value-preserving relays), not in the decay law.
4. **Not in the law:** `top_p` 0.90/1.00, output caps in the 40–120 range, copy-vs-paraphrase instruction, and 3-way LLM merge vs single chain. These are inert at 8 hops in the copyist regime measured here.
5. **Topology is a protocol lever, not a law term.** It has no 8-hop contrast on Qwen (mutation 0.26–0.45%), but best-of-3 selection is worth +0.151 [0.030, 0.333] on SmolLM2, where the relay mutates. The right statement is: *the value of a topology is proportional to the mutation rate it has to work against*; it is not a fixed coefficient. Likewise the payload slope ordering is model-conditional (Qwen: numeric/tabular; SmolLM2: narrative), so the payload term should be written with a model-family subscript rather than as a universal ranking.

## 10. Real vs inert

| variable | real? | evidence |
|---|---|---|
| payload type (Qwen) | **REAL, slope** | ΔR8 numeric −0.094 [−0.200, −0.015], tabular −0.078 [−0.169, −0.015]; `M_slope` LOO best; λ up to 0.017 |
| payload type (SmolLM2) | **REAL, model-conditional ordering** | narrative worst R8 0.26 (H 4.6), entities best 0.80 (H 35.0); ΔR8 +0.555 [0.212, 0.849]; tabular a level effect (starts 0.50) |
| cross-lingual round trip | **REAL, slope** | `rt`−`zh8` −0.153 [−0.231, −0.077]; net loss 0.199 [0.092, 0.292]; λ 0.039 vs 0.017 |
| English vs Chinese relay | **REAL, slope** | `en8`−`zh8` +0.124 [0.061, 0.200]; entity transliteration in zh |
| `repeat_penalty=1.15` | **REAL (hazard)** | ΔR8 −0.220 [−0.394, −0.061]; ΔH −261 [−483, −45] |
| star best-of-3 selection (SmolLM2) | **REAL** | star_lin−line +0.151 [0.030, 0.333] at hop 8; Qwen null at 0.26% mutation |
| copy-exactly (SmolLM2) | suggestive | +0.182 [−0.242, 0.546], n = 8 |
| value-kind ordering | marginal | key < entity < date < num; paired CIs touch 0 |
| topology (Qwen, line/star/tree/conv) | **inert** | 1 of 5 contrasts marginal; ΔH CIs all include 0; mutation 0.26–0.45% |
| `top_p` 0.90 / 1.00 | **inert** | ΔR8 exactly 0.000 both |
| output cap 40 / 80 / 120 | **inert, non-binding** | 0% truncation; mean output 36 chars |
| copy-exactly / strict paraphrase (Qwen) | **inert** | ΔR8 +0.032 [0.000, 0.091] / 0.000 [−0.091, 0.091] |
| 3-relay LLM merge (Qwen) | **inert** | merge−line +0.001 [−0.046, 0.046]; equals majority and best-of-3 |

There are 57 paired contrasts in the report; at a 95% level two or three marginal results are expected by chance, which is how the single marginal Qwen topology contrast (`star_pop − line`, lower bound 0.0025) should be read. No multiplicity correction is applied (same convention as the parent runs).

## 11. SmolLM2: the same variables in a relay that actually mutates

SmolLM2-1.7B completed its whole 640-call block (payload type 320, line vs star 256, copy-exact 64). It is **not** a copyist on these payloads (verbatim 68.6%, but mean retention falls 0.83 at hop 1 → 0.47 at hop 8 in the payload block), so it provides the counter-regime the Qwen block lacks.

### 11.1 Payload type (320 calls)

| style | R1 | R4 | R8 | H [95% CI] |
|---|---:|---:|---:|---|
| `narrative` | 0.955 | 0.409 | **0.258** | 4.6 [1.7, 10.7] |
| `numeric` | 0.833 | 0.470 | 0.470 | 8.8 [3.5, 37.4] |
| `procedural` | 0.864 | 0.864 | 0.682 | 16.9 [5.7, 150.4] |
| `entities` | 0.924 | 0.864 | **0.803** | 35.0 [14.4, 155.3] |
| `tabular` | 0.500 | 0.500 | 0.470 | 58.2 [20.6, 500] |

| contrast vs narrative | mean | 95% CI | excludes 0 |
|---|---:|---|---|
| entities | +0.555 | [0.212, 0.849] | **YES** |
| procedural | +0.425 | [0.121, 0.727] | **YES** |
| numeric | +0.226 | [−0.122, 0.546] | no |
| tabular | +0.223 | [−0.121, 0.546] | no |

Level-vs-slope: `M_slope` LOO 844.9, `M0` 849.5, `M_level` 852.7, `M_both` 862.4 - a 4.6-unit margin, weaker than Qwen's, because the smol block mixes one clear **level** effect with several **slope** effects. `tabular` is the level case: it loses a value on the first retelling (R1 0.50) and then stays flat, so its fitted half-life (58) is long even though its level is halved. `narrative` is the extreme slope case (λ 0.198 vs tabular 0.012). This is the level-vs-slope distinction in its purest form in the whole run: a half-life alone would call `tabular` the *safest* payload while it is in fact the one that fails immediately.

The ranking is the **opposite of Qwen's** (there numeric/tabular were worst). The mechanism is model-specific failure: Qwen copies and only loses entity/key literals under structural framing; SmolLM2 paraphrases, and narrative gives it the most freedom to paraphrase away every value. So the payload factor is real on both models but its *ordering* is model-conditional.

### 11.2 Topology (256 calls)

| cell | R1 | R4 | R8 | H [95% CI] |
|---|---:|---:|---:|---|
| `line` | 0.864 | 0.712 | 0.682 | 24.9 [10.1, 124.2] |
| `star_lin` (selected lineage) | 0.985 | 0.864 | 0.833 | 31.9 [9.9, 500] |
| `star_pop` (3 children) | 0.902 | 0.799 | 0.737 | 39.1 [10.7, 500] |

| contrast vs line | hop | mean | 95% CI | excludes 0 |
|---|---:|---:|---|---|
| star_lin | 8 | **+0.151** | [0.030, 0.333] | **YES** |
| star_pop | 8 | +0.055 | [−0.115, 0.217] | no |
| star_lin | 4 | +0.151 | [0.000, 0.394] | marginal |
| star_pop | 4 | +0.086 | [−0.031, 0.238] | no |

Best-of-3 selection buys 15 percentage points of retention at 3× the calls per hop when the relay mutates. The population mean (star_pop) does not separate, which is the expected signature: it is the *selection*, not the branching, that pays.

### 11.3 Copy-exact instruction (64 calls)

`copy_exact` R8 0.864 vs the paraphrase `line` 0.682 (same 8 mix payloads, same 8 hops): **+0.182 [−0.242, 0.546]**, n = 8 payloads, suggestive only. The direction is the mirror image of the Qwen null: an explicit copy instruction cannot help a model that already copies, but it is worth about 0.18 when the model would otherwise paraphrase values away.

### 11.4 Truncation caveat

63 of 640 SmolLM2 calls (9.8%) hit the inherited 105-token cap; those rows keep 2.13 values on average against 3.02 for `stop` rows. The absolute smol level is therefore biased down by the cap (the model sometimes repeats the instruction before relaying). The *ordering* is less affected because truncation is spread over styles (narrative 17, entities 10, procedural 9, tabular 8, numeric 6 of 64 each), but the level bias must be carried into any comparison with Qwen.

## 12. Deviations

| # | when | what | effect |
|---|---|---|---|
| D1 | before any experimental call | lane `-t 32 -np 20` → `-t 16 -np 12`, conc 12 | throughput only |
| D2 | declared at start | co-tenant CPU load makes calls/min drift | achieved N reported |
| D3 | after 84 calls, before pt/xl/knob and before star/tree | `pt` R=3→2, star R=2→1, tree R=2→1 (3,824 → 3,192 calls) | wider cell CIs; paired contrasts unaffected |
| D4 | before any scored row | payload-id double-prefix bug in `pt` (0 rows); `t["pick"]` → `t.get("pick")` | none on analysed data |
| D5 | 11:02, during `xl` | date matcher extended to English month names; all rows rescored from raw text (174 rows changed) | removed a scorer artefact that made preserved English dates look lost |
| D6 | 12:16, during `s_topo` | the SmolLM2 server on `:8161` died mid-generation (process gone, no crash line); 241 `s_topo` + 64 `s_knob` calls failed with connection errors and were written as **error rows** | error rows are excluded by the loader and were never scored; the lane was relaunched one model at a time (`-np 8`) and `s_topo` (256) + `s_knob` (64) completed; the 15 valid `s_topo` rows from the first attempt were reused by `call_id`, so no call was counted twice |

Orphan accounting: 1 row from the aborted first `topo` attempt (a star `r2` replicate that D3 dropped) is excluded by the frozen-task-id filter (`meta.orphan_rows_dropped = 1`); the Qwen ledger has 2,553 valid rows of which 2,552 enter the analysis.

## 13. What this run can and cannot say

* It estimates **contrasts between variable levels** at 8 payload clusters per cell. The half-lives in the tables are level summaries with wide payload-cluster CIs; several are right-censored at 500 and must not be read as precise values.
* The dominant limitation is the **copyist regime**: at T=0.7 on these short record-like payloads 67.8% of Qwen post-generation relays are verbatim copies and mean retention at hop 8 is 0.95. This is itself a payload-type finding (these payloads are much easier to preserve than the parent run's hotter carriers), but it compresses every Qwen topology/convergence/instruction contrast toward zero. The inert Qwen results are therefore **regime-conditional**: they say that when a relay copies, its graph shape and its sampler dials do not matter. SmolLM2 is the counter-regime in the same design - it mutates, and there topology selection (+0.15) and the copy instruction (+0.18) both move, while the payload ordering flips. Neither model alone identifies the law; the pair shows which terms are regime-dependent.
* The tree arm is a 4-hop population estimand and cannot be compared to 8-hop lineage half-lives; only the hop-4 contrast is read.
* The output-cap manipulation did not bind (40 tokens ≫ the 20–25-token relay), so "cap is inert" is a statement about the tested range only.
* Cross-lingual results are about **script preservation** of Latin literals, not semantic equivalence.
* SmolLM2 is a complete 640-call block but its inherited 105-token cap truncates 9.8% of calls and biases its absolute level down (2.13 vs 3.02 values on truncated vs stopped rows); its style contrasts rest on 8 payloads and the copy-instruction contrast is suggestive only.
* One scorer deviation (D5) was necessary and is applied identically to all arms; all raw texts are in the ledger, so any reader can rescore.
