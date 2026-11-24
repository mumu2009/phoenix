# Deployment-matrix P0 fix — honest oracle, axis metadata, stratified data path

Date: 2026-11-24. Scope: `E:\079\v6.0Alixander\phoenix`.
Status: **test-only + generator fix; production `phoenix_main.exe` untouched; no
`compile.bat`, no service restart/stop, no git commit.** Evidence binaries are
unique sidecars under `build/tmp/dm_audit_20261124/`.

This is the P0 follow-up to `doc/v10.1/deployment_ha_audit.md` (gaps G1, G3, G6).
The product's inference path was not changed. The only product-source edits are
read-only status observations (`selectedBackend`, `executionMode`,
`artifactReady`, `runtimeReady`, GPU-provider state) used by the matrix oracle.

## 1. What changed

| gap | change | file |
|---|---|---|
| G1 — vacuous oracle | `status()` now reports the actually selected backend (`cpu` / `gpu` / `bpu` / `remote` / `server-client` / `unavailable`), the execution mode (`onnx-runner` / `hbdnn` / `fallback` / `http-json` / `client-side`), `artifactReady`, `runtimeReady`, and (for gpu cells) `gpuRequested` + `gpuProviderAvailable`. The matrix asserts the selected backend against the effective deployment record and requires `ready` to imply a present artifact or a real fallback runtime. The old `backend != ""` acceptance is gone. | `video_model.cpp`, `audio_model.cpp`, `local_onnx.{hpp,cpp}` |
| bounded probes | two once-per-process, 5 s-capped python probes: `onnxRunnerRuntimeAvailable()` (exit-code semantics) and `onnxGpuProviderAvailable()` (CUDA/TensorRT/ROCM/Dml). They are observability only — they never choose a model or backend. | `local_onnx.{hpp,cpp}` |
| G6 — metadata destroyed | `_metadata` is written into every dumped config (current, gateway, arch, connection, llm/vision/speech placement) and mirrored to a sidecar index `config/deployment_matrix_metadata_index.json` (649 entries). Config filenames map back to axes; the report carries `metadata` + `behavioural_class` per row. | `tools/generate_model_deployment_matrix.py` |
| G3 — first 3 only | data-path tests now use a hash-seeded stratified sample: one config per behavioural class (`placement signature × arch × connection`), greedy coverage over axis values, deterministic seed `PHOENIX_MATRIX_SAMPLE_SEED` (default `0x9E3779B97F4A7C15`), capped at 12 classes + the historical `0001..0003` smoke trio. Bounded by a 240 s budget and a 300 s `DeadlineWatchdog`. | `tests/gtest/unit/autonomy/test_deployment_matrix_endtoend.cpp` |
| metadata test | every config must carry the 7 axis keys; the sidecar index must contain all 649 entries and match each file's `_metadata`; the corpus must span ≥ 12 behavioural classes. | `tests/gtest/unit/autonomy/test_deployment_matrix_load_all.cpp` |

## 2. Regenerated corpus + metadata mapping sample

`python tools/generate_model_deployment_matrix.py --dump-all`:

```
Wrote 649 configs to ...\config\deployment_matrix
Wrote axis index to ...\config\deployment_matrix_metadata_index.json
```

Verification (`build/tmp/dm_audit_20261124/verify_metadata.py`):

```
config_files=649 index_entries=649 schema=phoenix.deployment_matrix.axes.v1
missing_metadata=0 index_mismatch=0
distinct_behavioural_classes(placement3+arch+connection)=73
```

Sample mapping (file → axes):

| config | `_metadata` |
|---|---|
| `model_deployment_0001.json` | `{"arch":"x86_64","connection":"http-json","current":"host","gateway":"host","llm_placement":"local","speech_placement":"local","vision_placement":"local"}` |
| `model_deployment_0101.json` | `{"arch":"aarch64","connection":"http-json","current":"host","gateway":"edge","llm_placement":"remote","speech_placement":"local","vision_placement":"local"}` |
| `model_deployment_0325.json` | `{"arch":"aarch64","connection":"grpc","current":"edge","gateway":"edge","llm_placement":"remote","speech_placement":"local","vision_placement":"local"}` |
| `model_deployment_0649.json` | `{"arch":"x86_64","connection":"http-json","current":"host","gateway":"host","llm_placement":"auto","vision_placement":"auto","speech_placement":"auto","note":"default all-auto deployment"}` |

The default 0001 file's config body still contains only `llm`/`vision`/`speech`;
the product loader ignores the extra top-level `_metadata` key (proved by the
649/649 load tests).

## 3. Honest-oracle before/after

Effective deployments are force-local (the same CI fallback as before); remote
cells are therefore not scored as remote executions here (G2 remains open).

| oracle | before (2026-11-22 report, reconstructed) | after (2026-11-24 sidecar) |
|---|---|---|
| legacy `ready` (headline) | **541 / 649** | **541 / 649** (product readiness unchanged) |
| **honest** (selected backend + artifact/runtime) | **325 / 649** | **325 / 649** |
| legacy-ready but not honest (“false-ready configs”) | **216** | **216** |
| honest-fail configs (includes already-not-ready) | 324 | 324 |
| false-ready model cells (`ready=true`, wrong backend) | 648 | 648 |

The reconstructed before count uses the old report plus the axis index; the
after count is the new `selectedBackend`/`artifactReady`/`runtimeReady` payload.
Both agree exactly.

Oracle policy (important): a deterministic CPU fallback is treated as a real
CPU runtime (the product contract explicitly keeps the image/audio bridge
working without an accelerator) but is recorded with `artifactReady=false` and
`executionMode=fallback`. If the fallback were rejected outright, the strict
honest count would be **0/649**, because on this host the historical audio
probe gates the audio ONNX path off and every config would fail the audio
encoder/decoder check. The 325/649 number therefore means "selected backend
matches the CPU/auto/remote request and the runnable runtime is present"; it
does not claim that every CPU cell loaded an ONNX artifact.

### False-ready cells that now fail

| cell | configs | what `ready=true` actually selected |
|---|---|---|
| aarch64, vision-local, speech-remote | 54 | video `bpu` requested → **cpu ONNX fallback** |
| hybrid, vision-local, speech-local | 54 | video `gpu` → **cpu ONNX**; audio `gpu` → **cpu fallback** |
| hybrid, vision-local, speech-remote | 54 | video `gpu` → **cpu ONNX** |
| hybrid, vision-remote, speech-local | 54 | audio `gpu` → **cpu fallback** |
| **total legacy-ready false-ready** | **216** | |
| aarch64, vision-local + speech-local (already not ready) | 54 | video `bpu` → cpu ONNX (also false-ready, but the config was outside the 541) |

Per-model non-honest statuses (before = after):

| model | cells | reason |
|---|---|---|
| video encoder/decoder, `bpu` cell | 108 + 108 | selected `cpu` (`onnx-runner`), i.e. the aarch64 BPU video path fell back to ONNX on x86 |
| video encoder/decoder, `gpu` cell | 108 + 108 | selected `cpu`; onnxruntime exposes only CPU providers (`CUDAExecutionProvider` warning in the runner log) |
| audio encoder/decoder, `gpu` cell | 108 + 108 | selected `cpu` deterministic fallback |
| audio encoder/decoder, `bpu` cell | 108 + 108 | selected `cpu` ONNX but `ready=false` (historical audio probe semantics; the model is actually runnable and the data path proves it) |

`DeploymentMatrixConfigStatus.ProducesHonestModelStatus` now fails **324/649**
configs (649 − 325 honest): 216 false-ready + 108 already-not-ready. This is the
intended red signal until the product fixes the bpu/gpu selection and the audio
readiness probe. It is not a test bug: the failure text names
`expected=… selected=… execution=… ready=… reason=…` per model.

## 4. Stratified data-path sample

Seed `0x9E3779B97F4A7C15`; the sample is 3 historical smoke configs + 12
sampled behavioural classes (15 distinct classes in this run). All 15
round-trips pass. (Declared backend is derived from the local placement + arch;
actual is from `selectedBackend`.)

| # | config | smoke | declared v/s | selected v/a | class (placement llm/vision/speech \| arch \| conn) |
|---|---|---|---|---|---|---|
| 1 | `model_deployment_0001.json` | yes | cpu/cpu | cpu/cpu | local/local/local \| x86_64 \| http-json |
| 2 | `model_deployment_0002.json` | yes | cpu/auto | cpu/cpu | local/local/remote \| x86_64 \| http-json |
| 3 | `model_deployment_0003.json` | yes | auto/cpu | cpu/cpu | local/remote/local \| x86_64 \| http-json |
| 4 | `model_deployment_0292.json` | no | auto/auto | cpu/cpu | local/remote/remote \| x86_64 \| http-json |
| 5 | `model_deployment_0383.json` | no | auto/cpu | cpu/cpu | remote/remote/local \| x86_64 \| websocket |
| 6 | `model_deployment_0199.json` | no | auto/gpu | cpu/cpu | remote/remote/local \| hybrid \| http-json |
| 7 | `model_deployment_0614.json` | no | bpu/auto | cpu/cpu | remote/local/remote \| aarch64 \| grpc |
| 8 | `model_deployment_0369.json` | no | cpu/cpu | cpu/cpu | local/local/local \| x86_64 \| grpc |
| 9 | `model_deployment_0296.json` | no | auto/auto | cpu/cpu | remote/remote/remote \| x86_64 \| http-json |
| 10 | `model_deployment_0386.json` | no | bpu/auto | cpu/cpu | local/local/remote \| aarch64 \| http-json |
| 11 | `model_deployment_0485.json` | no | gpu/gpu | cpu/cpu | remote/local/local \| hybrid \| http-json |
| 12 | `model_deployment_0462.json` | no | bpu/auto | cpu/cpu | remote/local/remote \| aarch64 \| http-json |
| 13 | `model_deployment_0625.json` | no | gpu/gpu | cpu/cpu | local/local/local \| hybrid \| http-json |
| 14 | `model_deployment_0499.json` | no | auto/gpu | cpu/cpu | local/remote/local \| hybrid \| websocket |
| 15 | `model_deployment_0649.json` | no | auto/auto | cpu/cpu | auto/auto/auto \| x86_64 \| http-json |

Coverage: **15 classes**, **9 placement signatures**, **all 3 archs**
(x86_64/aarch64/hybrid), **all 3 connections** (http-json/grpc/websocket),
7 declared backend pairs (cpu/cpu, cpu/auto, auto/cpu, auto/auto, auto/gpu,
bpu/auto, gpu/gpu).

Honest caveat: no accelerator exists on this host, so every sampled cell's
actual execution is CPU. The sample still exercises distinct factory branches
(aarch64 BPU video fallback, hybrid GPU ONNX with CPU-provider fallback,
remote→force-local auto selection, deterministic audio fallback). The
`bpu/bpu` class (aarch64 local/local) is excluded from the *data-path* sample
because its audio model reports not-ready; its false-ready video cell is still
caught by the parameterized oracle.

Before this change the same three tests ran `maxRuns=3` over `0001..0003`
(one behavioural class, 1 distinct effective data path). After: 12 classes + 3
smoke per test, three modalities.

## 5. Build and run (sidecar only)

```
# build (unique exe, unique object dir, log redirect; no compile.bat)
pwsh -NoProfile -ExecutionPolicy Bypass -File build\tmp\dm_audit_20261124\build_sidecar.ps1 -Jobs 6

# sidecar: 13 TUs, production conan flags, -O0 -g1, link ~5.8 s
build\tmp\dm_audit_20261124\dm_audit_gtest.exe
```

Logs: `build/tmp/dm_audit_20261124/build_sidecar_final.log`, `compile_*.log`,
`link.log`, `run_matrix_all.log`, `run_status.log`, `run_loadall.log`,
`run_image.log`, `run_audio.log`, `run_full.log`, `run_gate_subset.log`.

Reports: `build/deployment_matrix_runs/37692_92566116114000/`
(`deployment_matrix_status_report.json`, `..._summary.json`,
`deployment_matrix_endtoend_samples.json`, per-suite reports).
Old baseline: `build/deployment_matrix_runs/37616_704964575187800/`.

## 6. Measured suite durations (sidecar, this host)

| suite | tests | duration |
|---|---|---|
| `AllConfigsProduceStatusReport` | 1 | 4.2 s (3.4 s warm in the first full run) |
| `AllGeneratedConfigsAreRunnable` | 1 | 12.5 s |
| `AllGeneratedConfigsCarryAxisMetadata` | 1 | 0.5 s |
| `ImageRoundTripForStratifiedSample` | 1 | 33.7 s (15 samples) |
| `AudioRoundTripForStratifiedSample` | 1 | 6.2 s (15 samples) |
| `FullRoundTripForStratifiedSample` | 1 | 34.8 s (15 samples) |
| **full `--gtest_filter=DeploymentMatrix*`** | **1,956** | **97.3 s** (external wall 98.0 s; 89.6 s in a lighter earlier run) |
| passing report/gate subset (status + load + 3 data-path) | 7 | ~88 s (87.4 s measured) |

Counts for the full matrix: **1,632 passed, 324 failed** (all failures are
`DeploymentMatrixConfigStatus.ProducesHonestModelStatus`, the honest oracle).
The matrix is bounded: every data-path test has a 300 s watchdog and a 240 s
sample budget, and the whole suite is ~97 s (worst observed; 90 s when the host
is quieter).

## 7. Gate decision

The runtime is bounded. Each data-path test carries a 300 s watchdog (inside a
240 s sample budget), and the gate command should use a 300 s timeout (≈3× the
worst observed 97 s). The matrix is **not** added to the green standard wide
gate yet, because 324 configs are *expected* to fail until the product fixes
bpu/gpu selection and the audio readiness probe; adding a known-red suite would
make the gate meaningless. The wide gate keeps
`--gtest_filter=-DeploymentMatrix*`.

Separate command (keep as a red/report gate):

```
build\tmp\dm_audit_20261124\dm_audit_gtest.exe --gtest_color=no --gtest_filter=DeploymentMatrix*
# expected: 1956 tests, 1632 pass, 324 fail, ~97 s; timeout 300 s
```

Re-add condition: when the product fixes make `honest_ready_configs` reach the
owner-approved target (currently 325/649; the false-ready cells are 216 configs
and 648 model statuses), drop `-DeploymentMatrix*` from the wide gate and run it
with the 300 s timeout. A green subset can be added immediately if desired:
`--gtest_filter=DeploymentMatrixEndToEnd.AllConfigsProduceStatusReport:DeploymentMatrixLoadAll.*:DeploymentMatrixEndToEnd.*RoundTripForStratifiedSample`
(~88 s, 7/7 pass today; log `build/tmp/dm_audit_20261124/run_gate_subset.log`).

## 8. Files

Product-observability (no inference-path change):
- `local_onnx.hpp`, `local_onnx.cpp`
- `video_model.cpp`
- `audio_model.cpp`

Generator / corpus:
- `tools/generate_model_deployment_matrix.py`
- `config/deployment_matrix/model_deployment_0001..0649.json` (regenerated, 649;
  gitignored)
- `config/deployment_matrix_metadata_index.json` (new sidecar index, 649 entries)

Tests:
- `tests/gtest/unit/autonomy/test_deployment_matrix_endtoend.cpp`
- `tests/gtest/unit/autonomy/test_deployment_matrix_load_all.cpp`

Docs / evidence:
- `doc/v10.1/deployment_matrix_oracle_fix.md` (this file)
- `doc/v10.1/deployment_ha_audit.md` (pointer to this follow-up)
- `build/tmp/dm_audit_20261124/` (sidecar exe, build/run logs, analysis scripts)
- `build/deployment_matrix_runs/37692_92566116114000/` (new reports)

Not touched: `phoenix_main.exe`, `gtest_runner.exe`, any service/port,
`compile.bat`, git history.
