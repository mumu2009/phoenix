# Capability Roadmap — 0–3 Month Competitive Window (v10.1)

> **Status: doc-only.** No product source changed, no build run (`compile.bat` /
> `compile_next.bat` / gtest), no git action, no production process touched. This is a
> planning document written from already-recorded evidence, not a new experiment.
>
> Evidence cut: 2026-11-22 ~13:00 (+08:00). Read for this document:
> `STATE_2026-11-21_2155.md`, `io_signal_matrix_design.md`, `io_decomposition_design.md`,
> `audio_env_decomp_wiring.md`, `append_before_tip_impl.md`, `matrix_vsync_audit.md`,
> `video_segmentation_corrected.md`, `lnn_fair_evaluation.md`, `arch_backlog.md`,
> `rsi_readiness.md`, `paper_library.json` (182 entries), plus the two companion rounds
> `audio_env_decomposer_4class.md` and `io_image_head_wiring.md` because the task's proven
> facts depend on them.
>
> **One-line thesis.** The proven asset is not "a richer representation of the world". It is
> **one delivery channel that works (rows at the generation tip)** plus **three cheap, decodable
> specialists (image head, audio environment/command decomposer, corrected 4096 matrix extractor)**.
> The shortest path to something a user notices is to wrap those in retrieval / verification
> features and measure them on **1k–2k real samples**, not to train a bigger encoder or add a
> fourth representation layer.

---

## 0. Executive summary

### 0.1 What is actually proven (use these numbers, not older ones)

| # | Proven fact | Exact evidence | Source |
|---|---|---|---|
| **P1** | **Rows placed immediately before the generation tip carry decodable content.** | Rows-only gold **55.0%** (K=16) / **46.0%** (K=8) vs **0/100** for `no_units`, `shuffled`, `zero` and `random_scaled`; overall gold **77.5% / 71.5%** vs 50.0% no-units. Pre-registered G1 **+38.0 / +28.0 pp** (CI lower >0), G4 **+55.0 / +46.0 pp**. At production norm 0.55: rows-only **53.0% / 46.0%**, gold_scaled − shuffled **+37.0 / +28.0 pp**. Mechanism = recency copying, not reasoning. | `append_before_tip_impl.md` §5.0, §5.3.1 |
| **P2** | **The trained 128→128 image head improves concept retrieval by +5.75 pp top-1 / +6.0 pp top-5.** | 2,000 held-out, 200 classes: baseline 0.321 → head 0.3785 top-1; 0.563 → 0.623 top-5. Deployed contract head: +5.60 pp. The head is implemented in `video_model.cpp`, default OFF, 9/9 targeted tests. | `io_image_head_wiring.md` §1.2, §4 |
| **P3** | **The audio environment decomposer is real and the 4-class model separates command words from music hallucinations.** | 3-class held-out **0.6248057635259218** reproduced exactly in C++ (7,079 frames, argmax agreement 1.0). 4-class: FSC command recall **0.8241** (7,948 frames); word score true **0.70253** vs music **0.41440**, Δ **0.2881** [0.2184, 0.3579], p=1.6e−34; gate 0.50 keeps **89.9%** true words and suppresses **75.9%** music words. Model is **880 B**, **0.196 ms / 40 ms frame**. | `audio_env_decomp_wiring.md` §3.1; `audio_env_decomposer_4class.md` §2 |
| **P4** | **The 4096 video-matrix duplicate-frame bug is fixed and the corrected extraction has real frames.** | Legacy `matrix_T8_40`: **83.75%** duplicates (1.30 distinct/8). Corrected `-vsync 0`: **0.00%** (8.00/8), 625 s @ 1.95 s/frame. Provenance: cached rows match the legacy decode at cos **1.000000**. Corrected 4096 has **2.06×** the boundary contrast of 128-d (B/I 7.44 vs 3.61). | `matrix_vsync_audit.md` §0, §3.1, §4.6 |
| **P5** | **The video "meaning-segmentation PASS" is retracted; the corrected result is 3/5 FAIL on both sets.** | Pooled B/I **1.330 / 1.172** (<2.0), Jaccard **0.825 / 0.805**, distinct top-1 **0.257 / 0.357** (<0.70), G **0.211 / 0.251**, segments exactly **5.00** (fixed top-gap rule). Hub dominance corrected **0.933 / 0.820**; aggregation does not reduce dominance. The legacy 4/5 PASS (B/I 147, Jaccard 0.982, distinct 0.798) was measured on ~75% duplicate frames. | `video_segmentation_corrected.md` §0, §3, §5 |
| **P6** | **The current evaluation cannot see a real effect, and the last rows A/B never delivered rows.** | n=24 mission A/B: MDE **0.83 rubric / 1,508 chars**; observed score Δ **+0.375** CI [−0.083, +0.875] p=0.5488. A comment-only self-mod no-op scored **0.80** against a **0.75** threshold (`targetΔ ≡ 0.0`). The formal 3-rep rows A/B made **70/70** LLM calls on the text path with **0** `context_units_used` lines. | `arch_backlog.md` §0.1, §1; `rsi_readiness.md` §0 |
| **P7** | **The image head is not visible in the live product path.** | A read-only `POST /vision/analyze` on live :5081 returns `model="ijepa_vith14_1k"`, `backend="fallback"`, `embeddingDim=0`, no `imageHead`; the frontend child does not apply `jepa.image.variant`, while the gateway image bridge defaults to `video-encoder`. | `io_image_head_wiring.md` §5.1 |

> **P1 caveat — do not overclaim a clean gate.** The frozen 5-arm gate is mechanically
> **FAIL**: G2 (`zero − no_units` within ±5 pp) failed at **−23 / −21 pp** because raw zero
> rows are far outside the token-embedding distribution. G1 (gold vs shuffled), G3
> (provenance) and G4 (rows-only replication) passed, and the pre-registered exploratory
> 0.55 arm preserves the content effect. The mechanical label is "position-not-neutral", not
> "the row channel is dead". Every product claim in this roadmap therefore uses a
> **norm-matched** random control (0.55), not a raw zero.

### 0.2 What is retracted or must not be quoted as clean data

| # | Retracted / limited claim | Why | Replacement number |
|---|---|---|---|
| R1 | Video meaning-segmentation **4/5 PASS** (B/I 147, Jaccard 0.982, distinct 0.798) | measured on ~75% duplicate frames + private per-clip vocabulary | **3/5 FAIL**, B/I 1.33/1.17, Jaccard 0.825/0.805, distinct 0.257/0.357 |
| R2 | "4096 T=8 has no boundaries" / dominance 0.988 | the boundary statistic was interior JS ≡ 0 from identical frames | corrected B/I **7.44** (128: 3.61), dominance **0.9469** (128: 0.9625) |
| R3 | "LNN is 170× worse; identity MSE 0.00095" | identity error ≈0 because frames were copies | corrected identity **0.0999**, LTC **0.4409**, ridge **0.299**; **verdict NOT SUPPORTED survives** |
| R4 | "Rows reached the model but gave no quality benefit" | 70/70 text-path calls, 0 delivered rows | "rows were **not delivered** in that A/B"; quality was never tested there |
| R5 | "A4 projector trained on 320 pairs" | ~**52** effective distinct target rows; `informative:false` | corrected fit: centred cos **0.273**, residual R² **−0.028**, still fails its own gate |
| R6 | "The image head is wired to a consumer" | default OFF; live endpoint returns dim 0 | it is **wired in code**, not **enabled in product** |
| R7 | "88.7% of transitions are redundant" | duplicate-frame artifact | corrected **34.5%** shared / **22.9%** per-clip |
| R8 | "4096 matrix extractor validated, cos 1.000000" | that was an image-level check, not video | video path had the `-vsync 0` bug; now fixed (P4) |

### 0.3 The top-5 (shortest path from proven to user-noticeable)

| Rank | Idea | Cost | User-visible outcome | Decision metric |
|---|---|---|---|---|
| **1** | **I1 — Tip-channel retrieval v0: RAG over rows** | **1 week** CPU | "Ask your documents"; answers grounded in retrieved rows with fewer prompt tokens | rows-RAG ≥ text-RAG **+5 pp EM**, or equal EM at **−20% tokens** |
| **2** | **I3 — Image-head consumer v0** | **1 day** | Visual search gets the measured **+5.75 pp** top-1 instead of a dim-0 endpoint | +5 pp top-1 on 1k images, p95 ≤1.1× |
| **3** | **I4 — Audio command understanding v0** | **1 week** | 6-command voice control ("lights on/off", "stop", "louder", "next", "status") | ≥85% intent, ≤10% false accepts, p95 <1 s |
| **4** | **I8 — Cross-modal agreement ⇒ confidence** | **1 week** | "It asks when it is unsure" instead of a confident wrong answer | +5 pp precision at 80% coverage; lower AURC |
| **5** | **I12 — 1k–2k real-sample capability bench** | **1 week** | Every later claim becomes powered and comparable | MDE ≤0.3 rubric / 500 chars at n≤1k |

**The one named direction not in the top-5 is video segment-level states (Idea 6).** Its
corrected study is **3/5 FAIL**, and its next honest step is a GPU-day data collection
(H2, T=32/64 with known boundaries), not a 1-week CPU experiment. It is ranked #6 and is the
first GPU-day buy.

### 0.4 Roadmap at a glance (within the 0–3 month window)

| Window | Ship / decide | Parallel work |
|---|---|---|
| **Weeks 0–1** | Image head ON in an isolated profile (I3); structured-output steering probe (I2); audio gate advisory (I5); start the experiment ledger (I13) | Capability bench design (I12) |
| **Weeks 1–3** | First RAG-over-rows result (I1); bench v1 with 1k real samples (I12) | Audio command data collection (I4) |
| **Weeks 3–8** | Audio command v0 (I4); cross-modal confidence (I8); A4 projector at 2k pairs (I11); video segment-state compression (I6) | H2 long-video extraction, 1 GPU-day (I7) |
| **Weeks 8–12** | Media row bank / media RAG (I10); decide representation-first vs verifier-first (Contrarian C1) | Re-run segmentation/world-model on H2; write the negative/positive close-out |

### 0.5 Decision rules (apply to every idea)

1. **Mechanism gate before quality.** A row/audio/image experiment is invalid unless the
   mechanism counter proves delivery (`context_units_used ≥ K`, `skipped=0`,
   `unit_position="tip"`, `unit_tip_repeated=1`) or the model is actually armed
   (`imageHead.applied > 0`). The 70/70 text-path incident is the reason.
2. **Norm-matched control, not raw zero.** Any tip-row experiment includes a
   `random_scaled` arm at the production norm 0.55. Contentless 0.55 rows are as destructive
   as zeros (**−21 pp** vs no-units); comparing only against "no rows" can mistake a
   regression for a content effect.
3. **Pre-register n and MDE before the first run.** Paired CI (Newcombe / bootstrap) and
   exact sign test; a point estimate is not a decision.
4. **A negative result closes the question.** Every idea below has an explicit kill
   criterion. "Run more reps" is not a follow-up unless the MDE calculation says so.
5. **One variable per window, isolated profile, isolated port.** No production binary,
   config default, or live process is touched by any of these experiments.

---

## 1. Evidence base and cost tiers

### 1.1 Three readings of the evidence

1. **The delivery channel is the asset, not the representation.** The same rows that were
   invisible when prepended become decodable at the tip: 0/100 → 46–55/100. The model is a
   recency copy machine; a single-token answer copies cleanly, a multi-token answer copies
   only the final token. This is a *channel* property (placement + norm), not evidence of
   understanding.
2. **The specialists are cheap and already decodable.** A 128→128 head costs 16,512 MACs and
   buys +5.75 pp; an 880-byte audio model runs at 0.196 ms/frame and separates command words
   at 0.703 vs 0.414; the corrected matrix extractor produces real frames at 1.95 s/frame.
   None of these needs a bigger encoder.
3. **The consumer is missing.** The image head is default-off; text-meme rows are 128-d and
   are dropped because `send128=false`; the last quality A/B never delivered rows; the
   segmentation "consumer" (world model) has never been fed a clean state; the live
   `/vision/analyze` returns a zero-dim vector. The bottleneck is product wiring and
   measurement, not model capacity.

### 1.2 Cost tiers used below

| Tier | Meaning | Compute | Examples |
|---|---|---|---|
| **D** | ≤1 dev-day, no new corpus | ≤2 h CPU | image-head arm, structured-output probe, audio gate replay, row-perturbation confidence |
| **W** | ≤1 dev-week, CPU-only | ≤8 h CPU + data assembly | RAG-over-rows, audio command v0, cross-modal confidence, 1k bench, 2k-pair projector |
| **G** | GPU-days, new extraction | 1–2 GPU-days | H2 long video, media row bank, 20k-pair projector |

No idea in this roadmap requires 0.1 B-sample encoder pretraining. That remains a "do not
buy" until a consumer and a metric exist (`rsi_readiness.md` §5.2).

---

## 2. Ideas

Each idea has the same six fields: **idea / why now / what to measure / minimum viable
experiment (MVE) / expected payoff / failure mode**. Cost tier and dependencies are in the
heading.

---

### I1 — Tip-channel retrieval v0: RAG over rows (text)  **[W, 1 week]**

**Idea.** Build a row bank from 500–1,000 real text chunks (the hidden state at the chunk's
final position), retrieve top-K by centered cosine, and place those rows immediately before
the generation tip (`unit_position="tip"`, K=8/16, norm 0.55). Answer questions from the
retrieved rows, with text-RAG, both, and no-retrieval as controls. This is the first
end-to-end use of the one channel that is proven to carry content.

**Why now.** P1 is the strongest positive causal result in the current stack: rows-only gold
55.0%/46.0% vs 0/100 for every control, overall +38.0/+28.0 pp, and the production norm 0.55
preserves it (53.0%/46.0%). The previous rows A/B failed because rows never reached the
server (P6); the tip seam now reproduces the rig construction. Retrieval is the natural
consumer: position matters for long context
([Lost in the Middle, arXiv:2307.03172](https://arxiv.org/abs/2307.03172),
[Lost in the Evidence?, arXiv:2605.27105](https://arxiv.org/abs/2605.27105)), and dense
retrieval is a solved indexing problem
([DPR, arXiv:2004.04906](https://arxiv.org/abs/2004.04906)) within the RAG framing
([RAG, arXiv:2005.11401](https://arxiv.org/abs/2005.11401)). Those papers say retrieval
helps; our open question is whether **rows** retrieve as well as **text chunks** at lower
token cost.

**What to measure.** Exact match / token F1 on 500 held-out questions whose gold passage is
in the bank; retrieval recall@8 and MRR; answer-contains-retrieved-token rate (copy vs
synthesis); prompt tokens and p95 latency; hallucination rate on 100 unanswerable questions.
Arms: no retrieval, text-RAG, rows-RAG, both. Pre-register K=8 and K=16.

**Minimum viable experiment.** 1,000 chunks from real project docs, disjoint from eval
questions. Capture each chunk's final hidden row once (offline, no product change). Index
with mean-centered cosine (raw 4096 cosine is saturated: raw 0.99 vs centred 0.82 on the
corrected cache). 4 arms × 500 questions × 2 K, temp 0, same 0.55 norm, patched units2
server on an isolated port. Include a 20-question **positive control** with answer-state rows
(the A2 construction) to prove the harness reproduces the +26.5 pp effect; if the positive
control fails, the experiment is invalid, not negative. Gate: `EM(rows-RAG) − EM(text-RAG) ≥
+5 pp` with paired CI lower >0, **or** equal EM with **≥20% fewer tokens**; mechanism counter
≥95% requests with `context_units_used=K`, `skipped=0`. Cost: 1 week CPU (1k row captures +
4k short generations).

**Expected payoff.** The first user-noticeable "ask your documents" feature built on the
proven channel; if rows-RAG wins, a retrieval modality that avoids re-sending long text
chunks; if it ties, rows become a cheap re-rank/format channel (I2).

**Failure mode.** Rows are recency copying, not facts: multi-token answers copy only the
final token, so rows-RAG may answer with the retrieved phrase but not reason over it. The
proven rows are **answer-state** hidden rows; a document-chunk row is a different
distribution, so the positive control above is mandatory and a negative result for document
rows does not erase the A2 effect. Raw cosine is dominated by a common mean direction, so
the index must be centered or it returns near-duplicates. **Kill criterion:** if rows-RAG ≤
text-RAG on 500 questions, close "rows as knowledge"; keep rows for format/steering and move
the budget to I3/I4/I8.

---

### I2 — Tip-channel structured-output steering  **[D, 1 day]**

**Idea.** Use the proven copy channel for what copying is actually good at: output format.
Place rows that are the hidden state of a **valid target-format answer** (JSON object,
markdown table, citation line) at the tip, and measure whether the model reproduces the
format skeleton more reliably than a prompt-only instruction.

**Why now.** P1 shows the model copies the row's content when the row is adjacent to the
generation position; the mechanism is recency copying, not semantic use. That makes format
the honest product use: a format skeleton is exactly a short, local, copyable pattern.
Position sensitivity is documented
([Lost in the Middle, arXiv:2307.03172](https://arxiv.org/abs/2307.03172)); our contribution
is that the row channel is a *stronger* position than a text instruction, measured with a
norm-matched control.

**What to measure.** Valid-JSON rate (parse success), field-level exact match, parse-fail
count, token cost, and cross-template generalization (train rows from template A, test
template B). Also measure whether the content is right or only the skeleton.

**Minimum viable experiment.** 200 prompts × 4 arms (`no rows`, `text instruction`,
`gold-format rows at tip`, `shuffled-format rows at tip`), temp 0, two formats (JSON object,
markdown table), K=8. Gate: **+15 pp valid-format** over prompt-only with parse-fail <1%;
shuffled-format rows must not help (otherwise the effect is position, not content). Cost:
1 day CPU; no new data.

**Expected payoff.** Fewer broken tool calls and parse failures in mission/tool use; a
control channel that does not require the rows to "understand" anything. This is the
cheapest user-visible reliability win in the roadmap.

**Failure mode.** Only the final token is copied, so the skeleton appears but the fields are
wrong; the model may already be near ceiling on JSON, leaving no headroom. **Kill
criterion:** <10 pp valid-format gain, or shuffled-format rows give the same gain → drop.

---

### I3 — Image-head consumer v0  **[D, 1 day]**

**Idea.** Arm the already-written `io.imageHead` in a research profile (variant pinned to
`video-encoder`), use an **isolated ConceptMatrix store**, expose the head-space embedding
through `/vision/analyze`, and measure 1k-image retrieval plus 200 real "find similar"
queries. This converts a verified +5.75 pp artifact into a visible product behavior.

**Why now.** P2: +5.75 pp top-1 (0.321 → 0.3785) and +6.0 pp top-5 on 2,000 held-out,
200 classes; the deployed contract head gives +5.60 pp. The code is implemented, 9/9
targeted tests pass, and the flag is default OFF. P7: the live endpoint currently returns
`embeddingDim=0`, so the measured gain is invisible to users today. Frozen-encoder + small
head is the established pattern
([CLIP, arXiv:2103.00020](https://arxiv.org/abs/2103.00020),
[LLaVA, arXiv:2304.08485](https://arxiv.org/abs/2304.08485),
[BLIP-2, arXiv:2301.12597](https://arxiv.org/abs/2301.12597)).

**What to measure.** 1-NN top-1 / 5-NN top-5 on **1,000** held-out images (not the 60-image
smoke set), closed-set and open-set; p50/p95 latency; determinism (same vector on repeat);
ConceptMatrix prototype drift; and 200 real retrieval queries scored by a human or a
pre-registered proxy. Report the head's cosine to the baseline output.

**Minimum viable experiment.** Isolated sidecar `--frontend-only=1` on :5102 with its own
`runtime_store`, `JEPA_IMAGE_VARIANT=video-encoder`, `AI_IMAGE_HEAD_ENABLED=0/1`, same 1k
images. Gate: **+5 pp top-1** on 1k, p95 ≤1.1× the off arm, deterministic outputs, and
`applied=1..N` with `skipped=0`. Cost: 1 day (the sidecar build recipe already exists).

**Expected payoff.** A retrieval improvement of roughly +18% relative (5.75/32.1) on the
image path, visible as better visual search / memory recall. It is the first consumer for
the trained head and it fixes the "the endpoint returns dim 0" observability hole.

**Failure mode.** Domain shift (Tiny-ImageNet 64→224 PIL resize vs runtime
`cv::resize(INTER_LINEAR)`) shrinks the gain; the 60-image E2E delta was only +2/60.
Arming the head against an existing persistent ConceptMatrix mixes baseline-space and
head-space prototypes; use an isolated store or clear it. The decoder was trained on the
baseline space, so **do not** claim image generation. It is a **concept-retrieval metric,
not a downstream-behaviour claim**: a +5.75 pp k-NN gain does not by itself prove the agent
answers better. **Kill criterion:** <3 pp top-1 on 1k, or a p95 regression >20% → keep the
flag off and fix preprocessing first.

---

### I4 — Audio command understanding v0  **[W, 1 week + data]**

**Idea.** Turn the 4-class `command_speech` decomposer + ASR word spans + the 0.50 gate into
6–10 actionable voice commands ("turn on/off lights", "stop", "louder", "next", "repeat",
"status") wired to mission/assistant actions. The audio model becomes a product input, not a
demo classifier.

**Why now.** P3: 4-class command recall **0.8241**; word separation **0.703 vs 0.414**,
Δ 0.288 [0.218, 0.358], p=1.6e−34; at the 0.50 gate, **89.9%** of true words kept and
**75.9%** of music hallucinations suppressed; the model is 880 B and the front-end is
0.196 ms / 40 ms frame. ASR word spans are now 100% covered (79/79) by `phoenix.asr.v1`.
ASR and audio classification are mature enough to treat as components
([wav2vec 2.0, arXiv:2006.11477](https://arxiv.org/abs/2006.11477),
[Whisper, arXiv:2212.04356](https://arxiv.org/abs/2212.04356),
[AST, arXiv:2104.01778](https://arxiv.org/abs/2104.01778)); open-world sound events are the
caution case
([Open World SED, arXiv:2605.03934](https://arxiv.org/abs/2605.03934)).

**What to measure.** Intent accuracy on **500 real utterances** (200 FSC test + 300 newly
collected, ≥10 speakers, 3 noise conditions); false-accept rate on 200 music/noise clips;
per-command confusion; end-to-end latency (capture → action); word-gate on/off; WER
contribution. The 4-class model's MUSAN accuracy is 0.4369 (3-class-equivalent 0.6059), so
report both the intent metric and the env-class metric, not one as a proxy for the other.

**Minimum viable experiment.** Collect 300 utterances for 6 commands (50 each) with a phone
or laptop mic, clean + 10 dB + 0 dB noise. Build a small intent classifier on top of
(gate → ASR words → command embedding/keyword), 4 arms (ASR only, gate only, gate+ASR,
gate+ASR+env), evaluate on all 500. Gate: **≥85% intent**, **≤10% false accepts** on
music/noise, p95 **<1 s**. Cost: 1 week; CPU only after collection.

**Expected payoff.** A user-noticeable voice-control loop that exercises the decomposer in
a product path rather than on four demo clips. It also creates the first real "audio
command" dataset the project owns.

**Failure mode.** The env class is not intent: `command_speech` says "this is a short
command", not "which command"; 24% of music words still pass 0.50; falsetto/vocals-heavy
music scores high; the live Vosk path is type-checked only (spans contract tested with CTC
words). **Kill criterion:** intent <70% or false accepts >20% → ship the gate as advisory
only (I5), do not wire commands.

---

### I5 — Audio-env decomposer as an ASR hallucination filter (advisory)  **[D, 1 day]**

**Idea.** Use the 0.50 gate to mark and optionally suppress likely-hallucinated ASR words in
always-on audio, but never delete the raw words: write `suppressedWords`, keep `envStats`,
and keep the flag default OFF until a product profile opts in.

**Why now.** Same P3 numbers, and a concrete failure that is already fixed: the previous
3-class gate suppressed **100%** of true words (0/12 kept) because true commands scored
0.163 vs music 0.243; the 4-class model flips the sign (true 0.703 vs music 0.414) and at
0.50 keeps 89.9%/suppresses 75.9%. This is the cheapest product value from the audio work
and it is already wired behind `io.decomp.audioEnv.enabled=false`. ASR hallucinations are a
known failure mode of speech models
([Whisper, arXiv:2212.04356](https://arxiv.org/abs/2212.04356)); a lightweight acoustic
advisory is the right layer to catch them.

**What to measure.** Hallucinated-word rate on 200 music/noise clips; true-word retention on
200 speech clips; downstream mission text corruption (does a suppressed hallucination
change the mission answer?); false-suppression rate; latency.

**Minimum viable experiment.** Replay 400 clips through `applyAudioEnvToUnit` (already
built) and compare raw vs gated transcripts. Gate: **≥70% hallucination reduction** at
**≥90% true-word retention**, no downstream mission regression on 50 tasks. Cost: 1 day CPU.

**Expected payoff.** Fewer phantom commands / cleaner transcripts in noisy rooms, with a
measurable knob and no risk to real speech (advisory only).

**Failure mode.** 24% of music words still pass at 0.50; falsetto/vocals can score high;
the gate score is a 36-feature log-mel logistic model, not a speech/non-speech detector.
**Kill criterion:** true-word retention <85% → keep advisory and do not wire it as a
deletion filter.

---

### I6 — Video segment-level states for the world model  **[W, 1 week CPU; G if re-extracting]**

**Idea.** Stop claiming "meaning segmentation". Use the corrected top-gap segmentation
(5 segments/clip) as a **state compressor**: segment mean rows (128-d or 4096-d) become
`z_t` for `LatentTransitionModel` / ActiveInference, and measure whether they help memory,
rollout, and a downstream "where/when" question — not whether they "find meaning".

**Why now.** P5: segmentation is **3/5 FAIL** (B/I 1.33/1.17; distinct 0.257/0.357), but
compression/Jaccard/G pass (5.00 segments; Jaccard 0.825/0.805; G 0.211/0.251). P4: the
corrected 4096 matrix has **2.06×** the boundary contrast of 128 (7.44 vs 3.61) and higher
within-segment coherence (0.8375). `matrix_vsync_audit.md` §4.5 /
`lnn_fair_evaluation.md`: identity is the strongest next-frame predictor (0.0999 vs LTC
0.4409), so the honest use is compression, not prediction. World-model literature uses
exactly this kind of compressed latent state
([World Models, arXiv:1803.10122](https://arxiv.org/abs/1803.10122),
[Dreamer, arXiv:1912.01603](https://arxiv.org/abs/1912.01603),
[DreamerV3, arXiv:2301.04104](https://arxiv.org/abs/2301.04104),
[latent dynamics, arXiv:1811.04551](https://arxiv.org/abs/1811.04551)).

**What to measure.** Compression ratio (frames per state); rollout MSE/R² vs identity, mean,
and fixed-window baselines; ARI/NMI for scene separability; time-arrow accuracy; downstream
answer accuracy on 200 held-out "what happens next / where" questions; cost per state.

**Minimum viable experiment.** Use the corrected caches (no new extraction): 60 HMDB clips at
T=8/16 and the 40×8 corrected 4096 matrix. Build 5 segment states; 3 baselines (frame mean,
fixed window w=4, identity). Gate: segment state **≤ frame mean on rollout** and **≥10%
better ARI/NMI** at equal or better compression; otherwise report it as compression-only.
Cost: 1 week CPU (the caches exist; 128-d is cheap, 4096 is 1.95 s/frame only if re-extracted).

**Expected payoff.** A 16→5 state compression (~3.2×) with Jaccard 0.825 for long-horizon
memory, and a legitimate world-model input that does not overclaim segmentation. This is the
only route by which video enters `z_t` without another retraction.

**Failure mode.** Identity already wins rollout at T=8; the 5-segment count is a fixed
top-gap rule (exactly 5 per clip), not adaptive meaning; the corrected 4096 still has high
dominance (0.947 vs 0.963) and only −1.6% reduction. **Kill criterion:** segment state does
not beat frame mean on rollout or ARI → close the world-model link, keep segments as
retrieval keys only.

---

### I7 — H2: long / dynamic video protocol with known boundaries  **[G, 1–2 GPU-days]**

**Idea.** Build T=32/64 clips by concatenating HMDB segments with 3 known boundaries per clip
(or use real scene cuts if available), re-extract with `-vsync 0`, pre-register boundary
recall/precision/B/I/G, and re-test segmentation + hub dominance. This is the data asset
that decides whether video states are usable at all.

**Why now.** P5 says the FAIL is on single-action 2 s clips and that H2 is a prerequisite
before any further meaning-segmentation claim. P4 says the old 4096 caches were 83.75%
duplicates and the corrected ones have real boundaries. `rsi_readiness.md` §5.1 estimates
300 clips × 64 frames ≈ **1 GPU-day** for 4096 extraction; that is the only GPU purchase
that converts an undecidable question into a decided one. Long-video representation is an
active area
([TimeSformer, arXiv:2102.05095](https://arxiv.org/abs/2102.05095),
[ViViT, arXiv:2103.15691](https://arxiv.org/abs/2103.15691),
[SlowFast, arXiv:1812.03982](https://arxiv.org/abs/1812.03982),
[video survey, arXiv:2603.17840](https://arxiv.org/abs/2603.17840)).

**What to measure.** Boundary recall ≥0.70 / precision ≥0.60; pooled B/I ≥2.0; G ≥0.10;
dominance drop ≥20% with bootstrap CI lower ≥20%; distinct top-1 ≥0.70; duplicate fraction
<2% (hard gate); and the A4/media-row yield (distinct 4096 rows).

**Minimum viable experiment.** 300 clips × 64 frames at 336 px, `-vsync 0`, duplicate audit;
3 boundaries/clip; 60 held-out; two representations (128 live, 4096 matrix). Pre-register
before extraction. Cost: 1–2 GPU-days + CPU analysis.

**Expected payoff.** A one-time verdict on video states; 19.2k real frame rows for the A4
projector (I11) and the media row bank (I10); a clean dataset for any future segmentation
claim.

**Failure mode.** G still <0 → segmentation is a compression tool, not a prediction source;
stop tuning G. The concatenation boundaries are "action A→B", not real scene semantics; if
the duplicate audit is >2%, the extraction is invalid and must be redone. **Kill criterion:**
G <0 on held-out → write "segmentation = state compression, not prediction" and stop.

---

### I8 — Cross-modal agreement ⇒ confidence  **[W, 1 week + 500 paired samples]**

**Idea.** Compute agreement among text, image, and audio in a common space (meme-set Jaccard
or centered concept cosine), and use it as a calibrated confidence / abstention signal:
modalities agree → answer; disagree → ask a clarifying question or hedge. This is the
"text/image/audio agree ⇒ confidence" direction, implemented as a **risk-coverage** curve,
not a vibe.

**Why now.** P1, P2, P3 give three decodable channels; the decomposition design already
requires union-in-meme-space rather than vector averaging (`io_decomposition_design.md` §3.1),
and real channels are 2–3 per modality. The paper library has the cross-modal basis
([ImageBind, arXiv:2305.05665](https://arxiv.org/abs/2305.05665),
[ViLBERT, arXiv:1908.02265](https://arxiv.org/abs/1908.02265)) and a warning that
audio-visual synchronization metrics may not measure what we think
([What Do Audio-Visual Synchronization Metrics Actually Measure?, arXiv:2608.25157](https://arxiv.org/abs/2608.25157)).
The product need is "know when you don't know", which no single modality provides; calibrated
confidence / selective prediction is the framing
([From Text to Trust, arXiv:2502.11919](https://arxiv.org/abs/2502.11919)), and grounding
against hallucination is the related failure mode
([Kestrel, arXiv:2603.16664](https://arxiv.org/abs/2603.16664)).

**What to measure.** Risk-coverage curve / AURC; ECE of the confidence; precision at 80%
coverage; abstention rate; per-modality contribution; audited disagreement cases. Compare
against a temperature-scaled model-confidence baseline, not only against chance.

**Minimum viable experiment.** 500 paired samples (image+text, video+audio, or
audio+transcript) from real data; 3 agreement scores (centered text-image cosine, audio-text
meme Jaccard, ASR-caption word overlap); calibrate on 250, test on 250. Gate: **+5 pp
precision at 80% coverage** and AURC lower than the logit baseline by ≥0.02. Cost: 1 week
CPU + 500 paired samples.

**Expected payoff.** A user-visible "it asks when unsure" behavior and a guard against the
`random_scaled` failure mode (contentless rows are destructive, −21 pp). It is a
differentiator that no single channel can copy, and it is cheap because all three encoders
already exist.

**Failure mode.** Paired multimodal data is scarce; agreement can reflect a shared bias
(both modalities see the same artifact) rather than truth; the model may be confidently
wrong in agreement. **Kill criterion:** AURC not better than a temperature-scaled logit
baseline → drop; do not ship a confidence score that is only a length proxy.

---

### I9 — Row-perturbation self-consistency  **[D, 1 day]**

**Idea.** Sample multiple row sets (different retrievals, bootstrap pools, or dropout) and
measure answer agreement; use disagreement as uncertainty. Because rows are high-leverage
(gold +26.5 pp, random −21 pp), row sensitivity should be a strong uncertainty signal.

**Why now.** P1's controls show rows are **not neutral**: contentless 0.55 rows are as
destructive as zeros, while gold rows help by +26.5 pp. A model whose answer flips when the
row set changes is telling us it has not grounded the answer. Cheap repeated sampling is
also the honest alternative to elaborate self-reflection at equal token cost
([Sample More, Reflect Less, arXiv:2607.28576](https://arxiv.org/abs/2607.28576)); the
self-improvement literature it critiques is
([Reflexion, arXiv:2303.11366](https://arxiv.org/abs/2303.11366),
[Self-Refine, arXiv:2303.17651](https://arxiv.org/abs/2303.17651)).

**What to measure.** Agreement rate vs correctness; risk-coverage; correlation with
human-judged errors; cost (K samples per question); whether disagreement is driven by row
content or by sampling temperature (control with temp 0).

**Minimum viable experiment.** 200 questions × 5 row perturbations (gold + 4 bootstrap
pools), temp 0.7 for the sampling arm, temp 0 as control. Gate: AURC better than
single-sample confidence by ≥5%; if all perturbations agree, rows are being ignored.
Cost: 1 day CPU.

**Expected payoff.** Cheap uncertainty for the tip channel without a new model; a direct
check of whether the model uses rows at all.

**Failure mode.** All perturbations agree because the model ignores rows (then rows are dead
anyway); agreement is constant across correctness; the added samples double/triple cost.
**Kill criterion:** no AURC gain → drop and use I8's cross-modal signal instead.

---

### I10 — Media row bank / media RAG  **[G, 1–2 GPU-days]**

**Idea.** Encode 1k images and 300 short clips to 4096 rows (corrected extraction), build a
centered/whitened index, and retrieve at tip for "what did I see/hear?" queries (text query →
media rows; media query → text rows). This is the consumer that would justify the 4096
matrix program.

**Why now.** P2/P3/P4 give working encoders and a corrected extractor with 0% duplicates and
2.06× boundary contrast; the image head improves the concept vector; audio rows are cheap.
Dense retrieval and multimodal embedding are established
([DPR, arXiv:2004.04906](https://arxiv.org/abs/2004.04906),
[CLIP, arXiv:2103.00020](https://arxiv.org/abs/2103.00020),
[ImageBind, arXiv:2305.05665](https://arxiv.org/abs/2305.05665)); MMR gives a diversity
control for near-duplicate frames
([MMR, doi:10.1145/290941.291025](https://doi.org/10.1145/290941.291025)).

**What to measure.** Recall@10 / mAP over 1k items; answer accuracy on 200 "which
clip/image" questions; index build cost; p95 latency; centered vs raw cosine (raw is
saturated by the mean direction: 0.994 clip-mean raw vs 0.876 centred); duplicate/leakage
audit.

**Minimum viable experiment.** 1k images (Tiny-ImageNet or own) + 300 HMDB clips × 8 frames;
extract 4096 rows with `-vsync 0`; 200 queries; 3 indexes (raw, centered, 128 head). Gate:
**recall@10 ≥0.7** and ≥ the text/CLIP baseline; if only same-clip neighbors are retrieved,
it is not retrieval. Cost: 1–2 GPU-days.

**Expected payoff.** A user-visible media memory/search feature; the first real consumer of
the corrected 4096 rows; it also produces the paired rows I11 needs.

**Failure mode.** 4096 extraction is 1.95 s/frame CPU → GPU-days; raw cosine is dominated by
the common mean direction; the indices may retrieve visually similar but semantically wrong
items. **Kill criterion:** recall@10 <0.5 or centered index not better than raw → do not
ship.

---

### I11 — A4 projector at 2k+ pairs (unlock text-meme rows)  **[W, 1 week CPU; G optional at 20k]**

**Idea.** Retrain the 128→4096 ridge on **≥2,000 distinct paired rows** from the corrected
cache, evaluate with the pre-registered A4 gate, and only if it passes enable `send128` for
text missions. If it fails, close the text-row line.

**Why now.** The current artifact is delivery plumbing, not a capability: 320 pairs for
524,288 parameters, `informative:false`, centred cosine 0.206, residual R² −0.22; the
corrected fit is centred 0.273 / R² −0.028. Yet text missions produce only 128-d meme rows,
and those rows are dropped because `send128=false` and width ≠ 4096 (P6). 2,000 pairs take
≈1.2 h CPU at 2.2 s/frame; the ridge is closed-form seconds. This is the cheapest way to
give RAG-over-rows a text-only path.

**What to measure.** Held-out centered cosine, residual R², clip-grouped CV, global-mean
baseline beside the raw cosine, and the A2 rig downstream accuracy (`proj` vs `gold-4096` vs
`shuffled`). Report the norm of the projected row and the fraction of variance explained by
the mean.

**Minimum viable experiment.** 2,000 paired rows from the corrected cache; ridge λ sweep;
gate: centred cosine **≥0.5**, residual **R² > 0**, and rig `proj − shuffled ≥ +10 pp`.
Run 20k only if GPU time is free; do not tune to pass. Cost: 1 week CPU at 2k.

**Expected payoff.** Unlocks text-only missions for the tip/row channel without media; makes
RAG-over-rows work on ordinary documents and removes the 128-d dead end.

**Failure mode.** The inverse is underdetermined (128 is a pooled 4096), so the projector
learns the mean; the raw cosine will look good while the residual is zero. **Kill
criterion:** R² ≤0 at 2k and 20k → close the text-row line; keep 4096 media rows only.

---

### I12 — 1k–2k real-sample capability bench  **[W, 1 week + data assembly]**

**Idea.** Build a pre-registered **1,000–2,000-sample** bench across text QA, image
retrieval, audio commands, and video segment QA; paired arms; per-domain primary metric;
MDE and CI computed before the first run. Make it the only gate for shipping.

**Why now.** P6: the current n=24 mission A/B has MDE **0.83 rubric / 1,508 chars**, larger
than any effect ever observed (score Δ +0.375, CI [−0.083, +0.875]); a no-op scored 0.80
against a 0.75 threshold. The project has paid for underpowered runs and cannot tell a real
capability change from noise. The statistical tools are standard: power analysis
([arXiv:1806.08295](https://arxiv.org/abs/1806.08295)), paired proportions
([McNemar, doi:10.1007/bf02295996](https://doi.org/10.1007/bf02295996)), bootstrap CIs
([arXiv:2607.29456](https://arxiv.org/abs/2607.29456)), reporting practice
([Show Your Work, arXiv:1909.03004](https://arxiv.org/abs/1909.03004)), inter-annotator
agreement ([Cohen's κ, doi:10.1177/001316446002000104](https://doi.org/10.1177/001316446002000104)),
and partition agreement
([ARI, doi:10.1007/bf01908075](https://doi.org/10.1007/bf01908075)).

**What to measure.** MDE at n=1k; test-retest reliability; IAA (κ ≥0.6); contamination audit;
per-domain subscores; runtime per eval; whether the bench separates a known-good from a
known-bad arm.

**Minimum viable experiment.** 600 text QA + 600 image retrieval queries + 400 audio
commands + 400 video segment queries = **2,000**; 2 arms; pre-register one primary metric per
domain; run once to estimate MDE. Gate: **MDE ≤0.3 rubric / 500 chars at n≤1k**; if not,
increase n or switch to a paired design. Cost: 1 week + data assembly.

**Expected payoff.** Every idea in this document becomes decidable and comparable; the
project stops buying closed questions; a reusable asset for the whole 3-month window.

**Failure mode.** Tasks too easy (ceiling) or too hard (floor) → no power; benchmark
contamination; synthetic items that are not "real"; label noise. **Kill criterion:** if the
bench cannot separate a known +0.5-effect pair, it is not a bench yet; fix it before using it
to ship.

---

### I13 — Experiment ledger + auto pre-registration  **[W, 1 week; enabler]**

**Idea.** One append-only `runtime_store/experiments/ledger.jsonl` + per-experiment
directory, with schema `{id, hypothesis, metric, direction, unit, n, MDE, registry_sha,
binary_sha, patch_sha, item_set_sha, prereg_ts, arms, decision, decision_ts, closed,
closed_reason}`. `expand` refuses a goal whose metric is not pre-registered and refuses a
closed question; `score` uses the measured target with a CI instead of an opt-in empty hook.

**Why now.** P6: `targetΔ ≡ 0.0`, the objective hook defaults to empty, a comment-only
change scores 0.80 vs a 0.75 threshold, only **2** selfmod nodes ever existed (both
doc-only), **0** adoptions, and the scorer is a file the agent can edit. The mechanical
machinery for a statistical gate exists but is not wired to the decision
(`rsi_readiness.md` §0, §3). This is the lowest-cost item that stops the loop from re-buying
closed questions (LNN, hub prototypes, rows-in-prepend). Reporting and power discipline are
the paper-side rationale
([Show Your Work, arXiv:1909.03004](https://arxiv.org/abs/1909.03004),
[power analysis, arXiv:1806.08295](https://arxiv.org/abs/1806.08295)).

**What to measure.** Experiments logged without hand-editing; a re-proposal of a closed
question refused by exit code; replay of the two historical nodes from `tree.json`; time
from hypothesis to decision; count of re-bought questions.

**Minimum viable experiment.** Implement the schema + writer + refusal + migrate the 2
historical nodes; log 2 real experiments end-to-end (one positive, one negative). Gate:
(a) 2 experiments logged with no hand-editing; (b) closed-question refusal asserted by exit
code; (c) ledger replays the 2 nodes byte-identically. Cost: 1 week (1.5–2 dev-days per
`rsi_readiness.md` §3).

**Expected payoff.** Makes every experiment reusable, raises RSI from L1 toward L2, and
prevents the "measurement loop lied to itself" failure class.

**Failure mode.** The scorer remains editable (verifier immutability is missing); the ledger
becomes write-only bureaucracy; adoption remains human. **Kill criterion:** if no decision
cites a ledger id after 2 weeks, it is documentation, not infrastructure; simplify it.

---

## 3. Cost-tier map: 1 day / 1 week / GPU-days

### 3.1 One day (≤1 dev-day, ≤2 h compute)

| Idea | What it buys | Why it is a day |
|---|---|---|
| **I2** structured-output steering | Reliability (valid JSON / tables), not knowledge | 200 prompts × 4 arms |
| **I3** image-head consumer | +5.75 pp retrieval becomes visible | flag + isolated A/B; code/tests exist |
| **I5** audio gate advisory | Hallucination reduction | replay 400 clips through existing seam |
| **I9** row-perturbation confidence | Cheap uncertainty | 200 questions × 5 perturbations |

**Day-1 recommendation:** run I3 and I5 in the morning, I2 and I9 in the afternoon; all four
are independent and none needs new data. Total ≈1 dev-day + ~3 h CPU.

### 3.2 One week (≤5 dev-days, CPU-only)

| Idea | What it buys | Dependency |
|---|---|---|
| **I1** RAG-over-rows | First grounded retrieval feature | tip seam; 1k row captures |
| **I4** audio command v0 | Voice control at ≥85% | 300 new utterances |
| **I6** video segment states | 3.2× state compression for world model | corrected caches exist |
| **I8** cross-modal confidence | "Asks when unsure" | 500 paired samples |
| **I11** A4 projector 2k pairs | Unlocks text-meme rows | corrected cache |
| **I12** capability bench | Powered decisions | data assembly |
| **I13** experiment ledger | No re-bought questions | schema + writer |

**Week-1 recommendation:** I13 (2 days) + I12 design (2 days) + I3/I5/I2/I9 (1 day). Then I1
and I11 in week 2; I4 and I8 in weeks 3–5.

### 3.3 GPU-days (the only real GPU spend)

| Idea | GPU reason | Cost | Decision it unlocks |
|---|---|---|---|
| **I7** H2 long video | 300 clips × 64 frames 4096 extraction | **1–2 GPU-days** | Is video state usable at all? |
| **I10** media row bank | 1k images + 300 clips × 8 frames 4096 | **1–2 GPU-days** | Media memory/search; recall@10 |
| **I11** 20k-pair projector (optional) | extraction convenience only | **1 GPU-day** | Is the text-row inverse learnable at scale? |
| **I7** paired rows for I11 | same extraction as H2 | shared | 19.2k paired rows |

**Do not buy:** 0.1 B-sample encoder pretraining. There is no verified consumer and a
1660-class GPU would take months (`rsi_readiness.md` §5.2). No amount of GPU fixes the
consumer gap; I1–I5 are CPU work.

### 3.4 What "1 day / 1 week / GPU-days" does *not* include

- The **build wall-clock**. Use the existing sidecar/isolated harness; do not run
  `compile.bat` while production is live. A sidecar build is 2.2–2.8 min warm, but the
  official build is a separate, slower path.
- The **data-collection time** for I4 (300 utterances) and I8 (500 paired samples). Those
  are human-hours, not machine-hours; budget them explicitly.
- The **analysis time**. Every gate needs its CI computed; a 1-week idea is 4 days of work
  plus 1 day of statistics.

---

## 4. Sequencing inside the 0–3 month window

### 4.1 Weeks 0–1 — make the proven visible

- **I3 image head** (day 1): arm, isolate, 1k-image A/B, report top-1/top-5 and p95.
- **I5 audio gate** (day 1): replay 400 clips, report hallucination reduction and
  true-word retention.
- **I2 structured output** (day 1): 200 prompts, JSON validity.
- **I9 row perturbation** (day 1): 200 questions, AURC.
- **I13 ledger** start (days 2–3): schema + migrate 2 nodes + refusal.
- **I12 bench design** (days 4–5): item sourcing, pre-registration, MDE calculation.

**Decision at end of week 1:** does the image head clear +5 pp on 1k? Does the audio gate
clear 70%/90%? If both fail, the "cheap specialist" thesis weakens and the roadmap shifts to
I1/I12 and the contrarian C1.

### 4.2 Weeks 1–3 — the first grounded feature

- **I1 RAG-over-rows** (week 2): 1k chunks, 500 questions, 4 arms, K=8/16.
- **I12 bench v1** (weeks 2–3): 2,000 real samples; MDE report.
- **I11 projector 2k pairs** (week 3, CPU): if R²>0, enables text-only rows.

**Decision:** does rows-RAG beat text-RAG by +5 pp (or tie at −20% tokens)? If yes, rows are
a product retrieval modality; if no, rows are a format/steering channel (I2) and the
representation-first story loses its strongest remaining argument.

### 4.3 Weeks 3–8 — specialist depth and world model

- **I4 audio command v0** (weeks 3–5): collect 300 utterances, train/evaluate 6 commands.
- **I8 cross-modal confidence** (weeks 4–6): 500 paired samples, risk-coverage.
- **I6 video segment states** (weeks 4–6, CPU): corrected caches, rollout/ARI, compression.
- **I7 H2 extraction** (one GPU-day, week 5): 300 clips × 64 frames.
- **I10 media row bank** (one GPU-day, week 7): 1k images + 300 clips.

### 4.4 Weeks 8–12 — decide the architecture

- Re-run segmentation/world-model on H2 (I6 + I7).
- Media RAG (I10) on the 1k index.
- **C1 contrarian decision:** compare representation-first vs verifier-first on the same
  bench (I12). The decision is made by the metrics in §6, not by preference.
- Close-out: every idea gets a one-line verdict (ship / keep research / closed negative).

---

## 5. Contrarian idea

### C1 — Stop feeding the model; start checking it: the verifier-first architecture

**The claim.** The current architecture is **inside-out**. It treats the LLM's hidden stream
as the destination for perception, so the roadmap keeps producing richer representations —
4096 patch matrices, meme rows, 128→4096 projectors, GNN outlines, LNN latent transitions —
while every measurement says the binding constraint is on the **consumer side**:

- rows are a **recency copy channel**: single-token answers copy cleanly, multi-token answers
  copy only the final token (`append_before_tip_impl.md` §6.1);
- contentless 0.55 rows are as destructive as zeros (**−21 pp**), so "more rows" is not
  free (`append_before_tip_impl.md` §5.1);
- the A4 projector is **not informative** (centred cos 0.206, residual R² −0.22; corrected
  0.273 / −0.028) (`matrix_vsync_audit.md` §4.4);
- the image head is **not enabled** and the live endpoint returns dim 0
  (`io_image_head_wiring.md` §5.1);
- the video segmentation PASS was **retracted** (3/5 FAIL) and hub dominance is unchanged at
  0.947 (`video_segmentation_corrected.md` §0);
- LNN loses to identity/mean on the axes it claims (`lnn_fair_evaluation.md` §0);
- the 0.1 B encoder target has **no verified consumer** (`rsi_readiness.md` §5.2);
- the last rows quality A/B never delivered rows at all (**70/70** text path).

This is a representation-first programme with no consumer objective. It is inside-out: the
LLM is a next-token copy machine at the tip; using it as a knowledge sink is a category
error, and adding a fourth representation layer will not create the missing user task.

**What to do instead (four moves).**

1. **Make the product a retrieval/verification layer around the LLM.** Text-first RAG plus a
   media index; the LLM consumes short text evidence with citations, not 4096-d rows. Use
   rows only as a re-ranker or a format/steering channel (I1/I2), not as the knowledge
   substrate.
2. **Build a small cross-modal verifier.** Score text-image/audio/video agreement with a
   compact cross-encoder or the existing concept cosines, calibrate it, and expose a
   confidence/abstention signal (I8). This is what "text/image/audio agree ⇒ confidence"
   actually requires; injecting more rows does not give it.
3. **Invest in the data flywheel and the bench, not the encoder.** 1k–2k real samples (I12),
   telemetry, and an experiment ledger (I13). No representation work without a consumer
   metric.
4. **Freeze encoder/matrix/LNN investment** until two facts are true: rows-RAG beats
   text-RAG on 500 real questions, and the A4 projector has R²>0 at 2k pairs. If both fail,
   the verifier-first path is the shorter road to the 3-month window.

**Why this is contrarian.** It argues that most of the current effort (matrices, meme rows,
LNN, GNN outline, encoder scale) is not the shortest path, and that the 4096-d matrix should
be a **retrieval index**, not a model input. It reallocates ~80% of the representation budget
to consumers, retrieval, and measurement.

**What would prove it wrong.** Rows-RAG beats text-RAG by **≥5 pp EM** on 500 real
questions; the A4 projector reaches **R²>0** at 2k pairs; cross-modal agreement gives an
AURC gain; and the image head gives **≥5 pp** on 1k. If those four hold, representation-first
is vindicated and this contrarian idea should be dropped. If they do not, the verifier-first
architecture is the honest 3-month bet.

**Cost and risk.** One week to prototype the verifier + retrieval layer; no GPU. The risk is
a lower ceiling (no true multimodal reasoning); the mitigation is that it ships measurable
user value now, while the representation programme can resume when a consumer exists.

---

## 6. Top-5 experiment cards

These are the operational versions of I1, I3, I4, I8, and I12. Each card is meant to be copied
into the experiment ledger (I13) before the run.

### H1 — RAG over rows (I1)

- **Hypothesis.** Rows retrieved from a real corpus and placed at the tip answer 500 held-out
  questions at least as well as text-RAG, with lower token cost.
- **Arms.** `no_retrieval`, `text_rag`, `rows_rag`, `both`; K=8 and K=16; norm 0.55; temp 0.
- **n.** 500 questions, 1,000 chunks, 100 unanswerable questions. Paired by question.
- **Metrics.** EM, token F1, recall@8 / MRR, answer-contains-retrieved-token rate, prompt
  tokens, p95 latency, hallucination rate on unanswerable items.
- **Mechanism gate.** ≥95% of row requests have `context_units_used=K`, `skipped=0`,
  `unit_position="tip"`, `unit_tip_repeated=1`.
- **Decision.** Ship if `EM(rows) − EM(text) ≥ +5 pp` with CI lower >0, **or** equal EM with
  ≥20% fewer tokens. Kill the "rows as knowledge" line if rows ≤ text on both K.
- **Cost.** 1 week CPU. **Artifacts.** row bank, index, 4×500 JSONL, prereg, CI table.

### H2 — Image-head consumer (I3)

- **Hypothesis.** The trained head improves retrieval by ≥5 pp top-1 on 1k held-out images
  with no >10% p95 latency regression.
- **Arms.** `AI_IMAGE_HEAD_ENABLED=0/1`, same isolated store and images; variant
  `video-encoder`.
- **n.** 1,000 held-out images, 200 real queries; 10 repeated requests for determinism.
- **Metrics.** 1-NN top-1, 5-NN top-5, p50/p95, cosine-to-baseline, `applied`/`skipped`,
  prototype drift.
- **Mechanism gate.** `imageHead.enabled=true`, `loaded=true`, `applied=1..N`, `skipped=0`,
  weight sha matches the contract.
- **Decision.** Ship if **+5 pp top-1** and p95 ≤1.1×; keep OFF if <3 pp; fix preprocessing
  before re-testing. Do **not** claim generation/decoding.
- **Cost.** 1 day. **Artifacts.** isolated A/B summary, per-image outputs, latency table.

### H3 — Audio command understanding (I4)

- **Hypothesis.** Six voice commands reach ≥85% intent accuracy with ≤10% false accepts on
  real utterances and music/noise.
- **Arms.** `ASR only`, `gate only`, `gate+ASR`, `gate+ASR+env`; gate threshold 0.50.
- **n.** 500 utterances (200 FSC test + 300 new, ≥10 speakers, 3 noise conditions); 200
  music/noise clips for false accepts.
- **Metrics.** Intent accuracy, per-command confusion, false-accept rate, p95 end-to-end
  latency, true-word retention, WER.
- **Mechanism gate.** Gate score and ASR spans present for ≥95% of words; `p_speech` state
  channel is the 4-class model, not the 3-class one.
- **Decision.** Ship if ≥85% intent, ≤10% false accepts, p95 <1 s. If <70% intent, ship the
  gate as advisory only (I5).
- **Cost.** 1 week + collection. **Artifacts.** 500-utterance corpus, intent model, confusion
  matrix, false-accept table.

### H4 — Cross-modal agreement confidence (I8)

- **Hypothesis.** An agreement score among text/image/audio gives a risk-coverage gain of
  +5 pp precision at 80% coverage over a temperature-scaled logit baseline.
- **Arms.** `logit_confidence` (baseline), `text_image_cosine`, `audio_text_meme_jaccard`,
  `asr_caption_overlap`, `combined`.
- **n.** 500 paired samples (250 calibration / 250 test); audit 50 disagreements.
- **Metrics.** AURC, precision at 80% coverage, ECE, abstention rate, per-modality
  contribution.
- **Mechanism gate.** The three modalities actually co-occur in the sample; no single
  modality is missing for >10% of items.
- **Decision.** Ship if **+5 pp precision at 80% coverage** and AURC lower by ≥0.02. Drop if
  agreement is only a length/confidence proxy.
- **Cost.** 1 week + 500 paired samples. **Artifacts.** paired set, calibration curve,
  risk-coverage plot, disagreement audit.

### H5 — 1k–2k capability bench (I12)

- **Hypothesis.** A 2,000-sample bench yields MDE ≤0.3 rubric / 500 chars at n≤1k, so the
  +0.83 rubric effect is detectable.
- **Arms.** Two known-different arms (e.g. baseline vs image head / rows-RAG) to prove the
  bench separates; then a null arm to prove it does not hallucinate a difference.
- **n.** 600 text QA + 600 image retrieval + 400 audio + 400 video = 2,000; 1k and 2k power
  reports.
- **Metrics.** MDE, test-retest reliability, IAA κ, contamination audit, per-domain scores,
  runtime.
- **Mechanism gate.** A known +0.5-effect pair is separated with CI lower >0; a null pair is
  not.
- **Decision.** Adopt as the shipping gate if MDE ≤0.3 / 500 chars and κ ≥0.6; otherwise fix
  the bench before using it.
- **Cost.** 1 week + assembly. **Artifacts.** bench items, labels, prereg, power table,
  reproducibility script.

---

## 7. Guardrails (what not to do)

1. **Do not quote the retracted numbers.** Specifically: video segmentation 4/5 PASS, B/I
   147, Jaccard 0.982, distinct 0.798, "88.7% redundant", LNN "170×", identity 0.00095,
   "4096 has no boundaries", "dedup 64→8 as a feature". Use the corrected values in §0.
2. **Do not run a rows experiment without a norm-matched random control.** Raw zero rows are
   out of distribution; `random_scaled` at 0.55 is the honest control and it hurts by 21 pp.
3. **Do not read quality before the mechanism gate.** The 70/70 text-path incident is the
   canonical failure; a run with zero delivered rows is invalid, not negative.
4. **Do not arm the image head against a live persistent ConceptMatrix.** Baseline-space and
   head-space prototypes mix; use an isolated store or clear it.
5. **Do not claim image generation from the head.** The decoder was trained on the baseline
   concept space; encode→decode will drift.
6. **Do not enable `pack_prompt` with tip rows without a dedicated test.** The pack path
   blends earlier hidden rows toward group means and only protects the last rows; the
   research profile sets `packPrompt=false` for this reason.
7. **Do not re-extract video without `-vsync 0` plus a duplicate audit.** The 5% gate is a
   hard fail; the corrected target is <2%. Any cache without `frame_mode="vsync0"` is
   invalid.
8. **Do not compare 4096 rows with raw cosine.** Raw cosine is saturated by the common mean
   direction (0.99 vs 0.82 centred); use centered cosine, residual R², or a downstream
   metric.
9. **Do not use the mission rubric as a shipping gate at n=24.** MDE 0.83 exceeds any effect
   observed; use the 1k–2k bench.
10. **Do not edit the production default, restart the live stack, or run `compile.bat` for
    these experiments.** Isolated sidecar, isolated port, isolated store.
11. **Do not tune a projector or a gate until it passes.** A gate that is tuned on the test
    set is not a gate; the A4 and audio gates have explicit kill criteria.
12. **Do not buy GPU compute for engineering problems.** The ledger, the bench, the image
    head, the audio gate, and RAG are CPU work.

---

## 8. Appendix A — paper-library sources used (all URLs live in `paper_library.json`)

| Library id | Paper | URL | Domain | Used in |
|---|---|---|---|---|
| `arxiv-2005.11401` | Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks | https://arxiv.org/abs/2005.11401 | retrieval_memory | I1, C1 |
| `arxiv-2004.04906` | Dense Passage Retrieval for Open-Domain QA | https://arxiv.org/abs/2004.04906 | retrieval_memory | I1, I10 |
| `arxiv-2307.03172` | Lost in the Middle: How Language Models Use Long Contexts | https://arxiv.org/abs/2307.03172 | retrieval_memory | I1, I2 |
| `arxiv-2605.27105` | Lost in the Evidence? Reproducing Document Position and Context Size Effects in RAG | https://arxiv.org/abs/2605.27105 | retrieval_memory | I1, I2 |
| `doi-10.1145-290941.291025` | The Use of MMR, Diversity-Based Reranking | https://doi.org/10.1145/290941.291025 | retrieval_memory | I10 |
| `arxiv-2103.00020` | Learning Transferable Visual Models From Natural Language Supervision (CLIP) | https://arxiv.org/abs/2103.00020 | multimodal_representation_fusion | I3, I10 |
| `arxiv-2304.08485` | Visual Instruction Tuning (LLaVA) | https://arxiv.org/abs/2304.08485 | multimodal_representation_fusion | I3 |
| `arxiv-2301.12597` | BLIP-2: Bootstrapping Language-Image Pre-training | https://arxiv.org/abs/2301.12597 | multimodal_representation_fusion | I3 |
| `arxiv-2010.11929` | An Image is Worth 16x16 Words (ViT) | https://arxiv.org/abs/2010.11929 | vision_encoders_video | I3 |
| `arxiv-1512.03385` | Deep Residual Learning for Image Recognition | https://arxiv.org/abs/1512.03385 | vision_encoders_video | I3 |
| `arxiv-2006.11477` | wav2vec 2.0 | https://arxiv.org/abs/2006.11477 | audio_asr | I4 |
| `arxiv-2212.04356` | Robust Speech Recognition via Large-Scale Weak Supervision (Whisper) | https://arxiv.org/abs/2212.04356 | audio_asr | I4, I5 |
| `arxiv-2104.01778` | AST: Audio Spectrogram Transformer | https://arxiv.org/abs/2104.01778 | audio_asr | I4 |
| `arxiv-2312.15185` | emotion2vec | https://arxiv.org/abs/2312.15185 | audio_asr | I4 (future emotion channel) |
| `arxiv-2605.03934` | Towards Open World Sound Event Detection | https://arxiv.org/abs/2605.03934 | audio_asr | I4 (open-set caution) |
| `arxiv-2305.05665` | ImageBind: One Embedding Space To Bind Them All | https://arxiv.org/abs/2305.05665 | multimodal_representation_fusion | I8, I10 |
| `arxiv-1908.02265` | ViLBERT: Pretraining Task-Agnostic Visiolinguistic Representations | https://arxiv.org/abs/1908.02265 | multimodal_representation_fusion | I8 |
| `arxiv-2608.25157` | What Do Audio-Visual Synchronization Metrics Actually Measure? | https://arxiv.org/abs/2608.25157 | multimodal_representation_fusion | I8 (metric caution) |
| `arxiv-1803.10122` | World Models | https://arxiv.org/abs/1803.10122 | world_models_model_based_rl | I6 |
| `arxiv-1912.01603` | Dream to Control: Learning Behaviors by Latent Imagination | https://arxiv.org/abs/1912.01603 | world_models_model_based_rl | I6 |
| `arxiv-2301.04104` | Mastering Diverse Domains through World Models (DreamerV3) | https://arxiv.org/abs/2301.04104 | world_models_model_based_rl | I6 |
| `arxiv-1811.04551` | Learning Latent Dynamics for Planning from Pixels | https://arxiv.org/abs/1811.04551 | world_models_model_based_rl | I6 |
| `arxiv-2102.05095` | Is Space-Time Attention All You Need for Video Understanding? | https://arxiv.org/abs/2102.05095 | vision_encoders_video | I7 |
| `arxiv-2103.15691` | ViViT: A Video Vision Transformer | https://arxiv.org/abs/2103.15691 | vision_encoders_video | I7 |
| `arxiv-1812.03982` | SlowFast Networks for Video Recognition | https://arxiv.org/abs/1812.03982 | vision_encoders_video | I7 |
| `arxiv-2603.17840` | Video Understanding: From Geometry and Semantics to Unified Models | https://arxiv.org/abs/2603.17840 | vision_encoders_video | I7 |
| `arxiv-1806.08295` | How Many Random Seeds? Statistical Power Analysis in Deep RL Experiments | https://arxiv.org/abs/1806.08295 | evaluation_methodology | I12, I13 |
| `doi-10.1007-bf02295996` | Note on the sampling error of the difference between correlated proportions (McNemar) | https://doi.org/10.1007/bf02295996 | evaluation_methodology | I12, H1 |
| `arxiv-2607.29456` | Analytical and Bootstrap Confidence Intervals | https://arxiv.org/abs/2607.29456 | evaluation_methodology | I12 |
| `arxiv-1909.03004` | Show Your Work: Improved Reporting of Experimental Results | https://arxiv.org/abs/1909.03004 | evaluation_methodology | I12, I13 |
| `doi-10.1177-001316446002000104` | A coefficient of agreement for nominal scales (Cohen's κ) | https://doi.org/10.1177/001316446002000104 | evaluation_methodology | I12 |
| `doi-10.1007-bf01908075` | Comparing partitions (ARI) | https://doi.org/10.1007/bf01908075 | evaluation_methodology | I6, I12 |
| `doi-10.1111-j.2517-6161.1995.tb02031.x` | Controlling the false discovery rate | https://doi.org/10.1111/j.2517-6161.1995.tb02031.x | evaluation_methodology | I12 (multi-domain bench) |
| `arxiv-2607.28576` | Sample More, Reflect Less: Self-Refine and Reflexion Lose to Repeated Sampling at Equal Token Cost | https://arxiv.org/abs/2607.28576 | self_improving_systems | I9, C1 |
| `arxiv-2303.11366` | Reflexion: Language Agents with Verbal Reinforcement Learning | https://arxiv.org/abs/2303.11366 | self_improving_systems | I9 (contrast) |
| `arxiv-2303.17651` | Self-Refine: Iterative Refinement with Self-Feedback | https://arxiv.org/abs/2303.17651 | self_improving_systems | I9 (contrast) |
| `arxiv-2502.11919` | From Text to Trust: Empowering AI-assisted Decision Making | https://arxiv.org/abs/2502.11919 | evaluation_methodology | I8 (confidence/abstention) |
| `arxiv-2603.16664` | Kestrel: Grounding Self-Refinement for LVLM Hallucination Mitigation | https://arxiv.org/abs/2603.16664 | self_improving_systems | I8 (grounding) |

> Note: the library also contains the memetics cluster (Eigen, Price, Sperber, etc.) and the
> GNN cluster (GCN, GraphSAGE, GAT). They are not load-bearing for this roadmap; the meme
> layer is treated as a **space** (union/Jaccard), not as a capability to expand.

---

## 9. Appendix B — internal evidence index

| Evidence | Key numbers | File |
|---|---|---|
| Tip rows are decodable | rows-only 55.0/46.0% vs 0/100; G1 +38.0/+28.0 pp; G4 +55.0/+46.0 pp; 0.55 norm gold_scaled 53.0/46.0 | `doc/v10.1/append_before_tip_impl.md` §5.0, §5.3.1 |
| Rows mechanism is copying | single-token copies cleanly; multi-token copies final token only; random 0.55 rows −21 pp | same §5.1, §6.1 |
| Image head +5.75 pp | 0.321 → 0.3785 top-1, 0.563 → 0.623 top-5, 2,000 held-out / 200 classes | `doc/v10.1/io_image_head_wiring.md` §4 |
| Image head not live | `/vision/analyze` returns `embeddingDim=0`, no `imageHead` | same §5.1 |
| Audio 3-class decomposer | 0.6248057635259218 exact, 7,079 frames, argmax 1.0, 0.196 ms/frame | `doc/v10.1/audio_env_decomp_wiring.md` §3.1, §4 (cost) |
| Audio 4-class + gate | command recall 0.8241; 0.703 vs 0.414 (Δ 0.288 [0.218,0.358]); 89.9% kept / 75.9% suppressed at 0.50; 880 B | `doc/v10.1/audio_env_decomposer_4class.md` §2 |
| Matrix duplicate bug fixed | 83.75% → 0.00%; 1.30 → 8.00 distinct/8; 1.95 s/frame; provenance cos 1.000000 | `doc/v10.1/matrix_vsync_audit.md` §0, §3.1 |
| 4096 vs 128 boundary contrast | B/I 7.44 vs 3.61; dominance 0.9469 vs 0.9625; corrected within-seg Jaccard 0.8375 | same §4.6 |
| Segmentation retracted | 3/5 both sets; B/I 1.330/1.172; Jaccard 0.825/0.805; distinct 0.257/0.357; G 0.211/0.251 | `doc/v10.1/video_segmentation_corrected.md` §0, §3 |
| Hub dominance corrected | 0.933 discovery / 0.820 held-out; aggregation does not reduce dominance | same §4 |
| LNN verdict | identity 0.0999; LTC 0.4409; ridge 0.299; NOT SUPPORTED | `doc/v10.1/lnn_fair_evaluation.md` §0, §3 |
| A4 projector | 320 pairs (~52 distinct); centred 0.206, R² −0.22; corrected 0.273, R² −0.028; `informative:false` | `doc/v10.1/matrix_vsync_audit.md` §4.4; `rsi_readiness.md` §5.1 |
| Evaluation weakness | MDE 0.83 / 1,508 chars at n=24; score Δ +0.375 CI [−0.083,+0.875]; no-op 0.80 vs 0.75; targetΔ=0 | `doc/v10.1/arch_backlog.md` §0.1, §1; `rsi_readiness.md` §0 |
| Rows never delivered in A/B | 70/70 text path, 0 `context_units_used` | `doc/v10.1/arch_backlog.md` §0.1 |
| RSI level | L1; 2 selfmod nodes, 0 product diffs, 0 adoptions; 75–110 machine-min/candidate | `doc/v10.1/rsi_readiness.md` §0, §1.1 |

---

## 10. One-line conclusion

**Ship the tip channel and the three cheap specialists as retrieval/verification features,
measure them on 1k–2k real samples, and only then decide whether the 4096 matrix programme
deserves another quarter; the evidence says the consumer — not the representation — is the
bottleneck.**
