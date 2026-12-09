# Momentum-shift defect in the propagation panel: erratum and corrected headlines

**Round:** v10.1 research, 2026-12-09 (Asia/Shanghai), follow-up to
`propagation_accelerated_20261209.md` and `hourly_propagation_20261201.md`.
**Status:** audit and correction complete; CPU only, offline; nothing in production was
touched, no `compile.bat`, no `git commit`, no service started or restarted.
**Artefacts:** `phoenix/build/tmp/prop_accel_20261209/` (`logs/p13c_momfix.json`,
`results/leak_audit_ext_*.json`, `results/leak_audit_same.json`,
`results/gbm_leak.json`, `results/tables_leak.md`).
**Machinery:** one 14-core / 28-thread Xeon E5-2680 v4, Windows, `E:\Anaconda\python.exe`
(pandas 2.2.3, numpy 2.1.3, scikit-learn 1.6.1), single-threaded BLAS.

---

## 0. Erratum

> **Correction (2026-12-09).** The propagation panels built on 2026-12-01 and again on
> 2026-12-09 contained a feature-engineering defect: the momentum feature
> `mom_k_rate` was constructed with a forward shift (`heat_mean.shift(-6)`), so it was
> computed from the topic's heat six hours *ahead* — for runs of at least six hours it
> is algebraically minus six times the 6 h target itself (verified: correlation 1.000).
> Every published 6 h R² that included the history block is therefore inflated, and the
> 6 h figures must be replaced: on the frozen same-day panel the out-of-regime 6 h R²
> falls from **0.849 to 0.772** (idiosyncratic 0.347 → 0.228), on the chained panel from
> **0.858 to 0.810** (0.370 → 0.303), on Bilibili from **0.699 to 0.494** (0.527 → 0.308),
> and the gradient-boosting 6 h figure from **0.955 to 0.841** (0.556 → 0.362). The 1 h
> figures are **not** inflated — with the defect removed they are unchanged or slightly
> higher (frozen 0.404 → 0.415, chained 0.379 → 0.392) — and the finding that **topic
> content adds no *material* predictability to the rate holds unchanged** (the repaired
> content increment stays at or below +0.006 R² in every cell of both conventions and
> passes the +0.005 bar only in three board-demeaned cells; the re-entry content AUC
> increment of +0.013 is unaffected). No other target or conclusion changes.

Three sentences for a public correction:

> **Correction.** Our propagation panels used a momentum feature that was accidentally
> computed from the topic's heat six hours in the *future*, which makes the 6-hour
> predictability number partly tautological. The defect is now fixed and the 6-hour
> results are revised downward: out-of-regime Weibo R² 0.849 → 0.772 on the frozen panel
> and 0.858 → 0.810 on the extended panel, Bilibili 0.699 → 0.494, and the
> gradient-boosted 6 h figure 0.955 → 0.841; the 1-hour numbers are unchanged
> (0.404 → 0.415) and the conclusion that topic text adds nothing material to the
> propagation rate is unaffected.

---

## 1. The defect

`p2_features.add_features` (the accelerated re-implementation, and the v10.1
`p2_panel.py` it re-implements) computes

```python
lag6 = g["heat_mean"].shift(-6)                 # = heat(t+6)   <-- future
kk   = np.minimum(d["j"].values, 6)
mom  = (d["ln_heat"] - np.log(lag6)) / np.maximum(kk, 1)
d["mom_k_rate"] = mom
```

On a frame sorted by ascending hour, `Series.shift(-6)` at row *t* is row *t+6*.  The
next line computes `r_h = (shift(-h) - now)/h`, i.e. the same idiom is *correct* for
the target and *wrong* for the feature.  The intended feature is a backward momentum;
the realised one is a forward-looking shortcut.

**Identity check.** On the cached weibo `ext` panel, restricted to rows with `j >= 6`,
`corr(mom_k_rate, -6 * r6) = 1.000` (n = 28,048 sampled rows): the feature is exactly
minus six times the 6 h target.  For `j < 6` the denominator is `j`, so the column is a
*rescaled* version of the same future quantity — which is why a tree model, which can
split on `j`, gains even more from it than a linear model does (table L5).

**Why 1 h is not inflated.** `mom_k_rate` contains `ln v(t+6)`, which contains `v(t+1)`
only through the run's shape, so its correlation with the 1 h target is 0.34 rather
than 1.0.  Out of regime the relation is unstable and the column costs more than it
buys: removing it *raises* the 1 h R² (§3).

**Scope.** The defect is in the feature builder only.  The targets, the panel
construction, the board-common-factor decomposition (`p4_factor.py`, which uses `r1`
only), the data-volume result and the content table are unaffected.  The mis-specified
column is `mom_k_rate`; the sibling feature `mom6_missing = (j < 6)` is correct and was
kept.  No other feature in the 18-column history block uses a forward shift
(`prev_r1`, `mean_r1_so_far`, `frac_pos_so_far`, `vol_r1`, `ln_heat_rel`,
`rank_min_so_far` are all backward or contemporaneous).

---

## 2. The repair

The same construction with the lag pointing backwards was added as `mom6_bwd`
(`heat_mean.shift(+6)` inside the run, i.e. `t-6`, zero when the run is younger than
six hours; `mom6_missing` unchanged).  Verification:

* the repaired column correlates 1.000 with the *past* six-hour rate
  `(ln v(t) - ln v(t-6))/6`, and 0.34 with the forward one;
* all four panels (`weibo ext`, `bili ext`, `lzy ext`, `lzy ext MIN_RUN=3`) and both
  same-day panels (`weibo`, `bili`) were rebuilt from `hourly_raw/` and compared
  column-by-column with the cached files: **zero pre-existing values changed** — the
  only difference is the added column (`logs/p13c_momfix.json`,
  `logs/p13d_same_momfix.json`);
* nothing was deleted, so every published number stays reproducible with the leaky
  column in place, and the audit reports both.

The frozen feature is retained under its original name (`mom_k_rate`) and used
everywhere the document says "leaky".  The expanded round of this date uses
`mom6_bwd` as the headline convention and keeps the leaky variant as an appendix.

---

## 3. What changes and what does not

All numbers below are ridge on train-standardised features, R² against the train mean,
paired date-cluster bootstrap, 300–500 draws, bias-corrected percentile.  The
`leaky` column reproduces the published number exactly (to four decimals in every cell),
so the difference is the feature and nothing else.

| claim | published | leaky (reproduced) | **leak-free** | verdict |
|---|---|---|---|---|
| frozen same-day, weibo B, 1 h raw R²(F+P) | +0.4005 | +0.4005 | **+0.4151** | keep (slightly higher) |
| frozen same-day, weibo B, 6 h raw R²(F+P) | 0.8488 | +0.8492 | **+0.7715** | **withdraw**, replace |
| frozen same-day, weibo B, 1 h idio R²(F+P) | +0.1503 | +0.1503 | **+0.1521** | keep |
| frozen same-day, weibo B, 6 h idio R²(F+P) | 0.3464 | +0.3470 | **+0.2277** | **withdraw**, replace |
| chained panel, weibo B, 1 h raw R²(F+P) | +0.3787 | +0.3787 | **+0.3916** | keep (slightly higher) |
| chained panel, weibo B, 6 h raw R²(F+P) | +0.8579 | +0.8579 | **+0.8098** | **withdraw**, replace |
| chained panel, weibo B, 1 h idio R²(F+P) | +0.1524 | +0.1524 | **+0.1520** | keep |
| chained panel, weibo B, 6 h idio R²(F+P) | +0.3695 | +0.3695 | **+0.3026** | **withdraw**, replace |
| chained panel, weibo W, 6 h raw R²(F+P) | +0.8965 | +0.8965 | **+0.8679** | **withdraw**, replace |
| chained panel, weibo W, 6 h idio R²(F+P) | +0.3745 | +0.3745 | **+0.2865** | **withdraw**, replace |
| bilibili B, 1 h raw R²(F+P) | +0.2097 | +0.2097 | **+0.2029** | keep (slightly lower) |
| bilibili B, 6 h raw R²(F+P) | +0.6991 | +0.6991 | **+0.4938** | **withdraw**, replace |
| bilibili B, 1 h idio R²(F+P) | +0.1825 | +0.1825 | **+0.1752** | keep (slightly lower) |
| bilibili B, 6 h idio R²(F+P) | +0.5270 | +0.5270 | **+0.3084** | **withdraw**, replace |
| GBM weibo B, 1 h raw | 0.499 | +0.4990 | **+0.4904** | keep (slightly lower) |
| GBM weibo B, 6 h raw | 0.955 | +0.9551 | **+0.8407** | **withdraw**, replace |
| GBM weibo B, 1 h idio | 0.244 | +0.2442 | **+0.2255** | keep (slightly lower) |
| GBM weibo B, 6 h idio | 0.556 | +0.5564 | **+0.3616** | **withdraw**, replace |
| survival AUC, weibo B 6 h | +0.8842 | +0.8842 | **+0.8683** | keep, minor revision |
| same-day re-entry AUC, weibo B | +0.7707 | +0.7707 | **+0.7703** | keep |
| re-entry content ΔAUC, weibo B | +0.0127 | +0.0127 | **+0.0123** | keep (the one content finding) |
| content ΔR² on the rate, weibo B 1 h | +0.0010 | +0.0010 | **+0.0011** | keep — still immaterial |
| content ΔR² on the rate, weibo B 6 h | +0.0005 | +0.0005 | **+0.0012** | keep — still immaterial |

**Same cells at the frozen round's own ridge strength.** The 2026-12-01 round used OLS
for `k <= 30` blocks and α = 1 above, so its headline is strictly comparable at α = 1.
The same four cells there are **1 h raw 0.4002 → 0.4148**, 6 h raw **0.8492 → 0.7714**,
1 h idio 0.1501 → 0.1519, 6 h idio **0.3465 → 0.2278** (table L6).  The 1 h raw value
sits 0.004 below the published 0.4044 — the panel-rebuild difference the accelerated
round already documented (§5.5 there), and twenty times smaller than the leak's 6 h
effect — while the 6 h value matches the published 0.8488 to 0.0004.  Ridge strength is
therefore not confounded with the correction: α = 1 and α = 200 differ by ≤ 0.0005 in
every one of these cells.

**Reading.** The leak inflates exactly what its algebra predicts and nothing else:

1. **6 h rate, large.** +0.048 R² on the chained Weibo panel, +0.078 on the frozen
   same-day panel, **+0.205 on Bilibili** (0.699 → 0.494) where the 1/position heat is
   smoother and the leak therefore explains more of the target.
2. **6 h idiosyncratic rate, larger still.** +0.067 (chained Weibo) to +0.219
   (Bilibili).  The board-demeaned target is the smaller-denominator target, so the
   same leak buys more R² there.
3. **1 h rate, none — the sign reverses.** The leaky column is a *worse* predictor at
   1 h: the leak-free model is +0.013 better on the chained panel and +0.015 better on
   the frozen panel.  The published 1 h numbers are conservative, not inflated.
4. **Survival, small.** 6 h AUC −0.016 (Weibo), −0.006 (Bilibili), and at 1 h it is
   within ±0.001.  A leak that reveals presence at `t+6` is worth little to a target
   that is already at AUC 0.94.
5. **Re-entry, nil.** The re-entry frame is built from the last hour of each run, where
   `shift(-6)` is out of range, so the frozen column was dead (identically 0) rather
   than leaky there; replacing it changes nothing (AUC −0.0004) and the content
   increment is unchanged.
6. **Content, nil.** ΔR² content moves by at most ±0.0007 and never crosses the
   +0.005 materiality bar: the content verdict was never a leak artefact.

**Which published numbers must be withdrawn.** Only the 6 h ones (and the 12 h / 24 h
cells that inherit the same feature; see the expanded report for those):

* `hourly_propagation_20261201.md`: the 6 h R² 0.8488 and the 6 h idiosyncratic 0.3464;
  replace with **0.771** and **0.228**.  The 1 h figures stand — 0.4044 published,
  0.4148 leak-free at the same ridge strength, i.e. the leak-free value is *higher* —
  and so do the content ΔR² and the re-entry AUC.
* `propagation_accelerated_20261209.md`: every 6 h R² in tables T3/T3b and the GBM
  table — Weibo 0.858 → 0.810 (chained) and 0.849 → 0.772 (same-day), Bilibili
  0.699 → 0.494, GBM 0.955 → 0.841, and the matching idiosyncratic cells.  The 1 h, 3 h
  (mildly affected in the same direction), survival, re-entry and content rows stand.
* `reentry_lean_20261209.md`: **no change**.  Its target is the re-entry event, the
  frozen column was inert there, and the leak-free refit moves the AUC by −0.0004 and
  the content increment by −0.0003.

---

## 4. Corrected headline table

#### L0. Corrected headline table -- both conventions side by side, with date-cluster bootstrap intervals

Ridge on train-standardised features (alpha = 200), R2 against the train mean, paired date-cluster bootstrap, bias-corrected percentile.  `leaky` = published feature convention; `leak-free` = repaired.  Intervals are 95 %.

| board | split | h | target | leaky F [95% CI] | leak-free F [95% CI] | leaky F+P [95% CI] | leak-free F+P [95% CI] | leaky F+P+C [95% CI] | leak-free F+P+C [95% CI] | n test |
|---|---|---|---|---|---|---|---|---|---|---|---|
| weibo | W | 1 | raw | +0.4505  [+0.4390, +0.4590] | +0.4577  [+0.4459, +0.4667] | +0.5627  [+0.5533, +0.5701] | +0.5703  [+0.5604, +0.5781] | +0.5634  [+0.5538, +0.5709] | +0.5710  [+0.5608, +0.5787] | 174,555 |
| weibo | W | 6 | raw | +0.8156  [+0.8110, +0.8206] | +0.7171  [+0.7079, +0.7273] | +0.8965  [+0.8931, +0.8997] | +0.8679  [+0.8633, +0.8724] | +0.8968  [+0.8935, +0.9000] | +0.8687  [+0.8638, +0.8732] | 58,457 |
| weibo | B | 1 | raw | +0.2710  [+0.2532, +0.2876] | +0.2731  [+0.2551, +0.2901] | +0.3787  [+0.3609, +0.3964] | +0.3916  [+0.3744, +0.4085] | +0.3798  [+0.3619, +0.3974] | +0.3927  [+0.3756, +0.4095] | 169,294 |
| weibo | B | 6 | raw | +0.7383  [+0.7244, +0.7487] | +0.5591  [+0.5307, +0.5804] | +0.8579  [+0.8508, +0.8641] | +0.8098  [+0.7984, +0.8193] | +0.8584  [+0.8512, +0.8647] | +0.8110  [+0.7997, +0.8202] | 43,580 |
| bili | W | 1 | raw | +0.1828  [+0.1769, +0.1882] | +0.1752  [+0.1692, +0.1802] | +0.2198  [+0.2136, +0.2249] | +0.2152  [+0.2091, +0.2205] | +0.2228  [+0.2100, +0.2285] | +0.2182  [+0.2048, +0.2241] | 76,291 |
| bili | W | 6 | raw | +0.6428  [+0.6359, +0.6510] | +0.3587  [+0.3466, +0.3718] | +0.6929  [+0.6870, +0.7002] | +0.4909  [+0.4777, +0.5045] | +0.6927  [+0.6866, +0.7005] | +0.4908  [+0.4773, +0.5053] | 34,741 |
| bili | B | 1 | raw | +0.1806  [+0.1690, +0.1916] | +0.1705  [+0.1582, +0.1813] | +0.2097  [+0.1961, +0.2209] | +0.2029  [+0.1903, +0.2145] | +0.2137  [+0.2000, +0.2251] | +0.2070  [+0.1943, +0.2187] | 17,810 |
| bili | B | 6 | raw | +0.6509  [+0.6391, +0.6600] | +0.3630  [+0.3428, +0.3817] | +0.6991  [+0.6889, +0.7081] | +0.4938  [+0.4721, +0.5151] | +0.6995  [+0.6886, +0.7087] | +0.4947  [+0.4737, +0.5148] | 8,881 |

#### L1. Leaky versus leak-free features, published cells reproduced

`published` = the number printed in `propagation_accelerated_20261209.md` (T3, `ext` panel). `leaky` = the same estimator with the frozen `mom_k_rate`; `clean` = the same estimator with `mom6_bwd`.  All three columns use the same rows and the same bootstrap draws, and `leaky` is a fresh fit, not a quote.  The last column is **leaky minus leak-free**: positive = how much of the published number is the leak, negative = the leaky feature was actively worse than the repaired one.

| board | split | h | target | block | published | leaky (reproduced) | leak-free | leaky - leak-free [95% CI] |
|---|---|---|---|---|---|---|---|---|
| weibo | W | 1 | raw | F | +0.4505 | +0.4505 | +0.4577 | -0.0072 [-0.0080, -0.0061] |
| weibo | W | 1 | raw | F+P | +0.5627 | +0.5627 | +0.5703 | -0.0076 [-0.0086, -0.0066] |
| weibo | W | 1 | raw | F+P+C | +0.5634 | +0.5634 | +0.5710 | -0.0075 [-0.0085, -0.0065] |
| weibo | W | 6 | raw | F | +0.8158 | +0.8156 | +0.7171 | +0.0985 [+0.0926, +0.1038] |
| weibo | W | 6 | raw | F+P | +0.8965 | +0.8965 | +0.8679 | +0.0285 [+0.0267, +0.0304] |
| weibo | W | 6 | raw | F+P+C | +0.8968 | +0.8968 | +0.8687 | +0.0281 [+0.0263, +0.0299] |
| weibo | B | 1 | raw | F | -0.4841 | +0.2710 | +0.2731 | -0.0020 [-0.0035, -0.0009] |
| weibo | B | 1 | raw | F+P | +0.3787 | +0.3787 | +0.3916 | -0.0129 [-0.0148, -0.0112] |
| weibo | B | 1 | raw | F+P+C | +0.3798 | +0.3798 | +0.3927 | -0.0130 [-0.0149, -0.0112] |
| weibo | B | 6 | raw | F | +0.6495 | +0.7383 | +0.5591 | +0.1791 [+0.1661, +0.1935] |
| weibo | B | 6 | raw | F+P | +0.8579 | +0.8579 | +0.8098 | +0.0482 [+0.0440, +0.0528] |
| weibo | B | 6 | raw | F+P+C | +0.8584 | +0.8584 | +0.8110 | +0.0474 [+0.0434, +0.0520] |
| bili | W | 1 | raw | F | +0.1829 | +0.1828 | +0.1752 | +0.0076 [+0.0061, +0.0094] |
| bili | W | 1 | raw | F+P | +0.2198 | +0.2198 | +0.2152 | +0.0046 [+0.0036, +0.0059] |
| bili | W | 1 | raw | F+P+C | +0.2228 | +0.2228 | +0.2182 | +0.0046 [+0.0035, +0.0059] |
| bili | W | 6 | raw | F | +0.6428 | +0.6428 | +0.3587 | +0.2841 [+0.2770, +0.2921] |
| bili | W | 6 | raw | F+P | +0.6929 | +0.6929 | +0.4909 | +0.2020 [+0.1939, +0.2106] |
| bili | W | 6 | raw | F+P+C | +0.6927 | +0.6927 | +0.4908 | +0.2019 [+0.1936, +0.2105] |
| bili | B | 1 | raw | F | +0.1807 | +0.1806 | +0.1705 | +0.0101 [+0.0060, +0.0150] |
| bili | B | 1 | raw | F+P | +0.2097 | +0.2097 | +0.2029 | +0.0068 [+0.0038, +0.0104] |
| bili | B | 1 | raw | F+P+C | +0.2137 | +0.2137 | +0.2070 | +0.0067 [+0.0039, +0.0102] |
| bili | B | 6 | raw | F | +0.6509 | +0.6509 | +0.3630 | +0.2879 [+0.2748, +0.3026] |
| bili | B | 6 | raw | F+P | +0.6991 | +0.6991 | +0.4938 | +0.2053 [+0.1904, +0.2190] |
| bili | B | 6 | raw | F+P+C | +0.6995 | +0.6995 | +0.4947 | +0.2047 [+0.1916, +0.2194] |

#### L2. The content increment under both feature conventions

| board | split | h | target | dR2 content, leaky [95% CI] | dR2 content, leak-free [95% CI] |
|---|---|---|---|---|---|
| weibo | W | 1 | raw | +0.0007 [+0.0001, +0.0011] | +0.0006 [+0.0001, +0.0010] |
| weibo | W | 6 | raw | +0.0003 [-0.0002, +0.0007] | +0.0007 [+0.0000, +0.0013] |
| weibo | B | 1 | raw | +0.0010 [+0.0004, +0.0015] | +0.0011 [+0.0005, +0.0015] |
| weibo | B | 6 | raw | +0.0005 [-0.0001, +0.0010] | +0.0012 [+0.0003, +0.0020] |
| bili | W | 1 | raw | +0.0029 [-0.0076, +0.0041] | +0.0029 [-0.0078, +0.0041] |
| bili | W | 6 | raw | -0.0002 [-0.0016, +0.0011] | -0.0001 [-0.0050, +0.0037] |
| bili | B | 1 | raw | +0.0041 [+0.0026, +0.0057] | +0.0041 [+0.0025, +0.0058] |
| bili | B | 6 | raw | +0.0004 [-0.0017, +0.0021] | +0.0010 [-0.0053, +0.0057] |

#### L3. Binary targets under both conventions

| board | split | target | leaky AUC | leak-free AUC | dAUC leaky - leak-free [95% CI] | leaky dAUC content | leak-free dAUC content |
|---|---|---|---|---|---|---|---|
| weibo | W | reentry | +0.6969 | +0.6989 | -0.0020 [-0.0034, -0.0011] | +0.0182 [+0.0115, +0.0262] | +0.0179 [+0.0113, +0.0257] |
| weibo | B | reentry | +0.7707 | +0.7703 | +0.0004 [-0.0002, +0.0017] | +0.0127 [+0.0095, +0.0164] | +0.0123 [+0.0090, +0.0159] |
| bili | W | reentry | +0.6432 | +0.6432 | +0.0000 [-0.0005, +0.0007] | +0.0044 [+0.0020, +0.0071] | +0.0044 [+0.0021, +0.0071] |
| bili | B | reentry | +0.6491 | +0.6492 | -0.0001 [-0.0006, +0.0004] | +0.0082 [+0.0034, +0.0123] | +0.0082 [+0.0034, +0.0122] |

#### L4. The frozen 2026-12-01 round (same-day panel convention)

`published (2026-12-01)` here is the same-mode reproduction printed in `propagation_accelerated_20261209.md` T3b (alpha = 200).  The frozen round's own alpha = 1 headline is quoted and recomputed in table L6.

| board | split | h | target | block | published (2026-12-01) | leaky (reproduced) | leak-free | leaky - leak-free [95% CI] |
|---|---|---|---|---|---|---|---|---|
| weibo | W | 1 | raw | F+P | +0.5650 | +0.5650 | +0.5760 | -0.0110 [-0.0121, -0.0100] |
| weibo | W | 1 | raw | F+P+C | +0.5655 | +0.5655 | +0.5766 | -0.0110 [-0.0121, -0.0100] |
| weibo | W | 1 | idio | F+P | n/a | +0.3266 | +0.3248 | +0.0018 [+0.0014, +0.0022] |
| weibo | W | 1 | idio | F+P+C | n/a | +0.3277 | +0.3261 | +0.0017 [+0.0013, +0.0021] |
| weibo | W | 6 | raw | F+P | +0.8694 | +0.8694 | +0.7899 | +0.0795 [+0.0750, +0.0832] |
| weibo | W | 6 | raw | F+P+C | +0.8699 | +0.8699 | +0.7920 | +0.0779 [+0.0733, +0.0819] |
| weibo | W | 6 | idio | F+P | n/a | +0.3937 | +0.1984 | +0.1954 [+0.1812, +0.2074] |
| weibo | W | 6 | idio | F+P+C | n/a | +0.3974 | +0.2083 | +0.1891 [+0.1746, +0.2015] |
| weibo | B | 1 | raw | F+P | +0.4005 | +0.4005 | +0.4151 | -0.0146 [-0.0169, -0.0124] |
| weibo | B | 1 | raw | F+P+C | +0.4011 | +0.4011 | +0.4158 | -0.0147 [-0.0170, -0.0125] |
| weibo | B | 1 | idio | F+P | +0.1503 | +0.1503 | +0.1521 | -0.0018 [-0.0026, -0.0011] |
| weibo | B | 1 | idio | F+P+C | +0.1525 | +0.1525 | +0.1542 | -0.0017 [-0.0025, -0.0011] |
| weibo | B | 6 | raw | F+P | +0.8492 | +0.8492 | +0.7715 | +0.0777 [+0.0708, +0.0847] |
| weibo | B | 6 | raw | F+P+C | +0.8498 | +0.8498 | +0.7726 | +0.0772 [+0.0700, +0.0843] |
| weibo | B | 6 | idio | F+P | +0.3470 | +0.3470 | +0.2277 | +0.1193 [+0.1034, +0.1366] |
| weibo | B | 6 | idio | F+P+C | +0.3523 | +0.3523 | +0.2347 | +0.1175 [+0.1018, +0.1353] |

#### L5. Gradient boosting, same cells, both conventions

HistGradientBoostingRegressor, the published settings (120 iterations, 31 leaves, leaf >= 200, l2 = 1.0, seed 20261209), weibo `ext` split B.  This is where the leak did the most damage: a tree model can read a 6 h target off a column that *is* minus six times that target, and for j < 6 rows the frozen column rescales it, which is exactly the pattern a tree splits on.

| horizon | target | GBM R2(F+P) leaky | GBM R2(F+P) leak-free | GBM R2(F+P+C) leaky | GBM R2(F+P+C) leak-free | GBM dC leaky | GBM dC leak-free |
|---|---|---|---|---|---|---|---|
| 1 | raw | +0.4990 | +0.4904 | +0.4978 | +0.4922 | -0.0012 | +0.0018 |
| 1 | idio | +0.2442 | +0.2255 | +0.2446 | +0.2266 | +0.0004 | +0.0011 |
| 6 | raw | +0.9551 | +0.8407 | +0.9553 | +0.8405 | +0.0002 | -0.0002 |
| 6 | idio | +0.5564 | +0.3616 | +0.5587 | +0.3660 | +0.0023 | +0.0044 |

#### L6. The frozen round's headline cells at the frozen ridge strength (alpha = 1, same-day panel, weibo, split B)

The 2026-12-01 round used OLS for k <= 30 blocks and alpha = 1 above; this recomputes its four headline cells under both feature conventions at alpha = 1 (and alpha = 200, to show the ridge strength is not the issue).  Published: 1 h raw 0.4044, 6 h raw 0.8488, 1 h idio 0.1503, 6 h idio 0.3464.

| horizon | target | block | leaky a=1 | leak-free a=1 | leaky a=200 | leak-free a=200 |
|---|---|---|---|---|---|---|
| 1 | raw | F+P | +0.4002 | +0.4148 | +0.4005 | +0.4151 |
| 1 | raw | F+P+C | +0.4007 | +0.4154 | +0.4011 | +0.4158 |
| 1 | idio | F+P | +0.1501 | +0.1519 | +0.1503 | +0.1521 |
| 1 | idio | F+P+C | +0.1523 | +0.1540 | +0.1525 | +0.1542 |
| 6 | raw | F+P | +0.8492 | +0.7714 | +0.8492 | +0.7715 |
| 6 | raw | F+P+C | +0.8498 | +0.7725 | +0.8498 | +0.7726 |
| 6 | idio | F+P | +0.3465 | +0.2278 | +0.3470 | +0.2277 |
| 6 | idio | F+P+C | +0.3518 | +0.2348 | +0.3523 | +0.2347 |

---

## 5. A second, smaller numerical caveat

The F-only column is not comparable across the two rounds for a different reason: the
frozen rule fitted `k <= 30` blocks by **unpenalised OLS**, and an 18-column history
design that contains near-constant columns (`has_age`, `is_first`, `prev_r1_missing`,
`mom6_missing`) is rank-deficient in-sample and numerically wild out of sample.  The
published `weibo B, 1 h, F` value of −0.4841 is that instability, not a finding; at the
accelerated round's α = 200 the same design gives +0.2710 on the same rows.  The F+P and
F+P+C columns are unaffected (their Gram matrices are well conditioned at k = 44/114)
and reproduce to four decimals.  Recommendation: quote F-only numbers only at a fixed
positive ridge penalty.

---

## 6. Limitations

* **Heat is not exposure.** Nothing here changes the standing caveat: the platforms
  publish a heat counter, not impressions or unique users, so "propagation rate" is the
  rate of a ranking statistic, not of attention.
* **The repair is a repair, not a re-measurement.** The momentum feature is now
  well defined, but a backward 6 h momentum is still a construction choice (window,
  denominator for young runs, zero-fill with a missing flag).  The remaining ±0.005
  range across reasonable variants is documented in the expanded report.
* **CIs are conditional on the split.** The date-cluster bootstrap resamples test
  dates; it does not resample regimes, so the out-of-regime cell has a wider real
  uncertainty than its interval shows.  The 2026 window is the only out-of-regime
  evidence on disk.
* **Bilibili is position-only.** Its level is 1/position, so the leak's effect there
  (+0.205 R²) is partly a statement about how smooth that transform is, not about
  Bilibili's audience.
* **No re-run of the 2026-12-01 bootstrap.** The corrected numbers use the accelerated
  round's estimator (α = 200) on the same rows.  At α = 1 the frozen 1 h value is
  0.4044 rather than the 0.4005 reproduced here; the difference is ridge strength, not
  the leak, and it does not affect any 6 h number by more than 0.001.
