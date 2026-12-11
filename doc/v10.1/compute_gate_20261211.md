# Compute-benefit ledger and pre-flight gate (v10.1, 2026-12-11)

**Round:** v10.1 memetics, 2026-12-11 (Asia/Shanghai).
**Status:** analysis + tool + document only. **No production restart** — gateway PID 44492 and
supervisor PID 73556 were already running at 2026-12-08 22:18 and are still the same processes
(checked, untouched). **No `compile.bat`, no `git commit`, no service started, CPU only.**
Artifacts: `tools/compute_gate.py` (new) and this document. Everything else is read-only
inspection of `doc/v10.1/*` and `build/tmp/*`.
**Owner question:** can we guarantee that each computation has real benefit? Not in general — but
we can refuse the ones that cannot. This round builds the ledger, the gate, and the retrospective
that make the refusal auditable.

---

## 0. Headline

| # | question | answer |
|---|---|---|
| 1 | What did the last 9 research runs cost? | **20.3 wall-hours, 278.9 CPU/GPU core-hours**, 90,000+ LLM calls; only one run used the GPU (6,400 calls) |
| 2 | Did each run buy evidence proportional to its cost? | **No.** Value per 100 core-hours spans **1.0** (transmission) to **783** (leak audit); two runs re-confirmed a null without tightening it |
| 3 | Which runs had low marginal value? | `data_volume` pairs beyond 400 (**2.32 h**), `propagation_expanded` 100-cell re-grid + GBM (**1.13 h**), `judge_factorial` precision beyond ±0.02 (**3.91 h**), `transmission` selection arm (**~0.4 h**) |
| 4 | What does the gate do? | Takes `n`, effect, variance, model, hardware → expected CI half-width, MDE/power, cost, and **GO / GO-AT-SMALLER-N / NO-GO** under "GO only if it can change a decision or halve the CI at ≤ X hours" |
| 5 | Does it work? | `python tools/compute_gate.py --self-test` → **9/9**; `--demo` and `--retro` reproduce every number below |
| 6 | What would it have saved? | **7.36 of 19.88 wall-hours (37%)** on the last 8 runs, or **50.4 of 278.9 core-hours (18%)** — without losing a single decision |
| 7 | What is the default for the memetics line? | Materiality **ΔR² 0.005**, judge **2 pp (rule-out)**, AUC **0.01**, half-life **2 generations**; cap **2.0 h** per confirmatory run, **8 h** only for a line-killing run; **NO-GO on any re-run whose prior CI is already ≤ materiality/2** |

**One-sentence verdict.** The memetics line is not compute-starved; it is *allocation*-starved.
Two runs costing 6.0 h returned a third of the value (the leak audit and the judge line-kill);
7.4 h of the 20.3 bought no decision at all — and a small pre-flight gate would have refused or
right-sized exactly those hours at no cost to any conclusion.

---

## 1. Method and cost model

### 1.1 What is counted

The owner rations **wall-clock hours**, but the machine burns **core-hours**. Both are reported:
`wall_h` is the run's elapsed time, `core_h` is `wall_h × threads_used` (CPU) or `wall_h` (GPU).
The two are **not** interchangeable and no exchange rate is applied; a 28-thread LLM run and a
single-thread ridge sweep are compared on both axes and the ranking is stated per axis.

Evidence is scored on an **ordinal value scale**, because "evidence" is not a cardinal quantity:

| V | meaning | example in the set |
|---|---|---|
| **3** | decision flip or defect found (KEEP→REVERT, line killed, leak) | leak audit; judge factorial |
| **2** | new validated theorem/formula, or a capability that unblocks a decision | Lean theorems; F1 decay law; new board |
| **1** | CI tightened ≥25%, or a design rule adopted | content CI 16.8×; ±0.05-at-400 rule |
| **0** | known null re-confirmed without tightening | see §3 |

`V/100 h = 100 × V / cost_h`. This is deliberately coarse: a 3 is not "three times" a 1, it is a
different kind of event. It is used to rank and to flag zeros, not to sum utilities.

### 1.2 Cost anchors (measured, not assumed)

| anchor | value | source |
|---|---|---|
| Qwen2.5-0.5B, 2-token calls, 12 threads / 4 slots | **81.25 calls/min → 0.205 h / 1,000 calls** | `judge_factorial_20261209.md` §2.4 |
| Qwen2.5-1.5B, 2-token calls, 12 threads / 4 slots | **60.64 calls/min → 0.275 h / 1,000** | same |
| SmolLM2-360M, 2-token calls | **66.04 calls/min → 0.253 h / 1,000** | same |
| Qwen2.5-0.5B / 1.5B, 26-token generations, 28 threads / 16 slots | **0.202 h / 1,000 calls** (36,192 calls in 7.3 h) | `transmission_expanded_20261209.md` §2, checkpoint span |
| Llama-3.1-8B GPU, 2-token calls, 8 workers / 3 slots | **43.2 calls/min → 0.386 h / 1,000** (6,400 calls in 2.47 h) | `data_volume_convergence_20261204.md` §2.2 |
| Llama-3.2-3B / Phi-3.5-mini CPU | 1.03 / 0.46 tok/s measured decode; 2.5 / 16.0 h per 1,000 calls | `model_panel_expanded_20261211.md` §1.3 |
| Ridge cell (fit + 300-draw bootstrap) | **15.66 s/cell** (2,004 s / 128 cells) | `propagation_expanded_20261209.md` §1 |
| GBM cell | **30.88 s/cell** (3,428 s / 111 cells) | same |
| Symbolic-regression slice | **41.84 s/slice** (795 s / 19 slices) | `memetics_formulas_20261211.md` §7 |
| Panel build (641 days, both boards) | **53 s** | `propagation_accelerated_20261209.md` §3 |
| Lean clean build | **6.1 s** (Main 4.3 s, 4 jobs) | `lean_broadened_20261211.md` §8 |

Where a document omits a timing, the ledger says so and uses the nearest measured sibling:

* **Leak audit**: the audit document prints no wall clock. The same `p18_leak_audit.py` stage is
  timed at **1,377 s** in the sibling `propagation_expanded_20261209.md` §1; that number is used
  and flagged.
* **`data_volume` CPU refits**: 1,400 window fits × 200 bootstraps are not timed. They are
  estimated at **0.5 CPU-h** from the "exact from per-date Gram aggregates" note (§3.1). Total is
  therefore **2.47 GPU-h + ~0.5 CPU-h = 2.97 compute-h**; the 0.5 is the only estimated number in
  the ledger and is labelled `est.` in Appendix B.
* **LLM runs**: neither the judge nor the transmission document prints an achieved total span.
  Judge = sum of the three per-model spans (152.42 + 89.93 + 93.25 = **335.6 min = 5.59 h**);
  transmission = first-to-last checkpoint (21:57 → 05:23 = **7.3 h**, inside the 8 h prereg cap).
  Both are wall-clock reconstructions and are labelled as such.

### 1.3 Assumptions (state before the numbers)

1. **Calls dominate LLM cost**; prompt prefill and HTTP overhead are already inside the measured
   calls/min. Long-output runs use the 16-slot anchor, so the model does not double-count
   concurrency.
2. **One thread per CPU fit** unless the run used more; GBM/ridge used single-threaded BLAS by
   design (`propagation_expanded` §header), so core-h = wall-h for those.
3. **GPU-hours and CPU-hours are kept separate.** Only `data_volume` used a GPU (8B on `:8082`);
   the other LLM runs are CPU (`-ngl 0`).
4. **Value is ordinal** (§1.1); no attempt is made to convert a theorem into "R²-equivalent".
5. **No energy or money is counted.** The host is owned and the docs never print $/call. The
   rationed resources are wall time and the owner's attention.
6. **The unit of a run is the run as documented**, including amendments. Amended-away cells are
   counted in what was *spent*, not in what was *achieved*, and the retrospective shows both.

---

## 2. The ledger

### 2.1 Summary table

`wall_h` = elapsed; `core_h` = wall × threads (GPU runs count 1 per GPU-hour). `V` = value tier
from §1.1. `V/100 core-h` is the "evidence per 100 GPU/CPU-hours" figure; `V/100 wall-h` is the
same per rationed hour.

| # | run | date | wall_h | core/GPU_h | units | primary evidence (95 % CI) | hw | decision | V | V/100 core-h | V/100 wall-h |
|---|---|---|---:|---:|---|---|---:|---|---:|---:|---:|
| 1 | `hourly_propagation_20261201` | 12-01 | 0.42 | 0.42 | 650,231 topic-hours | 1 h R² **0.4044** [0.3867, 0.4196]; re-entry AUC **0.773** [0.762, 0.785] | 0.0165 | KEEP content null; new capability | 2 | 476 | 476 |
| 2 | `data_volume_convergence_20261204` | 12-04..07 | 2.97 | 2.97 (2.47 GPU + 0.50 est.) | 6,400 pairs + 1,400 window fits | 8B accuracy **0.4986** [0.4869, 0.5104]; ±0.05 at J=400; r1 D=120 d, r6 D=240 d | 0.0118 | design rule adopted; joint rule **UNMEASURED** | 1 | 34 | 34 |
| 3 | `propagation_leak_audit_20261209` | 12-09 | 0.383 | 0.383 | 6 audit cells | 6 h R² **0.8579 → 0.8098**; Bilibili **0.6991 → 0.4938**; corr(mom,−6·r6)=1.000 | 0.0105 | **REVERT** all 6 h R² | 3 | 783 | 783 |
| 4 | `propagation_expanded_20261209` | 12-09 | 1.96 | 1.96 | 128 cells + 111 GBM + 3,920 fits | content **0/28** raw cells past gate; max idio **+0.0059** [0.0021, 0.0094]; LZY 1 h **0.5897** | 0.0012 | KEEP content null; LZY capability; 24 h closed | 1 | 51 | 51 |
| 5 | `propagation_accelerated_20261209` | 12-09 | 0.767 | 0.767 | 92 cells / 276 fits / 70,200 refits | 1 h **0.3787** [0.3609, 0.3964]; content **±0.0015** vs ±0.0252 prior (16.8×); common-mode bias **1.79×** | 0.0178 | KEEP + new re-entry signal; theorem in computable form | 2 | 261 | 261 |
| 6 | `judge_factorial_20261209` | 12-09..10 | 5.59 | 67.1 | 23,790 calls | accuracy **0.498** [0.492, 0.505]; model×order **0.247** [0.232, 0.264]; position direction flips | 0.0065 | **REVERT** the judge line | 3 | 4.5 | 53.7 |
| 7 | `transmission_expanded_20261209` | 12-09..10 | 7.30 | 204.4 | 36,192 calls / 4,000 chains | half-life **19.51** [18.36, 20.68]; breakpoint **T=0.85** [0.5, 1.1]; 12/15 temperature pairs separate | 1.16 | KEEP new decay law; XF arm re-read | 2 | 1.0 | 27.4 |
| 8 | `lean_broadened_20261211` | 12-11 | 0.58 | 0.58 | 86 new theorems | 142 total, 0 `sorry`/`admit`/project axiom; build 6.1 s | — | 86 machine-checked | 2 | 345 | 345 |
| 9 | `memetics_formulas_20261211` | 12-11 | 0.33 | 0.33 | 511 cells / 904,312 rows | F1 log-R² **0.988**; H∞ **8.761** [7.822, 9.696]; ΔAIC **+1,828** against size law | — | F1/F2 validated; SR-as-law **REVERT** | 2 | 606 | 606 |
| | **total** | | **20.30** | **278.9** | | | | | **18** | **6.5** | **88.7** |

Read the two ratio columns together. Per *core-hour* the cheap analyses dominate (leak audit 783,
formulas 606) and the big LLM runs are at the bottom (transmission 1.0, judge 4.5) — that is the
true resource cost of 16-slot generation. Per *wall-hour* the same runs look respectable (27.4 and
53.7) because they used the whole box. Neither column alone is the answer: the owner should read
core-h for "what did this cost the machine" and wall-h for "what did this cost the day".

### 2.2 Per-run notes

**1. `hourly_propagation_20261201` — 25 min, high return, one defect.**
25 min of compute, 11.4 min of it the main 1,000-draw bootstrap on 12 target×split cells
(§13). Delivered the first hourly R², a genuinely new re-entry AUC 0.773, and a 4× CI tightening on
the 20-minute post test (±0.0079 → ±0.0020, §7.2). Its 6 h headline was later **withdrawn** by the
leak audit; the 1 h numbers survived (and rose). Cost 0.42 h for five publishable quantities is
the best wall-hour return in the set, but it also created the defect that cost 0.38 h to find.

**2. `data_volume_convergence_20261204` — 2.97 h, one decision and one unreachable target.**
6,400 GPU calls at 11.25 s mean latency (p95 29.4 s), 8 workers over 3 slots, 2 h 28 min of
scoring (§2.2). Study 2 is the high-value half: it fixes the design rule **±0.05 needs J=400
pairs, 120 days for r1 and 240 days for r6** — that rule is what makes a pre-flight gate possible
at all. Study 1's own stated goal, the joint "stable" rule (precision + sign + beta), is
**UNMEASURED**: the sign alone needs ~342,093 pairs (53× the pre-registered maximum), and the
estimate sits 0.0014 from chance (§0, §4.3). The first 400 pairs bought the ±0.05 claim; the last
6,000 bought a precision no decision used. That is the ledger's clearest ~0 segment.

**3. `propagation_leak_audit_20261209` — 0.38 h, the best hours spent.**
One script (`p18_leak_audit.py`, 1,377 s) found that `mom_k_rate` was built with
`heat_mean.shift(-6)`, i.e. from six hours in the future; for runs ≥6 h the column is
algebraically −6× the target. It withdrew every 6 h R² (0.8579 → 0.8098 on Weibo B; 0.6991 →
0.4938 on Bilibili) and showed the 1 h numbers were *understated*, not inflated. It found a second
caveat (F-only OLS rank-deficiency instability, −0.4841 vs +0.2710 at α=200). Corrective work is
usually the cheapest high-value work there is, and this is the proof in this set.

**4. `propagation_expanded_20261209` — 1.96 h, value concentrated in 0.83 h.**
Stage costs (§1): LZY+okdata 7 s, content extension 41 s, leak audit 1,377 s, expanded grid
2,004 s, length probe 6 s, transfer 183 s, GBM 3,428 s. The **LZY board, the cross-board transfer
and the leak audit** are the value (0.83 h including the LZY grid); the 100-cell re-grid and the
111-cell GBM (5,432 s = 1.51 h) re-confirmed a content null that `propagation_accelerated` had
already put at ±0.0015, and the content block came back **0/28 raw-rate cells past the +0.005
gate**. The GBM did buy a learner upgrade (+0.10 R² at 1 h) but no memetics decision. A gate would
have funded 0.83 h of this run.

**5. `propagation_accelerated_20261209` — 0.77 h, the efficiency round that paid for itself.**
2,766 s total, 92 cells, 276 point fits, 70,200 bootstrap refits (§0 row 9, §6). It cut seconds
per cell 57.0 → 21.6 (2.6×), lifted cells per compute-hour 63 → 162, and used the savings to widen
the grid 12 → 92 cells *and* tighten the content CI 16.8× (±0.0252 → ±0.0015). It also produced
the board-common-factor result (84–95% of the apparent content coefficient is the omitted common
mode; inflation 1.79×) that the Lean line later formalised. Its 6 h cells were withdrawn with the
rest; its 1 h cells, re-entry signal and bias decomposition stand.

**6. `judge_factorial_20261209` — 5.59 h, a decision that justified the spend but not the size.**
23,790 valid calls (23,996 rows) across three CPU models; 12 threads, 4 slots, one model resident
at a time (§2.4). The scientific return is real and decision-changing: **every measured CPU judge
is at chance** (0.498 [0.492, 0.505]), position is the dominant design term and its direction is
model-specific (model×order partial R² 0.247), so a single pooled "position bias" number is
uninterpretable. That killed the judge line and is the kind of decision that can justify a multi-hour run. But the
*precision* was overshot: ±0.02 (the materiality bar for a 2 pp skill) needs 2,401 calls/model,
i.e. **7,203 calls and 1.68 h**; the run bought ±0.0065 for 3.91 h more. The 8B arm was blocked by
production contention (0 calls, 34 ten-second probes) and remains **UNMEASURED** — a 0.5–1.5 B null
is not an 8B null.

**7. `transmission_expanded_20261209` — 7.30 h, the most expensive run, and the least efficient
per core-hour.**
36,192 calls, 4,000 complete 8-generation chains, 16 slots on 28 threads, checkpoints every 250
calls. It delivered the new decay law (**H(T)=8.76+105.0·e^(−3.375T)**, pooled half-life 19.51
[18.36, 20.68]), the temperature breakpoint at 0.85 [0.5, 1.1], and a refusal-driven re-reading of
the cross-family arm (8.22 vs 43.58 excluding refusals). It also spent on nulls: **45/45 decile
pairs overlap**, S05 vs MX overlap, and the selection arm is a failed manipulation check (judge
answered by position 83% of the time; all Δ CIs span 0). The selection arm is ~0.4 h of the 7.3.
This run is the argument for a *wall-clock* cap rather than a call cap: at 0.202 h/1,000 calls the
only way it gets cheaper is fewer cells or a smaller generation ladder.

**8. `lean_broadened_20261211` — 0.58 h, 86 theorems.**
35 min of authoring, a **6.1 s** clean build, 0 `sorry`/`admit`/project axiom, 62 audited theorems
depending only on `propext`/`Classical.choice`/`Quot.sound` (§0, §8). It adds no new empirical
magnitude, but it machine-checks the direction and cancellation logic the empirical docs rely on
(OVB identity, sequential-R² strictness, geometric half-life uniqueness, sign-test null, selection
null, 2×2 interaction). One statement was deliberately relaxed (union-bound power → exact
counting) and is labelled **not formalized**. Cheapest evidence per unit in the set by two orders
of magnitude.

**9. `memetics_formulas_20261211` — 0.33 h, a reanalysis that produced a law and two reverts.**
No new model calls: 511 cells / 904,312 test rows / 19 slices + 19,469 cached judge choices
(§0, §3.1). F1 was validated (log-R² 0.988, LOO RMSE 0.253, all three parameters' CIs bounded away
from degenerate values); F2 composition multipliers separate S15/S05/MX from XF. It also
**reverted** two claims: "position bias scales with model size" (ΔAIC +1,828 against) and any
quotation of the discovered symbolic expression as "the propagation equation" (SR reaches 0.702 on
random splits but −1.586 on grouped splits, worse than the training mean). Reanalysis of cached
artifacts is the cheapest evidence class in the set and should be the default first move.

### 2.3 Not scored: `model_panel_expanded_20261211` (in flight at cut-off)

At 21:23 on 2026-12-11 the panel run had **6,838 calls** in its ledger after ~69 min, with
`results/summary.json` reporting 4 models but `variance.n = 0`, accuracy pinned at exactly 0.5 and
position bias −0.5 for the 0.5B/TinyLlama cells — i.e. the judge answered one slot and the
analysis produced NaNs. The written doc (`model_panel_expanded_20261211.md`, 21:21) says "0 models"
and "nan" throughout, inconsistent with the summary. **Verdict: UNMEASURED, not scored.** It is
also a live test of the gate: 2,200 pairs × 2 orders = 4,400 calls/model at 0.205 h/1,000 = 0.90 h
per model; a gate would have priced that per model and refused the 7B/3B/Phi arms whose measured
decode (1.4 / 1.03 / 0.46 tok/s) makes a usable N unreachable, funding 2–3 models instead of 7 —
the run itself documents two of them as "instrument-cost exclusions" (§1.3).

---

## 3. Marginal-value audit

### 3.1 Where the value came from

| value class | runs | wall_h | share of wall | V |
|---|---|---:|---:|---:|
| Corrective (leak) | leak audit | 0.38 | 1.9% | 3 |
| Line-killing null | judge factorial | 5.59 | 27.5% | 3 |
| New law/formula | transmission, formulas, Lean | 8.21 | 40.4% | 6 |
| New capability / design rule | hourly, data_volume, prop_expanded, prop_accel | 6.12 | 30.1% | 6 |

The four corrective/decision runs (leak, judge, and the two propagation rounds that produced the
content null and the speedup) account for **9 of 18 value points in 8.7 h**; the three new-law
runs take 8.2 h for 6 points and are dominated by transmission's 7.3 h.

### 3.2 Runs / segments with ~0 or low marginal value

| segment | cost_h | why it is ~0 | what a gate would have done |
|---|---:|---|---|
| `data_volume` pairs 401–6,400 | **2.32** | the sign-stability goal needs 342k pairs (53×); no decision uses precision beyond ±0.05, which J=400 already buys | stop at 400 pairs (+ maybe 800 for the survivor-cluster sensitivity) |
| `prop_expanded` 100-cell re-grid + GBM | **1.51** | content already at ±0.0015 from `prop_accel`; 0/28 raw cells past gate; GBM changes the learner, not the conclusion | fund LZY + transfer + audit (0.83 h), refuse the rest |
| `judge_factorial` precision beyond ±0.02 | **3.91** | 7,203 calls settle a 2 pp rule-out; 23,790 bought ±0.0065, 3.3× tighter than any decision threshold | cap at 7,203 calls |
| `transmission` selection arm | **~0.4** | failed manipulation check (judge by position 83%); all Δ CIs span 0; doc says so | refuse, or run a 54-chain manipulation check first |
| `formulas` SR full search | ~0.2 | SR worse than the training mean on all 3 grouped repeats; already answered by the random/grouped gap | allow the compact arm only |

Total low-marginal spend: **~8.4 wall-hours of 20.3 (41%)**, of which 7.36 h is creditable to the
retrospective (the transmission selection arm is too small to separate cleanly and is not added).

### 3.3 The log-linear rule the ledger makes visible

For a fixed effect and variance, `hw ∝ 1/√n` and `cost ∝ n`, so **halving a CI costs 4× and buys
one bit**. The set shows this three times:

* content ΔR²: ±0.0252 → ±0.0015 = 16.8× tighter, but it needed the whole 92-cell grid plus a
  rewritten bootstrap (0.77 h) — cheap because the estimator got faster, not because n grew;
* judge accuracy: ±0.02 → ±0.0065 = 3.1× tighter for 3.3× the calls (5.59 h vs 1.68 h);
* transmission: ±1.16 at 4,000 chains; halving to ±0.58 needs 16,000 chains (128,000 calls) ≈ 26 h.

The rule for the gate follows: **buy precision only up to the decision threshold, then stop.**

---

## 4. The gate

`tools/compute_gate.py` — Python 3 stdlib only, deterministic, no network, no writes, CPU only.
It is a *pre-flight* tool: it refuses or right-sizes a run **before** the first call.

### 4.1 Interface

```bash
python tools/compute_gate.py --self-test           # 9/9 checks
python tools/compute_gate.py --demo                # 5 worked examples
python tools/compute_gate.py --retro               # the §5 table
python tools/compute_gate.py --spec run.json       # a proposed run
python tools/compute_gate.py --set design=proportion n=2200 p=0.5 \
    materiality=0.02 model=qwen25-0.5b max_hours=2
python tools/compute_gate.py --spec run.json --json
```

A spec is a flat JSON object (all keys optional; Appendix C lists them). The important ones:

| key | meaning | default |
|---|---|---|
| `design` | `proportion`, `r2`, `auc`, `halflife` | `proportion` |
| `n` | primary units (calls / pairs / rows / cells / chains) | 0 |
| `effect` | effect to detect, in outcome units | 0 |
| `se_ref` + `n_ref` | measured SE at a reference n (preferred: honest) | library fallback |
| `variance` | key into the measured variance library | design default |
| `prior_effect`, `prior_hw` | the prior estimate and its CI half-width | none |
| `materiality` | smallest decision-changing effect | 0.005 |
| `goal` | `detect` (power) or `rule_out` (equivalence) | `detect` |
| `clusters`, `cluster_size`, `icc` | cluster-robust inflation | none |
| `model`, `mode`, `calls`, `tokens_out` | LLM cost | 0.5B, `llm`, `n`, 2 |
| `units`, `bootstrap_draws` | CPU job cost | `n`, 300 |
| `max_hours` | the cap | 2.0 |

### 4.2 Sample-size and precision formulas (as implemented)

**Proportion / judge accuracy.** `se = sqrt(p(1-p)/n)`, `hw = z·se`. At `p=0.5`,
`hw = 0.98/√n`, so `n = (0.98/hw)²`:

| target hw | n | check against the runs |
|---:|---:|---|
| 0.05 | **385** | data_volume: J=400 → 0.0482 (theory 385) |
| 0.02 | **2,401** | judge rule-out bar (2 pp) |
| 0.0123 | **6,400** | data_volume achieved 6,400 → 0.0118 |
| 0.0065 | **22,700** | judge achieved 23,790 → 0.0065 |

**Cluster-robust inflation.** `deff = 1 + (m−1)ρ`, `n_eff = n/deff`. For the judge pool
(≈2.1 pairs per survivor, ρ≈0.05) `deff ≈ 1.06`; for transmission (16 chains per seed cell,
ρ≈0.02) `deff = 1.30`. This is the correction that makes the binomial `1/√n` honest when cells
reuse a date, topic, pair or seed — and it is why the transmission CI is ±1.16, not ±0.59.

**Ridge / GBM / MLP variance, from the existing runs.** The library stores the measured SE of the
estimator at a reference n, then projects `se(n) = se_ref·sqrt(n_ref/n)`:

| outcome | measured | n_ref | projection |
|---|---|---|---|
| content ΔR² (paired block contrast) | **±0.00025** | ~100k rows | ±0.0005 at 4× rows; not certified below 10⁴ rows |
| ridge level R² | **±0.0178** at R²=0.392 | 169,294 | halve at 4× rows |
| GBM R², random split | sd **0.014** | 511 cells | ~55× more cells to match grouped-split precision |
| GBM R², grouped split | sd **0.104** | 511 cells | the honest number for a new board |
| transmission half-life | **±1.16** | 4,000 chains | ±0.58 at 16,000 |
| re-entry AUC | **±0.0113** | 60,293 episodes | ±0.01 at ~77k |

The `sqrt` projection is calibrated over ~10⁴–10⁶ rows/cells; the gate prints a **WARNING** below
10,000 because the library has no evidence there.

**Power / MDE.** `power(δ) = Φ(δ/se − 1.96) + Φ(−δ/se − 1.96)`; `MDE(80%) = (1.96+0.84)·se =
2.80·se`. For a **rule-out** claim the criterion is different: the CI must exclude the material
effect, `hw ≤ materiality` — not "we had 80% power to see it". The gate supports both `goal`
values explicitly, because confusing them is how a null gets over-claimed.

### 4.3 Cost model

```
LLM:   wall_h = calls × (3.6 × h_per_1k + max(0, tokens_out − ref_out)/tok_s) / 3600
CPU:   wall_h = units × sec_per_unit × max(1, draws/300) / 3600
core_h = wall_h × threads        (GPU: gpu_h = wall_h)
```

The per-model anchors are §1.2. The model deliberately does **not** try to predict queueing: it
reuses a measured calls/min from the same slots/threads regime and only adds decode time for
longer outputs. For a regime with no anchor (e.g. 7B at 16 slots) it uses the measured decode and
is marked as an estimate.

### 4.4 The GO rule (verbatim)

For a proposed run with cost `C`, cap `X`, expected half-width `h`, prior half-width `h₀`, prior
effect `e₀`, decision threshold `τ`, materiality `M`:

```
resolvable = (e₀ is None ? h ≤ M : h < |e₀ − τ|)       # can the CI cross the decision line
sensitive  = (goal = rule_out ? true : MDE ≤ M)         # detect at 80% power
halves     = (h₀ exists and h ≤ h₀/2)
redundant  = (h₀ exists and h₀ ≤ M/2)

GO                 iff  C ≤ X  and  ((resolvable ∧ sensitive) ∨ halves)  and  not redundant
GO_AT_SMALLER_N    iff  C > X  but the largest n that fits X still satisfies the same test
NO_GO              otherwise, with the reason printed
```

Refusals are explicit: `redundant`, `no n`, `underpowered` (with the n needed printed),
`cannot resolve the decision`, `over budget and the affordable n is underpowered`. A run is never
silently passed over its cap.

Value tier for the ledger is set from the outcome: decision change with CI halving = 3, decision
change = 2, CI halving only = 1, neither = 0. `V/100 h` is printed with every verdict.

### 4.5 Worked examples (`--demo`)

| spec | n | hw | MDE | cost_h | verdict | reason |
|---|---:|---:|---:|---:|---|---|
| repeat the 0.5B judge when prior is ±0.006 | 4,400 | 0.0148 | 0.0211 | 0.90 | **NO_GO** | prior already ≤ M/2; no decision left |
| content ΔR², new claim, M=0.005 | 100,000 | 0.00025 | 0.00036 | 0.56 | **GO** | MDE ≪ M; can decide |
| transmission breakpoint vs floor | 4,000 chains | 1.16 | 1.66 | 7.31 | **GO** | gap 6.2 > hw; 1.66 ≤ 2 |
| judge rule-out 2 pp, 3 models | 7,203 | 0.0115 | 0.0165 | 1.48 | **GO** | equivalence: hw ≤ 0.02 |
| full 120k-call 8B grid | 120,000 | 0.0028 | 0.0040 | 46.3 | **NO_GO** | redundant at 46 h |

The first and last are the same lesson from opposite ends: **a precise null is an asset, not a
reason to run again.**

---

## 5. Retrospective: the last 8 runs scored by the gate

`allowed_h` = what the gate would have spent on the smallest design that still satisfies the
decision rule; `saved_h = cost_h − allowed_h`. The verdicts apply the §4.4 rule to each run's
measured n, effect and cost; the two audit/proof runs are scored on outcome (§1.1), since a CI
rule does not describe them. `--retro` prints this table.

| run | n | cost_h | core_h | gate | V | V/100 h | allowed_h | saved_h | action the gate would take |
|---|---:|---:|---:|---|---:|---:|---:|---:|---|
| `data_volume_convergence_20261204` | 6,400 | 2.97 | 3.0 | **NO_GO** | 1 | 34 | 0.65 | **2.32** | refuse the 6,400-pair arm; 400 pairs already ±0.048, and the sign goal needs 342k |
| `propagation_leak_audit_20261209` | 6 | 0.38 | 0.4 | **GO** | 3 | 783 | 0.38 | 0.00 | run immediately |
| `propagation_expanded_20261209` | 128 | 1.96 | 2.0 | **NO_GO** | 1 | 51 | 0.83 | **1.13** | fund LZY + transfer + audit; refuse the 100-cell re-grid and 111-cell GBM |
| `propagation_accelerated_20261209` | 92 | 0.77 | 0.8 | **GO** | 2 | 261 | 0.77 | 0.00 | run as designed |
| `judge_factorial_20261209` | 23,790 | 5.59 | 67.1 | **GO** | 3 | 54 | 1.68 | **3.91** | GO, but right-size to 7,203 calls (±0.02); the extra 3.3× precision decided nothing |
| `transmission_expanded_20261209` | 36,192 | 7.30 | 204.4 | **GO** | 2 | 27 | 7.30 | 0.00 | run as designed (prereg ladder already capped) |
| `lean_broadened_20261211` | 86 | 0.58 | 0.6 | **GO** | 2 | 345 | 0.58 | 0.00 | run |
| `memetics_formulas_20261211` | 511 | 0.33 | 0.3 | **GO** | 2 | 606 | 0.33 | 0.00 | run (reanalysis) |
| **last 8 total** | | **19.88** | **278.5** | | **16** | **80.5** | **12.52** | **7.36** | |

**Which would have been refused, and why.**

1. **`data_volume` Study 1, the 6,000 pairs after the first 400 (2.32 h).** The run's own
   pre-registered "stable" rule needs ~342,093 pairs, 53× the maximum, and the estimate is 0.0014
   from chance. A null's sign is not attainable by buying pairs (the doc says so itself, §4.3);
   the precision claim is fully bought at J=400. The gate's verdict is NO_GO for the arm, not for
   the study: Study 2's convergence curves are the valuable half and are cheap CPU fits.
2. **`propagation_expanded`, the 100-cell re-grid + GBM (1.13 h).** The content increment was
   already ±0.0015 from `propagation_accelerated`; the re-grid returned 0/28 raw cells past the
   gate. The LZY board, the transfer test and the leak audit are the value and survive the cut
   (0.83 h).
3. **`judge_factorial`, the precision beyond ±0.02 (3.91 h).** GO on the science — the line-kill
   is worth 5.59 h — but a 2 pp rule-out needs 2,401 calls/model, 7,203 total, 1.68 h. The run
   bought ±0.0065. Right-size, do not refuse.

**Total saved: 7.36 wall-hours (37% of 19.88) and ≈50 core-hours (18% of 278.5), with zero
decisions lost.** The three runs above still deliver every conclusion they delivered: the
convergence rule, the content null, and the judge kill.

**What the gate would *not* have caught.** (a) The `mom_k_rate` leak: a pre-flight cost gate
cannot see a feature-engineering defect; that is what the 0.38 h audit was for. (b) The 8B arm's
production contention: a capacity probe, not a statistics problem. (c) The `judge_factorial`
position-interaction finding: it came from the wide factorial the gate would have shrunk, though a
7,203-call design still randomizes both orders and would have shown the sign flip on the three
models. These are the limits of a compute gate; they are why it is a *pre-flight* tool, not a
substitute for audits.

---

## 6. Recommended default gate for the memetics line

### 6.1 Decision classes and materiality

| decision | materiality `M` | default `goal` | n floor | max cost |
|---|---|---:|---|---:|
| Does content add R² to the propagation rate? | **ΔR² 0.005** | detect | ≥10⁵ topic-hours/cell **or** 4× the prior n to halve; refuse if prior hw ≤ 0.0025 | 2.0 h |
| Does a judge beat chance (skill)? | **2 pp** | **rule_out** | 2,401 calls/model (±0.02); 4,900 for detect at 80% | 2.0 h |
| Same-day re-entry content signal | **ΔAUC 0.01** | detect | ≥60k episodes for ±0.011 | 1.0 h |
| Transmission half-life / temperature break | **2 generations** | detect | ≥4,000 chains; halving needs 16,000 (≈26 h) | 8.0 h, only if it can kill a regime claim |
| New formula / theorem | none (cost only) | — | — | 0.5 h (reanalysis) / 35 min (Lean) |
| Pipeline/method reanalysis on cached artifacts | none | — | — | **0.5 h** |

### 6.2 Default rule

> **GO only if the run can change a KEEP/REVERT/UNMEASURED decision, or halve the relevant CI, at
> ≤2.0 h (≤8 h only for a run that can kill a line). Otherwise NO-GO, and print the n that would
> be needed.**

Operational defaults:

* **Pre-register the decision threshold and `M`** (hash the spec) before the first call; the gate
  reads them from the spec, so the threshold cannot move after seeing the effect.
* **Start with the cheapest evidence class**: cached-artifact reanalysis (≤0.5 h) → CPU grid →
  LLM panel → new data. The ledger shows reanalysis produced F1 at 0.33 h and 86 theorems at
  0.58 h; a new LLM run is 10–20× that.
* **Cap by wall-clock, not calls.** `0.202 h/1,000` long-output calls and `0.205 h/1,000`
  2-token calls mean a call cap is not a cost cap; the gate converts calls to hours.
* **Stop at the threshold**: once the interim CI half-width is ≤ `M`, stop — do not buy more
  precision. Checkpoint every 250 calls and re-run the gate on the partial ledger.
* **Refuse-list (default NO_GO without a new decision):** re-running a precise null; another
  decile sweep whose CIs already overlap; a full symbolic-regression search on grouped splits; a
  bigger model when the claim is about the *instrument* and the prior model panel is not a proxy
  (the 8B must be measured on the 8B, but only to the precision the decision needs).
* **Escalation:** if the gate says NO_GO but the owner believes the decision is real, the
  escalation is to lower the variance (paired design, better estimator, more clusters, faster
  pipeline — as `propagation_accelerated` did at 0.77 h), not to raise the cap.

### 6.3 What to do next round, in gate order

1. **Reanalysis first (≤0.5 h):** the panel run's 6,838-call partial ledger already exists; score
   it before spending another call, and fix the `variance.n = 0` / degenerate-slot defect that
   made the write-up NaN.
2. **One decision per run:** the next memetics decision is content ΔR² at the 0.005 bar. The
   gate says: if the prior is ±0.0015, **NO-GO** — the question is already answered; if the claim
   is about a *new* board or horizon, price it at 4× the cells and cap at 2 h.
3. **Repair before replication:** the leak audit is the model. Budget 0.3–0.5 h of audit per
   round on any feature change; it is the cheapest corrective run in the ledger and the only one
   that turned a 3 with under half an hour.
4. **Do not fund another transmission-scale run** without a decision that needs 8 h: the current
   half-life CI is ±1.16 generations, and the remaining questions (selection, deciles) have
   already returned nulls on a broken instrument.

---

## 7. Limitations

1. **The ledger is reconstructed, not instrumented.** Only three documents print stage timings
   (hourly, accelerated, expanded); the two LLM docs print no total span, and the leak audit
   prints none. Judge and transmission wall-hours are reconstructed from per-model spans and
   checkpoints; the `data_volume` CPU refit is estimated at 0.5 h. The cost ranking is robust to
   ±30%, the exact saved_h is not.
2. **Value is ordinal.** V=3 is not "three times" V=1. The scale is designed to flag zeros, not to
   compute a utility. A run that produces a theorem and a run that produces a null are not
   commensurable; the ledger keeps them in separate rows and the prose explains the difference.
3. **Core-hours are not comparable across hardware.** A 28-thread Xeon hour and a GPU hour are
   different resources; the ledger reports both and applies no exchange rate. If the line moves to
   the RTX 5070 box, the anchors must be re-measured (the gate's `THROUGHPUT` table is the only
   place to change them).
4. **The variance library is empirical and narrow.** The sqrt projection is calibrated over
   ~10⁴–10⁶ rows/cells; below 10,000 rows the gate warns. The content ΔR² SE (±0.00025 at ~10⁵)
   is the most fragile entry: it comes from one 92-cell grid and should be re-estimated before it
   is used to refuse a run at a different horizon.
5. **The gate cannot see defects.** A leak, a contaminated pool, a degenerate parser or a blocked
   server all pass a cost gate. The retrospective's three "would not have caught" items (§5) are
   the boundary: the gate rations compute, audits find defects, and the prereg keeps the decision
   threshold honest.
6. **The in-flight panel run is excluded**, and its partial results are degenerate (NaN variance,
   accuracy pinned at 0.5). It is evidence for the gate's value, not evidence about memetics.

---

## Appendix A — Reproduction

```bash
cd E:\079\v6.0Alixander\phoenix
E:\Anaconda\python.exe tools\compute_gate.py --self-test   # 9/9
E:\Anaconda\python.exe tools\compute_gate.py --demo        # 5 worked examples
E:\Anaconda\python.exe tools\compute_gate.py --retro       # §5 table
```

Self-test checks (all exact): binomial hw at n=6,400 (0.01225); n for ±0.05 (385) and ±0.10 (97);
cluster deff 1.45 at m=10, ρ=0.05; MDE 0.070 at n=400; power monotonicity; 8B cost 2.47 h;
over-budget never returns GO; a redundant prior returns NO_GO.

## Appendix B — Full cost table and assumptions

| run | wall source | wall_h | threads | core/GPU_h | calls | estimated? |
|---|---|---:|---:|---:|---:|---|
| hourly_propagation | §13 "about 25 min, 11.4 min model" | 0.42 | 1 | 0.42 | 0 | no |
| data_volume | §2.2 "2 h 28 min"; 1,400 fits | 2.97 | 1 (+GPU) | 2.47 GPU + 0.50 | 6,400 | **CPU 0.5 est.** |
| leak_audit | sibling p18 1,377 s | 0.383 | 1 | 0.383 | 0 | **inherited timing** |
| propagation_expanded | §1 stage table, sum 7,046 s | 1.96 | 1 | 1.96 | 0 | no |
| propagation_accelerated | §0 row 9 "≈46 min" (2,766 s) | 0.767 | 1 | 0.767 | 0 | no |
| judge_factorial | §2.4 per-model spans, sum 335.6 min | 5.59 | 12 | 67.1 | 23,790 | **reconstructed** |
| transmission_expanded | checkpoint span 21:57→05:23 | 7.30 | 28 | 204.4 | 36,192 | **reconstructed** |
| lean_broadened | §0 "≈35 min" | 0.58 | 1 | 0.58 | 0 | no |
| memetics_formulas | §7 "≈20 min" | 0.33 | 1 | 0.33 | 0 | no |

Energy, $, RAM (where unstated) and human time are **not** counted. Peak RAM is printed only by
`propagation_accelerated` (2.96 GB) and `propagation_expanded` (not printed); it does not enter the
gate because no run was RAM-bound.

## Appendix C — Spec schema (all keys optional)

```json
{
  "run_id": "memetics/content/delta-r2",
  "question": "Does content add a decision-sized 0.005 R2?",
  "design": "r2",
  "n": 100000,
  "variance": "content_delta_r2",
  "se_ref": null,
  "n_ref": 0,
  "p": 0.5,
  "effect": 0.005,
  "prior_effect": 0.0005,
  "prior_hw": 0.012,
  "materiality": 0.005,
  "goal": "detect",
  "decision_threshold": 0.005,
  "clusters": 0,
  "cluster_size": 0.0,
  "icc": 0.0,
  "model": "ridge_cell",
  "mode": "cpu_job",
  "hardware": "cpu28",
  "calls": 0,
  "tokens_out": 2,
  "tokens_in": 120,
  "units": 128,
  "max_hours": 2.0,
  "bootstrap_draws": 300,
  "value_points": null,
  "notes": ""
}
```

`python tools/compute_gate.py --spec this.json` validates unknown keys and prints the verdict with
the variance provenance, cluster deff, cost anchor and all z/power assumptions. A runnable copy of
the spec above is `tools/compute_gate.example.json` (new-board prior ±0.012 → **GO**, 0.56 h).

---

*End of document. The only files written this round are `tools/compute_gate.py`,
`tools/compute_gate.example.json` and this document. Production PIDs 44492/73556 were verified
alive and untouched; no `compile.bat`, no `git commit`, no service started.*
