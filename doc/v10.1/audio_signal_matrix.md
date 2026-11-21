# Audio Signal Matrix — audit, fixes, understanding measurements

Status: **revised 2026-11-21** (corrected architecture, §A) — the 2026-11-19 18:14–18:45 measurements below are retained as prior front-end evidence on the live tree
`E:\079\v6.0Alixander\phoenix`. The previous owner of `tools/audio_signal_matrix.py`
died mid-task (its run log shows it completed `qwen/clean` + `qwen/noise10` and then
stopped, losing all inference). This round audits that script, fixes its bugs, and runs
the U1–U4 understanding measurements on the local FSC corpus. CPU-only (GPU left to the
live stack); gateway pid 17376 (:5097) and the 3 llama-servers were not touched
(health 200 before/after); no compile.bat, no git, live model dirs read-only.

Vocabulary follows `doc/v10.1/io_signal_matrix_design.md`: the representation is a
**signal matrix**; the audio contract is **one 4096-d unit query per 40 ms frame →
`[F,4096]`**; 128 is only the projected interface view; **classification accuracy is not
the headline metric** (U1–U4 replace it).

Run dir: `runtime_store/models/audio_signal_matrix/fsc_both_20261119/`

> **REVISION 2026-11-21 — architecture corrected (read §A first).** The user corrected the
> audio architecture: the ASR model is an **external black box** (words out), and the
> prosody/emotion/intent/environment/speaker **decomposers are ours** and must be
> contract-exact per 40 ms. We do **not** force the ASR into the 4096-d signal matrix.
> §§0–8 below are retained as **prior front-end measurements/evidence** (what the Qwen
> connector and the live encoder can do), not as the accepted architecture.

## A. Corrected architecture (2026-11-21 user directive)

### A.1 Dependency chain

```
audio (16 kHz)
 ├─► ASR — EXTERNAL BLACK BOX, used as-is: audio → native vectors → WORDS
 │      (+ word timestamps). It only has to recognise speech. Its native vectors are
 │      NOT forced into our signal-matrix space.
 │        └─► normal path: word → token / signal path
 │
 └─► OUR DECOMPOSERS (we own them ⇒ contract-exact by construction):
        environment-sound, prosody/emotion, intent, speaker, … (N fixed by experiment)
        each emits per-40 ms records = [state_row (dims we choose)] + [meme hits]
 │
 ▼
 per-40 ms FUSED TUPLE {t_ms, asr_words[], meme_hits[], state_row}
 ├─► MEME SPACE : meme_id + weight per frame (projected to D_meme = 512 via the same
 │                hash/meme-embedding scheme the meme layer uses); lets the meme layer
 │                score which frames activated which memes.
 └─► SIGNAL MATRIX : state_row concatenated as per-frame channels (dims chosen by us).
 ▼
 base / world model
```

Why this removes adaptation hacks: the decomposers are ours, so we simply *require* their
output shape (per-40 ms, chosen dims, chosen meme ids); the ASR stays orthogonal and only
supplies words+timestamps. The earlier finding "the live encoder cannot emit 4096×40 ms"
is not a blocker — it only described the current live encoder, which this chain does not
use for the matrix.

### A.2 Exact output contracts (machine-readable; copied from the prototype manifest)

```json
// phoenix.decomposer.v1 — emitted by each of our decomposers, one record per 40 ms
{"schema":"phoenix.decomposer.v1","decomposer":"environment_sound","hop_ms":40,
 "frame_align":"frame i covers [i*40,(i+1)*40) ms",
 "frames":[{"t_ms":0,"frame_idx":0,
   "state":{"dim":8,"fields":["p_speech","p_music","p_noise","log_rms","zcr",
                              "centroid_norm","spectral_flatness","max_prob"]},
   "meme_hits":[{"meme":"meme_env_music","weight":0.93,"space":"meme"}]}]}

// phoenix.asr.v1 — external ASR wrapper, words only (+timestamps)
{"schema":"phoenix.asr.v1","model":"facebook/wav2vec2-base-960h","role":"external black box",
 "native_frame_ms":20,"timestamp_method":"CTC token spans (argmax runs), words split on '|'",
 "words":[{"text":"TURN","start_ms":120,"end_ms":340,"conf":0.97}]}
```

`dims are ours by construction`: the environment prototype fixes `state.dim = 8` and
meme space `D_meme = 512`; these are design constants we can widen per decomposer without
touching the ASR.

### A.3 Chosen ASR (smallest credible open-source, available locally)

| ASR id | licence | size / params | local? | words out | word timestamps | measured on FSC test |
|---|---|---|---|---|---|---|
| **facebook/wav2vec2-base-960h** (chosen) | **Apache-2.0** | **377,607,901 B** safetensors, 94.6 M params | ✅ already local: `runtime_store/models/audio_encoder/base_wav2vec2_base_960h/` (weights + config + tokenizer; sha256 recorded in the run manifest) | greedy CTC → words (+ per-word confidence) | **yes, derived**: CTC token spans (argmax runs on the model's native **20 ms** frames), words split on the `|` token, mapped onto the 40 ms contract grid. No external aligner needed. | **WER 0.075 mean / 0.0 median / 86.7 % exact-match** over 30 official FSC test clips; 10 dB mixed clip WER **0.0** |
| whisper-small | MIT | ~967 MB | ❌ not local (would need a download; ModelScope/hf-mirror) | words | native timestamps via cross-attention DTW (needs a forced aligner/timestamp lib) | not run (local wav2vec2 already sufficient) |
| paraformer-zh (ModelScope `iic`) | Apache-2.0 | ~1 GB | ❌ not local | Chinese words | native timestamps | not suitable: Chinese ASR, FSC is English |

The ASR is used strictly as a **black box**: its native vectors are not used or forced into
our matrix; only words + word timestamps leave the box. The 20 ms CTC frame grid is
resampled to the 40 ms contract grid by word-span overlap (a word is active on frame *i* if
`[i*40,(i+1)*40)` intersects its span).

### A.4 Environment-sound decomposer — first of ours, end-to-end

Trained by us on **local MUSAN** (speech/music/noise directory labels); per-frame features
= 32 log-mels + log-RMS, ZCR, spectral centroid, spectral flatness at 40 ms; multinomial
logistic regression; **file-disjoint** train/held-out split.

| item | value |
|---|---|
| data | **MUSAN (local)**: 2,037 wav files, **11.73 GB**; directory labels speech **426** / music **660** / noise **930** |
| split | file-disjoint: 720 train files → **28,414 frames**; 180 held-out files → **7,079 frames** |
| model | multinomial logistic regression on 36 features/frame (32 log-mels + log-RMS, ZCR, centroid, flatness) |
| held-out frame accuracy | **0.625** (chance 0.333); per-class errors concentrate speech↔music (music with vocals) |
| output contract | `state.dim = 8` (p_speech, p_music, p_noise, log_rms, zcr, centroid_norm, flatness, max_prob) + `meme_hits` over 3 meme ids (`meme_env_{speech,music,noise}`, threshold 0.35) + `D_meme = 512` projection |
| runtime | full prototype **65.8 s CPU** (30-clip ASR WER + 900-file decomposer training + 4 demo clips) |

The decomposer is trained entirely **by us**, so its output shape/dims are fixed by
construction rather than adapted to the ASR; the ASR never sees it.

### A.5 Fused stream on real clips (words × env decomposer)

| demo clip | frames | ASR word coverage | env hit coverage | mean hits/frame | distinct env memes | distinct meme patterns | non-degenerate | ASR hyp |
|---|---|---|---|---|---|---|---|---|
| FSC speech 3.16 s | 79 | 0.228 | 1.000 | 1.215 | 3 | 5 | ✅ | `TURN ON THE LIGHTS` (exact) |
| MUSAN music 3.0 s | 75 | 0.467 | 1.000 | 1.080 | 2 | 3 | ✅ | `O LALY E OLALY` (ASR hallucination on music — see limits) |
| MUSAN noise 3.0 s | 75 | 0.000 | 1.000 | 1.237 | 3 | 5 | ✅ | `` (no words, correct) |
| FSC + MUSAN noise 10 dB | 75 | 0.253 | 0.987 | 1.227 | 3 | 7 | ✅ | `TURN ON THE LIGHTS` (**WER 0.0**) |

Coverage definition: word coverage = fraction of 40 ms frames overlapped by ≥1 ASR word;
env-hit coverage = fraction of frames with ≥1 environment meme hit; "patterns" = number of
distinct per-frame meme subsets (non-degeneracy requires >1 meme and >1 pattern). The
environment stream is dense (hit on essentially every frame, 1.0–1.2 hits/frame), while the
word stream is sparse (~23 % of frames), which is exactly the expected shape of the fused
tuple: dense decomposer rows + sparse word refs.

Example fused frames (from `fused_examples.json`):

```json
{"t_ms": 0, "frame_idx": 0, "asr_words": [],
 "env_state_dim": 8,
 "env_state": [0.816, 0.088, 0.095, -6.54, 0.307, 1.27, 0.614, 0.816],
 "meme_hits": [{"meme": "meme_env_speech", "weight": 0.816, "space": "meme"}]}
{"t_ms": 800, "frame_idx": 20, "asr_words": [{"text": "TURN", "conf": 0.98}],
 "env_state_dim": 8,
 "env_state": [0.709, 0.087, 0.203, -6.54, 0.538, 1.27, 0.610, 0.709],
 "meme_hits": [{"meme": "meme_env_speech", "weight": 0.709, "space": "meme"}]}
{"t_ms": 800, "frame_idx": 20, "asr_words": [{"text": "LALY", "conf": 0.897}],
 "env_state_dim": 8,
 "env_state": [0.131, 0.737, 0.132, -2.50, 0.077, 0.222, 0.043, 0.737],
 "meme_hits": [{"meme": "meme_env_music", "weight": 0.737, "space": "meme"}]}
```
(first two from the FSC/mixed clips, third from the MUSAN music clip; full records in
`fused_examples.json`).

### A.6 Minimum extra data per decomposer

| decomposer | emits per 40 ms (our contract) | labels needed | local data available | minimum additional data | download? |
|---|---|---|---|---|---|
| **environment-sound** (prototyped) | `state.dim=8` + `meme_env_*` hits | class labels (directory labels sufficient) | ✅ MUSAN 2,037 files / **11.73 GB**, 3 classes | richer sound events/rooms: UrbanSound8K (~8.7 k clips, 10 classes, ~600 MB, CC BY-NC) + ESC-50 (2 k clips, 50 classes, ~600 MB, CC BY-NC) + real room impulse responses (~1–2 GB) | yes (ModelScope/reachable mirrors) |
| **prosody** | pitch/F0, energy, rate, jitter per 40 ms (`d≈6`), no labels needed to *emit* | **none to emit**; labels needed only to calibrate/evaluate expressiveness | ❌ no local expressive corpus | RAVDESS (24 actors × 8 emotions, ~1.5 GB A/V; audio-only ≈0.3 GB, CC BY-NC-SA 4.0) or CREMA-D (7,442 clips, 91 actors, ~2.4 GB, CC BY-NC 4.0) → ≥5 h expressive speech | yes |
| **emotion** | valence/arousal/dominance + emotion-class hits per 40 ms (`d=3..8`) | categorical emotion + VAD labels | ❌ | RAVDESS/CREMA-D as above for acted emotion; IEMOCAP (licensed, ~30 GB, agreement required) for natural conversation; minimum ≈5–10 h labelled emotional speech | yes (IEMOCAP licence needed) |
| **intent** | intent id + hits over the word-span region, frame-aligned | intent labels | ✅ FSC 30,043 utts / 31 intents / 97 speakers, **2.07 GB** (CC BY-NC 4.0) | none for a first version; optional SLURP (~70 k utts, download) for domain breadth | optional |
| **speaker** | speaker-id posterior + hits per 40 ms (`d=spk embedding`) | speaker ids | ✅ FSC has 97 speakers (77 train / 10 unseen test) | for robustness: LibriSpeech train-clean-100 (251 spk, 100 h, 6.4 GB) or VoxCeleb1 (1,251 spk; audio subset ≈7 GB) | yes |

N (the number of decomposers) is fixed **by experiment**: start with these 4
(environment, prosody, intent, speaker; emotion may be merged into prosody/affect). Each
adds its `state_row` channels to the signal matrix and its own meme ids to the meme space;
none of them is constrained by the ASR's internal representation.

### A.7 Honest limitations of this round

1. **One decomposer prototyped only** (environment-sound). Prosody, emotion, intent and
   speaker decomposers are specified but not implemented in this round.
2. **Environment decomposer is coarse**: 3 classes (speech/music/noise), held-out frame
   accuracy 0.625, MUSAN directory labels (no real room/channel labels). Its 8-d state and
   meme ids are a contract demonstration, not a trained environment model.
3. **ASR is used on clean/command speech**: WER 7.5 % mean (86.7 % exact) on FSC clean
   clips and 0.0 on the 10 dB mixed clip, but it **hallucinates words on music**
   (`O LALY E OLALY`, 47 % frame coverage) and produces nothing on pure noise. The fused
   design must therefore **gate words by the environment decomposer** (e.g., only accept
   ASR words on frames where `p_speech` is high); that gating rule is proposed here, not
   yet validated end-to-end.
4. **Fusion clock**: words are sparse (≈23 % of 40 ms frames), decomposer rows are dense;
   the tuple is intentionally heterogeneous. The base/world-model adapter that consumes it
   is not written yet (product-side seam only).
5. **Meme projection is a proxy**: `meme_env_*` ids are projected to 512-d with the
   `textToMiniEmbedding` hash scheme; the learned α matrix / `W_t,W_g` alignment remains
   C++-only (see §5 above), so these weights are not yet scored by the real meme layer.
6. **CPU-only prototype** (65.8 s including training); no real-time claim. ASR runs at
   ~1–2 s per 3 s clip on CPU.
7. **No diarization / overlapping speech handling**; FSC is single-speaker command speech,
   so conversational multi-speaker audio is untested.
8. Contracts are versioned in the prototype manifest (`contracts`) and are ours to change
   (dims/ids), but any change must be mirrored in the C++ consumer before wiring.

### A.8 Reproduce

```powershell
cd E:\079\v6.0Alixander\phoenix
runtime_store\venv_lve_cpu\Scripts\python.exe tools\audio_decomp_prototype.py `
  --run-name decomp_20261121 --asr-eval-clips 30
```

---



---

## 0. TL;DR

| Question | Answer |
|---|---|
| Does the Qwen frontend really produce a 4096-d 40 ms frame space? | **Yes, verified.** ONNX I/O `input_features[batch,128,3000] → audio_features[batch,750,4096]`; single wavs give `[F,4096] float32` at **24.7–25.1 fps** (= 40 ms/frame). |
| Does the live speech encoder produce it? | **No — it cannot.** It is a 1 s pooled 128-d concept encoder; this run measures it honestly as `[F,128]` (sliding 1 s window every 40 ms, 25 fps). A 4096-d view is only written when explicitly requested as a labelled random projection (`--live-projection random4096`, off by default). **The live speech encoder cannot produce a 4096-d frame space.** |
| U1 next-frame predictability | **Qwen matrix: YES** — 3-step rollout MSE 4.86 vs identity 13.40 / mean 8.75 (ratio 0.363, R² 0.637). Live 128-d view: weaker but present (ratio 0.594, R² 0.406). |
| U2 environment separability | Speaker identity: **partial** for Qwen (NMI 0.654 / ARI 0.198) and slightly higher for live (NMI 0.714 / ARI 0.310, n=30 caveat). Synthetic noise-condition separability: **no** for both (ARI 0.068 / 0.033). |
| U3 time-arrow | **Qwen: strong PASS** (balanced accuracy **0.967 ± 0.067**). Live: **marginal PASS** (0.583 ± 0.197, threshold 0.55). |
| U4 meme-space alignment | **Not established** (proxy only): top-1 cosine 0.085 (Qwen) / 0.069 (live) against 12 hash-based meme nodes; the learned W_t/W_g alignment and the memetic α matrix are not available offline (§5). |
| Minimum artifact for a real 4096-d text-audio teacher | **None to download** — the Qwen2-Audio connector + Whisper feature extractor are already on disk (stale tree, 2.57 GB `.data`) and verified here. A 40 ms × 4096-d encoder for the *live* path would be new work; the 1 s/128-d encoder cannot be upgraded by projection. |

---

## 1. What the two frontends actually produce (verified, not claimed)

Provenance (hashes recomputed this round; they match the dead author's
`frontends_provenance/artifacts.json` byte-for-byte):

| Artifact | Bytes | sha256 |
|---|---|---|
| `…\runtime_store\models\multimodal_enc\qwen2_audio_connector.onnx` | 2,781,377 | `6cb8871b50c37bd504ccddc692dd2800e3d4827729941e605ea105a503ba4437` |
| `…\qwen2_audio_connector.onnx.data` (Qwen2-Audio acoustic encoder + connector) | 2,568,945,664 | `90afbf803f3bbc760b9aec744913f7d45a6a8e37b505c3d3cffee2f539f8200f` |
| `…\qwen2_audio_feature_extractor\preprocessor_config.json` (WhisperFeatureExtractor, 128 mels, 30 s/3000 frames) | 329 | `7f1028d0bf0bcd528d4ffe02b6286ef0d0722e650237e0852774118cb18aa14d` |
| `runtime_store\models\additive_jepa\speech_encoder\best.onnx` (live) | 4,936,265 | `ecaadc84d50e811b4713dad6ffad151d386a4801b7ebfb393a7e74e1381695d4` |

### 1.1 `--frontend qwen` — TRUE 40 ms × 4096 frame space

ONNX session (CPU, 16 threads, load 2.8 s):
`input_features [batch,128,3000]` → `audio_features [batch,750,4096]`; 750 frames / 30 s
= 40 ms/frame. Single-wav results:

| wav | duration | matrix | dtype | frames/s |
|---|---|---|---|---|
| FSC #1 | 3.158 s | `[79, 4096]` | float32 | 25.02 |
| FSC #2 | 2.043 s | `[51, 4096]` | float32 | 24.96 |
| FSC #3 | 2.508 s | `[63, 4096]` | float32 | 25.12 |
| FSC extra A | — | `[39, 4096]` | float32 | 24.70 |
| FSC extra B | — | `[81, 4096]` | float32 | 24.92 |

**CPU cost: ~0.11 s/frame** (30 clean utterances: 189 s / 1,713 frames; 2.29 s mean
utterance → ~6.3 s compute, i.e. **~2.75× real-time**); ~6.3 s per utterance. This is
the only frontend that satisfies `multimodal_world_model.hpp:35-47`.

### 1.2 `--frontend live` — HONEST `[F,128]`, never a fake 4096

The live encoder is a **1 s pooled 128-d concept** model (`[1,1,1,16000] → [128]`). The
script slides a 1 s window every 40 ms and emits the **true `[F,128]`** frame matrix,
`true_frame_space=False`:

| wav | matrix | dtype | frames/s |
|---|---|---|---|
| FSC #1 | `[79, 128]` | float32 | 25.02 |
| FSC #3 | `[63, 128]` | float32 | 25.12 |
| FSC extra C | `[33, 128]` | float32 | 25.38 |

**CPU cost: ~1.2 ms/frame** (30 utterances × 3 conditions in ~2 s each) — ~0.03 s per
1 s of audio. `--live-projection random4096` is the only way to get a 4096-wide live
matrix; it is explicitly flagged `projection_is_qwen_space=False` and is off by default.

---

## 2. Script audit — bugs found and fixed (`tools/audio_signal_matrix.py`)

The CLI is unchanged (same flags/modes); only additive/optional behaviour was added.

| # | Bug | Evidence | Fix |
|---|---|---|---|
| 1 | **CWD-dependent paths**: `LIVE_ENC`, `FSC`, `MUSAN_NOISE`, `MEME_SERIAL`, default `--out` were relative and resolved against the process CWD; the script only worked if launched from the repo root. | Launch from `E:\079\v6.0Alixander` → `NoSuchFile: runtime_store/models/additive_jepa/speech_encoder/best.onnx`. | Added `ROOT = dirname(dirname(__file__))` + `_abs()`; all relative paths/docs resolve to the repo root. |
| 2 | **Live frontend silently faked 4096-d frames** via a random 128→4096 projection (`matrix()`), violating "do not fake frames" and the contract's honesty requirement. | Code returned `[F,4096]` for live with no per-call flag. | `LiveFrontend.matrix()` now returns the TRUE `[F,128]`; `matrix_4096()` exists only for the explicit, labelled `--live-projection random4096`; `describe()` reports `frame_dim=128, true_frame_space=False`. |
| 3 | **Single mode wrote no metadata** — no shape/dtype/space/fps/flag, so a consumer could not tell a true 4096 matrix from a projected one. | `np.savez_compressed` of `M_*` only. | Single output now includes `meta` JSON: wav, duration, and per-frontend `{true_frame_space, frame_dim, n_frames, frames_per_second, dtype, projected_4096}`, plus qwen contract assertion `[F,4096]`. |
| 4 | **Default single output written next to the wav**, polluting `runtime_store/datasets/...` (30k-file corpus dir). | `--out` default = `os.path.splitext(wav)[0] + ".matrix.npz"`. | Default output is `build/tmp/audio_signal_matrix/<name>.matrix.npz`. |
| 5 | **A crash mid-run lost all Qwen inference** (this is exactly how the previous author lost the run: log stops after `qwen/noise10`, nothing cached). | `np.save` of the cache only happened after *all* conditions + reversed pass. | Atomic incremental `_save_cache()` after every (frontend, condition) and after the reversed pass (`os.replace`); partial caches are detected and recomputed. |

Also verified: `--mode single --frontend both` works (qwen `[F,4096]` + live `[F,128]` +
metadata); reversed-waveform path (U3) is honest (no reversed cached frames); the
`np.load(...).item()` cache round-trip works; `_kmeans/_ari/_nmi` are dependency-free
(the ORT env has no sklearn).

**Remaining known limitation (not a bug):** U2 speaker clustering uses n=30 utterances
with k=10 clusters, so ARI is unstable and not comparable to a full-split study; U4 is a
proxy by construction (see §5).

---

## 3. U1–U4 understanding measurements (FSC test subset, 30 utterances / 10 unseen speakers)

Protocol: FSC official **test** split (10 unseen speakers), 3 utterances/speaker = 30
utterances (mean 2.29 s); conditions **clean / MUSAN 10 dB / MUSAN 0 dB**; time-reversal
on 16 utterances; held-out for U1 is **speaker-disjoint**; no classification accuracy is
reported as a headline. Run total 747.8 s (Qwen inference dominates).

| metric | Qwen `[F,4096]` true space | Live `[F,128]` pooled view |
|---|---|---|
| **U1** rollout MSE (3-step, PCA-64) | **4.861** | 0.00878 |
| U1 identity baseline MSE | 13.395 | 0.01478 |
| U1 mean baseline MSE | 8.746 | 0.01281 |
| U1 ratio vs identity (lower better) | **0.363** | 0.594 |
| U1 ratio vs mean | **0.556** | 0.685 |
| U1 R² vs identity | **0.637** | 0.406 |
| **U2** speaker clustering ARI / NMI (n=30, k=10) | 0.198 / 0.654 | **0.310 / 0.714** |
| **U2** noise-condition ARI / NMI (n=90, k=3) | 0.068 / 0.165 | 0.033 / 0.049 |
| **U3** time-arrow balanced accuracy (16+16, 5-fold) | **0.967 ± 0.067 (PASS)** | 0.583 ± 0.197 (marginal PASS) |
| **U4** meme proxy top-1 cosine / mean-all cosine | 0.085 / −0.003 | 0.069 / −0.010 |

Interpretation (measured, not assumed):

- **U1 — next-frame predictability: supported by the Qwen frame matrix.** The rollout
  beats both the identity and mean baselines on speaker-disjoint held-out utterances
  (ratio 0.363; R² 0.637). On the live view the signal is much weaker (ratio 0.594),
  because its frames are 1 s windows over a pooled 128-d concept — consecutive frames
  are highly redundant.
- **U2 — environment separability: partial (speaker) / absent (synthetic noise).** The
  Qwen matrix separates speakers at NMI 0.654 (ARI 0.198, small-n caveat); the live
  pooled concept is *slightly better* at speaker NMI (0.714) — expected, because a 1 s
  pooled concept is speaker/session-biased. Neither representation separates the
  synthetic clean/10 dB/0 dB conditions (ARI 0.068 / 0.033): noise mixing barely moves
  the pooled statistics versus speaker variance. This is a negative result for the
  "noise condition" probe as constructed; real room/channel conditions would be needed.
- **U3 — time-arrow: strongly supported by the Qwen frame matrix** (0.967, chance 0.5;
  five folds). The live view is only marginally above threshold (0.583 ± 0.197) because
  its 1 s pooling window blurs local time direction.
- **U4 — meme-space alignment: not established.** The proxy top-1 cosine (0.085 Qwen /
  0.069 live, 12 hash-based meme nodes) is near zero. This is *not* evidence that the
  matrix is unrelated to the meme layer: the real alignment is
  `cos(W_t·u(x), W_g·z_g)` with learned projections (`doc/math/transformer_math_proof.md:37-40`)
  and an α matrix from `memetic_existence` that are not available offline. The proxy is
  exactly what it says: a hash-space cosine.

---

## 4. Verdict — which understanding signals the CURRENT audio frontend supports

**Qwen2-Audio connector (the true `[F,4096]` @40 ms frontend, already on disk):**
- **U1 next-frame predictability — YES** (ratio 0.363, R² 0.637 vs identity).
- **U3 time-arrow — YES** (0.967 ± 0.067).
- **U2 speaker/environment separability — PARTIAL** (NMI 0.654; small-n, speaker-biased).
- **U2 noise-condition separability — NO** (ARI 0.068).
- **U4 meme alignment — NOT ESTABLISHED** (proxy only; seam §5).

**Live speech encoder (`additive_jepa/speech_encoder/best.onnx`):**
- **Cannot produce a 4096-d frame space — explicit.** It is a 1 s pooled 128-d concept
  encoder (`audio_model.cpp:1100-1139`). This run measures it honestly as `[F,128]`.
- U1 weak signal (ratio 0.594), U3 marginal (0.583), U2 speaker separability slightly
  better than Qwen at NMI level (0.714) but that is a property of pooled speaker-biased
  concepts, not of a frame space; U2 noise and U4 absent.

**Minimum artifact needed for a real 4096-d text-audio teacher:**
1. **Nothing to download.** `qwen2_audio_connector.onnx` + `.data` (2.57 GB) + the
   Whisper feature extractor are on disk (stale tree) and were verified this round:
   `[batch,128,3000] → [batch,750,4096]`, 25 fps. This is the minimum artifact for the
   true frame-space path. (Only the Qwen **LLM** would be needed for audio→text
   generation — not for the matrix.)
2. For the **live** path to get a genuine 40 ms × 4096-d space, a new encoder is
   required (a 1 s pooled 128-d model cannot be projected into that space; the random
   projection is not a substitute). That is new training work, not a missing download.
3. For **U4** to become a real measurement (not a proxy), the C++-side α matrix
   (`memetic_existence.hpp:88-114`) and the learned `W_t/W_g` projections
   (`doc/math/transformer_math_proof.md:37-40`) must be exposed to Python, or the
   alignment must run inside the C++ process.

---

## 5. U4 meme-space alignment — the exact seam (documented, no direct accessor)

There is **no Python accessor** for the memetic α/tensor space. The exact seams:

| Seam | Location | What it gives |
|---|---|---|
| α matrix (`memeId → word → mass`) | `memetic_existence.hpp:88-114` (`mappingWordAlpha(tf,df)=tf/df`, `MappingWordHit{memeId,alpha}`, `MappingMassFrom`) | the real meme-weight matrix U4 should align to |
| Node embeddings in C++ | `main_hub_parts/045_class_graphtensorbridge.inc:17-43` (`computeNodeEmbeddings(ids,512)`) → `textToMiniEmbedding(joined,512)` (`main_hub_parts/014_section_before_rng32.inc:18`) | hash-based 512-d node vectors (the scheme `tools/audio_signal_matrix.py` reproduces) |
| Serialized meme graph | `tools/phoenix_gnn_meme_serial.ps1:14-17` writes `runtime_store/gnn_meme_serial.json` (from `gnn_meme_screen.json`; journal `.jsonl`) | 12 meme groups (`id`, `words`, `seedCarrier`, `rounds`, `presentRounds`) = the offline proxy input |
| Learned alignment | `doc/math/transformer_math_proof.md:37-40` (`cos(W_t·u(x), W_g·z_g)`) | **unavailable offline** — this is why U4 here is a proxy |

The script's U4 is therefore: pooled matrix statistics → hash-projected to 512-d →
cosine against `text_to_mini_embedding` of each serialized meme group. It reproduces the
C++ `textToMiniEmbedding` scheme but **not** the trained alignment.

---

## 6. Production seam if the audio matrix path is wired (design, not implemented)

- Producer: today `AudioLocalOnnxModel::encode` (`audio_model.cpp:1100-1139`) returns one
  128-d concept after a hard dimension check + projection (`:1129-1135`). The matrix path
  needs a new producer (Qwen connector via a python bridge, like
  `tools/local_onnx_runner.py`) returning `[F,4096]` and a pooling/128 view.
- Contract: `multimodal_world_model.hpp:35-47` (one 4096-d unit query per 40 ms frame;
  mean query = summary); consumer side already exists (`main_hub_parts/116_section_tail.inc:508-521`,
  `inference_unit_pipeline.hpp:114-137`), per `doc/v10.1/io_signal_matrix_design.md`.
- The 128 hard constraint and the projection in `audio_model.cpp:1129-1135` must become
  "matrix → pool/project", not "reject if dim ≠ 128".
- Cost decision: Qwen matrix at **0.11 s/frame** is ~2.75× real-time on this CPU; it must
  be a batched/async subprocess (or GPU) path, never inline per bridge call. The live
  128-d view is ~1.2 ms/frame and can stay inline.

---

## 7. Reproduce

```powershell
cd E:\079\v6.0Alixander\phoenix
$py = "runtime_store\venvs\vision-cu111\Scripts\python.exe"
# single (honest metadata; qwen true [F,4096], live true [F,128]):
& $py tools\audio_signal_matrix.py --mode single --frontend both --wav <fsc.wav> --out build\tmp\x.npz
# full U1-U4 (≈12.5 min CPU):
& $py tools\audio_signal_matrix.py --mode metrics --frontend both --n-per-speaker 3 --rev-n 16 `
    --threads 16 --out-dir runtime_store/models/audio_signal_matrix --run-name fsc_both_20261119
```

Artifacts in `runtime_store/models/audio_signal_matrix/fsc_both_20261119/`:
`manifest.json` (frontends, honesty flags, U1–U4, limitations), `fsc_subset_stats.npz`,
`matrices.pkl.npy` (88 MB, incremental cache: 90 matrices × clean/10 dB/0 dB + reversed).

## 8. Limitations (honest)

1. FSC subset is small (30 utterances / 10 speakers) — U1/U2/U3 are indicative; k=10 on
   n=30 makes speaker ARI unstable (the previous run used n=20 and died before metrics).
2. U2 noise conditions are synthetic MUSAN mixes, not real rooms/channels.
3. U4 is a hash-space proxy; the real α matrix / learned alignment is C++-only (§5).
4. Qwen frontend is 2.75× real-time on CPU; not an inline path without batching/GPU.
5. The live frontend's higher speaker NMI is a property of 1 s pooled concepts and does
   not turn it into a 4096-d frame space.
