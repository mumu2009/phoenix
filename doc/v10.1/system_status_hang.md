# `/api/system/status` hang — production forensics and bounded-status fix (2026-11-24)

Status: **fix implemented in the working tree; sidecar built and verified in isolation; NOT activated.**
Production gateway pid **8444** was never stopped, killed, or restarted by this work.
No `compile.bat`, no git commit, no GPU work, no writes to the production store.

Owner action required: **one gateway restart** — exact procedure in section 9. Do not run it from this task.

---

## 0. TL;DR

* `/api/health` is fast because it touches nothing shared. `/api/system/status` calls
  `ControllerPool::listMetrics()`, which for each of the **7 in-process controllers** calls
  `LocalController::metrics()` → `RuntimeState::metrics()` **and** `RuntimeState::cloneParams()`.
  Both used to take that controller's coarse `RuntimeState::stateMu_`.
* `stateMu_` is held for **seconds-to-minutes** by two legitimate producers:
  1. chat: `RuntimeState::processInput()` → `mapWordsToMemesOrdered()` → `KVMStore::getMemeWords()`
     (copying `KVMStore::OrderedSet`, `memmove`), and
  2. rotation: `RotationManager::runCycle()` → `RuntimeState::fromSnapshot()` →
     `KVMStore::link()` → SQLite `put` / `loadOrdered` (WAL writes, `memmove`).
* A status request therefore queues behind any busy controller. Because the gateway runs
  **`httpThreads = 4`**, four blocked status handlers consume every drogon worker; then even
  `/api/health` cannot be scheduled. This is exactly the observed transition from "health 6 ms,
  status hangs" to "everything hangs".
* Fix: the three metric counters are now published through atomics and params through an immutable
  snapshot, so status **never takes `stateMu_`**. A 1000 ms per-request budget marks the response
  `degraded=true` (and logs) if anything still overruns. All existing fields are unchanged.
* Isolated proof: with an artificial 15 s hold of `stateMu_`, the **unfixed** sidecar times out at
  4 s on status, while the **fixed** sidecar answers in **15 ms** and health in 2 ms. Under 3
  concurrent chats the final sidecar answers status in **12 ms**.

---

## 1. Incident and live state (read-only)

### 1.1 Process / image

| item | value |
|---|---|
| pid | `8444` |
| image | `E:\079\v6.0Alixander\phoenix\phoenix_main.exe` |
| image SHA-256 | `10D60071EFEB0A4EB5B76E28F0B97D61ED094CE26B8DA1663F1C822BDDF64FAA` |
| start | 2026-11-24 14:29:24 (+08:00) |
| listener | `127.0.0.1:5096` |
| parent | pid 10748 = `build\tmp\gateway_loop.ps1` (respawn wrapper) |
| threads / working set | 77 threads / ~1.30 GB at 21:32 (task reported ~1.48 GB) |
| child | pid 32568 `--frontend-only=1` (UI, :5081) |

The task's "image 10D60071…" matches the file hash exactly, so the on-disk image is the running image.
It was built 2026-11-23 21:40, i.e. **before** several 2026-11-24 working-tree edits
(`main.cpp`, `main_hub_parts/116_section_tail.inc`, `frontend_server.cpp`). See section 8.4.

### 1.2 Effective pool / HTTP topology

From `config/phoenix.json`:

| key | value |
|---|---|
| `main.groupProc` | `false` → in-process `ControllerPool` (no group-worker RPC) |
| `main.aiCount` / `groupCount` / `groupSize` | 7 / 3 / 7 → `planControllerLayout(7,3,7)` = **one group, 7 controllers** (`G1_AI1..G1_AI7`) |
| `frontend_server.httpThreads` | **4** |
| `rotation` | not configured → `RotationManager` default `cycleMs = 300000` (5 min), `running=true` |
| `runtime_store` | 462,937 files / ~183.7 GB total; `ai_store.sqlite` 243 MB + 64 MB WAL at the time |

Each of the 7 `LocalController`s owns a separate `RuntimeState`, hence a **separate `stateMu_`**.

### 1.3 Observed HTTP behaviour (production, read-only probes)

| time | request | result |
|---|---|---|
| 21:03 | `/api/health` (reported) | ~6 ms |
| 21:04 (first probe) | `/api/health` | timed out at 8 s (after earlier status probes had queued) |
| 21:05–21:09 | `/api/system/status` x3 | timed out at 8 s / 25 s (during gdb samples) |
| 21:30 | `/api/health` | 200 in 58 ms |
| 21:30 | `/api/system/status` | **timed out at 5.3 s** |
| 21:35 | `/api/system/status` | **200 in 6019 ms**, 4704 bytes |
| 21:36 | `/api/system/status` | **200 in 2884 ms** |
| 21:36 | `/api/health` | 200, 67 bytes |

The status body observed from the live image has keys
`codename, controllers, groups, load, memory, ok, processCpuPercent, redis, rotation, uptime, version`
and **no `window5` / `degraded`** — the live image predates the current tree's UI status additions.
`controllers` has 7 entries; `rotation = {running:true, cycleMs:300000}`.

Latency is variable (2.9–6.0 s) because it depends on which controller's `stateMu_` is busy at the
moment; when the holder releases, the request completes.

---

## 2. Read-only stack samples (pid 8444)

### 2.1 Method

* Debugger: `C:\msys64\mingw64\bin\gdb.exe` — GNU gdb 17.2. Symbols are embedded in the 48 MB exe
  (no PDB on disk); frames resolve to real function names.
* Command file per sample:
  ```
  set pagination off
  set confirm off
  set width 0
  set height 0
  thread apply all bt 12
  detach
  quit
  ```
* Invocation: `gdb -p 8444 -batch -x sampleN.gdb`
* While attached, one `/api/system/status` request was issued; the process was paused for
  **1.6–1.8 s per sample**, then gdb detached. The process was **not** killed or restarted.
* Samples: `build\tmp\sysstatus_20261124\stacks\sample{1,2,3}.out.txt`
  (112,573 / 112,471 / 99,206 bytes). `.err.txt` empty; gdb exit 0.

### 2.2 Sample 1 — holder is a chat request

Thread 74 (`0x8404`), running (not blocked):

```
#0  msvcrt!memmove
#1  KVMStore::OrderedSet::OrderedSet(KVMStore::OrderedSet const&)
#2  KVMStore::getMemeWords(std::string const&)
#3  phoenix::memetic::mappingCollectExistingMemes<...>
#4  RuntimeState::mapWordsToMemesOrdered(std::vector<std::string> const&)
#5  RuntimeState::processInput(nlohmann::json const&)
#6  ControllerPool::respondByName(std::string const&, nlohmann::json const&)
#7  SparkArray::dispatch(...)
#8  GatewayServer::setupRoutes()::{lambda#4}::operator()::{lambda#1}::operator()
```

Thread 5 (`0x274c`) is simultaneously in the **rotation** writer on another controller:

```
#0  msvcrt!memmove
#1  KVMStore::OrderedSet::OrderedSet(KVMStore::OrderedSet const&)
#2  KVMStore::loadOrdered(std::string const&)
#3  KVMStore::link(std::string const&, std::string const&, bool)
#4  RuntimeState::fromSnapshot(nlohmann::json const&)
#5  RotationManager::runCycle()
#6  RotationManager::start()::{lambda()#1}
```

Four drogon IO threads (68–71) are blocked on the same per-controller mutex:

```
#3  std::mutex::lock()
#4  LocalController::metrics[abi:cxx11]() const
#5  ControllerPool::listMetrics[abi:cxx11]() const
#6  drogon::internal::HttpBinder<...lambda #93>::run<...>
```

Four mission threads (75–78) are also waiting on `stateMu_` in
`RuntimeState::ensureSearchIndexSeeded(int)` (called from the autonomy/gateway mission lambda).

### 2.3 Samples 2 and 3 — holder is the rotation snapshot import

Both samples show the same holder (thread 5) inside `RuntimeState::fromSnapshot()`; sample 2 catches
it in SQLite prepare, sample 3 in `loadOrdered`/`memmove`:

Sample 2:
```
#5  ntdll!RtlEnterCriticalSection
#6  sqlite3LockAndPrepare.constprop.0
#7  sqlite3_prepare_v2
#8  SqliteKeyValueStore::put(std::string const&, nlohmann::json const&)
#9  NamespacedStore::put(...)
#10 KVMStore::link(...)
#11 RuntimeState::fromSnapshot(...)
```

Sample 3:
```
#7  msvcrt!free
#8  KVMStore::loadOrdered(...)
#9  KVMStore::link(...)
#10 RuntimeState::fromSnapshot(...)
#11 RotationManager::runCycle()
```

In samples 2 and 3 there is **no visible holder besides `fromSnapshot`**, yet four threads remain
blocked in `LocalController::metrics()` → `std::mutex::lock()` — i.e. the status path is waiting on
that controller's `stateMu_` while the rotation import writes the KVM/graph to SQLite.

### 2.4 Summary table

| sample | `stateMu_` writer visible | `LocalController::metrics` waiters |
|---|---|---|
| sample1 | chat `processInput → mapWordsToMemesOrdered` (t74) **and** rotation `fromSnapshot` (t5) | 4 (t68–t71) |
| sample2 | rotation `fromSnapshot → SqliteKeyValueStore::put → sqlite3_prepare_v2` (t5) | 4 (t68–t71) |
| sample3 | rotation `fromSnapshot → KVMStore::loadOrdered → memmove` (t5) | 4 (t68–t71) |

---

## 3. Root cause

### 3.1 Wait chain (before the fix)

```
drogon IO thread (1 of 4)
  /api/system/status handler
    pool_->listMetrics()                         ControllerPool (089)
      for each of 7 controllers:
        LocalController::metrics()               (087)
          runtime_->metrics()                    -> lock(stateMu_)  [065:911]
          runtime_->cloneParams()                -> lock(stateMu_)  [065:52]
```

So one status request performs up to **14 acquisitions of per-controller `stateMu_`** (7 controllers ×
2 calls). If **any** controller's mutex is busy, the request stalls. With 4 HTTP workers, four queued
status requests block all of them and `/api/health` (which takes no lock) cannot be scheduled.

### 3.2 Who holds `stateMu_` for so long

1. **Chat mapping** — `RuntimeState::processInput()` holds `stateMu_` for its whole scope
   (`065:513-514`) and calls `mapWordsToMemesOrdered()`, which for each token calls
   `kvm_.getWordMemeSet()` and `mappingCollectExistingMemes(...)→kvm_.getMemeWords(id)`. `getMemeWords`
   returns an `OrderedSet` **by value**, copying a possibly large ordered set (`memmove`). With the
   live graph this can take minutes. That is the `#0 memmove` in sample 1.
2. **Rotation snapshot import** — `RotationManager::runCycle()` (default every 5 min) calls
   `ctrlB->snapshot()` and `ctrlC->applySnapshot(...)`; `toSnapshot()`/`fromSnapshot()` take
   `stateMu_` (`065:929-930`) and `fromSnapshot` replays the entire snapshot into
   `MemeGraph`/`KVMStore`/`SessionManager`. `KVMStore::link` writes each entry through
   `SqliteKeyValueStore::put` into the 243 MB SQLite store + 64 MB WAL. That is the
   `sqlite3_prepare_v2` / WAL / `loadOrdered` / `memmove` in samples 2–3.

Both are "expensive source" holds of the same per-controller research-state mutex; neither is a
deadlock in itself.

### 3.3 Not a deadlock

* The holder advanced between samples (memmove → SQLite prepare → loadOrdered).
* In the isolated `slow=2 s` run the endpoint returned to **3 ms** after the lock was released.
* Live production status eventually returned in 2.9–6.0 s without any intervention.

### 3.4 Why `/api/health` first looked fine and then died

`frontend_server.httpThreads = 4` and every blocked status handler occupies one drogon IO thread.
The first one or two status requests leave workers free (health 2–58 ms); the 4th blocked handler
consumes the last worker and health stops being scheduled (observed timeout at 21:04). This is a
thread-pool amplification of the lock problem, not a separate health regression.

### 3.5 Relation to the existing research-state lock contract

`doc/v10.1/crash_research_state_lock.md` establishes that `stateMu_` is required for
`mapWordsToMemesOrdered()` / `runPropagation()` and that `OnlineResearcher::fallback()` must enter
through `withResearchStateLock()`. This fix **does not weaken or remove that contract**: all writers
and propagation paths still take `stateMu_`. Only the two read-only status snapshots
(`metrics`, `cloneParams`) stop taking it.

---

## 4. Isolated reproduction

### 4.1 Harness

Script: `build\tmp\sysstatus_20261124\iso_harness\run_iso.ps1` (project-relative; also copied under
the workspace `build\tmp` tree).

Safety properties:

* copies the candidate exe to its own `iso\phoenix_iso.exe` and runs with `cwd = <arm>\iso`;
* fresh isolated `runtime_store`, `lmdb`, `snapshots`, `config`;
* port **5151** (private 51xx family; 5101–5141 are occupied by unrelated private runs);
* `frontendEnabled=false`, `frontendSubprocess=false`, `disableWatchdog=true`,
  `robots.autoload=false`, autonomy/mission/AGI disabled, robots corpus not loaded;
* `frontend_server.httpThreads = 4` — deliberately the production value, so thread starvation is
  reproducible;
* the only production directory referenced is `GGUF_models` (read-only path validation; the model is
  never loaded because `llamaUseSplitBackend=false` and the HTTP backend points at `127.0.0.1:1`);
* stops only the pid it recorded itself; no `taskkill` by image name.

Load/probe:

* fire `LoadChats` concurrent `POST /api/chat` (small message), wait 1.2 s so the server is inside
  `processInput()` under `stateMu_`, then probe `/api/system/status` and `/api/health`;
* probe #2 after the simulated hold; optional probe #3 after release.

"Slow expensive source" hook: an **env-gated sleep inside `processInput()` immediately after taking
`stateMu_`**:

```cpp
if (const char* slowMs = std::getenv("PHOENIX_SYSSTATUS_TEST_SLOW_MS")) {
  int ms = std::atoi(slowMs);
  if (ms > 0) std::this_thread::sleep_for(std::chrono::milliseconds(ms));
}
```

It was present only in the two verification binaries (`phoenix_base_hook.exe`,
`phoenix_fix_hook.exe`) and **removed from the shipped source before the final build**; the final
source contains no `getenv` / `PHOENIX_SYSSTATUS_TEST_SLOW_MS` (grep-verified).

### 4.2 Results

| arm | exe | slow hold | chats | status #1 | status #2 | status #3 (after release) | health |
|---|---|---|---|---|---|---|---|
| `prod_fresh_load1` | copied production image `10D60071…` | 0 | 1 | **5 ms** | 3 ms | — | 2 ms |
| `base_hook_slow15s` | unfixed + hook | 15 s | 1 | **4034 ms timeout** | **4012 ms timeout** | — | 2 ms |
| `base_hook_slow2s_release` | unfixed + hook | 2 s | 1 | 888 ms | 581 ms | **3 ms** | 2 ms |
| `fix_hook_slow15s` | fixed + hook | 15 s | 1 | **15 ms**, `degraded=false` | 3 ms | 3 ms | 2 ms |
| `final_load3` | final fixed sidecar | 0 | 3 | **12 ms**, `degraded=false` | 3 ms | 3 ms | 2 ms |

Interpretation:

* The production image on a **fresh, small store does not hang** (5 ms). The defect therefore depends
  on **live state**: a large graph / many controllers busy with chat mapping and a 5-minute rotation
  importing the multi-hundred-MB SQLite/WAL. This is consistent with the live samples.
* The hook makes the mechanism deterministic: with `stateMu_` held for 15 s the unfixed build times
  out at 4 s twice, while the fixed build answers in 15 ms and does not take the lock.
* The release probe (3 ms) proves the baseline was a long hold, not a deadlock.

Final response shape (`final_load3\status1.json`) still has all original keys and adds only
`degraded`:
`codename, controllers, degraded, groups, load, memory, ok, processCpuPercent, redis, rotation, uptime, version, window5`.
Each controller entry still has `name/online/health/metrics/params` with the same field names.

---

## 5. Fix

### 5.1 Design

1. **Counters without the research lock.** `RuntimeState::metrics()` returns the three values
   (`requests`, `lastLatency`, `updatedAt`) from `std::atomic<int64_t>` members. The existing
   `metrics_` json is still updated under `stateMu_` for compatibility, but no reader needs it.
2. **Params snapshot.** `cloneParams()` returns a small immutable json cache guarded by its own
   `paramsCacheMu_`. The cache is republished from the constructor and at the end of
   `setParamsLocked()` (which already runs under `stateMu_`). Lock order is always
   `stateMu_ → paramsCacheMu_` for writers; readers take only `paramsCacheMu_`, so there is no cycle
   and no path that holds the cache mutex across IO.
3. **Deadline + degradation.** The status handler creates
   `phoenix::sysstatus::StatusBudget budget(1000)` at entry. `listMetrics()` and the group loop are
   wrapped in `try/catch`; if the budget is exceeded the handler returns the same payload with
   `degraded=true` and `degradedReason` (e.g. `deadline-1000ms`) and writes one
   `WARNING` line `[sysstatus] degraded reason=... elapsedMs=...`. On the normal path it adds
   `degraded=false` (and removes any stale reason).
4. The pure helpers live in `system_status_metrics.hpp` and are unit-tested (section 6.4).

### 5.2 Files changed

| file | change |
|---|---|
| `main_hub_parts/065_class_runtimestate.inc` | atomics for the 3 metrics; params cache + `publishParamsCache()`; `metrics()`/`cloneParams()` no longer lock `stateMu_` |
| `main_hub_parts/116_section_tail.inc` | status handler: `StatusBudget(1000)`, guarded `listMetrics`/groups, `degraded`/`degradedReason`, one log line |
| `main.cpp` | `#include <atomic>`, `#include "system_status_metrics.hpp"` (global scope — 116 is inside the class body) |
| `system_status_metrics.hpp` (new) | pure `budgetExceeded`, `markDegraded`, `markHealthy`, `StatusBudget` |
| `tests/gtest/unit/frontend/test_system_status_metrics.cpp` (new) | 6 unit tests |

Full patches: `build\tmp\sysstatus_20261124\diff_065.patch`, `diff_116.patch`.

Key hunks (abridged):

```cpp
// 065: metrics() — no stateMu_
json metrics() const {
  return json{{"requests", metricsRequests_.load(std::memory_order_relaxed)},
              {"lastLatency", metricsLastLatencyMs_.load(std::memory_order_relaxed)},
              {"updatedAt", metricsUpdatedAt_.load(std::memory_order_relaxed)}};
}

// 065: cloneParams() — immutable snapshot, tiny mutex only
json cloneParams() const override {
  std::lock_guard<std::mutex> lock(paramsCacheMu_);
  return paramsCache_;
}
```

```cpp
// 116: status handler
const phoenix::sysstatus::StatusBudget budget(1000);
bool degraded = false;
std::string degradedReason;
...
try { out["controllers"] = pool_->listMetrics(); }
catch (const std::exception &e) { degraded = true; degradedReason = std::string("listMetrics:") + e.what(); }
...
if (budget.exceeded()) { degraded = true; degradedReason = "deadline-1000ms"; }
if (degraded) { out = phoenix::sysstatus::markDegraded(out, degradedReason); /* log WARNING */ }
else { out = phoenix::sysstatus::markHealthy(out); }
```

### 5.3 Backward compatibility

* No field removed or renamed; no type change.
* `degraded` is always present (bool); `degradedReason` only when `degraded=true`.
* `controllers` remains an array of the same objects; `params` keeps the same 21 keys.
* The normal path is `degraded=false`; existing clients that ignore unknown fields are unaffected.

### 5.4 Deliberately unchanged

* `stateMu_` semantics for `processInput`, `toSnapshot`, `fromSnapshot`, `learnFromDialog`,
  `OnlineResearcher` — the crash-fix contract in `crash_research_state_lock.md` is untouched.
* Rotation behavior, snapshot contents, response ordering, auth behavior of the status route.
* No change to `/api/health`, rotation timing, or thread count.

---

## 6. Verification

### 6.1 Sidecar build (unique output; `compile.bat` not used)

```
pwsh -NoProfile -ExecutionPolicy Bypass -File tools\build_parallel.ps1 `
  -Target next -OutDir build\tmp\sysstatus_20261124\build_final `
  -OutExe build\tmp\sysstatus_20261124\build_final\phoenix_sidecar_sysstatus_fix.exe `
  -UseCcache -Jobs 16
```

* `build_parallel.ps1` is the sidecar-only driver: it never runs `compile.bat`, never writes
  `phoenix_main.exe` / `gtest_runner.exe`, and writes only under the requested `OutDir`.
* Result: exit 0, 72 TUs, wall 315.8 s (main.cpp TU dominates), link 4.6 s, peak WS 3.68 GB.
* Final artifact: `build\tmp\sysstatus_20261124\build_final\phoenix_sidecar_sysstatus_fix.exe`
  * size **48,209,518 bytes**
  * SHA-256 **`7F315EBF143A09A8851B01F2F5E623AF6C82E5873CF82C4B7B211B338AA000A3`**
* Build summaries: `build_final\next.parallel.summary.json` (and `build_base`, `build_fix`).
* The production `phoenix_main.exe` was not modified (hash still `10D60071…`; verified after build).

### 6.2 Slow expensive source (the required simulation)

* `fix_hook_slow15s`: `PHOENIX_SYSSTATUS_TEST_SLOW_MS=15000`, one concurrent chat.
  `stateMu_` is held for 15 s; status returned **15 ms** (`degraded=false`), then 3 ms, 3 ms; health
  2 ms.
* Same test on the unfixed build: status **timeout at 4 s**, twice. Same harness, same config, same
  port family — only the binary differs.
* Therefore the endpoint no longer depends on the expensive source being fast.

### 6.3 Load

* `final_load3`: 3 concurrent `/api/chat` requests on a 4-worker gateway; status **12 ms**, health
  **2 ms**, `degraded=false`; 3 ms and 3 ms on the next two probes.
* This is below the 500 ms acceptance criterion by >40x.

### 6.4 gtest (pure helper)

```
g++ -std=c++20 -O1 -I phoenix -I <nlohmann> -I <gtest> \
  tests/gtest/unit/frontend/test_system_status_metrics.cpp \
  libgtest.a libgtest_main.a -lpthread -o gtest_sysstatus.exe
gtest_sysstatus.exe
```

Result: **6/6 PASSED**:

```
SystemStatusMetrics.BudgetDisabledWhenNonPositive
SystemStatusMetrics.BudgetBoundaryIsInclusiveHealthy
SystemStatusMetrics.DegradeIsAdditiveAndKeepsShape
SystemStatusMetrics.HealthyClearsStaleReasonAndKeepsFalseFlag
SystemStatusMetrics.NonObjectBodiesAreCoercedToObjects
SystemStatusMetrics.StatusBudgetAnchorsAtConstruction
```

`compile_gtest.bat` globs `tests/gtest/**/*.cpp`, so the new test is picked up by the normal
regression build; only the focused binary above was compiled here (the full `gtest_runner.exe` is
276 MB and was not rebuilt).

---

## 7. Evidence index

Project-relative (also mirrored under the workspace `build\tmp\sysstatus_20261124`):

| path | content |
|---|---|
| `build\tmp\sysstatus_20261124\stacks\sample{1,2,3}.out.txt` | full gdb `thread apply all bt 12` transcripts |
| `build\tmp\sysstatus_20261124\iso_harness\run_iso.ps1` | isolation harness |
| `build\tmp\sysstatus_20261124\iso_harness\arms\*\result.json` | per-arm measurements |
| `...\arms\final_load3\status1.json` | final status body under load |
| `build\tmp\sysstatus_20261124\build_final\phoenix_sidecar_sysstatus_fix.exe` | fixed sidecar |
| `build\tmp\sysstatus_20261124\build_base\phoenix_base_hook.exe` | unfixed + hook (baseline) |
| `build\tmp\sysstatus_20261124\build_fix\phoenix_fix_hook.exe` | fixed + hook |
| `build\tmp\sysstatus_20261124\evidence\` | production probe bodies/latency, gtest output, hashes, wrapper log tail |
| `build\tmp\sysstatus_20261124\diff_065.patch`, `diff_116.patch` | code diffs |

---

## 8. Residual risk and follow-ups

### 8.1 `stateMu_` is still held across expensive work

The fix makes **status** independent of the lock; it does not shorten the lock holds. Chat mapping
and the 5-minute `RotationManager::runCycle()` snapshot import can still stall chat, mission threads,
and study for seconds-to-minutes. Recommended follow-ups (not done here, to keep this change minimal
and flag-safe):

1. `RotationManager::runCycle`: build/import the snapshot **outside** `stateMu_` (serialize a copy,
   then apply under the lock, or use a dedicated rotation mutex), and do SQLite writes outside the
   research lock.
2. `RuntimeState::fromSnapshot`/`toSnapshot`: split "snapshot the small mutable values under the
   lock" from "replay to the store outside it".
3. `processInput`: move `mapWordsToMemesOrdered`/propagation out of the outer `stateMu_`, or take it
   only for the mutation commit; `kvm_.getMemeWords` should return a const ref / span instead of a
   deep `OrderedSet` copy.
4. Add lock hold-time telemetry (e.g. log when `stateMu_` is held > 2 s) so the next incident is
   attributable without gdb.

### 8.2 HTTP worker count

4 workers is low for a process where a single slow handler can block one worker for seconds.
Raising `frontend_server.httpThreads` to 8–16 (it clamps to `[2, ...]`) reduces starvation but does
not fix the underlying lock hold. The fix is independent of this knob.

### 8.3 Wrapper watchdog risk (operational, not fixed here)

`build\tmp\gateway_loop.ps1` probes **`/api/mission/status`** every 60 s (10 s timeout); 5
consecutive failures cause it to recycle its own child. Its log shows a **4/5 streak at
21:05–21:10**, then recovery. If the lock is held across five consecutive probes, the wrapper will
restart the gateway **with the old image** on its own. That is a production restart we do not
control; activation should be scheduled before such a recycle, or the recycle can be used as the
swap window (section 9).

### 8.4 Sidecar provenance vs the live image (must be reviewed before activation)

The running image is 2026-11-23 21:40. The current working tree contains pre-existing
2026-11-24 uncommitted changes, and the sidecar is built from the **current tree**, so besides the
fix it also carries:

* `main.cpp`: explicit `#include "phoenix_ui_status.hpp"` (pre-existing; 1 line);
* `116_section_tail.inc`: `?compact=1` compact mission-status route (pre-existing; 25 lines);
* the status handler's current `window5` block and UI helper (already in HEAD but not in the
  running image; the live status body has no `window5`).

These additions are additive and do not change the endpoints used by the existing UI, but **the
sidecar is not a byte-minimal image+fix delta**. If a strict deployment is required, cherry-pick the
fix hunks (`065`, the include, the status handler hunk, the new header) onto the source snapshot that
produced `10D60071…` and rebuild. The sidecar's behavior was verified only against the current tree.

`frontend_server.cpp` (+626) and `autonomy_stack.cpp` (+52) are **not** in the `next` build source
list, so they do not affect this sidecar.

### 8.5 Cleanup status

* All harness processes started here were stopped (`result.json` `stopped=true`; ports 5151/5191
  free; no `phoenix_iso.exe` under `build\tmp\sysstatus_20261124`).
* Two unrelated `phoenix_iso.exe` processes from 2026-11-23 (warmup_gate / warmupfix sessions) were
  left untouched — they are not from this session.
* No git commit, no index changes; production `phoenix_main.exe` hash unchanged.

---

## 9. Production activation (exact; **do not run now**)

Goal: install `phoenix_sidecar_sysstatus_fix.exe` as `phoenix_main.exe` and let the existing
`gateway_loop.ps1` respawn it once. The wrapper owns the child; the supervisor owns the wrapper.

Preconditions:

* `phoenix_main.exe` SHA-256 is `10D60071EFEB0A4EB5B76E28F0B97D61ED094CE26B8DA1663F1C822BDDF64FAA`;
* sidecar SHA-256 is `7F315EBF…000A3`; copy it to a same-volume staging path first;
* no other activation is in progress; `runtime_store\long_run\recycle.request` does **not** exist.

Recommended (single child recycle, no supervisor restart):

```powershell
$repo = 'E:\079\v6.0Alixander\phoenix'
$new  = "$repo\build\tmp\sysstatus_20261124\build_final\phoenix_sidecar_sysstatus_fix.exe"
$bak  = "$repo\phoenix_main.prev_10D60071.exe"
Copy-Item "$repo\phoenix_main.exe" $bak -Force
Copy-Item $new "$repo\phoenix_main.exe.staged" -Force

# 1) ask the wrapper to recycle ITS OWN child (pid 8444) - never kill by image name
$req = @{ reason='sysstatus-fix-activation'; targetPid=8444; requestedBy='ops';
          detail='install 7F315EBF... after child exit' } | ConvertTo-Json -Compress
Set-Content "$repo\runtime_store\long_run\recycle.request" $req -Encoding ascii

# 2) wait until the old child is gone, then swap during the wrapper's exit backoff
while (Get-Process -Id 8444 -ErrorAction SilentlyContinue) { Start-Sleep -Milliseconds 250 }
Copy-Item "$repo\phoenix_main.exe.staged" "$repo\phoenix_main.exe" -Force   # retry if handle lingers
Remove-Item "$repo\phoenix_main.exe.staged"

# 3) the wrapper picks the next free port (normally 5096) and starts the new image
#    watch runtime_store\long_run\gateway_child.json / gateway_loop.log for the new pid+port
# 4) verify
Invoke-RestMethod "http://127.0.0.1:<newport>/api/health" -TimeoutSec 5
$s = Invoke-WebRequest "http://127.0.0.1:<newport>/api/system/status" -TimeoutSec 5 -UseBasicParsing
# expect: HTTP 200, elapsed < 500 ms, $s.Content contains "degraded":false,
#         controllers has 7 entries, window5 present (current tree)
```

Notes:

* The wrapper's `Stop-OwnChild` uses `$Proc.Kill()` (hard kill) and then waits up to 5 s; it sleeps
  5 s before the next child and 2 s after picking a port, so the swap window is ~7–12 s. `Copy-Item`
  of 48 MB is well under 1 s; retry if Windows still holds the old image handle.
* Do **not** kill by image name; the wrapper explicitly avoids that because isolated/cov instances
  also use `phoenix_main*.exe`.
* The supervisor (pid 38000) follows `runtime_store\long_run\port.txt`; it does not need a restart.
  It also checks the wrapper every so often — do not stop the wrapper without stopping the
  supervisor, or the supervisor may start a wrapper that runs the old image.
* This is one gateway restart. It drops in-flight missions/LLM calls but does not migrate or modify
  the 183 GB store. The wrapper clears the pid file for its own child.

### Rollback

Repeat the recycle procedure with `$bak` (or `phoenix_main.prev_10D60071.exe`) staged as the next
`phoenix_main.exe`. The sidecar adds no store migration, so rollback is binary-only.

### If a strict image+fix build is required

The live image is older than the tree (section 8.4). Rebuild from the exact source snapshot that
produced `10D60071…`, apply only the hunks in `diff_065.patch` + the status hunk in
`diff_116.patch` + `system_status_metrics.hpp` + the two includes, then use the same activation
procedure with the new hash.

---

## 10. Artifact hashes

| artifact | SHA-256 |
|---|---|
| production image (running) | `10D60071EFEB0A4EB5B76E28F0B97D61ED094CE26B8DA1663F1C822BDDF64FAA` |
| final sidecar | `7F315EBF143A09A8851B01F2F5E623AF6C82E5873CF82C4B7B211B338AA000A3` |
| unfixed + hook | `ADAB4101FC8D95422CBA65A592C14E22E45B1496D8D87A6F4A01FE0FCB436EC9` |
| fixed + hook | `86F415BCEEB9B2C99A846440EE03360D15A6DF7BC51F71143FE8464BCCF0A5CA` |

All timestamps in this document are +08:00 (Asia/Shanghai), 2026-11-24.
