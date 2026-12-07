# How much data before the conclusions stabilise? - Round 5B (v10.1)

**Pre-registration** `artifacts/prereg_r5b.md` sha256 `56f0bae0cc215687...`;
**Amendment A1** (>=6,400-pair stratified pool, one order per pair, per-decile strata)
`f99c1b65ab42673a...`; **Amendment A2** (200 rather than 50 Study-2 windows) `826cefedc2e9f991...`;
**Resume note** `artifacts/DECISION_LOG_resume_20261207.md`. All were written before the numbers
they govern were read; the two amendments were hashed on 2026-12-04, before any pool pair was scored.

**Study 1 was interrupted and resumed, and is now complete.** The 2026-12-04 run died at 510 of
6,400 rows; scoring resumed on 2026-12-07 with the identical instrument, a decile-balanced coverage
order and bounded passes, and reached the **full pre-registered N (6,400 / 6,400, exactly 640 in
every rank decile)**. §2.2 records exactly what was done, and §8 records it as a deviation.

---

## 0. The answer

**STUDY 1 - how many judged pairs before the pairwise verdict stops moving?**

**The full pre-registered pool was scored: 6,400 / 6,400 pairs (100 %), 640 in every rank decile.** Overall the 8B judge scores **0.4986** (chance 0.50 by construction), kappa
**-0.0028**, mean margin +0.3942 length-beta.

* **Precision (+/-0.05) is cheap: J = 400 pairs.** At the achieved N = 6,400 the CI half-width is
  0.0117 and the pool is **not distinguishable from chance**: CI
  [0.4869, 0.5104] at the largest J measured. For scale, the
  binomial precision target for p ~ 0.5 is ~385 pairs, so the measure agrees
  with theory.
* **The length prior is almost free.** beta = +0.3942 (the judge leans toward the
  longer topic string) and its sign is stable in 100.0 % of draws at
  the full N; it is already at 99.8 % at J = 50. A large effect needs almost no data.
* **The full "stable" rule is NOT met at the achieved N = 6,400.** Accuracy is 0.4986 +/- 0.0117 (kappa -0.0028); sign-stability 60.2 %, beta-stability 100.0 %. Failing criteria: sign-stability < 0.95. A binomial calculation (`J = 1.645^2 p(1-p)/delta^2`) puts the 95 %-sign requirement at **~342,093 pairs**, roughly 53x the pre-registered 6,400-pair maximum, so the sign is not a measurable quantity in this design - the estimate sits only 0.0014 from chance, so this is marked UNMEASURED for the joint rule rather than claimed.
* **Head, mid and tail converge at different volumes.** The +/-0.05 half-width is first met at
  head J = 400 (n = 1,920), mid J = 800
  (n = 2,560) and tail J = 800 (n = 1,920).
  Joint rule (precision + sign + beta) - head: UNMEASURED; mid: UNMEASURED;
  tail: UNMEASURED. UNMEASURED means that group's achieved N cannot certify the rule.

**STUDY 2 - how many days of minute-level panel before the propagation model stops moving?**
(frozen re-analysis; §3 carries the tables)

| target | all ranks | decile 1 (head) | decile 10 (tail) |
|---|---|---|---|
| r1 (1 h rate) | **D = 120** | D = 480 | D = 480 |
| r6 (6 h rate) | **D = 240** | D = 480 | D = 480 |

Concretely: for the 1-hour rate the P+F half-width is **0.0540 at D = 60** (just misses 0.05)
and **0.0411 at D = 120** (passes), so r1 needs about four months of minute data. For the
6-hour rate it is **0.0732 at D = 120** and **0.0121 at D = 240**, so r6 needs about
eight. The 6-hour rate is the binding target because valid 6 h rows are ~6.5x rarer. Every stratum
does reach +/-0.05 somewhere in the 457-day span (strata that never reach it,
i.e. UNMEASURED: r1 none, r6 none), but 7 of 10 r1 strata
and 2 of 10 r6 strata only pass at the degenerate D = 480 full-window point
(§3.4, limitation 9).

---

## 1. Why ask this at all

Rounds 2-4 produced confident negative conclusions from 100-200 judged pairs and from a 457-day
panel. Round 5B measures the convergence of the estimators themselves: at what N does the number
stop moving, and does that N differ between the head of the board and its long tail?

Two cheap studies: one GPU judge arm (6,400 calls to the **pre-existing** 8B on `:8082`) and one
CPU panel refit. No production restart, no `compile.bat`, no `git commit`, no model started or
stopped.

---

## 2. STUDY 1 - judge accuracy vs number of pairs

### 2.1 Design (frozen in prereg + A1)

**Frame.** `frame_eligible.parquet` (78,509 rows, 641 dates, the real 6-hour `keep6` outcome measured
from the minute-level Weibo panel), sha256 `ee2b8803fda13e22...`. It has
**4,002 survivors and 74,507 non-survivors** - the real board
turnover (5.1 % survival), not a choice-based sample. A1 replaced the round-1 1,000-row frame
because 200 non-survivors cannot supply 6,400 pairs without 32x topic reuse.

**Pool: 6,400 balanced discordant pairs, 640 per rank decile.**

* Every pair = one survivor + one non-survivor, so the pair label is balanced by construction and
  chance accuracy is exactly 0.50.
* **Stratum** = decile 1..10 of the **non-survivor's** board rank. Decile 1 = the doomed topic sat
  at rank 1.0-6.0; decile 10 =
  rank 45-50, the
  deepest observable tail.
* **6,400 distinct non-survivors** (no negative reused), **3,014
  distinct survivors** (mean 2.1, max 16).
* **6,372 / 6,400 pairs share a date (99.6 %)**;
  category round-robin keeps the top-category share at 37-48 % per decile (`pool_spread.json`).
* **Slot balance inside every decile**: 320 survivor-in-A +
  320 survivor-in-B, so a constant slot preference
  cancels within each stratum and overall (3,200 / 3,200).
* Hashed before scoring: `pool_pairs.parquet` `aada3556f9164654...`,
  `pool_plan.parquet` `95be6d7ac31c2044...`.

**Instrument (unchanged from round 2, byte-identical template).** Round-2 pairwise forced choice
(`r2_prompts.py` sha256 `29809da689c62c8a...`), rendered by the model's own chat template via
`/apply-template`, scored by `/completion` with `n_predict=1, temperature=0, top_k=0, top_p=1,
min_p=0, n_probs=200, logprobs=true, cache_prompt=false`. Choice = argmax of the renormalised
`A`/`B`/`T` letter mass; `margin = ln p(A) - ln p(B)`.

**One order per pair** (A1.4): both orders at 6,400 pairs would be 12,800 calls (3.4-4.6 h at the
measured throughput), over the cap. Each pair is scored once with 320/320 slot balance inside every
decile, so accuracy is unbiased under a constant slot preference; a pair-dependent position effect
would still add noise. This study therefore has no within-study position-bias control (rounds 2-4
measured that effect directly).

**Realised quality of the 6,400 rows:** captured letter mass mean 0.997 (5th pct
0.995), **0 unparsed / 0 imputed**, 2
distinct choices, modal share 0.525 (p(choose A) = 0.475, so the
letter preference is nearly neutral), mean latency 11.25 s (p95
29.41 s), 2,910 distinct survivors among the scored rows
(max 20 pairs for one survivor).

### 2.2 Execution: what happened, what was validated, how it resumed

This section exists because the study was interrupted. It is a factual record, not a justification.

1. **2026-12-04, 23:38-23:49.** A scoring run wrote **510 rows** and stopped (the process died). All
   510 were inside **decile 1**, because the plan is decile-blocked by `jid` (jids 0-639 = decile 1,
   640-1279 = decile 2, ...) and the runner consumed `jid` order. Continuing in that order would have
   finished deciles one at a time and left deciles 2-10 at zero - the per-decile table would have
   been empty exactly where the owner asked for it.
2. **2026-12-07, validation before any new call.** The 510 rows were re-checked rather than trusted:
   **510/510 parse**, **510 distinct `jid`**, **510 distinct `pair_id`** (one order per pair holds),
   all jids present in the frozen plan, `cache=0` and `temp=0` on every row, `captured >= 0.987` on
   every row, 246 AB / 264 BA, prompt token counts 99-134 and `n_eval` equal to `prompt_n` on every
   row. **No row was re-scored and no row was discarded.**
3. **Coverage-first resume order.** `scripts/build_order.py` emits
   `artifacts/resume_order.json`, keyed `(rank_within_decile, decile)`: ranks 0-319 are the
   **3,200-pair stratified subset** (320 per decile) and ranks 320-639 extend to the full 6,400. Every
   prefix of that order keeps the ten deciles within one pair of each other, so a hard stop at any
   moment still leaves a **decile-balanced** sample. Order is an execution detail: each row is still
   one independent temperature-0 request and no row's result depends on when it was issued.
4. **Resumed scoring.** `scripts/run_judge_par2.py` - the same instrument code, 8 request workers over
   the server's 3 slots, append-only JSONL, a progress checkpoint every 200 rows and at the end of
   every 240-row batch, resumable by `jid`. `artifacts/progress.json` + `CHECKPOINT.md` carry live state.
5. **Wall-clock cap honoured, then finished in bounded passes.** The first resume pass was bounded by
   `--max-seconds 6600` and stopped at **5,790** rows when the cap expired; two further bounded passes
   (`--max-seconds 1200`, then `600`) scored the remaining 610 rows, so the plan closed at
   **6,400 / 6,400**. Total scoring wall time ≈ 2 h 28 min, inside the 3 h round cap. The pass
   boundaries are execution artefacts only - every row is one independent temperature-0 request and
   the analysis never uses row position.

**Achieved N: 6,400 / 6,400 pairs (100.0 %), per decile
d1=640, d2=640, d3=640, d4=640, d5=640, d6=640, d7=640, d8=640, d9=640, d10=640.** Slot balance within the
scored rows: d1=320/320, d2=320/320, d3=320/320, d4=320/320, d5=320/320, d6=320/320, d7=320/320, d8=320/320, d9=320/320, d10=320/320
(AB/BA).

### 2.3 Overall convergence

500 draws of size J **stratified by survivor-in-slot** (A1.5: J/2 pairs drawn with replacement inside
each of the two slot strata and pooled, so every resample is exactly label-balanced). Full sample:
**accuracy 0.4986**, kappa -0.0028, length-beta +0.3942.

| J | mean accuracy | CI half-width | sign-stability | kappa | kappa-stability | length beta | beta-stability | stable |
|---|---|---|---|---|---|---|---|---|
| 50 | 0.4984 | 0.1400 | 0.456 | -0.0033 | 0.456 | +0.3932 | 0.998 | no |
| 100 | 0.5015 | 0.0900 | 0.446 | +0.0030 | 0.446 | +0.3920 | 1.000 | no |
| 200 | 0.4999 | 0.0650 | 0.484 | -0.0002 | 0.484 | +0.3943 | 1.000 | no |
| 400 | 0.4987 | 0.0482 | 0.504 | -0.0026 | 0.504 | +0.3912 | 1.000 | no |
| 800 | 0.4995 | 0.0341 | 0.476 | -0.0010 | 0.476 | +0.3953 | 1.000 | no |
| 1,600 | 0.4984 | 0.0249 | 0.554 | -0.0033 | 0.554 | +0.3941 | 1.000 | no |
| 3,200 | 0.4996 | 0.0185 | 0.518 | -0.0008 | 0.518 | +0.3939 | 1.000 | no |
| 6,400 | 0.4984 | 0.0117 | 0.602 | -0.0032 | 0.602 | +0.3944 | 1.000 | no |

*Stable* = CI half-width <= 0.05 **and** sign-stability >= 0.95 **and** beta-stability >= 0.95.
Kappa is algebraically `2 x accuracy - 1` here (labels are exactly balanced in every draw), so it
carries no independent information; its stability column is reported because the pre-registration
asked for it.

### 2.4 Head vs mid vs tail (the owner's question)

| group | deciles | achieved N | half-width at N | first J reaching +/-0.05 | smallest J meeting the full stable rule |
|---|---|---|---|---|---|
| head | 1-3 | 1,920 | 0.0221 | 400 | UNMEASURED |
| mid | 4-7 | 2,560 | 0.0208 | 800 | UNMEASURED |
| tail | 8-10 | 1,920 | 0.0219 | 800 | UNMEASURED |

**HEAD (deciles 1-3, n = 1,920)**

| J | mean accuracy | CI half-width | sign-stability | kappa | length beta | beta-stability | stable |
|---|---|---|---|---|---|---|---|
| 50 | 0.5038 | 0.1500 | 0.472 | +0.0077 | +0.4145 | 1.000 | no |
| 100 | 0.5016 | 0.0952 | 0.490 | +0.0031 | +0.4170 | 1.000 | no |
| 200 | 0.5017 | 0.0675 | 0.488 | +0.0034 | +0.4136 | 1.000 | no |
| 400 | 0.5030 | 0.0487 | 0.542 | +0.0060 | +0.4154 | 1.000 | no |
| 800 | 0.5028 | 0.0344 | 0.544 | +0.0055 | +0.4155 | 1.000 | no |
| 1,600 | 0.5014 | 0.0247 | 0.534 | +0.0028 | +0.4159 | 1.000 | no |
| 1,920 *(n)* | 0.5026 | 0.0221 | 0.584 | +0.0053 | +0.4135 | 1.000 | no |

**MID (deciles 4-7, n = 2,560)**

| J | mean accuracy | CI half-width | sign-stability | kappa | length beta | beta-stability | stable |
|---|---|---|---|---|---|---|---|
| 50 | 0.5069 | 0.1352 | 0.484 | +0.0138 | +0.3970 | 0.998 | no |
| 100 | 0.5049 | 0.1000 | 0.496 | +0.0098 | +0.3952 | 1.000 | no |
| 200 | 0.5040 | 0.0613 | 0.526 | +0.0081 | +0.3976 | 1.000 | no |
| 400 | 0.5068 | 0.0532 | 0.582 | +0.0136 | +0.4032 | 1.000 | no |
| 800 | 0.5068 | 0.0372 | 0.610 | +0.0135 | +0.4022 | 1.000 | no |
| 1,600 | 0.5066 | 0.0249 | 0.706 | +0.0132 | +0.3997 | 1.000 | no |
| 2,400 | 0.5061 | 0.0198 | 0.730 | +0.0122 | +0.4005 | 1.000 | no |
| 2,560 *(n)* | 0.5059 | 0.0208 | 0.730 | +0.0118 | +0.4003 | 1.000 | no |

**TAIL (deciles 8-10, n = 1,920)**

| J | mean accuracy | CI half-width | sign-stability | kappa | length beta | beta-stability | stable |
|---|---|---|---|---|---|---|---|
| 50 | 0.4885 | 0.1300 | 0.510 | -0.0230 | +0.3629 | 0.996 | no |
| 100 | 0.4845 | 0.0950 | 0.590 | -0.0311 | +0.3656 | 1.000 | no |
| 200 | 0.4883 | 0.0625 | 0.600 | -0.0234 | +0.3662 | 1.000 | no |
| 400 | 0.4854 | 0.0501 | 0.698 | -0.0291 | +0.3660 | 1.000 | no |
| 800 | 0.4841 | 0.0363 | 0.790 | -0.0319 | +0.3670 | 1.000 | no |
| 1,600 | 0.4856 | 0.0266 | 0.852 | -0.0287 | +0.3656 | 1.000 | no |
| 1,920 *(n)* | 0.4847 | 0.0219 | 0.910 | -0.0306 | +0.3667 | 1.000 | no |

### 2.5 Per-decile achieved N and smallest sufficient J

| decile | achieved N / planned | accuracy | CI half-width at N | +/-0.05 first met at | smallest J meeting the full stable rule | pairs for 95 % sign (extrapolation) |
|---|---|---|---|---|---|---|
| 1 | 640 / 640 | 0.5000 | 0.0418 | J = 400 | UNMEASURED (precision met at J = 400, sign/beta not stable by 640) | undefined |
| 2 | 640 / 640 | 0.4813 | 0.0379 | J = 400 | UNMEASURED (precision met at J = 400, sign/beta not stable by 640) | ~1,922 |
| 3 | 640 / 640 | 0.5250 | 0.0403 | J = 400 | UNMEASURED (precision met at J = 400, sign/beta not stable by 640) | ~1,080 |
| 4 | 640 / 640 | 0.5375 | 0.0410 | J = 400 | **J = 640** | ~479 |
| 5 | 640 / 640 | 0.4875 | 0.0360 | J = 640 | UNMEASURED (precision met at J = 640, sign/beta not stable by 640) | ~4,327 |
| 6 | 640 / 640 | 0.5156 | 0.0367 | J = 640 | UNMEASURED (precision met at J = 640, sign/beta not stable by 640) | ~2,769 |
| 7 | 640 / 640 | 0.4828 | 0.0363 | J = 400 | UNMEASURED (precision met at J = 400, sign/beta not stable by 640) | ~2,288 |
| 8 | 640 / 640 | 0.4672 | 0.0391 | J = 400 | UNMEASURED (precision met at J = 400, sign/beta not stable by 640) | ~626 |
| 9 | 640 / 640 | 0.4922 | 0.0398 | J = 400 | UNMEASURED (precision met at J = 400, sign/beta not stable by 640) | ~11,082 |
| 10 | 640 / 640 | 0.4969 | 0.0371 | J = 640 | UNMEASURED (precision met at J = 640, sign/beta not stable by 640) | ~69,272 |

The last column is a **binomial extrapolation**, not a measurement: `J = 1.645^2 p(1-p)/delta^2` with
p the decile's measured accuracy and delta = |p - 0.5|. It says how many pairs of *this* decile would
be needed for the sign alone to survive resampling, and it is the honest reason most strata are
UNMEASURED for the joint rule: their accuracy is simply too close to 0.50, so the binding cost is the
effect size, not the estimator. Where a decile's delta is ~0 the extrapolation is undefined and the
cell says so.

Decile 10 is the deepest observable tail (rank 45-50). The board has exactly **50 entries**, so
"never entered the top 50" does not exist in this data; A1.7 states that limit.

**Multiplicity caveat on the per-decile column.** 1/10 deciles meet the joint rule inside
their own 640 pairs. Those crossings all occur at the decile's **maximum** J (the rule is monotone in
J only through the half-width, so the last row is the most favourable), and ten strata are tested at
a 95 % criterion, so one or two crossings at the largest J are within what multiplicity alone would
produce. **No decile-level sign claim is made from this table**; the per-decile rows are reported
because the pre-registration asked for them, and the pooled estimates in §2.3-§2.4 are the ones to
quote.

### 2.6 Sensitivities (reported, not gating)

| bootstrap variant | first J with half-width <= 0.05 | half-width at N | sign-stability at N |
|---|---|---|---|
| **frozen: stratified by survivor-in-slot (A1.5)** | J = 400 | 0.0117 | 0.602 |
| unstratified pair bootstrap (A1.5 asks for stratified; this is the sensitivity) | J = 400 | 0.0129 | 0.590 |
| cluster bootstrap by survivor topic (mean 2.1, max 16 pairs per survivor) | J = 800 | 0.0160 | 0.582 |

The frozen estimator and the alternatives agree to well inside the 0.05 gate, and the cluster
bootstrap by survivor is the widest of the three - the honest one to quote when the reader cares
about survivor reuse rather than pair-level i.i.d.

### 2.7 Reading Study 1

* **+/-0.05 is a ~400-pair question, and it was reached.** The half-width tracks
  `1.96 sqrt(p(1-p)/J)` closely, so precision is governed by sampling noise, not by the effect.
  It is a precision criterion, not a discovery criterion.
* **The length prior is a ~50-pair question.** beta = +0.3942 with sign stable from the
  smallest J tested - a large effect converges fast, a null effect never does. That asymmetry is the
  direct answer to "how much data": the amount depends on the effect being certified.
* **The margin is a length signal, not a survival signal.** Two measured facts sit side by side:
  accuracy 0.4986 (chance 0.50, kappa -0.0028) while length-beta is
  +0.3942 and stable in 100.0 % of resamples. The
  judge's letter margin moves reliably with `wlen(slot A) - wlen(slot B)` and not with which topic
  survived. This is the mechanism behind the null: the prompt is answered on surface form, so the
  pairwise verdict cannot be rescued by buying pairs - only by changing the instrument (shorter
  prompts, length-matched slots, or a stronger judge). It also means the round-2/3/4 "content/heat
  does not predict survival" conclusions should be read as "this judge does not read the content",
  not as evidence about the platform.
* **The tail is not harder to estimate, it is harder to certify.** The strata carry comparable N, so
  at a given J the per-decile half-widths are similar; the tail differs in *effect size* (decile-10
  accuracy 0.4969) and in **survivor scarcity** (survival falls from 20.4 %
  in decile 1 to 0.43 % in decile 10 of the frame, per amendment A1.3, so tail pairs rest on fewer
  distinct survivors). The per-decile table is the honest answer:
  10/10 deciles reach +/-0.05 within their achieved N, and 1/10 reach the full joint
  rule - the binding cost is the effect size, not the estimator.

---

## 3. STUDY 2 - propagation model vs days of minute data, per rank decile

Study 2 is a **frozen re-analysis** of the published `hourly_propagation_20261201` estimator: it
measures the stability of already-published numbers, not a new hypothesis. It was **completed on
2026-12-04 and is reproduced here unchanged**; only the window count changed (amendment A2, before
the numbers were read).

### 3.1 Design (frozen)

**Panel.** 641-date, 650,231 event-hour `panel_weibo.parquet` from the minute-level Weibo snapshots in
`E:\phx_data\memetics_20261201`, sha256 `cdd8f7b731e6d99c...`. Targets `r1` (1 h log
rate) and `r6` (6 h log rate).

**Splits.** Train regime A 2024-05-01 -> 2025-07-31 (457 dates); fixed test
2026-05-01 -> 2026-10-31 (184 dates, a different year and schema).

**Blocks** (verbatim): `M` 6, `F` 18, `P`
24, `P+F` 42 (the heat-history rate model), `C`
70. OLS if k <= 30, ridge alpha = 1.0 otherwise.

**Grid.** D in {7, 14, 30, 60, 120, 240, 480} days, **200 random contiguous
windows per D** (A2), D clipped to the 457-day span. Feature standardisation
uses full regime-A moments, so only the fitting sample varies. Fitting is exact from per-date Gram
aggregates.

**CI.** Per window, 200 test-date cluster-bootstrap resamples; the reported
half-width is the 95 % half-width of the pooled (window x bootstrap) draws. **Ranking stability** =
share of windows reproducing the full-train block ordering. **Smallest sufficient D** per the frozen
rule: `P+F` half-width <= 0.05 **and** ranking stability >= 0.95.

### 3.2 Overall curve

**r1** - n_train = 346,650, n_test = 155,680

| D | D_eff | windows | P+F R2 | P+F CI HW | F | P | M | C | rank-stab |
|---|---|---|---|---|---|---|---|---|---|
| 7 | 7 | 200 | +0.1463 | 1.2391 | +0.2848 | +0.2711 | +0.1623 | -0.0343 | 0.41 |
| 14 | 14 | 200 | +0.2715 | 0.2520 | +0.2909 | +0.2758 | +0.1638 | -0.0203 | 0.61 |
| 30 | 30 | 200 | +0.3244 | 0.1417 | +0.2954 | +0.2781 | +0.1650 | -0.0173 | 0.75 |
| 60 | 60 | 200 | +0.3548 | 0.0540 | +0.2999 | +0.2804 | +0.1660 | -0.0022 | 0.95 |
| 120 | 120 | 200 | +0.3740 | 0.0411 | +0.3050 | +0.2832 | +0.1670 | +0.0013 | 1.00 |
| 240 | 240 | 200 | +0.3949 | 0.0376 | +0.3077 | +0.2856 | +0.1677 | +0.0033 | 1.00 |
| 480 | 457 | 1 | +0.4044 | 0.0165 | +0.3032 | +0.2846 | +0.1672 | +0.0035 | 1.00 |

**r6** - n_train = 79,464, n_test = 28,409

| D | D_eff | windows | P+F R2 | P+F CI HW | F | P | M | C | rank-stab |
|---|---|---|---|---|---|---|---|---|---|
| 7 | 7 | 200 | +0.7041 | 0.4529 | +0.7826 | +0.5988 | +0.3220 | -0.2806 | 0.60 |
| 14 | 14 | 200 | +0.7589 | 0.4194 | +0.7893 | +0.6206 | +0.3307 | -0.1545 | 0.69 |
| 30 | 30 | 200 | +0.7922 | 0.1868 | +0.7935 | +0.6282 | +0.3323 | -0.1234 | 0.77 |
| 60 | 60 | 200 | +0.8138 | 0.0958 | +0.8012 | +0.6378 | +0.3338 | -0.0926 | 0.86 |
| 120 | 120 | 200 | +0.8310 | 0.0732 | +0.8076 | +0.6545 | +0.3347 | -0.0374 | 0.91 |
| 240 | 240 | 200 | +0.8502 | 0.0121 | +0.8115 | +0.6642 | +0.3398 | +0.0240 | 1.00 |
| 480 | 457 | 1 | +0.8488 | 0.0061 | +0.8062 | +0.6613 | +0.3407 | +0.0248 | 1.00 |

The two headline crossings: r1 **0.0540 at D = 60 -> 0.0411 at D = 120** (so
D = 120); r6 **0.0732 at D = 120 -> 0.0121 at D = 240**
(so D = 240). Fine grid in
`D=7:1.239 ; D=14:0.252 ; D=30:0.142 ; D=60:0.054 ; D=120:0.041 ; D=240:0.038 ; D=480:0.017` for r1 and
`D=7:0.453 ; D=14:0.419 ; D=30:0.187 ; D=60:0.096 ; D=120:0.073 ; D=240:0.012 ; D=480:0.006` for r6.

### 3.3 Per rank-decile stratum (2026 test window)

**r1 (1 h rate)**

| decile | test rows | test dates | best P+F CI HW | smallest sufficient D | P+F R2 at D=480 |
|---|---|---|---|---|---|
| 1 | 17,516 | 184 | 0.0184 @ D=480 | D = 480 | +0.3501 |
| 2 | 16,607 | 184 | 0.0212 @ D=480 | D = 120 | +0.4269 |
| 3 | 17,229 | 184 | 0.0212 @ D=480 | D = 480 | +0.3484 |
| 4 | 17,827 | 184 | 0.0235 @ D=480 | D = 120 | +0.3869 |
| 5 | 18,424 | 184 | 0.0250 @ D=480 | D = 240 | +0.4150 |
| 6 | 18,978 | 184 | 0.0246 @ D=480 | D = 480 | +0.4219 |
| 7 | 18,318 | 184 | 0.0237 @ D=480 | D = 480 | +0.4548 |
| 8 | 14,412 | 184 | 0.0241 @ D=480 | D = 480 | +0.4612 |
| 9 | 10,346 | 184 | 0.0298 @ D=480 | D = 480 | +0.4118 |
| 10 | 6,023 | 184 | 0.0279 @ D=480 | D = 480 | +0.3816 |

**r6 (6 h rate)**

| decile | test rows | test dates | best P+F CI HW | smallest sufficient D | P+F R2 at D=480 |
|---|---|---|---|---|---|
| 1 | 5,334 | 184 | 0.0074 @ D=480 | D = 480 | +0.8554 |
| 2 | 4,012 | 184 | 0.0087 @ D=480 | D = 240 | +0.8736 |
| 3 | 4,004 | 184 | 0.0145 @ D=480 | D = 240 | +0.8593 |
| 4 | 2,798 | 184 | 0.0156 @ D=480 | D = 240 | +0.8399 |
| 5 | 3,410 | 184 | 0.0120 @ D=480 | D = 240 | +0.8757 |
| 6 | 2,575 | 184 | 0.0151 @ D=480 | D = 240 | +0.8413 |
| 7 | 2,489 | 184 | 0.0129 @ D=480 | D = 240 | +0.8428 |
| 8 | 1,733 | 184 | 0.0275 @ D=480 | D = 240 | +0.7729 |
| 9 | 1,300 | 184 | 0.0258 @ D=480 | D = 240 | +0.7885 |
| 10 | 754 | 176 | 0.0379 @ D=480 | D = 480 | +0.7685 |

### 3.4 Reading Study 2

* **The 1-hour rate converges by ~2-4 months; the 6-hour rate needs ~8.** Overall smallest D:
  r1 = 120, r6 = 240. r6 needs
  more data although its R2 is higher, because valid 6 h rows are ~6.5x rarer (~168/day vs ~788/day).
* **The tail needs more days, not fewer.** Decile 10 needs D =
  480 for r6 versus D =
  480 for decile 1. Deep-rank heat is noisier (small counts,
  faster churn), so the same +/-0.05 costs more days.
* **D = 480 is a degenerate point.** It exceeds the train span, so it is the full-window fit with
  **one** window and zero between-window variance: its half-width is a lower bound. That matters
  because 7/10 r1 strata and 2/10 r6 strata first pass only at D = 480
  (1, 3, 6, 7, 8, 9, 10 for r1; 1, 10 for r6). For those strata the honest statement
  is "needs at least 457 days, magnitude unmeasured", not "needs 480 days".
* **Below 30 days the model can report the wrong sign.** At D = 7 the r1 `P+F` window SD is
  0.73 with a worst window of
  -6.30: a one-week pilot can be qualitatively
  wrong about how predictable the board is.
* **The content block inverts with little data.** `C` is negative out-of-sample at small D (down to
  -0.0343 for r1 and
  -0.2806 for r6 at D = 7) and only approaches
  zero by D >= 240. Any claim that content contributes nothing needs ~8 months of data to be stated
  without overfitting artefacts.
* **Block ranking is stable earlier than the half-width gate.** `P+F > F > P > M > C` is reproduced
  in >= 95 % of windows from D = 60 (r1, 0.95) and
  D = 240 (r6, 1.00); the half-width is always the
  binding criterion.

---

## 4. What "enough data" means

1. **A large effect** (length beta +0.3942; heat-history R2 0.40/0.85): ~50 pairs,
   ~14 days of panel. Sign and ordering are right long before precision is.
2. **A +/-0.05 precision claim**: ~400 judge pairs, or 60-240 days of panel depending on the horizon
   and the rank stratum.
3. **A null effect's sign**: **not attainable by adding pairs** - the binomial requirement is ~342,093 pairs (53x the plan) because the estimate is 0.0014 from chance.
   Buying pairs is the expensive way; the cheap way is to raise the effect size (harder pairs, a
   stronger judge, a feature-informed arm) rather than to grow the pool.
4. **The long tail**: up to 1,920 tail pairs buy a
   +/-0.0219 interval but
   **not** a stable sign. If a decision depends on tail
   *direction*, the design must change (targeted tail pairs with matched survivors), not merely grow.

---

## 5. Exact definitions

| quantity | definition |
|---|---|
| pair correctness | 1 if the row's choice is the survivor, 0 otherwise (one order per pair, A1.4) |
| accuracy | mean correctness over the sampled pairs; chance = 0.50 by construction |
| Cohen's kappa | row-level choice vs order-adjusted label; equals 2*acc-1 under exactly balanced labels |
| margin | `ln p(A) - ln p(B)` after renormalising the `A`/`B`/`T` letter masses |
| length beta | Pearson r of `margin` on `d_wlen = wlen(slot A) - wlen(slot B)` = standardised OLS slope |
| CI half-width | `(q97.5 - q2.5)/2` over the 500 draws |
| sign-stability | share of draws on the same side of 0.50 as the stratum's full-sample accuracy |
| kappa / beta stability | share of draws with the same sign as the stratum's full-sample kappa / beta |
| stable | half-width <= 0.05 AND sign-stability >= 0.95 AND beta-stability >= 0.95 |
| UNMEASURED | the stratum never reaches half-width <= 0.05 (or never meets the full rule) within its achieved N |
| R2 | `1 - SSE_test / SST_test`, SST against the window's train mean |
| rank decile | decile of `rank_mean`; Study 1 cuts on the frame, Study 2 cuts on regime-A train rows |
| smallest sufficient D | first D with `P+F` half-width <= 0.05 and ranking stability >= 0.95 |

---

## 6. Limitations

1. **One model for Study 1.** All 6,400 judgements come from the single pre-existing
   Llama-3.1-8B-Instruct Q4_K_M on `:8082`. A different judge has a different effect size and
   therefore a different sufficient J; every extrapolation here is
   specific to this model and this pool.
2. **Precision is not validity.** Convergence says the estimate stops moving; it does not say the
   judge is right. The reason the sign needs so much data is that the effect is near zero - which is
   itself the round-2/3/4 finding.
3. **Heat != exposure.** No dataset on disk carries impressions, views or reach. `num` is a platform
   heat score, so every Study-2 rate is a rate of the *displayed heat*; "a content effect" and "the
   algorithm showed it to 10x more people" remain the same number. No causal content claim is made.
4. **"Never entered the top 50" is unobservable.** The board has exactly 50 entries, so the deepest
   observable tail is rank 41-50 (deciles 9-10). A never-on-board population needs a different source
   and a different outcome definition.
5. **The pool is choice-based** (discordant pairs only): accuracy is conditional on "one of these two
   survives".
6. **One order per pair** (A1.4) removes the within-study position control; prior rounds measured it,
   and 320/320 balance per decile keeps accuracy unbiased under a constant slot preference.
7. **Tail survivor scarcity.** Survival falls from 20.4 % in decile 1 to 0.43 % in decile 10, so tail
   pairs rest on relatively few distinct survivors; tail CIs may be modestly optimistic.
8. **Study-2 windows overlap** (200 draws from a limited number of start positions), so the
   across-window CI is a lower bound on the variability of genuinely independent D-day samples.
9. **D = 480 exceeds the regime-A span** (457 days): it is the full-window fit
   with one window and zero between-window variance, shown as the curve's asymptote and **not** as a
   480-day sample. Several per-decile r1 verdicts rest on it.
10. **Study 2 is a re-analysis** of a published estimator; it tests the stability of published
    numbers, not a new hypothesis.
11. **Study 1 was interrupted and resumed** (§2.2). The 510 rows written on 2026-12-04 were validated
    and reused, not re-scored; the remaining rows were written on 2026-12-07 by the same instrument.
    Rows from the two sessions are therefore not a single contiguous block of the plan, but the
    analysis never uses position - and the coverage order was chosen to keep strata balanced.


---

## 7. Reproduction

```
python build/tmp/round5b_convergence_20261204/scripts/build_pool2.py       # 6,400 stratified pairs, hashed
python build/tmp/round5b_convergence_20261204/scripts/build_order.py       # decile-balanced resume order
python build/tmp/round5b_convergence_20261204/scripts/run_judge_par2.py --max-seconds 6600   # :8082, resumable
python build/tmp/round5b_convergence_20261204/scripts/analyze_s1b.py       # achieved-N aware; A1.5 stratified bootstrap
python build/tmp/round5b_convergence_20261204/scripts/analyze_s2.py       # Study 2 (already run 2026-12-04)
python build/tmp/round5b_convergence_20261204/scripts/make_doc_v2.py      # this file
```

Hashes: frame `ee2b8803fda13e22...`, `pool_pairs.parquet`
`aada3556f9164654...`, `pool_plan.parquet` `95be6d7ac31c2044...`,
prereg `56f0bae0cc215687...`, A1 `f99c1b65ab42673a...`, A2 `826cefedc2e9f991...`, raw judgements
sha256 `f714347d00f5d71bd5d5b1271453ac9464a4c2148936d3604d06182ebe2e358f`. **No production process was restarted, reconfigured or signalled by this round.**
Gateway pid 42828 stayed alive and serving (`127.0.0.1:5096`), and the UI on `:5081` answered HTTP 200
at the end of the round; the pre-existing 8B (pid 15268) was never restarted, only queried on `:8082`.
One factual caveat, recorded because it was checked rather than assumed: the supervisor recorded as
pid 34904 at the start of the session was alive at 11:34 and by 13:38 had been replaced by supervisor
pid **51100** running the same `build/tmp/supervisor.ps1`; that replacement was **not** performed by
this session (no `Stop-Process`, `taskkill` or signal was issued at any point - the round only wrote
files under `build/tmp/round5b_convergence_20261204/` and `doc/v10.1/`, and sent HTTP to `:8082`), and
the gateway was continuous across it. `compile.bat` was never invoked; no `git commit` was made; no
model was started or stopped.

---

## 8. Deviations

1. **A1** - frame changed to the 78,509-row eligible frame (the 1,000-row frame cannot supply 6,400
   pairs with decile coverage); one order per pair instead of both (12,800 calls would exceed the
   cap); J grid and per-stratum analysis added. Reasons and consequences in `amendment_A1.md`.
2. **A2** - Study-2 windows raised from 50 to 200 after the r1 smallest-D verdict flipped between 60
   and 120 across two 50-window draws. More draws, not a different threshold. The 50-window numbers
   are superseded and are **not** quoted anywhere in this document.
3. **500 rows scored against the superseded 3,200-pair pool** before A1 are discarded, never merged
   (kept under `artifacts/discarded/` for audit).
4. **Resume deviation (2026-12-07).** The 2026-12-04 run died at 510/6,400 rows. Scoring resumed with
   the identical instrument and a **decile-balanced coverage order** instead of `jid` order; the first
   pass stopped at a wall-clock cap (5,790 rows) and two bounded continuation passes closed the plan,
   so the achieved N is **6,400 / 6,400**. Consequences: none for the estimator, the pool, the
   thresholds or the strata - the per-decile curves run to 640 every decile (§2.5). The only recordable
   consequence is that the sample is not a contiguous block of the plan and was written in three
   passes; scoring order and pass boundaries are not analysis variables, because each row is one
   independent temperature-0 request.
5. **Bootstrap stratification.** `analyze_s1.py` (written for the never-finished run) drew the overall
   curve unstratified; A1.5 freezes a **stratified** draw with strata = survivor-in-slot. This
   document reports the A1.5 estimator, and the unstratified draw plus a survivor-cluster bootstrap
   are reported as sensitivities (§2.6) rather than as results.
6. The Study-1 kappa column is reported but is not part of the gate; it is algebraically redundant
   under balanced labels and is shown only because the pre-registration asked for it.
