# v10.1 image-head inference wiring (trained 128→128 head → live concept path)

Status: **implemented, sidecar-built and verified in isolation; PRODUCTION NOT
FLIPPED.** The flag is default-off, `config/phoenix.json` was not edited, the
live gateway (:5096), the frontend (:5081) and the three llama-servers
(:8082/:8093/:8100) were never stopped, restarted or reconfigured, and
`compile.bat` / `compile_gtest.bat` were not run. No git commit.

Round date: 2026-11-22 (+08:00). Prior evidence this builds on:
`doc/v10.1/io_training.md` (§4 head definition, §5.1 +5.75 pp, §7 "trained heads
are not wired"), `doc/v10.1/io_model_inventory.md` (§0 findings 3/4, §1.3 live
image path), `doc/v10.1/io_signal_matrix_design.md` (§1.2–1.3 producer/consumer
break), `tools/resnet_head_adapter.py` (deployed ResNet50 adapter protocol).

## 1. The seam

`VideoLocalOnnxModel::encode()` — `video_model.cpp:590-663` — is the single place
where image bytes become the 128-d concept vector every consumer sees:

```
bytes -> prepareImageInput() -> runLocalOnnx(<variant>/best.onnx) -> `values`
      -> [NEW] trained head: values = W @ values + b        (io.imageHead.enabled)
      -> projectToDimension(values, targetDim, 0x57494D47)  (only if targetDim != 128)
      -> normalizeVector(values)                            -> SemanticUnit/embedding
```

Implementation: `configureImageHead()` at `video_model.cpp:732` (loads once from
the ctor, line 585); the application block is `video_model.cpp:618-662`; the
state is exposed in `status()` at `video_model.cpp:720`.

The insertion point is exactly the one `doc/v10.1/io_training.md:198-211`
specified ("after `runLocalOnnx()` -> `values`, before `normalizeVector(values)`"),
so the head maps the **raw** encoder output, which is the space the head was
trained on (`features_image.npz` stores `x` = raw ONNX output; baseline is
`l2_normalize(x)` and trained is `l2_normalize(x @ W.T + b)`,
`tools/io_train_head.py:173-196,284-304`).

### 1.1 Consumer chain (explicit, measurable)

The head output is not a dangling artifact: it is returned by `encode()` and
consumed by the existing IO path.

| # | Consumer | Where | What it does with the head output |
|---|---|---|---|
| C1 | `MixedModalConceptBridge::encode()` image/video branch | `external_mixed_modal_io.cpp:1793-1811` | `unit.semanticVector = imageModel.encode(...)` — the head-space concept; `metadata.conceptEncoder/multimodalBackend` record the encoder |
| C2 | ConceptMatrix prototype update | `external_mixed_modal_io.cpp:1891-1894` | `gConceptMatrix.addOrUpdate(unit,false)` — residual to nearest prototype adds/refines a prototype in head space |
| C3 | unit rows → inference pipeline | `main_hub_parts/116_section_tail.inc:647-679` (`semanticUnitToUnitQuery`) → `inference_unit_pipeline.hpp:115-136` | `unitQueryFromRows({semanticVector})`: the image unit row fed to `/phx/generate`; at 128-d it is subject to the existing width policy (`io.decomp.send128` + projector, `inference_unit_pipeline.hpp:418-433`) |
| C4 | `/vision/analyze` + world-model evidence | `frontend_server.cpp:7381-7427` | `embedding` (head-space 128-d) and the graphContext/evidence ingest |

So the measurable consumer is **C3/C4**: the same image unit row / embedding the
runtime already produces, now in the trained head's concept space. The read-out
is the cosine k-NN + ridge probe protocol of `io_training` §5.1.

**Why not class logits as extra unit rows?** The trainer discarded the linear
classifier after fitting ("the classifier used during training is a linear probe
on the *normalised* concept; it is **discarded** after training, only `W,b` are
checkpointed", `doc/v10.1/io_training.md:108-113`). No logits artifact exists, so
appending class logits would mean inventing/retraining a classifier — not the
smallest honest consumer. The head projection itself is what the training round
actually produced and what the recorded +5.75 pp measures.

### 1.2 Artifact + contract

| Item | Value |
|---|---|
| Head (deployed, contract-packaged) | `runtime_store/models/io_train2/20261117_2330/image/head_a_linear128_deploy.contract.json` + `.f32` |
| Format | `phoenix.io_head.v1`, `type="linear"`, `inDim=128`, `outDim=128`, `normalize=true`, W row-major then b, `weightBytes=66048` |
| weight sha256 (contract-recorded, audit) | `3216baa2200cadfaef4087d62a68e842ddac4b358d9d9afde7f00934289afb2e` (verified against the file) |
| Reference eval in contract | `heldout_top1=0.377`, `heldout_top5=0.6265`, `heldout_probe_acc=0.505`, 3-seed top-1 mean 0.3742 ± 0.0025 |
| Head (the `io_training` +5.75 pp run) | `runtime_store/models/io_train/20261117_2220/image/head.npz`, sha256 `5ce66735c4b065eaa647abf4b25fafceff3eb80230857eeb4d37438af1e3415a` |
| Which artifact the code loads by default | the `head_a_linear128_deploy` contract (it is the one packaged with a loader contract and a C++-friendly `.f32`); the `io_train` head is supported by converting `head.npz` → `.f32` + contract (audit export in `build/tmp/iohead5/eval/iotrain_head.contract.json`, used for the +5.75 pp re-derivation below) |

No new model file is required in `runtime_store/`: the loader reads the existing
artifacts read-only.

## 2. The switch (default OFF)

New header `io_image_head.hpp` (header-only, no build-list change):

| key | env | default | meaning |
|---|---|---|---|
| `io.imageHead.enabled` | `AI_IMAGE_HEAD_ENABLED` | **false** | arm the head in `encode()` |
| `jepa.image.headCheckpoint` | `AI_IMAGE_HEAD_CHECKPOINT` | `runtime_store/models/io_train2/20261117_2330/image/head_a_linear128_deploy.contract.json` | contract path (relative or absolute) |
| `io.imageHead.require` | `AI_IMAGE_HEAD_REQUIRE` | false | true = fail CLOSED when the contract cannot load; false = fail OPEN (baseline concept + one `[io-image-head]` log line) |
| `io.imageHead.variants` | `AI_IMAGE_HEAD_VARIANTS` | `video-encoder` | exact encoder variant tokens the head applies to; `*` = any |

Behaviour:

* **flag off** → `configureImageHead()` returns before touching the filesystem;
  `encode()` runs the legacy path byte-for-byte (no counter, no JSON field
  delta beyond `imageHead.enabled=false` in `status()`).
* **flag on + valid contract** → the head loads once at model construction; each
  `encode()` applies `W@raw+b` and then the existing projection/normalisation;
  `status()["imageHead"]` carries `applied`, `skipped`, `lastOutputNorm`,
  `lastOutputHash` (FNV-1a of the output), `lastCosineToBaseline`.
* **flag on + invalid contract** → fail open unless `require=true`; never a
  partial/garbage projection (wrong input width returns `{}`).
* **variant gate** → the head is deliberately NOT applied to
  `vision_resnet50_a1_in1k_adapter`: that encoder already has its own 2048→128
  adapter and the recorded protocol shows the 128→128 head *on top of it loses*
  (top-1 0.5082 vs 0.5637, `runtime_store/models/additive_jepa/
  vision_resnet50_a1_in1k_adapter/contract.json` → `adapter_ce_existing_head`).

`/vision/analyze` gained one response field (`frontend_server.cpp:7390-7396`):
`imageHead` = the model's `status()["imageHead"]`, so an isolated run can prove
the flag is active and that the head was applied to that request.

## 3. Build (sidecar only, unique output)

* Sources compiled by `tools/build_parallel.ps1 -Target next` (71 TUs, ccache
  68 hits / 3 misses, 162.8 s wall), sidecar deps from `build/conan_home`.
* **Output (unique name, never `phoenix_main.next.exe`)**:
  `build/tmp/iohead5/phoenix_iohead5.exe`
  size 47,974,679 B,
  **sha256 `32263AACF4E9F3E66F3B3A6690AA3B37BAE1E0E87541482375FD107EFF27459F`**.
* Link note (honest): the tree already contained another concurrent round's
  untracked `audio_env_decomposer.cpp` references from
  `external_mixed_modal_io.cpp` / `meme_producer.cpp`, but that TU is not yet in
  `build/compile_sources.txt`, so the sidecar link needed it added **for this
  sidecar link only** (`obj_next/audio_env_decomposer.cpp.o`, same flags). No
  shared build list, binary or live process was modified.
* Targeted unit test (header-only helpers): built as its own exe
  `build/tmp/iohead5/io_head_tests_v2.exe` from
  `tests/gtest/unit/io/test_image_head_wiring.cpp`; 9/9 pass. `compile_gtest.bat`
  globs `tests/gtest/**/*.cpp`, so the test joins the normal gtest runner once
  the tree links.

## 4. Verification A — read-out on the exact `io_training` eval set

Method: the raw 128-d feature caches of run `20261117_2220`
(`features_image.npz.train.npz` = 6000 rows, `.held.npz` = 2000 rows, 200
classes, file-disjoint) are streamed through `tools/io_image_head_eval.cpp`,
which includes `io_image_head.hpp` — i.e. **the head math is the shipped C++
code**, only the read-out stays the reference implementation
(`tools/io_train_head.py::evaluate`, cosine 1-NN/top-5 + ridge probe λ=1e-2).
Driver: `tools/io_image_head_metrics.py`. No rounding below.

| arm (held-out 2000, 200 classes) | 1-NN top-1 | 5-NN top-5 | ridge probe acc | ridge probe MSE |
|---|---|---|---|---|
| baseline `normalize(encoder(x))` | 0.321 | 0.563 | 0.4985 | 0.004647704306989908 |
| **deployed head** (head_a_linear128_deploy) | **0.377** | **0.6265** | 0.505 | 0.004669588059186935 |
| numpy reference on the same head | 0.377 | 0.6265 | 0.505 | 0.004669587593525648 |
| **delta (deployed head − baseline)** | **+0.055999999999999994** (+5.60 pp) | **+0.0635** | +0.0065 | +2.1883752197027206e-05 |
| **`io_training` head** (`head.npz`, the +5.75 pp run) | **0.3785** | **0.623** | 0.5035 | 0.0046707396395504475 |
| delta (`io_training` head − baseline) | **+0.057499999999999996** (+5.75 pp) | **+0.06000000000000005** | +0.005 | +2.3035332560539246e-05 |

Max |C++ head − numpy head| on the 6000×128 output matrix: `2.086162567138672e-07`
(deployed head), `2.5331974029541016e-07` (io_training head) — the wired code is
the same function to float32 noise. Artifacts:
`build/tmp/iohead5/eval/eval_report.json`,
`build/tmp/iohead5/eval_iotrain/eval_report.json`,
reference re-derivation `build/tmp/io_head_reference.json`.

**The +5.75 pp reproduces exactly on the eval set of `io_training`.** The
deployed (contract-packaged) head gives +5.60 pp; both exceed the recorded
3-seed mean (+5.3 pp over the 3 random split protocol of `io_train2`).

## 5. Verification B — isolated end-to-end A/B (`/vision/analyze`)

Harness: `build/tmp/io_head_iso5.ps1` — sidecar `--frontend-only=1`, isolated
cwd `build/tmp/iohead5/iso` with its own `runtime_store`, port **5102**
(5101-family), models read read-only; two arms over the SAME 60 held-out
Tiny-ImageNet images (10 classes × 6):
`AI_IMAGE_HEAD_ENABLED=0` vs `=1`, `JEPA_IMAGE_VARIANT=video-encoder`.
Summary: `build/tmp/io_head_iso5_summary.py` → `build/tmp/iohead5/iso/iso_evidence.json`.

| claim | measured |
|---|---|
| head active flag (on) | `imageHead.enabled=true`, `loaded=true`, `variantAllowed=true`, `inDim=128`, `outDim=128`, `weightBytes=66048`, `weightSha256=3216baa2…` |
| banner | `[io-image-head] loaded in=128 out=128 normalize=1 bytes=66048 sha256=3216baa2… variant=video-encoder checkpoint=…` (off arm: no banner) |
| outputs present | all 60 responses `embeddingDim=128`; `lastOutputNorm=15.175628303697435`; `lastOutputHash` non-zero on every request; `applied` increments **1…60**, `skipped=0` |
| flag off is untouched | `imageHead.enabled=false`, `loaded=false`, `applied=0`, no file read, identical embeddings on repeat |
| output is the head output | `max |cos(normalize(head(raw)), normalize(raw)) − status.lastCosineToBaseline| = 3.061362130463152e-08` over 60 images (mean cosine on/off `0.2712585125810812`, min `-0.08228995262103787`, max `0.49084165259529067`) |
| end-to-end retrieval (closed-set LOO over the same 60 images, 6/class) | baseline 1-NN top-1 `0.45` (27/60), 5-NN top-5 `0.8333333333333334` (50/60) → head 1-NN top-1 `0.4666666666666667` (28/60), 5-NN top-5 `0.8666666666666667` (52/60) |
| determinism | repeated request on the warm instance returns the identical vector in both arms |
| latency (per HTTP request, includes the one-shot python ONNX runner) | off `834.715 ms` mean, on `978.505 ms` mean (head itself is 16 512 MACs) |

The 60-image closed-set is a smoke read-out (10-way chance = 0.1), not the
ranking claim; the full-set claim is §4.

### 5.1 Live-endpoint observation (read-only, one request; nothing restarted)

A single read-only `POST /vision/analyze` against the **live** frontend
(:5081) returns `model="ijepa_vith14_1k"`, `backend="fallback"`,
`embeddingDim=0`, and **no** `imageHead` field. I.e. the live `/vision/analyze`
path is currently on the legacy registry default (the frontend child does not
apply `config/phoenix.json` to `jepa.image.variant`, `frontend_server.cpp:4685`),
so it returns no embedding at all — pre-existing behaviour, unrelated to this
round, and the reason the isolated harness pinned
`JEPA_IMAGE_VARIANT=video-encoder` explicitly. The **gateway image bridge**
(C1/C3, the production image-concept path) resolves its variant through
`external_mixed_modal_io.cpp:905-915`, whose default is `video-encoder`, so that
path is where the head applies once armed. Consequence for window 5: an arm that
is observed through `/vision/analyze` must set `JEPA_IMAGE_VARIANT=video-encoder`
in the frontend child's environment (the gateway bridge needs nothing extra).

## 6. Proposal (default-off flag + exact window-5 config lines)

**Do not flip production in this round.** The proposal is: land the code with
the flag off, then run window 5 with the head armed as a research-profile
overlay.

### 6.1 Minimal production config lines (default-off, can be applied any time)

`config/phoenix.json` — inside the existing `"jepa": { "image": { … } }` object
(after `"backend": "auto",` at line 780):

```json
      "headCheckpoint": "runtime_store/models/io_train2/20261117_2330/image/head_a_linear128_deploy.contract.json",
```

and inside the existing top-level `"io"` object (after the `"decomp"` block,
line 1188):

```json
    "imageHead": {
      "_why": "v10.1 trained 128->128 image head applied to the RAW encoder output in VideoLocalOnnxModel::encode() (doc/v10.1/io_image_head_wiring.md). Default false: the live concept path stays byte-identical; arm per research profile.",
      "enabled": false,
      "require": false,
      "variants": "video-encoder"
    },
```

(Adding these two keys is only needed when the flag is first used; the code
resolves the same defaults in-code, so no runtime change happens by adding
them with `enabled=false`.)

### 6.2 Exact window-5 arm (the lines that turn it on)

Research profile overlay `config/research/window5_units.json` (its own
`io`/`jepa` blocks), i.e. the two blocks below merged over the profile:

```json
  "jepa": {
    "image": {
      "variant": "video-encoder",
      "conceptDim": 128,
      "backend": "auto",
      "headCheckpoint": "runtime_store/models/io_train2/20261117_2330/image/head_a_linear128_deploy.contract.json"
    }
  },
  "io": {
    "imageHead": {
      "enabled": true,
      "require": false,
      "variants": "video-encoder"
    }
  }
```

Environment-variable equivalent for a process-level arm (wins over config):

```powershell
$env:JEPA_IMAGE_VARIANT          = 'video-encoder'
$env:JEPA_IMAGE_CONCEPT_DIM      = '128'
$env:AI_IMAGE_HEAD_ENABLED       = '1'
$env:AI_IMAGE_HEAD_CHECKPOINT    = 'E:\079\v6.0Alixander\phoenix\runtime_store\models\io_train2\20261117_2330\image\head_a_linear128_deploy.contract.json'
$env:AI_IMAGE_HEAD_VARIANTS      = 'video-encoder'
$env:AI_IMAGE_HEAD_REQUIRE       = '0'
```

Rollback = set `io.imageHead.enabled=false` (or unset `AI_IMAGE_HEAD_ENABLED`)
and restart; no data migration involved for a read-only eval, but see L3/L5.

## 7. Honest limitations

1. **Decode path.** `VideoLocalOnnxModel::decode()` feeds the 128-d concept into
   the image decoder, which was trained on the **baseline** concept space. With
   the head armed, encode→decode round-trips decode a head-space vector and will
   drift/degrade. Keep the flag off for image *generation*; this round wires the
   encode/retrieval side only.
2. **ConceptMatrix space mixing.** `gConceptMatrix` persists prototypes. Arming
   the head against an existing store mixes baseline-space and head-space
   prototypes (`addOrUpdate` residual/cosine), so arms must use an isolated store
   (as this verification did) or `clear()` first. The flag is a *process-wide*
   concept-space switch, not a per-request one.
3. **Domain shift + preprocessing.** The measured +5.75 pp is on Tiny-ImageNet
   64→224 upsampled with PIL bilinear resize (`io_train_head.py:164-170`); the
   runtime legacy path uses `cv::resize(..., INTER_LINEAR)` (the adapter variant
   uses the Pillow-exact crop). The §5 60-image end-to-end delta (+2/60 top-1) is
   consistent with, but smaller than, the §4 cache read-out because of the
   closed-set protocol and the preprocessing difference — it is a smoke test,
   not a reproduction at scale.
4. **No downstream-behaviour claim.** Retrieval/probe deltas measure concept
   quality (io_training §8.2); they do not prove agent behaviour improves.
5. **1000–2000-image eval only.** One fixed held-out split (2000 images) for the
   main claim plus the contract's recorded 3-seed protocol; no new seeds were
   run in this round (the trainer's determinism makes them reproducible from
   `tools/io_scaleup.py`).
6. **The deployed ResNet50 adapter is not the head's space.** If the live
   process runs `JEPA_IMAGE_VARIANT=vision_resnet50_a1_in1k_adapter`, the
   variant gate keeps the head off there; the proposal's window-5 arm therefore
   pins `variant=video-encoder`. A head for the adapter space would be a
   separate training run (the existing 128→128 head *hurts* the adapter:
   contract `adapter_ce_existing_head` top-1 0.5082 vs 0.5637).
7. **Link hygiene.** The sidecar needed the concurrent round's
   `audio_env_decomposer.cpp` object ad-hoc (see §3); once that round adds the TU
   to the build lists, the normal sidecar flow links cleanly.

## 8. Files (this round)

New:
* `io_image_head.hpp` — contract loader, `apply()`, normalise/fingerprint,
  flag/variant gate, `RuntimeState`/`statusJson()` (header-only, default off).
* `tests/gtest/unit/io/test_image_head_wiring.cpp` — 9 targeted tests (contract
  load, recorded float32 reference, wrong width, gate defaults, variant list,
  helpers, truncated/alien/mis-shaped contract rejection, status JSON).
* `tools/io_image_head_eval.cpp` — sidecar "apply the wired head to a raw f32
  matrix" tool used by the metrics driver.
* `tools/io_image_head_metrics.py` — exports the `io_training` feature caches,
  calls the C++ head, computes the reference read-out, writes
  `eval_report.json`.
* `doc/v10.1/io_image_head_wiring.md` — this document.
* `build/tmp/io_head_iso5.ps1`, `build/tmp/io_head_iso5_summary.py`,
  `build/tmp/io_head_ref.py` — isolated A/B harness + evidence summary +
  read-only reference re-derivation (scratch, not product code).

Modified (2 product files, 2 seams):
* `video_model.cpp` — `#include "io_image_head.hpp"`; `configureImageHead()` in
  `VideoLocalOnnxModel`; head application in `encode()` after the ONNX dim check
  and before `projectToDimension`/`normalizeVector`; `imageHead` in `status()`.
* `frontend_server.cpp` — `/vision/analyze` response gains `imageHead`
  (the model status object) at line 7395.

Not touched: `config/phoenix.json`, `phoenix_main.exe`, `compile.bat`,
`compile_gtest.bat`, `build/compile_sources.txt`, the live gateway/frontend/
llama-servers, `runtime_store/models/**` (read-only), git.

## 9. Reproduce

```powershell
cd E:\079\v6.0Alixander\phoenix

# 1) targeted gtest (standalone exe, unique name)
& C:\msys64\mingw64\bin\g++.exe -std=c++20 -O1 -I. `
  -Ibuild/conan_home/p/nlohm1bed1ddc0a2fa/p/include `
  -Ibuild/conan_home/p/b/gtest85ec487a18d6b/p/include `
  tests\gtest\unit\io\test_image_head_wiring.cpp `
  -o build\tmp\iohead5\io_head_tests_v2.exe `
  -Lbuild/conan_home/p/b/gtest85ec487a18d6b/p/lib -lgtest -lgtest_main
.\build\tmp\iohead5\io_head_tests_v2.exe

# 2) wired-head read-out on the io_training eval set (deployed head + the +5.75pp head)
.\Python314\python.exe tools\io_image_head_metrics.py
.\Python314\python.exe tools\io_image_head_metrics.py `
  --contract build\tmp\iohead5\eval\iotrain_head.contract.json `
  --work-dir build\tmp\iohead5\eval_iotrain

# 3) sidecar build (unique exe) - only if it does not exist yet
pwsh -NoProfile -File tools\build_parallel.ps1 -Target next -Mode parallel -Jobs 10 `
  -OutDir build\tmp\iohead5 -OutExe build\tmp\iohead5\phoenix_iohead5.exe -UseCcache

# 4) isolated end-to-end A/B on :5102 (own cwd/store; live untouched)
.\Python314\python.exe -c "..."   # writes build\tmp\iohead5\iso\probe_plan.json (60 held-out imgs)
pwsh -NoProfile -File build\tmp\io_head_iso5.ps1 -Exe build\tmp\iohead5\phoenix_iohead5.exe
.\Python314\python.exe build\tmp\io_head_iso5_summary.py
```
