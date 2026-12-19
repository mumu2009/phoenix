# C20 merged application lineage path (research-only)

Status: research-only memetics code merged into the production tree under the
tracked offline path `research/meme_lineage_c20/`. No host startup, production
default, build list (`compile.bat` / `compile_gtest.bat`), `MemeHit`, fusion,
generator, entropy ledger, extractor, `replica_trace`, `memetic_existence`,
human-verification gate or promotion path was changed. No API/A-B call, live
write or new macro gate was added.

## Merged files

| File | Role |
|---|---|
| `research/meme_lineage_c20/meme_lineage_sidecar.cpp` | C14 sidecar codec, unchanged. |
| `research/meme_lineage_c20/meme_lineage_application_side_table.hpp` | C17 read-only side-table join extended with C18 `carrier-evidence/2` and the research-producer binding contract. |
| `research/meme_lineage_c20/meme_lineage_application_side_table.cpp` | Merged C20 C++ tool: `build` (real C13 sidecar -> side table) and `join`/`verify` (real C18 producer evidence -> side table). |
| `research/meme_lineage_c20/meme_lineage_research_producer.py` | C18 research producer, unchanged (the exact C18 file/hash). |
| `research/meme_lineage_c20/meme_lineage_c20_merge_test.py` | Real-data integration test. |
| `research/meme_lineage_c20/build_c20_offline.bat` | Dedicated offline build/test target (not part of the host build). |

The C17 fixture generator was not carried into the merged path. The merged
join accepts `research_producer_artifact` (real C18 research artifact,
`fixture_only=false`, `observed_in_application=false`) and the future
`application_artifact_observed` kind; it rejects `research_fixture_artifact`.
C19 synthetic data is not referenced anywhere.

## Build and test

```text
cd <repo root>
build_c20_offline.bat
rem or:
research\meme_lineage_c20\build_c20_offline.bat
```

The target builds `build/tmp/c20/meme_lineage_application_side_table.exe` and
runs the real-data C20 test. The test uses
`E:\phx_data\research\meme_ai_core_20261219\c14\full_graph_sidecar.json`,
`...\c17\full_graph_side_table.jsonl`, `...\c18\producer` and the real C13 git
repository `E:\phx_data\rsi_prompt_evolve5\repo`. It proves the C13 rebuild is
byte-identical to the C17 side table, the C18 producer re-emits byte-identical
real artifacts/evidence, the merged C++ verifier accepts 3 real non-fixture
research-producer joins, and the C18 negative controls still fail correctly.
Production runtime artifacts are scanned read-only and remain lineage-blind.

## Host boundary

This stage does not touch host startup. Any future host hook must be
feature-guarded and default-off, read-only, must not add fields to `MemeHit`,
must not derive identity from labels/selection/fidelity/copy evidence, must not
retroactively inject lineage into existing runtime artifacts, and must preserve
the human-verification promotion gate. No event is promoted in this stage.
