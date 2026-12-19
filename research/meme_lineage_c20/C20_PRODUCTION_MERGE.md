# C20 production merge report (2026-12-19)

Status: **final merge stage, research-only code ported into the production tree
as a tracked offline path.** No production default, host startup, build list
(`compile.bat` / `compile_gtest.bat`), `MemeHit`, `FrameMemeSet`, fusion,
generator, entropy ledger, extractor, `replica_trace`, `memetic_existence`,
human-verification gate or promotion behavior changed. No API/A-B call, live
runtime write, new macro gate, C19 synthetic data, or new data collection. The
gateway on port 5096 stayed running.

## 1. Production baseline and rollback point

- Production tree: `E:\079\v6.0Alixander\phoenix`
- Branch: `main`
- **Rollback point (production HEAD before merge):**
  `a5a103635d884f128dca008e7daaf35ba4539878`
- **Merge commit (code + evidence, local history only):**
  `8a8779cddf2bf06e8f10707d1519a73955938dff`
  — `research(c20): port merged lineage path into production tree`
- Merge type: additive files only under `research/meme_lineage_c20/`. No
  existing tracked file was modified. No push was performed.
- This report is added by a follow-up report commit on top of the merge commit.

## 2. Files added (tracked in production)

Under `research/meme_lineage_c20/`:

| File | Role |
|---|---|
| `meme_lineage_sidecar.cpp` | C14 sidecar codec, unchanged (`b54e92…630a46`). |
| `meme_lineage_application_side_table.hpp` | C17 read-only side-table join extended with C18 `carrier-evidence/2` and the research-producer binding contract (`bcb3d3…`). |
| `meme_lineage_application_side_table.cpp` | Merged C20 C++ tool: `build` (real C13 sidecar -> side table) and `join`/`verify` (real C18 producer evidence -> side table) (`72cfd5…`). |
| `meme_lineage_research_producer.py` | C18 research producer, unchanged (`5e6209…eacc1910`). |
| `meme_lineage_c20_merge_test.py` | Real-data C20 integration test, ported for the tracked `research/meme_lineage_c20/` location. |
| `build_c20_offline.bat` | Dedicated offline build/test target; not part of the host build. |
| `meme_lineage_c20_README.md` | Tracked-location/build/contract summary. |
| `C20_MERGE_CONTRACT.md` | Merged C17/C18 contract and production merge path. |
| `evidence/…` | Committed test/audit evidence (see §4). |

Not changed: `compile.bat`, `compile_gtest.bat`, `main.cpp`, `memetic_frame.*`,
`memetic_generator.*`, `meme_producer.*`, `replica_trace.hpp`,
`memetic_existence.hpp`, production defaults/config, runtime_store.

## 3. Offline build target and build result

Dedicated target:

```text
cd E:\079\v6.0Alixander\phoenix
research\meme_lineage_c20\build_c20_offline.bat
```

It compiles the merged tool (not via `compile.bat` / `compile_gtest.bat`):

```text
g++ -std=c++20 -O2 -Wall -Wextra -Wno-unused-function -I . ^
  -o build\tmp\c20\meme_lineage_application_side_table.exe ^
  research\meme_lineage_c20\meme_lineage_application_side_table.cpp ^
  memetic_frame.cpp memetic_generator.cpp
```

Result: **build OK**, zero warnings (`build\tmp\c20\build_c20_offline.log` is
empty). Binary: 722,879 bytes, SHA-256
`0050e4c1a41faa42724b49d3a33cc3d79a64ab050427b2620e21a80b5f1e0b36` (the PE
binary hash can vary with the build timestamp; source hashes are stable).
The binary lives under `build/tmp/c20/` (gitignored), not in the live runtime.

## 4. Real-data test evidence

Target test: `research/meme_lineage_c20/meme_lineage_c20_merge_test.py`.
Result: **45/45 checks passed**, `ok=true`.

Committed evidence (from the production tree run):

- `research/meme_lineage_c20/evidence/test_report.json`
- `research/meme_lineage_c20/evidence/positive_audit.json`
- `research/meme_lineage_c20/evidence/negative_audit.json`
- `research/meme_lineage_c20/evidence/fresh_producer_audit.json`
- `research/meme_lineage_c20/evidence/rebuilt_full_graph_audit.json`
- `research/meme_lineage_c20/evidence/positive_details.jsonl`

Key checks from the production run:

| Check | Result |
|---|---:|
| Positive C18 evidence records | 3 |
| Joined | 3 |
| Joined real research-producer artifacts | **3** |
| Binding verified | 3 |
| Full verified real research-producer joins | **3** |
| Fixture-only records / joins | 0 / 0 |
| `observed_in_application=true` records / joins | 0 / 0 |
| Joined-but-binding-failed | 0 |
| Production-observed verified joins | **0** |
| Negative-control records | 10 |
| Negative joined / binding-failed / full verified | 1 / 1 / 0 |
| C13 full-graph rebuild | **byte-identical to C17 side table** `bd7c…8bd64` |
| Fresh C18 producer re-run | **byte-identical** artifact `a404102b…b29573`, evidence `fd19d6a9…79a477` |
| Production runtime scan | 44 JSONL / 608 artifact lines / 4,434 hits / **0** carrier-evidence fields |
| Host/data-layer files vs `a5a1036` | unchanged |
| Files changed vs `a5a1036` outside `research/meme_lineage_c20/` | none |

The C13 rebuild through the merged tool also reproduced the separation controls:
1,576 events, 1,575 identity copies, fidelity-gate loss 602, KEEP-only loss 150,
one frame label, 1,398 label+generation groups, 153 multi-event groups, 331
events in them, 178 collapsed by fusion, 8 generated variants with 0 lineage
ids, 0 promotion-eligible events.

The 3 verified real joins are the C13 events
`evt/c13/g118/RSI-G118-C001-threshold_move`,
`evt/c13/g118/RSI-G118-C003-threshold_move`,
`evt/c13/g118/RSI-G118-C004-mutation_rate_mutation`. They are non-fixture
research-producer artifacts with `observed_in_application=false`; they are not
production-observed transmissions.

## 5. Gateway health (port 5096)

The production gateway was not restarted, stopped, rebuilt or reconfigured.

- Before merge: PID `111328` (`phoenix_main`, production path), port 5096
  listening, `GET /api/health` HTTP 200
  `{"ok":true,"service":"phoenix-gateway",...}`.
- After merge: same PID `111328` on port 5096, `GET /api/health` HTTP 200
  `{"ok":true,"service":"phoenix-gateway",...}`. Other gateway endpoints
  (`/api/system/status`) were read-only and responsive.
- No production runtime file was written by this merge. The runtime scan in
  the test was read-only.

## 6. Invariants

1. Identity remains `c13_recorded_lineage_identity` only; frame labels,
   selection, fidelity, similarity, `MemeHit.memeId` and carrier content hashes
   are not identity.
2. `replica_trace_copy_evidence_lineage` remains a separate copy-evidence
   instrument, never the C13 identity gate.
3. `MemeHit` / fusion / generator / entropy / extractor lineage blindness is
   unchanged.
4. Fixtures and C19 synthetic data are not part of the merged path.
5. Human verification remains required and false; promotion-eligible events 0.
6. No host startup hook, default-off wiring, default flip, API/A-B call, live
   write or new macro gate was added.

## 7. Rollback

Because the merge is additive and changes no host code or runtime state:

- Safe code rollback: `git -C E:\079\v6.0Alixander\phoenix revert 8a8779c`
  (and revert the report commit if present), or simply remove
  `research/meme_lineage_c20/` from a review branch.
- Full local-history rollback point:
  `a5a103635d884f128dca008e7daaf35ba4539878` (tree before this merge).
- No gateway restart is required for rollback; the running gateway is unaffected
  by these offline research files. The rollback does not touch runtime_store.

## 8. Remaining gaps (unchanged by this merge)

- Production-observed joins remain 0; only 3 of 1,576 C13 events have
  research-producer artifacts.
- No host producer/hook exists yet; any future host hook must be separately
  reviewed, feature-guarded and default-off.
- The producer artifacts are research projections, not runtime frame
  extraction/KVMStore-resolved memes.
- C13 evidence limits and human verification remain open; no promotion.
