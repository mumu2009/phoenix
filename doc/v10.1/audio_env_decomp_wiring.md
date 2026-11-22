# v10.1 audio environment-sound decomposer → C++ pipeline (wiring + verification)

Status: **implemented behind `io.decomp.audioEnv.enabled=false` (default), verified in
isolation on the known audio eval set.** Executed 2026-11-22 ~09:45–10:30 (+08:00) on the
live host.

Constraints honoured: gateway `:5096` and the llama-servers were **not** started/stopped;
`compile.bat` / `compile_next.bat` were **not** run; no git commit/branch/push; no
`config/phoenix.json` edit; live model dirs read-only. All builds are sidecar binaries with
unique names under `build/tmp/audio_env_probe_20261122/`; the only new runtime artifacts are
a new model directory `runtime_store/models/audio_decomp/env_cpp_20261122/` (weights +
eval manifest) and probe JSON/logs under `build/tmp/`.

Companion evidence: `doc/v10.1/audio_signal_matrix.md` §A (corrected architecture),
`doc/v10.1/audio_training_data.md` §10, `tools/audio_decomp_prototype.py` (Python prototype,
held-out frame accuracy **0.6248057635259218** over 7079 frames),
`doc/v10.1/io_decomposition_design.md` §2–§3 (extractor + fusion contract).

---

## 1. Wiring decision: **(b) port the classifier to C++**, not the Python bridge

| option | cost | verdict |
|---|---|---|
| (a) extend `tools/matrix_service.py` (persistent service) with an env-sound op | new protocol op + per-unit artifact JSON + a C++ reader/async tick + a torch/sklearn process at runtime; per-40 ms rows only land on a *later* tick (the io.matrix path is asynchronous by design) | rejected |
| (b) port the classifier to C++ | the model is **183 floats** (mean 36 + scale 36 + coef 3×36 + intercept 3 = 732 B) on 36 hand-computed features; front-end = 640-pt Hann frame, 32-mel filterbank, 4 scene stats; no ML runtime, no process | **chosen** |

Why (b) is correct, not just cheaper:

1. **Same-tick rows.** `SemanticUnit::unitQuerySequence` must be filled before
   `semanticUnitToUnitQuery()` runs for that unit. `io.matrix.*` is asynchronous and needs a
   later tick; the decomposer at 40 ms is cheap enough to run inline (measured
   **0.1956 ms/frame**, 0.49 % of real time, §Cost).
2. **Word gating needs the frames in-process** (`suppress ASR words on non-speech frames`).
3. **No silent numeric drift:** the port is verified frame-by-frame against the Python
   prototype's own held-out predictions (§3.1), so (b) inherits the prototype's measured
   accuracy rather than re-deriving an unverified number.
4. The Python prototype stays the training/evidence tool; the C++ side consumes only the
   exported weights (`tools/audio_env_decomp_export.py`).

## 2. What was implemented

### 2.1 Contract (exactly `doc/v10.1/audio_signal_matrix.md` §A.2)

| item | value |
|---|---|
| extractor id / modality | `env-audio/1` / `audio` (implements `phoenix::memetic::IExtractor`) |
| hop | **40 ms**, frame `i` covers `[i*40, (i+1)*40)` ms, 16 kHz mono |
| state row | `dim 8`: `p_speech, p_music, p_noise, log_rms, zcr, centroid_norm, flatness, max_prob` |
| signal-matrix row | **width 4096** (`io.decomp.audioEnv.rowDim`), one row per 40 ms frame; state in canonical channels `0..7`, **zero padding** elsewhere — no fabricated channel energy (the contract's meme projection is the 512-d meme space, carried by hits) |
| meme hits | `meme_env_{speech,music,noise}` for `p(class) ≥ 0.35`, `weight` renormalised to a partition of unity (`Σw ≤ 1`), `confidence = p(class)` (calibrated softmax posterior), `span = frame index`, `extractorId = env-audio/1` |
| fusion | unit-level union through `fuseMemeSets()` (union in meme space, per-extractor PoU, same-source max) when the unit already has hits from another extractor |
| word gating | per word when ASR timestamps exist (`mean env p_speech` over the word span ≥ `io.decomp.audioEnv.gateMinSpeech`, default 0.50); utterance-level test when only a transcript exists |

### 2.2 Flags (all default OFF; no `config/phoenix.json` change)

| key | default | env |
|---|---|---|
| `io.decomp.audioEnv.enabled` | `false` | `AI_IO_DECOMP_AUDIOENV_ENABLED` |
| `io.decomp.audioEnv.model` | `runtime_store/models/audio_decomp/env_cpp_20261122/env_decomposer.v1.json` | `AI_IO_DECOMP_AUDIOENV_MODEL` |
| `io.decomp.audioEnv.hopMs` | `40` | `AI_IO_DECOMP_AUDIOENV_HOP_MS` |
| `io.decomp.audioEnv.rowDim` | `4096` | `AI_IO_DECOMP_AUDIOENV_ROW_DIM` |
| `io.decomp.audioEnv.memeThreshold` | `0.35` | `AI_IO_DECOMP_AUDIOENV_MEME_THRESHOLD` |
| `io.decomp.audioEnv.maxRows` | `0` (all frames) | `AI_IO_DECOMP_AUDIOENV_MAX_ROWS` |
| `io.decomp.audioEnv.gateWords` | `true` | `AI_IO_DECOMP_AUDIOENV_GATE_WORDS` |
| `io.decomp.audioEnv.gateMinSpeech` | `0.50` | `AI_IO_DECOMP_AUDIOENV_GATE_MIN_SPEECH` |

Because the umbrella flag is off, every call site is a no-op: the product block is not
entered, the extractor is not registered, and no metadata key is written (the harness pins
this: *flag off ⇒ no rows, no meme set, no metadata keys*).

### 2.3 Where it is wired

* `MixedModalConceptBridge::encode()` — after the meme-producer block, before
  `gConceptMatrix.addOrUpdate`: audio payload → rows (`unitQuerySequence`, only when nothing
  else produced rows, so `io.matrix.*` wins) → `unit.memeSet` (fused) → transcript /
  `asrWords` rewritten by the gate. ASR words are read from `packet.metadata["asrWords"]`
  (JSON string or object: `phoenix.asr.v1` `words[]` or Vosk `result[]`).
* `MemeProducerService::configure()` — registers `env-audio/1` in the existing
  `ExtractorRegistry` (IExtractor contract stays live: `list/find/extract`). It is
  deliberately **not** an `IMemeProducer`: it consumes raw PCM, not a pooled matrix view.
* `semanticUnitToUnitQuery()` (116) needs no change: non-empty `unitQuerySequence` already
  wins and is handed to `unitQueryFromRows(rows, "audio")` — i.e. the `[F,4096]` rows are the
  unit query, not forced through 128-d.

## 3. Verification (isolated: no gateway, no ASR, no production config)

Two sidecar binaries (`build/tmp/audio_env_probe_20261122/`):

* `audio_env_probe_20261122.exe` — the eval harness (`tools/audio_env_decomp_probe.cpp`):
  held-out frame accuracy, `[F,4096]` rows, meme-set coverage/dominance, fused-tuple
  non-degeneracy, `IExtractor`/registry, word gating (+ threshold sweep).
* `audio_env_unit_harness_20261122.exe` — the **product seam** harness
  (`tools/audio_env_unit_harness.cpp`) calling the very function the product calls
  (`applyAudioEnvToUnit`, 87/87 checks green): rows/`rowDim`, `io.matrix` precedence,
  `fuseMemeSets` union, per-word gate, flag-off no-op, garbage-payload fail-open.

### 3.1 Held-out frame accuracy — reproduced exactly, not "close"

Eval set: the prototype's own MUSAN file-disjoint split (seed 20261121, 720 train / 180
held-out files), 40 evenly spaced frames per file, files capped at 30 s exactly as the
prototype does. The C++ decomposer's held-out predictions are compared to the reference
predictions exported from the prototype.

| metric | C++ | Python prototype |
|---|---|---|
| held-out files / frames | 180 / 7079 | 180 / 7079 |
| **frame accuracy** | **0.6248057635259218** | 0.6248057635259218 |
| correct frames | 4423 | 4423 |
| absolute delta | +0.0 | — |
| argmax agreement (all frames) | **1.0** (7079/7079) | — |
| max \|Δp\| over the 7079×3 posteriors | 0.0003408193588256836 | — (float32 BLAS accumulation) |
| chance | 0.3333333333333333 | 0.3333333333333333 |

Confusion (true \\ pred, order speech/music/noise):
`[[1717, 417, 546], [342, 1529, 729], [152, 470, 1177]]` — identical to the prototype.

Frame-0 state vectors also match the prototype's `fused_examples.json` to 3 decimals, e.g.
FSC speech `[0.81631, 0.08844, 0.09524, −6.53787, 0.30673, 1.27025, 0.61429, 0.81631]` vs
`[0.816, 0.088, 0.095, −6.538, 0.307, 1.27, 0.614, 0.816]`.

### 3.2 Meme-set coverage / dominance on audio (no rounding)

`dominance(X)` = fraction of 40 ms frames whose argmax env class is the clip's expected class.

| clip | frames | rows×dim | hit coverage | mean hits/frame | max hits/frame | distinct patterns | dominance(expected) | top-class counts |
|---|---|---|---|---|---|---|---|---|
| FSC speech (3.12 s) | 78 | 78×4096 | 1.0 | 1.2179487179487178 | 2 | 7 | 0.1282051282051282 (speech) | music 20 / noise 48 / speech 10 |
| MUSAN music 3 s | 75 | 75×4096 | 1.0 | 1.08 | 2 | 4 | 0.6666666666666666 (music) | music 50 / noise 0 / speech 25 |
| MUSAN noise 3 s | 75 | 75×4096 | 0.9866666666666667 | 1.2266666666666666 | 2 | 7 | 0.2666666666666666 (noise) | music 10 / noise 20 / speech 45 |
| FSC + noise 10 dB | 75 | 75×4096 | 0.9866666666666667 | 1.2133333333333334 | 2 | 8 | 0.4933333333333334 (speech) | music 16 / noise 22 / speech 37 |

Reading, honestly: the streams are **dense** (hit coverage ≈ 1.0, 1.08–1.23 hits/frame), which
is the expected shape (dense decomposer rows + sparse words). The *accuracy* is the MUSAN
number 0.6248 — class separation is coarse (speech↔music confusion is where the errors are:
music-with-vocals is scored "speech"), and the FSC command clip is *not* speech-dominant for
this classifier (only 12.8 % of frames) even though it is clean speech. This is the
prototype's own behaviour, now reproducible in C++; it is a property of the MUSAN-trained
3-class model, not of the wiring.

Clip-level unit sets (what the `SemanticUnit` carries) always contain all three memes
(`unitSetTop = meme_env_speech` on all four clips) with PoU ≤ 1.

### 3.3 Fused tuple is non-degenerate

Over the four clips (303 frames): **mean hits/frame = 1.1848184818481848**, distinct top
memes across clips = **3** (`meme_env_speech|music|noise`), distinct memes = 3,
`hits>1` **true**, `distinct top>1` **true**, per-frame pattern diversity 4–8 distinct
subsets/clip. So the tuple is not a constant: each frame carries a *set* of hits whose
membership changes over time (doc §1.3 condition 1–4 at the coverage level; independence
testing per channel is not re-run here).

`IExtractor`/registry check: `registerExtractor` → `list == ["env-audio/1"]` → `find` →
`extract(pcm)` returns 3 hits with partition of unity `0.9999999999999999 ≤ 1`.

### 3.4 Word gating — mechanism verified, signal **not separable** (negative result)

Gate rule as specified by the doc (only accept words where `p_speech` is high): a word is
kept iff the overlap-weighted mean `p_speech` over its 40 ms span ≥ 0.50.

| clip | ASR words (from the prototype) | kept at 0.50 | gating rate |
|---|---|---|---|
| FSC speech | TURN ON THE LIGHTS (4) | 0 | **1.0** |
| MUSAN music | O LALY E OLALY (4 hallucinations) | 0 | **1.0** |
| MUSAN noise | none (0) | 0 | 0.0 (utterance mode) |
| FSC + noise 10 dB | TURN ON THE LIGHTS (4) | 0 | **1.0** |
| **total** | **12** | **0** | **1.0** |

Threshold sweep (same words, same frames) — **no threshold separates true words from music
hallucinations**:

| threshold | FSC speech kept | FSC+noise kept | music kept |
|---|---|---|---|
| 0.20 | 1/4 (`LIGHTS`) | 2/4 (`ON LIGHTS`) | 3/4 (`LALY E OLALY`) |
| 0.35 | 0/4 | 0/4 | 0/4 |
| 0.50 | 0/4 | 0/4 | 0/4 |
| 0.70 | 0/4 | 0/4 | 0/4 |

Per-word means (prototype frames) show why: true words score **lower** `p_speech`
(0.176/0.175/0.043/0.257 for TURN/ON/THE/LIGHTS) than the music hallucinations
(0.146/0.254/0.336/0.234 — mean 0.243 vs 0.163). The MUSAN-trained speech class models
continuous speech, so short FSC commands look like "music/noise" to it.

**Verdict: the gating *mechanism* is wired and its rate is measurable (1.0 here), but as a
correctness gate it is NOT deployable with this decomposer** — it suppresses 100 % of true
words and does not separate the music hallucination either. Two concrete fixes, in order of
cheapness: (1) train the next env model on FSC-length utterances (or add a 4th "command
speech" class) so `p_speech` is calibrated for short words; (2) gate on non-speech
*dominance with a margin* only after (1), and keep it advisory (drop words to a
`suppressedWords` field) rather than deleting them. The flag defaults are chosen so this
cannot bite: `io.decomp.audioEnv.enabled=false`, and even when armed, gating only rewrites
`metadata["transcript"]/["asrWords"]` (the raw words stay in `envStats`/artefacts).

## 4. Honest limitations

1. **One decomposer only** (environment-sound). Prosody/emotion/intent/speaker remain
   unimplemented (doc §A.7.1 unchanged).
2. **Coarse 3-class model** (MUSAN directory labels, 0.6248 frame accuracy). Dominance on
   the FSC clip is low (0.128) because the model was not trained on short command speech;
   the noise clip is scored speech-dominant (45/75 frames). These are measured, not hidden.
3. **Word gating is not separable** on the demo clips (§3.4) — mechanism only.
4. **meme ids are contract ids, not KVMStore ids.** `meme_env_*` are not resolvable by
   `KVMStore::getMemeWords` yet (prototype limitation 5). The wiring validates shape/PoU but
   does not claim the real meme layer scores these weights.
5. **Rows are padded, not projected:** channels 8..4095 are zero. This is deliberate (no
   fabricated channel energy), but it means a downstream producer sees a very sparse 4096
   row; `state` channels carry the signal. `memeSetToUnitQuery`-style dense projection is
   available if a consumer needs it.
6. **ASR→words plumbing:** the gate consumes `metadata["asrWords"]`; nothing in the current
   C++ ASR path fills it automatically — `SpeakIO::recognizeSpeech()` (Vosk) parses words but
   discards spans. Wiring that one call site is the remaining piece for a live word stream
   and needs the Vosk/Eigen TU built (not compiled here).
7. **PCM16 re-materialisation** of the demo clips changes `zcr` on near-silent frames
   (quantisation), so clip probabilities differ slightly from the prototype's float buffers
   (e.g. mixed-clip `p_noise` 0.093 vs 0.203). The **held-out accuracy is unaffected**
   (same files, same int16 input on both sides).
8. **No real-time claim.** CPU cost measured below; no streaming implementation.
9. **Not built into `phoenix_main`** (rule: no `compile.bat` while the gateway runs). The
   product TUs were syntax-checked with the full conan include set
   (`build/tmp/audio_env_probe_20261122/syntax_check*.log`, exit 0 for
   `external_mixed_modal_io.cpp`, `meme_producer.cpp`, `audio_env_decomposer.cpp`); the
   integration build is the Lead-scheduled sidecar `compile_next.bat` step.

### Cost (measured, single thread, `-O2` sidecar)

* Front-end: 640-pt real DFT from precomputed sample-major tables + 32-mel projection +
  3×36 logistic regression = **0.19562567014211482 ms per 40 ms frame**
  (`probe.json → performance.msPerFrame`), i.e. **0.0048906417535528705× real time**
  (0.49 % of one core) over 116 244 frames of the eval set + demo clips.
* Memory: 1.6 MB twiddle/mel tables (static, built once) + 732 B weights.
* The probe's 27 s wall clock is dominated by reading 180 MUSAN wav files (some are long);
  the decomposer CPU itself is 22.7 s for 116 244 frames.

## 5. Reproduce

```powershell
cd E:\079\v6.0Alixander\phoenix
# 1. export the model weights + the exact eval manifest (reproduces the split; asserts 0.6248)
runtime_store\venv_lve_cpu\Scripts\python.exe tools\audio_env_decomp_export.py
# 2. sidecar build (never compile.bat)
cmd /c build\tmp\audio_env_probe_20261122\build_all.bat
# 3. eval numbers
build\tmp\audio_env_probe_20261122\audio_env_probe_20261122.exe --out build\tmp\audio_env_probe_20261122\probe.json
# 4. product-seam checks (flag off / precedence / fusion / gate / fail-open)
build\tmp\audio_env_probe_20261122\audio_env_unit_harness_20261122.exe
# 5. syntax check of the product TUs (exit 0 for all three)
cmd /c build\tmp\audio_env_probe_20261122\syntax_check.bat
```

## 6. File list

New:
* `audio_env_decomposer.hpp` / `audio_env_decomposer.cpp` — decomposer (front-end, classifier,
  contract rows, meme sets, `IExtractor`, WAV/PCM decode, word gate, stats, process singleton).
* `audio_env_unit_wiring.hpp` — the product seam (`applyAudioEnvToUnit`), used by the product
  *and* the verification harness.
* `tools/audio_env_decomp_export.py` — exports the prototype weights (`env_decomposer.v1.{json,f32}`),
  reproduces/asserts the held-out split, writes the eval manifest + reference predictions.
* `tools/audio_env_decomp_probe.cpp` — eval harness (accuracy/coverage/dominance/gate/probe).
* `tools/audio_env_unit_harness.cpp` — product-seam harness (87 checks).
* `doc/v10.1/audio_env_decomp_wiring.md` — this document.
* `runtime_store/models/audio_decomp/env_cpp_20261122/` — exported model + eval manifest
  (new directory; the prototype run `decomp_20261121/` is untouched).

Modified (diff: 109 insertions, 0 deletions):
* `external_mixed_modal_io.cpp` (+31): include + flag-gated block in
  `MixedModalConceptBridge::encode()`.
* `meme_producer.cpp` (+11): include + audio-env extractor registration in
  `MemeProducerService::configure()`.
* `io_decomp_config.hpp` (+67): `AudioEnvConfig` + `loadAudioEnv()` + key documentation.

Sidecar build artefacts (not shipped): `build/tmp/audio_env_probe_20261122/`
(`build_all.bat`, `syntax_check.bat`, `inc.rsp`, `probe.json`, logs, the two `.exe`).
