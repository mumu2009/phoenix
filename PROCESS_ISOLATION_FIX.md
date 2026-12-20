# PROCESS ISOLATION FIX — no subsystem may interrupt an unrelated process

**Date:** 2026-12-20 (Asia/Shanghai)
**Workspace:** `E:\079\v6.0Alixander\phoenix` (full physical copy of production)
**Status:** source fix, tests and rollback prepared. **Production was NOT
restarted. No production runtime file or live process was changed by this
work.** The changed files are staged in the working tree; the running
supervisor keeps its already-loaded v10.1 code until a human restarts the
`PhoenixSupervisor` task. During handoff the parent registered the independent
`PhoenixGateway` task (State=Ready, **not started**; gateway `:5096` stayed
healthy). That closes the "supervisor restart before gateway task exists"
ownership gap; the old wrapper is still the live gateway owner until the
human handover in section 8.

**Deliverables**

| artifact | path |
|---|---|
| this report | `PROCESS_ISOLATION_FIX.md` |
| unified diff (32 files, tracked + untracked, incl. this report) | `build\tmp\process_isolation_fix_20261220\changes.patch` |
| pre-change originals + hashes | `build\tmp\process_isolation_fix_20261220\orig\` (`SHA256SUMS.txt`) |
| post-change hashes | `build\tmp\process_isolation_fix_20261220\SHA256SUMS.after.txt` |
| negative-control tests | `build\tmp\process_isolation_tests.ps1` |
| test output (**76 pass / 0 fail**) | `build\tmp\process_isolation_fix_20261220\test_results.txt` |
| rollback README | `build\tmp\process_isolation_fix_20261220\README_ROLLBACK.md` |

---

## 1. Incident and root cause

`A5-ON r1` was stopped as contaminated because it overlapped the production
bridge build (`main.cpp` 321.9 s). Two architectural defects made that overlap
dangerous, and both are fixed here:

1. **The long-run supervisor owned the production gateway.** It started
   `gateway_loop.ps1`, watched the gateway child, and could write
   `runtime_store\long_run\recycle.request` to make the wrapper recycle the
   gateway (boot watchdog / 3-stall action). Any supervisor in any line that
   reached that path could therefore recycle the production gateway. The
   supervisor also held a machine-global mutex (`Global\PhoenixLongRunSupervisor`)
   that blocked other lines' supervisors.
2. **Builds and lifecycle scripts killed by image name / shared port.**
   `compile.bat` ran `taskkill /IM phoenix_main.exe`, `/IM llama-server.exe`,
   `/IM bug_shooter.exe`; several start / benchmark tools swept
   `phoenix_main`, `llama-server`, `ollama` globally or killed whatever owned
   `:8082`. The supervisor itself killed whatever owned `:8082` / `:8093`
   before starting its managed servers. A production build or a supervisor
   restart could therefore kill A5/A1.4/B gateways and shims that merely shared
   an image name or a shared service port.

The A5 contamination is consistent with **CPU contention** from an 8-job bridge
build and **possible image-name kills**. The bridge builder itself did not call
`taskkill`, but it ran 8 normal-priority compile jobs; `compile.bat` and other
production tools did contain global image-name kills. Both classes are now
closed: the bridge build runs below normal priority with 4 jobs and defers to
the B perf window, and no production build/start/lifecycle path kills by image
name or shared port.

---

## 2. Ownership model (the rule set)

> A process may be stopped **only** when the caller holds an ownership record
> that proves this line started that exact process: same physical workspace,
> same PID **and** same start time. A listener on a port or an image name is
> evidence of another owner, never permission to kill.

Implemented in `build\tmp\phoenix_process_ownership.ps1`:

- `Get-PhoenixRepoKey(workspace)` — first 12 hex of SHA1 of the normalized
  physical path. A5, A1.4, B and production have different keys.
- `Get-PhoenixMutexName(workspace, kind)` — per-workspace mutex name
  `Global\Phoenix<Kind>_<key>` (used by the supervisor and gateway wrapper).
- `New-PhoenixOwnedRecord` / `Test-PhoenixOwnedRecord` — record
  `{workspace, role, pid, startUtc, port, exe, allowExternalExe, recordId}`;
  verification checks workspace, live PID and start time (PID-reuse guard).
  For workspace binaries the executable must be under the workspace.
- `Stop-PhoenixOwnedProcess` — stops **only** a verified record's exact PID.
  Foreign workspace, PID reuse, and missing records are refused.
- `Get-PhoenixPortOwner` / `Test-PhoenixPortFree` — **read-only** listener
  lookup; never stops anything.
- `Test-PhoenixSharedPort` / `Assert-PhoenixOwnedPort` — shared ports and any
  port below 20000 are rejected for supervisor-owned services.

### 2.1 Lines, process groups and workspaces

| line | physical workspace (process group) | unique identity | ports |
|---|---|---|---|
| production | `E:\079\v6.0Alixander\phoenix` | per-workspace mutex key; production image | gateway `5096` (rotates 5096–5299), frontend `5081` |
| A5 | its own physical copy | `phoenix_main_a5_upstream.exe`, isolated gateways | `5181` / `5183` / `5185`; shared shim read-only `8082` |
| A1.4 / code bridge | `E:\phx_rsi_code_bridge_20261220\workspace` | separate full copy; bridge shim script | shim `8097`; production `8082`/`8199` never touched |
| B / perf | B runner's workspace | cooperative B perf-window lease | own listener ports, quiet window |
| production gateway child | owned by `PhoenixGateway` task (`gateway_loop.ps1`) | wrapper owns exactly one child Process object | gateway port from `port.txt` |
| production supervisor | `PhoenixSupervisor` task | per-workspace mutex; no gateway ownership | none owned |
| shared 8B / MMLU / coder / warm ONNX / shims | external services | `8082` / `8199` / `8093` / `5118` / `8085` / `8097` | read-only health probes; never killed by supervisor |

A "process group" here is the **physical workspace line**. Windows Job Objects
are not used; ownership is explicit records + parent handles + unique
names/ports + per-workspace locks. No line may infer group membership from an
image name or a port.

### 2.2 Lifecycle ownership after this change

- **Production gateway:** its own independent service/task (`PhoenixGateway` →
  `build\tmp\gateway_loop.ps1`). The wrapper owns only its own child, replaces
  the port on every respawn, and has no external recycle channel. The only
  external stop is the human-only sentinel
  `runtime_store\long_run\gateway_owner.stop`, which makes the wrapper stop its
  own child and exit. The long-run supervisor only reads `port.txt` and probes
  `/api/health` read-only.
- **Production supervisor:** owns bounded eval children it starts, plus
  optional 8B/coder **only** with `-Own8B -8BPort N` / `-OwnCoder -CoderPort N`
  where `N >= 20000` and not a shared port. Shared `8082`/`8093` are external
  and are not managed by default.
- **Build:** `compile.bat` never stops a process. It refuses to overwrite a
  binary that a process launched from **this workspace** is running (human stops
  its own task/PID), and defers while a B perf window is held.
- **Emergency stop:** remains a human-only safety exception. The in-process
  C++ emergency stop is unchanged; gateway human stop is the sentinel above;
  the supervisor has no automatic cross-line kill.

---

## 3. What changed

### 3.1 `build\tmp\supervisor.ps1` (and the identical `tools\supervisor_longrun.ps1`)

- **Removed gateway lifecycle:** `StartGw`, `Check-Gateway`, `Request-Recycle`,
  `Invoke-BootWatchdog`, `Stop-RecordedChild`, wrapper discovery, stall probe,
  gdb stall capture and the `BootWatchdogSec` / `StallThreshold` /
  `StallWindowSec` parameters and state. The supervisor no longer starts,
  restarts, recycles or kills the gateway, and writes no `recycle.request`.
- **Read-only service discovery:** `Sync-GatewayPort` still reads `port.txt` so
  mission/chat API calls follow the independently rotated gateway port.
  `HealthCheck` only logs throttled information if the external gateway is not
  healthy.
- **Per-workspace single-instance mutex:** default name is derived from the
  repo path (`Get-PhoenixMutexName`), not `Global\PhoenixLongRunSupervisor`.
  The old global name is gone. An explicit `-MutexName` remains available for
  a rehearsal.
- **8B/coder are opt-in and owned-only:** shared `8082`/`8093` are no longer
  managed; `-No8B`/`-NoCoder` remain accepted for old task XMLs. With
  `-Own8B`/`-OwnCoder`, the port must be private (`>= 20000`), a foreign
  listener is logged and left untouched, and the started child gets an owned
  record. A failed health probe never kills/restarts a live own child; only an
  exited owned child is relaunched.
- **Bounded children:** `Invoke-BoundedCommand` records the child at launch and
  stops only that verified record on timeout (never by name/port).
- **Cooperative perf-window deferral:** the main loop pauses (heartbeat
  continues) and bridge/MMLU work defers while another line holds the B window.
- The removed gateway-control parameters are not part of the production task
  action; if any old rehearsal passes them, update that call site (the
  production task passes only `-No8B -CodeBridge -CodeBridgeWorkspace ...
  -CodeBridgeMaxItems 0`, all still accepted).

### 3.2 `build\tmp\gateway_loop.ps1` (independent gateway owner)

- Per-workspace wrapper mutex retained (`Global\PhoenixGatewayLoop_<repoKey>`).
- `recycle.request` / supervisor recycle channel removed.
- Human-only `gateway_owner.stop`: wrapper stops its own child and exits;
  sentinel is removed on clean exit.
- Child state now records `owner=gateway_loop`, repo, line key and wrapper PID.
- Child stop is only `$Proc.Kill()` on the Process object it started; no
  `Stop-Process` by name and no port-based lookup.

### 3.3 Build isolation

- **`compile.bat`:** all `taskkill /IM phoenix_main.exe|llama-server.exe|
  bug_shooter.exe` removed (including the `PHOENIX_KEEP_LLAMA` branch). A
  preflight runs `tools\build_guard.ps1` before the llama-server rebuild:
  - exit 75 = cooperative B perf window active → build deferred;
  - exit 3 = a process launched from this workspace is running → refuse, no kill;
  - exit 0 = clear.
- **`tools\build_guard.ps1`:** workspace-scoped running-process check and
  perf-window read; read-only, no kills.
- **Bridge build (`tools\code_bridge\harness\build_candidate.py`):**
  below-normal priority by default (`BRIDGE_BUILD_NORMAL_PRIORITY=1` is the
  explicit override), default 4 compile jobs, defers (exit 75) when the B perf
  window is held. `run_shortgoal_bridge.py` also checks/defer before starting.
- **`llama_server_mods` build:** no image-name kill; rebuild is a normal ninja
  step guarded by the compile preflight.
- **Warm ONNX (`tools\start_warm_onnx.ps1` / `stop_warm_onnx.ps1`):** a shared
  `5118` service is no longer killed automatically when the model changes
  (fail-open to one-shot); `stop_warm_onnx.ps1` requires a workspace ownership
  proof or an explicit human `-Force`.

### 3.4 Other lifecycle/start scripts

All now stop only processes launched from their own workspace via
`tools\stop_own_processes.ps1` (workspace path + name/allowlist):

- `start_079_oneclick.bat`, `tools\start_079_launcher.py`,
  `tools\launch_headless.py`, `tools\start_production.ps1`,
  `tools\window5_apply.ps1`;
- `tools\host_full_flow_main45.ps1`, `host_full_flow_questionaire.ps1`,
  `host_scope_soak_2h.ps1`;
- `tools\run_memory_tier_benchmark_phoenix_llamaserver.ps1`,
  `tools\run_tri_sequential.ps1`, `tools\auto_tune_phoenix_params.py`;
- `test\apis\runtest.bat`, `test\apis\run_backend_matrix.bat`,
  `test\apis\main.py` default recovery command.
- `launch_headless.py` no longer kills whatever owns `:8082` (shared service).
- `start_production.ps1 -Restart` stops only this workspace's
  `PhoenixSupervisor` task/process, never `gateway_loop` or another repo.

---

## 4. Cooperative B perf window (the only intentional global serialization)

This is a **lease/lock protocol**, not a kill or a scheduler.

- Lock file: `E:\phx_data\coord\perf_window.lock` by default; override with
  `PHOENIX_PERF_WINDOW_LOCK` or `-PerfWindowLockPath`.
- Format: JSON `schema = "phoenix.perf_window.lock.v1"` with
  `ownerLine, workspace, pid, acquiredAt, leaseSec, expiresAt, token`.
- CLI: `build\tmp\perf_window.ps1 -Action acquire|status|renew|release`
  (`-OwnerLine`, `-Workspace`, `-LeaseSec`, `-LockPath`, `-Token`,
  `-BreakStale`, `-Json`).
- Semantics:
  - `acquire` under a short-lived metadata mutex; a live owner wins, a second
    owner is denied; a dead-owner lock is reclaimed under the mutex;
  - `release` and `renew` require the acquire token + workspace, so a
    non-owner cannot delete/overwrite another line's window;
  - while the owner PID is alive the window is held even if its lease elapsed;
  - `-BreakStale` is an explicit human/operator action for an abandoned lock
    (no process is signalled);
  - builds (`build_guard`, bridge build) and the supervisor main loop,
    bridge and MMLU paths check and **defer** while the window is active;
  - the lock is never used to kill, suspend, signal or enumerate a process.
- This is the only cross-line serialization. Supervisor and watchdog mutexes
  are per-workspace; there is no global supervisor lock.

---

## 5. A5 / A1.4 isolation and the contaminated arm

- The physical-copy workspace, unique executable name, isolated ports and
  process-object stops of A5 were already correct; A5's runner stops only its
  own `Start-Process` handle.
- A1.4 uses its own full copy, its own shim (`8097`) and its own subprocess
  handles; the bridge build no longer competes at normal priority and now
  defers to the B window.
- The production-side bridge still edits only the separate full copy; it does
  not merge production or restart production.
- `A5-ON-r1.contaminated-154853` remains an excluded arm. Rerun it under a
  quiet B window after this fix is deployed. The valid `LEGACY-r1` and
  `A5-OFF-r1` results are unchanged.

---

## 6. Hot reload preserved

Feature-flag hot reload is implemented in the separate hot-reload MVP copy
(`E:\079\phoenix_hot_reload_mvp`, config fingerprint watcher + validation +
last-good fallback + generation-based readers). This change does **not** touch
that code and does not require a gateway restart to change flags. What changed
is only that builds no longer kill running images and shared services are not
killed by clients. True C++ code hot-swap remains out of scope (as before).

---

## 7. Tests and negative controls

Command (run from the workspace):

```powershell
pwsh -NoProfile -ExecutionPolicy Bypass -File build\tmp\process_isolation_tests.ps1
```

Result: **passes=76 failures=0** (`build\tmp\process_isolation_fix_20261220\test_results.txt`).

The suite uses only `%TEMP%` workspaces and its own throwaway processes; it
cleans up exact test PIDs in `finally`. It proves:

1. **Foreign PID / workspace refusal** — a record from another workspace is
   refused and that process stays alive; a mismatched start time (PID reuse) is
   refused; a missing record is refused.
2. **Positive control** — a valid own-workspace owned record is stopped.
3. **Foreign listener** — a listener on a probe port is observed read-only,
   port is reported busy, and the foreign listener stays alive. Shared `8082`
   and `8093` are rejected for owned services.
4. **Scoped stop helper** — a process whose command line names another
   workspace is not touched; the same process is stopped when scoped to its own
   workspace.
5. **B perf window** — first owner acquires; second owner denied; wrong token
   cannot release; owner PID stays alive; `build_guard` returns 75 (defer) only
   while held; owner release clears it; guard returns 0 after release.
6. **Source audit** — supervisor has no `StartGw`, `Check-Gateway`,
   `Request-Recycle`, `recycle.request`, `Get-NetTCPConnection`, `Stop-Process`,
   boot-watchdog/stall logic or global supervisor mutex literal; gateway
   wrapper has no recycle channel and only own-child stop; `compile.bat`,
   start launchers, bridge build, warm-ONNX, host/benchmark helpers and
   test/apis scripts have no global image-name kill; all changed PowerShell
   files parse.
7. Python files were byte-compiled (`py_compile`): OK.

---

## 8. Deployment path (human-authorized, NOT done in this task)

The live files are already changed in the tree, but the running
`PhoenixSupervisor` process still runs its loaded v10.1 code. **Do not restart
production as part of this task.** When activation is authorized:

1. Confirm the independent gateway owner path is present and readable:
   `build\tmp\gateway_loop.ps1` and `build\tmp\install_gateway_task.ps1`.
2. The independent gateway task is already registered by the parent
   (`PhoenixGateway`, Ready, not started). If it must be recreated:
   `powershell -NoProfile -File build\tmp\install_gateway_task.ps1 -Install`.
3. Human-stop the old `PhoenixSupervisor` task (this does **not** stop the
   gateway; the old supervisor no longer owns it once the new script is loaded;
   the currently loaded old process may still see it until stopped). Wait for
   its process to exit.
4. Hand gateway ownership to the independent task without an orphan wrapper:
   - write the human sentinel (`install_gateway_task.ps1 -Stop`), which makes
     the current wrapper stop its own child and exit;
   - start the `PhoenixGateway` task (`install_gateway_task.ps1 -Start`);
   - verify `port.txt` and `GET /api/health` on the new port.
5. Start `PhoenixSupervisor` (`Start-ScheduledTask -TaskName PhoenixSupervisor`).
   It now owns no gateway and by default owns no shared 8B/coder. The existing
   task arguments (`-No8B -CodeBridge ...`) remain valid.
6. Verify read-only: supervisor log should contain
   `ownership: gateway lifecycle=EXTERNAL ...` and no `StartGw` /
   `recycle-request`; gateway health should recover; A5/A1.4 workspaces must be
   untouched.

> Risk note: because the new files are staged in the live tree, a watchdog
> restart of `PhoenixSupervisor` before step 2/4 would load the new supervisor
> while the gateway is still owned by the currently running wrapper. The
> wrapper keeps the gateway alive, but the independent `PhoenixGateway` task
> should be installed before any intentional restart. Do not let a watchdog
> event become an unplanned cutover.

If brief gateway downtime is unacceptable, coordinate a maintenance window;
the handover above is the clean, non-orphaning path. An alternative is to wait
for a natural gateway/wrapper restart and adopt the task afterward, but the
owned handover is deterministic.

### 8.1 First-activation caveat (observed 2026-12-20)

A gateway wrapper process started **before** this fix was loaded does not
contain the `gateway_owner.stop` handler; the sentinel is only effective for a
wrapper that has loaded the new `gateway_loop.ps1`. On the first activation the
pre-fix wrapper PID 73100 ignored the sentinel, so the operator handover used
verified PIDs: stop the pre-fix wrapper, then its own gateway child (and its
frontend child if still present), remove the stale sentinel/pid file, and only
then start `PhoenixGateway`. Do not treat "sentinel written" as proof that a
pre-fix wrapper stopped. The running wrapper now supports the sentinel; this
caveat applies only to the old wrapper during cutover. `install_gateway_task.ps1
-Stop` now re-reads the wrapper/child records after the wait and exits 2 if
either PID is still alive (instead of reporting success). The failure and
success paths were tested in a temporary fixture; the isolation suite remains
76 pass / 0 fail. The activation record is in
`DEPLOYMENT_20261220_ISOLATION_HOTRELOAD.md`.

---

## 9. Rollback path

All pre-change files and hashes are in
`build\tmp\process_isolation_fix_20261220\orig\`; the exact changed-file
restore list is in `README_ROLLBACK.md`. In summary:

1. Stop the new `PhoenixSupervisor` and `PhoenixGateway` tasks (human action).
2. Restore every file listed in `README_ROLLBACK.md` (supervisor, gateway loop,
   compile/start scripts, tools, test/apis) from the matching `orig` file.
3. Remove the newly added files listed in `README_ROLLBACK.md` (ownership
   modules, guard, tests, bridge perf helper, install_gateway_task, ...).
4. Start the old `PhoenixSupervisor` task with its existing arguments. The old
   supervisor will start `gateway_loop.ps1` again and resume its previous
   gateway/8B/coder behavior. If the old gateway wrapper is not running, it is
   started by the old supervisor.
5. Verify old supervisor log banner/version and gateway health. No `git reset`,
   no production source rebuild, no production merge is needed for rollback.

Rollback itself requires a production task restart and must be a human decision;
this task did not run it.

---

## 10. Audit of remaining legacy sweep sites

Fixed in this change (all no longer kill by image name or shared port):
`build\tmp\supervisor.ps1`, `build\tmp\gateway_loop.ps1`, `compile.bat`,
`start_079_oneclick.bat`, `tools\supervisor_longrun.ps1`,
`tools\start_079_launcher.py`, `tools\start_production.ps1`,
`tools\launch_headless.py`, `tools\start_warm_onnx.ps1`,
`tools\stop_warm_onnx.ps1`, `tools\window5_apply.ps1`,
`tools\host_full_flow_main45.ps1`, `tools\host_full_flow_questionaire.ps1`,
`tools\host_scope_soak_2h.ps1`,
`tools\run_memory_tier_benchmark_phoenix_llamaserver.ps1`,
`tools\run_tri_sequential.ps1`, `tools\auto_tune_phoenix_params.py`,
`test\apis\runtest.bat`, `test\apis\run_backend_matrix.bat`,
`test\apis\main.py`, `test\prof\offline_matrix.py`, `test\prof\main.py`.

Still present but **not on the production lifecycle/build path** (flagged for
follow-up; not executed by this task):

- historical experiment copies under `build\tmp\*\backup`, `build\tmp\*\iso`
  and other archived `build\tmp` rollout directories (old vulnerable copies,
  not active tasks);
- research-only helpers that stop their own uniquely named benchmark image or
  own Process object (for example `phoenix_rel`, `phoenix_a1`); these are not
  part of the production supervisor/gateway/build path.

Do not run the remaining legacy archived helpers concurrently with A5, A1.4 or
a B window until they are migrated to `tools\stop_own_processes.ps1`.

---

## 11. Evidence / verification commands

```powershell
# 1) tests (no production traffic)
pwsh -NoProfile -ExecutionPolicy Bypass -File build\tmp\process_isolation_tests.ps1

# 2) confirm supervisor no longer owns gateway / no port/image kills
Select-String -Path build\tmp\supervisor.ps1 -Pattern 'StartGw|Check-Gateway|Request-Recycle|recycle\.request|Get-NetTCPConnection|Stop-Process'
# expect no matches (comments may mention the removed concepts)

# 3) confirm build has no image kill
Select-String -Path compile.bat -Pattern 'taskkill'
# expect only explanatory REM lines

# 4) read-only perf window status
pwsh -NoProfile -File build\tmp\perf_window.ps1 -Action status
```

No production process was restarted by this task, no 8B was started, and no
A/B evaluation was run. The only scheduled-task change in the handoff is the
parent registering `PhoenixGateway` (Ready, not started); gateway `:5096` stayed
healthy throughout.
