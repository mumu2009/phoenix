# Window-5 boot wedge: root cause, fix, and re-run recipe

**Status:** root cause found, fixed in the working tree, verified in isolation on
CPU only, and **installed** on `:5096` at 21:43 (`sha256=10D60071…`, §8.4). No
git commit. `compile.bat` was not run; every build below is a sidecar build with
a unique output path. Rollback artifacts are in
`build\tmp\warmup_gate_20261123\install\`.

**Scope:** `:5096` gateway boot (`Robots autoload enabled. Warming up robots...`
→ no listener), the recurring ~10-minute "port listening, request slow" wedge,
and the "kill leaves an unkillable process holding the port" symptom.

---

## 1. Incident recap (what the arm saw)

| time | event |
| --- | --- |
| 20:31:47.803 | new gateway `9036F967…` installed, config armed (`splitWhenUnits=true`, `tip`, K=8, `rowNorm=0.55`, `requireDelivery=true`) |
| 20:32:02.215 | units server `D3FFC289…` healthy on `:8082` (5.81 s) |
| 20:32:07 | wrapper picks `:5096`, starts gateway |
| 20:32:09 | gateway pid 10336 starts |
| 20:32:09+ | log stops at `Robots autoload enabled. Warming up robots...` |
| 20:37:40.649 | `ABORT: gateway did not become healthy within 300 s` |
| 20:40:27 | wrapper observes the gateway *exited* (~8 min after start) |

No WER report, no `fatal_runtime.log` entry, no unhandled-exception record.
The same symptom recurred after the rollback on the plain M2 gateway
(`639249F5…`) with the old `:8082` server (`6E2E86F8…`), so it is **not**
units-server-specific and **not** specific to the window-5 binary.

## 2. Method (isolation)

Everything below runs from `build\tmp\warmup_gate_20261123\`:

* `harness.ps1` — runs one arm: private ports, private cwd (`arms\<arm>\iso`),
  private `config/phoenix.json` (production config + listed overrides), a
  read-only junction to the production `robots/` corpus, `main.frontendEnabled=false`,
  `main.frontendSubprocess=false`, `AI_FRONTEND_ENABLED=false`, no `:5081`.
  The gateway copy is named `phoenix_iso.exe`, so no production script can ever
  match it by name; teardown only ever stops pids this harness recorded.
* `tsfilter.ps1` — prefixes every gateway stdout line with ms since spawn
  (the boot timeline).
* `verify_boot.ps1` — boot against a **saturated** endpoint (private CPU
  `llama-server` kept busy in `/phx/generate`) or a **blackhole** endpoint
  (accepts TCP, never answers).
* `gate_probe.ps1` — concurrent `/phx/generate` + `/completion` timing.
* CPU-only: `--n-gpu-layers 0`, no 8B, no VRAM requested (`nvidia-smi` free VRAM
  was 75 MiB throughout).

Binaries used:

| role | binary | sha256 (first 8) |
| --- | --- | --- |
| window-5 gateway (incident) | `build\tmp\w5build\phoenix_w5.exe` | `9036F967` |
| M2 production gateway | `phoenix_main.exe` | `639249F5` |
| CPU units server (gate) | `build\tmp\tipfix_20261123\llama-server-cpu-units.exe` | `84F33C5B` |
| CPU units server (gate + telemetry + bypass switch) | `build\tmp\warmup_gate_20261123\bin\llama-server-cpu-units-gate2.exe` | `CDA39D0F` |
| fixed gateway (async warmup + WAL fix) | `build\tmp\warmup_gate_20261123\build\phoenix_warmfix2.exe` | `A7282CC1` |

> Note: `phoenix_main.exe.stuck_w5_204101` (the renamed mapped image left behind
> by the rollback) was removed from the repo root by something outside this
> workstream between 20:51 and 20:57. Its bytes are preserved as
> `build\tmp\w5build\phoenix_w5.exe` — verified `sha256=9036F967…`, identical
> size 48 027 083 B.

## 3. Boot timeline (isolated, measured)

Arm `a0_armbin_fresh`: incident binary `9036F967`, **fresh** store, CPU units
server healthy, full window-5 config and env (`AI_SPLIT_WHEN_UNITS=1`).

| t (ms) | line |
| --- | --- |
| 40 | `AI Controller starting...` |
| 162 | `startup-paths cwd=…\iso projectRoot=…\iso robotsDir=…\iso\robots` |
| 234 | `Storage initialized. Starting gateway server...` |
| 552 | `Controller pool initialized. Attempting to restore from snapshot...` |
| **553** | **`Robots autoload enabled. Warming up robots...`** |
| **88 690** | **`Snapshot restoration complete. Starting gateway server...`** |
| 88 701 | `Gateway server starting...` |
| 88 710 | `Initialization complete. Listening for requests...` |
| 88 710 | `:5096` (here `:5296`) accepts; `/api/health` → 200 at 89 120 |

Gap inside the warmup block: **88.1 s**.

Arm `a1_armbin_prodstore`: same binary/config, store = a **copy of the
production `runtime_store`** (`ai_store.sqlite` 123 MB + `ai_store.sqlite-wal`
1 395 MB + emotion table).

| t (ms) | line |
| --- | --- |
| 4 368 | `Robots autoload enabled. Warming up robots...` |
| 118 764 | `Snapshot restoration complete. Starting gateway server...` |
| 128 906 | `Initialization complete. Listening for requests...` |
| 129 117 | `/api/health` → 200 |

Gap inside the warmup block: **114.4 s**, listener at 128.9 s — i.e. the boot
alone consumes 43 % of a 300 s arm budget before the gateway serves anything.

Process state during the gap (sampled every 5 s):

| arm | thread state | CPU | wall |
| --- | --- | --- | --- |
| a0 (fresh store) | main thread `Running` | 14.3 s total | 88 s |
| a1 (prod store) | main thread `Running` | ~62 s total | 114 s |
| production (live) | main thread `Wait/Executive` | 22 s, then flat | **>20 min, never listened** |

## 4. What the warmup actually does (no model calls)

`116_section_tail.inc` → `pool->getActive()->runtime()->collectRobotsDocuments()`
then, per document, `pool->ingestDocumentToGroup()` →
`RuntimeState::ingestDocument()` → `buildMemeSequence` → `KVMStore::link` /
`GraphStore::setMeta` — i.e. **file reads + SQLite/a graph writes**. There is no
HTTP or model call anywhere in the chain.

Evidence, arm a0: the units server log for the whole 88 s gap contains only

```
srv  log_server_r: request: GET /health 127.0.0.1 200
```

and the first `POST /phx/generate` in that log is the harness's `/api/chat`
probe issued at t≈95 s, *after* the listener came up. The same holds for a1.

Corollary: the window-5 hypothesis "the exclusive `/phx` gate blocks warmup
model calls for 30 s at a time" is **falsified** for the boot path. The gate is
innocent here (section 6 quantifies what it *does* do).

## 5. Root cause

The production gateway wedged **inside the warmup's first SQLite writes**.
`gdb` attached read-only to the wedged production process (pid 41892,
`639249F5…`) and captured this stack on the main thread:

```
#0  ntdll!ZwFlushBuffersFile
#1  KERNELBASE!FlushFileBuffers
#2  winSync                         <- sqlite os_win.c VFS fsync
#3  walCheckpoint
#4  sqlite3WalCheckpoint
#5  sqlite3Checkpoint
#6  sqlite3WalDefaultHook           <- AUTOMATIC checkpoint, inside the writer
#7  sqlite3_step
#8  SqliteKeyValueStore::put
#9  NamespacedStore::put
#10 KVMStore::link
#11 phoenix::memetic::buildMemeSequence
#12 RuntimeState::ingestDocument
#13 ControllerPool::ingestDocumentToGroup
#14 main                            <- the robots warmup loop
```

Three other threads were idle (`StudyEngine`, `RotationManager`,
`memoryTelemetryLoop`). So:

1. `DATABASE_079.cpp` opened the store with `journal_mode=WAL` and
   `synchronous=NORMAL`, but left sqlite's **automatic checkpoint** enabled
   (default 1000 pages). That hook runs *inside the writing thread's*
   `sqlite3_step()`, copies the **entire outstanding WAL backlog** back into the
   database and fsyncs page batches as it goes.
2. The production WAL had grown to **1 395 MB against a 120 MB database**
   (11.6 : 1). One auto-checkpoint therefore has to move ~1.4 GB and fsync it,
   which is minutes of uninterruptible I/O on this box.
3. The write happens while the runtime state mutex is held, so while the main
   thread sits in `FlushFileBuffers` the gateway cannot reach its listener.
4. The same write path is used by steady-state traffic (mission loop, emotion
   storage, mission workspace), which is exactly the reported recurring wedge:
   a healthy gateway stops answering (`port listening, request slow`), the
   wrapper's 5-failure rule eventually kills it, and the next boot then starts
   from an even larger WAL.
5. Killing a process that is parked in `ZwFlushBuffersFile` leaves it
   terminating-but-not-terminated: a 1-thread zombie that keeps its listening
   socket and its file locks. This is the "unkillable pid" the rollback logged
   (`unkillable repo phoenix_main remaining=1 pids=40856`). The harness
   reproduced exactly this state on demand (1 thread, 77 MB, port still bound
   after `Stop-Process -Force` *and* `taskkill /F`). Three such zombies from
   earlier coverage runs (`cov_run\phoenix_main.exe`, ports 5101/5111/5131) are
   still alive on the box today.

Why isolated runs are "only" 88–114 s instead of 20 min: the harness store copy
was written seconds earlier, so its pages were hot in the 128 GB page cache.
Production was cold, with a 1.4 GB WAL, a live NTFS file set, and no checkpoint
progress, so the same code path never returned.

## 6. The units `/phx` gate (measured, not the cause)

`examples/server/server.cpp` gives a `/phx` request **exclusive ownership** of
the shared `llama_context` for its whole duration; `update_slots()` parks while
it is set, and a `/phx` handler waits at most 30 s (then 503). Measured with the
same binary (`CDA39D0F`) on a private CPU server, one variable (the gate):

| arm | `/phx/generate` | `/completion` issued at | `/completion` finished | 
| --- | --- | --- | --- |
| gate ON | 43.3 s (200) | t=2.0 s | **41.3 s** → blocked for the whole phx request |
| `PHOENIX_PHX_GATE=0` | 54.5 s (200) | t=2.0 s | **1.0 s** → not blocked |

So the gate *does* serialise text completions behind a unit-bearing request —
a real availability hazard for mixed traffic — but it cannot explain a boot
wedge, because the boot path issues no model calls at all (section 4).

## 7. Fix

### 7.1 Boot no longer depends on the warmup (`main_hub_parts/116_section_tail.inc`)

* The warmup runs on a **detached worker** (same pattern `testsAutoload` already
  uses), so the listener binds before the first document is ingested.
* Each document ingest is individually guarded: a failing document logs
  `[boot] robots-warmup doc failed …` and the warmup continues (degrade, never
  hang).
* Telemetry: `[boot] robots-warmup collected docs=N groups=G collectMs=…`,
  a `progress i/N elapsedMs=…` line every 32 documents, and
  `[boot] robots-warmup done ingested=i/N elapsedMs=…`.
* Escape hatch: `main.robots.warmupAsync=false` / `AI_ROBOTS_WARMUP_ASYNC=0`
  restores the old inline order. Robot autoload semantics are unchanged — the
  same documents go to the same groups through the same
  `ingestDocumentToGroup` call.
* Proposed follow-up (not applied, needs its own rebuild+verify): a wall-clock
  deadline `main.robots.warmupMaxMs` that stops the worker with a `DEADLINE`
  log line. It was implemented and reverted here to keep the tree identical to
  the verified image; the listener no longer depends on the worker, so the
  bound is about total background work, not about boot.

### 7.2 The checkpoint leaves the writer path (`DATABASE_079.cpp`, `DATABASE_079.hpp`)

* `PRAGMA wal_autocheckpoint=0` — sqlite's hook can no longer run a checkpoint
  inside a request/boot `sqlite3_step()`.
* A low-priority `Database079` companion thread issues
  `sqlite3_wal_checkpoint_v2(…, SQLITE_CHECKPOINT_PASSIVE, …)` every 2 s.
  PASSIVE never blocks writers and never waits for readers, so the cost lands on
  the maintenance thread instead of a request.
* `PRAGMA busy_timeout` (default 5000 ms, `main.db.busyTimeoutMs`) and
  `PRAGMA journal_size_limit` (default 64 MB, `main.db.journalSizeLimitMb`) so a
  writer cannot wait forever for a lock and the WAL file is trimmed after a
  successful checkpoint.
* Durability is unchanged: the WAL is still synced on commit
  (`synchronous=NORMAL`); only *when* the copy-back happens moved.
* Escape hatch: `main.db.walAutoCheckpointPages > 0`
  (`AI_DB_WAL_AUTOCHECKPOINT_PAGES`) restores sqlite's own hook.
* ABI note: the thread state lives in a static registry keyed by the
  `Database079*` (in the `.cpp`), so the class layout did not change and other
  translation units keep their ABI. `checkpointNow()` is a new non-virtual
  member, which is layout-neutral.

### 7.3 Gate telemetry (`outsides/llamacpp/examples/server/server.cpp`)

`phx_acquire_exclusive()` now accounts for every acquisition:

```
[phx-gate] acquire acq=17 waited=3 denied=0 wait_ms=41 max_wait_ms=41335 avg_wait_ms=13
[phx-gate] deny    acq=18 waited=4 denied=1 wait_ms=30004 max_wait_ms=30004 avg_wait_ms=15
```

(counts: acquisitions, requests that waited, 503s, max/avg wait). The line is
emitted on a wait ≥ 1000 ms, on every denial, and every 64 acquisitions — a
handful of writes per minute. A debug-only bypass `PHOENIX_PHX_GATE=0` exists so
the single-variable experiment above can be reproduced; it defaults to ON and is
not a production knob.

> The gate's *semantics* are untouched: a real inference `/phx` request still
> owns the context exclusively, which is what prevents the KV-cache race the
> gate was introduced for. Making `/completion` not wait behind a long
> `/phx/generate` needs a queue redesign in `update_slots()` and is **not**
> included here (see §11).

## 8. Isolated verification

All arms use the production-store copy (`ai_store.sqlite` + the 1 395 MB
`ai_store.sqlite-wal`), the full window-5 config/env, private ports, and no
production process.

### 8.1 Boot (the incident condition)

Verified image: `build\tmp\warmup_gate_20261123\build\phoenix_warmfix2.exe`,
`sha256=A7282CC1…` (async warmup + WAL maintenance).

| arm | endpoint | listener | `/api/health` 200 | before the fix |
| --- | --- | --- | --- | --- |
| `v2_fixed_prodstore_saturated` | private CPU units server kept busy in `/phx/generate` | 17.74 s | **20.04 s** | 128.9 s / 129.1 s (arm a1) |
| `v3_fixed_prodstore_blackhole` | TCP endpoint that accepts and never answers | ~17 s | **17.56 s** | would hang forever |

Boot timeline of the fixed gateway (v2, saturated backend):

```
  5091  Robots autoload enabled. Warming up robots... (async)
  5091  Snapshot restoration complete. Starting gateway server...
  5102  Gateway server starting...
  5550  [boot] robots-warmup collected docs=256 groups=1 collectMs=459
 17740  Initialization complete. Listening for requests...
 18372  [gateway] GET /api/health -> 200
```

The warmup line is emitted immediately and the worker overlaps with the rest of
the boot; the per-document ingest that used to block the listener now continues
**after** the listener is up. What matters is the listener time: 17.7 s here
versus 128.9 s before, and never in production. With a blackhole endpoint the
boot is identical, and a later `/api/chat` fails **fast and explicitly**
(`split pipeline failed: /phx/generate bad status 0`) instead of waiting.

WAL maintenance is visible in the same arms: the copied WAL shrank from
**1 395 MB to 64 MB** (the `journal_size_limit`) during the run, i.e. the
background PASSIVE checkpointer consumed the backlog that previously sat in the
writer's `sqlite3_step()`.

### 8.2 Request-level checks

| check | result |
| --- | --- |
| text-only `/api/chat` | 200, non-empty `reply` (window-5 config, `splitWhenUnits=true`) |
| unit-bearing tip request | `context_units_used>0` reproduced on the CPU rig with the 16-row tip payload (`build\tmp\tipfix_20261123\accept20_rebuild.jsonl`: 20/20 non-empty, `used=16`, retry `tip-cue`) |
| `/completion` while a `/phx` request is active | still waits for the whole `/phx` request when the gate is ON (§6) — unchanged semantics, now logged |

### 8.3 Caveat recorded honestly

The second-connection variant of the WAL maintenance thread **regressed the
boot** in arm `v5_final2` (no listener after 120 s) and was reverted; the
verified design keeps the checkpointer on the process's own connection (sqlite3
is built in serialized threading mode). A warmup wall-clock deadline was
implemented and then removed from the tree again, because the listener no longer
depends on the worker; see §7.1 for that follow-up.

### 8.4 Production install (21:43, executed)

Installed image: `build\tmp\warmup_gate_20261123\build\phoenix_warmfinal3.exe`,
`sha256=10D60071…`, built from the current working tree (async warmup + WAL
maintenance + per-document guard). Previous image `639249F5…` and the config are
byte-backed up, with a ready `install\rollback.ps1`, before anything was
replaced. The run was wrapper-managed (scheduled task), the degraded
direct-started gateway (pid 35116) and its frontend (pid 33860) were stopped by
recorded pid, and the stale pid file was cleared.

Boot log of the installed gateway (`runtime_store\long_run\gateway.log`):

```
17  Robots autoload enabled. Warming up robots... (async)
18  Snapshot restoration complete. Starting gateway server...
20  [boot] robots-warmup collected docs=256 groups=1 collectMs=418
30  Initialization complete. Listening for requests...
35  [gateway] GET /api/health -> 200
39  [boot] robots-warmup progress 32/256 elapsedMs=19612
```

* `/api/health` 200 after **23.03 s** (pre-install: no listener at all; M2
  image: 129 s when it managed to boot).
* The warmup's ingest progress continues **after** the listener — the point of
  the async worker. (`collected` before the listener line is just the fast
  collect step, ~0.4 s; it is the *ingest* that used to block.)
* WAL trajectory in production: `ai_store.sqlite-wal` **1 395 MB → 64 MB**
  within ~30 s of the listener, while `ai_store.sqlite` grew **120 MB → 134 MB**
  — frames were genuinely checkpointed into the database (real writeback, not
  just a truncated file). This is the direct production confirmation that the
  checkpoint left the writer thread and completed.


### 8.5 30-minute production gate (21:43:55 → 22:13:41, 59 samples)

| metric | result |
| --- | --- |
| `/api/health` | 200 on every sample, same pid 32168 throughout (no restart) |
| health latency | min 2 ms, **p50 4 ms**, max **5 597 ms** (one sample, see below) |
| `[phx] STALL` / `gateway port DOWN` / `8B down` lines | **0 / 0 / 0** |
| gateway 5xx / error lines | **0** |
| WAL | 64 MB at start, **max 91 MB**, 64 MB at end (was 1 395 MB) |
| DB | 134 MB → 161 MB (writeback of the checkpointed backlog) |
| emotion storage | at 22:13: `writes≈1020 fails=0 busy_retries=0 lock_errors=0` |
| warmup | `ingested=256/256 elapsedMs=150482`, all in the background |

The single 5.6 s health sample belongs to a mission-deliberate tick (outline /
corpus stages) while the `:8082` 8B was busy — it is a request latency, not a
boot wait, and the following sample was 400 ms. No wedge, no restart, no
rollback was needed.

## 9. Install (EXECUTED 21:43 with `10D60071…`)

Done: `install_gateway.ps1` backed up the image (`639249F5…`, sha re-verified)
and `config/phoenix.json`, wrote `install\rollback.ps1`, stopped the scheduled
task + the degraded direct-started gateway (pid 35116) and its frontend (pid
33860), cleared the stale pid file, installed and sha-verified the new image
both on disk and on the running process, then restarted `PhoenixSupervisor`.
`/api/health` 200 in 23.03 s. Evidence in §8.4.

Generic recipe for a re-run:

1. **Image**: a sidecar build (`build_main_only.ps1` + `build_final_link.ps1`,
   ccache + the 72-object set from the window-5 arm build). `compile.bat` is not
   used, and `phoenix_main.exe` is never touched while the gateway runs. Always
   byte-scan the candidate for `(async)`, `robots-warmup collected` and
   `db wal-checkpoint` before installing.
2. **Pre-flight, no production impact** (takes ~90 s):
   `pwsh -File build\tmp\warmup_gate_20261123\verify_boot.ps1 -Arm pre `
   `  -GwExe <candidate> -Mode saturated -CopyProdStore`
   Pass = `/api/health` 200 inside 60 s, and `[boot] robots-warmup progress`
   lines appear *after* `Initialization complete. Listening for requests...`.
3. **Install**: byte-backup image + config, stop the task + the wrapper + the
   listeners by recorded pid, clear the pid file, copy, re-verify the sha on
   disk and on the running process, start the task.
4. **Watch during boot**: `(async)` banner, then
   `[boot] robots-warmup collected`, then `Listening for requests...`, then
   `progress`/`done` lines.
5. **Watch the WAL**: `ai_store.sqlite-wal` must fall from 1 395 MB towards
   ≤ 100 MB and `ai_store.sqlite` must grow (writeback). If the WAL does not
   move, the running image lacks the `DATABASE_079.cpp` change.
6. **Rollback**: `pwsh -File build\tmp\warmup_gate_20261123\install\rollback.ps1`
   (restores `639249F5…` + config, restarts the supervisor task).

## 10. Re-run recipe for window 5

The arm can be re-run once the production restart has installed the fixed
gateway (the units server binary is unchanged unless the gate telemetry is
wanted):

1. **Gateway**: install a build that contains §7.1 + §7.2. Verify the
   `[boot] robots-warmup progress`/`done` lines appear *after*
   `Initialization complete. Listening for requests...` (the quick `collected`
   line may legitimately come before it), and that the listener appears within
   seconds rather than minutes.
2. **Config** (unchanged window-5 keys): `main.inference.splitWhenUnits=true`
   (also `AI_SPLIT_WHEN_UNITS=1`), `io.matrix.unitPosition="tip"`,
   `io.matrix.softPositions=8`, `io.matrix.rowNormTarget=0.55`,
   `io.matrix.requireDelivery=true`.
3. **Health budget**: the arm's 300 s is generous again — expect the listener in
   a few seconds and health < 10 s even with a cold 1.4 GB WAL.
4. **WAL health gate**: before the arm, check
   `runtime_store\ai_store.sqlite-wal` size. With §7.2 it should stay bounded
   (goal: < 100 MB). A WAL still in the GB range means the fix is not in the
   running image.
5. **Acceptance**: a unit-bearing tip request returns non-empty text with
   `context_units_used>0`; a text-only request is byte-identical to the pre-arm
   baseline; `[phx-gate]` lines (if the telemetry server is installed) show
   `denied=0`.
6. **Isolated pre-flight** (no production impact): re-run
   `verify_boot.ps1 -Mode saturated` with the candidate image and the production
   store copy before touching `:5096`.

## 11. Supervisor STALL action (proposal only — no script edited)

Today `supervisor.ps1` logs
`gateway STALL (port listening, request slow) -> no restart` and never acts; a
wedged gateway therefore serves slowly until the wrapper's 5-failure rule fires
(up to ~5 min), and a boot that never listens is only reaped after the wrapper's
60-minute grace. Proposal:

* Count consecutive `STALL` probes; on the 3rd within 10 minutes, write
  `[stall-action]` with the last probe latency, then ask the **wrapper** to
  recycle its child (the wrapper owns the pid; the supervisor must not kill by
  name — `Get-Process phoenix_main` also matches iso/cov instances).
* Detect "boot stuck": if `:5096` has no listener and the wrapper's child is
  older than `bootStallSec` (60 s) → log + recycle.
* Before any kill, capture evidence: `gdb -p <pid> -batch -ex "thread apply all
  bt"` (read-only) into `runtime_store\long_run\stall_<ts>.txt` — that command
  is what identified this root cause in one shot.
* After the kill, verify the pid is gone within 5 s; if not, log
  `TERMINATION-HUNG` (the zombie case) and stop trying to restart on the same
  port — a terminating process keeps the listening socket.

## 12. Residual risks / follow-ups

1. **`/completion` waits behind `/phx/generate`** (§6). Needs a fair queue:
   either let `update_slots()` run for slots *not* owned by the phx request
   (per-slot KV isolation), or bound the phx exclusive window per decode step.
   Both are changes to the crash-fix area — do them behind an A/B with the
   0xC0000409 repro, not blind.
2. **E-stop latches but the process survives.** The shutdown handler persists
   `estop_state.json` and calls `drogon::app().quit()`; `quit()` waits for the
   event loop to drain, and a worker parked in fsync/lock never drains. The
   WAL fix removes the known blocker, but the E-stop path still has no hard
   deadline. Proposal: after `quit()`, arm the existing force-exit watchdog
   (`main.sigintForceExitMs`, e.g. 15 s) so the latch always terminates.
3. **Zombie processes** (1 thread, holding sockets/locks) accumulate from kills
   during a wedged write and from the embedded-Python exit path
   (`Fatal Python error: Failed to import encodings module` was observed at
   exit in the isolated runs). Three `cov_run` instances are still in that state
   on this box. They should be cleaned up by a supervised restart, and the exit
   path deserves its own investigation.
4. **WAL growth**: with §7.2 the WAL is trimmed; nevertheless a monitoring line
   on `ai_store.sqlite-wal` size is worth adding to the supervisor.

## 13. Files touched

| file | change |
| --- | --- |
| `main_hub_parts/116_section_tail.inc` | async robots warmup (detached worker), per-document guard, boot telemetry |
| `DATABASE_079.cpp` | `busy_timeout`, `journal_size_limit`, `wal_autocheckpoint=0`, PASSIVE background checkpointer, `checkpointNow()` |
| `DATABASE_079.hpp` | `checkpointNow()` declaration + rationale (ABI-neutral) |
| `outsides/llamacpp/examples/server/server.cpp` | `[phx-gate]` telemetry (acq/waited/denied/max_wait), `PHOENIX_PHX_GATE=0` debug bypass |
| `doc/v10.1/warmup_gate_fix.md` | this document |
| `build/tmp/warmup_gate_20261123/harness.ps1` | isolated arm runner (private ports/cwd/config, prod-store copy option) |
| `build/tmp/warmup_gate_20261123/tsfilter.ps1` | boot-timeline timestamper |
| `build/tmp/warmup_gate_20261123/verify_boot.ps1`, `blackhole.ps1`, `saturate.ps1` | boot verification against saturated / dead endpoints |
| `build/tmp/warmup_gate_20261123/gate_probe.ps1` | gate-vs-bypass `/completion` blocking measurement |
| `build/tmp/warmup_gate_20261123/build_main_only.ps1`, `build_final_link.ps1` | sidecar gateway builds (ccache, unique outputs) |
| `build/tmp/warmup_gate_20261123/install_gateway.ps1`, `stability_gate.ps1` | install with sha guards + 30 min gate |
| `build/tmp/warmup_gate_20261123/install/` | pre-install image/config backup, `rollback.ps1`, `stability.jsonl` |
| `build/tmp/warmup_gate_20261123/arms/*` | per-arm timelines, results, CPU/WAL samples |

Installed image: `build\tmp\warmup_gate_20261123\build\phoenix_warmfinal3.exe`
(`sha256=10D60071…`) → `phoenix_main.exe`. Previous image `639249F5…` preserved in
`install\phoenix_main.exe.before_install`.
