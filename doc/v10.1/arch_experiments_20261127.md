# Architecture experiments — round 2 execution (2026-11-27)

Status: **EXECUTED, ISOLATED ONLY.** Four cheap decisive experiments from
`doc/v10.1/architecture_ideas_20261127.md` (§3.2 #1, §2.2 #1, §4.2 #1, §5.2 #1)
were run on the box, each against its pre-registered gate. No `compile.bat`, no
`compile_gtest.bat`, no git commit, no restart and no stop of production.

Production state during the whole round (observed read-only, checked before and
after every experiment):

| role | value |
|---|---|
| gateway `:5096` | pid **23536**, exe sha256 **`BC481D83…`** (48,308,625 B), `main.httpThreads=8` |
| llama `:8082` (resident 8B, lease target) | pid **15268** — never stopped/restarted |
| llama `:8093` (1.5B CPU) | pid **14108** — never stopped/restarted |
| llama `:8100` (granite 1B CPU) | pid **20300** — never stopped/restarted |
| git HEAD | `a7a6ac0e9387f59c1af1ce721da963b4582b21e9` (unchanged; working tree has pre-existing edits, none committed by this round) |

Two private ports were used (`127.0.0.1:5117/5118` for the T4 sidecar) and both
were freed at the end; the only private processes started (the warm encoder
service and the sidecar) were terminated. Experiment 3 leases the **resident**
8B over HTTP, so it allocates **0 MiB** of new VRAM; experiments 1/2/4 are
CPU-only and allocate no VRAM.

### The pre-registered gates (restated before the numbers)

| # | experiment | gate | kill / meaning |
|---|---|---|---|
| 1 | T2.1 mission-clustered rows bootstrap | CI lower of Δ_add (BOTH−PROMPT) **> 0** at mission level (8 clusters, 10k draws) | CI lower ≤ 0 ⇒ the recorded +18.75 pp is not a default-on result; the 96/arm confirmation is mandatory |
| 2 | T1.1 paired multi-action hub falsification | Gate 1: pooled B/I ≥ 2.0 on composites **and** ≥2 of 3 known joins recovered ±1 frame. Gate 2: Δ = dom(composite) − mean dom(its 3 segments); Δ ≥ +0.10 with CI lower > +0.05 ⇒ content; \|Δ\| ≤ 0.03 with CI inside ±0.05 ⇒ representation | Gate 1 fail ⇒ the metric is not measurable on multi-action clips at this cost |
| 3 | T3.1 utilisation at GPU weight sum 0.85 | util mean ≥ **80 %**, GPU-s/window ≥ **72 s**, health p95 ≤ **54 ms**, VRAM max ≤ baseline + **64 MiB**, **0 TDR** | util < 70 % at 0.85 ⇒ supply/queueing-bound, not weight-policy-bound |
| 4 | T4.1 warm encoder behind `ServerClient` | 50-image cold index ≤ **8 s** (from ~45 s), query p95 ≤ **300 ms**, 50/50 vectors equal to the one-shot path (max\|Δ\| ≤ **1e-5**) | vectors differ ⇒ preprocessing diverged; build > 15 s ⇒ fixed cost is not where the breakdown says |

---

## 0. Answers first

| # | experiment | measured | gate | decision |
|---|---|---|---|---|
| 1 | mission-clustered rows bootstrap | point **+18.75 pp**, cluster CI **[+0.00, +40.63]** pp; naive i.i.d. CI [+3.12, +34.38] | CI lower **= 0.0, not > 0** → **FAIL (not justified)** | **NEEDS DATA** — the 96/arm (96 mission-runs/arm, 288 runs) confirmation is mandatory; the frozen KEEP is not a default-on result |
| 2 | multi-action hub | composites: dominance **0.569**, B/I **3.72**, 9 segments, both internal joins in **24/24**; segments: dominance **0.817**, B/I 1.41 | Gate 1 **PASS**; Gate 2 literal **neither branch** (Δ **−0.247** [−0.319,−0.173]) | **ADOPT data-scoping** — 0.95 does **not** survive 3-action content; it is a content property, representation work stops. Gate-text sign is defective (recorded) |
| 3 | utilisation 0.52 → 0.85 | util mean **86.65 %**, GPU-s **79.04 s = 87.8 %**, health p95 **25.3 ms**, VRAM max **5885** vs base 5864 (**+21 MiB**), **0 TDR** | **PASS** (all five) | **ADOPT** — 0.85 is free on this box; it is the highest weight that passes |
| 4 | warm encoder sidecar | cold index **1.883 s** (wall 1.976 s), query p95 **58.0 ms**, equality **max\|Δ\| = 0.0** (50/50) | **PASS** (all three) | **ADOPT in isolation**; production activation needs the one seam change + service lifecycle, not done here |

---

## 1. T2.1 — Does the rows +18.75 pp survive the deployment statistic?

**Question.** The frozen A/B has 8 missions × 3 reps × 3 arms = 72 paired
mission-runs and recorded BOTH−PROMPT = +18.75 pp [+3.12, +34.38] with a
pair-level i.i.d. bootstrap. The deployment unit is the **mission**, not the
rep, so the correct interval resamples the **8 mission clusters**.

**Data.** `build/tmp/rows_relevance_20261125/analysis/per_mission.csv` (frozen
`rows_ab_relevance.md` §14); primary endpoint = strict 4-fact pass rate,
`BOTH − PROMPT` per `(mission, rep)`. The point estimate reproduces the frozen
+18.75 pp exactly (18.75 = mean of the 24 deltas), which validates the input.

**Method.** 10,000 cluster-bootstrap draws, seed 20261125 (the frozen analysis
seed): draw 8 missions with replacement, average **all 3 reps** of each drawn
mission; percentile 2.5/97.5. A second seed (20261127) gives the same bounds.

| statistic | value |
|---|---|
| arm rates (24 runs each) | PROMPT **0.7812**, ROWS 0.7083, BOTH **0.9688** |
| **BOTH − PROMPT point** | **+18.75 pp** |
| **mission-cluster CI** | **[+0.0000, +40.6250] pp** — lower is **not > 0** |
| naive i.i.d. pair CI (pseudo-replicated) | [+3.12, +34.38] pp |
| draw distribution | 95.70 % > 0, **2.43 % exactly 0**, 1.87 % < 0; q05 = +3.125, median = +18.75, q975 = +40.625 |
| mission-level sign test | **+4 / −1**, two-sided p = **0.375** |
| ROWS − PROMPT (mission level) | −7.29 pp, CI [−29.17, +13.54] |

Per-mission BOTH−PROMPT means (3 reps each):

| mission | rel-01 | rel-02 | rel-03 | rel-04 | rel-05 | rel-06 | rel-07 | rel-08 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Δ_add (pp) | +25 | 0 | 0 | **−25** | +50 | **+75** | 0 | +25 |

**Why the CI lower is 0 and not positive.** Four missions have a mean of
exactly 0 and one is negative; the positive mass is three missions (rel-05,
rel-06, rel-08) plus half of rel-01. The 2.5th percentile of the cluster
bootstrap lands on a draw built from zero-mean missions, so it is exactly 0.0
(2.43 % of draws are exactly 0). The interval is about **1.3× wider** than the
naive i.i.d. interval (40.6 pp vs 31.3 pp) and its lower bound moves from
+3.12 pp to 0 — the pseudo-replication the frozen analysis carried.

**Gate / decision.** The pre-registered condition is **CI lower > 0**. It is
**not met** (0.0 is not > 0). Therefore:

> **The recorded +18.75 pp is NOT a default-on result. The 96/arm confirmation
> run is mandatory** — 96 mission-runs per arm (24 missions × 4 reps) × 3 arms
> = **288 runs**, because the 8-mission population cannot establish a positive
> mission-level lower bound: the effect is carried by 3 of 8 missions, one
> mission is negative, three are exactly zero, and the mission-clustered SE is
> ~11.3 pp (MDE ≈ 32–36 pp at 8 clusters). Default-on must wait for the powered
> population.

This is a **"needs data"** decision, not a rejection of the rows channel: the
BOTH arm is at 96.9 % (near ceiling), and the effect is a deliverable-
completeness effect. But the one-day confirmation is not optional.

---

## 2. T1.1 — Paired multi-action falsification: is 0.95 content or representation?

**Question.** All prior hub numbers are on 2 s **single-action** HMDB51 clips
where frames are 0.92 collinear and 0.96 aligned with the clip mean. If a clip
genuinely contains three actions and the dominance still reads ~0.95, the hub is
a representation defect; if dominance falls toward 1/3, the 0.95 was a property
of single-action content.

**Design (pre-registered, paired).** From local HMDB51 (51 classes, 6,766 AVIs),
a deterministic seed-20261127 selection built **24 composites** and their
**72 own segments**:

* each composite = 3 distinct action classes, 11 + 11 + 10 = **32 frames**, two
  internal joins at frames **11** and **22** (three action starts: 0, 11, 22);
* each own segment = the full **16-frame** trajectory of one source clip;
* every frame is encoded by the **same 128-d additive_jepa ONNX encoder**, with
  the same preprocessing as `video_meme_segmentation.extract_live128`;
* 72 × 16 = **1,152 unique frames** encoded in **36.6 s** (the 768 composite
  frames are re-used from the same tensors, so the paired comparison is exact,
  not a second decode);
* probe = the shipped `hub_rework_probe.py` definition: global **K=16**
  prototypes fit on the corrected 120-clip discovery cache, **τ=0.10**,
  **js_p75** meaning segmentation, shared-vocabulary
  `dominance_seg_common`; B/I pooled = Σ boundary JS / Σ interior JS.

Pipeline sanity: on the 120-clip discovery cache this run reproduces
**dominance 0.9333 / B/I 1.330**, against the published corrected numbers
**0.933 / 1.3** — the probe is the same one, not a look-alike.

**Results.**

| set | n | frames | dominance mean (sd) | B/I pooled | segments/clip | coverage |
|---|---:|---:|---|---:|---:|---:|
| **composites** (3 actions) | 24 | 32 | **0.5694** (0.1681) | **3.7172** | 9.00 | 0.375 |
| **own segments** (1 action) | 72 | 16 | **0.8167** (0.2116) | 1.4095 | 5.00 | — |

**Gate 1 — segmentation validity on multi-action clips.**

* pooled B/I on composites = **3.717 ≥ 2.0** ✓
* known joins: **48/48 internal joins recovered within ±1 frame**; **both**
  internal joins recovered in **24/24** composites; all three action starts
  recovered in **24/24** (the literal "≥2 of 3" condition needs ≥1 internal
  join per composite, met 24/24) ✓

→ **Gate 1 PASS.** The segmentation metric *is* measurable on 32-frame
3-action composites, and it finds the real joins.

**Gate 2 — paired dominance delta.** Δ = dom(composite) − mean dom(its 3 own
segments), paired bootstrap 2,000 draws, seed 20261127:

| quantity | value |
|---|---|
| Δ point | **−0.2472** |
| Δ 95 % CI | **[−0.3194, −0.1731]** |
| mirrored Δ′ = segments − composite | **+0.2472**, CI **[+0.1731, +0.3194]** |
| composites with lower dominance than their segments | **20 / 24** (3 higher, 1 tie) |
| content branch (Δ ≥ +0.10, CI lower > +0.05) | **false** |
| representation branch (\|Δ\| ≤ 0.03, CI inside ±0.05) | **false** |

**Verdict, and the pre-registration defect.** Applied literally, the gate fires
**neither** branch: the measured Δ is large and **negative**, whereas the
"content" branch was written as Δ ≥ **+0.10**. That branch is unreachable by the
mechanism it was meant to test: if a 3-action clip is segmented into 3 actions,
dominance must **fall** (1/3–1/2), not rise. The measured direction is exactly
the §4 H2 prediction of `hub_dominance_rework.md`:

> "If H2's baseline dominance is already far below 0.95 on multi-action clips
> (e.g. ≤ 0.8), the 0.95 on single-action clips was a data property and the hub
> item closes as data scoping."

Composites read **0.569 ≤ 0.8** and their own single-action segments read
0.817. So, on the stated intent ("does 0.95 survive when the clip genuinely
contains more than one thing?"), the answer is **no**: dominance falls by
**0.247** with a CI excluding zero, the real joins are recovered, and the hub
is content-coupled.

**Decision: ADOPT the data-scoping conclusion; REJECT further
representation-layer work. The hub item closes.** The mechanical gate-text
result (neither branch) is recorded as a **sign defect in the pre-registration**,
not as a representation pass. Do not run the 40-clip escalation: the observed
effect is far outside the 0.03–0.10 middle band, and the direction is already
decisive. The KPI reframe (corpus distinct-id coverage / per-segment novelty as
the product KPI; per-clip top-1 as a diagnostic) is justified by this result.

---

## 3. T3.1 — Utilisation ceiling is policy: weight sum 0.52 → 0.85

**Protocol.** An isolated copy of `build/tmp/util_20261125/` was run unchanged
except for the two GPU-capable class weights in `scheduler.py`:

| class | old weight | new weight |
|---|---:|---:|
| `rsi` (RSI drill, lease) | 0.40 | **0.68** |
| `w7` (W7 RAG, lease) | 0.12 | **0.17** |
| **GPU weight sum** | **0.52** | **0.85** |

`w23`/`w1` (slice classes) are still refused by the 6G tier/guard and fall
back to CPU; `w5` (CPU) is unchanged. Same 90 s window, same 3,652 prompt /
456 gen lease workload, same `demo.py --baseline 60 --demo 90 --after 45`.
The lease is over HTTP to the resident `:8082` 8B (0 MiB new VRAM); production
`:5096` is sampled for health only.

**Results (2026-11-27 23:18–23:22 +08:00, 217 s run).**

| endpoint | baseline 60 s | demo 90 s | pass? |
|---|---:|---:|---|
| **GPU util mean** | 10.03 % | **86.65 %** | **≥80 % ✓** |
| util median / p95 | 1.0 / 74.0 | **95.0 / 100.0** | — |
| share of samples <10 % | 83.3 % | **3.1 %** | — |
| **GPU-seconds in window** | 9.9 | **79.04 s = 87.8 %** | **≥72 s ✓** |
| lease units completed | — | **50** (45 RSI, 5 W7) | — |
| **production health p95** | 26.9 ms | **25.3 ms** | **≤54 ms ✓** |
| health failures | 0 | **0** | ✓ |
| **VRAM max** | 5864 MiB | **5885 MiB** | **base +21 MiB ≤ +64 ✓** |
| **TDR events in window** | — | **0** (Display/nvlddmkm 4101 count 0) | **0 ✓** |
| new compute apps / aborts | — | **none / none** | ✓ |
| production pids | 23536 / 15268 / 14108 / 20300 | **same four** | ✓ |

Per-class: RSI 45 units, **60.35 GPU-s** vs 61.2 s quota; W7 5 units,
**18.69 GPU-s** vs 15.3 s quota (one 3.7 s W7 unit is coarse relative to a
15.3 s quota, hence the slight overshoot). Prefill is 70.3 % of GPU time.
CPU jobs during the window: W2/W3 matmul 28.44 GFLOPS (control 29.64, −4.0 %),
W1 4-thread 19.23 GFLOPS.

**Verdict: PASS on every pre-registered gate. ADOPT weight sum 0.85** as the
shipped default. The 53.76 % of the 0.52 run was **deliberate headroom encoded
in the weight table**, not a hardware ceiling: at 0.85 the same card delivers
79.04 GPU-s (87.8 % of the window) with 0 TDR, +21 MiB VRAM and *better*
production health p95 than baseline. Caveat for the record: the baseline was
10.0 % (not the 1.48 % of the earlier quiet window) because other host work was
running; the demo window is the measured comparison and still passes by a wide
margin.

---

## 4. T4.1 — Warm encoder behind the existing `ServerClient` seam

**The defect.** The shipped image path calls `tools/local_onnx_runner.py`
once per image (`video_model.cpp:162` `_popen`; `local_onnx.cpp:564`; the
runner builds one `InferenceSession` per process). Per call: imports ~0.785 s +
session load ~0.845 s + `session.run` ~0.095 s. A 50-image index therefore
spends ~94 % of its time on process/session fixed cost. The encoder input is
statically `[1,3,224,224]`, so batching is not available without a re-export.

**Implementation (isolated, no production flag touched).**

| file | role |
|---|---|
| `tools/warm_onnx_encoder.py` | `WarmOnnxEncoder`: one `InferenceSession` per model path for the process lifetime, `run()` with the **same logical API** as `local_onnx_runner.run()` (`model, input_name, input_shape, input_floats, output_name, output_shape`), plus the client-side image preprocessing |
| `tools/warm_onnx_service.py` | persistent localhost service; `GET /health`, `POST /encode`; one warm session, serialized `session.run` |
| `tools/warm_onnx_client.py` | the `ServerClient` seam adapter: `WarmOnnxClient.run()` returns the **same dict shape** as `runLocalOnnx` (`ok/provider/floats/runMs/sessionLoadMs`), auto-starts the service once, keeps it warm; CLI argument-compatible with `local_onnx_runner.py`; `--stop-service` for cleanup |
| `tools/vision_search_sidecar.py` | isolated frontend (`127.0.0.1:5117`) with production-shaped `/vision/analyze` and `/vision/search` (`ok`, `embeddingDim`, `queryMs`, `index.buildMs`, `results[].score`), routed through the warm client |
| `build/tmp/arch_experiments_20261127/exp4/measure_warm_encoder.py` | the measurement harness (50 images, 20 queries, equality vs one-shot) |

The one-shot runner is untouched and remains the fallback. The image head is
**off** in the sidecar (the head is a separate 128→128 MLP applied by the C++
host; it is not part of this seam). Equality is measured on **identical float32
tensors** fed to both paths, which is exactly the unit the seam replaces (the
C++ preprocessing stays where it is).

**Measurement** (50 tiny-imagenet images, 128-d, CPU, 20 queries; the warm
service was started once and the session load is reported separately):

| endpoint | one-shot path | warm sidecar | gate |
|---|---:|---:|---|
| **50-image cold index** | **34.79 s** (695.8 ms/img) | **1.883 s** (37.7 ms/img; wall 1.976 s) | **≤8 s ✓** |
| index count / skipped | 50 / 0 | **50 / 0** | — |
| **query p95 (wall)** | 1,599.4 ms (production, frozen record) | **58.0 ms** (server `queryMs` p95 33.2 ms) | **≤300 ms ✓** |
| query mean / max (wall) | — | 42.2 / 65.4 ms | — |
| warm encode, 50 images | — | **1.70 s** (34.0 ms/img, p95 46.1 ms) | — |
| session load (once) | 845 ms per call | **258.6 ms once** | — |
| **vector equality, 50/50** | — | **raw max\|Δ\| = 0.0**; normalized max\|Δ\| = 0.0; min cosine 0.99999982 | **≤1e-5 ✓** |

Speedup on the same host/tensors: **18.48×** for the cold index (34.79 s →
1.883 s); against the production 44.25 s index the build is **23.5×** faster.
Query p95 moves from 1,599 ms to **58 ms**. The gate is met with large margin,
and the vectors are bit-identical to the one-shot path (raw max|Δ| exactly 0),
so preprocessing/session semantics did not diverge.

**Verdict: PASS. ADOPT in the isolated sidecar.** Production activation is a
controlled change, not done in this round: (a) start
`tools/warm_onnx_service.py` once at gateway boot, (b) route the
`runLocalOnnx` call site to the localhost `/encode` endpoint (the
`WarmOnnxClient` is the reference client), (c) keep the one-shot runner as the
fallback. Nothing in production was enabled or restarted; ports 5117/5118 are
free and the private processes are stopped.

---

## 5. What this changes in the decision board

1. **Rows default-on: not yet.** The measured effect is unchanged (+18.75 pp),
   but the deployment statistic (mission) has a CI lower of exactly 0. The next
   spend is the **96/arm** confirmation (288 runs), not a config flip. This also
   means the round-2 "KEEP" in `rows_ab_relevance.md` must be quoted with its
   mission-clustered interval, not the pair-level one.
2. **Hub: closed as data scoping.** Do not fund clip-local prototypes, H1,
   K=256, or any representation variant. The encoder expresses three actions
   when the content has three actions (dominance 0.569, B/I 3.72, joins 48/48);
   0.95 was a single-action property. Correct the pre-registered Δ sign before
   quoting this experiment.
3. **Utilisation: 0.85 ships.** The 0.52 table was the ceiling; 0.85 yields
   86.65 % with 0 TDR and +21 MiB. The remaining >80 % work is a *supply*
   question (backlog, coarser units), exactly as §4.3 of the ideas doc said.
4. **Image latency: warm encoder is ready.** The 45 s index was a process
   cost; 1.883 s and 58 ms p95 are measured with bit-identical vectors. The
   rollout is the one seam change + service lifecycle, not a model change.

**Not executed in this round (out of the requested four):** T5.1 memetics power
arithmetic and the status-endpoint activation/soak. Their published numbers
stand; they were not re-run here.

---

## 6. Artifacts (all private, under the tree)

Experiment 1:
* `build/tmp/arch_experiments_20261127/exp1/bootstrap_by_mission.py`
* `build/tmp/arch_experiments_20261127/exp1/mission_cluster_bootstrap.json`

Experiment 2:
* `build/tmp/arch_experiments_20261127/exp2/build_composites_and_probe.py`
* `build/tmp/arch_experiments_20261127/exp2/composites72.npz` (72×16×128 encoded segments)
* `build/tmp/arch_experiments_20261127/exp2/exp2_results.json`
* `build/tmp/arch_experiments_20261127/exp2/run.log`

Experiment 3:
* `build/tmp/arch_experiments_20261127/exp3/{demo.py,scheduler.py,sampler.py,cpu_job.exe,vram_tier.exe}` (isolated copy; weights edited **only here**)
* `build/tmp/arch_experiments_20261127/exp3/run_exp3.ps1`
* `build/tmp/arch_experiments_20261127/exp3/results_085/{tier.json,plan.json,prestate.json,poststate.json,baseline.jsonl, demo.jsonl, after.jsonl, evidence.json, demo_jobs.json, cpu_control.json, demo_console.log}`

Experiment 4:
* `tools/warm_onnx_encoder.py`
* `tools/warm_onnx_service.py`
* `tools/warm_onnx_client.py`
* `tools/vision_search_sidecar.py`
* `build/tmp/arch_experiments_20261127/exp4/measure_warm_encoder.py`
* `build/tmp/arch_experiments_20261127/exp4/exp4_results.json`
* `build/tmp/arch_experiments_20261127/exp4/{measure.log,sidecar.log,gallery_50/,tensors50.npz}`

Process cleanup verified: no `cpu_job.exe`, `vram_tier.exe`, `sampler.py`,
`demo.py`, `warm_onnx_service.py` or `vision_search_sidecar.py` remains; ports
5117/5118 are free; the four protected listeners keep their original pids.
