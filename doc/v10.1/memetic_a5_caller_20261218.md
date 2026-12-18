# A5 product caller — MemeGraph::buildWindow(FrameMemeSet) in the mission outline

Status: **implemented in product source (uncommitted); safe product compile
73/73 TUs + link success; helper 5/5 and affected gtest suites 34/34 pass;
literal full gtest run complete (4682 tests: 4674 passed, 2 skipped, 6 baseline
failures; not green); isolated A5 outline comparison run and seed-quality/rank
refined (top-4 goal-term coverage 8/8).** 2026-12-18. This closes the A5 seam that was
previously pure-but-uncalled: the `MemeGraph::buildWindow(FrameMemeSet, ...)`
overload at `main_hub_parts/041_class_memegraph.inc:220` now has a product
caller in `GatewayServer::buildMissionOutline`.

## 1. Files

| file | change |
|---|---|
| `memetic_frame.hpp` / `.cpp` | pure `mergeMemeWindowOrder(windowIds, fallbackOrder, allowedIds)` helper: window ids lead, snapshot filter, dedup, legacy fallback preserved |
| `tests/gtest/unit/memetics/test_memetic_outline_order.cpp` | new 5-test gtest for the helper + dedicated-gate default/independence |
| `main_hub_parts/116_section_tail.inc` | A5 caller in `buildMissionOutline`; A5 gate uses `ioCfg.graphWindow` |
| `io_decomp_config.hpp` | dedicated `io.decomp.graphWindow` field/loader (default false, env `AI_IO_DECOMP_GRAPH_WINDOW`) |
| `config/phoenix.example.json` | documents `"graphWindow": false` under `io.decomp` |
| `doc/v10.1/memetic_a5_caller_20261218.md` | this note |

No build-list change: `memetic_frame.cpp` is already in `compile.bat` /
`compile_gtest.bat`; the new test is auto-globbed by
`compile_gtest.bat` (`tests/gtest/**/*.cpp`).

## 2. What the caller does

In `GatewayServer::buildMissionOutline(goal)` (116:8654), when the dedicated
`io.decomp.graphWindow` gate (default false, env
`AI_IO_DECOMP_GRAPH_WINDOW`) and the meme producer service are enabled and
`goal` is non-empty:

1. Create a text `SemanticUnit` for the A5 **content-word view** of the goal
   (`a5OutlineSeedText` strips instruction/filler words such as
   write/briefing/history/sections and the `1200` length token; the general
   producer/A4 path still receives the full goal) and call the existing
   `enrichUnitWithMemeSet(unit)` (no scope: no artifact/tick file; one producer
   log line per unique goal).
2. Compute `seeds = memeSetGraphWindow(unit.memeSet, io.decomp.minWeight,
   maxSeedIds)` with `maxSeedIds = clamp(mission.outlineSize, 1, 24)`.
3. If non-empty, call the A5 product seam:
   `rtState->graph().buildWindow(unit.memeSet, {}, io.decomp.graphWindow,
   io.decomp.graphRadius, io.decomp.minWeight, maxSeedIds)`.
4. Rank the full A5 window as a candidate set (do **not** filter by
   `exportSnapshot`: that path caps at 8,192 nodes and would drop the
   highest-weight goal seeds): the seed IDs come first in weight order, then
   the remaining window nodes are sorted by node specificity and the top 24
   receive the same goal-word lift as the legacy path. The legacy
   specificity/goal-word/BFS ordering fills the remainder; the outline is still
   capped by `mission.outlineSize` (default 12).
5. Fail-open: the whole block is in its own try/catch and any failure leaves
   the legacy outline untouched. Flag-off, producer-off, empty/weak sets and
   cache hits take the exact legacy path (the prepend list is empty).

The important semantic: A5 now genuinely selects mission graph seeds from the
produced `FrameMemeSet`; it does not use the parked native-width row route.
`send128` remains false; no default changed.

## 3. Validation (sidecar)

- `test_memetic_outline_order.cpp`: **5/5 pass** (window leads, snapshot
  filter/dedup, empty allowed, empty window fallback, and the dedicated
  `graphWindow` default-off/independent-of-A4 test).
- `a5_seed_probe.cpp` run on the real rich-store gateway artifacts
  (`run_richstore_allarms_20261218/ON-r1/meme_sets`, minWeight 0.05,
  maxIds 12): **8/8 missions get non-empty A5 seeds**; per-mission seed counts
  4/6/2/5/5/5/3/3 (top-12 cap), cross-mission seed-set Jaccard **0.01**.
  Artifacts: `E:\phx_data\research\memetics_phoenix_app_20261217\a5_seed_probe_results.json`.
  This is the data the new caller passes to the A5 overload.
- The 116 caller block was initially compile-checked with a mock graph/runtime
  (`a5_caller_compile_check.cpp`); the final ranked block compiled in the
  73-TU product build (link exit 0).
- The **actual MemeGraph class** was compiled in a sidecar with an in-memory
  KeyValueStore and exercised (`a5_overload_probe.cpp/.exe`):
  `buildWindow(memeSet, {"fallback"}, true, 1, 0.05, 12)` returned the two
  expected meme nodes (`meme_a` seed + `meme_b` neighbour, fallback excluded);
  with decomp disabled it returned the fallback window. Output:
  `A5_OVERLOAD_PASS`.
- Isolated `/api/gnn/outline` (A4 off, producer on, 8 goals): initial raw
  window-prefix caller produced 8 distinct outputs (170–332 chars) with top-4
  goal-term coverage 3/8; a specificity-only ranking attempt failed because
  `exportSnapshot` caps at 8,192 nodes and filtering the window by it dropped
  the highest-weight seeds. Seed-priority ranking reached 7/8, and the final
  A5 content-word seed filter fixed Byzantine: **top-4 goal-term coverage 8/8**
  (OFF 0/8), 8 distinct outlines 184–397 chars (mean 224.5), 0/12 overlap with
  OFF. Radius study: **radius 1** keeps 8/8 coverage and cuts ON mean latency
  from 1.756 s (radius 2) to **1.075 s**; radius 0 (seed-only) is 1.018 s but
  retains 6.62/12 legacy items. Recommended A5 setting: `io.decomp.graphRadius=1`
  when enabled (default remains 2). Details:
  `RESULT_a5_outline_ranking_20261218.md` and
  `RESULT_a5_byzantine_seed_radius_20261218.md`.
- Existing pure A5 selection tests (`test_io_decomp_integration.cpp`) remain in
  the gtest tree; a sidecar link of that file needs the full product's async
  deps, so it was not rebuilt here.

## 4. Limitations / merge notes

- **Product compile:** a safe per-TU ccache sidecar build of 73 current sources
  (including `memetic_generator.cpp` + `main.cpp`) succeeded; the copied build
  driver needed a `-Wl,-Map=` argument fix. The final content-filter/ranking
  binary is `build/tmp/a5_gate/phoenix_main_a5_rank4.exe` (sha256
  `FA6AC33A…7262`; pre-ranking binary was `D03895CF…7A87`). No
  `compile.bat` (server-killing) run; production binary untouched. The full
  gtest runner compiled safely in `build/tmp` (200 sources, exit 0); affected
  suites pass 34/34; the **literal full run completed** (4682 tests/346 suites:
  4674 passed, 2 skipped, 6 baseline failures), so the full gate is complete
  but not green. See
  `E:\phx_data\research\memetics_phoenix_app_20261217\RESULT_a5_gate_compile_outline_20261218.md`
  and `BASELINE_GTEST_20261218.md` for the gate details and baselines.
- A5 has its own `io.decomp.graphWindow` gate (default false, env
  `AI_IO_DECOMP_GRAPH_WINDOW`), separate from `io.decomp.enabled`: enabling A5
  does **not** arm the parked native-width A4 row fallback. `io.decomp.enabled`
  remains the A4 gate.
- With flags on, `buildMissionOutline` runs the producer once per unique goal
  (outline cache). This adds one `[io-decomp] meme producer` log line per goal;
  scope is empty so no artifact is written. If an A/B benchmark counts producer
  lines, use a distinct scope or cache the FrameMemeSet.
- The outline cache key is still the goal; toggling flags mid-process does not
  invalidate a cached outline (same as prior behavior).
- No entropy/media calibration, no default flip, no commit.

## 5. Next

1. Full gtest gate is complete but not green (4682 tests: 4674 passed, 2
   skipped, 6 baseline failures). Recommend a formal baseline allowlist for
   those six; affected A5/memetic/io-decomp suites are 34/34. See
   `BASELINE_GTEST_20261218.md`.
2. A5 seed quality and ranking are improved (content-word filter; top-4 8/8).
   Recommended latency setting: `io.decomp.graphRadius=1`; remaining defects are
   noisy/repeated post-seed items, Byzantine outline duplicates, and a ~1 s
   producer floor. No default enablement.
3. No default change without a mission-outline A/B.



