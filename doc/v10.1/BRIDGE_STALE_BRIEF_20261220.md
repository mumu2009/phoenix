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

The current `tr-2-2` was started before this fix and still has the old brief in
its prompt; its real edit is preserved. It is allowed to finish rather than
being killed; subsequent runs get the matching brief.
