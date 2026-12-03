# Watchdog false positive, 2026-12-04 01:08:29 — root cause, two-layer fix, isolation evidence

Status: **source fixed, watchdog layer ACTIVE now, supervisor layer activates at the next
supervisor start** (the running supervisor keeps the old code in memory).
Scope: `build/tmp/supervisor.ps1`, its mirror `tools/supervisor_longrun.ps1`, and
`build/tmp/supervisor_watchdog.ps1`. No production process was restarted, no `compile.bat`, no git.

---

## 1. Summary

At **2026-12-04 01:08:29** the 1-minute watchdog restarted a **healthy** supervisor
(pid 19740) because its heartbeat said

```
heartbeat STALE age=137s > 120s (pid=19740 alive but not beating, loop=7347 phase=mmlu)
```

The supervisor was not dead and not wedged: it was blocked inside the MMLU evaluation,
which the script invoked **synchronously from the only thread that publishes the
heartbeat**. The restart killed the in-flight eval, killed the process, and the new
supervisor started from `$round = 0`, so `training.log` jumps from `round=7110` (01:06:04)
to `round=1` (01:09:03).

The gateway (`phoenix_main` pid 42828), the frontend (`phoenix_main` pid 36452) and the
respawn wrapper were never touched; both survived the incident and are still the same
processes started on 2026-12-01.

The incident is benign in outcome but real as a defect: a **liveness signal that shares a
thread with the work it is supposed to observe** cannot distinguish "busy" from "dead",
and a **watchdog with one fixed threshold for every phase** will eventually kill a healthy
long-running phase.

---

## 2. Incident timeline (all times local, +08:00)

| Time | Event | Evidence |
|---|---|---|
| 01:06:04 | train phase completes; supervisor switches to the `test`/MMLU phase | `supervisor.log`: `train phase complete (60 items)`; `training.log`: `round=7110` |
| ~01:06:07 | last heartbeat before the block: `loop=7347 phase=mmlu` (written immediately before the python call) | watchdog log 01:06:24 reports `age=18s phase=mmlu loop=7347` |
| ~01:06:07 → 01:08:24 | **no beat at all**: main thread blocked in `& $pythonExe ... mmlu_subset_eval.py` | heartbeat file unchanged; watchdog 01:07:24 `age=77s`, 01:08:24 `age=137s` |
| ~01:07:47 | the eval crosses the 120 s threshold | 137 s at 01:08:24 minus 120 s |
| 01:08:24 | watchdog **decides restart** (`age=137s > 120s`), writes the stale alert and `[watchdog]` line | `supervisor_watchdog.log` 01:08:24 `WARN stale: ...`; `supervisor.log` `[watchdog] heartbeat STALE ...` |
| 01:08:24 | watchdog stops the Scheduled Task (`state was Running`) → kills pid 19740 **and the python eval child** | `Stop-ScheduledTask PhoenixSupervisor (state was Running)` |
| 01:08:27 | `Start-ScheduledTask` issued; new supervisor pid 34904 | `supervisor_watchdog.log` 01:08:27 |
| 01:08:28 | new supervisor banner (old code version `v10.1-silentexit-20261130`) | `supervisor.log` pid=34904 |
| 01:08:29 | restart verified after 5 s; **the existing gateway pid 42828 is adopted, not restarted** | `restart result=verified verifiedAfterSec=5`; `boot watchdog armed pid=42828 port=5096` |
| 01:09:03 | training loop restarts: `round=1` | `training.log` |
| 01:09:24 | watchdog records recovery (`age=18s pid=34904 loop=2`) | `ALERTS/supervisor_recovered.json` |
| 01:25:46 | next MMLU score recorded — the 01:06 eval never produced a record (killed) | `mmlu_history.jsonl` jumps 00:49:13 → 01:25:46 |

Collateral check (performed during this audit):

| Process | pid | Started | Verdict |
|---|---|---|---|
| gateway `phoenix_main` | 42828 | 2026-12-01 12:44:38 | untouched (still running) |
| frontend `phoenix_main` | 36452 | 2026-12-01 12:44:47 | untouched (still running) |
| respawn wrapper | — | — | no `gateway_loop.log` lines between 01:05 and 01:12 |
| supervisor | 19740 → 34904 | 01:08:27 | killed and restarted (the only casualty) |

---

## 3. Root cause

### 3.1 Where the heartbeat was written

Pre-fix line numbers refer to the byte-identical backup
`build/tmp/maint_20261204/backup/20261204_020927/build__tmp__supervisor.ps1`.

* `Write-Heartbeat` — **lines 229-261**: serialises phase/loop/pid, writes
  `runtime_store/long_run/supervisor_heartbeat.json` via `tmp` + `Move-Item`, and exits 95
  if it cannot publish. It is the **only** heartbeat publisher.
* Call sites — **line 331** (startup), **line 836** (after health work), **line 919**
  (self-test), **line 932** (probe loop), **line 977** (top of every loop iteration),
  **line 1057** (`phase=mmlu`), **line 1061** (`phase=mmlu-done`).
* `Start-SleepHeartbeat` — **lines 262-274**: sleeps in ≤5 s slices and beats each slice.
  This is why legitimate 60 s llama boot waits never looked stale.

Every beat is therefore published by **the same thread that executes the work**. There is
no second publisher anywhere in the file: no timer, no job, no child process.

### 3.2 The exact block

```powershell
1055:  'test' {
1056:      try {
1057:          Write-Heartbeat 'mmlu'          # beat, then block
1058:          $pythonExe = Join-Path $repo 'Python314\python.exe'
1059:          $mmluScript = Join-Path $repo 'tools\mmlu_subset_eval.py'
1060:          $out = & $pythonExe $mmluScript --n $testItems 2>&1 | Out-String
1061:          Write-Heartbeat 'mmlu-done'      # only after the child exits
```

**Line 1060 is the defect.** It is a synchronous native pipeline with:

* no timeout (`&` + `| Out-String` waits for process exit and stream close),
* no heartbeat between 1057 and 1061,
* a duration set entirely by load: the eval issues **40 sequential chat completions**
  against the llama-server (`tools/mmlu_subset_eval.py`: `client.chat.completions.create`
  per question, 8 max tokens), so it queues behind the mission deliberator that the train
  phase has just started.

Measured MMLU-phase duration (train-complete → mmlu-score line) over the whole
`supervisor.log`:

| window | samples | mean | min | max | > 120 s |
|---|---|---|---|---|---|
| whole log (2026-11-08 → now) | 3787 | 95.5 s | 47 s | **554 s** | **672 (17.7 %)** |
| since heartbeat hardening (2026-11-30 21:54) | 305 | 56.2 s | 48 s | 83 s | 0 |

Two conclusions:

1. a >120 s eval is **not exotic** — it happened 672 times in this log; the 2026-12-04 run
   was at 137 s when the watchdog fired;
2. the historical maximum is 554 s, so a 900 s tolerance covers every observed run with a
   1.6× margin.

On the briefing's "~17-minute MMLU phase": this particular run was killed at **137 s**, so
the log cannot corroborate 17 min; what the log does show is that the phase is unbounded
and load-dependent. The fix removes the dependence on that number entirely (see 4.1/4.3):
under the new supervisor the eval beats every 5 s, so even a 17-minute eval keeps
`progressAgeSec < 6 s` and no threshold is approached.

### 3.3 Why the watchdog killed it

Pre-fix `build/tmp/supervisor_watchdog.ps1` had exactly one stale rule
(**lines 275-278**; the whole decide block is 262-300):

```powershell
} elseif ($hb.ageSec -gt $MaxAgeSec) {      # MaxAgeSec = 120, no phase, no busy flag
    $action = 'restart'
```

It knew the phase (`$hb.phase` was already in the heartbeat and printed in the message) but
did not use it, and the supervisor had no way to say "I am inside a long call". The
"busy but alive" state was therefore indistinguishable from "wedged".

### 3.4 Other calls that can block >120 s without a beat (same class)

| Call | Pre-fix line | Bound | Worst case with no beat |
|---|---|---|---|
| MMLU eval (`& python ... \| Out-String`) | 1060 | none | unbounded (554 s observed) |
| train branch: `/api/mission/status`, `/api/mission/report` ×N, `/api/mission/assign` ×2, `/api/cognition/autonomy/loop` | 993-1022 | 10/15/20/20 s each | ~160 s for one iteration (7 serial calls) |
| chat jobs: `/api/chat` `-TimeoutSec 90` + `Wait-Job -Timeout 30` + `Remove-Job -Force` | 1029-1045 | 90 s per job | 30 s wait + cleanup, up to ~120 s |
| `HealthCheck` → `Invoke-GdbCapture` (45 s) + `Stop-RecordedChild` (2 s) + probes (15 s) | 981, 483-529 | per step | ~60-90 s (boot sleeps do beat) |
| `Probe` / `ProbeGwTimed` (`-TimeoutSec 6/15`) | 356-390 | 6/15 s | bounded |

The MMLU call is the only **unbounded** one, which is why it produced the incident; the
others are the reason the fix is layered rather than a single timeout change.

---

## 4. The fix (two layers)

### 4.1 Layer (a) — heartbeat independent of the main loop

New in `build/tmp/supervisor.ps1` (mirrored to `tools/supervisor_longrun.ps1`):

| Piece | Lines (new file) | What it does |
|---|---|---|
| `Write-SupState` | 281-316 | atomically writes `runtime_store/long_run/supervisor_state.json` with `phase`, `busy`, `busySec`, `progressUnix`, `progressLabel`, `pid`, `loop`, `gwPort` |
| `Set-SupPhase` | 318-333 | declares the phase + **busy lease** before a potentially long call (`-Busy` / `-NotBusy`) |
| `Write-Heartbeat` | 335-396 | main-loop beat; also refreshes the shared state and publishes `busy`, `busySec`, `progressTs`, `progressAgeSec`, `writer`, `writerPid`, `mainLoop` |
| `Start-HeartbeatWriter` | 398-524 | **`Start-Job` background process** that rewrites `supervisor_heartbeat.json` every `HeartbeatEverySec` (default **5 s**, line 42) from `supervisor_state.json`; publishes `pid` = the *supervisor's* pid and `writer=background`; exits by itself if the supervisor pid disappears; a failed state read reuses the **last good state** (lines 425-451) so it can never fake `progressAge=0` |
| `Confirm-HeartbeatWriter` | 526-544 | called once per loop: restarts the writer if the job died (reads `Job.State`; `PSRemotingJob` has no `Refresh()`) |
| `Stop-HeartbeatWriter` | 546-552 | stops the job on exit (main-body `finally`, lines 1530-1533) |
| `Invoke-BoundedCommand` | 554-617 | runs one external command with a hard cap, **beating every 5 s** while it runs, kills the child at the cap |
| writer start | 688-696 | started only **after** the single-instance mutex, so a duplicate instance can never publish a beat with its own pid |

The main loop now declares its state around every risky block:

* loop top: `Confirm-HeartbeatWriter` (line 1392), clear any stale busy lease, then the
  phase beat (line 1400);
* `HealthCheck`: `Set-SupPhase -Phase 'health' -Busy` / `-NotBusy` (lines 1407-1410);
* train branch: **busy lease** for the whole rule-bookkeeping + chat block (line 1414), a
  progress beat after the mission bookkeeping (line 1454), release at the end (line 1485);
* MMLU: `Set-SupPhase -Phase 'mmlu' -Busy` (line 1495), a beat (line 1496), then
  `Invoke-BoundedCommand` (line 1500), `mmlu-done` (line 1501) and
  `finally { ... -NotBusy }` (line 1512).

**The writer cannot mask a dead main loop.** The heartbeat carries `progressAgeSec`
(age of the main loop's last `Set-SupPhase`/`Write-Heartbeat`/`Start-SleepHeartbeat`
progress) separately from `ts` (the writer's own cadence). A wedged main loop keeps
`ts` fresh while `progressAgeSec` grows — and the watchdog acts on `progressAgeSec`.

### 4.2 Layer (b) — phase-aware watchdog

`build/tmp/supervisor_watchdog.ps1`:

| Piece | Lines (new file) | What it does |
|---|---|---|
| `BusyMaxAgeSec` parameter | 54 | busy/long-phase tolerance, default **900 s** |
| `Get-Heartbeat` | 192-229 | parses the new fields (`busy`, `progressAgeSec`, `progressTs`, `writer`, …); all optional |
| `Test-LongPhase` | 231-245 | `mmlu`, `mmlu-done`, `mmlu-eval`, `test`, `eval`, `train`, `8b-boot`, `coder-boot`, `boot`, `gdb`, `stall-capture`, `recycle` → long |
| `Get-LogProgressAge` | 247-... | min age of `supervisor.log` / `training.log` mtime |
| tolerance resolution + decision | 328-410 (liveness 369-398) | see below |

Fixed thresholds:

| Phase / condition | Tolerance | Rule |
|---|---|---|
| `startup`, `idle`, `health`, `probe*`, unknown/empty | **120 s** (`MaxAgeSec`) | strict |
| `mmlu`, `test`, `eval`, `train`, `*-boot`, `gdb`, `recycle` | **900 s** (`BusyMaxAgeSec`) | busy |
| heartbeat `busy = true` (explicit lease) | **900 s** | busy |

Decision (same file, lines 369-398):

1. `pid` gone → **restart** immediately (unchanged; a dead process is not a false positive).
2. Liveness evidence = the supervisor's own progress record (`progressAgeSec`, present from
   this version) **or** the recency of `supervisor.log` / `training.log` (`logAge`).
   `live = (progressAge <= tol) OR (logAge <= tol)`; if the heartbeat has neither field
   (pre-fix supervisor in an isolated tree) `live = (beatAge <= tol)`.
   This is the "never restart while a supervisor pid exists and its log shows recent
   progress" rule, and it is also why the independent writer cannot mask a wedge: a wedged
   main loop refreshes neither signal.
3. `not live` → **restart**. The reason is `main loop NOT PROGRESSING progressAge=…` when
   the progress record is the stale one (the writer-alive wedge), otherwise
   `heartbeat STALE age=…` (the classic dead-writer / legacy case).
4. `live` but `beatAge > tol` → **alert only** (`heartbeat STALE … BUT the supervisor is
   alive … -> alert only, NO restart`): the writer is broken, the supervisor is not.
5. otherwise → **healthy**.

Restart-loop protection is unchanged: `MaxRestartsPerHour = 4`, then `BackoffSec = 1800`
suppression + `ALERTS/supervisor_restart_suppressed.json`. The single-instance mutex,
the "another live supervisor process exists" interlock and the never-touch-the-gateway
property are unchanged. New audit fields are written to the alert JSON and the `-Json`
result: `toleranceSec`, `phaseBase`, `longPhase`, `progressAgeSec`, `logAgeSec`,
`busy`, `writer`, `writerPid`.

### 4.3 Bonus: the blocking MMLU call is now bounded and polled

Replacing pre-fix line 1060 (`& $pythonExe ... | Out-String`) with
`Invoke-BoundedCommand` (new lines 1495-1512) means:

* the beat continues every 5 s **during** the eval;
* a runaway eval is killed at `EvalMaxSec` (default **900 s**) and logged
  (`mmlu eval TIMED OUT at 900s -> child killed, supervisor continues`);
* the parse contract is unchanged (`baseline mmlu subset: N/M = x.xxxx`) and the log line
  now carries `evalSec=` / `timedOut=` for post-mortems.

This is the part that removes the root cause rather than tolerating it: even an eval
longer than `BusyMaxAgeSec` can no longer produce a stale beat.

---

## 5. Isolation evidence

Harness: `build/tmp/maint_20261204/iso/tests/run_iso_tests.ps1`
Results: `build/tmp/maint_20261204/iso/results.jsonl`, log `.../iso/logs/iso_run.log`

Isolation rules used by the harness:

* supervisor copy runs with `-RepoRoot <iso repo>` (private tree under
  `build/tmp/maint_20261204/iso/repo`), a **private mutex** name,
  `-No8B -NoCoder`, and a verification-only `-SelfTest*` switch that returns before any
  `HealthCheck`/gateway call — so it never contacts ports 5096/8082/8093;
* the watchdog copy is pointed at the private run dir and at a **non-registered** task name,
  so a restart **decision** is fully exercised (`restartResult=no_task`, exit 5) while no
  Scheduled Task is ever stopped or started;
* synthetic heartbeats + a live dummy pid exercise the decision matrix deterministically;
  real supervisor processes exercise the writer/`Start-Job`/bounded-eval code paths.

Run: 2026-12-04 02:16:53 → 02:24:37, **22 PASS / 0 FAIL** (exit 0).

| ID | Scenario | Expected | Observed | Result |
|---|---|---|---|---|
| S1 | healthy legacy heartbeat `phase=loop:train`, age 5 s | exit=0 action=healthy | `exit=0 action=healthy tol=900` | PASS |
| S2 | **the exact incident shape**: `phase=mmlu`, age 137 s | exit=0 action=healthy tol=900 | `exit=0 action=healthy tol=900` | PASS |
| S3 | `phase=mmlu`, gap 600 s (within tolerance) | exit=0 action=healthy | `exit=0 action=healthy tol=900` | PASS |
| S4 | `phase=mmlu`, gap 950 s (tolerance exceeded) | exit=5 action=restart | `exit=5 action=restart restartResult=no_task tol=900` | PASS |
| S5 | idle phase, age 130 s (strict rule) | exit=5 action=restart tol=120 | `exit=5 action=restart tol=120` | PASS |
| S6 | idle phase, age 30 s | exit=0 action=healthy | `exit=0 action=healthy tol=120` | PASS |
| S7 | pid gone (dead supervisor) | exit=5 action=restart | `exit=5 action=restart reason=heartbeat pid=999999 is GONE (last beat age=6s loop=42)` | PASS |
| S8 | beat fresh (writer alive) but main loop wedged 950 s | exit=5 action=restart | `exit=5 action=restart reason=main loop NOT PROGRESSING progressAge=950s > tol=900s (pid=33300 beatAge=6s phase=mmlu busy=True logAge=n/a)` | PASS |
| S9 | beat stale 200 s, log fresh 5 s → recent-progress veto | exit=2 action=alert | `exit=2 action=alert reason=heartbeat STALE age=201s > tol=120s BUT the supervisor is alive (progressAge=200s logAge=4s within tol) -> alert only, NO restart` | PASS |
| S9b | beat stale 500 s (writer died) but progress fresh 5 s | exit=2 action=alert | `exit=2 action=alert ... progressAge=5s ... alert only, NO restart` | PASS |
| S10 | busy lease, `phase=train`, age 600 s | exit=0 action=healthy | `exit=0 action=healthy tol=900` | PASS |
| S11 | no heartbeat file + no process | exit=5 action=restart | `exit=5 action=restart` | PASS |
| R1a | heartbeat advances during a **300 s blocked call** | ≥4 distinct beats | `distinctBeats=20 maxAge=5s samples=20` | PASS |
| R1b | watchdog does NOT restart during the blocked call | action=healthy | `mid=healthy` (checked at t+35 s; the late check was skipped because the process exited on schedule — see note) | PASS |
| R1c | beats come from the independent writer | `writer=background` | `writers=background` | PASS |
| R1d | progressAge grows while the main loop is blocked | ≥100 s | `maxProgressAge=300s` (300 s of blocked main loop) | PASS |
| R1e | `Confirm-HeartbeatWriter` keeps the same writer job | churn=False | `writer job before=1 afterConfirm=1 churn=False` | PASS |
| R2 | writer beats but main loop wedged (real heartbeat) | restart, exit=5 | `writer=background progressAge=961s action=restart exit=5 reason=main loop NOT PROGRESSING progressAge=961s > tol=900s (pid=45792 beatAge=3s phase=mmlu busy=True)` | PASS |
| R2b | writer dies with the supervisor (no orphan) | writer pid dead | `writerPid=35472 aliveAfter=False` | PASS |
| R3a | heartbeat advances while the bounded eval child runs | beat increases | `beatA=2 beatB=3` | PASS |
| R3b | bounded eval returns the parseable MMLU line | matched=True | `sec=35 timedOut=False matched=True text=baseline mmlu subset: 30/40 = 0.7500` | PASS |
| R4 | overrunning eval killed at `-EvalMaxSec 12` | elapsed<60 s & timedOut=True | `elapsed=18s` (12 s cap + kill + drain) | PASS |

Notes on the two real-process cases that need care:

* **R1b**: the harness samples the heartbeat every 15 s for the whole 300 s block and runs
  the watchdog at t+35 s (progressAge ≈ 26 s, `phase=mmlu`) → `healthy`. The "late" check is
  conditional on the process still being alive; the self-test exits exactly at 300 s, so it
  was skipped (`late=n/a`). The no-restart policy at larger progress ages is covered
  deterministically by **S3** (600 s in `mmlu` → healthy) and **R2** (961 s → restart).
* **R3b**: the child is a PowerShell stand-in for the Python eval, so its progress stream
  leaks a CLIXML fragment into the captured text; the MMLU regex still matched, which is the
  property under test. Production children are `Python314\python.exe` and emit no CLIXML.
* The synthetic cases use a **live dummy pid** (so `pidAlive=true`) and a heartbeat written
  with a controlled age; the restart decisions are real decisions, executed against a
  nonexistent task name (`restartResult=no_task`, exit 5) so nothing outside the iso tree is
  touched.

How to reproduce:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File `
  build\tmp\maint_20261204\iso\tests\run_iso_tests.ps1 `
  -IsoRoot (Resolve-Path build\tmp\maint_20261204\iso).Path -BlockSeconds 300
```

---

## 6. Activation

| Layer | State after this change | When it takes effect |
|---|---|---|
| watchdog (`supervisor_watchdog.ps1`) | **live** — the scheduled task `PhoenixSupervisorWatchdog` runs the script from disk every minute, no argument change needed (thresholds are script defaults) | next 1-minute tick |
| supervisor writer + bounded eval (`supervisor.ps1`, `tools/supervisor_longrun.ps1`) | **on disk only** — the running supervisor (pid 34904) loaded the old code at 01:08:28 and keeps it until it exits | next supervisor start |

The scheduled watchdog is in fact already running the new logic against the still-running old
supervisor — same process, new thresholds, no restart:

```
2026-12-04 02:11:24 INFO healthy: heartbeat fresh age=13s <= 900s pid=34904 loop=109 phase=loop:train busy=False progressAge=n/as
2026-12-04 02:17:24 INFO healthy: heartbeat fresh age=17s <= 900s pid=34904 loop=119 phase=loop:train busy=False progressAge=n/as
```

(`progressAge=n/a` because the legacy heartbeat has no progress fields — exactly the
backward-compatibility path described above.)

Important compatibility property: the new watchdog is **safe against the currently running
old supervisor**. The old heartbeat already carries `phase`, and `Test-LongPhase` uses the
phase string alone, so `phase=mmlu` already gets 900 s today even though `busy` /
`progressAgeSec` are absent. A repeat of the exact 01:08:29 heartbeat
(`phase=mmlu age=137s`) now yields `healthy` (isolation case **S2**).

No Scheduled Task definition was modified (the watchdog action line is unchanged and takes
no tolerance argument). `compile.bat` was not run; the gateway/frontend/wrapper were not
started or stopped; nothing was committed to git.

Third-party verification commands:

```powershell
# 1. new watchdog against the LIVE supervisor, no writes, no restart
powershell -NoProfile -ExecutionPolicy Bypass -File build\tmp\supervisor_watchdog.ps1 `
  -RepoRoot (Resolve-Path .).Path -TaskName PhoenixSupervisor -DryRun -Json

# 2. production ops view (task settings + heartbeat age)
powershell -NoProfile -ExecutionPolicy Bypass -File build\tmp\supervisor_task_ops.ps1 -Action Status

# 3. after the next supervisor start: confirm the independent writer is live
Get-Content runtime_store\long_run\supervisor_heartbeat.json
#   expect "writer":"background" and "busy":true|false + "progressAgeSec"
```

---

## 7. Rollback

Backup of all three pre-change files:
`build/tmp/maint_20261204/backup/20261204_020927/`

```
build__tmp__supervisor.ps1          -> build/tmp/supervisor.ps1
tools__supervisor_longrun.ps1       -> tools/supervisor_longrun.ps1
build__tmp__supervisor_watchdog.ps1 -> build/tmp/supervisor_watchdog.ps1
```

* **Watchdog only** (revert the phase-aware logic): copy
  `build__tmp__supervisor_watchdog.ps1` back; it takes effect on the next 1-minute tick.
  Note: with the old watchdog and the NEW supervisor the heartbeat is still fresh every
  5 s, so the old 120 s rule no longer misfires on `mmlu` anyway.
* **Supervisor only**: copy `build__tmp__supervisor.ps1` back to both `supervisor.ps1` and
  `tools/supervisor_longrun.ps1` (they must stay byte-identical); it takes effect at the
  next supervisor start. Leave the new watchdog in place: it still reads old heartbeats.
* **Full rollback**: restore all three. If you also revert the watchdog, restart the
  supervisor once so the old heartbeat writer (main loop only) and old watchdog agree.
* **Partial rollback safety**: old supervisor + new watchdog and new supervisor + old
  watchdog are both supported (verified: new watchdog on the live old supervisor =
  `healthy`, section 6).

Kill switch: create `runtime_store/long_run/SUPERVISOR_STOP`; the watchdog takes no action
while it exists.

---

## 8. Residual risk

1. **During a long phase the supervisor is restarted only after 900 s of no progress.**
   This is the intended tradeoff (a false restart costs a training round; a 15-minute
   delayed recycle of a genuinely wedged process is acceptable). With the new supervisor the
   MMLU eval beats every 5 s, so this window only applies to a true main-loop wedge.
2. **The old supervisor is covered for both phases that matter.** `mmlu` and `train` are
   in the long-phase set and the phase string is already in the old heartbeat, so the
   legacy process gets 900 s in both today. What is *not* fixed for the legacy process is
   the unbounded eval itself: if its eval grows past 900 s it will still be restarted (now
   logged as `main loop NOT PROGRESSING` / `heartbeat STALE` with `tol=900`). The 554 s
   historical maximum leaves a 1.6× margin, and the new supervisor removes the issue
   entirely because the eval beats every 5 s.
3. **The independent writer is a `Start-Job` child process** (one extra `powershell.exe`,
   a few MB). If it dies, `Confirm-HeartbeatWriter` restarts it within one loop (~30 s) and
   the main loop's own beats continue; the worst case is the old beat rate, not a dead beat.
   `-NoHeartbeatWriter` is the documented escape hatch.
4. **The writer cannot distinguish "main loop blocked in a legitimate call" from "main loop
   blocked forever"** — that is exactly why `progressAgeSec` exists and why the watchdog
   keeps the 900 s progress cap. Note the corollary: any *new* unbounded call added to the
   main loop in the future must either go through `Invoke-BoundedCommand` or be wrapped in
   `Set-SupPhase -Busy`; otherwise it reintroduces this class of bug at the 900 s scale.
5. **A supervisor killed instantly (logon trigger, 72 h task limit)** is still detected by
   the `pid GONE` rule within one scheduler minute — unchanged, and the 72 h limit is
   already disabled (`doc/v10.1/supervisor_silent_exit_20261130.md`).
6. **The watchdog task description still says "default >120 s"** (cosmetic; the thresholds
   are script defaults). Not changed to avoid touching the task definition.
7. **Clock skew**: `ageSec` compares the local clock to the heartbeat's own local
   timestamp; a backwards clock jump can make the age negative (clamped to 0) or huge. The
   `pid GONE` rule and the log-progress veto bound the damage.

---

## 9. Files changed

| File | Change |
|---|---|
| `build/tmp/supervisor.ps1` | independent heartbeat writer (`Start-Job`, 5 s), shared state file, busy lease, bounded/polled MMLU call, `-NoHeartbeatWriter` / `-HeartbeatEverySec` / `-EvalMaxSec`, verification-only `-SelfTestBlockSec` / `-SelfTestAgeSec` / `-SelfTestEvalSec`; version `v10.1-fpfix-20261204` |
| `tools/supervisor_longrun.ps1` | byte-identical mirror of the above (SHA-256 verified) |
| `build/tmp/supervisor_watchdog.ps1` | phase-aware tolerance (120 s / 900 s), `Test-LongPhase`, `Get-LogProgressAge`, main-loop progress rule, recent-progress veto, richer alert/result JSON; version `v10.1-fpfix-20261204` |
| `build/tmp/maint_20261204/iso/**` | private isolation tree, harness, results (evidence only) |
| `build/tmp/maint_20261204/backup/20261204_020927/**` | pre-change copies for rollback |
| `build/tmp/maint_20261204/diffs/**` | `fc` diffs of both changed scripts |

Verified: both scripts parse under Windows PowerShell 5.1
(`[Parser]::ParseFile` → 0 errors); the isolation harness is **22 PASS / 0 FAIL**; the new
watchdog reports the live (old) supervisor as `healthy` in a dry run (no writes: heartbeat
mtime unchanged); the scheduled watchdog is already executing the new logic against that
process (section 6).
