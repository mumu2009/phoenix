# Peer ideas, re-interpreted for Phoenix — six variants, their measured benefit, and a ranked adoption plan

Date: 2026-12-12 (v10.1 tree). Author: delegated analysis agent.
Status: **re-interpretation + measurement, not an audit.** The audit of the peer proposal is owned by
2a400ffe (see §7). This document takes each of the six contested ideas, states the peer's version,
the concrete flaw, **our** Phoenix-specific variant, and a measured (or explicitly bounded) benefit.
Nothing here was applied to production: no model calls, no service restart, no `compile.bat`,
no `git commit`.

Constraints honoured: CPU only, cached artifacts only, wall clock < 3 h, no writes outside `doc/`
and `build/tmp/`.

---

## 0. TL;DR

| # | idea | our variant in one line | headline measured benefit | adoption |
|---|---|---|---|---|
| 1 | semantic drift monitor | block-permutation-calibrated CUSUM on a residual score + alarm budget | false-alarm rate **62.4 % → 5.3 %** at the same detection job; 2 σ step in **11 wk** (p90 15) | **pilot** |
| 2 | curriculum selection | an *evidence* curriculum over the existing gate ladder, calibrated with a stage survival curve | **37 % of the 8-run compute budget saved** (7.36 h of 19.88 h), time-to-first-decision **3.35 h → 0.33 h** (−90 %) | **adopt now** |
| 3 | carrier entropy | a monotone **risk flag** validated against loss of checkable values, never a bias term | ρ(CE, lost) **+0.708** [0.694, 0.721]; P(lost) by quartile **0.225 → 0.221 → 0.592 → 0.999** | **hold** |
| 4 | long-context bias | **retrieval-level importance bias** (λ=1) instead of attention-level | checkable-value segment recall **0.625 → 0.831** (+0.21 abs, +33–36 %); CE-bias *hurts* (0.564) | **adopt now** |
| 5 | watermark release gate | pin the operation point (d\*, k, TPR floor, α scope) in the release artifact and gate on the **conservative** WSI | exposes a real deficit: p_det(k=2, d=0.25) = **0.615 vs floor 0.75**; n\_needed **21 vs 16**; WSI conservative **5.841 vs 7.235** | **adopt now** |
| 6 | adversarial evaluation independence | a **sealed generator** (never sees the coefficients) + measured coverage accounting | measured coverage **3 achieved cells on 1/3 models = 0.23 %** of the 432-cell design space; the 20-cell sample covers 100 % of main-effect levels; pilot closes it for **~1.4 h / 6.9 k calls** | **pilot** |

**Adopt now (3):** watermark operation point (0.5 h, doc-only) · evidence curriculum (0.5 h, offline
tool) · retrieval-level importance bias (2 h, default-off config).
**Pilot (2):** drift monitor shadow run (2 h + 4 weeks shadow) · sealed adversarial generator
(1.5 h + 6.9 k calls ≈ 1.4 h).
**Hold:** carrier entropy as a risk flag only, until its time-series correlation is measured.

> **Why these six and not the whole peer stack.** The peer's L0–L1 (kernel/sandbox) and
> L3 (distributed executor/human validator) are architecture, not measurable ideas at this
> budget, and the 1+λ elite mutation is already **sealed** in
> `doc/v7.0/archive/uncontrolled_evolution.md`; CAS lineage is a storage detail covered by
> the audit. The six below are the ones where a wrong version would cost real decisions.

---

## 1. Semantic drift monitor

**Peer version.** L2: a monitor that compares current behaviour/representations against a reference
and alarms on divergence, feeding the curriculum switch.

**Flaw.** Three concrete defects, all measurable:
1. **No null distribution.** A threshold chosen by eyeball or "1 % per test" ignores the
   autocorrelation of a weekly score and the multiple-testing over a 2-year horizon.
2. **A point-permutation null is anti-conservative.** Permuting points destroys exactly the
   serial structure that makes a drift monitor fire, so the calibration threshold comes out far
   too low.
3. **No alarm budget.** Ten monitors × a 5 % per-monitor rate over a 2-year horizon is a 40 %
   chance of a spurious alarm; alert fatigue then disables the monitor.

**Our variant (Phoenix-specific).** An **anchored** two-sided CUSUM on the residual of a per-week
score (`w(t) − MA25`, anchored to the frozen reference level = series median), standardised by the
residual σ, with **k = 0.5**, and a threshold taken from a
**stationary block permutation** null (block length L = 8 weeks, 20 000 permutations) — not a
point permutation. An explicit **alarm budget** is part of the monitor: a 1.2 % chance of an alarm
per 2 years per monitor at h₀₁ (one per ~163 years in the stationary null), escalation only on
2 alarms within 8 weeks or on a second, independent view. Monitor a *decision score* (weekly mean log-peak, judge accuracy, checkable-value
retention), never an embedding distance: the decision is about behaviour, not geometry.

**Measured** on `doc/v10.1/memetic_data/lifecycle/features.npz` (n = 106 862 dated events,
159 weeks, 2022-W29 … 2025-W31; σ\_residual = 0.1796 log points):

| null used for the threshold | h at 5 % | empirical 104-week FAR |
|---|---:|---:|
| point sign-flip permutation | 8.16 | **62.4 %** |
| block permutation (L=8) | 15.87 | **5.3 %** |
| block permutation, 1 % point | 21.58 | **1.2 %** |
| naive per-week z-test, strictest cut (|z|>4.5) | — | **41.4 %** |

Detection delay at the calibrated 5 % threshold (1000 in-control block-bootstrap paths, step at
week 26), median / p90 weeks:

| step δ (residual σ) | CUSUM | naive z (its own 41 % FAR) |
|---|---:|---:|
| 0.25 (≈4.5 % level) | not within 78 | not within 78 |
| 0.5 (≈9 %) | not within 78 | not within 78 |
| 1.0 (≈20 %) | **29 / 52** | 54.5 / 78 (at 41 % FAR) |
| 2.0 (≈40 %) | **11 / 15** | 10 / 47 (at 41 % FAR) |

Closed form that matches the measurement: delay ≈ h₀₅/(δ − k) weeks = 15.87/(δ − 0.5).
Family-wise false alarm for **6** monitors at the 1 % point = 1 − (1 − 0.01225)⁶ = **7.1 %**;
at the 5 % point it would be 28 %, which is why the budget pins the 1 % point.

**Benefit.** False alarms cut from 41–62 % to 5.3 % at the same detection task; a 2 σ (≈40 %) step
is caught in ~2.5 months, a 1 σ (≈20 %) step in ~7 months. **Limitation measured, not hidden:**
the observed 2022→2025 calendar drift (−0.285 log points = −1.59 σ, yearly means
13.787 → 13.778 → 13.645 → 13.502) is a *creep*, and the residual CUSUM did **not** alarm
(max CUSUM 11.63 < 15.87). A slow creep needs a companion 52-week slope test; that is
**UNMEASURED** (≈0.5 h on the same cached series).

**Cost.** Prototype exists (`build/tmp/peer_ideas_20261212/drift_monitor.py`, sha256
`C88B19A0…4637C8`, < 2 min CPU); productionise + shadow wiring ≈ 1.5 h; 4-week shadow = 0 compute.

**Evidence.** `results_drift.json`; seed 20261212; reproducible with
`runtime_store\venv_lve_cpu\Scripts\python.exe build\tmp\peer_ideas_20261212\drift_monitor.py`.

---

## 2. Curriculum selection

**Peer version.** Curriculum A/B/C: order training tasks by difficulty or model competence to
accelerate learning, switching curricula on a competence signal.

**Flaw.** Phoenix has no gradient-training loop to put a curriculum into: the served models are a
frozen 8B and a CPU panel, and the agent's "learning" is evidence acquisition, not weights. A
training-data curriculum therefore cannot be measured here; and the peer version has no
switch criterion and no cost model, so it would be unfalsifiable.

**Our variant (Phoenix-specific).** Re-interpret the curriculum as the **evidence curriculum over
the existing gate ladder**: reanalysis/audit (≤0.6 h) → CPU grid (0.6–2.0 h) → LLM panel (>2.0 h)
→ new data. The switch rule is a **stage survival curve** P(decision | class) estimated from the
existing 8-run gate ledger, and the stop rule is the gate's own materiality threshold. This maps
onto the existing staged gates: the RSI `prereg → mechanism → closed-question refusal → soak
survival → decision` chain (`doc/v10.1/rsi_readiness.md`) and the ladder in
`compute_gate_20261211.md` §6.2. **Caveat, stated:** the `phoenix-rsi/build/tmp/rsi/closed_questions.json`
registry is **not present in this workspace** — only its sha256 at
`rental_bundle_manifest.md:646` — so the calibration below uses the local gate ledger
(`tools/compute_gate.py` `RETRO`, 8 scored runs), which is the same decision unit.

**Measured** (`results_curriculum.json`, computed by importing `tools/compute_gate.py`; no edits):

| class | runs | P(decision) | Wilson 95 % | mean allowed h | expected h / decision |
|---|---:|---:|---|---:|---:|
| C1 reanalysis/audit ≤0.6 h | 3 | 1.00 | [0.44, 1.00] | 0.43 | **0.43** |
| C2 CPU grid 0.6–2.0 h | 4 | 0.50 | [0.15, 0.85] | 0.98 | **1.96** |
| C3 LLM panel >2.0 h | 1 | 1.00 | [0.21, 1.00] | 7.30 | **7.30** |

- Gate right-sizing alone: **7.36 h saved of 19.88 h (37 %)**, zero decisions lost (the gate's own
  retrospective, `compute_gate_20261211.md:390-427`).
- Cheapest-class-first ordering: time to first decision **3.35 h → 0.33 h (−90.1 %)** on the same
  ledger.
- For a new-board question that C1 cannot answer: expected **4.63 h** (0.98 + 0.5 × 7.30) versus
  the observed 10.52 h path (data\_volume → expanded → judge) — **−56 %**.

**Benefit.** 37 % measured saving with no lost decision; 90 % faster first decision; the survival
curve makes escalation auditable. The n=8 ledger gives wide CIs (C1 is the only class whose lower
bound is above 0.4), so the numbers are a **bound**, not a precision estimate.

**Cost.** ~40 lines in `tools/compute_gate.py` (a `--curriculum` mode over the existing `RETRO`
list) + one table in the gate doc. 0.5 h, offline, no model calls.

**Evidence.** `results_curriculum.json`; `compute_gate_20261211.md:390-427` and `:438-490`.

---

## 3. Carrier entropy

**Peer version.** L4: a "carrier-entropy estimator" in long-context memory, deciding what to keep
by the entropy of the carrier (tokens/representations), with the entropy feeding the attention
bias.

**Flaw.** (a) Entropy is not a validated risk: high entropy can be noise, and the sign is asserted;
(b) there is no ground truth — nothing ties CE to a *decision* such as losing a checkable value;
(c) it is then used as a **bias**, which is a different claim from being a risk signal; (d) at
attention level it cannot even be run in this tree (see §4).

**Our variant.** CE as a **monotone risk flag at the retrieval/segment level**, validated against
**P(loss of a checkable value)** — numbers, dates, percentages, rare content. It is used to
prioritise *re-checking* (audit the top quartile), never as a positive bias term. The validation is
the peer-audit experiment on our own cached LZY memory (4 964 segments / 483 docs, 3 compressors,
top-k at k = 50 % of segments); **we reuse it and do not re-run it** (see §7).

**Measured** (audit artifact; ρ with 400-draw cluster bootstrap):

| compressor | ρ(CE, lost) | 95 % CI | partial ρ given retrieval score | P(lost) Q1→Q4 |
|---|---|---:|---:|---|
| A centroid | **+0.708** | [0.694, 0.721] | +0.469 | 0.225 / 0.221 / 0.592 / 0.999 |
| B recency | +0.438 | — | +0.296 | 0.343 / 0.344 / 0.518 / 0.831 |
| C title | +0.502 | — | +0.319 | 0.326 / 0.312 / 0.541 / 0.857 |

- Permutation null (lost labels shuffled within document): p = 0.0000, null sd ≈ 0.015.
- ρ(CE, importance) = **−0.046** [−0.073, −0.014]: CE is *not* a proxy for importance — the two
  signals are nearly independent, which is why CE should be a complementary flag, not a weight.
- **Sparsity is the main caveat:** 61.4 % of segments have CE = 0, so quartile boundaries are
  unstable; the monitor needs a tie-break (document position) and a minimum-segment rule.

**Benefit.** A risk score that concentrates loss in the top quartile (0.999 vs 0.225 in Q1) lets a
re-check budget cover a **~4× smaller audit surface** at the same top-quartile threshold (not a 4×
loss reduction), if the quartile is stable. **UNMEASURED:** correlation with
*temporal* semantic drift (only cross-sectional retrieval loss is measured); cost to measure ≈2 h
on the cached propagation panels. Also UNMEASURED: the end-to-end answer-accuracy effect of
auditing Q4 (needs a QA set; ≈3 h).

**Cost.** Productionise the estimator + the flag ≈ 2 h; no model calls.

**Evidence.** `build/tmp/peer_audit_20261212/report.md` (sha256 `052A3A55…6E54C`) and
`results.json` (`7191C8FC…266A69`); `memetic_data/latest/features_*` are the same corpus family.

---

## 4. Long-context bias (attention → retrieval)

**Peer version.** L4: a "pluggable attention bias" — add a bias vector to attention logits so the
model favours important tokens/positions in long context.

**Flaw.** (a) **It cannot run here.** The 8B is served by llama.cpp; the split backend's attention
path is sealed (`enc_dec_separation.patch` leak, `AGENTS.md` v8.3 notes), and there is no attention
hook in this tree. (b) Attention bias is global and unvalidated by any decision. (c) A bias with
the wrong sign is worse than none: boosting carrier entropy *reduces* recall of checkable values in
the measured counterfactual.

**Our variant.** **Retrieval-level bias instead of attention-level:** add λ · importance to the
top-k segment score at retrieval time, where importance = `imp_value` (has a checkable
number/date/percent) + `imp_rare` (mean −log₂ df). Evaluate A/B on **our own memory cache** at
fixed k, λ ∈ {0, 0.25, 0.5, 1, 2, 4}. This is a real, reversible change in the memory path, not a
model change.

**Measured** (audit counterfactual, k = 50 %, recall of checkable-value segments):

| λ | importance bias | CE bias |
|---:|---:|---:|
| 0.00 | 0.625 | 0.625 |
| 0.25 | 0.703 | 0.624 |
| 0.50 | 0.759 | 0.629 |
| **1.00** | **0.831** (report: 0.845) | **0.564** (report: 0.571) |
| 2.00 | 0.858 | 0.535 |
| 4.00 | 0.860 | 0.503 |

So an importance bias at λ=1 is **+0.21 to +0.22 absolute (+33–36 % relative)** recall, saturating
by λ=2; a CE bias at λ=1 is **−0.05 to −0.06 (−8–10 %)**, i.e. it selects segments that are about to be lost,
not segments worth keeping. **Upper bound from the earlier re-entry/content results:** the same-day
re-entry content signal is ΔAUC **+0.0127** [+0.0090, +0.0168] on a date split (0.771 → 0.783), and
**within a topic the content rank is exactly 0** — so a *content-keyed* bias can only reorder
between topics and is bounded by ~+1.3–1.8 pp AUC. This is the argument for the importance prior,
not the content vector.

**Benefit.** +0.21 recall of checkable values at λ=1 (bounded by the audit's counterfactual, not an
end-to-end QA gain); CE-bias rule-out prevents an −8–10 % regression. **UNMEASURED:** answer-level
accuracy gain (needs a QA eval; ≈2–3 h).

**Cost.** Add `importance` to `CcmEntry` at write time, an optional `importanceBias` parameter to
`ccmRecall`, a config key defaulting to 0.0; ~1.5 h code + 0.5 h A/B on the cached segments.

**Evidence.** Audit tables above; `reentry_lean_20261209.md:143-160`;
`dailydev_correction_20261209.md:163`.

---

## 5. Release-gate watermark operation point

**Peer version.** A "semantic watermark" plus a release gate that requires the watermark to be
present/verifiable before release; the watermark is treated as evidence of provenance.

**Flaw.** The operation point (copy depth, detector k, TPR floor, false-attribution scale, which
WSI to quote) is left implicit, so the gate cannot fail. The current release proves the point:
at the natural operating point (d\* = 0.25 copy depth, k = 2 detections) the **achieved detection
power is 0.615 against the stated 0.75 target**, and the registry itself records
`meets_target = false` with `n_needed = 21` against `n_planned = 16`. Quoting WSI = 7.235 instead of
the conservative 5.841 overstates the evidence by 1.39 bits.

**Our variant.** Pin the operation point **in the release artifact** and make the gate read the
conservative numbers:

```
operation_point = {
  copy_depth: 0.25, detector_k: 2, tpr_floor: 0.75,
  alpha_scope: 1000 projects scanned, alpha_eff_max: 0.006,
  wsi_conservative_floor: 5.8 bits,
  meets_floor: (p_detect_ge_k >= 0.75) and (n_placements >= n_needed)
}
```

**Measured** (`watermark_registry.json:1034-1097`, `:1126-1138`):

| copy depth | p\_detect ≥1 | p\_detect ≥2 |
|---:|---:|---:|
| 0.10 | 0.562 | **0.191** |
| 0.25 | 0.883 | **0.615** |
| 0.50 | 0.990 | 0.938 |
| 1.00 | 1.000 | 1.000 |

- Required placements at (d=0.25, k=2, floor 0.75): **21**; embedded: **16** → the release fails
  its own target by **5 placements (31 % short)**.
- α\_eff = 5.996e-06 at 1 project; at 1 000 scanned projects **0.598 %** — the operation point must
  name the scanning scale, because 10 000 projects gives 5.82 %.
- WSI = 7.235 [4.941, 7.896]; conservative = **5.841**; I\_indep 34.69 → I\_eff 17.35.

**Benefit.** Turns a silent 13.5 pp detection deficit into a pass/fail gate. Two honest resolutions:
(i) add 5 placements (doc-only) to meet 0.75, or (ii) publish the achievable floor 0.615 and the
scope "verbatim/near-verbatim at ≥25 % copy depth". Either way the claim stops being false.
**UNMEASURED:** detection at other k values and at depths <0.25 beyond the registry's own curve;
the cost to measure is a re-run of `memetic_watermark.py plan` (~2 min, no model calls).

**Cost.** 0.5 h, doc/registry only, zero runtime risk.

**Evidence.** `memetic_watermark_design.md:435-448`; `memetics_freeze_20261201.md:29-30`;
`watermark_registry.json` (`detection`, `strength`, `false_attribution`).

> **Landing-point caveat.** `verifier_manifest.json` is not in this tree — only its sha256 at
> `rental_bundle_manifest.md:673`. The writable local gate is
> `tools/memetic_watermark.py` (`build_registry()` at :972 and `cmd_check()` at :1312) writing
> `doc/v10.1/memetic_data/latest/watermark_registry.json`. Pinning in the upstream manifest is a
> one-line mirror of the same `operation_point` block; until the manifest is available, the registry
> is the enforceable source.

---

## 6. Adversarial evaluation independence

**Peer version.** L5: an adversarial evaluation set plus a human validator at the end, used to
demonstrate robustness.

**Flaw.** (a) Independence is *asserted*, not measured: if the set is written by the same process
that tuned the bias coefficients, the evaluation is a training-set check. (b) No coverage
accounting — "adversarial" is not a number. (c) The human validator sits at the end, after the
metric has already been chosen. (d) The known failure mode is measurable and would be missed by a
non-randomised set: judge **position bias** has partial R² 0.252 in the 2026-12-12 sweep (median
|bias| 0.44; 2/3 cells above 0.4) while accuracy is 0.506 — a set that does not randomise position
measures the format, not the skill.

**Our variant.** A **sealed generator**: it reads only the frozen pool and a committed seed, is
never shown the bias coefficients, and writes the item file + sha256 *before* the bias fit. Three
independence checks: (i) pool disjointness; (ii) a coefficient-recovery probe (can λ be recovered
from the adversarial items? AUC > 0.6 = leakage); (iii) coverage accounting against a declared
design grid × model panel. The human validator adjudicates the *disagreements* between the sealed
set and the tuning set, not the whole set.

**Measured coverage** (`judge_sweep_20261212`; `judge_factorial_20261209`):

- Judge design grid: 3 languages × 3 rubrics × 2 temperatures × 2 top\_p × 2 penalties × 3 system
  prompts × 2 max-token budgets = **432 cells**. The published sample is **20 cells (4.6 %)**; the
  2026-12-12 run actually achieved **3 cells on 1 of 3 models** (`n_model_cells: 3`, 269 calls) —
  **0.69 % of the cell grid and 0.23 % of the model×cell space**.
- Main-effect level coverage of the 20-cell sample is complete (language 7/6/7, rubric 6/7/7,
  temp 10/10, top\_p 10/10, penalty 10/10, system 7/6/7, max\_tokens 10/10) — the sparse design
  covers every level but few interactions.
- 269 calls, 50 pairs/model, parse rate 1.0, accuracy 0.5056, position partial R² 0.2519; the best
  achieved cell is at chance (0.52, p = 0.69).
- The 23 790-call factorial found **all three CPU judges at chance** (0.498 [0.492, 0.505]) with a
  model×position interaction of 0.247 — the effect a position-blind adversarial set would miss.

**Benefit.** Replaces an independence claim with a number (0.23 % → 100 % of main effects for a
27-cell covering array), and makes leakage a testable failure. Full 432-cell × 3-model coverage
would cost ≈110 k calls ≈ **22 h** (NO-GO per the gate); the 27-cell covering array costs
27 × 3 × 85 ≈ **6 885 calls ≈ 1.4 h**.

**Cost.** Pilot 1.5 h engineering + 1.4 h of CPU calls.

**Evidence.** `build/tmp/judge_sweep_20261212/results/summary.json`, `artifacts/cells20.csv`;
`judge_factorial_20261209.md:618-645`.

---

## 7. Cross-reference: the peer audit (2a400ffe) — and what this doc adds

At write time (2026-12-12 ~15:45) **no peer audit document exists in `doc/v10.1`** (the only other
new doc that day is `decode_mmlu_route_20261212.md`, unrelated). What does exist is 2a400ffe's
experiment directory `build/tmp/peer_audit_20261212/`:

| artifact | sha256 | use here |
|---|---|---|
| `report.md` | `052A3A5593E3EEB138F4EA2FC4C68E1E14162F361756DCE574F15F392DF6E54C` | §3 and §4 numbers (carrier-entropy proxy + bias counterfactual) |
| `results.json` | `7191C8FC213408290FF2D89E5FD388D0F0601FCED32B4E03155585FD8F266A69` | CIs, quartiles, permutation null |

**This document does not re-run that experiment and does not audit the peer.** The division is:
the audit answers "is the peer's proposal sound?"; this document answers "what is the improved
Phoenix variant, what does it buy, and where does it land?". When the audit doc lands, cite it as
`[PEER-AUDIT]` in §3–§4 and keep this file as the variant/benefit layer. One discrepancy to resolve
before quoting precisely: `report.md` and `results.json` differ by 1–2 pp at λ=1 (report recall
0.845, results 0.831); the ranges are quoted here, and the audit should re-emit both from one run.

---

## 8. Ranking by measured benefit / cost

Value **D** is a 0–5 ordinal decision value (5 = prevents a false release claim; 4 = recurring
compute/decision saving; 3 = alert quality; 2 = evidence quality). **C** is hours to land.
D/C is a ranking device, not a utility.

| rank | idea | D | C (h) | D/C | basis |
|---:|---|---:|---:|---:|---|
| 1 | watermark operation point | 5 | 0.5 | **10.0** | prevents a 13.5 pp false "meets target" claim; 5 placements or a published floor |
| 2 | evidence curriculum | 4 | 0.5 | **8.0** | 7.36 h / 19.88 h saved (37 %), first decision 3.35 → 0.33 h |
| 3 | retrieval-level importance bias | 3.5 | 2.0 | **1.75** | +0.21 recall of checkable values at λ=1; default-off; CE-bias ruled out |
| 4 | adversarial independence | 2.5 | 1.5 | **1.67** | coverage 0.23 % → 100 % main effects for 1.4 h |
| 5 | drift monitor | 3.0 | 2.0 | **1.50** | FAR 62 % → 5.3 %; 2 σ step in 11 wk; creep unmeasured |
| 6 | carrier entropy | 2.0 | 2.0 | **1.00** | ρ +0.708, Q4 P(lost) 0.999; but 61 % zeros and cross-sectional only |

**Why the ranking and the adoption class differ.** Drift (rank 5 by ratio) is a *pilot* because a
credible FAR claim needs a 4-week shadow run on real monitors, not a code change; it is not dropped.
Carrier entropy (rank 6) is a *hold* because its only validation is cross-sectional: using it
before the time-series check would repeat the peer's mistake of acting on an unvalidated score.

---

## 9. Adopt now (3) — exact landing points and rollback

### A1. Pin the watermark operation point (0.5 h)

- **Landing:** `tools/memetic_watermark.py` — compute the block in `build_registry()` (:972) from
  `detection_curve()` (:675) and `redundancy_needed()` (:686); write
  `operation_point` into `doc/v10.1/memetic_data/latest/watermark_registry.json`; add a
  `--release-gate` branch to `cmd_check()` (:1312) that exits non-zero when
  `p_detect_ge_k < tpr_floor` or `n_placements < n_needed`; mirror the block into the upstream
  `verifier_manifest.json` when that tree is available.
- **Config:** none (doc/registry artifact).
- **Rollback:** the block is additive and the gate is opt-in; `git checkout --
  doc/v10.1/memetic_data/latest/watermark_registry.json tools/memetic_watermark.py` restores the
  previous state (no commit is made by this work).
- **Verification:** after wiring,
  `runtime_store\venv_lve_cpu\Scripts\python.exe tools\memetic_watermark.py check --release-gate`
  must exit 1 on the current registry (0.615 < 0.75) and exit 0 after either +5 placements or the
  explicitly lowered floor.
- **Acceptance:** the release note quotes WSI\_conservative (5.841) and names d\*, k, floor, α scope.

### A2. Evidence curriculum in the gate (0.5 h)

- **Landing:** `tools/compute_gate.py` — add `curriculum_rows()` after `retro_rows()` (:512) and
  `print_curriculum()` after `print_retro()` (:521), using the existing `RETRO` list (:430-509);
  add the `--curriculum` flag beside `--retro` in `main()` (:691). Mirror the class table in
  `doc/v10.1/compute_gate_20261211.md` as §6.4.
- **Config:** none.
- **Rollback:** a new flag only; removing the flag/function restores byte-identical behaviour of
  `--retro`, `--spec`, `--demo`, `--self-test`.
- **Verification:** `python tools/compute_gate.py --curriculum` prints 3 classes, 7.36 h / 37 %,
  3.35 → 0.33 h; `--retro` output is unchanged.

### A3. Retrieval-level importance bias (1.5 h + 0.5 h A/B)

- **Landing:** `cross_context_memory.hpp` — add `float importance{0.f}` to `CcmEntry` (:33),
  compute `imp_value + imp_rare` in `ccmRememberUnit()` (:143)/`ccmRemember()` (:170), and add a
  trailing `double importanceBias = 0.0` parameter to `ccmRecall()` (:329), scoring
  `ccmOverlap(...) + importanceBias * e.importance` before the sort (:337-339). Call sites compile
  unchanged because the parameter is defaulted.
- **Config:** `crossContextMemory.importanceBias` default **0.0** (exactly current behaviour);
  enable with 1.0 after the A/B.
- **Rollback:** set the key back to 0.0 — no recompile needed if the config is read at call time;
  otherwise revert the two hunks.
- **Verification (cached-segment rig):** re-run the audit's deterministic rig
  (`build/tmp/peer_audit_20261212/carrier_entropy_proxy.py`, seed 20261212) with λ=1 importance
  bias; expect recall 0.83 ± 0.01, and the CE-bias control at 0.56 (the rig must be able to detect a
  bad bias).
- **Acceptance:** no end-to-end claim until the QA eval (UNMEASURED, ≈2–3 h) is run.

---

## 10. Pilots (2) — designs, kill criteria

### P1. Drift-monitor shadow run (2 h + 4 weeks)

- **Question:** does the block-permutation CUSUM hold its 1 % FAR on *live* weekly scores, and what
  is its detection delay on the first real regime change?
- **Design:** 6 monitors (weekly mean log-peak; judge accuracy; checkable-value retention; re-entry
  AUC; transmission half-life; release-gate WSI). Weekly score, MA25 residual, k=0.5, h₀₁ from a
  frozen block-permutation null (L=8, 20 k permutations, seed committed). Alarm log with date,
  monitor, CUSUM value, h. No runtime wiring: the tool writes JSON only.
- **Prereg (before the 4 weeks):** FAR target ≤1.2 % per monitor per 2 years; family-wise ≤7.1 %;
  a detected step must be confirmed by a second, independent monitor or by the 52-week slope test
  before any curriculum switch. Kill criteria: >1 alarm per monitor per 2 years without a confirmed
  change (the 1.2 % budget is exceeded), or a missed change confirmed by the slope test.
- **Cost:** 1.5 h build + 0.5 h setup; ≤2 min CPU/week.
- **Landing:** new `tools/drift_monitor.py` (prototype: `build/tmp/peer_ideas_20261212/drift_monitor.py`,
  sha256 `C88B19A0…4637C8`), output `doc/v10.1/memetic_data/lifecycle/drift_monitor.json`.
- **Rollback:** delete the tool and JSON; nothing calls it at serve time.

### P2. Sealed adversarial generator + coverage accounting (1.5 h + 1.4 h calls)

- **Question:** can we produce an adversarial set that is provably independent of the bias
  coefficients, and what does it cover?
- **Design:** `tools/adversarial_gen.py` (new, stdlib) reads only the frozen pool + a committed
  seed; writes `items.jsonl`, `items.sha256`, and a coverage report *before* any coefficient is fit.
  A 27-cell orthogonal covering array over the seven design factors (language × rubric ×
  temperature × top\_p × penalty × system × max\_tokens), 3 models, 85 calls/cell ≈ 6 885 calls. Independence checks: disjoint pool; recovery probe
  (AUC ≤0.6); blinded human adjudication of disagreements only.
- **Prereg:** parse rate ≥0.95; every main effect covered; a position-randomised arm must show
  |pos bias| within ±0.1 or the set is rejected as position-confounded. Kill: recovery AUC >0.6
  (leakage) or <2/3 models parsed.
- **Cost:** 1.5 h engineering + 1.4 h CPU; the full 432-cell grid is priced at ≈22 h and refused by the
  gate.
- **Landing:** `tools/adversarial_gen.py` + `build/tmp/adversarial_2026xx/`; no production path.
- **Rollback:** delete the generator and its artifacts.

---

## 11. Limitations and UNMEASURED register

| item | status | cost to measure |
|---|---|---|
| drift monitor on live weekly scores (FAR, delay) | **UNMEASURED** (simulated null + cached series) | 2 h + 4 weeks shadow |
| drift monitor detection of slow creep | **UNMEASURED** (not detected on the 2022→2025 creep) | 0.5 h (52-week slope test) |
| curriculum survival curve precision | **bounded** (n=8; Wilson CIs in §2) | 4–6 more ledger runs, or 0 h if the ledger grows |
| carrier entropy vs temporal semantic drift | **UNMEASURED** (cross-sectional only) | ~2 h on cached panels |
| bias end-to-end answer accuracy | **UNMEASURED** (segment recall only) | 2–3 h QA eval |
| watermark detection at other k / depths | **partial** (registry curve only) | ~2 min re-run, no model calls |
| adversarial coverage of interactions | **UNMEASURED** (main effects only) | 1.4 h pilot (27-cell array) |
| human-validator reliability | **UNMEASURED** | not priced (outside budget) |

Method limits: the drift series is a proxy score (weekly mean log-peak), not a semantic embedding
distance; the gate ledger is reconstructed, not instrumented (`compute_gate_20261211.md:493-517`);
the audit's counterfactual is a fixed-k retrieval simulation, so the bias benefit is an upper bound
on end-to-end accuracy.

---

## 12. Reproduction

```powershell
# 1. drift monitor (CPU, no model calls, ~2 min)
runtime_store\venv_lve_cpu\Scripts\python.exe build\tmp\peer_ideas_20261212\drift_monitor.py

# 2. curriculum (stdlib, imports tools/compute_gate.py; writes one JSON under build/tmp)
python build\tmp\peer_ideas_20261212\curriculum_calc.py

# 3. carrier-entropy / bias numbers: reused from the audit artifacts, not re-run
#    build/tmp/peer_audit_20261212/report.md, results.json  (hashes in §7)

# 4. watermark operation point (read-only)
runtime_store\venv_lve_cpu\Scripts\python.exe tools\memetic_watermark.py check
```

Artifacts written by this work (all under `build/tmp/peer_ideas_20261212/`):
`drift_monitor.py`, `results_drift.json` (sha256 `C88B19A0CC558363F708DBC1917FE98B9FA19EAE7D715F3D9826F59A1A4637C8`),
`curriculum_calc.py`, `results_curriculum.json` (sha256 `4920118EB63F21FC31348F9594388DD3F4E9D13927EA5CC67C30F2C63AFE1094`).

---

## 13. What was deliberately not done

- No production code change, no restart, no `compile.bat`, no `git commit`.
- No model call: every number is from cached artifacts or a CPU simulation.
- The audit's carrier-entropy experiment was **not** re-run (avoiding duplicate work and preserving
  its provenance); its numbers are consumed with hashes and a noted 1–2 pp report/results
  discrepancy.
- 1+λ elite mutation, CAS lineage and L0/L1/L3 architecture are out of scope: the first is sealed,
  the rest are not measurable at this budget.
