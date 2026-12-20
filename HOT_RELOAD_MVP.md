# HOT_RELOAD_MVP — Phoenix config/feature hot reload

Date: 2026-12-20
Workspace: `E:\079\phoenix_hot_reload_mvp` (full physical copy of production)
Code commit: `a3877f7` (branch `hot-reload-mvp`)
Status: **config/feature-flag hot reload implemented, built, and proven in one
process without restart.** True C++ code hot swap is explicitly **out of
scope** for this MVP.

## 0. Result in one paragraph

`config/phoenix.json` changes now reach an already-running process through a
serialized, validated, atomic reload path with last-good fallback and logging.
The three requested existing flags are covered: `io.matrix.direct`,
`io.decomp.graphWindow` (plus the other `io.decomp.*` knobs), and the C21
host-hook enable (`io.lineageHostHook.enabled`). The proof rewrote a working
config derived from production, observed all three flags flip
`false → true` in the **same probe PID** (generation `1 → 2`), confirmed that
invalid JSON and a mistyped flag were rejected while the last-good flags stayed
`true`, then rolled all three flags back to `false` in the same PID
(generation `3`). Defaults and `config/phoenix.json` were not changed.

## 1. Constraints and workspace

- Production referenced by the task: `E:\079\v6.0Alixander\phoenix`.
  This work did not write to it, did not restart or signal its gateway, did not
  run A/B, and did not change any gate. The production
  `config/phoenix.json` SHA-256 stayed
  `5FB2CA2AA8ABED7A6CAFB837A34156451385139EC9058A00EA3E458C4DA97057`.
  Production gateway processes were running both before and after this work;
  this task did not signal or restart them (process IDs observed at the end
  differed from the start, concurrent with unrelated activity by others).
  That unrelated activity also advanced production's `main` (196 → 197 ahead
  of origin) and left unrelated local modifications; this task made none of
  those changes and did not copy them after its baseline snapshot.
- Baseline commit at copy time: `16df8b7943c1c93cebaee278984fe983e2d0dbfb`
  (`main`, 196 commits ahead of `origin/main`).
- The copy is a full physical copy (not a git worktree), made with:
  `robocopy E:\079\v6.0Alixander\phoenix E:\079\phoenix_hot_reload_mvp /E /XJ /R:1 /W:1 /MT:16 /NFL /NDL /NP /NJH /NJS /COPY:DAT /DCOPY:DAT`.
  Robocopy returned **9** because production was live during the copy: a few
  `runtime_store` files could not be copied consistently
  (`ai_store.sqlite-shm`, `frontend_world_model.sqlite-shm`, and a number of
  ephemeral `mission_workspace\...\deliverable.md` files that disappeared
  during enumeration). All git-tracked source/config/build-input files were
  present and `git status` was clean immediately before this work.
- Local git in the copy: branch `hot-reload-mvp`, baseline rollback branch
  `hot-reload-mvp-rollback-16df8b7`, baseline tag
  `hot-reload-mvp-baseline-16df8b7`. Origin points at GitHub but **no push was
  performed**.

## 2. What changed

| File | Change |
|---|---|
| `phoenix_config.hpp` | Serialized reload with stable read, deep merge, hot-key type validation, last-good fallback, change logging, content-fingerprint watcher trigger, content-derived last-seen state, signal-safe reload request, SIGHUP handler, shared watcher helper, generation counter, safe `findJson` copy API; removed raw `getJsonPtr` escape hatch. |
| `io_decomp_config.hpp` | Added generation-aware `io::decomp::live()`; `load()` remains the one-shot startup/test resolver. |
| `meme_lineage_host_hook.hpp/.cpp` | Added `refreshFromConfig()` and generation-based lazy refresh of `io.lineageHostHook.*`; unrelated reloads do not reset C21 counters or reload its side table. |
| `main.cpp` | Includes the C21 hook header. |
| `main_hub_parts/111_class_gatewayserver.inc` | Reload hook refreshes C21; watcher now uses the shared `startConfigReloadWatcher()` helper (which also installs the POSIX SIGHUP handler). |
| `main_hub_parts/116_section_tail.inc` | `ioDecompConfig()` now returns `io::decomp::live()` instead of a process-lifetime cache. |
| `addons/ThePlugInForSecurity/security_addon.cpp` | Uses the safe `findJson` copy instead of the removed raw pointer. |
| `doc/v10.2/hot_reload_mvp.md` | Design doc (algorithm, validation, concurrency, limitations, rollback). |
| `tests/gtest/unit/runtime/test_config_hot_reload.cpp` | 4 unit/concurrency tests. |
| `tools/hot_reload_probe.cpp`, `tools/hot_reload_mvp_proof.py` | Process-level proof harness and driver. |
| `tools/build_hot_reload_mvp.ps1/.sh` | Focused build scripts that do **not** run `compile.bat`. |

### 2.1 Why `compile.bat` was not used

`compile.bat` starts with `taskkill /IM phoenix_main.exe /F`, which would kill
the running production gateway and other `phoenix_main.exe` processes on the
machine. It is also a single monolithic compile of every source. The focused
build and manual integration compile checks below avoid both problems.
The new test file is automatically picked up by `compile_gtest.bat`'s existing
recursive `tests\gtest\*.cpp` scan; no source-list edit is required.

## 3. Design summary

Full design: `doc/v10.2/hot_reload_mvp.md`. Key points:

- Readers take an atomic `shared_ptr` to an immutable JSON snapshot; the loader
  swaps the pointer only after parsing, merging, and validation succeed.
- One mutex serializes reload attempts. The signal handler only sets an atomic
  request flag; the watcher thread does the I/O.
- The watcher compares a content fingerprint (exists/size/FNV-1a hash), not
  mtime alone, because filesystem timestamps can be coarse. The last-seen
  fingerprint is taken from the exact bytes parsed, so a write landing between
  read and swap is not swallowed.
- Validation rejects the whole reload when a present hot key has the wrong JSON
  type. Parse/stat/schema failures keep the last-good snapshot and log a
  rejection.
- Hot coverage: `io.matrix.direct` already resolves per packet; `io.decomp.*`
  uses the generation-keyed thread-local `live()` cache; C21 refreshes from
  config on generation change and from the gateway reload hook.

## 4. Build verification

All builds were run in the copy, with MSYS2 `g++ 16.1.0`.

| Check | Result |
|---|---|
| `powershell -File tools\build_hot_reload_mvp.ps1` | **exit 0**; built `build\hot_reload_probe.exe` and `build\hot_reload_gtest.exe` |
| `g++ -fsyntax-only ... main.cpp` (full gateway TU, production flags) | **exit 0**, 35.9 s, no diagnostics in log |
| `g++ -fsyntax-only ... addons\ThePlugInForSecurity\security_addon.cpp` | **exit 0**, no diagnostics |
| Focused gtest runner | **4/4 passed** (see section 5) |
| Full gateway link (`phoenix_main_mvp.exe`, `-O0`) | **exit 0**, 1002.9 s, output exists |

### 4.1 Full gateway link

Command: the production compile command with paths redirected to the copy,
`-O0`, and (because the copied `build\compile_sources.txt` was stale) a
response file with `meme_lineage_host_hook.cpp` appended. Output:
`build\hot_reload_mvp\phoenix_main_mvp.exe`. Log:
`build\hot_reload_mvp\full_build2.log`.
Result: **FULL_BUILD2_EXIT=0, elapsed_sec=1002.9**. The build emitted only
pre-existing warnings (Python deprecation, OpenCV enum conversion, existing
lambda-capture warnings, and one narrowing warning in `autonomy_stack.cpp`).

The first full-link attempt (log `build\hot_reload_mvp\full_build.log`) failed
only at the link step with undefined references to
`phoenix::memetic::lineage_host::lineageHostHook()` and
`LineageHostHook::refreshFromConfig()` because the copied
`build\compile_sources.txt` predates C21 and omits
`meme_lineage_host_hook.cpp`. The current `compile.bat` `COMMON_SOURCES` list
does include it; the corrected response file appended it and the retry linked
successfully. This is a stale generated build artifact in the copy, not a
source error.

## 5. Unit and integration tests

`tests/gtest/unit/runtime/test_config_hot_reload.cpp` — **4/4 passed**:

- `AtomicSwapValidationAndLastGoodFallback`: flags flip; invalid JSON rejected;
  wrong `io.matrix.direct` type rejected; rollback applied.
- `ContentFingerprintAndSignalRequestsDriveReload`: fingerprint-driven reload;
  signal request (`requestReload()`, the SIGHUP flag) triggers reload even with
  no file change.
- `HostHookRefreshesOnlyWhenSettingsChange`: C21 enable/disable refresh; a
  second refresh with unchanged settings returns false.
- `ConcurrentReadersDuringRepeatedReloads`: 4 reader threads during 40 reloads.

The process-level integration proof (`tools/hot_reload_mvp_proof.py`) starts
`build\hot_reload_probe.exe`; the probe runs the same
`phoenix::startConfigReloadWatcher()` helper and the real flag resolvers as the
gateway, and remains alive across all writes.

## 6. Exact hot-reload proof (write config → flag changes, no restart)

Evidence: `research/hot_reload_mvp/evidence/proof.json` and
`research/hot_reload_mvp/evidence/probe_stdout.txt`.

- Working config is derived from production `config/phoenix.json`; it only adds
  explicit `false` values for the three MVP flags. The production template was
  not modified (SHA-256 before == after).
- The three target env vars were absent in the probe, so the flags were
  config-driven.
- Watcher interval: **2000 ms**, the gateway default.
- Probe PID: **115580**, unchanged for every observation.
- Working-config SHA-256 initial and final:
  `5ad831cc564fcffb92bd18d93bbbdfc609de636fff62ca45e135a3e7c9b0e873`.

| Step | Config write | Observed state (same PID 115580) |
|---|---|---|
| initial | flags false | `generation=1, matrixDirect=false, graphWindow=false, hostHookEnabled=false` |
| enable | flags true | `generation=2, matrixDirect=true, graphWindow=true, hostHookEnabled=true` |
| invalid JSON | `{"io": {"matrix": ` | rejected; generation stayed 2; last-good flags stayed true |
| wrong type | `io.matrix.direct = "yes"` | rejected (`invalid type for io.matrix.direct (expected bool)`); generation stayed 2; last-good stayed true |
| rollback | flags false | `generation=3, matrixDirect=false, graphWindow=false, hostHookEnabled=false` |

Raw log:

```text
PROBE_STATE {"seq":1,"tag":"initial","pid":115580,"generation":1,"matrixDirect":false,"graphWindow":false,"hostHookEnabled":false,...}
[config] hot reload applied generation=2 contentChanged=true changed=[io.matrix.direct:false->true io.decomp.graphWindow:false->true io.lineageHostHook.enabled:false->true] ...
PROBE_STATE {"seq":2,"tag":"reload_hook","pid":115580,"generation":2,"matrixDirect":true,"graphWindow":true,"hostHookEnabled":true,...}
[config] hot reload rejected: base: invalid JSON: ...; keeping generation=2 (last-good)
[config] hot reload rejected: invalid type for io.matrix.direct (expected bool); keeping generation=2 (last-good)
[config] hot reload applied generation=3 contentChanged=true changed=[io.matrix.direct:true->false io.decomp.graphWindow:true->false io.lineageHostHook.enabled:true->false] ...
PROBE_STATE {"seq":3,"tag":"reload_hook","pid":115580,"generation":3,"matrixDirect":false,"graphWindow":false,"hostHookEnabled":false,...}
```

`proof.json` asserts: flags false→true in same PID; invalid JSON rejected and
last-good kept; invalid type rejected and last-good kept; rollback true→false
in same PID; production config unchanged. Probe exit code 0.

## 7. Rollback

- Runtime: write the previous value to `config/phoenix.json` (or restore the
  original file). The watcher applies it with no restart; step 5 of the proof is
  exactly this rollback.
- Code: the copy keeps baseline branch/tag
  `hot-reload-mvp-rollback-16df8b7` /
  `hot-reload-mvp-baseline-16df8b7` at `16df8b7`. To abandon the change in the
  copy, check out that ref (and remove untracked new files if desired). No push
  happened, so nothing in a shared remote changed.
- Deployment rollback for the future production merge: revert the code commit
  (`a3877f7`); the production config was never modified by this work.

## 8. Limitations and follow-ups

- **True code hot swap is not implemented** and is out of scope. Only config
  keys/feature flags are hot.
- Environment variables still override config and remain startup-only; if
  `AI_IO_MATRIX_DIRECT`, `AI_IO_DECOMP_GRAPH_WINDOW` or
  `AI_LINEAGE_HOST_HOOK_ENABLED` is set, the file value cannot change it.
- Validation covers the MVP hot-key schema, not every config key; unknown keys
  remain forward-compatible. Other values retain existing `cfgOr` fallback
  semantics.
- `phoenix_tuned.json`, auth/secret settings, thread counts, model weights and
  other startup-only values are not reloaded by this watcher.
- On Windows there is no SIGHUP; the file watcher is the trigger. The POSIX
  SIGHUP handler is implemented but this run was on Windows and therefore
  exercised the same request flag via `requestReload()` rather than a real
  signal.
- The concurrency test is functional; a ThreadSanitizer run is not available in
  the Windows MSYS2 build used here.
- The copy's live `runtime_store` had the transient lock/deletion omissions
  described in section 1; the code/build/config tree and the evidence are
  complete.

## 9. Deliverables map

- Design: `doc/v10.2/hot_reload_mvp.md`
- Implementation: `phoenix_config.hpp`, `io_decomp_config.hpp`,
  `meme_lineage_host_hook.{hpp,cpp}`, `main.cpp`,
  `main_hub_parts/111_class_gatewayserver.inc`,
  `main_hub_parts/116_section_tail.inc`,
  `addons/ThePlugInForSecurity/security_addon.cpp`
- Tests: `tests/gtest/unit/runtime/test_config_hot_reload.cpp`
- Scripts: `tools/hot_reload_mvp_proof.py`, `tools/hot_reload_probe.cpp`,
  `tools/build_hot_reload_mvp.ps1`, `tools/build_hot_reload_mvp.sh`
- Evidence: `research/hot_reload_mvp/evidence/proof.json`,
  `research/hot_reload_mvp/evidence/probe_stdout.txt`,
  `research/hot_reload_mvp/evidence/gtest.txt`,
  `research/hot_reload_mvp/evidence/build_checks.txt`,
  `research/hot_reload_mvp/evidence/full_build_summary.txt`
- Report: this file.
