# A5 quality A/B — parallel run (2026-12-20 17:25–)

A5 was resumed in parallel with the supervisor and the 3h stability run.
No bridge/build idle window was required; the A5 copy uses its own ports and
ramp. No 8B.

## A5-ON r1 — valid

- Started 17:25:14, completed 17:41:22 (16 min), exit 0.
- `assigned=8/8`, `outline_ok=8/8`, `a5_gate=8/8`, `producer=243`,
  `outline_in_prompt=113`, `outline_marker=76`, `delivered_parents=8/8`.
- VERDICT: `valid dryRun=False`.
- Evidence: `E:\phx_data\research\side1_ab_20261219\a5_quality_ab_20261220\A5-ON-r1\arm_verify.json`
  and `logs\run_meta.txt`.
- This ran while the supervisor was in `code-bridge tr-2-2` and the 3h
  stability run was active; production remained healthy.

## Current state

- Prior valid arms retained: `LEGACY-r1`, `A5-OFF-r1`.
- `A5-OFF r2` started at 17:41:22 on port 5183.
- The pre-existing independent partials/contaminated arms remain archived and
  are not counted.
- No 8B; no production default/enable change.
