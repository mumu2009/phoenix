# Video meaning-segmentation corrected study — clean T=16 frames (v10.1)

> Status: **tools/data only**. No product source change, no build, no git commit,
> no production touch. Tool: `tools/video_segmentation_corrected.py`; extractor
> fix in `tools/video_meme_segmentation.py`; hub-baseline rerun in
> `tools/hub_rework_probe.py` (`--mode baseline --data corrected`).
> Pre-registration (written **before** any evaluation):
> `build/tmp/video_meme_seg/segmentation_corrected_prereg.json`
> (sha256 `347F55676CAE23C79F2D0F29C81F495990F9BE11FBB33B75D9D390F551029F34`;
> criteria sha256 `8DCF44F4F8FDB7BDDAF0339C1F2EA569BA2FC5E3B860E694033BA21280A4F330`).
> Results: `build/tmp/video_meme_seg/segmentation_corrected_results.json`;
> table: `build/tmp/video_meme_seg/segmentation_corrected_table.md`;
> extractor self-check: `build/tmp/video_meme_seg/extractor_selfcheck.json`.
> Duplicate audit: `build/tmp/video_meme_seg/hub_rework_duplicate_audit.json`.
> Corrected hub baseline: `build/tmp/video_meme_seg/hub_rework_baseline_ladder_corrected.json`.
> Supersedes the validity claims of `doc/v10.1/video_meme_segmentation.md` §3.3;
> the hub verdict itself is unchanged (`doc/v10.1/hub_dominance_rework.md`).

## 0. TL;DR

1. **Root cause found and fixed.** The shared ffmpeg extractor
   `video_meme_segmentation.decode_frames` passed `select='not(mod(n,step))'`
   but **not** `-vsync 0`. ffmpeg's default constant-frame-rate muxing
   re-duplicated each selected frame ~`step` times before `-frames:v 16`
   truncated the stream. The legacy T=16 caches therefore held **4.03 / 4.33
   distinct frames** per clip: **74.8% / 72.9% duplicate frames**. The fixed
   extractor emits each selected frame once: **15.78 / 15.72 distinct frames**,
   **1.4% / 1.8% duplicates**. A one-clip self-check reproduces both behaviours
   (step=4: 5 unique without the flag, 16 with it).
2. **The fix is non-silent.** `decode_frames` now always passes `-vsync 0`;
   `extract_live128` stamps every cache `frame_mode="vsync0"`, archives (never
   silently reuses) an unstamped legacy cache, computes `audit_duplicates`, and
   **refuses to save/load a cache whose duplicate-frame fraction exceeds 5%**.
   `hub_rework_probe.py` no longer carries a private decoder copy — it delegates
   to the same extractor and the same audit.
3. **Segmentation re-run on clean frames (120 discovery + 60 held-out), with the
   five criteria pre-registered before the run.** Under the PRIMARY
   shared-vocabulary protocol the corrected result is **3/5 FAIL on both sets**:
   pooled B/I **1.330 / 1.172** (doc threshold ≥2.0), within-segment top-3
   Jaccard **0.825 / 0.805** (≥0.60 PASS), cross-segment distinct top-1
   **0.257 / 0.357** (<0.70 FAIL), prediction gain G **0.211 / 0.251**
   (≥0.10 PASS), segments **5.00** (≤5.33 PASS). Under the exact 018045a
   per-clip protocol the corrected result is also **3/5 FAIL on both sets**
   (discovery: pooled B/I 1.614 FAIL + G 0.071 FAIL; held-out: Jaccard 0.591
   FAIL + G 0.084 FAIL; held-out pooled B/I 2.061 barely passes).
4. **`018045a`'s PASS is RETRACTED.** The published 4/5 PARTIAL PASS
   (B/I **147×**, within-segment Jaccard **0.982**, distinct top-1 **0.80**,
   prediction gain G **0.023** FAIL) was measured on ~75% duplicate frames and,
   for the 0.80 distinct figure, on a private per-clip vocabulary. On clean
   frames the same three headline numbers are **1.33 pooled / 0.825 / 0.257**
   under the shared vocabulary; the legacy 147 is an interior-JS≈0 artifact
   (it was averaged over only 20 of the 120 clips; the other 100 had interior JS
   exactly 0 and were dropped).
5. **Hub dominance baseline on clean frames:** meaning-segment dominance
   **0.933 discovery / 0.820 held-out** (legacy 0.946 / 0.893). Aggregation
   alone still does not reduce dominance (frame 0.951 → segment 0.933, −1.8%
   discovery; 0.815 → 0.820, +0.7% held-out), so the A7 NO_PASS verdict and the
   "per-clip static hub" conclusion survive the data repair.
6. **One published conclusion needs revision in the opposite direction:** the
   "prediction gain G fails" claim is protocol-dependent on clean frames. Under
   the shared vocabulary G now passes (0.211 / 0.251); under the exact 018045a
   per-clip protocol it still fails (0.071 / 0.084). The transition table's
   "88.7% of transitions redundant" claim, however, was largely a duplicate
   artifact: the redundant fraction drops from ~87% (legacy shared vocabulary)
   to ~35% (corrected).

## 1. The extractor bug and the fix

### 1.1 Root cause

`tools/video_meme_segmentation.py::decode_frames` computed

```
step = max(1, round(duration * fps / n_frames))
vf   = select='not(mod(n,step))',scale=224:224
ffmpeg ... -vf <vf> -frames:v 16 -f rawvideo ... pipe:1
```

`select` keeps one frame every `step` frames, but without passthrough ffmpeg
muxes to constant frame rate by repeating each kept frame `step` times. Because
`-frames:v 16` is applied to that padded stream, the 16 output slots contain
only `16/step` distinct images. On the test clip
(`shoot_gun/TanyaShooting_..._2.avi`, step=4):

| decoder | unique frames / 16 | duplicate fraction |
|---|---|---|
| legacy (no `-vsync 0`) | **5** | **0.688** |
| fixed (`-vsync 0`) | **16** | **0.000** |

This is a tooling bug, not a property of HMDB51: the ONNX encoder and
preprocessing are deterministic and unchanged.

### 1.2 Fix (tools only)

| file | change |
|---|---|
| `tools/video_meme_segmentation.py` | `decode_frames` passes `-vsync 0` as an **output** option (before the `pipe:1` output), with a docstring explaining why it must not be removed or moved. |
| `tools/video_meme_segmentation.py` | New single-source `audit_duplicates(traj)` and `assert_no_duplicate_regression(traj)`; `FRAME_MODE="vsync0"`, `MAX_DUP_FRACTION=0.05`. |
| `tools/video_meme_segmentation.py` | `extract_live128` reuses only a cache stamped `frame_mode="vsync0"` whose clip paths/shape match; a legacy cache is moved to `<name>.legacy.npz` and re-extracted; fresh extraction saves `frame_mode` + `dup_audit` and raises above the 5% gate. |
| `tools/video_meme_segmentation.py` | New `verify_extractor()` + `--self-check` (decodes one clip with and without the flag and asserts the fixed path is ≥90% unique). |
| `tools/hub_rework_probe.py` | Removed the private `_decode_frames_fixed` copy and `extract_live128_fixed` body; they now delegate to `seg.decode_frames` / `seg.extract_live128` (one decoder, one audit). `duplicate_audit` delegates to `seg.audit_duplicates`. |
| `tools/hub_rework_probe.py` | `--mode baseline --data corrected` runs the ladder on discovery **and** held-out clean caches and writes `hub_rework_baseline_ladder_corrected.json`. |
| `tools/video_segmentation_corrected.py` | New pre-register → run runner for the corrected segmentation study (criteria copied from the doc before the run, both protocols, both sets). |

### 1.3 Regression guard (why this cannot silently return)

| layer | check | failure behaviour |
|---|---|---|
| ffmpeg command | `-vsync 0` on the output | — (code) |
| cache stamp | `frame_mode == "vsync0"` | unstamped cache is **archived**, never reused |
| cache contents | `audit_duplicates` unique-frame count | `duplicate_frame_fraction > 0.05` → **RuntimeError**, cache not saved/loaded |
| independent self-check | decode with and without the flag | fixed path <90% unique → **RuntimeError** |
| hub probe | delegates decoding/audit to the same module | no second decoder to drift |

### 1.4 Duplicate-frame audit

| cache | unique frames / clip (mean) | min | max | duplicate fraction | gate (≤5%) |
|---|---|---|---|---|---|
| legacy discovery | 4.03 | 1 | 9 | **0.748** | FAIL |
| legacy held-out | 4.33 | 1 | 9 | **0.729** | FAIL |
| corrected discovery | 15.78 | 10 | 16 | **0.014** | PASS |
| corrected held-out | 15.72 | 12 | 16 | **0.018** | PASS |

The corrected histograms are concentrated at 16 (104/120 discovery clips;
50/60 held-out); the legacy histograms peak at 4 (51/120; 26/60).

### 1.5 Reproducibility of the corrected caches

The corrected caches were re-extracted from scratch with the **fixed shared
extractor** (`--force-extract`) and compared with the earlier corrected caches
produced by the pre-fix private copy: **max abs difference 0.0** (discovery and
held-out). The fix changes the extractor path, not the recovered frames.

## 2. Pre-registration (written before the run)

### 2.1 Data

| set | clips | frames | classes | before cache | after cache |
|---|---|---|---|---|---|
| discovery | 120 | 16 | 44 | `live128_T16.npz` | `live128_T16_vsync0.npz` |
| held-out | 60 | 16 | 40 of 44 | `live128_T16_heldout60.npz` | `live128_T16_heldout60_vsync0.npz` |

Held-out selection is the pinned `hub_rework_heldout_selection.json`
(class-stratified, disjoint files). Two hashes are recorded because the hub doc
cites the file hash: file sha256 `9F7F654928DC88B9E99CB198055083A161AB7A96648E1500BED245FA1A962956`;
the in-file sha of the relative-path list is `A3E44E839EBCF7DAB0436EF2535939E5BC8C2BBE3D4C9A6A25DD8AB0C2FA5E24`.
Global prototypes are fit on **discovery only**; held-out is only transformed.

### 2.2 Criteria (copied from `video_meme_segmentation.md` §2 before running)

| # | criterion | doc threshold | pre-registered bound |
|---|---|---|---|
| 1 | segment compression `k` vs `T=16` | `k ≤ T/3` | `≤ 5.3333` |
| 2 | boundary / interior JS ratio | `≥ 2.0` | `≥ 2.0` (PRIMARY: pooled `Σboundary / Σinterior`) |
| 3 | within-segment top-3 Jaccard | `≥ 0.60` | `≥ 0.60` |
| 4 | cross-segment distinct top-1 | `≥ 0.70` | `≥ 0.70` |
| 5 | prediction gain `G` | `≥ +0.10` | `≥ 0.10` |

The prereg JSON stores these values, a canonical `criteria_sha256`, and the
source doc sha256 (`66149F51...`); `--mode run` refuses to run if the criteria
sha or the pinned held-out selection changes.

### 2.3 Protocols and estimators (both pre-registered)

- **PRIMARY — `global_k16_shared`:** one global K=16 k-means vocabulary fit on
  discovery frames, applied to every clip. This is the A7 hub-baseline proxy.
  It blocks the private-vocabulary degeneracy (a per-clip vocabulary makes
  "distinct top-1" ≈1 by construction) and makes the before/after comparison
  like-for-like with the hub baseline. **This protocol decides the verdict.**
- **SECONDARY — `perclip_k16_018045a`:** the exact published protocol, a
  private per-clip K=16 k-means vocabulary on each clip's own 16 frames.

B/I is reported three ways because the estimator matters:

| estimator | definition | role |
|---|---|---|
| **pooled** | `Σ boundary JS / Σ interior JS` over all clips | **PRIMARY**; robust to per-clip near-zero denominators; the hub-baseline estimator |
| ratio-of-means | `(Σ boundary/n_b) / (Σ interior/n_i)` | secondary, reported (the doc's literal "mean/mean" formula) |
| legacy MOR | mean over clips of `(clip boundary mean / clip interior mean)` | secondary, reported; this is what the old implementation computed and is dominated by duplicate-frame interiors (`≈0`) |

### 2.4 Verdict rule

Each criterion is PASS/FAIL against its bound. Per set, `n_pass` = count of the
five. Overall: **PASS** iff 5/5 on both sets; **PARTIAL** iff 4/5 on both sets
(the published "4/5 PARTIAL PASS" shape); **FAIL** otherwise. If the corrected
PRIMARY protocol yields <4/5 on either set, the published PASS is invalidated.

## 3. Before (invalid) vs after (corrected)

### 3.1 PRIMARY protocol — shared global K=16

| set | data | segments | B/I pooled | B/I ratio-of-means | B/I legacy MOR | top3 Jaccard | distinct top-1 | G | n/5 | verdict |
|---|---|---|---|---|---|---|---|---|---|---|
| discovery | before (legacy) | 4.80 | 44.331 | 130.660 | 104.577 | 0.996 | 0.247 | 0.027 | 3/5 | FAIL |
| discovery | **after (clean)** | **5.00** | **1.330** | 3.656 | 4.180 | **0.825** | **0.257** | **0.211** | **3/5** | **FAIL** |
| held-out | before (legacy) | 4.85 | 22.335 | 64.686 | 80.926 | 0.995 | 0.298 | 0.035 | 3/5 | FAIL |
| held-out | **after (clean)** | **5.00** | **1.172** | 3.223 | 4.413 | **0.805** | **0.357** | **0.251** | **3/5** | **FAIL** |

Corrected primary fails **B/I pooled** (1.330 / 1.172 < 2.0) and **cross-segment
distinct** (0.257 / 0.357 < 0.70) on both sets; compression, Jaccard and G pass.
The B/I collapse is ~33× (discovery, pooled) / ~19× (held-out, pooled) versus
the legacy global numbers, and ~111× / ~190× versus the published MOR 147 / 223.

### 3.2 SECONDARY protocol — exact 018045a per-clip K=16

| set | data | segments | B/I pooled | B/I ratio-of-means | B/I legacy MOR | top3 Jaccard | distinct top-1 | G | n/5 | verdict |
|---|---|---|---|---|---|---|---|---|---|---|
| discovery | before (legacy) | 4.72 | 88.872 | 269.002 | **147.118** | **0.982** | **0.798** | 0.023 | **4/5** | PARTIAL (published) |
| discovery | **after (clean)** | 5.00 | **1.614** | 4.437 | 7.481 | **0.612** | 1.000 | **0.071** | **3/5** | **FAIL** |
| held-out | before (legacy) | 4.75 | 49.878 | 149.634 | **223.194** | **0.977** | **0.856** | 0.032 | **4/5** | PARTIAL (published) |
| held-out | **after (clean)** | 5.00 | 2.061 | 5.667 | 19.809 | **0.591** | 1.000 | **0.084** | **3/5** | **FAIL** |

The exact published protocol is reproduced on the legacy cache (4/5: B/I 147.1,
Jaccard 0.982, distinct 0.798, G 0.023 FAIL), and it **does not survive** the
clean rerun: discovery loses B/I (1.614) and G (0.071); held-out loses Jaccard
(0.591) and G (0.084). The per-clip "distinct 1.000" is the expected private-
vocabulary degeneracy (5 private segments → 5 distinct ids), not evidence of
meaning segmentation.

### 3.3 Criterion matrix (corrected data)

| protocol | set | 1 compression | 2 B/I pooled | 3 Jaccard | 4 distinct | 5 G | n/5 |
|---|---|---|---|---|---|---|---|
| primary shared | discovery | PASS | **FAIL** | PASS | **FAIL** | PASS | **3/5** |
| primary shared | held-out | PASS | **FAIL** | PASS | **FAIL** | PASS | **3/5** |
| secondary per-clip | discovery | PASS | **FAIL** | PASS | PASS | **FAIL** | **3/5** |
| secondary per-clip | held-out | PASS | PASS | **FAIL** | PASS | **FAIL** | **3/5** |

No protocol/estimator combination reproduces the published **magnitudes**. The
published *count* (4/5 with G as the sole failure) is recoverable only by
combining the exact per-clip protocol with the legacy MOR estimator, and only on
the corrected discovery set: B/I 7.48, Jaccard 0.612, distinct 1.000 (private
vocabulary), G 0.071 FAIL; the corresponding held-out set is 3/5 (Jaccard 0.591,
G 0.084). Under the shared vocabulary even the legacy MOR leaves 4/5 only by
failing **distinct** (0.257 / 0.357), not G — a different result. The legacy MOR
is exactly the estimator the duplicate frames corrupted, and the private
vocabulary makes distinct 1.0 by construction.

### 3.4 Why the numbers moved (three distinct artifacts)

1. **Duplicate frames → B/I and Jaccard.** With only ~4 distinct images, most
   interior adjacent-frame JS is ~0 while the js_p75 rule puts boundaries
   between the few distinct images, so the per-clip boundary/interior ratio
   explodes (147×) and adjacent-frame top-3 sets are near-identical (0.982).
   On clean frames the pooled B/I is 1.33 / 1.17 and Jaccard 0.825 / 0.805.
2. **Private vocabulary → distinct top-1.** The published 0.80 distinct came
   from a per-clip K=16 vocabulary. On the **legacy** cache with a shared
   vocabulary the same quantity is 0.247 / 0.298, i.e. the 0.80 was never a
   shared-vocabulary measurement. On clean frames it is 0.257 / 0.357 shared
   (FAIL) versus 1.000 / 1.000 private (by construction).
3. **Fixed-count segmentation → compression.** On clean T=16 clips the js_p75
   rule keeps the top 4 of 15 frame gaps, so **every** corrected clip has
   exactly 5 segments (histogram `{5: 120}` discovery, `{5: 60}` held-out). The
   compression PASS is therefore a fixed-count top-gap rule, not adaptive
   meaning segmentation; the legacy 4.72/4.75 counts were <5 only because
   duplicate frames created zero gaps. This confirms the hub doc's §2.6 caveat
   and strengthens the case for H2 (multi-action T=32/64 clips).

**Estimator honesty.** The doc's literal formula (`mean boundary JS / mean
interior JS`) gives 3.656 / 3.223 corrected, which would pass ≥2.0, and the
legacy MOR gives 4.180 / 4.413, also passing. The published **147.118 is a mean
over only 20 of the 120 legacy clips**: the other 100 had interior JS exactly 0
(duplicate frames) and were silently dropped by the `inner_mean > 1e-12` filter
(the old `segmentation_results.json` records `n=20` for that metric). On clean
frames all 120 clips contribute (MOR 4.180). The pre-registered PRIMARY is the
pooled sum/sum estimator (1.330 / 1.172, FAIL), chosen because the per-clip MOR
is exactly the statistic that duplicate frames inflate without bound and because
it is the hub baseline's estimator. The verdict is not estimator-dependent,
however: the shared-vocabulary distinct criterion fails on both sets under every
B/I estimator, and the per-clip protocol fails G on both sets plus Jaccard on
held-out. The published 147× specifically is not a meaning-segmentation
measurement.

### 3.5 Supplementary diagnostic (not pre-registered): redundant transitions

The old transition table's "**88.7% of frame transitions are redundant**
(JS<1e-3)" is also a duplicate-frame artifact. Fraction of adjacent-frame
transitions with JS < 1e-3, same proxies:

| data | shared global K=16 | per-clip K=16 |
|---|---|---|
| legacy discovery | 0.869 | 0.846 |
| corrected discovery | **0.345** | **0.229** |
| legacy held-out | 0.834 | 0.814 |
| corrected held-out | **0.360** | **0.256** |

The legacy ~87% is consistent with the published 88.7%; on clean frames roughly
a third (shared) to a quarter (per-clip) of transitions are redundant. The
transition ridge/identity table in `video_meme_segmentation.md` §3.4 was **not**
re-run here and must not be quoted until it is re-fit on the corrected caches.

### 3.6 Supplementary (not pre-registered): clip-level bootstrap

2000 clip resamples, seed 20261121, percentile 2.5/97.5 — descriptive only, it
does not gate the verdict. The corrected thresholds are not point-estimate
flukes: the pooled B/I 95% CI upper bound is **1.580 / 1.463**, entirely below
2.0; the distinct 95% CI upper bound is **0.277 / 0.407**, entirely below 0.70;
the G 95% CI lower bound is **0.190 / 0.219**, above 0.10.

| set | data | pooled B/I [95% CI] | distinct top-1 [95% CI] | G [95% CI] |
|---|---|---|---|---|
| discovery | legacy | 44.331 [23.719, 110.338] | 0.247 [0.231, 0.264] | 0.027 [0.003, 0.052] |
| discovery | corrected | **1.330 [1.153, 1.580]** | **0.257 [0.238, 0.277]** | **0.211 [0.190, 0.231]** |
| held-out | legacy | 22.335 [12.213, 52.497] | 0.298 [0.266, 0.332] | 0.035 [0.001, 0.084] |
| held-out | corrected | **1.172 [0.964, 1.463]** | **0.357 [0.310, 0.407]** | **0.251 [0.219, 0.283]** |

## 4. Hub dominance baseline on clean frames

Re-run with `tools/hub_rework_probe.py --mode baseline --data corrected`
(discovery + held-out, global K=16 fit on discovery, τ=0.10).

### 4.1 Ladder before vs after

| set | unit | segments (before → after) | dominance before | dominance after | Δ rel |
|---|---|---|---|---|---|
| discovery | frame T=16 | 16.00 → 16.00 | 0.953 | **0.951** | −0.2% |
| discovery | fixed window w=2 | 8.00 → 8.00 | 0.955 | 0.960 | +0.5% |
| discovery | fixed window w=4 | 4.00 → 4.00 | 0.958 | 0.973 | +1.5% |
| discovery | **meaning segments js_p75** | 4.80 → **5.00** | **0.946** | **0.933** | **−1.3%** |
| held-out | frame T=16 | 16.00 → 16.00 | 0.901 | **0.815** | −9.6% |
| held-out | fixed window w=2 | 8.00 → 8.00 | 0.908 | 0.835 | −8.0% |
| held-out | fixed window w=4 | 4.00 → 4.00 | 0.929 | 0.863 | −7.2% |
| held-out | **meaning segments js_p75** | 4.85 → **5.00** | **0.893** | **0.820** | **−8.2%** |

The corrected meaning-segment hub baseline is **0.933 discovery / 0.820
held-out**, matching `hub_dominance_rework.md` §2.6. The corrected segment-level
B/I is 1.33 / 1.17.

### 4.2 What changes and what survives

- **Changes:** the absolute hub baseline (0.946 → 0.933 discovery, 0.893 → 0.820
  held-out) and the B/I (44.3/22.3 → 1.3/1.2). Any earlier quotation of
  0.946/0.893 or 147× as clean-data numbers must be replaced.
- **Survives:** aggregation alone does not reduce dominance (discovery frame
  0.951 → segment 0.933, −1.8%; held-out 0.815 → 0.820, +0.7%), so the A7
  conclusion that the ≥20% bar is not an artifact of the unit change, the A7
  **NO_PASS** verdict, and the mechanism finding (frames within a clip are
  near-collinear around a per-clip static direction) are unchanged. The hub item
  remains closed for this encoder/data.

## 5. Verdicts

### 5.1 `018045a`'s PASS is retracted

**RETRACTED — `018045a`'s 4/5 PARTIAL PASS in
`doc/v10.1/video_meme_segmentation.md` §3.3.** The published headline numbers
(B/I 147.1, within-segment top-3 Jaccard 0.982, cross-segment distinct top-1
0.798, with G 0.023 the sole failure) were measured on caches containing
74.8% / 72.9% duplicate frames. On clean frames the same protocol gives 3/5 on
both sets (B/I 1.614/2.061 pooled, Jaccard 0.612/0.591, distinct 1.000/1.000
private-vocabulary, G 0.071/0.084), and the shared-vocabulary protocol gives
3/5 on both sets (B/I 1.330/1.172, Jaccard 0.825/0.805, distinct 0.257/0.357,
G 0.211/0.251). The published *count* is recoverable only as a 4/5 on corrected
discovery under the exact per-clip protocol + legacy MOR (B/I 7.48, Jaccard
0.612, distinct 1.000 private, G 0.071 FAIL; held-out 3/5), i.e. with none of the
published magnitudes and not on both sets; under the pre-registered primary
protocol the corrected result is 3/5 on both sets.

### 5.2 Corrected segmentation verdict

**FAIL — 3/5 on both sets under both pre-registered protocols.** The meaning
segmentation does **not** clear its own validity bar on clean single-action 2 s
clips: the robust pooled boundary/interior ratio is 1.33 / 1.17 (<2.0) and,
under a shared vocabulary, a clip's segments collapse onto too few distinct
top-1 ids (0.257 / 0.357 < 0.70). The five-segment count is a fixed top-gap
rule, not an adaptive segmentation. Per the hub doc, H2 (multi-action T=32/64
with known boundaries) is now a prerequisite before any further meaning-
segmentation claim.

### 5.3 Hub verdict

**Unchanged: NO_PASS.** The corrected baseline (0.933 / 0.820) does not rescue
any candidate; the corrected hub diagnostics and the A7 rejection stand. The
only change is that the legacy 0.946/0.893 numbers must no longer be quoted as
clean-data baselines.

### 5.4 Consequences for earlier v10.1 text

- Do **not** quote `video_meme_segmentation.md` §3.1/§3.3/§3.4 numbers as
  clean-data results: B/I 147, Jaccard 0.982, distinct 0.80, "88.7% redundant",
  and the transition table were all measured on duplicate frames.
- The "T=8 degeneracy" claim from the same trajectory family is equally suspect
  and must be re-run on corrected extraction.
- The 4096-d matrix path (`tools/llava_signal_matrix.py`) likely shares the
  missing-`-vsync 0` bug; it must be audited before any 4096 conclusion.
- The corrected numbers to use are: segmentation pooled B/I 1.330/1.172,
  Jaccard 0.825/0.805, shared distinct 0.257/0.357, G 0.211/0.251, segments
  5.00; hub dominance 0.933/0.820; duplicate rates 1.4%/1.8%.

## 6. Reproduction

```bat
REM 0) extractor self-check (fixed path >=90% unique; legacy path reproduces the bug)
runtime_store\venvs\vision-cu111\Scripts\python.exe tools\video_meme_segmentation.py --self-check

REM 1) pre-registration (must precede the run)
runtime_store\venvs\vision-cu111\Scripts\python.exe tools\video_segmentation_corrected.py --mode prereg
REM    -> build/tmp/video_meme_seg/segmentation_corrected_prereg.json

REM 2) corrected segmentation study (re-extract with the fixed shared extractor)
runtime_store\venvs\vision-cu111\Scripts\python.exe tools\video_segmentation_corrected.py --mode run --force-extract
REM    -> segmentation_corrected_results.json, segmentation_corrected_table.md
REM    -> live128_T16_vsync0.npz, live128_T16_heldout60_vsync0.npz

REM 3) hub dominance baseline on clean frames (discovery + held-out)
runtime_store\venvs\vision-cu111\Scripts\python.exe tools\hub_rework_probe.py --mode baseline --data corrected
REM    -> hub_rework_baseline_ladder_corrected.json

REM 4) duplicate audit through the fixed path
runtime_store\venvs\vision-cu111\Scripts\python.exe tools\hub_rework_probe.py --mode reextract
REM    -> hub_rework_duplicate_audit.json
```

The corrected segmentation run is deterministic: fixed seeds, sorted file lists,
the same ONNX encoder/preprocessing. Re-extraction reproduces the earlier
corrected caches to max abs difference 0.0.

## 7. Limitations

1. **Estimator choice.** Pooled B/I is pre-registered as primary; the doc's
   literal ratio-of-means (3.66/3.22) and the legacy MOR (4.18/4.41) still pass
   ≥2.0. The retraction does not depend on B/I alone: distinct fails under the
   shared vocabulary on both sets, and the per-clip protocol fails G on both
   sets. But a reader who insists on MOR + private vocabulary can recover a 4/5
   *count* on corrected discovery (B/I 7.48, Jaccard 0.612, distinct 1.000,
   G 0.071 FAIL); held-out is 3/5, none of the published magnitudes survive, and
   that is not the published result.
2. **Single-action 2 s clips.** Per-clip dominance may be semantically correct
   here; the segmentation itself does not pass on these clips. H2 (multi-action
   T=32/64) is the right next test.
3. **Fixed-count segmentation.** js_p75 on T=16 keeps exactly 4 of 15 gaps →
   exactly 5 segments for every clean clip. "Compression" is therefore not
   evidence of adaptive meaning segmentation.
4. **128-d only.** The 4096 matrix path is not re-tested; its extractor likely
   shares the vsync issue.
5. **Held-out covers 40 of 44 discovery classes** (largest-remainder quotas give
   zero to four singleton classes); held-out clips are disjoint files and the
   global vocabulary never sees them.
6. **No bootstrap for the segmentation criteria** (the doc's protocol does not
   specify one); the hub criteria retain their own pre-registered bootstrap.
7. **Provenance note.** The legacy `segmentation_results.json` /
   `segmentation_table.md` artifacts were regenerated from `live128_T16.npz`
   with the original protocol after the fixed-extractor self-check overwrote
   them; the regenerated values reproduce the published table exactly
   (B/I 147.118, Jaccard 0.9823, distinct 0.7982, G 0.0233). The authoritative
   "before" numbers are those in `video_meme_segmentation.md` §3.1/§3.3.

## 8. Artifacts and files touched

| path | role |
|---|---|
| `tools/video_meme_segmentation.py` | shared extractor: `-vsync 0`, cache stamp, duplicate gate, self-check |
| `tools/hub_rework_probe.py` | delegates decoding/audit to the shared module; `--mode baseline --data corrected` |
| `tools/video_segmentation_corrected.py` | pre-register + run the corrected study (new) |
| `build/tmp/video_meme_seg/segmentation_corrected_prereg.json` | pre-registration (sha256 recorded above) |
| `build/tmp/video_meme_seg/segmentation_corrected_results.json` | per-set/per-protocol metrics, criteria, verdicts |
| `build/tmp/video_meme_seg/segmentation_corrected_table.md` | generated tables |
| `build/tmp/video_meme_seg/live128_T16_vsync0.npz` | corrected discovery cache (120×16×128, stamped/audited) |
| `build/tmp/video_meme_seg/live128_T16_heldout60_vsync0.npz` | corrected held-out cache (60×16×128) |
| `build/tmp/video_meme_seg/hub_rework_duplicate_audit.json` | before/after duplicate audit with gate flags |
| `build/tmp/video_meme_seg/hub_rework_baseline_ladder_corrected.json` | corrected hub ladder (discovery + held-out) |
| `build/tmp/video_meme_seg/extractor_selfcheck.json` | one-clip fixed-vs-legacy decoder proof |

No product source, build, production service, or git commit was touched.
