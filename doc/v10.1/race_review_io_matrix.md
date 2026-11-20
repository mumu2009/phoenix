# Race review: async signal-matrix channel (`io.matrix.*`)

Read-only static race review of the new async media subsystem committed as
`e9585f5` ("feat(io): async signal-matrix production channel"), plus the
**uncommitted working-tree additions** currently on top of it
(`external_mixed_modal_io.cpp` +247, `111_class_gatewayserver.inc` +61,
`116_section_tail.inc` +80: persistent matrix service client + audio attach
route + audio context units). The detector was **not run** and product code was
**not modified**; the tree was busy with another agent's sidecar builds.

Status: **static review complete; instrumentation diff + soak recipe ready**
(patch: `build/tmp/race_sentinel/io_matrix_instrument.patch`, validated with
`git apply --check` = exit 0; soak: `build/tmp/race_sentinel/io_matrix_soak.ps1`).
Line numbers below are the current working tree as of 2026-11-20 ~20:55.

---

## 1. What the subsystem does (context map)

| Context | Code |
|---|---|
| (P) producer worker | `MatrixProducer` in `external_mixed_modal_io.cpp:493-710`; one detached `std::thread` (`:557-561`), `queue_` (`:696`), loop `:563-580`, `runJob` `:582-680` |
| (H) HTTP attach path | `POST /api/mission/file` (`116_section_tail.inc:5178`): `attachImage` block `:5200-5285`; uncommitted `attachAudio` block `:5287-5362`; calls `MixedModalConceptBridge::encode()` (`external_mixed_modal_io.cpp:1681-1790`) which reads/queues matrix rows (`:1755-1779`) |
| (D) deliberator / context-unit path | `GatewayServer` mission deliberator lambda (`111_class_gatewayserver.inc:336`; fine-grained locks, coarse `missionDelibMu_` exists at `:4834` but config sets `autonomyLoop.missionDelibLock=false` in `config/phoenix.json:665`). Image block `:2390-2450`, uncommitted audio block `:2452-2545`; both read `attachments.json` (`:2401-2403`, `:2467-2469`) and call `matrixArtifactRows` (`:2424`, `:2486`) |
| (S) status path | `MixedModalConceptBridge::status()` `external_mixed_modal_io.cpp:1998-2024` (reads global target dim, encoders, `gConceptMatrix.status()` `:2019`, `matrixProducerStatus()` `:2021`, `MatrixServiceClient::status()` `:2022`). **Currently no HTTP route calls `status()` or `matrixProducerStatus()`** — the only callers are `CognitionAutonomyManager::{ingestMixedModalPacket,pretrainSpeechConcept}` (`autonomy_stack.cpp:4336-4368`), which have no route callers in this tree. The status path is therefore **latent** until a route is wired (the probe patch adds `/api/debug/race/io_status`). |
| (F) filesystem protocol | artifacts `<dir>/<key>.f32` + `<key>.json` (`:153-155`), published by `runJob` (`:645-661`), read by `readMatrixRows` (`:447-489`); `attachments.json` per mission workspace (`mission_workspace.hpp:66+`, plain truncating write at `:178`) |

Detector/sentinel state that already exists in the tree (from the earlier
Phase-2 work): `tests/gtest/support/race_track.hpp` (RaceTrack / ShadowZone /
fieldTouch / reports JSON), the debug routes `/api/debug/race/{reports,reset,probe}`
in `116_section_tail.inc:4888+`, and macro-sealed hooks in `autonomy_stack.*`,
`scoped_trainable_memory.hpp`, `031/065/068/111/116`. They are inert unless the
build defines `PHOENIX_RACE_SENTINEL`.

---

## 2. Shared mutable state inventory (per context)

Legend: **P** producer thread, **H** HTTP attach thread(s) (drogon workers),
**D** deliberator thread (one per mission; several concurrently because
`parallelMissions=true` and `missionDelibLock=false`), **S** status caller.

| # | State | Kind | Writers | Readers | Protection in tree |
|---|---|---|---|---|---|
| 1 | `MatrixProducer::queue_` (`:696`) | `std::deque<MatrixJob>` | P: `submit` `:519`; pop `:570-571` | P (loop), S via `status()` `:528` | **`mu_` everywhere** (`:501/525/547/567/576/684`) ✅ |
| 2 | `queued_/ready_/failed_/dropped_/busy_/last*` (`:698-709`) | scalars/strings | P under `mu_` (`:504-521`, `:666-673`, `:684-688`) | S under `mu_` (`:524-543`) | **`mu_`** ✅ |
| 3 | `cv_/started_/stop_/worker_` (`:694-698`) | runtime | `submit`/dtor under `mu_` | loop wait predicate under `mu_` | **`mu_`** ✅ |
| 4 | artifact files `<key>.f32/.json` (`:153-155`) | filesystem | P: remove final `:648-650` (under `mu_`), rename `:652,660` (**outside** `mu_`) | H (`:5262`, `:5341`), D (`:2424`, `:2486`) via `readMatrixRows` `:447-489` — **no lock at all** | **UNPROTECTED** ❌ (file-level publication window) |
| 5 | `attachments.json` (mission workspace) | JSON file | H image `:5276-5281`, H audio `:5355-5360` — read-modify-write (`:5234-5238`, `:5320-5324` then write) | D image `:2401-2422`, D audio `:2467-2488`; also generic `/api/mission/file` read/write | **UNPROTECTED** ❌ (no workspace-file lock; `workspaceExecute` writes with `ofstream trunc`) |
| 6 | `gLastRequestedTargetDim` (`:810`) | plain `static size_t` | every `encode()`/`pretrain*()` via `recordRequestedTargetDim` (`:812-813`; callers `:1686,1802,1853`) → H/D threads concurrently | S `status()` `:2001,2010` | **UNPROTECTED** ❌ |
| 7 | `MatrixServiceClient::spawnAttempted_/spawned_/spawnError_` (`:396-399`) | bools + `std::string` | `ensureStarted()` under `spawnMu_` (`:322-348`) | `status()` `:378-391` **no lock** | **UNPROTECTED read** ❌ (writers partially locked) |
| 8 | `MatrixServiceClient::lastOk_/lastError_` (`:398-400`) | bool + `std::string` | `request()` (`:365-376`) — **no lock** | `status()` `:386-387` **no lock** | **UNPROTECTED** ❌ |
| 9 | `subprocess::startupNet` statics (`subprocess.cpp:318-326`) | `static bool once/ok` | first P/H/S `tcpReachable/tcpExchange` (`:504,513`; called from P `:321,323`, `:352`, S `reachable()` `:311-314`) | same | **UNPROTECTED lazy static** ❌ (low risk: WSAStartup is ref-counted; still UB) |
| 10 | `spawnDetached` log file `runtime_store\cond_resident.log` (`subprocess.cpp:436`) | file | every `spawnDetached` with `CREATE_ALWAYS` | child processes | **UNPROTECTED file** ❌ (other callers: `cond_profile.hpp:209`) |
| 11 | `gConceptMatrix` (`external_mixed_modal_io.cpp:1535`, `PersistentConceptMatrix:993-1460`) | map+SQLite | H/D via `addOrUpdate` `:1784,1823,1837,1888,1903` | S `status()` `:2019`, `clear()` | **`mu_`** (`:1013-1108` holds it across mutation; `save()` locks itself `:1403-1406`; `status()` locks `:1111-1113`) ✅ |
| 12 | `gTextEncoder` (`:1623-1646`) | unique_ptr | H/D encode | S `textEncoderStatus` | **`gTextEncoderMutex`** ✅ |
| 13 | encoder caches (`videoEncoder/audioEncoder` `:854-916`) | map | H/D | H/D | per-cache `mu` for construction ✅; **model objects are shared after construction** (see R8) |
| 14 | `MixedModalConceptBridge::status()` reads `videoEncoder(...).status()`/`audioEncoder(...).status()` (`:2001,2010`) | model internal fields | H/D `encode()` on same shared model | S | **UNPROTECTED at model level** (pre-existing; e.g. `VideoLocalOnnxModel::lastError_` mutated in `encode()` `video_model.cpp:590-670`, read in `status()` `:670`) ❌ |
| 15 | `SemanticUnit::unitQuerySequence` (`semantic_unit.hpp:53`; serializer fix `semantic_unit.cpp:215-226`) | `vector<vector<float>>` | created locally in `encode()` (`external…:1764`) then copied under `gConceptMatrix::mu_`; read by `semanticUnitToUnitQuery` (`116:506-521`) from local units (`ahead.memoryForBackend`, `instanceMemory`) | local/D | no shared-object race found ✅ (fix itself is pure parsing) |

Producers/consumers of the four positive-control patterns:
queue push/pop = A; global strings (`lastError_`, `spawnError_`) = B;
`attachments.json` RMW = C; artifact erase/find + publication = D.

---

## 3. Ranked candidate races

Severity: HIGH = can corrupt state / lose data / crash-adjacent; MED = real data
race but bounded blast radius (fail-open heuristics); LOW = UB in practice benign
or latent until a caller exists.

### R1 — `attachments.json` read-modify-write without any lock (HIGH)
`116_section_tail.inc:5234-5281` (image) and `:5320-5360` (audio): each request
reads the whole JSON, mutates it, writes it back with
`workspaceExecute {"action":"write"}` → `std::ofstream(trunc)` in
`mission_workspace.hpp:178`. Two concurrent attaches to the same mission (burst)
interleave:
- lost update: A reads, B reads, A writes (1 entry), B writes (1 entry) → one entry lost;
- torn read: A truncates while B reads → B parses `is_discarded()` → resets `att = {}` then writes → **wipes all prior entries**.
Reader side: deliberator D (`111:2401-2403`, `:2467-2469`) reads the same file
with no lock → may see a truncated JSON (code checks `is_discarded()` and skips
the block for that tick, so this is fail-open) or a valid older version.
Pattern: **C (map RMW without lock)** + file-level torn read. Note: the image
attach path pre-existed; the new subsystem adds the matrix fields and the audio
route, and the soak burst increases the collision rate. Also generic
`/api/mission/file` write/append from the console can hit the same file.

### R2 — artifact publication is not atomic vs. readers (HIGH/MED)
Producer: `external_mixed_modal_io.cpp:645-661` — under `mu_` it removes the
final `.f32`/`.json`, then **outside** the lock renames the tmp files into place
(f32 first, meta second). Readers (`readMatrixRows` `:447-489`; called from H
`:5262/:5341` and D `:2424/:2486`) take no lock: they read meta, `file_size`
check, then read f32. Windows where a reader can observe mixed state:
- meta old + f32 missing → size check fails → fail-open (most likely);
- meta old + f32 new (between the two renames): if rows/dim are unchanged, the
  size check passes and the reader returns rows from the **new** artifact with
  the **old** meta — usually same content key ⇒ same payload ⇒ deterministic
  output, so benign in practice; non-deterministic runners (GPU/threads) could
  mix;
- duplicate submits for the same key (very likely: B and C both miss before the
  first job finishes, because submission has no in-flight dedupe — `submit`
  only checks queue depth `:503-504`) re-run remove+rename, widening the window.
Pattern: **D (erase/find family)** at the filesystem level. Fix suggestion:
publish with one atomic replace (write both tmp files, then
`MoveFileEx(..., MOVEFILE_REPLACE_EXISTING)` for f32 then meta, or a per-key
readers/writers protocol), and dedupe in-flight keys in `submit`.

### R3 — `MatrixServiceClient` status read vs spawn/request writes (HIGH once status is wired)
`external_mixed_modal_io.cpp:318-401`: `status()` (`:378-391`) reads
`spawnAttempted_`, `spawned_`, `spawnError_`, `lastError_` without `spawnMu_`;
`ensureStarted()` writes the first three mostly under `spawnMu_` (`:322-348`)
but `request()` writes `lastError_`/`lastOk_` with **no lock** (`:365-376`).
`std::string` read/write races are exactly the 0xC0000374 class (reallocation
under a reader). Currently latent (no route calls `status()`), but the probe
patch adds a status route, and the subsystem is intended to be observable.
Pattern: **B (global string/two writers-reader)**.

### R4 — `gLastRequestedTargetDim` global written by every encode/pretrain thread (MED)
Plain `static size_t` (`:810`), written from H and D (`:812-813`; callers
`:1686,1802,1853`) and read by `status()` (`:2001,2010`). Concurrent attaches
and deliberator ticks write it simultaneously → C++ data race (UB; on x64
practically a torn-free word but still UB, and status may observe a dim that
does not match the unit it is describing). Pattern: **B-variant (plain global
scalar)**.

### R5 — lazy `WSAStartup` statics (`subprocess.cpp:318-326`) (LOW/MED)
`static bool once/ok` with no lock, first use can be concurrent: producer
worker (`tcpReachable/spawnDetached` paths `external…:321,323,352`, `:345`) vs.
status `MatrixServiceClient::reachable()` (`:311-314`) vs. any other TCP user.
`WSAStartup` is ref-counted and idempotent, so practical impact is low, but it
is an unsynchronised lazy static (UB). Pattern: "lazily initialised static"
(no matching Phase-1 control; new detector helper `fieldTouch` covers it).

### R6 — `spawnDetached` fixed log path truncated by concurrent spawns (LOW)
`subprocess.cpp:436` always opens `runtime_store\cond_resident.log` with
`CREATE_ALWAYS`; concurrent callers (`external…:345` matrix service and
`cond_profile.hpp:209`) can truncate each other's log and interleave child
output. File-level only. Pattern: file-protocol (not memory race).

### R7 — `_popen` concurrency / stdio buffers (LOW)
`runMatrixCommand` (`:185-200`) uses `_popen(...,"r")` with a per-call
`FILE*`/pipe and reads in the calling thread. Within this subsystem there is
exactly **one** caller (the producer worker), so no intra-subsystem concurrency.
Cross-subsystem: `video_model.cpp` `VideoLocalOnnxModel` also uses
`_popen` (`:123,:212`); if that backend is selected, image attaches can run it
concurrently with the matrix worker. MSVC/UCRT `_popen` is per-call (no shared
buffer) and thread-safe in practice, but it is a CRT-level facility; treat as
LOW and verify under the soak (test: count concurrent runner children > 1).
Also functional (not race): the child inherits the embedded-CPython env
pollution (`PYTHONHOME/AI_PYTHON_HOME/PYTHONPATH`), which previously made an
MCP python child fail with "No module named encodings"; the soak recipe clears
those vars in a wrapper .bat.

### R8 — shared encoder model `lastError_` vs `status()` (LOW/MED, pre-existing)
`videoEncoder(dim)` returns a shared object (`:854-872`); concurrent attaches
call `encode()` on it, and `status()` may read it concurrently. In
`VideoLocalOnnxModel::encode()` (`video_model.cpp:590-670`) `lastError_`
(`std::string`) is assigned without a mutex and `status()` (`:670`) reads it.
Pre-existing, but the new burst pattern makes concurrent encodes likely if the
local ONNX image backend is selected. Pattern: **B**.

### R9 — producer queue/drop path (PASS control)
`submit` (`:501-521`) holds `mu_` while checking depth, incrementing
`dropped_`, logging and pushing; the worker pops under `mu_`; `status()`
snapshots under `mu_`. So **(i) the drop path IS synchronised with the counter
and the log**, and the drop log is emitted while holding the lock (could block
the consumer briefly, but no race). `queue_`/counters had no unprotected access
found.

### R10 — `PersistentConceptMatrix` (PASS control)
`addOrUpdate` holds `mu_` across load/find/mutate (`:1013-1108`); `save()` takes
`mu_` itself (`:1403-1406`) and is called **outside** the mutation lock
(deliberate: SQLite I/O off the hot path); `status()`/`clear()` lock (`:1113`, `:1116-1145`). No unprotected access found. (Minor: `addOrUpdate` copies the
potentially large `unitQuerySequence` under the lock — latency, not a race.)

### R11 — `semantic_unit.cpp` `unitQuerySequence` fromJson fix
Pure local parsing (`semantic_unit.cpp:215-226`); no shared state. Rows are
written to a local unit in `MixedModalConceptBridge::encode()` (`:1764`) and
stored through the locked concept matrix; downstream `semanticUnitToUnitQuery`
(`116:506-521`) reads local copies (`ahead.memoryForBackend`, `instanceMemory`).
No cross-thread `std::vector` race found on this path.

---

## 4. Answers to the three immediate checks

**(i) Is the queue-full drop path synchronised with the counter/log?**
Yes. `MatrixProducer::submit` holds `mu_` for the depth check, `++dropped_`,
`lastError_`, the stderr log and (on accept) `++queued_`/`queue_.push_back`
(`external_mixed_modal_io.cpp:501-521`). `status()` reads the same fields under
`mu_` (`:524-543`). Logging under the lock is a (minor) latency issue, not a
race.

**(ii) Can `status()` read a map while a worker erases/inserts?**
For the producer there is **no in-memory content-key map**: the "cache" is the
artifact file existence (`readMatrixRows` `:447-489`; `matrixArtifactRows`
`:737-739`), and `queue_`/counters are `mu_`-guarded (`status()` safe).
`gConceptMatrix` (a real map) is `mu_`-guarded in `status()` (`:1113`). The
map-like structure that *is* vulnerable is the JSON array in
**`attachments.json`** (R1): writer H read-modify-writes it while reader D
reads it; there is no lock, and the generic write path also races.
If/when the currently-unreachable `MixedModalConceptBridge::status()` gains a
route, the *producer stats* part is safe but `MatrixServiceClient::status()`
(R3) and the `gLastRequestedTargetDim` read (R4) are not.

**(iii) Are artifact paths reused/overwritten while a reader maps them?**
Yes, and the publication is **not atomic** (R2): final files are removed under
`mu_`, then renamed outside it (f32 then meta). Readers take no lock. Most
interleavings are fail-open because the reader validates meta presence and
`file_size == rows*dim*4` before reading, but (a) a same-size replacement can
mix old meta with new f32, and (b) duplicate submissions for the same content
key re-run the replace protocol, because `submit` has no in-flight dedupe
(`:503-504` only checks queue depth; `encode()` submits on every cache miss,
`external…:1773`). Recommended fix: atomic publish + in-flight key set.

---

## 5. Detector wiring plan (patch proposal, not applied)

The Phase-2 detector in the tree already provides `RaceTrack`, `ShadowZone`,
`fieldTouch`, `logicalTouch` is **not** yet present (this patch adds it:
`tests/gtest/support/race_track.hpp`) and the report dump/debug routes. The
proposal instruments **logical** identities because this subsystem's shared
state is mostly files/globals:

| Hook point | Detector call | Lock annotation | Purpose / expected |
|---|---|---|---|
| `MatrixProducer::submit/status/loop pop/loop idle/ready/fail/dtor` | `ShadowZone("MatrixProducer::mu_")` after each real guard; `logicalTouch(hash(key), {...}, "queue.push/pop/drop/status", "MatrixProducer::queue_")` | yes (`mu_`) | negative control: expect **0 reports** (proves the mu_ coverage) |
| `runJob` publication block (`:645-651`) | `ShadowZone("MatrixProducer::mu_")` + `logicalTouch(hash(key), true, "artifact.publish", "io::matrixArtifact")` | publish marked as lock-held (remove is under `mu_`) | with the reader below (no lock), reports = **R2 confirmed** |
| `readMatrixRows` entry (`:447`) | `logicalTouch(hash(key), false, "artifact.read", "io::matrixArtifact")` | **none** (readers are H/D threads) | R2 detection point |
| `recordRequestedTargetDim` / `status()` dim read | `fieldTouch(&gLastRequestedTargetDim,"value",write/read,...)` | none | R4 detection (write-write among attaches) |
| `MatrixServiceClient::ensureStarted` locked writes | `ShadowZone("MatrixServiceClient::spawnMu_")` | yes | distinguishes locked writers |
| `MatrixServiceClient::request()` writes / `status()` reads | `fieldTouch(...,"lastOk"/"lastError"/"spawnError"/...)` | none | R3 detection |
| `MixedModalConceptBridge::status()` | `logicalTouch(hash("io_status"), false, "status.read", "io::status")` | none | status-path participation marker |
| attach RMW (`116`: image+audio) | `logicalTouch(hash(workspaceRoot+missionId+"|attachments.json"), read/write, "attachments.read/write", "mission::attachments.json")` | none | R1 detection (burst attaches) |
| deliberator attachment reads (`111`: image+audio) | same logical id, read | none | R1 reader side |
| `subprocess::startupNet` | `fieldTouch(&once/&ok, read/write, "subprocess::startupNet")` | none | R5 detection |
| debug route `/api/debug/race/io_status` (new, macro-sealed) | calls `matrixProducerStatus()` + `MixedModalConceptBridge::status()` | — | makes the status path observable (S) for the soak; reports are read via the existing `/api/debug/race/reports` |

The full patch is **`build/tmp/race_sentinel/io_matrix_instrument.patch`**
(375 patch lines across 5 files: race_track.hpp, external_mixed_modal_io.cpp,
111, 116, subprocess.cpp). It was generated from copies and validated with
`git apply --check` against the current tree (exit 0) — it is a proposal, not
applied. Applying it and rebuilding with `-DPHOENIX_RACE_SENTINEL=1` is the
first step once the tree is idle; the build is the existing sidecar pattern
(`build/tmp/compile_next.bat` → own output name), never `compile.bat`.

Controls / interpretation:
- silent expected: `MatrixProducer::queue_` (all operations under `mu_`),
  `gConceptMatrix`, `gTextEncoder` (not instrumented; locked), and a
  **single-threaded 2-min run** with no bursts (all report ids must be 0);
- expected detections: `io::matrixArtifact`, `mission::attachments.json`,
  `io::gLastRequestedTargetDim`, `io::MatrixServiceClient`,
  `subprocess::startupNet` (first-use only);
- a burst-free run that *still* reports `io::matrixArtifact` read/write would
  indicate a producing path we missed (investigate before ranking).

---

## 6. 15-minute soak recipe (ready to run when the Lead says idle)

Script (does everything, refuses to run if the tree is busy, removes its own
config overlay afterwards):
`build/tmp/race_sentinel/io_matrix_soak.ps1`

```powershell
# only after Lead idle signal; does not touch :5096 or the llama-servers
powershell -NoProfile -ExecutionPolicy Bypass `
  -File build\tmp\race_sentinel\io_matrix_soak.ps1 -DurationMin 15 -Port 5110 -BurstSize 8 -BurstIntervalSec 20
```

What it does:
1. **Preflight**: refuses if `compile.bat`/`compile_gtest`/`compile_next`/selfmod
   is running; requires `build/tmp/compile_next.bat` (sidecar pattern).
2. **Build** (unless `-SkipBuild`): derives
   `build/tmp/compile_io_matrix_race.bat` from `compile_next.bat` adding
   `-DPHOENIX_RACE_SENTINEL=1`; output `build/tmp/phoenix_main.io_race.exe`;
   own map/log. (Requires the instrumentation patch to be applied first.)
3. **Fixtures** in an isolated workdir `build/tmp/race_sentinel/io_matrix/work`:
   - a **fast stub** `tools/matrix_runner.py` (writes `rows=8, dim=16` f32 + meta
     in ~50 ms; the real runner loads LLaVA ~25 s/image). The product invokes
     `python tools/matrix_runner.py ...` relative to CWD, so the stub is picked
     up without touching product code; `-RealRunner` documents the real path.
   - `pywrap.bat` that clears `PYTHONHOME/AI_PYTHON_HOME/PYTHONPATH` (embedded
     CPython pollution) before running `Python314/python.exe`.
   - temporary `config/research/io_matrix_soak.json` overlay: matrix env is set
     via `AI_IO_MATRIX_*`; overlay enables agi/mission/autonomyLoop,
     `missionDelibLock=false`, `mcp.enabled=false` (MCP reconfigure path is a
     known separate crash), frontend off.
4. **Run**: port 5110, `AI_IO_MATRIX_ENABLED=1`, `AI_IO_MATRIX_MAX_QUEUE=2`,
   `AI_IO_MATRIX_MAX_ROWS=64`, `AI_IO_MATRIX_MODE=oneshot`, isolated
   `AI_BASE_DIR/AI_DB_PATH/AI_SNAPSHOT_DIR/LMDB_DIR/AI_PID_FILE`,
   `RACE_SENTINEL=1`, `RACE_SENTINEL_SAMPLE=16`, report dump every 10 s.
   - 8 missions assigned (`/api/mission/assign`, distinct `missionId`).
   - every 20 s: **burst of 8 concurrent** `POST /api/mission/file`
     `{action:"attachImage", missionId:"io-soak-i", content:<same 1x1 PNG base64>}`
     → same content key ⇒ duplicate submits + artifact replace + concurrent
     attachments.json RMW (drogon workers).
   - every 20 s: `POST /api/chat` (unit-pipeline/deliberator traffic);
   - every 20 s: `GET /api/debug/race/io_status` (status path R3/R4);
   - every 30 s: `GET /api/debug/race/reports` snapshots.
5. **Collect**: `reports_final.json`, `io_status_final.json`,
   `io_matrix_soak_summary.json` + `io_matrix_soak_report.md` with the detector
   target table; fatal log tail; kills the sidecar and any matrix python
   children; verifies port free; removes the overlay.

Expected report (primary deliverable of the soak):

| detector tag | expected under burst | interpretation |
|---|---|---|
| `io::matrixArtifact` (`artifact.read` vs `artifact.publish`) | fires (several elements) | R2 confirmed; use counts to rank |
| `mission::attachments.json` (`attachments.read/write`) | fires (per mission) | R1 confirmed |
| `io::gLastRequestedTargetDim` | fires (write-write) | R4 confirmed |
| `io::MatrixServiceClient` | fires (status reads vs request writes) | R3 confirmed |
| `subprocess::startupNet` | at most a few, early | R5 confirmed (low) |
| `MatrixProducer::queue_` | **0** | negative control (mu_ coverage) |
| unknown tags | 0 | coverage check |

Acceptance: no crash; controls silent; R1/R2/R3/R4 detections present with
element/op-pair evidence; cleanup clean (`port_listening_after=0`,
`leftover_sidecar=0`); the run is 15 min ≤ budget.

---

## 7. Coverage gaps / honest limits of this review

- **Read-only, no compile/test now**: the review is static + line-level; the
  patch is validated by `git apply --check` but **not compiled**. Compile/run is
  the next step after the Lead idle signal.
- The detector sees logical protocol ids (`logicalTouch`) for files/globals; a
  report means "unsynchronised protocol access", not necessarily C++ UB
  (attachments/artifact reports are file-level; classify by blast radius in the
  report). True memory-UB candidates are R3/R4/R5/R8.
- `_popen`/`spawnDetached`/CRT stdio are **not** modelled by RaceTrack; the
  soak proxies them via child-process counting and the logical touches above.
- `MixedModalConceptBridge::status()` is currently unreachable from HTTP (only
  the dead-ish `ingestMixedModalPacket`/`pretrainSpeechConcept` call it); the
  probe patch adds a debug route. Confirm with Lead whether a production status
  route is planned — if yes, R3/R4 move from latent to high priority.
- The working tree is another agent's; if they keep editing these files the
  patch may need regeneration (`build/tmp/race_sentinel/make_io_matrix_patch.ps1`
  regenerates and re-validates it).
- Not reviewed here: `tools/matrix_runner.py`/`matrix_service.py` process-level
  state (separate processes; single worker), and the audio HTTP route is
  uncommitted (reviewed as present in the working tree).

---

## 8. Deliverables

| Item | Path | Status |
|---|---|---|
| this review | `doc/v10.1/race_review_io_matrix.md` | new |
| instrumentation patch (final, tracked) | `doc/v10.1/patches/io_matrix_instrument_final.patch` (6 files, 382 lines, sha256 `F9CA5B8C…`) | applied only for detector runs; tree reverted |
| patch generator (re-run if tree drifts) | `build/tmp/race_sentinel/make_io_matrix_patch.ps1` | tested |
| soak harness (executed) | `build/tmp/race_sentinel/io_matrix_soak.ps1` | 15-min diagnostic + tagged 5-min confirmation runs |
| existing detector support | `tests/gtest/support/race_track.hpp` (+ debug routes in `116:4888+`) | in tree (macro-sealed) |

No product file was modified; no build/compile/gateway/llama-server was touched;
`git status --short` still shows only the other agent's three modified files
(`external_mixed_modal_io.cpp`, `111`, `116`).

---

## 9. Post-fix verification (2026-11-20 23:11-23:45)

The 15-min post-fix soak's detector output was first uninterpretable; two DETECTOR defects (not product code) explained it, and after fixing them a tagged 5-min confirmation run shows ZERO fires for all io-matrix targets.

### 9.1 Detector defects found and fixed
- `RaceTrack::Slot::tag` was initialised to `""` instead of `nullptr`, so `if (s.tag == nullptr) s.tag = tag;` never captured any tag: tags were suppressed in EVERY report ever produced (including the earlier Phase-2 docs). Fixed in the test-only header (20-line unit test reproduces: before `"tag":""`, after `"tag":"TAG_A"`).
- Instrumentation id collision: the queue protocol and the artifact protocol shared `logicalId(key)`, so `queue.push` (Producer::mu_) vs `artifact.read/publish` (artifactMutex) were flagged as conflicting. That accounts for 92 of the 95 reports (80 push->read, 8 push->publish, 4 read->push) - by-design concurrent, correctly locked protocols, i.e. FALSE POSITIVES. Fixed by namespacing ids (`queue|`, `artifact|`).

### 9.2 15-min diagnosis decomposition (95 reports)
| count | meaning |
|---|---|
| 92 | instrumentation id collision (above) |
| 2 | `subprocess::startupNet` lazy statics - LOW #5, intentionally not fixed |
| 1 | `ScopedTrainableMemory::bucket lastBenefitHarmBias` written outside `fieldMu` (`autonomy_stack.cpp:1918-1926`) - PRE-EXISTING, outside io-matrix scope, but now confirmed as a real follow-up |

### 9.3 Tagged 5-min confirmation run (`:5111`/`:8111`, persistent service + audio)
13 bursts, image 104/104 ok, audio 26/26 ok, chats 13/13 ok, 1,342 sampled accesses, no crash, queueDepth 0 / dropped 0 / failed 0, clean teardown.

| tag | reports |
|---|---|
| `io::matrixArtifact` | **0** |
| `mission::attachments.json` | **0** |
| `io::gLastRequestedTargetDim` | **0** |
| `io::MatrixServiceClient` | **0** |
| `MatrixProducer::queue_` | **0** |
| `subprocess::startupNet` | 2 (expected residual, LOW #5) |
| `ScopedTrainableMemory::bucket` | 1 (pre-existing, out of scope) |

### 9.4 What is provable, and what is not
- FIX 1 (attachments: mutex + atomic publish) - CONFIRMED SILENT: 130 attach ops (image+audio) across bursts, update/snapshot under the real `mission::attachmentsFileMutex` zone.
- FIX 2 (artifact store) - CONFIRMED SILENT: publish/read under the real `matrixstore::artifactMutex` zone; persistent-service jobs exercised (queued 95, ready 26).
- FIX 3 (MatrixServiceClient) - CONFIRMED SILENT: status polled 13x while spawned/reachable/lastOk=true; all mutable fields zone-covered under `spawnMu_`.
- FIX 4 (`gLastRequestedTargetDim` -> `std::atomic<size_t>`) - NOT independently observable: the detector has no atomic model, so the hook annotates the atomic contract as a logical zone BY DESIGN; silence there is expected-by-construction, NOT evidence. The evidence is code inspection.
- `MatrixProducer::queue_` - silent (mu_-covered negative control).

### 9.5 Patch and binary provenance
- Instrumentation patch (tracked): `doc/v10.1/patches/io_matrix_instrument_final.patch` — 6 files, 382 lines, 16,224 bytes, sha256 `F9CA5B8CA820A44FE877D298DFBA0549DE9C8279F735E0DA23F7826E9025EACC`. `git apply --check` = 0 on the clean HEAD tree; `git apply --reverse --check` = 0 against the fully instrumented tree used for the soak. It is instrumentation-only: all product changes are `#ifdef PHOENIX_RACE_SENTINEL`-sealed except two behaviour-equivalent refactors that were reverted; never apply to production builds except for detector runs.
- Detector binary: `build/tmp/phoenix_main.io_race2.exe`, sha256 `D3380A3357C2908792D3204CE9BA17B8B0C5580A8B7663784827920C3782D717`. All six instrumentation tag strings (`io::matrixArtifact`, `mission::attachments.json`, `io::gLastRequestedTargetDim`, `io::MatrixServiceClient`, `MatrixProducer::queue_`, `/api/debug/race/io_status`) are embedded in the binary (byte scan: 6/6 found). Both sidecar builds ended `EXIT=0` (`build/tmp/race_sentinel/build_io_race.log`, `build_io_race2.log`).
- Working tree after the runs: all six instrumented files reverted; `git status` clean; 0 `PHOENIX_RACE_SENTINEL` markers remain in the five product files (116 keeps 4 pre-existing HEAD Phase-2 markers that are not from this work).
- Evidence: `build/tmp/race_sentinel/io_matrix_postfix_tagged/` (summary JSON, report md, io_status snapshots) and `build/tmp/race_sentinel/io_matrix_postfix/` (15-min diagnostic run).

### 9.6 Follow-ups (not fixed here)
1. `subprocess::startupNet` lazy static bools without a lock (LOW #5).
2. `ScopedTrainableMemory::bucket lastBenefitHarmBias` plain write outside `fieldMu` (`autonomy_stack.cpp:1918-1926`) - now confirmed by the detector firing once; fix in the memetic/autonomy round.
3. Per-spawn log path instead of the fixed `CREATE_ALWAYS` target (LOW #6).
