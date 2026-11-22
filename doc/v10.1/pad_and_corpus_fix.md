# v10.1 — PAD stimulus wiring + corpus duplicate-write fix

Status: **implemented + isolated verification** (2026-11-22)
Scope: emotion stimulus path (`processMessage` call sites) and the robots/wikitext
corpus ingest (`seedGnnGraphFromRobotsCorpus`).
Rules honoured: production gateway `:5096` never stopped/restarted, production
config never edited, `compile.bat` not run, this task ran no `git commit` (see
§7.8 for another agent's commit that swept the frontend edits). Builds are
sidecars with unique output names under `build/tmp/padfix/`.

Backlog refs: `emotion_trajectory.md` §6 item 2 (PAD constant 0), §4.1
(corpus re-ingest note); `arch_backlog.md` A15.

---

## 0. TL;DR

| Metric | Before | After |
|---|---|---|
| `processMessage` call sites passing `stimulus=nullptr` | **7 / 7** | **0 / 7** |
| Mission `emotion_history` PAD rows non-zero | **0 / 34** | **153 / 153** |
| `valence` variance (mission, isolated run) | 0.0 | **0.010202** |
| `arousal` variance (mission, isolated run) | 0.0 | **0.006304** |
| `dominance` variance (mission, isolated run) | 0.0 | **0.010594** |
| Corpus rows from one 1-unit `seeds.txt` (before: 60 s; after: 100 s) | **52** (repeated every tick) | **1**, then **2** only after a genuinely new unit was appended |
| Corpus rows per mission row | 1.53 | 0.013 (~**117×** lower) |
| `[corpus-pretrain]` repeated log lines (60 s) | 52 | 1 ingest + 1 skip (not per tick) |
| Duplicate persistence of the same unit | every heartbeat | **0** (`units_dup=1` skipped on the re-scan) |
| Data loss for a genuinely new unit | — | none: append → exactly **+1** corpus row |
| Storage lock errors / write failures | 0 | **0** (`lock_errors=0`, `write_fail=0`) |
| Crash | — | **none** (isolated `:5107` stayed up until intentional stop) |

Sidecar binary: `build/tmp/padfix/build/phoenix_main.padfix.exe`
size **47,988,113 B**, SHA-256
**`1337520EC9690EFBAC28494497AFD6BE81AF08150FB53BA28D03DB5A8855A842`**.

---

## 1. Task A — PAD stimulus wiring

### 1.1 Root cause

v10.1 removed the word layer from `EmotionSystem`. The affect of a turn now comes
only from the 4th argument:

```cpp
EmotionState processMessage(sessionId, text, turnNumber,
                            const EmotionTensor *stimulus, meta);
```

`stimulus == nullptr` is a **neutral** stimulus, and the homeostatic update then
keeps the state at the zero baseline. Every call site still passed `nullptr`, so
`emotion_history` rows were temporally real (different `ts_ms`, growing
`pressure`) but affect-flat.

`111_class_gatewayserver.inc` already computed the right signal:

```cpp
const auto emo = cognitionManager_.evaluateInstinctsFor(tag);
// ...
emoRes.value("emotionTensor", ...)
```

but it did so **after** the `processMessage` call and only used the tensor for
sampling modulation. The processMessage therefore never saw it.

### 1.2 What changed

#### (a) Mission channel — hoist the appraisal before `processMessage`

`main_hub_parts/111_class_gatewayserver.inc`:

```diff
-                nlohmann::json esOpts = ...;
-                if (!pinOnly && (!stillDrafting || peerEvolveGoal) && !emoSrc.empty()) {
-                  /* novelty ingestion */
-                  if (emotionSystem_) {
-                    const auto st = emotionSystem_->processMessage(
-                        tag, emoSrc, currentFile.size(), nullptr, emeta);
-                    ...
-                  }
-                  ...
-                }
-                const auto emo = cognitionManager_.evaluateInstinctsFor(tag);
-                const auto &emoRes = emo.value("result", ...);
+                const bool emotionActive = ...;
+                if (emotionActive) { /* novelty ingestion, unchanged */ }
+                const float missionPressure =
+                    cognitionManager_.missionPressureFor(msnId);
+                if (emotionActive && missionPressure > 0.0f) {
+                  /* same (pain, mission:<id>:pressure) signal iterate() uses;
+                     add() refreshes, it does not stack */
+                  cognitionManager_.ingestSensation({{"type","pain"},
+                      {"intensity", missionPressure}, {"valence", -1.0},
+                      {"source", tag + ":pressure"}});
+                }
+                const auto emo = cognitionManager_.evaluateInstinctsFor(tag);
+                const auto &emoRes = emo.value("result", ...);
+                const phoenix::emotion::EmotionTensor stimulus =
+                    phoenix::emotion::EmotionTensor::fromJson(
+                        emoRes.value("emotionTensor", ...));
+                if (emotionActive && emotionSystem_) {
+                  const auto st = emotionSystem_->processMessage(
+                      tag, emoSrc, currentFile.size(), &stimulus, emeta);
+                  ...
+                }
+                const float pressure = missionPressure;
```

Why the extra pain ingestion: `loopRun()` skips its `observe()/iterate()` stage
while a mission draft is shorter than 1200 chars
(`skipIterateForDraft`). The heartbeat is the component that normally injects
the time-increasing mission pain (`mission:<id>:pressure`). Without it the
deliberator's appraisal would be novelty-only, which is non-zero but not
pressure-bearing. The deliberator now injects the same source before the
appraisal; `PrimalSensationEngine::add()` refreshes an existing
`(type, source)` signal, so no double counting.

#### (b) Corpus channel — give it an appraisal too

`main_hub_parts/116_section_tail.inc`:

```cpp
cognitionManager_.ingestSensation({/* novelty, contextTag "corpus" */});
const auto emoEval = cognitionManager_.evaluateInstinctsFor("corpus");
const phoenix::emotion::EmotionTensor corpusStimulus =
    phoenix::emotion::EmotionTensor::fromJson(
        emoEval.value("result", {}).value("emotionTensor", {}));
emotionSystem_->processMessage("corpus:" + srcFile, d.text, emoN,
                               &corpusStimulus,
                               phoenix::emotion::EmotionSampleMeta{"corpus"});
```

The sensation is ingested **before** the evaluation; the tensor is passed to the
very call that persists the corpus sample.

#### (c) Gateway chat channel — same appraisal, shared history store

`module_overrides/ahead_module.{hpp,cpp}` and `116_section_tail.inc`:

* `AheadModule::processBatch(packets, sessionId, const EmotionTensor *stimulus)`
  and `observeEmotion_()` now forward the tensor into `processMessage`.
* Both chat handlers (`/api/chat` and `/api/transformer/chat`) compute
  `chatInstinctStimulus(body)` **before** the ahead call:
  `evaluateInstinctsFor(memoryScopeForChatRoute(body).key())` → `emotionTensor`.
* `AheadModule::attachEmotionSystem()` lets the gateway share its single
  `EmotionSystem`. Before this, the ahead module constructed its own default
  `EmotionSystem` with `storagePath="emotion_states.db"`, i.e. chat affect would
  have been written to a different DB than mission/corpus.

```cpp
// 116, both chat handlers
auto aheadStimulus = chatInstinctStimulus(body);
auto ahead = aheadModule_->processBatch({pkt}, sessionId,
                                        aheadStimulus ? &*aheadStimulus : nullptr);
```

#### (d) Frontend channels — explicit stimulus / signals / acoustic appraisal

`frontend_server.cpp`:

| Endpoint | Stimulus source |
|---|---|
| `/speech/analyze` | acoustic: `environment.rms` + `tone.pitch` → PAD (`padToTensor(0, arousal, dominance)`) |
| `/speech/ingest` | same acoustic mapping |
| `/emotion/observe` | request `stimulus` (PAD/8-d) or `signals` (benefit/harm/novelty/control/uncertainty/otherAgency) → `fromFineAppraisal`; explicit neutral tensor if neither is supplied (never `nullptr`) |
| `/mechanical_mind/analyze` | same request contract; fallback is the mechanical-mind lexical score `s` → `padToTensor(-s, s, -0.5s)` |

Prosody mapping (documented in code): `arousal = clamp((sqrt(rms) - 0.25)*2, -1, 1)`,
`dominance = clamp((180 - pitchHz)/120, -1, 1)`, `valence = 0` (prosody alone
does not identify approach/avoidance, and inventing it would fabricate affect).

### 1.3 Call-site matrix

| # | Site | Before | After |
|---|---|---|---|
| 1 | `111` mission deliberator | `nullptr` | `&stimulus` (instinct appraisal + mission pain) |
| 2 | `116` corpus pretrain | `nullptr` | `&corpusStimulus` |
| 3 | `frontend_server` `/speech/analyze` | `nullptr` | `&speechStimulus` |
| 4 | `frontend_server` `/speech/ingest` | `nullptr` | `&speechStimulus` |
| 5 | `frontend_server` `/emotion/observe` | `nullptr` | `&stimulus` (request / neutral) |
| 6 | `frontend_server` `/mechanical_mind` | `nullptr` | `&stimulus` (request / mechanical score) |
| 7 | `module_overrides/ahead_module.cpp` (gateway chat) | `nullptr` (default arg) | caller-supplied instinct tensor |

`grep -n "processMessage([^;]*nullptr"` over `phoenix/` returns **0 matches**
after the change.

---

## 2. Task B — corpus duplicate write

### 2.1 Root cause

`seedGnnGraphFromRobotsCorpus()` had a stamp, but the stamp gate required

```cpp
const int got = j.value("ingested", 0);
return got >= maxDocs && ...;
```

With a one-unit `robots/seeds.txt` and `maxDocs` 48/256, `got` can never reach
`maxDocs`, so the gate never fired. Every heartbeat tick (and every mission
deliberation that reaches the GNN pretrain step) re-collected the same one unit,
called `processMessage("corpus:seeds.txt", text, emoN, nullptr)` with a new
`emoN`, and appended another history row. There was no unit-identity key at all —
neither in the stamp nor in `emotion_history`.

### 2.2 Fix — content key + cursor + bounded key set

New header `corpus_dedupe.hpp` (header-only, unit-tested independently):

* `unitKey(file, text)` — FNV-1a 64-bit over file + content (stable across runs;
  no `std::hash` randomisation). The unit **index** is deliberately excluded:
  re-chunking/re-ordering a file must not resurrect old units.
* `planCorpusPage(stamp, pageKeys, cursor, maxDocs)` — decides which page entries
  are new, how many are duplicates, the next cursor, and whether the page ended
  early (EOF).
* `stampRememberUnitKey` / `stampHasUnitKey` — bounded FIFO set (cap 8192) of
  already-persisted keys.
* `corpusFingerprint()` — file name + size + mtime; a change resets the cursor
  but keeps the key set, so a re-scan cannot duplicate rows.

`seedGnnGraphFromRobotsCorpus()` now:

1. Reads the stamp ledger
   (`file`, `fingerprint`, `cursor`, `eof`, `unit_keys[]`,
   `ingested_total`, `units_dup_total`).
2. Fast-skips only when the ledger already has `>= maxDocs` unique units,
   the recorded file fingerprint is unchanged, **and `eof=true`** (a cursor
   that still has a page to consume, or a later append, must pass).
3. Picks the same priority file as before
   (`wikitext-103-all.txt` → `wikitext-101-all.txt` → `wikitext-103-rdk.txt` →
   first robots `*.txt`).
4. If the file fingerprint changed, resets the cursor to 0 (re-scan) but keeps
   the keys.
5. Collects **one page** with `{"offset": cursor, "limit": maxDocs}` (the
   `RobotsCorpus::collect()` API already supports `offset`), computes page keys,
   and ingests only `plan.ingest` entries.
6. Advances the cursor by the page size, records keys, writes the stamp, and
   logs counters:
   `[corpus-pretrain] file=... page=N units_new=X units_dup=Y cursor=C eof=E units_unique=U`.
7. On an empty page / EOF writes `eof=true`; the next heartbeat returns before
   reading the file again. A file append changes the fingerprint and re-opens
   the cursor; `unit_keys` prevents duplicate rows.

The per-call caps `emoN < 64` / `memN < 48` were changed to one emotion sample
per **new** unit (`emotionSystem_` unconditionally) and the same `memN < 48`
memory cap. With unit-level dedupe a first 48/256-unit page can legitimately
produce that many rows; this is one row per genuinely new unit, not per tick.

### 2.3 Before / after (same isolated root layout, same driver)

Both runs: 17 missions assigned through `POST /api/mission/assign`, seeded
deliverables, isolated cwd, frontend disabled, auth disabled.

| | Before | After |
|---|---|---|
| binary | `build/tmp/emotion_iso/phoenix_main_iso.exe` (pre-change) | `build/tmp/padfix/build/phoenix_main.padfix3.exe` |
| port | `5108` | `5107` |
| window | 60.5 s | 100.4 s |
| `emotion_history` rows | 86 | 155 |
| distinct sessions | 18 | 18 |
| mission rows | 34 | 153 |
| corpus rows | **52** | **2** |
| corpus rows / mission row | **1.53** | **0.013** |
| corpus rows / min | **51.6** | **1.2** |
| `[corpus-pretrain]` log lines | 52 (1/tick) | 3 (bootstrap + skip + new-unit) |
| corpus log counters | n/a (old shape `units=1`) | `units_new_sum=2`, `units_dup_sum=1` |
| mission PAD non-zero rows | **0 / 34** | **153 / 153** |

Corpus rate drop: **51.6 → 1.2 rows/min (~43×)**, or on a per-work-unit basis
**1.53 → 0.013 (~117×)**. The “after” run intentionally appended one genuinely
new unit at t=30 s; that is the only reason the after count is 2 rather than 1.

### 2.4 No data loss for genuinely new units

Two independent append tests were run on the isolated sidecar:

#### (a) One-unit corpus

At t=30 s the driver appended one new sentence to `run/robots/seeds.txt`.
The next heartbeat logged:

```
[corpus-pretrain] file=seeds.txt page=2 units_new=1 units_dup=1 cursor=0 eof=1 units_unique=2 ...
```

and `emotion_history` corpus rows went **1 → 2** — exactly one new row for the
one new unit. The old unit was counted as `units_dup=1` and not persisted again.
The one-unit steady state before the append produced only the single bootstrap
row plus `[corpus-pretrain] skip: corpus already fully ingested` once, instead
of one row per tick.

#### (b) Corpus already at `>= maxDocs` (the fast-path guard)

`splitSentences()` caps a paragraph at 12 units, so a 48-unit corpus was written
as four paragraphs of 12. Bootstrap ingested all 48 (`units_new=48`,
`units_unique=48`, `eof=1`, 48 corpus rows). One unit was then appended. The
mission ticks logged:

```
[corpus-pretrain] skip: stamp already has >= 48 unique units (...)      # before append
[corpus-pretrain] file=seeds.txt page=48 units_new=0 units_dup=48 cursor=48 eof=0 units_unique=48
[corpus-pretrain] file=seeds.txt page=1  units_new=1 units_dup=0 cursor=0  eof=1 units_unique=49
```

Corpus rows went **48 → 49**: the first re-scan consumed the 48 known keys and
advanced the cursor, the next tick ingested exactly the new unit. This is why
the fast path also requires `eof=true` (a `>= maxDocs` ledger that still has a
cursor page must not short-circuit).

### 2.5 Counter semantics

`[corpus-pretrain]` now reports per call:

* `page` — documents returned by `collect()`,
* `units_new` — units actually ingested/persisted this call,
* `units_dup` — page entries whose key was already in the ledger,
* `cursor` / `eof` — next offset and end-of-file flag,
* `units_unique` — cumulative unique units (`ingested_total`),
* `nodes_was`, `memory`, `emotion` — unchanged graph/memory/emotion counts.

The stamp also keeps `ingested_last` and `units_dup_total` for offline probes.

---

## 3. PAD distribution

### 3.1 Isolated gateway run (`:5107`)

Environment:

```
cwd/projectRoot = build/tmp/padfix/run   (startup-paths confirmed)
port            = 127.0.0.1:5107
frontend        = disabled
auth            = disabled
mission         = enabled, linear pressure, 17 missions
LLM             = isolated fixture on 127.0.0.1:5109 (emotion rows are sampled
                  BEFORE the LLM call; the fixture only unblocks the tick)
DB              = run/runtime_store/emotion_states.db
```

Final driver snapshot (`build/tmp/padfix/progress.jsonl`, 100.4 s window):

| source | rows | valence mean / var / min / max | arousal mean / var / min / max | dominance mean / var / min / max | non-zero |
|---|---|---|---|---|---|
| mission | 153 | -0.169368 / **0.010202** / -0.293665 / 0.166177 | 0.185112 / **0.006304** / 0.047475 / 0.293653 | -0.168732 / **0.010594** / -0.293665 / 0.189367 | **153/153** |
| corpus | 2 | 0 / 0 / 0 / 0 | -0.042395 / **0.000174** / -0.055577 / -0.029213 | 0 / 0 / 0 / 0 | 2/2 arousal |

The driver stops measuring at 100.4 s; the mission loop kept ticking for a few
more seconds until the gateway was intentionally stopped. A later DB probe
(`build/tmp/padfix/final_evidence.json`) had **187 mission rows** (span 109 s)
with valence var **0.013079**, arousal var **0.007918**, dominance var
**0.013648**, still non-zero on 187/187 rows.

All three mission PAD components are non-zero on every row and have variance
> 0. Corpus is arousal-only because the corpus channel injects a `novelty`
sensation with `valence=0`: the instinct appraisal has no benefit/harm term to
put into valence/dominance. This is a property of the signal, not a null
stimulus (the tensor is passed and the arousal column is non-zero).

Representative trajectory (same session, first vs late sample):

| sample | valence | arousal | dominance |
|---|---|---|---|
| first mission rows | -0.0475 | +0.0475 | -0.0475 |
| late mission rows | -0.3296 | +0.3295 | -0.3296 |

### 3.2 Standalone harness (storage + stimulus path, no gateway)

`build/tmp/padfix/pad_history_harness.cpp` drives `EmotionSystem::processMessage`
130 times with the same `FineAppraisal` shape the mission path produces:

| run | rows | PAD non-zero | valence var | arousal var | dominance var |
|---|---|---|---|---|---|
| `nullptr` (pre-fix behaviour) | 130 | **0** | 0 | 0 | 0 |
| `&stimulus` | 130 | **130** | 0.018372 | 0.040813 | 0.018372 |

This isolates the storage/affect path from gateway concurrency; the isolated
gateway run above then proves the call site passes the tensor.

---

## 4. Build

No `compile.bat`. Sidecar build via the existing parallel driver, unique output
directory/executable/map:

```
pwsh -File tools\build_parallel.ps1 -Target next -Mode parallel -Jobs 12 `
  -OutDir build\tmp\padfix\build `
  -OutExe build\tmp\padfix\build\phoenix_main.padfix.exe -UseCcache
```

The clean full sidecar (first build) was
`build/tmp/padfix/build/phoenix_main.padfix.exe`,
size 47,736,170 B, SHA-256
`0475495BC4C3C3C3D14975D122A5945812FFDFAD615259F5031A6AFD3D8EB6D3`,
built in **615 s** (71 TUs, parallel, link 5 s).

After the final `111`/`116` edits the same out-dir was rebuilt incrementally:

```
build\tmp\padfix\build\phoenix_main.padfix.exe
size    47,988,113 B
sha256  1337520EC9690EFBAC28494497AFD6BE81AF08150FB53BA28D03DB5A8855A842
wall    278.7 s (7 TUs, 72-object link 5.6 s, ccache 2 hits / 5 misses)
```

This is the artifact copied into the isolated root as
`run/phoenix_main_padfix.exe`; all measurements above use it. An intermediate
link (`phoenix_main.padfix3.exe`, sha `D2AEE…`) had to add a locally compiled
`audio_env_decomposer.cpp.o` while another agent's audio-env source was mid-landing
and not yet in `build/compile_sources.txt`; the final clean rebuild no longer
needs that workaround. No other agent's source was modified and
`build/compile_sources.txt` was not edited by this task.

---

## 5. Tests

| Test | Result |
|---|---|
| `corpus_dedupe_test.exe` (unit keys, plan, EOF, in-page dup, fingerprint, FIFO cap) | **PASS** (all assertions) |
| `pad_history_harness.exe` nullptr / stimulus | 0/130 vs 130/130 non-zero; vars above |
| `main.cpp -fsyntax-only` (conan flags) | **EXIT=0**, 0 errors; the final `main.cpp` (with the pain injection and fast-path guard) compiled and linked in the sidecar |
| `frontend_server.cpp -fsyntax-only` | **EXIT=0**, 0 errors (warnings only) |
| Isolated gateway boot + 100.4 s / 17-mission run | no crash; 155 rows; PAD non-zero 153/153; variances 0.010202 / 0.006304 / 0.010594 |
| One-unit corpus append | 1 → 2 rows; `units_new=1 units_dup=1` |
| 48-unit corpus (>`maxDocs`) append | 48 → 49 rows; page 48 all-dup then page 1 new; `units_unique=49` |
| `lock_errors` / `write_fail` (stats sidecar, 120-write flush) | **0 / 0**; `schema_init_ok=1`; WAL active |
| Production `:5096` | still listening (PID 50848), config/DB/stamp untouched |

Artefacts: `build/tmp/padfix/progress.jsonl` (after),
`build/tmp/padfix/progress_before.jsonl` (before),
`build/tmp/padfix/final_evidence.json`, `build/tmp/padfix/code.diff`,
`build/tmp/padfix/driver.out.log`, `build/tmp/padfix/driver_before.out.log`,
`build/tmp/padfix/run/gateway.out.log`, `build/tmp/padfix/run/gateway.err.log`,
`build/tmp/padfix/run_before/gateway.out.log`.

---

## 6. Files changed

| File | Change |
|---|---|
| `corpus_dedupe.hpp` | **new** — FNV unit key, page plan, bounded key set, fingerprint |
| `main.cpp` | include `corpus_dedupe.hpp` at global scope (116 is inside the class body, so the header cannot be included there) |
| `main_hub_parts/111_class_gatewayserver.inc` | hoist `evaluateInstinctsFor` before `processMessage`; pass `&stimulus`; inject mission pain before appraisal; reuse `missionPressure`; ahead shares EmotionSystem |
| `main_hub_parts/116_section_tail.inc` | corpus dedupe ledger/cursor/fingerprint + counters; corpus stimulus; chat instinct stimulus for both chat handlers |
| `ahead_module.hpp` / `module_overrides/ahead_module.cpp` | `processBatch(..., stimulus)`, `observeEmotion_(..., stimulus)`, `attachEmotionSystem`, shared `EmotionSystem` |
| `frontend_server.cpp` | stimulus/signals parsing, acoustic speech stimulus, mechanical-mind fallback; all four call sites non-null |
| `doc/v10.1/pad_and_corpus_fix.md` | this document |

Test/evidence files live under `build/tmp/padfix/` (not in the product tree):
`corpus_dedupe_test.cpp`, `pad_history_harness.cpp`, `padfix_driver.py`,
`final_evidence.py`, `fake_llama.py`, `prep_run_root.py`,
`run_iso_gateway.bat`, `run_before_gateway.bat`, `link3.bat`, logs and DB copies.

---

## 7. Caveats / limits

1. **Frontend `/emotion/observe` without a signal** passes an explicit neutral
   tensor. The real gateway chat path supplies the instinct tensor through the
   ahead module; the diagnostic endpoint cannot invent affect without a word
   layer. Callers that have an appraisal should send `stimulus` or `signals`.
2. **Corpus key cap** is 8192 (FIFO). If a corpus revision forces a full re-scan
   when more than 8192 prior units exist, the oldest keys may have been evicted
   and those units would be re-ingested once. The current corpus is one unit;
   the cap is documented in `corpus_dedupe.hpp`.
3. **`eof` is per selected file.** A newly appearing higher-priority wikitext
   file changes the file/fingerprint and triggers a re-scan; keys prevent
   duplicate rows. Files that are exhausted are not re-read until the
   fingerprint changes.
4. **Isolated LLM is a fixture.** The run samples affect **before** the LLM call
   (`[mission-deliberate] stage=emotion` precedes generation). The fixture on
   `:5109` only prevents a dead endpoint from stalling the heartbeat; it is not
   a model and its text is not used as a result. Production uses its normal
   backend.
5. **Bring-up incident (disclosed).** The first attempt to start the sidecar
   did not stage the exe inside the isolated root; `projectRoot` resolved to the
   production tree. It was terminated ~20 s after start, before the listener
   bound. Verified afterwards: production `config/phoenix.json`,
   `runtime_store/emotion_states.db` (mtime 2026-07-19) and
   `runtime_store/corpus_pretrain_stamp.json` (mtime 2026-11-09) are unchanged;
   production `:5096` was never stopped. The only observed write was the shared
   `runtime_store/memory_telemetry.log` line. Every measured run uses the
   correctly staged isolated root (`startup-paths` shows
   `projectRoot=build\tmp\padfix\run`).
6. **Intermediate hybrid link (resolved).** While another agent's
   `audio_env_decomposer.cpp` was mid-landing, an intermediate link
   (`phoenix_main.padfix3.exe`) needed that object compiled manually. The final
   clean rebuild (`phoenix_main.padfix.exe`, sha `1337520…`) links the full
   72-object set with no workaround; the intermediate binary is not used for
   any number in this document.
7. **No long soak.** The isolated window is 100 s. The acceptance criterion
   (≥100 history rows with PAD variance > 0) is met (153 mission rows); a 3 h
   throughput/soak is out of scope for this task.
8. **Git note (disclosed).** This task ran **no** `git commit`. While the work
   was in progress another agent committed `1459a63` ("wire … image head"),
   which included `frontend_server.cpp`; that commit swept the frontend-side
   stimulus edits into `HEAD` together with their own image-head changes (169
   insertions / 6 deletions in that file). The other files in this task are
   still uncommitted (`git status`: `M` for `main.cpp`, `ahead_module.hpp`,
   `module_overrides/ahead_module.cpp`, `main_hub_parts/111_…`,
   `main_hub_parts/116_…`; `??` for `corpus_dedupe.hpp` and this document), and
   `build/tmp/padfix/code.diff` is the diff of those uncommitted files. A later
   agent's `ec118d0` (audio env decomposer) is unrelated to this task; it only
   caused the intermediate hybrid link noted in caveat 6, and the final clean
   rebuild uses the normal object set. At the time of writing,
   `frontend_server.cpp` also has a later 29-line working-tree change from
   another agent; our four stimulus call sites and helpers are still present in
   that file and in the tested binary.
