# v10.1 defect round — ASR word spans + 4-class "command_speech" env model

Status: **implemented + verified in isolation 2026-11-22 ~10:43–11:20 (+08:00)** on the live
host. Companion to `doc/v10.1/audio_env_decomp_wiring.md` (which shipped the 3-class
decomposer and recorded the two defects this round fixes: §3.4 gating not separable,
§4 limitation 6 "ASR→words plumbing ... parses words but discards spans").

Constraints honoured: gateway `:5096` and the llama-servers were **not** started/stopped;
`compile.bat` / `compile_next.bat` were **not** run; no git commit/branch/push; no
`config/phoenix.json` edit; every build is a sidecar binary with a unique name under
`build/tmp/audio_env_v2_20261122/`; the prototype model
(`runtime_store/models/audio_decomp/env_cpp_20261122/env_decomposer.v1.*`) and the Python
run `decomp_20261121/` are untouched, and the new model lives in a new directory
(`env_cmd4_20261122/`) with new version filenames (`env_decomposer.v2.*`).

---

## 1. Defect 1 — ASR→words spans were lost

### 1.1 What was wrong

`SpeakIO::recognizeSpeech()` called `vosk_recognizer_final_result()`, parsed only
`root["text"]` and dropped `result[]` (the per-word `word/start/end/conf` array). So
`metadata["asrWords"]` never existed, `applyAudioEnvToUnit()` got an empty word JSON, and
`gateWords()` fell back to the utterance-level test for ever.

### 1.2 Fix (new single-source contract helper)

New `asr_words_spans.hpp` (header-only, jsoncpp, no Vosk/Eigen dependency) is now the ONE
place that turns an engine payload into the `phoenix.asr.v1` object the gate parses:

| element | value |
|---|---|
| schema | `phoenix.asr.v1` (`schema`, `model`, `role`, `timestampMethod`, `spanUnits:"ms"`, `words[]`, `wordCount`, `spansPresent`, `spansCoverage`, `spansFabricated:false`) |
| word | `text` (contract key) + `word` (alias) + `start_ms`/`end_ms` (contract keys) + `startMs`/`endMs` (aliases) + `conf` + `timed` |
| unit rule | decided by the **key name**: `*_ms` / `*Ms` ⇒ milliseconds, bare `start`/`end` ⇒ Vosk's native seconds |
| honesty | a word without engine timing is emitted with **no** start/end keys and `timed:false`; `spansPresent`/`spansCoverage` count only real spans |
| fail-open | malformed/empty engine payload ⇒ `ok:false` + empty word list + reason; `HAVE_VOSK` off ⇒ `asrWordsUnavailable()` (schema still versioned, `ok:false`, 0 words, 0 spans, `spansFabricated:false`, no text) |

Wiring:

* `speak_io.cpp` — `recognizeSpeech()` now assigns `asrMeta = asrWordsV1(...)` (keeping
  `ok` and the untouched `raw` Vosk JSON for audit), and `analyzePcm()` exposes
  `out["asr"]` (the v1 object) plus `out["asrWords"]` (the bare array) so a caller can copy
  it straight into `packet.metadata["asrWords"]`.
* `audio_env_decomposer.cpp::parseAsrWordsJson()` — accepts the `startMs`/`endMs` aliases and
  picks the unit **by key**; this removes the old "a `word` key means seconds" heuristic,
  which would have multiplied a v1 object carrying the `word` alias by 1000.
* `main_hub_parts/116_section_tail.inc` (`attachAudio`) — forwards
  `payload["asrWords"]` (v1 object **or** JSON string) and `payload["transcript"]` into
  `pkt.metadata["asrWords"]`, i.e. exactly what `audio_env_unit_wiring.hpp` reads. Nothing is
  synthesised when the field is absent.
* `external_mixed_modal_io.cpp` (audio branch of `MixedModalConceptBridge::encode`) — copies
  `packet.metadata["transcript"]` into `unit.metadata["transcript"]`, so the **utterance-level
  fallback** (used when the engine gives no per-word timings) finally has a transcript to
  judge; the per-word path keeps using `packet.metadata["asrWords"]`.

### 1.3 Evidence (`tools/asr_words_spans_test.cpp`, sidecar binary)

The test links the **real** gate parser (`audio_env_decomposer.cpp::parseAsrWordsJson`) and
`gateWords()`, so the seam is tested end-to-end without Vosk installed.

| check | result |
|---|---|
| timed Vosk result → words with spans | 4/4, `TURN` 0.12–0.34 s → **120–340 ms**, `LIGHTS` → 640–960 ms, conf carried |
| round-trip through the gate parser | 4 words, **spans identical** (no 1000× rescale) |
| gate mode with spans | `spans` (per word), 4/4 kept on speech frames, 0/4 on music-like frames |
| **batch span coverage (acceptance a)** | **79/79 words ⇒ 100 % ≥ 95 %** |
| untimed words | `timed:false`, **no start/end keys emitted**, gate honestly degrades to `utterance` |
| malformed / empty / partial payloads | 0 words, 0 spans, no invented text, `ok:false` only for malformed |
| `HAVE_VOSK` off | `ok:false`, `available:false`, 0 words, 0 spans, `spansFabricated:false` |
| alias-only `{word,startMs,endMs}` | 340/560 ms (milliseconds, not rescaled) |
| Vosk native bare `start/end` | still seconds (0.12 → 120 ms) |

## 2. Defect 2 — the "speech" class could not separate short commands

### 2.1 Retraining (front-end **unchanged**)

`tools/audio_env_decomp_train_v2.py` (new; the prototype is not modified) trains a 4-class
multinomial logistic regression:

| item | value |
|---|---|
| classes | `speech`, `command_speech`, `music`, `noise` |
| command_speech data | FSC **official train** split, 600 utterances (seed 20261122) |
| MUSAN data | the prototype's **same** file-disjoint split (seed 20261121, 300 files/class, 720 train / 180 held-out) |
| train frames | 28 414 MUSAN + 23 663 FSC = **52 077** (speech 9 320 / command 23 663 / music 9 400 / noise 9 694) |
| front-end | **byte-identical** to the prototype: 640-pt Hann frame, 40 ms hop, 32-mel filterbank (60–7800 Hz), 36 features; asserted against the prototype's exported `mel_fb` before training |
| model | multinomial logistic regression (lbfgs, C=1.0, max_iter 2000), StandardScaler; softmax |
| weights | 220 float32 (mean[36] \| scale[36] \| coef[4][36] \| intercept[4]) = **880 B** |
| export | `env_decomposer.v2.json` / `env_decomposer.v2.f32`, format still `phoenix.audio_env_model.v1` |

`p_speech` (state channel 0, the gate signal) is now **`p(speech) + p(command_speech)`**;
`p_music` / `p_noise` are the named classes' posteriors. The C++ decomposer maps the state by
**class name**, supports 1..`kMaxClasses`(=4) classes, and the gate thresholds
`state[0]` (identical behaviour for the 3-class model).

### 2.2 Held-out accuracy and per-class recall

MUSAN held-out = the prototype's own 180 files / 7 079 frames; FSC held-out = official test
split (10 unseen speakers), 200 files / 7 948 frames.

| set | frames | frame accuracy | reference (exporter) | C++ Δ | argmax agreement | max \|Δp\| |
|---|---|---|---|---|---|---|
| FSC held-out (command_speech) | 7 948 | **0.82410669350780075** | 0.82410669350780075 | **0** | 1.0 | 1.17e-05 |
| MUSAN held-out (speech/music/noise) | 7 079 | 0.43692611950840515 | 0.43692611950840515 | **0** | 1.0 | 2.73e-04 |
| MUSAN, **3-class-equivalent view** (speech+command folded) | 7 079 | **0.6058765362339313** | — | vs prototype 0.6248057635259218 ⇒ **−1.89 pp** | — | — |

So the 4-class model gives up ~1.9 pp of the coarse environment separation (the new class
absorbs some MUSAN speech: 1 196/2 680 MUSAN-speech frames are scored `command_speech`) and
buys a **0.824** short-command recall where the 3-class model had none.

Confusion (true \\ pred, order speech/command_speech/music/noise), C++ == exporter:

```
MUSAN  [[1127, 1196,  204,  153],
        [   0,    0,    0,    0],   <- no MUSAN frame is labelled command_speech
        [  86,  811, 1140,  563],
        [  11,  576,  386,  826]]
FSC    [[   0,    0,    0,    0],
        [ 480, 6550,  317,  601],
        [   0,    0,    0,    0],
        [   0,    0,    0,    0]]
```

Per-class recall: MUSAN `speech 0.4205 / music 0.4385 / noise 0.4591` (command_speech n/a —
no such frames), FSC `command_speech 0.8241`; **3-way-equivalent confusion**
`[[1580, 204, 153], [897, 1140, 563], [587, 386, 826]]` (accuracy 0.6059).

### 2.3 Gating separability (the acceptance question)

Protocol: real ASR words from the same local `wav2vec2-base-960h` the prototype used — 20 FSC
command clips (89 true words) and 16 MUSAN-music clips (29 hallucinated words; 5 more words
appear on 2 of 8 noise clips and are reported but not used in the test). Per-word score =
the gate's exact rule: overlap-weighted mean `state[0]` = `p(speech)+p(command_speech)` over
the word span (40 ms frames). Python and C++ compute it independently; the per-word tables
agree to **max |Δ| = 1.95e-06**.

| statistic | value |
|---|---|
| true-command words (FSC), n | 89 |
| mean score, true commands | **0.70253005585445383** |
| music-hallucination words, n | 29 |
| mean score, music words | **0.41440017090782044** |
| difference (true − music) | **0.28812988494663339** |
| 95 % CI (normal approx., Welch SE) | **[0.21837859532331644, 0.35788117456995033]** |
| CI lower > 0 (acceptance b) | **YES** |
| z / one-sided p | 12.26 / 1.6e-34 |
| 3-class model, same words (previous round) | true 0.163 < music 0.243 ⇒ negative |

Gate sweep (threshold on the same score; "kept" = score ≥ threshold):

| minSpeech | true kept | music suppressed | balanced acc | ≥75 %/≥75 % |
|---|---|---|---|---|
| 0.20 | 1.000 | 0.103 | 0.552 | |
| 0.35 | 1.000 | 0.379 | 0.690 | |
| 0.45 | 0.944 | 0.586 | 0.765 | |
| **0.50** | **0.899** | **0.759** | **0.829** | **yes** |
| 0.55 | 0.843 | 0.793 | 0.818 | yes |
| 0.60 | 0.775 | 0.862 | 0.819 | yes |
| 0.65 | 0.652 | 0.862 | 0.757 | |
| 0.70 | 0.506 | 0.897 | 0.701 | |
| 0.80 | 0.292 | 1.000 | 0.646 | |

**Best threshold = 0.50** (max balanced accuracy): keeps **89.9 %** of true command words
while suppressing **75.9 %** of the music hallucinations — both acceptance floors (≥ 75 %) met
with the same threshold (`io.decomp.audioEnv.gateMinSpeech` default is already 0.50).

Before/after on the **previous round's four demo clips** (same files, same ASR words; the old
model kept 0/12 at 0.50 because true words scored 0.163 < music 0.243):

| clip | per-word score (new model) | kept at 0.50 | old model |
|---|---|---|---|
| FSC speech | `TURN 0.566, ON 0.748, THE 0.570, LIGHTS 0.748` | **4/4** | 0/4 |
| FSC + noise 10 dB | `0.634 / 0.777 / 0.561 / 0.780` | **4/4** | 0/4 |
| MUSAN music (hallucination) | `O 0.413, LALY 0.452, E 0.445, OLALY 0.490` | **0/4** (suppressed) | 0/4 |
| MUSAN noise | (no words) | 0/0 | 0/0 |

## 3. C++ parity (acceptance c)

The probe (`tools/audio_env_decomp_probe.cpp`, generalized to N classes) reproduces the
exporter's held-out predictions for **both** sets with **absolute accuracy Δ = 0** (both
required < 1e-3), argmax agreement 1.0 (7 948/7 948 and 7 079/7 079), max |Δp| 1.17e-05
(FSC) / 2.73e-04 (MUSAN — float32 vs float64 accumulation). Regression on the old model:
identical 0.62480576352592176 with the generalized C++ (`delta 0`, max |Δp| 3.41e-04), and the
product-seam harness still passes **87/87** checks on the 3-class model (**958/958** on the
4-class one).

## 4. Honest limitations

1. **MUSAN frame accuracy drops** from 0.6248 (3 classes) to 0.4369 (4 classes); the
   3-class-equivalent view is 0.6059 (−1.89 pp). The lost frames are MUSAN "continuous
   speech" now scored `command_speech` — the intended trade for command separation, measured
   and reported, not hidden. A merged speech/noise/music view can be restored downstream by
   folding the two speech classes (`meme_env_speech` + `meme_env_command_speech`), which is
   what `state[0]` already does.
2. **Music-word sample is small** (29 words / 16 clips, 3 s each) and the music-vs-command
   margin is a *mean* difference: 24 % of music words still pass 0.50, so gating stays an
   advisory filter (it rewrites `transcript`/`asrWords` metadata; raw words remain in
   `envStats`/artefacts), exactly as the previous round required.
3. **The gate score is a 36-feature log-mel logistic model**, not a speech/non-speech
   detector: falsetto/vocals-heavy music still scores high (5/16 music clips had mean ≥ 0.75).
4. **ASR words are the local wav2vec2 CTC words** (the prototype's ASR), not Vosk output;
   Vosk's word timings are thinner than CTC token spans and Vosk is not installed here, so
   the live Vosk path was type-checked against a stub header (`HAVE_VOSK` syntax check, exit
   0) rather than run. The contract itself is engine-agnostic.
5. **`main.cpp` was not fully syntax-checked**: `jwt-cpp`'s `#include <picojson.h>` dependency
   is absent from the local conan cache (pre-existing; the error fires at
   `000_section_before_config.inc:5`, before the 116 section). The added 116 block is instead
   compile-verified by `tools/attach_audio_metadata_check.cpp` (same statements, both payload
   shapes). `speak_io.cpp` (both `HAVE_VOSK` branches), `audio_env_decomposer.cpp` and
   `external_mixed_modal_io.cpp` pass `-fsyntax-only` with the full conan include set.
6. **Not built into `phoenix_main`** (rule: no `compile.bat` while the gateway runs). The
   flags stay `io.decomp.audioEnv.enabled=false` by default; arming the new model is
   `io.decomp.audioEnv.model=runtime_store/models/audio_decomp/env_cmd4_20261122/env_decomposer.v2.json`.

## 5. Artefacts, hashes, reproduce

| artefact | path | sha256 |
|---|---|---|
| model contract | `runtime_store/models/audio_decomp/env_cmd4_20261122/env_decomposer.v2.json` | `1c09bd13815eb7520da6884d9498905e321ae4e31cf233924cddf14f6777265b` |
| weights (880 B, 220 f32) | `.../env_decomposer.v2.f32` | `de82ff5a72fa58b8bdd0da9a74479bd02ed0b5c31081345a3a37ec9cae273e07` |
| eval manifest | `.../eval_manifest.json` | `d4fe62daf0c30cd4cd9332fd1282b84969e559c499af4a9080a0a77390f9fd58` |
| trained npz | `.../env_decomposer.v2.npz` | (recorded in the model JSON) |

```powershell
cd E:\079\v6.0Alixander\phoenix
# 1. train + export (CPU, ~60 s; asserts front-end parity with the prototype first)
runtime_store\venv_lve_cpu\Scripts\python.exe tools\audio_env_decomp_train_v2.py
# 2. sidecar builds (never compile.bat) - unique outputs in build\tmp\audio_env_v2_20261122\
cmd /c build\tmp\audio_env_v2_20261122\build_all.bat
# 3. defect-1 contract test (79/79 spans, fail-open paths)
build\tmp\audio_env_v2_20261122\asr_words_spans_test_20261122.exe
# 4. 4-class probe: parity, recall, confusion, gating CI + sweep, gate rate
build\tmp\audio_env_v2_20261122\audio_env_probe_v2_20261122.exe ^
  --model runtime_store/models/audio_decomp/env_cmd4_20261122/env_decomposer.v2.json ^
  --eval  runtime_store/models/audio_decomp/env_cmd4_20261122/eval_manifest.json ^
  --out   build\tmp\audio_env_v2_20261122\probe_v2.json
# 5. product seam (44 clips) + 3-class regression (old model, 87/87)
build\tmp\audio_env_v2_20261122\audio_env_unit_harness_v2_20261122.exe ^
  --model runtime_store/models/audio_decomp/env_cmd4_20261122/env_decomposer.v2.json ^
  --eval  runtime_store/models/audio_decomp/env_cmd4_20261122/eval_manifest.json
# 6. syntax checks of the touched product TUs (log: syntax_check3/4.log)
```

## 6. File list (this round)

New (product / tooling):
* `asr_words_spans.hpp` — phoenix.asr.v1 word-span contract (parse + emit + unavailable).
* `tools/audio_env_decomp_train_v2.py` — 4-class training + export + gating reference.
* `tools/asr_words_spans_test.cpp` — defect-1 contract test (links the real gate parser).
* `tools/attach_audio_metadata_check.cpp` — compile-level check of the 116 attachAudio block.
* `doc/v10.1/audio_env_decomposer_4class.md` — this document.
* `runtime_store/models/audio_decomp/env_cmd4_20261122/` — v2 model + eval manifest + gate
  clips + reference predictions (new directory; prototype untouched).

Modified (vs `ec118d0`):
* `speak_io.cpp` (+55/−36) — keep Vosk word spans, emit phoenix.asr.v1, fail-open shapes.
* `audio_env_decomposer.hpp` (+38/−11), `audio_env_decomposer.cpp` (+115/−52) — 1..4 classes,
  class-name state mapping (`p_speech = speech+command_speech`), dynamic `envStatsJson`,
  gate on `state[0]`, unit-by-key ASR word parsing.
* `main_hub_parts/116_section_tail.inc` (+15/−0, one hunk at the `attachAudio` packet build) —
  forward `asrWords`/`transcript` into `pkt.metadata`. *(The file also carries another
  agent's uncommitted PAD/seedGnn edits; those hunks are not from this round.)*
* `external_mixed_modal_io.cpp` (+8/−0, audio branch of `encode`) — carry the transcript to
  `unit.metadata["transcript"]` for the utterance-level fallback.
* `tools/audio_env_decomp_probe.cpp` (+515/−213) — N-class probe + gating separability.
* `tools/audio_env_unit_harness.cpp` (+11/−2) — accept a v1 `asrWords` object as well as an array.

Sidecar build artefacts (not shipped): `build/tmp/audio_env_v2_20261122/` (build_all.bat,
syntax_check*.bat, stub/vosk_api.h, 5 binaries, probe_v2.json, logs).
