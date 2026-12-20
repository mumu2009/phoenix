# Bridge TASK BRIEF was stale — 2026-12-20 18:44

## Detection

`tr-2-2` (`fix the mission pressure comment in mission_layer.md`) ran 35 steps
in ~22 min with no `bridge_result.json`. Reading the actual workspace diff and
agent reasoning showed:
- It had already made a real edit at `doc/v7.0/mission_layer.md:55`: the doc
  called logarithmic pressure the default, while the code default is
  asymptotic. It changed the text to "`mission.pressureMode = "logarithmic"`",
  non-default, default asymptotic.
- It was repeatedly confused because the agent prompt's **TASK BRIEF** still
  said `make the plannedEditCount lround comment exact` (the static
  `shortgoal_bridge_brief.md`, last written 14:59), while the active ShortGoal
  was the mission-pressure goal. The agent spent extra steps reconciling two
  different tasks.
- `plannedEditCount`'s lround comment is already exact; `n <= 0` and frequency
  clamping guards already exist. That stale brief goal was a no-op.

## Fix

`tools/code_bridge/harness/run_shortgoal_bridge.py` now writes a **per-run**
`shortgoal_bridge_brief.md` containing the current `a.goal` and sets
`BRIDGE_BRIEF` to it. It no longer reads the shared static file whose goal may
be stale. Committed `ec128b5`. `py_compile` passed.

The current `tr-2-2` was started before this fix and still had the old brief in
its prompt. Even with its real edit, it ran 54 steps / 28.5 min without a
`bridge_result`. At 18:51:20 it was stopped; its partial evidence is at
`runtime_store/long_run/code_bridge/tr-2-2.partial-20261220_185119` and the
mission-pressure diff is preserved at
`runtime_store/long_run/code_bridge/tr-2-2/mission_layer_edit.patch`. The
supervisor immediately started `tr-2-3` with the grounded goal
`make tokenizeText reserve its token vector in emotion_system.cpp`; its
per-run brief now contains that exact goal.

The agent's default brief path is now the run-local
`shortgoal_bridge_brief.md` (`shortgoal_agent.py`); the shared static file was
deleted. Committed `6b1be0d`.

## Verified with the next run

- `tr-2-3` used the exact per-run brief `make tokenizeText reserve its token
  vector in emotion_system.cpp`.
- Agent: 6 calls / 110.3 s, 1 edit to `emotion_system.cpp`; 18:59:54
  `edit_and_build_ok`, editFiles=1, buildOk=true, build 514 s. `adoptElite`
  stayed `experiment` (`B_EVIDENCE_NOT_RUN`).
- Training then logged a new phase at 19:00:16 (`phase=train round=2 batch=2`).
- `tr-3-5` started 19:00:17 (`add a guard for n<=0 in plannedEditCount`); its
  agent finished in 5 calls with 1 edit to `replica_trace.hpp` and entered the
  build. (The guard already exists; the edit is a comment refinement.)

