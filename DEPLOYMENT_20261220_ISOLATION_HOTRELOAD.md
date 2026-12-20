# Deployment 2026-12-20 — process isolation + hot-reload MVP

Time: 2026-12-20 16:40–16:47 Asia/Shanghai. No push, no 8B, no A/B,
A5 remained paused.

## 1. Process-isolation activation

- Old supervisor PID 103836 and its code-bridge child were stopped at
  16:40:58. The bridge run `tr-1-1` was a partial (no `bridge_result.json`);
  its directory was copied to
  `runtime_store/long_run/code_bridge/tr-1-1.partial-20261220_164058`.
- The old gateway wrapper PID 73100 was loaded **before** the isolation fix.
  It ignored the new `gateway_owner.stop` sentinel written at 16:41:01. The
  handover therefore stopped the verified pre-fix wrapper PID 73100 and its
  own gateway child PID 101032 (and the frontend child) as an operator action,
  removed the stale sentinel/pid file, then started the independent task.
  This is the first-activation caveat now recorded in
  `PROCESS_ISOLATION_FIX.md`. The installer now verifies the wrapper/child
  records after `-Stop`; it returns exit 2 with the verified PIDs if either is
  still running instead of reporting false success. Failure and success paths
  were exercised in a temporary fixture, and the isolation test suite was
  re-run: **76 pass / 0 fail**.
- `PhoenixGateway` task started at 16:44:13; first independent child was
  PID 26084, wrapper PID 120100. `PhoenixSupervisor` started at 16:44:26 as
  PID 58140. It logged:
  `process-isolation ownership helper loaded`, `version=v10.2-isolation-20261220`,
  and `ownership: gateway lifecycle=EXTERNAL (no start/stop/recycle in this
  script)`. The per-workspace mutex `Global\PhoenixLongRunSupervisor_E789C23F2BD7`
  was acquired.
- After the hot-reload binary swap, the same independent wrapper (PID 120100)
  respawned the gateway as PID 89248 at 16:45:16; final ownership is
  `owner=gateway_loop`, `ownerTask=PhoenixGateway`.

## 2. Hot-reload MVP deployment

- Stage binary `E:\079\phoenix_stage_hot_reload\phoenix_main_stage.exe`
  SHA-256 `64D4A6F8611F46B28BE40338E59AFC046EA26EB161C02C9D6882FFB2C48EF10C`,
  50,236,869 bytes, built from production commit `ac120cb` (merge `8fd1e4c`,
  opt-in `901aa8e` on top of A5 `ad0e805`).
- `tools/hot_reload_opt_in.py enable` changed only
  `main.configHotReloadOptIn` from absent/false to true. Config SHA-256
  changed `5fb2ca2a...7057` → `a8b15e72...ff52`; backup:
  `config/phoenix.json.bak-hot-reload-20261220_164502`.
- Production binary renamed to
  `phoenix_main.prev_running_20261220_164502.exe`; the stage binary was
  installed and the verified wrapper-owned child PID 26084 was stopped once.
  The wrapper respawned PID 89248; `/api/health` on :5096 and frontend :5081
  returned 200. Final binary SHA-256 equals the stage hash above.
- Live watcher proof: a no-op config content change produced
  `[config] hot reload applied generation=3` and the AGI/subconscious/study/
  autonomyLoop/C21 refresh; restoring the exact original bytes produced
  generation=4. The config was restored to the deployed SHA
  `A8B15E721A74DCC54497683C6FFD891D2DFCFBD9BF9D60E3DA763C568653FF52`.
  Backup copy of the pre-probe bytes:
  `config/phoenix.json.pre_live_reload_probe_20261220_164705`.

## 3. Final verified state

- `PhoenixGateway`: Running, child PID 89248, wrapper PID 120100, port 5096,
  `gateway_loop` in `PhoenixGateway` task.
- `PhoenixSupervisor`: Running, PID 58140, code bridge active (`tr-1-0`).
- Gateway `:5096` health OK; frontend `:5081` 200.
- 8082 = DeepSeek shim, 8085 = matrix encoder, 8093 = qwen2.5-coder-1.5b,
  8199 = MMLU shim, 8097 = code-bridge shim. No 8B was started.
- A5 quality A/B remains paused; no A5 run was started.
- Shared state is recorded in the live supervisor/gateway logs and in
  `runtime_store/long_run/isolation_handover_20261220_1643.log`.

## 4. Rollback

- Process isolation: follow `PROCESS_ISOLATION_FIX.md` section 9 and
  `build/tmp/process_isolation_fix_20261220/README_ROLLBACK.md`.
- Hot reload: restore `phoenix_main.prev_running_20261220_164502.exe`,
  run `tools/hot_reload_opt_in.py disable` (or restore the config backup),
  and perform one targeted gateway-child restart. The current wrapper should
  be revalidated before the restart.
- Git rollback refs: branch `hot-reload-prod-rollback-ad0e805`, tag
  `hot-reload-prod-baseline-ad0e805`; no push was performed.

No production source or runtime was touched during the stage build itself;
all production restarts were deliberate operator handovers above.
