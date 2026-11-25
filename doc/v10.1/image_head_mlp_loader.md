# v10.1 image-head MLP loader — the +10.02 pp head is now loadable (landed default OFF)

Status: **implemented, built as an isolated sidecar, and verified in isolation;
PRODUCTION NOT FLIPPED.** `io.imageHead.enabled` defaults to `false`, the live
gateway (:5096), the live frontend (:5081) and the llama-servers were never
stopped/restarted/reconfigured, `compile.bat` / `compile_gtest.bat` were not
run, `config/phoenix.json` was not edited, the deployed checkpoint
`runtime_store/models/io_train2/20261117_2330/image/head_a_linear128_deploy.*`
was not touched, and nothing was committed.

Round date: 2026-11-26 (+08:00). Builds on
`doc/v10.1/image_head_training_v2.md` (the +10.02 pp MLP-1024 b512 result and
the "~30-line MLP branch" note), `doc/v10.1/io_image_head_wiring.md` (the
`io.imageHead` seam), `tools/io_image_head_metrics.py`,
`tools/io_image_head_eval.cpp`, `tests/gtest/unit/io/test_image_head_wiring.cpp`.

---

## 0. TL;DR

| question | answer |
|---|---|
| Is the +10.02 pp head loadable now? | **Yes.** `io_image_head.hpp` parses `type="mlp"`, validates `hidden` / `dropout` / `activation` / `layers`, reads `W1,b1,W2,b2` from the shipped `head_mlp1024_ce_d0.2_b512.npz` in-process, and applies `normalize(W2·relu(W1x+b1)+b2)`. |
| Does the shipped checkpoint reproduce its report? | **Yes.** Reload LOO 1-NN on the 2,000 held rows = **0.3495** (checkpoint seed 20261117), baseline **0.2520**, **+9.75 pp**. The 3-seed family value in the contract/report is **0.3522 ± 0.0083**, **+10.02 pp**. |
| Is the linear path unchanged? | **Yes.** Deployed linear head still LOO **0.2860** vs 0.2520 = **+3.40 pp**; C++/numpy parity 2.1e-7 (byte-identical arithmetic retained). |
| Does the sidecar exercise the MLP? | **Yes.** `/vision/analyze` and `/vision/search` return `embeddingDim=128`, `imageHeadActive=true`, `imageHead.type="mlp"`, `hidden=1024`, `weightSha256=cb1117…`, `applied` increments. |
| End-to-end 2k retrieval? | **Yes.** Isolated `/vision/search` over the 2,000 held images: head **0.3445** vs baseline **0.2510** top-1 (LOO), **+9.35 pp [7.15, 11.55]**, McNemar p=1.1e-16; top-5 0.5385 vs 0.4630 (+7.55 pp). The cache gate is 0.3495/0.2520 (§4); the 0.5 pp gap is the PIL-vs-`cv::resize` preprocessing difference. |
| What if the MLP file is inconsistent? | **Fail closed to the linear checkpoint.** A broken MLP contract (and separately a truncated `.npz`) loaded `head_a_linear128_deploy` (`type="linear"`, `fallbackUsed=true`) and still returned a 128-d concept; the original error is kept in `imageHead.fallbackError`. |
| Is there a no-code-change fallback? | **Yes.** `head_cosface_linear128_aug.f32` (sha `d12a7cd4…`) on the same 2k protocol gives LOO **0.3155** = **+6.35 pp** with the *pre-change* loader (git blob `accc023c…`) as well as with the new one. |
| Is production enabled? | **No.** Default-off flag; the activation recipe is in §3 and was only used on ports 5103-5106 in isolated cwds. |

---

## 1. What changed (diff)

Three product files changed; the test file is under the gitignored `tests/`
tree. No build-list change (the header is header-only).

| file | change |
|---|---|
| `io_image_head.hpp` | MLP contract branch, in-process `.npz`/`.npy` reader, `apply()` MLP path, fallback-aware config/status. Linear path/arithmetic untouched. |
| `video_model.cpp` | `configureImageHead()` honours the MLP, loads the configured checkpoint first and falls back to the linear checkpoint on failure; status/banner carry `type/hidden/loadedCheckpoint/fallbackUsed`. |
| `tools/io_image_head_metrics.py` | MLP numpy reference from the `.npz` + closed-set LOO fields (the gate metric) alongside the existing train-gallery read-out. Verification tool only. |
| `tests/gtest/unit/io/test_image_head_wiring.cpp` | +5 MLP tests (load, numpy golden, reload determinism, inconsistent dims/layers, truncated npz). 14/14 pass. |

Diffstat (`git diff --numstat`, test tree is gitignored):

```
io_image_head.hpp               353 +   11 -    (MLP branch + .npz reader + config/status)
video_model.cpp                  49 +    4 -    (fallback-aware configureImageHead + status)
tools/io_image_head_metrics.py   62 +    7 -    (MLP numpy ref + LOO gate read-out)
```

The full unified diff is kept as scratch at `build/tmp/iohead6/product.diff`.

### 1.1 `io_image_head.hpp` — the branch

The compute branch is ~30 lines and uses the same double-accumulate style as
the linear path:

```cpp
if (h.type == "mlp") {
  if (h.hidden == 0 || h.w1.size() != h.hidden * h.inDim ||
      h.b1.size() != h.hidden || h.w2.size() != h.outDim * h.hidden ||
      h.b2.size() != h.outDim)
    return y;
  std::vector<float> hiddenUnit(h.hidden);
  for (std::size_t j = 0; j < h.hidden; ++j) {
    const float *row = h.w1.data() + j * h.inDim;
    double acc = static_cast<double>(h.b1[j]);
    for (std::size_t i = 0; i < h.inDim; ++i)
      acc += static_cast<double>(row[i]) * static_cast<double>(x[i]);
    hiddenUnit[j] = acc > 0.0 ? static_cast<float>(acc) : 0.0f;
  }
  y.resize(h.outDim);
  for (std::size_t o = 0; o < h.outDim; ++o) {
    const float *row = h.w2.data() + o * h.hidden;
    double acc = static_cast<double>(h.b2[o]);
    for (std::size_t j = 0; j < h.hidden; ++j)
      acc += static_cast<double>(row[j]) * static_cast<double>(hiddenUnit[j]);
    y[o] = static_cast<float>(acc);
  }
  return y;
}
/* linear: the pre-v10.1 loop is unchanged below this branch */
```

Contract handling for `type="mlp"` (all fields the checkpoint already carries):

* `hidden` must be an integer in `(0, 65536]`;
* `activation` must be `relu` (case-insensitive);
* `dropout` is validated as a finite number in `[0,1)` and is **not applied**
  at inference (torch eval-mode semantics; the report's model uses it only in
  training);
* `layers`, when present, must be exactly `[linear W1 shape hidden×inDim,
  relu, linear W2 shape outDim×hidden]`;
* optional `tensors` `W1/b1/W2/b2` shapes are enforced when present;
* `inDim/outDim` and `weightBytes` are checked against the actual file.

### 1.2 Why an in-process `.npz` reader instead of a new `.f32`

The task names the checkpoint `head_mlp1024_ce_d0.2_b512.npz` (sha
`cb111792…`), and `tools/iohead_v2_20261126/finalize.py::save_mlp` writes only
that `.npz`. Exporting a new raw `.f32` would create an artifact with a
*different* sha and leave the named checkpoint unloadable, so the loader reads
the `.npz` directly.

A numpy `.npz` is a ZIP of `.npy` entries written STORED (no compression).
`detail::parseNpyFloat32()` + `detail::findNpzEntry()` implement exactly that
subset (~120 lines, isolated in `detail::`): little-endian `<f4`, C order,
stored local-header entries. Anything else (compressed entry, Fortran order,
wrong dtype, truncated payload, non-finite value) returns a clear error; the
head is never partially loaded. The four MLP checkpoints in
`runtime_store/models/io_head/20261126_v2/` share this layout.

`weightSha256` keeps the pre-existing contract convention: recorded and
surfaced in `status()` for audit; the loader enforces dims/shapes/byte count
and finite values (documented in the header; unchanged from v10.1). The sha is
independently verified here against the on-disk files (§5.1).

### 1.3 `video_model.cpp` — config + fail-closed fallback

```cpp
c.checkpoint = resolveConfig<std::string>(
    "io.imageHead.checkpoint", std::string(), "AI_IMAGE_HEAD_CHECKPOINT");
if (c.checkpoint.empty())  // backwards compatible key
  c.checkpoint = resolveConfig<std::string>(
      "jepa.image.headCheckpoint", kDefaultCheckpoint, "AI_IMAGE_HEAD_CHECKPOINT");
c.fallbackCheckpoint = resolveConfig<std::string>(
    "io.imageHead.fallbackCheckpoint", kDefaultCheckpoint,
    "AI_IMAGE_HEAD_FALLBACK_CHECKPOINT");
```

`configureImageHead()` loads `checkpoint`; on failure it tries
`fallbackCheckpoint` (default: the deployed linear contract) before giving up.
If the fallback loads, the model runs the linear head and reports
`fallbackUsed=true`, `fallbackError=<why the MLP was rejected>`. If neither
loads, behaviour is the pre-existing one: fail open to the baseline concept
unless `io.imageHead.require=true` (then `encode()` fails closed). The flag-off
path still returns before any filesystem access.

### 1.4 Status keys added (backwards compatible)

`status()["imageHead"]` / `/vision/analyze` now also carry `type`, `hidden`,
`dropout`, `loadedCheckpoint`, `fallbackCheckpoint`, `fallbackUsed` and
`fallbackError`; existing keys (`enabled`, `loaded`, `variantAllowed`,
`inDim`, `outDim`, `normalize`, `weightBytes`, `weightSha256`, `applied`,
`skipped`, last output stats) are unchanged.

---

## 2. Checkpoints and contracts (read-only)

All under `runtime_store/models/io_head/20261126_v2/`.

| arm | file | sha256 | bytes |
|---|---|---|---|
| **MLP-1024 b512** (this round) | `head_mlp1024_ce_d0.2_b512.npz` + `.contract.json` | **`cb111792f2a423f8476d5a4f97e5cbec8c117b5195867984ff55861722c1094a`** | 1,055,162 |
| drop-in CosFace linear | `head_cosface_linear128_aug.f32` + `.contract.json` | **`d12a7cd468a7a8e8f57395fbd6039dd8c0a459f8f7ed8d391fc4bd8bae4564d2`** | 66,048 |
| deployed linear (fallback) | `io_train2/20261117_2330/image/head_a_linear128_deploy.f32` | `3216baa2200cadfaef4087d62a68e842ddac4b358d9d9afde7f00934289afb2e` | 66,048 |

The MLP contract (`phoenix.io_head.v1`) already carried everything the loader
needs: `type="mlp"`, `inDim=128`, `outDim=128`, `hidden=1024`, `dropout=0.2`,
`activation="relu"`, `layers=[linear W1 [1024,128], relu, linear W2 [128,1024]]`,
`normalize=true`, `weightSha256=cb1117…`. No contract edit was required and no
checkpoint was rewritten.

---

## 3. Activation / rollback (not applied to production)

Nothing below was executed against the live processes. The verified isolated
sidecar ran with the same settings on ports 5103-5106.

### 3.1 Build

The only build used was the sidecar driver (never `compile.bat`):

```powershell
cd E:\079\v6.0Alixander\phoenix
pwsh -NoProfile -File tools\build_parallel.ps1 -Target next -Mode parallel -Jobs 12 `
  -OutDir build\tmp\iohead6 -OutExe build\tmp\iohead6\phoenix_iohead6.exe -UseCcache
```

Result: 72 TUs, 71 ccache hits / 1 miss, wall **25.6 s**, link 5.0 s,
exit 0; `phoenix_iohead6.exe` 48,308,625 B,
sha256 `850D2BBF8DE434683730B01BDE4ED6753362FB1B183271CE0129A2293CCF8626`.
A rebuild from the final tree with the same flags was **72/72 ccache hits**,
i.e. the tested binary's object code is exactly what the final sources compile
to. This binary is a sidecar: `phoenix_main.exe`, its pid file and the live
gateway/frontend were untouched.

### 3.2 Config lines (default OFF)

To **activate** the head, the same block with `enabled=true` is the complete
change (this exact block was the isolated arm's config equivalent; it was
**not** applied to `config/phoenix.json` here):

```json
"imageHead": {
  "enabled": true,
  "checkpoint": "runtime_store/models/io_head/20261126_v2/head_mlp1024_ce_d0.2_b512.contract.json",
  "fallbackCheckpoint": "runtime_store/models/io_train2/20261117_2330/image/head_a_linear128_deploy.contract.json",
  "require": false,
  "variants": "video-encoder"
}
```

The shipped/default config stays:

```json
"imageHead": {
  "_why": "v10.1 trained image head applied to the RAW encoder output in VideoLocalOnnxModel::encode(). Default OFF; the linear path is byte-identical until enabled (doc/v10.1/image_head_mlp_loader.md).",
  "enabled": false,
  "checkpoint": "runtime_store/models/io_train2/20261117_2330/image/head_a_linear128_deploy.contract.json",
  "fallbackCheckpoint": "runtime_store/models/io_train2/20261117_2330/image/head_a_linear128_deploy.contract.json",
  "require": false,
  "variants": "video-encoder"
}
```

`io.imageHead.checkpoint` is the canonical key; the pre-existing
`jepa.image.headCheckpoint` key is still honoured when the new key is absent.

Env equivalent (isolated process arm; wins over config):

```powershell
$env:JEPA_IMAGE_VARIANT              = 'video-encoder'
$env:JEPA_IMAGE_CONCEPT_DIM          = '128'
$env:AI_IMAGE_HEAD_ENABLED           = '1'
$env:AI_IMAGE_HEAD_CHECKPOINT        = 'E:\079\v6.0Alixander\phoenix\runtime_store\models\io_head\20261126_v2\head_mlp1024_ce_d0.2_b512.contract.json'
$env:AI_IMAGE_HEAD_FALLBACK_CHECKPOINT = 'E:\079\v6.0Alixander\phoenix\runtime_store\models\io_train2\20261117_2330\image\head_a_linear128_deploy.contract.json'
$env:AI_IMAGE_HEAD_VARIANTS          = 'video-encoder'
$env:AI_IMAGE_HEAD_REQUIRE           = '0'
```

Startup banner on the arm that loaded the MLP:

```
[io-image-head] loaded type=mlp in=128 out=128 hidden=1024 normalize=1 bytes=1055162 sha256=cb111792f2a423f8476d5a4f97e5cbec8c117b5195867984ff55861722c1094a variant=video-encoder checkpoint=…head_mlp1024_ce_d0.2_b512.contract.json
```

### 3.3 Rollback

* Set `io.imageHead.enabled=false` (or unset `AI_IMAGE_HEAD_ENABLED`) and
  restart the process: the legacy `normalize(raw)` concept path is restored and
  no head file is read.
* Atomic fallback without a flag change: point `checkpoint` back at
  `head_a_linear128_deploy.contract.json` (or leave the MLP in place and break
  its contract — the loader falls back to the linear checkpoint by itself).
* Data: only the concept space changes. An armed process should use an
  isolated `runtime_store` or a cleared `ConceptMatrix` (pre-existing
  `io_image_head_wiring.md` §7 limitation 2); this round used isolated stores.

---

## 4. Golden loader evidence — 2,000-row held split, gate protocol

Protocol is the pre-registered `io_train/20261117_2220` split: 6,000 train
rows (5,400 train + 600 internal val) and 2,000 held rows, 200 classes,
file-disjoint. The gate metric is closed-set **LOO 1-NN** over the 2,000 held
rows (gallery = queries, self masked). `tools/io_image_head_eval.cpp` applies
the **actual header code** to the frozen raw features; the read-out is
`tools/io_image_head_metrics.py` (LOO added this round).

| arm | LOO top-1 | LOO top-5 | Δ top-1 | C++/numpy parity |
|---|---:|---:|---:|---:|
| baseline `normalize(encoder(x))` | 0.2520 | 0.4720 | — | — |
| deployed linear `head_a_linear128_deploy` | **0.2860** | 0.5415 | **+3.40 pp** | 2.1e-7 |
| **MLP-1024 b512 checkpoint** | **0.3495** | 0.5265 | **+9.75 pp** | 5.7e-7 |
| MLP-1024 b512 3-seed family (contract `referenceEval`) | **0.3522 ± 0.0083** | 0.5283 | **+10.02 pp** | — |
| drop-in `head_cosface_linear128_aug.f32` | **0.3155** | 0.5695 | **+6.35 pp** | 4.2e-7 |

* The shipped MLP checkpoint is seed 20261117, whose recorded LOO is 0.3495
  (contract `referenceEval.checkpoint_seed_loo_top1`); 0.3522 ± 0.0083 is the
  3-seed family mean ± sd. The reload reproduces the checkpoint exactly and
  sits inside the family band.
* C++ vs numpy max |Δ| on the normalised output: MLP 5.7e-7, linear 2.1e-7 —
  the wired code is the same function to float32 noise.
* The linear row is the pre-existing deployed checkpoint through the new
  loader: **the +3.40 pp is unchanged** (0.2860 vs 0.2520), i.e. the MLP branch
  did not perturb the linear path. Byte-level proof: the pre-change loader
  (`accc023c…`) and the new loader produce **1,024,000 identical bytes** for all
  2,000 held rows on the deployed linear contract (`held_head.f32` vs
  `held_head_oldloader.f32`).
* The same MLP reader also loads the other `20261126_v2` MLP contracts
  (`head_mlp1024_ce_d0.2` sha `dbed0eb9…`, `…_aug` sha `bb8fa63e…`,
  `adapter_space_head_mlp1024_ce_d0.2` sha `8a285238…`) with their own dims —
  the branch is not hard-coded to the b512 file.
* The 0.3155 CosFace value is this checkpoint's LOO (the report's 3-seed
  family is 0.3153 ± 0.0003, +6.33 pp); it is within the family band.

Artifacts: `build/tmp/iohead6/eval_mlp/eval_report.json`,
`build/tmp/iohead6/eval_linear_deploy/eval_report.json`,
`build/tmp/iohead6/eval_cosface_aug/eval_report.json`.

### 4.1 Unit tests (14/14)

Standalone gtest exe built from the header + test file (no `compile_gtest.bat`):

```powershell
& C:\msys64\mingw64\bin\g++.exe -std=c++20 -O1 -I. `
  -Ibuild/conan_home/p/nlohm1bed1ddc0a2fa/p/include `
  -Ibuild/conan_home/p/b/gtest85ec487a18d6b/p/include `
  tests\gtest\unit\io\test_image_head_wiring.cpp `
  -o build\tmp\iohead6\io_head_tests_v3.exe `
  -Lbuild/conan_home/p/b/gtest85ec487a18d6b/p/lib -lgtest -lgtest_main
.\build\tmp\iohead6\io_head_tests_v3.exe   # 14 tests / 7 suites, all PASS
```

New tests: `ImageHeadMlpContract.LoadsShippedCheckpointFromDisk`,
`ImageHeadMlpApply.MatchesNumpyReference`, `ImageHeadMlpApply.ReloadIsDeterministic`,
`ImageHeadMlpContract.RejectsInconsistentDimsAndLayers`,
`ImageHeadMlpContract.RejectsTruncatedNpzWithoutLoadingPartially`. The nine
pre-existing linear/gate/status tests still pass. Log:
`build/tmp/iohead6/gtest_image_head_v3.log`.

The pre-change loader (git blob `accc023c2751f1dce3c8a1ba30ba1101ae215fe6`,
rebuilt as `build/tmp/iohead6/io_image_head_eval_old.exe`) rejects the MLP with
`unsupported head type: mlp` — the code change is the enabler, not a contract
trick.

---

## 5. Sidecar evidence — `/vision/analyze` + `/vision/search`

Sidecar: `build/tmp/iohead6/phoenix_iohead6.exe --frontend-only=1`, its own cwd
(`build/tmp/iohead6/iso_{off,on,fallback}`) with its own writable
`runtime_store` and read-only junctions to `runtime_store/models`,
`079project_frontend`, `tools`, `Python314`; ports **5103/5104/5105**. The live
gateway (:5096) and frontend (:5081) were not contacted.

### 5.1 MLP armed (`/vision/analyze`)

Single-image probes (same held image in both arms), plus the 2k run below.

| claim | measured |
|---|---|
| flag/banner | `[io-image-head] loaded type=mlp in=128 out=128 hidden=1024 normalize=1 bytes=1055162 sha256=cb1117…` (off arm: no banner) |
| head active | `enabled=true`, `loaded=true`, `type="mlp"`, `hidden=1024`, `dropout=0.2`, `variantAllowed=true`, `fallbackUsed=false` |
| dims / sha | `embeddingDim=128`, `weightBytes="1055162"`, `weightSha256=cb111792…1094a` |
| applied | `applied=1` after the first image, `skipped=0`; increments per request; `lastOutputHash` non-zero |
| off arm untouched | `enabled=false`, `loaded=false`, `applied=0`, no file read |
| fallback (broken MLP) | `loaded=true`, `type="linear"`, `fallbackUsed=true`, `fallbackError="mlp W1 shape does not match hidden x inDim"`, `weightBytes="66048"`, `weightSha256=3216baa2…`, `applied=1` |
| fallback (truncated `.npz`) | same linear fallback, `fallbackError="invalid .npz head file: entry W1.npy is truncated"` — a file-level inconsistency (not just a bad contract) also fails closed to the linear checkpoint |

The fallback probe also reproduces the wiring doc's recorded value:
`lastCosineToBaseline = 0.2829675312817599` (vs `0.2829675313` recorded for the
deployed linear head in `vision_variant_config_fix.md`), confirming the
fallback really is the deployed linear head, not the baseline.

### 5.2 `/vision/search` smoke (20 held images, 2 classes)

`POST /vision/search {galleryDir, imagePath, dump:true, topK:8}` returned
`ok=true`, `embeddingDim=128`, `imageHeadActive=true`, `index.count=20`,
`index.skipped=0`, `buildMs=16369`, `queryMs=843`. The query is itself in the
gallery, so the endpoint's top-1 is the query at score 1.0 (expected); the
dumped 20 vectors give LOO top-1 = 1.0 with self masked (chance 0.1). This only
proves the endpoint carries the same head-space vectors; the real number is
§5.3.

### 5.3 2k end-to-end image retrieval (the gate-scale run)

Method: one isolated `/vision/search` request per arm over the **2,000 held
images** laid out class-per-directory (hardlinks of the exact held split),
`dump=true`. The sidecar encodes every gallery image through
`VideoLocalOnnxModel::encode()` (image bytes -> frozen encoder -> [head] ->
normalise) and returns all 2,000 vectors; LOO 1-NN/top-5 is computed from that
dump with the query self masked. This is the full image path, not the cached
feature matrix.

| arm | gallery | LOO top-1 | LOO top-5 | Δ top-1 |
|---|---:|---:|---:|---:|
| baseline (head OFF) | 2,000 / 0 skipped | **0.2510** | 0.4630 | — |
| **MLP ON** | 2,000 / 0 skipped | **0.3445** | **0.5385** | **+9.35 pp [7.15, 11.55]**, p=1.1e-16 |

Head state in the ON response: `embeddingDim=128`, `imageHeadActive=true`,
`type="mlp"`, `hidden=1024`, `weightSha256=cb1117…`, `applied=2042`,
`skipped=0`. OFF response: `imageHead.enabled=false`, `loaded=false`,
`applied=0`.

The end-to-end baseline (0.2510) matches the cache baseline (0.2520) to
0.1 pp, so the gallery/labels/read-out are aligned. The head loses 0.5 pp
end-to-end vs the cache gate (0.3445 vs 0.3495), the expected preprocessing
difference (cache: PIL bilinear 64->224; runtime: `cv::resize(INTER_LINEAR)`,
see `io_image_head_wiring.md` §7 limitation 3). The claim — **~0.35 vs ~0.25
top-1** — reproduces end-to-end (34.45% vs 25.10%); the strict 0.35 point is
the cache-gate number 0.3495. Paired bootstrap + exact McNemar:
351 gains / 164 losses, **+9.35 pp [7.15, 11.55]**, p=1.15e-16.

Artifacts: `build/tmp/iohead6/search_2k_on.json`,
`build/tmp/iohead6/search_2k_off.json`,
`build/tmp/iohead6/search_2k_on_loo.json`,
`build/tmp/iohead6/search_2k_off_loo.json`,
`build/tmp/iohead6/search_2k_stats.json`.

---

## 6. Determinism and reload parity

| check | result |
|---|---|
| same warm process, same image requested twice | **5/5 rows bitwise identical**, `maxAbsDiff=0` (`determinism_same_process.json`) |
| fresh process, same contract, same images | **5/5 rows bitwise identical**, `maxAbsDiff=0` (`determinism_after_reload.json`) |
| loader reload in one process (two `loadHead` calls) | `memcmp` equal on the fixed-input MLP output (`ImageHeadMlpApply.ReloadIsDeterministic`) |
| C++ vs numpy | 5.7e-7 MLP / 2.1e-7 linear |
| old vs new loader on the deployed linear head (2,000 rows) | **1,024,000 bytes identical** |

Evidence: `build/tmp/iohead6/determinism_same_process.json`,
`build/tmp/iohead6/determinism_after_reload.json`,
`build/tmp/iohead6/io_head_tests_v3.log`.

---

## 7. Fallback for ops if the MLP branch is rejected

No code change is needed for this arm; the shipped linear loader already
consumes it (verified with the pre-change header).

| arm | LOO top-1 | Δ | notes |
|---|---:|---:|---|
| `head_cosface_linear128_aug.f32` (sha `d12a7cd4…`) | **0.3155** | **+6.35 pp** | CosFace s=30 m=0.2 + flip/crop/colour augmentation; same 16.5 k params, `type="linear"`, 66,048 B |
| old loader (`accc023c…`) on the same file | **0.3155** | **+6.35 pp** | identical output; proves zero-code-change |
| new loader on the same file | **0.3155** | **+6.35 pp** | linear path untouched |
| deployed linear reference | 0.2860 | +3.40 pp | the current artifact |

The report's 3-seed family for this checkpoint is 0.3153 ± 0.0003 (+6.33 pp);
0.3155 is this file's LOO. This clears the +5 pp gate as a point estimate but
not the strict "CI lower >= +5" criterion — it is the operational fallback, not
the +10 pp solution.

---

## 8. Honest limitations

1. **One split, 3 training seeds.** The gate is the pre-registered 2,000-row
   held split; no new random split was drawn. This is deliberate (same gate),
   but per-class numbers have 10 images/class (sd ~14 pp).
2. **Tiny-ImageNet only.** 64->224 upsampled; absolute LOO values are
   dataset-specific, the deltas are the claim.
3. **Preprocessing gap.** The cached-feature numbers (0.3495/0.2520) and the
   runtime numbers (0.3445/0.2510) differ because the cache used PIL bilinear
   and the runtime legacy path uses `cv::resize(INTER_LINEAR)`. Both are
   reported; the sign and size of the delta are stable.
4. **Concept-space switch.** Arming the head is process-wide; an existing
   `ConceptMatrix` mixes baseline-space and head-space prototypes. Use an
   isolated store or clear it (§3.3).
5. **Decode side.** `VideoLocalOnnxModel::decode()` feeds the 128-d concept to
   the image decoder that was trained on the baseline space; keep the flag off
   for image *generation*. This round wires encode/retrieval only.
6. **`weightSha256` is audit-only** (pre-existing convention). The loader
   validates dims/shapes/byte count/finite values; the sha was verified
   externally here. A future hardening could optionally enforce it.
7. **No agent-behaviour claim.** The metric is concept retrieval (1-NN LOO),
   not downstream task quality.
8. **Sidecar link is a snapshot of the working tree.** Other rounds' uncommitted
   changes are present in this tree; the sidecar binary sha above pins exactly
   what was tested.

---

## 9. Reproduce

```powershell
cd E:\079\v6.0Alixander\phoenix

# 1) sidecar build (never compile.bat / compile_gtest.bat)
pwsh -NoProfile -File tools\build_parallel.ps1 -Target next -Mode parallel -Jobs 12 `
  -OutDir build\tmp\iohead6 -OutExe build\tmp\iohead6\phoenix_iohead6.exe -UseCcache

# 2) unit tests (standalone exe, 14/14)
& C:\msys64\mingw64\bin\g++.exe -std=c++20 -O1 -I. `
  -Ibuild/conan_home/p/nlohm1bed1ddc0a2fa/p/include `
  -Ibuild/conan_home/p/b/gtest85ec487a18d6b/p/include `
  tests\gtest\unit\io\test_image_head_wiring.cpp `
  -o build\tmp\iohead6\io_head_tests_v3.exe `
  -Lbuild/conan_home/p/b/gtest85ec487a18d6b/p/lib -lgtest -lgtest_main
.\build\tmp\iohead6\io_head_tests_v3.exe

# 3) golden loader metrics (MLP / deployed linear / CosFace)
.\Python314\python.exe tools\io_image_head_metrics.py `
  --contract runtime_store\models\io_head\20261126_v2\head_mlp1024_ce_d0.2_b512.contract.json `
  --eval-bin build\tmp\iohead6\io_image_head_eval.exe --work-dir build\tmp\iohead6\eval_mlp
.\Python314\python.exe tools\io_image_head_metrics.py `
  --contract runtime_store\models\io_train2\20261117_2330\image\head_a_linear128_deploy.contract.json `
  --eval-bin build\tmp\iohead6\io_image_head_eval.exe --work-dir build\tmp\iohead6\eval_linear_deploy
.\Python314\python.exe tools\io_image_head_metrics.py `
  --contract runtime_store\models\io_head\20261126_v2\head_cosface_linear128_aug.contract.json `
  --eval-bin build\tmp\iohead6\io_image_head_eval.exe --work-dir build\tmp\iohead6\eval_cosface_aug

# 4) isolated sidecars on 5103/5104/5105, then the 2k /vision/search run
.\Python314\python.exe build\tmp\iohead6\make_gallery.py
pwsh -NoProfile -File build\tmp\iohead6\iso_harness.ps1 -Action start -Arm off -Port 5103 -HeadEnabled 0
pwsh -NoProfile -File build\tmp\iohead6\iso_harness.ps1 -Action start -Arm on  -Port 5104 -HeadEnabled 1 `
  -Checkpoint (Resolve-Path runtime_store\models\io_head\20261126_v2\head_mlp1024_ce_d0.2_b512.contract.json) `
  -Fallback   (Resolve-Path runtime_store\models\io_train2\20261117_2330\image\head_a_linear128_deploy.contract.json)
.\Python314\python.exe build\tmp\iohead6\client.py search --port 5104 `
  --gallery (Resolve-Path build\tmp\iohead6\gallery_2k).Path `
  --query ((Get-Content build\tmp\iohead6\gallery_2k_manifest.json -Raw | ConvertFrom-Json).rows[0].source) `
  --out build\tmp\iohead6\search_2k_on.json
.\Python314\python.exe build\tmp\iohead6\client.py loo --search build\tmp\iohead6\search_2k_on.json `
  --manifest build\tmp\iohead6\gallery_2k_manifest.json --out build\tmp\iohead6\search_2k_on_loo.json
pwsh -NoProfile -File build\tmp\iohead6\iso_harness.ps1 -Action stop -Arm on
pwsh -NoProfile -File build\tmp\iohead6\iso_harness.ps1 -Action stop -Arm off
```

---

## 10. Files (this round)

New:
* `doc/v10.1/image_head_mlp_loader.md` — this document.
* `build/tmp/iohead6/` — isolated evidence (sidecar build summary/logs, gtest
  log, eval reports, sidecar logs/JSON, 2k gallery + manifest, harness/clients).
  Scratch, gitignored; not product code.

Modified (3 product files):
* `io_image_head.hpp` — MLP branch + minimal `.npz` reader + fallback-aware
  config/status (linear arithmetic unchanged).
* `video_model.cpp` — fallback-aware `configureImageHead()`, status/banner
  fields.
* `tools/io_image_head_metrics.py` — MLP reference + LOO gate read-out.

Modified (gitignored test tree):
* `tests/gtest/unit/io/test_image_head_wiring.cpp` — +5 MLP tests.

Not touched: `config/phoenix.json`, `phoenix_main.exe`, `compile.bat`,
`compile_gtest.bat`, `build/compile_sources.txt`, the deployed linear
checkpoint, the live gateway/frontend/llama-servers, git.
