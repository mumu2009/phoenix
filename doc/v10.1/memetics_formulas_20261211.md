# Memetics formulas: what can be written in closed form (v10.1)

**Run id:** `memetics_formulas_20261211`.  **Report date:** 2026-12-11.  **Artifact dir:** `build/tmp/memetics_formulas_20261211/`.
**Owner directive:** use deep learning / symbolic regression to *discover formulas* for the memetics results.  CPU only, no production restart, no `compile.bat`, no git commit, wall clock ≤ 4 h, partial results written early.

> **NOTE (2026-12-12) — the pooled constants are composition-pooled and not transportable.**
> `H(T) = 8.76 + 105·e^(−3.375·T)` (F1) is a **composition-pooled** fit over the 0.5B/1.5B same-model and mixed chains of one 250-seed design; it is not a model-specific law and must not be quoted as one. The family/size refit over both ledgers ([`decay_family_refit_20261211.md`](decay_family_refit_20261211.md)) supersedes it for any model-specific claim:
> `H(T, family, params) = exp(m_f + 2.636·log10(params/0.36)) · (1.91 + 84.1·e^(−6.153·T))`,
> with family multipliers at 0.36 B relative to Llama-3.2: **Qwen2.5 3.75, SmolLM2 0.27, TinyLlama 0.38**, and pooled breakpoint **T\* = 0.50 [0.30, 0.70]**. The refit keeps the functional family (floor + exponential) but not the constants; quote the refit for any model-specific claim.

**Nothing was re-run.**  Every number below is a *refit* or a *derived fit* over data that already exists on disk:

| input | what it is | used for |
|---|---|---|
| `build/tmp/prop_accel_20261209/panel/panel_{weibo,bili,lzy}_ext.parquet` | hourly propagation panels (the `ext` convention: row = topic at hour *t*, target = rate over *t…t+h*) | §3 propagation law |
| `build/tmp/prop_accel_20261209/results/leak_audit_*.json`, `tables_leak.md` | the 2026-12-09 momentum-shift leak audit: which column is leaky and which is the repair | §2 leak-free definition |
| `build/tmp/ai_memetics_expanded_20261209/row_metrics_expanded.jsonl` | 36,192 scored transmission calls, 250 seeds × 8 generations × 4 compositions × 6 temperatures | §4 decay law |
| `build/tmp/judge_fact_20261209/raw/ledger_*.jsonl` | 23,996 judge panel calls, 713 pairs, 3 CPU models × 5 temperatures × 4 prompts × 2 formats × 2 orders | §5 judge bias |
| `build/tmp/prop_accel_20261209/panel/topic_content_expanded.parquet` | the 70 topic-static content columns | feature block `C` |

## 1. Headline — what is validated and what is only descriptive

| # | formula | status |
|---|---|---|
| **F1** | `H(T) = 8.76 + 105.0 · exp(−3.375 · T)` — retention half-life vs temperature (generations) | **validated** (log-space R² = 0.988, leave-one-temperature-out RMSE 0.253; all three parameters' 95 % CIs are bounded away from the degenerate values). **Composition-pooled only — not transportable to a specific model**; see the NOTE above and `decay_family_refit_20261211.md`. See §4.3. |
| **F2** | `H(T, C) = m_C · (8.76 + 105.0 · exp(−3.375 · T))`, `m_S15 = 1.34`, `m_S05 = 1.71`, `m_MX = 0.70`, `m_XF = 0.57` | **validated as a first-order composition factor** on S15, S05 and MX (all three CIs exclude 1); `XF` has only 2 temperatures, so its multiplier is **descriptive only**. See §4.4. |
| **F3** | position bias: `logit P(first_slot) = 1.689 − 3.181·[Qwen2.5-0.5B] − 3.731·[Qwen2.5-1.5B] + prompt terms` (SmolLM2-360M and `strict` as reference, letter format) | **validated** as a *model-level fixed effect* (§5.2): implied `P(first_slot)` 0.844 / 0.184 / 0.115, observed marginals 0.877 / 0.267 / 0.184. A single monotone size law is **rejected** (ΔAIC = +1,828 against the model fixed effects). |
| **F4** | `accuracy = 0.4974` (constant); `accuracy = 0.4938 − 0.0147 · log₁₀(params)` | **validated as a null result**: accuracy has **no size slope** (95 % CI [−0.037, +0.009] per decade, which excludes any change larger than 2.3 points across 0.36B → 1.54B), and no temperature or prompt effect at the 0.05 level.  `format` is not identified (the numeric arm returns a score, not a choice). §5.3–5.4. |
| **F5** | `R²(cell) = 0.252 + 0.571·hist + 0.207·hist²`, `hist` = the cell's history-block R² | **validated for held-out cells** (0.602 ± 0.021 over 3 random cell splits) but **fails for held-out slices** (0.171 ± 0.455): the law interpolates within a slice, it does not extrapolate to a new board/horizon. §3.7. |
| **F6** | full-feature propagation law `R²(board, h, n, regime, decile, hour, hist)` | **descriptive only.** Symbolic regression reaches held-out R² 0.702 ± 0.020 on random cell splits (65-node unreadable expression) but −1.586 ± 1.885 on grouped-slice splits; a GBM reaches 0.888 / 0.674 on the same splits. §3.5–3.9. |

The single most important negative result: **there is no compact, transportable closed-form
propagation law in this feature set.**  A GBM gets 0.888 held-out R² on randomly split cells and
still 0.674 on a grouped-slice split, while a 12-term linear model gets 0.554 / −0.435 and the
best symbolic expression 0.702 / −1.586.  The signal that *is* transportable is a one-dimensional
function of history-block strength, and symbolic regression rediscovered exactly that (§3.6).

## 2. The leak-free column convention (used everywhere below)

The 2026-12-09 leak audit established that the published propagation design contained one
forward-looking column:

| convention | momentum column | construction |
|---|---|---|
| leaky (published) | `mom_k_rate` | built from `heat(t+6)`, i.e. from the target |
| **leak-free (used here)** | **`mom6_bwd`** | the same construction pointed backwards, `heat(t−6)` |

All fits below use `mom6_bwd` and never touch `mom_k_rate`.  Feature blocks:

* `F` = `F_common` (16 columns: `ln_heat`, `rank_mean`, `ln_rank`, `rank_min_so_far`, `rank_delta`, `j`, `ln_age`, `has_age`, `ln_heat_rel`, `prev_r1`, `prev_r1_missing`, `mean_r1_so_far`, `frac_pos_so_far`, `vol_r1`, `n_min`, `is_first`) + `mom6_bwd` + `mom6_missing`.
* `F+P` = `F` + `P_cat` (topic-category one-hot) + `P_lab` (5 label flags) + `P_hour` (hour harmonics sin/cos at 24 h and 12 h) + `P_dow` (day-of-week harmonics).
* `F+P+C` = `F+P` + the six content groups (`C_len`, `C_digpunct`, `C_cjk`, `C_textlab`, `C_cue`, `C_ft`).

**Pipeline validation.**  Re-running the leak-free `F+P` ridge (α = 200, train-standardised,
R² against the train mean) reproduces the published leak-free headline cells *exactly*:

| board | split | h | this run | leak audit (`leak-free F+P`) | diff |
|---|---|---:|---:|---:|---:|
| weibo | W | 1 | 0.5703 | 0.5703 | +0.0000 |
| weibo | W | 6 | 0.8679 | 0.8679 | +0.0000 |
| weibo | B | 1 | 0.3916 | 0.3916 | +0.0000 |
| weibo | B | 6 | 0.8098 | 0.8098 | −0.0000 |
| bili | W | 1 | 0.2152 | 0.2152 | +0.0000 |
| bili | W | 6 | 0.4909 | 0.4909 | +0.0000 |
| bili | B | 1 | 0.2029 | 0.2029 | +0.0000 |
| bili | B | 6 | 0.4938 | 0.4938 | −0.0000 |

## 3. Task 1 + 4 — symbolic regression, GBM and MLP for the propagation law

### 3.1 The cell table (`f1_cells.py` → `results/cells.csv`)

The grid results are too coarse for symbolic regression (≈ 300 rows, and they carry no decile or
hour information).  Instead the panels were re-scored at cell level.  A **cell** is
`(board, split, horizon, rank-decile, hour-bin)`; inside a cell the target is the *same*
leak-free estimator, restricted to that cell's test rows:

```
y(cell) = 1 − SSE_cell / SST_cell        (SST around the TRAIN mean of the target)
```

Because the ridge is fitted once per `(board, split, horizon)` slice, one solve serves all 40
cells of that slice, and the slice-level mean of the cell targets reproduces the published
number to 4 decimals (§2).  Rank deciles are quantiles of `rank_mean` on the training window;
hour bins are four 6-hour blocks.

| board | split | horizons | cells | test rows |
|---|---|---|---:|---:|
| weibo | W | 1, 3, 6, 12 | 122 | 358,022 |
| weibo | B | 1, 3, 6, 12 | 121 | 321,768 |
| bili | W | 1, 3, 6, 12 | 141 | 179,651 |
| bili | B | 1, 3, 6, 12 | 106 | 39,720 |
| lzy | W | 1 | 3 | 634 |
| lzy | B | 1, 3 | 18 | 4,517 |
| **total** | | | **511** | **904,312** |

19 distinct `(board, split, horizon)` slices.  Target: mean 0.430, sd 0.313, range
[−0.590, +0.936].  `h = 24` and the `okdata` board were dropped before fitting: `h = 24` fails the
minimum-support gate on every board (≤ 818 training pairs) and `okdata` has 375 usable pairs in
total, so neither can populate decile × hour cells.  Those are *sample limitations*, not
modelling choices.

### 3.2 Features (all leak-free)

| name | definition | note |
|---|---|---|
| `b_weibo`, `b_bili`, `b_lzy` | board indicators | |
| `h_s` | `horizon/12` | normalised horizon |
| `lgn` | `(log n − 8)/2` | normalised log test-cell size |
| `regime` | 1 if split B (train 2024-05…2025-07 → test 2026-05…2026-10) | the 2024-vs-2026 contrast |
| `dec` | `(decile − 5.5)/4.5` | normalised rank decile |
| `hs1`, `hc1`, `hs2`, `hc2` | `sin/cos(2π·h̄/24)`, `sin/cos(4π·h̄/24)`, `h̄` = the cell's mean hour | hour harmonics |
| `hist` | `r2_hist` | **history-block strength**: the cell R² of the `F`-only ridge (the history block alone) |

`corr(y, hist) = 0.535` — history-block strength is by far the strongest single covariate.

### 3.3 Protocol

Two split schemes, 3 repeats each, fixed seeds, and **every model in a row sees exactly the
same train and test cells**:

* **RANDOM** — half the *cells* at random, stratified by board.  This is the protocol the
  directive asked for.
* **GROUPED** — half the *slices* (`board|split|horizon`) are held out entirely, so no test
  cell shares a slice with any training cell.  Cells inside a slice share the same ridge
  coefficients, so RANDOM lets a flexible model memorise slice-level levels; GROUPED does not.

### 3.4 Baselines

* `constant`: predict the training mean.
* `a − b/h`: OLS of `y` on `1/h` (2 parameters).
* `a·exp(−b/h)`: profile least squares over `b` with `a` in closed form (2 parameters).

### 3.5 Symbolic regression setup

`gplearn 0.4.3` (installed from the Tsinghua mirror), operators
`add, sub, mul, div, sqrt, log, exp`.  gplearn ships no `exp`, so a **clipped exp**
(`exp(clip(x, −20, 20))`) is registered into `gplearn.functions._function_map` before use;
`div`, `sqrt` and `log` keep gplearn's protected semantics.

* population 1,200; 20 generations; tournament 20; `p_crossover` 0.7, subtree 0.15, hoist 0.05, point 0.10; `max_samples` 0.9; `n_jobs = 1`.
* A 4-point configuration grid (`parsimony_coefficient` ∈ {1e-5, 1e-4, 1e-3} with `metric='mse'`, and {5e-4} with `metric='mean absolute error'`) is scored on an **inner 25 % holdout of the training cells only**, then the winner is refit on the full training half.
* A second, deliberately constrained arm (`sr_compact`: depth ≤ 3, parsimony 1e-4) is run to answer the practical question "what is a *readable* law worth here?".

Two failed attempts are recorded because they are informative: a `parsimony_coefficient` of 0.03
with `metric='mse'` makes *every* program lose to a constant (gplearn adds
`parsimony · length` to a fitness of order 1e-2), and depth ≤ 2 collapses to a constant as well.
The first says the coefficient must be scaled to the fitness; the second says a 2-deep
expression carries no information about propagation.

### 3.6 Discovered expression

The best-scoring program on RANDOM split 0 (65 nodes, `results/models.json` → `runs[0].expr`):

```
sqrt(mul(mul(0.383, sqrt(add(X0, mul(exp(X11), mul(mul(0.383, add(X11,
 sqrt(sqrt(mul(mul(0.383, add(X0, X11)), mul(mul(sqrt(X11), sqrt(sqrt(mul(exp(X11),
 mul(mul(0.383, add(X11, sqrt(mul(mul(sqrt(mul(add(X0, X11), X11)),
 sqrt(mul(add(X0, X11), X11))), X11)))), sqrt(X11)))))), X11)))))), sqrt(X11))))),
 sqrt(add(X3, mul(exp(X11), X11)))))
```

with `X0 = b_weibo`, `X3 = h_s = horizon/12`, `X11 = hist`.  Held-out R² **0.7131**.

Three things are worth stating about it:

1. **It is not a law.**  65 nodes, one constant repeated four times, and it is not stable across splits — the other two RANDOM splits return a 37-node and an 87-node expression (`models.json`).  Anyone quoting this as "the propagation equation" is quoting noise.
2. **It uses only 3 of the 12 features** — `X11 = hist` 16 times, `X0 = b_weibo` 4 times, `X3 = h_s` once.  Rank decile, log n, regime, hour harmonics and the other two board dummies are never used; the other RANDOM splits agree (`hist` 5 and 10 times, `dec` once).  That is the real finding: the leak-free cell R² is very nearly a function of history-block strength plus a board shift and a horizon term.
3. **The parsimony-constrained arm confirms the same structure from the other side.**  On RANDOM split 0 it collapsed to `sqrt(log(sqrt(sqrt(sqrt(log(sqrt(sqrt(hist))))))))` — a nested transform of `hist` *alone* (no other feature), held-out R² 0.3057, 9 nodes.  On splits 1 and 2 it produced longer expressions (28 and 71 nodes) with R² 0.660 and 0.693.  Under GROUPED holdout the arm is worse than a constant (mean −1.87, worst −4.71), because a function of `hist` fitted on one set of slices says nothing about a slice with a different level.

The per-split SR scores are 0.7131 / 0.7180 / 0.6745 (mean **0.7019**, sd 0.0195) on RANDOM and
−0.3594 / −0.1490 / −4.2485 (mean **−1.5856**) on GROUPED.

### 3.7 The best *readable* propagation law (`f6_compact.py`)

Because the free-form search does not produce a law, a small ladder of closed forms was fitted to
the same splits, ordered from most to least restrictive (`results/compact_laws.json`).  Held-out
R², mean ± sd over 3 repeats:

| law | RANDOM cells | GROUPED slices |
|---|---:|---:|
| `y = mean` | −0.003 ± 0.003 | −0.184 ± 0.115 |
| `a + b·hist` | 0.182 ± 0.087 | −1.189 ± 1.117 |
| `a + b·hist + c/h` | 0.284 ± 0.088 | −0.902 ± 0.996 |
| `+ d·lgn + e·regime` | 0.287 ± 0.083 | −0.926 ± 0.964 |
| `+ f·decile` | 0.289 ± 0.082 | −0.985 ± 1.030 |
| **`a + b·hist + c·hist²`** | **0.602 ± 0.021** | 0.171 ± 0.455 |
| `g(hist)`, `g` monotone (isotonic) | 0.634 ± 0.031 | 0.391 ± 0.211 |

**Closed form (validated within a slice, not across slices):**

```
R²_cell ≈ 0.252 + 0.571 · hist + 0.207 · hist²          hist ∈ [−0.25, 1.2]
hist   = the cell's history-block R² (F-only ridge, leak-free)
```

Held-out R² **0.602 ± 0.021** over three random cell splits, against 0.554 ± 0.067 for a
12-feature linear model and 0.082 for the best `R²(h)` baseline.  Two honest caveats:

* **Adding features makes it worse**, not better (0.602 → 0.289 when `1/h`, `lgn`, `regime`,
  `decile` are added).  `hist` is nearly sufficient and the other features are correlated with
  slice identity, so they buy variance they cannot pay for.  That is why the ladder is worth
  reporting in full: the parsimonious form wins.
* **It does not extrapolate to a new slice.**  0.602 → 0.171 ± 0.455 under GROUPED holdout.  The
  quadratic is a *within-slice interpolation*, and its coefficients are not board-invariant.  Do
  not apply it to a board or horizon that is absent from the training slices.

### 3.8 Comparison table — held-out R²

RANDOM = half the cells at random, stratified by board (the protocol the directive asked for).
GROUPED = half the `(board, split, horizon)` slices held out entirely (the honest transport test).
Mean ± sd over 3 repeats; every row of a column uses identical train/test cells.

| model | RANDOM cells | GROUPED slices |
|---|---:|---:|
| `R²(h) = a − b/h` (2 param) | 0.082 ± 0.006 | −0.048 ± 0.061 |
| `R²(h) = a·exp(−b/h)` (2 param) | 0.085 ± 0.007 | −0.037 ± 0.061 |
| constant (train mean) | −0.003 ± 0.003 | −0.184 ± 0.115 |
| OLS on all 12 features | 0.554 ± 0.067 | −0.435 ± 0.486 |
| `0.252 + 0.571·hist + 0.207·hist²` | 0.602 ± 0.021 | 0.171 ± 0.455 |
| **symbolic regression** (gplearn, tuned) | **0.702 ± 0.020** | **−1.586 ± 1.885** |
| symbolic regression, parsimony-constrained | 0.553 ± 0.175 | −1.870 ± 2.177 |
| MLP (32, 16), 12 features | 0.859 ± 0.037 | 0.063 ± 0.343 |
| **GBM** (HistGradientBoosting, 12 features) | **0.888 ± 0.014** | **0.674 ± 0.104** |

Fitted baseline parameters (RANDOM split 0): `a − b/h` → `0.543 − 0.222/h`;
`a·exp(−b/h)` → `0.563·exp(−0.574/h)`.  OLS coefficients (split 0):
`b_weibo +0.096`, `b_bili −0.218`, `b_lzy +0.122`, `h_s +0.282`, `lgn −0.099`,
`regime −0.066`, `dec +0.009`, `hs1 +0.074`, `hc1 +0.020`, `hs2 −0.009`, `hc2 +0.091`,
`hist +0.300`.

![held-out R2 by model](../../build/tmp/memetics_formulas_20261211/results/fig_models.png)

*Left: held-out R² per model under the two split schemes.  Right: on the grouped-slice holdout,
symbolic regression never reaches the GBM, and on all three repeats it is worse than the training
mean.*

### 3.9 Reading of the result

* **Symbolic regression beats both `R²(h)` baselines by a wide margin** (0.702 against 0.085 on
  RANDOM), and it beats the 12-feature linear model (0.702 against 0.554).  A depth-4 expression
  therefore captures substantially more than a horizon-only law.
* **Symbolic regression loses to a GBM by 0.19 and to an MLP by 0.16 on RANDOM, and by 2.26 on
  GROUPED.**  Directionally the same conclusion both ways: **the symbolic form does not capture
  the ML structure.**  The part of the surface that a GBM exploits is a board × horizon
  interaction — GBM predicts a held-out slice at R² 0.67 because it learned those interactions,
  while every additive and every discovered expression falls to ≈ 0.
* **The one thing that does transport is `hist`**, and the best readable law is a two-term
  quadratic in it (0.602 within-slice, 0.171 across-slice).  If a single equation is needed from
  this report for propagation, that is the equation — with the range restriction and the
  "within-slice only" caveat attached.
* **The GBM's 0.888 on RANDOM is not a law either**: it is a 400-tree ensemble and it drops to
  0.674 the moment a slice is withheld.  Both numbers are reported so neither can be quoted alone.

## 4. Task 2 — closed form for transmission decay

### 4.1 Stage 1: the frozen decay model, re-derived per cell

Per `(composition, temperature)` cell the generation-mean retention
`y_g = mean_seeds(retention/4)` is fitted with the frozen model
`log y_g = log a − g/τ`, `g = 1…8`, unweighted least squares on log-y, half-life `H = τ·ln 2`.
Replication check: the cell values reproduce `decay_tables_expanded.md` exactly —
`S15@0.0 = 161.68`, `S05@0.0 = 1984.65`, `MX@0.0 = 48.96`, `S15@0.7 = 21.75`, `S05@1.5 = 8.03`,
`XF@0.7 = 9.02`.  Pooled values differ by ≤ 4 % from that table because the table pools rows and
this report pools composition means (two `T = 1.0` cells are partial).  `S05@0.0` (H ≈ 1,985) is a
**lower bound, not a measurement**: 8 generations cannot resolve a half-life 250× the observation
window, and its bootstrap upper limit is unbounded.

### 4.2 Observed half-life surface (generations)

| T | pooled H | 95 % CI | S15 | S05 | MX | XF |
|---:|---:|---|---:|---:|---:|---:|
| 0.0 | 112.20 | [92.86, 143.61] | 161.68 | 1984.65 | 48.96 | — |
| 0.3 | 51.96 | [44.71, 60.81] | 59.87 | 153.80 | 28.30 | — |
| 0.7 | 16.81 | [14.88, 19.09] | 21.75 | 14.83 | 13.87 | 9.02 |
| 1.0 | 10.15 | [8.29, 12.56] | — | 9.61 | — | — |
| 1.2 | 10.75 | [9.90, 11.81] | 15.04 | 8.67 | 9.73 | 7.11 |
| 1.5 | 9.86 | [9.10, 10.70] | 13.57 | 8.03 | 9.02 | — |

Intervals are seed-cluster bootstrap (250 seeds resampled, 1,000 replicates), 95 % percentile.

The shape is the whole story: a **steep low-temperature regime** (T ≤ 0.3) and a
**mutation floor** at ≈ 8–10 generations for T ≥ 1.0.  Any form with no additive floor
(`H = H₀e^{−kT}`) must spend its curvature on the steep part and then undershoots the floor;
that is exactly what happens below.

### 4.3 Candidate forms, fitted to the pooled half-life (6 temperatures)

Fits are least squares in **log H** (H spans 8 → 2,000, so a geometric fit is the honest
metric).  "LOO" is leave-one-temperature-out RMSE in log H — with six points this is the only
honest model-selection number available.

| form | fitted parameters (95 % bootstrap CI) | R² (log H) | RMSE (log H) | LOO RMSE | verdict |
|---|---|---:|---:|---:|---|
| `H = H₀·exp(−kT)` | `H₀ = 82.73` [72.01, 97.93], `k = 1.706` [1.577, 1.857] | 0.886 | 0.315 | 0.526 | rejected (no floor) |
| `H = c/(T−T₀)` | `T₀` runs to the grid floor (−6), `c = 3.21` | **−16.65** | 3.92 | 3.97 | **rejected outright** |
| `H = a·T^{−b}` | `a = 14.86` [13.81, 15.99], `b = 0.154` [0.140, 0.172] | 0.711 | 0.501 | 5.286 | rejected (diverges at T→0) |
| piecewise `H₁ (T<T*), H₂ (T≥T*)` | `T* = 0.50`, `H₁ = 82.08` [71.15, 99.41], `H₂ = 11.89` [11.08, 12.83] | 0.905 | 0.288 | 0.508 | admissible but coarse |
| `H = H_max/(1+(T/T_c)^q)` | `H_max = 114.58` [96.62, 146.74], `T_c = 0.210` [0.160, 0.260], `q = 1.320` [1.200, 1.440] | 0.970 | 0.161 | 0.426 | good |
| **`H = H_∞ + H₀·exp(−kT)`** | **`H_∞ = 8.761` [7.822, 9.696], `H₀ = 105.03` [86.22, 135.19], `k = 3.375` [2.900, 3.935]** | **0.988** | **0.102** | **0.253** | **best** |

**Closed form (validated):**

```
H(T) = 8.76 + 105.0 · exp(−3.375 · T)          generations, 0 ≤ T ≤ 1.5
```

The floor `H_∞ = 8.76` generations is the *mutation floor*: above T ≈ 1 the population is
already fully mutated, and adding temperature buys nothing.  The amplitude `H₀ = 105`
generations is the copyist regime that temperature destroys with a rate of 3.375 per unit T.

Two caveats, stated plainly.  (i) `c/(T−T₀)` is rejected in **both** metrics (log-H R² = −16.6,
arithmetic R² = −0.86): the family forces a log-log elasticity of exactly 1, while the observed
half-life falls by a factor of 11 over a temperature range where `T−T₀` would have to vary by
more than that, so the best fit runs `T₀` to the grid floor and the model degenerates to a
constant.  The arithmetic R² of every form is reported in `results/decay_forms.json` for
completeness and is **not** used to rank forms, because the single point H(0) = 112 dominates an
arithmetic SSE.  (ii) Six temperatures cannot identify a breakpoint to better than the gap
between adjacent temperatures: the piecewise-constant objective can only break between adjacent
T, and the bootstrap selects the 0.3–0.7 gap in **100 %** of pooled draws, so `T* = 0.50` means
"the break is between 0.3 and 0.7", not "T* = 0.500 ± 0.000".  For S15 and S05 the same scan also
picks 0.15 in 5.3 % and 13.7 % of draws.  The earlier
`transmission_expanded_20261209.md` reported T = 0.85 with CI [0.5, 1.1] from a *piecewise
log-linear* scan — a different estimator on the same six points; the two agree that the
transition is in the 0.5–1.0 region.

![retention half-life vs temperature](../../build/tmp/memetics_formulas_20261211/results/fig_halflife.png)

*Left: pooled half-life with the fitted `H∞ + H₀e^{−kT}` law (solid), the rejected single
exponential (dashed) and the rejected power law (dotted).  Right: per composition, observed
points, per-composition floor fits (solid) and the shared-shape × multiplier form (dashed).*

### 4.4 Composition

Per-composition fits of the same floor form:

| composition | H_∞ (CI) | H₀ (CI) | k (CI) | R² (log H) | LOO |
|---|---|---|---:|---:|---:|
| S15 (same-1.5B) | 13.42 [11.20, 15.35] | 148.55 [96.64, 276.15] | 3.96 [2.69, 5.90] | 0.9993 | 0.069 |
| MX (0.5B→1.5B) | 8.13 [6.67, 9.30] | 41.33 [33.31, 53.40] | 2.63 [2.03, 3.39] | 0.9970 | 0.125 |
| S05 (same-0.5B) | degenerates (k at the grid ceiling) | — | — | 0.750 | 2.27 |
| XF (1.5B→Llama-3.2-3B) | 3-parameter fit not identifiable — only 2 temperatures | | | | |

`S05` is the exception: its curve runs 1,985 → 8 across six temperatures, so a floor form fits it
badly (R² 0.750, leave-one-out RMSE 2.27 — the worst of any composition).  The best S05 form is
the **Hill** form `H = 1724 / (1 + (T/0.10)^2.16)` (R² 0.976, LOO 0.470), i.e. an almost
step-like collapse between T = 0 and T = 0.3.  This is a real qualitative difference, not a
fitting artefact: the 0.5B model copies almost perfectly at T = 0 and is fully mutated by
T = 0.7, whereas the 1.5B model retains structure at every temperature.

`XF` cannot support a 3-parameter fit (two temperatures), but it *can* identify the single
1-parameter multiplier below — that estimate is reported and explicitly labelled descriptive.

**Composition as a multiplier on the shared shape (validated for S15/S05/MX, descriptive for XF):**

```
H(T, C) = m_C · (8.76 + 105.0 · exp(−3.375 · T))
m_S15 = 1.340 [1.204, 1.561]
m_S05 = 1.706 [1.112, 2.324]
m_MX  = 0.701 [0.639, 0.775]
m_XF  = 0.570 [0.488, 0.679]     (2 temperatures only → descriptive)
```

Read: at a fixed temperature, same-model 1.5B transmission is 1.34× and same-model 0.5B 1.71× the
pooled half-life; the *mixed* 0.5B→1.5B protocol and the cross-family protocol are **shorter**
(0.70×, 0.57×) — switching model mid-chain destroys retention faster than staying in either model.
That is the cleanest new statement in this section and it is what the composition factor is for.

### 4.5 What is *not* claimed

* The half-life is not a physical constant: it is the time constant of `log y` on generation index under a 4-value retention score.
* `S05@0.0`, and every cell with H > 20, is a **lower bound** on the observation window, not a measurement.
* The semantic-similarity outcome (`sim_prev`) is **not** modelled here.  With this estimator the per-generation similarity curve is not monotonically decreasing over 8 generations, so `τ` is not identifiable and `sim` half-lives were not produced.  Retention is the outcome with a well-defined decay.
* `XF` has 2 temperatures: any statement about its temperature slope is unsupported.

## 5. Task 3 — closed form for judge bias

### 5.1 Data and two outcomes

23,996 panel calls, **19,469 valid pairwise choices (81.1 %)**, **713 distinct pairs**.
Per valid call:

* `first_slot = 1` if the judge chose the slot printed first → `pos_bias = 2·P(first_slot) − 1 ∈ [−1, 1]`.
* `correct = 1` if the chosen slot is the truly-more-propagated title.

Both are Bernoulli, so every model is a binomial GLM with a logit link, and candidate
specifications are compared by **deviance and AIC on the same 19,469 calls**.
Intervals: **pair-clustered** bootstrap (a `pair_id` is reused across cells, so calls are not
independent), 1,000 replicates, 95 % percentile.

### 5.2 Position bias — model comparison

| model | k | deviance | AIC |
|---|---:|---:|---:|
| M0 `const` | 1 | 26,677.85 | 26,679.85 |
| M1 `+ prompt + format` | 5 | 25,099.10 | 25,109.10 |
| M2 `+ log₁₀params` | 6 | 21,989.57 | 22,001.57 |
| **M3 `+ model fixed effects`** | **7** | **18,159.99** | **18,173.99** |
| M4 `+ T` | 5 | 25,097.66 | 25,109.66 |
| M5 full | 7 | 21,988.60 | 22,002.60 |
| M6 model FE + T | 8 | 18,159.62 | 18,175.62 |

**Best form: `logit P(first_slot) = a + Σ_model + Σ_prompt`** (model fixed effects, no size
slope, no temperature):

| term | coefficient | 95 % pair-cluster CI |
|---|---:|---|
| intercept (SmolLM2-360M, strict, letter) | +1.689 | [1.580, 1.793] |
| model = Qwen2.5-0.5B | −3.181 | [−3.331, −3.029] |
| model = Qwen2.5-1.5B | −3.731 | [−3.920, −3.550] |
| prompt = rationale | +0.800 | [0.667, 0.932] |
| prompt = short | +1.540 | [1.426, 1.662] |
| prompt = fewshot4 | +0.050 | [−0.067, 0.170] |

Implied magnitudes: **SmolLM2-360M `pos_bias = +0.754`** (n = 5,969), **Qwen2.5-0.5B
`−0.465`** (n = 9,404), **Qwen2.5-1.5B `−0.631`** (n = 4,096).  The *sign* is a model-family
property — SmolLM2 answers the first slot 88 % of the time, the Qwen models answer it 18–27 % of
the time — and the *magnitude* is not monotone in size (0.754 at 0.36B, 0.631 at 1.54B, 0.465 at
0.49B).

**There is no monotone size law.**  Replacing the two model dummies with one `log₁₀params`
slope (M2) costs ΔAIC = **+1,828**, and the fitted slope is nonsense
(`−4.67` logit per decade, marginal −0.90 per decade) precisely because the size ordering is
non-monotone.  Any paper sentence of the form "position bias grows/shrinks with model size" is
not supported by this factorial.

**Temperature has no effect on position bias** (M4 vs M1: Δdeviance 1.4 on 1 df; M6 vs M3:
0.37 on 1 df).  **Prompt does**: relative to the reference model at `strict`,
`P(first_slot)` goes 0.844 → 0.962 under `short` (+1.54 logits) and 0.844 → 0.923 under
`rationale` (+0.80 logits); `fewshot4` is a wash (0.851, CI on the coefficient includes 0).

### 5.3 Accuracy — the size-slope question

| model | k | deviance | AIC |
|---|---:|---:|---:|
| **M0 `const`** | **1** | **26,989.24** | **26,991.24** |
| M1 prompt + format | 5 | 26,989.03 | 26,999.03 |
| M2 + log₁₀params | 6 | 26,988.11 | 27,000.11 |
| M3 + model FE | 7 | 26,987.83 | 27,001.83 |
| M5 full | 7 | 26,987.95 | 27,001.95 |
| M6 model FE + T | 8 | 26,987.67 | 27,003.67 |

**Best form: a constant.**  `accuracy = 0.4974` — 7 additional parameters buy Δdeviance **1.57**
(p ≈ 0.98).  Per model: Qwen2.5-0.5B 0.4970, Qwen2.5-1.5B 0.4917, SmolLM2-360M 0.5019, with
overlapping intervals.

The form the directive asked about, `acc = 0.5 + a·log₁₀(params)`:

```
accuracy = 0.4938 − 0.0147 · log₁₀(params)        95 % CI on a: [−0.0373, +0.0085]
```

Controlling for temperature, prompt and format moves the slope to −0.0153 [−0.0391, +0.0084].
**Conclusion: no size slope.**  The CI excludes |a| > 0.037 per decade; the whole 0.362B → 1.543B
range is 0.63 decades, so the data exclude any accuracy change larger than **2.3 points** across
it.  The functional form `0.5 + a·log(params)` is *admissible but pointless*: `a` is not
distinguishable from 0.  Fitted values track the observed means closely (0.500 vs 0.502 at 0.36B,
0.491 vs 0.492 at 1.54B) — because they are all ≈ 0.5.

### 5.4 Format — what the factorial can and cannot identify

The numeric ("num") arm does **not** return a slot: `parsed` is a float survival score on
[0, 100], so **position bias is not identifiable for `format = numeric`** (4,384 calls, 0 usable
slot choices).  Its accuracy is only recoverable by thresholding at 50, which is a *different
instrument* from the letter arm's A/B choice:

| arm | n | accuracy |
|---|---:|---:|
| letter (A/B choice) | 19,469 | 0.4974 |
| numeric (score > 50) | 4,321 | 0.4365 |

13.2 % of the numeric scores are exactly 50 (a forced tie).  The joint two-instrument fit gives a
format coefficient of −0.241 [descriptive only], which conflates instrument with format and is
reported **descriptively**, never as a format effect.  Within the letter arm, format is constant,
so it is not identified at all.

## 6. Task 4 — does the symbolic form capture the ML structure?

Answered in §3.8; the gap *is* the answer, and it is large in both directions:

| comparison (held-out R²) | RANDOM cells | GROUPED slices |
|---|---:|---:|
| GBM − symbolic regression | **+0.186** | **+2.260** |
| MLP − symbolic regression | +0.157 | +1.649 |
| OLS − symbolic regression | −0.148 | +1.151 |
| symbolic regression − best `R²(h)` baseline | +0.617 | −1.549 |

Read as: when test cells share slices with training cells, symbolic regression is a genuinely good
non-parametric fit (it clearly beats a linear model and the baselines, and trails the GBM by
0.19).  When a whole `(board, split, horizon)` slice is withheld it has *no* predictive content at
all — worse than the training mean on **all three** repeats (−0.359 / −0.149 / −4.249 against
−0.149 / −0.064 / −0.338), while the GBM retains 0.59 / 0.82 / 0.59.  The structure the
trees find — board × horizon interactions — is exactly the structure gplearn fails to build out of
`add/sub/mul/div/sqrt/log/exp` within 20 generations.  **Conclusion: the discovered symbolic
expressions are local approximations, not the mechanism.**

## 7. Code paths

All new code lives under `build/tmp/memetics_formulas_20261211/scripts/`; all outputs under
`build/tmp/memetics_formulas_20261211/results/`.  Nothing outside those two directories was
written except this document.  No production process was started, restarted or stopped; no
`compile.bat`; no git command.

| script | what it does | outputs |
|---|---|---|
| `f1_cells.py` | rebuilds the leak-free cell table from the `ext` panels (one ridge per slice, per-cell R², per-cell `F`-only R², per-cell count and mean hour) | `cells.csv`, `cells_meta.json` |
| `f2_decay.py` | stage-1 half-lives per composition × temperature, stage-2 fits of six candidate `H(T)` forms, seed-cluster bootstrap, composition multipliers | `decay_forms.json` |
| `f3_judge.py` | two-outcome binomial GLMs on the judge factorial, deviance/AIC model comparison, pair-clustered bootstrap, numeric-arm analysis | `judge_forms.json` |
| `f4_models.py` | gplearn symbolic regression (+ clipped `exp`), GBM, MLP, OLS, `a−b/h` and `a·e^{−b/h}` baselines, on RANDOM and GROUPED cell splits | `models.json` |
| `f6_compact.py` | the ladder of readable closed forms (`hist`, `1/h`, `lgn`, `regime`, `decile`, quadratic, isotonic) on the same splits | `compact_laws.json` |
| `f5_fig.py` | the two report figures | `fig_halflife.png`, `fig_models.png` |

Reproduce (CPU only, ≈ 20 min total, dominated by `f4_models.py` at ~13 min):

```
D:\cloudworkfile\tools\python311\python.exe build\tmp\memetics_formulas_20261211\scripts\f1_cells.py
D:\cloudworkfile\tools\python311\python.exe build\tmp\memetics_formulas_20261211\scripts\f2_decay.py
D:\cloudworkfile\tools\python311\python.exe build\tmp\memetics_formulas_20261211\scripts\f3_judge.py
D:\cloudworkfile\tools\python311\python.exe build\tmp\memetics_formulas_20261211\scripts\f4_models.py
D:\cloudworkfile\tools\python311\python.exe build\tmp\memetics_formulas_20261211\scripts\f6_compact.py
D:\cloudworkfile\tools\python311\python.exe build\tmp\memetics_formulas_20261211\scripts\f5_fig.py
```

`gplearn` was installed with `-i https://pypi.tuna.tsinghua.edu.cn/simple` into the Python 3.11
environment at `D:\cloudworkfile\tools\python311\` (the repo's `.venv` is broken: it points at a
non-existent `C:\Python314\python.exe`).

## 8. Honest limitations

1. **The propagation law has no compact, transportable closed form.**  F6 is descriptive.  Symbolic regression beats both 2-parameter `R²(h)` baselines and a 12-term linear model on random cell splits, but it trails a GBM by 0.186 there and by 2.26 on grouped-slice splits, and its expression is unreadable.  The only readable law (F5) is a within-slice interpolation.  A reader should not quote an "equation for propagation" from §3 without its range restriction and its within-slice caveat.
2. **The cell table is not the whole design.**  511 cells over 19 `(board, split, horizon)` slices, 3 boards; `h = 24` and `okdata` are excluded by sample size; `lzy` contributes only 21 cells and one usable horizon.
3. **Cell-level targets are noisy** when `n_test` is small; no weighting was applied.  Since `lgn` is a feature, the reader can see where the noise is.
4. **Six temperatures cannot pin a breakpoint.**  `T* = 0.50` means "between 0.3 and 0.7" (100 % of bootstrap draws); an earlier report's `T = 0.85 [0.5, 1.1]` comes from a different estimator and is not contradicted, only differently resolved.
5. **`S05@0.0`'s half-life of 1,985 generations is a lower bound.**  It is included in every pooled fit (it is a legitimate estimate of a very shallow slope) but should be read as `H > 20`, and it is the reason the S05-specific forms disagree with the pooled shape.
6. **The judge accuracy result is a well-powered null**, not an absence of measurement: 19,469 calls put the CI on the size slope at ±0.037 per decade.  It cannot speak to models outside 0.36B–1.54B.
7. **`format` is not identified** for position bias at all, and only descriptively for accuracy, because the numeric arm replaces a choice with a score.
8. **Composition multipliers are first-order**: a pure multiplicative factor on a shared `T` shape, with the S05 exception documented.  Interactions between composition and T are visible in §4.2 and are not captured by F2.
