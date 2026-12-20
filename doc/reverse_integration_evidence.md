# Reverse integration evidence (production main 18b732b -> blockers lane)

Date: 2026-12-21 (Asia/Shanghai)
Lane: `E:\phx_rsi_subagent_20261220\lane_blockers_repair\workspace`
Live production repo was not read or written during this integration; no push, no
production restart.

## Merge

- Merge commit: `8d95e4a409b72b4d0505fa80f21b041962f2922b`
  (`Merge production main 18b732b into blockers lane`)
- Parents: `38fe40c80547eb7c9f0c71975f769ecd200f73f2` (lane) and
  `18b732b4ab7bc53464cc5e3c2c21732d4a3261a9` (production main).
- Command: `git fetch E:\079\v6.0Alixander\phoenix main`, then
  `git merge --no-ff FETCH_HEAD`.
- 94 paths came from production main (far-horizon supervisor goals, docs,
  hot-reload MVP, process isolation/ownership, A5 unrestricted bridge changes,
  etc.); `compile.bat`, `111/116` and the other non-conflicted files auto-merged.

## Conflict resolution (four files)

1. `build/tmp/supervisor.ps1` and `tools/supervisor_longrun.ps1` (7 hunks each,
   byte-identical mirrors afterwards, SHA-256
   `6D8FA9935B3385DA713E47724D6FDFDF57532A93716A5C4B8B92742C5BC5E7B8`):
   took the lane side of every bridge hunk, preserving run identity/archive-on-start,
   completed-goal ledger selection, stale `bridge_result.json` hash rejection,
   `run_id`/`run_dir` ownership checks, automatic B evidence, and the production
   v10.2 process-isolation/far-goal content already merged into the tree.
2. `tools/code_bridge/harness/run_shortgoal_bridge.py`: lane runner is the base
   (unique run dir + refusal to overwrite, production-path refusal, `run_id`,
   automatic B hook, `--skip-b`/`--b-pairs`/`--b-workers`, runner-owned shim kept
   through A and B, parallel `git_reads`). Re-applied production's process-isolation
   changes: cooperative perf-window deferral, 4 compile jobs by default, per-run
   `shortgoal_bridge_brief.md` (`BRIDGE_BRIEF` now points at the run dir).
   Kept lane-private default shim port `8197` (avoids reusing production's `8097`).
3. `tools/code_bridge/harness/shortgoal_agent.py`: took production's A5
   A-side-unrestricted agent (no test/benchmark/docs/binary edit gates,
   `MAX_READ_LINES=1_000_000`, per-run brief default) and re-applied the lane's
   run-safe env-overridable paths (`BRIDGE_ROOT`, `BRIDGE_WORKSPACE`,
   `BRIDGE_ARCHIVE_ROOT`, `BRIDGE_CRED_DIR`) so an isolated copy defaults to its
   own tree and never to a hardcoded bridge root.
4. All four files were checked for conflict markers; `py_compile`, PowerShell
   parser and mirror hashes passed.

## Build/link (full targets, current merged tree)

Source lists regenerated from `compile.bat` / `compile_gtest.bat`:

- phoenix_main: 74 TUs (`main.cpp` + 65 common + 8 overrides) -> 74/74 compile
  exit 0, link exit 0. Binary `build\reverse_phoenix_main.exe`, 50,421,298 bytes,
  SHA-256 `264208664A164AF5ED99FD8AAEC85C98F1704D54C547F1E413B21F60CA5213EF`.
  Logs: `build\reverse_main_build.log`, `build\reverse_main_runner.log`.
- gtest_runner: 199 TUs -> 199/199 compile exit 0, link exit 0. Binary
  `build\reverse_gtest_runner.exe`, 304,584,664 bytes, SHA-256
  `E9CD74295A3E83EC6359E910E068F76B9A6FA75625CEA86934CC004442EEDF2E`.
  Logs: `build\reverse_gtest_build.log`, `build\reverse_gtest_runner.log`.

## Tests

- Python bridge/harness tests: `tools\code_bridge\tests\test_bridge_fixes.py`
  -> 14/14 OK (exit 0). Log: `build\reverse_bridge_tests_python.log`.
- Supervisor/bridge state tests: `test_supervisor_bridge_state.ps1` -> 46 PASS,
  0 FAIL, exit 0. Log: `build\reverse_supervisor_state_tests.log`.
- Process-isolation regression tests: `build\tmp\process_isolation_tests.ps1`
  -> 76 PASS, 0 FAIL, exit 0 (production isolation preserved).
  Log: `build\reverse_process_isolation_tests.log`.
- gtest filter
  `ProductionBlockers.*:PhoenixSelfCallTest.*:PhoenixSelfCallGateway.*:ModuleFactoryRegistry.*`
  -> 25/25 passed, exit 0 from lane root and again 25/25 from `C:\Windows\System32`.
  Logs: `build\reverse_gtest_focused.log`,
  `build\reverse_gtest_focused_system32.log`.

## Live self-call smoke

Alternate ports `5393`/`5394`, isolated scratch root
`build\smoke_reverse_root` (not production, not the lane root), merged
`reverse_phoenix_main.exe`, zero-byte model blob marker only (self-call endpoint
does not load a model). Checks:

- no token -> 401 `unauthorized`
- missing text -> 400 `text required`
- valid self-call 1 -> 200, `handled=true`, nested payload returned, depth 1,
  `nestedOk=true`
- valid self-call 2 -> 200
- own process stopped; ports closed; no child/listener left behind.

Raw evidence: `build\reverse_prepare_smoke.log`,
`build\reverse_smoke_result.json`, `build\reverse_smoke_console.log`,
`build\reverse_smoke_stdout.log`, `build\reverse_smoke_stderr.log`.

## Independent inner tester

One tester was spawned as `reverse-integration tester` with provider `flu`,
model `deepseek-v4.1-flash-1214` (no source edits, no commits, cwd this lane).
Verdict: **PASS**, no blocking issues.

- Inspected merge `8d95e4a` and all four conflict resolutions; no markers, mirrors
  byte-identical, both production and lane feature sets present.
- Independently regenerated source lists (74 main objects, 199 gtest objects,
  0 missing/duplicates), compiled and linked both full targets: compile
  74/74 and 199/199, link exit 0. Its binaries are
  `build\reverse_tester_phoenix_main.exe` (50,421,298 bytes, SHA-256
  `BE9E24369BF479CA4C93778F70EB4B1FA134344128F393799D8B9905DF0F7F80`) and
  `build\reverse_tester_gtest_runner.exe` (304,584,664 bytes, SHA-256
  `E3CA76561CE4D839DD9371558EF5A418B1B1D2CDE461F65DA41C1885EEB98AAF`);
  sizes match the lane builds, hashes differ only by embedded PE timestamps.
- Tests: focused gtests 25/25 from lane root and 25/25 from `C:\Windows\System32`;
  `ConfigHotReloadMvpTest.*` 5/5; supervisor bridge state 46/46; Python bridge
  14/14; process-isolation 76/76.
- Reviewed the live-smoke evidence and confirmed alternate ports/scratch root,
  all four checks and full cleanup.
- Tester evidence: `build\reverse_tester_evidence.json` and
  `build\reverse_tester_*.log`.

## Unresolved

None blocking. Tester verdict PASS; no source defect found. The only non-source
note is that the merged tree already contained this evidence document as an
untracked file while the tester ran (it was created by the integrator, not the
tester).
