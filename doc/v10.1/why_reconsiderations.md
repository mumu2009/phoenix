# Why-layer reconsiderations — would one more WHY flip a past verdict?

Status: **review + three ranked isolated re-tests + one bonus probe. No product
source change, no `compile.bat`/`compile_gtest.bat`, no production process
touched, no git commit, no GPU allocation.** All work ran under
`build/tmp/why_20261125/`, CPU-only, with the existing cached feature/pair data.
Production `:5096`, `:8082`, `:8093`, `:8100`, `:5081` were read-only and never
contacted; the GPU was 96 % busy / 76 MiB free throughout, so **no GPU test was
attempted** (the standing rule is free ≥ request + 1 GiB and one tenant).

Round date: 2026-11-25 (+08:00).

## TL;DR — what changed

| kind of change | result |
|---|---|
| **product decision flipped** | **none.** Every examined verdict keeps its decision (KEEP / REOPEN as previously recorded). |
| **evidence line flipped** | **LNN D1**: "best liquid is 4.7–7.7× worse than linear" → with a budget-matched readout skip, **1.02–1.06×** (a tie). **A4**: residual R² **−0.028 → +0.015** at a capacity-matched rank (but centred cosine still 0.274, so the gate still fails). |
| **headline number flipped** | **Deployment matrix**: "324 honest reds" → **216 real false-ready + 108 probe false-negatives**; the 108 audio cells' ONNX path runs (4/4 finite, 4 distinct concepts). |
| **explanation reverted** | **Image head**: the full-2 000 split does **not** clear the +5 pp gate under the gate's own LOO protocol (+3.40 pp [1.6,5.2]); the recorded +5.60 pp is the train-gallery metric. |
| **already flipped before this round** | rows (REVERT→KEEP), hint cache, emotion PAD, window-5 media rows — catalogued in §1 so the pattern is explicit. |

---

## 0. The rule this round is testing

The rows channel is the model case. The first rows A/B returned **REVERT**
(`doc/v10.1/rows_ab_real.md` §13.6: Δ exact-check −3.03 pp, CI [−9.85, +3.41],
deliverables −31 % chars, +28.5 % decode/token). One more WHY-layer found that
the verdict was true only for that payload: the rows were **foreign, gist-pooled
media rows with no mission text** (`rows_readability.md`: 0/9 literal readback,
12/12 fabricated, while *text* hidden rows were read 6/6), and a **trailing code
fence destroyed 7/24 ROWS deliverables** through the latent-tool parser
(`rows_ab_relevance.md` §12, §14.5). With mission-own ordered rows the verdict
became **KEEP**: add-on **+18.75 pp** (CI [+3.12, +34.38]); substitute
**+21.88 pp** (CI [+9.38, +37.50]) at reply level. The measured effect is a
completeness/instruction-following effect (PROMPT stops after the first value in
7/24 runs), not new knowledge.

The standing review question: **for every prior negative / UNMEASURED /
lukewarm conclusion, which single assumption — population, instrument, or
payload — was doing the work, and would one more WHY flip it?**

---

## 1. Inventory of recorded negatives / UNMEASURED / lukewarm verdicts

Legend for the assumption column: **P** = population (what was measured / its
size or diversity), **I** = instrument (metric, parser, probe, threshold),
**Y** = payload (what content was actually presented).

| # | recorded verdict | one-line verdict | evidence (decisive numbers) | assumption it rested on | why-layer status |
|---|---|---|---|---|---|
| 1 | **Rows A/B (first)** — `REVERT` | attaching 16 seeded media rows to text missions is harmful | Δ exact-check −3.03 pp [−9.85,+3.41]; chars −237 [−379,−86] p=.0015; +28.5 % decode/token; delivered 69/72 ticks | **Y**: rows were seeded foreign 4096-d media vectors, no mission text; **I**: deliverable parser; **P**: 8 text missions × 3 reps | **FLIPPED** → `rows_readability.md` (text rows read 6/6; media rows 0/9) + `rows_ab_relevance.md` (KEEP, +18.75/+21.88 pp) |
| 2 | **Rows A/B II (relevance)** — `KEEP` | mission-own ordered rows add facts on top of the text | add-on +18.75 pp [+3.12,+34.38]; substitute +21.88 pp [+9.38,+37.50] reply-level; 48/48 row ticks sent=16 used=16 | **P** 8 missions × 3 reps (pseudo-replication, MDE 22.8 pp); **I** post-hoc reply-head rescue | KEEP (documented limitations §14.8; parser still blocks as-shipped substitute) |
| 3 | **LNN** — `NOT SUPPORTED` at all 3 budgets | liquid/continuous-time models do not beat classical baselines | D1 linear 0.0509/0.0694/0.0729 vs best liquid 0.3915/0.3233/0.0968; D3 linear 0.4222/0.4020/0.4575 vs S4 0.4518/LTC 0.4458/LTC 0.5430; D4 one-step S4/CfC CI-wins but rollout loses to mean 0.886 and few-shot to linear/identity | **I**: readout is `W_h h` only (no skip) so the model cannot reconstruct `x_t` when `p > h`; **P**: 800 steps, 3 seeds; **Y**: liquid implementation fidelity (LTC Euler K=4, S4 diagonal SSM) | **RE-TESTED** (§3.2): diagonal readout skip, budget-matched. D1 own error drops 77–89 % at 1k/10k (gap to linear 97–99.6 % closed; 4.7–7.7× → 1.02–1.06×); D4 is unchanged-to-worse; rollout/few-shot still lose → **KEEP (0 recommended), D1 evidence REOPENED** |
| 4 | **Hub dominance** — `NO PASS` | clip-local prototypes / hub damping do not reduce the ~0.95 per-clip top-1 dominance | corrected cache: frame 0.951 → segment 0.933; P1/P2/P3 dominance drops −0.2 % to −10.6 % (i.e. worse); GNN P1 max −9.8 %; C(K=256,τ=.05) −22.5 % but CI lower 18.0 % < 20 % | **I**: per-clip top-1 mode share on `P_t`; **P**: 120 single-action HMDB clips; **Y**: 128-d static encoder direction | OPEN (not cheap): needs multi-action T=32/64 clips or a static/dynamic two-channel representation |
| 5 | **A4 projector** — honest negative | 128→4096 ridge carries no usable off-mean signal; `send128=false` | full-rank ridge (528 384 params / 320 pairs): centred cosine 0.273, residual R² −0.028, gate (cc≥0.5 AND R²>0) failed | **I**: a p≫n full-rank ridge selected by CV as the probe of "available" signal; **P**: 320 pairs from 40 clips, dominated by a few classes | **RE-TESTED** (§3.3): capacity-matched rank sweep. Rank 16 gives R² +0.015 (positive) but cc 0.274 → gate still failed → **KEEP, reason corrected** |
| 6 | **Memetic value A/B** — no measurable benefit | meme representation is degenerate, not yet worth downstream wiring | ON−OFF chars −1838 (noise-compatible, n=8/1 rep); 21 producer triggers, distinct top meme **1**, `hits` always 6, 3/8 missions | **I**: producer specificity; **P**: 1 rep × 8 missions; **Y**: text missions never trigger the media channel | OPEN: fix producer specificity/coverage first (its own §0 recommendation), then re-run |
| 7 | **Memetic multiview** — meme view 6.3 % | the meme-graph view carries only 6.3 % of the predictable spread proxy | pooled join R² +0.0303; Shapley shares structural 28.9 % / word 64.8 % / meme 6.3 %; held-out delta vs best single view +0.0068 [+0.0037,+0.0169] | **P**: item-level outcome proxies from 4 heterogeneous sources (citations vs page views); **I**: item-level features, no propagation/thread outcome | OPEN (not cheap): outcome at the propagation granularity; per-source totals are ≤0 for 2/4 sources |
| 8 | **Image head +5 pp gate** — `NOT MET` on the 1k subset | trained 128→128 head misses the +5 pp top-1 gate on a 1k subset | 1k LOO: 0.199→0.244 (+4.50 pp, CI +1.94…+7.06); cache 1k LOO 0.207→0.248 (+4.10 pp) | **P**: 1k subset; **I**: which gallery/protocol defines the gate (LOO vs 6000-row train gallery) | **RE-TESTED** (§3.1): full 2k under the gate's own LOO protocol = **+3.40 pp [1.6,5.2]**; the recorded +5.60 pp is the *train-gallery* metric → **KEEP (gate not met), "full split meets it" REVERTED** |
| 9 | **Deployment matrix** — 324 honest reds | 216 false-ready + 108 already-not-ready cells; suite stays out of the green gate | honest oracle 325/649 (legacy 541/649); 216 false-ready (bpu/gpu selected cpu); 108 audio `ready=false` | **I**: declared-vs-selected backend oracle; **P**: 649 configs collapse to 61 unique docs, 1 effective data path; audio readiness probe semantics | **RE-TESTED** (§3.4): audio ONNX runs (4/4 finite, 4 distinct concepts) → 108 are probe false-negatives; real backlog **216**, not 324 |
| 10 | **Video segmentation** — corrected 3/5 FAIL | the published 4/5 PARTIAL PASS is retracted; clean frames fail 3/5 twice | pooled B/I 1.330/1.172 (≥2.0), distinct top-1 0.257/0.357 (≥0.70), G 0.211/0.251 (pass); within-seg Jaccard 0.825/0.805 (pass) | **I**: js_p75 segmentation + shared vocabulary; **Y**: legacy cache was 74.8/72.9 % duplicate frames (fixed with `-vsync 0`) | KEEP (already re-run on corrected extraction); G becomes protocol-dependent (passes shared, fails per-clip) |
| 11 | **Audio env gating** — lukewarm | 4-class decomposer drops frame accuracy but the gate decision metric passes | MUSAN frame acc 0.4369 vs 0.6248 (3-class-equivalent 0.6059, −1.89 pp); gate balanced acc **0.8287** at thr 0.50; 89.9 % true command words kept, 0/4 music hallucinations | **I**: frame accuracy vs gate balanced accuracy; **P**: MUSAN/FSC held-out | KEEP (decision metric ≥0.80; the frame-acc drop is the 4-class relabel, reported) |
| 12 | **Coverage 11.9 %** — "dead modules" | an isolated gateway exercised 2 854 of 24 058 project functions | 11.9 % B0, 21.3 % audit; zero-count split 19 450 trigger-missing / 354 flag-off / 1 053 Python; 2 390 dead-no-refs vs 2 251 referenced | **I**: "not exercised by one workload" read as "dead"; **P**: one 12-min workload, frontend TU not covered | MISREADING (clarified by the audit's own classification; not a product negative) |
| 13 | **Summary-model inertness** | all nine `summary_model` quality knobs are inert in production; local transformer path is unusable | identical output bytes for nHeads/nLayers/dFF/maxLen; `useTinyllama=false` emits a constant random-token string; production = keyword fallback | **I**: production path never reaches the local transformer; **Y**: TinyLlama call structurally broken | KEEP (code-level fact, verified by isolated runs) |
| 14 | **Hint-cache "no benefit"** (early claim) | the hint cache does not reduce model calls | the deployed binary never had the cache (`D6CA9051…`, 0 `hint-cache` strings) → 0 hits by construction; after deploy A/A: 1000→19.6 calls/1000 polls (−98.04 %), p95 2840.9→4.16 ms, 20/20 byte-equal | **I**: measuring a feature that was not in the running binary | **FLIPPED** → KEEP (deploy ladder in `next_moves_2026-11-24.md` M2; A/A in `m2_m3_2026-11-23.md`) |
| 15 | **Emotion PAD "reads nothing"** | mission PAD rows are constant zero, so emotion has no trajectory | isolated DB 0/1373 non-zero PAD rows; PAD variance 0 | **Y**: lexical layer was removed and no stimulus was wired | **FLIPPED** → `pad_and_corpus_fix.md`: 0/34 → **153/153** non-zero PAD rows, variances 0.0102/0.0063/0.0106 |
| 16 | **Transformers / llama.cpp "modes"** | the LLaVA/Qwen HTTP encoders, ResNet18 pipeline and historical I-JEPA variants are not live | LLaVA/Qwen HTTP encoders never instantiated, nothing on :8085; `resnet18_224` unreachable by name resolution; Meta I-JEPA ids have no local weights | **I**: registry names read as live models | KEEP (verified dead); do not quote them as capabilities |
| 17 | **LNN (c) 4096** — "identity 0.00095, LNN 170× worse" | LNN loses on 4096 frames | corrected: identity 0.0999, LTC 0.4409 (4.4×), CfC 0.4907, ridge 0.299 | **Y**: legacy cache was 84–100 % duplicate frames | MAGNITUDES RETRACTED, verdict survives (`matrix_vsync_audit.md` §4.5) |
| 18 | **Window-5 media rows** — empty text | 5/5 gateway media-row requests returned empty text | fixed by a gateway-side cue + retry: 20/20 non-empty, used>0; guard-off 0/5 | **I**: server EOS at the exact payload shape | **FLIPPED** → KEEP (`window5_units_empty_fix.md`; goal `completion_audit.md` item 1) |

---

## 2. Ranking — probability a missing why-layer flips it × cost to test the flip

### 2.0 The four questions (the readability-gate analogue)

The rows case generalises to four questions, asked in this order. Each
inventory row is tagged with the one that was doing the work.

| # | question | the rows-case answer | the tell |
|---|---|---|---|
| **Q1 payload** | was the content the hypothesis is about actually in the payload? | no — foreign gist-pooled media rows, 0/9 literal readback | a readability/positive-control gate was missing |
| **Q2 instrument** | did the parser/metric/probe preserve the outcome? | no — a trailing code fence replaced 7/24 deliverables | the mechanism gate was a side note, not a hard gate |
| **Q3 population** | is the measured population the one the claim generalises to? | no — 8 text missions, seeded caches | the claim used a deployment word ("missions") for a lab population |
| **Q4 metric** | is the reported statistic the decision rule's statistic? | no — the A/B read the deliverable, not the logged reply | point estimates quoted where a CI/protocol was required |

The image-head and A4 re-tests are **Q4** tests (same population, a different
statistic/protocol); the LNN and audio re-tests are **Q2** tests (the
instrument itself — the readout, the readiness probe — was changed). None of the
executed tests needed a new population, which is why they were the cheapest.

Cost is the **cheapest decisive test**, not the full re-run: 1 = minutes with
existing caches, 2 = tens of CPU-minutes, 3 = hours / new extraction or new
producer. "Failure mode that hid the effect" is what a re-test must remove.

| rank | candidate | P(flip) | cost | the ONE cheapest decisive test | expected failure mode that hid the effect | outcome |
|---|---|---|---|---|---|---|
| **1** | Image-head +5 pp gate (row 8) | **high** (protocol ambiguity is explicit) | **1** | recompute the paired delta on the **full 2000 pre-registered split** under the gate's own LOO protocol (cached vectors) | gate protocol never pre-registered: 1k LOO (+4.50) vs 2k train-gallery (+5.60); subset variance assumed without the full-split paired CI | **no label flip; "full split meets it" REVERTED** — full-2k LOO is +3.40 pp [1.6,5.2]; the two 1k halves span +2.9…+4.1, so subset variance is real but the full split still misses (§3.1) |
| **2** | A4 projector (row 5) | **medium** (R²≤0 is the classic p≫n symptom) | **1** | rank-limited (capacity-matched) ridge + the doc's centred-cosine gate on the same 320 pairs | 528 k-parameter ridge on 320 pairs: λ=100 CV "selected" a model that cannot generalise; R²≤0 read as "no signal" | **no label flip; reason flipped** — R² becomes +0.015 at rank 16, but centred cosine stays 0.274 << 0.5, so the gate still fails (§3.3) |
| **3** | LNN (row 3) | **medium** (the doc's own §7.2 calls it the top re-test) | **2** | diagonal readout skip `y = W_h h + s⊙x`, charged to the parameter budget, same rig/data/seeds | readout `W_h h` only: when `p>h` the model cannot reconstruct `x_t`, so the native MSE gap is structural, not architectural | **no label flip; D1 evidence FLIPPED** — 4.7–7.7× worse becomes 1.02–1.06× (tie); D4 still loses, so 0 recommended (§3.2) |
| 4 | Memetic value (row 6) | medium | 3 | fix producer specificity/coverage (distinct top=1, hits=6, 3/8) then re-run the A/B | representation degenerate before the downstream A/B: the payload never carried mission information | not run (needs the producer fix first) |
| 5 | Memetic multiview (row 7) | medium-low | 3 | model the outcome at the propagation granularity (thread/author), not item-level proxy | outcome proxies are item-level and genre-confounded; 2/4 per-source totals are ≤0 | not run |
| 6 | Hub dominance (row 4) | low-medium | 3 | multi-action T=32/64 clips + segment-level rows (single-action clips have one direction) | population is single-action HMDB: one dominant direction by construction; static component of the encoder | not run |
| 7 | Deployment matrix (row 9) | low (reason, not verdict) | **1** | run the audio ONNX data path on deterministic signals; if it runs, the 108 "not ready" reds are probe semantics | 108 audio reds come from a historical readiness probe, not from a failing runtime | **headline count flips**: 324 = 216 real false-ready + **108 probe false-negatives** (§3.4) |
| 8 | Coverage 11.9 % (row 12) | low (semantic) | 1 | re-read the audit's zero-count classification (already present) | "not exercised" read as "dead" | not run (classification already in the doc) |
| 9 | Video segmentation (row 10) | low (already re-run) | 1 | already corrected with `-vsync 0` | duplicate-frame cache | already done |
| 10 | Audio env (row 11) | low | 1 | already re-run: gate metric vs frame proxy | proxy metric (frame acc) vs decision metric (gate) | already done (KEEP) |

**Why the top three are the top three.** Each one is a verdict where the
recorded number is *true as measured* and the question is whether the
measurement instrument, not the world, produced the sign. Each has a cached
population and a deterministic metric, so the flip can be tested in isolation
in minutes-to-tens-of-minutes with no LLM, no GPU and no product change. The
lower rows need either a new population (multi-action clips, propagation
outcomes) or a product fix (producer specificity, audio probe), so they are
ranked down on cost, not because the why-layer is less plausible.

---

## 3. Executed tests

All three re-tests use **only** existing caches, write only under
`build/tmp/why_20261125/`, and leave the original result files untouched.

### 3.1 Image head on the full 2,000-image pre-registered split

Question: the 2026-11-24 UI round measured **+4.50 pp** on a 1 000-image subset
and recorded "the +5 pp gate is **NOT MET**", while the same doc recorded
"+5.60 pp on the full 2 000 split". Which number is the gate's number?

Method: the two cached vector matrices from the `io_training` run
(`build/tmp/iohead5/eval/held_raw.f32`, `held_head.f32`, 2 000 × 128;
`train_*.f32`, 6 000 × 128, with labels) are re-scored with (a) the exact
`tools/io_train_head.py::knn_metrics` protocol (gallery = 6 000 train rows) and
(b) the exact LOO closed-set protocol of
`build/tmp/ui2411/io_eval/run_io_head_eval.py::accuracy` (gallery = the scored
set, self masked), which is the protocol the 1 000-image gate actually used.
Paired McNemar + 10 000-resample paired bootstrap, seed 20261125.

| split | protocol | baseline top-1 | head top-1 | Δ top-1 | 95 % CI | McNemar |
|---|---|---|---:|---:|---|---|
| full 2 000 | train-gallery | 0.321 | 0.377 | **+5.60 pp** | [+3.60, +7.60] | 265/153, p=4.7e−8 |
| full 2 000 | **LOO (gate protocol)** | 0.252 | 0.286 | **+3.40 pp** | **[+1.60, +5.20]** | 207/139, p=3.0e−4 |
| 1k first-5/class | train-gallery | 0.328 | 0.380 | +5.20 pp | [+2.30, +8.10] | 138/86, p=6.2e−4 |
| 1k first-5/class | **LOO (gate protocol)** | 0.207 | 0.248 | **+4.10 pp** | [+1.60, +6.60] | 103/62, p=1.8e−3 |
| 1k second-5/class | LOO | 0.177 | 0.206 | +2.90 pp | [+0.60, +5.10] | 80/51, p=1.4e−2 |

Reading:

1. The LOO replication is **exact for the cache-space reference**: first-5/class
   gives 0.207→0.248, +4.10 pp, 103/62, CI [+1.6,+6.6] — `cache_1k_reference.json`
   reproduces to the digit. The UI round's +4.50 pp is the same test on
   runtime-preprocessed vectors (0.199→0.244), recorded separately; the two
   differ by the documented preprocessing shift, not by the protocol.
2. On the **full 2 000** under that same LOO protocol the delta is **+3.40 pp**
   (CI [+1.60,+5.20]); the CI lower bound is far below +5.0. The gate is **not
   met on the full pre-registered split either**.
3. The +5.60 pp the UI doc contrasted against the 1k subset is the
   **train-gallery** metric, a different task (a 6 000-row gallery makes the
   nearest-neighbour decision easier for both arms). It is not "the full split
   of the same measurement".
4. The "subset variance" explanation is **partly right and partly wrong**. Real
   subset variance exists: the two disjoint 1k halves give +4.10 and +2.90 under
   LOO, and the full 2k (+3.40) sits between them, so the 1k +4.50 (runtime
   vectors) was a high draw. But the doc's inference — "the full 2 000 split
   meets the +5 pp gate" — does **not** follow: under the gate's LOO protocol
   the full split is +3.40 [+1.60,+5.20], below +5. The +5.60 pp is the
   *train-gallery* metric, a different task. The two numbers cannot be compared
   directly anyway (the LOO gallery also grows from 1 000 to 2 000 distractors),
   which is exactly why the gallery convention must be pre-registered.
5. What survives: the head is a genuine, highly significant improvement
   (McNemar p=3e−4; +3.4 pp is above the roadmap's <3 pp kill threshold) but it
   does **not** clear the pre-registered +5 pp bar on any full-split protocol
   with a CI lower bound. The default-off decision is unchanged.

Artifact: `build/tmp/why_20261125/out/image_head_2k.json`,
script `build/tmp/why_20261125/image_head_2k.py`.

### 3.2 LNN with a budget-matched readout skip

Question: `lnn_fair_evaluation.md` §7 item 2 states its own most important
re-test: the liquid readout is `W_h h` only, so when `p > h` the model cannot
directly reconstruct `x_t`; a fairer variant allows `y = W_h h + W_x x`. Is
"NOT SUPPORTED" an architecture result or a readout result?

Method: import the **unchanged** `tools/lnn_fair_bench.py`; add one diagonal
skip `y = base(h) + s ⊙ x_t` (p parameters) to LTC/CfC/S4 and charge it to the
parameter budget, so `match_width` re-fits `h` to the same B. A **full** `W_x`
(p² params) is not budget-matchable because the protocol sets `p ≈ √B`, so it
would consume the whole budget; the diagonal skip is the minimal readout that
makes the identity pass-through representable, at ~3 % of B. Same data caches,
same source-level split seed 7, same PCA, same 800 steps, same seeds 0/1/2, same
irregular mask (30 % drops), same rollout/few-shot protocol, CPU only. Every
candidate is `matched=Y` (params within ±10 % of B) in every cell.

**D1 (real video, 600 HMDB clips × 24 frames) — native one-step MSE:**

| B | model | no skip | + diagonal skip | skip gain over no-skip (paired over sources) | linear | ratio to linear |
|---|---|---:|---:|---|---:|---:|
| 1k | LTC | 0.3915 | **0.0524** | **+85.8 %** [+84.4,+87.2] | 0.0509 | **1.03×** |
| 1k | CfC | 0.4851 | **0.0519** | **+88.5 %** [+87.4,+89.7] | 0.0509 | **1.02×** |
| 1k | S4 | 0.4258 | **0.0526** | **+86.9 %** [+85.6,+88.2] | 0.0509 | **1.03×** |
| 10k | LTC | 0.3233 | **0.0733** | +77.5 % [+75.6,+79.4] | 0.0694 | 1.06× |
| 10k | CfC | 0.3872 | **0.0709** | +81.5 % [+79.7,+83.2] | 0.0694 | **1.02×** |
| 10k | S4 | 0.3471 | **0.0723** | +79.2 % [+77.3,+81.0] | 0.0694 | 1.04× |
| 100k | LTC | 0.1231 | 0.0849 | +33.5 % [+31.5,+35.6] | 0.0729 | 1.16× |
| 100k | CfC | 0.0984 | 0.0818 | +19.4 % [+18.0,+20.9] | 0.0729 | 1.12× |
| 100k | S4 | 0.0968 | 0.0851 | +15.9 % [+14.3,+17.7] | 0.0729 | 1.17× |

Irregular and rollout tell the same story on D1: at 10k, CfC is **1.015×** linear
on irregular (0.0966 vs 0.0951) and **1.008×** on rollout@last (0.410 vs 0.407);
at 1k, CfC rollout is **1.001×** (0.3204 vs 0.3202). "Skip gain" above is the
paired relative reduction of the candidate's own error (positive = skip
better); it closes **97–99.6 % of the gap to linear** at 1k/10k. The original D1
lines were "best liquid 0.3233 at 10k vs linear 0.0694 (= 4.7× worse)" and
"rollout 0.610 vs 0.407".

One nuance for the 100k row: `linear` there is the **unmatched** reference
(16.6k params), and the protocol's best-classic rule uses it. Against the best
*params-matched* classic (MLP, 0.1346), CfC's 0.0818 is **39 % better**; that is
a matched-architecture win, but it is not the pre-registered comparison, so it
is reported and not counted as a KEEP axis.

**D4 (synthetic non-stationary, 2 000 × 32) — the same skip is not free:**

| B | model | no skip | + diagonal skip | skip gain | best classic | ratio |
|---|---|---:|---:|---|---:|---:|
| 1k | CfC | 0.1677 | 0.1786 | **−8.3 %** [−9.7,−6.9] | MLP 0.1594 | 1.12× |
| 1k | S4 | 0.1575 | 0.1691 | −7.5 % [−8.1,−7.0] | MLP 0.1594 | 1.06× |
| 10k | CfC | 0.1530 | 0.1635 | −7.7 % [−8.7,−6.6] | Transformer 0.1266 | 1.29× |
| 100k | CfC | 0.1498 | 0.1472 | **+1.8 %** [+1.1,+2.4] | Transformer 0.1393 | 1.06× |
| 100k | S4 | 0.1724 | 0.1636 | +4.4 % [+4.0,+4.8] | Transformer 0.1393 | 1.17× |

On D4 the skip **hurts** at 1k/10k: the data has real dynamics, and a
pass-through readout lets the model lean on "next ≈ current", which is a poor
predictor there (identity MSE 0.32 vs MLP 0.16). At 100k it helps CfC
marginally, but the Transformer still wins one-step. D4 rollout stays far worse
than the mean predictor (CfC 1.279, S4 3.121, mean 0.886), i.e. the
"long-horizon rollout collapses to the mean" conclusion is unaffected.

Reading:

1. **The D1 "liquid is 4.7–7.7× worse" claim was a readout artifact.** With a
   budget-matched pass-through, LTC/CfC/S4 are within 2–6 % of linear at 1k/10k
   on native, irregular and rollout. The doc's own §7 item 2 said this was the
   most important re-test; it is now run.
2. **The result is not "liquid wins".** On D1 it is a **tie** with linear (no
   axis win), and on D4 it is still a loss; the same skip that reveals D1
   parity removes the already-partial D4 one-step advantage. Under the v2 rule
   (win + tolerance + budget + ≥2 datasets incl ≥1 real + cross-seed stable),
   **0 candidates are recommended** — the global `NOT SUPPORTED` survives.
3. **The few-shot axis is lr-confounded, not evidence.** After the skip the
   liquid models behave like linear and 5-step SGD at lr=1e-2 destroys them
   (−34 % to −2 228 %), exactly as it destroys linear (−613 % at 10k D1). The
   baseline's +28 % few-shot "advantage" was "improving a lot from a bad
   starting point" — the doc already refused to count it as a usable win. A
   future few-shot test must pre-register readout-only / lr=1e-3 adaptation.
4. **Cross-seed stability is fine** (sd/mean ≤ 0.03 for CfC/S4; LTC D4
   0.055–0.069), so the parity is not a seed lottery.
5. **Cost still disqualifies the "lightweight" claim**: at B=10k, CfC is
   2.04 ms/step vs linear 0.05 ms (≈40×) at equal FLOPs to GRU, and LTC is
   5.01 ms with 2.6× FLOPs (≈100× linear CPU).

6. **Scoped consequence for the proposed memory seam**
   (`active_inference.hpp::LatentTransitionModel`, one-step latent transition):
   the architecture is no longer *disqualified by accuracy* on real video — it
   is an equal of ridge/linear at 1k/10k. It is still not worth integrating,
   because it is an equal at 30–70× CPU and worse on the synthetic dynamic
   task. That is a reason change, not a decision change.

Artifacts: `build/tmp/why_20261125/lnn_D1_diag.log`,
`lnn_D4_diag.log`, `out/lnn_skip_analysis.json`,
`build/tmp/lnn_fair/results_{D1,D4}_skipdiag.json` (originals untouched).

### 3.3 A4 projector, capacity-matched

Question: the recorded negative is centred cosine 0.273 / residual R² −0.028 on
320 pairs from a **528 384-parameter** ridge. Is R² ≤ 0 the absence of linear
signal, or the failure of a p ≫ n estimator?

Method: identical cache (`matrix_T8_40_vsync0`), identical clip-grouped 5-fold
CV (folds seed 20261121), identical per-feature standardisation and λ sweep, but
the map is constrained to rank r (fit in the train fold's target PCA basis and
lift back). Pre-declared primary `r = round(√256) = 16` (the same `p≈√B`
capacity rule the LNN protocol uses); ranks 4–128 are reported. Gate is the
doc's own: centred cosine ≥ 0.5 **and** residual R² > 0.

| model | params | centred cosine | residual R² | raw cosine | gate |
|---|---:|---:|---:|---:|---|
| full-rank (recorded) | 528 384 | 0.2728 | −0.0282 | 0.9700 | FAIL |
| rank 128 | 544 768 | 0.2730 | −0.0276 | 0.9700 | FAIL |
| rank 64 | 274 432 | 0.2732 | −0.0258 | 0.9701 | FAIL |
| rank 32 | 139 264 | 0.2733 | −0.0190 | 0.9703 | FAIL |
| **rank 16 (primary)** | **71 680** | **0.2740** | **+0.0151** | 0.9714 | FAIL (cc < 0.5) |
| rank 8 | 37 888 | 0.2637 | +0.0395 | 0.9722 | FAIL |
| rank 4 | 20 992 | 0.2422 | +0.0514 | 0.9726 | FAIL |

Reading:

1. The R² sign **does flip**: at rank ≤ 16 the capacity-matched projector has a
   positive residual R² (+0.015 at the primary rank, +0.051 at rank 4). The
   recorded "worse than predicting the mean" was an **overparameterisation
   artifact** of the 528 k-param ridge, not a property of the data.
2. The effect size does **not** flip: centred cosine stays 0.24–0.27 at every
   capacity, far below the 0.5 acceptance gate. So "no usable linear signal"
   is too strong — there *is* a small positive off-mean signal, about a quarter
   of the residual direction — but it is not enough to license
   `send128=true` under the projector's own gate.
3. The full-rank fit reproduces the recorded numbers exactly (0.2728 / −0.0282),
   so the comparison is against the same instrument, not a re-implementation.
4. **A flag-level flip that must not be over-read.** The trainer's own
   `informative` flag is `cc > 0.2 AND R² > 0`; the corrected full-rank fit is
   False only because R² is −0.028, and the rank-16 fit would set it **True**
   (cc 0.274, R² +0.015). That flag is *weaker* than the documented acceptance
   gate (cc ≥ 0.5 AND R² > 0), which still fails. The rank-16 result is
   therefore a reason to keep the A4 question open, not a licence for
   `send128=true`.

Artifact: `build/tmp/why_20261125/out/a4_projector_rank.json`,
script `build/tmp/why_20261125/a4_projector_rank.py`.

### 3.4 Bonus (cost 1): the 108 audio "not ready" matrix cells

Question: `deployment_matrix_oracle_fix.md` reports **324 honest reds**, but
also says 108 of them (audio encoder/decoder, `bpu` cells) fail only because of
a "historical audio probe" while "the model is actually runnable and the data
path proves it". Is the runtime there or not?

Method: load the shipped `additive_jepa/speech_encoder/best.onnx` and
`speech_decoder/best.onnx` with onnxruntime 1.19.2 (CPUExecutionProvider), run
four deterministic 16 000-sample signals (440 Hz sine, 880 Hz sine, white
noise, silence) through the encoder and one concept through the decoder.
Read-only model files; no gateway, no server, no GPU.

| check | measured |
|---|---|
| encoder input/output | `waveform [1,1,1,16000]` → `concept [1,128,1,1]` |
| all outputs finite | **yes** (4/4) |
| distinct concepts among 4 signals | **4/4** (distinct float32 hashes, norms 2.26–7.46) |
| decoder output | shape `[1,1,1,15872]`, finite, std 0.351, max |x| 0.633 |
| pairwise cosine | sine440~others 0.007–0.033; sine880~silence 0.573; noise~silence **0.960** |
| **runnable** | **yes** |

Reading: the shipped audio ONNX path **does** run on this host and produces
finite, input-dependent concepts and a finite decoder output. The 108
`ready=false` audio cells are therefore the **stale readiness probe**, not a
runtime failure: the headline "324 honest reds" decomposes to **216 real
false-ready** + **108 probe false-negatives**. The product still has a real
backend-honesty problem (declared `bpu`/`gpu`, selected `cpu`), but the audio
count is an instrument artifact. Second honest note: silence and noise encode to
cosine 0.96, so this encoder is runnable but not discriminative for silence —
readiness, not quality.

Artifact: `build/tmp/why_20261125/out/audio_probe.json`,
script `build/tmp/why_20261125/audio_probe.py`.

---

## 4. Verdicts

| # | verdict | decision | evidence that would settle it |
|---|---|---|---|
| 3 | LNN | **KEEP (global: 0 recommended); REOPEN (D1 evidence + memory seam)** | a candidate that wins an axis and stays within tolerance on the others on ≥2 datasets incl ≥1 real, budget-matched. The skip already shows D1 is a tie at 1k/10k, so the old "4.7–7.7× worse" line must not be quoted; D4 still loses and the skip hurts there |
| 5 | A4 projector | **KEEP (projector negative); REOPEN (the "no linear signal" reason)** | centred cosine ≥0.5 with R²>0 at a capacity-matched rank, or ≥2 000 diverse pairs (≥50 clips/≥10 classes) with the same gate. At 320 pairs the rank-16 R² is +0.015 but cc is 0.274, so the gate is still failed |
| 8 | Image head | **KEEP (gate not met); explanation REVERTED** | a pre-registered gallery convention plus a full-split CI lower ≥+5 pp. LOO full 2k = +3.40 [+1.6,+5.2]; train-gallery full 2k = +5.60 [+3.6,+7.6]. The head is a real +3.4 pp effect (p=3e−4), above the <3 pp kill line, but not at the +5 pp bar |
| 4 | Hub dominance | **REOPEN** | multi-action T≥32 clips with a dominance baseline below ~0.8 would make the 0.95 a data property, not an encoder property; a static/dynamic two-channel representation that drops dominance ≥20 % with B/I ≥0.90 |
| 6 | Memetic value | **REOPEN** | producer specificity (distinct top > 1, coverage ≥6/8 missions) then the same frozen A/B |
| 7 | Memetic multiview | **REOPEN** | outcome modelled at the propagation granularity (thread/author) with per-source totals > 0 |
| 9 | Deployment matrix | **KEEP (real reds) + count corrected** | product fixes bpu/gpu selection; then the suite can join the green gate. The 108 audio reds are probe false-negatives (§3.4), so the real backlog is 216 false-ready configs, not 324 |
| 10 | Video segmentation | **KEEP (corrected)** | a re-run on multi-action/longer clips with the same pre-registered 5 criteria. G is protocol-dependent (passes shared, fails 018045a per-clip) |
| 11 | Audio env | **KEEP** | gate balanced accuracy ≥0.80 already met (0.8287); a 3-class-equivalent regression >5 pp would reopen (current −1.89 pp) |
| 12 | Coverage 11.9 % | **KEEP (semantic correction)** | a workload that actually triggers the 19 450 trigger-missing functions; the 11.9 % is one workload's function reach, not a dead-code census |
| 13 | Summary inertness | **KEEP** | any quality knob that changes output bytes without the local transformer |
| 14 | Hint cache | **KEEP (already flipped)** | the A/A is on the deployed binary; production install is the remaining step |
| 15 | Emotion PAD | **KEEP (already flipped)** | 153/153 non-zero rows reproduced in isolation |
| 16 | Transformers/llama.cpp modes | **KEEP** | a live call path that instantiates them |
| 1/2 | Rows A/B / relevance | **KEEP** (row 2) | the parser fix that would make rows-only a substitute at as-shipped level |

**The only fully REVERTed claim** is the image-head sentence "the full 2 000
split meets the +5 pp gate": it is true only under the train-gallery metric,
not under the gate's own LOO protocol (§3.1). No *product* decision is
REVERTed: every row above keeps the decision it had, with a sharper reason.
The three REOPENs (hub dominance, memetic value, memetic multiview) are the
rows whose next test needs a new population or a producer/product fix, not a
re-scoring.

---

## 5. What this exercise says about the "why-layer"

1. **A verdict is only as good as its instrument's population.** Three of the
   eighteen verdicts examined here (rows, hint cache, PAD) were measuring a
   payload that was never delivered or a binary that did not contain the
   feature. The tell is always the same: the mechanism gate (was the thing
   actually delivered?) was missing or was recorded as a side note.
2. **Sign and size can have different causes.** The A4 R² sign flipped with
   capacity but the effect size did not; the image-head +5.60 flipped to +3.40
   with the gallery convention but stayed a real, significant effect. A
   why-layer re-test should report both separately, not collapse them into one
   "flipped/not flipped".
3. **The cheapest decisive test is usually a re-scoring, not a re-run.** Three
   of the four tests here cost minutes because the population was already
   cached and only the metric/instrument changed. The LNN test needed training
   because the instrument is the model itself.
4. **A missing why-layer is not an excuse.** KEEP can be the right answer: the
   image head and A4 both survive a sharper instrument. The value of asking why
   is that the surviving verdict now has the right reason — which is what makes
   the next falsifier cheap to state.

## 6. Reproduction

```powershell
cd E:\079\v6.0Alixander\phoenix
$py = "runtime_store\venvs\vision-cu111\Scripts\python.exe"

# 3.1 image head, full 2k, both protocols (seconds)
& $py build\tmp\why_20261125\image_head_2k.py

# 3.3 A4 capacity-matched projector (seconds)
& $py build\tmp\why_20261125\a4_projector_rank.py

# 3.4 bonus: audio ONNX readiness probe (seconds)
& $py build\tmp\why_20261125\audio_probe.py

# 3.2 LNN readout skip (CPU, ~tens of minutes per dataset; two processes)
& $py build\tmp\why_20261125\lnn_skip_bench.py --dataset D1 --threads 6 --suffix _skipdiag --skip diag
& $py build\tmp\why_20261125\lnn_skip_bench.py --dataset D4 --threads 6 --suffix _skipdiag --skip diag
& $py build\tmp\why_20261125\analyse_skip.py _skipdiag
```
