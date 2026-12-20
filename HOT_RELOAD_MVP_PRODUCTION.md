# HOT_RELOAD_MVP_PRODUCTION — production merge, stage build, deploy and rollback

Date: 2026-12-20
Production tree: `E:\079\v6.0Alixander\phoenix`
Status: **merged to production local `main`; staged production binary built in a
separate location; production not restarted; hot reload is still OFF until the
explicit deployment opt-in is added.** No push, no 8B, no supervisor restart.
**Deployment is deliberately deferred while the process-isolation handover
(PhoenixGateway owner cutover) is pending; do not run section 4 yet.**

## 1. Merge

- Production baseline before this merge: `ad0e80595e38455ed7a382bcf962745f141a15e8`
  (`feat(a5): deliver goal-seeded outline in mission prompt behind opt-in gate`).
- Source branch: `hot-reload-mvp-source` fetched locally from the full-copy
  branch `hot-reload-mvp` at `c0e4fca`. No remote/network push.
- Merge commit: `8fd1e4c3adac52385124b8f1460f768fa2e8826c`
  (`merge: hot-reload MVP onto A5 production main`).
- Follow-up opt-in commit: `901aa8e5d32899efc7afd53cf84081d7ec068223`
  (`feat(config): gate hot reload behind explicit production opt-in`).
- Rollback refs (already present in production local git):
  - branch `hot-reload-prod-rollback-ad0e805`
  - tag `hot-reload-prod-baseline-ad0e805`
  - both point at `ad0e805...`.
- A5 and hot-reload changes in `main_hub_parts/111_class_gatewayserver.inc`
  and `main_hub_parts/116_section_tail.inc` auto-merged with no conflicts.

### 1.1 What the merge did NOT change

- `config/phoenix.json` was not changed by either commit; SHA-256 remained
  `5FB2CA2AA8ABED7A6CAFB837A34156451385139EC9058A00EA3E458C4DA97057`.
  The `w5_production_armed` research profile was not changed by either commit.
- No feature defaults for Matrix/A5/C21 were enabled.
- Pre-existing/concurrent local modifications in the production worktree were
  left untracked/unstaged and were not included in the merge commits. These
  included `build/tmp/supervisor.ps1`, `config/research/w5_production_armed.json`,
  `compile.bat`, `start_079_oneclick.bat`, `tools/start_079_launcher.py`,
  `doc/v10.1/SUPERVISOR_CODE_BRIDGE.md`, and other unrelated local edits made
  by concurrent work. None of these were touched by this task.
- No production process was stopped, signalled, or restarted; no
  `taskkill /IM`, no llama-server action, no supervisor state write.

## 2. Hot-reload opt-in (default OFF)

Because the production base config and `w5_production_armed` profile already
set the legacy `main.configHotReload: true`, simply keeping that switch could
not make the merged binary default-off. The opt-in commit adds:

```cpp
inline bool configHotReloadOptedIn() {
  return cfgOr<bool>("main.configHotReload", true) &&
         cfgOr<bool>("main.configHotReloadOptIn", false);
}
```

`main_hub_parts/111_class_gatewayserver.inc` installs the watcher only when
`configHotReloadOptedIn()` is true. The new key is absent from production
config, so `configHotReloadOptedIn()` is false and the merged binary runs with
hot reload off. The opt-in is read at gateway startup; enabling/disabling it
requires the deployment restart. A unit test (`WatcherOptInDefaultsOff`) pins
legacy-on/no-opt-in, legacy-off/opt-in-on, and opt-in-false cases.

At merge time the read-only status tool reported:

```json
{
  "legacy_configHotReload_effective": true,
  "configHotReloadOptIn_present": false,
  "configHotReloadOptIn_effective": false,
  "watcher_would_start": false
}
```

## 3. Stage build

- Separate build directory: `E:\079\phoenix_stage_hot_reload`
- Output: `E:\079\phoenix_stage_hot_reload\phoenix_main_stage.exe`
- Exact compiler argv: `E:\079\phoenix_stage_hot_reload\build_command.txt`
- Source list: `E:\079\phoenix_stage_hot_reload\compile_sources.txt`, generated
  from the current `compile.bat` `COMMON_SOURCES` line plus the
  `module_overrides/*.cpp` files (73 sources; includes
  `meme_lineage_host_hook.cpp` and `audio_env_decomposer.cpp`).
- Flags: production defines and include paths, production Conan
  cflags/libs, `-O3`, `-Wl,--wrap,__emutls_get_address`, map to
  `phoenix_main_stage.map`.
- Result: **`STAGE_BUILD_EXIT=0`, 1435.5 s (about 23m55s); only pre-existing
  warnings were emitted.**
- SHA-256: `64D4A6F8611F46B28BE40338E59AFC046EA26EB161C02C9D6882FFB2C48EF10C`
- Size: `50236869` bytes
- The build did not invoke `compile.bat`, did not run any taskkill, did not write
  production `build/`, `runtime_store/`, `runtime_store/long_run/`, pid files,
  supervisor state, or A5 state. Only reads from production source/build inputs
  and writes to the stage directory.
- Verification in the stage directory: merged gtest **5/5 passed** (includes the
  new opt-in test). Logs: `E:\079\phoenix_stage_hot_reload\gtest_build.log`,
  `gtest_run.log`.
- Stage binary content check: the produced image contains the merged strings
  `configHotReloadOptIn`, `configHotReload`, `hot reload applied`, and
  `hot reload rejected`.

### 3.1 Stage proof on the merged source

The existing probe/proof was rebuilt from the merged production sources inside
`E:\079\phoenix_stage_hot_reload\proof` (not from the running production binary
and not touching production files):

- Probe PID **69240** stayed unchanged for all states.
- initial: generation 1, `matrixDirect=false`, `graphWindow=false`,
  `hostHookEnabled=false`.
- enable: generation 2, all three flags true, log
  `[config] hot reload applied generation=2 changed=[io.matrix.direct:false->true
  io.decomp.graphWindow:false->true io.lineageHostHook.enabled:false->true]`.
- invalid JSON: rejected, generation stayed 2, last-good flags stayed true.
- wrong `io.matrix.direct` type: rejected, generation stayed 2, last-good kept.
- rollback: generation 3, all three flags false, same PID.
- Proof exit code 0. Evidence:
  `E:\079\phoenix_stage_hot_reload\proof\research\hot_reload_mvp\evidence\proof.json`
  and `probe_stdout.txt`; tracked copies of the stage build/test/proof evidence
  are under `research/hot_reload_mvp/evidence/stage_merge/` (build metadata,
  command, source list, gtest logs, proof JSON and probe stdout).

Deployment remains **NOT performed**: the running production gateway/frontend
PIDs were still 101032 and 48376 (unchanged) after stage verification, and no
`phoenix_main.prev_running_*` deploy backup exists.

## 4. Deploy command (exact) and one-restart maintenance plan

**Do not run this while the process-isolation/PhoenixGateway ownership
handover is in progress.** After that handover is complete, re-read
`gateway_child.json` and verify its `wrapperPid`/owner; the preflight in the
command below checks that a live `gateway_loop.ps1` wrapper owns the child.

Do this only in a maintenance window. It stops **only the gateway child owned
by this workspace's existing wrapper**, once, by PID. The wrapper respawns it;
the supervisor, its scheduled task, and llama-server/8B are not touched. The
gateway's frontend child is in a kill-on-close job object, so it is restarted
with the gateway automatically.

Run from an elevated PowerShell prompt. Replace the placeholder hash and
stamp only if the stage binary changes.

```powershell
$ErrorActionPreference = 'Stop'
$prod  = 'E:\079\v6.0Alixander\phoenix'
$stage = 'E:\079\phoenix_stage_hot_reload'
$new   = Join-Path $stage 'phoenix_main_stage.exe'
$expected = '64D4A6F8611F46B28BE40338E59AFC046EA26EB161C02C9D6882FFB2C48EF10C'

if ((Get-FileHash -Algorithm SHA256 -LiteralPath $new).Hash -ne $expected) {
  throw 'stage binary hash mismatch; refusing to deploy'
}

$py = Join-Path $prod 'Python314\python.exe'
$childFile = Join-Path $prod 'runtime_store\long_run\gateway_child.json'
$child = Get-Content -Raw -LiteralPath $childFile | ConvertFrom-Json
$gwPid = [int]$child.pid
$gw = Get-CimInstance Win32_Process -Filter "ProcessId=$gwPid"
if ($gw.ExecutablePath -ne (Join-Path $prod 'phoenix_main.exe')) {
  throw 'gateway PID is not the production phoenix_main.exe; refusing'
}
# Ensure the wrapper that respawns this child is the expected one.
$wrapper = Get-CimInstance Win32_Process -Filter "ProcessId=$([int]$child.wrapperPid)"
if (-not $wrapper -or $wrapper.CommandLine -notmatch 'gateway_loop\.ps1') {
  throw 'gateway wrapper not found; one-restart respawn would not happen'
}
$stamp = Get-Date -Format 'yyyyMMdd_HHmmss'

# Opt-in (the current legacy gateway may apply the config edit once; the new key is ignored by it).
& $py (Join-Path $prod 'tools\hot_reload_opt_in.py') enable
& $py (Join-Path $prod 'tools\hot_reload_opt_in.py') status

# Place the new image under a temporary name, rename the running image out of the way,
# then put the new image at the path the wrapper respawns.
Copy-Item -LiteralPath $new -Destination (Join-Path $prod 'phoenix_main.next_stage.exe') -Force
Rename-Item -LiteralPath (Join-Path $prod 'phoenix_main.exe') -NewName "phoenix_main.prev_running_$stamp.exe"
Rename-Item -LiteralPath (Join-Path $prod 'phoenix_main.next_stage.exe') -NewName 'phoenix_main.exe'

# ONE restart: targeted stop of the gateway child (never by image name; no llama/supervisor).
$child2 = Get-Content -Raw -LiteralPath $childFile | ConvertFrom-Json
if ([int]$child2.pid -ne $gwPid) { throw 'gateway PID changed; aborting before stop' }
Stop-Process -Id $gwPid -Force

# Wait for the existing wrapper to respawn and become healthy.  The wrapper re-picks the port.
$deadline = (Get-Date).AddSeconds(300)
$newPid = 0; $newPort = 0
while ((Get-Date) -lt $deadline) {
  Start-Sleep -Seconds 2
  try { $c = Get-Content -Raw -LiteralPath $childFile | ConvertFrom-Json } catch { continue }
  if ($c -and ([int]$c.pid -ne $gwPid)) { $newPid = [int]$c.pid; $newPort = [int]$c.port; break }
}
if ($newPid -eq 0) { throw 'gateway did not respawn within 300s' }
$healthy = $false
while ((Get-Date) -lt $deadline) {
  try {
    Invoke-RestMethod "http://127.0.0.1:$newPort/api/health" -TimeoutSec 10 | Out-Null
    $healthy = $true; break
  } catch { Start-Sleep -Seconds 2 }
}
if (-not $healthy) { throw "new gateway pid=$newPid port=$newPort not healthy" }
# Frontend is a gateway child in a kill-on-close job; confirm it is listening again.
$feDeadline = (Get-Date).AddSeconds(120)
while ((Get-Date) -lt $feDeadline -and
       -not (Get-NetTCPConnection -LocalPort 5081 -State Listen -ErrorAction SilentlyContinue)) {
  Start-Sleep -Seconds 2
}
if (-not (Get-NetTCPConnection -LocalPort 5081 -State Listen -ErrorAction SilentlyContinue)) {
  throw 'frontend :5081 not listening after gateway respawn'
}
"deployed pid=$newPid port=$newPort old_pid=$gwPid rollback_exe=phoenix_main.prev_running_$stamp.exe"
```

Pre-deploy check (read-only) to confirm the default is still off:

```powershell
& 'E:\079\v6.0Alixander\phoenix\Python314\python.exe' `
  'E:\079\v6.0Alixander\phoenix\tools\hot_reload_opt_in.py' status
# expect watcher_would_start: false before the maintenance window
```

Do **not** use `taskkill /IM phoenix_main.exe`, `taskkill /IM llama-server.exe`,
`compile.bat`, the broad one-click launcher, or any script that restarts 8B for
this deployment. No 8B action is part of this plan.

## 5. Rollback

### 5.1 Immediate deployment rollback (one targeted restart)

Use the timestamp printed by the deploy command (`$stamp`/`rollback_exe`):

```powershell
$ErrorActionPreference = 'Stop'
$prod = 'E:\079\v6.0Alixander\phoenix'
$stamp = '__DEPLOY_STAMP__'
$prev = Join-Path $prod "phoenix_main.prev_running_$stamp.exe"
if (-not (Test-Path -LiteralPath $prev)) { throw 'previous binary not found' }
$py = Join-Path $prod 'Python314\python.exe'

# Remove the deployment opt-in (does not change the legacy switch).
& $py (Join-Path $prod 'tools\hot_reload_opt_in.py') disable
# Put the previous image back at the wrapper's respawn path.
Copy-Item -LiteralPath $prev -Destination (Join-Path $prod 'phoenix_main.next_rollback.exe') -Force
Rename-Item -LiteralPath (Join-Path $prod 'phoenix_main.exe') -NewName "phoenix_main.failed_$stamp.exe"
Rename-Item -LiteralPath (Join-Path $prod 'phoenix_main.next_rollback.exe') -NewName 'phoenix_main.exe'

$childFile = Join-Path $prod 'runtime_store\long_run\gateway_child.json'
$child = Get-Content -Raw -LiteralPath $childFile | ConvertFrom-Json
$oldPid = [int]$child.pid
Stop-Process -Id $oldPid -Force
# Wait for the wrapper to respawn and for /api/health using the new child's port,
# exactly as in section 4.
```

The config backup made by the opt-in tool is
`config/phoenix.json.bak-hot-reload-<timestamp>`. To restore exact bytes,
copy that backup back before the rollback restart. Note that the pre-merge
production binary had the legacy watcher enabled
(`main.configHotReload=true`); after this rollback it returns to that prior
behavior. If hot reload must also remain off after rollback, additionally set
`main.configHotReload=false` before the restart (not done by the merge).

### 5.2 Code rollback (before or after deployment)

All production history is local; nothing was pushed.

- Baseline exact tree: `ad0e805...` (branch
  `hot-reload-prod-rollback-ad0e805`, tag
  `hot-reload-prod-baseline-ad0e805`).
- To undo the two commits on a future clean branch/main:
  `git revert 901aa8e` then `git revert -m 1 8fd1e4c`.
- Do not reset the shared production working tree while unrelated local edits
  are present. Prefer reverting the two commits or rebuilding from the
  rollback branch; no push.

## 6. Verification summary at merge time

- Merge auto-resolved; no conflict markers; `git diff --cached --check` clean.
- `config/phoenix.json` and research profile unchanged by our commits.
- Production gateway/frontend/supervisor were not restarted by this work;
  running PIDs at stage verification were still 101032 (gateway) and 48376
  (frontend), and no deploy backup image was created.
- Stage gtest: 5/5 passed (including `WatcherOptInDefaultsOff`).
- Stage production binary: `STAGE_BUILD_EXIT=0`, 1435.5 s, SHA-256
  `64D4A6F8611F46B28BE40338E59AFC046EA26EB161C02C9D6882FFB2C48EF10C`.
- Stage probe proof on merged source: 3 states, same PID 69240, generation
  1 -> 2 -> 3, invalid JSON/type rejected with last-good, rollback applied.
- Deployment: **not performed**; waiting for the process-isolation handover.
