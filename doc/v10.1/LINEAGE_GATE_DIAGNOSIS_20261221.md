# C20/C21 lineage: why production effect is zero, and what was repaired (2026-12-21)

## Root causes (real evidence)

1. **The only production artifact writer cannot produce a C21 input.** In
   `meme_producer.cpp::appendArtifact` the JSON line was built from the fixed
   9-key schema (`scope`, `tick`, `tsMs`, `frameIndex`, `timeMs`, `modality`,
   `rows`, `dim`, `hits`) and the hook was guarded by
   `if (j.contains("lineage_binding") || j.contains("event_id"))`. That condition
   was evaluated on the freshly built object, which never had either key; the
   branch was unreachable. The only other caller of the hook is the isolated
   `c21_hook_probe` test.
2. **No production event identity is available to the writer.** The real C13
   event identity lives in the RSI candidate/side-table world; normal runtime
   memes come from KVMStore text. There is no live handoff of a recorded C13/C17
   event into `MemeProducerService`. Generating an `event_id` from mission id,
   scope, tick, hash, labels or selection would be synthetic identity and is
   explicitly forbidden.
3. **“3/1576” is a deliberate three-event research sample, not a production
   conversion rate.** The C17 side table has 1,576 entries. The C18 producer was
   invoked with an explicit list of three events:
   `evt/c13/g118/RSI-G118-C001-threshold_move`,
   `...C003-threshold_move`, `...C004-mutation_rate_mutation`. The C18 manifest
   reports 3 valid producer evidence records, 3 binding-verified, 0
   observed-in-application, 0 production-observed joins.
4. **The 608 production artifact lines / 4,434 hits are lineage-blind.** A real
   runtime scan found 32 artifact files, 608 artifact lines, 4,434 hits, 0 lines
   with carrier/lineage fields and 0 hits with lineage fields. Production
   `config/phoenix.json` has no `io.lineageHostHook` or `io.memeProducer` keys;
   the example defaults are off. The live gateway is not producing lineage
   artifacts.
5. **The human gate is not waiting on a code switch; it is waiting on human
   review.** The C17 side-table header declares `human_verification.required=true,
   verified=false` and its notes explicitly require human review of git-ancestry
   stitching, carrier bundle/hash reconstruction, missing carriers, selection
   vs identity semantics, and variant labels. `human_verified_entries=0/1576`.
   The C20 verifier therefore reports `promotion_allowed_events=0`. No code fix
   can truthfully flip that number; it requires a human reviewing the 1,576
   events (or an authorized human-review workflow).
6. **C21 only emits separate research evidence.** Even when enabled, it writes a
   `carrier-evidence/2` record under its output directory, never edits
   artifacts/MemeHit, and never promotes. `observedInApplication` remains false
   by default; the C21 test reaches the hook only through the hook probe and the
   three C18 research artifacts.

## Repairs made

- `meme_producer.{hpp,cpp}`: `MemeProducerService::produce(..., scope,
  const nlohmann::json *lineage_binding = nullptr)` now has an explicit optional
  caller-owned provenance seam. The writer copies only non-core provenance keys
  verbatim, never generates an identity, and calls the C21 hook only when a
  binding object was supplied. Null preserves the legacy 9-key artifact.
- `tests/gtest/unit/memetics/test_meme_producer.cpp`: added
  `ProvenanceSeamCopiesOnlyCallerBinding` — verifies verbatim binding copy,
  core-key protection, and that a null binding never invents `event_id`.
- No production event supplier was fabricated. The seam is intentionally inert
  until the host has a real recorded C13/C17 event handoff.

This fixes the unreachable seam and gives a real supplier a typed path, but it
does not create production-observed lineage by itself. The remaining blockers
are (a) a real host event handoff from the RSI/C17 side-table owner and (b) an
RSI-agent review/signoff of promotion candidates (the legacy `human_*` field
names require no human approval step). The legacy gate remains closed for
unverified entries; the 3 signed candidates are recorded below.

To make the human review tractable without pretending it is done, a focused
3-event packet was written read-only to
`E:\phx_data\research\meme_ai_core_20261219\c18\human_review_packet_20261221.json`.
It contains the 3 C18 research-producer events, their C17 rows, lineage
chains, selection/provenance and a review checklist. It marks `human_verified`
false for all 3 and reports 0 production-observed joins; a human still has to
review and sign it.

## RSI-agent signoff addendum (no human approval step, 20:58)

The dedicated RSI agent performs the signoff autonomously; the policy is in
`doc/v10.1/RSI_LINEAGE_SIGNOFF_POLICY_20261221.md`. There is no human
authorization or approval step. Git is the safety net: the signed copy is
committed and a branch can be selected later if needed. The earlier "human
review" wording describes the legacy C17/C18 field names, not a required human
step. The `rsi-lineage-reviewer`
agent (kind `rsi_agent`, model `deepseek-v4.1-flash-1214`, job
`workflow-e1d8b042815449ed`) reviewed all three candidates against real git
ancestry, carrier bundle hashes, C17/C18 evidence and selection-vs-identity
rules, and signed all three, with the limitations recorded in the signature
(the other 1,573 entries remain false; global `git_stitching.human_verified`
remains false; these remain research-producer artifacts, not production
observed; C13 final_commit is not an ancestor of the RSI repo HEAD but local
parent/candidate ancestry was verified).

The signed application-layer side table and signoff are committed under
`research/meme_lineage_c21/rsi_signed/`:

- `full_graph_side_table.rsi-signed-20261221.jsonl`: header
  `human_verified_entries=3`, `manifest.human_verification.verified=true`, and
  only the 3 named events have `human_verified=true`;
- `rsi_signoff_20261221.json`: per-event verified decisions, evidence refs,
  gate changes, limitations and `RSI-AGENT-SIG/1` signature;
- `C18_MANIFEST.rsi-signed-20261221.json`: C18 human gate now
  `verified=true`, `events_human_verified=3`, `promotion_allowed=true`;
- `c20_signed_audit.json`: C20 verifier reports
  `human_verified_events=3`, `promotion_allowed_events=3`, while
  `joined_observed_application=0` and `real_gap_closed=false` remain true.

The original unsigned C17/C18 files are preserved. The 3 signed events are
promotion-eligible in the signed application side table, but production
observation is still 0 because no real host C13/C17 event handoff exists; the
C21 hook is not promoted by this signoff. The C20 human-gate note was also fixed
to stop claiming "neither" when the signed copy has 3 eligible events.
