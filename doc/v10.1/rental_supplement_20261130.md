# Rental supplement 2026-11-30 -- what was missing, what this adds

## 1. Missing items found (evidence, not guesses)

The rental box got `phoenix_rental_20261126.7z` (+ the additive `_full.7z`).
Both were compared file-by-file against the sources and against
`phoenix-rsi\build\tmp\rsi\verifier_manifest.json`.

### 1.1 RSI harness: the frozen fixtures were never copied (functional)

`phoenix-rsi\build\tmp\rsi\` shipped 12 core files + `eval\` (9) + `scripts\` (7)
but **zero** of `fixtures\`. The base generator
(`tools\make_rental_bundle.ps1`, RSI section, lines 364-373) lists the RSI core
files and the two directories `eval` / `scripts` -- `fixtures` is absent -- yet
`finalize_rental_package.ps1` writes into `package_manifest.json`:
`harness = '... (supervisor, Invoke-RsiStep, spawn_children, eval gates, fixtures)'`.
The RSI's own packager (`phoenix-rsi\tools\rsi_package.ps1`, line 36 exclusion
list) does ship `fixtures\`, so the rental generator is the regression.

Consequence: five of the six seeded gates read a frozen input and cannot produce a
number. The loss is SILENT: admission only validates schema/scope/commands, so the
queue still reports `eligible=9, admission_errors=0` -- but every one of those steps
returns `status:"skip"` with a null metric, the run is recorded as unmeasured and
KEEP can never be computed.

| queue task | eval script | fixture it opens | result without it |
|---|---|---|---|
| T001-matrix-delivery | `eval\matrix_delivery.ps1` | `fixtures\matrix_delivery_ticks.csv` (+ `a1_delivery_evidence.json`) | `status=skip`, `reason="trace missing"`, value null |
| T002-tick-p95 | `eval\mission_tick_p95.ps1` | `fixtures\mission_tick_latency.tsv` (+ `.meta.json`) | `status=skip`, `reason="trace missing"`, value null |
| T003-gtest-green | `eval\gtest_gate.ps1` | `fixtures\gtest_out2.txt` | `status=skip`, `reason="no runnable gtest_runner.exe and no frozen log"` |
| T005/T006 extraction-dup | `eval\extraction_dup_gate.ps1` | `fixtures\matrix_vsync_audit.json`, `hub_rework_duplicate_audit.json` | `status=skip`, `reason="no extraction audit artifacts"` |
| T007 (disabled) | `eval\sidecar_p95_ab.ps1` | `fixtures\sidecar_prompts.json` | n/a (task disabled) |

`eval\audio_env_gate.ps1` (T004) is unaffected: its inputs
(`runtime_store\models\audio_decomp\...` + the probe exe) were shipped.

### 1.1.1 Measured: the same four gates, base-only vs base+supplement

Run read-only on a copy of the packaged tree (`build\tmp\_gatecheck_base` /
`_gatecheck_merged`), no supervisor, no production:

| gate | base only | base + supplement |
|---|---|---|
| `matrix_delivery` | skip, value null, "trace missing" | ok, `matrix_delivery_rate=1.0` n=19 (delivered 19/19, skipped 0) |
| `mission_tick_p95` | skip, value null, "trace missing" | ok, `p95=80,740 ms` n=1167 (gate <= 85,000) |
| `gtest_gate` | skip, value null, "no frozen log" | ok, `gtest_passed=40/40` |
| `extraction_dup_gate` | skip, value null, "no audit artifacts" | ok, `duplicate_fraction=0.017708` n=180 (gate <= 0.02) |

`tools\rsi_status.ps1` on both trees: `verifier LOCKED ok=True checked=14`,
`queue tasks=10 eligible=9 admission_errors=0`. The verifier pins were always
fine -- what was missing was the data the pinned scripts read.

Also absent from both archives: `build\tmp\rsi\sidecar\*.json|*.ps1` (the -Full
archive has them, so this is only a gap if -Full was not extracted) and the
runtime state files (`heartbeat.json`, `ledger.jsonl`, `refusals.jsonl`,
`supervisor.pid.json`, `state.json`) which the supervisor/tools create on first
run and which correctly stay out of a fresh pack.

### 1.2 Reports: 9 of 255 files under `doc\`

`doc\` in the base package holds 9 `.md` files; the repo has 255 `.md`
(0 content diffs among the 9 -- they are simply a subset):

* `doc\v10.1\` -- 9 shipped vs 155 present: missing `rsi_readiness.md`,
  `rsi_ideas.md`, `rsi_fair_gpu_trial.md`, `a1_unit_delivery.md`,
  `matrix_vsync_audit.md`, `stability_evidence\S1_*/S2_*/S3_*`, `completion_audit.md`,
  `arch_backlog.md`, `compute_plan` siblings, `rental_bundle_manifest` siblings and
  ~140 more.
* `doc\` root -- 0 of 21 shipped: `fornewers.md`, `rdk_x5_handoff.md`,
  `x5_deployment_optimization_guide.md`, `DEVELOPMENT_REPORT`-class reports, ...
* `doc\v5.1|v5.2|v7.0|v8.0|v8.3|algorithm|math|publish\` -- 0 shipped: the whole
  theory/design set (algorithm.md 59 KB, workflow.md 61 KB, mission_layer.md,
  testing_methodology.md, model_deployment.md, ...).

### 1.3 RSI clone docs: 1 of 220 files

`phoenix-rsi\doc\` shipped exactly `doc\v10.1\rsi_supervisor.md` (43,865 B).
The other 219 files were gone, including `doc\v10.1\rsi_readiness.md` (33 KB),
`doc\v10.1\rsi_ideas.md` (73 KB) and the v7.0/v8.x design docs that
`rsi_supervisor.md` links to. This pack restores 217 of them; the two that stay
out are `memetic_data\latest\items_features_hashed.json` (5.67 MB, over the
5 MiB cap) and `v7.0\Mermaid Flow Editor_files\app.js.下载` (a downloaded web
asset, not a report).

### 1.4 Config referenced by the rental overlay but absent

`config\phoenix.json` (the revised rental config) uses
`io.decomp.projPath = "config/io/unit_proj_128_4096.f32"` -- the file did not
exist in either archive, so the 128->4096 width bridge silently dropped rows
(`io.decomp.send128`). Also absent: `config\research\*.json` (19 gate configs),
`config\deployment_matrix\*.json` (649 rows) +
`config\deployment_matrix_metadata_index.json` (164 KB).

### 1.5 Models referenced but absent (intentionally not shipped)

`config\phoenix.json` also names `runtime_store\models\ijepa\resnet18_224\model_{encoder,decoder}.bin`
and `...\speech_16k\model_{encoder,decoder}.bin` (BPU `.bin`, 3.4-8.3 MB) and
`GGUF_models\{granite,tinyllama,qwen,llama-3.2-3b}`. Those are model blobs:
`createVideoModel`/`createAudioModel` fall back to the deterministic CPU path
when the BPU files are missing, and the sidecar GGUFs are part B extras. Not
shipped here (see section 4).

## 2. What this supplement adds

| group | files | size | destination |
|---|---:|---:|---|
| `doc\` reports (all versions) | 294 | 5.9 MB | `C:\phx\doc\` |
| `phoenix-rsi\doc\` reports | 218 | 3.7 MB | `C:\phx\phoenix-rsi\doc\` |
| RSI frozen `fixtures\` | 8 | 0.3 MB | `C:\phx\phoenix-rsi\build\tmp\rsi\fixtures\` |
| `config\` templates (matrix, research, io, index) | 688 | 4.1 MB | `C:\phx\config\` |
| `tools\*.py` / `*.ps1` | 385 | 4.2 MB | `C:\phx\tools\` |
| `README_SUPPLEMENT.md` + this report | 2 | ~20 KB | package root + `doc\v10.1\` |

Unpacked total: **18.2 MB**.
No file in the base package is modified: every overlap is byte-identical
(verified at build time) and no model/binary blob is included.

The archive size and SHA-256 are recorded OUTSIDE the archive, next to it
(`phoenix_rental_supplement_20261130.zip.sha256`, and
`build\tmp\rental_supplement_20261130.build.json`): a hash cannot be embedded in
the file it protects. Verify the archive before extracting:

```powershell
(Get-FileHash .\phoenix_rental_supplement_20261130.zip -Algorithm SHA256).Hash
Get-Content .\phoenix_rental_supplement_20261130.zip.sha256
```

## 3. Install

```bat
7z x phoenix_rental_supplement_20261130.zip -oC:\phx -y
```

* `-oC:\phx` = the SAME root that `start.bat`, `phoenix_main.exe`, `bin\`,
  `models\` and `phoenix-rsi\` live in (the base archive root).
* No admin rights needed, no services started, no compilation, no VRAM use.
* Verify with `docs\supplement\SHA256SUMS.txt` (paths are root-relative):

```powershell
cd C:\phx
Get-Content .\docs\supplement\SHA256SUMS.txt | ForEach-Object {
    if ($_ -match '^([0-9a-f]{64})  (.+)$') {
        $h = (Get-FileHash -LiteralPath $Matches[2] -Algorithm SHA256).Hash.ToLower()
        if ($h -ne $Matches[1]) { Write-Host "MISMATCH $($Matches[2])" -ForegroundColor Red }
    }
}
```

* Then check the harness without running production:
  `powershell -File C:\phx\phoenix-rsi\tools\rsi_status.ps1`
  -> `verifier : LOCKED ok=True checked=14`.

## 4. Still intentionally NOT shipped

| item | size | why |
|---|---:|---|
| 8B GGUF `Llama-3.1-8B-Instruct-Q4_K_M.gguf` | 4.58 GiB | already in the base archive (part B of the original bundle); the rental box has it |
| ONNX encoders (`vision_encoder_128d`, `speech_encoder/decoder`, `vision_resnet50_adapter`) | 162 MB | already in base `models\onnx` |
| sidecar/coder GGUFs (granite 1B, tinyllama 1.1B, qwen2.5-coder 1.5B) | ~2.4 GiB | the -Full archive supplies them; T007 stays disabled until they are present |
| BPU `.bin` (`runtime_store\models\ijepa\...`) | 3.4-8.3 MB each | board-specific HBDNN blobs; the C++ factory falls back to the deterministic CPU image/audio path |
| corpora (HMDB51 / FSC / MUSAN) | 15.8 GiB | external-drive data; `compute_plan.md` re-fetches them |
| `runtime_store\` (training artefacts, io_train2, eval/w5) | ~715 MB | -Full archive supplies them; not reports |
| Python 3.11 venv / CUDA toolkit | ~4 GiB | build on the box (`README_FIRST.txt` step), platform-specific |
| `config\edge_devices.env`, `edge_devices.json` | <3 KB | contain edge credentials (`PHOENIX_EDGE_PASS`) and site hosts -- must not travel to a rented box |
| `doc\v10.1\capability_bench\{items,media}`, `memetic_data\` non-md | 275 MB | bulk bench media + feature dumps, not reports; items/media already ship in -Full as `eval\w5` |
| `doc\v10.1\*.docx` (3 files, 185 KB) | <1 MB | Office binaries; the same three reports exist as `.md` and are shipped |

## 5. Verification done for this pack

* every file copied, then re-hashed from the staged tree, then re-hashed again
  from the fully extracted zip (see `docs\supplement\SUPPLEMENT_MANIFEST.json`);
* zip opened with `System.IO.Compression.ZipFile`, every entry extracted to a
  scratch dir (CRC checked by the extractor) and compared: 1588/1588 files match,
  0 missing, 0 extra;
* base+supplement merged tree re-checked: `verifier LOCKED ok=True checked=14`,
  `queue tasks=10 eligible=9 admission_errors=0`, 0 files missing from the
  supervisor / eval / scripts / tools / fixtures set;
* the four fixture-dependent gates executed read-only on the merged copy: all
  four return `status:"ok"` with the numbers in section 1.1.1 (they return
  `status:"skip"` on the shipped tree);
* no production process, port or service was touched, no VRAM was allocated and
  nothing was compiled.
