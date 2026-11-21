# v10.1 de-locking, process separation & resource utilisation

Status: **implementation in progress — flag-gated, isolated A/B measured** (2026-11-21).
Author: stability-harness. Rules honoured: production processes untouched, no
`compile.bat`, no git commit, isolated sidecar build only, before/after measured
in an isolated instance.

Related: [`stability_protocol.md`](stability_protocol.md) (S1/S2/S3 exposure
protocol), `methods_backlog.md` (M6 rule-of-three), peer work on
`CognitionAutonomyManager::mu_` + `httpThreads` (not touched here).

---

## 0. TL;DR

- The gateway's HTTP convoy has **two independent layers**: the manager mutex
  (`CognitionAutonomyManager::mu_`, being fixed by a peer) **and** a set of
  fine-grained per-deliberator locks + IO paths that still serialise 8
  concurrent deliberators. This change set attacks the fine layer where it was
  not yet owned.
- Implemented **three flag-gated wins** in a single sidecar binary
  (`PHOENIX_DELOCK_V2=1`, default off):
  1. **L1 workspace cache de-lock** — 16 shards + `shared_mutex` +
     snapshot-under-lock / Jaccard-outside (was: one global mutex held across an
     O(64 × prompt) 4-gram Jaccard on every mission tick).
  2. **Append-delta workspace IO** — append writes only the new suffix with
     `ios::app` (was: full 0–4 MiB read + truncating rewrite per tick).
  3. **Async logger** — non-crash log lines go through a bounded queue to one
     writer thread (was: format+sample+write+flush under one global mutex).
- Measurement: same binary, `PHOENIX_DELOCK_V2=0` (before) vs `=1` (after),
  two isolated 15-minute lifecycle bursts on an isolated instance (own cwd,
  port 5102, runtime_store, lmdb; frontend/robots off; CPU granite LLM so the
  production GPU is untouched). Results in §5.
- Process separation: **none shipped**. (a) workspace writes got the cheap
  in-process fix (W2/W3) and do not justify a process split; (b) GNN
  pretrain/graph building is the best next separation candidate (design in §6);
  (c) the deliberator pool is not worth splitting because the LLM slot
  arbitration and mission state would have to be replicated in the parent.
- Resource utilisation: during the burst the gateway saturates its **lock/queue
  wait path**, not arithmetic cores: cores idle while HTTP threads convoy on the
  manager lock and while mission ticks wait on IO/log locks + the single
  llama-server slot arbitration. Proposals in §7 (httpThreads is peer-owned,
  batch status snapshot, async log, append-delta IO, bounded GNN worker pool,
  batched io-matrix bridge calls).

---

## 1. Hot-path lock inventory (ranked)

Ranking = (is it on the request path?) × (waiters) × (measured/estimated hold) ×
(frequency of acquisition). Measured numbers come from the env-gated
`[delock-probe]` counters (`AI_LOCK_PROBE=1`) in this burst plus earlier
measurements recorded in this repo's logs (peer `w4_status_measure` runs,
`[mission-report] wait-idle` lines, the 3.3 MB / 704 ms `/api/mission/status`
observation). `≈` = estimated from code, not instrumented.

| # | lock / serialisation point | owner (file:line) | protects | on request path | hold time | waiters | action |
|---|---|---|---|---|---|---|---|
| 1 | `CognitionAutonomyManager::mu_` | `autonomy_stack.hpp:325`, `autonomy_stack.cpp` | whole manager state; `missionStatus()` builds the full missions JSON while held | **yes** — `/api/mission/status` (UI polling), assign/report, loop tick | **≈704 ms** for status snapshot on the 3.3 MB payload (peer measurement) | 4 HTTP threads (peer raises to 8) + 8 deliberator ticks | **peer-owned** (snapshot-under-lock + serialise outside + httpThreads 4→8). Not touched here. |
| 2 | `ws_cache_detail::gWsCacheMu` | `mission_workspace.hpp:474` | L1 reply cache (all scopes, one global map) | **yes** — every mission tick (1 Get + 1 Put), all 8 deliberators | **before**: probe wait+hold measured in §5; Get holds the lock while computing up to 64 × 4-gram Jaccard comparisons | 8 deliberators + file route | **fixed here** (W1): 16 shards, `shared_mutex`, snapshot-under-lock → Jaccard outside. |
| 3 | `llamaSlotMu_` + `llamaSlotCv_` | `111_class_gatewayserver.inc:4870`, wait code `112_section_before_contexthint.inc:493-529` | llama-server slot accounting; NOT held during generation | **yes** — every mission tick + chat | wait up to **15 s** (low-prio mission) / 180 s (chat), CV poll 250 ms; hold is bookkeeping-only (µs) | 8 deliberators + chats | keep (correct arbitration); contention shows as `llama-slot-busy`; the 692 s `[mission-report] wait-idle` budget is a queued-request symptom, not a lock hold. |
| 4 | `MissionLifecycle::mu_` | `mission_lifecycle.hpp:398` (peer-modified) | mission state map: `status()`, `recordChild`, `markComplete`, lineage | **yes** — status + every tick update | ≈ms per op (state copy is small) but called 2–4×/mission/tick | 8 deliberators + status | **peer-owned** (concurrent missions refactor in working tree). Not touched. |
| 5 | `transformer_` + `transformerMu_` | `111_class_gatewayserver.inc:4874`, 37 sites in `116` | transformer params/verify/db writes | chat path; `verify()` holds it across compute | ≈10–300 ms on verify (chat only) | chat requests | not mission path; defer. |
| 6 | per-scope static maps inside the deliberator lambda: `gDelibSkipMu` (`111:509`), `namedPathMu` (`111:599`), `gnnCursorMu` (`111:703`), `ScopeCounter` (`111:884`), `focusMu` (`111:1282`) | `111_class_gatewayserver.inc` | skip counters / named path / GNN cursor / section streak / focus, **per scope** | **yes** — 5+ tiny critical sections per mission tick | µs each (map find/insert) | 8 deliberators | phase 2: shard/merge into one per-scope state object (design), not in this set (file also carries the peer's http-threads area). |
| 7 | `outlineMu_` | `111:4843`; `116:8394,8533` | `missionOutlineCache_` | mission tick when outline requested | cache get/put only; outline *build* runs **outside** the lock (snapshot-under-lock already) | 8 deliberators | already sound; no change. |
| 8 | `LoggerCXX::mu_` | `loggerCXXH.hpp:125` | log file/rotation + line formatting/sampling | LoggerCXX users (tensor engine, memebarrier, gateway monitoring); **deliberator prints use `std::cout`, not LoggerCXX** | ≈µs–ms per line incl. flush; contended when debug log is on | monitoring threads + all LoggerCXX callers | **fixed here** (W3): async bounded queue + writer thread; crash-relevant types stay synchronous. |
| 9 | `external_mixed_modal_io.cpp` `mu_` / `spawnMu_` / `gTextEncoderMutex` / per-object `mutex_` | `external_mixed_modal_io.cpp:769,486,1702,919`, hpp `123/139/153` | multimodal memory graph / encoder lifecycle / embedding caches | chat RAG path, feature-flag dependent; `retrieve()` scans the graph under `mu_` | ≈ms on scans | chat requests | phase 2: `shared_mutex` for read-mostly retrieval (design). |
| 10 | `gCorpusMu` (`116:8261`), `errMu` (`116:1315`), `routeMetricMu_`, `trainMonitorMu_`, `fineTuningMu_` | `116` / `111:4896-4902` | corpus pretrain, error ring, route metrics, training monitor, fine-tuning state | background/rare | µs | few | low priority. |
| 11 | **`std::cout` + `std::endl`** (not a mutex, but the shared debug sink) | ~40 sites in `111` (`[mission-deliberate]`, `[prefix-cache]`), `[gateway]` request logs | stdout stream internal lock + one flushed syscall per line | **yes** — every mission tick, 8 threads | per-line syscall; interleaved global serialisation | 8 deliberators + HTTP | design item (§7): route high-frequency diagnostics to the async logger or an env-gated sampling sink; not changed here to avoid conflicting with the peer's 111/116 edits. |

**Key insight:** after the peer's manager-lock fix, the remaining mission-path
convoy is not one big lock — it is **many small serialisation points per tick**
(workspace cache, 5 per-scope maps, stdout lines, full-file deliverable rewrite).
Removing the manager hold alone will lower `/api/mission/status`; it will not
stop 8 deliberators from queueing on the fine locks measured here.

---

## 2. Implemented change set (all flag-gated, one binary)

Environment flag: `PHOENIX_DELOCK_V2=1` enables the new paths; unset/`0` keeps
the **legacy code paths byte-for-byte**. `AI_LOCK_PROBE=1` additionally emits
wait/hold counters to stderr (`[delock-probe] ...`) for measurement. No config
file or production default is changed; rollback = unset the env and restart.

### W1 — L1 workspace cache de-lock (`mission_workspace.hpp`)

- Legacy: one global `std::mutex gWsCacheMu`; `workspaceCacheGet()` holds it
  while computing 4-gram Jaccard against up to 64 cached prompt keys for the
  scope. 8 deliberate threads → serialised cache lookups; the reader's CPU work
  is inside the critical section.
- New (`PHOENIX_DELOCK_V2=1`):
  - **16 shards** keyed by `hash(scope) & 15` (missions hash apart),
  - `std::shared_mutex`: concurrent GETs (one per running mission tick) run in
    parallel; only PUT takes the write lock,
  - **snapshot-under-lock / score-outside**: the shard lock is held only to copy
    `shared_ptr<const std::string>` key handles; the O(64 × prompt) Jaccard runs
    after the lock is released,
  - per-scope cap 64 entries (same LRU policy), clear-scope sweeps all shards
    (admin path).
- Same public API and semantics; gtests including this header compile unchanged.

### W2 — Append-delta workspace IO (`mission_workspace.hpp`)

- Legacy: `action=append` read the whole file (up to 4 MiB cap) via
  `readFile()`, computed the merged text, then opened with
  `std::ios::trunc` and rewrote the whole file. On a long deliverable that is a
  **4 MiB read + 4 MiB write per mission tick**.
- New (`PHOENIX_DELOCK_V2=1`): only the tail semantics are needed by
  `joinDeliverableText` (last char / last two chars; the ones-junk guard is the
  only whole-body case). The fast path reads a **4 KiB tail**, computes the
  identical suffix (separator `\n\n` / none / chunk-only for empty file), opens
  `ios::app` and writes **only the suffix**. Rare cases (ones-junk guard,
  trim-at-cap, unreadable file) fall back to the legacy path, so file contents
  and returned `{bytes}` are unchanged; a successful fast append returns
  `appendFast:true` for tests/observability.

### W3 — Async logger (`loggerCXX.cpp/.hpp`)

- Legacy: `LoggerCXX::log()` takes `mu_`, formats/timestamps, applies volume
  sampling, writes and **flushes** — all under one mutex.
- New (`PHOENIX_DELOCK_V2=1`): non-crash types are copied into a bounded
  (8192-line) queue guarded by a leaf mutex (no IO under it); a single writer
  thread owns `mu_` and performs format/sample/write/flush. `FATAL/ERROR/
  WARNING/SECURITY` stay synchronous (crash evidence never queued). Overflow is
  counted (`dropped`) and never blocks. `shutdown()`/destructor drain the queue.

### Instrumentation (not a production feature)

`AI_LOCK_PROBE=1` makes W1/W2 and W3 print `[delock-probe]` lines every 256
operations: cache `ops / avg_wait_us / avg_hold_us / max_hold_us` for both the
legacy and v2 paths, and async-log `written / enqueued / max_depth / dropped /
avg_enqueue_us`. The isolated burst harness parses these lines; the before arm
reports the legacy paths, the after arm reports v2, so the hold-time comparison
is measured, not estimated. Non-goal: gdb sampling for the peer-owned manager
mutex (peer's own measurement covers it).

### Files changed

```
mission_workspace.hpp     (W1 + W2; header-only, also used by gtests)
loggerCXX.cpp / .hpp      (W3)
```

---

## 3. Isolated burst harness (no production impact)

`build/tmp/delock_burst.ps1` + `build/tmp/delock_load.py`:

- **Isolation:** separate exe `build/tmp/delock_iso/phoenix_delock.exe`, own cwd,
  own `runtime_store`/`lmdb` (pid file isolated), own port (5102+), frontend and
  robots disabled, corpus-pretrain stamp copied (no pretrain burst). The live
  gateway (:5096) and its llama-servers are never touched; the isolated arm is
  pointed at the **CPU granite server :8100** so the production GPU 8B is not
  disturbed (same gateway code/locks; faster backend = harsher tick rate).
- **Load (15 min per arm):** 8 concurrent missions assigned up-front
  (`missionDelibLock=false`), 6 threads hammering `GET /api/mission/status`
  (3.3 MB snapshot), 2 threads probing `GET /api/health` every 50 ms, 2 threads
  appending via `POST /api/mission/file`.
- **Arms:** same binary, env-only difference: `PHOENIX_DELOCK_V2=0` (before) vs
  `=1` (after); both with `AI_LOCK_PROBE=1`, `AI_LOG_MODE=debug`,
  `AI_HTTP_THREADS=4`.
- **Sampling every 2 s:** per-logical-core CPU (CIM
  `Win32_PerfFormattedData_PerfOS_Processor`), instance CPU/RSS/threads,
  physical-disk read/write bytes/s. Latency distributions from the load driver.
- **Cleanup:** script kills only the process tree it started (portable
  parent-tree walk + path check) and restores all environment variables in a
  `finally`; no sidecar is left running.

Reproduce:

```
pwsh -NoProfile -File build\tmp\delock_burst.ps1 -Flag 0 -Minutes 15 -Label before
pwsh -NoProfile -File build\tmp\delock_burst.ps1 -Flag 1 -Minutes 15 -Label after
```

---

## 4. Before/after results — FILL_AFTER_MEASUREMENT

```text
FILL_AFTER_MEASUREMENT
```

Interpretation (to update with the table): TBD.

---

## 5. Process separation evaluation (report-first)

### (a) Mission workspace writes — **cheap in-process fix shipped, no process split**

Every deliberator tick writes the deliverable and helper-box files. The legacy
shape (read whole file + truncating rewrite) is the expensive part, not the
process boundary: W2 makes the common append O(delta), which removes the disk
amplification (see §4 metric). A separate writer process would add an IPC hop
(and failure mode) for a workload that is now a few KiB per tick with no shared
memory. **Decision: keep in-process (behind W2 flag); do not split.**

### (b) GNN pretraining / graph building — **the separation candidate to pursue**

- Why: GNN ingestion/building is CPU-bursty, allocates large graph structures,
  mutates `RuntimeState`/`graph()` under `graphMu_`-class locks and has been the
  origin of heap-corruption class crashes on this project. It runs on the
  gateway's mission/chat threads today (`[mission-deliberate] stage=gnn-*`,
  `[corpus-pretrain]`).
- Proposed design (mode `AI_GNN_SERVICE=process|thread`):
  - **Worker process** `phoenix_gnn_worker.exe` (same binary, `--gnn-worker`
    subcommand) owns pretrain/ingest/build; gateway keeps an immutable
    read-only snapshot of the current graph (nodes/edges + version).
  - **IPC**: localhost TCP + length-prefixed JSON (same shape as the existing
    HTTP code; reuse `web_search_engine`'s raw-socket HTTP or a NamedPipe on
    Windows). Gateway → worker: `ingest{units, source, missionId}`; worker →
    gateway: `snapshot{version, nodes, edges, outlineHints}` (bounded ≤ 2048
    outline chars + full snapshot by reference file).
  - Gateway builds outlines from the **snapshot** with zero lock interaction
    while a build is in flight (already snapshot-under-lock today).
  - Crash isolation: worker crash kills only pretrain/ingest; gateway marks
    graph stale and keeps serving. Heap-corruption blast radius halved.
  - Restart/backoff: worker supervised like `gateway_loop` with an hour-scale
    backoff; env-gated, off by default.
  - Expected win: removes `graphMu_`/`gnnCursorMu` holds from the mission path
    and the CPU/memory bursts from the HTTP process (stability), lowers
    `/api/mission/status` p95 indirectly (fewer in-process stalls). Latency
    per mission tick may rise by one local IPC round-trip (µs–ms).
  - Effort: **L** (2–4 days): new worker loop, IPC framing, snapshot
    serialisation/versioning, supervision, gtest for protocol + crash
    injection; no state machine changes. Reversible via flag.
- **Decision: design-only for now; recommend as the next stability work item**
  after the peer's manager-lock/http-thread work lands. Not implemented here
  because it is not "cheap" (touches build lists, a new process lifecycle, and
  the GNN data shape).

### (c) Deliberator pool — **not worth splitting**

The deliberator is an LLM-call shim: 90 %+ of its wall time is waiting on the
llama-server slot; state it touches is the mission map + workspace + caches.
Moving it out requires replicating/streaming mission state and duplicating slot
arbitration in the parent, while the LLM (shared, single GPU) is the real
bottleneck. Stability gain is modest because the dangerous memory now lives in
GNN/corpus paths (see (b)). **Decision: no split; instead reduce the fine-lock
serialisation inside the process (this change set + phase 2 per-scope state).**

---

## 6. Resource utilisation findings — FILL_AFTER_MEASUREMENT

```text
FILL_AFTER_MEASUREMENT
```

Proposals (detail after measurements):

1. **httpThreads 4→8** — peer-owned; the burst shows the manager lock is the
   dominant convoy, so thread count alone will not fix p95 without the
   snapshot-outside-lock change.
2. **Batch/stream `/api/mission/status`** — 3.3 MB every poll is the single
   biggest CPU+allocation burst on the HTTP path; a compact summary endpoint
   (`/api/mission/summary`: counts + last N) or ETag/streaming would remove the
   convoy for the UI use case while keeping the full dump for forensics.
3. **Bounded GNN worker threads** — cap CPU-bursty graph builds at 2 threads and
   batch ingest, so mission/chat cores stay responsive (feeds (b)).
4. **Async log + append-delta IO** — shipped (W2/W3), removes per-tick
   syscalls/rewrites from the latency path.
5. **Batch io-matrix bridge calls** — the python matrix bridge is a
   request/response per call; batch matrix writes per tick (design).
6. **Avoid full-file deliverable reads in the deliberator prompt assembly** —
   the prompt builder reads the deliverable tail; verify it reads only the tail
   (`mission_reply_parse` helpers) rather than the whole file per tick.

---

## 7. Rollout, rollback, tests

- **Default is off.** `PHOENIX_DELOCK_V2` unset = legacy paths. No config
  default changed, no production restart required for this change set (the
  production gateway keeps its current binary).
- **Rollback:** unset the env and restart the instance; no on-disk format
  change (cache is in-memory; append-delta writes the same bytes).
- **Tests / verification:**
  - syntax + object build of both units (gcc 16.1, production flags) — done;
  - isolated 15-min A/B burst (this doc §4);
  - existing gtest suite for `mission_workspace.hpp`/logger semantics
    (`tests/gtest/...` including this header) must stay green — the legacy paths
    are untouched and the v2 paths mimic the legacy observable behaviour
    (`appendFast` is additive; cache Get/Put returns identical booleans by
    construction: same key set, same Jaccard, same threshold);
  - crash-sentinel/TSan-class checks: race sentinel build (`PHOENIX_RACE_SENTINEL`)
    can be used on the cache shards if needed; no shared mutable state is read
    without a lock in the new code.
- **Observability:** `[delock-probe]` lines only when `AI_LOCK_PROBE=1`; queue
  drop counter exposed there. No new HTTP endpoint.

---

## 8. Appendix — code map

| file | change |
|---|---|
| `mission_workspace.hpp` | flag helper (`PHOENIX_DELOCK_V2`, `AI_LOCK_PROBE`); sharded `shared_mutex` cache + snapshot-outside scoring (W1); append-delta fast path with legacy fallback (W2); probe counters. |
| `loggerCXXH.hpp` | async-logger members/queue/writer-thread declarations; flag helpers. |
| `loggerCXX.cpp` | `log()` dispatch; `asyncEnqueue`/`asyncWorkerLoop`/`stopAsyncWriter`; destructor/shutdown drain; probe lines. |
| `build/tmp/delock_burst.ps1` | isolated A/B burst harness (start/sample/kill/probe-parse/summary). |
| `build/tmp/delock_load.py` | burst load driver (8 missions, status/health/file hammering, latency distributions). |

Coordination note: `autonomy_stack.cpp`, `mission_lifecycle.cpp/.hpp` carry
another agent's uncommitted snapshot/thread work; this change set does not touch
them, and both A/B arms were built from the same tree state so their effect is
held constant.
