# A5 delivered-outline quality A/B — final result (2026-12-20 19:18)

> **2026-12-21 correction (see `SIDE1_AB_DIAGNOSIS_20261221.md`).** The profile
> used `mission.plainTextOnly=true`, so all heading components were unreachable
> and the rubric varied only between 6 and 7; the −0.042 result is not a valid
> quality test. The 0.219 vs 0.049 “outline overlap” below is an outline-side
> goal-keyword manipulation check, not deliverable adherence. The official
> verdict remains A5 off; a v2 profile with headings enabled and matched radius
> is prepared but not yet run.

The isolated A5 quality batch completed at 19:18:07 with exit 0. All nine
planned arms are valid (three reps × LEGACY/A5-OFF/A5-ON); every arm delivered
8/8 missions. The prior A5 source merge remains an opt-in path; no production
default or binary change was made by this run.

## Primary endpoint

`A5-ON − A5-OFF` rubric score on delivered-pair missions (n=24):

- mean A5-ON **6.875**, A5-OFF **6.917**, difference **−0.042**
- bootstrap 95% CI **[-0.208, 0.125]**, seed 7, 10,000 resamples
- exact sign test **p=1.0** (positive 2, negative 3)
- benefit criterion: **false**; no measurable difference: **true**;
  harm: **false**

The preregistered benefit criterion (CI lower bound > 0 and sign p < 0.05) was
not met. No quality claim is made.

## Per-arm rubric means (all = delivered, 8/8)

| arm | rubric score |
|---|---:|
| LEGACY | 6.833 |
| A5-OFF | 6.917 |
| A5-ON | 6.875 |

## Secondary

- A5-ON outline overlap with the delivered outline: **0.219** vs A5-OFF
  **0.049** (difference +0.170, 95% CI [0.069, 0.295], p=0.0004).
- A5-ON ticks **14.625** vs A5-OFF **11.458** (difference +3.167, 95% CI
  [1.875, 4.375], p=0.0169).
- A5-ON chars **8411** vs A5-OFF **10996**; the char difference CI includes 0.
- Keyword coverage is flat (0.838 vs 0.837); repetition is low in both.
- Against LEGACY, neither A5 arm improves the primary rubric score
  (A5-ON − LEGACY +0.042, CI [-0.125, 0.208], p=1.0; A5-OFF − LEGACY +0.083,
  CI [-0.083, 0.250], p=0.625).

## Decision

- Keep `mission.outlineInPrompt` **default false**; do not enable the A5
  profile in production on this evidence.
- The A5 source merge `ad0e805` remains opt-in; no production process was
  restarted and no default/config flip was made by the A/B.
- The measurable effect is increased outline adherence, not improved rubric
  quality; A5-ON also uses more ticks and produces shorter deliverables.

## Evidence

- Analysis: `E:\phx_data\research\side1_ab_20261219\a5_quality_ab_20261220\summary_a5_delivered.json`
- Batch log: `E:\phx_data\research\side1_ab_20261219\a5_quality_ab_20261220\orchestrator_resume_20261220.log`
- Nine valid arm directories; all have `arm_verify.json` with `valid=true`,
  assigned=8/8, delivered_parents=8/8.
- The batch ran concurrently with the supervisor bridge and 3h stability run;
  no 8B server was started.

