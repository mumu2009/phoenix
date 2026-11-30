# v10.1 - Four-way parallel CPU encoder/decoder training (2026-11-30)

Status: **running detached**. Four independent Python processes, CPU only, one
per model, each pinned to a disjoint 7-logical-CPU set. Checkpoints and held-out
metrics start at step 25/50, so numbers exist within ~1-2.5 minutes of launch.

Run directory: `build/tmp/enc_train_20261130/`
Model outputs: `runtime_store/models/additive_jepa/<name>/20261130/`

---

## 0. TL;DR

| Worker | Real PID | CPUs | First ckpt | Metric after first ckpt | Latest seen (10:19:12) |
|---|---|---|---|---|---|
| vision_encoder  | 40500 | 0-6   | step 25 | held-out top-1 **1.67%** (51 cls) | 10.33% @ step 125 |
| vision_decoder  | 42696 | 7-13  | step 25 | MSE/mean-image **1.037** | 0.905 @ step 200 |
| speech_encoder  | 39952 | 14-20 | step 50 | held-out top-1 **10.83%** (31 cls) | 11.58% @ step 250 |
| speech_decoder  | 43372 | 21-27 | step 25 | MSE/zero **1.600** | 1.040 @ step 150 |

All four were alive and training at 10:19:12.

Utilisation over 60 s steady state: **4.302 cores mean** (min 3.66, max 4.98),
i.e. **107.6% of the 4-core target** and 134% of the 3.2-core floor.
Per-worker CPU 103-114% (100% = one full logical CPU). Total worker RAM
**7.49 GB** (host has 127.9 GB).

The pre-registered pass lines are **not** met at the first checkpoint (they are
end-of-run lines); the first-checkpoint requirement of this task was to record
the number, not to pass. Vision_decoder already beats the mean-image baseline
(ratio < 1.0) by step 75.

---

## 1. What pid 16020 actually is (no encoder was training today)

`pid 16020` is **not a trainer** and never was:

```
"D:\cloudworkfile\tools\python311\python.exe" tools\meme_cond_resident.py
parent 16004 = runtime_store\intent_train_venv\Scripts\python.exe tools\meme_cond_resident.py
grandparent 23536 = phoenix_main (production gateway, :5096)
```

`tools/meme_cond_resident.py` loads a HuggingFace causal LM into RAM once and
serves `meme_cond_once.decide` on `127.0.0.1:8107` (one JSON line per TCP
connection). Evidence:

* command line as above; the script binds 8107 and loops on `accept()`;
* `~5.4 GB` working set = the loaded model, stable for 2.8 days;
* `903,548` CPU-seconds since 2026-11-27 14:18 (~3.7 cores average) - that is
  inference over many requests, not a training loop;
* it writes no checkpoints and no run logs of its own; only stderr in
  `runtime_store/logs/cond_resident_23536_*.log`.

So before this restart: **no vision/speech encoder or decoder was being
trained anywhere on the host**. The only long-running Python CPU user was this
resident inference server. It is protected by `stop_workers.ps1` along with the
gateway.

---

## 2. What was in `build/tmp/enc_train_20261127`

The previous attempt did not die early - it **finished all four workers**, then
failed two pass lines:

| Model | Result (20261127) | Pass line | Gate |
|---|---|---|---|
| vision_encoder | top-1 5.67% (Tiny-ImageNet-200) | 3% | PASS |
| vision_decoder | ratio 0.804 | 0.85 | PASS |
| speech_encoder | top-1 17.07% (FSC) | 40% | **FAIL** |
| speech_decoder | ratio 1.011 | 0.60 | **FAIL** |

All four production pids were already dead when this session started; the
20261127 outputs are intact and were left in place.

Reused from it (copied into the new run directory, then adapted):

* `enc_common.py` - affinity pinning, process CPU accounting, bounded prefetch,
  `AdditiveResidualModel`-compatible checkpoints, ONNX export, ORT frozen
  encoder/decoder wrappers, ridge probe;
* the four `train_*.py` trainers (same block definitions, loss, optimizer);
* `run_workers.py` launcher shape, pid-file convention, util/RAM samplers.

Changed for the restart: HMDB51 instead of Tiny-ImageNet (vision), MUSAN added
to FSC (speech), step-numbered checkpoints every 25/50 steps, per-eval JSONL
under the run directory, and 7-CPU disjoint sets instead of 2-CPU pairs.

---

## 3. The four processes

| Worker | Launcher PID | Real worker PID | Logical CPUs | Output dir |
|---|---|---|---|---|
| vision_encoder | 10244 | 40500 | 0,1,2,3,4,5,6 | `.../additive_jepa/vision_encoder/20261130/` |
| vision_decoder | 36072 | 42696 | 7,8,9,10,11,12,13 | `.../additive_jepa/vision_decoder/20261130/` |
| speech_encoder | 41604 | 39952 | 14,15,16,17,18,19,20 | `.../additive_jepa/speech_encoder/20261130/` |
| speech_decoder | 41644 | 43372 | 21,22,23,24,25,26,27 | `.../additive_jepa/speech_decoder/20261130/` |

The venv `runtime_store/venv_lve_cpu/Scripts/python.exe` is a shim that
re-execs the real interpreter, so each worker has two pids. `pids/<name>.pid`
is the launcher, `pids/<name>.real.pid` is the process that does the work
(written by `enc_common.mark_pid`). Both are recorded so the stop script can
clean up either layer.

`torch.set_num_threads(1)` and `OMP/MKL/OPENBLAS_NUM_THREADS=1` are forced;
the extra CPUs in each set are used only by the single bounded prefetch thread
(video decode, wav IO), which is what stops the compute thread from starving.
Core sets are checked for overlap by `run_workers.py` before launch.

---

## 4. Data and licences (all local, nothing downloaded)

| Worker | Training data | Held-out split | Licence |
|---|---|---|---|
| vision_encoder | HMDB51: 5450 clips / 51 classes, one random frame per clip per sample | 1316 clips, **clip-disjoint** by `sha1(seed/class/clip)` ~80/20 | HMDB51 research-use dataset (Kuehne et al. 2011, Brown University); local mirror has no explicit licence file, so **do not redistribute**; research/academic use only |
| vision_decoder | 1000 HMDB51 clips (middle frame), concepts from the deployed `vision_encoder/best.onnx` | 120 held-out clips, same split | as above |
| speech_encoder | FSC: 23,132 train utterances / 31 intents, plus 160 MUSAN files mixed into 25% of batches at ~20 dB SNR | FSC official `valid_data.csv`, 1200 utterances, speaker-disjoint | FSC **CC BY-NC 4.0** (non-commercial); MUSAN **CC BY 4.0** per ModelScope card (corpus README: each file CC or US public domain, non-commercial content excluded) |
| speech_decoder | 3000 FSC train utterances + 600 MUSAN 1 s segments (noise/music/speech), concepts from the deployed `speech_encoder/best.onnx` | 400 FSC valid utterances | as above |

Frozen references are the **deployed** `runtime_store/models/additive_jepa/<name>/best.onnx`
files (read-only). They were last written 2026-08-08 / 2026-10-18 and were not
modified by this run.

---

## 5. Training configuration (small and bounded)

| Worker | Block | Batch | Steps | Eval / ckpt | Optimizer | Output shape |
|---|---|---|---|---|---|---|
| vision_encoder | `VisionEncoderBlock` 1x3x224x224 -> 1x128x1x1 | 32 | 400 | every 25 | AdamW lr 2e-3, cosine | 128-d concept |
| vision_decoder | `VisionDecoderBlock` 1x128x1x1 -> 1x3x224x224 | 32 | 300 | every 25 | AdamW lr 2e-3 | frame |
| speech_encoder | `SpeechEncoderBlock` 1x1x1x16000 -> 1x128x1x1 | 128 | 1200 | every 50 | AdamW lr 3e-3, cosine | 31-way intent logits |
| speech_decoder | `SpeechDecoderBlock` 1x128x1x1 -> 1x1x1x15872 | 256 | 300 | every 25 | AdamW lr 3e-3 | waveform |

Losses: cross-entropy (label smoothing 0.05) for the encoders; MSE for the
decoders. Seeds: 20261130. Prefetch depth 3-4, so memory stays flat.

Pre-registered pass lines (`prereg.json`, written before launch):

* vision_encoder: held-out top-1 >= 0.05 (chance 0.0196)
* vision_decoder: MSE / mean-image MSE <= 0.85
* speech_encoder: held-out top-1 >= 0.40 (chance 0.032)
* speech_decoder: MSE / zero MSE <= 0.60

---

## 6. Utilisation (measured, not estimated)

Command:

```powershell
powershell -ExecutionPolicy Bypass -File build\tmp\enc_train_20261130\measure_util.ps1 -Seconds 60 -Interval 2
```

Window 10:17:04-10:18:04, 30 samples at 2 s, all four workers in steady-state
training (vision_decoder prep had finished at 10:15:05).

| Worker | Mean cores | CPU% | Max cores | Mean RAM |
|---|---|---|---|---|
| vision_encoder | 1.143 | 114.3% | 1.853 | 642 MB |
| vision_decoder | 1.029 | 102.9% | 1.063 | 2552 MB |
| speech_encoder | 1.077 | 107.7% | 1.133 | 1619 MB |
| speech_decoder | 1.053 | 105.3% | 1.115 | 2677 MB |
| **total** | **4.302** | - | **4.982** | **7489.7 MB** |

* Gate: `target_cores=4.0`, `min_pinned_cores_used=3.2`. Measured mean 4.302
  (107.6% of target), min 3.66, max 4.98 -> **passes with margin**.
* CPU% is per process where 100% = one fully used logical CPU. The host is
  2 x Xeon E5-2680 v4 (14c/28t each, 56 logical), so 4.3 cores is ~7.7% of the
  whole machine - deliberately small, leaving the gateway and 8B inference room.
* Total worker RAM 7.49 GB is under the 8.0 GB gate. The two decoders dominate
  (~2.5 GB each) because they keep torch + an ONNX Runtime session + their
  reference pixel buffers alive; the host has 127.9 GB, so this is not pressure.
* Samples/s (last eval in the window): vision_encoder 9.8-14.7 (video decode
  bound), vision_decoder 28.3, speech_encoder 110.8, speech_decoder 149.1.

The 8B on the GPU is untouched: no worker creates a CUDA context, no
`torch.cuda` call, and the GPU was not queried or reset.

---

## 7. Held-out metric after the first checkpoint

| Worker | First ckpt step | Metric | Value | Pass line | First ckpt passes? |
|---|---|---|---|---|---|
| vision_encoder | 25 | HMDB51 val top-1 (51 cls) | **0.0167** | >= 0.05 | no (early; 0.12 by step 100) |
| vision_decoder | 25 | recon MSE / mean-image MSE | **1.0367** | <= 0.85 | no (0.905 by step 200, i.e. beats the mean image) |
| speech_encoder | 50 | FSC valid intent top-1 (31 cls) | **0.1083** | >= 0.40 | no (early) |
| speech_decoder | 25 | recon MSE / zero MSE | **1.5997** | <= 0.60 | no (worse than zero at step 25; 1.047 by step 125) |

Interpretation: these are step-25/50 numbers (0.8-0.9% of an epoch for the
speech encoder), so they are a wiring-and-direction check, not a quality
verdict. The task asked for the number after the first checkpoint, and that is
what the JSONL records; the pre-registered final gate should be read from
`metrics.json` when each worker finishes.

The first checkpoints were on disk:

* `vision_encoder/20261130/step_000025.pt`
* `vision_decoder/20261130/step_000025.pt`
* `speech_encoder/20261130/step_000050.pt`
* `speech_decoder/20261130/step_000025.pt`

and more every 25/50 steps after that.

---

## 8. Artifacts and contracts

Per worker output directory (`runtime_store/models/additive_jepa/<name>/20261130/`):

* `step_%06d.pt` - checkpoint every eval interval (block weights + step +
  metric in `extra`, state_dict keys `blocks.0.*` so
  `additive_jepa.AdditiveResidualModel.from_checkpoint()` can load it);
* `checkpoint.pt` - best-so-far checkpoint (same layout);
* `best.onnx` - only written when the worker finishes, and only inside
  `20261130/`; **the deployed parent `best.onnx` is never touched**;
* `metrics.json`, `model.manifest.json` - final summary;
* `run.log` / `run.jsonl` / `stdout.log` - human log, per-25-step JSONL,
  raw stdout;
* decoders additionally keep `reference_concepts_train.npy`,
  `mean_image.npy`, `reference_live_artifacts.json`.

Streaming metrics, one line per eval, under the run directory:

```
build/tmp/enc_train_20261130/metrics_<name>.jsonl
```

Example record:

```json
{"cores":1.184,"event":"eval","metric":"held_out_top1","model":"vision_encoder",
 "n":300,"samples":800,"sps":11.75,"step":25,"value":0.016667}
```

`run_workers.py` also writes `launch.json` (pids, cpus, scripts, out dirs) and
`measure_util.ps1` writes `util.jsonl` + `util_summary.json`.

---

## 9. Stop, resume, inspect

Stop only these four workers (protects 23536 / 16004 / 16020 even if a pid file
is corrupted):

```powershell
powershell -ExecutionPolicy Bypass -File build\tmp\enc_train_20261130\stop_workers.ps1
```

Result is written to `stop_result.json` (`killed`, `skipped`, `still_alive`).

Resume from the best checkpoint (weights + step restored, cosine LR is
fast-forwarded; optimizer state restarts, classifier heads are restored from
`extra.head_state`):

```powershell
runtime_store\venv_lve_cpu\Scripts\python.exe build\tmp\enc_train_20261130\run_workers.py --resume
```

Inspect without touching the processes:

```powershell
Get-Content build\tmp\enc_train_20261130\metrics_vision_encoder.jsonl -Tail 3
Get-Content runtime_store\models\additive_jepa\vision_encoder\20261130\run.log -Tail 20
```

Restart from scratch (new pids, output dir reused):

```powershell
runtime_store\venv_lve_cpu\Scripts\python.exe build\tmp\enc_train_20261130\run_workers.py
```

Re-measure utilisation at any time:

```powershell
powershell -ExecutionPolicy Bypass -File build\tmp\enc_train_20261130\measure_util.ps1 -Seconds 60
```

---

## 10. Constraints honoured

* **Production gateway pid 23536 (:5096) was never signalled or restarted**;
  it is still the same process (CPU time kept growing across the run). It is
  explicitly hard-protected in `stop_workers.ps1`.
* **CPU only**: no CUDA context, no `torch.cuda`, no GPU allocation. The live 8B
  (5.8/6 GB VRAM) is unaffected.
* **No `compile.bat`, no git commands, no commits.**
* **Deployed `best.onnx` files are read-only inputs**; all new artifacts live
  under `20261130/` subdirectories.
* All data is local; nothing downloaded in this run.
* The previous attempt's `20261127` outputs were left intact.

---

## 11. Caveats

* HMDB51 in this mirror has no official train/test split files, so the split is
  a deterministic hash split (clip-disjoint). It is reproducible from the seed
  but is not the official HMDB51 split-1, so numbers are not comparable to
  published HMDB51 results.
* MUSAN is used as 1 s segments; the decoder's concept is computed from the same
  deterministic middle window it is trained on (no leakage across splits, but
  also no segment-level augmentation for MUSAN).
* The first-checkpoint metrics are early and noisy (validation slices are
  120-1200 items), hence the run continues to 400/300/1200/300 steps.
* The decoders' 2.5 GB RSS each is torch + ORT + cached pixels; total is within
  the 8 GB gate but leaves ~0.5 GB headroom, so do not add a fifth worker of
  that shape without re-measuring.
