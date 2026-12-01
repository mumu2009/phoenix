# Memetics research line — FREEZE note

**Status: FROZEN 2026-12-01 (owner decision).** Frozen, not abandoned: instruments and reports stay
citable; no further data is bought. **No production was touched** — gateway/supervisor not restarted,
`compile.bat` not run, no `git commit`; documentation only.

Sources: `doc/v10.1/memetics_final_report.md` (primary) and `doc/v10.1/memetics_report_increment.md`
(§5.8 / N13); numbers transcribed, not recomputed.

## 1. What was established

- **Hub adjacency is a measured null** ("枢纽邻接：实测零"). `max_hub` = −0.040 [−0.297, +0.217]
  log-odds/SD → **OR 0.96 [0.74, 1.24]**; 24 h heat moves only **0.81–1.08×**; E1 minimum detectable
  ΔAUC 0.0035. A precise zero, not a detection failure.
- **Bridging: +0.008 on new topics only.** E1b first-time topics, 7-day re-entry: **+0.0080 AUC
  [+0.0032, +0.0128]** (permutation p = 0.0033). No detectable effect on topics
  already in the corpus (**+0.0008 [−0.0016, +0.0032]**), at 30 days (+0.0013), or on the 2026 panel
  (−0.0004 [−0.0220, +0.0168]). Scope: new topics, 7 days, word graph.
- **Platform + history model R² = 0.409.** R²(P+F) = **+0.4094 [0.2431, 0.6336]**, ρ = +0.588
  [0.315, 0.795]. It predicts the **per-day log growth rate of the platform exposure level**,
  `r = Δln v / Δt` (EP1, 1,222/704, 3 dates). History alone gives +0.4102; the mechanism is
  momentum plus decay (prev_r +0.0195, n_obs −0.0098) — "what happened yesterday", not memetics.
- **Content effect is negative.** CKTG **ΔR² = −0.0581 [−0.1148, +0.0575]**; FULL − PF =
  **−0.0736 [−0.0990, −0.0172]**; `content_share = **−0.219**`; not shrinkage. Text still ranks and
  predicts survival (ρ +0.105; AUC 0.6229).
- **108,809 events in the analysed corpus.** Rows / unique `event_id` = **108,809 / 108,809**,
  2022-07-24 → 2025-07-31; split 66,606 train / 42,203 test
  (`doc/v10.1/memetic_data/lifecycle/verify.json`).
- **WSI = Watermark Strength Index** = `E·(1 − R̂max)`: a safety-discounted **evidence-bit design
  index, not a probability**. Approved footprint (16 placements, 2 markers, 9 files): **WSI = 7.235
  bits [4.941, 7.896]**, conservative 5.841, α_eff 5.996e-06, 15/15 gates pass; status
  `meets_target = false` (21 needed vs 16 placed). The 21.88-bit [14.95, 23.88] value is the unbuilt
  24-placement design; never splice the two.

**The ≈0.95 hub-dominance figure is not a memetics result.** It is a video-representation number that
failed its own paired multi-action test (composites 0.5694 vs own segments 0.8167, Δ −0.2472
[−0.3194, −0.1731]); the hub claim is the OR 0.96 null above.

## 2. What data would be needed to continue

- **Exposure denominator** (topic impressions / rank-slot reach): without it the platform block
  (0.0908) and content block (0.0039) are inseparable — "content effect" and "the algorithm showed it
  to 10× more people" are the same number.
- **Per-event time series** (≥1 h cadence, ≥2 weeks; the 108,809-event table holds one fitted
  lifecycle per event, no series): without it a 6 h/24 h forecast is unidentifiable, not merely
  underpowered — at 5–7 h the level moves 0.2–0.4 %, the counter's own quantisation.
- **Stable ids** (canonical topic keys joining waves): `event_id` = `<date>_<topic>`, so a topic
  returning after a gap cannot be linked to its earlier life — blocking cross-wave "did it spread"
  claims.

## 3. Owner decision: FREEZE (not abandon)

No affordable data source exists at the required cadence, coverage and licences; the remaining claims
cannot be tested at a cost this project will pay.

**Safe to keep citing:** the six findings above with their intervals; hub adjacency as a measured
null; bridging only as "a small third term"; the 13 negative results; corpus counts; watermark numbers
for the actual 16-placement footprint; the boundary "ranking / survival / attribution, not growth
rate".

**Must not be claimed:** causal content effects; hub or bridging as a lever; bridging beyond new
topics, 7 days and the word graph; content → propagation rate; EP1 beyond one platform and regime; the
6.3 % meme share as a selling point (budget 0.0072 R²); WSI as a probability or the spliced "7.2 bits
/ 9.1e-13"; 0.95 dominance as memetics; 108,809 as multi-source.

**Canonical citations:** `doc/v10.1/memetics_final_report.md` (primary),
`doc/v10.1/memetics_report_increment.md` (§5.8 / N13), `doc/v10.1/memetic_propagation_v2.md`,
`doc/v10.1/meme_hub_transmission.md`, `doc/v10.1/memetic_lifecycle.md`,
`doc/v10.1/memetic_watermark_design.md`; evidence under `doc/v10.1/memetic_data/`
(`lifecycle/verify.json`, `hub_transmission/results.json`, `propagation/results.json`,
`latest/watermark_registry.json`).

## 4. Reopen conditions

1. Exposure denominator for the same events → PF vs PF+C content increment CI lower bound > 0.
2. Per-event series at ≤1 h over ≥2 weeks (≥300 snapshots) → R²(6 h) CI lower bound > 0.
3. Stable topic ids → same-topic re-link rate across a gap > 90 %, then retest bridging on joined waves.
4. Pretrained Chinese encoder replacing LSA → E1b bridging increment CI lower bound > 0 and ≥ +0.0073.
5. Second genre/regime temporal replication → word-graph increment CI lower bound > 0.
6. No new data needed: raise the watermark to 21 placements so `meets_target = true`.
