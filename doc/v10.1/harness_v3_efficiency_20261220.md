# Harness v3 efficiency pass (2026-12-20)

Lane: `E:\phx_rsi_subagent_20261220\lane_harness_v3\workspace`
Base: `fc1e551` (lane_harness_v2).  Production and other lanes were not read or written.

## What changed (minimal)

- `tools/code_bridge/tools/b_eval.py`: the 4 blind B pairs are independent, so
  they now run concurrently (`ThreadPoolExecutor`, default 4, `--workers`,
  `--workers 1` keeps the serial path).  Pair order, balanced A/B positions,
  evidence row ordering, provider/model checks, the shim-log delta check and
  the post-join `a_agent.lock` check are unchanged.  `pair_workers` is recorded
  in B evidence; no new gate or budget was added.
- `tools/code_bridge/harness/run_shortgoal_bridge.py`: a runner-owned shim is
  kept alive through the build and automatic B hook instead of being killed
  after A and cold-started again by B.  Cleanup is explicit at normal exits and
  protected by `atexit` on early returns/exceptions.  Independent read-only git
  probes are run in two parallel waves (`rev-parse`/`status`/`diff --name-only`
  before, `status`/`diff --name-only` and `diff`/`diff --numstat` after).
  Added `--b-workers` (default 4) to pass the B worker cap through.
- `tools/code_bridge/tests/test_bridge_fixes.py`: added a B concurrency/evidence
  test and a runner-owned-shim reuse test; the mock shim now locks its call log.
- `doc/v10.1/harness_v3_efficiency_20261220.md`: this record.

Not changed: adoption gate logic, restart-state/ledger logic, stale-evidence
ownership checks, B pair count/thresholds, and hash revalidation at gate time.
The 48 MiB exe is still rehashed by B and by adoption on purpose: caching that
hash would weaken tamper/stale-evidence detection.

## Measurements (same lane, median unless noted)

| Path | Before | After | Note |
|---|---:|---:|---|
| B, 4 pairs, 0 ms provider latency | 0.572 s | 0.543 s | synthetic mock |
| B, 4 pairs, 250 ms provider latency | 1.287 s | 0.539 s | 2.39x |
| B, 4 pairs, 500 ms provider latency | 2.557 s | 1.038 s | 2.46x |
| B, 4 pairs, real 1214 provider | 18.45 s | 9.92 s | 1.86x; both KEEP, 4/4 valid, 0 provider errors, 0 model violations, `no_a_calls_during_b=true` |
| Runner A->B shim | 2 cold starts | 1 start | cold start+health measured 2.525 s; reuse asserted by test |
| Adoption gate, 48 MiB exe + valid B bundle | 0.187 s | 0.183 s | unchanged by design |
| Restart-state init | 25.8 ms warm / 216 ms first | unchanged | restart logic not modified |
| Startup git probes (3 read-only calls) | 292 ms | 107 ms | parallel wave |
| Post-agent git probes (4 read-only calls) | 503 ms | 198 ms | two parallel waves |
| Bridge Python tests | 12 tests, 11.9 s | 14 tests, 14.7 s | +2 tests; all pass |
| Full `run_bridge_tests.ps1` | n/a | 17.2 s | 14 Python + supervisor state tests, all pass |

The real-provider B comparison was run twice with the same fixture and seed
(`fc1e551` serial file vs current code); candidate win counts differ (3/4 vs
4/4) because the provider is not deterministic, but both runs passed valid-pair
and fail-closed checks.

## 1214 model path probe

Through `harness/bridge_shim.py` with the pinned model
`deepseek-v4.1-flash-1214`: one minimal call returned `{"ok":true}` in 5.19 s;
four concurrent minimal calls all returned the pinned model, wall 7.36 s
(individual 3.14-7.36 s).  Real B evidence also returned model 1214 with
`shim_log_delta=4` and `no_a_calls_during_b=true`.

## Tests

- `Python314\python.exe tools\code_bridge\tests\test_bridge_fixes.py` -> 14/14 OK.
- `powershell -File tools\code_bridge\tests\test_supervisor_bridge_state.ps1` -> all assertions PASS.
- `powershell -File tools\code_bridge\tests\run_bridge_tests.ps1` -> exit 0.
- Independent inner tester (`harness-v3 tester`, no source edits): full entrypoint
  exit 0 (Python 14/14, 46/46 supervisor assertions); single-pair provider
  error/model violation/unparseable choice, lock before/during B, missing or
  extra shim log, missing patch, stale run_id, and tampered pair/raw/manifest/
  exe all REJECT and were not adopted; runner-owned shim started exactly once,
  stopped on normal/no-edit/skip-B/exception paths, and was not leaked.  Its
  delayed-mock medians (250 ms / 500 ms) were 1.513 s -> 0.740 s and
  2.520 s -> 0.964 s, matching the trend above.

## Unresolved / intentionally left

- B still requires all 4 pairs to succeed; a provider error in any concurrent
  pair is still fail-closed REJECT.  Lower concurrency with `--b-workers 1` or
  `--workers 1` if a provider rate-limits.
- The runner still rehashes the built exe to create build evidence and B/adoption
  rehash it again by design.
- B still reads the full `shim_calls.jsonl` before and after the pair window.  A
  tail-only read was considered but left out to keep the existing exact log /
  rotation fail-closed semantics unchanged.
- Real provider latency and model choice remain external; no retry budget was
  added to B.
- Hygiene only: an ignored, untracked stale copy `tools/code_bridge/code_bridge/`
  exists (older agent, no B evaluator) and is not referenced by the tested path.
  It was not modified in this pass.
