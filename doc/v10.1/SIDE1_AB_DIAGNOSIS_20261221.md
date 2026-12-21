# Side-1 A/B diagnosis and repair (2026-12-21)

This is a read-only post-mortem of the completed real-data A5/B evidence, plus
the 2026-12-21 repairs. It does not retroactively change an A/B verdict.

## A5: why the delivered-outline A/B was null

Evidence: `E:\phx_data\research\side1_ab_20261219\a5_quality_ab_20261220\`
(9 valid arms, all 8/8 delivered; `summary_a5_delivered.json`).

1. **The primary rubric was saturated and structurally blind.** The A5 profile
   set `mission.plainTextOnly=true`. That removes markdown headings, so all
   three heading components were 0 for all 72/72 deliverables. `chars>=1200`,
   `rep<=0.35`, `cov>=0.4` and `done` were also constant; the only varying
   component was `paras>=5` (2 points) versus 2-4 (1 point). Every score is
   therefore 6 or 7: A5-ON 6.875 (21/24 at 7) vs A5-OFF 6.917 (22/24 at 7).
   The primary −0.042 is exactly one mission crossing the paragraph threshold;
   19/24 pairs are ties, positive 2, negative 3, sign p=1.0. A null on this
   rubric is a **measurement failure**, not evidence that the A5 treatment has
   no effect.
2. **The 0.219 vs 0.049 “outline overlap” is outline-side, not adherence.**
   `tools/memetic_ab_analyse.py` computes it from `outline-*.json` result
   outline lines and goal keywords. It measures the generator/manipulation and
   rises by construction because A5 seeds the outline from goal words. It was
   mislabeled as “outline adherence” in the report. The analyzer now also emits
   `outline_goal_keyword_overlap` (old key retained as alias).
3. **Deliverable-side coverage was never aggregated.** Running the existing
   `a5_deliverable_adherence.py` over the same 72 deliverables now yields:
   LEGACY 0.3906, A5-OFF 0.5293, A5-ON 0.7706 (n=24 each); heading coverage
   0.000 all arms. This is a real deliverable-side signal but is keyword-presence
   coverage, and A5’s outline items are largely goal words; it is not yet a
   causal quality result. Output: `a5_quality_ab_20261220\adherence_summary.json`.
4. **The A5 outline itself was noisy.** 82/288 (28.5%) A5-ON outline items were
   all-stopwords vs 48/288 (16.7%) A5-OFF; 230/288 single-word vs 168/288. The
   reported examples included `from`, `the`, `once`. The product outline renderer
   now filters English function words at rendering time (`116_section_tail.inc`);
   this is an A5 outline-quality repair, independent of retrieval/ranking.
5. **The contrast bundled two factors.** A5-ON used `graphWindow=1, radius=1`;
   A5-OFF used `graphWindow=0, radius=2`. The A5-ON vs A5-OFF contrast is not a
   single-variable graph-window test. The new profile
   `config/research/full_components_a5_v2.json` sets `plainTextOnly=false` and
   `graphRadius=1` for both arms; it is a future-run profile, not a mutation of
   the historical v1 evidence.
6. **Concurrency/noise.** The A/B ran concurrently with the supervisor bridge
   and 3h stability run; A5-ON used +3.167 ticks and ~38% fewer chars/tick with
   no rubric gain. This is consistent with prompt/timing interaction, not enough
   to infer quality. A future run needs a quiet window and the v2 primary.

### B: why the candidate currently has no decision

B evidence is n=4 valid pairs per campaign (B2 clean, B3 reduced, B4 order;
prior B), with paired Δagg SD ≈0.135–0.160 and Δqps SD ≈0.45–0.53. The 95% CIs
for Δagg span roughly ±0.2–0.35; all observed effects are below the measurement
noise. B4’s “order effect” sign-flips versus prior B (C/B +0.2017 vs B/C −0.0098
in B4; prior B C/B −0.0883 vs B/C +0.0814), so it is not a stable order control.
Provider invalid rates were high (B4 5/9 attempts), and the gain is qps-driven
while MMLU −0.0219 and learning −0.0526. Do not treat n=4 as decision-grade.

## Repairs made

- `config/research/full_components_a5_v2.json`: v2 profile removes the
  heading-blind `plainTextOnly=true` and matches `graphRadius=1` across arms.
- `main_hub_parts/116_section_tail.inc`: stopword filter in outline rendering;
  no ranking/retrieval change; legacy and A5 outlines both become cleaner.
- `tools/memetic_ab_analyse.py`: explicit `outline_goal_keyword_overlap` alias
  and correction comment (the historical JSON key remains for old consumers).
- `a5_quality_ab_20261220\adherence_summary.json`: real deliverable-side coverage
  summary produced by the existing adherence analyzer.
- `tools/memetic_ab_analyse.py` / `config` A5 key `mission.outlineInPrompt` is
  now included in the hot-reload validation set; the A5 flag is read live by the
  mission prompt path.
- B protocol (new runs): pre-register n≥20 paired order-stratified blocks for a
  0.10 effect and n≈80 for 0.05 at observed SD; include an A/A calibration in
  the same window, fixed C/B and B/C counts, symmetric invalid handling, and
  require CI lower bound >0 plus order-stratum consistency and no MMLU/learning
  regression. A5 v2 primary must be a blind paired judge (pilot SD first) plus
  deliverable-side control-item coverage, not a saturated 6/7 rubric.

## What is not claimed

- A5 is not enabled. `io.decomp.graphWindow` and `mission.outlineInPrompt` stay
  default off. The v2 profile has not yet been run end-to-end; the old primary
  null remains the last official A5 verdict.
- Deliverable keyword coverage (0.771 vs 0.529) is not proof of causal benefit;
  control items and a blind quality judge are required.
- B remains no-KEEP at n=4; larger order-stratified data are required.
