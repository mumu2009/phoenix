# Formal 3-rep memetic A/B — pre-registration (written before formal data)

Date: 2026-11-21 ~18:05 +08:00. Written after the clean ON/OFF pilot arm design was
fixed but **before** running the formal reps. Binary for all arms: the clean-HEAD
sidecar built from `1646bc2` (sha recorded in the final report). Arms are isolated
on :5101, 16 minutes each, 8 identical missions (`mab-00..07`), same harness
`build/tmp/memetic_ab_run_v2.ps1`; ON = `AI_IO_DECOMP_ENABLED=1 +
AI_IO_MEME_PRODUCER_ENABLED=1` (+debug/artifact dir); OFF = both 0 (zero
`[io-decomp]` lines required).

## Design
- 3 paired repetitions per arm: rep1 = the clean pilot pair (ON-r1 + OFF-r1), then
  rep2 and rep3 run after it, alternating ON/OFF (ON-r2, OFF-r2, ON-r3, OFF-r3).
- Unit of analysis = mission (paired by identical goal within a rep). Primary
  pooled sample = 3 reps × 8 missions = 24 paired differences (ON − OFF) per key.
- No optional stopping on the quality endpoints; the mechanism gate is evaluated
  only on the ON arms (coverage / Σweights / top-share / Jaccard / hits).

## Primary endpoint (decision rule)
- Deterministic rubric score (0–10, `tools/memetic_ab_analyse.py::rubric`).
- Two-sided exact sign test on the 24 paired differences; 95% bootstrap CI
  (10,000 resamples, seed 7). **Claim a benefit only if the rubric CI excludes 0
  AND sign-test p < 0.05.** Otherwise the honest verdict is "no measurable
  quality benefit" (even if secondary metrics move).

## Secondary endpoints (reported, not used for the decision)
`chars`, `chars_per_tick`, `paras`, `headings`, `repetition`, `kw_coverage`,
`outline_items`, `outline_overlap`, `distinct_top`, `top1_jaccard`, `ticks`.
Same paired test/CI; multiplicity acknowledged (no correction for secondary).

## Mechanism gate (must be clean before interpreting quality)
Per ON rep (from `meme_sets/*.jsonl` via `tools/memetic_ab_mechanism.py`):
- coverage: 8/8 missions with sets, >50% of context ticks with a set;
- every artifact line: `abs(sum(weight) - 1.0) <= 1e-6`;
- mean top-1 weight share in [0.20, 0.50];
- cross-mission top-1 Jaccard < 0.5;
- hits distribution non-degenerate (min >= 1, max-min > 2, >1 distinct hit counts);
- resolvable meme ids = 1.0 (from log `top=meme_...`).
OFF reps: `decomp_lines_total == 0`, `[mission-genome]` lines > 0.

## Analysis method
`build/tmp/formal_stats.py` imports the Lead's committed
`tools/memetic_ab_analyse.py` (`parse_arm`, `arm_metrics`, `sign_test`,
`bootstrap_ci`, `GOALS`), pools per-mission diffs across the three rep pairs,
and prints per-rep + pooled tables + the mechanism gate table. Raw arm dirs are
kept under `runtime_store/memetic_eval/<ts>/{ON,OFF}-r{1,2,3}`.
