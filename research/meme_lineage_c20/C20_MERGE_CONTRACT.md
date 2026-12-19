# C20 merged application-lineage contract (research-only)

Status: **research prototype / provisional**. One full physical application
copy at `a5a1036`; no production change, host startup change, live write, API/
A-B call, new macro gate, default flip or promotion. Human verification remains
required and false. C19 synthetic data is quarantined and excluded. The C13/C18
real data and the C17 side table are used unchanged.

## 1. Merge shape

C20 merges two previously separate research seams into one C++ verifier plus
the unchanged C18 producer:

- **C17 seam:** read-only application-side side table keyed by `event_id`, built
  from the C13 full-graph sidecar through the C14 codec, plus strict
  carrier-evidence join by `event_id` + `carrier_id` + record/file SHA-256.
- **C18 seam:** new application-format artifacts carrying an explicit
  `lineage_identity` mirror, plus `carrier-evidence/2` records and a git-
  reconstructed C13 carrier-bundle verification report.
- **C20 merge:** the C++ verifier accepts `carrier-evidence/2`, verifies the C18
  binding against the read-only side table, and counts only a joined artifact
  whose binding checks all pass as a full verified real research-producer join.
  The C17 fixture generator is not carried over; `research_fixture_artifact` is
  rejected by the merged join. C19 synthetic data is not referenced.

Files in the C20 research clone (`tools/`; force-added in the clone only):
`meme_lineage_sidecar.cpp` (unchanged C14 codec),
`meme_lineage_application_side_table.hpp/.cpp` (merged C20),
`meme_lineage_research_producer.py` (unchanged C18),
`meme_lineage_c20_merge_test.py`, `meme_lineage_c20_README.md`.

## 2. Merged CLI

```text
meme_lineage_application_side_table build
    --sidecar FILE [--input-format auto|json|jsonl]
    [--side-table-out FILE] [--audit-out FILE] [--generator-out FILE]
    [--app-artifacts-dir DIR] [--sample N]

meme_lineage_application_side_table join|verify
    --side-table FILE --carrier-evidence FILE
    [--bundle-verification FILE] [--artifact-root DIR]
    [--app-artifacts-dir DIR] [--audit-out FILE] [--details-out FILE]
```

`verify` is an alias of `join` used by the C20 test. The side table is read-only
and is never written by `join`/`verify`.

## 3. Evidence acceptance in the merged path

| evidence_kind | Required flags | C20 handling |
|---|---|---|
| `research_producer_artifact` | `fixture_only=false`, `observed_in_application=false` | Accepted; full-verified only after the C18 binding audit passes. |
| `application_artifact_observed` | `fixture_only=false`, `observed_in_application=true` | Accepted for a future production-observed path; not used in C20 (0 joins). |
| `research_fixture_artifact` | n/a | **Rejected** by the merged join; fixtures are not mixed into the real path. |

The record must still be `research_only/read_only`, SHA-256, with
`carrier_digest_subject=artifact_record_bytes_without_line_terminator`,
`carrier_evidence_is_not_lineage_identity=true`,
`lineage_identity_derived_from_this_evidence=false`, and consistent
fixture/observed flags.

## 4. C18 binding checks (all required for full verification)

- artifact `event_id`, `parent_event_id`, `carrier_id` equal the side-table
  entry;
- artifact `lineage_identity` is an exact mirror of the side-table entry's
  `lineage_identity` (`basis`, `admitted`, `chain_event_ids`);
- artifact `carrier_digest` equals the recorded C13 carrier-bundle hash;
  algorithm sha256; digest subject
  `c13_recorded_carrier_bundle_text_lf`;
- `lineage_identity_construct=c13_recorded_lineage_identity`,
  `lineage_identity_source=lineage_identity`,
  `lineage_identity_mirror_only=true`, and no identity derivation from frame
  label, selection, fidelity, replica-trace copy evidence or this artifact;
- `replica_trace_copy_evidence_construct=replica_trace_copy_evidence_lineage`
  and `..._used_as_identity=false`;
- `lineage_binding_construct=c18_research_producer_lineage_binding`,
  research-only, mode `mirror_of_c17_side_table`, `new_artifact_only=true`,
  `retroactive_injection=false`;
- `hits_lineage_blind=true`, `frame_labels_are_annotation_only=true`,
  `carrier_evidence_is_not_lineage_identity=true`, C13 annotation-label caveat
  true, and no hit object contains event/parent/carrier/lineage fields;
- `carrier_bundle.sha256` equals the recorded bundle hash,
  `carrier_bundle.hash_verified_from_git=true`, and — when
  `--bundle-verification` is supplied — the producer's git reconstruction row
  has the same event/carrier/bundle hash, `hash_verified=true`, matching file
  rows and bytes.

Without the bundle-verification report, a producer join is not counted as
"full verified" (mirroring C18). C20 does not silently claim production
observation; `full_verified_research_producer_artifacts` and
`full_verified_observed_application` are separate counters.

## 5. Invariants

1. `MemeHit`, `FrameMemeSet`, `ExtractorRegistry`, `fuseMemeSets`,
   `memetic_generator`, `EntropyLedger`, `replica_trace` and `memetic_existence`
   remain lineage-blind and unchanged. No lineage field is added to `MemeHit`.
2. `c13_recorded_lineage_identity` is the sole identity source;
   `replica_trace_copy_evidence_lineage` remains a separate copy-evidence
   instrument and is never identity. Labels, selection, fidelity, similarity,
   `memeId`, extractor id and carrier content hash never create or merge
   identity.
3. A label match is never a join. Fixtures/C19 synthetic data are not part of
   the merged path.
4. No host startup, production default/build list, API/A-B, live write, new
   macro gate or promotion wiring is added.
5. Human verification remains required and false; promotion-eligible events 0.

## 6. Real result and theory cautions

Real data result: the merged C++ verifier verifies **3 real non-fixture
research-producer joins**, 0 fixture joins, 0 production-observed joins; the
C13/C17/C18 inputs are byte-unchanged and the C18 producer re-run reproduces
byte-identical outputs. The read-only production scan still has 0 carrier-
evidence fields in 608 artifact lines / 4,434 hits.

The theory conclusions and mandatory "do not claim" cautions are merged into
`REPORT_C20.md` §5 and archived at
`c20/C20_THEORY_MEMETICS_RSI_MERGE.md`. In particular: C13 is lineage-stable
and inheritance-strong but evidence-limited, variation-narrow and
selection-integrity-unmeasured; it is not a demonstration of effective/
capability RSI. `judgeCopy`/KEEP/frame labels/carrier hashes are not identity.
Do not call the 3 research-producer joins production-observed transmissions.
Do not use C19 synthetic data. Human verification is false and promotion is 0.

## 7. Merge path to production

No production change in this stage. On separate approval: port the merged files
to a reviewed production branch, explicitly track them (the production `tools/`
directory is gitignored), add a dedicated offline/research build target first,
re-run the real-data test against the reviewed inputs, and keep generated
artifacts out of the live runtime store. Any future host hook must be
feature-guarded and default-off, read-only, add no `MemeHit` field, emit only
new artifacts, perform no retroactive lineage injection, and preserve the
human-verification promotion gate. Rebuild the host only after review; the
production tree remains unchanged until then.
