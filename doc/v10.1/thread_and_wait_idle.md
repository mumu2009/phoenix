# Thread-pool saturation and `/api/mission/report` wait-idle — prepared fixes (2026-11-25)

Status: **fixes implemented in the working tree; sidecar built and measured in isolation;
NOT activated.**
Production gateway pid **44680** (`127.0.0.1:5096`) was never stopped, killed, or restarted by
this work. No `compile.bat`, no `compile_gtest.bat`, no git commit, no GPU work, no writes to the
production `runtime_store`.

Owner action required: **one gateway restart** at a maintenance window — exact procedure in §9.
Do not run it from this task.

Companion incident document: `doc/v10.1/system_status_hang.md` (the status-lock fix that removed
the *other* blocker). This document covers the two throughput defects left over after it:
**(1)** `/api/mission/report` waits for the last mission tick **on a drogon worker** and
**(2)** the gateway runs only **4** HTTP workers, so four blocked handlers starve every route.

---

## 0. TL;DR

* `/api/mission/report` → `reportMissionOutcome()` called
  `waitThenCancelLastTickIfBusy()` with the **full** last-tick budget
  (`effectiveLastTickIdleWaitMs(256)` = **692 s**, then 480 s drain + 20 s settle).
  The endpoint runs on a drogon IO thread, so a still-generating last tick held one of the
  four HTTP workers for **4.9–16.8 s** in the incident and up to minutes in the worst case.
* Fix: the synchronous wait is now bounded to **≈1 s** (`mission.reportWaitIdleSyncMs`,
  default **1000 ms**, clamped `[100, 5000]`). If the llama generate channel is still busy, one
  **detached** worker continues the original drain/cancel with the **original absolute deadline**
  (single-flight), and the handler returns immediately. A clear log line is written:
  `[mission-report] wait-idle budget exceeded syncBudgetMs=1000 elapsedMs=… action=async-drain-cancel`.
  The JSON response is **byte-shape identical** (`{"ok":true,"result":{…}}` / error cases unchanged).
* Fix: the gateway/frontend worker count is resolved from **`main.httpThreads`** (new), then
  `frontend_server.httpThreads` (legacy), then **4** (explicit default; the hardware-derived
  4–16 fallback is gone). Startup logs the effective count and every source.
* **Proposal: make 8 the shipped default.** Under the incident's shape (4 concurrent blocked
  handlers) 4 workers time out on `/api/health` and `/api/system/status` while 8 workers answer in
  single-digit milliseconds; with the report fix the only blocking handlers left are bounded
  (≤1 s), so 8 workers keep **4 spare** even in the observed worst case. Evidence in §7.3.
* Isolated proof (full matrix in §7; 3 reps, same binaries/config, only worker count and patch
  differ):

  | isolated measurement | 4 threads | 8 threads |
  |---|---|---|
  | `/api/health` while 4 report handlers block (base image) | **3/3 timed out at 3 s** | **5 ms** |
  | `/api/system/status` while 4 report handlers block (base image) | **3/3 timed out at 3 s** | **3 ms** |
  | report wall with 1 slow generate (base → fixed) | **12.15 s → 1.05 s** | **12.16 s → 1.03 s** |
  | report wall, 4 concurrent reports (base → fixed) | **12.4 s → 1.4 s** | **12.5 s → 1.3 s** |

* Focused gtests: **17/17 pass** (`test_inference_abort` 14, `test_http_threads_config` 3).
* Sidecars: base `28003526…`, fixed `998460CD…`; production image untouched
  (`AF7E93F7…`, verified before/after).

---

## 1. Scope and non-actions

Done here:

1. `autonomy_stack.cpp` / `inference_abort.hpp`: bounded report wait-idle + async drain/cancel.
2. `http_threads_config.hpp` (new) + gateway (`111_class_gatewayserver.inc`) + `frontend_server.cpp`:
   `main.httpThreads` resolution, explicit default 4, startup log.
3. `config/phoenix.example.json`: documented `main.httpThreads: 4` and
   `mission.reportWaitIdleSyncMs: 1000`.
4. Focused gtests for both (existing inference-abort suite extended; new thread-config suite).
5. Three sidecar builds (`tools/build_parallel.ps1 -Target next`, never `compile.bat`): the
   unfixed baseline, the first fixed build, and the final fixed build with atomic log lines; and
   two isolated matrices (chat-load for the wait, report-load for worker saturation), each
   2 binaries × {4,8} threads × 3 reps.
6. This document.

Not done here (deliberately):

* no restart/kill/signal of pid 44680, of its frontend child pid 17480, or of wrapper 44840;
* no edit of `config/phoenix.json` (production config) — activation applies the one-line change in §9;
* no `compile.bat` / `compile_gtest.bat` / `phoenix_main.exe` write;
* no git add/commit; no `runtime_store` write (the isolated runs use private copies);
* no change to the 183 GB store, llama-server, rotation, supervisor or wrapper scripts.

---

## 2. The two defects

### 2.1 Defect 1 — report wait-idle pins a drogon worker

Call path (all in the repository today):

```
POST /api/mission/report                      116_section_tail.inc:5272
  CognitionAutonomyManager::reportMissionOutcome   autonomy_stack.cpp:3313
    (mark complete/failed under mu_, then release mu_)
    inference::effectiveLastTickIdleWaitMs(256)     inference_abort.hpp:134
      = max(256*2000 + 180000, cap 15 min) = 692 000 ms = 692 s
    inference::waitThenCancelLastTickIfBusy(692s, 480s, 20s)   inference_abort.hpp:236
      waitForGenerateIdle(692s)  <-- BLOCKS THE DROGON IO THREAD HERE
```

The wait exists for a real reason: after a mission is judged complete/stopped, the
already-leased last tick may still own the `--parallel 1` llama slot; if the handler returned
immediately, the next interactive ask could inherit `llama-slot-busy` or a stale cancel epoch
(see the comments at `autonomy_stack.cpp:3363-3374` and `inference_abort.hpp:212-235`). The
error was **where** the wait ran: on the HTTP worker, with a budget measured in minutes.

Incident evidence (`doc/v10.1/system_status_hang.md`, live probes/wrapper log):

* `[mission-report] wait-idle sec=4.9 … 16.8` lines while the browser polled mission status;
* waiting reports occupy their drogon workers for the whole wait;
* with `frontend_server.httpThreads = 4`, four such handlers starve `/api/health` — the
  transition from "health 6 ms, status hangs" to "everything hangs" — and the wrapper's 60 s
  `/api/mission/status` probe starts failing (4/5 streak at 21:05–21:10), risking an
  uncontrolled respawn.

### 2.2 Defect 2 — `httpThreads = 4` saturates

`GatewayServer::listen()` used `frontend_server.httpThreads`, falling back to
`max(4, min(16, hardware_concurrency()))`, and `frontend_server.cpp` to
`max(2, min(8, hardware_concurrency()))`. Consequences:

* the effective count depended on the machine, so "4 vs 8" could not be reproduced from config;
* on the production profile (`frontend_server.httpThreads = 4`) a single slow handler blocks
  25 % of the pool; four block 100 %;
* there was no `main.*` key and no startup log line, so the effective count was invisible
  without gdb or a config search.

---

## 3. Fix A — bounded, non-blocking report wait-idle

### 3.1 Split of the wait

```
before:
  worker ── waitForGenerateIdle(692 s) ── [requestAbort + drain 480 s + settle 20 s] ── respond
           ^ blocked the whole time

after (fix):
  worker ── waitForGenerateIdle(≤1 s) ── respond (shape unchanged)
                                     └─ if still busy: ONE detached worker:
                                          waitForGenerateIdle(remaining of 692 s)
                                          [requestAbort + drain + settle]   <-- same deadline
```

* Fast path (channel already idle): **identical** behaviour to the old call, **no thread** is
  spawned (`waitForGenerateIdle` still does its 150 ms settle + re-check).
* Busy path: the handler waits at most `syncBudgetMs`; the detached continuation gets
  `max(200, 692 000 − elapsed)` ms, so the cancel still happens at the **same absolute
  deadline** as before — only the thread that waits changed.
* Single-flight: `reportWaitIdleAsyncActive()` (CAS) guarantees at most one drain worker even
  when several reports arrive together; a second report logs
  `action=async-already-running`.
* After the response, the existing `blockLowPriorityGenerates` flag (set under `mu_` when the
  last mission stops) still prevents a *new* mission tick from leasing the slot, so the
  detached drain only waits for work that is already in flight.

### 3.2 API (header-only, `inference_abort.hpp`)

```cpp
inline int  reportWaitIdleSyncBudgetMs(int configuredMs = 1000);       // clamp [100,5000]
inline bool startReportWaitIdleAsync(int idleWaitMs, int drainWaitMs, int settleMs);
inline LastTickReleaseInfo waitThenCancelLastTickBounded(
    int syncWaitMs, int idleWaitMs, int drainWaitMs, int settleMs);
```

`LastTickReleaseInfo` gained two additive fields (`budgetExceeded`, `asyncStarted`); the
original `waitThenCancelLastTickIfBusy()` is unchanged, so existing callers/tests are unaffected.

Config knob: **`mission.reportWaitIdleSyncMs`** (default **1000**, documented in
`config/phoenix.example.json`). It is deliberately *not* added to the production config: the code
default is the intended value, and an operator can lower it to 500 ms or raise it to 5000 ms
without a rebuild. The old per-tick budgets (`692 s` idle, `480 s` drain, `20 s` settle) are
unchanged, so none of the latency semantics of a busy llama changed.

### 3.3 Log lines

Always (fast and busy paths):

```
[mission-report] wait-idle sec=<s> budgetSec=692 idle=0|1 inFlight=<n> slots=<n> syncBudgetMs=1000 mode=bounded
```

When the budget is exceeded (the required clear line):

```
[mission-report] wait-idle budget exceeded syncBudgetMs=1000 elapsedMs=1003 inFlight=2 slots=2 remainingBudgetMs=690997 action=async-drain-cancel
[mission-report] async wait-idle start budgetSec=690.997 (HTTP worker released)
...
[mission-report] async wait-idle done sec=2.87 budgetSec=690.997 idle=1 cancelled=0 inFlight=0 slots=0
```

If the drain had to cancel at the original deadline, the async-done line carries
`cancelled=1`. Malformed spawns are reported as
`[mission-report] async wait-idle spawn failed; last-tick drain skipped` (and the handler still
returns the normal response). The prefix `[mission-report] wait-idle` is unchanged, so existing
log scrapers (e.g. `doc/v10.1/m2_passive_gate.md`) keep matching.

Each record is emitted as one `std::ostringstream` line through
`inference::logMissionReportLine()` (one mutex), so four concurrent reports can no longer
interleave mid-line — the first 4-report arm produced garbled lines like
`sec=[mission-report] wait-idle sec=1.0281.028` and that made the budget-exceeded evidence
unparseable. Line content and prefixes are identical to the single-report case; only the write is
atomic.

### 3.4 Response shape

Untouched. `reportMissionOutcome()` still returns exactly:

```
{"ok":true,"result":{children,completionTimeMs,completions,generations,genome,maxReplicas,mission,pressure,spawns}}
```

and the error cases (`{"ok":false,"error":"no such mission"}`) are unchanged. The isolated arms
saved the body and the key list is identical for base and fixed (§7.1). No new field was added
to the HTTP response — `budgetExceeded` lives only in the C++ struct and the log line.

### 3.5 Tests

`test/gtest/unit/inference/test_inference_abort.cpp` gained 4 tests (14 total, all pass):

| test | asserts |
|---|---|
| `ReportWaitIdleSyncBudgetIsClamped` | default 1000; low clamp 100; high clamp 5000; test override |
| `BoundedWaitFastPathStartsNoAsyncDrain` | idle channel → no thread, no budget-exceeded flag |
| `BoundedWaitReleasesWorkerThenDrainFinishes` | busy channel → returns near the 150 ms budget (not the 5 s holder), async drain finishes with `idle=1 cancelled=0` |
| `BoundedWaitAsyncStillCancelsAtOriginalDeadline` | busy past the deadline → async drain still calls `requestAbort()` exactly once and the channel drains |

`TearDown` waits for the single detached worker before resetting counters, so the suite is
order-independent.

---

## 4. Fix B — `main.httpThreads` (default 4)

### 4.1 Resolution order (new header `http_threads_config.hpp`)

```
1. env  AI_HTTP_THREADS        (gateway)   /  FRONTEND_HTTP_THREADS (UI frontend)   [unchanged names]
2. config  main.httpThreads      (NEW, v10.1)
3. config  frontend_server.httpThreads                                                [legacy, still honoured]
4. 4                              (explicit default — replaces max(4,min(16,hw)) / max(2,min(8,hw)))
```

The value is clamped to `[2, 64]`; both gateway (`GatewayServer::listen`) and UI frontend
(`setupFrontendServer`) call the same helper, so they can no longer disagree. The old
hardware-derived fallback was removed because it silently produced 8–16 gateway threads on the
56-core reference box for configs that never chose a number — that both masked saturation and
made the 4-vs-8 experiment unreproducible. Every shipped config already sets 4, so production
behaviour with an unedited config is unchanged.

### 4.2 Startup evidence

`listen()` now logs one line, so the effective count and every source are visible without gdb:

```
[gateway] http-threads=8 main.httpThreads=8 frontend_server.httpThreads=4 env.AI_HTTP_THREADS=unset
```

`-1` in a field means "key absent". The isolated arms captured this line in every run
(`arms/*/mission_report_lines.log`), and the 4-thread arms always printed `http-threads=4`.
Because other boot-time threads also write to stdout, a `[corpus-pretrain]` line can interleave
*on the same physical line* right after `http-threads=`; always grep for `http-threads=` and read
the trailing `N main.httpThreads=…` rather than expecting the whole string on a clean line. This
is cosmetic (the value is always present) and only affects the one startup log record.

### 4.3 Proposal — ship 8 as the new default

Evidence (full numbers §7):

1. **Saturation headroom.** With 4 concurrent blocked handlers (the incident's shape) a 4-worker
   gateway times out `/api/health` and `/api/system/status`; an 8-worker gateway answers both in
   single-digit ms. Four workers = zero headroom; eight = four spare.
2. **The remaining blocking is bounded.** After Fix A the only report-path hold is ≤1 s, and the
   status path no longer takes `stateMu_` at all (`system_status_hang.md` §5). So a worker count
   of 8 is no longer "amplifying a multi-second lock" (the concern in
   `doc/v10.1/delock_and_separation.md`); it is headroom over bounded handlers.
3. **Cost is small.** drogon IO threads are event-loop threads; eight instead of four is ~4 extra
   idle threads (a few MB of stack/arena in total, no per-request CPU). Nothing in the isolated
   runs showed a throughput loss at idle, and chat/report latency is unaffected.
4. **Predictability.** With an explicit 4 default the current image behaves as production; the
   proposal is a one-value config change (`main.httpThreads: 8`) at the same restart that installs
   the fixed binary, with no rebuild.

Recommendation: adopt `main.httpThreads: 8` as the shipped default at the next release (change
the `legacyHttpThreads()` fallback and `clampHttpThreads` default in `http_threads_config.hpp`
from 4 to 8 **together with** an explicit config value, and re-run the §7 matrix). For the
maintenance-window activation in §9 the proposal is applied as a config value, so it is trivially
reversible.

Suggested capacity rule of thumb (for future incidents):

```
required_workers >= max_concurrent_bounded_handlers + 2 reserve
                 = 4 + 2 = 6  -> round up to 8 for this box
```

The "+2 reserve" keeps `/api/health` and `/api/system/status` schedulable while the worst case is
in progress. 16 would also work but doubles idle threads for no measured gain at this load.

---

## 5. Files changed and diffs

| file | change |
|---|---|
| `inference_abort.hpp` | new `LastTickReleaseInfo` fields; `reportWaitIdleSyncBudgetMs`; single-flight async drain (`startReportWaitIdleAsync`); `waitThenCancelLastTickBounded`; mutex-protected `logMissionReportLine`; reset hooks |
| `autonomy_stack.cpp` | report handler uses the bounded wait, reads `mission.reportWaitIdleSyncMs`, logs the budget-exceeded line |
| `http_threads_config.hpp` (new) | `clampHttpThreads`, `legacyHttpThreads`, `resolveHttpThreads` |
| `main_hub_parts/111_class_gatewayserver.inc` | `listen()` uses `resolveHttpThreads("AI_HTTP_THREADS")` + startup log; hardware default removed |
| `frontend_server.cpp` | same helper with `FRONTEND_HTTP_THREADS` + startup log; hardware default removed |
| `main.cpp` | `#include "http_threads_config.hpp"` |
| `config/phoenix.example.json` | `main.httpThreads: 4` and `mission.reportWaitIdleSyncMs: 1000` (documented defaults) |
| `test/gtest/unit/inference/test_inference_abort.cpp` | +4 bounded-wait tests |
| `tests/gtest/unit/frontend/test_http_threads_config.cpp` (new) | clamp + env-override tests |
| `doc/v10.1/thread_and_wait_idle.md` (new) | this document |

Diffs: `build/tmp/threadfix_20261125/diff_tracked.patch` (all files untouched by other sessions)
and `diff_frontend_http_threads.patch` (this task's only hunk in the concurrently-edited
`frontend_server.cpp`). New files are snapshotted as `http_threads_config.hpp.snapshot` and
`test_http_threads_config.cpp.snapshot` in the same directory.

Note: `tests/` is a gitignored tree (`.gitignore:133`), exactly like the existing
`tests/gtest/unit/frontend/test_system_status_metrics.cpp`; the new thread-config test therefore
appears as an *ignored* file, not as `??` in `git status`. `compile_gtest.bat` globs that tree, so
a normal regression build will pick it up.

### 5.1 `inference_abort.hpp` (key hunks)

```diff
 struct LastTickReleaseInfo {
   bool idle = false;
   bool cancelled = false;
+  bool budgetExceeded = false;
+  bool asyncStarted = false;
   int waitMs = 0;
   int drainMs = 0;
   ...
 };

+inline std::atomic<int> &testReportWaitIdleSyncBudgetMsOverride() { ... }
+
+inline int reportWaitIdleSyncBudgetMs(int configuredMs = 1000) {
+  const int over =
+      testReportWaitIdleSyncBudgetMsOverride().load(std::memory_order_acquire);
+  int ms = over > 0 ? over : configuredMs;
+  if (ms < 100) ms = 100;
+  if (ms > 5000) ms = 5000;
+  return ms;
+}
+
+inline void logMissionReportLine(const std::string &line);   // one mutex -> whole lines
+
+inline bool startReportWaitIdleAsync(int idleWaitMs, int drainWaitMs,
+                                     int settleMs) {
+  bool expected = false;
+  if (!reportWaitIdleAsyncActive().compare_exchange_strong(
+          expected, true, std::memory_order_acq_rel,
+          std::memory_order_acquire))
+    return false;                                    // single-flight
+  std::thread([idleWaitMs, drainWaitMs, settleMs]() {
+    detail::runReportWaitIdleAsync(idleWaitMs, drainWaitMs, settleMs);
+  }).detach();
+  return true;
+}
+
+inline LastTickReleaseInfo waitThenCancelLastTickBounded(
+    int syncWaitMs, int idleWaitMs, int drainWaitMs, int settleMs) {
+  LastTickReleaseInfo info;
+  info.idle = waitForGenerateIdle(std::max(0, syncWaitMs));
+  ...
+  if (info.idle) return info;                          // fast path: unchanged
+  info.budgetExceeded = true;
+  const int remaining = std::max(200, idleWaitMs - info.waitMs);
+  info.asyncStarted = startReportWaitIdleAsync(remaining, drainWaitMs, settleMs);
+  return info;
+}
```

`detail::runReportWaitIdleAsync` calls the **unchanged**
`waitThenCancelLastTickIfBusy(idleWaitMs, drainWaitMs, settleMs)` and logs the async-done line.

### 5.2 `autonomy_stack.cpp`

```diff
-    const auto rel = phoenix::inference::waitThenCancelLastTickIfBusy(
-        waitBudget, drainBudget, settleBudget);
+    int syncBudgetCfg = 1000;
+    try {
+        syncBudgetCfg = phoenix::cfgOr<int>("mission.reportWaitIdleSyncMs", 1000);
+    } catch (...) {
+    }
+    const int syncBudget = std::min(
+        waitBudget, phoenix::inference::reportWaitIdleSyncBudgetMs(syncBudgetCfg));
+    const auto rel = phoenix::inference::waitThenCancelLastTickBounded(
+        syncBudget, waitBudget, drainBudget, settleBudget);
+    {   // one ostringstream + one mutex-protected write per record
+        std::ostringstream line;
+        line << "[mission-report] wait-idle sec=" << ...
+             << " syncBudgetMs=" << syncBudget << " mode=bounded";
+        phoenix::inference::logMissionReportLine(line.str());
+    }
+    if (rel.budgetExceeded) {
+        std::ostringstream line;
+        line << "[mission-report] wait-idle budget exceeded"
+             << " syncBudgetMs=" << syncBudget
+             << " elapsedMs=" << rel.waitMs
+             << " inFlight=" << rel.waitInFlight
+             << " slots=" << rel.waitSlots
+             << " remainingBudgetMs=" << std::max(0, waitBudget - rel.waitMs)
+             << " action="
+             << (rel.asyncStarted ? "async-drain-cancel"
+                                  : "async-already-running");
+        phoenix::inference::logMissionReportLine(line.str());
+    }
```

### 5.3 `http_threads_config.hpp` (new, full)

```cpp
#pragma once
#include "phoenix_config.hpp"

namespace phoenix {
namespace http {

inline int clampHttpThreads(int raw) {
  if (raw < 2) return 2;
  if (raw > 64) return 64;
  return raw;
}

inline int legacyHttpThreads() {
  try { return phoenix::cfgOr<int>("frontend_server.httpThreads", 4); }
  catch (...) { return 4; }
}

inline int resolveHttpThreads(const char *envName) {
  return clampHttpThreads(
      phoenix::resolveConfig<int>("main.httpThreads", legacyHttpThreads(), envName));
}

}  // namespace http
}  // namespace phoenix
```

(Full comment block in the file explains the precedence and why the hardware default was
removed.)

### 5.4 `main_hub_parts/111_class_gatewayserver.inc`

```diff
   void listen() override {
-    unsigned hw = std::thread::hardware_concurrency();
-    unsigned defaultThreads = hw > 0 ? std::max(4u, std::min(16u, hw)) : 4u;
-    int threadNum = phoenix::resolveConfig<int>(
-        "frontend_server.httpThreads", static_cast<int>(defaultThreads),
-        "AI_HTTP_THREADS");
-    if (threadNum < 2)
-      threadNum = 2;
+    const int threadNum = phoenix::http::resolveHttpThreads("AI_HTTP_THREADS");
     drogon::app().setThreadNum(threadNum);
+    std::cout << "[gateway] http-threads=" << threadNum
+              << " main.httpThreads="
+              << phoenix::cfgOr<int>("main.httpThreads", -1)
+              << " frontend_server.httpThreads="
+              << phoenix::cfgOr<int>("frontend_server.httpThreads", -1)
+              << " env.AI_HTTP_THREADS="
+              << (std::getenv("AI_HTTP_THREADS") ? std::getenv("AI_HTTP_THREADS")
+                                                 : "unset")
+              << std::endl;
```

### 5.5 `frontend_server.cpp`

```diff
 #include "phoenix_config.hpp"
+#include "http_threads_config.hpp"
 #include "scoped_trainable_memory.hpp"
@@
-    unsigned hw = std::thread::hardware_concurrency();
-    int defaultThreads = hw > 0 ? static_cast<int>(std::max(2u, std::min(8u, hw))) : 4;
-    int frontendThreads = std::max(2, resolveConfig<int>("frontend_server.httpThreads", defaultThreads, "FRONTEND_HTTP_THREADS"));
-    if (frontendThreads < 2)
-        frontendThreads = 2;
-    drogon::app().setThreadNum(frontendThreads);
+    const int frontendThreads =
+        phoenix::http::resolveHttpThreads("FRONTEND_HTTP_THREADS");
+    drogon::app().setThreadNum(frontendThreads);
+    std::cout << "[frontend] http-threads=" << frontendThreads
+              << " main.httpThreads="
+              << phoenix::cfgOr<int>("main.httpThreads", -1)
+              << " frontend_server.httpThreads="
+              << phoenix::cfgOr<int>("frontend_server.httpThreads", -1)
+              << std::endl;
```

> Note: `frontend_server.cpp` already carried unrelated uncommitted changes before this task
> (`git status` showed it modified). The hunk above is the only part of this task's diff in that
> file; the 643-line `git diff` for it includes that pre-existing work.

---

## 6. Isolation harness

Location: `build/tmp/threadfix_20261125/iso_harness/`

| file | purpose |
|---|---|
| `run_iso.ps1` | one arm: private config/store, fake llama, load, probes, report, teardown |
| `fake_llama.ps1` | in-process `TcpListener` fake llama-server (answers `/completion` after `-HoldMs`) |
| `run_matrix.ps1` | 2 binaries × {4,8} threads × {3,4} slow chats × 3 reps |
| `aggregate.ps1` | median/min/max table → `aggregate.json`, `summary.md` |

Safety properties (same discipline as `system_status_hang.md` §4.1):

* copies the candidate exe to its own `iso\phoenix_iso.exe`, runs with cwd = `<arm>\iso`;
* fresh isolated `runtime_store`, `lmdb`, `snapshots`, `config`;
* private ports: gateway `5151–5174`, fake llama `5251–5274`; production `5096`/`5081` never touched;
* `frontendEnabled=false`, `frontendSubprocess=false`, `disableWatchdog=true`,
  `robots.autoload=false`, autonomy loop off, AGI/summon off, corpus not loaded;
* the only production directory referenced is `GGUF_models` (read-only path validation; no model is
  loaded — the LLM is the fake server);
* stops only the pid recorded from its own ISO path (never `taskkill` by image name).

Why a fake llama rather than a test hook in the binary: the defect is **worker occupancy**. A
fake `/completion` that accepts the request and sleeps `-HoldMs` keeps the real
`chatWithLlamaCpp` path blocked exactly like a slow model (it holds
`llamaSlotsHeld` + `inFlightGenerates` and one drogon worker), with **no test code in the shipped
binary**. The harness gates probes on the fake server's active-connection count, so the report is
always issued while N chats are genuinely inside the llama call (not still in graph/emotion
pre-processing) — the first matrix run exposed that race and was discarded.

Per-arm config highlights (all copies of `config/phoenix.json`):

```
main.httpThreads                 = <arm>      (new key, read by fixed binary)
frontend_server.httpThreads      = <arm>      (legacy key, read by base + frontend)
main.inference.llamaUseSplitBackend = false   (text /completion path -> fake server)
llama.instanceIsolation          = shared
llama_server.parallel            = 4         (isolation-only: lets 4 chats hold llama at once)
mission.enabled                  = true       (a dormant goal; no autonomy loop)
autonomyLoop.enabled             = false
```

### 6.1 Two experiments, because two different things are being measured

* **Experiment A — the wait itself.** One slow generate is left in flight, then **one**
  `/api/mission/report`. The wall time of that request is the report wait. `/api/chat` handlers
  spawn a `std::thread` (`116_section_tail.inc`), so a slow chat does **not** occupy a drogon
  worker — it only keeps `inFlightGenerates`/`llamaSlotsHeld` non-zero, which is exactly the
  condition the report waits on. Thread count is therefore *not* expected to change this number;
  base vs fixed is.
* **Experiment B — worker saturation.** One slow generate is left in flight, then **four
  concurrent reports** (the incident's "four blocked handlers"). Each report waits on the same
  generate, so each occupies a drogon IO loop for the same interval. With 4 workers the pool is
  exhausted (`/api/health` and `/api/system/status` time out); with 8 workers four loops stay
  free. This is the arm that measures the `httpThreads` fix; base vs fixed changes how long each
  report holds its loop (≈11 s vs ≈1 s).

Two measurement details worth keeping for future incident work:

1. **Sequence gate.** A chat does graph/emotion work before it calls llama (≈0.7–1.9 s in these
   arms). The runner polls the fake server's active-connection count and only probes/reports once
   the expected number of chats is inside `/completion`. Without the gate, the report can sample
   an idle channel and report a false fast result (this happened in the first matrix attempt and
   that data was discarded).
2. **Explicit `missionId` in the report body.** `reportMissionOutcome` marks the mission
   Failed/Completed and calls `retargetDefaultMissionLocked()`; when it was the only mission, the
   default id is cleared, so a second report **without** `missionId` returns
   `{"ok":false,"error":"no such mission"}` immediately instead of waiting. The four-report load
   therefore sends `{"goalAchieved":false,"missionId":"iso-waitidle-<arm>"}`. gdb attach during
   that load showed **4 concurrent `HttpBinder` frames inside
   `waitForGenerateIdle`**, which is the intended "4 blocked workers" shape. With the default-id
   form only one handler ever waited (the other requests were queued behind it on the same loop,
   then returned instantly) — a subtle way to under-load a pool while every client still measures
   a long wall time.

---

## 7. Results

### 7.1 Correctness / shape (smoke and final arms)

| check | base sidecar | fixed sidecar |
|---|---|---|
| report wall, smoke arm (2 chats, 4 s hold) | **3844 ms** | **1021 ms** (final binary: §7.2) |
| report body keys | `ok,result｜children,completionTimeMs,completions,generations,genome,maxReplicas,mission,pressure,spawns` | **identical** |
| status body keys | `codename,controllers,degraded,groups,load,memory,ok,processCpuPercent,redis,rotation,uptime,version,window5` | **identical** |
| `degraded` | `false` | `false` |
| `[gateway] http-threads=` | not present (old binary) | `4 main.httpThreads=4 frontend_server.httpThreads=4 env.AI_HTTP_THREADS=unset` (other boot logs may interleave on the same physical line; grep `http-threads=` and read the trailing count) |
| report log | `wait-idle sec=3.835 budgetSec=692 idle=1` | `wait-idle sec=1.003 … syncBudgetMs=1000 mode=bounded` + `budget exceeded … action=async-drain-cancel` + `async wait-idle done … idle=1 cancelled=0` |

### 7.2 Experiment A — the report wait itself (one slow generate, one report)

3 reps per arm, 12 s generate hold. `ms` = median [min..max] over the reps. Thread count is not
expected to matter here; the binary is.

| binary | threads | in-flight generate | report wall ms |
|---|---|---|---|
| base | 4 | 1 chat (hold 12 s) | **12,152** [12,148..12,152] |
| base | 8 | 1 chat (hold 12 s) | **12,160** [12,120..12,211] |
| fix | 4 | 1 chat (hold 12 s) | **1,051** [1,034..1,142] |
| fix | 8 | 1 chat (hold 12 s) | **1,030** [1,025..1,031] |

(Extra arms in the same matrix — 3 or 4 slow chats — gave the same split: base medians
12,150–12,152 ms, fixed medians 1,020–1,054 ms; see `aggregate.json` rows `*_l3`/`*_l4`.)

Reading: the report handler holds the worker for the **whole remaining generate** in the base
image (≈12 s here, 4.9–16.8 s in the incident, up to 692 s in the worst case) and for **≈1.0 s**
after the fix. The async-done lines show `cancelled=0` (the generate finished inside the original
budget), i.e. no spurious abort of the in-flight work.

### 7.3 Experiment B — 4 concurrent reports = the 4-worker load

3 reps per arm, 12 s generate hold, **4 concurrent `POST /api/mission/report`** (explicit
missionId), one slow generate in flight. This is the incident's "four blocked handlers" shape.
`H/S during reports` = `/api/health` and `/api/system/status` probed 250 ms after the reports
were fired, i.e. while they are blocked; 3 s client timeout.

| binary | threads | report wall ms | H during reports | S during reports |
|---|---|---|---|---|
| base | 4 | 12,382 [12,274..12,699] | **3,038 ms — 3/3 timeouts** | **3,017 ms — 3/3 timeouts** |
| base | 8 | 12,480 [12,411..12,881] | 5 ms | 3 ms |
| fix | 4 | 1,412 [1,399..1,931] | **783 ms** [750..1,634] | 339 ms [3..361] |
| fix | 8 | 1,332 [1,222..1,571] | 2 ms | 3 ms |

(`H/S before the reports` — 1 chat + one probe — is 2–9 ms in every arm, i.e. one blocked handler
alone does not starve the pool. And after the reports finish, H/S are back to 2–3 ms.)

Reading:

* **`httpThreads=4` saturates exactly as in the incident.** Four blocked report handlers occupy
  all four drogon loops; `/api/health` and `/api/system/status` are not scheduled and hit the 3 s
  client timeout — every rep. The wrapper's `/api/mission/status` probe would behave the same way.
* **`httpThreads=8` fixes the saturation.** Same four blocked handlers, four loops still free:
  health and status answer in **3 ms**. This is the direct evidence for the §4.3 proposal.
* **The report fix removes the block itself.** With the fixed binary on 4 threads the four
  handlers return in ≈1.4 s (the sync budget plus the post-wait state export), so a probe
  issued during the burst waits **783 ms** for health and **339 ms** for status instead of timing
  out. On 8 threads it is 2–3 ms.
* **More threads alone do not fix the report hold:** base on 8 threads still holds each report
  ~12.5 s (four workers blocked, four spare). The two changes are complementary, which is why
  they ship together and are measured separately.

Why the fixed 4-thread report wall is 1.4–1.9 s rather than exactly 1.0 s: each report still runs
the existing post-wait `exportState()`/persist path on the worker (the mission is now stopped), and
four of them serialise on the manager mutex. For the real single-report case (Experiment A) it is
1.03–1.05 s. The **wait** is bounded at 1 s by `reportWaitIdleSyncBudgetMs`; the extra is the
pre-existing completion write, not the drain.

### 7.4 Worker-capacity interpretation

| threads | blocked handlers (4-report burst) | free workers | health/status |
|---|---|---|---|
| 4 | 4 | 0 | **timeout** |
| 8 | 4 | 4 | 3 ms |
| 4 | 4, but bounded to ≈1 s (fix) | 0 for ≤1 s, then 4 | ≤0.8 s wait, then ms |
| 8 | 4, bounded (fix) | 4 throughout | 2–3 ms |

This is the evidence behind the §4.3 proposal: 8 keeps ≥4 workers free in the observed worst
case; 4 keeps none. The reserve rule (`max_concurrent + 2`) gives 6 → round to 8.

---

## 8. Verification

### 8.1 Focused gtests (both binaries, no full `gtest_runner.exe` rebuild)

```
g++ -std=c++20 -O1 -I. \
    -Ibuild/conan_home/p/nlohm1bed1ddc0a2fa/p/include \
    -Ibuild/conan_home/p/b/gtest85ec487a18d6b/p/include \
    test/gtest/unit/inference/test_inference_abort.cpp \
    build/conan_home/p/b/gtest85ec487a18d6b/p/lib/libgtest.a \
    build/conan_home/p/b/gtest85ec487a18d6b/p/lib/libgtest_main.a -lpthread \
    -o build/tmp/threadfix_20261125/gtest/test_inference_abort.exe
```

Result: **14/14 PASSED** (10 pre-existing + 4 new), including
`BoundedWaitReleasesWorkerThenDrainFinishes` and
`BoundedWaitAsyncStillCancelsAtOriginalDeadline`.

`test_http_threads_config.cpp`: **3/3 PASSED** (clamp boundaries, env override + clamp, legacy
config key still honoured). The new file sits under `tests/gtest/unit/frontend/`; `compile_gtest.bat`
globs that tree, but the 276 MB `gtest_runner.exe` was **not** rebuilt here.

### 8.2 Sidecar builds (unique outputs; `compile.bat` not used)

```
pwsh -NoProfile -ExecutionPolicy Bypass -File tools\build_parallel.ps1 `
  -Target next -OutDir build\tmp\threadfix_20261125\build `
  -OutExe build\tmp\threadfix_20261125\build\phoenix_base_threads.exe -Jobs 16
# -> wall 344.5 s, 72 TUs, exit 0

# (apply this task's patch)

pwsh -NoProfile -ExecutionPolicy Bypass -File tools\build_parallel.ps1 `
  -Target next -OutDir build\tmp\threadfix_20261125\build `
  -OutExe build\tmp\threadfix_20261125\build\phoenix_fix_threads.exe -Jobs 16
# -> wall 302.3 s, 4 TUs rebuilt (main.cpp dominates), exit 0
# (an earlier fixed build, wall 275.1 s / 8 TUs, produced the first-pass numbers;
#  the final binary additionally makes each mission-report log line atomic and
#  was re-measured with the full matrix in §7 — build_fix2.log)
```

`build_parallel.ps1` never runs `compile.bat`, never writes `phoenix_main.exe` /
`gtest_runner.exe`, and writes only under the requested `OutDir`.

### 8.3 Production image untouched

| artifact | size | SHA-256 |
|---|---|---|
| `phoenix_main.exe` before/after (same) | 49,624,374 | `AF7E93F700F7CA07C6327927109F01D97400409D1EB418B0C1988D2F5BCD2FFF` |
| `phoenix_base_threads.exe` | 48,222,531 | `28003526BFB61B8A98DDF530883CBCD9CB090EA14B76458DA9D60CB9559149DF` |
| `phoenix_fix_threads.exe` | 48,245,076 | `998460CD14DCC245C2DFCB8FD072290E5AC765A3C91FC716B1A6C9FD223A22B3` |

The running image hash matches the on-disk hash (verified read-only before the work and again
after; no process was touched).

### 8.4 Shared-workspace provenance (read before building/deploying)

This work ran in a tree that other sessions were editing concurrently:

* the base sidecar was built 21:29–21:35, the fixed sidecar last rebuilt 22:25–22:30 (final
  `998460CD…`);
* afterwards, other sessions changed `main_hub_parts/112_section_before_contexthint.inc`
  (22:45), `frontend_server.cpp` (22:45) and `module_overrides/llama_split_backend_client.cpp`
  (22:46), and committed an unrelated doc (`087dbed doc/v10.1/memory_and_scheduler.md`);
* those later edits are **not** in the measured binaries and are unrelated to this task's patch.
  The isolation config disables the frontend (`frontendEnabled=false`) and the unit-row path
  (`splitWhenUnits=false`), so neither the frontend server nor the 112/module changes can affect
  the numbers in §7;
* the files this task actually changed and that were not touched by others
  (`autonomy_stack.cpp`, `inference_abort.hpp`, `main.cpp`, `111_class_gatewayserver.inc`,
  `config/phoenix.example.json`, the inference-abort test) are the authoritative diff in
  `diff_tracked.patch`. `frontend_server.cpp` also carries unrelated concurrent changes; §5.5 is
  the only hunk from this task in that file.

If a byte-minimal deployment build is required, apply the §5 hunks (plus `http_threads_config.hpp`
and `tests/gtest/unit/frontend/test_http_threads_config.cpp`) to the chosen source snapshot and
rebuild with `tools/build_parallel.ps1`; do not assume the current tree still equals the measured
one.

---

## 9. Production activation (exact; **do not run now** — one restart)

Goal: install `phoenix_fix_threads.exe` as `phoenix_main.exe`, apply `main.httpThreads: 8`, and let
`gateway_loop.ps1` recycle **its own child once**. The wrapper owns the child; the supervisor
(pid 13336) owns the wrapper.

Live topology at preparation time (read-only):

| item | value |
|---|---|
| wrapper | pid **44840** `build\tmp\gateway_loop.ps1` (parent: supervisor pid **13336**) |
| gateway child | pid **44680**, `127.0.0.1:5096`, image hash `AF7E93F7…` |
| frontend child | pid **17480**, `--frontend-only=1`, `0.0.0.0:5081` (dies with the gateway) |
| wrapper state | `runtime_store\long_run\gateway_child.json` pid 44680 / port 5096 / wrapperPid 44840 |

Preconditions:

* `phoenix_main.exe` SHA-256 is `AF7E93F7…` (compare before touching anything);
* `build\tmp\threadfix_20261125\build\phoenix_fix_threads.exe` SHA-256 is `998460CD…`;
* no `runtime_store\long_run\recycle.request` exists;
* no other activation is in progress; the wrapper log shows the current child healthy.

Steps (one gateway restart):

```powershell
$repo = 'E:\079\v6.0Alixander\phoenix'
$new  = "$repo\build\tmp\threadfix_20261125\build\phoenix_fix_threads.exe"
$bak  = "$repo\phoenix_main.prev_AF7E93F7.exe"

# 0) verify + stage on the same volume
(Get-FileHash "$repo\phoenix_main.exe").Hash            # must be AF7E93F7...
(Get-FileHash $new).Hash                                # must be 998460CD...
Copy-Item "$repo\phoenix_main.exe" $bak -Force
Copy-Item $new "$repo\phoenix_main.exe.staged" -Force

# 1) config: add main.httpThreads = 8 (JSON edit; keep everything else)
#    config\phoenix.json -> "main": { "httpThreads": 8, ... }
#    (this file is hot-reloaded for other groups but NOT for the worker count;
#     the value is read once in listen(), so it must be present before the respawn)

# 2) ask the wrapper to recycle ITS OWN child (pid 44680) - never kill by image name
$req = @{ reason='v10.1-thread-waitidle-activation'; targetPid=44680; requestedBy='ops';
          detail='install 998460CD... + main.httpThreads=8 after child exit' } | ConvertTo-Json -Compress
Set-Content "$repo\runtime_store\long_run\recycle.request" $req -Encoding ascii

# 3) wait for the old child to exit, then swap during the wrapper's 5 s backoff
$w = [Diagnostics.Stopwatch]::StartNew()
while ((Get-Process -Id 44680 -ErrorAction SilentlyContinue) -and $w.Elapsed.TotalSeconds -lt 60) {
    Start-Sleep -Milliseconds 250
}
Copy-Item "$repo\phoenix_main.exe.staged" "$repo\phoenix_main.exe" -Force   # retry if a handle lingers
Remove-Item "$repo\phoenix_main.exe.staged" -Force

# 4) the wrapper picks the next free port (normally 5096) after ~2 s and starts the new image.
#    Watch: runtime_store\long_run\gateway_loop.log, gateway_child.json, port.txt
# 5) verify (replace <port> with the value in port.txt)
Invoke-RestMethod "http://127.0.0.1:<port>/api/health" -TimeoutSec 5
$s = Invoke-WebRequest "http://127.0.0.1:<port>/api/system/status" -TimeoutSec 5 -UseBasicParsing
$s.Content | Select-String '"degraded":false'
# gateway.log must contain (grep http-threads=; a boot-time line may interleave):
#   [gateway] http-threads=8 main.httpThreads=8 frontend_server.httpThreads=4 env.AI_HTTP_THREADS=unset
# and the first POST /api/mission/report under a live mission must contain:
#   [mission-report] wait-idle sec=... syncBudgetMs=1000 mode=bounded
```

Notes / why this is one restart:

* `Stop-OwnChild` uses `$Proc.Kill()` then waits up to 5 s; the wrapper sleeps `$exitBackoffSec`
  (5 s) before the next child and 2 s after picking a port, so the swap window is ~7–12 s.
  `Copy-Item` of 48 MB is well under 1 s; retry if Windows still holds the old image handle.
* Do **not** kill by image name — isolated/cov instances also run `phoenix_main*.exe`; the wrapper
  explicitly avoids that. Use the `recycle.request` protocol (or the supervisor's own request)
  so only the wrapper's child is recycled.
* Do **not** stop the wrapper without stopping the supervisor (pid 13336): the supervisor may
  start a wrapper that runs the old image.
* The restart drops in-flight missions/LLM calls but does not migrate or modify the 183 GB store.
  `blockLowPriorityGenerates`/detached drains die with the process; nothing is persisted about them.
* The config edit is two lines. If the operator wants to keep the shipped 4 default, skip step 1
  and `main.httpThreads` is simply absent → effective 4 (`frontend_server.httpThreads: 4` still
  present). The binary swap alone gives Fix A.

Expected effect after activation:

* report handler holds a worker for ≤1 s instead of 4.9–16.8 s (log evidence):
  `[mission-report] wait-idle sec≈1.0 … mode=bounded` + `budget exceeded … action=async-drain-cancel`;
* `/api/health` and `/api/system/status` stay schedulable while up to 4 handlers are busy
  (8 workers, 4 spare);
* the wrapper's 60 s probe streak risk from §2.1 is removed for this class of stall.

---

## 10. Rollback

Binary-only; the change adds no store migration and no schema/field change.

1. Stage `$bak` (`phoenix_main.prev_AF7E93F7.exe`) as `phoenix_main.exe` exactly as in §9
   (new `recycle.request` with the **current** child pid from `gateway_child.json`).
2. Optionally remove `main.httpThreads` from `config\phoenix.json` (or set `4`) before the respawn;
   the old binary ignores the key anyway, and the new binary falls back to
   `frontend_server.httpThreads`.
3. Verify health/status and that `gateway.log` no longer prints the new `http-threads=` line
   (old image) or prints `http-threads=4` (if you roll back only the config but keep the new
   binary).
4. `mission.reportWaitIdleSyncMs` needs no rollback: with the old binary it is unread; with the
   new binary the default is the intended value.

The detached drain from Fix A is process-local; killing/recycling the gateway ends it. No cleanup
of `runtime_store\long_run` is required beyond the wrapper's own state files.

---

## 11. Residual risks and follow-ups

1. **Async drain after the response.** The report now returns while the last tick may still be
   finishing. Consequences: (a) an immediate follow-up ask can see the slot briefly busy and wait
   up to its existing 180 s chat budget; (b) the report's state persistence now happens up to
   692 s before the drain ends, but `exportState()` takes `mu_` and the mission has already been
   marked complete/failed under `mu_`, so the persisted mission state is final. The abort-epoch
   semantics are unchanged: the cancel still fires at the original absolute deadline, and the
   follow-up chat still snapshots a fresh epoch (`beginInteractiveEpoch`).
2. **Unrelated in-flight chat during a report.** Because the channel counters are global, the
   async drain will, at the 692 s deadline, cancel whatever generate is in flight — exactly what
   the synchronous code did at the same deadline. The bounded wait does not make this *worse*
   (it does not cancel earlier); it only stops the worker from blocking.
3. **Detached thread at shutdown.** On `quit()`, pending detached drains are destroyed with the
   process (they only wait on atomics and llama counters). No heap is owned by the task.
4. **`httpThreads=8` amplifies contention, not lock holds.** The status path no longer takes
   `stateMu_`; report holds are now ≤1 s; the remaining shared resource is llama slot
   arbitration, which is µs-scale bookkeeping. If a future multi-second lock reappears, 8 threads
   will make it *visible* on more routes (four spare workers) rather than serialize it — which is
   the desired observability behaviour.
5. **Not fixed here (out of scope):** `processInput` / `RotationManager::runCycle` still hold
   `stateMu_` across expensive work (`system_status_hang.md` §8.1). The status fix removed the
   status dependency; chat/mission latency can still stall on that lock. This task only removed
   the two throughput multipliers found by the incident.
6. **8-core/RDK deployments** should keep a lower count (e.g. 4) via `main.httpThreads`; the
   proposal targets the 56-core host where the incident occurred. The clamp `[2, 64]` allows a
   per-deployment value.

---

## 12. Evidence index

Project-relative (all unique to this task; no production paths were written):

| path | content |
|---|---|
| `build/tmp/threadfix_20261125/diff_tracked.patch` | unified diff of the tracked source changes |
| `build/tmp/threadfix_20261125/diff_frontend_http_threads.patch` | this task's only hunk in the concurrently-edited `frontend_server.cpp` |
| `build/tmp/threadfix_20261125/http_threads_config.hpp.snapshot`, `test_http_threads_config.cpp.snapshot` | new-file snapshots |
| `build/tmp/threadfix_20261125/build_base.log`, `build_fix.log`, `build_fix2.log` | sidecar build transcripts (fix2 = final binary with atomic log lines) |
| `build/tmp/threadfix_20261125/build/phoenix_base_threads.exe` | unfixed sidecar |
| `build/tmp/threadfix_20261125/build/phoenix_fix_threads.exe` | fixed sidecar |
| `build/tmp/threadfix_20261125/gtest/test_inference_abort.exe` | focused gtest (14/14) |
| `build/tmp/threadfix_20261125/gtest/test_http_threads_config.exe` | focused gtest (3/3) |
| `build/tmp/threadfix_20261125/iso_harness/run_iso.ps1` | per-arm isolated runner |
| `build/tmp/threadfix_20261125/iso_harness/arms/*/result.json` | per-run measurements |
| `build/tmp/threadfix_20261125/iso_harness/arms/*/gateway.out.log` | gateway log for each arm |
| `build/tmp/threadfix_20261125/iso_harness/arms/*/mission_report_lines.log` | extracted `[mission-report]` + `http-threads` lines |
| `build/tmp/threadfix_20261125/iso_harness/aggregate.json` | median/min/max summary |
| `build/tmp/threadfix_20261125/iso_harness/summary.md` | rendered matrix table |
| `build/tmp/threadfix_20261125/iso_harness/matrix.log`, `matrix_reports.log` | full matrix transcripts (chat-load, report-load) |

Cleanup: every harness process was stopped by the runner itself (`result.json` `stopped=true`);
only private 51xx–53xx listeners were used. No `phoenix_iso.exe` from this task remains. Two
listeners in that range are **pre-existing and unrelated** and were deliberately left alone:
`QQ.exe` (pid 20636 on 5283 — this is why the first rep of one arm was skipped and rerun on
another port) and a 2026-11-23 `phoenix_iso.exe` from an earlier session
(`build/tmp/warmup_gate_20261123`, pid 39660 on 5296).

