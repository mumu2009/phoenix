# Process-isolation fix — rollback manifest (2026-12-20)

**Current state at handoff:** production was NOT restarted by the isolation
work. `PhoenixSupervisor` is Running (old loaded code). The parent registered
`PhoenixGateway` (Ready, **NOT started**) so a future supervisor restart has an
independent gateway owner. Gateway `:5096` remained healthy; no 8B was started.
The exact patch is `changes.patch`; pre-change originals/hashes are in `orig/`.

Rollback requires a human decision because it stops/starts production tasks.
Do not run it while A5/A1.4/B work is active.

## 1. Stop new tasks (human)

```powershell
Stop-ScheduledTask -TaskName PhoenixSupervisor -ErrorAction SilentlyContinue
Stop-ScheduledTask -TaskName PhoenixGateway   -ErrorAction SilentlyContinue
Unregister-ScheduledTask -TaskName PhoenixGateway -Confirm:$false
```

`PhoenixGateway` was Ready, not running, so unregistering it does not kill a
gateway. The old supervisor will start `gateway_loop.ps1` again after rollback.

## 2. Restore files that had a pre-task backup

Copy each `orig/<name>` back to its original path:

| orig file | restore to |
|---|---|
| `build__tmp__supervisor.ps1` | `build\tmp\supervisor.ps1` |
| `build__tmp__gateway_loop.ps1` | `build\tmp\gateway_loop.ps1` |
| `tools__supervisor_longrun.ps1` | `tools\supervisor_longrun.ps1` |
| `tools__start_production.ps1` | `tools\start_production.ps1` |
| `compile.bat` | `compile.bat` |
| `start_079_oneclick.bat` | `start_079_oneclick.bat` |
| `tools__start_079_launcher.py` | `tools\start_079_launcher.py` |
| `tools__window5_apply.ps1` | `tools\window5_apply.ps1` |
| `tools__code_bridge__harness__build_candidate.py` | `tools\code_bridge\harness\build_candidate.py` |
| `tools__code_bridge__harness__run_shortgoal_bridge.py` | `tools\code_bridge\harness\run_shortgoal_bridge.py` |

(`orig\build__tmp__supervisor_task_ops.ps1` and
`orig\build__tmp__supervisor_watchdog.ps1` are pre-task copies of files this
change did not modify; restore only if you also want to undo unrelated edits.)

## 3. Restore tracked files that were clean before this task

These files were unmodified at task start, so their pre-task content is the
current `HEAD` version:

```powershell
git -C "E:\079\v6.0Alixander\phoenix" checkout HEAD -- `
  tools/start_warm_onnx.ps1 tools/stop_warm_onnx.ps1 tools/launch_headless.py `
  tools/host_full_flow_main45.ps1 tools/host_full_flow_questionaire.ps1 `
  tools/host_scope_soak_2h.ps1 `
  tools/run_memory_tier_benchmark_phoenix_llamaserver.ps1 `
  tools/run_tri_sequential.ps1 tools/auto_tune_phoenix_params.py `
  test/apis/main.py test/apis/runtest.bat test/apis/run_backend_matrix.bat `
  test/prof/main.py test/prof/offline_matrix.py
```

Do **not** checkout `config/research/w5_production_armed.json`; its local
modification predates this task and belongs to another change.

## 4. Remove new files added by this task

```powershell
Remove-Item -Force `
  "E:\079\v6.0Alixander\phoenix\build\tmp\phoenix_process_ownership.ps1", `
  "E:\079\v6.0Alixander\phoenix\build\tmp\perf_window.ps1", `
  "E:\079\v6.0Alixander\phoenix\build\tmp\install_gateway_task.ps1", `
  "E:\079\v6.0Alixander\phoenix\build\tmp\process_isolation_tests.ps1", `
  "E:\079\v6.0Alixander\phoenix\tools\stop_own_processes.ps1", `
  "E:\079\v6.0Alixander\phoenix\tools\build_guard.ps1", `
  "E:\079\v6.0Alixander\phoenix\tools\code_bridge\harness\perf_window_lock.py"
```

Report/evidence files (`PROCESS_ISOLATION_FIX.md`,
`build\tmp\process_isolation_fix_20261220\*`) may be kept as the audit trail.

## 5. Restart the old supervisor (human)

```powershell
Start-ScheduledTask -TaskName PhoenixSupervisor
```

The old supervisor will start `gateway_loop.ps1` and resume its previous
gateway/8B/coder management. Verify its banner and gateway health. No
production source rebuild or production merge is part of rollback.

## What rollback restores

- The old supervisor's gateway ownership (including the port/recycle kill
  surface and the global mutex).
- The old `compile.bat` image-name kills and old global sweeps in the tools.
- The old shared warm-ONNX kill behavior.

That is the exact pre-fix behavior; it is available only as a manual,
human-authorized rollback, not as an automatic fallback.
