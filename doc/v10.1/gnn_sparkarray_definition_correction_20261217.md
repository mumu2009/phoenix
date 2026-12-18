# GNN 与 SparkArray：原始定义、当前漂移与纠正（2026-12-17）

**Status:** definition-correction note; read-only review + documentation. No production
code/config change, no commit, production 5096 untouched.

## 0. User's original definitions (authoritative)

- **GNN** — the graph/outline module whose purpose is to **regulate AI generation and form
  outline consciousness** (大纲意识). It supplies a long-lived graph context / outline /
  generation constraints that guide the Transformer; it is **not** a retrieval corpus and
  **not** the SparkArray controller cluster.
- **SparkArray** — originally a **cluster of simulated instances** (`RuntimeState`
  controllers) used to increase intelligence; after the microservice update it was used as
  a **parallel/voting layer across modules** (chat / consensus / evaluate) to improve
  performance. See `doc/v8.0/sparkarray_scopes.md`: random-forest-style ensemble voting,
  controller pool, stateless voting layer.
- **Relationship** — GNN (graph/outline/generation regulation) and SparkArray (instance
  cluster / voting) are two different components. SparkArray's `gnnScheduler` consumes the
  GNN's `graphResult` / `gnnHint` / outline. The GNN is not SparkArray's retriever;
  SparkArray is not the GNN's controller pool.

## 1. Evidence from docs and code

- `doc/algorithm/algorithm.md:5-9`: GNN does graph-structure retrieval, relation activation
  and semantic cue aggregation; Transformer does sequence reasoning/generation; the two are
  bridged by graph-context text and graph embeddings. This is **graph context**, not a
  document/corpus retriever.
- `doc/v7.0/mission_layer.md` §5.7: GNN outline is built by
  `GatewayServer::buildMissionOutline(goal)` from the long-lived meme graph; it is injected
  as RAG `context_units`; empty graph degrades gracefully. That is the generation-regulation
  / outline-consciousness role.
- `doc/v10.1/gnn_to_multimodal_port.md`: many GNN-era ideas are **outline-only**; do not
  port them into multimodal association. The doc explicitly says GNN is a guide, not the
  final reply generator.
- `doc/v10.1/arch_backlog.md` A9: the current GNN outline has `outline_items` Δ=0 and
  `outline_overlap` **0.0** with the goal. This is the real GNN-outline quality problem,
  not a "GNN retrieval inert" problem.
- `doc/v8.0/sparkarray_scopes.md`: SparkArray is random-forest-style ensemble voting; the
  controller pool; v8.0 scopes chat/consensus/evaluate; v8.3 "主体交流" exchange.
- `main_hub_parts/095_class_sparkarray.inc`: `rfInstances/numAI` defaults to 7 controllers;
  `dispatch` uses `layers_` or only `layers_[0]` when `multiLayer` is false;
  `aggregateResults` computes `tokenVotes`, but since v8.3 returns `bestReply` selected by
  **affinity** (the synthesis exchange), with token votes only in annotation/topTokens.
- `main_hub_parts/116_section_tail.inc`: chat passes `useHistory=false` (one controller),
  `perturbations=0` (the two variants are now disabled/dead), `exchangeRounds=2`;
  `sparkReply` is injected into `graphContext`; `spark.scopes` defaults to `["all"]`.

## 2. Current drift (what changed)

1. v8.3 "主体交流" replaced the original token-vote / deletion aggregate with an
   **affinity-selected synthesis reply**; token votes survive only as annotation/topTokens.
   The chat path then injects `sparkReply` into `graphContext`.
2. `useHistory=false` makes `/api/chat` use **one** controller, not the seven-instance
   cluster; `perturbations=0` removes the two variant replies (they were dead anyway).
   GNN+Transformer joint weighting is only active on `/api/array/chat`; on `/api/chat` the
   token/RF/confidence fields only fill annotations.
3. The "top-layer" owner hypothesis (`doc/v10.1/sparkarray_top_layer_20261212.md`,
   `sparkarray_round2_20261212.md`) is a **later hypothesis** — one aggregator over all
   channels, not per-domain reply voting. It is not the original SparkArray definition. The
   P1/P2/P3 research (small LLM judges, retrieval channels, typed-channel aggregator)
   followed this later hypothesis.
4. The shadow-window "GNN retrieval inert" result (44/44 abstentions; 7/7 identical
   replies/affinity) is **mis-scoped**: an empty graph / retrieval corpus was fed to the
   SparkArray controllers, which are the cluster, not the GNN outline. The controllers'
   abstention is consistent with a missing/empty GNN outline; it is not evidence that the
   GNN is a broken retriever, because the GNN is not a retriever.
5. The "GNN controllers" naming in the SparkArray docs conflates the SparkArray
   `RuntimeState` cluster with the GNN (graph/outline) module.

## 3. Correction plan

- Relabel/pause the top-layer P3; the P1/P2 artifacts remain a **separate hypothesis**, not
  the original SparkArray. P1 merge stays held; no production change.
- Restore/measure the original definitions in a non-production worktree:
  1. **GNN**: outline/regulation. Compare GNN outline ON/OFF, measure outline quality/goal
     overlap (A9: fix `buildMissionOutline` seed/quality), and generation regulation /
     outline adherence; use the local graph; no production.
  2. **SparkArray**: 7-controller cluster vs 1 controller; vote/ensemble vs affinity-argmax;
     exchange; the microservice scopes (chat/consensus/evaluate); restore real voting
     semantics if the user wants the original behavior; measure.
  3. **Shadow window**: isolated-worktree controlled interventions (GNN outline ON/OFF,
     SparkArray 7 vs 1, vote vs affinity, scopes); no production; primary coherence and
     verify availability remain open.
- Documentation: this note; mark the top-layer/round2 docs as a later hypothesis; correct
  the "GNN controllers" terminology; the user's original definitions take precedence.

## 4. Open questions

- Should the top-layer hypothesis continue as a separate experiment? The original
  SparkArray cluster/vote is the authority.
- GNN outline quality (A9) and how to measure "outline consciousness".
- SparkArray: `aggregateResults` vote vs affinity, v8.3 exchange, microservice scopes;
  restore/measure in a candidate.
