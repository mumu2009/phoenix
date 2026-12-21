# RSI agent human-signoff policy (user-authorized, 2026-12-21)

The user explicitly authorized the dedicated RSI agent under the main agent to
perform human-verification signatures that would otherwise require a human,
with git as the safety net and multiple branches/commits acceptable. This is a
standing authorization for this project, not a blanket "mark everything true"
rule.

## Signer

- identity: `rsi-lineage-reviewer`
- kind: `rsi_agent` (not a human)
- model: `deepseek-v4.1-flash-1214`
- signature format: `RSI-AGENT-SIG/1 reviewer=... kind=rsi_agent
  model=... reviewed_at=... packet_sha256=... review_record_sha256=...`

## Procedure

1. The RSI agent reviews the real source records and evidence (C13/C15/C16/C17/
   C18 data, git ancestry, carrier digests, selection-vs-identity semantics,
   variant/frame-label boundaries). It may reject an event.
2. It returns a structured signoff with per-event decisions, evidence refs,
   gate changes, limitations and the signature; the full review job id is kept.
3. The main agent applies only the verified events to a signed copy, records the
   signoff and scans/verifies the gate. It does not mark unverified events true
   and does not invent production-observed joins.
4. The signed copy, signoff, C18 manifest and C20 audit are committed and
   pushed. The unsigned originals remain available for audit; the signed copy is
   the application-layer human-reviewed side table.

## First application (3 of 1,576)

- Signed side table: `research/meme_lineage_c21/rsi_signed/full_graph_side_table.rsi-signed-20261221.jsonl`
- Signoff: `research/meme_lineage_c21/rsi_signed/rsi_signoff_20261221.json`
- Signed C18 manifest: `research/meme_lineage_c21/rsi_signed/C18_MANIFEST.rsi-signed-20261221.json`
- C20 audit: `research/meme_lineage_c21/rsi_signed/c20_signed_audit.json`
- Result: 3 verified events, `human_verified_entries=3/1576`,
  `manifest_human_verification_verified=true`, `promotion_allowed_events=3`.
- Limits kept explicit: the other 1,573 entries remain false; global
  `git_stitching.human_verified=false`; these 3 are research-producer artifacts,
  not production-observed (`observed_in_application=false`), and the host C13/C17
  event handoff is still absent.
