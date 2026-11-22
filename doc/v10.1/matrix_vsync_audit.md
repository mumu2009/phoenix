# 4096-d LLaVA matrix path — `-vsync 0` audit, duplicate table, corrected re-extraction

Status: tools-only execution. No product source changed, no build, no git, no
production touched. Everything below is reproducible from
`tools/matrix_vsync_audit.py` (new) + the existing extractor.

Artifacts:

| what | path |
|---|---|
| audit JSON (this doc's numbers) | `build/tmp/video_meme_seg/matrix_vsync_audit.json` |
| physics / provenance probe | `build/tmp/video_meme_seg/matrix_vsync_physics.json` |
| compare (old vs corrected) | `build/tmp/video_meme_seg/matrix_vsync_compare.json` |
| re-checks (lnn / representation D) | `build/tmp/video_meme_seg/matrix_vsync_recheck.json` |
| A4 projector re-fit on corrected pairs | `build/tmp/video_meme_seg/unit_proj_128_4096_vsync0.{f32,json}` |
| **corrected cache** | **`build/tmp/video_meme_seg/matrix_T8_40_vsync0/l2_shard_0.npz`** |
| legacy (buggy) cache | `build/tmp/video_meme_seg/matrix_T8_40/l2_shard_0.npz` |

## 0. Verdict

1. **The 4096 path had the same bug.** `tools/llava_signal_matrix.py:
   decode_clip_frames` ran ffmpeg without `-vsync 0`. It is a *private copy* of
   the command that was fixed for the 128-d path, so the fix did not reach it.
2. **It is proven, not inferred.** Re-decoding 6 of the cached clips both ways
   and re-encoding with the same LLaVA tower gives
   `cos(cached rows, legacy-decoded rows) = 1.000000` (all 6 clips, all 8 frame
   positions) versus `0.9828–0.9941` for the corrected decode: the cache *is*
   the constant-frame-rate (CFR) padded stream.
3. **Duplicate fraction of `matrix_T8_40` = 83.75%** (1.30 distinct frames per
   8-frame clip; 29/40 clips held exactly **one** distinct image, 10 clips two,
   1 clip three). Same order as the 74.8% that invalidated the 128-d
   segmentation PASS, and worse.
4. **Corrected set**: 40 clips × 8 frames re-extracted with `-vsync 0` →
   `build/tmp/video_meme_seg/matrix_T8_40_vsync0/l2_shard_0.npz`,
   **duplicate fraction 0.0000** (8.00/8 distinct per clip, all 40 clips),
   625 s at 1.95 s/frame.
5. **Consequence**: every 4096 conclusion that depends on *frame-to-frame
   change* must be re-run or retracted. The verdict table is §5. The
   single-frame 4096 result (sigtrace's 576×4096 proof matrix from one image)
   is **unaffected** — it never decoded video.
6. **What survived the re-checks** (§4.5/§4.6): the LNN (c) *decision*
   (NOT SUPPORTED) and the representation-D *decision* (FAIL on the 20%
   dominance gate) still stand — but every quoted magnitude changes (LNN
   170× → 4.4×; identity MSE 0.00095 → 0.0999) and one mechanism flips
   completely: at T=8 the corrected 4096 matrix has **2.06× the boundary
   contrast** of the 128-d view (B/I 7.44 vs 3.61), instead of "no boundaries
   in both".
7. **Not re-run here, same bug, still exposed**: `lnn_fair/matrix_T8_100`
   (100×8, 84.4% duplicates), the original `l2_signal` 120×T=4 caches (75%),
   and `matrix_T8` (12×8, 82.3%). The third offline extractor
   (`tools/video_train_head.py`) is fixed in the same pass; no cache it
   produced was re-extracted.

## 1. Exact command lines

### 1.1 The buggy invocation (4096 path, before this audit)

`tools/llava_signal_matrix.py:decode_clip_frames` (production of every
`matrix_*` cache — `matrix_T8`, `matrix_T8_40`, `lnn_fair/matrix_T8_100`,
`l2_signal/l2_shard_*`):

```
ffmpeg -hide_banner -loglevel error -i <clip>
       -vf select='not(mod(n,step))',scale=336:336
       -frames:v 8
       -f rawvideo -pix_fmt rgb24 pipe:1
```

`step = round(duration*fps / n_frames)`; no `-vsync 0` / `-fps_mode
passthrough`. The `select` filter keeps one frame every `step` source frames,
but the default CFR muxer re-emits each kept frame `step` times, and
`-frames:v 8` then truncates that padded stream. A "T=8" trajectory therefore
contains `ceil(8/step)` distinct images — for these HMDB clips (30 fps,
1.2–13.1 s → step 4–49) that is 1–3, usually 1.

### 1.2 The fixed invocation (now in the extractor)

`tools/llava_signal_matrix.py:decode_clip_frames` (this audit; `FRAME_MODE =
"vsync0"`, sidecar + npz stamp, `vsync0=False` kept only for regression demos):

```
ffmpeg -hide_banner -loglevel error -i <clip>
       -vf select='not(mod(n,step))',scale=336:336
       -frames:v 8 -vsync 0
       -f rawvideo -pix_fmt rgb24 pipe:1
```

### 1.3 Siblings

| file | decodes video? | `-vsync 0` |
|---|---|---|
| `tools/llava_signal_matrix.py` (`decode_clip_frames`, 336 px, 4096 rows) | **yes** | **was missing → fixed here** (`:396-430`) |
| `tools/video_train_head.py` (`extract_clip_frames`, 224 px, 128-d head path) | **yes** | **was missing → fixed here too** (`:726-751`) |
| `tools/video_meme_segmentation.py` (`decode_frames`, 224 px, 128 path) | yes | present (`-vsync 0`, `:108-112`), cache stamp + 5% gate |
| `tools/matrix_runner.py` (runtime producer) | **no** — single image (`Image.open`) / 16 kHz wav only | n/a |
| `tools/matrix_service.py` (runtime service) | **no** — `modality ∈ {image,audio}` | n/a |
| `tools/matrix_runner.py` callers: `external_mixed_modal_io.cpp:47,230,268` | no — one image per request; matrix rows come from the artifact store | n/a |
| `video_model.cpp` / its callers | **no** — `encode()` takes image bytes (`cv::imdecode`, `:725`) or a concept vector; `decode()` returns PNG bytes. No temporal/file decode | n/a |
| `frontend_server.cpp:7466` | camera only (`cv::VideoCapture`, `cv::CAP_V4L2`) | n/a |

So the runtime matrix producer never decoded video: the bug is confined to the
offline video caches. The other offline video extractor
(`video_train_head.py`, 224 px / 128-d head path) had the same omission and was
fixed in the same pass (no head cache re-extracted here).

## 2. Duplicate table (cached artifacts on disk)

A duplicate = a frame whose L2-normalised 4096-d mean-token row repeats an
earlier frame of the same clip (`cos > 0.9999`; the exact-equality count is
identical here, i.e. the repeated rows are byte-identical encoder outputs).

| cache | clips × T | frame_mode stamp | distinct frames / clip | duplicate fraction |
|---|---|---|---|---|
| `build/tmp/l2_signal/l2_shard_{0,1,2}.npz` | 120 × 4 | none (legacy CFR) | **1.00** | **75.00%** |
| `build/tmp/video_meme_seg/matrix_T8/l2_shard_0.npz` | 12 × 8 | none (legacy CFR) | **1.42** | **82.29%** |
| `build/tmp/video_meme_seg/matrix_T8_40/l2_shard_0.npz` | 40 × 8 | none (legacy CFR) | **1.30** | **83.75%** |
| `build/tmp/lnn_fair/matrix_T8_100/l2_shard_0.npz` | 100 × 8 | none (legacy CFR) | **1.25** | **84.38%** |
| `build/tmp/video_meme_seg/matrix_T8_40_vsync0/l2_shard_0.npz` (corrected) | 40 × 8 | `vsync0` | **8.00** | **0.00%** |

`matrix_T8_40` per clip (40 clips, 23 classes; `step` from ffprobe duration×fps/8):

| # | class | step | distinct/8 | dup fraction | # | class | step | distinct/8 | dup fraction |
|---|---|---|---|---|---|---|---|---|---|
| 0 | catch | 5 | 2 | 0.750 | 20 | ride_horse | 14 | 1 | 0.875 |
| 1 | dribble | 8 | 2 | 0.750 | 21 | run | 5 | 2 | 0.750 |
| 2 | dribble | 16 | 1 | 0.875 | 22 | run | 13 | 1 | 0.875 |
| 3 | dribble | 10 | 1 | 0.875 | 23 | run | 9 | 1 | 0.875 |
| 4 | eat | 12 | 1 | 0.875 | 24 | shake_hands | 10 | 1 | 0.875 |
| 5 | golf | 10 | 1 | 0.875 | 25 | shoot_bow | 49 | 1 | 0.875 |
| 6 | golf | 21 | 1 | 0.875 | 26 | shoot_bow | 13 | 1 | 0.875 |
| 7 | handstand | 10 | 1 | 0.875 | 27 | shoot_gun | 8 | 2 | 0.750 |
| 8 | hit | 4 | 3 | 0.625 | 28 | smile | 9 | 1 | 0.875 |
| 9 | hit | 5 | 2 | 0.750 | 29 | smoke | 17 | 1 | 0.875 |
| 10 | hug | 6 | 2 | 0.750 | 30 | somersault | 9 | 1 | 0.875 |
| 11 | hug | 10 | 1 | 0.875 | 31 | somersault | 11 | 1 | 0.875 |
| 12 | jump | 8 | 2 | 0.750 | 32 | stand | 7 | 2 | 0.750 |
| 13 | jump | 7 | 2 | 0.750 | 33 | stand | 11 | 1 | 0.875 |
| 14 | kick_ball | 5 | 2 | 0.750 | 34 | throw | 10 | 1 | 0.875 |
| 15 | pullup | 14 | 1 | 0.875 | 35 | turn | 12 | 1 | 0.875 |
| 16 | pullup | 10 | 1 | 0.875 | 36 | turn | 10 | 1 | 0.875 |
| 17 | pushup | 10 | 1 | 0.875 | 37 | walk | 21 | 1 | 0.875 |
| 18 | pushup | 10 | 1 | 0.875 | 38 | walk | 9 | 1 | 0.875 |
| 19 | ride_horse | 12 | 1 | 0.875 | 39 | walk | 11 | 1 | 0.875 |

Histogram of distinct frames/clip: `{1: 29, 2: 10, 3: 1}` → mean 1.30,
consecutive-frame duplicate rate 0.9571 (95.7% of adjacent pairs are the same
image). Note the only clips with 2–3 distinct frames are those whose `step` is
small (short clips): the bug's severity is a function of clip length, not of
content.

## 3. Corrected extraction (`-vsync 0`)

```
runtime_store\venvs\vision-cu111\Scripts\python.exe tools\matrix_vsync_audit.py reextract --threads 16
```

- Same 40 clips, same order, same 336 px CLIP preprocessing, same LLaVA tower +
  projector (`vision_tower/model.safetensors` sha256 `4a0eefa6…`, projector
  sha256 `d41e99a5…`), same ONNX 128-d encoder for the `live128` sidecar, batch 8.
  The only difference from the legacy run is the ffmpeg flag.
- Output: `build/tmp/video_meme_seg/matrix_T8_40_vsync0/l2_shard_0.npz`
  (`frame_means` 40×8×4096 f32, `live128` 40×8×128, `labels`, `paths`,
  `frame_mode="vsync0"`, `dup_audit`, `steps`).
- 625.1 s = **1.95 s/frame** (legacy run: 554 s = 1.73 s/frame; the corrected
  decode is slightly slower because all 8 frames are real).
- Post-extraction duplicate audit: **0.0000** (8/8 distinct in every clip).

### 3.1 Provenance proof (`physics` subcommand)

Six cached clips decoded twice with the *same* `decode_clip_frames` (only the
flag differs), both re-encoded through LLaVA, compared with the cached rows:

| clip | step | distinct (legacy) | distinct (fixed) | min cos(cache, legacy) | min cos(cache, fixed) |
|---|---|---|---|---|---|
| 0 | 5 | 2 | 8 | **1.000000** | 0.9889 |
| 1 | 8 | 2 | 8 | **1.000000** | 0.9779 |
| 2 | 16 | 1 | 8 | **1.000000** | 0.9635 |
| 3 | 10 | 1 | 8 | **1.000000** | 0.9941 |
| 4 | 12 | 1 | 8 | **1.000000** | 0.9789 |
| 5 | 10 | 1 | 8 | **1.000000** | 0.9934 |

`verdict: "cache matches the LEGACY (no -vsync 0) decode"`. A cosine of exactly
1.0 across all 8 positions means identical pixels reaching the tower, which the
corrected decode cannot produce.

## 4. What changes with corrected frames

### 4.1 Frame-transition redundancy (the "88.7%" family statistic)

Protocol identical to `tools/video_meme_seg_transition.py`: global K=16
prototypes on L2-normalised frames, `p_t = softmax(cos(p_t, protos)/0.1)`,
redundant = `JS(p_t, p_{t+1}) < 1e-3` over all 280 transitions.

| representation | redundant fraction (JS<1e-3) | mean JS | median JS | mean adjacent cosine |
|---|---|---|---|---|
| 4096 matrix, **legacy (buggy)** | **1.000** | 3.6e-6 | **0.0** | 0.99974 |
| 4096 matrix, **corrected** | **0.950** | 3.1e-4 | 1.09e-4 | 0.99482 |
| 128-d live, legacy (buggy) | 0.971 | 1.9e-4 | 0.0 | 0.99778 |
| 128-d live, **corrected** | **0.225** | 4.2e-3 | 2.18e-3 | 0.94225 |

Reading, honestly:

- On the buggy caches **every** statistic collapses: 280/280 transitions have
  median JS exactly `0.0` (12/280 non-zero at all). This is what "88.7%
  redundant" and "T=8 has no boundaries" were measuring.
- On corrected frames the 128-d view lands exactly where the 128-d corrigendum
  put it (~23% <1e-3), which validates the protocol.
- The 4096 view still reads 95% at the *same absolute* threshold, but that is a
  **representation-scale effect, not duplicate frames**: the 4096 mean-token
  geometry has adjacent cosine 0.995 and compresses JS ~13× relative to 128
  (median 1.09e-4 vs 2.18e-3). The threshold calibrated on 128 is not
  transferable. In-space before/after:

| threshold | 4096 legacy | 4096 corrected |
|---|---|---|
| JS < 1e-5 | 0.957 | 0.043 |
| JS < 1e-4 | 0.993 | 0.464 |
| JS < 1e-3 | 1.000 | 0.950 |

- Model-free check (no prototypes, no τ): mean relative L2 change between
  adjacent frames **0.00405 → 0.10000** (25×), median **0.0 → 0.0876**. The
  frames now actually differ.

### 4.2 Does the row content change? (cosine to the old rows)

| metric | value | reading |
|---|---|---|
| `cos(old row_0, new row_0)` | **1.000000** (all 40 clips) | frame 0 was never duplicated — identical pixels, same encoder |
| `cos(old row_j, new row_j)` raw, mean / min | 0.9904 / 0.9283 | raw cosine is saturated by the common mean direction |
| `cos(old row_j, new row_j)` **mean-removed**, mean / min | **0.8228 / −0.2343** | the residual (informative) direction changed substantially; one position flips sign |
| old duplicate rows vs old row_0, raw | 0.99914 | rows 1–7 *are* row 0 |
| clip-mean row raw / mean-removed cosine | 0.9942 / 0.8756 | clip statistics move less than per-frame ones |

So: "does the row content change materially?" — **the raw cosine says no
(0.99), the centred cosine says yes (0.82, and −0.23 at the worst position)**.
This is the same trap `train_unit_projector.py` documents: 4096-d frame means
are dominated by one common direction, so any raw-cosine comparison of 4096
rows is uninformative. The corrected rows are genuinely different content;
only frame 0 is shared.

### 4.3 Unit rows / A1 media seed (the 64-row `frame_means` artifact)

`tools/make_a1_seed_matrix.py` takes `frame_means.reshape(-1,4096)[:64]`
= clips 0–7 × 8 frames. That is exactly the `MEDIA` arm of the A1 delivery run
(`a1_unit_delivery.md` §3), and the gateway's row path is
dedup(`cos>0.99`) → gist pool K=8 → rescale to norm 0.55.

| | legacy 64 rows | corrected 64 rows |
|---|---|---|
| rows after dedup (cos 0.99) | **8** | **17** |
| matrix rank | 8 | 17 |
| mean pairwise cosine | 0.9554 | 0.9621 |
| mean row norm (raw) | 24.41 | 25.30 |
| pooled 8 positions, mean pairwise cosine | 0.9618 | 0.9801 |

The legacy set was `8 distinct images × 8 copies`; the gateway's
`[io-matrix] dedup before=64 after=8 cos=0.99` line — recorded as a *feature*
in `a1_unit_delivery.md` §3 ("dedup | before=64 after=8 cos=0.99 every tick") — is
in fact the duplicate-frame bug seen through the dedup filter. The corrected
set keeps 17 rows (real frames are similar but not identical at 0.99), i.e. the
delivery arm was exercised with ~2× the row diversity it actually had, and the
8 soft positions were 8 copies of 8 different clip-opening frames rather than
a temporal trajectory.

Order carries no information in the legacy rows: **289/320 rows are exactly
equal to their clip's row 0** (corrected: 40/320, i.e. only row 0 itself), and
reversing the frame order leaves **29/40 clips bit-identical** (6/8 of the A1
seed clips; corrected: 0/40). A "gold rows vs within-clip shuffled rows" control
on these rows therefore has **zero power** — the shuffled payload is the same
payload. That is the media-row analogue of the rig's positive control; the
text-row rig itself is unaffected (§5).

What this does **not** invalidate: the *delivery* claim itself (rows sent = 8,
`context_units_used = 8`, `skipped = 0`, no fallback, row-norm rescaled). Those
are plumbing facts about widths, budgets and the server patch — they hold for
any 4096-d rows, duplicated or not. What it does invalidate is any statement
about *what those rows carried* (a "media trajectory") and any comparison of
gold vs shuffled media rows: with 87.5% copies, the "trajectory" arm has one
effective frame per clip.

### 4.4 A4 projector training pairs (128 → 4096)

`tools/train_unit_projector.py` reported "320 pairs". Under the audit:

| | pairs | effectively distinct target rows (cos>0.9999) |
|---|---|---|
| legacy `matrix_T8_40` | 320 | **52** |
| corrected `matrix_T8_40_vsync0` | 320 | **320** |

The 524,288-parameter ridge was fitted on ~52 distinct 4096-d targets, not 320,
and the clip-grouped CV could not expose it (duplicates sit inside a clip, so
they never straddle a fold — the split looks clean while the data is not).

Re-fit on the corrected cache (same script, same lambdas, `--out` to
`build/tmp/video_meme_seg/unit_proj_128_4096_vsync0`; the shipped artifact in
`config/io/` was **not** overwritten):

| metric (ridge, clip-grouped 5-fold) | legacy fit | corrected fit |
|---|---|---|
| λ (selected) | 100 | 100 |
| held-out raw row cosine | 0.9703 | 0.9700 |
| global-mean-row baseline cosine | 0.9735 | 0.9711 |
| **held-out centred (off-mean) cosine** | **0.2060** | **0.2728** |
| **held-out residual R²** | **−0.2247** | **−0.0282** |
| clip-mean cosine | 0.9709 | 0.9751 |
| shuffled-row control cosine | 0.9542 | 0.9541 |
| `informative` flag | False | **False** |

So the A4 *verdict* survives: the projector's own gate (centred cosine ≥ 0.5
**and** residual R² > 0) is still failed, and the shuffled control is still only
1.6 pp below the gold cosine (raw cosines are dominated by the mean direction).
The corrected fit is somewhat better (centred cosine +0.067, R² −0.22 → −0.03),
so "no usable linear signal at this sample size" should be restated as
"residual R² still ≤ 0 at 320 distinct pairs" — the number changes, the decision
does not.

### 4.5 LNN claim (c) — `lnn_fit_evaluation.md` / `lnn_fair_evaluation.md` D2

Re-run on the corrected cache (same protocol, same split seed, same PCA, same
baselines; `tools/lnn_probe.py --matrix matrix_T8_40_vsync0/... --only matrix`):

| model (4096, PCA-64, 196 train / 84 test transitions) | legacy cache | corrected cache |
|---|---|---|
| identity (predict `z_{t+1}=z_t`) | **0.000946** | **0.099921** |
| mean | 0.262718 | 0.476261 |
| ridge (= `LatentTransitionModel` family) | 0.007182 (cos 0.982) | 0.299036 (cos 0.651) |
| GRU-8 | 0.19922 | 0.53445 ± 0.01951 |
| **LTC-8** | 0.16452 | **0.44089 ± 0.01082** |
| CfC-8 | 0.16318 | 0.49074 ± 0.01349 |
| PCA explained variance (64 dims) | 1.0000 ⚠ | **0.9855** |
| verdict (`best_lnn ≤ 0.90 × best baseline`) | NOT SUPPORTED | **NOT SUPPORTED** |

Reading:

- The **direction survives**: LNN/GRU/CfC still lose to identity. The published
  *magnitude* does not: "identity 0.00095, LNN ≈170× worse" becomes
  "identity 0.0999, LTC ≈4.4× worse" (CFC 4.9×, GRU 5.3×). The "170×" and
  "17–40×" margins must not be quoted.
- The old "ridge ≈ identity" (0.0072 vs 0.00095) was also a duplicate artifact:
  on clean frames ridge is **3× worse** than identity (0.299 vs 0.0999) — the
  best predictor of the next frame really is "the current frame".
- The blanket red flag "PCA explained variance 1.000 ⇒ the matrix itself is
  redundant" (`lnn_fit_evaluation.md` §7.2) no longer holds: 0.9855 over 224
  training frames in 4096-d is ordinary (all 64 components non-degenerate). The
  "matrix is redundant" note must be dropped.
- The LNN hypothesis still fails its pre-registered rule, so the *decision*
  ("do not integrate LNN for the multimodal position") is unchanged; only the
  evidence line has to be rewritten.
- `lnn_fair` D2 (`matrix_T8_100`, 84.4% duplicates) was **not** re-run here
  (100×8 = 800 frames ≈ 26 min); by construction its identity MSE
  0.0066–0.0080 and its "17–40×" margins are the same artifact and must be
  re-extracted with `-vsync 0` before the D2 line is quoted.

### 4.6 Representation variant D — "4096 does not mitigate hub dominance"

Re-run with `--only-d --matrix-dir matrix_T8_40_vsync0` (same 40 clips, same
K=16/τ=0.10/js_p75 probe; the 128-d arm is re-extracted through the *fixed*
shared extractor, 8/8 distinct, 13.5 s):

| representation (T=8, 40 clips) | dominance_clip | B/I | within-seg Jaccard | segments | G |
|---|---|---|---|---|---|
| live128, **legacy** | 1.000 | **0** | 1.000 | 1.0 | 0.725 ⚠ |
| matrix4096, **legacy** | 0.988 | **0** | 1.000 | 1.0 | 0.725 ⚠ |
| live128, **corrected** | 0.9625 | **3.61** | 0.7595 | 3.00 | 0.294 |
| matrix4096, **corrected** | **0.9469** | **7.44** | **0.8375** | 3.00 | 0.177 |

Pre-registered acceptance (dominance drop ≥20% vs same-clip live128 **and**
B/I ratio ≥0.90): dominance drop **−1.6%** (fail), B/I ratio **2.06** (pass) →
**overall FAIL** — the old verdict stands, but for the opposite reason:

- The old "B/I = 0 for both representations, no boundaries, T=8 degenerates"
  is **retracted**: it was 100% identical adjacent frames (JS = 0 in the
  interior). On corrected frames the same 40 clips yield B/I 3.6 (128) and
  7.4 (4096) and ~0.76/0.84 within-segment Jaccard.
- The *mechanism* claim flips: at T=8 the 4096 matrix has **2.06× the boundary
  contrast** of the 128-d view and higher within-segment coherence, i.e. it is
  the *better* temporal signal — it simply does not reduce top-1 dominance
  (0.947 vs 0.963, −1.6%), which was the pre-registered question. The old
  "4096's richness does not help" wording must be replaced by "4096 carries
  more boundary contrast but the same dominance".
- `prediction_gain_G` is *lower* for 4096 (0.177 vs 0.294): in the 4096 space
  the previous frame predicts the next meme distribution better than the segment
  mean does (G is 1 − E_seg/E_prev). That is a real difference between the two
  views on clean frames — not an artifact — and it is the one place where the
  128-d view looks better at T=8.

### 4.7 Original L2 experiment (120 clips × T=4) — not re-run here

`build/tmp/l2_signal/l2_metrics.json` (the L2 read-out: ARI/NMI separability,
`top1_step_rollout_cos`, `identity_cos = 1.0`, `improvement_over_identity
< 0`) was produced from the 120×4 caches with **75% duplicate frames** (1.00
distinct frame per 4-frame clip). It was not re-extracted in this audit
(120 clips × 4 = 480 frames ≈ 15 min; the 40×8 corrected set is the audit's
contract). Treat every number in that file as *retracted until re-run*.

## 5. Verdict table — which prior results survive

Legend: **SURVIVES** = unaffected by the bug; **RE-RUN** = must be recomputed
on a corrected cache before being quoted; **RETRACT** = measured on the
degenerate cache and no longer citable.

| prior result | where | 4096 dependency | verdict |
|---|---|---|---|
| "delivery works: 8 rows sent, `used=8`, `skipped=0`, no fallback" | `a1_unit_delivery.md` §3 | rows were `matrix_T8_40` but the claim is width/budget plumbing | **SURVIVES** (plumbing); row *content* claim RE-RUN |
| "row-norm raw 24.36 → 0.55" | `a1_unit_delivery.md` §3 | norm of the 64 media rows | **SURVIVES** (corrected norm 25.30; same ~45× mismatch) |
| "dedup before=64 after=8" as evidence of dedup | `a1_unit_delivery.md` §3 | is the duplicate bug | **RETRACT as a feature** (corrected: 64→17) |
| A4 projector metrics (centred cos 0.206, R² −0.22, "320 pairs") | `a1_unit_delivery.md` §2.2, `config/io/unit_proj_128_4096.json` | trained on ~52 distinct rows | **verdict SURVIVES, numbers updated** — corrected: centred 0.273, R² −0.028, still fails its own gate (§4.4) |
| "4096 T=8 has no boundaries, dominance 0.988, D FAIL" | `representation_variants_results.md` §4 | 100% redundant transitions | **verdict FAIL SURVIVES, mechanism RETRACTED** — corrected B/I 7.44 (vs 128: 3.61), i.e. 4096 has ~2× boundary contrast; dominance only −1.6% (§4.6) |
| "T=8/T=4 degenerates to 1–1.4 segments" | `video_meme_segmentation.md` §3.2b, `arch_backlog.md:100` | the degeneracy *is* the bug | **RETRACT** |
| "88.7% of frame transitions redundant" | `video_meme_segmentation.md` §3, `transition_results.json` | measured on 128-d legacy cache (already retracted there); the 4096 analogue is 100% | **RETRACT** (already known for 128; now also for 4096) |
| LNN (c) "identity 0.00095, LNN 170× worse", "ridge≈identity", "PCA ev 1.000" | `lnn_fit_evaluation.md` §4.3/§7.2 | identity error ≈ 0 because frames are copies | **verdict NOT SUPPORTED SURVIVES, all magnitudes RETRACTED** — corrected: identity 0.0999, LTC 4.4× worse, ridge 3× worse than identity, PCA ev 0.9855 (§4.5) |
| LNN-fair D2 "identity 0.0066–0.0080, liquid 17–40× worse" | `lnn_fair_evaluation.md` §3 | `matrix_T8_100`, 84.4% duplicates | **RE-RUN** (not re-run here: 100×8 = 800 frames ≈ 26 min; same fix applies) |
| L2 rollout/separability (`identity_cos 1.0`, ARI/NMI) | `build/tmp/l2_signal/l2_metrics.json` | 75% duplicates at T=4 | **RETRACT until re-run** |
| sigtrace: 4096 rows are a low-rank coherent bias, not decodable image info | `unit_rows_signal_tracing.md` | rows are 576×4096 from **one image** (goldfish), no video decode | **SURVIVES** |
| unit-row rig gates (gold vs shuffled, prepend/append) | `unit_row_utility_rig.md`, `stability_evidence/unit_row_rig_results_*.jsonl` | rig rows are `/phx/enc` hidden states of **answer text**, not video frames (`unit_row_rig.py:373-411`) | **SURVIVES** (not on this path) |
| "4096 matrix extractor validated (cos 1.000000)" | `video_training.md` §9 | image-level validation against a recorded cache; no video decode | **SURVIVES** |
| segmentation PASS B/I 147 etc. | `video_meme_segmentation.md` | already retracted by `video_segmentation_corrected.md` | stays retracted |

## 6. Re-check protocol (exact commands)

```
runtime_store\venvs\vision-cu111\Scripts\python.exe tools\matrix_vsync_audit.py recheck
  -> runs tools/lnn_probe.py --matrix <corrected> --only matrix --out lnn_probe_results_vsync0.json
  -> runs tools/video_representation_probe.py --only-d --matrix-dir <corrected> ...
```

Results are inlined in §4.5 (LNN) and §4.6 (variant D); raw JSON in
`build/tmp/video_meme_seg/matrix_vsync_recheck.json`,
`lnn_probe_results_vsync0.json`, `representation_results_vsync0.json`.

Summary of the two re-checks:

| prior claim | legacy number | corrected number | outcome |
|---|---|---|---|
| LNN (c) beats identity on 4096 frames | LTC 0.1645 vs identity 0.00095 | LTC 0.4409 vs identity 0.09992 | **NOT SUPPORTED** (unchanged decision, margin 170× → 4.4×) |
| 4096 at T=8 has no boundary signal | B/I 0 | B/I 7.44 (128: 3.61) | **RETRACTED** — boundaries exist; 4096 has ~2× the contrast |
| 4096 does not reduce hub dominance | 0.988 vs 1.000 | 0.947 vs 0.963 | **SURVIVES** (−1.6% < 20% gate) |

## 7. Files / reproduction

New/changed tools (tools/ is gitignored):
- `tools/matrix_vsync_audit.py` — new: `audit | physics | reextract | compare | recheck | collect | all`.
- `tools/llava_signal_matrix.py` — `decode_clip_frames` now passes `-vsync 0`
  by default (`vsync0=True`), stamps `frame_mode="vsync0"` in the npz + sidecar,
  documents the failure mode. `vsync0=False` reproduces the legacy stream.
- `tools/lnn_probe.py` — `--matrix / --out / --only` so the 4096 arm can be
  re-run on the corrected cache (default path unchanged).
- `tools/video_representation_probe.py` — `--matrix-dir / --out / --d-live-out /
  --only-d` so variant D can be re-run without overwriting the legacy evidence.
- `tools/video_train_head.py` — `extract_clip_frames` now passes `-vsync 0` as
  well (the 224 px / 128-d temporal-head path had the same omission). No head
  cache was re-extracted here; any cache it produced before this fix is
  affected, but the §9 teacher extract in `video_training.md` is image-level
  and unaffected.

Reproduce:

```bat
set PY=runtime_store\venvs\vision-cu111\Scripts\python.exe
REM 0) duplicate audit of every cached matrix + the old/new comparison (fast)
%PY% tools\matrix_vsync_audit.py collect
REM 1) provenance: which ffmpeg command produced the cache (6 clips, ~3 min)
%PY% tools\matrix_vsync_audit.py physics --physics-clips 6
REM 2) corrected 40 clips x 8 frames WITH -vsync 0 (~10.5 min, 1.95 s/frame)
%PY% tools\matrix_vsync_audit.py reextract --threads 16
REM 3) everything end-to-end (physics + reextract + audit + compare + recheck)
%PY% tools\matrix_vsync_audit.py all
REM 4) A4 projector re-fit on the corrected pairs (does NOT touch config/io/)
%PY% tools\train_unit_projector.py --live build\tmp\video_meme_seg\matrix_T8_40_vsync0\l2_shard_0.npz --out build\tmp\video_meme_seg\unit_proj_128_4096_vsync0
```

No product source, no build, no git, no production process was touched. All new
artifacts live under `build/tmp/video_meme_seg/`.
