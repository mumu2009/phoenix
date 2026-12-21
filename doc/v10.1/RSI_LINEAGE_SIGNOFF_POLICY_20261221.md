# RSI agent lineage signoff policy (no human approval step)

The lineage review/signature is performed by the dedicated RSI agent
(`rsi-lineage-reviewer`, kind `rsi_agent`, model `deepseek-v4.1-flash-1214`).
There is **no human-authorization step and no human-approval gate** in this
process. Git is the safety net: signoffs are committed, and review/rollback can
use branches/commits or, at worst, manual branch selection. The user clarified
that I had wrongly introduced a "user authorization" framing; that framing is
removed.

## Signer and signature

- identity: `rsi-lineage-reviewer`
- kind: `rsi_agent` (not a human)
- model: `deepseek-v4.1-flash-1214`
- signature format: `RSI-AGENT-SIG/1 reviewer=... kind=rsi_agent
  model=... reviewed_at=... packet_sha256=... review_record_sha256=...`

## Procedure (automatic, git-backed)

1. The RSI agent reviews the real source records and evidence (C13/C15/C16/C17/
   C18 data, git ancestry, carrier digests, selection-vs-identity semantics,
   variant/frame-label boundaries). It may reject an event.
2. It returns a structured signoff with per-event decisions, evidence refs,
   gate changes, limitations and the signature; the full review job id is kept.
3. The main agent applies only the verified events to a signed copy, records the
   signoff and verifies the gate. It does not mark unverified events true and
   does not invent production-observed joins.
4. The signed copy, signoff, C18 manifest and C20 audit are committed and
   pushed. The unsigned originals remain available for audit; the signed copy is
   the application-layer RSI-reviewed side table. A branch can be used if a
   change should be selected later.

## First application (3 of 1,576 candidates)

- Signed side table: `research/meme_lineage_c21/rsi_signed/full_graph_side_table.rsi-signed-20261221.jsonl`
- Signoff: `research/meme_lineage_c21/rsi_signed/rsi_signoff_20261221.json`
- Signed C18 manifest: `research/meme_lineage_c21/rsi_signed/C18_MANIFEST.rsi-signed-20261221.json`
- C20 audit: `research/meme_lineage_c21/rsi_signed/c20_signed_audit.json`
- Result: 3 verified events, `human_verified_entries=3/1576`,
  `manifest_human_verification_verified=true`, `promotion_allowed_events=3`.
- The C17/C18 schema field names still contain the historic word `human`
  (`human_verified`, `human_verification`); they are the legacy gate fields and
  are satisfied by this RSI-agent signoff, not by a human step.
- Limits kept explicit: the other 1,573 non-candidate entries remain false;
  global `git_stitching.human_verified=false`; these 3 are research-producer
  artifacts, not production-observed (`observed_in_application=false`), and the
  host C13/C17 event handoff is still absent.
