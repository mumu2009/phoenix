# Hub dominance rework (A7): segment-level metric + clip-local / per-segment prototypes — v10.1

> Status: tools-only execution. **No product source change, no build, no git, no
> production touch.** Tool: `tools/hub_rework_probe.py`.
> Pre-registration: `build/tmp/video_meme_seg/hub_rework_prereg.json`
> (sha256 `535BB7F47C21F373C1FD9C7590D267C86BB22975BA903D7637FBE43BFA4DFD92`,
> written **before** any variant was evaluated).
> Held-out selection: `build/tmp/video_meme_seg/hub_rework_heldout_selection.json`
> (sha256 `9F7F654928DC88B9E99CB198055083A161AB7A96648E1500BED245FA1A962956`).
> Results (legacy cache, confounded — see §2.0):
> `build/tmp/video_meme_seg/hub_rework_results.json`.
> **Results (corrected true-16-frame caches, decisive):**
> `build/tmp/video_meme_seg/hub_rework_results_corrected.json`.
> Duplicate-frame audit: `build/tmp/video_meme_seg/hub_rework_duplicate_audit.json`.
> Baseline ladder (legacy): `build/tmp/video_meme_seg/hub_rework_baseline_ladder.json`.
> Data: 120 HMDB51 discovery clips + a disjoint 60-clip held-out set, live128
> concept trajectories from the ONNX additive_jepa encoder.
> Context: `representation_variants_results.md` (failed variants, C's marginal
> PASS rejected), `arch_backlog.md` A7/A9, `video_meme_segmentation.md` (js_p75
> meaning segmentation).

## TL;DR

- **Verdict: NO PASS on both the legacy cache and the corrected (true 16-frame)
  cache.** In the decisive corrected run, clip-local k-means (P1) and clip-local
  FPS (P2) **increase** dominance (+2.0% / +1.2% and +3.2% / +10.6% on
  discovery / held-out); per-segment prototypes (P3) are neutral (+0.2% /
  +0.4%). CI lower bounds are all ≤0.0% and improved-clip fractions are 0–12%
  (gate 70%). Nothing comes close to a 20% drop.
- **The legacy T=16 caches contain ~75% duplicate frames** (mean 4.03 / 4.33
  distinct images per clip) because the extractor omitted ffmpeg `-vsync 0`;
  ffmpeg's CFR output re-duplicated each selected frame. The corrected caches
  have 15.78 / 15.72 distinct frames and only 1.4% / 1.8% duplicates.
- This **inflated the old hub baseline** (legacy 0.946 → corrected 0.933
  discovery; 0.893 → 0.820 held-out) and, much more, the **segmentation
  validation**: the published B/I 147 / within-segment Jaccard 0.982 are
  duplicate-frame artifacts. On corrected frames pooled B/I is **1.3 / 1.2**
  (below the segmentation doc's own ≥2.0 threshold; the same mean-of-ratios
  estimator gives 104.6/80.9 legacy and 4.2/4.4 corrected) and within-segment
  Jaccard is 0.825 / 0.805. The `video_meme_segmentation.md` verdict is
  therefore invalidated and must be re-run on corrected extraction.
- **The native-vocabulary illusion persists**: per-frame private prototypes give
  native frame dominance 0.076 ≈ 1/16, yet shared-vocabulary dominance is 0.930.
  K=256's old 0.739 native number is reproduced (corrected frame-native
  0.691 / 0.609), but its shared-vocabulary dominance is 0.962 / 0.783 and its
  B/I fails on held-out (0.82). The old 22.5% "improvement" was bin granularity.
- **Mechanism**: corrected within-clip pairwise cosine is 0.919, frame → clip
  mean 0.961, and locally fitted prototypes are 0.970 aligned with the clip
  mean — even with real frame diversity the clip has one dominant direction.
  The hub is the static component of the 128-d encoder output, not the global
  prototype set. **Next hypothesis** (§4): static/dynamic two-channel
  representation, first validated on multi-action T=32/64 clips (now mandatory,
  because the js_p75 segmentation fails its own validity test on clean
  single-action clips).

## 0. Pre-registration (written before running; do not edit after §3)

### 0.1 Data

| set | clips | frames | classes | source |
|---|---|---|---|---|
| discovery | 120 | 16 | 44 | `build/tmp/video_meme_seg/live128_T16.npz` (same clips as `representation_variants_results.md`) |
| held-out | 60 | 16 | 40 of the 44 | deterministic class-stratified, **disjoint video files**; same encoder/preprocessing |

Held-out selection rule (pinned): for each discovery class, quota = half that
class's discovery count (largest-remainder rounding), candidates = other `.avi`
files in the same class directory, class-seeded permutation (seed 20261121);
selection sha256 recorded above. **The shared K=16 reference vocabulary is fit on
discovery frames only**; held-out clips are only transformed, never fit.

*Post-run note (see §2.0):* the legacy cache was found to contain ~75% duplicate
frames. The decisive run uses the same clips, re-decoded with ffmpeg
`-vsync 0`; candidates, gates, bootstrap and held-out selection are unchanged.

### 0.2 Metric (the part that changes the question)

The old metric — per-clip top-1 mode share over the 16 frames — is replaced by a
**segment-level** one, and every variant is scored on a **shared vocabulary** so
that a larger or private vocabulary cannot win by construction:

1. **Meaning segmentation**: `js_p75` (boundary where `JS(P_t,P_{t+1}) ≥ p75 of
   gaps` and `> 0`), the rule from `video_meme_segmentation.md`.
2. **Segment distribution**: `P̄_s = mean_{t∈s} P_t`.
3. **Segment top-1**: `argmax_v P̄_s(v)` in the variant's own vocabulary.
4. **Common-vocabulary mapping (primary)**: every variant prototype is mapped to
   its nearest of the **16 shared reference prototypes** (cosine); the segment
   top-1 is the mapped id. The baseline's mapping is the identity.
5. **Primary dominance**: per clip
   `dom_seg = max_g ( #segments whose mapped top-1 is g ) / #segments`,
   averaged over clips → `dominance_seg_common`.

Reported but **not** gating: `dominance_seg_native` (own vocabulary; structurally
gameable), `dominance_frame_common` (frame level; continuity with 0.953),
`coverage_common` (distinct mapped top-1 / segments), `seg_mass` (mean max
`P̄_s`). B/I is reported both **pooled** (`Σ boundary JS / Σ interior JS`, robust)
and **legacy mean-of-ratios** (outlier-sensitive; the estimator used in the old
report, kept for continuity).

Why the common vocabulary is mandatory: with a private per-clip vocabulary the
native metric is `1/k` **by construction**, and with a larger global vocabulary
the max share shrinks mechanically with the number of bins. The old
"K=256 −22.5%" is confounded by exactly this; a control (`C0`) quantifies it.

### 0.3 Candidates (all pre-specified; no post-hoc config selection)

| id | role | definition |
|---|---|---|
| **P1** `clip_local_k5_tau0.10` | **primary** | per-clip k-means (K=5) on the clip's own L2-normalised frames; τ=0.10; segment top-1 mapped to the shared K=16 ids |
| **P2** `clip_local_fps5_tau0.10` | replication | deterministic farthest-point sampling of 5 frame vectors as the clip-local vocabulary (no k-means init/training) |
| **P3** `per_segment_proto_tau0.10` | secondary hypothesis | one prototype per meaning segment (mean of the segment's frames; segments fixed by the baseline js_p75 segmentation); frames distributed over the clip's k segment prototypes; top-1 mapped to shared ids |
| **C0** `private_per_frame` | control (not a candidate) | each frame is its own prototype (K=T=16); native dominance is 1/16 by construction |
| **R1** `global_k256_tau0.05` | reference (not a candidate) | the Lead-rejected marginal PASS, fit on discovery, mapped to the same K=16 ids |

`V0_global_k16_tau0.10` is the baseline (global K=16, τ=0.10).

### 0.4 Acceptance gates (per candidate, per set)

| gate | threshold |
|---|---|
| dominance drop (point) | ≥ **20%** relative vs baseline |
| dominance drop bootstrap 95% CI **lower bound** | ≥ **20%** |
| B/I pooled ratio | ≥ **0.90** (i.e. not down >10%) |
| B/I legacy ratio | ≥ **0.90** |
| per-clip improvement fraction | ≥ **70%** |
| segment-count ratio vs baseline | in **[0.5, 1.5]** (metric-drift guard) |
| interior JS | **> 0** (no one-hot collapse) |

Bootstrap: 2000 paired clip resamples (same resampled clips for baseline and
variant), seed 20261121, percentile 2.5/97.5 of the relative drop. **Both** the
120-clip discovery set and the 60-clip held-out set must pass, independently.

### 0.5 Decision rule

- **PASS** iff the pre-designated primary **P1** passes both sets.
- **PARTIAL_UNSTABLE** if P1 fails but the FPS replicate P2 passes both sets
  (the effect depends on the fitting method → not adopted).
- **PARTIAL_SEGMENT_ONLY** if P1/P2 fail but P3 passes both sets (only the
  per-segment product reduces dominance; clip-local adaptation does not).
- **NO_PASS** otherwise → the representation-layer hypothesis is rejected and
  the next hypothesis moves to content/graph side (A9 seed selection) or to the
  metric/data being wrong.

### 0.6 Falsification statement

The hypothesis under test is *"global prototypes are the hub source"*. It is
falsified for a candidate if the dominance drop's CI lower bound is <20% on
either set, or B/I drops >10%, or fewer than 70% of clips improve. A candidate
that only wins on its **native** metric (private vocabulary) is not evidence —
that is the degeneracy the common-vocabulary metric exists to block.

## 1. Baseline dominance ladder (legacy cache, no variant run)

This is the control for "the metric change alone". If aggregation into segments
reduced dominance, the new metric would be measuring the unit change, not the
representation.

| unit | segments | dominance (common) | coverage | seg mass | B/I pooled |
|---|---|---|---|---|---|
| frame (old metric, T=16) | 16.00 | **0.953** | 0.073 | 0.200 | n/a |
| fixed window w=2 | 8.00 | 0.955 | 0.148 | 0.200 | 0.5 |
| fixed window w=4 | 4.00 | 0.958 | 0.285 | 0.199 | 0.1 |
| **meaning segments js_p75** | **4.80** | **0.946** | 0.245 | 0.199 | 44.3 |

Reading: aggregation alone does **not** lower dominance (0.953 → 0.946, −0.7%);
if anything, windowing raises it. So a ≥20% drop on the segment-level metric
cannot be produced by the unit change — it requires a representation change.
The segment-level baseline is **0.946** (legacy discovery). The old report's
global (not per-clip) dominance was 0.164: the "hub" is **per-clip**, not one
single meme shared by all clips.

These are the numbers the pre-registration was written against. §2.0 shows the
legacy cache is 75% duplicate frames; the corrected ladder (§2.6) is 0.951 frame
→ 0.933 segments, so the "aggregation alone does not help" conclusion survives
(−1.9%).

## 2. Results

### 2.0 Two runs: legacy cache vs corrected cache (why the corrected run is decisive)

While writing up the legacy-cache results, the frame trajectories were found to
be mostly **exact duplicates**: 74.8% / 72.9% of the 16 slots repeat an earlier
frame, leaving a mean of 4.03 / 4.33 distinct images per clip. Root cause: the
shared extractor (`video_meme_segmentation.decode_frames`) passes
`select='not(mod(n,step))'` to ffmpeg but not `-vsync 0`; ffmpeg's default
constant-frame-rate output re-duplicates each selected frame ~step times before
`-frames:v 16` truncates it. On a test clip (step=4): 5 unique frames without
the flag, 16 with it. This is a **tooling bug, not the data**.

| cache | unique frames/clip (mean) | min | max | duplicate frame fraction |
|---|---|---|---|---|
| legacy discovery | 4.03 | 1 | 9 | **0.748** |
| legacy held-out | 4.33 | 1 | 9 | **0.729** |
| corrected discovery | 15.78 | 10 | 16 | 0.014 |
| corrected held-out | 15.72 | 12 | 16 | 0.018 |

`hub_rework_probe.py --mode reextract` rebuilds both caches with `-vsync 0`
(only difference: that flag) and writes `hub_rework_duplicate_audit.json`. The
pre-registered candidates, gates, bootstrap, and held-out clip list were **not
changed**; only the corrupted decoding was repaired. Both runs are reported.
The corrected run is the decisive one; the legacy run is retained because it is
the cache every earlier v10.1 reading used.

### 2.1 Corrected-cache run — discovery (120 clips, decisive)

Baseline: segment dominance **0.933**, 5.00 segments, B/I pooled **1.3** /
legacy 4.2, within-segment top-3 Jaccard 0.825.

| candidate | dom_seg | drop | 95% CI (drop) | clips improved | B/I pooled | B/I legacy | segments | verdict |
|---|---|---|---|---|---|---|---|---|
| P1 clip-local k=5, τ=.10 | 0.952 | **−2.0%** (worse) | [−3.4%, −0.7%] | 1.0% | 3.34 | 4.92 | 5.00 | **FAIL** |
| P2 clip-local FPS k=5, τ=.10 | 0.963 | **−3.2%** (worse) | [−5.5%, −1.2%] | 3.0% | 3.66 | 5.53 | 5.00 | **FAIL** |
| P3 per-segment proto, τ=.10 | 0.935 | **−0.2%** (worse) | [−0.5%, 0.0%] | 0.0% | 5.54 | 6.97 | 5.00 | **FAIL** |

### 2.2 Corrected-cache run — held-out (60 clips, decisive)

Baseline: segment dominance **0.820**, 5.00 segments, B/I pooled **1.2** /
legacy 4.4, within-segment top-3 Jaccard 0.805.

| candidate | dom_seg | drop | 95% CI (drop) | clips improved | B/I pooled | B/I legacy | segments | verdict |
|---|---|---|---|---|---|---|---|---|
| P1 clip-local k=5, τ=.10 | 0.830 | **−1.2%** (worse) | [−4.8%, +2.1%] | 12.0% | 4.76 | 7.63 | 5.00 | **FAIL** |
| P2 clip-local FPS k=5, τ=.10 | 0.907 | **−10.6%** (worse) | [−18.6%, −4.2%] | 10.0% | 3.86 | 7.26 | 5.00 | **FAIL** |
| P3 per-segment proto, τ=.10 | 0.823 | **−0.4%** (worse) | [−1.3%, 0.0%] | 0.0% | 7.22 | 11.04 | 5.00 | **FAIL** |

### 2.3 Gate matrix (corrected run, all pre-registered gates)

| candidate | set | drop ≥20% | CI low ≥20% | improved ≥70% | B/I pooled ≥0.90 | B/I legacy ≥0.90 | segs sane | inner>0 | **PASS** |
|---|---|---|---|---|---|---|---|---|---|
| P1 | discovery | **fail** (−2.0%) | **fail** (−3.4%) | **fail** (1.0%) | pass | pass | pass | pass | **FAIL** |
| P1 | held-out | **fail** (−1.2%) | **fail** (−4.8%) | **fail** (12.0%) | pass | pass | pass | pass | **FAIL** |
| P2 | discovery | **fail** (−3.2%) | **fail** (−5.5%) | **fail** (3.0%) | pass | pass | pass | pass | **FAIL** |
| P2 | held-out | **fail** (−10.6%) | **fail** (−18.6%) | **fail** (10.0%) | pass | pass | pass | pass | **FAIL** |
| P3 | discovery | **fail** (−0.2%) | **fail** (−0.5%) | **fail** (0.0%) | pass | pass | pass | pass | **FAIL** |
| P3 | held-out | **fail** (−0.4%) | **fail** (−1.3%) | **fail** (0.0%) | pass | pass | pass | pass | **FAIL** |

B/I "passes" only because peaked local distributions sharpen boundaries; the
baseline B/I on clean frames is itself only 1.3 / 1.2, i.e. the segmentation is
weak (§2.6). It does not affect the verdict: dominance fails, and P1/P2 move it
in the wrong direction.

### 2.4 The native-vocabulary illusion (corrected run)

Same variants scored on their **own** vocabulary. A report that stopped here
would have declared a ~62% frame-level "PASS" for P1.

| variant (vocab size) | native dom_seg (disc) | native dom_frame (disc) | native dom_seg (held) | native dom_frame (held) |
|---|---|---|---|---|
| baseline (16) | 0.933 | 0.951 | 0.820 | 0.815 |
| P1 clip-local k-means (5) | 0.340 | 0.358 | 0.327 | 0.352 |
| P2 clip-local FPS (5) | 0.347 | 0.497 | 0.310 | 0.489 |
| P3 per-segment (k=5) | 0.200 | 0.436 | 0.200 | 0.457 |
| C0 per-frame private (16) | 0.200 | **0.076** | 0.200 | **0.080** |
| R1 global K=256 | 0.680 | 0.691 | 0.637 | 0.609 |

The native metric is floor-limited by the number of bins: 1/5 = 0.20 for P1/P2,
1/k = 0.20 for P3, 1/16 = 0.0625 for C0 (measured frame-native 0.076 — the
control now behaves exactly as pre-registered). Crucially, the **shared**
dominance is *higher* than baseline for P1/P2 (0.952/0.963 vs 0.933). Private
vocabularies relabel the hub; they do not remove it.

### 2.5 Controls and reference (corrected run)

| variant | role | common dom (disc / held) | drop (disc / held) | B/I pooled ratio (disc / held) | notes |
|---|---|---|---|---|---|
| C0 private per-frame | control | 0.930 / 0.790 | +0.4% / +3.7% | 1.21 / 1.76 | native frame dominance 0.076 / 0.080 ≈ 1/16; shared dominance unchanged → degeneracy proof |
| R1 global K=256, τ=.05 | reference | 0.962 / 0.783 | −3.0% / +4.5% | 1.18 / **0.82** | native frame 0.691 / 0.609 (legacy reproduction: 0.739); shared-vocabulary improvement is gone, B/I fails held-out |

R1 is the previously "only PASS by point estimate" configuration. On clean
frames it is **worse than baseline on discovery** (0.962 vs 0.933, CI
[−4.8%, −1.6%]) and its held-out +4.5% has CI [−2.4%, +10.5%] (not significant)
with B/I below 0.90 both ways (pooled 0.82, legacy 0.84). The old 22.5% K=256
"improvement" was a 256-bin max-share artifact; the old report's 18.0% CI lower
bound and 57.5% improved-clip fraction were computed on that native 256-bin
metric — under the shared metric there is no dominance drop to bootstrap. The
Lead's rejection was right for a stronger reason than the CI.

### 2.6 Baseline ladder and segmentation validity on corrected frames

| unit | segments | dominance (common) | coverage | seg mass | B/I pooled |
|---|---|---|---|---|---|
| frame (old metric, T=16) | 16.00 | **0.951** | 0.085 | 0.181 | n/a |
| fixed window w=2 | 8.00 | 0.960 | 0.151 | 0.181 | 0.9 |
| fixed window w=4 | 4.00 | 0.973 | 0.275 | 0.180 | 0.2 |
| **meaning segments js_p75** | **5.00** | **0.933** | 0.253 | 0.178 | **1.3** |

Held-out: frame 0.815 → w2 0.835 → w4 0.863 → meaning segments 0.820; B/I
pooled 1.2.

Two consequences:
1. The segment-level metric change alone still does not reduce dominance
   (0.951 → 0.933, −1.9%), so the ≥20% bar is not an artifact of the unit.
2. **The js_p75 segmentation is much weaker on clean frames than the legacy
   numbers suggested.** B/I pooled drops from 44.3/22.3 (legacy, duplicate
   frames) to **1.3/1.2** (mean-of-ratios 104.6/80.9 → 4.2/4.4), below the
   segmentation doc's own ≥2.0 threshold; within-segment top-3 Jaccard drops
   from 0.996/0.995 to 0.825/0.805. The `video_meme_segmentation.md` 4/5 PASS
   (B/I 147, Jaccard 0.982, "88.7% of transitions redundant") was measured on
   duplicate frames and is invalidated; it must be re-run on corrected
   extraction. The hub metric here is still
   applied as pre-registered, but on single-action 2 s clips the "meaning
   segments" are not well separated (§4 H2).
3. On clean 16-frame clips the js_p75 rule keeps the top 4 of the 15 frame
   gaps, so segmentation collapses to **≈5 segments for every clip** (the
   corrected run reports exactly 5.00 mean for every variant). It is therefore
   a fixed-count top-gap rule, not an adaptive meaning segmentation — another
   reason H2 (multi-action T=32/64 with known boundaries) must come first.

### 2.7 Post-hoc diagnostics: where the hub lives (corrected)

Descriptive only (not part of the pre-registered gates; computed after the run).

| diagnostic | discovery | held-out |
|---|---|---|
| within-clip pairwise cosine (mean) | **0.919** | 0.922 |
| frame → clip-mean cosine (mean) | **0.961** | 0.962 |
| P1 local prototypes → clip-mean cosine (mean / p05) | 0.970 / 0.914 | 0.971 / 0.919 |
| clip modal-id vs action-class purity | 0.608 | 0.767 |
| distinct clip modal ids / 16 | 16 | 13 |
| most common modal id share | 0.142 | 0.217 |

Even with true 16-frame trajectories, frames inside a clip are near-collinear
(0.92 pairwise, 0.96 to the clip mean) and **clip-local prototypes are 0.97
aligned with the clip mean**. There is one dominant direction per clip, whatever
vocabulary is fitted. This is consistent with the earlier A1/A2 result: removing
the per-clip static component halved dominance (0.42–0.49) but cost 34–38%
B/I — the static component carries both the hub and the boundary contrast.

### 2.8 Legacy-cache run (confounded; retained for continuity)

| candidate | drop disc | drop held | verdict |
|---|---|---|---|
| P1 clip-local k=5 | +0.3% | +0.6% | FAIL |
| P2 clip-local FPS | −4.6% | −8.8% | FAIL |
| P3 per-segment | 0.0% | 0.0% | FAIL |

Legacy baselines 0.946 / 0.893; corrected 0.933 / 0.820. The legacy run also
failed, so the NO_PASS verdict is **not** an artifact of the duplicate cache —
but the legacy numbers should no longer be quoted as the hub baseline.

### 2.9 Summary

- **All three pre-registered candidates fail all three primary gates on both
  sets in the corrected run**: P1 dominance *increases* by 2.0% / 1.2%, P2 by
  3.2% / 10.6%, P3 by 0.2% / 0.4%; CI lower bounds all ≤0.0%; improved-clip
  fractions 0–12% (gate 70%).
- The 64% native dominance reduction is a **vocabulary-granularity artifact**
  (P1 native 0.34–0.36 with 5 bins; C0 frame-native 0.076 = 1/16); shared
  dominance is at or above baseline.
- The K=256(τ=.05) reference loses its improvement under the shared metric and
  fails B/I on held-out.
- The legacy cache was 75% duplicate frames; corrected extraction changes the
  baseline but not the verdict, and it invalidates the published segmentation
  B/I/Jaccard numbers.
- The hypothesis *"global prototypes are the hub source"* is **rejected** on
  clean data: the hub is the clip's dominant (static) direction and is invariant
  to prototype adaptation.

## 3. Verdict

**NO PASS — nothing passes, on either set, in either run.** The pre-registered
acceptance (≥20% dominance drop with bootstrap CI lower bound ≥20% on BOTH sets,
B/I not down >10%, ≥70% clips improved) was not met by any candidate. In the
decisive corrected run the best point estimate is **−0.2%** (P3, i.e. slightly
worse), the best CI lower bound is **−0.5%** (P3), and the best improved-clip
fraction is **12%**.

Consequences:

1. **Do not adopt** clip-local prototypes or per-segment prototypes. Do not run
   the window-5 pilot on the strength of the old C (K=256, τ=0.05): under the
   shared-vocabulary metric that effect does not exist (corrected 0.962/0.783
   vs 0.933/0.820; B/I fails held-out). The Lead's rejection is confirmed for a
   stronger reason than the CI.
2. The representation-layer prototype hypothesis is closed **for this data and
   this encoder**: the hub is carried by the near-collinear (static) component
   of the 128-d frame features, not by the global prototype set.
3. **Corrigendum (independent deliverable):** the legacy caches are ~75%
   duplicate frames because `decode_frames` lacks `-vsync 0`. This inflates the
   hub baseline and — far more — the segmentation validation (published B/I 147
   and legacy mean-of-ratios 104.6 → corrected pooled 1.3, mean-of-ratios 4.2;
   within-segment Jaccard 0.982 → 0.825). `video_meme_segmentation.md`'s
   verdict and any result built on T=8/T=16 HMDB trajectories (including the
   "T=8 degeneracy" claim) must be re-run on corrected extraction.
4. This is a usable negative result: it removes local prototypes, larger
   vocabularies, and temperature from the window-5 hub discussion and
   redirects to §4.

## 4. Next hypothesis

The corrected diagnostics identify the mechanism (one dominant clip direction),
and the corrected segmentation validity check changes the order of the next
tests.

**H1 — static/dynamic two-channel representation (targets the mechanism).**
Keep the per-clip static component but stop letting it compete with motion:
emit one **static/scene** meme per clip from the clip mean (once, not per
segment), and emit **dynamic** memes per meaning segment from the residual
`r_t = normalize(x_t − x̄)` (global prototypes rebuilt on residuals). Measure
dominance on the *dynamic channel only*, require B/I on that channel ≥0.90, and
meet the same §0.4 gates on both sets. Rationale: A1/A2 showed the static
component carries both the hub (+49–56% dominance) and 34–38% B/I; separating it
into its own channel is the only untested variant that keeps boundary contrast
while removing the hub from per-segment competition.

**H2 — metric validity on multi-action clips (now a prerequisite).**
On corrected single-action 2 s clips, js_p75 segmentation B/I is only 1.3/1.2
(<2.0): the "meaning segments" are not well separated, so a hub measured over
them is close to tautological. Concatenate HMDB clips into T=32/64 sequences
with 3 known boundaries (A13 protocol) and (a) first require segmentation
B/I ≥2.0 (the segmentation doc's own criterion), then (b) re-run the exact §0.2
metric. A healthy representation should show 3–5 distinct dominant memes per
clip there. Pre-register the same ≥20% / CI≥20% / B/I≥0.9 / ≥70% gates.

**Decision**: H2 must pass its segmentation-validity gate before any dominance
number on it is meaningful. If H2's baseline dominance is already far below 0.95
on multi-action clips (e.g. ≤0.8), the 0.95 on single-action clips was a data
property and the hub item closes as data scoping. If H2 shows a real hub and H1
passes, propose a gated two-channel pilot. If both fail, the hub is
content/graph-side (A9) and representation-layer work stops.

## 5. Limitations

1. **Two data versions.** The pre-registered data (legacy cache) was corrupted
   by the ffmpeg CFR duplication. The corrected rerun is a post-hoc data repair
   with unchanged candidates/gates/held-out list; both are reported. This is a
   tooling fix, not a goalpost move, but it is a post-hoc change and is flagged
   as such.
2. **128-d only.** The 4096 matrix path is not re-tested; its extraction likely
   shares the vsync issue (`llava_signal_matrix.py`) and must be audited before
   any 4096 conclusion.
3. **Single-action 2 s HMDB clips.** Per-clip dominance may be semantically
   correct here; the segmentation itself fails its B/I criterion on clean
   frames, so the metric is only meaningful after H2.
4. **Held-out covers 40 of 44 discovery classes** (largest-remainder quotas give
   0 to four singleton classes); held-out clips are disjoint video files and
   global prototypes are fit on discovery only.
5. **Bootstrap is clip-level**; frames/segments within a clip are correlated, so
   the CI is a clip-level interval (conservative for a per-clip decision).
6. **The common-vocabulary primary metric is a design choice**, pre-registered
   with its rationale; native numbers are reported (§2.4) for full transparency.
7. Post-hoc diagnostics (§2.7) and the duplicate audit (§2.0) are descriptive
   and were not used for gating.

## 6. Reproduction

```bash
# 0) pre-registration + 60-clip held-out selection (must precede any run)
runtime_store\venvs\vision-cu111\Scripts\python.exe tools\hub_rework_probe.py --mode prereg
# 1) baseline ladder (legacy cache, no variants)
runtime_store\venvs\vision-cu111\Scripts\python.exe tools\hub_rework_probe.py --mode baseline
# 2) legacy-cache run (confounded; reproduces the numbers quoted in §2.8)
runtime_store\venvs\vision-cu111\Scripts\python.exe tools\hub_rework_probe.py --mode run
# 3) corrected extraction (adds ffmpeg -vsync 0) + duplicate audit
runtime_store\venvs\vision-cu111\Scripts\python.exe tools\hub_rework_probe.py --mode reextract
# 4) decisive run on the corrected true-16-frame caches
runtime_store\venvs\vision-cu111\Scripts\python.exe tools\hub_rework_probe.py --mode run --data corrected
# -> build/tmp/video_meme_seg/hub_rework_results_corrected.json
#    build/tmp/video_meme_seg/hub_rework_results.json
#    build/tmp/video_meme_seg/hub_rework_duplicate_audit.json
#    build/tmp/video_meme_seg/live128_T16_corrected.npz (120 clips, ~80 s)
#    build/tmp/video_meme_seg/live128_T16_heldout60_corrected.npz (60 clips, ~32 s)
```
