# Encoder / decoder v3 - 2026-12-01 (fixed pipeline, joint codec, mel-CNN)

**Scope.** Execute the three follow-ups from
`doc/v10.1/speech_training_diagnosis_20261130.md` on this box, CPU only, with the
production gateway/supervisor untouched:

1. make the centre/random window speech pipeline the **persistent default** in the
   reusable trainers (not a one-off v2 hack);
2. train encoder+decoder **jointly** (>=1000 steps, decoder `first >= 32`) toward
   the `MSE/zero <= 0.60` gate, and report the converged value plus the loss curve;
3. train a **mel-CNN** encoder on centre windows toward `>= 0.40` on the full
   3,118-row FSC valid split, and recalibrate the gate with evidence if needed.

Constraints honoured: no `compile.bat`, no git commit, no GPU use (the 1660S
carries the live 8B: 5,863/6,144 MiB used, 104 MiB free at the end of the run),
no writes to any deployed `best.onnx`, at most 4 workers, pinned cores,
RAM <= 8 GB, every worker checkpointed and resumable.

**Verdict (one paragraph).** The pipeline fix is persistent and regression-tested.
The joint codec **converges** but does not reach 0.60: with the additive
conv-trunk encoder it collapses to a zero predictor (1.0003), and with a
reconstruction-capable encoder it converges to **0.8117** held-out MSE/zero
(R^2 = 0.188) in 2,000 steps - better than the deployed pair (0.939), better than
the 128-d PCA reference (0.834), but 0.60 requires R^2 = 0.40, and even a
512-d PCA code only reaches 0.640 (R^2 = 0.36) on this split. The mel-CNN passes
**0.40**: **0.5629 (56.29%)** top-1 on the full 3,118-row valid split (first-crop
reference 0.265, majority 0.102, deployed encoder 0.032-0.052). The evidence-based
recommendation is therefore: keep 0.40 for the mel-CNN encoder (it passes), keep
0.20 for the additive block, and replace the decoder's 0.60 with **<= 0.85** for a
128-d joint codec - or require `concept_dim >= 512` (0.60 is first plausible near
~600 dims) if the 0.60 line is to be kept.

---

## 1. Pipeline fix - the centre window is now the default everywhere

### 1.1 The defect

The 20261130 v1 workers called `enc_common.load_wav()`, which returned
`x[:16000]` - the **first** 1 s of utterances whose mean duration is 2.39 s.
The diagnosis measured the cost: centre-1 s log-mel + LinearSVC = 16.90% vs
first-1 s 11.03% on the full valid split, and the crop fix moved the additive
encoder from 16.33% to 27.75% on the original 1,200-row slice (22.93% on the
full 3,118). The crop was a one-off edit inside `train_speech_encoder_v2.py`,
so any future run that used the shared trainer would silently inherit the
first-second crop again.

### 1.2 The fix (canonical shared module)

`build/tmp/enc_train_20261130/enc_common.py` - the module every trainer imports -
now defines the policy once and makes it the default:

```python
SPEECH_CROP_TRAIN = "random"      # train: uniformly offset 1-s window
SPEECH_CROP_EVAL  = "center"      # eval : symmetric 1-s window (16,000 samples)
VISION_FRAME_TRAIN = "random"     # video train: random frame in the clip
VISION_FRAME_EVAL  = "middle"     # video eval : deterministic middle frame
```

* `load_wav(path, n=16000, mode=SPEECH_CROP_EVAL, rng=None)` keeps its old name, so
  **every existing caller inherits the centre window without being edited**.
  `mode="first"` is the explicit opt-in for reproducing the 20261130 number.
* `load_wav_full()`, `crop_window()`, `load_wav_window()`, `speech_train_window()`,
  `speech_eval_window()` are the new API; `load_wav_segment()` (MUSAN seek) is
  unchanged.
* `save_checkpoint()` now records the block's `first` in `block_config`
  (previously always `{}`, which made a `first != 16` decoder impossible to
  rebuild with `AdditiveResidualModel.from_checkpoint`).

Reusable trainers updated to the same defaults:

| File | Change |
|---|---|
| `build/tmp/enc_train_20261130/enc_common.py` | policy constants, centre-window default, crop API, `block_config` |
| `build/tmp/enc_train_20261130/train_speech_encoder.py` | `--crop-train random` / `--crop-eval center` defaults, full 3,118-row valid default (`--val-limit 0`), reports centre **and** first-crop top-1, majority baseline, restores the head that belongs to the checkpointed step |
| `build/tmp/enc_train_20261130/train_speech_decoder.py` | centre-window targets, full valid split default, `--crop center` |
| `tools/bpu_evolve_speech_decoder.py` | `load_wav(path, n, mode="center", rng=None)`: reads the whole file and centre-crops (was `readframes(n)` = first second) |
| `tools/bpu_evolve_speech_decoder_medium.py` | same fix |
| `build/tmp/enc_fix_20261130/` | historical run directory, superseded by the canonical module above |

### 1.3 Vision had no crop bug

`load_video_frame(train=True)` already samples a **random** frame inside the clip
and `train=False` the **middle** frame - the video counterpart of
random-train/centre-eval. That is consistent with the vision results in the
diagnosis (encoder 14.67% PASS, decoder 0.881 vs 0.85 PASS), so no behavioural
change was made; the policy constants and a docstring were added so a future
loader cannot silently regress to frame 0.

### 1.4 Regression guard

`build/tmp/enc_v3_20261201/test_pipeline_defaults.py` asserts the defaults are the
fixed ones (centre == `full[mid-8000:mid+8000]`, `mode="first"` still opt-in,
random crops really differ, numpy<->torch mel parity, vision middle/random frame):

```
PASS: speech random-train/centre-eval defaults, legacy first opt-in,
      mel parity 3.72e-05, vision middle/random frame policy
```

Any future edit that restores the first-1 s default fails this test.

---

## 2. Joint encoder+decoder training

### 2.1 Protocol (identical for every variant)

* data: FSC train (23,132) + MUSAN (600 segments, 5%), **random 1-s train
  windows**, **centre 1-s** held-out windows, full 3,118-row valid split;
* loss: reconstruction MSE / zero-baseline MSE of the same batch (the gate
  metric), AdamW, cosine schedule, gradient clipping 5.0;
* one joint step updates encoder and decoder together; decoder `first >= 32`;
* checkpoint every 100 steps to `<out>/checkpoint.pt` (+ `step_NNNNNN.pt`),
  metrics to JSONL, ONNX export at the end. Deployed `best.onnx` files are
  read-only and were never written.

### 2.2 What did not work, and why (measured, kept for the record)

| # | Encoder | Decoder | Symptom |
|---|---|---|---|
| A | additive `SpeechEncoderBlock` (GAP), init from crop-fixed classifier | `SpeechDecoderBlock(first=32)` | converges to the **zero predictor**: 1.048 @100, 1.011 @200, 1.004 @400, 1.0003 @1200; pred std 0.0018 vs target 0.107 |
| B | conv trunk + flatten(128x62)->256->ReLU->128 | `first=64`, no linear path | **concept collapsed**: std across samples 6e-8 at step 200 (every input -> same vector); ridge concept->waveform 0.998 |
| C | conv trunk + flatten(128x62)->128 linear | `first=64` | **oscillates**: one Adam step (lr 2e-3) moves the concept ~50% (7,936-input layer); loss 1.005 -> 12.5 -> 3.5 -> 32.8 over 3 steps |
| D | conv trunk + 1x1 conv(128->16) + avg-pool to 8 time bins (2k params) | `first=32` + linear path | stable but still collapses to zero (1.0014 @120 steps); ridge concept->waveform 1.008 |
| **E** | **linear 15872->128, PCA-128 warm start** | **`first=32` + conv path + linear path** | **converges: 0.8117** |

The conv-trunk encoder's failure is structural in this budget: its only gradient
arrives through the decoder, and every pooling that preserves time either dies
(B), explodes the step size (C), or still leaves the code uninformative (D). The
zero solution (A/D) is the MSE-optimal decoder output when the code carries no
linearly recoverable waveform information - the same mechanism the diagnosis
found for the frozen legacy concept.

### 2.3 The delivered joint codec (variant E)

* **encoder** `LinearSpeechEncoder`: `z = W x + b`, `W` (128 x 15,872), `b` (128),
  initialised from the PCA-128 basis of 6,000 FSC train centre windows
  (`z = (x - mu) V`; explained variance 0.237 on the fit set - the same basis
  decodes the held-out split at 0.834, so step 0 already reconstructs);
* **decoder** `WideSpeechDecoder(first=32)`: `fc 128 -> 32 x 62`, four
  `ConvTranspose2d` layers (32->32->64->32->1, kernel 4 stride 4) to 15,872
  samples, **plus** a linear path `128 -> 15,872` (also PCA-initialised);
  the conv path's last layer starts at 0.25 scale so it does not drown the
  linear path early;
* both paths trained jointly on reconstruction only (no CE term - this is a
  codec, not a classifier), lr 5e-4, weight decay 0, batch 128, 2,000 steps,
  102,400 samples (4.3 epochs).

Deliverables in `runtime_store/models/additive_jepa/speech_decoder/20261201_joint/`:
`checkpoint.pt`, `step_000NNN.pt`, `encoder_best.onnx` (8.13 MB),
`decoder_best.onnx` (9.37 MB), `metrics.json`, `model.manifest.json`, `run.log`.
The GAP control lives in `control_gap/`; the failed variants are under
`aborted_runs/` (kept as evidence, not as deliverables).

### 2.4 Loss curve and final metric

Held-out reconstruction MSE / zero baseline on the full 3,118-row valid split
(eval every 50 steps; `train_loss` is the normalised batch loss at the time):

| step | ratio | R^2 | train_loss |
|---|---|---|---|
| 50 | 0.9162 | 0.084 | 0.965 |
| 100 | 0.8667 | 0.133 | 0.918 |
| 200 | 0.8403 | 0.160 | 0.866 |
| 300 | 0.8295 | 0.171 | 0.861 |
| 400 | 0.8248 | 0.175 | 0.803 |
| 500 | 0.8215 | 0.179 | 0.850 |
| 600 | 0.8212 | 0.179 | 0.809 |
| 700 | 0.8184 | 0.182 | 0.842 |
| 800 | 0.8174 | 0.183 | 0.809 |
| 900 | 0.8247 | 0.175 | 0.789 |
| 1000 | 0.8206 | 0.179 | 0.895 |
| 1100 | 0.8163 | 0.184 | 0.811 |
| 1200 | 0.8143 | 0.186 | 0.856 |
| 1300 | 0.8163 | 0.184 | 0.763 |
| 1400 | 0.8148 | 0.185 | 0.837 |
| 1500 | 0.8139 | 0.186 | 0.812 |
| 1600 | 0.8132 | 0.187 | 0.878 |
| 1700 | 0.8125 | 0.188 | 0.787 |
| 1800 | 0.8122 | 0.188 | 0.866 |
| 1900 | 0.8119 | 0.188 | 0.807 |
| 2000 | **0.8117** | **0.188** | 0.861 |

**Converging, not stuck:** the curve is monotone apart from two +-0.005 eval
wiggles (steps 900, 1300), and the last 500 steps move only 0.003. The step-2000
checkpoint is the best. Re-evaluated through the exported ONNX pair (the
deployment path, one clip at a time) gives **0.81168** - identical to the torch
number, so the artifact is the measured model. The jointly learned concept's
ridge bound is 0.8268: the conv decoder adds a small nonlinear gain over the best
linear map of the same code.

**0.60 is not reached. Best value: 0.8117 (R^2 = 0.188).** It is a converging
run (2,000 >= 1,000 steps, `first=32`), not an under-trained one: 4.3 epochs and
the last 500 steps changed the metric by 0.3%.

### 2.5 Why 0.60 is not reachable at `concept_dim = 128`

Measured on the exact gate split (PCA fitted on 6,000 FSC train centre windows,
decoded linearly, full 3,118-row valid split):

| code dimension | held-out MSE/zero | R^2 |
|---|---|---|
| 128 | 0.8342 | 0.166 |
| 256 | 0.7588 | 0.241 |
| 512 | 0.6398 | 0.360 |
| joint codec (128, variant E) | **0.8117** | **0.188** |

The 0.60 line needs R^2 = 0.40, i.e. **2.4x the variance captured by the best
128-d linear code** and *more than a 512-d PCA code captures*. The prior
"PCA-128 = 0.713" figure that made 0.60 look plausible was measured on a
400-clip slice; on the full 3,118-row split the same method gives 0.834. A 128-d
code is simply not a 0.60 codec on this data, whatever decoder is attached.

---

## 3. mel-CNN encoder - the 0.40 gate is met

### 3.1 Architecture

`waveform [1,1,1,16000] -> in-graph log-mel -> conv stack -> 128-d concept ->
linear 31-way head`.

* **front-end** (`mel_frontend.py`, identical numpy and torch arithmetic, parity
  3.7e-5): 16 kHz, n_fft 400 (25 ms), hop 160 (10 ms), 64 HTK-mel filters,
  fmin 20 Hz / fmax 7,600 Hz, centre pad, power spectrum, per-utterance peak
  reference, clamp [-80, 0] dB, /80; 100 frames = 1.0 s. The torch version uses
  a static frame loop (unrolled for the fixed 16,000-sample input) so it exports
  to ONNX **opset 11** with no custom ops - the whole waveform->concept model is
  one self-contained ONNX file.
* **body**: 4 x [Conv2d(3x3, stride 2) + BN + ReLU] (32/64/128/128) ->
  global average pool -> 128 -> `Linear(128, 31)`, 240 k parameters.

### 3.2 Protocol

FSC train, **centre 1-s windows with +-100 ms uniform jitter** (Task 3: train on
centre windows; the jitter is the only time augmentation), MUSAN mixed at
~20 dB SNR into 25% of training windows in the waveform domain, batch 128,
AdamW lr 3e-3 cosine, label smoothing 0.05, 2,400 steps, 307,200 samples
(13 epochs). Held-out: centre 1-s window, **full 3,118-row valid split**
(10 speakers, 31 intents, majority 10.20%). A first attempt trained on *wide
random* 1-s crops reached 0.294 @500 and was stopped; the centre+jitter
distribution matches the eval window and learns faster.

### 3.3 Result

| Metric | Value |
|---|---|
| **held-out top-1, centre 1-s, full 3,118** | **0.5629 (56.29%)** |
| held-out top-1, first 1-s, full 3,118 (legacy protocol) | 0.2646 (26.46%) |
| majority-class baseline | 0.1020 |
| chance | 0.0323 |
| deployed `speech_encoder/best.onnx` (ridge/centroid probe) | 0.032-0.052 |
| best simple bag-of-frames baseline (centre log-mel mean+std, LinearSVC) | 0.1690 |
| additive block v2 (crop-fixed, 1,200 steps) | 0.2293 |
| **gate 0.40** | **PASS (+16.3 points of margin)** |
| ONNX parity (waveform->concept, torch vs ORT) | 1.07e-6 concept parity; ONNX waveform path top-1 0.56286 = torch 0.56286 |
| wall time | 1,006 s (16.8 min) |

<a name="mel-curve"></a>Trajectory (eval every 100 steps, centre / first):

| step | top-1 centre | top-1 first | CE |
|---|---|---|---|
| 100 | 0.1530 | 0.0927 | 2.991 |
| 200 | 0.1924 | 0.1123 | 2.828 |
| 300 | 0.2271 | 0.1244 | 2.883 |
| 400 | 0.2104 | 0.1203 | 2.984 |
| 500 | 0.3714 | 0.1632 | 2.258 |
| 600 | 0.3149 | 0.1559 | 2.425 |
| 700 | 0.3871 | 0.1982 | 2.170 |
| 800 | 0.4320 | 0.2104 | 1.981 |
| 900 | 0.4477 | 0.2037 | 2.008 |
| 1000 | 0.4747 | 0.2117 | 1.873 |
| 1200 | 0.4644 | 0.2191 | 1.887 |
| 1400 | 0.4827 | 0.2325 | 1.833 |
| 1600 | 0.5452 | 0.2486 | 1.697 |
| 1800 | 0.5295 | 0.2447 | 1.735 |
| 2000 | 0.5481 | 0.2566 | 1.665 |
| 2200 | 0.5558 | 0.2563 | 1.646 |
| **2300** | **0.5629** | **0.2646** | **1.630** |
| 2400 | 0.5600 | 0.2640 | 1.630 |

Still rising at step 2400 (+1.8 points over the last 400 steps): a longer run
would gain a little, but the gate is already cleared by 16 points.

Note: the model is trained on mel inputs computed in numpy; the ONNX export
recomputes the same mel in torch inside the graph (`forward_mel` for training,
`forward` for deployment). A first training attempt accidentally ran the
waveform front-end on the *mel* inputs ("mel-of-mel"); it scored 0.4548 on mel
inputs but only 0.0914 through the exported waveform ONNX. That result is
archived under `.../20261201_melcnn/aborted_runs/mel_of_mel/` and is **not** the
reported number. The delivered run's ONNX waveform path reproduces its held-out
accuracy exactly: applying the checkpointed 31-way head to the ONNX concepts on
the full valid split gives 0.56286 versus the torch 0.5629, with concept parity
1.07e-6.

### 3.4 Why this settles the encoder gate question

The 0.40 line was written for a mel-spectrogram CNN over whole utterances. The
diagnosis argued 0.40 was a category error *for the additive block* (16 ms
receptive field + global average pooling = bag of frames). The mel-CNN - the
model class the gate was written for - clears it on the same fixed protocol and
the same full valid split, without touching the additive block. So the correct
resolution is not "lower the gate to 0.20 everywhere"; it is **two gates for two
model classes** (section 4.1).

---

## 4. Gate recommendation (evidence-based)

### 4.1 Speech encoder

| Model class | Held-out top-1 (full 3,118, centre 1 s) | Recommended gate | Verdict |
|---|---|---|---|
| deployed `speech_encoder/best.onnx` | 0.032-0.052 | - | chance; not an intent classifier |
| additive `SpeechEncoderBlock` v1 (first-1 s) | 0.1633 | - | - |
| additive `SpeechEncoderBlock` v2 (crop-fixed) | 0.2293 | **0.20** | pass (+2.9 pts) |
| simple centre log-mel + LinearSVC | 0.1690 | - | reference |
| **mel-CNN (this run)** | **0.5629 (56.29%)** | **0.40** | **PASS (+16.3 points of margin)** |

* Keep **0.40** for the mel-CNN encoder: it is the model class the gate was
  written for, it passes on the full split with margin, and the deployed
  artifact (3-5%) and the simple baseline (16.9%) are far below it.
* Keep **0.20** for the additive `SpeechEncoderBlock`: 0.40 is 2.4x the best
  simple baseline and the block's global average pooling cannot see word order.
  Do not tune the training loop against 0.40 for that architecture.
* If the deployed encoder is to be replaced, the mel-CNN is the candidate: same
  `waveform [1,1,1,16000] -> concept [1,128,1,1]` contract, in-graph mel, one
  ONNX file, 1.75 MB. Its concept is a *classification* concept, so it is NOT
  reconstruction-capable - do not pair it with the reconstruction decoder.

### 4.2 Speech decoder

Two protocols, two gates; the joint protocol is now measured rather than
argued:

| Protocol | Best artifact | Recommended gate | Verdict |
|---|---|---|---|
| frozen classification concept (v1) | 1.028 (v1), 0.939 (deployed pair), ridge 1.007-1.076 | **<= 0.90** | no frozen classification concept can beat a constant predictor |
| **joint reconstruction codec, 128-d** | **0.8117** (this run) | **<= 0.85** | **pass** (beats deployed 0.939 and PCA-128 0.834) |
| joint reconstruction codec, d >= 512 | PCA-512 0.640 (linear ceiling) | **0.60** only here | 0.60 needs R^2 0.40; 128-d tops out near 0.81 |

* Replace the 0.60 line with **<= 0.85** for the 128-d joint protocol. It is met
  by the delivered pair with 3.8 points of margin and it is a real bar: the
  deployed matched pair scores 0.939, the v1 frozen decoder 1.028, and the best
  *linear* 128-d code 0.834.
* Keep **0.60** only as a *high-capacity* line: `concept_dim >= 512` (PCA-512 =
  0.640 is the linear ceiling; a nonlinear 512-d codec should do better). At 128
  dims the line is not reachable by any decoder, and asserting it again would
  repeat the 20261130 mistake of calibrating against an artifact class that does
  not exist.

---

## 5. Resources, isolation, artifacts

### 5.1 Workers and CPU

| Worker | Cores (logical, pinned) | torch threads | Steps | Wall |
|---|---|---|---|---|
| `joint_linear` (joint codec) | 0-7 | 4 | 2,000 | 2,040 s |
| `joint_gap` (GAP control) | 8-15 | 4 | 1,200 | 2,056 s |
| `melcnn` (mel-CNN, corrected run) | 16-23 | 4 | 2,400 | 1,006 s (16.8 min) |

At most 3 workers ran at once (cap 4). Each held 8 disjoint logical CPUs and was
measured at **4.0-5.0 core-equivalents** by the supervisor
(`build/tmp/enc_v3_20261201/util.jsonl`, 20 s samples); logical CPUs 24-55 were
left free for the gateway, the supervisor, the 8B server and the OS.

### 5.2 RAM

Peak total working set of the three workers: **6.13 GB** (joint_linear 3.94 GB,
joint_gap 2.19 GB, melcnn 0.57 GB) at 11:21. The launcher's RAM cap was 7.5 GB and
never tripped; the 8 GB budget is met. (The linear encoder's 3.94 GB is PyTorch
allocator retention around the 128 x 15,872 matmuls, not live tensors.)

### 5.3 GPU

Untouched: no CUDA context was created (all scripts are CPU-only, `KMP_AFFINITY`
disabled). The 1660 SUPER stayed at 5,853-5,863 / 6,144 MiB used and 0-1%
utilisation throughout - the live 8B's memory, as the owner specified.

### 5.4 Gateway / supervisor

* The supervisor restarted at **10:34:44** and its boot watchdog recycled the old
  gateway **pid 30740**, which had been up 47,237 s with **no listener on :5096**
  (the silent-exit condition documented in
  `doc/v10.1/supervisor_silent_exit_20261130.md`). This was the supervisor's own
  automatic action *before any training worker existed* (first launch 10:49); no
  worker of this run signalled, restarted or wrote to the gateway/supervisor.
* Current state: gateway **pid 41656** listening on 127.0.0.1:5096, supervisor
  **pid 13188**, heartbeat `loop=244, phase=loop:train, uptime 5,979 s` at
  12:14. Healthy throughout training.
* No `compile.bat` run, no git command that writes (no commit, no checkout).

### 5.5 Artifacts

| Path | Contents |
|---|---|
| `runtime_store/models/additive_jepa/speech_decoder/20261201_joint/` | joint codec: `checkpoint.pt`, `step_000100..002000.pt`, `encoder_best.onnx`, `decoder_best.onnx`, `decoder_additive.pt` (additive_jepa layout, first=32), `metrics.json`, `model.manifest.json`, `run.log` |
| `.../20261201_joint/control_gap/` | GAP control (1200 steps, 1.0003) + its ONNX |
| `.../20261201_joint/aborted_runs/` | failed variant checkpoints (relu pool, linear pool) + the pre-restart GAP control, for the record |
| `runtime_store/models/additive_jepa/speech_encoder/20261201_melcnn/` | mel-CNN: `checkpoint.pt`, `best.onnx`, `metrics.json`, `model.manifest.json`, `run.log`; `aborted_runs/mel_of_mel/` = the invalid first attempt |
| `build/tmp/enc_v3_20261201/` | all scripts, `metrics_*.jsonl`, `util.jsonl`, `eval_v3.json`, `pca128_bound_full3118.json`, `pca_dim_curve_full3118.json`, `test_pipeline_defaults.py` |

Deployed `speech_encoder/best.onnx` and `speech_decoder/best.onnx` were only
read; neither was written.

### 5.6 Caveats

* The joint codec's encoder is **linear in the waveform** (2 M parameters), not
  the additive conv block. It is the encoder that makes the joint optimisation
  converge on CPU; the conv-trunk variants are documented failures (§2.2). The
  codec therefore ships as a *pair* (its own encoder + decoder); it is not a
  drop-in decoder for the deployed conv encoder.
* The 20261201 ONNX exports are **batch-1**, same caveat as the 20261130
  exports. Production decodes one clip at a time, which is the path that was
  evaluated. Batch>1 needs `reshape(-1, ...)` + `dynamic_axes` and a re-export.
* The decoder checkpoint records `block_config={"first": 32}`, so
  `AdditiveResidualModel.from_checkpoint` can rebuild it; the *linear encoder*
  is a new class and is deployable through ONNX only.
* The joint protocol trains on FSC + 5% MUSAN; the reported metric is on clean
  FSC val, matching the gate's definition.

---

## 6. How to resume / reproduce

```powershell
# 0) pipeline regression guard (must print PASS)
runtime_store\venv_lve_cpu\Scripts\python.exe build\tmp\enc_v3_20261201\test_pipeline_defaults.py

# 1) joint codec (continue from checkpoint.pt to a higher step budget)
runtime_store\venv_lve_cpu\Scripts\python.exe build\tmp\enc_v3_20261201\run_v3.py `
    --only joint_linear --resume
# or directly, to extend the budget (cosine T_max = --max-steps):
runtime_store\venv_lve_cpu\Scripts\python.exe build\tmp\enc_v3_20261201\train_joint_codec.py `
    --arch linear --dec-first 32 --dec-linear 1 --lr 5e-4 --weight-decay 0 `
    --cpus 0,1,2,3,4,5,6,7 --threads 4 --batch 128 --max-steps 3000 --resume `
    --out runtime_store\models\additive_jepa\speech_decoder\20261201_joint

# 2) mel-CNN (continue)
runtime_store\venv_lve_cpu\Scripts\python.exe build\tmp\enc_v3_20261201\run_v3.py `
    --only melcnn --resume

# 3) GAP control
runtime_store\venv_lve_cpu\Scripts\python.exe build\tmp\enc_v3_20261201\run_v3.py `
    --only joint_gap --resume

# 4) re-evaluate every final artifact through ONNX (full 3,118 valid)
runtime_store\venv_lve_cpu\Scripts\python.exe build\tmp\enc_v3_20261201\eval_v3.py

# 5) gate evidence (PCA dimension curve on the full split)
runtime_store\venv_lve_cpu\Scripts\python.exe build\tmp\enc_v3_20261201\probe_pca_dims.py
```

`run_v3.py` launches detached workers, waits for each to record its real pid,
samples CPU/RAM every 20 s into `util.jsonl`, and stops everything if total RAM
exceeds `--max-ram-gb` or the wall cap is hit. Work is lost at most 100 steps.
