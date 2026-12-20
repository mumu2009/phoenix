# Supervisor-RSI far goals and module check (2026-12-20 20:40)

## Applied

- `AssignMission` now explicitly assigns supervisor-RSI missions with:
  `deadlineSec=86400`, `painGainPerSec=0.00001`, `pressureMode=linear`,
  `pressureHorizonSec=86400`, `pressureTauSec=86400`. The previous effective
  values were 300 s and 2.78e-5; pressure growth is now about 2.8x slower and
  the horizon/deadline is 24 h.
- `shortGoals` replaced the six completed micro-goals with far-horizon goals:
  runtime_store cwd independence, module factory registry completion, Phoenix
  self-call, mission/expert-weight completion, B-evidence + completed-goal
  ledger, and duplicate llama-server ownership cleanup.
- `longGoals` replaced with 6000-character architecture/research plans for
  Phoenix-as-module self-call and a 24-hour continuously evolving Phoenix.
- Code-bridge subprocess ceiling raised from 5400 s to 14400 s so a far goal
  is not killed at the old micro-task budget.
- Supervisor restarted at 20:40 (PID 107312); gateway `:5096` remained
  untouched. The first new code-bridge run is `tr-1-0` for
  `make all Phoenix runtime_store paths independent of process cwd ...`; its
  per-run brief matches exactly (1 step at 20:41).

## Module / self-call check

- `module_mount::ModuleRegistry` is an internal compile-time factory registry,
  not a dynamic Phoenix module loader. It has 9 factory slots.
- Only 3 registration call sites exist in the tree: reinforcement learner,
  adversarial learner, and GNN-GA learner via `module_overrides/*.cpp`.
  `module_overrides` README says these are compiled into the executable.
- The other factories (redis synchronizer, study engine, snapshot manager,
  persona-forest averager, SparkArray, gateway server) have **no** registration
  call sites. `GatewayServer` falls back to direct construction in
  `main_hub_parts/116_section_tail.inc:10600-10606`.
- The addon system has built-ins code-edit/math/search/computer/cli-json/
  security, dynamic-library loading and autoload config. There is no `phoenix`
  addon and no self-call handler.
- The mission layer can already spawn child mission boxes (`replicate` and
  mission children), but that is mission-level self-call, not a module-level
  Phoenix self-call.
- The module CRUD endpoint `/api/modules/module_mount/resources/factories`
  returned 401 `bad_token` with the current signed internal token; this was
  not used as evidence. The source-level factory registration above is the
  current check. The new far goals include completing the registry, exposing
  factory presence, and implementing a real nested Phoenix module/addon call.

## Newly observed blocker

Restarting the supervisor resets `$round=0` and reuses bridge run IDs
(`tr-1-0` etc.), so a restarted supervisor overwrites older run artifacts.
The previous successful `tr-1-0` (surpriseema) was replaced when the new far
goal started. Stable RSI needs a persistent run epoch or an archive-on-start
step; this is not yet fixed.

## Raw blockers still open

- Gateway cwd `C:\WINDOWS\system32` vs relative runtime_store paths;
  self-mind `cannot open corpus`, expert weights stale, production missions
  `running=2/completed=0`.
- Ghost production granite process (`pid 104284`, not listening) and old
  mergebuild granite holding port 8100.
- All bridge candidates remain `experiment / B_EVIDENCE_NOT_RUN`.
- The session goal is still paused in the goal system (model cannot resume a
  paused goal); work continues manually.
