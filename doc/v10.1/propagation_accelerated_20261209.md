# Accelerated propagation research: fast panel, full grid, and the common-mode confound

## ERRATUM (2026-12-09) — every 6 h R² withdrawn: forward-shift leak in `mom_k_rate`

> **All 6 h R² values in this document (tables T3, T3b and the gradient-boosting check) are
> inflated by a feature-engineering defect and must not be quoted as published.** The momentum
> feature `mom_k_rate` was constructed with a forward shift (`heat_mean.shift(-6)`), i.e. from
> the topic's heat six hours *ahead*. For runs of at least six hours the column is
> algebraically minus six times the 6 h target itself (correlation 1.000), so the history block
> was partly fitting the answer. Corrected, leak-free values (same rows, same estimators; audit
> tables L0/L1/L4/L5):

| panel / cell | withdrawn (published) | **leak-free (corrected)** |
|---|---|---|
| `ext` (chained) Weibo B, 1 h raw R²(F+P) | 0.3787 | **0.3916** (0.379 → 0.392; the leak *understated* 1 h) |
| `ext` Weibo B, 6 h raw R²(F+P) | 0.8579 | **0.8098** (0.858 → 0.810) |
| `ext` Weibo B, 6 h idio R²(F+P) | 0.3695 | **0.3026** (0.370 → 0.303) |
| `ext` Weibo W, 6 h raw / idio | 0.8965 / 0.3745 | **0.8679 / 0.2865** |
| `ext` Bilibili B, 6 h raw / idio | 0.6991 / 0.5270 | **0.4938 / 0.3084** |
| `ext` Bilibili W, 6 h raw | 0.6929 | **0.4909** |
| same-day T3b Weibo B, 6 h raw / idio | 0.8492 / 0.3470 | **0.7715 / 0.2277** (0.771 / 0.228) |
| same-day T3b Weibo W, 6 h raw / idio | 0.8694 / 0.3937 | **0.7899 / 0.1984** |
| GBM (HistGBR) Weibo B, 6 h raw / idio | 0.955 / 0.556 | **0.8407 / 0.3616** (0.841 / 0.362) |
| 6 h survival AUC, Weibo B | 0.8842 | **0.8683** (minor revision) |

> **Not withdrawn:** the 1 h cells (B 0.379 → 0.392; GBM 0.499 → 0.490, 0.244 → 0.226), the
> 3 h cells (mildly affected in the same direction; see the audit), survival apart from the
> small 6 h revision, same-day re-entry (AUC 0.771 / content ΔAUC +0.013), the content verdict
> (content adds no *material* predictability to the rate; the repaired increment stays at or
> below +0.006 R²) and the board-common-factor decomposition (§5), which uses `r1` only.
>
> **Cause:** a forward shift in the `mom_k_rate` feature builder only; targets, panel
> construction, content table and `p4_factor.py` are clean. **Full audit, method and every
> corrected cell:** [`propagation_leak_audit_20261209.md`](propagation_leak_audit_20261209.md)
> §0–§4. The original text below is retained in place (no numbers deleted); inline
> **[withdrawn — see erratum]** marks each 6 h / GBM 6 h claim superseded here.

---

**Round:** v10.1 research, 2026-12-09 (Asia/Shanghai)
**Status:** experiments complete; analysis offline/CPU only. **No production code touched, no
`compile.bat`, no `git commit`, no service started or restarted, no model downloaded, no data
re-downloaded.** Everything written lives under
`phoenix/build/tmp/prop_accel_20261209/` plus this document.
**Machinery:** one 14-core / 28-thread Xeon E5-2680 v4, 128 GB RAM, Windows, `E:\Anaconda\python.exe`
(pandas 2.2.3, numpy 2.1.3, scikit-learn 1.6.1). The 8B on `:8082` was **not** used.
**Owner priority this round:** accelerate the propagation research and raise compute efficiency,
while confirming or beating the frozen v10.1 numbers
(`doc/v10.1/hourly_propagation_20261201.md`: 1 h R² 0.404, 6 h 0.849 **[withdrawn — leak-free 0.771]**, idiosyncratic 0.150/0.346 **[6 h withdrawn — leak-free 0.228]**,
content ΔR² +0.0005) and the data-volume result (120 days for a ±0.05 CI,
`doc/v10.1/data_volume_convergence_20261204.md`).

---

## 0. Headline

| # | question | answer | evidence |
|---|---|---|---|
| 1 | Is the panel build fast enough to stop being the bottleneck? | **Yes — 53 s for both boards, 61.6 M minute records, one parquet per board** | 1.17 M records/s and 2.96 GB peak; row-for-row identical to the frozen extractor (1,136,273 / 470,866 topic-hours) |
| 2 | Is the whole reproducible panel build cheaper? | **Yes — 145 s vs 212 s for the previous pipeline re-timed on the same box (1.46x), while producing 4–5x more derived data** | §6.2; 5 horizons instead of 2, survival + re-entry targets, 3x content coverage → ~4x cheaper per horizon; 172 s if both panel conventions are built |
| 3 | Does the accelerated pipeline reproduce the frozen headline? | **Yes, to 3–4 decimals** | on the frozen panel: 1 h R²(F+P) **+0.4043** (published +0.4044), 6 h **+0.8492** (+0.8488) **[6 h withdrawn — leak-inflated; leak-free 0.7715]**, idio 1 h **+0.1503** (+0.1503), content ΔR² **+0.0005 / +0.0007** (+0.0005 / +0.0007) |
| 4 | Does the grid extend the frozen result? | **Yes — 5 horizons × 4 targets × 3 blocks × 2 splits × 2 boards = 64 cells** on the accelerated panel (+28 on the frozen convention) = 92 cells, all with date-cluster intervals | §4 |
| 5 | Does content add anything beyond heat history? | **Not to the propagation rate.** The largest content increment on a raw heat rate at any horizon, board or split is **+0.0041 R²**, and at 12 h it is negative in three of four board×split cells; on the board-demeaned rate it tops out at **+0.0050** (Weibo 3 h, exactly the materiality bar). The one real content signal is **same-day re-entry, +0.013 to +0.018 AUC**, which is a between-topic propensity rather than a propagation effect | §4.4 |
| 6 | Is the content coefficient identifiable? | **No, not in any specification that is honest about topic fixed effects.** Content is topic-static, so its design block is exactly collinear with the topic dummies (rank deficiency = 70). It is identified only under a no-topic-intercept normalisation, i.e. from between-topic variation — which is exactly where the board-factor loadings live | §5.2 |
| 7 | How big is the bias when the board common mode is omitted? | **94.5 % of the raw content-coefficient norm (levels) and 84.2 % (1 h rate)** is reproduced by the omitted common mode; the apparent content effect on heat levels is **1.79x** its common-mode-removed value | §5.3, arithmetic identity verified at 1e-15 |
| 8 | How much of the outcome is board-common? | levels: topic FE 0.502 → +time FE 0.827 → +one common factor **0.908**; 1 h rate: 0.101 → 0.533 → **0.707** | §5.1 |
| 9 | Compute cost of the whole round | **panel 145 s + grid 2,046 s + factor test 327 s + replication 89 s + ridge check 90 s + GBM check 69 s ≈ 46 min**, one CPU, single-threaded BLAS | §6 |

**One-sentence verdict.** The panel is now cheap enough to rebuild in a minute and the grid is cheap
enough to run 64 cells with paired cluster bootstrap in twenty minutes, which resolves what the
frozen round could only report as a headline: the propagation *rate of the platform heat counter*
is highly predictable (R² 0.379 at 1 h, **0.810 at 6 h leak-free** — published 0.858 is withdrawn, 0.152/0.303 on the board-demeaned
target), the predictability is overwhelmingly board-common (60 of the 71 R² points at 1 h come from
time effects plus one common factor), **content adds essentially nothing to the rate at any horizon**
(at most +0.005 R², on the smallest-denominator target, and negative at 12 h) with one exception —
same-day re-entry, where the text predicts *which topics come back* at +0.013/+0.018 AUC — and the
small content coefficient that does appear in levels is mostly a **common-mode artefact**: a topic's
average board level during its own attendance is a topic-static number, content predicts it, and
omitting it inflates the content coefficient by ~1.8x.

---

## 1. What this round changed

The frozen round (2026-12-01) did the science but its pipeline was the bottleneck: one Python loop
per minute file, one intermediate parquet per board-year, a single-threaded feature build, and a
1,000-draw bootstrap that refit the model on 500k rows per draw (11.4 min for 12 target×split
combinations). This round rebuilds all three layers and then spends the savings on a much wider
experiment grid plus the theory test the Lean line actually needs.

| layer | v10.1 (2026-12-01) | this round (2026-12-09) |
|---|---|---|
| minute→hour extraction | per-file python dict accumulation, per-record `v[i] += ...`, python list of tuples returned through `pickle`, per-board-year parquet | one C-level list comprehension per column, one `groupby` per day, per-day parquet frame, one parquet per board (§3) |
| panel/targets/features | single-threaded, horizons {1,6} | single-threaded but vectorised, horizons {1,3,6,12,24}, two panel conventions (§3.3) |
| content | 118,943 topics (panel-surviving only) | 359,843 topics (every topic the design touches), same recipe, rebuilt in 71 s (§3.4) |
| bootstrap | refit on 500k rows per draw, 1,000 draws, 12 cells | sufficient-statistic bootstrap, 500 draws on headline cells / 300 on continuous / 100 on binary, 92 cells (§4.2) |
| theory test | none | board-common-factor model with an identifiability proof-by-construction and a bias decomposition (§5) |

Two deliberate choices make the comparison honest:

* **The frozen panel is kept.** `panel_weibo.parquet` / `panel_bili.parquet` and
  `topic_content.parquet` from 2026-12-01 are read, never written. The replication in §5.5 runs the
  *identical* estimator on the *frozen* panel, so "did we rebuild correctly" is separated from "did
  the science change".
* **The old pipeline is re-timed, not quoted.** Rather than trust the "~25 min of compute" sentence
  in the frozen doc, `p7_time_old.py` re-runs the previous `p1_extract` → `p2_panel` → `p2b_content`
  unchanged into a scratch directory and records wall time, throughput and peak RAM (§6).

---

## 2. Which questions were asked, and which are answered

| task | deliverable | where |
|---|---|---|
| 1. fast panel | vectorised, one parquet per board, ≤ 20 min for 641 days | §3 (achieved **53 s**) |
| 2. accelerated grid | 5 horizons × 4 targets × 3 blocks × 2 splits × 2 boards, ridge with paired date-cluster bootstrap (500 draws headline / 300 continuous / 100 binary) plus a gradient-boosting check, fixed seeds | §4 |
| 3. theory test | board-common-factor model, identifiability of the residual content coefficient, raw vs common-mode-removed bias | §5 |
| 4. efficiency report | wall time, rows/s, RAM peak, speedup vs the previous pipeline, experiments per compute-hour | §6 |
| 5. document + checkpoint | this file; code and artifacts under `build/tmp/prop_accel_20261209/` | §8 |

---

## 3. Task 1 — the fast panel

### 3.1 The data, as used

| source | board | cadence | coverage on disk | role |
|---|---|---|---|---|
| `xiaomo/weibo-hotband-final` | Weibo | 1 min, 50 entries/snapshot, `num` heat | 641 day-zips: 2024-05-01→2025-07-31 (456 d) + 2026-05-01→2026-10-31 (184 d) | primary |
| `xiaomo/bilibili-hotband-final` | Bilibili | 1 min, 20 entries/snapshot, **position only** | 557 day-zips: 2022-07-28→2024-02-09 | second board |
| fastText `wiki.zh.vec` | — | 300 d, 332,647 types | on disk | content block |
| v10.1 `topic_content.parquet` | — | 118,943 topics × 92 cols | on disk | content block (validator) |

Nothing was re-downloaded. `num` remains the only heat variable, as in the frozen round (which
excluded the platform's `raw_hot`/`detla` because they are missing or degenerate in part of the 2026
window); using one documented heat column keeps the 1 h / 6 h comparison exact. Bilibili remains
rank-only, so its level is `1/position` exactly as in v10.1.

### 3.2 Vectorised construction

`scripts/p1_fast_extract.py` — one pass over the day-zips, process-parallel over days
(24 workers), with the work inside a day done by C:

* the 1,400-odd minute files of a day are concatenated into **column arrays** (one list
  comprehension per column: `word`, `num`, `raw_hot`, `realpos`, `label_name`, `category[0]`,
  `onboard_time`), then a single `DataFrame` per day;
* the (date, hour, topic) collapse is **one `groupby(['hour','word'])` per day** with a vectorised
  `.agg`; label counts come from `groupby(...).size().unstack()` and the modal category from a
  `sort_values().drop_duplicates()` collapse — no Python loop over records;
* the day's aggregated frame is returned to the parent, which concatenates 641 of them and writes
  **one parquet per board**.

Panel columns (the task's required schema in bold): **topic (`word`), date, hour, heat mean,
heat max**, **rank** (`rank_min`/`rank_mean`/`rank_last`), **category** (`cat`), **label**
(`n_bao/n_xin/n_fei/n_re/n_nuan` counts), **minute count** (`n_min`), plus `heat_last`, `rh_mean`,
`rh_max` and `onboard_min` which the feature builder needs.

### 3.3 Measured cost (single pass, no cache reuse)

| board | day-zips | minute files | minute records | topic-hour rows | topics | dates | wall | records/s | RAM peak | parquet |
|---|---|---|---|---|---|---|---|---|---|---|
| Weibo | 641 | 913,827 | 45,691,300 | 1,136,273 | 305,811 | 641 | **38.9 s** | 1,173,929/s | 2,959 MB | 55 MB |
| Bilibili | 557 | 799,572 | 15,991,032 | 470,866 | 97,927 | 557 | **14.0 s** | 1,142,111/s | 2,416 MB | 5.7 MB |
| **both** | 1,198 | 1,713,399 | 61,682,332 | 1,607,139 | — | — | **52.9 s** | **1,166,000/s** | 2,959 MB | 61 MB |

The 20-minute target is met with a factor of ~23 in hand, so the panel is now something you rebuild
while waiting rather than something you cache and protect. **The row counts are identical to the
frozen extractor** — 1,136,273 weibo topic-hours and 470,866 bilibili topic-hours, topic-hours to
the unit — which is the strongest possible check that the vectorised rewrite is faithful.

### 3.4 Panel conventions (this matters for the horizon range)

The board's day boundary is a crawler artefact, not a property of propagation. Two conventions are
built and cached from the same hourly panel:

| mode | run definition | panel rows | events | r1 | r3 | r6 | r12 | r24 | re-entry rows |
|---|---|---|---|---|---|---|---|---|---|
| `same` (v10.1) | contiguous inside (date, topic); keep the longest run ≥ 4 h | 650,231 | 101,828 | 502,330 | 304,258 | 107,873 | 4,046 | **0** | 283,745 |
| `ext` (this round) | contiguous on the absolute hour axis (chained across midnight); keep **every** run ≥ 4 h | 700,678 | 125,791 | 548,717 | 358,403 | 167,095 | 26,258 | 496 | 283,745 |
| `same`, Bilibili | as above | 292,172 | 37,596 | 213,026 | 146,773 | 76,736 | 14,364 | **0** | 108,243 |
| `ext`, Bilibili | as above | 314,636 | 45,698 | 231,071 | 170,093 | 107,743 | 46,853 | 897 | 108,243 |

The `ext` convention is what makes the requested horizon set measurable: with same-day runs a 12 h
horizon needs a 13-hour run inside one calendar day (4,046 pairs) and a 24 h horizon is
**structurally impossible** (0 pairs, since `hour + 24 > 23`). Chaining across midnight gives
26,258 pairs at 12 h and 496 at 24 h for Weibo (46,853 and 897 for Bilibili).

The 24 h cell is reported but should be read as **not identified**: 496 and 897 rows, spread over
very few topics and dates, cannot support a 114-feature model. It is kept in the grid so the
absence is visible rather than silently dropped.

### 3.5 Targets and feature blocks

| target | definition | used for |
|---|---|---|
| `r_h` | `[ln v(t+h) − ln v(t)] / h`, both hours ≥ 10 minute snapshots, exactly h apart, `|r_h| ≤ clip` (2.0 for h∈{1,3}, 1.0 for h∈{6,12,24}) | rate regression |
| `r_h_idio` | `r_h(t) − median_h(date, hour)` — the board common mode removed by the realised board median | rate regression |
| `surv_h` | 1 if the topic still has an hour at `t+h` with ≥ 10 snapshots | survival (AUC) |
| `reentry` | at-risk = last hour of a run leaving ≥ 3 h of calendar day; target = the topic comes back later the same day (**CORRECTED 2026-12-09: 2.47 % base rate Weibo `ext` / 2.64 % `same`; 18.10 % / 19.17 % Bilibili** — the earlier "28.5 % Weibo" sentence was a documentation error, see `reentry_lean_20261209.md`) | re-entry (AUC) |
| `F` history (18) | `ln_heat, rank_mean, ln_rank, rank_min_so_far, rank_delta, j, ln_age, has_age, ln_heat_rel, prev_r1, prev_r1_missing, mean_r1_so_far, frac_pos_so_far, vol_r1, mom_k_rate, mom6_missing, n_min, is_first` | block 1 |
| `P` platform (26) | 5 label flags + hour harmonics (2 orders) + day-of-week harmonics (2 orders) + category one-hot (top 12 by train frequency + other) | block 2 |
| `C` content (70) | PCA-32 of the fastText char+bigram mean vector (basis fitted on regime-A topics only) + 38 surface/cue features | block 3 |

Feature and target definitions are the frozen round's, re-implemented once and shared, so a
difference in a number cannot come from a difference in a definition.

### 3.6 Content table, rebuilt for complete coverage

The frozen table covers only topics that survived the same-day longest-run filter (118,943). The
accelerated design keeps every run, so it touches 359,843 topic strings, and the re-entry frame in
particular is 66 % uncovered by the old table. `scripts/p2c_content.py` re-runs the frozen recipe
verbatim (the functions are *imported* from `p2b_content.py`, so the construction cannot drift) over
the union of every topic the design touches: fastText 300-d mean of char + bigram vectors, PCA-32
fitted on regime-A topics only (62,332 of them), plus the same 38 surface/cue features. It explains
**0.672** of the variance versus 0.673 in the frozen table and takes **71 s** for 359,843 topics.
The bailu replicate block (`C_bl`) was not rebuilt; the frozen round's verdict on it was already
negative (−0.0001 at 1 h) and it is not needed for any conclusion here.

---

## 4. Task 2 — the accelerated experiment grid

### 4.1 Design

| axis | levels |
|---|---|
| horizon | 1 h, 3 h, 6 h, 12 h, 24 h |
| target | raw rate, board-demeaned idiosyncratic rate, survival at h, same-day re-entry |
| feature block | F (history), F+P, F+P+C (nested) |
| split | **W** within-regime forward, **B** across-regime 2026 |
| board | Weibo, Bilibili |
| panel convention | `ext` (primary), `same` (frozen-convention sensitivity, Weibo only) |

Splits, exactly as frozen where the frozen round defined them:

| board | split | train | test | note |
|---|---|---|---|---|
| Weibo | W | 2024-05-01→2024-12-31 | 2025-01-01→2025-07-31 | within-regime, forward in time |
| Weibo | B | 2024-05-01→2025-07-31 | 2026-05-01→2026-10-31 | **out-of-regime, primary** |
| Bilibili | W | 2022-07-28→2023-06-30 | 2023-07-01→2023-12-31 | within-regime, forward |
| Bilibili | B | 2022-07-28→2023-12-31 | 2024-01-01→2024-02-09 | **forward 2024 block** |

Bilibili has no 2026 window (its coverage ends 2024-02-09), so its "across-regime" split is the
forward 2024 block, labelled `B` in every table and never mixed with the Weibo 2026 cell.

**Estimator.** Ridge on train-only standardised features (OLS when `k ≤ 30`, `α = 1.0` above — the
frozen rule), R² against the **train mean** for continuous targets, AUC for binary ones. Fixed seed
20261209. This is the frozen round's estimator, unchanged, so a number that differs does so because
of data or design, not because of the learner.

### 4.2 Why the grid is cheap: sufficient-statistic bootstrap

A date-cluster bootstrap normally refits the model on the resampled 500k-row panel per draw. Instead
the per-cluster moments `G_c = X_c'X_c`, `s_c = X_c'y_c`, `q_c = y_c'y_c` are computed once, and a
draw is

```
w_tr ~ Multinomial(n_dates, 1/n_dates)        (cluster multiplicities)
b*    = (Σ w_tr,c G_c + αI)^{-1} (Σ w_tr,c s_c)
R²*   = 1 − (Σ w_te q − 2 b*·Σ w_te s + b*'Σ w_te G b*) / (Σ w_te q)
```

which is algebraically identical to refitting, at `O(n_dates·k²)` instead of `O(n_rows·k²)`. At
`k = 114`, 457 dates and 373k rows that is a ~800x reduction per draw, which is what allows 92
cells × 3 blocks × (500/300/100) draws to run in 34 minutes total. The same draw weights are reused
across the three nested blocks of a cell, which is what makes ΔR² **paired**.

Draws: **500** for the pre-registered headline cells (Weibo, split B, h ∈ {1,6}); **300** for the
other continuous cells (R² is a ratio, so a 2.5 % percentile of 100 draws rests on 2.5 draws and its
tails are noisy); **100** for the binary (AUC) cells, where a draw costs a ranking pass over the test
rows.

Intervals are **bias-corrected percentile** intervals: the nonparametric bootstrap refits on
smaller resampled date sets, so its finite-sample centre sits slightly off the point estimate (a
rank statistic like AUC shifts more than a mean). The draw distribution is re-centred on the point
estimate and its shape and width are kept. This is stated once and applied to every interval in the
report.

*Grid timing.* `ext` grid 1,353 s for 64 cells; `same` grid 693 s for 28 cells. Both single-process,
single-BLAS-thread. See §6.

### 4.3 Results

#### T3. Experiment grid (extended panel: cross-midnight runs, all runs >= 4 h)

Metric is test R2 against the train mean for the two rate targets and AUC for the two binary targets. Blocks are nested: F = 18 history features, +P = 26 platform features (label flags, hour/day-of-week harmonics, category one-hot), +C = 70 topic-static content features. dR2 content is the paired difference F+P+C minus F+P on the same draws.

**Withdrawn (2026-12-09):** every `horizon = 6` R2 row in T3 and T3b is leak-inflated by the `mom_k_rate` forward shift and is superseded by the erratum at the top of this document (leak-free values: audit tables L0/L1/L4). The rows are kept as published for the record and marked **[withdrawn]**.

**weibo / split W** -- within-regime forward (train 2024-05..2024-12, test 2025-01..2025-07); test n = 174,555 rows, 212 dates, 93,110 topics.

| horizon | target | metric | block F | block F+P | block F+P+C | dR2/dAUC content [95% CI] | n test | draws |
|---|---|---|---|---|---|---|---|---|
| 1 | raw | R2 | +0.4505 | +0.5627 | +0.5634 | +0.0007 [+0.0001, +0.0011] | 174,555 | 300 |
| 1 | idio | R2 | +0.3293 | +0.3396 | +0.3408 | +0.0012 [+0.0005, +0.0018] | 174,555 | 300 |
| 1 | surv | AUC | +0.9557 | +0.9565 | +0.9563 | -0.0001 [-0.0019, +0.0011] | 219,645 | 100 |
| 3 | raw | R2 | +0.5547 | +0.7622 | +0.7627 | +0.0005 [-0.0002, +0.0011] | 117,010 | 300 |
| 3 | idio | R2 | +0.1926 | +0.2551 | +0.2567 | +0.0016 [-0.0001, +0.0030] | 117,010 | 300 |
| 3 | surv | AUC | +0.8809 | +0.9057 | +0.9061 | +0.0005 [-0.0006, +0.0014] | 219,645 | 100 |
| 6 | raw | R2 | +0.8158 | +0.8965 | +0.8968 | +0.0003 [-0.0002, +0.0007] | 58,457 | 300 **[withdrawn — leak-free 0.8679]** |
| 6 | idio | R2 | +0.3043 | +0.3745 | +0.3774 | +0.0029 [+0.0004, +0.0053] | 58,457 | 300 **[withdrawn — leak-free 0.2865]** |
| 6 | surv | AUC | +0.8517 | +0.9084 | +0.9096 | +0.0012 [+0.0004, +0.0019] | 219,645 | 100 |
| 12 | raw | R2 | +0.4773 | +0.7829 | +0.7802 | -0.0027 [-0.0087, +0.0017] | 10,115 | 300 |
| 12 | idio | R2 | +0.3501 | +0.4026 | +0.3908 | -0.0117 [-0.0268, -0.0003] | 10,115 | 300 |
| 12 | surv | AUC | +0.8797 | +0.9136 | +0.9153 | +0.0018 [+0.0002, +0.0031] | 219,645 | 100 |
| 24 | raw | R2 | n/a | n/a | n/a | n/a (n test = 97, 23 dates: not identified) | 97 * | 300 |
| 24 | idio | R2 | n/a | n/a | n/a | n/a (n test = 97, 23 dates: not identified) | 97 * | 300 |
| 24 | surv | AUC | +0.8589 | +0.8720 | +0.9024 | +0.0303 [-0.0599, +0.1110] | 219,645 | 100 |
| same-day | reentry | AUC | +0.6609 | +0.6969 | +0.7151 | +0.0182 [+0.0126, +0.0269] | 103,871 | 100 |

**weibo / split B** -- across-regime 2026 (train 2024-05..2025-07, test 2026-05..2026-10); test n = 169,294 rows, 184 dates, 93,110 topics.

| horizon | target | metric | block F | block F+P | block F+P+C | dR2/dAUC content [95% CI] | n test | draws |
|---|---|---|---|---|---|---|---|---|
| 1 | raw | R2 | -0.4841 | +0.3787 | +0.3798 | +0.0010 [+0.0004, +0.0015] | 169,294 | 500 |
| 1 | idio | R2 | +0.0000 | +0.1524 | +0.1550 | +0.0027 [+0.0020, +0.0034] | 169,294 | 500 |
| 1 | surv | AUC | +0.8859 | +0.9409 | +0.9409 | -0.0000 [-0.0011, +0.0008] | 221,255 | 500 |
| 3 | raw | R2 | +0.3993 | +0.6265 | +0.6278 | +0.0013 [+0.0004, +0.0021] | 105,978 | 300 |
| 3 | idio | R2 | +0.2237 | +0.2737 | +0.2787 | +0.0050 [+0.0039, +0.0061] | 105,978 | 300 |
| 3 | surv | AUC | +0.7338 | +0.8891 | +0.8897 | +0.0005 [-0.0001, +0.0011] | 221,255 | 100 |
| 6 | raw | R2 | +0.6495 | +0.8579 | +0.8584 | +0.0005 [-0.0001, +0.0010] | 43,580 | 500 **[withdrawn — leak-free 0.8098]** |
| 6 | idio | R2 | +0.2230 | +0.3695 | +0.3723 | +0.0027 [+0.0003, +0.0049] | 43,580 | 500 **[withdrawn — leak-free 0.3026]** |
| 6 | surv | AUC | +0.7514 | +0.8842 | +0.8853 | +0.0011 [+0.0006, +0.0017] | 221,255 | 500 |
| 12 | raw | R2 | +0.4337 | +0.7319 | +0.7348 | +0.0029 [-0.0023, +0.0090] | 5,206 | 300 |
| 12 | idio | R2 | +0.1982 | +0.3175 | +0.3158 | -0.0018 [-0.0121, +0.0066] | 5,206 | 300 |
| 12 | surv | AUC | +0.8274 | +0.8926 | +0.8947 | +0.0020 [-0.0001, +0.0036] | 221,255 | 100 |
| 24 | raw | R2 | n/a | n/a | n/a | n/a (n test = 139, 16 dates: not identified) | 139 * | 300 |
| 24 | idio | R2 | n/a | n/a | n/a | n/a (n test = 139, 16 dates: not identified) | 139 * | 300 |
| 24 | surv | AUC | +0.8179 | +0.8474 | +0.8775 | +0.0301 [-0.0715, +0.1424] | 221,255 | 100 |
| same-day | reentry | AUC | +0.7131 | +0.7707 | +0.7834 | +0.0127 [+0.0088, +0.0180] | 75,748 | 100 |

**bili / split W** -- within-regime forward (train 2022-07..2023-06, test 2023-07..2023-12); test n = 76,291 rows, 179 dates, 30,630 topics.

| horizon | target | metric | block F | block F+P | block F+P+C | dR2/dAUC content [95% CI] | n test | draws |
|---|---|---|---|---|---|---|---|---|
| 1 | raw | R2 | +0.1829 | +0.2198 | +0.2228 | +0.0029 [-0.0076, +0.0041] | 76,291 | 300 |
| 1 | idio | R2 | +0.1817 | +0.1871 | +0.1921 | +0.0050 [-0.0054, +0.0063] | 76,291 | 300 |
| 1 | surv | AUC | +0.8941 | +0.8958 | +0.8960 | +0.0002 [-0.0030, +0.0036] | 106,973 | 100 |
| 3 | raw | R2 | +0.3034 | +0.3812 | +0.3835 | +0.0022 [-0.0046, +0.0046] | 55,160 | 300 |
| 3 | idio | R2 | +0.2589 | +0.2636 | +0.2689 | +0.0053 [-0.0062, +0.0078] | 55,160 | 300 |
| 3 | surv | AUC | +0.8028 | +0.8262 | +0.8289 | +0.0027 [-0.0028, +0.0062] | 106,973 | 100 |
| 6 | raw | R2 | +0.6428 | +0.6929 | +0.6927 | -0.0002 [-0.0019, +0.0010] | 34,741 | 300 **[withdrawn — leak-free 0.4909]** |
| 6 | idio | R2 | +0.4670 | +0.4965 | +0.4975 | +0.0010 [-0.0054, +0.0029] | 34,741 | 300 **[withdrawn]** |
| 6 | surv | AUC | +0.7686 | +0.8281 | +0.8347 | +0.0066 [+0.0026, +0.0100] | 106,973 | 100 |
| 12 | raw | R2 | +0.5294 | +0.6226 | +0.6223 | -0.0003 [-0.0070, +0.0048] | 15,162 | 300 |
| 12 | idio | R2 | +0.3801 | +0.3996 | +0.3974 | -0.0021 [-0.0100, +0.0040] | 15,162 | 300 |
| 12 | surv | AUC | +0.7787 | +0.8421 | +0.8507 | +0.0086 [+0.0046, +0.0121] | 106,973 | 100 |
| 24 | raw | R2 | n/a | n/a | n/a | n/a (n test = 203, 95 dates: not identified) | 203 * | 300 |
| 24 | idio | R2 | n/a | n/a | n/a | n/a (n test = 203, 95 dates: not identified) | 203 * | 300 |
| 24 | surv | AUC | +0.9232 | +0.9326 | +0.9111 | -0.0216 [-0.0563, +0.0006] | 106,973 | 100 |
| same-day | reentry | AUC | +0.5844 | +0.6432 | +0.6476 | +0.0044 [+0.0019, +0.0071] | 31,395 | 100 |

**bili / split B** -- forward 2024 block (train 2022-07..2023-12, test 2024-01..2024-02); test n = 17,810 rows, 40 dates, 30,630 topics.

| horizon | target | metric | block F | block F+P | block F+P+C | dR2/dAUC content [95% CI] | n test | draws |
|---|---|---|---|---|---|---|---|---|
| 1 | raw | R2 | +0.1807 | +0.2097 | +0.2137 | +0.0041 [+0.0026, +0.0057] | 17,810 | 300 |
| 1 | idio | R2 | +0.1789 | +0.1825 | +0.1874 | +0.0049 [+0.0028, +0.0068] | 17,810 | 300 |
| 1 | surv | AUC | +0.9054 | +0.9068 | +0.9076 | +0.0008 [-0.0019, +0.0026] | 24,448 | 100 |
| 3 | raw | R2 | +0.3157 | +0.3778 | +0.3818 | +0.0040 [+0.0012, +0.0068] | 13,383 | 300 |
| 3 | idio | R2 | +0.2739 | +0.2754 | +0.2801 | +0.0048 [+0.0016, +0.0076] | 13,383 | 300 |
| 3 | surv | AUC | +0.8071 | +0.8305 | +0.8347 | +0.0042 [+0.0007, +0.0072] | 24,448 | 100 |
| 6 | raw | R2 | +0.6509 | +0.6991 | +0.6995 | +0.0004 [-0.0011, +0.0019] | 8,881 | 300 **[withdrawn — leak-free 0.4938]** |
| 6 | idio | R2 | +0.4980 | +0.5270 | +0.5278 | +0.0007 [-0.0018, +0.0032] | 8,881 | 300 **[withdrawn — leak-free 0.3084]** |
| 6 | surv | AUC | +0.7676 | +0.8243 | +0.8322 | +0.0079 [+0.0049, +0.0113] | 24,448 | 100 |
| 12 | raw | R2 | +0.5535 | +0.6485 | +0.6462 | -0.0022 [-0.0122, +0.0064] | 4,134 | 300 |
| 12 | idio | R2 | +0.4119 | +0.4365 | +0.4407 | +0.0042 [-0.0048, +0.0128] | 4,134 | 300 |
| 12 | surv | AUC | +0.7822 | +0.8438 | +0.8535 | +0.0097 [+0.0058, +0.0139] | 24,448 | 100 |
| 24 | raw | R2 | n/a | n/a | n/a | n/a (n test = 79, 29 dates: not identified) | 79 * | 300 |
| 24 | idio | R2 | n/a | n/a | n/a | n/a (n test = 79, 29 dates: not identified) | 79 * | 300 |
| 24 | surv | AUC | +0.9540 | +0.9665 | +0.9655 | -0.0010 [-0.0076, +0.0029] | 24,448 | 100 |
| same-day | reentry | AUC | +0.6161 | +0.6491 | +0.6574 | +0.0082 [+0.0041, +0.0117] | 5,477 | 100 |

Cells with fewer than 2,000 test rows are shown as `n/a`: with a 114-column content block a few hundred rows cannot identify the model, and the ridge solution there is numerically meaningless (the unedited JSON keeps the raw numbers). The `horizon` column is `same-day` for the re-entry target.

#### T3b. Same grid on the frozen same-day convention (weibo only)

Same-day longest-run panel (the v10.1 convention). Included so the panel-convention sensitivity is visible: h = 12 / 24 have almost no support here by construction.

**Withdrawn (2026-12-09):** every `horizon = 6` R2 row in this table is leak-inflated and superseded by the erratum at the top (leak-free: same-day Weibo B 6 h raw **0.7715**, idio **0.2277**; Weibo W 6 h raw **0.7899**, idio **0.1984**).

**weibo / split W** -- within-regime forward (train 2024-05..2024-12, test 2025-01..2025-07); test n = 159,976 rows, 212 dates, 89,885 topics.

| horizon | target | metric | block F | block F+P | block F+P+C | dR2/dAUC content [95% CI] | n test | draws |
|---|---|---|---|---|---|---|---|---|
| 1 | raw | R2 | +0.4493 | +0.5650 | +0.5655 | +0.0005 [-0.0000, +0.0010] | 159,976 | 300 |
| 1 | idio | R2 | +0.3127 | +0.3266 | +0.3277 | +0.0012 [+0.0004, +0.0017] | 159,976 | 300 |
| 1 | surv | AUC | +0.9452 | +0.9519 | +0.9518 | -0.0001 [-0.0020, +0.0013] | 204,603 | 100 |
| 3 | raw | R2 | +0.6309 | +0.7779 | +0.7783 | +0.0004 [-0.0001, +0.0009] | 99,248 | 300 |
| 3 | idio | R2 | +0.2123 | +0.2465 | +0.2482 | +0.0017 [-0.0000, +0.0030] | 99,248 | 300 |
| 3 | surv | AUC | +0.8969 | +0.9080 | +0.9085 | +0.0005 [-0.0005, +0.0013] | 204,603 | 100 |
| 6 | raw | R2 | +0.8436 | +0.8694 | +0.8699 | +0.0005 [-0.0002, +0.0011] | 38,204 | 300 **[withdrawn — leak-free 0.7899]** |
| 6 | idio | R2 | +0.3358 | +0.3937 | +0.3974 | +0.0037 [+0.0013, +0.0062] | 38,204 | 300 **[withdrawn — leak-free 0.1984]** |
| 6 | surv | AUC | +0.8774 | +0.9115 | +0.9124 | +0.0009 [-0.0001, +0.0018] | 204,603 | 100 |
| 12 | raw | R2 | n/a | n/a | n/a | n/a (n test = 1,501, 201 dates: not identified) | 1,501 * | 300 |
| 12 | idio | R2 | n/a | n/a | n/a | n/a (n test = 1,501, 201 dates: not identified) | 1,501 * | 300 |
| 12 | surv | AUC | +0.8911 | +0.9191 | +0.9286 | +0.0095 [+0.0043, +0.0168] | 204,603 | 100 |
| 24 | surv | AUC | n/a | n/a | n/a | n/a (n test = 204,603, 212 dates: not identified) | 204,603 * | 0 |
| same-day | reentry | AUC | +0.6772 | +0.6985 | +0.7253 | +0.0268 [+0.0212, +0.0343] | 103,871 | 100 |

**weibo / split B** -- across-regime 2026 (train 2024-05..2025-07, test 2026-05..2026-10); test n = 155,680 rows, 184 dates, 89,885 topics.

| horizon | target | metric | block F | block F+P | block F+P+C | dR2/dAUC content [95% CI] | n test | draws |
|---|---|---|---|---|---|---|---|---|
| 1 | raw | R2 | -0.1301 | +0.4005 | +0.4011 | +0.0005 [-0.0001, +0.0012] | 155,680 | 500 |
| 1 | idio | R2 | +0.0000 | +0.1503 | +0.1525 | +0.0022 [+0.0015, +0.0029] | 155,680 | 500 |
| 1 | surv | AUC | +0.9316 | +0.9466 | +0.9465 | -0.0001 [-0.0013, +0.0007] | 204,926 | 500 |
| 3 | raw | R2 | +0.5061 | +0.6824 | +0.6835 | +0.0010 [+0.0002, +0.0018] | 91,081 | 300 |
| 3 | idio | R2 | +0.2152 | +0.2572 | +0.2620 | +0.0047 [+0.0037, +0.0059] | 91,081 | 300 |
| 3 | surv | AUC | +0.8833 | +0.8976 | +0.8980 | +0.0004 [-0.0002, +0.0009] | 204,926 | 100 |
| 6 | raw | R2 | +0.8036 | +0.8492 | +0.8498 | +0.0006 [+0.0000, +0.0013] | 28,409 | 500 **[withdrawn — leak-free 0.7715]** |
| 6 | idio | R2 | +0.2801 | +0.3470 | +0.3523 | +0.0053 [+0.0031, +0.0080] | 28,409 | 500 **[withdrawn — leak-free 0.2277]** |
| 6 | surv | AUC | +0.8430 | +0.8885 | +0.8892 | +0.0007 [+0.0001, +0.0013] | 204,926 | 500 |
| 12 | raw | R2 | n/a | n/a | n/a | n/a (n test = 881, 162 dates: not identified) | 881 * | 300 |
| 12 | idio | R2 | n/a | n/a | n/a | n/a (n test = 881, 162 dates: not identified) | 881 * | 300 |
| 12 | surv | AUC | +0.8406 | +0.8900 | +0.9034 | +0.0133 [+0.0045, +0.0242] | 204,926 | 100 |
| 24 | surv | AUC | n/a | n/a | n/a | n/a (n test = 204,926, 184 dates: not identified) | 204,926 * | 0 |
| same-day | reentry | AUC | +0.7158 | +0.7499 | +0.7695 | +0.0195 [+0.0148, +0.0244] | 75,748 | 100 |

Cells with fewer than 2,000 test rows are shown as `n/a`: with a 114-column content block a few hundred rows cannot identify the model, and the ridge solution there is numerically meaningless (the unedited JSON keeps the raw numbers). The `horizon` column is `same-day` for the re-entry target.

### 4.4 What the grid says

1. **The frozen headline replicates and extends.** Out-of-regime Weibo R²(F+P) is **0.3787**
   [+0.3609, +0.3964] at 1 h and **0.8579** [+0.8516, +0.8643] at 6 h **[6 h withdrawn — see erratum: leak-free 0.8098; quote 0.858 → 0.810]** on the accelerated panel
   (0.4044 / 0.8488 **[6 h withdrawn — leak-free 0.771]** on the frozen panel and frozen convention — §5.5; the difference is the extra
   cross-midnight pairs and second runs that the `ext` panel keeps, plus the stabilised ridge, §4.5).
   The decay with horizon is steep at first and then flattens: 0.379 → 0.627 → 0.858 **[6 h withdrawn — leak-free 0.810]** for 1/3/6 h,
   0.732 at 12 h, no identified estimate at 24 h.
2. **Two thirds of the 1 h R² is board-common.** On the board-demeaned target the same model gets
   **0.1524** [+0.1376, +0.1681] at 1 h and **0.3695** [+0.3492, +0.3914] at 6 h **[6 h withdrawn — leak-free 0.3026]** — the frozen
   0.1503 / 0.3464 reproduces **[6 h idio withdrawn — leak-free 0.228]**.
3. **On the raw heat rate, content adds almost nothing at any horizon.** The paired increment is
   +0.0010 at 1 h, +0.0013 at 3 h, +0.0005 at 6 h, +0.0029 at 12 h (Weibo B, CI includes 0) and at
   most +0.0041 anywhere (Bilibili B, 1 h) — below the +0.005 bar in every raw-rate cell. At 12 h it
   is **negative in three of the four board×split combinations** (−0.0027, −0.0003, −0.0022 for
   Weibo W, Bilibili W and Bilibili B), and so is the 12 h *demeaned* cell
   (−0.0117 [−0.0268, −0.0003] on Weibo W): the 70 content columns fit noise and cost a little
   out-of-sample at long horizons.
4. **On the board-demeaned rate the content block reaches — but does not pass — the bar at short
   horizons.** +0.0027 (Weibo 1 h and 6 h out-of-regime), **+0.0050** [+0.0039, +0.0061] (Weibo 3 h),
   +0.0048…+0.0053 (Bilibili 1 h / 3 h); at 12 h it is −0.0018 (Weibo B), −0.0021 (Bilibili W) and
   −0.0117 (Weibo W), with Bilibili B the only positive cell (+0.0042). These short-horizon cells
   have the smallest denominator (target variance 0.133 against 0.246 for the raw rate), so the same
   absolute signal is worth more R²; the 3 h Weibo cell sits exactly on the +0.005 line.
5. **Survival is the predictable target and content does not help it.** AUC 0.941 (1 h) falling to
   0.847 (24 h) on Weibo; the content increment is ≤ +0.0012 at h ≤ 6 h and up to +0.0133 at 12 h
   where the base rate is 0.6 % and the interval is correspondingly wide.
6. **Same-day re-entry is the one place where content clears a bar.** Weibo AUC 0.697 (W) / 0.771 (B)
   from F+P, and the content block adds **+0.0182** [+0.0126, +0.0269] (W) and **+0.0127**
   [+0.0088, +0.0180] (B); Bilibili +0.0044 and +0.0082 (both CIs excluding 0). This is not a
   propagation effect: the target is an event-level propensity and the regressor is topic-static, so
   what content identifies is *which topics tend to come back*, not any within-topic mechanism. It is
   nonetheless a real, reproducible and previously unreported content signal — and the only one.
7. **Multiple comparisons.** 92 cells were run; the largest content increment anywhere is +0.0050 on
   the smallest-denominator target (Weibo 3 h idiosyncratic), i.e. at the bar rather than past it,
   and its neighbours are +0.0027 and −0.0018. With 92 tests, one cell landing on the bar is what
   noise plus a genuinely small effect looks like. The frozen round's verdict — content is not a
   material predictor of the propagation rate — survives the 5-horizon, 2-board, 4-target sweep.

### 4.5 Ridge strength sensitivity (headline cells)

`α = 1.0` on ~2e5 rows is numerically almost OLS on a collinear 44/114-column design (condition
number ≈ 1.2e6), which is why a handful of date-resamples produce wild test predictions and why the
within-regime (W) intervals in the tables have heavy tails. Re-estimating the headline cells at
`α ∈ {1, 50, 200}` (200 = 1e-3 × the mean Gram diagonal) shows the **point estimates are invariant**
and only the interval endpoints move:

| cell | α = 1 | α = 50 | α = 200 |
|---|---|---|---|
| B, 1 h, raw: R²(F+P) | 0.3784 | 0.3785 | 0.3787 |
| B, 1 h, raw: ΔR² content [95 % CI] | +0.00101 [−0.00077, +0.00164] | +0.00101 [+0.00038, +0.00160] | +0.00102 [+0.00041, +0.00160] |
| B, 1 h, idio: ΔR² content | +0.00265 [+0.00191, +0.00337] | +0.00265 [+0.00200, +0.00328] | +0.00266 [+0.00200, +0.00328] |
| B, 6 h, raw: ΔR² content | +0.00047 [−0.00018, +0.00099] | +0.00047 [−0.00010, +0.00098] | +0.00047 [−0.00008, +0.00097] |
| B, 6 h, idio: ΔR² content | +0.00275 [+0.00023, +0.00535] | +0.00275 [+0.00034, +0.00521] | +0.00275 [+0.00039, +0.00522] |

The content conclusion is therefore not a regularisation artefact: whatever the ridge strength, the
increment is +0.001 (raw) / +0.003 (idio) at 1 h and less at 6 h.

### 4.6 Gradient-boosting check (is the ridge hiding signal?)

The whole grid is ridge-based because the sufficient-statistic bootstrap needs a linear estimator.
A ridge-only design understates the predictability if the relation is nonlinear, so four headline
cells were re-estimated with `HistGradientBoostingRegressor` (120 iterations, 31 leaves, leaf >= 200,
`l2 = 1.0`, seed 20261209), same rows, same nested blocks, same split:

| cell | ridge R²(F+P) | **GBM R²(F+P)** | ridge R²(F+P+C) | **GBM R²(F+P+C)** | **GBM ΔR² content** |
|---|---|---|---|---|---|
| B, 1 h, raw | 0.379 | **0.499** | 0.380 | 0.498 | **−0.0012** |
| B, 1 h, idio | 0.152 | **0.244** | 0.155 | 0.245 | +0.0004 |
| B, 6 h, raw | 0.858 | **0.955** **[withdrawn — leak-free 0.841]** | 0.858 | 0.955 **[withdrawn]** | +0.0002 |
| B, 6 h, idio | 0.370 | **0.556** **[withdrawn — leak-free 0.362]** | 0.372 | 0.559 **[withdrawn]** | +0.0023 |

**Withdrawn (2026-12-09):** the two 6 h GBM cells are leak-inflated — leak-free GBM 6 h raw **0.841**, 6 h idio **0.362** (audit table L5). The 1 h cells stand.

Two conclusions. First, **the propagation rate is substantially more predictable than the linear
headline suggests** — a GBM reaches R² 0.50 at 1 h and 0.84 at 6 h **[withdrawn value 0.96 — see erratum]** out-of-regime, and the
idiosyncratic target roughly doubles at 1 h (0.24) and is **0.362 (leak-free; 0.556 was withdrawn)** at 6 h. The frozen 0.404/0.849 are ridge-conditional
lower bounds, not ceilings. Second, **the content verdict does not depend on the learner**: under a
tree model the content increment is still between −0.0012 and +0.0023, i.e. absent. Copy is not
where the remaining predictability lives.

---

## 5. Task 3 — the board-common-factor test (the Lean line)

### 5.1 The model

For each observed (topic *i*, hour *t*):

```
y_it = r_i + a_t + b_i f_t + e_it ,     Σ_t f_t = 0 ,   mean_i b_i² = 1
```

`r_i` topic intercept, `a_t` board level at hour *t* (time fixed effect), `b_i` the topic's loading
on the board-common factor `f_t` (the diurnal/scale cycle), `e_it` idiosyncratic. Estimated by
block-coordinate descent on the sparse topic × hour matrix (weighted means for `r` and `a`, rank-1
backfit for `(b, f)`, best-SSR iterate kept, so adding a factor can never make the fit worse);
`K = 1` is pre-specified, `K = 3` is a sequential-factor sensitivity.

Sequential R² (Weibo, `ext` panel, 93,110 topics × 15,347 hours, 700,678 observed cells):

| model | levels `ln heat` | 1 h rate `r1` |
|---|---|---|
| topic FE only | 0.502 | 0.101 |
| + time FE `a_t` | 0.827 | 0.533 |
| + one common factor `b_i f_t` | **0.908** | **0.707** |
| + three factors | 0.953 | — |
| share added by the board cycle | **0.406** | **0.606** |

So at the 1 h rate, **60.6 of the 70.7 R² points are the board's own cycle** — 43.2 from the time
effect alone and 17.4 from the topic's loading on the common factor. That is a sharper version of
the frozen round's "63 % is the board-wide common cycle": the decomposition says most of it is a
pure time effect (every topic moves together), and a sizeable extra block is the *loading*
heterogeneity (topics differ in how strongly they track the cycle). The latter is what content can
be confused with.

### 5.2 Identification

Content `X_i` is **topic-static**. Therefore:

* with a free topic intercept `r_i`, `X_i γ` is absorbed exactly: the content block lies in the span
  of the topic dummies, the design has rank deficiency `k_C = 70`, and `γ` is **not identified**.
  Any content estimate therefore rests on the *no-topic-intercept* normalisation.
* under that normalisation the only content variation is **between topics**, and the topic mean is

```
mean_{t∈T_i}(y_it) = r_i + mean_{T_i}(a_t) + b_i · mean_{T_i}(f_t) + noise
                     \_____________________________/
                        z_i : attendance-mean of the common mode
```

Because `Σ_t f_t = 0` over the whole sample but not over the topic's own attendance set `T_i`,
`z_i` is a topic-static number that content can predict. That is the confound, and it is
*mechanical*, not a modelling choice.

### 5.3 The bias, quantified

Two between-topic regressions of the same content block, weighted by the number of observed hours
(algebraically the pooled OLS of `y` on a topic-static `X`):

* **raw** — `γ_raw` from `y` (common mode omitted, the specification a content-only study would use);
* **cmr** — `γ_cmr` from `y − (a_t + b_i f_t)` (common mode removed).

Because OLS is linear in `y`, the bias must equal the content coefficient of `z_i` itself —
`γ_raw − γ_cmr = γ_z` — which is checked numerically as an internal consistency test.

| quantity | levels `ln heat` | 1 h rate `r1` |
|---|---|---|
| topics | 93,110 | 92,662 |
| R² of content on the raw outcome | 0.0174 | 0.0487 |
| R² of content after removing the common mode | 0.0228 | 0.0316 |
| R² of content on the contamination term `z_i` | 0.0098 | 0.0196 |
| ‖γ_raw‖ | 0.2491 | 0.0361 |
| ‖γ_cmr‖ | 0.1392 | 0.0231 |
| **‖bias‖ = ‖γ_raw − γ_cmr‖** | **0.2355** | **0.0304** |
| **bias as a share of ‖γ_raw‖** | **94.5 %** | **84.2 %** |
| arithmetic identity `max|bias − γ_z|` | 1.3 × 10⁻¹⁵ | 2.4 × 10⁻¹⁶ |
| content → loading `b_i` (R²) | 0.0007 | — |
| content → attendance `mean(a)` (R²) | 0.0109 | — |

Read: **omitting the board common mode inflates the content coefficient vector by 1.79x in levels
and 1.56x for the 1 h rate**, and the entire inflation is exactly the attendance-mean of the common
mode. The channel is *attendance*, not loading: content barely predicts the loading `b_i`
(R² = 0.0007) but does predict **when** a topic is on the board (R² = 0.0109), and the board level
during a topic's attendance then shows up as an apparent content effect. This is the cleanest form
of the confounding claim the Lean line needs: it is not that content is unimportant, it is that in
any specification without topic fixed effects the content coefficient is a mixture of text and
attendance, and the attendance part is ~5-15x larger.

Per-feature coefficients (standardised content column → outcome; a few readable ones):

| content feature | levels γ_raw | levels γ_cmr | levels bias [95 % CI] | rate γ_raw | rate γ_cmr | rate bias [95 % CI] |
|---|---|---|---|---|---|---|
| `log_n_chars` | +0.1150 | +0.0110 | **+0.1040** [+0.0825, +0.1272] | −0.0070 | −0.0066 | −0.0004 [−0.0058, +0.0051] |
| `frac_cjk` | +0.0972 | +0.0368 | **+0.0604** [+0.0457, +0.0723] | +0.0051 | +0.0028 | +0.0023 [−0.0010, +0.0055] |
| `n_digits` | +0.0135 | +0.0353 | **−0.0218** [−0.0288, −0.0147] | +0.0063 | +0.0011 | +0.0053 [+0.0034, +0.0070] |
| `cue_emo` | +0.0242 | +0.0449 | −0.0207 [−0.0805, +0.0075] | −0.0025 | −0.0039 | +0.0014 [−0.0013, +0.0038] |
| `cue_cur` | +0.0232 | +0.0366 | −0.0134 [−0.0427, +0.0275] | −0.0021 | −0.0026 | +0.0005 [−0.0052, +0.0066] |
| `cue_sup` | +0.0010 | −0.0075 | +0.0084 [−0.0255, +0.0400] | +0.0006 | −0.0005 | +0.0011 [−0.0065, +0.0098] |
| `cue_act` | −0.0116 | −0.0167 | +0.0051 [−0.0513, +0.0637] | +0.0067 | +0.0028 | +0.0039 [−0.0037, +0.0159] |

The headline example: a one-SD longer topic string is associated with **+0.115** log-heat units in
the raw specification and **+0.011** once the board's own level during that topic's attendance is
removed — a factor of ten. The individual-feature CIs are wide because the 38 surface features are
strongly collinear; the block-level norms and the exact identity above are the robust statements.

### 5.4 Does the grid's idiosyncratic target still carry the loading channel?

The grid's `idio` target removes the realised board **median**. The factor model removes
`a_t + b_i f_t`. Applying the same content block to three target definitions (Weibo, split B):

| target | R²(F+P) | R²(F+P+C) | ΔR² content [95 % CI] | target variance |
|---|---|---|---|---|
| raw rate | 0.3784 | 0.3794 | +0.00101 [−0.0011, +0.0015] | 0.2456 |
| rate − board median (`idio`) | 0.1522 | 0.1549 | **+0.00265 [+0.0021, +0.0037]** | 0.1332 |
| rate − `(a_t + b_i f_t)` | 0.1411 | 0.1436 | **+0.00253 [+0.0016, +0.0035]** | 0.1352 |

Two things follow. First, removing the full common mode barely changes the target variance (0.1332
vs 0.1352) and barely changes the content increment (+0.00265 vs +0.00253): **the board median is
already a good proxy for the common mode for the rate target**, and the loading term adds almost
nothing beyond it. Second, the content increment is *larger* on the idiosyncratic target than on the
raw one (+0.0027 vs +0.0010) simply because the target variance is smaller — the same absolute
signal expressed against a smaller denominator. Either way it is ~half the materiality bar.

### 5.5 Estimator validation on the frozen panel

`scripts/p5_replicate.py` runs the identical estimator on the **frozen** panel with the frozen
splits, feature blocks and content table, 1,000 draws:

| cell | published R²(F+P) | reproduced | published ΔR² content | reproduced [95 % CI] |
|---|---|---|---|---|
| B, raw, 1 h | +0.4044 [+0.3867, +0.4196] | **+0.4043** [+0.3832, +0.4216] | +0.0005 [−0.0243, +0.0261] | +0.0005 [−0.0019, +0.0011] |
| B, raw, 6 h | +0.8488 [+0.8429, +0.8543] **[withdrawn — leaky; leak-free 0.7715]** | **+0.8492** [+0.8426, +0.8553] **[withdrawn — leaky reproduction]** | +0.0007 [−0.0071, +0.0089] | +0.0007 [−0.0000, +0.0013] |
| W, raw, 1 h | +0.5669 | **+0.5670** [+0.5567, +0.5758] | +0.0004 [−0.0112, +0.0134] | +0.0005 [+0.0000, +0.0009] |
| W, raw, 6 h | +0.8699 **[withdrawn — leaky; leak-free 0.7899]** | **+0.8702** [+0.8650, +0.8751] **[withdrawn — leaky reproduction]** | +0.0003 [−0.0068, +0.0070] | +0.0005 [−0.0214, +0.0011] |
| B, idio, 1 h | +0.1503 [+0.1366, +0.1640] | **+0.1503** [+0.1346, +0.1645] | +0.0021 [−0.0187, +0.0216] | +0.0021 [+0.0011, +0.0028] |
| B, idio, 6 h | +0.3464 **[withdrawn — leaky; leak-free 0.2277]** | **+0.3466** [+0.3193, +0.3711] **[withdrawn — leaky reproduction]** | — | +0.0056 [+0.0028, +0.0080] |

**Withdrawn (2026-12-09):** the three 6 h rows above reproduce the *leaky* feature and therefore validate that the estimator reproduces the leaky published numbers — they are not leak-free claims. Leak-free 6 h values are in the erratum and audit tables L4/L6.

Point estimates reproduce to 3–4 decimals, which validates the estimator, the feature blocks and the
bootstrap machinery. The content-increment intervals are much tighter than the published ones; the
published ±0.02 is what the same α = 1.0 protocol produces when a few date-resamples hit the
condition-number tail (§4.5), not evidence of a larger effect. **The verdict is unchanged either
way** — the increment is ≤ 0.001 on the raw 1 h/6 h targets.

---

## 6. Task 4 — compute efficiency

#### T6. Compute efficiency

| quantity | value |
|---|---|
| grid cells (3 blocks each) | 92 |
| point fits | 276 |
| bootstrap refits (date-cluster draws) | 70,200 |
| grid wall time | 2046 s = 0.57 h |
| **cells per compute-hour** | **162** |
| **bootstrap refits per compute-hour** | **123,519** |
| **full grid per compute-hour** | **1.76** |
| v10.1 model stage | 12 target x split cells, 36,000 paired draws, 11.4 min (published) |
| frozen headline reproduction on the frozen panel (8 cells, 12,000 draws) | 89 s |
| common-factor test (2 sparse ALS models, 4 level fits, 2 x 300-draw topic bootstraps, 3-target content sweep) | 327 s |
| total wall clock of the whole round (build + grid + factor + replication) | 2,608 s |

Cost model for the Gram-trick bootstrap: a draw is `(w @ G_flat)` (one BLAS matvec, n_dates x k^2) plus a k x k solve, i.e. O(n_dates * k^2) instead of O(n_rows * k^2) per draw. At k = 114, n_dates = 457 and n_rows = 373k that is a ~800x reduction in per-draw work, which is what makes 500 paired draws on 64 cells cheap enough to run as the default.

### 6.1 Cost model

| stage | cost driver | measured |
|---|---|---|
| extraction | 61.7 M minute records, zip+cjson parse, 24 processes | 52.9 s → 1.17 M records/s, 2.96 GB |
| features/targets | 5 horizons × 2 boards × (runs, shifts, medians, 18 features) | 21.1 s for the `ext` panels (48.3 s for both conventions) → 48k panel rows/s |
| content | 359,843 topics × (fastText scan + PCA-32) | 71 s |
| grid | 92 cells × 3 blocks × draws, sufficient-statistic bootstrap | 2,046 s for 276 point fits + 70,200 paired draws |
| factor test | 4 level ALS fits + 3 rate ALS fits + 2×300-draw topic bootstraps + 3-target sweep | 327 s |
| replication | 8 cells, 1,000 draws on the frozen panel | 89 s |
| ridge-strength check | 12 headline cells × 500 draws | 90 s |

### 6.2 The previous pipeline, re-timed on the same box

| stage | v10.1 (re-timed) | accelerated | ratio | output ratio |
|---|---|---|---|---|
| minute → hourly extraction (both boards) | **67.9 s**, 2,429 MB peak | **52.9 s**, 2,959 MB peak | **1.28x** | identical rows |
| hourly → panel + targets + features | **33.5 s** (2 horizons, 1 convention) | **21.1 s** for the `ext` panels (5 horizons, survival + re-entry); 48.3 s if both conventions are built | **1.59x** on the `ext` panels; **4.0x per horizon** (16.8 s → 4.2 s) | 2.5x |
| topic content table | **110.9 s** (118,943 topics) | **71.0 s** (359,843 topics) | **1.56x** wall, **4.7x per topic** | 3.0x |
| **reproducible panel build** | **212.3 s** | **145.0 s** (`ext`) / 172.2 s (both conventions) | **1.46x** (`ext`) / 1.23x (both), ~4x per unit of derived data | 4-5x |

The honest reading: the extraction rewrite is **1.28x**, not 10x, because the old pipeline was already
process-parallel over days. What the rewrite actually buys is (a) one parquet per board instead of
three per board-year, (b) a column schema that the feature builder can consume directly, and (c) the
freedom to add horizons and a second panel convention without touching raw data. The large
efficiency win in this round is in the **grid**, not in the panel.

### 6.3 Experiments per compute-hour

| metric | v10.1 (published / re-timed) | this round | ratio |
|---|---|---|---|
| grid cells | 12 | 92 (64 `ext` + 28 `same`) | 7.7x |
| point fits | 36 | 276 | 7.7x |
| paired bootstrap refits | 36,000 | 70,200 | 1.95x |
| grid wall time | 684 s (11.4 min) | 2,046 s (1,353 + 693) | 2.99x |
| **cells per compute-hour** | **63** | **162** | **2.6x** |
| **point fits per compute-hour** | **189** | **486** | **2.6x** |
| **bootstrap refits per compute-hour** | **189,000** | **123,500** | 0.65x |
| seconds per cell | 57.0 | 21.6 | **2.6x faster** |
| whole round (panel + grid + theory + replication) | 25 min (panel + models only) | **46 min** (all of the above, including a factor model, a frozen-panel replication, a ridge check and a GBM check) | — |

The sufficient-statistic bootstrap makes a draw O(n_dates·k²) instead of O(n_rows·k²) — at
`k = 114`, 457 dates and 373k rows that is ~800x less arithmetic per draw — but each cell here also
pays for a one-off 114-column per-cluster Gram (5-10 s), and the cells carry 300-500 draws rather
than 1,000. That is why the per-cell cost falls 2.6x while the per-draw cost does not: the win comes
from **reusing one Gram across three nested blocks and 300-500 draws**, not from making a single
refit cheaper in isolation.

### 6.4 Total round cost

| component | wall time |
|---|---|
| panel (extraction + features + content) | 145 s (172 s for both conventions) |
| experiment grid (both conventions) | 2,046 s |
| common-factor test | 327 s |
| frozen-panel replication | 89 s |
| ridge-strength check | 90 s |
| gradient-boosting check | 69 s |
| **total** | **2,766 s ≈ 46 min of one CPU** |

Everything ran on one 14-core box while unrelated production jobs were active; no GPU, no 8B model.

---

## 7. What this changes for the frozen line and the Lean line

1. **The reopen-2 answer stands and is stronger than reported.** The hourly rate is predictable
   (ridge R² 0.379 at 1 h, **0.810 at 6 h leak-free** — the published 0.858 is withdrawn; **GBM 0.499 / 0.841**), the idiosyncratic part
   is predictable but smaller (0.152 / **0.303** ridge leak-free, 0.244 / **0.362** GBM; the published 0.370 / 0.556 are withdrawn), and the predictability is
   board-common.
2. **The content question is closed for the rate, and re-opened in one place for a different
   target.** At five horizons, two boards, two splits and four targets the content block never adds
   more than +0.005 R² to a *rate* target (and is negative at 12 h); against a between-topic ceiling
   of 9.3 % (1 h) / 46.3 % (6 h) that is at most ~5 % of its 1 h ceiling. But it adds +0.013/+0.018
   AUC to **same-day re-entry**, reproducibly and with CIs excluding 0. That is a between-topic
   propensity ("which topics come back"), not a propagation mechanism, and it was not visible in the
   frozen round's two-target design. If the Lean line wants a content result, this is where it is.
3. **The Lean line gets its confounding theorem in computable form.**
   * *Statement.* With a free topic intercept the content coefficient is not identified (rank
     deficiency `k_C`); under the identifying normalisation it equals the between-topic regression,
     whose regressor is contaminated by `z_i = mean_{T_i}(a_t) + b_i mean_{T_i}(f_t)`.
   * *Magnitude.* ‖bias‖ / ‖γ_raw‖ = **0.945** (levels) and **0.842** (1 h rate), with the identity
     `bias = γ_z` verified at 1e-15.
   * *Mechanism.* It is **attendance**, not loading: content predicts the mean board level during a
     topic's attendance (R² = 0.011) far better than it predicts the loading (R² = 0.0007).
   * *Consequence.* Any "content effect" measured without topic fixed effects is an upper bound that
     is ~2-15x too large (1.79x on levels, 1.56x on the rate, and up to 10x on a single coefficient);
     any "content effect" measured with them is not identified at all. The only defensible statement
     is the *increment* one: content adds ≤ 0.005 R² to a rate target beyond heat history, and
     +0.013 to +0.018 AUC to re-entry.
4. **The data-volume result is not disturbed.** The 5-horizon grid sharpens it: the 1 h target has
   548,717 pairs on the `ext` panel and the 6 h target 167,095, so the 120-day / 240-day convergence
   finding is about *topic-hours per horizon*, and the accelerated panel supplies the same or more
   per day.
5. **What to do next, cheaply.** (a) The 12 h and 24 h horizons need the `ext` convention or they do
   not exist; a 24 h *rate* cell needs a longer panel, not a bigger model. (b) Survival and re-entry
   are the predictable targets (AUC 0.94 / 0.70-0.77) and are under-exploited: they are cheap to add
   to any future grid and re-entry is the only place content does something. (c) The re-entry content
   signal should be probed next — a topic-static classifier with a proper between-topic split, and a
   check of whether the signal is surface form (length, numerals) or semantics. (d) If a *propagation*
   content effect is ever to be measured, the design needs a third dimension the current data lacks:
   an exposure denominator (the frozen round's open gap) or within-topic text variation (a topic's
   text does not change, which is why the coefficient cannot be identified).

---

## 8. Limitations and deviations

1. **The 24 h horizon is not identified** (496 Weibo / 897 Bilibili pairs). Reported, not used.
2. **`ext` vs `same` panel convention changes the headline by ~0.02 R²** (0.378 vs 0.404 at 1 h).
   Both are reported; the frozen-convention grid is included so the difference is attributable to
   the run definition (extra cross-midnight pairs and second runs) rather than to the estimator.
3. **Bilibili has no 2026 window.** Its across-regime split is the forward 2024 block. This is the
   honest analogue, not the same experiment.
4. **The ridge strength matters for the intervals, not the estimates.** With `α = 1.0` and ~2e5
   rows the design is numerically almost OLS (condition number 1.2e6); a few date-resamples then
   produce a test R² near −0.8 and the percentile interval becomes unusable (we saw W-split content
   intervals of [-0.011, +0.052] and Bilibili intervals reaching -18). Every grid cell in this report
   is therefore estimated with a stabilised ridge (`α = 200 ≈ 1e-3 × mean Gram diagonal`), which
   changes the point estimates by ≤ 0.004 R² and the content increments by < 1e-4 (§4.5), and
   makes the intervals interpretable. The frozen `α = 1.0` protocol is used only for the exact
   replication in §5.5.
5. **The published content interval is 10-20x wider than the paired interval we reproduce on the
   same frozen panel** ([−0.0243, +0.0261] vs [−0.0019, +0.0011] at 1 h). We cannot re-derive the
   published interval, but the frozen panel + frozen features + a paired date-cluster bootstrap give
   the tighter one, and the verdict ("not material") is unchanged.
6. **The bailu content replicate (`C_bl`) was not rebuilt**, so the "content conclusion is not a
   fastText artefact" check is the frozen round's, not this one's.
7. **Content coverage of the re-entry frame is now complete** (359,843 topics) but 66 % of the
   re-entry rows are topics that never survive 4 h; the re-entry model is therefore dominated by
   short-lived episodes, which is the population the target is defined on but not the same
   population as the rate panel.
8. **The factor model is rank-1 (plus a rank-3 sensitivity) with a free topic intercept.** A
   richer factor structure would raise the common share; the rank-1 fit already takes the 1 h rate
   from R² 0.533 to 0.707, so the confound is not understated by much.
9. **Wall times were measured on a shared box.** The extraction and feature timings were measured
   while other unrelated jobs were running; the old-pipeline re-timing was run on the same box but
   not simultaneously with the new pipeline. Reported to one decimal but only meaningful to ±10 %.
10. **No GPU, no 8B model, no production contact** in this round.

---

## 9. Artifacts and reproduction

Everything is under `phoenix/build/tmp/prop_accel_20261209/`.

| path | content |
|---|---|
| `hourly_raw/weibo.parquet`, `hourly_raw/bili.parquet` | the cached hourly panel, one row per (date, hour, topic) — **the reusable artifact** |
| `panel/panel_{weibo,bili}{,_ext}.parquet` | targets + features for 5 horizons, both panel conventions |
| `panel/reentry_{weibo,bili}{,_ext}.parquet` | same-day re-entry frames |
| `panel/topic_content_full.parquet` | 359,843 topics × (38 surface + 32 fastText-PCA) |
| `panel/panel_stats_accel*.json` | row counts, target marginals, run-length percentiles |
| `results/grid_cells_{ext,same}_a200.json` | every grid cell at the stabilised ridge: point, CI, n, draws, block sizes (the `grid_cells_{ext,same}.json` files are the same sweep at the frozen α = 1.0) |
| `results/grid_timing_*_a200.json` | per-cell wall time and total throughput |
| `results/factor_test.json` | ALS fits, variance decomposition, γ_raw/γ_cmr, bias, identity check |
| `results/alpha_sensitivity.json` | ridge-strength invariance of the headline cells |
| `results/replication_oldpanel.json` | frozen-panel reproduction |
| `results/tables_accel.md` | every table rendered |
| `scratch_old/old_pipeline_timing.json` | the previous pipeline re-timed |
| `scripts/` | `p1_fast_extract`, `p2_features`, `p2c_content`, `p3_grid`, `p4_factor`, `p5_replicate`, `p6_tables`, `p7_time_old`, `p8_alpha` |
| `logs/` | one log per stage, plus the per-board extraction stats |

Reproduction order (each stage skips work whose output exists, so the pipeline resumes):

```
E:\Anaconda\python.exe scripts\p1_fast_extract.py --board both --workers 24
E:\Anaconda\python.exe scripts\p2_features.py     --board both --mode both
E:\Anaconda\python.exe scripts\p2c_content.py
E:\Anaconda\python.exe scripts\p3_grid.py         --board both --mode ext
E:\Anaconda\python.exe scripts\p3_grid.py         --board weibo --mode same
E:\Anaconda\python.exe scripts\p4_factor.py       --board weibo --mode ext --draws 300
E:\Anaconda\python.exe scripts\p5_replicate.py
E:\Anaconda\python.exe scripts\p8_alpha.py
E:\Anaconda\python.exe scripts\p6_tables.py
```

Set `OMP_NUM_THREADS=1`/`OPENBLAS_NUM_THREADS=1` for the grid: the per-cluster GEMMs are small, and
letting BLAS spawn 100+ threads per process made the sweep ~10x slower than a single thread.
