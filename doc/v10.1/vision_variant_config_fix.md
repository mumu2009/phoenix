# v10.1 `/vision/analyze` image-variant config fix (frontend-only child)

Status: **fixed in source, sidecar-built and verified in isolation; PRODUCTION
NOT RESTARTED.** `config/phoenix.json` was not edited (sha256 unchanged:
`A269BBD84AB5CF9DD7A293D0569389EE995A64709D18BC0787FFA42A3A80C72D`), the live
gateway (:5096), frontend (:5081) and llama-servers (:8082/:8093/:8100) were
never stopped or reconfigured, `compile.bat` / `compile_gtest.bat` were not run,
and there is no git commit.

Round date: 2026-11-22 (+08:00). Prior evidence: `doc/v10.1/io_image_head_wiring.md`
§5.1 (the live read-only observation of this defect).

## 1. Root cause (with evidence)

The frontend child never loaded the config file at all.

1. `main()` handles the frontend child before the gateway config bootstrap:

   `main_hub_parts/116_section_tail.inc` (pre-fix):

   ```
   applyFrontendEnvFromArgs(args);                     // old L9299
   bool frontendOnlyRequested = ...;                  // old L9301
   if (frontendOnlyRequested) {
     writeServiceRolePid("frontend");
     try {
       setupFrontendServer();                         // old L9307
       drogon::app().run();
       return 0;                                      // <-- returns here
     ...
   }
   ...
   config = loadConfig(argc, argv);                   // old L9333: gateway only
   ```

   `loadConfig()` is the only caller of
   `phoenix::PhoenixConfig::instance().load(rootDir/config/phoenix.json)`
   (pre-fix `main_hub_parts/002_section_before_sharedmemoryslice.inc:9`).
   The `--frontend-only=1` child therefore returned at old L9309 **before the
   config file was ever read**.

2. `setupFrontendServer()` does not load config either; it reads through
   `resolveConfig<T>(dotPath, fallback, envName...)`, and `resolveConfig`
   is *env > config snapshot > fallback* (`phoenix_config.hpp:318-338`).  With
   no `load()`, the snapshot is the empty object
   (`phoenix_config.hpp:241-242`), so `getOr()` misses and returns the
   in-code fallback (`phoenix_config.hpp:170-182`).

3. The image model call site supplied the **legacy registry default** as that
   fallback (pre-fix `frontend_server.cpp:4683-4687`):

   ```cpp
   static std::unique_ptr<phoenix::io::VideoModel> imageWorldModel =
       phoenix::io::createVideoModel(
           resolveConfig<std::string>("jepa.image.variant",
                                      std::string("ijepa_vith14_1k"),
                                      "JEPA_IMAGE_VARIANT"), ...);
   ```

   No usable `JEPA_IMAGE_VARIANT` reached the child (the parent only exports
   `FRONTEND_PORT`, `AI_API_BASE`, `JWT_SECRET` via `applyFrontendEnvFromConfig`,
   `002_...inc:505-521`; the live value was exactly the in-code fallback), so
   `resolveConfig` returned `"ijepa_vith14_1k"` even though
   `config/phoenix.json` says `"jepa": {"image": {"variant": "video-encoder"}}`.
   That variant has no local ONNX/BPU weights, `createVideoModel()` returns
   `VideoFallbackModel`, `encode()` returns `{}`, and the endpoint reported
   `model=ijepa_vith14_1k, backend=fallback, embeddingDim=0` with no
   `imageHead` field.

   Not the cause: (a) env override mismatch — the variable was simply unset;
   (b) getter reading a different key — the dot path is the same one the
   gateway uses; (c) "default overwriting config" — the fallback was used
   because the config snapshot was empty, not because a default outranked a
   loaded value; (d) separate-process env — the parent's *in-memory*
   `PhoenixConfig` is not inherited by the child (only env is), which is
   exactly why the file must be loaded in the child.

The gateway image bridge was unaffected: it resolves the same key through
`external_mixed_modal_io.cpp` (pre-fix lines 906-916) and its default is
`"video-encoder"`, so the production image concept path kept working.  The
frontend's *own* copy of that logic used a different default — the drift that
made `/vision/analyze` (the observability endpoint) useless.

## 2. Fix (single code path, no duplicate logic)

| file | change |
|---|---|
| `main_hub_parts/002_section_before_sharedmemoryslice.inc:5-59` | new `loadSharedRuntimeConfig()`: the exact gateway bootstrap (base file → research-profile overlay → feature-tab overlay → `phoenix_tuned.json`), extracted so every process role uses it. `loadConfig()` now calls it (`:64`) and keeps its subsequence unchanged. |
| `main_hub_parts/116_section_tail.inc:9351-9358` | the `--frontend-only` branch calls `loadSharedRuntimeConfig()` before `setupFrontendServer()`. |
| `video_model.hpp:236-265` | new shared `phoenix::io::configuredImageEncoderVariant()` / `configuredImageEncoderBackend()`: `JEPA_IMAGE_VARIANT` / `JEPA_IMAGE_BACKEND` env > `jepa.image.variant` / `jepa.image.backend` config > shipped `"video-encoder"` / `"auto"`. |
| `external_mixed_modal_io.cpp:900-909, 933-936` | its private copies of those two getters are deleted; the gateway bridge now calls the shared header functions (behaviour identical). |
| `frontend_server.cpp:4683-4702` | `/vision/analyze` + `/camera/analyze` model now comes from the same selector the gateway uses: `createImageEncoderWithFallback(configuredImageEncoderVariant(), jepa.image.conceptDim, configuredImageEncoderBackend())`, retaining its requested/selected/fellBack/reason metadata. |
| `frontend_server.cpp:7306, 7409-7416` | `/vision/analyze` reports `imageHead` (already) and a new `imageEncoder{requested,selected,fellBack,reason}` object, so a config/env regression is visible in one request. |

With `jepa.image.variant = "video-encoder"` the selected model is the
additive ResNet18 128-d ONNX encoder (`backend=local-onnx`).  The fallback
selector keeps the historical fail-open behaviour for an unknown/missing
variant and logs `[io-head] image encoder ...`.

## 3. Isolated verification (sidecar only)

Sidecar build (never `compile.bat`):
`pwsh -File tools\build_parallel.ps1 -Target next -Mode parallel -Jobs 12
-OutDir build\tmp\visioncfg6 -OutExe build\tmp\visioncfg6\phoenix_visioncfg6.exe -UseCcache`
→ 72 TUs, ccache 68 hits / 3 misses, wall 538.2 s, exit 0;
exe 47,977,869 B, sha256
`151B01F9A91480DBFB74699A9C439AC5FAC51F93B366CEFE23B9CD1B2492F17C`.

Frontend harness: `build/tmp/visioncfg6/iso_probe.ps1` runs the sidecar as
`--frontend-only=1` in `build/tmp/visioncfg6/iso` with its own `runtime_store`
and read-only junctions to `runtime_store/models`, `tools`, `Python314` and
`079project_frontend`, port **5113**, no `JEPA_IMAGE_VARIANT` in the
environment (so the config file is the only variant source), real Tiny-ImageNet
images from the `iohead5` probe plan.

`/vision/analyze` (3 images; embedding norm measured from the response):

| arm | model | backend | embeddingDim | norm | nonzero | `imageHead` |
|---|---|---|---|---|---|---|
| **BEFORE** (pre-fix binary `build/tmp/iohead5/phoenix_iohead5.exe`, config still `video-encoder`) | `ijepa_vith14_1k` | `fallback` | **0** | **0.0** | 0 | absent |
| **BEFORE** live :5081 (unchanged production) | `ijepa_vith14_1k` | `fallback` | 0 | 0.0 | 0 | absent |
| **AFTER** (fix, config `video-encoder`) | `video-encoder` | `local-onnx` | **128** | **1.0000000** | **128/128** | present, `enabled=false` |
| AFTER, **isolated project root whose config copy** sets `jepa.image.variant=vision_resnet50_a1_in1k_adapter`, no env | `vision_resnet50_a1_in1k_adapter` | `local-onnx` | 128 | 1.0000000 | 128/128 | present, `enabled=false` |
| AFTER, same isolated config root + env `JEPA_IMAGE_VARIANT=video-encoder` | `video-encoder` (env wins) | `local-onnx` | 128 | 1.0000000 | 128/128 | present, `enabled=false` |
| AFTER, env `JEPA_IMAGE_VARIANT=vision_resnet50_a1_in1k_adapter` (production config) | `vision_resnet50_a1_in1k_adapter` | `local-onnx` | 128 | 1.0000000 | 128/128 | present, `enabled=false` |
| AFTER, env `AI_IMAGE_HEAD_ENABLED=1` (config variant) | `video-encoder` | `local-onnx` | 128 | 1.0000000 | 128/128 | `enabled=true, loaded=true, variantAllowed=true, applied=1..3`, `lastOutputNorm` 13.8356/22.0790/15.9482, `lastCosineToBaseline` 0.28297/0.32169/0.27792, `weightSha256=3216baa2…` |

**Config-application proof.**  `"video-encoder"` is also the shared getter's
default, so that row alone does not prove the file was read.  The decisive arm
therefore ran the same sidecar from an isolated project root
(`build/tmp/visioncfg6/iso_cfgroot`, marked with `compile.bat`/`main.cpp` and a
copy of `config/phoenix.json` with only `jepa.image.variant` changed to
`vision_resnet50_a1_in1k_adapter`) with **no `JEPA_IMAGE_VARIANT`**: it returned
`model=vision_resnet50_a1_in1k_adapter` (`[io-head] image encoder
variant=vision_resnet50_a1_in1k_adapter`).  Adding
`JEPA_IMAGE_VARIANT=video-encoder` to the same root returned `video-encoder`
(env precedence unchanged).  Production `config/phoenix.json` was never edited;
the copy lives under `build/tmp`.

Exact per-image numbers: `build/tmp/visioncfg6/evidence_summary.json`.

Head-arm cross-check (same method as `io_image_head_wiring.md` §5): the cosine
between the baseline-arm and head-arm response embeddings equals
`imageHead.lastCosineToBaseline` to 1e-9 — 0.2829675216 vs 0.2829675313,
0.3216885266 vs 0.3216885285, 0.2779157066 vs 0.2779156990 — so the returned
`embedding` really is the head output, not a status-only claim.
Banner evidence (`stdout_headon.log`):
`[io-image-head] loaded in=128 out=128 normalize=1 bytes=66048 sha256=3216baa2… variant=video-encoder`
and `[io-head] image encoder variant=video-encoder conceptDim=128 targetDim=128 backend=local-onnx`.

### 3.1 Gateway image bridge is unchanged

`build/tmp/visioncfg6/io_bridge_probe.cpp` calls the exact gateway entry point
`MixedModalConceptBridge::encode(packet, 64, "")` (the
`/api/mission/file attachImage` path) and is linked twice without recompiling
product sources: against the pre-fix objects `build/tmp/iohead5/obj_next`
(BEFORE, built 10:23) and against this round's objects
`build/tmp/visioncfg6/obj_next` (AFTER).

| probe | selected variant | backend | dim | norm | FNV-1a | first 8 floats | matrix action |
|---|---|---|---|---|---|---|---|
| BEFORE (config `video-encoder`) | `video-encoder` | local-onnx | 64 | 0.9999999663 | `9819904362003991799` | `-0.12171146, -0.12320777, -0.08638803, -0.07973471, 0.03249323, -0.09759022, -0.04343251, -0.26035556` | added / 1.000000 |
| AFTER (config `video-encoder`) | `video-encoder` | local-onnx | 64 | 0.9999999663 | `9819904362003991799` | identical | added / 1.000000 |
| BEFORE (env adapter) | `vision_resnet50_a1_in1k_adapter` | local-onnx | 64 | 1.0000000439 | `10224638204283519653` | — | added / 1.000000 |
| AFTER (env adapter) | `vision_resnet50_a1_in1k_adapter` | local-onnx | 64 | 1.0000000439 | `10224638204283519653` | — | added / 1.000000 |

Same variant, bit-identical 64-d row (`first8`, norm and FNV-1a match) for both
the config-selected default and the env-selected adapter.

## 4. Same bug on other frontend subprocess settings

The defect is structural, not image-specific: `frontend_server.cpp` performs
**191 typed config reads / 181 distinct dot paths**, all of which silently used
their in-code fallback in the child.  Comparing each literal fallback with
`config/phoenix.json`, **15 effective values change** once the child loads the
shared config (grouped; scan:
`build/tmp/visioncfg6/scan_frontend_cfg.py`):

| group | key | child before (=fallback) | shared config |
|---|---|---|---|
| context | `context.adaptive.shortWindowMaxTokens` | 2048 | 4096 |
| knowledge_probe | `knowledge_probe.crossSessionLearnEnabled` | false | true |
| summary_model | `summary_model.pretrainLines` | 200000 | 1000 |
| summary_model | `summary_model.trainEpochs` | 4 | 1 |
| summary_model | `summary_model.vocabSize` | 32000 | 4096 |
| summary_model | `summary_model.dModel` | 512 | 64 |
| summary_model | `summary_model.nHeads` | 8 | 2 |
| summary_model | `summary_model.nLayers` | 6 | 1 |
| summary_model | `summary_model.dFF` | 2048 | 128 |
| summary_model | `summary_model.maxLen` | 2048 | 128 |
| summary_model | `summary_model.maxTokens` | 1024 | 32 |
| auth | `auth.preferLocalToken` | true (Win) | false |
| chat | `chat.upstreamTimeoutMs` | 25000 | 360000 |
| frontend_server | `frontend_server.httpLog` | false | true |

Startup parameters that the parent already exported as env
(`FRONTEND_PORT`, `AI_API_BASE`, `JWT_SECRET`) were and remain env-driven, so
the listening port / proxy target / JWT secret do not change.  No unrelated
code was modified: the change is only "the frontend child now reads the one
shared config file", which is what `resolveConfig` was always written to do;
the 15 rows above are the expected consequence.

## 5. Files

Modified (product):
* `main_hub_parts/002_section_before_sharedmemoryslice.inc` — `loadSharedRuntimeConfig()`.
* `main_hub_parts/116_section_tail.inc` — child calls it before `setupFrontendServer()`.
* `video_model.hpp` — shared `configuredImageEncoderVariant/Backend()`.
* `external_mixed_modal_io.cpp` — use the shared getters (deleted private copies).
* `frontend_server.cpp` — shared selector for the image model; `imageEncoder` in `/vision/analyze`.

New (scratch/evidence only, under `build/tmp/visioncfg6/`): `iso_probe.ps1`,
`io_bridge_probe.cpp`, `build_bridge_probe.ps1`, `scan_frontend_cfg.py`,
`summarize.py`, `evidence_summary.json`, per-arm raw JSON/logs, probes.

Not touched: `config/phoenix.json`, `phoenix_main.exe`, `compile.bat`,
`compile_gtest.bat`, `build/compile_sources.txt`, live processes, our
`runtime_store/models/**` (read-only), git.

## 6. Honest limits

1. The live processes still run the pre-fix binary; they were deliberately not
   restarted.  A production restart (or the parent supervisor's normal
   reload) is what makes :5081 return `video-encoder`.
2. The "before" sidecar is the pre-fix binary built at 10:23; its image-bridge
   objects are from that build.  The differential probes link the same probe
   source against both object sets — they are not a live-gateway A/B.
3. The 15 config-value deltas in §4 are source/config analysis, not separately
   re-measured end-to-end; the one that this round exercised end-to-end is
   `jepa.image.variant` (and the head flag/knobs through env).
4. The adapter arm proves env precedence and model reporting, not adapter
   accuracy; the head arm reproduces the `io_image_head_wiring.md` §5 head
   status counters, not a new quality claim.
