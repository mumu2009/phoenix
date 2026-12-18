# SparkArray at the top layer: current state, design, simulation, real-data check

> **Definition correction (2026-12-17):** this is a later "top-layer" hypothesis, **not**
> the original SparkArray definition. Original SparkArray = simulated-instance cluster +
> ensemble voting; after microservices = parallel/voting across modules
> (`doc/v8.0/sparkarray_scopes.md`). GNN = generation-regulation/outline module, **not** a
> retrieval corpus (`doc/v7.0/mission_layer.md` §5.7). The "GNN retrieval" shadow test is
> mis-scoped. The user's original definitions take precedence; see
> `doc/v10.1/gnn_sparkarray_definition_correction_20261217.md`.

**Round:** v10.1 research, 2026-12-12 (Asia/Shanghai).
**Status:** research + offline simulator only. **No production restart, no `compile.bat`,
no git commit, no GPU, no queueing on the production llama slot.** The production
gateway was not touched. Wall clock inside the 6 h cap; partial results were reported
to the coordinating agent at the current-state milestone.
**Owner hypothesis under test:** SparkArray should point at the **top** layer (one
aggregator over all channels, not per-domain reply voting) and be made more
scientific/stronger, possibly via cluster simulation.

Evidence root: [`build/tmp/sparkarray_top_20261212/`](../../build/tmp/sparkarray_top_20261212/)
(scripts, CSV tables, JSON summaries). All numbers in this document were produced by
those scripts and are reproducible with `E:\Anaconda\python.exe` (numpy 2.1, scipy 1.15,
sklearn 1.6); CPU only, total simulator runtime ≈ 6 minutes.

---

## 0. TL;DR

1. **SparkArray today is not a vote.** `aggregate.reply` is the reply with the highest
   cosine affinity to the request among the round-1 replies and the round-2 synthesis
   replies (`095_class_sparkarray.inc:381-438`). Token votes, `rfInstances`,
   `voteBudget` and the GNN/Transformer score boosts only fill the annotation,
   `topTokens` and the mean `confidence`; they do not select the answer.
2. **The chat path runs one controller, not seven.** 116 maps
   `spark.gnnScheduler.useHistory` → `multiLayer`; the shipped config sets it `false`,
   and `dispatch()` then uses only `layers_[0]`. Per `/api/chat`: 1 base + 2
   perturbation variants + 1 exchange = **4 sequential in-process
   `RuntimeState::processInput` calls** (3 if the exchange blackboard is empty).
3. **The 2 perturbation variants are dead weight.** `aggregateResults()` reads only
   `controller["base"]`, `sparkTransformerCandidates` and `round2`. The variant
   replies are dispatched, mutate the controller state, and are never scored or voted.
   `perturbations=2` is a 2× cost with zero aggregation effect.
4. **"GNN + Transformer joint weighting" is only active on `/api/array/chat`**, which
   injects one transformer candidate (116:6186-6197). The two `/api/chat` handlers
   never set `sparkTransformerCandidates`, so the boost is inactive on the main chat
   path. On `/api/array/chat` it changes the annotation/confidence, not the answer.
5. **Placement:** SparkArray sits **before** main inference (the "GNN scheduler" slot);
   its synthesis text is prepended to `graphContext`, which is then given to the main
   LLM. It is a mid-pipeline context enricher, not a top aggregator.
6. **The 7 controllers are not heterogeneous models.** They are `RuntimeState`
   instances (meme/GNN mapping) that **share one `KVMStore` and one `MemeGraph`** per
   group (`089_class_controllerpool.inc:40-50`). Their errors are structurally
   correlated; the only diversity the code creates is text perturbation and the
   exchange round, and the perturbation variants are discarded (point 3).
7. **The simulator says the independence assumption is the whole ballgame.**
   With p = 0.65, majority accuracy at N = 7 falls **0.799 → 0.650** as latent error
   correlation goes 0 → 0.95 while effective N falls **6.99 → 1.33**. At λ = 0.95 no
   rule beats a single member when all members are equal; with heterogeneous members,
   **supervised stacking wins by +15.6 pp over majority at N = 7** (0.796 vs 0.640)
   and **+23.2 pp at N = 25** (0.903 vs 0.671), but this is *selection/weighting*, not
   diversity: it converges to the best member(s) and adds nothing when channels are
   homogeneous.
8. **Inverse-variance weighting is nearly majority.** For binary accuracy, `1/(p(1-p))`
   is nearly uniform for p ∈ [0.35, 0.85]; over the full 560-cell rule grid it averages
   **+0.26 pp** over majority (max +5.2 pp; exactly equal in the N=7 reported cells).
   Dawid-Skene collapses to majority under correlated errors
   (+0.1 pp at λ = 0.85). The rule that survives correlation is supervised stacking
   (or an explicitly learned per-channel reliability), not a classical vote.
9. **Abstention on disagreement degrades exactly when it is needed.**
   Disagreement-vs-error AUC falls **0.725 → 0.596** from λ = 0 to 0.9; the share of
   errors made at above-median confidence rises **0.22 → 0.45**. A top-layer gate must
   use *per-channel calibrated uncertainty*, not vote entropy.
10. **Real cached judge panel: aggregation cannot manufacture diversity that is not
    there.** On 312 cells / 159 pairs judged by all 7 models, majority balanced
    accuracy is **0.490** [0.439, 0.538]; 4/7 judges are constant position responders
    (always A or always B) and never pick the same title twice, and a fifth
    (Qwen2.5-1.5B) is 87 % position-driven, so effective content N ≈ 1–2.
    Dawid-Skene is unidentifiable (free-prior EM collapses to
    π = 0.06 and assigns 94 % accuracy to the always-B judges); the best single judge
    (Qwen2.5-7B) is 0.548 [0.476, 0.616] and the panel does not beat it. Content-vote
    majority precision is **0.421** vs **0.562** for the best single judge.
11. **Hang risk:** the v10.1 status fix is present in the tree (`065` atomics +
    `116` `StatusBudget(1000)`), so the reported status hang is not reproducible from
    the status path as written. But the **mechanism** is intact: `processInput` still
    holds `stateMu_` for its whole scope, `inferMP=false` means `respondByName` has
    **no timeout at all**, and `dispatch()` is a synchronous serial loop. A top layer
    that adds synchronous controller calls to the request path would re-amplify the
    2026-11-24 incident. Invariants are listed in §5.3; the top layer must be a pure,
    deadline-bounded, non-blocking function over candidates that producers filled
    off the critical path.

---

## 1. Current state (exact, from the tree)

### 1.1 Where it sits

Two placements exist in the code:

| placement | route | position in the pipeline | answer effect |
|---|---|---|---|
| mid-pipeline enrichment | `POST /api/chat`, `POST /api/transformer/chat` (116:2329-2354, 3234-3258) | after GNN hint/memory pre-process, **before** the main LLM; `sparkReply` is prepended to `graphContext` (116:2371-2376) | the main LLM sees the synthesis text as context |
| standalone endpoint | `POST /api/array/chat` (116:6024-6233) | the endpoint *is* the pipeline; it may first produce one transformer reply (116:6110-6198), then dispatches | the endpoint returns `aggregate` |
| multi-round consensus | `dispatchBig` via `/api/array/chat` with `bigRounds>1` (116:6087-6098, 6211-6215) | repeats the standalone endpoint, feeding the previous aggregate back into the text (≤ 4000 chars) | last round's aggregate |

The chat pipeline today is:

```
input → tokenize → memory/emotion pre-process → GNN (buildGnnHintSummary)
      → [SparkArray.dispatch: GNN controllers; exchange] → graphContext += sparkReply
      → CCM/GNN unit queries → main LLM (ollama/llama.cpp/bitnet/native)
      → detokenizer → reply
```

So "pointing SparkArray at the top" is a **relocation plus a semantic change**: move the
aggregation after the main LLM (when chat text, vision caption, memory retrieval, tool
results and judge scores are all available), and replace affinity-argmax with typed
evidence fusion. It is not a rename of the existing vote.

### 1.2 Dispatch mechanics

`SparkArray` is constructed once by `GatewayServer` (`111:126-137`) with
`groupIds = pool_->listGroupIds()`, `numAI = config_.sparkNumAI` (= 7),
`rfInstances = max(3, sparkNumAI)` (= 7), `budget = config_.sparkBudget`.

Layer build (`095:44-61`): for each available controller it creates
`{name: "<group>:a<i>", controllers: [<controller>], strategy: "max"}`. Under the
current layout (`planControllerLayout(7,3,7)` = one group `G1` with 7 controllers) this
is 7 layers of one controller each.

Dispatch (`095:85-278`):

1. cache the request embedding (64-d hashed mini-embedding) and build
   `perturbations` variants by deleting one random token repeatedly (`014:61-80`);
2. choose `layers` = all layers if `multiLayer` else `layers_[0]` (`095:100-103`);
3. for each layer, for each controller, **serially**:
   - `pool_->respondByName(name, payload)` (`095:127-130`) → `ControllerPool::respondByName`
     (`089:170-179`) → in-process `LocalController::respond` (`087:11-13`) →
     `RuntimeState::processInput` (`065:519`), or, if `inferMP` is on,
     `InferenceProcessPool` (12 s timeout, `090:52-55`);
   - compute affinity, `shards_->record(...)` (which re-embeds the full reply, `079:46-62`);
   - then for each variant, another `respondByName` and affinity;
4. exchange round (`095:215-272`): sort peer views by affinity, build a ≤ 1200-char
   blackboard from the top 3 (≤ 300 chars each, collapsed-prose quarantine), append it
   after the request text, and call **every active controller once more**;
5. `aggregateResults` (`095:326-491`), `recordHistory` (bounded 100 entries, `095:493-504`).

**With `inferMP=false` (the shipped config) there are no timeouts, no cancellation and
no parallelism.** Exceptions are caught per call and
recorded as failures; a slow/hung controller simply delays the whole request.

### 1.3 What the aggregation actually does

`aggregateResults` computes:

- `score = 0.55·affinity' + 0.25·latencyNorm + 0.20·overlap` for GNN base replies,
  `0.60/0.20/0.20 × 1.10` for transformer candidates, `0.60/0.20/0.20 × 1.05` for
  exchange replies (`095:347-379, 404-438`);
- token votes weighted by `max(0.05, score)`, top 24 tokens (`095:440-447`);
- `confidence = mean(rfScores)` (`095:469-474`);
- **`reply` = `bestRound1Reply` replaced by any round-2 reply with higher raw cosine
  affinity** (`095:423-438`). The token vote never selects the reply.

Therefore:

| output field | what it is | affects user-visible answer? |
|---|---|---|
| `reply` | argmax cosine affinity among base + exchange replies | **yes** |
| `chosen` | controller of the best exchange reply | no |
| `topTokens` | weighted token votes (display) | no |
| `annotation` | `spark-exchange rounds=… gnn=… transformer=… top:…` | no (it is deliberately kept out of the prompt, 116:2377-2383) |
| `confidence` | mean of all `rfScores` | no (not used as a gate anywhere) |
| `gnnSignals` / `transformerSignals` | counts | no |
| `voteBudget` / `rfInstances` | counters | no |

**Consequence:** the documented "GNN + Transformer joint weighting"
(`doc/sparkarray_transformer_ensemble_and_gguf.md` §2) does not weight the answer. It
weights a telemetry token list and a scalar that nothing consumes.

### 1.4 Layers, scopes, bigRounds

- `multiLayer` comes from `spark.gnnScheduler.useHistory` in both chat handlers
  (116:2345, 3250) — a **name/semantics mismatch**: "useHistory" controls fan-out over
  the 7 layers. Shipped `config/phoenix.json`: `useHistory=false`, so chat uses **1
  layer**; `/api/array/chat` does not pass `multiLayer` and defaults to all 7.
- `perturbations`: chat passes `spark.gnnScheduler.perturbations` (= 2);
  `/api/array/chat` passes none, so `dispatch` defaults to 0.
- `exchangeRounds`: both chat handlers pass `spark.gnnScheduler.exchangeRounds` (= 2);
  `/api/array/chat` uses the default 2.
- Scopes (`094:11-25`, `spark.scopes`): whitelist with `"all"`/`"none"`/`[]` semantics.
  `chat` gates both chat handlers; `evaluate` gates `/api/array/chat` (503 when off);
  `consensus` gates `dispatchBig` (falls back to single dispatch and sets
  `consensusSkipped`). `voter` is llamaVoter, not SparkArray.
  Shipped config: `scopes=["all"]`, `gnnScheduler.enabled=true` ⇒ SparkArray runs on
  every chat request.
- `dispatchBig`: `bigRounds` clamped to [1,10] (`095:281-283`); each round appends the
  previous aggregate to the original text, keeping the last 4000 chars
  (`095:294-297`). Cost scales linearly in rounds and each round's text is longer.

### 1.5 Cost model (controller calls per request)

The controllers are **not LLMs**; one call is a `RuntimeState::processInput` (tokenize,
meme mapping over the shared KVM/graph, propagation, composeReply). The LLM cost is
the separate main-inference call.

| path | configuration | controller calls | notes |
|---|---|---|---|
| `/api/chat` | shipped | **4** = 1 base + 2 variants + 1 exchange | 3 if the exchange blackboard is empty; variants dead |
| `/api/transformer/chat` | shipped | **4** | same wiring |
| `/api/array/chat` | `perturbations=0`, 7 layers | **14** = 7 base + 7 exchange | plus 1 transformer LLM call by default (`includeTransformerNlp=true`) |
| `/api/array/chat` with `numAI=k` | client option | **2k** | `numAI` trims layers |
| `dispatchBig` | `bigRounds=r` | **14r** (or `2kr`) | text grows to 4 KB per round |
| `dispatch` `multiLayer=true` from chat | if `useHistory=true` | 7×(1+p) + 7 | 28 calls with p=2 |

**Measured latency evidence (what exists, and what does not):**

- There is **no direct end-to-end SparkArray timing** in the docs or logs. The v8.3
  scope doc explicitly defers RDK latency to the tester ("RDK 实测由测试者记录").
- The 2026-11-24 incident gives the per-`processInput` scale under a live graph:
  `stateMu_` is held "seconds-to-minutes" by `processInput → mapWordsToMemesOrdered →
  KVMStore::getMemeWords` (gdb samples in `system_status_hang.md` §2-3); a status probe
  behind it took **2.9–6.0 s**, and an artificial 15 s hold reproduced the hang. So one
  controller call can be seconds; 4 of them are serial.
- `/api/system/status` itself used to take 14 `stateMu_` acquisitions
  (7 controllers × metrics+params); after the fix it takes none.
- The only *clean measured* CPU latency for an LLM-as-judge channel is the cached
  panel: median per call **2.5 s (Qwen2.5-0.5B) … 20.9 s (Qwen2.5-7B)**, i.e. adding
  7 judge channels would add **~58 s serial / ~21 s parallel** per item (real data,
  §4).

### 1.6 Current-state defects (ranked)

| # | defect | evidence | impact |
|---|---|---|---|
| D1 | answer = argmax embedding affinity, not evidence fusion | 095:423-438 | selects fluent/similar text, not correct text; no calibration |
| D2 | variants dispatched but never used | 095:99, 181-201, 326-402 | 2× chat cost for zero vote |
| D3 | joint weighting is telemetry only | 095:347-379, 486-490 | documented capability not delivered |
| D4 | transformer channel absent on chat path | 116:2338-2348 vs 6190-6196 | "GNN+Transformer" only on a non-chat endpoint |
| D5 | `useHistory` silently controls layer fan-out | 116:2345, 3250 | one controller in production chat; enabling history 7×s cost |
| D6 | 7 controllers share one KVM + one MemeGraph per group | 089:40-50 | errors structurally correlated; effective N ≪ 7 |
| D7 | serial calls with no deadline | 095:132-208, 127-130 | request latency = sum of slowest holds; hang amplifier |
| D8 | `confidence` computed but unused | 095:469-474 | no abstention/gating; no way to fail open on low confidence |

---

## 2. Top-layer design

### 2.1 What "pointing at the top" should mean

Today SparkArray aggregates **one channel type** (controller replies) **before** the
main model. The top layer is a single aggregation stage **after** all producers have
answered, over **typed candidates from every channel**:

```
input → tokenize → memory/emotion → GNN → main LLM ─┐
                    ├─ vision caption ──────────────┤
                    ├─ memory retrieval ────────────┼→ TopLayerAggregator → final reply
                    ├─ tool results ────────────────┤        (or abstain → primary)
                    └─ judge scores ────────────────┘
```

The aggregator does **not** call producers. It receives the candidates they already
produced (or produces them off the critical path with per-channel deadlines) and
returns one answer, a calibrated confidence, an abstention decision with a reason, and
provenance. This is the difference between "a vote among peers" and "evidence fusion at
the output".

### 2.2 Candidate type

```cpp
namespace phoenix::spark {

enum class Channel { Chat, Vision, Memory, Tool, Judge, Gnn };

struct Candidate {
  Channel     channel;       // which producer
  std::string source;        // model / controller / tool id (provenance)
  std::string payload;       // canonical answer text, or JSON-encoded structure
  double      score;         // calibrated P(payload is correct) in [0,1]
  double      uncertainty;   // std / calibration uncertainty of `score` (>=0)
  double      costMs;        // measured cost of producing this candidate
  int64_t     deadlineMs;    // absolute steady-clock deadline (0 = no deadline)
  bool        abstain;       // producer declines to answer
};

}  // namespace phoenix::spark
```

`score` is a **calibrated probability**, not a cosine affinity. For channels that only
have a similarity (vision caption, GNN reply), the producer must map it through a
per-channel calibration curve (isotonic/Platt) learned offline; a raw affinity is not
accepted by the aggregator (`score` must be finite and in [0,1], otherwise the
candidate is dropped).

### 2.3 Aggregation contract

```
AggregateResult aggregate(span<const Candidate>, const AggregatePolicy&, int64_t nowMs)
```

Rules, in order:

1. **Validate/drop** abstained, expired (`deadlineMs && nowMs > deadlineMs`), empty or
   oversized payloads, non-finite/out-of-range scores; count drops.
2. **Canonicalize answers**: trim, case-fold, collapse whitespace; group exact matches.
   Optional near-duplicate merge at cosine ≥ 0.90 on the existing 64-d mini-embedding,
   bounded to `K_max²/2` comparisons.
3. **Evidence per candidate**: `w = logit(clamp(score, 1e-3, 1-1e-3)) / (1 + κ·uncertainty)`,
   multiplied by a per-channel reliability prior `r_c` (default 1.0, learned offline).
   This is the calibrated log-odds of the payload being right; `uncertainty` shrinks it.
4. **Fuse per answer**: `S_a = Σ_{i→a} w_i` (log-sum-exp if probabilities are needed).
   Winner = `argmax S_a`; `confidence = sigmoid(S_win − S_second)`;
   `disagreement = 1 − (S_win − S_second) / Σ|w|`.
5. **Abstain** if any of: fewer than `minChannels` (default 2) distinct channels
   contributed; `confidence < minConfidence` (0.55); `margin < minMargin` (0.10);
   `disagreement > maxDisagreement` (0.45); deadline passed; `ΣcostMs > maxCostMs`.
   On abstain return `reply=""`, `reason` ∈ {`no-channel`, `low-confidence`,
   `low-margin`, `disagreement`, `deadline`, `cost`, `invalid-input`}.
6. **Deterministic tie-break**: `(score, −costMs, channel enum, source)` — no RNG, no
   hash-order dependence.
7. **Fail-open**: any exception or invalid input returns
   `{abstained=true, reason="invalid-input"}`; the caller keeps the primary reply.
8. **Bounded work**: `K_max` (default 32) candidates, payload ≤ 8 KB, O(K log K) sort +
   O(K²/2) dedupe; no locks, no I/O, no allocation beyond the result. Target < 1 ms for
   K ≤ 16.
9. **No blocking**: the function never waits, never calls a producer, never takes
   `stateMu_`. Producers own their deadlines and cancellation. This is the invariant
   that keeps the top layer out of the hang class (§5).

`AggregatePolicy` also carries `maxCostMs` (default 1500), `minChannels`,
`abstainOnTimeout`, and a `requireCalibrated` flag (reject raw affinities in `score`).

### 2.4 Channel map and confidence sources

| channel | payload | `score` source | cost |
|---|---|---|---|
| `Chat` | primary LLM reply | self-consistency across 2 samples, or judge score, or a calibrated verifier | 1 LLM call (already paid) |
| `Vision` | caption / concept description | image-head softmax / concept similarity calibrated offline | CPU/BPU, already paid on vision requests |
| `Memory` | retrieved memory text / GNN reply | retrieval score × source reliability; GNN reply affinity calibrated | CPU, already paid |
| `Tool` | tool output | success flag + schema validation + verifier | tool latency |
| `Judge` | judge verdict/reason | judge's own calibrated accuracy (panel data, §4) | **2.5–21 s CPU per judge** (measured) — offline/async only |
| `Gnn` | current `sparkReply` synthesis | calibrated affinity (not raw cosine) | 4 controller calls today |

The top layer should **reuse already-paid outputs** (`Chat`, `Memory`, `Gnn`, `Tool`)
and only add `Judge`/extra samples when the expected utility exceeds the cost. The
cost-aware experiment in §3.4 shows why: under high correlation, extra channels are
pure cost.

### 2.5 Minimal code path for a prototype

Because the owner forbids `compile.bat` and production restarts this round, the
prototype path is deliberately **outside** the running binary:

- **Reference implementation (this round):** the Python simulator in
  `build/tmp/sparkarray_top_20261212/scripts/` is the executable specification of the
  rules and the contract (binary version). It is the artefact the design must match.
- **C++ prototype (next round, isolated):** a header-only
  `sparkarray_top_layer.hpp` (no nlohmann; `<span>`, `<string>`, `<vector>`,
  `<algorithm>`) with the `Candidate`/policy/result types and one `aggregate()`
  function, plus ~8 gtest cases (empty input, single candidate, duplicate answers,
  deadline drop, disagreement abstain, deterministic tie-break, cost budget, invalid
  score). It does **not** touch `ISparkArray`, `module_mount.hpp`, or any `.inc`; it can
  be compiled by the existing gtest build in a normal window, or syntax-checked with
  `g++ -std=c++20 -fsyntax-only`.
- **Why not reuse `ISparkArray`:** its interface is layer/controller based
  (`getLayers/updateLayers/dispatch/dispatchBig`), with no candidate type, no
  confidence/uncertainty/cost, and a controller-name dispatch model. Extending it
  would break the module-override factory ABI. A separate component is the smaller,
  reversible change.
- **Shadow wiring (after a compile window):** in the `/api/chat` handler, after the
  primary reply is produced, build candidates from `{primary, sparkReply, memory,
  tool, judge?}`, call `aggregate()` in `mode="shadow"`, append one JSONL line
  (`runtime_store/spark_top_layer/shadow.jsonl`) with both answers and the aggregate
  decision, and return the **primary** reply unchanged. No extra LLM calls; +1 line of
  I/O; aggregator CPU < 1 ms.
- **Gated wiring:** `spark.topLayer.mode = off|shadow|enabled` (default `off`). In
  `enabled`, the aggregate replaces the final reply only if it does not abstain and
  `confidence ≥ minConfidence`; otherwise the primary reply is returned with
  `degraded=true` in the response metadata.

### 2.6 What must not be carried over from today

- Do not aggregate raw cosine affinities; do not let token-vote telemetry masquerade
  as the answer; do not dispatch dead variants; do not place the aggregator before the
  main LLM if the goal is top-layer fusion; do not call `respondByName` from the
  aggregator; do not treat the 7 shared-state controllers as independent experts.

---

## 3. Scientific strengthening: simulator

### 3.1 Design

Binary correct/incorrect ensemble, N heterogeneous controllers, M items. The
generative model (exact code in `scripts/sa_common.py:generate`):

```
z_ij = Φ⁻¹(p_j) + λ_g·d_i + λ_f·f_{fam(j),i} + sqrt(1−λ_g²−λ_f²)·e_ij
correct_ij = (z_ij > 0),   vote_ij = y_i if correct else 1−y_i
```

with `d_i`, `f_i`, `e_ij ~ N(0,1)` i.i.d. and `y_i` the ground truth. Marginally
`P(correct)=p_j` exactly for every λ; λ_g is a shared item-difficulty factor and λ_f a
within-family factor, so errors (not just votes) are positively correlated. This is
the minimal model in which "accuracy" and "correlation" are separable knobs.

- Grid: profiles `homog65` (all 0.65), `hetero` (p ~ N(0.65, 0.10) clipped [0.35, 0.85]),
  `mixed` (half 0.72, half 0.52), `one_strong` (0.80 + 0.56); N ∈ {1,3,5,7,9,15,25};
  λ ∈ {0, 0.3, 0.6, 0.85, 0.95}; 4 seeds; M = 1,500 calibration + 4,000 test items.
- Rules: majority; inverse-variance weighted; log-odds (reliability) weighted; Dawid-
  Skene EM (unsupervised, missing-data tolerant, 200 iters); Bayesian model averaging
  over experts (Beta(1,1) posteriors + Beta-binomial evidence weights); L2 logistic
  stacking with 5-fold CV on votes + mean + entropy; top-layer rule (log-odds weight +
  abstain on weighted disagreement, calibrated on the train split, defer to the
  best-calibrated channel).
- Metrics: 0-1 accuracy, Krogh-Vedelsby decomposition of the Brier loss
  (`E_ens = Ē − Ā`, identity verified to 1.4e-16), pairwise error φ, double-fault rate,
  effective N `N_eff = N/(1+(N−1)ρ)`, risk-coverage AUC, cost.
- Supervised rules see only the calibration split; DS sees only unlabeled test votes;
  majority needs nothing.

### 3.2 Accuracy vs N and correlation (homogeneous, p = 0.65)

| N | λ=0 | λ=0.3 | λ=0.6 | λ=0.85 | λ=0.95 |
|---|---|---|---|---|---|
| 1 | 0.652 | 0.649 | 0.650 | 0.648 | 0.647 |
| 3 | 0.719 | 0.704 | 0.681 | 0.655 | 0.646 |
| 5 | 0.766 | 0.736 | 0.695 | 0.660 | 0.648 |
| 7 | 0.799 | 0.760 | 0.703 | 0.662 | 0.650 |
| 9 | 0.823 | 0.775 | 0.709 | 0.663 | 0.649 |
| 15 | 0.883 | 0.811 | 0.717 | 0.664 | 0.650 |
| 25 | 0.939 | 0.842 | 0.726 | 0.668 | 0.651 |

Independent-judge reference (Condorcet): N=7 0.800, N=15 0.887, N=25 0.940 — the λ=0
row reproduces it, validating the generator. At λ=0.95 the curve is **flat from N=1**:
the 25-controller ensemble is worth exactly one controller. Effective N at N=7:
6.99 (λ=0), 5.30 (0.3), 3.00 (0.6), 1.75 (0.85), 1.33 (0.95).

Note the p=0.65 homogeneous case is the *optimistic* regime; real controllers that share
a graph and KVM are closer to λ ≥ 0.85.

### 3.3 Rule comparison (N = 7, heterogeneous panel)

Accuracy (pooled 4 seeds, 16k items); Δ vs majority in parentheses.

| rule | λ=0 | λ=0.3 | λ=0.6 | λ=0.85 | λ=0.95 |
|---|---|---|---|---|---|
| majority | 0.762 | 0.729 | 0.673 | 0.640 | 0.631 |
| inverse-variance | 0.762 (0.000) | 0.729 (0.000) | 0.673 (0.000) | 0.640 (0.000) | 0.631 (0.000) |
| log-odds (reliability) | 0.811 (+0.049) | 0.787 (+0.058) | 0.738 (+0.065) | 0.707 (+0.067) | 0.700 (+0.069) |
| Dawid-Skene EM | 0.814 (+0.052) | 0.781 (+0.052) | 0.692 (+0.019) | 0.641 (+0.001) | 0.632 (+0.001) |
| Bayesian model averaging | 0.762 (0.000) | 0.762 (+0.034) | 0.760 (+0.087) | 0.759 (+0.119) | 0.764 (+0.133) |
| stacking + CV | 0.813 (+0.051) | 0.792 (+0.063) | 0.782 (+0.109) | **0.796 (+0.156)** | **0.792 (+0.161)** |
| top-layer (weighted + abstain) | 0.810 (+0.048) | 0.787 (+0.059) | 0.756 (+0.083) | 0.759 (+0.119) | 0.764 (+0.133) |
| best single (oracle p) | 0.766 | 0.766 | 0.766 | 0.766 | 0.766 |

Reading:

- **At λ=0** weighting/stacking add ~5 pp because accuracies are heterogeneous; with
  homogeneous 0.65 all rules are identical (0.799).
- **Inverse-variance is nearly majority**: identical in the N=7 cells above; over the
  full grid it adds +0.26 pp on average (max +5.2 pp, at N=3). For binary outcomes
  `1/(p(1−p))` is nearly flat over the accuracy range, so it does not encode
  reliability. It is the wrong weighting for accuracy ensembles.
- **Dawid-Skene loses its edge as correlation rises** (+5.2 pp → +0.1 pp): DS assumes
  conditional independence given the truth; correlated errors violate that, and EM has
  no parameter for it.
- **Stacking wins under correlation** (+15.6 pp at λ=0.85, +16.2 pp at λ=0.95): the
  meta-learner learns *which* channels to trust and discounts duplicated ones. But its
  accuracy (0.79) does not exceed the best single member (0.766) by much: this is
  selection, not diversity.
- BMA and the top-layer rule track each other; both converge toward the best member.
  Their advantage over majority is real (+12–13 pp) but smaller than stacking's.

At N = 25 (hetero): stacking 0.903 vs majority 0.671 at λ=0.85 (**+23.2 pp**), and
0.884 vs 0.655 at λ=0.95 (+22.9 pp); at λ=0 stacking 0.964 vs 0.941 (+2.3 pp). So the
*gain over majority grows with N under correlation* — because majority is dragged down
by adding redundant weak members, while stacking ignores them. Absolute accuracy stays
bounded near the best member(s) (0.903 vs 0.833 at N=25, λ=0.85).

### 3.4 Krogh-Vedelsby: where the gain goes

N = 7, Brier decomposition; `Ā/Ē` is the diversity fraction.

| profile | λ | Ē (mean member) | E_ens | Ā (ambiguity) | Ā/Ē |
|---|---|---|---|---|---|
| homog65 | 0 | 0.352 | 0.156 | 0.196 | 0.557 |
| homog65 | 0.3 | 0.354 | 0.168 | 0.186 | 0.524 |
| homog65 | 0.6 | 0.355 | 0.202 | 0.152 | 0.430 |
| homog65 | 0.85 | 0.354 | 0.256 | 0.098 | 0.277 |
| homog65 | 0.95 | 0.355 | 0.298 | 0.057 | 0.161 |
| hetero | 0.85 | 0.377 | 0.268 | 0.109 | 0.290 |
| hetero | 0.95 | 0.377 | 0.302 | 0.075 | 0.200 |

The identity `Ē − E_ens = Ā` holds to 1.4e-16 across all 3,920 rows. Diversity is the
resource the ensemble spends; correlation destroys it: 56 % of member error is
cancelled at λ=0, only 16 % at λ=0.95. This is the quantitative version of
"independence assumptions fail".

### 3.5 Scaling law

Fit `err(N) = a·exp(−b·N_eff)` with measured `ρ`, homogeneous p=0.65:

| λ | a | b | R² (N_eff) | R² (N) | mean ρ | N_eff/N |
|---|---|---|---|---|---|---|
| 0 | 0.347 | 0.071 | 0.995 | 0.994 | −0.002 | 1.01 |
| 0.3 | 0.371 | 0.080 | 0.997 | 0.916 | 0.046 | 0.74 |
| 0.6 | 0.380 | 0.083 | 0.999 | 0.729 | 0.192 | 0.49 |
| 0.85 | 0.375 | 0.060 | 0.964 | 0.653 | 0.429 | 0.36 |
| 0.95 | 0.363 | 0.026 | 0.508 | 0.735 | 0.609 | 0.31 |

The effective-N law collapses N and ρ into one variable with R² ≥ 0.96 up to ρ ≈ 0.85;
at ρ = 0.95 even that fails (R² = 0.51) because the error floor is reached and the
exponential form has no room left. Practical reading: **the ensemble error decays with
the number of *effectively independent* channels at b ≈ 0.06–0.08 per channel, and the
design question is how to raise N_eff/N, not how to raise N.**

### 3.6 Where independence fails: clustered and constant channels

Family-clustered errors (12 controllers, 3 families of 4, homogeneous 0.65):

| λ_global | λ_family | mean φ | N_eff | majority acc | Ā/Ē |
|---|---|---|---|---|---|
| 0 | 0 | −0.001 | 11.97 | 0.852 | 0.596 |
| 0 | 0.3 | 0.016 | 10.22 | 0.830 | 0.585 |
| 0 | 0.6 | 0.062 | 7.11 | 0.789 | 0.557 |
| 0 | 0.8 | 0.117 | 5.24 | 0.755 | 0.525 |
| 0.4 | 0 | 0.097 | 5.79 | 0.768 | 0.538 |
| 0.4 | 0.8 | 0.231 | 3.39 | 0.713 | 0.457 |

A within-family correlation alone (λ_f = 0.8) costs as much as a global correlation of
0.4 and reduces N_eff from 12 to 5.2; both together reduce it to **3.39 ≈ the number of
families**. This is exactly SparkArray's situation: 7 controllers, one shared graph/KVM
⇒ one family ⇒ N_eff ≈ 1–2.

Constant-responder panel (the real judge shape; 2 always-A, 2 always-B, 3×0.60):

| rule | accuracy | DS-estimated always-A | always-B | informative |
|---|---|---|---|---|
| majority | 0.648 | — | — | — |
| log-odds | 0.648 | — | — | — |
| Dawid-Skene | 0.648 | 0.493 | 0.507 | 0.599 |
| BMA | 0.603 | — | — | — |
| best informative | 0.603 | — | — | — |

Two always-A and two always-B judges cancel exactly (φ ≈ −0.10), so the panel behaves
like the 3 informative judges: accuracy 0.648 ≈ the 3-member majority at p=0.6, and DS
correctly estimates the constants at chance. The lesson: **constant channels are not
harmful if they are balanced, but they add no effective N; the panel's accuracy is the
accuracy of its few informative members.** In the real panel (4 exact constants plus a
93 %-position-driven model) the effective content panel is ≈ 2 judges (7B + 1B, with
1.5B marginal).

### 3.7 Abstention on disagreement

N=7, homogeneous p=0.65 (20k items), reliability-weighted score:

| λ | disagreement AUC | acc @ 50 % coverage | acc @ 90 % coverage | majority acc | errors at high confidence |
|---|---|---|---|---|---|
| 0 | 0.725 | 0.914 | 0.817 | 0.800 | 0.220 |
| 0.6 | 0.655 | 0.808 | 0.725 | 0.710 | 0.337 |
| 0.9 | 0.599 | 0.739 | 0.679 | 0.666 | 0.446 |

Coverage is over the highest-margin 50/90 % of items (mean of 2 seeds); "errors at high
confidence" is the share of errors made in the top half of confidence. Abstention helps
at λ=0 (+11.4 pp at half coverage) but at λ=0.9 the gain over answering everything is
+7.3 pp at half coverage and only **+1–3 pp at 90 % coverage** — the confident errors are
exactly the correlated ones. Disagreement is a proxy for *epistemic* uncertainty, not for
a shared blind spot. A top layer that wants to abstain on correlated failure must use
per-channel calibration/uncertainty (and OOD signals), not vote entropy.

### 3.8 Cost

Fixed-budget channel selection, N=25 (cost per controller ~ LogNormal, mean 1; pick by
calibrated accuracy/cost):

| budget (controller units) | λ=0 acc | λ=0.6 acc | λ=0.9 acc |
|---|---|---|---|
| 1 | 0.707 | 0.705 | 0.708 |
| 2 | 0.763 | 0.736 | 0.720 |
| 4 | 0.832 | 0.749 | 0.706 |
| 8 | 0.890 | 0.764 | 0.706 |
| 16 | 0.937 | 0.773 | 0.707 |
| 25 | 0.954 | 0.773 | 0.704 |

Under high correlation, everything past ~2 channels is pure cost (0.720 → 0.704). At
λ=0.6, going from 2 channels to 7 buys **+1.3 pp** and to 25 buys **+3.7 pp** — steeply
diminishing. The top layer should therefore treat channels as a **budgeted portfolio**,
not a fixed N.

---

## 4. Real-data check: cached judge panel

### 4.1 Data and mapping

Source: `build/tmp/panel_expanded_20261211/ledger/ledger_*.jsonl` (7 CPU judges, the
v10.1 survivor-prediction core, 16,693 valid calls; see
`doc/v10.1/model_panel_expanded_20261211.md`). Each call: `pair_id`, `order` (AB/BA),
`parsed` verdict, `slot_a_is_survivor` ground truth (real 6 h survival), `latency_ms`.
We used the **312 cells (159 pairs × 2 orders) judged by all 7 models**, so every rule
sees the same items. Item = (pair, order); label y = "slot A is the survivor"; vote =
"answered A". Chance = 0.5.

### 4.2 Instrument limitation found (important)

`P(y=1 | order=AB) = 1.0` and `P(y=1 | order=BA) = 0.0` in this pool: the survivor is
always placed in slot A for the AB presentation and slot B for BA. Therefore:

- **The per-order label is constant**, so a supervised learner sees a constant target
  and stacking/BMA cannot be fitted validly on raw cells.
- An always-A responder scores 1.0 on AB and 0.0 on BA (balanced 0.5); an always-B
  responder the reverse. The balanced accuracy across orders is the meaningful metric;
  a content-following judge must pick the same *title* in both orders.

We report balanced accuracy for all rules, and validate the calibration/weighting
rules with repeated **pair-disjoint 50/50 splits** (fit reliability on train pairs,
score on held-out pairs, both orders). This is a real out-of-sample test; it does not
fix the label degeneracy, which is a property of the pool.

### 4.3 Per-judge diagnostics (312 cells; median CPU latency per call)

| model | acc_AB | acc_BA | balanced acc [95 % CI] | content consistency | precision when consistent | median latency |
|---|---|---|---|---|---|---|
| Qwen2.5-7B | 0.484 | 0.611 | **0.548** [0.476, 0.616] | 0.782 | 0.566 | 20.9 s |
| TinyLlama-1.1B | 0.000 | 1.000 | 0.503 [0.495, 0.511] | 0.000 | — | 10.1 s |
| Qwen2.5-0.5B | 0.000 | 1.000 | 0.503 [0.495, 0.511] | 0.000 | — | 2.5 s |
| Qwen2.5-1.5B | 0.065 | 0.930 | 0.500 [0.471, 0.529] | 0.126 | 0.466 | 4.8 s |
| SmolLM2-360M | 1.000 | 0.000 | 0.497 [0.489, 0.505] | 0.000 | — | 6.4 s |
| SmolLM2-1.7B | 1.000 | 0.000 | 0.497 [0.489, 0.505] | 0.000 | — | 8.9 s |
| Llama-3.2-1B | 0.413 | 0.541 | 0.478 [0.420, 0.538] | 0.520 | 0.471 | 4.6 s |

Only Qwen2.5-7B is materially above chance (0.548, though its CI includes 0.5); every
other judge is 0.478–0.503 with a CI spanning 0.5. Four judges are exact
constant responders (consistency 0.000); Qwen2.5-1.5B answers B on 93 % of calls.
Content consistency = fraction of pairs where the judge picked the same *title* in both
orders; for the constants it is 0 by construction.

### 4.4 Rules on the real panel

Full-sample (unsupervised) balanced accuracy:

| rule | balanced acc | 95 % CI | note |
|---|---|---|---|
| majority | 0.490 | [0.439, 0.538] | at chance |
| Dawid-Skene, free prior | 0.503 | [0.497, 0.511] | **degenerate**: π = 0.060, assigns 0.94 accuracy to always-B judges and 0.06 to always-A; prediction is the base rate, not evidence |
| Dawid-Skene, prior fixed 0.5 | 0.490 | [0.439, 0.538] | also collapses (π = 0.42); cannot separate the two constant blocs |

Repeated pair-disjoint splits (mean over 100 splits; 95 % interval across splits):

| rule | mean balanced acc | p2.5 | p97.5 |
|---|---|---|---|
| majority | 0.493 | 0.445 | 0.545 |
| inverse-variance | 0.493 | 0.445 | 0.545 |
| log-odds (reliability) | 0.526 | 0.467 | 0.585 |
| best single by train accuracy | 0.528 | 0.465 | 0.585 |

The weighting gain (~+3.3 pp over majority) is the same phenomenon as the simulator:
the weights suppress the five chance-level channels and concentrate on Qwen2.5-7B
(0.548). It does **not** exceed the best single judge; it recovers part of its edge
with selection noise. Inverse-variance is again identical to majority.

### 4.5 Content-consistency task

For each pair, a judge contributes a content vote only if it picked the same title in
both orders (1 = the survivor). This is the only content signal the instrument exposes.

| source | pairs with a vote | coverage | precision |
|---|---|---|---|
| Qwen2.5-7B | 121 | 0.761 | **0.562** |
| Llama-3.2-1B | 85 | 0.535 | 0.471 |
| Qwen2.5-1.5B | 19 | 0.119 | 0.474 |
| 4 constant judges | 0 | 0 | — |
| panel majority | 121 | 0.761 | 0.421 |
| panel log-odds weighted | 121 | 0.761 | 0.562 |

The panel majority is **worse than every member** (ties between the 7B and 1B are
broken toward "non-survivor"); the weighted panel is exactly the 7B (all weight lands
on the only positive-reliability channel). Aggregation neither creates a better judge
nor improves on the best one: it either adds noise or collapses to the best channel.

### 4.6 What the real-data check validates, and what it does not

Validated:

- majority does not beat the best member on a panel with constant/correlated channels
  (0.490 vs 0.548, and 0.421 vs 0.562 on content precision);
- inverse-variance weighting is not reliability weighting (identical to majority);
- Dawid-Skene is not identifiable when most annotators are constant (π collapse,
  inverted accuracy estimates) — an independence-assumption failure in the wild;
- disagreement does not predict error (AUC 0.556) because disagreement is constant
  across items (constant responders);
- the only above-chance channel is expensive: 20.9 s median per call on CPU.

Not validated (instrument limits):

- supervised stacking/BMA and abstention thresholds need varying labels; this pool
  cannot supply them (label constant per order). The simulator carries those results,
  and the real data supplies the channel-quality prior.
- one real panel is not a scaling curve; the N sweep remains simulation.

---

## 5. Hang risk and invariants

### 5.1 Static read of `doc/v10.1/system_status_hang.md`

- **The exact reported symptom is fixed in the tree.** `RuntimeState::metrics()`
  returns atomics without `stateMu_` (`065:923-934`), `cloneParams()` reads an
  immutable cache under `paramsCacheMu_` (`065:53-59`, published at
  `065:1026-1033`), and the status handler has `StatusBudget(1000)` with
  `degraded/degradedReason` (`116:6654-6722`). `listMetrics()` therefore no longer
  performs 14 `stateMu_` acquisitions. Reproducing the 2026-11-24 status hang requires
  reverting those changes; a static read does not find a remaining path from
  `/api/system/status` to `stateMu_`.
- **The mechanism is intact.** `processInput` still takes `stateMu_` for its whole
  body (`065:519-520`), including `mapWordsToMemesOrdered` and propagation;
  `fromSnapshot` still holds it across the SQLite/KVM replay (`065:949-950`); the
  documented residual risks (`system_status_hang.md` §8.1) are unchanged; `httpThreads`
  is 4. `inferMP=false` in `config/phoenix.json`, so `ControllerPool::respondByName` is
  the in-process `LocalController` path with **no timeout** (`089:170-179`,
  `087:11-13`). The 12 s `InferenceProcessPool` timeout exists only when `inferMP` is
  enabled (`089:60-63`, `090:52-55`).
- **SparkArray is an amplifier of the same pattern.** `dispatch()` performs up to
  4 (chat) or 14 (`/api/array/chat`) serial `respondByName` calls with no deadline and
  no cancellation (`095:132-208`, `215-272`). Each call can wait behind a rotation
  `fromSnapshot` or another chat's `processInput` — the same wait chain as the incident,
  just on a different route. The 2026-11-24 gdb sample even shows `SparkArray::dispatch`
  as the stack frame holding `processInput`.

So: **the status hang is not reproducible as written, but an unbounded top layer would
create the same class of hang on `/api/chat`.** The invariants below are therefore
requirements, not suggestions.

### 5.2 Why a naive top layer is dangerous

Adding one synchronous controller call per channel multiplies the request's exposure to
`stateMu_` holds by the number of channels; adding judge LLM calls adds 2.5–21 s each.
With 4 drogon workers, four blocked chat requests reproduce the "health stops being
scheduled" transition. The aggregator itself must never do this work on the request
thread.

### 5.3 Invariants for a top-layer aggregator

| # | invariant | enforcement |
|---|---|---|
| I1 | Aggregator is a pure function; it never calls a producer, never takes a lock, never does I/O | API shape (`aggregate(span<Candidate>)`); code review |
| I2 | Per-candidate deadline and a total aggregation budget (suggest 1,500 ms; hard cap 3,000 ms) | `Candidate.deadlineMs`, `AggregatePolicy.maxCostMs`; drop late, log |
| I3 | No unbounded waits anywhere on the request path | no `future.wait()`/`mutex::lock()` without timeout; if producers run async, `wait_for` + cancel |
| I4 | Bounded candidate count and payload | `K_max=32`, 8 KB/payload; drop and count |
| I5 | Fail-open + degraded metadata | on timeout/exception return primary reply, `degraded=true`, `reason` |
| I6 | Cancellation token checked between candidates and on client disconnect | producer-owned; aggregator returns `deadline` |
| I7 | Deterministic and idempotent | stable sort + explicit tie-break; no RNG/time in ordering |
| I8 | Never increase `stateMu_` acquisitions per request | reuse existing replies; no new `respondByName` on `/api/chat` |
| I9 | Bounded observability | one JSONL line/request, ring buffer; log WARNING over budget |
| I10 | Per-channel calibration required | reject raw affinities (`score` in [0,1], `requireCalibrated`); calibration version in provenance |

### 5.4 Prototype test protocol (no production)

- Unit: the 8 gtest cases in §2.5, run in the existing gtest build (not `compile.bat`
  for the production binary).
- Replay: feed 1,000 cached `/api/chat` traces (primary reply + GNN reply + memory +
  tool outputs) to the aggregator in `shadow` mode; assert p99 aggregator time < 5 ms,
  no candidate exceeds its deadline, deterministic output on re-run.
- Fault injection: a candidate with `deadlineMs` in the past, a NaN score, a 1 MB
  payload, 100 candidates; assert drops/abstains, no exception escapes.
- Concurrency: 4 threads × 10k aggregations, assert no shared state and stable p99.
- Soak: shadow mode for 24 h on a non-production instance; assert response latency
  delta p95 < 1 % and no `degraded` from the aggregator itself.

---

## 6. Staged implementation plan

### 6.1 Stages

| stage | scope | code | runtime cost | gate to next stage | rollback |
|---|---|---|---|---|---|
| **P0 prototype** (done here) | Python reference of all rules + contract; simulator; real-data validation | `build/tmp/sparkarray_top_20261212/scripts/*` | offline only | rules reproduce; KV identity; real-data check complete | n/a |
| **P1 isolated component** | header-only `sparkarray_top_layer.hpp` + 8 gtests; no wiring | new header + test TU; no `.inc`, no `ISparkArray` change | 0 | unit + replay pass; p99 < 5 ms; deterministic | delete files |
| **P2 shadow** | `/api/chat` builds candidates from already-paid outputs (primary, sparkReply, memory, tool); aggregator runs after the reply; logs comparison; response unchanged | one call site in 116; `spark.topLayer.mode="shadow"`; JSONL sink | +0.1 ms CPU, 1 line I/O; **0 extra LLM calls** | 2 weeks of shadow: `degraded` rate < 0.1 %, abstain rate 10–30 %, no latency regression; offline evaluation shows ≥ +3 pp on a frozen labelled set | set mode `off` |
| **P3 gated** | aggregate replaces the reply when confidence/margin pass; abstain → primary | 116 + config; `mode="enabled"`, `minConfidence`, `minMargin`, `maxDisagreement` | +0.1 ms; no new calls | A/B on frozen set: paired accuracy gain CI > 0, p95 latency +<5 %, no increase in hang/degraded; RDK validation | set mode `off`/`shadow` (no store change) |
| **P4 optional judges** | add judge channels asynchronously/off-critical-path (only when utility > cost) | jobs + candidate store | 2.5–21 s per judge call (measured), never on chat path | cost model shows positive utility; timeout/cancel tests | disable channel |

### 6.2 Cost estimates

| item | estimate | basis |
|---|---|---|
| P0 | ~1 day (this round) | scripts + runs |
| P1 | 2–3 person-days | ~250 LOC header + 8 tests |
| P2 | 3–5 person-days | call site, config, JSONL, replay harness |
| P3 | ~1 week + 1 RDK validation window | gating + A/B |
| P4 | 1–2 weeks | async job plumbing per channel |
| aggregator CPU | < 1 ms at K=16, ~2 ms at K=32 | O(K log K + K²/2) |
| chat path extra calls in P2/P3 | **0** | candidates reuse existing outputs |
| judge channel (if added) | 2.5–20.9 s/call median | real panel latencies |
| current SparkArray cost (baseline) | 4 `processInput` calls per chat (3 if no exchange); 14 per `/api/array/chat`; 14r for `dispatchBig` | call-count model |

### 6.3 Recommended immediate actions (no compile this round)

1. Disable the dead variants now (`spark.gnnScheduler.perturbations=0`) — a config-only
   change that halves chat SparkArray cost with **zero** aggregation change, because the
   variants are never used. (Owner decision; not applied here.)
2. Do not enable `spark.gnnScheduler.useHistory` until the layer fan-out is renamed and
   the cost model is accepted — it silently multiplies chat cost by ~7.
3. Treat `confidence` as telemetry until it is calibrated; do not gate on it.
4. Use the simulator's §3.3 result to set expectations: with shared-state controllers
   (λ ≈ 0.85+), N=7 buys only **+0.3–1.4 pp** over one controller in the homogeneous
   case. The top-layer gain must come from **new, decorrelated channels** (tool results,
   vision, retrieval, judges), not from more controllers of the same family.
5. Run the P1 component in shadow before any gating; the hang invariants in §5.3 are
   the acceptance criteria.

---

## 7. Artifacts and reproduction

```
build/tmp/sparkarray_top_20261212/
  scripts/sa_common.py     generator, 7 aggregation rules, metrics, bootstrap
  scripts/sim_main.py      4 profiles x 5 lambda x 4 seeds x 7 N grid
  scripts/sim_extra.py     family clustering, constant panel, abstention, budget
  scripts/real_check.py    7-judge panel, balanced accuracy, DS, content precision
  scripts/analyze.py       tables + scaling fits
  results/grid.csv         3,920 rows (long format)
  results/tables.md        T1-T10 tables (source for this document)
  results/summary.json     KV identity, scaling fits, headline accuracies
  results/family.csv, constants.csv, abstain.csv, budget.csv
  results/real_*.csv, real_panel.json
  results/headline_items.npz  per-item correctness for N=7 bootstrap CIs
```

Reproduce:

```powershell
cd E:\079\v6.0Alixander\phoenix\build\tmp\sparkarray_top_20261212
E:\Anaconda\python.exe scripts\sim_main.py
E:\Anaconda\python.exe scripts\sim_extra.py
E:\Anaconda\python.exe scripts\real_check.py
E:\Anaconda\python.exe scripts\analyze.py
```

No production binary was executed; no `compile.bat`; no git commit. The only production
data read was the cached ledger/JSON under `build/tmp/panel_expanded_20261211/`.

---

## 8. References

- Krogh, A., & Vedelsby, J. (1995). Neural network ensembles, cross validation, and
  active learning. *NIPS*. (error-diversity decomposition; used in §3.4)
- Breiman, L. (2001). Random forests. *Machine Learning*. (model-agnostic voting; cited
  by the scope doc)
- Dawid, A. P., & Skene, A. M. (1979). Maximum likelihood estimation of observer error
  rates using the EM algorithm. *Applied Statistics*. (§3.3, §4.4)
- Hoeting, J. A., Madigan, D., Raftery, A. E., & Volinsky, C. T. (1999). Bayesian model
  averaging: a tutorial. *Statistical Science*. (§3.3)
- Condorcet, M. de (1785). *Essai sur l'application de l'analyse à la probabilité des
  décisions rendues à la pluralité des voix*. (independent-judge reference curve)
- Dietterich, T. G. (2000). Ensemble methods in machine learning. *MCS*. (why
  correlated errors and double faults, not N, determine the gain)
- Phoenix internal: `doc/v8.0/sparkarray_scopes.md`,
  `doc/sparkarray_transformer_ensemble_and_gguf.md`,
  `doc/v10.1/system_status_hang.md`, `doc/v10.1/model_panel_expanded_20261211.md`,
  `doc/v10.1/judge_factorial_20261209.md`.

---

## Appendix A. Code reference map

| topic | location |
|---|---|
| SparkArray class | `main_hub_parts/095_class_sparkarray.inc` |
| layer build / dispatch / variants / exchange | `095:44-61`, `85-208`, `215-272` |
| aggregation (argmax affinity) | `095:326-491` |
| history bound | `095:493-504` |
| `sparkArrayScopeEnabled` | `094:11-25` |
| chat invocation ×2 | `116:2329-2354`, `3234-3258` |
| `sparkTransformerCandidates` injection | `116:6186-6197` |
| array endpoint / bigRounds / scopes | `116:6024-6233` |
| layers route | `116:6607-6628` |
| pool construction (shared KVM/graph, inferMP) | `089:40-63` |
| in-process respond | `089:170-179`, `087:11-13` |
| `processInput` lock scope | `065:519-520` |
| status fix | `065:923-934`, `065:1026-1033`, `116:6654-6722` |
| inference pool timeout | `081`, `090:31-68` |
| config | `config/phoenix.json` → `spark.*`, `main.sparkNumAI`, `frontend_server.httpThreads` |

## Appendix B. Simulator rule definitions

- **Majority**: unweighted vote share > 0.5.
- **Inverse variance**: `w_j = 1/(p̂_j(1−p̂_j))`, Laplace-smoothed `p̂` from calibration.
- **Log-odds / reliability**: `w_j = max(0, log(p̂_j/(1−p̂_j)))`.
- **Dawid-Skene EM**: per-annotator sensitivity/specificity, prior π, majority
  initialization, 200 iterations, smoothing 0.5; missing votes skipped.
- **BMA**: per-expert accuracy with Beta(1,1) posterior; expert weights ∝ Beta-binomial
  marginal likelihood; predictive `P(y|x) ∝ Σ_j π_j P(x_j|y,M_j)`.
- **Stacking**: L2 logistic regression on votes + mean + entropy, 5-fold CV over the
  calibration split to pick the regularization, refit on all calibration.
- **Top layer**: log-odds weights; weighted vote share; abstain when weighted
  disagreement > τ (τ calibrated on train to maximize utility with fallback to the
  best-calibrated channel); cost accounting and deterministic tie-break per §2.3.
