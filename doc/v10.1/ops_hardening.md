# v10.1 ops hardening: supervisor, wrapper, E-stop deadline, :8082 death log

**Status:** implemented source/ops-side on 2026-11-23, verified in isolation,
**NOT installed and NOT activated in production**. No `compile.bat`, no image
install, no scheduled-task restart, no git commit, no production process
signalled or restarted. The production gateway (pid **32168**, sha `10D60071…`)
stayed up on `:5096` for the whole workstream; `:8082` pid 13148, `:8093` pid
30268 and `:8100` pid 24812 were untouched.

**Scope:** the four items from `doc/v10.1/warmup_gate_fix.md` §11/§12:

1. supervisor STALL action (3 consecutive STALL probes within 10 min ⇒ wrapper
   recycles its own child) + boot watchdog (no listener 300 s after
   `gateway started pid=<pid>` ⇒ gdb capture + recycle);
2. wrapper: 60-minute never-healthy grace → 300 s boot watchdog, log the child
   exit code, rotate ports, never name-sweep;
3. C++ E-stop hard deadline (`_Exit(130)` if workers are parked in fsync);
4. parent-side `8B gone` log with the child exit code when `:8082` dies without
   a crash line (existing restart path preserved).

Single-probe-no-restart is preserved and proven: the 2026-11-21 lesson
(one slow probe must never restart a healthy gateway) is case 02 below.

---

## 1. What changed, item by item

### 1.1 Supervisor (`build\tmp\supervisor.ps1` + identical tracked copy `tools\supervisor_longrun.ps1`)

All defaults are production values; the only new CLI knobs are for isolated
rehearsal (`-RepoRoot`, `-ProbeEverySec`, `-No8B`, `-NoCoder`, `-LogHealthy`,
`-MutexName`, `-SelfTest8B`). The scheduled task still invokes
`-File …\supervisor.ps1` with no arguments, so production behaviour is the
default path.

* **Recycle channel.** The supervisor never kills the gateway. It writes
  `runtime_store\long_run\recycle.request` (JSON, written to a `.tmp` then
  `Move-Item -Force`) and the wrapper — which owns the child — recycles its own
  pid. Request fields: `schema, reason, requestedAt, requestedBy, targetPid,
  gatewayPort, detail`. `Request-Recycle` refuses to write if `targetPid` is
  already gone, so a request cannot kill a successor child.
* **STALL action (item 1a).** `Check-Gateway` measures each probe
  (`ProbeGwTimed`: ok + latency). Port listening + failed request = STALL:
  `gateway STALL (port listening, request slow) -> no restart (consecutive=n/3
  windowSec=… latencyMs=… pid=…)`. Only when `n >= 3` **and** the 3 probes are
  inside `StallWindowSec` (600 s) does it capture a gdb stack and write a
  `stall-action` recycle request. The counter resets on a successful probe, on
  a >10 min window, and after an action. A repeated action for the same child
  pid is suppressed (`[stall-action] suppressed: … pid=`) — **one recycle per
  3-stall episode**.
* **Boot watchdog (item 1b).** The wrapper publishes its child in
  `runtime_store\long_run\gateway_child.json` (`pid, bornUtc, port, wrapperPid,
  exe, bootWatchdogSec`). The supervisor reads it (fallback: last
  `gateway started pid=` line in `gateway_loop.log`) and, if the chosen port has
  no listener at least `BootWatchdogSec` (300 s) after that start and the child
  is alive, runs
  `gdb -p <pid> -batch -ex "thread apply all bt"` into
  `runtime_store\long_run\stacks\boot_<stamp>_pid<pid>.txt` (45 s job timeout,
  file always written), then writes a `boot-watchdog` recycle request.
* **Port tracking fix.** `GwPortUp` used to hard-code `:5096`; it now follows
  the wrapper's `port.txt` (`Sync-GatewayPort`), so a rotated port is watched
  correctly.
* **No name sweeps anywhere.** The old
  `Get-Process phoenix_main | Stop-Process -Force` in `StartGw` is gone. The
  only kill left in the supervisor is the *orphan* case: wrapper process not
  running but a recorded child alive ⇒ stop that **recorded pid** (start-time
  guard ±90 s against pid reuse). This is what keeps rehearsal `iso` and
  `cov_run` instances safe.
* **8B death log (item 4).** `Start8B` keeps the `System.Diagnostics.Process`
  object alive (no `Dispose`) and holds its **own** process handle
  (`OpenProcess` + `GetExitCodeProcess`, same helper as the wrapper) because
  with `Start-Process -RedirectStandard*` the `Process.ExitCode` property is
  null in PowerShell 5.1.  `Check8BDeath` logs
  `8B gone pid=<pid> exitCode=<n> uptimeSec=<n> (no crash line in 8b.err.log/8b.log) -> restart`
  when the child vanished without a crash marker in the tail of
  `8b.err.log`/`8b.log` (markers: `GGML_ASSERT`, `terminate called`,
  `Access violation`, `CUDA error`, `out of memory`, `unhandled exception`,
  `Aborted`, `SIGSEGV`, `assertion`). If a crash line is present the log says
  `crashLine="…" -> restart` instead. The existing `8B down -> restart` path is
  kept.
* Rehearsal-relevant knobs (`-ProbeEverySec`, `-No8B`, `-NoCoder`) are documented
  in the file header and are not used in production.

### 1.2 Wrapper (`build\tmp\gateway_loop.ps1`)

* **300 s boot watchdog.** `$startupGraceMin = 60` (60 min) is replaced by
  `$bootWatchdogSec = 300` (`AI_WRAPPER_BOOT_WATCHDOG_SEC` override). While not
  healthy it probes every 5 s; at the deadline it kills **its own child pid**
  and respawns. The post-healthy rule is unchanged: 5 consecutive failed
  one-per-minute probes (~5 min) recycle the child. A single slow probe never
  restarts.
* **Exit code logging.** `gateway pid=<pid> exited exitCode=<code> afterSec=<n>
  port=<p> reason=<self-exit|boot-watchdog|unresponsive|supervisor:…>`.
  PowerShell 5.1's `Start-Process -RedirectStandard*` returns a `Process`
  object with a null `ExitCode` (verified), so the wrapper opens its **own**
  process handle by pid (`OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION)` +
  `GetExitCodeProcess` via a tiny `Add-Type` helper) and reads the real code;
  fallback is `'unavailable'` if `Add-Type` is unavailable. File redirection is
  kept (not pipes), so killing the wrapper can never block a surviving child on
  an undrained pipe.
* **Port rotation on every respawn.** `PickPort` runs inside the loop, writes
  `port.txt`, and sets `CONTROLLER_PORT` before each spawn — a terminating
  process that still holds the old listening socket cannot block the next child.
* **Never name-sweep.** The old
  `Get-Process phoenix_main | Stop-Process` in the respawn loop is removed. The
  wrapper only ever kills `$p` (its own child handle) and clears a zombie pid
  file for the pid recorded inside it.
* **Recycle request handling.** `Wait-Recycle` polls the request during every
  sleep (500 ms) so a recycle is honoured within ~1 s. Requests are matched to
  the wrapper's own child pid; a stale request (target ≠ current child) is
  logged and discarded instead of recycling an innocent successor.
* **Wrapper pid publication + mutex.** `gateway_wrapper.pid` is written, and a
  per-repo `Global\PhoenixGatewayLoop_<hash>` mutex prevents duplicate wrappers
  (the supervisor also remembers the wrapper pid it started, because CIM
  enumeration can lag a just-started `powershell.exe`).

### 1.3 C++ E-stop hard deadline (item 3)

`main_hub_parts/000_section_before_config.inc` (new code after
`cleanupFrontendProcess`) and `main_hub_parts/111_class_gatewayserver.inc`
(E-stop shutdown handler) — full unified diff in Appendix A.1/A.2. Summary:

```diff
+static std::atomic<int> gShutdownHardExitMs{15000};
+static std::atomic<bool> gShutdownHardExitArmed{false};
+
+static void armShutdownHardDeadline(int waitMs, const char *reason) noexcept {
+#ifdef _WIN32
+  if (gDisableWatchdog) return;          /* same gate as the Ctrl-C watchdog */
+#endif
+  bool expected = false;
+  if (!gShutdownHardExitArmed.compare_exchange_strong(expected, true)) return;
+  /* clamp 1000..600000 ms, log armed reason+waitMs, then a detached thread: */
+    std::this_thread::sleep_for(std::chrono::milliseconds(waitMs));
+    appendFatalLog("shutdown-hard-deadline expired -> _Exit(130) …");
+    cleanupFrontendProcess(); cleanupPidFile();
+    std::_Exit(130);                     /* no atexit, no static dtors */
+}
```

and, **after** the E-stop state has been persisted and **before** `quit()`:

```cpp
      {
        int hardExitMs = phoenix::resolveConfig<int>(
            "main.sigintForceExitMs", 15000, "AI_SHUTDOWN_HARD_EXIT_MS",
            "AI_SIGINT_FORCE_EXIT_MS");
        armShutdownHardDeadline(hardExitMs, "estop");
      }
      drogon::app().quit();
```

Gating: persistence (`estop_state.json`) happens first; the watchdog is armed
only afterwards. One-shot (`CAS`); honours `main.disableWatchdog` /
`--disable-watchdog`. The console Ctrl-C path keeps its own
`main.sigintForceExitMs` watchdog (12000 ms default); the E-stop path reads the
same key with a **15000 ms** default and `AI_SHUTDOWN_HARD_EXIT_MS` as the
first-choice env override. No new config dot-path was introduced, so the
config validator invariant is untouched.

### 1.4 :8082 death log (item 4)

See §1.1 bullet "8B death log". Rehearsal case 06 runs the self-test through the **same file redirection as `Start8B`** and proves the exact line:
`8B gone pid=27096 exitCode=3 uptimeSec=3 (no crash line in 8b.err.log/8b.log) -> restart`.

---

## 2. Recycle-channel protocol (why it cannot kill the wrong process)

```
supervisor (never kills gateway)                    wrapper (owns child)
  health probe fails / boot deadline          ─┐
  write recycle.request {reason,targetPid}  ──┼──► poll ≤1 s
                                              │    targetPid == own child? ── yes ──► Kill(own handle)
  log [recycle-request] …                     │                                   WaitForExit(5 s)
                                              │                                   log exit code + TERMINATION-HUNG if needed
                                              └── targetPid != own child ──► log "stale request", delete
```

* No component ever calls `Stop-Process` by image name. The three
  `cov_run\phoenix_main.exe` zombies (pids 33472, 38668, 40316) and the
  production/frontend `phoenix_main` processes (32168, 17480) are living proof
  why: a name sweep would have killed them.
* The supervisor only stops a pid it has recorded in `gateway_child.json`, and
  only when the wrapper is gone (orphan) — never a live wrapper's child.
* gdb capture is read-only (`-batch -ex "thread apply all bt"`); the recycle
  decision does not depend on gdb succeeding (the stack file records a timeout
  or a missing-gdb note and the recycle still happens).

---

## 3. Verification

### 3.1 PowerShell syntax (all edited scripts, both parser versions)

| file | PS 7.6 parser | Windows PowerShell 5.1 parser |
| --- | --- | --- |
| `build\tmp\supervisor.ps1` | 0 errors | 0 errors |
| `tools\supervisor_longrun.ps1` | 0 errors (identical bytes) | 0 errors |
| `build\tmp\gateway_loop.ps1` | 0 errors | 0 errors |
| `build\tmp\ops_hardening_20261123\rehearse.ps1` | 0 errors | 0 errors |

Method: `[System.Management.Automation.Language.Parser]::ParseFile(...)` and
assert `$errors.Count -eq 0`. Both script entry points remain 5.1-compatible
because the scheduled task runs `powershell.exe` (5.1), not `pwsh`.

### 3.2 Rehearsal setup (isolated, production watched read-only)

`build\tmp\ops_hardening_20261123\rehearse.ps1` runs the **edited** scripts,
copied into per-case isolated roots `iso\<case>\` with:

* own cwd/repo root (`-RepoRoot <iso>`), own `runtime_store\long_run`, own
  supervisor mutex `Global\OpsHarden_<case>`;
* own ports 5420/5430/5440/5450/5460 (never 5096/8082/8093/8100);
* a native fake gateway (`fake_gateway.exe`, built from `fake_gateway.cpp` with
  mingw g++, gdb-attachable) selected through `AI_GATEWAY_EXE`/`AI_GATEWAY_ARGS`
  and reading the rotated port from `CONTROLLER_PORT` exactly like the real
  gateway;
* `-No8B -NoCoder` so the supervisor never touches `:8082`/`:8093`, and the
  real 8B is exercised only by `-SelfTest8B` (a throw-away child, no port).

Safety guard: before/after every case the harness snapshots
`Get-Process phoenix_main` + the owners of `:5096/:8082/:8093` and **throws** on
any change. Every process it stops is first verified by recorded pid and an
isolated-path command line. Final state: production snapshot identical before
and after (gateway 32168, 8B 13148, coder 30268; `phoenix_main` pids
17480, 32168, 33472, 38668, 40316). No isolated process was left behind
(`leftover_count=0`).

### 3.3 Rehearsal results (final run, 22:38:47 → 22:40:41)

All six cases PASS (`results.json`, `allPass=true`):

| # | case | evidence | result |
| --- | --- | --- | --- |
| 01 | healthy gateway | wrapper 33868, child **22088** on `:5420`; 6 consecutive `gateway healthy pid=22088 probeMs=1..146` (22:39:00→22:39:08) | child pid stable, **0** STALL, **0** recycle requests, **0** gdb files — not recycled |
| 02 | one slow probe (2026-11-21 lesson) | child **32148** on `:5430`; the fake delays exactly one request 3 s (consume-once flag); `22:39:24 STALL … consecutive=1/3 latencyMs=1019`; `22:39:26 recovered after 1 consecutive STALL probe(s)` | **1** STALL, **0** action, **0** recycle, same child pid |
| 03 | no-listener boot (boot watchdog) | wrapper boot watchdog set to 60 s, supervisor to 8 s; child **33820** started 22:39:38; `22:39:47 [boot-watchdog] port 5440 has no listener ageSec=8 after 'gateway started pid=33820'` → gdb → `stacks\boot_20261123_223947_pid33820.txt` (**2384 B**, real `Thread N` backtraces); `22:39:48 recycle.request reason=boot-watchdog`; wrapper `22:39:48 accepted … stopping OWN child pid=33820 (never by image name)`, `exited exitCode=-1`, respawn **38080** at 22:39:56 | watchdog + gdb capture + wrapper recycle + respawn, exactly one request |
| 04 | 3 consecutive stalls | child **532** on `:5450`; STALL 1/3 22:40:09, 2/3 22:40:11, 3/3 22:40:14 (window 5 s); `22:40:16 [stall-action] 3 consecutive STALL probes -> wrapper recycle pid=532`; `stacks\stall_20261123_224014_pid532.txt` (6160 B); wrapper accepted 22:40:17, `stopping OWN child pid=532`, `exited exitCode=-1` | `stall-action=1`, `recycle-request=1`, `wrapper accepted=1`, `killOwn=1` — **exactly one recycle** |
| 05 | port rotation | harness holds `:5460`; wrapper logs `picked port 5461`, `port.txt=5461`, `gateway_child.json port=5461` | rotation works, supervisor follows `port.txt` |
| 06 | 8B death log | `-SelfTest8B` with `Start8B`-style redirection: dummy child pid **27096** exits 3 with no crash line; `8B gone pid=27096 exitCode=3 uptimeSec=3 (no crash line in 8b.err.log/8b.log) -> restart` | parent-side death log with the real exit code; restart path unchanged |

Raw evidence: `build\tmp\ops_hardening_20261123\evidence\<case>\` (supervisor.log,
gateway_loop.log, gateway.log, port.txt, gateway_child.json, stacks/), plus
`results.json` and `rehearsal.log`. Selected stack excerpt
(`boot_20261123_223947_pid33820.txt`):

```
# Phoenix ops-hardening stack capture
capturedAt=2026-11-23T22:39:47…
targetPid=33820
gdbPath=C:\msys64\mingw64\bin\gdb.exe
Thread 4 (Thread 33820.0x…):
#0  0x00007ffe… in ntdll!ZwWaitForWorkViaWorkerFactory ()
#1  0x00007ffe… in ntdll!TppWorkerThread ()
#2  0x00007ffe… in KERNEL32!BaseThreadInitThunk ()
#3  0x00007ffe… in ntdll!RtlUserThreadStart ()
```

### 3.4 C++ change compiles with `-fsyntax-only` (no full build)

Command (mirrors the production compile flags from
`runtime_store\compile_last_command.txt` + `build\conan_cflags_582514529.txt`,
with `main.cpp` as the only TU and the macro value correctly quoted in the
response file):

```
C:\msys64\mingw64\bin\g++.exe @build\tmp\ops_hardening_20261123\syntax_only.rsp
# -std=c++20 -fsyntax-only -O3 + the production -D…/-I… set, main.cpp
```

Result: **`SYNTAX_EXIT=0` in 30.6 s** (`syntax_main.log`). Executed against the
exact current bytes of `000_section_before_config.inc` (sha `E8B379F3…`) and
`111_class_gatewayserver.inc` (sha `D44C3F32…`); no full link/build was run and
`phoenix_main.exe` was not touched.

### 3.5 Things found and fixed *during* the rehearsal (honest notes)

1. `Start-Process -RedirectStandardOutput/-RedirectStandardError -PassThru`
   returns a `Process` object whose `ExitCode` is **null** in PowerShell 5.1
   (both for natural exits and kills). The first rehearsal run logged
   `exitCode=` empty, and the same bug would have hit the production `Start8B` path.
   Fixed with the `OpenProcess`/`GetExitCodeProcess` helper in **both** the
   wrapper and the supervisor; re-verified: natural `3` (8B self-test, with
   redirection) and kill `-1`.
2. CIM enumeration lagged a just-started wrapper, so the first rehearsal run
   started a second wrapper. Fixed by remembering the wrapper pid in the
   supervisor and publishing `gateway_wrapper.pid`; re-verified 0 duplicates.
3. The first rehearsal run's `:5096`-only port check was exposed by case 05
   (`GwPortUp` hard-coded 5096). Fixed to follow `port.txt`.
4. Test-harness only: teardown originally looked for the wrapper pid in
   `gateway_loop.log` (it is logged in `supervisor.log`), leaving wrappers
   alive between cases. Fixed with a recorded-pid + isolated-command-line
   teardown and a stale-process sweep scoped to `<base>\iso\`.

None of these touched production.

---

## 4. Files

| file | change | sha256 (first 12) | bytes |
| --- | --- | --- | --- |
| `build\tmp\supervisor.ps1` | rewritten with STALL/boot watchdogs, recycle channel, 8B death log, no name sweep | `49FDDBEB1856…` | 33 106 |
| `tools\supervisor_longrun.ps1` | tracked copy, byte-identical to `build\tmp\supervisor.ps1` | `49FDDBEB1856…` | 33 106 |
| `build\tmp\gateway_loop.ps1` | 300 s boot watchdog, exit-code logging, per-respawn port rotation, recycle handling, no name sweep | `778A84BEE44F…` | 13 260 |
| `main_hub_parts\000_section_before_config.inc` | `armShutdownHardDeadline()` (new, after `cleanupFrontendProcess`) | `E8B379F35531…` | 54 335 |
| `main_hub_parts\111_class_gatewayserver.inc` | E-stop handler: arm the deadline after persistence, before `quit()` | `D44C3F32ED4F…` | 314 852 |
| `doc\v10.1\ops_hardening.md` | this document | — | — |
| `build\tmp\ops_hardening_20261123\fake_gateway.cpp/.exe` | new rehearsal fake gateway (never installed) | — | — |
| `build\tmp\ops_hardening_20261123\rehearse.ps1` | rehearsal harness (isolated roots/ports, production guard) | — | — |
| `build\tmp\ops_hardening_20261123\run_syntax_evidence.ps1`, `syntax_only.rsp`, `syntax_main.log` | C++ syntax-only evidence | — | — |
| `build\tmp\ops_hardening_20261123\rollback.ps1` | restore the five sources from the backup manifest | — | — |
| `build\tmp\ops_hardening_20261123\backup\20261123_222034\` | pre-edit bytes + `MANIFEST.txt` (sha256 per file) | — | — |
| `build\tmp\ops_hardening_20261123\diffs\` | full unified diffs (see Appendix A) | — | — |
| `build\tmp\ops_hardening_20261123\evidence\` | per-case logs, stacks, results | — | — |

`git status --short` (read-only check, no commit performed):
`M main_hub_parts/000_section_before_config.inc`,
`M main_hub_parts/111_class_gatewayserver.inc`,
`M tools/supervisor_longrun.ps1`; the `build/tmp` rehearsal assets are
gitignored.

---

## 5. Rollback (per edit)

**One command restores all five sources** (bytes + sha256 verified against the
backup manifest; safe to run repeatedly):

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File E:\079\v6.0Alixander\phoenix\build\tmp\ops_hardening_20261123\rollback.ps1
# preview only:
powershell -NoProfile -ExecutionPolicy Bypass -File …\rollback.ps1 -DryRun
```

Individual rollback (backup dir
`build\tmp\ops_hardening_20261123\backup\20261123_222034\`):

| edit | rollback command |
| --- | --- |
| supervisor + tracked copy | `Copy-Item backup\…\build__tmp__supervisor.ps1 build\tmp\supervisor.ps1 -Force; Copy-Item backup\…\tools__supervisor_longrun.ps1 tools\supervisor_longrun.ps1 -Force` |
| wrapper | `Copy-Item backup\…\build__tmp__gateway_loop.ps1 build\tmp\gateway_loop.ps1 -Force` |
| C++ deadline | `Copy-Item backup\…\main_hub_parts__000_section_before_config.inc main_hub_parts\000_section_before_config.inc -Force` |
| E-stop arm | `Copy-Item backup\…\main_hub_parts__111_class_gatewayserver.inc main_hub_parts\111_class_gatewayserver.inc -Force` |

Restore hashes (from the manifest):
`supervisor`/tracked `346B17A5…`, `gateway_loop` `48F7B14F…`,
`000…inc` `B6197E8F…`, `111…inc` `CCC33CE5…`.

Rollback of a **running** system is only complete after the same restarts as
activation (§6), and for the C++ part after rebuilding/reinstalling the previous
image (`build\tmp\warmup_gate_20261123\install\rollback.ps1` restores gateway
`639249F5…` + config if a C++ rollback is ever needed).

---

## 6. Activation — explicitly requires restarts (not performed)

Nothing was installed, restarted or scheduled. The **currently running**
supervisor (pid **23220**, task `PhoenixSupervisor`) and gateway wrapper (pid
**10080**) still execute the pre-edit code; their in-memory definitions do not
change when the files on disk change. To activate:

1. **Scripts** (supervisor + wrapper): restart `PhoenixSupervisor` and recycle
   the old wrapper. The new supervisor recognises an already-running wrapper by
   its path and adopts it, so stopping only the supervisor would keep the old
   wrapper code. Exact sequence when you schedule it:
   `Stop-ScheduledTask -TaskName PhoenixSupervisor`; stop the recorded wrapper
   pid (at the time of writing **10080**, from `gateway_loop.log`); then
   `Start-ScheduledTask -TaskName PhoenixSupervisor`. The new supervisor starts
   the new wrapper, which starts a new gateway child ⇒ **one gateway restart**.
2. **C++ E-stop deadline**: needs a **rebuild + image install**, not just a
   config/env change. Use the sidecar build recipe in
   `doc/v10.1/warmup_gate_fix.md` §9 (never `compile.bat` in this workstream),
   then install and restart the gateway. Until that binary is installed, the
   E-stop path keeps its current behaviour (no hard deadline). The deadline can
   be tuned without a rebuild afterwards via `AI_SHUTDOWN_HARD_EXIT_MS` or
   `main.sigintForceExitMs`.
3. **Boot watchdog / STALL thresholds**: active as soon as the scripts are
   restarted (300 s / 3 probes / 600 s / 300 s defaults). No config edit needed.

So: **the script changes activate on the next supervisor+wrapper restart (one
gateway restart); the C++ change needs a rebuild + install + gateway restart.**
Rolling back only the scripts does not require a rebuild.

---

## 7. Residual risks / follow-ups

1. **E-stop deadline is syntax-verified only.** No binary was built or run, so
   `_Exit(130)` behaviour under a real fsync-parked worker is unproven in this
   round. First activation should include one manual E-stop test on a
   non-production instance (press E-stop, confirm the process dies ≤ ~15 s even
   with a faked slow write).
2. **Two boot watchdogs** (wrapper 300 s and supervisor 300 s) can both fire
   around the same moment. Whichever writes/act first wins; the other sees the
   new child and resets. This is intended redundancy, but it means a
   no-listener boot is recycled once, not twice — confirmed in case 03 (exactly
   one request despite both being armed).
3. **gdb attach rights.** The capture needs `SeDebugPrivilege`/same-user access
   (the scheduled task runs as Administrator; works on this box). If gdb is
   missing or attach is denied, the stack file records that and the recycle
   still proceeds — never blocked by the capture.
4. **Exit-code helper depends on `Add-Type`.** If C# compilation is unavailable
   in some future locked-down host, the wrapper logs `exitCode=unavailable` but
   still recycles normally; no functional dependency.
5. **The supervisor now starts the wrapper** when it is not running and recycles
   a recorded orphan child. That is a deliberate behaviour change versus the old
   "start wrapper and name-sweep" path; it is what makes recovery possible
   without killing iso/cov instances.
6. **Leftover coverage zombies** (pids 33472/38668/40316) are still alive and
   untouched by this work. They should be reaped by a supervised restart at a
   scheduled maintenance window, not by any name sweep.

---

## Appendix A — full unified diffs

Generated with `git diff --no-index --unified=3 <backup> <current>`; the same files are on disk
under `build\tmp\ops_hardening_20261123\diffs\`.

### A.1 `main_hub_parts\000_section_before_config.inc`

```diff
@@ -599,6 +599,66 @@ static void cleanupFrontendProcess() noexcept {
 #endif
 }
 
+/* v10.1 E-stop hard deadline (doc/v10.1/ops_hardening.md §3).
+ *
+ * The E-stop shutdown handler persists the latch and then calls
+ * drogon::app().quit().  quit() waits for the event loop / worker threads to
+ * drain, and a worker parked in fsync() / ZwFlushBuffersFile never returns, so
+ * the process could stay latched-but-alive forever (warmup_gate_fix.md §12.2).
+ *
+ * armShutdownHardDeadline() is called from that handler AFTER the state has
+ * been written, so a normal shutdown still persists first.  It starts a
+ * detached watchdog that terminates the process with _Exit(130) after the
+ * deadline: no atexit handlers, no static destructors, no event-loop drain -
+ * exactly what a hard deadline needs.  It is one-shot (CAS) and honours
+ * main.disableWatchdog / --disable-watchdog like the Ctrl-C watchdog.
+ */
+static std::atomic<int> gShutdownHardExitMs{15000};
+static std::atomic<bool> gShutdownHardExitArmed{false};
+
+static void armShutdownHardDeadline(int waitMs, const char *reason) noexcept {
+#ifdef _WIN32
+  if (gDisableWatchdog)
+    return;
+#endif
+  bool expected = false;
+  if (!gShutdownHardExitArmed.compare_exchange_strong(expected, true))
+    return;
+  if (waitMs < 1000)
+    waitMs = 1000;
+  if (waitMs > 600000)
+    waitMs = 600000;
+  gShutdownHardExitMs.store(waitMs, std::memory_order_relaxed);
+  try {
+    appendFatalLog(std::string("shutdown-hard-deadline armed reason=") +
+                   (reason ? reason : "") + " waitMs=" +
+                   std::to_string(waitMs));
+  } catch (...) {
+  }
+  std::thread([waitMs]() {
+    std::this_thread::sleep_for(std::chrono::milliseconds(waitMs));
+    try {
+      appendFatalLog("shutdown-hard-deadline expired -> _Exit(130) "
+                     "(worker parked in fsync/kernel I/O)");
+    } catch (...) {
+    }
+    /* Best-effort pid-file/frontend cleanup; the latch is already on disk. */
+    try {
+      cleanupFrontendProcess();
+    } catch (...) {
+    }
+    try {
+      cleanupPidFile();
+    } catch (...) {
+    }
+    std::_Exit(130);
+#ifdef _WIN32
+    /* _Exit() never returns; belt-and-braces if a CRT ever shims it. */
+    TerminateProcess(GetCurrentProcess(), 130);
+#endif
+  }).detach();
+}
+
 #ifndef _WIN32
 static void armForceExitWatchdog() noexcept {
   bool expected = false;
```

### A.2 `main_hub_parts\111_class_gatewayserver.inc`

```diff
@@ -4463,6 +4463,20 @@ public:
       } catch (...) {
         /* persistence is best-effort during an emergency */
       }
+      /* v10.1 E-stop hard deadline (doc/v10.1/ops_hardening.md §3): the latch
+         above is written FIRST; only then arm the process watchdog.  quit()
+         waits for the event loop to drain, and a worker parked in fsync() /
+         kernel I/O never drains - the deadline terminates with _Exit(130)
+         instead of leaving a latched-but-alive process.  Knob:
+         main.sigintForceExitMs (default 15000 here), env overrides
+         AI_SHUTDOWN_HARD_EXIT_MS then AI_SIGINT_FORCE_EXIT_MS.  The Ctrl-C
+         watchdog keeps its own 12000 ms default. */
+      {
+        int hardExitMs = phoenix::resolveConfig<int>(
+            "main.sigintForceExitMs", 15000, "AI_SHUTDOWN_HARD_EXIT_MS",
+            "AI_SIGINT_FORCE_EXIT_MS");
+        armShutdownHardDeadline(hardExitMs, "estop");
+      }
 #ifdef PHOENIX_COVERAGE
       /* Coverage sidecar only (never defined in production builds): flush
          gcov counters synchronously here, before drogon::app().quit() takes
```

### A.3 `build\tmp\gateway_loop.ps1`

```diff
@@ -1,43 +1,181 @@
-# v10.1 gateway respawn wrapper + startup watchdog.
+# v10.1 gateway respawn wrapper + boot watchdog + supervisor recycle channel.
 # The supervisor starts this ONE process; it owns the gateway child, reaps it
 # on every exit, and respawns it in a loop.  All modules stay ENABLED
 # (robots autoload/retrain + GNN), so startup can be slow; the watchdog only
 # intervenes if the gateway neither answers nor exits for a long time.
+#
+# Ops hardening (doc/v10.1/ops_hardening.md):
+#   - The 60-minute "never healthy" grace is now a 300 s boot watchdog
+#     (AI_WRAPPER_BOOT_WATCHDOG_SEC) matching the supervisor's window.
+#   - Every child exit logs the real exit code (and recycle reason).
+#   - The port is re-picked on EVERY respawn, so a terminating process that
+#     leaks its listening socket cannot block the next child.
+#   - The wrapper accepts runtime_store/long_run/recycle.request written by
+#     the supervisor and recycles ITS OWN child pid.  It NEVER kills by image
+#     name: `Get-Process phoenix_main` also matches iso/cov instances.
 $ErrorActionPreference = 'Continue'
-Set-Location (Join-Path $PSScriptRoot '..\..')
-$repo = (Get-Location).Path
+$repo = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..\..')).Path
 $runDir = Join-Path $repo 'runtime_store\long_run'
 New-Item -ItemType Directory -Force $runDir | Out-Null
 $log = Join-Path $runDir 'gateway_loop.log'
-$port = 0
-$startupGraceMin = 60
 $portFile = Join-Path $runDir 'port.txt'
+$childFile = Join-Path $runDir 'gateway_child.json'
+$recycleFile = Join-Path $runDir 'recycle.request'
+
+$bootWatchdogSec = 300
+if ($env:AI_WRAPPER_BOOT_WATCHDOG_SEC) { $bootWatchdogSec = [int]$env:AI_WRAPPER_BOOT_WATCHDOG_SEC }
+$portBase = 5096
+if ($env:AI_WRAPPER_PORT_BASE) { $portBase = [int]$env:AI_WRAPPER_PORT_BASE }
+$portMax = 5300
+if ($env:AI_WRAPPER_PORT_MAX) { $portMax = [int]$env:AI_WRAPPER_PORT_MAX }
+$pollSec = 2
+if ($env:AI_WRAPPER_POLL_SEC) { $pollSec = [int]$env:AI_WRAPPER_POLL_SEC }
+$postHealthyFailStreakMax = 5
+$exitBackoffSec = 5
+
+function L($m) { Add-Content -Path $log -Value ((Get-Date -Format 'yyyy-MM-dd HH:mm:ss') + ' ' + $m) -Encoding utf8 }
+
+# Single wrapper per repo: the supervisor may race a manual start.  The mutex
+# name is derived from the repo path, so an isolated copy (rehearsal) never
+# collides with the LIVE wrapper.
+try {
+    $sha = [System.Security.Cryptography.SHA1]::Create()
+    $repoKey = [System.BitConverter]::ToString($sha.ComputeHash([System.Text.Encoding]::UTF8.GetBytes($repo.ToLowerInvariant()))).Replace('-', '').Substring(0, 12)
+    $sha.Dispose()
+    $mutex = New-Object System.Threading.Mutex($false, ('Global\PhoenixGatewayLoop_' + $repoKey))
+    if (-not $mutex.WaitOne(0)) {
+        L 'another gateway wrapper for this repo is already running; exiting'
+        exit 0
+    }
+} catch {
+    L "wrapper mutex setup failed (continuing): $($_.Exception.Message)"
+}
+
+# Publish the wrapper pid: the supervisor uses it to recognise a just-started
+# wrapper before CIM enumeration catches up (no duplicate wrappers), and ops
+# can see which process owns the gateway child.
+Set-Content -Path (Join-Path $runDir 'gateway_wrapper.pid') -Value $PID -Encoding ascii
+
+# Exit-code helper.  PowerShell 5.1's Start-Process -RedirectStandard* returns
+# a Process object WITHOUT a usable ExitCode (verified: null for both natural
+# and killed exits), but the child's own file redirection is what keeps it safe
+# when this wrapper dies (no undrained pipe).  So: keep Start-Process, and hold
+# our OWN process handle opened by pid; GetExitCodeProcess on that handle gives
+# the real code after exit.
+$script:exitCodeHelper = $false
+try {
+    Add-Type -TypeDefinition @'
+using System;
+using System.Runtime.InteropServices;
+public static class PhoenixProcHandle {
+  [DllImport("kernel32.dll", SetLastError = true)]
+  public static extern IntPtr OpenProcess(uint dwDesiredAccess, bool bInheritHandle, uint dwProcessId);
+  [DllImport("kernel32.dll", SetLastError = true)]
+  public static extern bool GetExitCodeProcess(IntPtr hProcess, out int lpExitCode);
+  [DllImport("kernel32.dll", SetLastError = true)]
+  public static extern bool CloseHandle(IntPtr hObject);
+}
+'@
+    $script:exitCodeHelper = $true
+} catch {
+    L "exit-code helper unavailable: $($_.Exception.Message) (exit codes will be 'unavailable')"
+}
+function Get-ChildExitCode {
+    param($Proc, [IntPtr]$Handle)
+    if ($null -ne $Handle -and $Handle -ne [IntPtr]::Zero -and $script:exitCodeHelper) {
+        $code = 0
+        try {
+            if ([PhoenixProcHandle]::GetExitCodeProcess($Handle, [ref]$code)) { return [int]$code }
+        } catch {}
+    }
+    try { if ($null -ne $Proc.ExitCode) { return [int]$Proc.ExitCode } } catch {}
+    return 'unavailable'
+}
+
 function PickPort {
-    for ($p = 5096; $p -lt 5300; $p++) {
+    for ($p = $portBase; $p -lt $portMax; $p++) {
         $busy = Get-NetTCPConnection -LocalPort $p -State Listen -ErrorAction SilentlyContinue
         if (-not $busy) { return $p }
     }
-    return 5096
-}   # robots retrain + GNN pretrain can take a while
-
-function L($m) { Add-Content -Path $log -Value ((Get-Date -Format 'yyyy-MM-dd HH:mm:ss') + ' ' + $m) -Encoding utf8 }
+    return $portBase
+}
 function Healthy {
     try { Invoke-RestMethod "http://127.0.0.1:$port/api/mission/status" -Headers @{Authorization='Bearer local-verify'} -TimeoutSec 10 | Out-Null; return $true } catch { return $false }
 }
+function Wait-Recycle {
+    # Watch the supervisor's recycle channel while sleeping.  Returns $true if
+    # a request appeared; the caller re-checks it at the top of its loop.
+    param([int]$Seconds)
+    $deadline = (Get-Date).AddSeconds($Seconds)
+    while ((Get-Date) -lt $deadline) {
+        if (Test-Path $recycleFile) { return $true }
+        Start-Sleep -Milliseconds 500
+    }
+    return $false
+}
+function Get-RecycleRequest {
+    try {
+        return (Get-Content -LiteralPath $recycleFile -Raw -ErrorAction Stop | ConvertFrom-Json)
+    } catch {
+        return $null
+    }
+}
+function Write-ChildState {
+    param([int]$ChildPid, [datetime]$Born)
+    $state = [pscustomobject]@{
+        pid              = $ChildPid
+        bornUtc          = $Born.ToUniversalTime().ToString('o')
+        port             = $port
+        wrapperPid       = $PID
+        exe              = $exePath
+        bootWatchdogSec  = $bootWatchdogSec
+    }
+    $tmp = $childFile + '.tmp'
+    $state | ConvertTo-Json -Compress | Set-Content -LiteralPath $tmp -Encoding utf8
+    Move-Item -LiteralPath $tmp -Destination $childFile -Force
+}
+function Stop-OwnChild {
+    param($Proc, [string]$Why)
+    if (-not $Proc) { return }
+    try {
+        if ($Proc.HasExited) { L "recycle ($Why): own child pid=$($Proc.Id) already exited"; return }
+        L "recycle ($Why): stopping OWN child pid=$($Proc.Id) (never by image name)"
+        $Proc.Kill()
+        $exited = $Proc.WaitForExit(5000)
+        if (-not $exited) {
+            L "TERMINATION-HUNG pid=$($Proc.Id) still alive 5s after kill (kernel I/O; port rotates on respawn)"
+        } else {
+            L "own child pid=$($Proc.Id) terminated"
+        }
+    } catch {
+        L "recycle ($Why) kill failed pid=$($Proc.Id): $($_.Exception.Message)"
+    }
+}
+
+# Gateway executable (production: phoenix_main.exe).  The env override lets an
+# isolated rehearsal run a fake child without ever touching the production
+# image; args are inherited from AI_GATEWAY_ARGS (the fake reads the rotated
+# port from CONTROLLER_PORT, like the real gateway does).
+$exePath = Join-Path $repo 'phoenix_main.exe'
+if ($env:AI_GATEWAY_EXE) {
+    $exePath = $env:AI_GATEWAY_EXE
+    if (-not [System.IO.Path]::IsPathRooted($exePath)) { $exePath = Join-Path $repo $exePath }
+}
+$exeArgs = @()
+if ($env:AI_GATEWAY_ARGS) {
+    $exeArgs = @($env:AI_GATEWAY_ARGS -split '\s+' | Where-Object { $_ -ne '' })
+}
 
-$port = PickPort
-Set-Content -Path $portFile -Value $port -Encoding utf8
-L "picked port $port"
-$env:CONTROLLER_PORT = "$port"
 $env:AI_HTTP_LOG = 'true'
 $env:AI_RESEARCH_PROFILE = 'full_components'
+L "wrapper starting (all modules enabled) exe=$exePath bootWatchdogSec=$bootWatchdogSec"
 
-L 'wrapper starting (all modules enabled)'
+$port = $portBase
 while ($true) {
     try {
-        Get-Process phoenix_main -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
-        # A 0-thread zombie keeps the pid file alive and blocks the next start
-        # ('startup blocked: pid file exists and process is running'). Clear it.
+        # ZOMBIE PID FILE: a 0-thread terminating process keeps the pid file
+        # alive and blocks the next start ('startup blocked: pid file exists and
+        # process is running').  Clear only THAT recorded pid's file.
         $pidFile = Join-Path $repo 'runtime_store\phoenix_main.pid'
         if (Test-Path $pidFile) {
             $oldPid = (Get-Content $pidFile -Raw -ErrorAction SilentlyContinue).Trim()
@@ -49,43 +187,97 @@ while ($true) {
                 }
             }
         }
-        Start-Sleep 2
-        $p = Start-Process -FilePath (Join-Path $repo 'phoenix_main.exe') -WindowStyle Hidden -PassThru `
+        # Rotate on every respawn: a leaked/terminating listener must not block
+        # the next child on the same port.
+        $port = PickPort
+        Set-Content -Path $portFile -Value $port -Encoding utf8
+        $env:CONTROLLER_PORT = "$port"
+        L "picked port $port"
+        Start-Sleep -Seconds 2
+        $p = Start-Process -FilePath $exePath -ArgumentList $exeArgs -WindowStyle Hidden -PassThru `
             -RedirectStandardOutput (Join-Path $runDir 'gateway.log') -RedirectStandardError (Join-Path $runDir 'gateway.err.log')
         $born = Get-Date
-        L "gateway started pid=$($p.Id)"
+        L "gateway started pid=$($p.Id) port=$port"
+        Write-ChildState -ChildPid $p.Id -Born $born
+        $childHandle = [IntPtr]::Zero
+        if ($script:exitCodeHelper) {
+            try { $childHandle = [PhoenixProcHandle]::OpenProcess(0x1000, $false, [uint32]$p.Id) } catch {}
+        }
         $healthySeen = $false
         $failStreak = 0
+        $bootDeadline = $born.AddSeconds($bootWatchdogSec)
+        $recycleReason = ''
         while (-not $p.HasExited) {
-            Start-Sleep 60
-            if (Healthy) {
-                $healthySeen = $true
-                $failStreak = 0
-            } else {
-                $failStreak++
-                if ($healthySeen -and $failStreak -ge 5) {
-                    # Was healthy, then went unresponsive (e.g. every drogon
-                    # worker stuck on a request to a dead llama-server).
-                    L "gateway unresponsive 5 min after being healthy -> kill+restart"
-                    try { $p.Kill() } catch {}
-                    break
+            if (Test-Path $recycleFile) {
+                $req = Get-RecycleRequest
+                if ($req) {
+                    $target = 0
+                    if ($req.targetPid) { $target = [int]$req.targetPid }
+                    if ($target -eq 0 -or $target -eq $p.Id) {
+                        $recycleReason = 'supervisor:' + $req.reason
+                        L "recycle.request accepted reason=$($req.reason) targetPid=$target requestedBy=$($req.requestedBy) detail=$($req.detail)"
+                        Stop-OwnChild $p $recycleReason
+                        break
+                    } else {
+                        L "ignoring stale recycle.request targetPid=$target (own child pid=$($p.Id))"
+                        Remove-Item -LiteralPath $recycleFile -Force -ErrorAction SilentlyContinue
+                    }
+                } else {
+                    L 'recycle.request unparsable -> removed'
+                    Remove-Item -LiteralPath $recycleFile -Force -ErrorAction SilentlyContinue
                 }
             }
-            if (-not $healthySeen -and ((Get-Date) - $born).TotalMinutes -gt $startupGraceMin) {
-                L "gateway never healthy after $startupGraceMin min -> kill+restart"
-                try { $p.Kill() } catch {}
-                break
+            if (-not $healthySeen) {
+                if (Healthy) {
+                    $healthySeen = $true
+                    $failStreak = 0
+                    $afterSec = [int](((Get-Date) - $born).TotalSeconds)
+                    L "gateway healthy pid=$($p.Id) afterSec=$afterSec port=$port"
+                } elseif ((Get-Date) -gt $bootDeadline) {
+                    $recycleReason = 'boot-watchdog'
+                    L "gateway never healthy after ${bootWatchdogSec}s -> kill own pid=$($p.Id) (boot watchdog)"
+                    Stop-OwnChild $p $recycleReason
+                    break
+                } else {
+                    [void](Wait-Recycle 5)
+                }
+            } else {
+                # Post-boot liveness: 5 consecutive failed probes (one per
+                # minute) = unresponsive.  A single slow probe never restarts.
+                if (Wait-Recycle 60) { continue }
+                if ($p.HasExited) { break }
+                if (Healthy) {
+                    if ($failStreak -gt 0) {
+                        $afterSec = [int](((Get-Date) - $born).TotalSeconds)
+                        L "gateway healthy again pid=$($p.Id) after $failStreak failed probe(s) afterSec=$afterSec"
+                    }
+                    $failStreak = 0
+                } else {
+                    $failStreak++
+                    L "gateway probe failed pid=$($p.Id) streak=$failStreak/$postHealthyFailStreakMax"
+                    if ($failStreak -ge $postHealthyFailStreakMax) {
+                        $recycleReason = 'unresponsive'
+                        L "gateway unresponsive $postHealthyFailStreakMax probes after being healthy -> kill own pid=$($p.Id)"
+                        Stop-OwnChild $p $recycleReason
+                        break
+                    }
+                }
             }
         }
         try { $p.WaitForExit(5000) | Out-Null } catch {}
-        L "gateway pid=$($p.Id) exited"
-        $p.Dispose()
+        $exitCode = Get-ChildExitCode -Proc $p -Handle $childHandle
+        if ($script:exitCodeHelper -and $childHandle -ne [IntPtr]::Zero) {
+            try { [PhoenixProcHandle]::CloseHandle($childHandle) | Out-Null } catch {}
+        }
+        $afterSec = [int](((Get-Date) - $born).TotalSeconds)
+        $why = 'self-exit'
+        if ($recycleReason) { $why = $recycleReason }
+        L "gateway pid=$($p.Id) exited exitCode=$exitCode afterSec=$afterSec port=$port reason=$why"
+        try { $p.Dispose() } catch {}
+        if (Test-Path $recycleFile) { Remove-Item -LiteralPath $recycleFile -Force -ErrorAction SilentlyContinue }
+        if (Test-Path $childFile) { Remove-Item -LiteralPath $childFile -Force -ErrorAction SilentlyContinue }
     } catch {
         L "wrapper exception: $($_.Exception.Message)"
     }
-    Start-Sleep 5
+    Start-Sleep -Seconds $exitBackoffSec
 }
-
-
-
-
```

### A.4 `build\tmp\supervisor.ps1` (identical `tools\supervisor_longrun.ps1`)

```diff
@@ -1,10 +1,51 @@
-# v10.1 quantity-based long-run supervisor.
+# v10.1 quantity-based long-run supervisor + ops hardening (2026-11-23).
 # Rotation is driven by COMPLETED WORK UNITS, not wall-clock: each phase
 # finishes a fixed count of items, then rotates.  No idle sleep between
 # items (only the health probe every few items), so no time is wasted on
 # timers.  The training phase is sized to run ~2h per round (60 items).
+#
+# Ops hardening (doc/v10.1/ops_hardening.md):
+#   1a. STALL action: StallThreshold (3) consecutive STALL probes within
+#       StallWindowSec (600 s) => write runtime_store/long_run/recycle.request
+#       so the WRAPPER recycles ITS OWN child pid.  Never kill by image name
+#       (a name sweep also matches iso/cov instances).  A single STALL probe
+#       still only logs (2026-11-21 lesson).
+#   1b. BOOT WATCHDOG: no listener on the chosen port BootWatchdogSec (300 s)
+#       after the wrapper logged "gateway started pid=<pid>" => capture
+#       `gdb -p <pid> -batch -ex "thread apply all bt"` into
+#       runtime_store/long_run/stacks/<stamp>.txt, then recycle via the wrapper.
+#   4.  8B death log: when the :8082 child disappears without a crash line,
+#       log "8B gone pid=... exitCode=..." (parent-side) then restart as before.
+#
+# Rehearsal knobs (defaults are production values; see the doc for evidence):
+#   -RepoRoot <dir>        run against an isolated copy (own cwd/ports)
+#   -ProbeEverySec <n>     probe-only loop (no mission traffic), every n s
+#   -No8B                  do not touch :8082
+#   -NoCoder               do not touch :8093
+#   -LogHealthy            log every successful gateway probe
+#   -MutexName             distinct single-instance guard for an isolated copy
+param(
+    [string]$RepoRoot = '',
+    [string]$MutexName = 'Global\PhoenixLongRunSupervisor',
+    [int]$DefaultGatewayPort = 5096,
+    [int]$BootWatchdogSec = 300,
+    [int]$StallThreshold = 3,
+    [int]$StallWindowSec = 600,
+    [int]$ProbeTimeoutSec = 15,
+    [int]$ProbeEverySec = 0,
+    [switch]$No8B,
+    [switch]$NoCoder,
+    [switch]$LogHealthy,
+    [switch]$SelfTest8B
+)
+$Manage8B = -not $No8B
+$ManageCoder = -not $NoCoder
 $ErrorActionPreference = 'Continue'
-Set-Location (Join-Path $PSScriptRoot '..\..')
+if ($RepoRoot) {
+    Set-Location (Resolve-Path -LiteralPath $RepoRoot).Path
+} else {
+    Set-Location (Join-Path $PSScriptRoot '..\..')
+}
 $repo = (Get-Location).Path
 $runDir = Join-Path $repo 'runtime_store\long_run'
 New-Item -ItemType Directory -Force $runDir | Out-Null
@@ -13,39 +54,361 @@ $mmluHist = Join-Path $runDir 'mmlu_history.jsonl'
 $trainLog = Join-Path $runDir 'training.log'
 # The gateway wrapper rotates ports when a dead process leaks its listening
 # socket; read the live port so every API call follows the gateway.
-$base = 'http://127.0.0.1:5096'
 $portFile = Join-Path $runDir 'port.txt'
+$recycleFile = Join-Path $runDir 'recycle.request'
+$childFile = Join-Path $runDir 'gateway_child.json'
+$stacksDir = Join-Path $runDir 'stacks'
+
+$script:gwPort = $DefaultGatewayPort
+$script:base = "http://127.0.0.1:$DefaultGatewayPort"
+$script:stallCount = 0
+$script:stallWindowStart = $null
+$script:stallActionPid = 0
+$script:stallActions = 0
+$script:bootActionPid = 0
+$script:bootActions = 0
+$script:lastDownLoggedPid = -1
+$script:childFirstSeen = @{}
 
 # Single instance guard: two supervisors would double the health-check/restart
 # rate and spawn duplicate gateways (the 2026-11-09 zombie accumulation).
-$mutex = New-Object System.Threading.Mutex($false, 'Global\PhoenixLongRunSupervisor')
-if (-not $mutex.WaitOne(0)) {
-    Write-Host 'another supervisor instance is already running; exiting.'
-    exit 0
+# A rehearsal passes a distinct -MutexName so it cannot collide with LIVE.
+if (-not $SelfTest8B) {
+    $mutex = New-Object System.Threading.Mutex($false, $MutexName)
+    if (-not $mutex.WaitOne(0)) {
+        Write-Host 'another supervisor instance is already running; exiting.'
+        exit 0
+    }
 }
 
 function Log($m) {
     Add-Content -Path $supLog -Value ((Get-Date -Format 'yyyy-MM-dd HH:mm:ss') + ' ' + $m) -Encoding utf8
 }
-function Probe($url) {
-    try { $r = Invoke-RestMethod $url -TimeoutSec 6; return "$r" -ne '' } catch { return $false }
+# Exit-code helper (same reason as the wrapper): PowerShell 5.1
+# Start-Process -RedirectStandard* returns a Process object with a null
+# ExitCode, but Start8B keeps the child's file redirection.  Hold our own
+# process handle by pid and read GetExitCodeProcess after exit.
+$script:exitCodeHelper = $false
+try {
+    Add-Type -TypeDefinition @'
+using System;
+using System.Runtime.InteropServices;
+public static class PhoenixProcHandle {
+  [DllImport("kernel32.dll", SetLastError = true)]
+  public static extern IntPtr OpenProcess(uint dwDesiredAccess, bool bInheritHandle, uint dwProcessId);
+  [DllImport("kernel32.dll", SetLastError = true)]
+  public static extern bool GetExitCodeProcess(IntPtr hProcess, out int lpExitCode);
+  [DllImport("kernel32.dll", SetLastError = true)]
+  public static extern bool CloseHandle(IntPtr hObject);
+}
+'@
+    $script:exitCodeHelper = $true
+} catch {
+    Log "exit-code helper unavailable: $($_.Exception.Message) (8B exit codes will be 'unavailable')"
+}
+$script:eightBHandle = [IntPtr]::Zero
+function Probe($url) {    try { $r = Invoke-RestMethod $url -TimeoutSec 6; return "$r" -ne '' } catch { return $false }
 }
 function GwPortUp {
-    $c = Get-NetTCPConnection -LocalPort 5096 -State Listen -ErrorAction SilentlyContinue
+    param([int]$Port)
+    $c = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
     return ($null -ne $c)
 }
+function ProbeGwTimed {
+    # Returns @{ok; ms}.  ok=false + port listening == STALL, not death.
+    $sw = [System.Diagnostics.Stopwatch]::StartNew()
+    $ok = $false
+    try {
+        Invoke-RestMethod "$script:base/api/mission/status" -Headers @{Authorization='Bearer local-verify'} -TimeoutSec $ProbeTimeoutSec | Out-Null
+        $ok = $true
+    } catch {
+        $ok = $false
+    }
+    $sw.Stop()
+    return [pscustomobject]@{ ok = $ok; ms = [int]$sw.ElapsedMilliseconds }
+}
 function ProbeGw {
-    try { Invoke-RestMethod "$base/api/mission/status" -Headers @{Authorization='Bearer local-verify'} -TimeoutSec 15 | Out-Null; return $true } catch { return $false }
+    # Kept for callers/tests: boolean form of ProbeGwTimed.
+    return (ProbeGwTimed).ok
+}
+function Sync-GatewayPort {
+    $p2 = $DefaultGatewayPort
+    if (Test-Path $portFile) {
+        $raw = (Get-Content -LiteralPath $portFile -Raw -ErrorAction SilentlyContinue).Trim()
+        if ($raw -match '^\d+$') { $p2 = [int]$raw }
+    }
+    if ($script:gwPort -ne $p2) { Log "gateway port now $p2 (wrapper rotation)" }
+    $script:gwPort = $p2
+    $script:base = "http://127.0.0.1:$p2"
+}
+function Get-WrapperProcess {
+    $wrapperPath = Join-Path $repo 'build\tmp\gateway_loop.ps1'
+    $procs = Get-CimInstance Win32_Process -Filter "Name='powershell.exe' OR Name='pwsh.exe'" -ErrorAction SilentlyContinue
+    return @($procs | Where-Object {
+        $_.CommandLine -and
+        $_.CommandLine.IndexOf($wrapperPath, [System.StringComparison]::OrdinalIgnoreCase) -ge 0
+    })
+}
+$script:wrapperPid = 0
+function WrapperRunning {
+    # CIM enumeration can lag a just-started powershell; remember the pid we
+    # started (and the wrapper's own gateway_wrapper.pid) so the supervisor
+    # never spawns a duplicate wrapper.
+    if ($script:wrapperPid -gt 0 -and (Get-Process -Id $script:wrapperPid -ErrorAction SilentlyContinue)) { return $true }
+    $hits = Get-WrapperProcess
+    if ($hits.Count -gt 0) {
+        $script:wrapperPid = [int]$hits[0].ProcessId
+        return $true
+    }
+    $pidFile = Join-Path $runDir 'gateway_wrapper.pid'
+    if (Test-Path $pidFile) {
+        $raw = (Get-Content -LiteralPath $pidFile -Raw -ErrorAction SilentlyContinue).Trim()
+        if ($raw -match '^\d+$' -and (Get-Process -Id ([int]$raw) -ErrorAction SilentlyContinue)) {
+            $script:wrapperPid = [int]$raw
+            return $true
+        }
+    }
+    return $false
+}
+function Read-WrapperChild {
+    if (Test-Path $childFile) {
+        try {
+            $j = Get-Content -LiteralPath $childFile -Raw -ErrorAction Stop | ConvertFrom-Json
+            if ($j -and $j.pid) { return $j }
+        } catch {}
+    }
+    # Fallback for an older wrapper: last "gateway started pid=<pid>" line.
+    $wl = Join-Path $runDir 'gateway_loop.log'
+    if (Test-Path $wl) {
+        try {
+            $m = Select-String -Path $wl -Pattern 'gateway started pid=(\d+)' -ErrorAction Stop | Select-Object -Last 1
+            if ($m) { return [pscustomobject]@{ pid = [int]$m.Matches[0].Groups[1].Value; bornUtc = $null; port = $null } }
+        } catch {}
+    }
+    return $null
+}
+function Get-ChildAgeSec {
+    param($Child)
+    if (-not $Child -or -not $Child.pid) { return $null }
+    $pid2 = [int]$Child.pid
+    if ($Child.bornUtc) {
+        try {
+            $born = [datetime]$Child.bornUtc
+            $age = [int]((Get-Date).ToUniversalTime() - $born.ToUniversalTime()).TotalSeconds
+            if ($age -lt 0) { $age = 0 }
+            return $age
+        } catch {}
+    }
+    if (-not $script:childFirstSeen.ContainsKey($pid2)) { $script:childFirstSeen[$pid2] = Get-Date }
+    return [int]((Get-Date) - $script:childFirstSeen[$pid2]).TotalSeconds
+}
+function Invoke-GdbCapture {
+    # Read-only stack capture; the exact command that identified the WAL wedge.
+    param([int]$TargetPid, [string]$OutFile)
+    $lines = New-Object System.Collections.Generic.List[string]
+    $lines.Add('# Phoenix ops-hardening stack capture')
+    $lines.Add('capturedAt=' + (Get-Date -Format o))
+    $lines.Add('targetPid=' + $TargetPid)
+    $lines.Add('command=gdb -p ' + $TargetPid + ' -batch -ex "thread apply all bt"')
+    $lines.Add('')
+    $gdb = Get-Command gdb -ErrorAction SilentlyContinue
+    if (-not $gdb) {
+        $lines.Add('gdb not found on PATH; capture skipped')
+        Set-Content -LiteralPath $OutFile -Value $lines -Encoding utf8
+        return
+    }
+    $lines.Add('gdbPath=' + $gdb.Source)
+    $job = Start-Job -ScriptBlock {
+        param($Gdb, $Pid2)
+        & $Gdb -p $Pid2 -batch -ex "thread apply all bt" 2>&1 | Out-String
+    } -ArgumentList $gdb.Source, $TargetPid
+    $done = Wait-Job -Job $job -Timeout 45
+    if ($done) {
+        $out = Receive-Job -Job $job
+        if ($out) { $lines.Add($out) }
+    } else {
+        $lines.Add('gdb attach TIMED OUT after 45s (target may be parked in kernel I/O)')
+    }
+    Remove-Job -Job $job -Force -ErrorAction SilentlyContinue
+    Set-Content -LiteralPath $OutFile -Value $lines -Encoding utf8
+}
+function Request-Recycle {
+    # Ask the WRAPPER to recycle its own child (it owns the pid).  The
+    # supervisor never kills the gateway; only the wrapper does.
+    param([string]$Reason, [int]$TargetPid, [string]$Detail)
+    $alive = $false
+    if ($TargetPid -gt 0) {
+        $alive = $null -ne (Get-Process -Id $TargetPid -ErrorAction SilentlyContinue)
+    }
+    if (-not $alive) {
+        Log "[recycle-request] skipped reason=$Reason targetPid=$TargetPid (target already gone)"
+        return $false
+    }
+    $req = [pscustomobject]@{
+        schema      = 1
+        reason      = $Reason
+        requestedAt = (Get-Date -Format o)
+        requestedBy = "supervisor:$PID"
+        targetPid   = $TargetPid
+        gatewayPort = $script:gwPort
+        detail      = $Detail
+    }
+    $tmp = Join-Path $runDir 'recycle.request.tmp'
+    $req | ConvertTo-Json -Compress | Set-Content -LiteralPath $tmp -Encoding utf8
+    Move-Item -LiteralPath $tmp -Destination $recycleFile -Force
+    Log "[recycle-request] reason=$Reason targetPid=$TargetPid port=$($script:gwPort) detail=$Detail"
+    return $true
+}
+function Stop-RecordedChild {
+    # Only for the case "wrapper gone, its child still alive": the child is an
+    # orphan and there is no wrapper to ask.  Kills the RECORDED pid (with a
+    # start-time guard against pid reuse) - never by image name.
+    param($Child)
+    if (-not $Child -or -not $Child.pid) { return }
+    $pid2 = [int]$Child.pid
+    $proc = Get-Process -Id $pid2 -ErrorAction SilentlyContinue
+    if (-not $proc) { Log "recorded child pid=$pid2 already gone"; return }
+    if ($Child.bornUtc) {
+        try {
+            $born = ([datetime]$Child.bornUtc).ToLocalTime()
+            $delta = [math]::Abs(($proc.StartTime - $born).TotalSeconds)
+            if ($delta -gt 90) {
+                Log "recorded child pid=$pid2 start-time mismatch (delta=${delta}s) -> refusing to kill (pid reuse)"
+                return
+            }
+        } catch {}
+    }
+    Log "stopping recorded orphan child pid=$pid2 (by recorded pid, never by image name)"
+    try {
+        Stop-Process -Id $pid2 -Force -ErrorAction Stop
+        Start-Sleep -Seconds 2
+    } catch {
+        Log "orphan stop failed pid=$pid2 : $($_.Exception.Message)"
+    }
+    if (Get-Process -Id $pid2 -ErrorAction SilentlyContinue) {
+        Log "TERMINATION-HUNG pid=$pid2 still alive after Stop-Process -Force (kernel I/O); wrapper rotates port on respawn"
+    }
+}
+function Invoke-BootWatchdog {
+    param($Child, [int]$AgeSec)
+    $childPid = [int]$Child.pid
+    $script:bootActionPid = $childPid
+    New-Item -ItemType Directory -Force $stacksDir | Out-Null
+    $stamp = Get-Date -Format 'yyyyMMdd_HHmmss'
+    $stackFile = Join-Path $stacksDir ("boot_{0}_pid{1}.txt" -f $stamp, $childPid)
+    Log "[boot-watchdog] port $($script:gwPort) has no listener ageSec=$AgeSec after 'gateway started pid=$childPid' (>${BootWatchdogSec}s) -> gdb capture $stackFile"
+    Invoke-GdbCapture -TargetPid $childPid -OutFile $stackFile
+    if (Request-Recycle -Reason 'boot-watchdog' -TargetPid $childPid -Detail "no listener on port $($script:gwPort) ${AgeSec}s after gateway start") {
+        Log "[boot-watchdog] wrapper recycle requested pid=$childPid (stack=$stackFile)"
+        $script:bootActions = $script:bootActions + 1
+    }
+}
+function Check-Gateway {
+    $wrapperUp = WrapperRunning
+    if (-not $wrapperUp) {
+        $child0 = Read-WrapperChild
+        if ($child0 -and $child0.pid -and (Get-Process -Id ([int]$child0.pid) -ErrorAction SilentlyContinue)) {
+            Log "gateway wrapper not running but recorded child pid=$($child0.pid) is alive -> recycle orphan by recorded pid"
+            Stop-RecordedChild $child0
+        }
+        StartGw
+        Start-Sleep -Seconds 1
+    }
+    $child = Read-WrapperChild
+    $childPid = 0
+    if ($child -and $child.pid) { $childPid = [int]$child.pid }
+    $childAlive = $false
+    if ($childPid -gt 0) {
+        $childAlive = $null -ne (Get-Process -Id $childPid -ErrorAction SilentlyContinue)
+    }
+    $portUp = GwPortUp $script:gwPort
+    if (-not $portUp) {
+        # No listener: either still booting or dead.  A single probe never
+        # restarts; the wrapper's child is recycled only after the boot
+        # watchdog window ("gateway started pid=<pid>" + BootWatchdogSec).
+        if ($script:stallCount -gt 0) {
+            $script:stallCount = 0
+            $script:stallWindowStart = $null
+        }
+        $ageSec = Get-ChildAgeSec $child
+        if ($childAlive -and $ageSec -ne $null -and $ageSec -ge $BootWatchdogSec) {
+            if ($script:bootActionPid -ne $childPid) { Invoke-BootWatchdog $child ([int]$ageSec) }
+        } elseif ($script:lastDownLoggedPid -ne $childPid) {
+            $ageText = 'unknown'
+            if ($ageSec -ne $null) { $ageText = "$ageSec" }
+            Log "gateway port DOWN pid=$childPid ageSec=$ageText -> boot watch (recycle only after ${BootWatchdogSec}s)"
+            $script:lastDownLoggedPid = $childPid
+        }
+        return
+    }
+    $script:lastDownLoggedPid = 0
+    $r = ProbeGwTimed
+    if ($r.ok) {
+        if ($script:stallCount -gt 0) {
+            Log "gateway recovered after $($script:stallCount) consecutive STALL probe(s) (no restart)"
+        }
+        $script:stallCount = 0
+        $script:stallWindowStart = $null
+        if ($LogHealthy) { Log "gateway healthy pid=$childPid port=$($script:gwPort) probeMs=$($r.ms)" }
+        return
+    }
+    # Port listening + request slow == STALL.  2026-11-21 lesson: a single slow
+    # probe must NEVER restart a healthy process; only StallThreshold
+    # consecutive STALL probes within StallWindowSec ask the wrapper to recycle.
+    if ($null -eq $script:stallWindowStart) { $script:stallWindowStart = Get-Date }
+    $script:stallCount = $script:stallCount + 1
+    $windowSec = [int]((Get-Date) - $script:stallWindowStart).TotalSeconds
+    Log "gateway STALL (port listening, request slow) -> no restart (consecutive=$($script:stallCount)/$StallThreshold windowSec=$windowSec latencyMs=$($r.ms) pid=$childPid)"
+    if ($script:stallCount -lt $StallThreshold) { return }
+    if ($windowSec -gt $StallWindowSec) {
+        Log "[stall-action] window ${StallWindowSec}s exceeded; counter restarts at 1 (no restart)"
+        $script:stallWindowStart = Get-Date
+        $script:stallCount = 1
+        return
+    }
+    if ($script:stallActionPid -eq $childPid -and $childPid -gt 0) {
+        Log "[stall-action] suppressed: a recycle was already requested for pid=$childPid"
+        return
+    }
+    New-Item -ItemType Directory -Force $stacksDir | Out-Null
+    $stamp = Get-Date -Format 'yyyyMMdd_HHmmss'
+    $stackFile = Join-Path $stacksDir ("stall_{0}_pid{1}.txt" -f $stamp, $childPid)
+    Invoke-GdbCapture -TargetPid $childPid -OutFile $stackFile
+    if (Request-Recycle -Reason 'stall-action' -TargetPid $childPid -Detail "$($script:stallCount) consecutive STALL probes in ${windowSec}s latencyMs=$($r.ms)") {
+        Log "[stall-action] $($script:stallCount) consecutive STALL probes -> wrapper recycle pid=$childPid (stack=$stackFile)"
+        $script:stallActionPid = $childPid
+        $script:stallActions = $script:stallActions + 1
+    }
+    $script:stallCount = 0
+    $script:stallWindowStart = $null
 }
 function Start8B {
     $env:PATH = 'C:\Program Files\NVIDIA GPU Computing Toolkit\CUDA\v13.5\bin\x64;C:\Program Files\NVIDIA GPU Computing Toolkit\CUDA\v13.5\bin;' + $env:PATH
-    # kill only the process that owns port 8082 (never the coder's 8093)
+    # kill only the process that owns port 8082 (never by image name: a name
+    # sweep also matches iso/cov instances)
     Get-NetTCPConnection -LocalPort 8082 -State Listen -ErrorAction SilentlyContinue | Select-Object -ExpandProperty OwningProcess -Unique | ForEach-Object { Stop-Process -Id $_ -Force -ErrorAction SilentlyContinue }
+    if ($script:eightBProcess) {
+        try { $script:eightBProcess.Dispose() } catch {}
+        $script:eightBProcess = $null
+    }
+    if ($script:eightBHandle -ne [IntPtr]::Zero -and $script:exitCodeHelper) {
+        try { [PhoenixProcHandle]::CloseHandle($script:eightBHandle) | Out-Null } catch {}
+        $script:eightBHandle = [IntPtr]::Zero
+    }
     $p = Start-Process -FilePath (Join-Path $repo 'outsides\llamacpp\build-cuda\bin\Release\llama-server.exe') `
         -ArgumentList @('-m', (Join-Path $repo 'GGUF_models\blobs\sha256-667b0c1932bc6ffc593ed1d03f895bf2dc8dc6df21db3042284a6f4416b06a29'), '--host','127.0.0.1','--port','8082','--ctx-size','2048','--parallel','3','--threads','8','--n-gpu-layers','99') `
         -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $runDir '8b.log') -RedirectStandardError (Join-Path $runDir '8b.err.log')
-    Log "8B started pid=$($p.Id)"
-    if ($p) { $p.Dispose() }   # release the handle -> no zombie process object
+    if ($p) {
+        # Keep the Process object alive (do NOT Dispose) and hold our own
+        # process handle: with redirection, Process.ExitCode is null in PS 5.1.
+        $script:eightBProcess = $p
+        $script:eightBPid = $p.Id
+        $script:eightBStartedAt = Get-Date
+        if ($script:exitCodeHelper) {
+            try { $script:eightBHandle = [PhoenixProcHandle]::OpenProcess(0x1000, $false, [uint32]$p.Id) } catch {}
+        }
+        Log "8B started pid=$($p.Id)"
+    }
 }
 function StartCoder {
     $env:PATH = 'C:\Program Files\NVIDIA GPU Computing Toolkit\CUDA\v13.5\bin\x64;C:\Program Files\NVIDIA GPU Computing Toolkit\CUDA\v13.5\bin;' + $env:PATH
@@ -60,27 +423,79 @@ function StartGw {
     # Start the ONE respawn wrapper (gateway_loop.ps1); it owns the gateway
     # child and reaps it on every exit, so restarts never leak process
     # handles or inherited listening sockets (the 2026-11-09 zombie pile).
-    $wrap = Get-CimInstance Win32_Process -Filter "Name='powershell.exe'" |
-        Where-Object { $_.CommandLine -like '*gateway_loop.ps1*' }
-    if ($wrap) { Log "gateway wrapper already running pid=$($wrap.ProcessId)"; return }
-    Get-Process phoenix_main -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
-    $p = Start-Process -FilePath 'powershell' -ArgumentList '-NoProfile','-ExecutionPolicy','Bypass','-File',(Join-Path $repo 'build\tmp\gateway_loop.ps1') -WindowStyle Hidden -PassThru
+    $existing = Get-WrapperProcess
+    if ($existing.Count -gt 0) { Log "gateway wrapper already running pid=$($existing[0].ProcessId)"; return }
+    $wrapperPath = Join-Path $repo 'build\tmp\gateway_loop.ps1'
+    $argLine = '-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "{0}"' -f $wrapperPath
+    $p = Start-Process -FilePath 'powershell' -ArgumentList $argLine -WindowStyle Hidden -PassThru
+    if ($p) { $script:wrapperPid = $p.Id }
     Log "gateway wrapper started pid=$($p.Id)"
     if ($p) { $p.Dispose() }
 }
+function Get-8BCrashLine {
+    # A "crash line" = the child itself said why it died.  When there is none,
+    # the parent logs the exit code so the disappearance is never silent.
+    $markers = 'GGML_ASSERT|terminate called|Access violation|access violation|fatal error|Fatal error|CUDA error|out of memory|OutOfMemory|unhandled exception|Aborted|SIGSEGV|assertion'
+    foreach ($name in @('8b.err.log', '8b.log')) {
+        $path = Join-Path $runDir $name
+        if (-not (Test-Path $path)) { continue }
+        try {
+            $tail = Get-Content -LiteralPath $path -Tail 40 -ErrorAction Stop
+            foreach ($line in $tail) {
+                if ($line -match $markers) { return "$name : $line" }
+            }
+        } catch {}
+    }
+    return $null
+}
+function Check8BDeath {
+    if (-not $script:eightBProcess) { return }
+    $p = $script:eightBProcess
+    $exited = $false
+    try { $p.Refresh(); $exited = $p.HasExited } catch { $exited = $false }
+    if (-not $exited) { return }
+    $code = 'unavailable'
+    if ($script:exitCodeHelper -and $script:eightBHandle -ne [IntPtr]::Zero) {
+        $rawCode = 0
+        try {
+            if ([PhoenixProcHandle]::GetExitCodeProcess($script:eightBHandle, [ref]$rawCode)) { $code = [int]$rawCode }
+        } catch {}
+        try { [PhoenixProcHandle]::CloseHandle($script:eightBHandle) | Out-Null } catch {}
+        $script:eightBHandle = [IntPtr]::Zero
+    } else {
+        try { if ($null -ne $p.ExitCode) { $code = [int]$p.ExitCode } } catch {}
+    }
+    $uptime = ''
+    if ($script:eightBStartedAt) { $uptime = ' uptimeSec=' + [int]((Get-Date) - $script:eightBStartedAt).TotalSeconds }
+    $crash = Get-8BCrashLine
+    if ($crash) {
+        Log "8B gone pid=$($script:eightBPid) exitCode=$code$uptime crashLine=`"$crash`" -> restart"
+    } else {
+        Log "8B gone pid=$($script:eightBPid) exitCode=$code$uptime (no crash line in 8b.err.log/8b.log) -> restart"
+    }
+    try { $p.Dispose() } catch {}
+    $script:eightBProcess = $null
+    $script:eightBPid = 0
+    $script:eightBStartedAt = $null
+}
 function HealthCheck {
-    if (-not (Probe 'http://127.0.0.1:8082/health')) { Log '8B down -> restart'; Start8B; Start-Sleep 60 }
-    if (-not (Probe 'http://127.0.0.1:8093/health')) { Log 'coder down -> restart'; StartCoder; Start-Sleep 60 }
-    if (-not (GwPortUp)) {
-        Log 'gateway port DOWN -> restart'
-        StartGw; Start-Sleep 120
-    } elseif (-not (ProbeGw)) {
-        # 2026-11-21 incident: 6-20 s HTTP stalls (4-thread event loop saturation) made a single
-        # short probe look like a dead gateway, so the supervisor restarted a HEALTHY process.
-        # Port listening + slow response = STALL, not death: log only, let the wrapper's own
-        # multi-failure liveness rule decide.
-        Log 'gateway STALL (port listening, request slow) -> no restart'
+    Sync-GatewayPort
+    if ($Manage8B) {
+        if ($script:eightBProcess) { Check8BDeath }
+        if (-not (Probe 'http://127.0.0.1:8082/health')) {
+            if ($script:eightBProcess) {
+                Log '8B health probe failed but recorded child is alive -> restart (existing path)'
+            } else {
+                Log '8B down -> restart'
+            }
+            Start8B
+            Start-Sleep 60
+        }
+    }
+    if ($ManageCoder) {
+        if (-not (Probe 'http://127.0.0.1:8093/health')) { Log 'coder down -> restart'; StartCoder; Start-Sleep 60 }
     }
+    Check-Gateway
     $st = Join-Path $repo 'runtime_store\autonomy_state.json'
     if (Test-Path $st) {
         $sz = (Get-Item $st).Length
@@ -94,7 +509,7 @@ function HealthCheck {
 function ChatMsg($msg, $sid) {
     $body = @{ message = $msg; sessionId = $sid; maxTokens = 200 } | ConvertTo-Json -Depth 5
     try {
-        Invoke-RestMethod "$base/api/chat" -Method POST -Headers @{Authorization='Bearer local-verify'} `
+        Invoke-RestMethod "$script:base/api/chat" -Method POST -Headers @{Authorization='Bearer local-verify'} `
             -ContentType 'application/json' -Body $body -TimeoutSec 90 | Out-Null
         return $true
     } catch { return $false }
@@ -102,12 +517,43 @@ function ChatMsg($msg, $sid) {
 function AssignMission($id, $goal) {
     try {
         $body = @{ id = $id; goal = $goal } | ConvertTo-Json
-        Invoke-RestMethod "$base/api/mission/assign" -Method POST -Headers @{Authorization='Bearer local-verify'} `
+        Invoke-RestMethod "$script:base/api/mission/assign" -Method POST -Headers @{Authorization='Bearer local-verify'} `
             -ContentType 'application/json' -Body $body -TimeoutSec 20 | Out-Null
         return $true
     } catch { return $false }
 }
 
+# ---- parent-side 8B self-test (ops verification; never touches :8082) -----
+# Mirrors Start8B exactly, including the file redirection (the case where
+# Process.ExitCode is null on PowerShell 5.1 - the whole point of the helper).
+if ($SelfTest8B) {
+    Log 'selftest-8b: starting dummy child that exits 3 with no crash line'
+    $dummy = Start-Process -FilePath 'powershell' -ArgumentList '-NoProfile -Command "Start-Sleep -Milliseconds 300; exit 3"' -WindowStyle Hidden -PassThru `
+        -RedirectStandardOutput (Join-Path $runDir '8b.selftest.log') -RedirectStandardError (Join-Path $runDir '8b.selftest.err.log')
+    $dummyId = $dummy.Id
+    $script:eightBProcess = $dummy
+    $script:eightBPid = $dummyId
+    $script:eightBStartedAt = Get-Date
+    $script:eightBHandle = [IntPtr]::Zero
+    if ($script:exitCodeHelper) {
+        try { $script:eightBHandle = [PhoenixProcHandle]::OpenProcess(0x1000, $false, [uint32]$dummyId) } catch {}
+    }
+    Start-Sleep -Seconds 3
+    Check8BDeath
+    Log "selftest-8b: done (pid=$dummyId); expected an '8B gone ... exitCode=3 (no crash line ...)' line above"
+    Write-Output "selftest-8b log=$supLog"
+    exit 0
+}
+
+# ---- probe-only mode (rehearsal / on-demand verification) ---------------
+if ($ProbeEverySec -gt 0) {
+    Log "probe-only mode every ${ProbeEverySec}s (rehearsal; Manage8B=$Manage8B ManageCoder=$ManageCoder BootWatchdogSec=$BootWatchdogSec StallThreshold=$StallThreshold/$StallWindowSec s)"
+    while ($true) {
+        try { HealthCheck } catch { Log "probe-only exception: $($_.Exception.Message)" }
+        Start-Sleep -Seconds $ProbeEverySec
+    }
+}
+
 # ---- the quantity-based phases -------------------------------------------
 # train : 60 items (short self-mod + long completion missions + test
 #         questions) -> roughly 2 hours of GPU work per round.
@@ -137,7 +583,7 @@ $item = 0
 while ($true) {
     try {
         # follow the wrapper's rotated port
-        if (Test-Path $portFile) { $p2 = (Get-Content $portFile -Raw).Trim(); if ($p2) { $base = "http://127.0.0.1:$p2" } }
+        Sync-GatewayPort
         if ($item -eq 0 -or ($item % 5) -eq 0) { HealthCheck }
         switch ($phase) {
             'train' {
@@ -150,7 +596,7 @@ while ($true) {
                 $running = 0
                 $runIds = @()
                 try {
-                    $st = Invoke-RestMethod "$base/api/mission/status" -Headers @{Authorization='Bearer local-verify'} -TimeoutSec 10
+                    $st = Invoke-RestMethod "$script:base/api/mission/status" -Headers @{Authorization='Bearer local-verify'} -TimeoutSec 10
                     $runIds = @($st.result.missions | Where-Object { $_.stats.mission.state -eq 1 } | ForEach-Object { $_.id })
                     $running = $runIds.Count
                 } catch {}
@@ -161,7 +607,7 @@ while ($true) {
                     $running = $running - $old.Count
                     foreach ($rid in $old) {
                         try {
-                            Invoke-RestMethod "$base/api/mission/report" -Method POST -Headers @{Authorization='Bearer local-verify'} `
+                            Invoke-RestMethod "$script:base/api/mission/report" -Method POST -Headers @{Authorization='Bearer local-verify'} `
                                 -ContentType 'application/json' -Body (@{missionId=$rid;goalAchieved=$false;summary="auto-retired"}|ConvertTo-Json) -TimeoutSec 15 | Out-Null
                         } catch {}
                     }
@@ -177,7 +623,7 @@ while ($true) {
                     }
                 }
                 try {
-                    Invoke-RestMethod "$base/api/cognition/autonomy/loop" -Method POST -Headers @{Authorization='Bearer local-verify'} `
+                    Invoke-RestMethod "$script:base/api/cognition/autonomy/loop" -Method POST -Headers @{Authorization='Bearer local-verify'} `
                         -ContentType 'application/json' -Body '{"action":"start"}' -TimeoutSec 20 | Out-Null
                 } catch {}
                 # Parallel chats (fill the remaining slots while the missions run).
@@ -185,12 +631,12 @@ while ($true) {
                 for ($c = 0; $c -lt 1; $c++) {
                     $q = "Question $round-$c : what is $((($round * 60 + $c) % 20) + 1) times 3? Answer with the number."
                     $jobs += Start-Job -ScriptBlock {
-                        param($m, $s)
+                        param($m, $s, $b)
                         try {
-                            Invoke-RestMethod "$base/api/chat" -Method POST -Headers @{Authorization='Bearer local-verify'} `
+                            Invoke-RestMethod "$b/api/chat" -Method POST -Headers @{Authorization='Bearer local-verify'} `
                                 -ContentType 'application/json' -Body (@{message=$m;sessionId=$s;maxTokens=200}|ConvertTo-Json) -TimeoutSec 90 | Out-Null
                         } catch {}
-                    } -ArgumentList $q, "chat-$round-$c"
+                    } -ArgumentList $q, "chat-$round-$c", $script:base
                 }
                 $jobs | Wait-Job -Timeout 30 | Out-Null
                 $jobs | Remove-Job -Force
@@ -218,35 +664,3 @@ while ($true) {
         Log "supervisor exception: $($_.Exception.Message)"
     }
 }
-
-
-
-
-
-
-
-
-
-
-
-
-
-
-
-
-
-
-
-
-
-
-
-
-
-
-
-
-
-
-
-
```

