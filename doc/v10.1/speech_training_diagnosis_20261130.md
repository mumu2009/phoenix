# Speech training diagnosis - 2026-11-30 four-way encoder/decoder run

**Scope**: why the two speech gates failed (`speech_encoder` held-out top-1
16.33% vs a 0.40 line; `speech_decoder` MSE/zero 1.028 vs a 0.60 line) while
vision learned. CPU only, production gateway untouched (pid 30740, supervisor
pid 42352), no `compile.bat`, no git.

**Verdict (one paragraph)**: neither failure is a label, split or raw-array
space bug. The labels map identically across train/valid/test, the splits are
speaker- and path-disjoint, and the decoder's concept window and target window
are the same 16 kHz waveform samples. The defects are (1) a **data-pipeline
choice**: both workers trained on the *first* 1 s of utterances whose mean
duration is 2.4 s, which throws away the informative part of the command; and
(2) a **representation-space mismatch**: the decoder was trained to invert a
concept produced by the *legacy deployed* encoder, whose 128-d output has no
linearly recoverable waveform information (ridge MSE/zero = 1.007; the
matched deployed decoder itself only reaches 0.939), so the small decoder
correctly collapses to the conditional mean (ratio 1.028). The 0.40/0.60 gates
were then written against "~0.9 supervised" and "R^2>=0.40" literature figures
that no artifact in this family (the deployed encoder scores 3-5% on intent,
i.e. chance) reaches. A bounded rerun fixed the crop (encoder 16.33% -> 27.75%
on the same 1,200-row slice, 22.93% on the full 3,118-row valid split) and
showed the representation fix works at the concept level (ridge 1.076 -> 0.856
with a 200-step joint autoencoder) but a 200-step decoder is far from
converged (1.037), so 0.60 remains unproven for a converged joint codec. The
evidence-based gate recommendation is in section 7.

---

## 1. Audit table - data, labels, splits, contracts

Read-only audit scripts live next to the run:
`build/tmp/enc_train_20261130/{audit_data.py,audit_labels.py,feat_mel.py,
probe_intent.py,probe_decoder_space.py,probe_pca_bound.py,probe_baselines.py}`.
Raw numbers: `audit_data.json`, `audit_labels.json`, `probe_*.json` in the same
directory.

| Check | Result | Evidence |
|---|---|---|
| FSC train split | 23,132 utterances, 77 speakers, 31 intents | `audit_data.json` |
| FSC valid split | 3,118 utterances, 10 speakers, 31 intents | `audit_data.json` |
| FSC test split | 3,793 utterances, 10 speakers, 31 intents | `audit_data.json` |
| Intent mapping train vs valid vs test | **identical** (same sorted `action\|object\|location` list) | `mapping_identical_train_valid=true`, no missing key |
| Speaker-overlap train/valid | **0** | `speaker_overlap_train_valid=[]` |
| Path-overlap train/valid | **0** | `path_overlap_train_valid=0` |
| Label leakage | none found | speaker/path disjoint above; MUSAN never used for eval |
| WAV format | 16 kHz, mono, PCM_16 | `sf.info` on both splits |
| Utterance length | train mean 2.39 s (0.84-4.92), valid mean 2.00 s (1.45-3.07) | `dur_train_200`, `dur_valid_200` |
| Worker crop policy | `load_wav()` keeps the **first 16,000 samples** (1.0 s) | `enc_common.py:288-301`; the deployed contract is 1 s |
| Class balance (train) | min 342, max 2,296 (**6.7x**), majority 9.93% | `train_full` |
| Class balance (valid) | min 40, max 318, majority 10.20% | `val_full3118` |
| **Valid slice actually used** | **rows 0..1199 = only 4 of 10 valid speakers**, 31 intents, majority **10.75%** | `val_first1200` |
| Train slice used by decoder | rows 0..2999 = 12 speakers, all 31 intents | `train_first3000` |
| Encoder data reached | all 23,132 rows; 1200 steps x 128 = **153,600 samples (6.6 epochs)**; 25% MUSAN-mixed | `metrics_speech_encoder.jsonl` |
| Decoder data reached | 3,000 FSC + 600 MUSAN; 300 steps x 256 = **76,800 samples (21 epochs of the 3.6 k set)** | `metrics_speech_decoder.jsonl` |
| Encoder input | **raw waveform** `[B,1,1,16000]` float32, no mel/feature front-end | deployed + new ONNX input spec |
| Decoder input | concept `[B,128,1,1]`; output `[B,1,1,15872]` raw waveform | ONNX spec |
| Decoder concept vs target window | same first 16,000 samples; target first 15,872 of them. **No numeric space/index mismatch** | `train_speech_decoder.py:74-97,147` |
| Deployed encoder architecture | legacy 40/80/160/320 + residual convs + GAP + `Gemm` -> 128 (4.9 MB), **not** the additive `SpeechEncoderBlock` | ONNX graph dump (`onnx` nodes) |
| Deployed decoder architecture | legacy `fc 128->320x62` + 3 residual convs + 4 deconvs 320->160->80->40->1 (15 MB) | ONNX graph dump |
| New 20261130 export batch | **fixed batch 1** (`[1,1,1,16000]`), deployed is dynamic `[batch,...]` | `onnx_export_batch`, ONNX spec |
| MUSAN energy vs FSC | +2.17 dB; MUSAN contributes 31.7% of the decoder's train MSE | `probe_decoder_space.json:energy` |

**Conclusion of the audit**: no data/label/leakage defect. Two real data-pipeline
findings: the first-1 s crop (section 4.1) and the 4-speaker val slice (the
reported "chance = 3.23%" is `1/31`, not the majority baseline 10.75%).

---

## 2. What the run actually did (code path)

`build/tmp/enc_train_20261130/`:

* `train_speech_encoder.py` - FSC train, first-1 s crop, MUSAN mixed at ~20 dB
  into 25% of samples, `SpeechEncoderBlock` (4 x [Conv(1x4,s4)+BN+ReLU] ->
  GAP -> 128-d), linear head, CE (label smoothing 0.05), AdamW lr 3e-3,
  cosine, batch 128, 1200 steps, seed 20261130.
* `train_speech_decoder.py` - freezes `additive_jepa/speech_encoder/best.onnx`
  (the **deployed legacy** encoder), precomputes 128-d concepts for 3,000 FSC
  + 600 MUSAN first-1 s windows, then trains `SpeechDecoderBlock`
  (fc 128->16x62, 4 deconvs -> 15,872 samples) with MSE, batch 256,
  300 steps.
* Held-out: encoder on `valid_data.csv` rows 0..1199 (first-1 s); decoder on
  rows 0..399 (first-1 s).

The encoder block is a **bag of 16 ms features**: after four stride-4 1-D
convolutions each output frame sees 256 raw samples, and `AdaptiveAvgPool2d`
discards time order. That is the architecture, unchanged from
`tools/additive_jepa.py:70-103`.

---

## 3. Sanity probes

### 3.1 Speech encoder is above chance but only just above the majority class

| Probe | Value |
|---|---|
| Reported held-out top-1 (first-1200, first crop) | **16.33%** |
| Reproduced from `checkpoint.pt` (torch) | 16.33% |
| Reproduced from `best.onnx` + head (parity max abs diff 7.8e-6) | 16.33% |
| Random-init same architecture | **1.17%** (top-5 12.1%) |
| Majority-class predictor on the exact 1,200 rows | **10.75%** |
| Majority-class predictor on the full 3,118 valid rows | 10.20% |
| Trained model on the **full 3,118** valid (first crop) | 15.11% |
| Trained model on the full 3,118 valid (centre crop) | 15.49% |
| Trained model top-5 (first-1200) | 56.58% |
| Per-class recall | class 30 (`increase\|volume\|none`) 0.55; 11 classes exactly 0.0 |
| Predicted-class histogram | 483/1,200 predictions are class 30; 86 are class 24 |

So 16.33% is **above chance (3.23%) but only 1.52x the majority-class
baseline (10.75%)**; the model is mostly a majority-class detector plus a few
learned classes. It did learn something (random init 1.17%, CE 3.43 -> 2.70),
but the reported "5x chance" framing is misleading.

### 3.2 Deployed (legacy) encoder is *worse* than the newly trained one

| Encoder | Ridge probe top-1 | Nearest-centroid top-1 | Cosine-centroid top-1 | Concept cross-sample cosine |
|---|---|---|---|---|
| Deployed `speech_encoder/best.onnx` | **3.25%** | 5.17% | 5.25% | 0.765 |
| New 20261130 block (128-d, no head) | 2.50% | 12.58% | 12.33% | 0.806 |

Both linear probes are at chance. The newly trained *head* reaches 16.33%; the
deployed artifact reaches at most ~5%. **Training did not regress the deployed
encoder - the deployed encoder is not an intent classifier at all.** The
held-out protocol is therefore not "wrong" in the sense of hiding a better
model; the gate was simply set against a model class that does not exist here.

### 3.3 Decoder: the "learned nothing" failure is real and measurable

Trained on the deployed encoder's frozen concepts and evaluated on the same
400 valid clips the worker used:

| Predictor on the same val concepts (400 clips, centre/first-1 s as noted) | MSE/zero | R^2 | pred std |
|---|---|---|---|
| Zero predictor (baseline) | 1.000 | 0 | 0 |
| Constant predictor (train mean waveform) | 1.001 | -0.001 | - |
| **v1 trained decoder (20261130)** | **1.028** | **-0.028** | 0.0165 |
| Deployed decoder (same concepts) | 0.939 | 0.061 | 0.0218 |
| Ridge regression concept -> waveform | **1.007** | -0.007 | - |
| Nearest-training-concept waveform copy | 1.727 | -0.727 | - |
| PCA-128 of the *same waveforms* (learned linear 128-d code) | **0.713** | **0.287** | - |
| PCA-32 / PCA-256 (reference) | 0.833 / 0.631 | 0.167 / 0.369 | - |
| Target standard deviation | - | - | 0.0966 |

Two decisive facts:

1. **The frozen concept has no linearly recoverable waveform information.**
   Ridge from the deployed concept to the waveform is 1.007 on held-out, i.e.
   zero predictor. The 200-sample cross-sample cosine is 0.78 (all clips point
   almost the same way). The v1 decoder cannot even reduce MSE on its *own
   training rows* (1.023), so this is not overfitting or a learning-rate bug:
   the input simply does not contain the output.
2. **The 128-d budget is not the constraint.** A *learned* 128-d linear code
   (PCA of the same utterances) reconstructs at 0.713 held-out (42.7% train
   variance). So the representation, not the dimension, is the defect.

Not the cause:

* Numeric/window misalignment: concept and target both come from the same
  first-1 s window (16,000 vs 15,872 samples); shapes, dtype, rate all match.
* MUSAN energy mixture: MUSAN is only +2.17 dB and the constant-predictor
  ratio is 1.0005 whether trained on FSC only or on the mixture; the v1 run
  without MUSAN (20261127, FSC only) also got 1.011.
* Decoder capacity alone: the deployed decoder is ~23x larger (15 MB vs
  0.66 MB) and still only reaches 0.939 with the same concept.

---

## 4. Root cause

### 4.1 Encoder: gate calibrated for a different model + a lossy crop

The gate 0.40 is justified in `prereg.json` as "~12x chance and below the ~0.9
supervised baseline". That baseline is for a mel-spectrogram CNN / acoustic
model over whole utterances. The actual trainable object is a 100 k-parameter
raw-waveform block whose temporal receptive field is 16 ms and whose global
average pooling removes word order. The deployed artifact from the same
"speech_encoder" slot scores 3-5% (chance) on the same task.

The crop is a second, independent defect. FSC utterances average 2.4 s; both
workers kept only the first 1.0 s. A simple bag-of-frames log-mel
mean+std feature with LinearSVC, evaluated on the full 3,118-row valid split:

| Crop policy | LinearSVC top-1 | RBF-SVM (8 k train) | Nearest centroid |
|---|---|---|---|
| **first 1 s (what the run did)** | **11.03%** | 8.31% | 6.51% |
| **centre 1 s** | **16.90%** | 17.00% | 12.44% |
| full utterance | 14.66% | 12.89% | 9.91% |

The crop alone is worth ~+5.9 points for a simple classifier; on the block it
is worth **+9.0 points on the original 1,200-row slice and +7.4 points on the
full 3,118-row split** (section 6). Majority is 10.2-10.8%, so a first-1 s
classifier is essentially at the majority baseline.

### 4.2 Decoder: representation-space mismatch, not a numeric space mismatch

The decoder's target and the frozen concept are both raw 16 kHz waveforms, so
there is no array-space bug. But the *concept* was produced by a legacy
encoder that was never trained to preserve waveform detail. Its 128-d output is
nearly the same vector for every clip (cos 0.78; ridge -> waveform 1.007), so a
decoder trained on it can only output the conditional mean. MSE/zero ~1.0 is
the mathematically correct outcome, not a broken training loop. The 0.60 gate
assumed the concept was an information-preserving code (as it would be for a
jointly-trained autoencoder); it is not.

---

## 5. Gate audit

| Gate | Pass line | Deployed artifact | Best simple baseline (this audit) | Verdict |
|---|---|---|---|---|
| Speech encoder top-1 | 0.40 | 0.032-0.052 (chance) | **0.169** (centre-1 s log-mel + LinearSVC, full valid) | 0.40 is 2.4x the best simple baseline and 8-12x the deployed artifact |
| Speech decoder MSE/zero | 0.60 | **0.939** (deployed pair) | 0.713 (PCA-128 learned linear code) | 0.60 is below every available artifact except a learned code; unreachable with the frozen legacy concept |

The decoder gate is *not* absurd in principle: a 128-d learned code reaches
0.713, so an autoencoder-style pair could plausibly approach 0.60-0.75. What
was absurd was applying it to a decoder whose concept came from a
non-reconstruction encoder.

---

## 6. Fix and bounded rerun

### 6.1 Fixes applied

1. **Data pipeline (both speech workers)**: train on a **random 1-s window** of
   each utterance and evaluate on the **centre 1-s window**. This keeps the
   deployed 16,000-sample contract while no longer discarding the command.
2. **Representation space (decoder)**: a frozen classification concept cannot
   be fixed by the decoder alone. Two reconstruction-aware variants were tried:
   (a) an auxiliary decoder inside the encoder worker (CE + 1.0 x normalised
   recon MSE). It did **not** converge in the bounded window: `aux_recon`
   stayed at 1.000 for 200 steps (the first attempt additionally starved the
   gradient by scaling the last deconv layer by 1e-2; removing that did not
   make it converge in 200 steps), so that run was stopped; and (b) a 200-step
   **joint autoencoder** (encoder initialised from the crop-fixed classifier,
   encoder+decoder trained on reconstruction only, 6,600 windows). Its 128-d
   concept *is* informative: ridge concept->waveform 0.856 vs 1.076 for the
   frozen classification concept.
3. **Evaluation protocol**: report on the **full 3,118-row valid split** (all
   10 held-out speakers), not the first 1,200 rows (4 speakers), and report the
   majority baseline next to every top-1.

The architecture and `additive_jepa` state-dict layout are unchanged, so the
artifacts remain loadable by `AdditiveResidualModel.from_checkpoint`.

Scripts: `build/tmp/enc_fix_20261130/{train_speech_encoder_v2.py,
train_speech_decoder_v2.py, probe_joint_ae.py, probe_frozen_v2_ridge.py,
probe_v2_eval.py, run_fix_workers.py}`.
Outputs that exist:
`runtime_store/models/additive_jepa/speech_encoder/20261130_cropcenter`
(complete crop-fix encoder, the delivered fix);
`.../speech_decoder/20261130_ae_probe` (200-step joint-AE probe).
The auxiliary-recon encoder (`.../speech_encoder/20261130_fix`) and the
frozen-concept decoder (`.../speech_decoder/20261130_frozen_probe`) were
stopped and are incomplete; their partial logs are kept for the record.

### 6.2 Rerun results

**Encoder v2 (crop fix: random 1-s train window, centre 1-s eval; 1,200 steps,
batch 128, full 3,118-row valid split).**

| Metric | v1 (20261130) | v2 crop-fixed |
|---|---|---|
| held-out top-1, centre 1-s, **full 3,118** | 15.49% | **22.93%** (best ckpt, step 900) |
| held-out top-1, centre 1-s, first 1,200 | 18.75% | **27.75%** |
| held-out top-1, first 1-s, full 3,118 (original protocol) | 15.11% | 12.70% |
| held-out top-1, first 1-s, first 1,200 (**the reported 16.33%**) | **16.33%** | 13.67% |
| majority baseline | 10.20% / 10.75% | 10.20% / 10.75% |
| best simple baseline (centre mel + LinearSVC) | - | 16.90% |
| random-init model | 1.17% | - |

The v2 model was trained on random windows, so it is deliberately not tuned
for the first-1 s protocol; on the protocol it was trained for it gains
**+7.44 points** on the full split and **+9.00 points** on the original
1,200-row slice. A trainer bookkeeping bug printed 23.41% as the "final"
number by pairing the step-900 block with the step-1200 head; the checkpoint's
own evaluation is 22.93%, which is the number recorded in
`20261130_cropcenter/metrics.json` (`final.note`).

**Decoder v2 (bounded, 200-300 steps).** The metric is reconstruction MSE /
zero baseline on held-out FSC, centre 1-s window.

| Concept source | concept -> waveform **ridge** | trained conv decoder |
|---|---|---|
| deployed legacy encoder (frozen, v1) | 1.007 | **1.028** (v1, 300 steps) |
| crop-fixed classifier (frozen) | **1.076** (cos 0.792) | not completed* |
| joint reconstruction-trained encoder (200 steps) | **0.856** | 1.037 (under-trained) |
| PCA-128 learned linear code (reference bound) | 0.713 | - |
| deployed matched decoder | - | 0.939 |

\*The frozen-concept decoder v2 run spent >11 min in concept pre-computation
because the 20261130 ONNX exports are **batch-1**, so 7,400 single-sample
encoder calls were needed; it was stopped rather than spend the bounded budget
on a known-negative result. The v1 run (1.028) already measures that exact
protocol. `probe_frozen_v2_ridge.py` gives the frozen crop-fixed concept's
ridge (1.076) without the slow ONNX path.

**What the rerun establishes**

1. The crop is a real, large defect: fixing it moves the encoder from 16.33%
   to 27.75% on the same 1,200-row slice (and 15.49% -> 22.93% on the full
   split), i.e. the speech worker was mostly trained on the wrong part of the
   utterance.
2. The decoder's information ceiling is the concept, not the decoder. A
   classification concept (legacy or crop-fixed) has ridge ~1.0-1.08; a
   concept trained for reconstruction has ridge 0.856. The decoder gate could
   not be met because the concept was never trained to preserve the waveform.
3. A 200-step joint autoencoder is not enough to converge the decoder itself
   (1.037); the concept fix is necessary but the decoder needs a longer,
   larger (first >= 32) joint run. That is outside this bounded rerun.
4. The 0.40 / 0.60 gates are not met by the bounded rerun. Under the
   evidence-based gates in section 7 the encoder passes; the decoder needs the
   follow-up joint run.

---

## 7. Gate recommendation (evidence-based)

**Speech encoder - replace 0.40 with 0.20** (full 3,118-row FSC valid split,
centre 1-s window):

| Reference | Value |
|---|---|
| majority-class predictor | 10.20% |
| deployed `speech_encoder/best.onnx` (ridge/centroid probe) | 3.2-5.2% (chance) |
| best simple bag-of-frames baseline (log-mel mean+std + LinearSVC) | 16.90% |
| v1 block (first-1 s) on the original slice | 16.33% |
| **v2 crop-fixed block** | **22.93%** |
| v1 block on the full split | 15.49% |

0.20 is ~2x the majority baseline and above the best simple baseline; the v2
result passes it with 2.9 points of margin. 0.40 is 2.4x the best simple
baseline and 8-12x the deployed artifact; it is only defensible if the encoder
is re-scoped to a temporal/spectral architecture (mel front-end or sequence
model). The additive_jepa `SpeechEncoderBlock` has a 16 ms receptive field and
global average pooling, so it cannot see word order; expecting 0.40 from it is
a category error. **State this explicitly rather than tuning the training loop
against an impossible line.**

**Speech decoder - two protocols, two gates:**

1. **Frozen-concept protocol (current design):** replace 0.60 with **<= 0.90**.
   The deployed matched pair scores 0.939, the best frozen classification
   concept scores 1.076, and the legacy concept scores 1.007 - no frozen
   classification concept can do better than a constant predictor. 0.90 means
   "beat the deployed pair by ~4%", which is the only honest bar for this
   protocol. v1 (1.028) and the frozen crop-fixed concept (1.076) both **fail**
   this relaxed gate; they are not decoders, they are conditional-mean
   predictors.
2. **Reconstruction-aware (joint) protocol:** keep **<= 0.60** as the target,
   but only with: (a) encoder and decoder trained together (or the encoder
   trained with a reconstruction loss, as in the auxiliary-decoder variant),
   (b) >= 1,000 joint steps, (c) a decoder with `first >= 32`. Evidence that
   0.60 is plausible on this protocol: a 128-d PCA linear code of the same
   utterances reaches 0.713, and the 200-step joint concept reaches a ridge of
   0.856 (vs 1.076 frozen). The bounded 200-step conv decoder (1.037) is not a
   valid attempt at 0.60 and should not be read as one.

**Bottom line on the original gates:** both were unrealistic as written.
0.40 assumed a mel-spectrogram model; 0.60 assumed an information-preserving
concept. Neither matches the artifacts the workers actually trained. The
encoder is fixable within the block (crop fix, 0.20 gate); the decoder needs
the concept trained for reconstruction and a longer joint run before 0.60 can
be judged.

---

## 8. Caveats and reproduction

* The rerun is **bounded** (1,200 encoder steps; a 200-step joint-AE decoder
  probe, not a full decoder run) and CPU only; it is a direction/attribution
  check, not a converged training run.
* The 1200-row slice used by the original run is 4 of 10 valid speakers. All
  new numbers use the full 3,118-row valid split; the original 16.33% is
  reproduced exactly on its own slice.
* The 20261130 `best.onnx` exports are **batch-1** (`torch.onnx.export` with a
  batch-1 dummy). The deployed ONNX files are dynamic-batch. Production decodes
  one clip at a time, so this is not exercised today, but it is a deployment
  caveat for any batched path.
* The `additive_jepa` checkpoint wrapper records `block_config={}`; a
  non-default `first` for the decoder would not round-trip through
  `from_checkpoint`. The rerun keeps `first=16` (the default).
* Nothing outside `build/tmp/enc_fix_20261130/`,
  `runtime_store/models/additive_jepa/*/20261130*` and this document was
  written. Production pids were never signalled.

Commands:

```powershell
# audits
runtime_store\venv_lve_cpu\Scripts\python.exe build\tmp\enc_train_20261130\audit_data.py
runtime_store\venv_lve_cpu\Scripts\python.exe build\tmp\enc_train_20261130\probe_intent.py
runtime_store\venv_lve_cpu\Scripts\python.exe build\tmp\enc_train_20261130\probe_decoder_space.py
runtime_store\venv_lve_cpu\Scripts\python.exe build\tmp\enc_train_20261130\probe_pca_bound.py
runtime_store\venv_lve_cpu\Scripts\python.exe build\tmp\enc_train_20261130\probe_baselines.py
# rerun (encoder crop fix)
runtime_store\venv_lve_cpu\Scripts\python.exe build\tmp\enc_fix_20261130\run_fix_workers.py enc
# decoder representation probe (joint autoencoder, 200 steps)
runtime_store\venv_lve_cpu\Scripts\python.exe build\tmp\enc_fix_20261130\probe_joint_ae.py --max-steps 200
# corridor checks
runtime_store\venv_lve_cpu\Scripts\python.exe build\tmp\enc_fix_20261130\probe_v2_eval.py
runtime_store\venv_lve_cpu\Scripts\python.exe build\tmp\enc_fix_20261130\probe_frozen_v2_ridge.py
```
