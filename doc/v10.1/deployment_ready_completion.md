# Deployment readiness completion — unified contract, explicit fallback, real GPU path

Date: 2026-11-26. Scope: `E:\079\v6.0Alixander\phoenix`.
Status: **sidecar-only implementation + tests + docs; production `phoenix_main.exe`
untouched; no `compile.bat`, no service/port restart, no git commit.** All
changed product TUs were compiled with the production conan flags/defines in an
isolated sidecar (`build/tmp/dm_readiness_20261126/`).

This closes the gap recorded in `doc/v10.1/deployment_matrix_oracle_fix.md`:
433/649 honest-ready, 216 false-ready configs because 4 cells declared
`bpu`/`gpu` but actually executed the CPU ONNX runner and the fallback model
object forgot the request.

## 0. Result in one table

| oracle (649 configs) | 2026-11-25 before | **2026-11-26 after** |
|---|---|---|
| legacy `ready` (all 4 `ready` flags) | 649 / 649 | **649 / 649** |
| **honest-ready (default policy)** | **433 / 649** | **649 / 649** |
| false-ready (legacy ∧ ¬honest) | **216** | **0** |
| honest not-ready | 216 | **0** |
| strict-mode ready (`requireDeclaredBackend=true`) | not reported | **325 / 649** (not ready **324**) |
| silent fallbacks (selected≠requested with no flag/reason) | 432 model statuses | **0** |
| contract-policy violations in status | n/a | **0** |

The 324 strict-mode reds are the *remaining hardware gap*, not a status bug:
they are exactly the cells that declare `bpu`/`gpu` while this x86 host has no
BPU runtime and onnxruntime exposes no GPU provider. Under the default policy
they are honest-ready because the fallback is explicit; strict mode isolates
them for the day the accelerators are present.

## 1. The unified readiness contract

Every model status (`local_onnx`, video encoder/decoder, audio encoder/decoder)
now reports the same seven contract fields, flat **and** in a nested
`readiness` object:

| field | meaning |
|---|---|
| `requestedBackend` | backend declared by the effective deployment record (`model_deployment.localBackend`, or `remote`/`server-client`/`auto`) |
| `selectedBackend` | backend that actually executes: `cpu`, `gpu`, `bpu`, `remote`, `server-client`, `unavailable` |
| `executionMode` | `onnx-runner`, `hbdnn`, `fallback`, `http-json`, `client-side`, `unavailable` |
| `artifactReady` | the artifact required by `selected` exists |
| `runtimeReady` | the runtime required by `selected` is actually usable |
| `fallbackUsed` | `selected != requested` for a specific declaration (with a non-empty `reason`) |
| `reason` | why the cell is not ready and/or why it fell back |
| `ready` | the contract result (below) |

Definition (implemented once in `phoenix::io::evaluateReadiness`, used by every
model status and by both matrix oracles):

```
fallbackAllowed = !io.readiness.requireDeclaredBackend
satisfied       = (requested == selected) || (requested == "auto")
fallbackUsed    = !satisfied && requested is specific && selected != "unavailable"
ready           = artifactReady && runtimeReady && (satisfied || fallbackAllowed)
```

`"auto"` is a declaration, not a specific backend: any of `cpu`/`gpu`/`bpu`
satisfies it and is not a fallback. A mismatch that is not reported as a
fallback cannot be ready.

### Configuration / environment

| key | default | meaning |
|---|---|---|
| `io.readiness.requireDeclaredBackend` | `false` | `false`: fallback allowed **and reported** → honest-ready; `true`: strict, a fallback cell is NOT ready and `reason` starts with `fallback:` |
| `io.readiness.gpuEnabled` | `true` | enables the real GPU path when the provider/VRAM probe passes |
| `io.readiness.gpuVramHeadroomMiB` | `1024` | mandatory free-VRAM margin above the model need (TDR guard) |
| `io.readiness.gpuNeededMiB` | `0` | `0` = estimate from the ONNX artifact size + 256 MiB; non-zero overrides |

Env overrides: `IO_READINESS_REQUIRE_DECLARED_BACKEND`, `IO_READINESS_GPU_ENABLED`,
`IO_READINESS_GPU_VRAM_HEADROOM_MIB`, `IO_READINESS_GPU_NEEDED_MIB`.
The block is in `config/phoenix.json` under `io.readiness`.

Important: **the strict flag is a reporting policy, not a model-selection
switch.** Factories choose a model by capability (`artifactReady &&
runtimeReady`), not by `ready`; toggling strict mode cannot change which model
runs, only how the cell is scored. (The `imageEncoderWithFallback` helper was
changed the same way.)

### Example — config 0025 (aarch64, all-local) before/after

Before: `selectedBackend=cpu`, `executionMode=onnx-runner`, `ready=true` — the
`bpu` request was gone.

After (default policy):

```json
{
  "requestedBackend": "bpu",
  "selectedBackend": "cpu",
  "executionMode": "onnx-runner",
  "artifactReady": true,
  "runtimeReady": true,
  "fallbackUsed": true,
  "reason": "declared bpu unavailable: RDK X5 hbDNN runtime/compiled .bin not present on this host; selected cpu/onnx-runner",
  "ready": true
}
```

With `IO_READINESS_REQUIRE_DECLARED_BACKEND=1` the same cell returns
`"ready": false` and
`"reason": "fallback: declared bpu unavailable: ..."`.

## 2. Unified status shapes (all classes)

| model class | requested | selected | executionMode | artifactReady | runtimeReady |
|---|---|---|---|---|---|
| local ONNX (cpu/auto) | cpu/auto | cpu | onnx-runner | artifact file | onnxruntime runner |
| local ONNX (gpu requested, probe passes) | gpu | **gpu** | onnx-runner | artifact file | runner + provider |
| local ONNX (gpu requested, no provider/VRAM) | gpu | cpu | onnx-runner | artifact file | runner |
| local ONNX (bpu requested, no hbDNN) | bpu | cpu | onnx-runner | artifact file | runner |
| HBDNN BPU (X5) | bpu/auto | bpu | hbdnn | `.bin` | `rdk_x5_bpu::available()` |
| remote | remote | remote | http-json | endpoint URL | endpoint URL |
| server-client | server-client | server-client | client-side | false | false |
| deterministic fallback | declared | cpu | fallback | false | true |
| unavailable | declared | unavailable | unavailable | false | false |

The deterministic fallback is `runtimeReady=true` but `artifactReady=false`,
therefore **not ready** under the contract. This is intentional: a runtime with
no model artifact is a working bridge, not a ready model. No config in the 649
corpus takes this path (all four models load real artifacts), so the headline
count is unaffected.

## 3. Explicit fallback instead of a forgotten request

`createVideoModel` / `createAudioModel` now compute the declared backend from
the effective deployment record and pass it into the selected model object:

* BPU requested but unavailable → `VideoLocalOnnxModel(..., requested="bpu")` /
  `AudioLocalOnnxModel(..., requested="bpu")`; status reports
  `selected=cpu`, `fallbackUsed=true`, and the bpu reason.
* GPU requested → `...gpuRequested=true, requested="gpu"`; the model probes the
  GPU path; if it cannot run there it reports `selected=cpu` with the provider/
  VRAM reason.
* Auto → `requested="auto"`; the factory's cpu/gpu/bpu choice satisfies the
  declaration and is not labelled a fallback.
* Remote/server-client/unavailable objects carry their own requested value.

Evidence from the final full report (2,596 model statuses = 649 × 4):

| requested → selected | cells | fallbackUsed |
|---|---|---|
| auto → cpu | 1,300 | false |
| cpu → cpu | 432 | false |
| bpu → cpu | 432 | **true** |
| gpu → cpu | 432 | **true** |

Silent fallbacks: **0**. Contract-policy violations: **0**.
Fallback reason kinds: **2** —
`declared bpu unavailable: RDK X5 hbDNN runtime/compiled .bin not present on
this host; selected cpu/onnx-runner` (432), and
`declared gpu unavailable: gpu-provider-unavailable:
providers=AzureExecutionProvider,CPUExecutionProvider` (432).

## 4. Real GPU path (probe-gated, TDR-safe)

Implemented in `local_onnx.{hpp,cpp}`:

* `decideOnnxGpuForModel(modelPath)` probes onnxruntime's provider list **once
  per process** (CUDA > ROCm > DirectML > TensorRT; CPU-only means no GPU path).
* When a CUDA/TensorRT provider exists, free VRAM is read once from
  `nvidia-smi`; other providers report VRAM unknown and fall back honestly.
* The GPU path is allowed only if
  `io.readiness.gpuEnabled && provider present && freeVramMiB >= neededMiB + headroomMiB`
  (headroom default 1024 MiB; `neededMiB` = ONNX artifact size + 256 MiB unless
  overridden). No forced allocation/oversubscription is attempted.
* `tools/local_onnx_runner.py --gpu` now selects the provider actually exposed
  by onnxruntime and fails closed instead of hard-coding CUDA.

**Measured on this host (2026-11-26):**

| fact | value |
|---|---|
| onnxruntime | 1.31.1 |
| available providers | `AzureExecutionProvider, CPUExecutionProvider` → **no GPU provider** |
| GPU present | NVIDIA GeForce GTX 1660 SUPER, 6144 MiB total |
| free VRAM at probe time | **85 MiB** (desktop/WDDM consumers) |
| video encoder ONNX | 54,612,965 B → `neededMiB = 309` |
| decision | `gpu-provider-unavailable` → explicit cpu fallback |

Even if a CUDA provider were installed, 85 MiB free is far below
`309 + 1024 = 1333 MiB`, so the probe would still choose the cpu fallback
rather than risk a TDR.

**Isolated 10-image activation gate:** `IoReadinessContract.VisionGpuTenImageIsolationRun`
runs 10 real encodes on the selected GPU and bounds the wall time (< 30 s) when
a GPU is selected. On this host it **skipped** with the reason:

```
isolated GPU run not attempted: declared gpu unavailable:
gpu-provider-unavailable: providers=AzureExecutionProvider,CPUExecutionProvider
| provider= freeVramMiB=-1 neededMiB=309 headroomMiB=1024
```

The "provider present" selection branch is pinned without hardware by
`PHOENIX_ONNX_GPU_PROVIDER_OVERRIDE=CUDAExecutionProvider` +
`PHOENIX_ONNX_GPU_FREE_VRAM_MIB=8192` (golden test
`GpuProviderPresentAndVramSufficientSelectsGpu`: `requested=gpu`,
`selected=gpu`, `fallbackUsed=false`, `ready=true`), and the
no-oversubscription branch by a 64 MiB override
(`GpuProviderPresentButVramShortFallsBackNotOversubscribed`).

### Activation note (when a real GPU is available)

1. Install an onnxruntime build that exposes CUDA or DirectML for the runner's
   Python; confirm `python -c "import onnxruntime;print(onnxruntime.get_available_providers())"`.
2. Keep `io.readiness.gpuEnabled=true` (default) and
   `io.readiness.gpuVramHeadroomMiB >= 1024`; make sure the GPU is not already
   oversubscribed (the probe reads free VRAM at process start).
3. Run the gate in isolation and require **PASS** (not SKIP):
   `build\tmp\dm_readiness_20261126\dm_readiness_gtest.exe --gtest_filter=IoReadinessContract.VisionGpuTenImageIsolationRun`.
4. Only then is a `vision.localBackend=gpu` cell expected to report
   `selected=gpu`, `fallbackUsed=false`. The model construction itself never
   force-allocates when the probe says no.
5. For audited strictness set `IO_READINESS_REQUIRE_DECLARED_BACKEND=1`; the
   matrix then reports the 324 declared-backend reds instead of accepting
   fallbacks.

## 5. Matrix re-run (sidecar)

Corpus: `config/deployment_matrix/model_deployment_0001..0649.json` (649),
metadata sidecar index intact. Commands and logs are in §7.

### 5.1 Before / after

| metric | before (old sidecar) | after (new sidecar) |
|---|---|---|
| total configs | 649 | 649 |
| legacy ready | 649 | 649 |
| **honest ready** | **433** | **649** |
| **false-ready** | **216** | **0** |
| strict-mode ready | n/a | **325** |
| strict-mode not ready | n/a | **324** |

Per-model non-honest statuses before: 432 (video enc+dec × bpu/gpu). After: 0
silent; 864 explicit fallbacks (all 4 models × 108 bpu + all 4 × 108 gpu).

### 5.2 The remaining strict-mode set (324 configs)

| configs | why strict fails | arch/placement pattern |
|---|---|---|
| 108 | vision `bpu`/`gpu` fallback only | aarch64/hybrid, `vision=local`, `speech=remote` |
| 108 | vision + audio fallback | aarch64/hybrid, `vision=local`, `speech=local` |
| 108 | audio `bpu`/`gpu` fallback only | aarch64/hybrid, `vision=remote`, `speech=local` |

This is the complete declared-backend gap on an x86 host without BPU/GPU. It is
reported, not hidden; the default policy counts these cells ready because the
CPU ONNX runtime is real, verified, and named.

### 5.3 Stratified data path (final run, seed `0x9E3779B97F4A7C15`)

3 smoke configs + 12 sampled behavioural classes (15 distinct classes, 0
failures). Declared is derived from placement + arch; selected/fallback come
from the unified status:

| # | config | smoke | class (llm/vision/speech \| arch \| conn) | vision req→sel/fb | audio req→sel/fb | ok |
|---|---|---|---|---|---|---|
| 1 | `0001` | yes | local/local/local \| x86_64 \| http-json | cpu→cpu/false | cpu→cpu/false | ✓ |
| 2 | `0002` | yes | local/local/remote \| x86_64 \| http-json | cpu→cpu/false | auto→cpu/false | ✓ |
| 3 | `0003` | yes | local/remote/local \| x86_64 \| http-json | auto→cpu/false | cpu→cpu/false | ✓ |
| 4 | `0292` | no | local/remote/remote \| x86_64 \| http-json | auto→cpu/false | auto→cpu/false | ✓ |
| 5 | `0383` | no | remote/remote/local \| x86_64 \| websocket | auto→cpu/false | cpu→cpu/false | ✓ |
| 6 | `0199` | no | remote/remote/local \| hybrid \| http-json | auto→cpu/false | **gpu→cpu/true** | ✓ |
| 7 | `0614` | no | remote/local/remote \| aarch64 \| grpc | **bpu→cpu/true** | auto→cpu/false | ✓ |
| 8 | `0369` | no | local/local/local \| x86_64 \| grpc | cpu→cpu/false | cpu→cpu/false | ✓ |
| 9 | `0296` | no | remote/remote/remote \| x86_64 \| http-json | auto→cpu/false | auto→cpu/false | ✓ |
| 10 | `0386` | no | local/local/remote \| aarch64 \| http-json | **bpu→cpu/true** | auto→cpu/false | ✓ |
| 11 | `0179` | no | local/remote/local \| aarch64 \| grpc | auto→cpu/false | **bpu→cpu/true** | ✓ |
| 12 | `0485` | no | remote/local/local \| hybrid \| http-json | **gpu→cpu/true** | **gpu→cpu/true** | ✓ |
| 13 | `0462` | no | remote/local/remote \| aarch64 \| http-json | **bpu→cpu/true** | auto→cpu/false | ✓ |
| 14 | `0499` | no | local/remote/local \| hybrid \| websocket | auto→cpu/false | **gpu→cpu/true** | ✓ |
| 15 | `0649` | no | auto/auto/auto \| x86_64 \| http-json | auto→cpu/false | auto→cpu/false | ✓ |

Coverage: **15 classes**, **9 placement signatures**, all 3 archs, all 3
connections, 8 declared backend pairs. The fallback cells are the exact cells
the old oracle counted as false-ready; they now execute the real CPU ONNX
artifacts and carry `fallbackUsed=true` + reason.

### 5.4 Suite result

| suite | tests | result | duration |
|---|---|---|---|
| `DeploymentMatrix*` (full, final exe) | **1,956** | **1,956 passed, 0 failed** | **131.2 s** |
| first full run (same code) | 1,956 | 1,956 passed | 126.7 s |
| `DeploymentMatrixEndToEnd.AllConfigsProduceStatusReport` | 1 | pass | 4.1 s |
| `DeploymentMatrixLoadAll.*` | 3 | pass (`legacy=649 honest=649 false-ready=0`) | ~14 s |
| stratified image / audio / full | 3 | pass, 15 samples each, 0 failures | 32.4 / 25.3 / 50.3 s |
| `AudioOnnxProbe.*` (unchanged) | 4 | 4 passed | 4.5 s |
| `ModelDeployment*` (unchanged) | 20 | 20 passed | 1 ms |
| `IoReadinessContract.*` (new golden) | 8 | 7 passed, 1 skipped (GPU absent) | 1.5 s |
| **whole sidecar binary** | **1,988** | **1,987 passed, 1 skipped, 0 failed** | **124.8 s** |

The 1,956 matrix tests pass **under the new semantics**; the oracle was
strengthened, not weakened: it now additionally requires `requestedBackend` to
equal the effective deployment, an explicit `fallbackUsed`+`reason` on every
mismatch, and `ready` to equal the recomputed contract. The old 216 expected
failures became 0 honest-not-ready and 0 false-ready; no assertion was relaxed.

### 5.5 Performance

The fallback decision adds one cached provider probe per process and one stat
per model; audio readiness still costs its one cached 5 s-capped probe. Measured
full matrix: **131.2 s / 126.7 s** vs **126.2 s** baseline (within run-to-run
noise); status-only: 4.1–6.2 s vs 5.7 s. No inference-path change: the GPU path
is only taken when the probe approves it, and the CPU runner remains the
fallback.

## 6. Tests added/updated

New: `tests/gtest/unit/io/test_io_readiness_contract.cpp` — 8 golden cases:

1. requested `bpu` → `selected=cpu`, `fallbackUsed=true`, reason names bpu,
   default `ready=true`;
2. strict mode → `ready=false`, reason starts `fallback:`;
3. GPU provider absent → cpu fallback with `gpu-provider` reason;
4. GPU provider present + enough VRAM → `selected=gpu`, `fallbackUsed=false`;
5. provider present but VRAM short → cpu fallback, `insufficient` reason, no
   oversubscription;
6. shared formula matrix (bpu/cpu/auto/gpu, artifact/runtime/remote cases);
7. real-hardware 10-image isolation gate (skipped with reason here);
8. audio declared-gpu → cpu onnx-runner under the same contract.

Updated: `tests/gtest/unit/autonomy/test_deployment_matrix_endtoend.cpp`
(unified oracle, strict-mode accounting, contract fields, per-config checks) and
`tests/gtest/unit/autonomy/test_deployment_matrix_load_all.cpp` (same oracle,
all 649 honest-ready assertion). The old speech-only policy was removed: all
four cells use one contract.

## 7. Build and run (isolated sidecar only)

```
# build: 15 TUs, production conan flags, -O0 -g1 (compile 20.4 s, link 6.0 s)
pwsh -NoProfile -ExecutionPolicy Bypass -File build\tmp\dm_readiness_20261126\build_sidecar.ps1 -Jobs 8

# golden contract tests (7 pass, 1 skip because no GPU provider)
build\tmp\dm_readiness_20261126\dm_readiness_gtest.exe --gtest_filter=IoReadinessContract.*

# full matrix (1,956 tests, 131 s)
build\tmp\dm_readiness_20261126\dm_readiness_gtest.exe --gtest_filter=DeploymentMatrix*

# unchanged suites
build\tmp\dm_readiness_20261126\dm_readiness_gtest.exe --gtest_filter=AudioOnnxProbe.*
build\tmp\dm_readiness_20261126\dm_readiness_gtest.exe --gtest_filter=ModelDeployment*
```

Logs/analysis in `build/tmp/dm_readiness_20261126/`:
`build_sidecar.ps1`, `compile_*.log`, `link.log`, `run_golden.log`,
`run_matrix_final.log`, `run_all_final.log`, `run_audio_probe.log`,
`after_analysis_final.txt`, `analyze_readiness.py`.

Final reports (unique per process):
`build/deployment_matrix_runs/41624_206774297581200/`
(`deployment_matrix_status_report.json`, `..._status_summary.json`,
`deployment_matrix_endtoend_samples.json`, image/audio/full reports).
Pre-fix baseline status report: `build/deployment_matrix_runs/19620_206114867040900/`.

## 8. What was and was not verifiable on this host

Verified:

* all 649 configs load, round-trip, report the unified contract, and are
  honest-ready under the default policy (0 false-ready);
* 1,956 matrix tests + 20 model-deployment + 4 audio-probe + 7 contract golden
  tests pass;
* all 3 stratified data paths (image/audio/full) run 15 classes with 0 failures;
* strict-mode accounting (325 ready / 324 declared-backend reds);
* GPU probe: real provider list, free VRAM, decision, and 10-image skip reason;
* provider-present selection and VRAM-short refusal via the documented
  override (no hardware needed);
* changed product TUs compile with production flags/defines
  (`PHOENIX_EDGE_IMAGE_ENABLED`, `PHOENIX_EDGE_SPEECH_ENABLED`, conan includes,
  drogon/opencv/gtest link).

Not verifiable here (documented, compile-verified only):

* real BPU execution (`rdk_x5_bpu`) — no RDK X5/hbDNN runtime on this Windows
  host; those cells are explicit, tested CPU fallbacks;
* real GPU kernels — onnxruntime here is CPU-only and only 85 MiB VRAM is free;
  the 10-image gate skips with the reason above. The selection/refusal branches
  are pinned by tests, and the Python runner's provider selection is updated.
* production `compile.bat` was not run (forbidden); no production restart or
  service change was made; no git commit was created.

## 9. Files

Product:
* `local_onnx.{hpp,cpp}` — unified `ReadinessContract`/`evaluateReadiness`,
  contract JSON writer, once-per-process GPU provider + free-VRAM probe,
  `GpuDecision`.
* `video_model.cpp` — all class statuses use the contract; factory passes the
  declared backend into fallback/GPU models; real GPU selection when the probe
  approves; capability (not policy) checks for selection.
* `audio_model.cpp` — same contract; declared bpu/gpu fallback explicit; GPU
  path remains vision-only this round and says so.
* `tools/local_onnx_runner.py` — provider picked from
  `onnxruntime.get_available_providers()`; fails closed if none.
* `config/phoenix.json` — `io.readiness.*` defaults.

Tests:
* `tests/gtest/unit/io/test_io_readiness_contract.cpp` (new)
* `tests/gtest/unit/autonomy/test_deployment_matrix_endtoend.cpp`
* `tests/gtest/unit/autonomy/test_deployment_matrix_load_all.cpp`

Not touched: `phoenix_main.exe`, `phoenix_main.prev*.exe`, `gtest_runner.exe`,
service ports/processes, `compile.bat`, git history.
