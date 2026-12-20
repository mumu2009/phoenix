# Code bridge test-only goal loop — root cause and fix (2026-12-20 17:19)

> **SUPERSEDED 2026-12-20 17:25:** the user directed removal of A-side
> restrictions. Tests are editable again; the test-only preflight was removed
> and the test goal restored. This file is retained as incident history.
> Current state: `doc/v10.1/A_SIDE_RESTRICTIONS_REMOVED_20261220.md`.

## Observed

- `tr-1-1` started 16:57:08 with the short goal
  `add a test for the empty vector in normalizeVector`.
- By 17:17 it had reached step 66 / 66 LLM calls, had no source edit, no
  `bridge_result.json`, and was still searching existing test mentions.
- `training.log` was stuck at round 4 (15:20:48); the supervisor reported
  `phase=code-bridge` with `busySec` > 1900. The block was the code bridge,
  not a gateway/training crash.

## Cause

- `shortgoal_agent.py` treats `test`, `tests`, `test-tools`, `bench`,
  `benchmarks`, `hidden` as immutable prefixes: the bridge can never edit a
  test file.
- The supervisor's `$shortGoals` list contained the test-only goal above.
- The runner had no preflight for this impossible goal, so the agent kept
  searching until the supervisor's 5400 s code-bridge limit or a provider
  error. With `-CodeBridgeMaxItems 0`, training stayed behind that phase.

## Fix

- Replaced the supervisor short goal with the source-only
  `make normalizeVector handle empty input explicitly in semantic_unit.cpp`
  (`build/tmp/supervisor.ps1`; `tools/supervisor_longrun.ps1` is the
  byte-identical mirror).
- `run_shortgoal_bridge.py` now classifies test-only goals before starting the
  shim/agent and returns `status=rejected_tests_readonly` with a reason and no
  agent/build. Source-only goals are not matched or restricted.
- Preflight check: `add a test ...` and `write unit tests ...` return true;
  `make normalizeVector ...` and `add a guard ...` return false. An
  end-to-end run with the test-only goal exited 0 and wrote only the rejected
  result, with no agent started.
- The stuck `tr-1-1` process was stopped at 17:18:44; its partial is preserved
  at `runtime_store/long_run/code_bridge/tr-1-1.partial-20261220_1719`
  (not a result). The supervisor logged `code-bridge no result`.
- The running supervisor still holds the old in-memory goal list, but every
  new bridge child uses the new preflight. The updated goal list takes effect
  on the next supervisor restart.

## Verified recovery

- Training resumed at 17:19:13:
  `phase=train round=1 batch=2 assigned=1 chats=3`.
- The next bridge is `tr-2-2` with the source-only goal
  `fix the mission pressure comment in mission_layer.md`.
- No 8B was started; no A5 arm was started; no broad call/step budget was
  added. The rejection only covers goals whose requested deliverable is tests.

## Evidence

- `runtime_store/long_run/supervisor.log` (17:18:44/17:19:13 entries)
- `runtime_store/long_run/training.log` (round 1 at 17:19:13)
- `build/tmp/bridge_test_reject_20261220/bridge_result.json`
- `runtime_store/long_run/code_bridge/tr-1-1.partial-20261220_1719/`
