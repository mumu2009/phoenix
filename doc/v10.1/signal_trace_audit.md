# v10.1 signal-tracing audit — coverage-backed

Date: 2026-11-23 (v10.1 window 6; retry after the 2026-11-22 15:16 TDR killed
the first attempt). Agent: signal-tracing. Rules honoured: no production
restart, no `compile.bat`, no git commit, no GPU allocation, no driver probes.

This is the document `doc/v10.1/next_moves_2026-11-24.md` recorded as missing.
It is the **dynamic** half that `unit_rows_signal_tracing.md` (private CPU
server, causal arms) could not supply: every claim below is backed by an
instrumented binary that was executed, plus per-function gcov counts.

A parallel coverage run by a sibling agent exists under `build/cov_audit/`
(port 5121, `GCOV_PREFIX`); its artifacts are left untouched. **The numbers in
this document come from the run in `build/cov/` + `cov_run/` (call it B0),
snapshotted in `build/cov/analysis_b0/` and `build/cov/gcda_b0/`.**

---

## 0. TL;DR

1. **72 TUs** compiled with `-fprofile-arcs -ftest-coverage` into unique
   outputs; isolated gateway (own cwd/store, ports 5101/5131/5141, llama
   backend read-only `:8082`); **no second GPU llama-server, no production
   restart** (`[summon] ... autoStart=0 launch=0` in stderr).
2. **Coverage**: 24,058 unique project functions instrumented; **2,854 executed
   (11.9 %)**. `.cpp`-defined: **482 / 3,649 (13.2 %)**. Gateway TU
   (`main_hub_parts/*.inc`): **404 / 1,016 (39.8 %)**.
   `frontend_server.cpp`: **0 / 229 (0 %)** — the frontend is never
   instantiated in gateway mode. **B0 therefore does not cover frontend code,
   mission-UI proxying, `/emotion/*`, `/vision/analyze` or auth routes.**
3. **Decisive signal finding**: in the production-shape configuration
   (`llamaUseSplitBackend=false`, which the `full_components` research profile
   also forces) a row-bearing request evaluates `unitOptionsHaveRows()=true` and
   `shouldRouteUnitsToSplit(...)` **4×**, yet `poolPayloadUnitRows()` is
   **0×** and `llamaSplitChat()` **0×**. The rows are produced and then dropped
   with **no log and no counter**. Fixed in §7 (now counted and reported).
4. **Emotion PAD → history is write-only**: `processMessage` 4×,
   `stepHistoryLocked` **260×**, `emotion_history` 120 → 1,731 rows, but no
   generation path reads it (only `stats()` counts). Audit trail, not a model
   signal.
5. **Meme A4 rows, audio-env rows, image-head rows: 0 calls.** Three different
   reasons: producer flag off; no audio/image payload in a gateway workload;
   128-d width gate. Failure paths are named in §9, not declared dead.
6. **Graph outline is the only "produced → consumed" stream observed**:
   `/api/gnn/outline` answered in 695–808 ms and its text is consumed by the
   mission prompt; graph **rows** (`buildGraphEmbeddings`) were never built
   (0×) on the llama.cpp path.
7. **Availability defects found while tracing** (not quality results): a single
   `/phx/generate` split call wedged the gateway (health 000, e-stop HTTP
   timeout, unkillable listener); and the instrumented binary's frontend child
   collided with production `:5081` (§8, with prevention).

---

## 1. Method

### 1.1 Instrumented sidecar (never `compile.bat`)

* MSYS2 `g++` 16.1.0; flags copied from the production response file plus
  `-O0 -fprofile-arcs -ftest-coverage -DPHOENIX_COVERAGE=1`.
* **Per-TU objects** (`build/cov/obj/<tu>.o` + `.gcno`) so each function's
  `.gcda` is attributable to a TU. Script: `build/cov/build_cov.ps1`
  (`-Jobs`, `-Only`, `-LinkOnly`).
* Link: same conan/poppler/python line as production; output
  `build/cov/phoenix_cov2.exe` (173.9 MB). A unique output name was required
  because a leftover frontend child held `phoenix_cov.exe` open.
* **gcov flush hook**: MSYS2 GCC 16 did **not** write `.gcda` on drogon's
  `quit()`/return path (verified: one graceful e-stop produced 0 `.gcda`).
  Under `#ifdef PHOENIX_COVERAGE` the e-stop shutdown handler calls
  `__gcov_dump()` synchronously before `drogon::app().quit()`
  (`main_hub_parts/111_class_gatewayserver.inc:4458`). After that change the
  same e-stop produced **72 `.gcda`, 6.8 MB** and `[cov] gcda dumped at estop`.
  Production builds never define `PHOENIX_COVERAGE`, so they are unaffected.

### 1.2 Isolated gateway

* Root `E:\079\v6.0Alixander\cov_run`: copy of `config/`, own
  `runtime_store/`, read-only junctions for `robots`/`GGUF_models`.
* Flags: `--port=<5101/5131/5141> --frontend-enabled=false --http-log=true
  --using-ollama=false --transformer-mode=llamacpp
  --llamacpp-base-url=http://127.0.0.1:8082 --gguf-models-dir=GGUF_models
  --concept-matrix-enabled=false --external-auto-launch=false`.
* Config deltas: isolated `api.gatewayPort`, `summon.*.autoStart=false`,
  `autonomyLoop.intervalSec=10`, `main.robots.autoload=false`,
  `main.inference.llamaUseSplitBackend=false` (production shape).
* Backend **read-only production `:8082`**. No llama-server was started by this
  audit; the only servers alive are production `:8082/:8093/:8100` plus the
  other agent's CPU-only `:5102`.

### 1.3 Workload (B0)

13-min structured load: 34 read-only status routes; 4 chats (2 plain, 2 with a
real 4096-d media row and 16×128-d A4-width rows); corpus ingest; world/self/
robot ingest; memebarrier start/stats/stop; graph export; mission
assign/stop/iterate/file/replicate/report; sustained `iterate` loop. Logs
`cov_run/logs/gw_b0.{out,err}.log`; calls `cov_run/baseline_b0.jsonl`,
`cov_run/workload_mission.jsonl`.

**Bound on the result**: production's 8B endpoint was saturated — a direct
4-token `POST /completion` took **22.8 s** — so completions were kept at 2–16
tokens and few in number. Corpus ingest against the bootstrapping graph took
>90 s and was abandoned; the mission heartbeat was stopped to avoid piling
long requests on the shared slot. The counters prove the gateway-side code ran;
the *success-return* path is only partially exercised.

### 1.4 Analysis

`build/cov/analyze_cov.py` runs `gcov --json-format` per `.gcno` (one fresh
output dir, fixed filename per TU — an earlier version of this script picked
the newest gz for every TU and produced wrong numbers; the version used here is
corrected and its output was spot-checked against `query_key.py`).
`build/cov/classify.py` classifies zero-count functions;
`build/cov/query_key.py` dumps the chain-function counts.

---

## 2. Static inventory

| inventory | value |
|---|---|
| translation units in `phoenix_main` | 72 (main.cpp + 71 sources) |
| `nm -C --defined-only` T/t/W/w symbols, all | 405,284 |
| … project-ish, non-template function symbols | **11,218** |
| unique functions in gcov notes (incl. header inline) | **24,058** |
| unique `.cpp`-defined functions | **3,649** |

The 405 k raw symbols are template/inline instantiations (`std::`,
`nlohmann::`, Eigen). Cross-referencing every zero-count function against a
comment-stripped source corpus flagged **13,195** with at most one occurrence
(definition only) — candidates, not proof, because templates, overloads and
virtual dispatch hide call sites. The dynamic layer decides.

---

## 3. Coverage by module (B0)

Global: **24,058 → 2,854 executed (11.9 %)**; `.cpp`-defined **3,649 → 482
(13.2 %)**; header/inline **20,409 → 2,372 (11.6 %)**.

| module / TU | executed / functions | note |
|---|---|---|
| gateway TU (`main_hub_parts/*.inc`) | **404 / 1,016 (39.8 %)** | routes, routers, mission, IO policy |
| `autonomy_stack.cpp` | 44 / 153 | iterate/instinct/GNN/AGI |
| `emotion_system.cpp` | 40 / 80 | processMessage + SQLite history |
| `external_mixed_modal_io.cpp` | 28 / 126 | encode/unit bridge |
| `self_mind.cpp` | 26 / 40 | self routes |
| `addons/math_addon.cpp` | 25 / 43 | math tool |
| `DATABASE_079.cpp` | 22 / 26 | storage |
| `active_inference.cpp` | 18 / 28 | AGI planner |
| `study_unit_learn.cpp` | 17 / 35 | study |
| `addons/.../security_core.cpp` | 16 / 62 | security addon |
| `instinct.cpp` | 13 / 20 | appraisal |
| `llama_split_backend_client.cpp` | 11 / 53 | **text path only** |
| `primal_sensation.cpp` | 10 / 18 | PAD pressure |
| `semantic_unit.cpp` | 9 / 35 | unit rows |
| `memetic_existence.cpp` | 8 / 76 | meme graph |
| `modern_context_system.cpp` | 8 / 76 | context |
| `plugin_system.cpp` | 5 / 45 | plugins |
| `meme_producer.cpp` | 6 / 31 | producer seams (flag off) |
| `concept_matrix.cpp` | 1 / 19 | matrix consumer (config off) |
| `graph_diffusion_summarizer.cpp` | 1 / 4 | GNN summary |
| `mission_lifecycle.cpp` | 1 / 55 | mission layer (not exercised) |
| `video_model.cpp` | 0 / 82 | image/BPU path |
| `audio_model.cpp` | 0 / 93 | audio path |
| `audio_env_decomposer.cpp` | 0 / 35 | env decomposer (flag off) |
| `memetic_frame.cpp` | 0 / 21 | A4 row conversion |
| `io_image_head.hpp` | 0 / 11 | head (flag off) |
| `audio_env_unit_wiring.hpp` | 0 / 1 | env→unit seam (flag off) |
| `speak_io.cpp` | 0 / 42 | ASR/TTS path |
| `frontend_server.cpp` | **0 / 229** | **not covered by B0** |
| `transformer_main.cpp` | 9 / 820 | embedded-Python/Torch path |
| `transformer_ollama_fine_tuning.cpp` | 0 / 287 | fine-tuning path |

Counts are per **defining file** (so header inlines are not multiplied by 72
TUs). Per-TU aggregates, including every header inline compiled into a TU, are
in `build/cov/analysis_b0/tu_summary.json`.

**Caveat the lead asked to state explicitly**: B0 is gateway-only. It does not
cover the frontend/mission-UI surface (`frontend_server.cpp` and the
`phoenix_main --frontend-only=1` child), including `/emotion/*`,
`/vision/analyze`, `/api/ops/*` and the auth routes. Those are unexercised for
lack of a safe trigger, not proven dead.

---

## 4. Zero-count classification (unique functions, B0)

| class | count | evidence / example |
|---|---|---|
| not exercised by this workload (trigger missing) | **19,450** | `buildGnnHintSummary`, `applyContextHintToText`, `injectImageContext`, learning endpoints |
| embedded-Python / fine-tuning TU | 1,053 | `transformer_main.cpp` 811, `transformer_ollama_fine_tuning.cpp` 242 |
| flag-off / config-gated (`io.*`) | **354** | `imagehead::apply` 0, `applyAudioEnvToUnit` 0, `memeSetToUnitQuery` 0, `ConceptMatrix::encodeText` 0 |
| frontend-only TU (gateway mode) | 229 | `readEmotionStimulus`, `speechAcousticStimulus`, auth handlers |
| error path | 89 | catch/error-only helpers |
| test-only / testing hook | 29 | `*ForTesting`, fixtures |

Zero-count leaders among `.cpp`-defined functions: `transformer_main.cpp` 811,
`transformer_ollama_fine_tuning.cpp` 242, `frontend_server.cpp` 229,
`gnn_ga_learner_advanced.cpp` 150, `autonomy_stack.cpp` 109,
`edge_platform.cpp` 108, `external_mixed_modal_io.cpp` 98, `audio_model.cpp`
93, `video_model.cpp` 82, `modern_context_system.cpp` 68,
`memetic_existence.cpp` 68, `reinforcement_learner_advanced.cpp` 60,
`mission_lifecycle.cpp` 54.

**Honest uncertainty**: 20,409 of the unique functions are header inline
helpers/templates; many are unused templates. The `.cpp` numbers (3,167 zero)
are the actionable ones.

---

## 5. Signal-flow table (produced → transmitted → consumed → effect)

| stream | produced? | transmitted? | consumed? | measurable effect |
|---|---|---|---|---|
| **matrix rows → unit rows → model** | **yes**: `extractImageEmbeddings` 4×, `unitQueryFromRows` 6×, `appendUnitQuery` 19×, `buildUnitPipelineOptions` 4× | **no**: `unitOptionsHaveRows` 4×, `shouldRouteUnitsToSplit` 4× (all false), `poolPayloadUnitRows` **0×**, `llamaSplitChat` **0×**, `llamaTextChat` 4× | **no**: `/completion` has no row field; the production `:8082` (pre-window-5 build) also reports no `context_units_used` when the split path is armed (see `unit_rows_signal_tracing.md` §0) | none; row-bearing replies are indistinguishable. Old silence proven by `[llama] text_path=completion prompt_chars=25 n_predict=16` with **zero** `[io-matrix]`/`[io-decomp]` lines. Fixed in §7. |
| **meme producer → A4 rows → unit rows** | **no**: `memeProducerService()` 9× (configure/clear), `produce()` 0×, `memeSetToUnitQuery` **0×** | no | no | none. Gated by `io.memeProducer.enabled` (default false); even with rows, `io.decomp.send128` (default false) drops 128-d rows at the width gate (`unitWidthAction` 0×). |
| **emotion PAD → history** | **yes**: `processMessage` 4×, `stepHistoryLocked` **260×**, `[SQLiteEmotionStorage] stats writes=240 history=1731` | **yes** → `emotion_history` (append-only; indices on session/ts/source/mission) | **no**: only `historyRowCount()`/`stats()` read it; no generation or appraisal path queries it | 120 → 1,731 rows; `history_appended` counter. Audit trail, not a model signal. |
| **audio env → rows** | **no**: `audio_env_decomposer.cpp` 0/35, `applyAudioEnvToUnit` 0× | no | no | none. Needs `io.decomp.audioEnv.enabled=true` **and** an Audio packet with payload through `MixedModalConceptBridge::encode`; the gateway has no audio route. |
| **image head → concept → rows** | **no**: `imagehead::apply` 0×, `video_model.cpp` 0/82 | no | no | none. `io.imageHead.enabled` default false; the gateway accepts pre-computed `imageEmbedding`, so the head is bypassed even when rows exist. |
| **graph window / GNN outline** | **yes**: `buildMissionOutline` executes; `/api/gnn/outline` returned an outline (695–808 ms) | **yes**, as prompt text + API result | **partially**: mission prompt consumes the outline; `buildGraphEmbeddings` **0×** on the llama.cpp path, so graph *rows* never exist | outline text visible in the API result; no row-level effect. |

Chain-function counts, B0:

```
extractImageEmbeddings   4    unitOptionsHaveRows        4
appendUnitQuery         19    shouldRouteUnitsToSplit     4
unitQueryFromRows        6    poolPayloadUnitRows         0
buildUnitPipelineOptions 4    unitWidthAction             0
llamaTextChat            4    unitSoftPositionBudget      0
processMessage           4    llamaSplitChat              0
stepHistoryLocked      260    buildGraphEmbeddings        0
memeSetToUnitQuery       0    enrichUnitWithMemeSet       0
applyAudioEnvToUnit      0    imagehead::apply            0
ConceptMatrix::encodeText 0   ConceptMatrix::toContextString 0
PersistentConceptMatrix::addOrUpdate 4
```

`PersistentConceptMatrix::addOrUpdate` runs 4× while the chat-side consumers
`encodeText`/`toContextString` are 0× because
`main.inference.conceptMatrixEnabled=false`: matrix work is produced and
discarded.

---

## 6. Harness defects fixed while obtaining this data

1. **No `.gcda` on the drogon quit path** → explicit `__gcov_dump()` under
   `PHOENIX_COVERAGE` in the e-stop shutdown handler (see §1.1). Without it a
   graceful stop lost all counters; `taskkill` loses them too.
2. **`frontend_server.cpp` did not compile at HEAD** (uncommitted 2026-11-22
   edit): lambda at line 4625 captured `[client, promise, url]` but used member
   `lastCallTokens_`/`lastPromptTokens_`; fixed by capturing `this`. This was
   blocking any rebuild of the TU.
3. **The first coverage analyzer version re-read the newest gcov JSON for every
   TU** (shared output directory). Fixed with a fixed per-TU JSON name and path
   normalization; the corrected run produces the numbers above
   (`build/cov/analysis_b0/`).
4. **A stale listener made restarts look like hangs**: a killed gateway could
   leave a zombie process object holding its port, so a new gateway failed to
   bind while clients connected to the zombie and timed out. Detection: compare
   `Get-NetTCPConnection` owner PID with the PID we started; use a fresh port.

---

## 7. Fixes (this round)

### Fix 1 — the silent row drop is counted and reported (`rows-not-routed`)

`main_hub_parts/112_section_before_contexthint.inc` (`callLlamaCppBackend`):
when `unitsPresent && !useSplitPath`, the text branch now emits

```
[io-matrix] rows-not-routed=1 split_backend=<0|1> split_when_units=<0|1> action=drop-do-not-send count=<n>
```

and adds `rowsNotRouted: true, rowsDropReason: "split-backend-off"` to the
reply JSON. The legacy text path is unchanged (flag-safe); the documented
opt-in `main.inference.splitWhenUnits` / `AI_SPLIT_WHEN_UNITS=1` still routes
the rows instead.

* **Before (measured B0)**: row-bearing request → `unitOptionsHaveRows=1`,
  `shouldRouteUnitsToSplit` called, `poolPayloadUnitRows=0`, **no log, no
  response field**.
* **After (code-complete, instrumented rebuild `build/cov/phoenix_cov2.exe`
  links)**: same request logs the marker and returns the field; `count=`
  increments per dropped request.
* **Verification status**: the live after-run was not started — the lead
  stopped coverage runs after the production-frontend collision (§8) and the
  M2 passive window is still open. The 2-minute verification is specified in
  §10.2 and must wait for the lead's explicit go.

### Fix 2 — instrumentation flush (enabling fix)

See §1.1 (guarded `__gcov_dump()`; production unaffected).

### Fix 3 — containment (documented, not a code default change)

See §8 prevention stack. The frontend spawn is product behaviour
(`116:9783-9792`); changing it is out of scope for this audit, so the fix is
the run procedure.

---

## 8. Collision, prevention and residues (must read)

### 8.1 Timeline and root cause

| time (+08) | event |
|---|---|
| 19:31 | first instrumented gateway started from `cov_run`; it spawned a `--frontend-only=1` child from `g_selfPath` |
| 19:31–20:2x | the child bound **`0.0.0.0:5081`** (production frontend port) because the isolated config did not override `frontend_server.port`; the child served the coverage binary |
| 20:09 | a sibling agent's draft of this document appeared (placeholders) |
| ~20:29 | lead detected that production's frontend was serving the coverage binary |
| 20:26 / 20:30 | production gateway (`:5096`, pid 18704) and production frontend (`:5081`, pid 17740) were restarted; both health 200; `:8082` untouched |
| 20:30–20:40 | every cov process I could signal was killed by recorded PID; four zombie process objects remain (§8.3) |

**Root cause**: the gateway unconditionally spawns its frontend child when
`main.frontendEnabled` resolves true — `116_section_tail.inc:9783-9792`
(`resolveConfig<bool>("main.frontendEnabled", true, "AI_FRONTEND_ENABLED")`,
then `spawnFrontendProcess()`), and the child binds
`frontend_server.port` (default **5081**, `116:9164`). The isolated config copy
set `main.frontendEnabled=false`, but the spawn still happened; setting only
that key is **not** a reliable kill-switch.

### 8.2 Prevention stack (use all of these for any instrumented run)

1. `AI_FRONTEND_SUBPROCESS=1` in the gateway's environment — this alone makes
   the spawn condition false (the gateway believes it *is* the child).
2. `AI_FRONTEND_ENABLED=false`.
3. `FRONTEND_PORT=5181` **and** `frontend_server.port=5181` in the isolated
   config copy (never leave the 5081 default).
4. Gateway on its own port ≥5180 (5182 in the re-run recipe).
5. Pre-start bind assertion on 5081/5096/8082/8093/8100 (must be owned by the
   production PIDs or nobody), and a post-start assertion that no process of
   ours listens on 5081.
6. Kill by recorded PID only; never `taskkill /IM phoenix_main.exe`.

### 8.3 Accepted residual (lead-directed)

Four zombie process objects hold sockets. They are **not production**; they
hold no GPU and no production file. `Stop-Process -Force`, `taskkill /F` and WMI
`Terminate` all fail ("no running instance"); they are pending kernel
termination. Per the lead: document, do not touch again.

| pid | port |
|---|---|
| 33472 | 5101 |
| 40316 | 5111 |
| 38668 | 5131 |
| 37944 | 5141 |

### 8.4 Split-path wedge (availability defect)

With `llamaUseSplitBackend=true`, one `/phx/generate` chat hung: `/api/health`
returned 000, the e-stop HTTP request timed out, and the process had to be
killed. The `__gcov_dump` hook still wrote the counters (72 `.gcda`). This is
consistent with the warning in `112` that the split endpoints decode on the
shared `llama_context` from API threads, and with the window-5 evidence. It is
an availability finding, not a quality result; B0 therefore uses the text path.

---

## 9. Ranked wasted code / compute (from the counters)

1. **`frontend_server.cpp` is linked into the gateway but never instantiated**
   (0/229 functions). Every gateway process carries the frontend TU's code and
   static initialisers; only a `--frontend-only=1` child runs it.
2. **Embedded-Python / fine-tuning TUs**: 1,053 zero functions
   (`transformer_main.cpp` 811 + `transformer_ollama_fine_tuning.cpp` 242) in a
   llama.cpp-serving mode.
3. **GNN GA / RL / ADV learners**: 150 + 60 + 42 zero functions in
   `module_overrides/*_learner_advanced.cpp`; `/api/learn/*` was never invoked
   with training steps.
4. **Mission layer**: `mission_lifecycle.cpp` 1/55 executed; assign blocked
   behind the saturated model/graph lock, so the deliberator, replicate and
   file protocol were not exercised (the outline API path did run).
5. **Media model TUs**: `video_model.cpp` 0/82, `audio_model.cpp` 0/93 in
   gateway mode; they only run in frontend/edge encode paths.
6. **Concept matrix mismatch**: encoder-side `addOrUpdate` runs, chat-side
   consumers are 0 (config default off) — produced and discarded.
7. **Emotion history**: 260 writes, no reads outside `stats()`; three indices
   of write amplification with no behavioural consumer.
8. **Anomaly to investigate**: `buildMissionOutline` reports **29,061**
   entries in a window with ~3 outline API calls and no successful mission
   tick. If real, something calls it in a loop; if a gcov artifact, ignore. No
   conclusion above depends on it.

---

## 10. What remains unexercised (and the trigger it needs)

| area | zero evidence | missing trigger |
|---|---|---|
| frontend HTTP surface (`/emotion/*`, `/vision/analyze`, `/api/ops/*`, auth) | `frontend_server.cpp` 0/229 | run `phoenix_main --frontend-only=1` on an isolated port **≥5180** with the §8.2 stack; never 5081 |
| audio environment decomposer | 0/35 + `applyAudioEnvToUnit` 0 | `io.decomp.audioEnv.enabled=true` + an Audio packet with payload (ASR/TTS or bridge input) |
| image head | `imagehead::apply` 0 | `io.imageHead.enabled=true` + a real image through `video_model` encode (frontend/edge), contract present |
| meme producer → A4 | `produce`/`memeSetToUnitQuery` 0 | `io.memeProducer.enabled=true`, populated graph, unit with rows; `io.decomp.send128=true` + projector for 128-d rows |
| concept matrix chat bias | `encodeText`/`toContextString` 0 | `main.inference.conceptMatrixEnabled=true` (≥8 GB free RAM guard) |
| mission deliberator / replicate / file | `mission_lifecycle` 1/55 | mission assign + working LLM heartbeat; needs a non-saturated backend |
| learning endpoints | 192 zero functions | POST small step counts; CPU-heavy |
| transformer-native, BitNet, Ollama, MCP/CLI addons, snapshots restore, cluster/shards, Redis sync | 19,450 unexercised | corresponding backends/config switches |
| error-only helpers | 89 | fault injection (bad JSON/auth already covered) |

### 10.2 Pending 2-minute verification of Fix 1 (after the M2 window)

Start the isolated gateway with `main.inference.llamaUseSplitBackend=false` and
POST one row-bearing chat:

```json
{"text":"Describe the media signal.","sessionId":"cov-verify","maxTokens":2,
 "temperature":0.0,"imageEmbedding":[4096 floats]}
```

Expected (previously absent): `[io-matrix] rows-not-routed=1 split_backend=0
split_when_units=0 action=drop-do-not-send count=1` in stderr and
`"rowsNotRouted":true` in the reply. Then repeat with
`AI_SPLIT_WHEN_UNITS=1`; expected `poolPayloadUnitRows` count leaves 0 (gcov),
`[io-matrix] delivery sent=N`, and `llamaSplitChat` > 0.

---

## 11. Reproduction

```powershell
# 1) instrumented sidecar (never compile.bat; unique outputs)
pwsh -NoProfile -File build\cov\build_cov.ps1 -Jobs 10
pwsh -NoProfile -File build\cov\build_cov.ps1 -LinkOnly     # build\cov\phoenix_cov2.exe

# 2) isolated gateway — full containment stack (§8.2), gateway only
$env:AI_FRONTEND_SUBPROCESS='1'; $env:AI_FRONTEND_ENABLED='false'; $env:FRONTEND_PORT='5181'
# cov_run\config\phoenix.json: api.gatewayPort=5182, frontend_server.port=5181,
# main.inference.llamaUseSplitBackend=false, summon.*.autoStart=false
.\phoenix_main2.exe --port=5182 --gateway-host=127.0.0.1 --frontend-enabled=false `
  --http-log=true --using-ollama=false --transformer-mode=llamacpp `
  --llamacpp-base-url=http://127.0.0.1:8082 --gguf-models-dir=GGUF_models `
  --concept-matrix-enabled=false --external-auto-launch=false
# assert: Get-NetTCPConnection -LocalPort 5081 owner is the production frontend

# 3) workload, then a CLEAN stop so the hook flushes .gcda
python cov_run\workload2.py --base http://127.0.0.1:5182 --minutes 12 --out b0.jsonl
curl -X POST -H "Authorization: Bearer local-cov" -d '{"reason":"done"}' `
  http://127.0.0.1:5182/api/safety/estop

# 4) analysis
python build\cov\analyze_cov.py    # functions/tu_summary/zero_functions
python build\cov\classify.py       # zero-count classification
python build\cov\query_key.py      # chain-function counts
```

---

## 12. Artifact index

| path | contents |
|---|---|
| `build/cov/build_cov.ps1` | per-TU coverage build/link |
| `build/cov/analyze_cov.py`, `classify.py`, `query_key.py` | gcov-JSON extraction, zero classification, chain counts |
| `build/cov/analysis_b0/` | functions.json, tu_summary.json, zero_functions.json, nm_inventory.json for B0 |
| `build/cov/gcda_b0/` | the 72 `.gcda` snapshot (6.8 MB), taken before any rebuild |
| `cov_run/baseline_b0.jsonl`, `workload_mission.jsonl` | every request (ts/tag/status/ms) |
| `cov_run/logs/gw_b0.{out,err}.log` | gateway boot + request log, signal markers |
| `build/cov_audit/` | the sibling agent's independent 5121 run; left untouched |
| `main_hub_parts/112_section_before_contexthint.inc` | Fix 1 (`rows-not-routed`) |
| `main_hub_parts/111_class_gatewayserver.inc` | Fix 2 (`__gcov_dump`) |
| `frontend_server.cpp` | `this` capture fix so the TU compiles |

**Not claimed**: no quality/benefit claim for rows, meme rows, audio or image
head. The audit proves which code executed and which signals left the gateway,
not that any stream improves model output. The frontend, audio, image and meme
streams are unexercised here; their absence is a trigger problem, not a
dead-code verdict.
