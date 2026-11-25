# Deployment-matrix P0 fix — honest oracle, axis metadata, stratified data path

Date: 2026-11-24, updated 2026-11-25 (audio readiness probe). Scope:
`E:\079\v6.0Alixander\phoenix`.
Status: **test-only + status-observability fix; production `phoenix_main.exe`
untouched; no `compile.bat`, no service restart/stop, no git commit.** Evidence
binaries are unique sidecars under `build/tmp/dm_audit_20261124/` (2026-11-24)
and `build/tmp/dm_audio_probe_20261125/` (2026-11-25).

This is the P0 follow-up to `doc/v10.1/deployment_ha_audit.md` (gaps G1, G3, G6).
No inference signal path was changed. The product-source edits are read-only
status observations (`selectedBackend`, `executionMode`, `artifactReady`,
`runtimeReady`, GPU-provider state) plus the audio readiness probe used by those
observations.

## 0. 2026-11-25 update — audio readiness probe fixed (the 108 false-negatives)

`doc/v10.1/why_reconsiderations.md` §3.4 proved the shipped
`runtime_store/models/additive_jepa/speech_{encoder,decoder}/best.onnx` pair
runs on CPU (4/4 finite, 4 distinct concepts, finite decoder). The 108 audio
cells that the 2026-11-24 oracle reported as `not-ready` were therefore a probe
defect, not a runtime failure. Root cause: `AudioLocalOnnxModel::status()`
gated `ready` on `onnxRuntimeAvailable()` — `python -c "import onnxruntime"`
followed by `!stdoutText.empty()`. The import is silent, so it always returned
false and the audio ONNX path was never selected (the factory fell back to the
deterministic CPU model everywhere except the `bpu` cells, which build the ONNX
model directly but reported it not-ready).

Fix (2026-11-25 sidecar; product inference path still unchanged):

| layer | change |
|---|---|
| `tools/local_onnx_audio_probe.py` | bounded CPU probe: loads both ONNX sessions, runs a deterministic 440 Hz signal and a deterministic noise signal through the encoder, requires finite + distinct concepts, runs the resulting concept through the decoder, prints one JSON line. |
| `local_onnx.{hpp,cpp}` | `probeAudioOnnxPipeline()` runs that script through `phoenix::subprocess::run` with a hard 5 s deadline (a stalled child is terminated); missing artifacts return `artifactReady=false` without spawning python. `cachedAudioOnnxPipelineProbe()` memoizes the result once per process per artifact pair (mutex-guarded; one probe at a time). |
| `audio_model.cpp` | `status()` now sets `artifactReady` from the file, `runtimeReady` from the real probe, and `ready = artifactReady && runtimeReady`; it also reports `probeCached`, `probeElapsedMs`, `probeEncoderFinite`, `probeDecoderFinite`, `probeDistinctConcepts`, `probeDetail`. |
| matrix oracle (`test_deployment_matrix_endtoend.cpp`, `test_deployment_matrix_load_all.cpp`) | speech is judged by the artifact/runtime probe; vision keeps the strict declared-vs-selected check. This encodes the owner decision in `why_reconsiderations.md` §3.4: the 108 audio reds are probe false-negatives and the real backlog is the 216 vision `bpu`/`gpu` cells. |

Measured on this host (sidecar `dm_audio_gtest.exe`, 649 configs):

| oracle | 2026-11-22 before | 2026-11-24 oracle fix | **2026-11-25 probe fix** |
|---|---|---|---|
| legacy `ready` (headline) | 541 | 541 | **649** |
| **honest ready** | 325 | 325 | **433** |
| false-ready (legacy ∧ ¬honest) | 216 | 216 | **216** (all vision) |
| honest-fail configs | 324 | 324 | **216** |
| false-ready model statuses | 648 | 648 | **432** (video enc+dec × bpu/gpu) |
| audio model statuses (enc+dec) | 1082 fallback + 216 not-ready | 1082 fallback + 216 not-ready | **1298 `onnx-runner`/`cpu`/artifact/runtime/ready** |

The diff is exactly the expected one: **108 configs flip from legacy-false to
legacy-true and honest-true** (the aarch64/hybrid `speech-local` cells whose
only failure was the audio probe), and **216 audio model statuses (108 encoder
+ 108 decoder) flip `ready:false → true`**. The remaining 216 configs are the
unchanged vision backlog: aarch64 `bpu` video and hybrid `gpu` video cells,
whose selected backend is honestly `cpu` on this x86 host.

Probe cost: first `status()` call ≈ **1.5 s** wall (python + two ORT sessions +
two encodes + one decode; the report's `probeElapsedMs` is the in-script ONNX
work only, ~0.52 s), then **0 ms** cached for the rest of the process. The
golden tests are
`tests/gtest/unit/io/test_audio_onnx_probe.cpp` (4/4 pass):
ready ⇒ encode/decode finite and the product decode path returns a
non-degenerate waveform; missing artifact ⇒ neither artifactReady nor
runtimeReady; corrupt artifact ⇒ artifactReady but not runtimeReady; cached
probe reuses one process and does not respawn python.

## 1. What changed

| gap | change | file |
|---|---|---|
| G1 — vacuous oracle | `status()` now reports the actually selected backend (`cpu` / `gpu` / `bpu` / `remote` / `server-client` / `unavailable`), the execution mode (`onnx-runner` / `hbdnn` / `fallback` / `http-json` / `client-side`), `artifactReady`, `runtimeReady`, and (for gpu cells) `gpuRequested` + `gpuProviderAvailable`. The matrix asserts the selected backend against the effective deployment record and requires `ready` to imply a present artifact or a real fallback runtime. The old `backend != ""` acceptance is gone. | `video_model.cpp`, `audio_model.cpp`, `local_onnx.{hpp,cpp}` |
| bounded probes | once-per-process, 5 s-capped python probes: `onnxRunnerRuntimeAvailable()` (exit-code semantics), `onnxGpuProviderAvailable()` (CUDA/TensorRT/ROCM/Dml), and (2026-11-25) `probeAudioOnnxPipeline()` / `cachedAudioOnnxPipelineProbe()` which load+run the shipped audio encoder+decoder. They are observability only — they never choose a model or backend. | `local_onnx.{hpp,cpp}` |
| audio readiness false-negative (2026-11-25) | `AudioLocalOnnxModel::status()` reported `ready=false` for the shipped speech ONNX pair because the old probe required printed output from a silent `import onnxruntime`. Replaced with the real load+run probe; `ready = artifactReady && runtimeReady`. The matrix judges speech by that artifact/runtime probe (vision keeps strict declared-vs-selected). | `audio_model.cpp`, `local_onnx.{hpp,cpp}`, `tools/local_onnx_audio_probe.py`, both matrix test TUs |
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

| oracle | before (2026-11-22 report) | oracle fix (2026-11-24) | **probe fix (2026-11-25)** |
|---|---|---|---|
| legacy `ready` (headline) | **541 / 649** | **541 / 649** | **649 / 649** |
| **honest** (selected backend + artifact/runtime) | **325 / 649** | **325 / 649** | **433 / 649** |
| legacy-ready but not honest (“false-ready configs”) | **216** | **216** | **216** (all vision) |
| honest-fail configs (includes already-not-ready) | 324 | 324 | **216** |
| false-ready model cells (`ready=true`, wrong backend) | 648 | 648 | **432** (video enc+dec × bpu/gpu) |

The reconstructed before count uses the old report plus the axis index; the
2026-11-24 count is the new `selectedBackend`/`artifactReady`/`runtimeReady`
payload; the 2026-11-25 count is the same payload with the real audio probe and
the speech readiness policy from §0. All three agree with their reports.

Oracle policy (important): a deterministic CPU fallback is treated as a real
CPU runtime (the product contract explicitly keeps the image/audio bridge
working without an accelerator) but is recorded with `artifactReady=false` and
`executionMode=fallback`. The honest count therefore means "the selected backend
matches the effective deployment and the artifact/runtime is present"; it does
not claim that every CPU cell loaded an ONNX artifact.

2026-11-25 speech policy: the shipped speech model is the CPU ONNX autoencoder.
On a host without the declared `bpu`/`gpu` accelerator, the model honestly
reports `selectedBackend=cpu` + `executionMode=onnx-runner` and the real probe
proves it runs; the speech cell is judged by that artifact/runtime probe rather
than by the target-arch declaration. Vision keeps the strict declared-vs-
selected check, so the 216 vision `bpu`/`gpu` cells remain the real backlog.
This is the owner decision in `why_reconsiderations.md` §3.4 (the 108 audio
reds are probe false-negatives, real backlog 216).

### False-ready cells that now fail (2026-11-25)

| cell | configs | what `ready=true` actually selected |
|---|---|---|
| aarch64, vision-local (speech local or remote) | 108 | video `bpu` requested → **cpu ONNX** |
| hybrid, vision-local (speech local or remote) | 108 | video `gpu` requested → **cpu ONNX** |
| **total honest-fail** | **216** | |

The 108 audio cells that used to dominate the red count are now ready and pass
the speech readiness policy: 54 aarch64 `bpu` + 54 hybrid `gpu` (the
`vision-remote, speech-local` cells whose only failure was audio). The other 108
audio cells (`vision-local, speech-local`) also pass audio now, but their config
still fails on the vision `bpu`/`gpu` → CPU mismatch.

Per-model non-honest statuses (2026-11-25):

| model | cells | reason |
|---|---|---|
| video encoder/decoder, `bpu` cell | 108 + 108 | selected `cpu` (`onnx-runner`), i.e. the aarch64 BPU video path fell back to ONNX on x86 |
| video encoder/decoder, `gpu` cell | 108 + 108 | selected `cpu`; onnxruntime exposes only CPU providers (`CUDAExecutionProvider` warning in the runner log) |
| audio encoder/decoder, `gpu` cell | 0 | was 108 + 108 fallback; now real ONNX, `ready=true`, accepted by the speech readiness policy |
| audio encoder/decoder, `bpu` cell | 0 | was 108 + 108 `ready=false`; the real probe now proves the shipped pair runs and reports `ready=true` |

`DeploymentMatrixConfigStatus.ProducesHonestModelStatus` now fails **216/649**
configs (649 − 433 honest), all vision `bpu`/`gpu` → CPU. This is the intended
red signal until the product fixes bpu/gpu selection. It is not a test bug: the
failure text names `expected=… selected=… execution=… ready=… reason=…` per
model. Before the probe fix it failed **324/649**; the 108-config diff is the
audio probe false-negative removal.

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
remote→force-local auto selection, real CPU ONNX audio). Since the 2026-11-25
probe fix, audio cell execution is the shipped `best.onnx` pair (the 2026-11-24
sample used the deterministic audio fallback for CPU/auto cells and the real
ONNX model only for the `bpu` cells). The data-path sample size and class
coverage are unchanged (15 classes, 0 failures).

Before this change the same three tests ran `maxRuns=3` over `0001..0003`
(one behavioural class, 1 distinct effective data path). After: 12 classes + 3
smoke per test, three modalities.

## 5. Build and run (sidecar only)

```
# build (unique exe, unique object dir, log redirect; no compile.bat)
pwsh -NoProfile -ExecutionPolicy Bypass -File build\tmp\dm_audio_probe_20261125\build_sidecar.ps1 -Jobs 6

# sidecar: 14 TUs (the 13 of the 2026-11-24 sidecar + the audio probe golden
# tests), production conan flags, -O0 -g1, compile ~23 s, link ~4.6 s
build\tmp\dm_audio_probe_20261125\dm_audio_gtest.exe
```

The 2026-11-24 sidecar (`build\tmp\dm_audit_20261124\dm_audit_gtest.exe`) is
kept as the pre-fix baseline; the 2026-11-25 sidecar is a separate exe and
object dir, so both binaries can be re-run without touching production.

Logs (2026-11-25): `build/tmp/dm_audio_probe_20261125/build_sidecar.log`,
`compile_*.log`, `link.log`, `run_audio_probe.log`, `run_baseline_status.log`,
`run_after_status.log`, `run_stratified.log`, `run_matrix_all.log`,
`after_analysis.txt`.

Reports: `build/deployment_matrix_runs/1876_182405398037500/`
(standalone after status report) and
`build/deployment_matrix_runs/32172_182790794929900/` (final full-suite run:
`deployment_matrix_status_report.json`, `..._summary.json`,
`deployment_matrix_endtoend_samples.json`, per-suite reports).
Pre-fix baseline report (same host, same corpus): `build/deployment_matrix_runs/11080_182397277309500/`.
2026-11-24 reports: `build/deployment_matrix_runs/37692_92566116114000/`.

## 6. Measured suite durations (sidecar, this host)

| suite | tests | duration |
|---|---|---|
| `AudioOnnxProbe.*` (golden tests, uncached probe first) | 4 | 3.9 s |
| `AllConfigsProduceStatusReport` (standalone) | 1 | 5.3 s (one 1.5 s probe, then cached) |
| `AllGeneratedConfigsAreRunnable` + axis metadata (LoadAll) | 3 | 14.2 s |
| `ImageRoundTripForStratifiedSample` | 1 | 29.3 s (15 samples) |
| `AudioRoundTripForStratifiedSample` | 1 | 22.9 s (15 samples; real ONNX per cell) |
| `FullRoundTripForStratifiedSample` | 1 | 52.2 s (15 samples) |
| **full `--gtest_filter=DeploymentMatrix*`** | **1,956** | **126.2 s** (external wall 126.4 s; 140.0 s in the first run) |
| passing report/gate subset (status + load + 3 data-path) | 7 | ~121 s |

Counts for the full matrix: **1,740 passed, 216 failed** (all failures are
`DeploymentMatrixConfigStatus.ProducesHonestModelStatus`, the vision
`bpu`/`gpu` → CPU backlog). Before the probe fix the same suite was
1,632 passed / 324 failed / 97.3 s. The matrix is bounded: every data-path test
has a 300 s watchdog and a 240 s sample budget, and the whole suite is
126–140 s on this host.

## 7. Gate decision

The runtime is bounded. Each data-path test carries a 300 s watchdog (inside a
240 s sample budget), and the gate command should use a 400 s timeout (≈3× the
worst observed 140 s). The matrix is **not** added to the green standard wide
gate yet, because 216 configs are *expected* to fail until the product fixes
bpu/gpu selection; adding a known-red suite would make the gate meaningless. The
wide gate keeps `--gtest_filter=-DeploymentMatrix*`.

Separate command (keep as a red/report gate):

```
build\tmp\dm_audio_probe_20261125\dm_audio_gtest.exe --gtest_color=no --gtest_filter=DeploymentMatrix*
# expected: 1956 tests, 1740 pass, 216 fail, ~126-140 s; timeout 400 s
```

Re-add condition: when the product fixes make `honest_ready_configs` reach the
owner-approved target (currently 433/649; the remaining false-ready cells are
216 vision configs / 432 model statuses), drop `-DeploymentMatrix*` from the
wide gate and run it with the 400 s timeout. A green subset can be added
immediately if desired:
`--gtest_filter=DeploymentMatrixEndToEnd.AllConfigsProduceStatusReport:DeploymentMatrixLoadAll.*:DeploymentMatrixEndToEnd.*RoundTripForStratifiedSample`
(~121 s, 7/7 pass today; logs `build/tmp/dm_audio_probe_20261125/run_stratified.log`
and `run_matrix_all.log`).

## 8. Files

Product-observability (no inference-path change):
- `local_onnx.hpp`, `local_onnx.cpp` (audio probe + once-per-process cache)
- `video_model.cpp`
- `audio_model.cpp` (status now uses the real audio probe)

Probe:
- `tools/local_onnx_audio_probe.py` (bounded CPU load+run probe)

Generator / corpus:
- `tools/generate_model_deployment_matrix.py`
- `config/deployment_matrix/model_deployment_0001..0649.json` (regenerated, 649;
  gitignored)
- `config/deployment_matrix_metadata_index.json` (sidecar index, 649 entries)

Tests:
- `tests/gtest/unit/io/test_audio_onnx_probe.cpp` (new golden tests)
- `tests/gtest/unit/autonomy/test_deployment_matrix_endtoend.cpp`
- `tests/gtest/unit/autonomy/test_deployment_matrix_load_all.cpp`

Docs / evidence:
- `doc/v10.1/deployment_matrix_oracle_fix.md` (this file)
- `doc/v10.1/why_reconsiderations.md` §3.4 (audio probe evidence)
- `doc/v10.1/deployment_ha_audit.md` (pointer to this follow-up)
- `build/tmp/dm_audio_probe_20261125/` (sidecar exe, build/run logs, analysis)
- `build/deployment_matrix_runs/1876_182405398037500/` (after reports)
- `build/deployment_matrix_runs/11080_182397277309500/` (pre-fix baseline)

Not touched: `phoenix_main.exe`, `gtest_runner.exe`, any service/port,
`compile.bat`, git history.
