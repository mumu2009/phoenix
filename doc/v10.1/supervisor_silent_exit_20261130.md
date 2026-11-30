# Supervisor silent exit (2026-11-30 14:12:37) — diagnosis, hardening, watchdog

**Date:** 2026-11-30 · **Version:** v10.1 · **Incident:** Phoenix supervisor process died with no
WER / no Application-System error / no `fatal_runtime` line; gateway and wrapper stayed alive
orphaned; the training loop stalled at round 7874 for ~7 h 23 min until the 21:27 maintenance
restart.

**Status:** root cause **confirmed** (Scheduled-Task `ExecutionTimeLimit`, not a script bug).
Source hardening implemented and verified against isolated copies. Task configuration and the
heartbeat watchdog were applied **without stopping the running supervisor**
(pid 44476, started 21:27:24) — that survival was verified before and after the change. The
gateway (30740, `:5096`), frontend (42276, `:5081`) and wrapper (31944) were not touched. No
`compile.bat`, no git commit.

---

## 0. TL;DR

| Item | Result |
|---|---|
| Root cause | The supervisor task ran with the **default task `ExecutionTimeLimit = PT72H`**. A supervisor task run started 2026-11-27 **14:12:12** (`PhoenixLongRun` LastRunTime; the script banner in `supervisor.log` is 14:12:37) and was **terminated at its 72 h deadline 2026-11-30 14:12:12 (+≤30 s engine lag)** — inside the 40 s gap between training beats 14:12:18 (round **7874**) and ~14:12:58. The task's last result is **`0x41306` = `SCHED_S_TASK_TERMINATED`**, i.e. the engine ended it. |
| Why silent | Task Scheduler kills a timed-out task at the process level (`TerminateProcess`): no WER, no `Application`/`System` event, no .NET/console output. `Microsoft-Windows-TaskScheduler/Operational` was **disabled** on this host (`enabled: false`), so even the "task terminated: time limit" record was never written. The old script had no `trap` and no exit handler, so it could not log its own death. |
| Not the cause | The 14:04:02 `mmlu` line is a red herring: the MMLU phase finished (14:03:13→14:04:02) and training resumed — `training.log` kept going to 14:12:18. No log rotation, no probe burst, no network action at 14:12. |
| Secondary silent paths | Found and closed anyway: unguarded bootstrap (`Set-Location`/`Resolve-Path`/`New-Item` before any log), the mutex duplicate path (`Write-Host` only, exit 0), `Log` itself throwing from inside the only `catch`, unguarded `ConvertTo-Json`/`Move-Item`/`Start-Process`/`Get-Item` (TOCTOU), and no top-level `trap`. See §1.4. |
| Hardening | top-level `trap` + main `try/catch` → `supervisor.err.log` (type, message, script stack, position) + `supervisor.log`, then **exit 90/91/95**; `supervisor_heartbeat.json` rewritten every loop and inside every long wait; startup banner; fragile calls individually guarded. `supervisor.ps1` +497/−99 lines, mirrored byte-identically to `tools/supervisor_longrun.ps1`. |
| Task config (applied) | `ExecutionTimeLimit=PT0S` (no limit), `RestartCount=3`, `RestartInterval=PT1M`, `StartWhenAvailable=true`, battery stops off, TaskScheduler operational log enabled. Applied to the live task; **pid 44476 survived** (verified). |
| Watchdog (installed) | `PhoenixSupervisorWatchdog` scheduled task, one check per minute: fresh heartbeat (<120 s) → no action; recorded pid gone **or** beat older than 120 s → `ALERTS/supervisor_stale.json` + `supervisor.log` line + restart of the supervisor task only. Crash-loop guard: ≤4 restarts/h, then a 30-min backoff. |
| Isolation evidence | fatal error → logged + **exit 90**; heartbeat advances; killed process → watchdog restarted it in **8 s** (manual) / **38 s** (through the 1-min task); 3 consecutive healthy checks → **no restart loop**; wedged (alive-but-stale) → restarted; crash-loop guard → suppressed (exit 4); `STOP` sentinel → skip (exit 0); settings change on a **running** task → process survived. |
| Watchdog safe now? | **Yes — installed and running, and it is a deliberate no-op today.** The pre-hardening supervisor publishes no heartbeat, so the watchdog detects `legacy_no_heartbeat`, logs it and takes **no action**. It becomes fully active on the next supervisor start (the hardened script publishes a heartbeat within ~2 s). |

One-line answer: **the supervisor was not crashed by its code — the Scheduled Task's 72-hour
execution limit terminated it; the fix is `ExecutionTimeLimit=PT0S` + restart-on-failure + a
heartbeat watchdog, and the watchdog is safe to run now because it cannot touch the legacy
supervisor.**

---

## 1. Diagnosis

### 1.1 The exact arithmetic

| Timestamp | Source | Value |
|---|---|---|
| 2026-11-27 14:12:12 | task record — `PhoenixLongRun` `LastRunTime` | task run start |
| 2026-11-27 14:12:37 | `supervisor.log` — `quantity-based supervisor starting` | script banner (same run; startup takes ~25 s under GPU boot load) |
| 2026-11-30 14:03:13 | `supervisor.log` — `train phase complete (60 items)` | last supervised train phase |
| 2026-11-30 14:04:02 | `supervisor.log` — `mmlu baseline mmlu subset: 17/40 = 0.4250` | last line of the old run |
| 2026-11-30 14:12:12 | start + 72 h | task deadline |
| 2026-11-30 14:12:18 | `training.log` — `phase=train round=7874` | last work beat |
| 2026-11-30 14:12:12 + | `PhoenixLongRun` `LastTaskResult = 0x41306` (`SCHED_S_TASK_TERMINATED`) | **termination recorded by the task engine** |
| 2026-11-30 21:27:26 | `supervisor.log` — `quantity-based supervisor starting` | manual restart |

```
start 2026-11-27 14:12:12 + 72:00:00 = 2026-11-30 14:12:12
last training beat 14:12:18  → next beat expected ≈ 14:12:58 (40 s cadence)
task result 0x41306 (terminated) on the run that started 11-27 14:12:12
```

Two supervisor tasks exist on this host and both point at the same script: `PhoenixSupervisor`
(running) and `PhoenixLongRun` (duplicate, logon trigger). Post-hoc it is not possible to say which
one owned the 14:12:37 process (`PhoenixSupervisor`'s last result was overwritten by the 21:27
restart, and the Task Scheduler operational log was disabled), but it does not matter for the
diagnosis: **both carried `ExecutionTimeLimit=PT72H` and `RestartCount=0`**, and **both are fixed**
now (§3.1). A mutex makes a second supervisor runner a no-op, so the duplicate start only cost a
silent `Write-Host` exit (now logged).

The task's own settings at the time (from `schtasks /Query /V`):

```
Stop Task If Runs X Hours and X Mins: 72:00:00      ← default PT72H, no explicit XML element
RestartCount                        : 0             ← no restart on failure
RestartInterval                     :
StartWhenAvailable                  : False
DisallowStartIfOnBatteries / StopIfGoingOnBatteries : True
```

The task was registered on 2026-11-21 22:19 and every earlier run in `supervisor.log` (11-21 → 11-27)
was shorter than 72 h, so this was the first run to reach the cap. The run started ~40 min after the
2026-11-27 13:32:21 boot (an ordinary start after that reboot, not a maintenance action).

### 1.2 Why nothing recorded the death

| Check | Result |
|---|---|
| WER (`ReportArchive` / `ReportQueue`) | no `powershell.exe` report in the window |
| `System` log 13:50–14:40 | **zero** events |
| `Application` log 13:50–21:30, level Error | only unrelated MariaDB / AweSun / Defrag entries — no PowerShell / .NET crash |
| `Microsoft-Windows-TaskScheduler/Operational` | `enabled: false` — the "task terminated (time limit)" event never existed |
| old script fatal paths | none: `supervisor.log`/`training.log` end mid-loop, `supervisor.err.log` did not exist, no `fatal_runtime` file anywhere in the tree |
| children after the death | wrapper 14980 and gateway 23536 stayed alive (`supervisor.log` at 21:27:30: `gateway port DOWN pid=23536 ageSec=285159` = 79.2 h old) — a process-level kill of the supervisor does not touch its detached children |

`TerminateProcess` (what the task engine uses for a timed-out task) produces none of the above:
PowerShell never runs a `finally`/exit path, so **no script-level mitigation can log this kill** —
only an external heartbeat/watchdog can.

### 1.3 Why the 14:04 MMLU line is not the exit point

* The `test` phase ran 14:03:13 → 14:04:02, wrote the score to `mmlu_history.jsonl`, logged
  `mmlu 17/40`, and then fell back to `train` (`$phase = 'train'`).
* `training.log` continues afterwards: `14:10:50 round=7872`, `14:11:32 round=7873`,
  `14:12:18 round=7874` — so the supervisor was **alive and doing missions until 14:12:18**.
* Nothing periodic happens at 14:12: the script has no log rotation (only `autonomy_state.json`
  rotation above 100 MB, last checked by `Get-Item`), the health probe runs every 5 items, and the
  `mmlu` phase is ~20 min earlier.
* The 14:04:02 line is simply the last line written to **`supervisor.log`**; the train phase writes
  to `training.log`, which is why the supervisor log appears to stop 8.5 min "early".

### 1.4 Secondary silent-exit paths found in the pre-fix script

These did not cause this incident, but each could have produced the same "no log line" outcome.
Line numbers are from the pre-fix file (`build/tmp/supervisor.pre_silent_exit_fix.ps1.bak`).

| Pre-fix lines | Path | Why silent | Fixed by |
|---|---|---|---|
| 43–48 | `Set-Location (Resolve-Path …)` at startup | terminating error **before** `$supLog` exists; the hidden window swallows stderr | bootstrap `try/catch` → exit **91** on stderr |
| 56 | `New-Item … $runDir` | same (terminating cmdlet error, no log destination yet) | guarded → exit **91** |
| 83–87 | mutex duplicate → `Write-Host …; exit 0` | hidden window: operator sees nothing; a duplicate task silently "succeeds" | logged to `supervisor.log`, exit 0 (deliberately non-zero-free so the task does not restart) |
| 90–92 | `Log` = bare `Add-Content` | `Log` is the recovery path of the **only** `catch` (line 685); if it throws (file lock/disk), the exception escapes the loop **without any line** | `Log` never throws (3 retries → `File.AppendAllText` → stderr) |
| 98–114 | `Add-Type` P/Invoke helper | already caught, but the catch called `Log` (see above) | unchanged, now safe |
| 183–198 | `ConvertFrom-Json` / `Select-String` in `Read-WrapperChild` | empty `catch {}` — a corrupt `gateway_child.json` silently disabled the boot-watchdog path | throttled explicit log |
| 264–267 | `Request-Recycle` `ConvertTo-Json`/`Set-Content`/`Move-Item` | terminating IO error inside `Check-Gateway`, only the generic loop catch | guarded, explicit log, returns `$false` |
| 402, 428 | `Get-NetTCPConnection`/`Stop-Process` in `Start8B`/`StartCoder` | terminating `CommandNotFound` / access error | guarded + throttled log |
| 411, 429 | `Start-Process llama-server.exe` | missing exe/redirect file throws out of `HealthCheck` | guarded, logs `start FAILED`, loop continues |
| 514 | `(Get-Item $st).Length` | TOCTOU: file deleted between `Test-Path` and `Get-Item` | guarded + throttled log |
| 520–536, 592 | `Get-PhoenixAuthHeaders` (dot-sourced helper) | `New-Object HMAC`/config parse can throw; called outside the loop at startup | `AuthHeaders` wrapper: never throws, fail-closed `@{}` |
| whole file | no top-level `trap` | the loop `catch` only covers the loop body; startup, `catch`-handler errors and `throw` from nested code escaped | top-level `trap` + main `try/catch` → `Write-FatalRecord` → exit **90** |

---

## 2. Hardening (source only, no restart)

Changed files:

| File | Change | SHA-256 |
|---|---|---|
| `build/tmp/supervisor.ps1` | hardened (see below) | `5077102706ACBB71E1DF21D814F4995BC8FC17586920247BAD2D80D1E4DDD728` |
| `tools/supervisor_longrun.ps1` | byte-identical mirror (drift removed; it was still on the retired `local-verify` token) | same |
| `build/tmp/supervisor_watchdog.ps1` | **new** heartbeat watchdog | — |
| `build/tmp/supervisor_task_ops.ps1` | **new** task config / watchdog install / rollback | — |
| `build/tmp/supervisor.pre_silent_exit_fix.ps1.bak` | pre-fix copy (rollback) | — |

Diff: **+497 −99** lines (688 → 1086).

### 2.1 Exit-code taxonomy

| Code | Meaning | Where |
|---|---|---|
| 0 | clean stop / duplicate instance (mutex held) | startup |
| 90 | unhandled **terminating error** (trap or final `catch`) | any runtime path |
| 91 | bootstrap failure (repo/run-dir unresolvable — no log destination) | before logging |
| 95 | heartbeat cannot be published (broken runtime dir) | `Write-Heartbeat` |

### 2.2 Top-level trap + final catch (lines 223, 1081–1086)

```powershell
trap {
    Write-FatalRecord -ErrorRecord $_ -Origin 'trap' -Code 90
    exit 90
}
...
} catch {
    Write-FatalRecord -ErrorRecord $_ -Origin 'main' -Code 90
    exit 90
}
```

`Write-FatalRecord` writes three artefacts: a one-liner + position in `supervisor.log`, a full block
(exception type, message, category, `ScriptStackTrace`, `InvocationInfo.PositionMessage`, cmdline) in
**`supervisor.err.log`**, and `supervisor_fatal.json` / `supervisor.exit.json` for the watchdog and
post-mortems.

### 2.3 Heartbeat (lines 229–277)

`runtime_store/long_run/supervisor_heartbeat.json`, atomic (`*.tmp` + `Move-Item`):

```json
{"schema":"phoenix.supervisor.heartbeat.v1","ts":"2026-11-30T21:38:40.5390554+08:00",
 "tsUnix":1796045920,"pid":11388,"loop":3,"phase":"probe-idle","beat":12,
 "startedAt":"2026-11-30T21:38:23.7718904+08:00","uptimeSec":17,
 "version":"v10.1-silentexit-20261130","gwPort":5987,"logCount":9}
```

Written: at startup (only **after** the mutex, so a duplicate can never publish a foreign pid), at the
top of every loop, after every `HealthCheck`, before/after the MMLU child, and every ≤5 s inside
`Start-SleepHeartbeat` — so a legitimate 60 s llama-server boot, 45 s gdb capture or 50 s MMLU run
never looks stale.

### 2.4 Startup banner (line 302)

Records `version`, `pid`, PowerShell version, repo, `$PSCommandPath`, the **full command line**,
heartbeat/log paths, and the effective switches. This is the durable "who started what" record that
Task Scheduler could not provide.

### 2.5 Guarded calls

`Set-Location`/`Resolve-Path`/`New-Item` (bootstrap), mutex creation, `. phoenix_ops_auth.ps1`,
`Get-PhoenixAuthHeaders` (new `AuthHeaders`), `Get-NetTCPConnection` (`GwPortUp`, `Start8B`,
`StartCoder`), `Get-CimInstance`, `ConvertFrom-Json` (`Read-WrapperChild`), `Get-Item` rotation,
`Request-Recycle` JSON/Move-Item, `Invoke-GdbCapture` (job + file write), `Start-Process`
(8B/coder/wrapper), `Start-Job`/`Wait-Job`/`Remove-Job`, `Add-Content` to `training.log`/`mmlu_history`,
and the MMLU child invocation. Per-loop failures use `LogThrottled` (10 min per key) so a corrupt
input cannot flood the log.

### 2.6 Safety detail worth calling out

The startup heartbeat is published **after** the single-instance guard. During development the
heartbeat was momentarily written before it; a duplicate instance would then have replaced the live
heartbeat with its own (soon dead) pid and the watchdog could have restarted a healthy supervisor.
Regression-tested: a second instance exits 0, logs
`another supervisor instance holds mutex … -> exit 0, nothing touched`, and the heartbeat pid is
unchanged.

---

## 3. Task configuration + watchdog

### 3.1 Applied to the live task (verified non-disruptive)

`build/tmp/supervisor_task_ops.ps1 -Action Configure`:

| Setting | Before | After |
|---|---|---|
| `ExecutionTimeLimit` | `PT72H` | **`PT0S`** (no limit) |
| `RestartCount` | `0` | **`3`** |
| `RestartInterval` | — | **`PT1M`** |
| `StartWhenAvailable` | `False` | `True` |
| `DisallowStartIfOnBatteries` / `StopIfGoingOnBatteries` | `True` / `True` | `False` / `False` |
| TaskScheduler/Operational log | disabled | enabled |

The change is a **definition-only** `Set-ScheduledTask`; the running instance was not stopped:

```
21:40:37 RUNNING SUPERVISOR pid=44476 SURVIVED the settings change (startTime=2026/11/30 21:27:24)
```

Task XML backup (rollback): `runtime_store/long_run/task_backup/PhoenixSupervisor_20261130_214033.xml`.

The duplicate `PhoenixLongRun` task (same script, `Ready`, not running) received the same settings;
its backup is `runtime_store/long_run/task_backup/PhoenixLongRun_20261130_214909.xml`. Its previous
result was `0x41306` (`SCHED_S_TASK_TERMINATED`) on the run that started 2026-11-27 14:12:12 — the
task-engine record of the incident.

> The 72 h deadline of the *current* run was armed when it started. Treat
> **2026-12-03 21:27:24** as its possible kill point: restart-on-failure (3× / 1 min) and the
> watchdog both recover it, and the recovered process runs the hardened script (no limit).

### 3.2 Watchdog task

`PhoenixSupervisorWatchdog` (registered, 1-minute repetition, `IgnoreNew`, 5-min per-run limit):

```
powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden
  -File "…\build\tmp\supervisor_watchdog.ps1" -RepoRoot "…\phoenix" -TaskName "PhoenixSupervisor"
```

It is short-lived (a few seconds per run), so it is not another silent long-running process; if one
invocation dies, the next minute re-launches it.

### 3.3 Decision logic

| Heartbeat | Recorded pid | Age | Action |
|---|---|---|---|
| missing | — | — | a live supervisor process for **this repo** → `legacy_no_heartbeat`, **no action** (rollout safety); none and the task started <180 s ago → `grace`; none otherwise → restart |
| present | gone | any | **restart** (a killed process is detected on the next check, ≤60 s) |
| present | alive | > 120 s | **restart** (wedged supervisor: `Stop-ScheduledTask` then `Start-ScheduledTask`) |
| present | alive | ≤ 120 s | `healthy`, no action (existing stale alert → cleared + `supervisor_recovered.json`) |
| present but unparsable | — | — | `alert` only (never restart on ambiguous evidence) |

Restart-loop guard: at most **4 restarts per hour**, then a **30-min** backoff and
`ALERTS/supervisor_restart_suppressed.json`. `runtime_store/long_run/SUPERVISOR_STOP` disables it.

Safety interlocks (added after a bug was caught in the *pre-activation* production dry-run): the
process list is counted with `@(...)` (a single `CimInstance` is unwrapped and `.Count` is `$null`,
which made a live supervisor look absent — the dry-run said `restart` while listing pid 44476), and a
restart is refused whenever another live supervisor process exists for the repo.

### 3.4 Alert artefacts (all under `runtime_store/long_run/ALERTS/`)

| File | When |
|---|---|
| `supervisor_stale.json` | beat stale or recorded pid gone (includes task info, pid list, last `supervisor_fatal.json`) |
| `supervisor_recovered.json` | first healthy check after a stale alert |
| `supervisor_no_heartbeat.json` | pre-hardening supervisor / startup race (no action) |
| `supervisor_restart_suppressed.json` | crash-loop guard tripped |

Every stale/recovery event is **also appended to `supervisor.log`** with a `[watchdog]` prefix, and
every check outcome goes to `supervisor_watchdog.log` (rotated at 2 MB).

---

## 4. Isolated verification

Isolated root: `build/tmp/silent_exit_20261130/` (own repo copy, own `runtime_store`, ports 5987/5988,
distinct mutex, `-No8B -NoCoder`; isolated Scheduled Task `PhoenixSupervisorIsoTest`, removed after the
tests). Evidence: `build/tmp/silent_exit_20261130/evidence/`.

| # | Test | Result | Evidence |
|---|---|---|---|
| T1 | unguarded terminating error from a **nested function** (`.NET ReadAllText` on a missing file) | logged, **exit 90**; `supervisor.err.log` has type/message/position + `at Invoke-SelfTestFatal … line 915` / `at <ScriptBlock> … line 921`; `supervisor_fatal.json` written | `evidence/final_supervisor.err.log`, `evidence/final_supervisor.log` |
| T2 | heartbeat progression | `loop` and `beat` advance every ≤5 s; `pid`/`ts`/`version` correct | heartbeat dumps; `iso_supervisor.log` |
| T3 | watchdog on healthy supervisor | `action=healthy`, exit 0, no alert file, no restart | `iso_supervisor_watchdog.log` 21:40:26/21:41:24/21:42:24/21:43:24 |
| T4 | **kill** the process, watchdog through the 1-min task | restarted; **38 s** after the kill (next scheduler minute), new pid verified in 2 s; `supervisor_stale.json` + `[watchdog]` line written | `iso_alerts/supervisor_stale.json`, `iso_supervisor.log` |
| T5 | wedged: heartbeat alive-but-301 s stale | `Stop-ScheduledTask` + `Start-ScheduledTask`; new pid 38824 started 7 s later | `iso_hang_watchdog_supervisor.log` |
| T6 | crash-loop guard (1 restart already in the hour, max 1) | `alert_restart_suppressed`, **exit 4**, no restart, suppressed alert written | `iso_alerts/supervisor_restart_suppressed.json` |
| T7 | `SUPERVISOR_STOP` sentinel | `skip`, exit 0 | — |
| T8 | duplicate instance while healthy | exit 0, logged, heartbeat pid unchanged | `iso_supervisor.log` |
| T9 | **healthy, no restart loop** | 10 samples over 3.5 min: same pid 21940, `loop` 9→39, 3 healthy checks, one recorded restart only from the T4 test | `evidence/no_restart_loop.txt` |
| T10 | `Set-ScheduledTask` on a **running** task | running pid survived, heartbeat continued; settings took effect | §3.1 output |
| T11 | final-code regression (dead pid → restart) | `restartResult=verified` in 2 s, total **8 s** from kill, exit 3 | 21:47:51 watchdog log |

---

## 5. Activation

**Already active:** task settings, TaskScheduler logging, watchdog task.

**Not active yet — the hardened script.** PowerShell compiles the `.ps1` at launch; editing the file
does not change the process already running in memory (pid 44476 still runs the old code and writes
no heartbeat). Choose one:

1. **Natural** — the next supervisor start (task logon trigger / failure restart / watchdog restart)
   loads the hardened script automatically. Nothing else to do.
2. **Maintenance window (recommended before 2026-12-03 21:27)** — restart **only the supervisor**,
   which does not touch the gateway/frontend/wrapper:
   ```powershell
   Stop-ScheduledTask  -TaskName PhoenixSupervisor
   Start-ScheduledTask -TaskName PhoenixSupervisor
   ```
3. **If it is killed** — restart-on-failure (3×/1 min) and the watchdog both bring it back; the new
   process is hardened.

Post-activation checks (within 2 min):

```powershell
Get-Content .\runtime_store\long_run\supervisor_heartbeat.json      # ts within 120 s, pid = running supervisor
Get-Content .\runtime_store\long_run\supervisor_watchdog.log -Tail 5 # "healthy: heartbeat fresh …"
Test-Path   .\runtime_store\long_run\ALERTS\supervisor_no_heartbeat.json  # should become False
Select-String -Path .\runtime_store\long_run\supervisor.log -Pattern 'v10.1-silentexit|heartbeat published'
```

Expected on the first start: banner with `version=v10.1-silentexit-20261130`, `heartbeat published
pid=…`, `single-instance mutex acquired …`; the watchdog clears the no-heartbeat alert and logs
`healthy`.

---

## 6. Rollback

```powershell
# 1) task definition (restores PT72H/RestartCount=0 and removes the watchdog)
powershell -NoProfile -File .\build\tmp\supervisor_task_ops.ps1 -Action Rollback -RepoRoot . -SupervisorTaskName PhoenixSupervisor
powershell -NoProfile -File .\build\tmp\supervisor_task_ops.ps1 -Action Rollback -RepoRoot . -SupervisorTaskName PhoenixLongRun

# 2) source (only if the hardened script itself misbehaves)
Copy-Item .\build\tmp\supervisor.pre_silent_exit_fix.ps1.bak .\build\tmp\supervisor.ps1 -Force
Remove-Item .\runtime_store\long_run\supervisor_heartbeat.json -Force
# 3) restart the supervisor task at the next maintenance window
```

Notes: the backup XML restores the exact old settings (including the 72 h cap); removing the
heartbeat is what makes the watchdog treat a reverted process as `legacy_no_heartbeat` (no action)
again. `supervisor.err.log`, `supervisor_fatal.json`, `supervisor.exit.json`, `ALERTS/` and
`task_backup/` are diagnostics and can be deleted safely.

---

## 7. Residual risks / notes

* **Heartbeat = liveness, not health.** A supervisor that is alive but stuck in a slow call still
  beats; that is intentional (no false restarts). The gateway has its own boot watchdog / STALL
  logic.
* **Ambiguous heartbeat** (unparsable `ts`) → alert only, never restart; an operator must look.
* **CIM dependency**: if `Get-CimInstance` fails, the watchdog logs and cannot confirm kills; the
  recorded-heartbeat pid check still works.
* **Two restarters**: Task Scheduler `RestartCount=3` and the watchdog can both restart; they are
  serialized by `MultipleInstancesPolicy=IgnoreNew` and the supervisor's single-instance mutex, so a
  race costs at most one no-op start.
* **Kill latency**: detection is ≤60 s after a kill (one scheduler minute) or immediately after the
  120 s staleness threshold for a hang. The isolated kill test measured 38 s end-to-end.
* **Gateway status endpoint (note only, not implemented)**: `GET /api/status` could expose
  `supervisorHeartbeatAgeSec`, `supervisorLoop`, and the last `supervisor_stale` alert so the UI/ops
  can see supervisor liveness without reading the filesystem. The health route (`/api/health`)
  should stay supervisor-agnostic.
* **Forensics**: `Microsoft-Windows-TaskScheduler/Operational` is now enabled, so a future
  time-limit/stop/terminate is recorded (event id 111/102 etc.).

---

## 8. Appendix — files and artefacts

| Path | Purpose |
|---|---|
| `build/tmp/supervisor.ps1` | hardened supervisor (live task action) |
| `tools/supervisor_longrun.ps1` | byte-identical mirror |
| `build/tmp/supervisor.pre_silent_exit_fix.ps1.bak` | pre-fix source (rollback) |
| `build/tmp/supervisor_watchdog.ps1` | heartbeat watchdog |
| `build/tmp/supervisor_task_ops.ps1` | `Status` / `Configure` / `InstallWatchdog` / `RemoveWatchdog` / `Rollback` / `WatchdogDryRun` |
| `runtime_store/long_run/supervisor_heartbeat.json` | liveness (written by the hardened script) |
| `runtime_store/long_run/supervisor.err.log` | fatal exception + stack |
| `runtime_store/long_run/supervisor_fatal.json`, `supervisor.exit.json` | machine-readable last fatal/exit |
| `runtime_store/long_run/supervisor_watchdog.log` | one line per watchdog check |
| `runtime_store/long_run/ALERTS/*.json` | stale / recovered / no-heartbeat / suppressed |
| `runtime_store/long_run/task_backup/PhoenixSupervisor_20261130_214033.xml` | task XML before the change |
| `build/tmp/silent_exit_20261130/` | isolated test root (`evidence/` has the raw logs) |
