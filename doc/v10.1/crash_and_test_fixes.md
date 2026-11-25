# crash_and_test_fixes.md — v10.2 concurrency crash + test isolation/hang fixes

Date: 2026-11-22.  Author: sidecar workstream (delegated agent).
Scope: three avoided items from the v10.1 backlog, fixed and verified in
isolation.  **No production process was stopped, restarted or rebuilt**; no
`compile.bat` was run; no git commit was made.  The live gateway (`:5096`) and
the four `llama-server` processes kept running throughout.  All builds and test
binaries are sidecars with unique names under `build/tmp/`.

| item | status | primary evidence |
|---|---|---|
| TASK 1 — `/phx` + `process_token` crash on the split endpoint | root cause found, fixed in the vendored server, reproduced before / clean after | `build/tmp/token_crash/determinism/summary.json` |
| TASK 2 — `EmotionSystemLifecycle.Sample3/4/5/6/8` `cannot remove … file in use` | fixed (unique per-test dirs); same defect fixed in 3 more suites | `build/tmp/crashfix_dm/iso_*`, `build/tmp/llama_patch_repair/` |
| TASK 3 — `DeploymentMatrix*` shard stalls (s05/s07, 2 h) | root cause found (unbounded `_popen`+`fgets`), fixed with a 5 s bounded probe + watchdog + unique report dirs | `build/tmp/crashfix_dm/probe_*.bt.txt`, `dm_*_after.log` |

---

## 0. Why the old crash description was misleading

`doc/v10.1/round_2026-11-15.md` §10.5 records the crash as

```
0xC0000005 @ process_token (0x7286e)
```

`samples/../llama-server.exe` never had a `process_token` symbol at file offset
`0x7286e`: **`0x7286e` is an offset inside `C:\WINDOWS\System32\ucrtbase.dll`**.
The Windows Application log for `llama-server.exe` contains two distinct
signatures:

| signature | WER fields | meaning |
|---|---|---|
| `0xC0000409` | faulting module `ucrtbase.dll`, offset `0x7286e` | CRT fail-fast from `abort()` — every `GGML_ASSERT` failure in llama.cpp ends here (exit code 3) |
| `0xC0000005` | faulting module `llama-server.exe`, offsets `0x137437` / `0x138d37` / `0x2ae607` | genuine access violation (different builds/timestamps) |

So the "process_token" attribution is a symbolisation error: `0x7286e` is the
ucrtbase abort thunk, and the real failing code is the llama.cpp assertion that
fired.  The reproduced aborts (below) are exactly those assertions.

---

## 1. TASK 1 — `/phx` split endpoints decode on the same `llama_context`

### 1.1 Code path

`outsides/llamacpp/examples/server/server.cpp` (Phoenix vendor patch):

- `handle_phx_enc`, `handle_phx_infer`, `handle_phx_dec`, `handle_phx_generate`
  call `llama_phx_encode()/llama_phx_infer()/llama_phx_decode()` **directly on
  `ctx_server.ctx`** from httplib worker threads (bypassing the task queue);
- the only lock was `ctx_server.phx_mutex`, taken **per individual
  `llama_phx_*` call** (server.cpp, handlers at former lines 4179/4238/4288/
  4404/4422/4596/4769), so a second request could interleave between two steps
  of the first one (and the first request's KV cache would be cleared under it);
- the normal generation loop `server_context::update_slots()` →
  `common_sampler_sample()` → `process_token()` also decodes on that context and
  **never took `phx_mutex`**;
- `/phx/generate` calls `llama_kv_cache_clear()` on every request (fresh KV per
  request), which invalidates the KV state of any in-flight completion.

`module_overrides/llama_split_backend_client.cpp` (client side) sends
`/phx/enc`, `/phx/generate`, `/phx/cancel`; `main_hub_parts/112_section_
before_contexthint.inc::callLlamaCppBackend` selects that split path when
`main.inference.llamaUseSplitBackend=true` (the current `config/phoenix.json`
default) or when unit rows are routed to the split (`splitWhenUnits`).

### 1.2 Minimal repro (standalone, added to the repo)

`tools/phx_split_race_repro.py` — one client on `/completion`, one on
`/phx/generate`, both against the same server; it reports `CRASH/CLEAN` and
fails (exit 1) on a crash.  It starts no server itself; point it at a private
sidecar:

```powershell
# sidecar only, never a production port:
build\tmp\token_crash\bin\llama-server-phx-before.exe -m GGUF_models\tinyllama-1.1b-chat-v1.0.Q4_K_M.gguf `
    --host 127.0.0.1 --port 18331 -c 2048 -ngl 0 --parallel 3 --no-webui
python tools\phx_split_race_repro.py --port 18331 --seconds 60 --workers 2 --json-out out.json
```

The same command is the **regression test**: it fails before the fix and passes
after it.

### 1.3 Root cause

`llama_context` is not thread-safe.  `/phx/*` and the slot loop decode on the
same context concurrently; `/phx` also clears the KV cache and reallocates the
output/logits buffers while `update_slots()`/`process_token()` are sampling from
them.  Reproduced failure signatures (sidecar stderr, three independent runs):

```
src/llama.cpp:8739: GGML_ASSERT(strcmp(res->name, "result_output") == 0 && "missing result_output tensor") failed
src/llama.cpp:8796: GGML_ASSERT(backend_embd != nullptr) failed
llama_set_inputs: 'lctx.inp_out_ids' is not created
```

Each `GGML_ASSERT` aborts the process (CRT exit code 3; WER records it as
`0xC0000409` in `ucrtbase.dll` at `0x7286e`).  Under other interleavings the same
race produces a plain access violation inside `llama-server.exe`
(`0xC0000005`).

### 1.4 Fix (server-side, in the canonical vendor patch)

`examples/server/server.cpp` gained an exclusive gate:

```cpp
// server_context:
std::mutex phx_gate_mutex;
std::condition_variable phx_gate_cv;
bool phx_exclusive = false;          // guarded by phx_gate_mutex
bool phx_slot_loop_in_pass = false;  // guarded by phx_gate_mutex
int  phx_active_slots = 0;           // guarded by phx_gate_mutex

bool phx_acquire_exclusive(int timeout_ms);   // waits for slots idle, bounded
void phx_release_exclusive();

// update_slots(): RAII SlotPassGate at the very top
//   - parks the loop while phx_exclusive is set (no decode, no KV clear);
//   - publishes phx_slot_loop_in_pass / phx_active_slots for the handler wait.
// all four /phx handlers:
if (!ctx_server.phx_acquire_exclusive(30000)) { 503 ERROR_TYPE_UNAVAILABLE; return; }
struct PhxExclusiveRelease { ... ~() { s.phx_release_exclusive(); } } release{ctx_server};
```

Notes / trade-offs:

- The gate covers the **whole** `/phx` request (not one decode step).  A `/phx`
  request therefore owns the context for its full generation; concurrent
  completion requests are parked and a `/phx` request that cannot obtain
  ownership within 30 s gets HTTP 503 (clean refusal, never a race).
- This serialises split-path traffic per server process.  The gateway's text
  fallback (`llamaTextChat` → `/completion`) still works after a 503, so chat
  degrades to the stock path instead of corrupting the server.
- The endpoint remains documented as an offline/single-tenant facility.  The
  structural follow-up is a **dedicated `llama_context` for `/phx`** (own KV
  cache, no gate); that removes the serialisation cost and is listed in §6.
- `/phx/cancel` is not implemented in the current vendor tree (the client's
  best-effort call returns 404); a long `/phx/generate` cannot be cancelled and
  therefore holds the gate.  Also a follow-up in §6.

Integration was done the way the repo defines vendor truth
(`doc/v10.1/vendor_patch_stack.md`):

| item | value |
|---|---|
| live tree edit | `outsides/llamacpp/examples/server/server.cpp` — canonical tree is +780 lines vs pristine `733dd8df`; the exclusive gate adds a further **+124** (file total +904) |
| canonical patch regenerated | `llama_server_mods/phoenix_vendor_733dd8df.patch` (**78,143 B**, sha256 `d7fd279d25be2ee033090cf50a7b537e67f1198f35a9b057e388c65be8c13459`) |
| truth file updated | `llama_server_mods/vendor_733dd8df.sha256.json` (`server.cpp` 228,736 B, sha256 `47cebf64148f4343575d82c79fe5853afa07b4fb29a136eab4ee430654672020`) |
| acceptance | `pwsh tools/vendor_patch_verify.ps1` → **PASS** (pristine `733dd8df` + patch reproduces all 10 files byte-for-byte) |

### 1.5 Before / after evidence

Pre-fix binary: `outsides/llamacpp/build-gcc/bin/llama-server-units2.exe`
(built 2026-11-22 00:01, canonical tree **without** the gate), copied to
`build/tmp/token_crash/bin/llama-server-phx-before.exe`.
Post-fix binary: sidecar build from the patched tree in
`build/tmp/token_crash/llama_build/bin/llama-server.exe`.

| run | binary | repro result | server exit | wall |
|---|---|---|---|---|
| before_r1 | pre-fix | **CRASH** | 3 (abort) | 1.2 s |
| before_r2 | pre-fix | **CRASH** | 3 | 30.3 s |
| before_r3 | pre-fix | **CRASH** | 3 | ~3 s |
| after_r1 | gate | **CLEAN** | alive (harness stopped it) | 60 s mixed traffic |
| after_r2 | gate | **CLEAN** | alive | 60 s mixed traffic |
| after (first run) | gate | **CLEAN** | alive | 114 s mixed traffic |

Artifacts: `build/tmp/token_crash/determinism/summary.json`,
`before_r*_*.err.log` (assertions above), `after_r*_*.repro.json` (counts + the
503 refusals that prove the gate is active).  The fixed sidecar served real
`/completion` and `/phx/generate` traffic for 114 s with no crash; the before
sidecar died within 1.2 s of mixed traffic.

**Production caveat:** the live servers still run the pre-fix binary.  The fix
is in the vendored source + canonical patch, so the next sanctioned
`llama-server` build (RDK netboot / `compile.bat` with `PHOENIX_LLAMA_SPLIT=1`)
ships it; no live server was rebuilt or restarted here.  Until then, treat
`main.inference.llamaUseSplitBackend=true` as race-prone if any other client
also uses `/completion` on the same server.

---

## 2. TASK 2 — EmotionSystemLifecycle test isolation

### 2.1 Symptom (baseline)

`build/tmp/w_buildspeed/gtest_shards_20261122_001919/s01.log` (163 tests,
247 s): 5 failures, all

```
C++ exception with description "filesystem error: cannot remove:
  ... [test_lifecycle_session.db]" thrown in the test body.
[  FAILED  ] EmotionSystemLifecycle.Sample3_SessionLifecycle
... Sample4_MultipleSessionsLifecycle, Sample5_EmotionEvolution,
    Sample6_CustomAnalyzerLifecycle, Sample8_ConcurrentSessions
```

Sample1/Sample2/Sample7 passed: Sample7 destroys its `EmotionSystem` in an inner
scope, and Sample1/2 never open the database.

### 2.2 Root cause (two defects, same line of code)

1. `EmotionSystem` opens its SQLite storage in the constructor and closes it in
   `SQLiteEmotionStorage::~SQLiteEmotionStorage()` (`emotion_system.cpp:150`
   `sqlite3_close_v2`, `:529` destructor).  The tests called
   `std::filesystem::remove(testDb)` **while the system object was still alive**
   → Windows sharing violation, and `std::filesystem::remove` *throws*
   (`std::filesystem::remove` has no error_code argument in these tests).
2. The file names were fixed relative names (`test_lifecycle_*.db`) and the
   sharded runner starts many gtest processes in the **same working directory**,
   so processes could also collide on the same path.  That is why the failure is
   intermittent and why the same suites survived in single-process runs.

### 2.3 Fix

New test helper `tests/gtest/test_tmp_dir.hpp`:

- `phoenix_test::ScopedTempDir` — mkdtemp-style: unique directory per process,
  per test and per construction under `%TEMP%` (`<tmp>/phoenix_gtest/<tag>_<pid>_
  <steady-clock>_<seq>`), created eagerly and removed recursively by the
  destructor.  Declared **before** the objects that open files in it, so the
  destructor runs after those objects are gone.
- `phoenix_test::ScopedCwd` — temporary working directory for the one test that
  deliberately exercises a default relative storage path (`Sample10`).

Converted `tests/gtest/unit/emotion_system/test_emotion_system.cpp`:
every test gets its own `ScopedTempDir` + `testDir.file("…db")`, all explicit
`std::filesystem::remove(...)` calls are gone, the fixture holds
`ScopedTempDir testDir_` as its first member.  (37 test bodies + fixture +
Sample1/9/10.)

The same defect existed in three more suites and was fixed with the same
pattern (they were failing in the sharded runs — and already failed in the
baseline run's `s10`, see §5):

- `tests/gtest/subsystem/test_full_system_integration.cpp`
- `tests/gtest/integration/test_end_to_end.cpp` (DB **and** platform data dir)
- `tests/gtest/subsystem/test_emotion_plugin_integration.cpp`

### 2.4 Before / after evidence (4 simultaneous copies, one working directory)

`build/tmp/crashfix_dm/concurrent_iso_proof.ps1` runs four copies of the same
binary with the same filter (`EmotionSystemLifecycle.*`, `EmotionSystemTest.*`,
`EmotionSystemProcessMessage.*`, `EmotionSystemGetContext.*`,
`EmotionSystemGetState.*`) in the shared `phoenix/` CWD:

| binary | copies | copies exit 0 | failed test lines | `cannot remove` hits | dir |
|---|---|---|---|---|---|
| pre-fix `build/tmp/w_buildspeed/gtest.parallel.exe` | 4 | **0/4** | 338 | **191** | `build/tmp/crashfix_dm/iso_before_20261122_102145` |
| fixed `gtest.crashfix2.exe` | 4 | **4/4** | **0** | **0** | `build/tmp/crashfix_dm/iso_after_20261122_102838` |

Sharded proof — the **exact s01 test set** of the failing run
(`run_s01.bat` filter, 163 tests), executed three times with `-ShardMode native
-Shards 8` so tests of *one suite* run concurrently in different shard
processes (the strongest form of the isolation test):

| run | dir | tests | passed | failed | EmotionSystemLifecycle | `cannot remove` hits | wall | exit |
|---|---|---|---:|---:|---:|---:|---:|---:|
| s01 #1 | `proof/gtest_shards_20261122_105657` | 163 | **163** | **0** | 10/10 PASS | 0 | 198.8 s | 0 |
| s01 #2 | `proof/gtest_shards_20261122_110017` | 163 | **163** | **0** | 10/10 PASS | 0 | 195.8 s | 0 |
| s01 #3 | `proof/gtest_shards_20261122_110334` | 163 | **163** | **0** | 10/10 PASS | 0 | 194.3 s | 0 |

(The exact s05/s07 original shard filters were also replayed once each on the
fixed binary — see `build/tmp/crashfix_dm/proof/proof.out.log`.)

Timing note: on this host `EmotionSystem` teardown (SQLite WAL checkpoint →
`FlushFileBuffers`) can take ~36 s per test under heavy disk load; that is a
property of the machine/fsync, not of the isolation fix, and it makes a full
2,598-test sharded run slow when many emotion suites land in one shard.

---

## 3. TASK 3 — DeploymentMatrix shard stalls (s05 / s07)

### 3.1 Symptom

`build/tmp/w_buildspeed/gtest_shards_20261122_001919`: s05 stops at

```
[ RUN      ] DeploymentMatrixEndToEnd.AllConfigsProduceStatusReport
```

and s07 stops at

```
[ RUN      ] DeploymentMatrixLoadAll.AllGeneratedConfigsAreRunnable
```

Both processes were killed by the runner's 2 h `-TimeoutSec`, leaving no JSON.
(The same run also had the 5 EmotionSystemLifecycle failures in s01 and, as it
turned out, 24 pre-existing failures elsewhere — see §5.)

### 3.2 Diagnosis (gdb on the live shard processes)

Re-running the load_all test alone reproduced the stall in 150 s.  Attaching gdb
(`build/tmp/crashfix_dm/probe_*.bt.txt`) showed:

```
#0 ntdll!ZwReadFile
#2 msvcrt!_read
#5 msvcrt!fgets
#6 onnxRuntimeAvailable () at audio_model.cpp:1420
#7 status () at audio_model.cpp:1250
#8 phoenix::io::createAudioModel () at audio_model.cpp:1507
#9 phoenix::io::createAudioEncoder ()
#10 DeploymentMatrixLoadAll_...::TestBody ()
```

and the live child tree/process was

```
gtest.parallel.exe  ->  cmd.exe /c E:\...\Python314\python.exe -c "import onnxruntime" 2>NUL
                    ->  python.exe  -c "import onnxruntime"
```

i.e. the parent blocked in a **blocking `fgets` on a `_popen` pipe** and the
spawned python process had not exited (gdb could not attach to it, error 87 —
loader/process state; the command line proves it was the probe).

### 3.3 Root cause

`audio_model.cpp::onnxRuntimeAvailable()` (old code):

```cpp
std::string probe = py + " -c \"import onnxruntime\" 2>NUL";
FILE *p = _popen(probe.c_str(), "r");
char buf[64];
bool ok = (fgets(buf, sizeof(buf), p) != nullptr);   // NO TIMEOUT
_pclose(p);
```

- it is called from `AudioLocalOnnxModel::status()` for **every model instance**
  the deployment matrix creates (649 configs × up to 4 models, ~2,600 spawns);
- the `fgets` waits forever if the child stalls (the observed python child never
  finished; under 16 parallel shards + heavy disk load this is exactly the kind
  of startup stall Windows produces);
- the probe is not cached, and it leaks the embedded interpreter's
  `PYTHONHOME`/`PYTHONPATH` into the child (the same hygiene bug
  `local_onnx.cpp` works around with `set PYTHONHOME=`).

There is also a **semantic bug**: a silent successful import prints nothing, so
`fgets` returns NULL and the probe reports "unavailable" even when onnxruntime is
installed.  The fix preserves that historical result (so this change cannot
silently activate the never-exercised local-ONNX path) and documents switching
to exit-code semantics as a separate decision.

### 3.4 Fix

`audio_model.cpp`:

- the probe now runs through `phoenix::subprocess::run` with a **5 s hard
  deadline** (`TerminateProcess` on timeout, fail-closed);
- it is a **magic static** (one probe per process, not 2,600);
- the subprocess helper strips `PYTHONHOME` / `AI_PYTHON_HOME` / `PYTHONPATH`
  from the child environment, so the embedded interpreter cannot poison it;
- a stderr diagnostic is printed once when the probe times out.

Tests:

- `tests/gtest/test_watchdog.hpp` — `phoenix_test::DeadlineWatchdog`: a 300 s
  per-test deadline that prints the current config and exits with code 86
  instead of hanging for the shard timeout.  Wrapped around
  `AllConfigsProduceStatusReport` and `AllGeneratedConfigsAreRunnable`.
- `DeploymentMatrixEndToEnd` reports now go to a **unique directory** per process
  (`build/deployment_matrix_runs/<pid>_<stamp>/…`) instead of the fixed
  `build/deployment_matrix_*_report.json` (same isolation class as TASK 2).
- the watchdog is armed only in the test suite; production code has no watchdog.

### 3.5 Before / after evidence

| run | binary | result |
|---|---|---|
| pre-fix `DeploymentMatrixLoadAll.AllGeneratedConfigsAreRunnable` (isolated) | `gtest.parallel.exe` | **hung > 150 s**, gdb stack as above (killed) |
| pre-fix shard s07 | `gtest.parallel.exe` | killed at 2 h, no JSON |
| pre-fix shard s05 | `gtest.parallel.exe` | killed at 2 h, no JSON |
| post-fix `AllConfigsProduceStatusReport` | `gtest.crashfix.exe` | **PASS, 3.9 s**, 649 configs, 541 local-ready, report in unique dir (`build/tmp/crashfix_dm/dm_status_after.log`) |
| post-fix `AllGeneratedConfigsAreRunnable` | `gtest.crashfix.exe` | **PASS, 8.6 s**, 649 configs (`build/tmp/crashfix_dm/dm_load_after.log`) |
| post-fix exact **s05** filter (163 tests, single process, the shard that used to stall) | `gtest.crashfix2.exe` | **163/163 PASS, 0 fail, 834.5 s, exit 0** (`proof/gtest_shards_20261122_110649`) |
| post-fix exact **s07** filter (162 tests, single process) | `gtest.crashfix2.exe` | **162/162 PASS, 0 fail, 9.26 s, exit 0** (`proof/gtest_shards_20261122_112045`) |

The s05 wall (834 s) is entirely the fsync-slow `EmotionSystem` teardown described
in §2.4 (10 `EmotionSystemProcessMessage` + 10 `EmotionSystemGetContext` tests at
~36 s each); the 2 h stall is gone and the shard produced a complete JSON/exit 0.

---

## 4. Diffs (what changed, no commit)

| file | change |
|---|---|
| `outsides/llamacpp/examples/server/server.cpp` | exclusive gate (§1.4), +124 lines on top of the canonical patch (file total +904 vs pristine) |
| `llama_server_mods/phoenix_vendor_733dd8df.patch` | regenerated from the live tree, now 78,143 B / sha256 `d7fd279d…13459` |
| `llama_server_mods/vendor_733dd8df.sha256.json` | `server.cpp` hash/bytes updated + note |
| `audio_model.cpp` | bounded, cached, env-clean ONNX-runtime probe |
| `tools/phx_split_race_repro.py` | new standalone crash regression harness |
| `tests/gtest/test_tmp_dir.hpp` | new `ScopedTempDir` / `ScopedCwd` helpers |
| `tests/gtest/test_watchdog.hpp` | new 300 s anti-hang test watchdog |
| `tests/gtest/unit/emotion_system/test_emotion_system.cpp` | unique dirs in 37 tests + fixture + 3 literals |
| `tests/gtest/unit/autonomy/test_deployment_matrix_endtoend.cpp` | watchdog + unique report dir |
| `tests/gtest/unit/autonomy/test_deployment_matrix_load_all.cpp` | watchdog |
| `tests/gtest/subsystem/test_full_system_integration.cpp` | unique dirs (10 tests + fixture) |
| `tests/gtest/integration/test_end_to_end.cpp` | unique dirs (10 tests + fixture, DB + platform dir) |
| `tests/gtest/subsystem/test_emotion_plugin_integration.cpp` | unique dirs (10 tests + fixture) |

The working tree also contains other agents' in-flight edits
(`audio_env_decomposer.*`, `external_mixed_modal_io.cpp`, `frontend_server.cpp`,
…); this workstream touched only the files above.  Because another agent's
`audio_env_decomposer.cpp` was not yet in `COMMON_SOURCES`, the sidecar gtest
link was produced by reusing the parallel-build objects plus
`obj_gtest/audio_env_decomposer.cpp.o`; no shared build file was edited.

---

## 5. Pre-existing failures found while proving the runs

The full 16-shard replay exposed 24 failures that **also exist in the pre-fix
baseline** (e.g. `s10.log` of `gtest_shards_20261122_001919`):

- `FullSystemIntegration.*`, `EndToEndSessionFlow.*`,
  `EmotionPluginSubsystem.*` — same "remove while the SQLite handle is open"
  defect; **fixed here** with the same `ScopedTempDir` pattern (§2.3).
- `MatrixRespawnTracker.WindowRolloverClearsAttemptCap` — logic failure at
  `tests/gtest/unit/io/test_matrix_respawn_policy.cpp:155`
  (`attemptsInWindow()` 0 vs 1); present in the baseline `s12.log`, **not**
  touched by this workstream.

---

## 6. Follow-ups (not done here)

1. **Dedicated context for `/phx`** — remove the 30 s exclusivity cost by giving
   the split endpoints their own `llama_context` (own KV cache) instead of the
   gate.  Cleanest long-term fix; requires extra KV memory per parallel split
   stream.
2. **`/phx/cancel`** — the client already calls it, the vendor tree does not
   implement it; a long `/phx/generate` currently cannot be cancelled and holds
   the exclusive gate.
3. **ONNX probe semantics** — switch `onnxRuntimeAvailable()` to exit-code
   semantics only after evaluating the local-ONNX path (it would activate a path
   that has effectively been dead; `best.onnx` files exist under
   `runtime_store/models/additive_jepa/`).
4. **`local_onnx.cpp` / `video_model.cpp`** still use raw `_popen` + `fgets` for
   the python ONNX runner (unbounded).  Not on the replicated test path once the
   probe is cached, but the same timeout treatment is recommended.
5. **SQLite teardown cost** — `SQLiteEmotionStorage::close()` performs a WAL
   checkpoint + `FlushFileBuffers`; under disk load a single test can spend
   ~36 s there.  A test-only `PRAGMA synchronous=OFF` / no-checkpoint close would
   remove the variance from CI.

---

## 7. Reproduction commands (copy/paste, all sidecar)

```powershell
# ---- TASK 1: crash repro + regression test (private sidecar ports only)
$env:PHOENIX_LLAMA_SPLIT=1                      # for the build path, not this run
build\tmp\token_crash\bin\llama-server-phx-before.exe -m GGUF_models\tinyllama-1.1b-chat-v1.0.Q4_K_M.gguf `
  --host 127.0.0.1 --port 18331 -c 2048 -ngl 0 --parallel 3 --no-webui
python tools\phx_split_race_repro.py --port 18331 --seconds 60 --workers 2
# expected on the pre-fix binary: verdict CRASH (exit 1); on the gate build: CLEAN (exit 0)

# ---- TASK 2: isolation proof (4 copies in one working directory)
pwsh -NoProfile -File build\tmp\crashfix_dm\concurrent_iso_proof.ps1 `
  -Exe build\tmp\crashfix_dm\gtest_build\gtest.crashfix2.exe -Label after -Copies 4

# ---- TASK 3: deployment matrix (used to hang for hours)
build\tmp\crashfix_dm\gtest_build\gtest.crashfix2.exe `
  --gtest_filter=DeploymentMatrixEndToEnd.AllConfigsProduceStatusReport:DeploymentMatrixLoadAll.AllGeneratedConfigsAreRunnable

# ---- focused sharded proof, exact s01/s05/s07 filters of the failing run
pwsh -NoProfile -File build\tmp\crashfix_dm\run_proof.ps1 -Runs 3

# ---- vendor truth gate after the patch regeneration
pwsh -NoProfile -File tools\vendor_patch_verify.ps1
```

## 8. Artifact index

| artifact | path |
|---|---|
| fixed sidecar llama-server (gate build) | `build/tmp/token_crash/llama_build/bin/llama-server.exe` |
| pre-fix sidecar copy | `build/tmp/token_crash/bin/llama-server-phx-before.exe` |
| crash before/after matrix | `build/tmp/token_crash/determinism/summary.json` + `before_r*`/`after_r*` logs |
| crash gdb stacks (pre-fix) | `build/tmp/token_crash/determinism/before_r*.err.log` |
| hang gdb stacks | `build/tmp/crashfix_dm/probe_*_*.bt.txt`, `deep2_*.gtest.bt.txt` |
| isolation before/after | `build/tmp/crashfix_dm/iso_before_*`, `iso_after_*` |
| deployment matrix after | `build/tmp/crashfix_dm/dm_status_after.log`, `dm_load_after.log` |
| sharded proof | `build/tmp/crashfix_dm/proof/` (s01 ×3: `…105657`, `…110017`, `…110334`; s05: `…110649`; s07: `…112045`) + `proof.out.log` |
| sidecar gtest binary | `build/tmp/crashfix_dm/gtest_build/gtest.crashfix2.exe` |
| vendor patch | `llama_server_mods/phoenix_vendor_733dd8df.patch` |
| vendor hash truth | `llama_server_mods/vendor_733dd8df.sha256.json` |
| vendor verify result | `build/tmp/vendor_patch_verify/last_result.json` |
| this document | `doc/v10.1/crash_and_test_fixes.md` |
