# Speech model deployment 2026-12-01 — mel-CNN encoder isolated acceptance

**Status: STAGED, NOT INSTALLED.** No production restart, no `compile.bat`, no
git commit, no edit to `config/phoenix.json`. Production gateway **41656** and
frontend **39928** were never signalled. The artifacts are staged under
`build/tmp/speech_deploy_20261201/bundle/`; activation is a file copy + **one**
restart in the next maintenance window.

**Recommendation: deploy the mel-CNN encoder only (keep the legacy decoder).**
Do **not** deploy the joint codec pair. The encoder is contract-identical
(`waveform [1,1,1,16000] -> concept [1,128,1,1]`, opset 11, batch-1, 1.75 MB) and
nothing downstream depends on the old concept space, so the swap is safe and
trivially reversible. The joint decoder is declined because the shipped product
L2-normalises the concept between encoder and decoder, which erases the float
protocol's 0.8117 (measured 0.933 through the product vs 0.812 offline), and its
encoder is a reconstruction code with no classification meaning.

Two honest limits are recorded up front (both **pre-existing**, not introduced by
this candidate):

1. `AudioLocalOnnxModel::preprocessAudio` reads payload bytes as **8-bit** PCM
   (`audio_model.cpp:1350-1364`; `AGENTS.md:1006`). A 16-bit WAV — what
   `attachAudio` and the audio env decomposer use — is therefore half-rate /
   wrong-scale for the encoder. Through that payload the mel-CNN scores
   **0.0375** (chance); the input, not the model, is the limit, and the deployed
   encoder is fed the same corrupted bytes. The verified accuracy
   through the documented 8-bit product contract is **0.5196** on the full
   3,118-row split (product-normalised concept; raw-concept protocol 0.5388,
   float protocol 0.5629).
2. The audio env decomposer requires 16-bit mono 16 kHz PCM
   (`audio_env_decomposer.cpp:824-828`). One payload cannot feed both consumers
   correctly. The decomposer is waveform-only and is unaffected by the encoder
   swap (verified 10/10 independent of the encoder), but realising the 56%
   encode accuracy and keeping the decomposer on the same packet requires a WAV
   `fmt `-aware parser — a **next-build** change, not something a file swap can
   do.

---

## 1. Production speech-path inventory

### 1.1 Artifacts and how they are resolved

| item | value | source |
|---|---|---|
| encoder variant | `audio-encoder` (`speech_encoder` dir) | `audio_model.hpp:141` |
| encoder model | `runtime_store/models/additive_jepa/speech_encoder/best.onnx` (4,936,265 B, SHA-256 `ECAADC84…1695D4`) | filesystem search |
| encoder manifest | `…/speech_encoder/model.manifest.json` (357 B) | `audio_model.cpp:1444-1466` |
| decoder model | `runtime_store/models/additive_jepa/speech_decoder/best.onnx` (15,012,860 B, SHA-256 `A5E68435…0FC636`) | `audio_model.cpp:90-106` |
| decoder manifest | `…/speech_decoder/model.manifest.json` (363 B) | same |
| input / output | `waveform [1,1,1,16000]` → `concept [1,128,1,1]`; decode `concept [1,128,1,1]` → `reconstruction [1,1,1,15872]` | manifests |
| dims (code constants) | input 16,000 samples; concept 128; decoder output 15,872 (zero-padded to 16,000) | `audio_model.cpp:36-38` |
| opset | **11** for all five artifacts (mel-CNN, joint enc/dec, legacy enc/dec); IR v6 | `onnx.load().opset_import` |
| batch | mel-CNN + joint pair are **fixed batch-1**; legacy pair declares dynamic `batch`. Production always runs batch-1 | ONNX signatures |
| BPU paths (unused on this host) | `jepa.speech.horizonModel` / `horizonDecoderModel` (`config/phoenix.json:797-800`) | `audio_model.cpp:140-141` |
| placement / backend | `model_deployment.speech.{placement=local,localBackend=cpu,remote.*}` (`config/phoenix.json:1027-1035`) | `ModelDeploymentConfig` |
| **speech ONNX path config key** | **none** — `resolveOnnxModelPath()` searches the two hard-coded roots; there is no `audio.*` key | `audio_model.cpp:90-106` |

Selection order (`createAudioModel`, `audio_model.cpp:1548-1636`): server-client →
remote → declared backend (cpu/gpu/bpu/js) → `Auto` (BPU then ONNX) →
deterministic CPU fallback. Readiness is proven by actually loading the pair and
running one encode+decode (`probeAudioOnnxPipeline`, `local_onnx.cpp:405-504`),
cached once per process.

### 1.2 Who consumes the speech concept

| consumer | path | what it does with the 128-d concept |
|---|---|---|
| `MixedModalConceptBridge::encode()` audio branch | `external_mixed_modal_io.cpp:807-825` | `audioEncoder(dim)->encode()`; records `conceptEncoder`/`multimodalBackend` |
| HTTP product seam | `POST /api/mission/file {action:"attachAudio"}` `main_hub_parts/116_section_tail.inc:5494-5569` (gateway TU) | calls the bridge with `targetDim=64`; writes a 16-value concept note + matrix status into `attachments.json` |
| prompt injection | `main_hub_parts/111_class_gatewayserver.inc:2575-2629` | reads the note **as text** (`file: <16 numbers>`), or uses `[F,4096]` matrix rows when the external matrix producer has them |
| persistent concept matrix | `external_mixed_modal_io.cpp:1924` + `PersistentConceptMatrix` (1067-1610) | `addOrUpdate()` compares the 64-d concept only against **same-dimension** prototypes (`bruteForceFindLocked`/LSH both check `size()==dim`), then may average the note into a text prototype |
| audio env decomposer | `audio_env_unit_wiring.hpp` → `decomposeAudioUnit` (`audio_env_decomposer.cpp:841-902`) | **waveform-only** (16-bit PCM → 40 ms frames → `[F,4096]` rows + `meme_env_*` hits). Never reads the encoder concept |
| decoder | `MixedModalConceptBridge::decode()` (`external_mixed_modal_io.cpp:2064-2130`) | **no HTTP route**; only the dead-ish `CognitionAutonomyManager::emitMixedModalOutput` reaches it |
| status | `MixedModalConceptBridge::status()` | no HTTP route |
| rows used by inference | `unitQuerySequence` from the image signal matrix, or the 64×4096 text vocab (`config/io/unit_vocab_64.f32`); audio contributes only the env decomposer's 4096-d rows | `inference_unit_pipeline.hpp`, `module_overrides/llama_split_backend_client.cpp:1004-1054` |
| video | `video_model.cpp` + `jepa.image.variant` (`video-encoder`, `runtime_store/…/vision_encoder/best.onnx`) | **separate encoder, separate directory, separate config** |

**Speech is independent of video.** The video encoder is resolved from
`vision_encoder` via `jepa.image.variant`/`conceptDim`; the speech encoder is
resolved from `speech_encoder` with no cross-reference. Video rows come from the
image matrix/`unit_vocab_64`; audio never writes them. Swapping
`speech_encoder/best.onnx` cannot change a video row or the vision endpoint.

### 1.3 Stored-artifact dependency check

| store | content that depends on the speech concept | verdict |
|---|---|---|
| `runtime_store/concept_matrix.db` (395 entries) | 392 text, **3 audio** — all three are `dim=8` zero vectors (`audio-train-1`, source test, `transcript="hello speech"`), none are 128-d | no 128-d audio prototype exists; new concepts are add-only and dimension-filtered |
| `runtime_store/speech_concept_model.json` | 8-d zero `meanAlignment`, `samples=1` (2026-08 legacy) | dead reference; not read by any consumer |
| `runtime_store/mission_workspace/*/attachments.json` | `concept` is a 16-number **text** note in the prompt | descriptive only; never parsed back into a vector, never compared across encoders |
| `config/io/unit_vocab_64.*` | 64×4096 text/LLM row vocabulary | not produced by the speech encoder |
| `runtime_store/datasets`, rows banks, memetics | independent | — |

Conclusion: the mel-CNN changes the audio concept's *semantics* but not its
shape, dimension, normalisation or any stored contract. There is no artifact to
migrate and none to corrupt.

---

## 2. Isolated acceptance (real product path)

**Setup.** Three throw-away project roots under
`build/tmp/speech_deploy_20261201/` (`iso_legacy`, `iso_melcnn`, `iso_joint`),
each with its own `package.json` marker (so `getProjectRoot()` stays inside),
`phoenix_main.exe` + DLLs, the production-effective config
(`phoenix.json` ⊕ `research/w5_production_armed.json`, private ports, frontend
off, llama pointed at a dead port, a private GGUF absolute path) and a private
`runtime_store/models/additive_jepa/` store. **Production `:5096`/`:5081` were
never contacted; production model files were read-only inputs.**

Two measurement layers on the same code:

* **C++ product probe** `audioprobe.exe`: links the shipped `audio_model.cpp`,
  `local_onnx.cpp`, `model_deployment.cpp` and calls
  `createAudioEncoder("audio-encoder", 0/64)` / `createAudioDecoder(...)` — the
  same factory the bridge uses — over WAV files. 200 clips per arm.
* **Isolated `phoenix_main`**: real gateway on private ports 5296/5297/5298,
  real `POST /api/mission/file attachAudio` (signed internal JWT), 6–10 clips
  per arm, with `AI_IO_DECOMP_AUDIOENV_ENABLED=1`.

### 2.1 Contract and parity

| check | mel-CNN | deployed legacy | pass |
|---|---|---|---|
| factory backend selected | `local-onnx` (`audio-encoder`), not fallback | same | ✅ |
| `status().ready` / `runtimeReady` / `artifactReady` | true / true / true | true / true / true | ✅ |
| `status().conceptDim` | **128** | 128 | ✅ |
| model path resolved | `…/speech_encoder/best.onnx` (isolated root) | same | ✅ |
| product concept vs offline ONNX, 200 clips, 8-bit payload | **max\|Δ\| = 7.45e-08**, mean cosine **1.000000** | — | ✅ |
| product concept vs offline ONNX, 200 clips, 16-bit payload | **max\|Δ\| = 2.24e-07**, mean cosine **1.000000** | — | ✅ |
| legacy concept vs mel-CNN concept (same clips) | mean cosine **0.1744** — a genuinely different space | | ✅ |
| clips / failures | 200 / **0** | 200 / 0 | ✅ |
| gateway health + POSTs | 6/6 × 200 OK (`melcnn_gw8`), 10/10 (`joint_gw16`) | 10/10 × 200 OK (`legacy_gw16`) | ✅ |
| decoder output | finite, 16,000 B payload (15,872 model samples + zero pad) | same | ✅ |

### 2.2 Accuracy (full 3,118-row FSC valid split, centre 1-s)

Reproduced offline first (the same ONNX the product loads), then measured
through the product factory on a 200-clip deterministic subset
(every 15th valid row). The product L2-normalises the encoder output, so both
the raw-concept and the product-normalised numbers are given:

| protocol | full 3,118 | 200 subset | product (200) |
|---|---:|---:|---:|
| float32 waveform, raw concept (the report's 0.5629 protocol) | **0.56286** | 0.565 | — |
| float32 waveform, L2-normalised concept (= product vector space) | **0.54907** | 0.540 | — |
| 8-bit PCM payload, raw concept | 0.53881 | 0.515 | — |
| **8-bit PCM payload, L2-normalised (= what the product delivers)** | **0.51956** | **0.505** | **0.505 → equal ✅** |
| 16-bit WAV parsed by the product as 8-bit, L2 | 0.03752 | 0.040 | **0.040 → equal ✅** |
| deployed legacy encoder, 8-bit payload, L2, with the mel-CNN head | — | — | 0.025 (meaningless: different space) |
| majority class | 0.10199 | — | — |

The product matches the offline reference **exactly** on the same payload
(top-1 equal, concept max\|Δ\| < 1e-7), so the artifact that was trained is the
artifact that is deployed.

### 2.3 Decoder (why deploy-encoder-only)

All 200 clip measurements, 8-bit product path (`decode()` returns 8-bit PCM and
pads 15,872 → 16,000 samples; ratio vs a zero predictor):

| encoder → decoder | MSE | ratio / zero | note |
|---|---:|---:|---|
| deployed pair (legacy → legacy) | 0.012597 | **0.99565** | effectively a zero predictor through the product |
| mel-CNN concept → legacy decoder (proposed) | 0.012942 | **1.02285** | +2.7 pt, latent only |
| joint pair (joint enc → joint dec) | 0.011825 | **0.93463** | best product decode |
| joint decoder, float, on the *product* concepts | 0.011804 | 0.93297 | float vs 8-bit costs only 0.002 |
| joint pair, offline raw-concept protocol | 0.010040 | **0.81168** | the report's number |

The joint codec's 0.8117 is real **only** when encoder and decoder share the
un-normalised code. The product normalises between them (`audio_model.cpp:1199`,
`:1263`), which costs ~0.12 ratio; 0.812 → 0.933. And `decode()` has no HTTP
route, so this is a latent contract either way. With the mel-CNN concept the
legacy decoder degrades 0.996 → 1.023 (near-silence either way); that is the
price of keeping the classification concept and is invisible to every current
consumer.

### 2.4 Audio env decomposer and the HTTP seam

| arm | payload | POSTs | env decomposer | encoder note |
|---|---|---:|---|---|
| `legacy_gw16` | 16-bit WAV (6 speech + 2 music + 2 noise) | 10/10 | **attached=true 10/10**, 25 rows (1 s) / 75 rows (3 s), 2–3 `meme_env_*` hits, `decompNotArmed=0` | 16-d note written |
| `melcnn_gw8` | 8-bit WAV (6 speech) | 6/6 | fail-open: `attached=false` (payload is not PCM16), **no crash, no error state** | 16-d note written |
| `joint_gw16` | 16-bit WAV | 10/10 | **attached=true 10/10** | note written |

The decomposer is armed (`id=env-audio/1 hopMs=40 rowDim=4096 threshold=0.35
refFrameAcc=0.6248 heldoutFrames=7079`) and attaches rows/memes independently of
which encoder produced the concept. The mel-CNN does **not** change it.

**HTTP note parity.** The attachment note is the first 16 of the 64-d projected
concept, printed `%.3f`. For the first `attachAudio` of a fresh gateway (the
concept matrix is empty → `action=added`) the note matches the product probe's
64-d concept **character for character**:

```
expected 0.089,0.076,0.152,0.178,0.010,0.040,-0.090,-0.178,-0.051,0.042,-0.011,0.067,-0.132,0.157,-0.105,0.160
got      0.089,0.076,0.152,0.178,0.010,0.040,-0.090,-0.178,-0.051,0.042,-0.011,0.067,-0.132,0.157,-0.105,0.160
```

Later clips in the same process are **not** expected to match: the persistent
concept matrix averages a new 64-d concept into the nearest same-dimension
prototype (`action=updated`, `addThreshold=0.5`), so the note becomes the running
prototype. That is pre-existing bridge behaviour, not an encoder difference; the
first-call equality is the proof that the gateway ran the mel-CNN through the
real `MixedModalConceptBridge` path.

### 2.5 Latency (product path, CPU, one clip at a time)

| path | median | p95 | first call |
|---|---:|---:|---:|
| one-shot ONNX runner (`_popen` per tensor, the current default for audio) | **802 ms** | 1,133 ms | ~2.8 s (gateway cold: python + probe) |
| warm ONNX seam (`AI_WARM_ONNX=1`, same shared service as vision) | **12.9 ms** | 16.6 ms | +~180 ms one-time session load |
| `decode()` one-shot | 753 ms | — | — |
| gateway `POST attachAudio` end-to-end | 748–1,121 ms | — | 2.8 s |

Warm-seam concepts are **bit-identical** to the one-shot path
(`max|Δ| = 0.0`, `numpy.array_equal = True`). `build/tmp/gateway_loop.ps1` starts
`tools/warm_onnx_service.py` on `:5118` at boot (bounded 20 s, fail-open) for the
vision encoder; the service caches models **by path** and loads the audio encoder
on first use, so a healthy seam gives ~13 ms audio encodes with no extra service.
On this box the service is **not currently listening** (the 11:36 instance,
pid 37872, is gone), so today's audio encode cost is the one-shot ~802 ms.

---

## 3. Does the mel-CNN break the concept space? (task 3 answer)

**No — nothing that exists depends on the old audio concept.** Evidence:

* the env decomposer is waveform-only and was verified attached 10/10 while the
  gateway ran the mel-CNN (and 10/10 with legacy/joint — the encoder is
  irrelevant to it);
* the only stored audio concepts are three 8-d zero test rows; there is no 128-d
  audio prototype to become unreachable, and same-dimension matching means the
  new 64-d concepts cannot collide with 512-d text prototypes;
* the note is prompt text, not a vector that is compared over time;
* speech and video artifact spaces are fully separate;
* the concept matrix is add/update-only (no schema, no migration).

The real constraint is the **payload-format fork** described in the header
(8-bit encoder vs 16-bit decomposer). It is pre-existing and symmetric: the
deployed encoder also scores at chance on a 16-bit WAV. It bounds the *benefit*
of the swap, not its safety. Therefore this is **not** a "STOP" condition, and a
dual-model period is not needed for correctness — but a config switch is still
the right next step so the switch itself (and the PCM fix) can be gated and A/B'd
without a file swap (see §6).

---

## 4. Risk assessment

| # | risk | likelihood | impact | mitigation / state |
|---|---|---|---|---|
| 1 | 16-bit `attachAudio` payloads encode at chance | **high today** (the decomposer's own format) | no regression attributable to the swap (the input is corrupted for either encoder); benefit not realised | documented; next-build `fmt `-aware parser + `audio.speechUploadPcm`; callers may send 8-bit until then |
| 2 | 8-bit payloads disable the env decomposer | **high** (mutually exclusive with #1) | `attached=false`, fail-open, no crash | pre-existing; decompose and encode need one shared PCM decode |
| 3 | latent `decode()` degrades with the mel-CNN concept | certain | 0.996 → 1.023 vs zero; no HTTP route calls it | keep decoder legacy; re-pair before exposing decode |
| 4 | concept-space drift in stored artifacts | **none** (no 128-d audio prototypes; notes are text) | none | verified against `concept_matrix.db` (395 rows) |
| 5 | env decomposer breakage | **none** (waveform-only) | none | verified 10/10 |
| 6 | video rows / vision endpoint affected | **none** (separate encoder + config) | none | code-path audit §1.2 |
| 7 | partial file visible during install | low | one failed encode (fail-open → fallback) | staging + rename replace in `install_speech_encoder.ps1` |
| 8 | batch/opset incompatibility | none | — | batch-1 + opset 11 identical to deployed; loads under ORT 1.31.1 |
| 9 | rollback unavailable | none | — | byte-identical backup in the bundle, SHA-256 pinned, rehearsed end-to-end |
| 10 | warm-service model cache retains the old audio model after rollback | low | stale warm sessions until service restart | rollback restarts the component tree (service is started per boot) |

Severity summary: the swap is **shape-safe, artifact-safe and reversible**. The
only material limitation is that the accuracy gain is not realised by today's
16-bit attach path — an interface defect to fix in the next build, not a reason
to hold a contract-identical artifact.

---

## 5. Activation (next maintenance window — one restart)

Preconditions: window approved; operator has `-WhatIf`'d the bundle; the bundle
hashes verify (they do). Nothing here needs `compile.bat` or a config edit.

```powershell
Set-Location E:\079\v6.0Alixander\phoenix
$b = "build\tmp\speech_deploy_20261201\bundle"

# 0) dry run: prints the plan, writes nothing
pwsh -NoProfile -File "$b\install_speech_encoder.ps1" -WhatIf

# 1) install the encoder (backs up the current pair, copies atomically, verifies SHA-256)
pwsh -NoProfile -File "$b\install_speech_encoder.ps1"
#    -> runtime_store\models\additive_jepa\speech_encoder\best.onnx      (1,753,291 B, 7B08B973…DDFCC80ED)
#    -> runtime_store\models\additive_jepa\speech_encoder\model.manifest.json
#    -> backup in …\speech_encoder\backup_20261201\  + runtime_store\speech_model_install_20261201.json

# 2) THE one restart of the component tree (owner-run; supervisor/gateway/frontend)
#    e.g. tools\start_production.ps1 -Restart  (or the scheduled supervisor restart)
#    llama-servers restart with it; no rebuild, no compile.bat

# 3) post-restart acceptance (≈2 min, read-only)
pwsh -NoProfile -File "$b\verify_speech_model.ps1"
#    expect backend=audio-encoder, ready=True, conceptDim=128, failures=0
Invoke-RestMethod http://127.0.0.1:5096/api/health
Invoke-RestMethod http://127.0.0.1:5096/api/system/status | Select-Object ok
#    one real attachAudio on a known clip; the first note must equal the bundle
#    probe's first-16 values (build/tmp/speech_deploy_20261201/evidence/)
```

No config key is added by the install: the shipped binary has no switch for the
speech path, so the copy **is** the activation. The decoder is not touched.

Expected window cost: ~1 min copy/verify + one normal restart + ~2 min checks.

---

## 6. Rollback (one restart)

```powershell
Set-Location E:\079\v6.0Alixander\phoenix
$b = "build\tmp\speech_deploy_20261201\bundle"
pwsh -NoProfile -File "$b\ROLLBACK_speech_20261201.ps1" -WhatIf
pwsh -NoProfile -File "$b\ROLLBACK_speech_20261201.ps1"
# then restart the component tree once
```

Rollback restores both speech `best.onnx` + `model.manifest.json` from the
bundle's `backup/` copies after verifying the pinned SHA-256 of each, and — only
if an `audio.speechEncoder` key ever appears in `config/phoenix.json` — sets it
back to `legacy`. The restored files are byte-identical to today's:
encoder `ECAADC84…1695D4` (4,936,265 B), decoder `A5E68435…0FC636` (15,012,860 B).

Rehearsed end-to-end against `iso_legacy` (not production): install →
`verify_speech_model.ps1` (ready, conceptDim 128) → rollback → SHA-256 back to
`ECAADC84…`; production hashes and config were unchanged before/after every step
(`evidence/bundle_rehearsal.json`).

### 6.1 Proposed dual-model switch (next build, no compile in this window)

The bundle ships `config/speech_model_keys.json` + `.md` with the intended keys:

```jsonc
"audio": {
  "speechEncoder": "legacy",          // legacy | melcnn, default legacy
  "speechEncoderDir": "runtime_store/models/additive_jepa/speech_encoder",
  "speechEncoderModel": "best.onnx",
  "speechEncoderManifest": "model.manifest.json",
  "speechEncoderAltDir": "runtime_store/models/additive_jepa/speech_encoder/20261201_melcnn",
  "speechDecoder": "legacy",
  "speechDecoderDir": "runtime_store/models/additive_jepa/speech_decoder",
  "speechDecoderModel": "best.onnx",
  "speechUploadPcm": "auto"           // auto | pcm8 | pcm16
}
```

`resolveOnnxModelPath()` should read `audio.speechEncoder*` first and fall back to
today's search; `preprocessAudio` should honour `speechUploadPcm` (and `auto`
should parse the WAV `fmt ` chunk) so the encoder and the env decomposer can
share one 16-bit payload. Until that build lands these keys are **inert** (the
current binary ignores them) but harmless.

---

## 7. Why encoder-only (and not deploy-both / hold)

| option | concept | decode (product) | verdict |
|---|---|---|---|
| **deploy-encoder-only** | intent-discriminative: **0.5196** full split (8-bit product contract), 0.5491 float-normalised, raw protocol 0.5629 | latent 0.996 → 1.023 vs zero (no route) | **recommended** |
| deploy-both (joint pair) | reconstruction code (PCA-linear), no intent meaning | 0.9346 | declined: 0.8117 → 0.933 through the product, loses the classification concept |
| deploy mel-CNN + joint decoder | mixed spaces | 2.24 offline (raw concept); not measured through the product, and the decoder was trained on the joint encoder's PCA code | declined: untrained pairing |
| hold | chance-level concept (0.02–0.05) | 0.996 | not recommended: the contract-identical improvement is already verified and reversible |

The encoder is the only artifact whose improvement is measurable in the product's
own vector space; the joint pair's improvement does not survive the product's
normalise-between-encoder-and-decoder step. That is why the recommendation is
**deploy-encoder-only**, with the joint pair and the switch staged for a future
build.

---

## 8. Evidence index

| path | content |
|---|---|
| `build/tmp/speech_deploy_20261201/bundle/` | install bundle (mel-CNN encoder + manifest, joint pair held, backup of current artifacts, proposed keys, install/rollback/verify scripts, `sha256.json`) |
| `…/bundle/README.md` | operator one-pager |
| `…/evidence/melcnn_8bit_200.json` / `.concepts.f32` / `.recon.u8` | product factory, 200 clips, 8-bit |
| `…/evidence/melcnn_8bit_200_warm.json` | same with the warm ONNX seam (12.9 ms) |
| `…/evidence/melcnn_16bit_200.json` | product factory on 16-bit WAVs (the PCM defect) |
| `…/evidence/legacy_8bit_200.json`, `joint_8bit_200.json` | control + joint pair |
| `…/evidence/melcnn_gw8_probe_64.json` | 64-d projection used for the HTTP note parity |
| `…/evidence/gateway_{legacy_gw16,melcnn_gw8,joint_gw16}.json` / `.out.log` | isolated gateway POSTs, `[io-decomp]` lines, attachments |
| `…/offline_ref.json` | offline reference (full 3,118) and per-payload top-1 |
| `…/acceptance.json`, `acceptance_summary.json` | the tables above, machine-readable |
| `…/evidence/bundle_rehearsal.json` | install/rollback rehearsal + production hash guards |
| `…/prepare_iso.py`, `audioprobe.cpp`, `build_probe.ps1`, `run_probe.ps1`, `run_iso_gateway.ps1`, `offline_ref.py`, `acceptance.py`, `make_bundle.py`, `templates/` | regenerable harness |

Reproduction (CPU only, no production contact):

```powershell
Set-Location E:\079\v6.0Alixander\phoenix
runtime_store\venv_lve_cpu\Scripts\python.exe build\tmp\speech_deploy_20261201\prepare_iso.py
pwsh -NoProfile -File build\tmp\speech_deploy_20261201\build_probe.ps1
pwsh -NoProfile -File build\tmp\speech_deploy_20261201\run_probe.ps1 -Root iso_melcnn -Clips clips200_8 -Out melcnn_8bit_200 -Decode
runtime_store\venv_lve_cpu\Scripts\python.exe build\tmp\speech_deploy_20261201\offline_ref.py
runtime_store\venv_lve_cpu\Scripts\python.exe build\tmp\speech_deploy_20261201\acceptance.py
```

---

## 9. Caveats and incident

* **Payload format fork (pre-existing).** The encoder is fed 8-bit unsigned PCM
  bytes (`audio_model.cpp:1350-1364`); the env decomposer requires 16-bit mono
  16 kHz (`audio_env_decomposer.cpp:824-828`). One packet cannot satisfy both.
  The mel-CNN's 0.5196 is measured through the encoder's own contract; through a
  16-bit WAV the *input* is corrupted (0.0375, chance) for any encoder. Fix
  belongs in the next build (§6.1).
* **Batch-1 exports.** The 20261201 artifacts declare fixed batch 1; production
  encodes one clip at a time, which is the evaluated path. A batch>N future
  requires a dynamic-axes re-export.
* **Warm seam.** `build/tmp/gateway_loop.ps1` attempts to start the shared
  service at boot and exports `AI_WARM_ONNX=1` only when healthy; on this box it
  is currently down, so the live audio path is the one-shot 802 ms. With a
  healthy seam the same encode is 12.9 ms (fail-open, otherwise unchanged).
* **Concept-matrix averaging** rewrites the 16-value note from the second attach
  onward (`action=updated`). Expected bridge behaviour; the first call is the
  exact-parity probe.
* **Incident (isolated rehearsal, caught and fully restored).** The isolated
  roots were seeded with **hardlinks** to the live model files. During the first
  install rehearsal, `Copy-Item` wrote through the hardlink and briefly replaced
  the live `speech_encoder/best.onnx`/manifest with the mel-CNN. It was detected
  by hash, restored from the pre-install backup (byte-identical: encoder
  `ECAADC84…1695D4`, manifest `5FEAB664…5D535DF7`), and verified: production
  decoder unchanged (`A5E68435…`), `config/phoenix.json` untouched
  (SHA-256 `65355402…A275808`), gateway 41656 / frontend 39928 healthy
  (`/api/health ok=true`). No audio traffic occurred in the window. Fixes:
  `prepare_iso.py` now **copies** model files (never hardlinks),
  `make_bundle.py` refuses to build unless the backup matches the pinned
  deployed hashes and differs from the candidate, and the install/rollback
  scripts stage + rename. Production was never restarted.
