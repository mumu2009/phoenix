# A-side restrictions removed — 2026-12-20 17:25

## Archive first

- Production checkpoint: `bd93738` (`chore: archive production state before
  removing A-side restrictions`), tag `pre-unrestricted-20261220`.
- Full-copy bridge workspace: `da1b2e1` (`chore: archive bridge workspace
  before removing A-side restrictions`), tag `pre-unrestricted-20261220`.
- No push. Both repos are local git fallbacks.

## Removed from the bridge/A1 path

- `shortgoal_agent.py`: removed the test/benchmark/hidden/build/runtime
  directory deny list, test/bench/holdout/eval filename checks, binary-extension
  deny, edit/file-size caps, read binary refusal, and the docs edit-only denial.
- Removed the test-only goal preflight from `run_shortgoal_bridge.py`; restored
  `add a test for the empty vector in normalizeVector` in the supervisor's
  short-goal list and its byte-identical `tools/supervisor_longrun.ps1` mirror.
- Read page cap changed from 100 to 1,000,000 lines; the read tool no longer
  advertises a 100-line limit.
- The agent system prompt now allows tests, benchmarks, docs, source and
  build/runtime files in the workspace. It still protects `.git` and
  credential/secret paths (`.env`, `.pem`, `.key`, `.deepseek_*`) and keeps
  workspace containment: these are required for the git fallback and secret
  boundary, not A-side capability gates.
- A5 quality A/B was unpaused and started concurrently with the supervisor at
  17:25 (`A5-ON-r1`, isolated A5 copy/port 5185). No A5 arm waits for a
  supervisor bridge/build idle window.

## Deliberately retained

- Process isolation/watchdog mechanisms (independent `PhoenixGateway`,
  per-workspace mutex, cooperative B perf lease) were not removed. The B perf
  lease remains the previously requested qps-measurement control; A5 quality
  does not acquire it and runs in parallel. A1 bridge builds still defer when
  that lease is explicitly held.
- Workspace containment, `.git` and credential path guards remain as the
  rollback/secret boundary.

## Verification

- `py_compile` passed for `shortgoal_agent.py` and `run_shortgoal_bridge.py`.
- `allowed()` now returns True for `tests/...`, `bench/...`, `hidden/...`,
  `semantic_unit.cpp` and `doc/...`; False for `.git/config` and
  `.deepseek_token`.
- Supervisor parse check: 0 errors; mirror hashes equal.
- A5 parallel run process started; first arm directory `A5-ON-r1` created at
  17:25. No 8B.
- Live test of the removed test ban: `tr-1-1` ran
  `add a test for the empty vector in normalizeVector`; the unrestricted agent
  made 1 edit to `tests/gtest/unit/multimodal/test_semantic_unit.cpp` in 7
  calls / 158 s (18:15:17). The build completed `edit_and_build_ok` at
  18:21:55 (559 s, buildOk=true); `adoptElite` stayed `experiment`,
  `B_EVIDENCE_NOT_RUN`. A5-ON r2 was valid while this bridge build was active.
