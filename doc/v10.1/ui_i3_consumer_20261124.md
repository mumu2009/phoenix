# v10.2 — I3 image-head consumer + frontend/UI optimisation (2026-11-24)

Status: **implemented and verified in an isolated sidecar; production NOT
restarted, NOT rebuilt, NOT flipped.** The live gateway (`:5096`, pid 8444), the
frontend (`:5081`) and the llama-servers were never stopped, restarted or
reconfigured; `compile.bat` / `compile_gtest.bat` were not run; no git commit.
The new behaviour is flag-gated and default-OFF.

Round date: 2026-11-24 (+08:00). Prior evidence this builds on:
`doc/v10.1/io_image_head_wiring.md` (the `io.imageHead` seam and its 60-image
A/B), `doc/v10.1/vision_variant_config_fix.md` (the `/vision/analyze` config
fix), `doc/v10.1/capability_roadmap_ideas.md` §I3 (the consumer card),
`doc/v10.1/m2_m3_2026-11-23.md` (hint cache), `doc/v10.1/next_moves_2026-11-24.md`
(the "hint is the product" reading and the M2 ladder).

## 0. Short version

* **A. I3 consumer.** The trained 128→128 head is now consumed by a
  user-visible **visual search** (image → top-K similar images), not just an
  embedding field: `POST /vision/search` ranks a server-side gallery through
  the same `encode()` the runtime uses, behind `vision.search.enabled`
  (**default false**). The app's image-attach panel shows the head badge
  (`head ON/OFF`, dimension) and the top matches. `/vision/analyze` now also
  returns `imageHeadActive`.
  **Measured 1k held-out A/B (isolated sidecar): 1-NN top-1 0.199 → 0.244 =
  +4.50 pp (95 % CI +1.94…+7.06 pp), top-5 +9.80 pp; p95 1599 → 1249 ms
  (ratio 0.78, head cost is 16k MACs, so this is load noise, not a speedup).**
  The +5 pp point-estimate gate is therefore **not met on this 1k subset**
  (it is met on the full 2000-image split: +5.60 pp). Cache-space on the same
  1k subset is +4.10 pp, so the runtime path preserves the head's benefit; the
  miss is subset variance, not preprocessing. Recommendation: keep the flag
  **OFF**; the consumer is ready behind it.
* **B. UI.** The sidebar got an always-visible **system status panel**
  (gateway/llama TCP + HTTP state, window-5 unit-row channel, WAL size, newest
  S1 verdict, hint-cache counters), a compact **"what the model is doing"**
  view (mission state/pressure/deliverable size/rows from the persisted
  autonomy snapshot), and a **cached hint strip** that polls `/context/hint`
  with `refresh:false` only. Isolated measurements: page shell load ≈ 48–60 ms
  typical, FCP 72–108 ms typical, mission-page poll volume 25 → 20 req/min and
  the multi-MB `/api/mission/status` 7 → 4 calls/min; hint polls 2/70 s, and a
  direct 10-poll test gives 8 cache hits + 0 summary-model calls.
* **Live production finding (read-only, not acted on):** while this round was
  running, `/api/health` answered in 6 ms but `/api/system/status` stopped
  answering (>30 s via two independent clients, raw TCP and PowerShell); it
  recovered on its own later without a restart, and hung intermittently under
  mission load. The UI panel therefore renders gateway liveness from a TCP
  probe + log/file facts and labels the HTTP state "无响应"; the gateway status
  poll backs off to 60 s after two failures. See §5. Separate ops item
  (pid 8444 untouched).

## 1. A — the I3 consumer

### 1.1 Why a search endpoint

The roadmap wanted "visual search gets the measured +5.75 pp top-1 instead of a
dim-0 endpoint". The head's output is the concept vector `encode()` already
returns; the smallest honest consumer that a human can see is **rank a gallery
of images by cosine to a query image in that same vector space**:

```
query image ──encode()──> q (head-space 128-d)
gallery      ──encode()──> {g_i}          cosine(q, g_i) ──> top-K {label, score}
```

When `io.imageHead.enabled=true` and the variant matches (`video-encoder`), the
head is applied inside `encode()` exactly as before; the search endpoint needs
no knowledge of it. With the flag off it answers 403 and reads no gallery, so
production is byte-for-byte unchanged.

### 1.2 Endpoint contract

`POST /vision/search` (frontend server, new):

| field | meaning |
|---|---|
| `imageBase64` \| `imagePath` | query image (same decoding as `/vision/analyze`, data: URLs OK) |
| `galleryDir` | optional; overrides `vision.search.galleryDir` |
| `topK` | 1..32 (default 8) |
| `dump` | include the index vectors/ids/labels/paths (eval only; the UI never sets it) |
| `rebuild` | force a re-encode of the gallery |

Response: `{ok, enabled, model, architecture, imageHead, imageHeadActive,
embeddingDim, queryMs, index{source,count,files,skipped,dim,cacheHit,buildMs,
builtMs}, results[{id,label,path,score}]}`.

Gallery scan is recursive (a class-per-directory library works), deterministic
(lexicographic), capped by `vision.search.maxGallery` (default 512), and cached
process-locally until the file count or newest mtime changes. Index building
happens under one mutex; a query after a warm index encodes only the query
image.

Flags (config defaults live in code; no `config/phoenix.json` edit was needed):

| key | env | default |
|---|---|---|
| `vision.search.enabled` | `AI_VISION_SEARCH_ENABLED` | **false** |
| `vision.search.galleryDir` | `AI_VISION_SEARCH_GALLERY_DIR` | empty |
| `vision.search.maxGallery` | `AI_VISION_SEARCH_MAX_GALLERY` | 512 |

`/vision/analyze` gained `imageHeadActive` (boolean) alongside the existing
`imageHead` object, so a UI can render the head state without knowing the
internal keys.

### 1.3 UI consumer

In `App.js`, after `api.visionAnalyze()` succeeds the image panel calls
`api.visionSearch(dataUrl, {topK: 5})` and renders:

* `head ON/OFF · <dim>d` badge (from `imageHeadActive`/`embeddingDim`);
* the top-3 `{label, score}` rows and `索引 N 张 · Dd · head 已启用 · qms`;
* a quiet "视觉检索默认关闭" line on a 403 (flag off is not an error).

A failed search never blocks attaching or sending the image.

## 2. B — UI audit and changes

### 2.1 What was measured before touching anything

The live UI is the React build served by the `--frontend-only=1` child
(`WEB_ROOT=./079project_frontend/build`, index 644 B, `main.*.js` 317,790 B,
`main.*.css` 13,143 B). It polls `/api/system/status` every 15 s on every page,
and the Mission page additionally polls `/api/mission/status`,
`/api/cognition/autonomy/status` and `/api/safety/estop/status` every 8 s.
There was **no hint UI** and **no system-health panel**; the "hint" the
production GPU burns time on is produced for an external poller, not rendered
by this SPA.

### 2.2 Changes (dependency-light, no new runtime service)

| file | change |
|---|---|
| `src/components/StatusPanel.js` (new) | always-visible sidebar panel: gateway TCP + HTTP state, llama TCP, window-5 `unitPosition`/rows/dropped, WAL + main DB size, newest S1 verdict/age, hint-cache hits/misses/model calls, and a compact mission view (state, pressure, deliverable chars, rows, boxes). Polls `/api/status/panel` every 20 s; the gateway `/api/system/status` poll backs off to 60 s after two consecutive failures. |
| `src/components/HintBar.js` (new) | cached hint strip above the composer: `/context/hint` with `refresh:false`, every 30 s (server TTL), only while the tab is visible, one 4 s retry on an empty first hint, silently degrades on failure. |
| `src/App.js` | mounts both; image panel gains head badge + top matches; seeded nothing else. |
| `src/components/MissionPanel.js` | status poll 8 s → 15 s (the full mission payload is multi-MB). |
| `src/api/client.js` | `visionSearch`, `contextHint`, `statusPanel`, `missionStatusCompact`. |
| `src/App.css` | ~120 lines for the panel/hint/match rows (no framework, no dependency). |

Server side (same sidecar build):

| file | change |
|---|---|
| `frontend_server.cpp` | `/vision/search`; `/api/status/panel` (read-only: TCP probes, WAL sizes, gateway log tail, S1 evidence, persisted mission snapshot, hint-cache counters); `imageHeadActive` in `/vision/analyze`. |
| `main_hub_parts/116_section_tail.inc` | `/api/system/status` gains `window5` (config + live counters); `/api/mission/status?compact=1` for a KB-sized polling payload. |
| `autonomy_stack.{hpp,cpp}` | `missionStatusCompact()` (snapshot under lock, serialise outside; no deliverable/genome). |
| `module_overrides/llama_split_backend_client.cpp` | records each unit-row dispatch into `phoenix_ui_status.hpp`. |
| `phoenix_ui_status.hpp` (new) | inline atomics: calls, packets, rows, soft positions, width-dropped, last epoch/age/dim. |

The status panel reads the tree selected by `frontend_server.statusRoot` /
`AI_UI_STATUS_ROOT` (default `.`), which is how the isolated UI could show the
**production** WAL/S1/mission facts read-only.

### 2.3 Before / after (isolated frontend, headless Edge, CDP)

Both arms: `phoenix_main.exe --frontend-only=1`, own cwd/store/auth, own port
(5115 before / 5116 after), production gateway only as a read-only `/api` proxy.
`Network.requestWillBeSent` counts over a 60–70 s window after load; navigation
timing and paint entries from `performance.getEntriesByType`.

| metric | BEFORE (production build/binary) | AFTER (new bundle/sidecar) |
|---|---|---|
| shell `load` | 36.7 ms | 47.9–60.1 ms typical (one 299.8 ms outlier while the 1k image eval was encoding) |
| first contentful paint | 220 ms (before mission: 96 ms) | 72–108 ms typical (320 ms in the outlier run) |
| TTFB | 5 ms | 7.0–7.3 ms |
| JS bundle | 317,790 B | 326,260 B (+8,470 B, +2.7 %) |
| CSS bundle | 13,143 B | 14,746 B (+1,603 B) |
| chat-page polls / 70 s | 4 (`/api/system/status` only) | 12–14 (6–8 system + 4 panel + 2 hint) |
| mission-page polls / 60 s | **25** (mission 7, autonomy 7, estop 7, system 4) | **20** (mission 4, autonomy 4, estop 4, system 5, panel 3) |
| full `/api/mission/status` calls | 7 / min | 4 / min (−43 %) |
| hint requests | 0 (feature absent) | 2 / 70 s, cached endpoint only |

The chat-page count rises because two visible features were added. The
optimisation that matters on that page is the **hint**: the same UI used to
have nothing, while a 3.2 s summary call per poll was being burned by an
external poller. The UI now polls the cached endpoint only; a direct 10-poll
test (below) makes 10 requests, 8 cached hits, 2 cold misses and **0 summary
model calls**.

### 2.4 Hint-cache behaviour (direct 10-poll test)

`POST /context/hint {sessionId, text, mode:"auto", refresh:false}` ×10 against
the isolated frontend (the UI's mount poll had already warmed the entry):

| metric | value |
|---|---|
| polls | 10 |
| `cached=true` | **8** (polls 3–10, consecutive) |
| `cacheAgeMs` across the hits | 411 → 5127 ms (same cached entry, not regenerated) |
| hits delta | +8 |
| misses delta | +1 (poll 1 cold, poll 2 stored the hint) |
| `summaryModelCalls` delta | **0** |
| `hintCache.ttlMs` | 30000 |
| model-call per poll (naive `refresh:true`) | 1 (the path the UI must not use on a timer) |

The cold polls are the empty-first-hint case; the 4 s retry in `HintBar` reuses
the cache and never forces regeneration. A `refresh:true` timer would instead
call the summary model once per poll (the measured ~3.2 s GPU cost that made
the production poll expensive).

## 3. Verification A — 1k-image head-off/on, isolated

Harness: `build/tmp/ui2411/io_eval/` (`build_gallery.py`,
`run_io_head_eval.py`), sidecar `build/tmp/ui2411/phoenix_ui2411.exe`
(sha256 in `io_head_eval.json`), own cwd/store per arm, ports 5120/5121,
`JEPA_IMAGE_VARIANT=video-encoder`, `AI_IMAGE_HEAD_ENABLED=0/1`,
`AI_VISION_SEARCH_ENABLED=1`.

Gallery: the exact 1,000 held-out Tiny-ImageNet images (first 5 of each of the
200 classes) from the `io_training` run's held-out cache, hard-linked into a
class-per-directory gallery. Each arm builds the index through the runtime
`encode()` and dumps the head-space vectors; accuracy is closed-set
leave-one-out 1-NN/5-NN over those exact runtime vectors.

| arm | 1-NN top-1 | 5-NN top-5 | queries p50 / p95 | index build |
|---|---|---|---|---|
| head OFF (`AI_IMAGE_HEAD_ENABLED=0`) | 0.199 (199/1000) | 0.406 (406/1000) | 1147.5 / 1599.4 ms | 1000 imgs, 128-d, 1037.9 s |
| head ON (`=1`, deployed `3216baa2…`) | **0.244** (244/1000) | **0.504** (504/1000) | 1080.6 / 1249.2 ms | 1000 imgs, 128-d, 1023.6 s |
| **delta (ON − OFF)** | **+0.0450 (+4.50 pp)** | **+0.0980** | ratio 0.781 | −1.4 % |

Paired McNemar on the same 1,000 images: 64 baseline-only / 109 head-only,
delta +4.50 pp, SE 1.31 pp, **95 % CI +1.94…+7.06 pp**. Determinism: two
`/vision/analyze` calls on the same image gave `max|Δ| = 0.0`; `skipped=0`,
`applied` increments, `variantAllowed=true`, `inHead/outDim=128`,
`weightSha256=3216baa2…`.

**Gate outcome on this 1k subset: +5 pp top-1 = NOT MET (4.50 pp point
estimate; CI includes 5 pp). p95 ≤1.1× = met (0.78), but the head is 16,512
MACs so the ratio reflects run-to-run load, not a speedup. Mechanism gates
(loaded/applied/variant/dim/determinism/default-off) all met.** For context,
the same 1k images in cache space give +4.10 pp, i.e. the runtime delta is the
same as (even slightly above) the training-preprocessing delta — the runtime
path is not eating the head's gain. The full 2,000-image split recorded
+5.60 pp. The roadmap's kill criterion (<3 pp) is not triggered; the
consumer stays behind the default-off flag and is ready for a profile that
accepts the subset's CI.

Absolute level vs the training read-out: the recorded cache-space baseline is
0.321 top-1 (`io_training` §5.1), but the **runtime** path preprocesses images
differently (`cv::resize(INTER_LINEAR)` on the 64→224 upsample vs the trainer's
PIL bilinear), so its absolute 1-NN level is 0.199. The gate is the **ON−OFF
delta on the same runtime vectors**, which is the comparable number; the
absolute cache-space +5.75 pp is not transferable (the roadmap's documented
domain-shift failure mode).

**Same-1k cache-space reference** (`cache_1k_reference.json`, first 5/class of
the held split, training preprocessing): baseline 0.207 → head 0.248 =
**+4.10 pp** 1-NN top-1 (paired McNemar counts 62 baseline-only / 103 head-only,
SE 1.28 pp, 95 % CI +1.6…+6.6 pp); top-5 0.424 → 0.509 = +8.50 pp. The full
2000-image split is the recorded +5.60 pp (deployed head) / +5.75 pp
(`io_training` head). So on this 1000-image subset the head's cache-space point
estimate is 4.1 pp, i.e. **the +5 pp gate is not met by the point estimate on
this subset even without runtime shift**; the CI includes 5 pp and the full
split meets it. This is reported as measured, not adjusted.

Every 1000-image vector in both arms comes from the shipped `encode()`; the
deployed contract sha256 was re-verified as
`3216baa2200cadfaef4087d62a68e842ddac4b358d9d9afde7f00934289afb2e`.

Gate: **+5 pp top-1** and p95(ON) ≤ 1.1 × p95(OFF); `imageHeadActive` true only
on the ON arm; `/vision/analyze` `embeddingDim=128` on both (the dim-0 hole is
closed by the 2026-11-22 config fix).

## 4. Reproduction

```powershell
cd E:\079\v6.0Alixander\phoenix

# sidecar build (unique output; never phoenix_main.exe)
pwsh -NoProfile -File tools\build_parallel.ps1 -Target next -Mode parallel -Jobs 10 `
  -OutDir build\tmp\ui2411 -OutExe build\tmp\ui2411\phoenix_ui2411.exe -UseCcache

# isolated frontend bundle (NOT 079project_frontend/build)
robocopy 079project_frontend\src build\tmp\ui2411\frontend\src /MIR
cd build\tmp\ui2411\frontend; npm run build

# 1k image-head A/B (builds the gallery first)
.\Python314\python.exe build\tmp\ui2411\io_eval\build_gallery.py
.\Python314\python.exe build\tmp\ui2411\io_eval\run_io_head_eval.py --port 5120 --queries 200

# UI before/after (isolated ports 5115/5116; production read-only)
pwsh -NoProfile -File build\tmp\ui2411\run_ui_iso.ps1 -Exe .\phoenix_main.exe `
  -WebRoot .\079project_frontend\build -Port 5115 -Name before_chat -ObserveSeconds 65
pwsh -NoProfile -File build\tmp\ui2411\run_ui_iso.ps1 -Exe .\build\tmp\ui2411\phoenix_ui2411.exe `
  -WebRoot .\build\tmp\ui2411\frontend\build -Port 5116 -Name after_chat `
  -ObserveSeconds 70 -SeedSession -WaitMs 9000
```

## 5. Live production observation (read-only; not acted on)

At 20:44–20:53 (+08) the live gateway pid 8444 answered
`GET /api/health` in **6 ms** over raw TCP, but `GET /api/system/status` did not
answer: raw TCP read timed out at 6 s, PowerShell HttpClient at 30 s, and the
isolated frontend's proxy returned `504 {"error":"upstream-timeout",
"elapsedMs":3007}`. The process is alive, listening, logging mission
deliberation, RSS 1.48 GB. This endpoint had answered at 20:26 (an isolated
frontend rendered gateway CPU/MEM/UP from it). **It recovered on its own at
~21:01** (raw TCP `200 OK`) with no restart; it hung again intermittently under
mission load during a later probe. So this is a transient status-endpoint
convoy/latency issue, not a dead process. The new panel is designed so this
failure mode is visible, not fatal: gateway liveness comes from a TCP probe,
rows from the `[io-matrix] unit-soft` log tail, WAL/S1/missions from files, and
the gateway-status poll backs off to 60 s after two failures (the local panel
poll stays at 20 s). **Not restarted** (per the standing instruction); this is
flagged as an ops item for the parent/user.

## 6. Honest limitations

1. **The +5 pp gate is not met on this 1k subset** (4.50 pp, 95 % CI
   1.94…7.06 pp). The same subset in cache space gives 4.10 pp, so this is
   subset variance, not a runtime regression; the full 2000 split gives
   5.60 pp. Do not read this round as "the head is now product-on".
2. **Page-load numbers are noisy** (headless Edge, shared box): DCL `load`
   ranged 38–300 ms and FCP 72–344 ms across identical after runs. The bundle
   delta is +2.7 % JS / +1.6 KB CSS; no claim of a load-time improvement is
   made — the claim is that the added panel/hint do not regress it materially.
3. **Hint text in isolation** is the keyword/episodic fallback
   (`[Conversation history: …]`), because the isolated frontend's summary
   backend is a local stub (`SUMMARY_MODEL_USE_TINYLLAMA=false`). The production
   summary backend would produce the one-sentence hint; the cache contract is
   the same.
4. **Visual search is closed-set retrieval**, not a classifier: it ranks a
   gallery the operator points it at; labels are directory names. It does not
   claim image generation (the decoder is baseline-space, see
   `io_image_head_wiring.md` §7).
5. **Index build cost** is ~1 s/image through the one-shot Python ONNX runner
   (1,000 images ≈ 17 min, as measured). The index is cached process-locally;
   a production deployment would precompute or batch it, which is deliberately
   out of scope here.
6. **The mission view reads the persisted autonomy snapshot** (updated per
   persist tick) rather than the in-process manager, because the sidebar must
   work without an authenticated gateway call. It can lag one persist interval.
7. **1k latency is measured on a shared box** while the image-head A/B was
   running alongside the UI probes; p95 is reported as measured, and the gate
   is the ON/OFF ratio, not an absolute SLO.
8. **Production was not flipped**: `vision.search.enabled` defaults to false
   and `config/phoenix.json` was not edited. The production binary does not
   contain these changes.

## 7. Files (this round)

New:
* `phoenix_ui_status.hpp` — unit-row dispatch counters (inline atomics).
* `079project_frontend/src/components/StatusPanel.js`
* `079project_frontend/src/components/HintBar.js`
* `doc/v10.1/ui_i3_consumer_20261124.md` — this document.
* `build/tmp/ui2411/` (scratch: `phoenix_ui2411.exe`, isolated frontend bundle,
  `io_eval/` harness + evidence, `ui_evidence/` screenshots/JSON, probes).

Modified:
* `frontend_server.cpp` — `/vision/search`, `/api/status/panel`,
  `imageHeadActive`.
* `main_hub_parts/116_section_tail.inc` — `window5` in `/api/system/status`,
  `?compact=1` mission route.
* `autonomy_stack.{hpp,cpp}` — `missionStatusCompact()`.
* `module_overrides/llama_split_backend_client.cpp` — record row dispatches.
* `main.cpp` — include `phoenix_ui_status.hpp`.
* `079project_frontend/src/App.js`, `src/api/client.js`, `src/App.css`,
  `src/components/MissionPanel.js`.

Not touched: `config/phoenix.json`, `phoenix_main.exe`, `compile.bat`,
`compile_gtest.bat`, `build/compile_sources.txt`, the live gateway/frontend/
llama-servers, `runtime_store/models/**` (read-only), git.

**Shared working tree note.** While this round was running, a concurrent round
added a `/api/system/status` degraded-mode fix (`system_status_metrics.hpp` plus
edits in `main.cpp` / `116_section_tail.inc`, mtime 21:15–21:21, after the
20:36 sidecar build). Those are **not** part of this round; they respond to the
same status-endpoint incident reported in §5. My sidecar (`4e5e5d77…`) was
built before them and does not include them. My edits are additive and remain
in the tree.

## 8. Evidence index (all under `build/tmp/ui2411/`)

| artifact | what it proves |
|---|---|
| `phoenix_ui2411.exe` (48,203,542 B, sha256 `4e5e5d77…`) | the sidecar used by every run; `phoenix_main.exe` untouched |
| `io_eval/io_head_eval_final.json` | merged 1k arms + gates (pass=false: top-1 gate 4.50 pp) |
| `io_eval/runtime_paired_ci.json` | McNemar 64/109, +4.50 pp, CI +1.94…+7.06 |
| `io_eval/cache_1k_reference.json` | same 1k in cache space: +4.10 pp |
| `io_eval/eval_run.log`, `eval_run_on.log` | arm logs (index counts, latency, retrieval) |
| `io_eval/vectors_off.npy`, `vectors_on.npy`, `paths_*.json` | per-image runtime vectors (audit) |
| `io_eval/gallery_manifest.json`, `gallery/` | the exact 1,000 held-out images (hardlinks) |
| `ui_evidence/iso_before_chat/` | before PNG+JSON+HTML, 4 polls/70 s |
| `ui_evidence/iso_before_mission/` | before mission PNG+JSON, 25 polls/60 s |
| `ui_evidence/iso_after_chat/` | after PNG (panel+hint)+JSON+HTML, 12 polls/70 s, hint_polls 8/10 cached |
| `ui_evidence/iso_after_mission/` | after mission PNG+JSON, 20 polls/60 s |
| `ui_evidence/iso_after_chat_hung/` | the same panel while `/api/system/status` was hung |
| `ui_evidence/ui_metrics_summary.json` | before/after navigation, paint, request-count table |
| `flagcheck2/` | `/vision/search` default-off 403 transcript |
| `run_ui_iso.ps1`, `ui_probe.mjs`, `smoke_vision.ps1`, `syntax_check.ps1` | harnesses |

Production continuity at the end of the round: gateway pid 8444 (started
14:29:24) and frontend pid 32568 (14:29:28) both still own :5096/:5081; no
restart, no rebuild, no config edit, no git commit.



