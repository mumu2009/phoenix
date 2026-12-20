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

## A5-OFF r2 — valid

- Started 17:41:22, completed 17:57:27 (16 min), exit 0.
- `assigned=8/8`, `outline_ok=8/8`, `a5_gate=0` (expected OFF), `producer=220`,
  `outline_in_prompt=109`, `outline_marker=81`, `delivered_parents=8/8`.
- VERDICT: `valid dryRun=False`.
- Evidence:
  `E:\phx_data\research\side1_ab_20261219\a5_quality_ab_20261220\A5-OFF-r2\arm_verify.json`.

## A5-ON r2 — valid

- Started 17:57:27, completed 18:13:40 (16 min), exit 0.
- `assigned=8/8`, `outline_ok=8/8`, `a5_gate=8/8`, `producer=229`,
  `outline_in_prompt=104`, `outline_marker=71`, `delivered_parents=8/8`.
- VERDICT: `valid dryRun=False`.
- Evidence:
  `E:\phx_data\research\side1_ab_20261219\a5_quality_ab_20261220\A5-ON-r2\arm_verify.json`.

## LEGACY r2 — valid

- Started 18:13:40, completed 18:29:47 (16 min), exit 0.
- `assigned=8/8`, `outline_ok=8/8`, `a5_gate=0`, `producer=0`,
  `outline_in_prompt=104`, `outline_marker=69`, `delivered_parents=8/8`.
- VERDICT: `valid dryRun=False`.
- Evidence:
  `E:\phx_data\research\side1_ab_20261219\a5_quality_ab_20261220\LEGACY-r2\arm_verify.json`.

## A5-ON r3 — valid

- Started 18:29:47, completed 18:45:53 (16 min), exit 0.
- `assigned=8/8`, `outline_ok=8/8`, `a5_gate=8/8`, `producer=277`,
  `outline_in_prompt=127`, `outline_marker=78`, `delivered_parents=8/8`.
- VERDICT: `valid dryRun=False`.
- Evidence:
  `E:\phx_data\research\side1_ab_20261219\a5_quality_ab_20261220\A5-ON-r3\arm_verify.json`.

## LEGACY r3 — valid

- Started 18:45:53, completed 19:01:58 (16 min), exit 0.
- `assigned=8/8`, `outline_ok=8/8`, `a5_gate=0`, `producer=0`,
  `outline_in_prompt=113`, `outline_marker=76`, `delivered_parents=8/8`.
- VERDICT: `valid dryRun=False`.
- Evidence:
  `E:\phx_data\research\side1_ab_20261219\a5_quality_ab_20261220\LEGACY-r3\arm_verify.json`.

## A5-OFF r3 — valid (last arm)

- Started 19:01:58, completed 19:18:07 (16 min), exit 0.
- `assigned=8/8`, `outline_ok=8/8`, `a5_gate=0`, `producer=159`,
  `outline_in_prompt=72`, `outline_marker=51`, `delivered_parents=8/8`.
- VERDICT: `valid dryRun=False`.
- Evidence:
  `E:\phx_data\research\side1_ab_20261219\a5_quality_ab_20261220\A5-OFF-r3\arm_verify.json`.

## Final state

- All nine arms are valid (3 × LEGACY/A5-OFF/A5-ON); all delivered 8/8.
- Primary A5-ON − A5-OFF rubric difference: **−0.042**, 95% CI [-0.208, 0.125],
  sign p=1.0; benefit criterion not met. Decision: keep
  `mission.outlineInPrompt` default false.
- Final analysis: [A5_QUALITY_AB_RESULT_20261220.md](A5_QUALITY_AB_RESULT_20261220.md);
  full JSON at
  `E:\phx_data\research\side1_ab_20261219\a5_quality_ab_20261220\summary_a5_delivered.json`.
- The pre-existing independent partials/contaminated arms remain archived and
  are not counted.
- No 8B; no production default/enable change.
