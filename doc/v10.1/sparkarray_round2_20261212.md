# SparkArray round 2: dead weight, widened variables, optimised aggregators, real-data verdict

> **Definition correction (2026-12-17):** this is a later "top-layer" hypothesis, **not**
> the original SparkArray definition. Original SparkArray = simulated-instance cluster +
> ensemble voting; after microservices = parallel/voting across modules
> (`doc/v8.0/sparkarray_scopes.md`). GNN = generation-regulation/outline module, **not** a
> retrieval corpus (`doc/v7.0/mission_layer.md` §5.7). See
> `doc/v10.1/gnn_sparkarray_definition_correction_20261217.md`.

**Round:** v10.1 research, 2026-12-13 (Asia/Shanghai). Round 1:
[`sparkarray_top_layer_20261212.md`](sparkarray_top_layer_20261212.md).
**Status:** offline analysis + simulator only. **No production restart, no
`compile.bat`, no git commit, no GPU.** CPU only
(`E:\Anaconda\python.exe`, numpy 2.1 / scipy 1.15 / sklearn 1.6). Wall clock
inside the 5 h cap (≈1.1 h). Partial results were sent to the coordinating
agent at the dead-weight milestone.

**Owner hypothesis under test:** the round-1 negative result may come from
too narrow a variable set (round 1 swept only profile × λ × N) or from an
un-optimised aggregation algorithm.

Answer in one line: **the negative result survives the widening, but its cause
is now identified.** Aggregation is worth ≥5 pp only when (i) the members'
errors are not dominated by a shared factor, (ii) no single member is the
obvious expert, and (iii) for the *top-layer* form, a real calibrated
confidence channel exists. The current 7-judge panel violates all three, and
the current chat path additionally pays 2 dead controller calls per request.

---

## 0. TL;DR

1. **Dead weight is confirmed statically and is a config-only fix.**
   `aggregateResults` (`095:326-492`) reads only `controller["base"]`,
   `payload["sparkTransformerCandidates"]` and `round2`; the string "variant"
   occurs **0 times** in that function. The 2 perturbation replies are
   dispatched (`095:182-197`), stored (`095:201`), never scored and never sent
   to `shards_->record`. Their only would-be consumer,
   `PersonaForestAverager::pick/variantStability` (`093:284-302`), is never
   called: `personaForest_` is only assigned (`095:15,17`) and stored
   (`095:322`). `/api/chat` therefore makes **4 → 2** sequential
   `RuntimeState::processInput` calls with `perturbations=0`: **50 % of
   SparkArray controller work removed, 2 fewer `stateMu_` acquisitions, the
   aggregate reply unchanged**. Change:
   `config/phoenix.json:277 "perturbations": 2 → 0` (**not applied**);
   `/api/array/chat` already defaults to 0.
   **UPDATE 2026-12-15:** the current working tree already has
   `config/phoenix.json:277 = 0` (config is gitignored; mtime 2026-12-13 09:47),
   so `/api/chat` already runs 2 `processInput` calls (base + exchange), not 4.
   Code fallbacks (`116:2344`, `116:3250`) and `phoenix.example.json:266` still
   say 2; the text above describes the pre-0 state. Verification:
   `E:\phx_data\research\spark_perturbations_verify.md`.
2. **The widened grid (630 cells, 8,820 rule-rows) does not overturn round 1.**
   Vote-only (pre-inference) aggregation beats the best single member by
   **≥5 pp in 276/630 cells** and by **≤0 in 213/630**. The extra axis that
   matters is *the presence of a confidence channel*, not the rule.
3. **Two regimes where no rule can win:** (a) a dominant expert — pre-inference
   gains are exactly 0.0 pp for N ≤ 7, ≤0.1 pp at N = 11 and ≤0.8 pp at
   N = 25 in every correlation structure; (b) near-shared
   errors (measured ρ 0.72–0.78, N_eff ≈ 1.3) with homogeneous members —
   vote rules gain **−0.1 … +0.9 pp at every N**, exactly round 1's λ ≈ 0.95
   result, now reproduced at ρ 0.78 rather than inferred.
4. **Post-inference (top-layer) aggregation gains ≥5 pp in 368/630 cells, but
   all of the gain above the vote rules comes from a calibrated confidence
   channel.** At confidence signal = 0 the hierarchical Bayes and confidence
   pooling rules fall back to vote-rule performance (or below).
5. **Algorithm ranking (topic-cluster CV, held-out):** stacking with
   call-level features **+6.4 pp** over the best single member
   (accuracy 0.872, AUC 0.796), votes-only stacking +6.5 pp,
   hierarchical Bayes **+3.5 pp** mean (+4.9 with confidence, +2.1 without;
   AUC 0.782), shrunk reliability weighting **+0.6 pp** (= log-odds
   weighting), Dawid-Skene with priors **−0.4 pp**, naive confidence pooling
   **−15.3 pp** mean (−5.5 with an informative confidence channel, −25 with
   none, −20 … −40 against a confident-wrong channel), majority **−7.7 pp**.
   Adding language × channel interaction features lifts the stacker to
   **+11.3 pp** (independent) / +7.4 pp (shared): the features pay only when
   they let the aggregator *route*.
6. **Real 7-judge panel verdict: NO.** No order-blind feature set or rule
   makes the panel beat the best single judge on 6 h survival. Qwen2.5-7B
   alone is **0.548** balanced accuracy; the best aggregation (reliability
   vote / gated / content-filtered) reaches **0.531**, a paired
   pair-cluster-bootstrap delta of **−1.7 pp, CI [−2.6, −0.8]** — significantly
   *worse*; stacking −4.2 pp [−7.2, −1.2]; majority −5.0 pp [−10.4, +0.6].
   The instrument is structurally degenerate: 4/7 judges are exact
   constant-slot responders, a 5th is 93 % position-driven, and `order`
   alone predicts the label with 100 % accuracy.
7. **When an ensemble is worth its cost:** a vote ensemble only above the
   point where ρ ≲ 0.3 *and* member accuracies are heterogeneous (≥5 pp at
   N ≥ 3); one channel per error family under family blocks; **never** past
   k ≈ 8 under independent errors, and **never at all** under shared failure
   (k = 25 buys −9.5 pp vs k = 1). A top layer is worth it only when it
   reuses already-paid outputs **and** each channel supplies a calibrated
   confidence; otherwise it is a more expensive vote.

---

## 1. Scope, constraints, what changed from round 1

| constraint | this round |
|---|---|
| production restart / `compile.bat` / git commit | none |
| hardware | CPU only; no llama-server started |
| production data touched | cached ledgers under `build/tmp/panel_expanded_20261211/` and `build/tmp/judge_sweep_20261212/` (read-only) |
| wall clock | ≈1.1 h of the 5 h cap |
| new artefacts | `build/tmp/sparkarray_round2_20261213/` (scripts, CSVs, JSON) |

Round 1 varied profile × λ × N with six rules. Round 2 adds: the **cost** axis,
**calibration error**, an **adversarial (confident-wrong) channel**, an
explicit **pre-inference vs post-inference** comparison, four **optimised
aggregators**, topic-cluster CV, and a real-data verdict with paired
confidence intervals. Round-1 numbers are quoted where they are the reference
(e.g. λ = 0.95 homogeneous), never silently replaced.

---

## 2. Task 1 — dead weight: perturbations = 2 is never scored

### 2.1 Static evidence

| # | claim | evidence (file:line) |
|---|---|---|
| E1 | the aggregate reply is chosen only from base and round-2 replies | `095:423-438` |
| E2 | `aggregateResults` reads exactly three inputs | `controller["base"]` `095:385`; `payload.value("sparkTransformerCandidates")` `095:340`; `for (const auto &r2 : round2)` `095:426` |
| E3 | "variant" does not occur inside `aggregateResults` | programmatic scan of `095:326-492`: `variant_mentions_in_aggregateResults = 0` |
| E4 | variants are dispatched (cost) and stored (payload) | `095:182-197` (loop), `095:188` (`callRespond`), `095:201` (`{"variants", variantResults}`) |
| E5 | variant calls never update shard reliability | no `shards_->record` in the variant block (`095:182-197`); `record` is called only at `095:178` (base) and `095:261` (exchange) |
| E6 | the only consumer of variants is dead | `093:284-302 variantStability(controllerRef)` reads `controllerRef["variants"]`; called from `PersonaForestAverager::pick` (`093:103`); `SparkArray` never calls `personaForest_->pick` (only `095:15,17` assignment and `095:322` declaration) |
| E7 | the chat path really pays it | `116:2344` and `116:3250`: `sparkOptions["perturbations"] = cfgOr<int>("spark.gnnScheduler.perturbations", 2)`; `config/phoenix.json:277` = 2 |
| E8 | the array endpoint does not pay it | `095:99` default `options.value("perturbations", 0)`; `116:6215` passes no `perturbations` |

### 2.2 Which calls exist per `/api/chat`

Dispatch order with the shipped config (`multiLayer=false` → one layer, one
controller):

```
base respondByName           095:169   1 call
for each variant (P of them) 095:182-197  P calls
exchange round               095:247-253 1 call (only if blackboard non-empty)
```

| perturbations | calls / `/api/chat` | stateMu_ acquisitions | chain length |
|---|---|---|---|
| 0 | **2** | 2 | 2 |
| 1 | 3 | 3 | 3 |
| **2 (shipped)** | **4** | **4** | **4** |
| 3 | 5 | 5 | 5 |

Saving at `perturbations=0`: **2 calls = 50 % of controller calls**, 2 fewer
lock acquisitions, and the serial dependency chain halves. (If the exchange
blackboard is empty the same −2 applies: 1+P+0.)

### 2.3 What the saving is worth

One call is `ControllerPool::respondByName` → in-process
`LocalController::respond` → `RuntimeState::processInput`
(`089:170-179`, `087:11-13`, `065:519`), which takes `stateMu_` for its whole
scope, runs `mapWordsToMemesOrdered` (KVM lookups, lazy meme creation) and a
full propagation (`runPropagation` → `tensor_.iteratePropagation` +
`pattern_.rebuild`). There is **no direct production timing**; the only live
scale on record is the 2026-11-24 incident: a probe behind a held `stateMu_`
took **2.9–6.0 s**, and a 15 s artificial hold reproduced the hang
(round-1 doc §1.5).

| per-call latency t | saved per chat (2t) | CPU saved per 10 k requests |
|---|---|---|
| 10 ms | 20 ms | 20 s |
| 50 ms | 0.1 s | 100 s |
| 200 ms | 0.4 s | 400 s |
| 1 s | 2 s | 2.8 CPU-hours |
| 3 s | 6 s | 8.3 CPU-hours |
| 6 s | 12 s | 16.7 CPU-hours |

The structural saving (2/4 calls, 2/4 locks, chain 4→2) is exact; only the
latency column needs a measurement, and it scales linearly.

### 2.4 Does `perturbations=0` change any output?

| axis | changes? | why |
|---|---|---|
| same-request `reply` | **no** | reply = max affinity over base + round-2 replies (`095:423-438`); variants are absent from that expression |
| `chosen` / `topTokens` / `annotation` / `confidence` | **no** | all computed from base, transformer candidates and `round2` (`095:380-474`) |
| `/api/array/chat` payload | **no** | that endpoint already passes 0 |
| `history_` | shrinks | each entry stores `layerResults` including variants (`095:493-504`); nothing reads them back |
| shard reliability stats | **no** | variant calls never call `shards_->record` (E5) |
| shared KVM/graph | no new memes | `perturbTokens` only deletes tokens (`014:47-59`), so the variant is a subset of the base tokens; the base call already linked them |
| state side effects | 2 fewer propagation passes | 2 fewer `pattern_.rebuild` + metrics/counter bumps; no learning is removed |

**Conclusion:** `perturbations=0` is a pure cost cut. The exact change (owner
decision, not applied) is `config/phoenix.json` line 277
`"perturbations": 2` → `"perturbations": 0`. There is no env override for this
key: both chat handlers read it with `phoenix::cfgOr<int>(
"spark.gnnScheduler.perturbations", 2)`.

Evidence file: `build/tmp/sparkarray_round2_20261213/results/deadweight.json`
(+ `deadweight_cost.csv`, `deadweight_latency.csv`), produced by
`scripts/sa2_deadweight.py`, which re-derives every line number from the tree.

**UPDATE 2026-12-15:** the live `config/phoenix.json:277` is already 0 in the
current working tree, so the cost cut is in effect (2 calls); recommendations
that remain are durability only: align the two `cfgOr` fallbacks and
`phoenix.example.json` to 0.

---

## 3. Task 2 — widening the variables

### 3.1 Design

The generator is the round-1 latent model, extended:

```
z_ij = Phi^-1(p_j) + lang_off[j, L_i] + lam_g*d_i + lam_f*f_fam(j),i
       + lam_topic*t_topic(i) + sqrt(resid)*e_ij
correct_ij = (z_ij > 0);  vote_ij = y_i if correct else 1-y_i
conf_ij = sigmoid(conf_strength * 0.30*z_ij + 0.70*Phi^-1(p_j) + 1.10*g_ij)
length_ij = exp(2.4 + 0.22*correct_ij + 0.30*h_ij + channel offset)
```

`lam_g`, `lam_f` and `lam_topic` are independent shared / family / topic
factors, so accuracy and error correlation stay separable knobs. `conf_strength`
turns the confidence channel from informative to pure noise — the knob that
turns out to matter most.

| axis | levels |
|---|---|
| N | 3, 5, 7, 11, 25 |
| correlation structure | independent; family-block 2 / 3 / 4 (λ_f=0.7); all-shared (λ_g=0.90); near-shared (λ_g=0.97); adversarial (one confident-wrong channel, p=0.20, reported confidence 0.93) |
| quality spread | homogeneous (p=0.65); heterogeneous (p ~ N(0.65,0.10) clipped); one expert + noise (0.85 + 0.55) |
| calibration error | none; overconfident (weak channels inflated); underconfident |
| cost per channel | equal; skewed LogNormal (mean 1) |
| abstention | none / fixed / tuned τ (measured for every rule via risk-coverage) |
| aggregation | sequential pre-inference (hard votes only) vs top-layer post-inference (votes + confidence + call features) |
| data | M = 1,500 calibration + 4,000 disjoint test items; 2 seeds; 630 cells, 8,820 rule-rows |

Rules: majority, inverse-variance, log-odds reliability, Dawid-Skene EM,
Dawid-Skene + Beta priors, BMA, votes-only stacking, shrunk reliability vote,
tuned abstention gate; plus the post-inference rules (confidence pooling,
hierarchical Bayes, feature stacking) from task 3. **Every supervised rule
sees only the calibration split.**

**Validation against round 1** (`build/tmp/sparkarray_top_20261212/results/grid.csv`):
the widened generator reproduces the round-1 majority curve. Independent
homogeneous p = 0.65: N = 3 0.721, N = 7 0.799, N = 25 0.945 here vs 0.719 /
0.799 / 0.939 in round 1 (≤0.6 pp). Near-shared homogeneous: 0.656 / 0.658 /
0.656 at N = 3 / 7 / 25 here vs 0.646 / 0.650 / 0.651 in round 1 — flat in N in
both, offset ≤1.0 pp (my λ = 0.97 realises ρ ≈ 0.78 vs round 1's ρ ≈ 0.61 at
λ = 0.95, so the small gap is expected). The round-1 directory contains
`results/grid.csv` and `results/real_panel_*.csv` (there is no
`real_panel.csv`); both were read.

### 3.2 Where aggregation wins ≥ 5 pp, and where no rule can

Mean gain over the **best single member (oracle, the strongest baseline)**,
pooled over calibration × 2 seeds. Full 105-row table in
`results/tables2.md` (T1 and T1b); representative rows:

| N | correlation (measured ρ) | quality | best single | pre-inference best gain | post-inference best gain | winner |
|---|---|---|---|---|---|---|
| 3 | independent (0.00) | homog | 0.658 | **+6.3** | +9.1 | hb |
| 5 | independent (0.00) | homog | 0.658 | **+10.4** | +14.4 | hb |
| 7 | independent (0.00) | homog | 0.659 | **+13.9** | +18.1 | hb |
| 7 | family-3 (0.08) | homog | 0.661 | **+9.9** | +14.4 | hb |
| 7 | family-3 (0.08) | hetero | 0.766 | +4.2 | **+7.7** | hb |
| 7 | all-shared (0.57) | homog | 0.657 | +0.8 | **+8.1** | logit_avg |
| 7 | near-shared (0.78) | homog | 0.659 | **−0.1** | **+7.3** | logit_avg |
| 25 | near-shared (0.78) | homog | 0.660 | **−0.2** | **+12.8** | logit_avg |
| 7 | adversarial (0.00) | hetero | 0.762 | **+10.3** | +12.4 | hb |
| 25 | adversarial (0.00) | homog | 0.660 | **+28.2** | +30.9 | hb |
| 7 | any non-adv | one expert | 0.846–0.855 | **0.0** | 0.0–1.7 | bma (= expert) |
| 11 | any non-adv | one expert | 0.85 | **0.0** (max 0.1) | 0.1–3.2 | ≈ expert |

Aggregates over the 630 cells:

| statistic | pre-inference | post-inference |
|---|---|---|
| cells with gain ≥ 5 pp | **276 / 630 (44 %)** | 368 / 630 (58 %) |
| cells with gain ≤ 0 | **213 / 630 (34 %)** | 84 / 630 (13 %) |
| cells with gain < 1 pp | 258 / 630 (41 %) | 140 / 630 (22 %) |
| mean gain by ρ: independent | +7.4 pp | +10.4 pp |
| family-2 / 3 / 4 | +3.6 / +4.9 / +5.3 | +6.8 / +7.8 / +8.5 |
| all-shared (ρ 0.57) | **+1.5** | +4.2 |
| near-shared (ρ 0.78) | **+0.7** (min −0.6) | +3.3 |

**Regimes where the best aggregation beats the best single member by ≥5 pp**
(pre-inference, i.e. what SparkArray can do today):

- independent errors with N ≥ 3 and either homogeneous or heterogeneous
  quality (+6.3 … +13.9 pp at N = 3–7; +28 pp at N = 25);
- family-block errors when N is at least ~2× the number of families
  (+6–15 pp at N = 7–25), because the *effective* N is the family count,
  not the channel count;
- a panel containing one confident-wrong channel whose reliability can be
  learned from labels (+10 … +28 pp) — reliability weighting already captures
  this, no fancy rule needed.

**Regimes where no rule can** (gain ≤ 0 for every pre-inference rule; the
post-inference column is discussed in §3.4):

- **a dominant expert** (0.85 vs 0.55): pre-inference gains are **0.0 pp for
  N ≤ 7**, ≤0.12 pp at N = 11 and ≤0.8 pp at N = 25, in every correlation
  structure. The aggregator converges to the expert (BMA *is* the expert:
  0.846–0.855) — the correct decision is to run one channel. A post-inference
  layer reaches at most 1.7 pp up to N = 11, and 8.2 pp at N = 25 only with
  an informative confidence channel (independent errors, best case);
- **near-shared failure** (ρ 0.72–0.78, N_eff 1.3) with homogeneous members:
  majority is flat in N (0.656 at N = 3 and at N = 25), every vote rule is
  −0.6 … +0.9 pp vs one member at every N, and stacking is −0.1 … +3.9 pp
  depending on heterogeneity. This is round 1's λ = 0.95 result, now measured
  at ρ 0.78 instead of assumed.

### 3.3 Pre-inference vs post-inference: the same data, two placements

The comparison is operational: pre-inference rules see only the hard votes
(what a mid-pipeline SparkArray has); post-inference rules additionally see a
per-call confidence and call-level features (what a top layer has *if the
channels expose them*).

| regime | pre gain | post gain | source of the post gain |
|---|---|---|---|
| independent, homog, N = 7 | +13.9 | +18.1 | +4.2 pp from confidence |
| family-3, homog, N = 7 | +9.9 | +14.4 | +4.5 pp from confidence |
| all-shared, homog, N = 7 | +0.8 | +8.1 | **all 7.3 pp from confidence** |
| near-shared, homog, N = 25 | −0.2 | +12.8 | **all 13 pp from confidence** |
| adversarial, homog, N = 7 | +21.4 | +24.6 | reliability + confidence |
| one expert, N ≤ 11 | 0.0 | 0.0–3.2 | nothing at N ≤ 7, ≤1.7 pp at N ≤ 11 |

So the top layer is not a better *vote*; it is a *different channel*. In the
simulator the confidence channel is informative per call (AUC ≈ 0.58) and its
noise is independent across channels, which lets the aggregator estimate the
common failure factor and, at ρ ≈ 0.78, recover 7–13 pp that no vote can
recover. **That channel does not exist in the real panel** (§5): the ledger
has no graded confidence, `score_surv` is just the parsed letter. The
simulator therefore bounds what a real confidence channel *would* buy; it does
not claim the current panel has one.

### 3.4 Calibration error

Distortion is heterogeneous (weak channels are the ones that over/under-state
confidence), which is what breaks rules that trust the number rather than
learning reliability from labels.

| rule | none | overconfident | underconfident | worst regime (adv, over) |
|---|---|---|---|---|
| log-odds reliability | 0.782 | 0.782 | 0.782 | 0.733 (unchanged) |
| votes-only stacking | 0.798 | 0.798 | 0.798 | 0.842 |
| hierarchical Bayes | 0.825 | 0.825 | 0.827 | 0.870 |
| confidence pooling (naive) | 0.796 | 0.788 | 0.793 | **0.416** |

(first three columns: family-2 panel; last column: adversarial panel with
overconfident weak channels — cells from `results/tables2.md` T3)

Label-fitted rules are invariant to a monotone miscalibration of the channel
(they learn the weights from correctness). Naive confidence pooling loses
**−9 to −38 pp** depending on how the adversarial channel is calibrated.
This is the quantitative version of "use per-channel calibrated uncertainty,
not raw confidence".

### 3.5 Abstention thresholds

Risk-coverage AUC (higher is better) and accuracy at 90 % / 50 % coverage:

| correlation | rule | RC-AUC | acc @ 90 % cov | acc @ 50 % cov |
|---|---|---|---|---|
| independent | majority | 0.873 | 0.798 | 0.876 |
| independent | log-odds | 0.911 | 0.860 | 0.917 |
| independent | stacking | 0.910 | 0.860 | 0.916 |
| independent | hierarchical Bayes | 0.949 | 0.899 | 0.956 |
| all-shared | majority | 0.710 | 0.657 | 0.724 |
| all-shared | log-odds | 0.746 | 0.738 | 0.752 |
| all-shared | stacking | 0.845 | 0.792 | 0.859 |
| all-shared | hierarchical Bayes | 0.880 | 0.764 | 0.889 |

Abstention stays useful for every rule (AUC > 0.7), but under shared failure
the achievable separation collapses (majority 0.873 → 0.710), reproducing
round 1's finding that disagreement is not a proxy for a shared blind spot.
A threshold tuned on calibration data buys **+2–3 pp at 90 % coverage** and
**+8–9 pp at 50 % coverage** over answering everything (hierarchical Bayes:
0.870 overall → 0.899 at 90 % → 0.956 at 50 %); the value of abstention is in
the 50–80 % coverage band, not in a marginal trim.

### 3.6 Cost per channel

Greedy selection by calibration reliability per unit cost (mean cost 1), N = 25:

| correlation | cost | k = 1 | k = 4 | k = 8 | k = 25 | gain k1→k25 |
|---|---|---|---|---|---|---|
| independent | equal | 0.831 | 0.905 | 0.948 | 0.971 | **+14.1 pp** |
| family-4 | equal | 0.826 | 0.893 | 0.914 | 0.902 | +7.6 pp (peaks k≈10) |
| family-2 | equal | 0.824 | 0.863 | 0.880 | 0.844 | +2.0 pp (peaks k≈5) |
| all-shared | equal | 0.827 | 0.818 | 0.789 | 0.733 | **−9.5 pp** |
| independent | skewed | 0.831 | 0.847 | 0.916 | 0.971 | same ceiling, cheaper at fixed k |
| all-shared | skewed | 0.827 | 0.764 | 0.762 | 0.733 | −9.5 pp |

Two readings: (i) under shared failure every extra channel is **pure cost** —
the curve declines monotonically; (ii) even under independence the curve is
flat after k ≈ 8–16 (0.948 → 0.971 for 3× the channels). Skewed costs shift the
selection order but not the ceiling: the skewed arm reaches 0.916 at a spend
of ≈3.7 where the equal arm reaches 0.905 at a spend of 4.0 (N = 25,
independent).

---

## 4. Task 3 — optimised aggregators

### 4.1 The four methods, as implemented

All four are in `scripts/sa2_common.py`; each is tuned on the **training topic
folds only** and scored once on held-out topics (24 topic clusters, 3 folds,
6,000 items). 48 configurations (N ∈ {5,7,11,25} × correlation ∈
{independent, all-shared, adversarial} × calibration ∈ {none, over} ×
confidence signal ∈ {0,1}) × 3 seeds = 144 runs.

| # | method | specification | tuning |
|---|---|---|---|
| (a) | logistic stacking, call-level features | L2 logistic on per-channel votes (model random effects), per-channel confidence, agreement share, entropy, mean/max confidence, candidate length, language, order (order is a leakage control; it carries no signal in the simulator) | λ ∈ {0.3,1,3} by 3-fold CV on train |
| (b) | hierarchical Bayesian judge model | per channel `P(correct) = sigmoid(alpha_j + beta_j*logit(conf_ij))`, `alpha_j ~ N(mu_a,tau_a^2)`, `beta_j ~ N(1,tau_b^2)`; hyper-parameters estimated (weak hyperpriors); MAP by L-BFGS with analytic gradient; base rate from train labels; label marginalised with the prior | no label tuning beyond the MAP |
| (c) | Dawid-Skene with priors + abstention | Beta(6,3) priors on sensitivity/specificity, EM fitted on train, applied inductively to held-out votes; abstain when the posterior margin clears a train-tuned τ, deferring to the best single channel | τ by utility on train |
| (d) | reliability vote with shrinkage | `p̂_j = (1+c_j+κ p̄)/(2+n_j+κ)`, `w_j = logit(p̂_j)`, then `w'_j = (1-γ)w_j + γ w̄` | κ ∈ {0,5,20,50}, γ ∈ {0,0.1,0.25} on a train half-split |

### 4.2 Held-out results (topic-cluster CV)

Mean over the 144 runs (3 seeds × N ∈ {5,7,11,25} × calibration ∈ {none, over}
× confidence ∈ {0,1} × correlation ∈ {independent, shared, adversarial}).
`gain` is top-1 accuracy minus the best single member (oracle); AUC is the AUC
of the rule's confidence for its own correctness.

| rule | accuracy | gain (pp) | AUC | acc @ 90 % cov |
|---|---|---|---|---|
| stacking, call-level features | **0.872** | **+6.4** | **0.796** | 0.897 |
| votes-only stacking | 0.873 | +6.5 | 0.795 | 0.897 |
| hierarchical Bayes | 0.843 | +2.1 (conf=0) / **+4.9** (conf=1) | 0.782 | 0.871 |
| log-odds reliability | 0.814 | +0.6 | 0.722 | 0.840 |
| shrunk reliability vote | 0.814 | +0.5 | 0.722 | 0.840 |
| Dawid-Skene + priors | 0.805 | −0.4 | 0.718 | 0.820 |
| confidence pooling (naive) | 0.656 | −5.5 (conf=1) / −25.0 (conf=0) | 0.665 | 0.671 |
| majority | 0.731 | −7.7 | 0.676 | 0.748 |
| best single member (oracle) | 0.808 | 0 | — | — |
| best single member (train-selected) | 0.807 | −0.1 | — | — |

Per structure (gain in pp, confidence on):

| structure | stacking | Bayes | log-odds | DS+prior | confidence pooling | majority |
|---|---|---|---|---|---|---|
| independent | +5.0 | +8.1 | +4.2 | +3.4 | +4.3 | −1.5 |
| all-shared (ρ 0.57) | **+5.0** | −4.5 | −6.5 | −10.9 | −0.7 | −13.7 |
| adversarial | +9.3 | **+11.1** | +4.0 | +6.3 | **−20.2** | −8.0 |

Three specifics worth keeping:

1. **The hierarchical Bayes estimates the adversarial channel's slope
   correctly.** In the confident-wrong cell the fitted `beta_j` is **−0.71**
   for that channel (others 0.39–0.46): it learns to invert the channel that
   is confidently wrong, and reaches +11.1 pp. This is the one regime where
   the generative model beats the discriminative stacker.
2. **Dawid-Skene + priors does not fix DS's independence assumption.** It is
   −10.9 pp under shared failure and −0.4 pp on average; its only win is the
   adversarial regime (+6.3 pp), where priors stop the constants from
   absorbing the mass.
3. **Feature stacking's gain is in the model-identity coefficients, not in
   the other features.** Ablation (mean over seeds, gain in pp):

| features used | independent | all-shared | adversarial |
|---|---|---|---|
| votes only | 6.6 | 5.6 | 10.1 |
| + confidence | 6.6 | 5.6 | 10.0 |
| + candidate length | 6.6 | 5.6 | 10.1 |
| + language main effect | 6.6 | 5.6 | 10.0 |
| + language × channel interaction | **11.3** | **7.4** | 10.0 |

So call-level features pay **only when they interact with the channel**
(routing: zh-specialist channels on zh items, +4.7 pp). As main effects they
add nothing on top of the votes. This matters for the real-data design: a
stacker that cannot route is just a weighted vote.

### 4.3 What each algorithm is for

| method | best at | cost | failure mode |
|---|---|---|---|
| (a) feature stacking | heterogeneous panels, routing by language/model/order | 1 logistic fit, <1 ms inference | needs labels per context; features must include interactions |
| (b) hierarchical Bayes | small panels, adversarial channels, uncertainty reporting (`beta_j`, `tau`) | MAP fit, ~50 params at N=25 | assumes conditional independence; loses to stacking when ρ ≈ 0.6 |
| (c) DS + priors | unlabelled panels, missing votes | EM, no labels | constant blocs still unidentifiable without an anchored prior |
| (d) shrunk reliability vote | when nothing else can be fitted (no labels) | closed form | identical to log-odds; no gain from shrinkage beyond noise control |

---

## 5. Task 4 — real-data verdict: the 7-judge panel cannot be rescued

### 5.1 Instrument

`build/tmp/panel_expanded_20261211/ledger`, stage `core`, `strict_letter`,
7 CPU judges, 2,200 pairs; **159 pairs / 312 cells** judged by all 7
(153 pairs in both orders + 6 in one order); label y = "slot A is the 6 h
survivor". Each pair is shown as AB (survivor in slot A) and BA (survivor in
slot B).

### 5.2 Structural degeneracy (this is the finding, not a nuisance)

| evidence | value |
|---|---|
| `P(y=1)` on AB / on BA | 1.000 / 0.000 |
| accuracy of the rule "pick slot A if AB else slot B" | **1.000** — `order` leaks the label |
| exact constant-slot judges (content consistency = 0) | **4 / 7** (Qwen2.5-0.5B, TinyLlama-1.1B always B; SmolLM2-360M, SmolLM2-1.7B always A) |
| near-constant judge | Qwen2.5-1.5B: 93 % B, consistency 0.12 |
| duplicate judges | φ(0.5B, TinyLlama) = **1.000**, φ(SmolLM2-360M, SmolLM2-1.7B) = **1.000**, φ(0.5B, SmolLM2) = **−1.000** |
| effective content judges | **2** (Qwen2.5-7B, Llama-3.2-1B; φ = 0.133 between them) |
| majority accuracy, AB / BA | 0.232 / 0.738 — the two constants blocs cancel and the 93 %-B judge breaks the tie |
| Dawid-Skene, free or Beta(6,3) prior | π → 0 (1.4e-9), assigns 0.99 accuracy to the always-B blocs; prior does not rescue identifiability |
| DS with the prior fixed at 0.5 | collapses to majority (0.490) |

The panel's balanced accuracy (0.490) is *exactly* the 2:2 constant tie. Its
pairwise error correlations are ±1 by construction, so the N_eff formula is
meaningless here; the content-bearing panel is 2 judges.

### 5.3 Rules tested, and the answer

Protocol: 200 repeated **pair-disjoint** 60/40 splits (both orders of a pair
travel together); every rule fitted on train pairs and scored on held-out
pairs; balanced accuracy. Deltas are against Qwen2.5-7B (the best single
judge), with a pair-cluster bootstrap (2,000 resamples) over the per-pair
out-of-sample delta.

| rule | balanced acc | 95 % split interval | Δ vs 7B (pp) | 95 % CI | CI excludes 0 | splits beating 7B |
|---|---|---|---|---|---|---|
| Qwen2.5-7B alone (reference) | **0.548** | [0.481, 0.619] (pair-cluster CI) | — | — | — | — |
| best single, train-selected | 0.532 | [0.416, 0.600] | −1.60 | [−2.46, −0.81] | yes (negative) | 0 % |
| log-odds reliability vote | 0.531 | [0.460, 0.597] | −1.66 | [−2.55, −0.78] | yes (negative) | 0 % |
| gated (vote if margin, else 7B) | 0.531 | [0.456, 0.597] | −1.69 | [−2.61, −0.78] | yes (negative) | 0 % |
| content-consistency-filtered vote | 0.530 | [0.444, 0.600] | −1.76 | [−2.58, −0.92] | yes (negative) | 2.5 % |
| shrunk reliability vote | 0.530 | [0.456, 0.597] | −1.74 | [−2.67, −0.76] | yes (negative) | 0 % |
| stacking on votes | 0.507 | [0.420, 0.576] | −4.18 | [−7.25, −1.22] | yes (negative) | 3.0 % |
| stacking with call-level features | 0.500 | [0.428, 0.556] | −4.95 | [−8.05, −1.87] | yes (negative) | 5.5 % |
| majority | 0.487 | [0.429, 0.548] | −5.03 | [−10.38, +0.63] | no | 1.5 % |

Feature scan (order-blind alternatives to the panel, all 312 cells):
longer title 0.478; dlen/dheat/drank sign ≤ 0.503; every category rule ≈ 0.5.
Gating on the panel's agreement (`gated`) does not help because the margin is
driven by the constants.

**Answer: no.** There is no feature set or rule in this instrument that makes
the panel beat the best single judge. The four best reliability-based rules
(0.530–0.531) are significantly *worse* than 7B (CIs entirely below 0);
majority is −5.0 pp with a CI that includes 0 only because of its high
variance; the stackers are 4–5 pp worse. The only rule that beats 7B is the
order-leak rule (1.000), which is the instrument's construction, not a
judgment.

### 5.4 Per-order and per-language subpopulations

Per-order (out-of-sample mean over the 200 splits):

| order | majority | log-odds | stacking | 7B | best single (train) |
|---|---|---|---|---|---|
| AB | 0.232 | 0.427 | 0.461 | 0.483 | 0.445 |
| BA | 0.738 | 0.634 | 0.553 | 0.613 | 0.618 |

The AB/BA asymmetry is the constant-slot structure: in AB the always-B bloc is
wrong, in BA it is right. Qwen2.5-7B is the most balanced judge (0.483/0.613).
Any aggregator that cannot fix the constants is dragged to one side.

Per-language: the 7-judge panel has **no language field** (all prompts are
Chinese, board = `bili`), so language cannot be varied there. The judge-sweep
ledgers do vary the prompt language on the same pairs (2 models × 20
prompt/parameter cells; A/B cells only), and the same conclusion holds:

| model | language | cells | pairs | panel (split) | best single cell | Δ | consistent cells |
|---|---|---|---|---|---|---|---|
| Qwen2.5-1.5B | en | 4 | 140 | 0.545 | 0.545 | 0.00 pp | 1 |
| Qwen2.5-1.5B | mixed | 4 | 120 | 0.493 | 0.492 | +0.13 pp | 1 |
| Qwen2.5-1.5B | zh | 5 | 140 | 0.513 | 0.518 | −0.50 pp | 0 |
| SmolLM2-1.7B | en | 4 | 40 | 0.483 | 0.489 | −0.63 pp | 1 |
| SmolLM2-1.7B | zh | 5 | 40 | 0.474 | 0.475 | −0.08 pp | 1 |

Signal exists nowhere: the best cell in any language is 0.48–0.55 with wide
CIs, and the panel neither beats it nor improves coverage. The degeneracy is
not language-specific: 31 of the 40 sweep cells have |position bias| > 0.4,
and **0** cells have a CI above chance (sweep summary).

### 5.5 Why the real panel fails where the simulator succeeds

| ingredient the simulator assumes | real panel |
|---|---|
| member accuracy ≥ 0.55 and heterogeneous | 4 judges at 0.497–0.503, one at 0.478, best 0.548 |
| errors not perfectly correlated | 4 constant blocs, φ = ±1 |
| a graded confidence channel | none: `score_surv` is the parsed letter (2 values) |
| labels that vary within a context | label constant per order (order leaks y) |
| affordable channels | 7 judges = 58 s serial / 21 s parallel per item (round-1 medians); the single 7B is 20.9 s |

Any one of the first four would have to be fixed before aggregation has
anything to work with. Aggregation cannot manufacture information that the
channels do not carry; this panel carries ~2 judges' worth.

---

## 6. When an ensemble is worth its cost — exact conditions

Let `Δ(N, ρ)` be the held-out accuracy gain over the best single member,
`c` the per-channel cost, and `v` the value of a correct answer (in the same
units). The ensemble is worth it iff `v·Δ > c·(N−1)`.

| # | condition | measured | verdict |
|---|---|---|---|
| C1 | **no dominant expert** | with an 0.85 expert among 0.55s: pre-inference Δ = 0.0 pp for N ≤ 7, ≤0.1 pp at N = 11, ≤0.8 pp at N = 25 | not worth it — run the expert |
| C2 | **errors not dominated by one factor** | ρ 0.72–0.78 homogeneous: Δ = −0.6 … +0.9 pp for every vote rule at every N | not worth it at any N |
| C3 | **member quality is heterogeneous and learnable** | ρ ≈ 0: weighted vote Δ = +6.3 (N=3), +10.4 (N=5), +13.9 pp (N=7 homogeneous); hetero at N=7: stacking +7.4 pp (hb +11.4) | worth it from N = 3 |
| C4 | **one channel per error family** | family-3: Δ = +9.9 pp at N = 7 (≈ 2.3× the family count); N_eff ≈ 4.8 of 7 at N = 7 (family-2: N_eff 3.8 of 7) | worth it up to ~2× the family count |
| C5 | **an adversarial channel exists** | one confident-wrong member: Δ = +10 … +28 pp | worth it — but only for label-fitted reliability weighting; naive confidence pooling loses 20–40 pp |
| C6 | **a calibrated confidence channel exists** | confidence on: top layer +7.3 … +12.8 pp in the near-shared regime; confidence off: −0.1 … +0.9 pp | worth it only with the channel; the current panel has none |
| C7 | **the aggregator can route** | language × channel interactions: +11.3 pp vs +6.6 pp for a main-effect stacker | include interactions or do not claim the feature |
| C8 | **channel cost is below the value of the gain** | N = 25 independent: k=8 reaches 0.948 of the 0.971 ceiling at 32 % of the cost; N = 25 shared: k=25 is −9.5 pp vs k=1 | cap k at ~8 under independence; stop at k=2–4 at ρ ≳ 0.5 |
| C9 | **the aggregator adds no calls** | top layer must reuse paid outputs; each extra synchronous controller call multiplies the 2026-11-24 hang exposure | only a pure function over already-produced candidates qualifies |

Applied to the current system:

- **Chat path:** `perturbations=0` is a free 50 % cut (§2) — do it first.
  After that, chat spends 2 controller calls per request. Under near-shared
  errors (ρ ≈ 0.72–0.78, the regime round 1 argues for with 7 controllers on
  one KVM/graph) the measured mean gain of the best vote rule over one
  controller is **+0.7 pp (max +5.6 pp)**; under independent errors it would
  be +6–14 pp, but that is not the production topology. Spending 7 layers
  (`useHistory=true`) multiplies the cost by ~7 for the same ~0.7 pp.
- **7-judge panel:** 7 channels, 58 s serial per item, Δ = −1.7 pp vs one
  channel. **Negative utility; do not ship.**
- **A future top layer:** only if each channel exposes a calibrated
  confidence and the aggregator can route (model × language × order). Then
  the simulator says +5 to +13 pp is available even at ρ ≈ 0.78 — but that is
  a data-collection project, not an aggregation-algorithm change.

---

## 7. Limitations

1. The confidence channel is simulated. Its per-call AUC (≈0.58) is a
   modelling assumption; the top-layer gains in §3.3/§4.2 are conditional on
   it. The real panel has no such channel, which is why §5 is negative.
2. The simulator's adversarial channel is a single confident-wrong member; a
   panel with several adversarial members would break label-fitted weighting
   too (not swept).
3. The 159-pair real panel gives ±5 pp CIs at 95 %; the paired deltas are
   tight enough to exclude 0, but per-language sweep cells have 40–140 pairs
   and cannot exclude small effects.
4. The real label (6 h survival) is instrumented with the survivor always in
   a known slot; no rule can be tested for content skill beyond the
   cross-order consistency trick.
5. Cost is a mean-cost model; the real 7-judge latencies range 2.5–20.9 s,
   i.e. skewed like the skewed-cost arm, which is the one reported.

---

## 8. Artifacts and reproduction

```
build/tmp/sparkarray_round2_20261213/
  scripts/sa2_common.py     widened generator, 14 rules, hierarchical Bayes, metrics
  scripts/sa2_grid.py       540-cell variable grid (main)
  scripts/sa2_extra.py      90 near-shared (lambda_g=0.97) cells
  scripts/sa2_algo.py       four optimised aggregators, topic-cluster CV
  scripts/sa2_ablate.py     feature ablation
  scripts/sa2_budget.py     cost axis (greedy reliability/cost, k sweep)
  scripts/sa2_real.py       real 7-judge panel + sweep per-language verdict
  scripts/sa2_deadweight.py static dead-weight evidence + cost model
  scripts/sa2_analyze.py    table builder
  scripts/probe_real.py     ledger shape probe (kept for audit)
  results/grid2.csv         7,560 rows (540 cells x 14 rules)
  results/grid2_extra.csv   1,260 rows (90 near-shared cells x 14 rules)
  results/algo.csv          1,440 rows (144 configs x 10 rules, topic CV)
  results/ablate.csv, ablate_inter.csv
  results/budget2.csv, budget2_plateau.csv
  results/real2_*.csv       judges, splits, delta CIs, per-order, sweep, DS estimates
  results/deadweight.json   line-numbered static evidence
  results/tables2.md        T1-T12 source tables
```

Reproduce (CPU only, ≈30–35 min total):

```powershell
cd E:\079\v6.0Alixander\phoenix\build\tmp\sparkarray_round2_20261213
E:\Anaconda\python.exe scripts\sa2_grid.py
E:\Anaconda\python.exe scripts\sa2_extra.py
E:\Anaconda\python.exe scripts\sa2_algo.py
E:\Anaconda\python.exe scripts\sa2_ablate.py
E:\Anaconda\python.exe scripts\sa2_budget.py
E:\Anaconda\python.exe scripts\sa2_real.py
E:\Anaconda\python.exe scripts\sa2_deadweight.py
E:\Anaconda\python.exe scripts\sa2_analyze.py
```

No production binary was executed; no `compile.bat`; no git commit. The only
production data read was the cached ledgers under `build/tmp/`.

---

## Appendix A. Code reference map (round-2 evidence)

| topic | location |
|---|---|
| dead variants: dispatch loop / storage | `095:182-197`, `095:201` |
| aggregation inputs | `095:326-492` (`base` 385, transformer 340, round2 426) |
| reply selection | `095:423-438` |
| variant-only consumer (dead) | `093:103`, `093:284-302`; `095:15,17,322` |
| chat wiring (perturbations/useHistory/exchange) | `116:2344-2348`, `116:3250-3254` |
| config | `config/phoenix.json:273-279` (`perturbations: 2`, `useHistory: false`, `exchangeRounds: 2`) |
| in-process call chain | `095:169,188,253` → `089:170-179` → `087:11-13` → `065:519` |
| state mutation in `processInput` | `065:401-405` (meme link), `065:1982` (`pattern_.rebuild`) |

## Appendix B. Rule definitions (as implemented)

- **majority**: unweighted vote share > 0.5.
- **inverse variance**: `w_j = 1/(p̂_j(1−p̂_j))`, Laplace-smoothed from calibration.
- **log-odds reliability**: `w_j = max(0, logit(p̂_j))`.
- **shrunk reliability**: `p̂_j = (1+c_j+κp̄)/(2+n_j+κ)`, `w_j = (1−γ)logit(p̂_j)+γ·mean`.
- **Dawid-Skene**: sensitivity/specificity EM, optional Beta(a,b) priors on
  both, optional anchored prior π; 120 iterations; complete vote matrices only
  (neither study has missing votes in the evaluated set).
- **hierarchical Bayes**: `P(correct_ij) = sigmoid(α_j + β_j·logit(conf_ij))`
  with `α_j ~ N(μ,τ_a²)`, `β_j ~ N(1,τ_b²)`, MAP by L-BFGS, label marginalised
  with the train base rate.
- **stacking**: L2 logistic on per-channel votes/confidence + agreement + entropy
  (+ length, language, order); λ by 3-fold CV on train; `C = 1/λ`.
- **top-layer gate**: reliability-weighted vote, answer only if the weighted
  margin clears a train-tuned τ, else defer to the best single channel.
- **content-consistency vote**: only judges that picked the same title in both
  orders vote, weighted by train reliability, fallback = best single.
