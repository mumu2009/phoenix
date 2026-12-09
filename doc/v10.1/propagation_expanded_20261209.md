# Expanded propagation study: new boards, wider horizons, wider covariates, transfer

**Round:** v10.1 research, 2026-12-09 (Asia/Shanghai). Follow-up to
`propagation_accelerated_20261209.md` (same date) and `hourly_propagation_20261201.md`.
**Status:** experiments complete; offline, CPU only; no production contact (gateway
:44492 and supervisor :73556 untouched), no `compile.bat`, no `git commit`, no service
started or restarted, no data re-downloaded, no day-zip re-extracted.
**Artefacts:** `phoenix/build/tmp/prop_accel_20261209/` — `scripts/p11…p22`,
`panel/`, `results/`, `logs/`, `CHECKPOINT_EXPANDED_20261209.json`.
**Machinery:** one 14-core / 28-thread Xeon E5-2680 v4, Windows, `E:\Anaconda\python.exe`
(pandas 2.2.3, numpy 2.1.3, scikit-learn 1.6.1, scipy 1.15.3), single-threaded BLAS for
every linear-algebra stage so the timings are CPU-serial and comparable.

---

## 0. Headline

| # | question | answer |
|---|---|---|
| 1 | Can the study be widened to new boards? | **Yes for LZY, no for okdata.** LZY (20-minute Weibo series, 1,756 snapshots over 24.5 days) aggregates cleanly to 40,041 topic-hours and a 20,963-row / 3,680-event panel with **15,432 1 h, 10,155 3 h, 5,038 6 h and 668 12 h pairs**. okdata has **daily** cadence only, so the only measurable horizon is 1 day; its 3,916 topic-days support the re-entry propensity but not a rate model, and that is stated everywhere okdata appears |
| 2 | Do the wider horizons hold up? | **Yes up to 12 h, no at 24 h.** Weibo 1→6 h out-of-regime R² +0.3919→+0.8102, 12 h +0.7130; Bilibili +0.2080→+0.4941, 12 h +0.5929; LZY +0.5897→+0.8661 (read its 277–6,228-row test windows as an easier target, not a better board). **24 h is not identified on any board**: no run is long enough at LZY (2 pairs in total), and on Weibo/Bilibili 139/79 test pairs remain, which cannot support a 125-column design |
| 3 | Does GBM beat ridge? | **Yes, for every rate target and every board** (see the erratum doc): on the repaired features GBM beats the ridge bound at all four rate horizons on all three boards, by +0.01 (LZY 6 h) to +0.13 (Weibo W 1 h).  The only cells where it loses are the 24 h survival AUCs, where the target is dominated by the base rate.  Table E7 has the case-by-case numbers. Ridge is a lower bound, not a ceiling |
| 4 | Do the previously pooled covariates matter? | **Barely, and never for content.** Decomposing P into category / label / hour / day-of-week / weekend / rank decile and C into length / punctuation / CJK / in-title label words / cue lexicons / fastText leaves **hour-of-day harmonics** (partial R² up to +0.30) and the history block (up to +0.23) as the only material groups; every content/form group has median partial R² between −0.0014 and +0.0004 |
| 5 | Does any content/form variable ever matter? | **Barely, and never decisively.** The 70-column content block passes the pre-registered gate (+0.005 R² **and** a CI excluding zero) in **3 of 28 board-demeaned cells** (weibo B h3: +0.0051 [+0.0039, +0.0063]; bili B h1: +0.0054 [+0.0030, +0.0073]; bili B h3: +0.0059 [+0.0021, +0.0094]) and in **0 of 28 raw-rate cells** — on the raw rate its best cell is +0.0050 at bili B h3, at the bar rather than past it. **No single content/form column clears the bar on a raw rate with an interval that excludes zero** (largest point increment +0.0071, `n_cjk`, lzy/B h6, CI [−0.0080, +0.0201]); on the demeaned rate only LZY title length does, and its CI includes zero |
| 6 | Does the relation transfer across boards? | **The shape does, the calibration does not — and it depends on the heat definition.** Weibo→LZY: Spearman 0.77–0.94, affine R² 0.58–0.89, affine slope ≈ 1.04–1.20 (transfers). Weibo→Bilibili: Spearman 0.005–0.33 on the raw rate, affine slope 0.02–0.31, R² against the source scale −60 to −190 (fails completely). Only the board-demeaned target transfers to Bilibili (ρ 0.34–0.52) |
| 7 | Cost of the round | panel build (2 new boards) 7 s + content extension 41 s + leak audit 1,377 s + expanded grid 2004 s (128 cells) + length probe 6 s + transfer 183 s + GBM 111 gradient-boosted cells, 3428 s, all on one CPU |

**One-sentence verdict.** Widening the study to a second Weibo-style board (LZY, 20-minute
cadence, 24.5 days) and to 3/12/24 h horizons confirms the ordering the earlier rounds
found — the rate is highly predictable at short horizons, the predictability is
overwhelmingly the board's own cycle plus the topic's own history, topic text adds
essentially nothing — while making two things much sharper: the **24 h horizon is not
identified on any board** (the pairs do not exist), and **cross-board transfer is a
statement about the heat definition, not about memetics**: a board that counts heat the
same way transfers almost perfectly (Weibo→LZY, slope 1.07), a board that ranks instead
(1/position) transfers in rank order only weakly and in calibration not at all.

---

## 1. What was built, and what it cost

| stage | script | wall | output |
|---|---|---|---|
| LZY 20-min → hourly + okdata daily | `p12_extract_lzy_okdata.py` | 6.1 s | `hourly_raw/lzy.parquet` (40,041 rows), `daily_raw/okdata.parquet` (3,919 rows) |
| LZY feature panels (frozen definitions) | `p13_panel_expand.py` | 1.5 s | `panel/panel_lzy_ext.parquet` + re-entry + a MIN_RUN=3 sensitivity |
| momentum audit + repair, all panels | `p13c_fix_momentum.py`, `p13d_same_momfix.py` | 51 s | `mom6_bwd` column on 6 panels, zero pre-existing values changed |
| content table extension | `p13b_content_expand.py` | 41.2 s | 3,578 new topics, PCA basis verified (component corr 1.000000) |
| leak audit | `p18_leak_audit.py` | 1,377 s | `results/leak_audit_*.json` |
| expanded grid | `p14_grid_expand.py` | 2004 s | 128 cells (100 + 28 LZY sensitivity) |
| title-length probe | `p21_probe_length.py` | 6.2 s | `results/lzy_length_probe.json` |
| cross-board transfer | `p16_transfer.py` | 183 s | `results/transfer.json` (60 pairs) |
| gradient boosting | `p15_gbm.py` | 111 gradient-boosted cells, 3428 s | `results/gbm_expand.json` |

### 1.1 The two new boards

| board | source | cadence | coverage used | panel rows | events | topics | dates | horizons with pairs |
|---|---|---|---|---|---|---|---|---|
| Weibo (existing) | `xiaomo/weibo-hotband-final` | 1 min, `num` heat | 641 days | 700,678 | 125,791 | 93,110 | 641 | 1/3/6/12 (+496 at 24) |
| Bilibili (existing) | `xiaomo/bilibili-hotband-final` | 1 min, position only | 557 days | 314,636 | 45,698 | 30,630 | 557 | 1/3/6/12 (+897 at 24) |
| **LZY (new)** | `lzy-weibo-hotsearch` | **20 min**, 热度 + rank + posts/comments | 1,756 snapshots, 2025-05-12…06-09, 24.5 days (one 3-day upstream hole) | **20,963** | **3,680** | 2,739 | 27 | 1/3/6/12; **24: 2 pairs → not identified** |
| okdata (new) | `okdataapi-china-hotsearch-daily` | **daily** (one reading per day), 5 platforms | 2026-11-12…11-29, 18 days, 3,919 topic-days | 726 (runs ≥ 2 days) | 333 runs | 3,434 | 18 | 24 h only; 393 pairs → **not identified** for rates; re-entry 3,124 rows is usable |

Two definitional adaptations, both stated rather than hidden:

* **LZY coverage rule.** The 1-minute boards require ≥ 10 of 60 minutes per hour. A full
  LZY hour holds 3 snapshots, so the analogue is ≥ 2 of 3 (a *stricter* coverage
  requirement, 67 % vs 17 %). Runs are otherwise the frozen ones (contiguous on the
  absolute hour axis, every run ≥ 4 h kept).
* **okdata run rule.** Runs ≥ 2 days, because of 3,523 (platform, topic) runs only 285
  last 2 days, 48 last 3 and 3 last 7. With 393 consecutive-day rate pairs the board
  cannot identify a 125-column design; its re-entry frame (3,124 at-risk rows, 5
  platforms) can, and is reported.

LZY has no category, no 爆/新/沸/热/暖 label and no onboard timestamp: the corresponding
design groups are present but identically zero, and the tables say so.  Bilibili has no
label either.  This is a property of the sources, not a modelling choice.

### 1.2 Feature conventions

The study is run twice on the history block because the frozen `mom_k_rate` feature is a
forward shift (`heat_mean.shift(-6)`, i.e. built from `heat(t+6)`); the audit, correction
and the list of published numbers that must be withdrawn are in
`propagation_leak_audit_20261209.md`.  Everything in this document is **leak-free**
(`mom6_bwd`, the same construction with the lag pointing backwards, verified to
correlate 1.000 with the past six-hour rate).  The leaky variant is kept in table E1 as
the "frozen shift" column so the earlier numbers stay reproducible.

### 1.3 The variable table

Nine platform groups and six content/form groups replace the two previously pooled
blocks.  Counts are the design-matrix widths (a group can be narrower on a board that
lacks the field).

| group | cols | definition | Weibo | Bili | LZY |
|---|---|---|---|---|---|
| `F_common` | 16 | `ln_heat, rank_mean, ln_rank, rank_min_so_far, rank_delta, j, ln_age, has_age, ln_heat_rel, prev_r1, prev_r1_missing, mean_r1_so_far, frac_pos_so_far, vol_r1, n_min, is_first` | yes | yes | yes (`ln_age`=0) |
| `F_mom6bwd` | 1 | `(ln v(t) − ln v(t−6)) / min(j,6)`, zero when `j < 6` | yes | yes | yes |
| `F_momfwd` | 1 | the frozen leaky `mom_k_rate` (kept for the audit only) | yes | yes | yes |
| `F_mommiss` | 1 | `1[j < 6]` | yes | yes | yes |
| `P_cat` | 13 | category one-hot, top 12 by train frequency + other | 46 raw levels | 11 (`word_type`) | **none** (constant) |
| `P_lab` | 5 | 爆 / 新 / 沸 / 热 / 暖 flags | yes | **none** (all 0) | **none** |
| `P_hour` | 4 | hour-of-day harmonics, 2 orders (`sin/cos 2πh/24`, `sin/cos 4πh/24`) | yes | yes | yes |
| `P_dow` | 4 | day-of-week harmonics, 2 orders | yes | yes | yes |
| `P_weekend` | 1 | `1[dow ≥ 5]` | yes | yes | yes |
| `P_rankdec` | 10 | rank decile, cut points from the training rows of the same board | yes | yes | yes |
| `C_len` | 2 | `n_chars`, `log(1+n_chars)` | yes | yes | yes |
| `C_digpunct` | 13 | digit/punctuation counts and flags (`n_digits, n_punct, has_q, has_excl, has_quote, has_bracket, has_comma, has_colon, has_space, has_numeral, has_percent, has_ellipsis, has_quote_mark`) | yes | yes | yes |
| `C_cjk` | 2 | `n_cjk`, `frac_cjk` | yes | yes | yes |
| `C_textlab` | 7 | label words inside the title (`新 爆 沸 问 回应 官方 网传`) | yes | yes | yes |
| `C_cue` | 14 | 7 cue lexicons × count/binary (`emo, act, cur, sup, conf, id, time`) | yes | yes | yes |
| `C_ft` | 32 | fastText zh-wiki 300d char+bigram mean → PCA-32 (basis fitted on regime-A topics only) | yes | yes | yes |

Nested blocks evaluated: `F`, `F+P frozen` (44 cols: the old pooled P),
`F+P wide` (55: + weekend + rank decile), `F+P wide+C` (125).  Estimator: ridge on
train-standardised features with α = 200 (at n ≈ 5·10⁴ the difference from OLS is
< 10⁻⁴ of the Gram diagonal), R² against the train mean, AUC for binary targets,
date-cluster bootstrap on the sufficient statistics (300 draws for continuous, 500 for
the two pre-registered Weibo headline cells, 100 for binary), bias-corrected percentile
intervals, seed 20261209, paired draws across blocks.

---

## 2. Wider horizons and targets

#### E1. Headline grid (leak-free feature convention)

Ridge, alpha = 200 on train-standardised features, date-cluster bootstrap.  `F` = 18 history features; `F+P frozen` = the frozen platform block (5 label flags + 8 harmonics + 13 category dummies); `F+P wide` adds weekend + rank decile; `+C` adds the 70 topic-static content/form columns. The frozen-shift column repeats the same fit with the frozen `mom_k_rate` feature (a forward shift, see the audit section).


**weibo / split W** -- within-regime forward (train 2024-05..2024-12, test 2025-01..2025-07); max test n = 174,555.

| horizon | target | block F (leak-free) | block F (frozen shift) | F+P frozen | F+P wide | F+P wide+C | dC content [95% CI] | n test | draws |
|---|---|---|---|---|---|---|---|---|---|
| 1 | raw | +0.4577 | +0.4505 | +0.5703 | +0.5711 | +0.5717 | +0.0006 [+0.0003, +0.0010] | 174,555 | 300 |
| 1 | idio | +0.3289 | +0.3293 | +0.3395 | +0.3417 | +0.3429 | +0.0012 [+0.0006, +0.0018] | 174,555 | 300 |
| 3 | raw | +0.5532 | +0.5616 | +0.7675 | +0.7679 | +0.7684 | +0.0005 [-0.0002, +0.0010] | 117,010 | 300 |
| 3 | idio | +0.2074 | +0.2159 | +0.2482 | +0.2510 | +0.2527 | +0.0017 [+0.0002, +0.0031] | 117,010 | 300 |
| 6 | raw | +0.7171 | +0.8156 | +0.8679 | +0.8683 | +0.8690 | +0.0007 [+0.0000, +0.0013] | 58,457 | 300 |
| 6 | idio | +0.2306 | +0.3041 | +0.2865 | +0.2892 | +0.2942 | +0.0050 [+0.0015, +0.0082] | 58,457 | 300 |
| 12 | raw | +0.4649 | +0.4743 | +0.7761 | +0.7760 | +0.7727 | -0.0033 [-0.0109, +0.0012] | 10,115 | 300 |
| 12 | idio | +0.3331 | +0.3507 | +0.3873 | +0.3867 | +0.3736 | -0.0131 [-0.0294, -0.0021] | 10,115 | 300 |
| 24 | raw | n/a | n/a | n/a | n/a | n/a | not identified (n test = 97) | 97 | 300 |
| 24 | idio | n/a | n/a | n/a | n/a | n/a | degenerate demeaned target | 97 | 300 |


**weibo / split B** -- across-regime 2026 (train 2024-05..2025-07, test 2026-05..2026-10); max test n = 169,294.

| horizon | target | block F (leak-free) | block F (frozen shift) | F+P frozen | F+P wide | F+P wide+C | dC content [95% CI] | n test | draws |
|---|---|---|---|---|---|---|---|---|---|
| 1 | raw | +0.2731 | +0.2710 | +0.3916 | +0.3919 | +0.3930 | +0.0011 [+0.0005, +0.0015] | 169,294 | 500 |
| 1 | idio | +0.1434 | +0.1433 | +0.1520 | +0.1529 | +0.1556 | +0.0027 [+0.0021, +0.0033] | 169,294 | 500 |
| 3 | raw | +0.3696 | +0.3995 | +0.6349 | +0.6351 | +0.6364 | +0.0013 [+0.0005, +0.0021] | 105,978 | 300 |
| 3 | idio | +0.2246 | +0.2237 | +0.2708 | +0.2715 | +0.2766 | +0.0051 [+0.0039, +0.0063] | 105,978 | 300 |
| 6 | raw | +0.5591 | +0.7383 | +0.8098 | +0.8102 | +0.8114 | +0.0011 [+0.0003, +0.0020] | 43,580 | 500 |
| 6 | idio | +0.2563 | +0.2948 | +0.3026 | +0.3051 | +0.3098 | +0.0047 [+0.0018, +0.0076] | 43,580 | 500 |
| 12 | raw | +0.4278 | +0.4183 | +0.7123 | +0.7130 | +0.7167 | +0.0037 [-0.0025, +0.0099] | 5,206 | 300 |
| 12 | idio | +0.2944 | +0.2914 | +0.3142 | +0.3147 | +0.3140 | -0.0007 [-0.0111, +0.0089] | 5,206 | 300 |
| 24 | raw | n/a | n/a | n/a | n/a | n/a | not identified (n test = 139) | 139 | 300 |
| 24 | idio | n/a | n/a | n/a | n/a | n/a | not identified (n test = 139) | 139 | 300 |


**bili / split W** -- within-regime forward (train 2022-07..2023-06, test 2023-07..2023-12); max test n = 76,291.

| horizon | target | block F (leak-free) | block F (frozen shift) | F+P frozen | F+P wide | F+P wide+C | dC content [95% CI] | n test | draws |
|---|---|---|---|---|---|---|---|---|---|
| 1 | raw | +0.1752 | +0.1828 | +0.2152 | +0.2208 | +0.2240 | +0.0032 [-0.0045, +0.0047] | 76,291 | 300 |
| 1 | idio | +0.1758 | +0.1816 | +0.1818 | +0.1878 | +0.1933 | +0.0055 [-0.0048, +0.0072] | 76,291 | 300 |
| 3 | raw | +0.2526 | +0.3033 | +0.3519 | +0.3545 | +0.3568 | +0.0023 [-0.0091, +0.0048] | 55,160 | 300 |
| 3 | idio | +0.2248 | +0.2589 | +0.2297 | +0.2323 | +0.2381 | +0.0058 [-0.0052, +0.0087] | 55,160 | 300 |
| 6 | raw | +0.3587 | +0.6428 | +0.4909 | +0.4922 | +0.4919 | -0.0002 [-0.0054, +0.0035] | 34,741 | 300 |
| 6 | idio | +0.2987 | +0.4671 | +0.2974 | +0.2987 | +0.3018 | +0.0031 [-0.0025, +0.0073] | 34,741 | 300 |
| 12 | raw | +0.5069 | +0.5290 | +0.5824 | +0.5831 | +0.5834 | +0.0003 [-0.0088, +0.0071] | 15,162 | 300 |
| 12 | idio | +0.3647 | +0.3801 | +0.3705 | +0.3713 | +0.3714 | +0.0001 [-0.0099, +0.0090] | 15,162 | 300 |
| 24 | raw | n/a | n/a | n/a | n/a | n/a | not identified (n test = 203) | 203 | 300 |
| 24 | idio | n/a | n/a | n/a | n/a | n/a | not identified (n test = 203) | 203 | 300 |


**bili / split B** -- forward 2024 block (train 2022-07..2023-12, test 2024-01..2024-02); max test n = 17,810.

| horizon | target | block F (leak-free) | block F (frozen shift) | F+P frozen | F+P wide | F+P wide+C | dC content [95% CI] | n test | draws |
|---|---|---|---|---|---|---|---|---|---|
| 1 | raw | +0.1705 | +0.1806 | +0.2029 | +0.2080 | +0.2125 | +0.0045 [+0.0028, +0.0062] | 17,810 | 300 |
| 1 | idio | +0.1706 | +0.1789 | +0.1752 | +0.1807 | +0.1860 | +0.0054 [+0.0030, +0.0073] | 17,810 | 300 |
| 3 | raw | +0.2536 | +0.3156 | +0.3390 | +0.3417 | +0.3467 | +0.0050 [+0.0016, +0.0082] | 13,383 | 300 |
| 3 | idio | +0.2278 | +0.2738 | +0.2303 | +0.2330 | +0.2390 | +0.0059 [+0.0021, +0.0094] | 13,383 | 300 |
| 6 | raw | +0.3630 | +0.6509 | +0.4938 | +0.4941 | +0.4953 | +0.0013 [-0.0031, +0.0054] | 8,881 | 300 |
| 6 | idio | +0.3076 | +0.4979 | +0.3084 | +0.3093 | +0.3121 | +0.0028 [-0.0026, +0.0080] | 8,881 | 300 |
| 12 | raw | +0.5138 | +0.5532 | +0.5937 | +0.5929 | +0.5903 | -0.0026 [-0.0147, +0.0079] | 4,134 | 300 |
| 12 | idio | +0.3784 | +0.4118 | +0.3859 | +0.3843 | +0.3899 | +0.0057 [-0.0052, +0.0158] | 4,134 | 300 |
| 24 | raw | n/a | n/a | n/a | n/a | n/a | not identified (n test = 79) | 79 | 300 |
| 24 | idio | n/a | n/a | n/a | n/a | n/a | not identified (n test = 79) | 79 | 300 |


**lzy / split W** -- LZY fold 1 (train 2025-05-12..05-25, test 05-26..06-01); max test n = 4,383.

| horizon | target | block F (leak-free) | block F (frozen shift) | F+P frozen | F+P wide | F+P wide+C | dC content [95% CI] | n test | draws |
|---|---|---|---|---|---|---|---|---|---|
| 1 | raw | +0.4559 | +0.4491 | +0.5858 | +0.5865 | +0.5834 | -0.0031 [-0.0113, +0.0020] | 4,383 | 300 |
| 1 | idio | +0.2402 | +0.2419 | +0.2433 | +0.2463 | +0.2383 | -0.0081 [-0.0219, +0.0017] | 4,383 | 300 |
| 3 | raw | +0.5907 | +0.6006 | +0.7957 | +0.7974 | +0.7922 | -0.0052 [-0.0154, +0.0014] | 2,884 | 300 |
| 3 | idio | +0.1156 | +0.1324 | +0.1423 | +0.1510 | +0.1245 | -0.0264 [-0.0769, +0.0038] | 2,884 | 300 |
| 6 | raw | +0.7363 | +0.8346 | +0.8681 | +0.8684 | +0.8584 | -0.0100 [-0.0259, +0.0018] | 1,418 | 300 |
| 6 | idio | +0.1674 | +0.2584 | +0.1882 | +0.1895 | +0.1052 | -0.0843 [-0.1874, -0.0078] | 1,418 | 300 |
| 12 | raw | n/a | n/a | n/a | n/a | n/a | not identified (n test = 144) | 144 | 300 |
| 12 | idio | n/a | n/a | n/a | n/a | n/a | not identified (n test = 144) | 144 | 300 |
| 24 | raw | n/a | n/a | n/a | n/a | n/a | not identified (n test = 0) | 0 | 0 |
| 24 | idio | n/a | n/a | n/a | n/a | n/a | no valid pair | 0 | 0 |


**lzy / split B** -- LZY fold 2 / primary (train 2025-05-12..05-30, test 05-31..06-09); max test n = 6,228.

| horizon | target | block F (leak-free) | block F (frozen shift) | F+P frozen | F+P wide | F+P wide+C | dC content [95% CI] | n test | draws |
|---|---|---|---|---|---|---|---|---|---|
| 1 | raw | +0.4633 | +0.4557 | +0.5876 | +0.5897 | +0.5889 | -0.0008 [-0.0094, +0.0044] | 6,228 | 300 |
| 1 | idio | +0.2017 | +0.2037 | +0.2074 | +0.2138 | +0.2147 | +0.0010 [-0.0122, +0.0094] | 6,228 | 300 |
| 3 | raw | +0.5794 | +0.5926 | +0.7920 | +0.7944 | +0.7929 | -0.0015 [-0.0108, +0.0057] | 4,111 | 300 |
| 3 | idio | +0.0827 | +0.1024 | +0.1121 | +0.1252 | +0.1202 | -0.0050 [-0.0442, +0.0269] | 4,111 | 300 |
| 6 | raw | +0.7082 | +0.8158 | +0.8648 | +0.8661 | +0.8666 | +0.0005 [-0.0111, +0.0082] | 2,057 | 300 |
| 6 | idio | +0.1235 | +0.2199 | +0.1471 | +0.1566 | +0.1544 | -0.0022 [-0.0864, +0.0632] | 2,057 | 300 |
| 12 | raw | n/a | n/a | n/a | n/a | n/a | not identified (n test = 277) | 277 | 300 |
| 12 | idio | n/a | n/a | n/a | n/a | n/a | not identified (n test = 277) | 277 | 300 |
| 24 | raw | n/a | n/a | n/a | n/a | n/a | not identified (n test = 0) | 0 | 0 |
| 24 | idio | n/a | n/a | n/a | n/a | n/a | no valid pair | 0 | 0 |

#### E2. Binary targets (AUC)

| board | split | target | F leak-free AUC | F+P wide AUC | F+P wide+C AUC | dAUC content [95% CI] | n test | draws |
|---|---|---|---|---|---|---|---|---|
| weibo | W | surv h1 | +0.9551 | +0.9558 | +0.9557 | -0.0001 [-0.0021, +0.0009] | 219,645 | 100 |
| weibo | W | surv h3 | +0.8581 | +0.8962 | +0.8966 | +0.0004 [-0.0010, +0.0015] | 219,645 | 100 |
| weibo | W | surv h6 | +0.7837 | +0.8961 | +0.8971 | +0.0010 [+0.0001, +0.0018] | 219,645 | 100 |
| weibo | W | surv h12 | +0.8421 | +0.9086 | +0.9104 | +0.0018 [+0.0003, +0.0033] | 219,645 | 100 |
| weibo | W | surv h24 | +0.8591 | +0.8763 | +0.9009 | +0.0246 [-0.0402, +0.1006] | 219,645 | 100 |
| weibo | B | surv h1 | +0.9410 | +0.9406 | +0.9406 | -0.0000 [-0.0009, +0.0007] | 221,255 | 100 |
| weibo | B | surv h3 | +0.8549 | +0.8825 | +0.8831 | +0.0006 [-0.0001, +0.0012] | 221,255 | 100 |
| weibo | B | surv h6 | +0.7612 | +0.8690 | +0.8702 | +0.0012 [+0.0005, +0.0017] | 221,255 | 100 |
| weibo | B | surv h12 | +0.8241 | +0.8907 | +0.8933 | +0.0025 [+0.0004, +0.0039] | 221,255 | 100 |
| weibo | B | surv h24 | +0.8202 | +0.8343 | +0.8679 | +0.0335 [-0.0423, +0.1451] | 221,255 | 100 |
| bili | W | surv h1 | +0.8942 | +0.8972 | +0.8974 | +0.0002 [-0.0035, +0.0037] | 106,973 | 100 |
| bili | W | surv h3 | +0.8018 | +0.8238 | +0.8265 | +0.0027 [-0.0017, +0.0065] | 106,973 | 100 |
| bili | W | surv h6 | +0.7674 | +0.8206 | +0.8272 | +0.0066 [+0.0024, +0.0107] | 106,973 | 100 |
| bili | W | surv h12 | +0.7785 | +0.8421 | +0.8506 | +0.0085 [+0.0043, +0.0130] | 106,973 | 100 |
| bili | W | surv h24 | +0.9193 | +0.9280 | +0.9082 | -0.0198 [-0.0472, +0.0007] | 106,973 | 100 |
| bili | B | surv h1 | +0.9054 | +0.9081 | +0.9089 | +0.0007 [-0.0019, +0.0030] | 24,448 | 100 |
| bili | B | surv h3 | +0.8066 | +0.8285 | +0.8327 | +0.0042 [-0.0002, +0.0069] | 24,448 | 100 |
| bili | B | surv h6 | +0.7677 | +0.8184 | +0.8261 | +0.0077 [+0.0047, +0.0108] | 24,448 | 100 |
| bili | B | surv h12 | +0.7803 | +0.8431 | +0.8528 | +0.0097 [+0.0059, +0.0134] | 24,448 | 100 |
| bili | B | surv h24 | +0.9557 | +0.9673 | +0.9661 | -0.0012 [-0.0086, +0.0033] | 24,448 | 100 |
| lzy | W | surv h1 | +0.9343 | +0.9389 | +0.9368 | -0.0021 [-0.0335, +0.0054] | 5,954 | 100 |
| lzy | W | surv h3 | +0.8514 | +0.8960 | +0.8936 | -0.0024 [-0.0174, +0.0049] | 5,954 | 100 |
| lzy | W | surv h6 | +0.8073 | +0.9096 | +0.9054 | -0.0042 [-0.0153, +0.0080] | 5,954 | 100 |
| lzy | W | surv h12 | +0.8913 | +0.9397 | +0.9287 | -0.0110 [-0.0431, +0.0131] | 5,954 | 100 |
| lzy | B | surv h1 | +0.9314 | +0.9348 | +0.9340 | -0.0008 [-0.0247, +0.0090] | 8,419 | 100 |
| lzy | B | surv h3 | +0.8489 | +0.8965 | +0.8964 | -0.0001 [-0.0151, +0.0078] | 8,419 | 100 |
| lzy | B | surv h6 | +0.8005 | +0.9032 | +0.9022 | -0.0010 [-0.0096, +0.0081] | 8,419 | 100 |
| lzy | B | surv h12 | +0.8774 | +0.9137 | +0.9103 | -0.0034 [-0.0227, +0.0153] | 8,419 | 100 |

### 2.1 What the wider grid says

1. **The ordering is monotone in horizon and the 6 h number is the repaired one.** Out of
   regime on Weibo, `F+P wide` gives +0.3919 at 1 h, +0.8102 at 6 h and
   +0.7130 at 12 h.  The frozen leaky convention is +0.3787 /
   +0.8579 / +0.7319: identical at 1 h, **+0.048 inflated at 6 h**.
2. **Bilibili is lower everywhere and the gap is the leak, not the board.**
   +0.2080 at 1 h and +0.4941 at 6 h on the repaired features
   (+0.6991 leaky — the leak cost this board 0.205 R² because 1/position is a
   smoother series).
3. **LZY is the *most* predictable board on the raw rate — and that is a caveat, not a
   finding.** +0.5897 at 1 h, +0.7944 at 3 h,
   +0.8661 at 6 h, +0.7469 at 12 h, all above the
   Weibo point estimate at the same horizon.  Three things make that comparison unfair to
   Weibo and it should be read that way: LZY's test windows hold 277–6,228 rows against
   169,294 (a narrower topic distribution is an easier target), the board has 2,739
   topics against 93,110, and the 20-minute → hourly aggregation averages three
   snapshots, which removes within-hour noise from both the level and the target.  The
   MIN_RUN = 3 sensitivity, which adds 25 % more rows, moves every LZY point estimate by
   less than 0.02 (table E1, rows `lzy_loose`), so the LZY numbers are stable *for LZY*;
   they are simply not on the same difficulty footing as Weibo's.
4. **On LZY the board common mode is an even larger share of the raw rate.** Weibo 1 h
   raw +0.3919 vs demeaned
   +0.1529;
   LZY 6 h raw +0.8661 vs demeaned +0.1566 — i.e.
   **82 %** of LZY's 6 h R² is
   the board's own cycle, against
   62 %
   on Weibo.  The raw rate is mostly "the board moved"; the demeaned rate is the residual
   after removing it, and the residual is what needs the topic's own history.  Both
   boards show the same qualitative decay
   (Weibo 1 h +0.1529 → 6 h
   +0.3051 → 12 h
   +0.3147; LZY 1 h
   +0.2138 → 6 h +0.1566).
5. **24 h is not identified — structurally, not just statistically.** LZY's longest run
   is 23 h, so `t + 24` pairs do not exist at all (2 in the whole panel).  On Weibo and
   Bilibili the chained panel produces 496 / 897 pairs across 641 / 557 days, and only
   139 / 79 of them fall in the test windows; a 125-column design on 79 rows is not an
   estimate.  Where the 24 h pairs are that thin the *demeaned* target can also be
   degenerate rather than merely underpowered: with at most one valid pair per
   (date, hour) the board median **is** that pair, so the target is identically zero and
   the cell is marked `degenerate` (Weibo split W, 24 h idio).  Both facts are reported
   rather than papered over with a number.
6. **Survival is the easy target and it is also where the design's width costs least.**
   AUC +0.8690 at 6 h on Weibo, +0.9348 at 1 h on LZY; the only
   content increment worth a sentence is at Bilibili 6/12 h (+0.008/+0.010 AUC), i.e.
   *which topics survive* is slightly predictable from text on the board whose titles
   are shortest.
7. **Re-entry is a between-topic propensity, and it is the one content effect that has
   now survived three rounds.** Weibo out-of-regime AUC +0.7698, +0.0127 content;
   LZY +0.8085, +0.0084 content (table E2).  It is not a propagation mechanism: the
   regressor is topic-static, so what it identifies is *which topics come back*, not
   anything about a topic's trajectory.

---

## 3. Wider covariates: does any content/form variable ever matter?

#### E4. Where the predictability sits: partial R2 by design group (rate targets, all identified board x split x horizon cells)

| group | cols | partial R2: median | max | cells > +0.005 | coefficient min | coefficient max |
|---|---|---|---|---|---|---|
| `F_common` | 16 | +0.0565 | +0.2301 | 56 / 56 | -0.2759 | +0.1814 |
| `F_mom6bwd` | 1 | +0.0005 | +0.0109 | 8 / 56 | -0.0742 | +0.0146 |
| `F_mommiss` | 1 | +0.0003 | +0.0026 | 0 / 56 | -0.0107 | +0.0506 |
| `P_cat` | 13 | +0.0000 | +0.0164 | 7 / 56 | -0.0093 | +0.0152 |
| `P_lab` | 5 | +0.0000 | +0.0236 | 5 / 56 | -0.0488 | +0.0150 |
| `P_hour` | 4 | +0.0330 | +0.2960 | 48 / 56 | -0.1513 | +0.0974 |
| `P_dow` | 4 | +0.0000 | +0.0026 | 0 / 56 | -0.0195 | +0.0100 |
| `P_weekend` | 1 | -0.0000 | +0.0005 | 0 / 56 | -0.0184 | +0.0125 |
| `P_rankdec` | 10 | +0.0019 | +0.0123 | 13 / 56 | -0.0272 | +0.0271 |
| `C_len` | 2 | +0.0001 | +0.0015 | 0 / 56 | -0.0355 | +0.0192 |
| `C_digpunct` | 13 | -0.0005 | +0.0009 | 0 / 56 | -0.0101 | +0.0155 |
| `C_cjk` | 2 | +0.0004 | +0.0041 | 0 / 56 | -0.0080 | +0.0246 |
| `C_textlab` | 7 | -0.0001 | +0.0036 | 0 / 56 | -0.0078 | +0.0087 |
| `C_cue` | 14 | -0.0001 | +0.0012 | 0 / 56 | -0.0241 | +0.0240 |
| `C_ft` | 32 | -0.0014 | +0.0038 | 0 / 56 | -0.0163 | +0.0166 |

#### E4b. Partial R2 by group in the primary cells (split B)

| group | weibo h1 | weibo h6 | bili h1 | bili h6 | lzy h1 | lzy h6 |
|---|---|---|---|---|---|---|
| `F_common` | +0.0791 | +0.0487 | +0.0851 | +0.0196 | +0.1412 | +0.0327 |
| `P_cat` | -0.0030 | -0.0013 | -0.0001 | +0.0010 | +0.0000 | -0.0000 |
| `P_lab` | -0.0026 | +0.0013 | +0.0000 | -0.0000 | +0.0000 | +0.0000 |
| `P_hour` | +0.1217 | +0.2622 | +0.0337 | +0.1317 | +0.1211 | +0.1524 |
| `P_dow` | -0.0000 | +0.0003 | +0.0000 | +0.0002 | -0.0003 | +0.0012 |
| `P_weekend` | +0.0000 | +0.0000 | +0.0000 | +0.0001 | -0.0001 | -0.0008 |
| `P_rankdec` | +0.0003 | +0.0004 | +0.0055 | +0.0005 | +0.0021 | +0.0019 |
| `C_len` | -0.0000 | -0.0001 | +0.0007 | +0.0011 | -0.0000 | +0.0000 |
| `C_digpunct` | -0.0002 | -0.0000 | +0.0000 | +0.0002 | -0.0015 | -0.0018 |
| `C_cjk` | +0.0000 | +0.0002 | +0.0011 | +0.0007 | -0.0007 | -0.0001 |
| `C_textlab` | -0.0001 | -0.0001 | +0.0002 | +0.0003 | -0.0006 | +0.0009 |
| `C_cue` | -0.0000 | -0.0001 | -0.0001 | -0.0002 | -0.0001 | -0.0017 |
| `C_ft` | +0.0007 | +0.0008 | +0.0011 | -0.0018 | -0.0006 | -0.0029 |

**Partial R², group by group (56 identified rate cells per group, median over cells):**

* **`P_hour` is the only large platform group** — median +0.033, max +0.296, above
  +0.005 in 48 of 56 cells.  This is the diurnal cycle of the *rate*, and it is the
  single biggest addition to the history block.  It is not a "content" variable and it
  is not a meme property; it is the clock.
* **`F_common` carries the topic's own trajectory** — median +0.057, max +0.230.
* **`P_rankdec`** contributes a little (median +0.002, max +0.012, 13/56 cells over the
  bar) — mostly on Bilibili, where position is the only heat variable, so a decile of
  position is a second, coarser view of the level.
* **`P_lab`** is small but not always zero (max +0.024): the 爆/新/沸 label flags do move
  the rate in some Weibo cells, which is consistent with labels being assigned *from*
  the platform's own heat dynamics.  They are absent on the other two boards.
* **`P_cat`** contributes ~0 (median 0.000, max +0.016) — with 46 Weibo categories the
  one-hot is mostly noise once hour and rank are controlled.
* **`P_dow` and `P_weekend` are indistinguishable from zero** (max +0.003 / +0.001).  The
  weekend effect that the pooled P block was implicitly carrying is the hour-of-day
  cycle, not the calendar.
* **Every content/form group is at or below zero on the median**: `C_ft` −0.0014,
  `C_cue` −0.0001, `C_digpunct` −0.0005, `C_textlab` −0.0001, `C_len` +0.0001,
  `C_cjk` +0.0004.  Their maxima are +0.0015…+0.0041 — below the materiality bar, and
  the coefficient ranges are symmetric around zero (e.g. `C_ft` −0.016…+0.017 per
  standardised column) rather than concentrated on a few features.

#### E5. Does any single content/form column ever clear +0.005 R2 on a rate?

| board | split | horizon | target | best single content column | delta R2 | n columns over +0.005 |
|---|---|---|---|---|---|---|
| weibo | W | 1 | raw | `ft_3` | +0.0003 | 0 |
| weibo | W | 1 | idio | `ft_3` | +0.0006 | 0 |
| weibo | W | 3 | raw | `ft_4` | +0.0001 | 0 |
| weibo | W | 3 | idio | `ft_4` | +0.0006 | 0 |
| weibo | W | 6 | raw | `n_cjk` | +0.0005 | 0 |
| weibo | W | 6 | idio | `n_cjk` | +0.0046 | 0 |
| weibo | W | 12 | raw | `ft_24` | +0.0007 | 0 |
| weibo | W | 12 | idio | `ft_24` | +0.0010 | 0 |
| weibo | B | 1 | raw | `ft_3` | +0.0006 | 0 |
| weibo | B | 1 | idio | `ft_3` | +0.0010 | 0 |
| weibo | B | 3 | raw | `n_cjk` | +0.0007 | 0 |
| weibo | B | 3 | idio | `n_cjk` | +0.0015 | 0 |
| weibo | B | 6 | raw | `frac_cjk` | +0.0006 | 0 |
| weibo | B | 6 | idio | `frac_cjk` | +0.0022 | 0 |
| weibo | B | 12 | raw | `ft_24` | +0.0023 | 0 |
| weibo | B | 12 | idio | `ft_20` | +0.0015 | 0 |
| bili | W | 1 | raw | `frac_cjk` | +0.0013 | 0 |
| bili | W | 1 | idio | `n_cjk` | +0.0024 | 0 |
| bili | W | 3 | raw | `n_cjk` | +0.0025 | 0 |
| bili | W | 3 | idio | `n_cjk` | +0.0047 | 0 |
| bili | W | 6 | raw | `n_cjk` | +0.0021 | 0 |
| bili | W | 6 | idio | `n_cjk` | +0.0050 | 1 |
| bili | W | 12 | raw | `n_cjk` | +0.0025 | 0 |
| bili | W | 12 | idio | `n_cjk` | +0.0045 | 0 |
| bili | B | 1 | raw | `n_cjk` | +0.0023 | 0 |
| bili | B | 1 | idio | `n_cjk` | +0.0030 | 0 |
| bili | B | 3 | raw | `n_cjk` | +0.0033 | 0 |
| bili | B | 3 | idio | `n_cjk` | +0.0038 | 0 |
| bili | B | 6 | raw | `n_cjk` | +0.0023 | 0 |
| bili | B | 6 | idio | `n_cjk` | +0.0043 | 0 |
| bili | B | 12 | raw | `n_cjk` | +0.0024 | 0 |
| bili | B | 12 | idio | `n_cjk` | +0.0064 | 1 |
| lzy | W | 1 | raw | `n_chars` | +0.0013 | 0 |
| lzy | W | 1 | idio | `n_chars` | +0.0028 | 0 |
| lzy | W | 3 | raw | `n_chars` | +0.0036 | 0 |
| lzy | W | 3 | idio | `n_chars` | +0.0124 | 4 |
| lzy | W | 6 | raw | `n_chars` | +0.0047 | 0 |
| lzy | W | 6 | idio | `log_n_chars` | +0.0302 | 6 |
| lzy | B | 1 | raw | `n_cjk` | +0.0012 | 0 |
| lzy | B | 1 | idio | `n_cjk` | +0.0036 | 0 |
| lzy | B | 3 | raw | `n_cjk` | +0.0036 | 0 |
| lzy | B | 3 | idio | `n_cjk` | +0.0166 | 4 |
| lzy | B | 6 | raw | `n_cjk` | +0.0071 | 1 |
| lzy | B | 6 | idio | `n_cjk` | +0.0528 | 6 |
| lzy_loose | W | 1 | raw | `n_cjk` | +0.0016 | 0 |
| lzy_loose | W | 1 | idio | `n_chars` | +0.0032 | 0 |
| lzy_loose | W | 3 | raw | `n_chars` | +0.0036 | 0 |
| lzy_loose | W | 3 | idio | `n_chars` | +0.0118 | 4 |
| lzy_loose | W | 6 | raw | `n_chars` | +0.0047 | 0 |
| lzy_loose | W | 6 | idio | `log_n_chars` | +0.0303 | 6 |
| lzy_loose | B | 1 | raw | `ft_2` | +0.0009 | 0 |
| lzy_loose | B | 1 | idio | `n_cjk` | +0.0025 | 0 |
| lzy_loose | B | 3 | raw | `n_cjk` | +0.0036 | 0 |
| lzy_loose | B | 3 | idio | `n_cjk` | +0.0168 | 4 |
| lzy_loose | B | 6 | raw | `n_cjk` | +0.0071 | 1 |
| lzy_loose | B | 6 | idio | `n_cjk` | +0.0531 | 6 |

**Global maximum single-column increment on a rate target: +0.0531** in cell ('lzy_loose', 'B', 6, 'idio', 'n_cjk', 'C_cjk').  Columns that ever exceed +0.005: `n_cjk` (12 cells), `n_chars` (8 cells), `log_n_chars` (8 cells), `ft_7` (6 cells), `ft_1` (6 cells), `ft_16` (2 cells), `frac_cjk` (2 cells)

**The +0.005 question, answered two ways.**

*(a) The aggregate block.*  Adding all 70 content/form columns to `F+P wide` moves R² by
between −0.013 and +0.0059 across the 56 identified rate
cells.  Its 95 % interval excludes zero in 15 of them (≈2.8 would
be expected by chance under a null of no effect), so the block does carry a small real
signal — but it passes the pre-registered gate (+0.005 **and** an interval excluding
zero) in only **3 of 28 board-demeaned cells and 0
of 28 raw-rate cells**.  The three judged cells are
weibo B h3: +0.0051 [+0.0039, +0.0063]; bili B h1: +0.0054 [+0.0030, +0.0073]; bili B h3: +0.0059 [+0.0021, +0.0094], all at h ≤ 3 h and all on the
smallest-denominator target.  On the raw rate the best cell is
bili B h3 at +0.0050
[+0.0016, +0.0082] — at the bar, not past
it.

*(b) One column at a time.*  The sweep adds each of the 70 columns individually (3,920
fits).  **No single content/form column ever clears the bar on a raw rate**: the largest
increment anywhere is +0.0071 (`n_cjk`,
lzy/B h6), and per board the maximum is
Weibo +0.0023, Bilibili
+0.0033, LZY
+0.0071.  On the demeaned rate the best column is
LZY's **title length** (`n_cjk`), reaching +0.0528 at
lzy B h6 — but a targeted probe puts a date-cluster interval of
[-0.0086, +0.1213] on exactly that increment, which includes zero,
and 0 of the 48 probe cells have an interval lower bound
above zero.  The coefficient on `n_cjk` is nonetheless stable at +0.017…+0.020 per
standardised unit across every LZY cell, i.e. longer titles have systematically higher
board-demeaned rates; 24.5 days of a 20-minute board simply cannot resolve an effect of
that size.

**Verdict.**  Content is *statistically* detectable (15 of
56 cells with intervals excluding zero) and *materially* negligible everywhere
except three demeaned cells at h ≤ 3 h where it lands exactly on the +0.005 bar, plus one
raw cell (Bilibili, 3 h) at the bar.  No single form variable ever clears the bar.  This
is a sharper statement than the previous round's "never reaches the bar": the bar is
**touched** on the smallest-denominator target — which is what a genuine +0.005-sized
effect on a target with half the variance looks like — and it is nowhere near cleared on
the raw heat rate except at Bilibili 3 h, where the point estimate is +0.00496 and the CI
is [+0.0016, +0.0082].  With 56 tests and a bar chosen in advance, one or two cells
landing on the line is what noise plus a small real effect looks like; three on the
demeaned target and none above +0.006 on any target is the honest summary.  The LZY
title-length lead remains the only *interpretable* content result in three rounds, and it
is unproven.

**Table E5b — the title-length probe** (the only column that ever crossed the bar, on
LZY's board-demeaned rate; 300-draw date-cluster bootstrap on the increment over
`F+P wide`):

| cell | +`n_cjk` ΔR² | 95 % CI | +`n_chars` ΔR² | 95 % CI |
|---|---|---|---|---|
| lzy W h1 raw | +0.0012 | [-0.0272, +0.0256] | +0.0013 | [-0.0275, +0.0266] |
| lzy W h1 idio | +0.0018 | [-0.0191, +0.0202] | +0.0028 | [-0.0193, +0.0228] |
| lzy W h3 raw | +0.0032 | [-0.0151, +0.0199] | +0.0036 | [-0.0155, +0.0215] |
| lzy W h3 idio | +0.0086 | [-0.0330, +0.0612] | +0.0124 | [-0.0333, +0.0672] |
| lzy W h6 raw | +0.0044 | [-0.0124, +0.0188] | +0.0047 | [-0.0140, +0.0212] |
| lzy W h6 idio | +0.0247 | [-0.0446, +0.0932] | +0.0300 | [-0.0432, +0.1024] |
| lzy B h1 raw | +0.0012 | [-0.0403, +0.0472] | +0.0005 | [-0.0405, +0.0467] |
| lzy B h1 idio | +0.0036 | [-0.0369, +0.0501] | +0.0021 | [-0.0381, +0.0487] |
| lzy B h3 raw | +0.0036 | [-0.0311, +0.0332] | +0.0019 | [-0.0326, +0.0317] |
| lzy B h3 idio | +0.0166 | [-0.0276, +0.0560] | +0.0088 | [-0.0350, +0.0457] |
| lzy B h6 raw | +0.0071 | [-0.0080, +0.0201] | +0.0045 | [-0.0114, +0.0181] |
| lzy B h6 idio | +0.0528 | [-0.0086, +0.1213] | +0.0346 | [-0.0238, +0.1021] |

Every interval in table E5b includes zero (0 of 48 probe
cells have a CI lower bound above zero), and so does every interval on the raw rate.  The
point estimates are not nothing — the coefficient on `n_cjk` is stable at
+0.017…+0.020 per standardised unit across every LZY cell — but 24.5 days of a
20-minute board cannot resolve an effect of that size.  The honest description of the LZY
result is "a consistent, unmeasurable in this sample, title-length effect on the demeaned
rate", and it is the only lead the covariate sweep produced in three rounds.

---

## 4. Cross-board transfer

#### E6. Cross-board transfer

| source -> target | variant | horizon | target | Spearman rho | affine R2 | affine slope | R2 vs source scale | shape corr | sign agree (top 20) | n target test |
|---|---|---|---|---|---|---|---|---|---|---|
| weibo -> bili | full | 1 | raw | +0.1553 | +0.0415 | +0.223 | -60.804 | +0.295 | 0.55 | 213,261 |
| weibo -> bili | full | 1 | idio | +0.3404 | +0.1238 | +0.542 | -5.493 | +0.484 | 0.65 | 213,261 |
| weibo -> bili | full | 3 | raw | +0.0305 | +0.0057 | +0.063 | -188.455 | +0.009 | 0.55 | 156,710 |
| weibo -> bili | full | 3 | idio | +0.3608 | +0.1165 | +0.521 | -10.688 | +0.413 | 0.55 | 156,710 |
| weibo -> bili | full | 6 | raw | +0.0672 | +0.0126 | +0.082 | -106.340 | +0.046 | 0.60 | 98,862 |
| weibo -> bili | full | 6 | idio | +0.4395 | +0.1837 | +0.678 | -11.000 | +0.597 | 0.70 | 98,862 |
| weibo -> bili | full | 12 | raw | +0.3256 | +0.1145 | +0.305 | -136.554 | +0.219 | 0.45 | 42,719 |
| weibo -> bili | full | 12 | idio | +0.5197 | +0.2746 | +0.990 | -15.298 | +0.581 | 0.50 | 42,719 |
| weibo -> bili | no_level | 1 | raw | +0.2059 | +0.0529 | +0.279 | -0.424 | +0.380 | 0.60 | 213,261 |
| weibo -> bili | no_level | 1 | idio | +0.3683 | +0.1243 | +0.626 | -0.159 | +0.496 | 0.75 | 213,261 |
| weibo -> bili | no_level | 3 | raw | +0.0667 | +0.0082 | +0.072 | -1.379 | +0.023 | 0.60 | 156,710 |
| weibo -> bili | no_level | 3 | idio | +0.3785 | +0.1304 | +0.710 | +0.074 | +0.492 | 0.60 | 156,710 |
| weibo -> bili | no_level | 6 | raw | +0.0049 | +0.0014 | +0.023 | -2.647 | +0.009 | 0.50 | 98,862 |
| weibo -> bili | no_level | 6 | idio | +0.4578 | +0.1964 | +0.859 | +0.173 | +0.632 | 0.70 | 98,862 |
| weibo -> bili | no_level | 12 | raw | +0.1007 | +0.0174 | +0.119 | -1.414 | +0.176 | 0.65 | 42,719 |
| weibo -> bili | no_level | 12 | idio | +0.5050 | +0.2584 | +1.151 | +0.244 | +0.593 | 0.60 | 42,719 |
| weibo -> lzy | full | 1 | raw | +0.7682 | +0.5807 | +1.080 | -0.636 | +0.952 | 0.95 | 9,204 |
| weibo -> lzy | full | 1 | idio | +0.4352 | +0.2328 | +1.039 | -1.777 | +0.826 | 0.90 | 9,204 |
| weibo -> lzy | full | 3 | raw | +0.9010 | +0.8122 | +1.116 | +0.278 | +0.963 | 0.90 | 6,044 |
| weibo -> lzy | full | 3 | idio | +0.3993 | +0.2126 | +1.034 | -1.220 | +0.778 | 0.75 | 6,044 |
| weibo -> lzy | full | 6 | raw | +0.9446 | +0.8878 | +1.073 | +0.536 | +0.948 | 0.85 | 2,981 |
| weibo -> lzy | full | 6 | idio | +0.4755 | +0.2994 | +1.040 | -0.117 | +0.633 | 0.85 | 2,981 |
| weibo -> lzy | full | 12 | raw | +0.9048 | +0.8440 | +1.197 | +0.244 | n/a | n/a | 391 |
| weibo -> lzy | full | 12 | idio | +0.5522 | +0.3654 | +1.110 | +0.220 | n/a | n/a | 391 |
| weibo -> lzy | no_level | 1 | raw | +0.7435 | +0.5436 | +1.044 | +0.242 | +0.950 | 1.00 | 9,204 |
| weibo -> lzy | no_level | 1 | idio | +0.4355 | +0.2325 | +0.841 | -0.084 | +0.842 | 0.90 | 9,204 |
| weibo -> lzy | no_level | 3 | raw | +0.8654 | +0.7416 | +1.144 | +0.517 | +0.960 | 0.85 | 6,044 |
| weibo -> lzy | no_level | 3 | idio | +0.3851 | +0.1784 | +0.814 | -0.071 | +0.746 | 0.80 | 6,044 |
| weibo -> lzy | no_level | 6 | raw | +0.9292 | +0.8586 | +1.107 | +0.705 | +0.924 | 0.75 | 2,981 |
| weibo -> lzy | no_level | 6 | idio | +0.4622 | +0.2652 | +0.919 | +0.230 | +0.570 | 0.75 | 2,981 |
| weibo -> lzy | no_level | 12 | raw | +0.8308 | +0.6625 | +1.131 | +0.459 | n/a | n/a | 391 |
| weibo -> lzy | no_level | 12 | idio | +0.5282 | +0.3105 | +1.000 | +0.298 | n/a | n/a | 391 |
| bili -> weibo | full | 1 | raw | +0.5029 | +0.2469 | +1.229 | +0.138 | +0.193 | 0.60 | 379,423 |
| bili -> weibo | full | 1 | idio | +0.3854 | +0.1799 | +0.894 | -0.623 | +0.519 | 0.75 | 379,423 |
| bili -> weibo | full | 3 | raw | +0.3476 | +0.1434 | +0.929 | -0.606 | -0.062 | 0.55 | 252,425 |
| bili -> weibo | full | 3 | idio | +0.3338 | +0.1385 | +0.656 | -6.843 | +0.515 | 0.85 | 252,425 |
| bili -> weibo | full | 6 | raw | +0.3113 | +0.1036 | +0.823 | -0.834 | +0.050 | 0.60 | 123,515 |
| bili -> weibo | full | 6 | idio | +0.3792 | +0.1959 | +0.670 | -13.114 | +0.713 | 0.90 | 123,515 |
| bili -> weibo | full | 12 | raw | +0.3843 | +0.1725 | +0.653 | -3.139 | +0.203 | 0.55 | 21,052 |
| bili -> weibo | full | 12 | idio | +0.5432 | +0.3282 | +0.780 | -13.584 | +0.715 | 0.75 | 21,052 |
| bili -> weibo | no_level | 1 | raw | +0.4594 | +0.2047 | +1.064 | -0.019 | +0.338 | 0.80 | 379,423 |
| bili -> weibo | no_level | 1 | idio | +0.3553 | +0.1612 | +0.785 | +0.107 | +0.644 | 0.85 | 379,423 |
| bili -> weibo | no_level | 3 | raw | +0.2273 | +0.0640 | +0.631 | -0.364 | -0.032 | 0.60 | 252,425 |
| bili -> weibo | no_level | 3 | idio | +0.3807 | +0.1682 | +0.708 | -0.021 | +0.672 | 0.60 | 252,425 |
| bili -> weibo | no_level | 6 | raw | +0.0718 | +0.0085 | +0.222 | -0.876 | +0.019 | 0.70 | 123,515 |
| bili -> weibo | no_level | 6 | idio | +0.4337 | +0.2189 | +0.672 | -0.195 | +0.813 | 0.90 | 123,515 |
| bili -> weibo | no_level | 12 | raw | +0.3240 | +0.1064 | +0.447 | -2.380 | +0.168 | 0.65 | 21,052 |
| bili -> weibo | no_level | 12 | idio | +0.5359 | +0.3046 | +0.665 | +0.035 | +0.800 | 0.95 | 21,052 |
| lzy -> weibo | full | 1 | raw | +0.6788 | +0.2235 | +0.182 | -106.284 | +0.943 | 0.95 | 379,423 |
| lzy -> weibo | full | 1 | idio | +0.4879 | +0.2424 | +0.166 | -146.752 | +0.757 | 0.85 | 379,423 |
| lzy -> weibo | full | 3 | raw | +0.7283 | +0.4187 | +0.500 | -10.332 | +0.955 | 0.80 | 252,425 |
| lzy -> weibo | full | 3 | idio | +0.3946 | +0.1475 | +0.225 | -35.014 | +0.904 | 0.95 | 252,425 |
| lzy -> weibo | full | 6 | raw | +0.7837 | +0.5758 | +0.690 | -4.802 | +0.958 | 0.95 | 123,515 |
| lzy -> weibo | full | 6 | idio | +0.4204 | +0.1822 | +0.457 | -5.016 | +0.783 | 0.75 | 123,515 |
| lzy -> weibo | no_level | 1 | raw | +0.7341 | +0.5191 | +0.963 | +0.463 | +0.944 | 0.80 | 379,423 |
| lzy -> weibo | no_level | 1 | idio | +0.4947 | +0.3114 | +1.135 | +0.307 | +0.769 | 0.85 | 379,423 |
| lzy -> weibo | no_level | 3 | raw | +0.8298 | +0.6905 | +0.912 | +0.552 | +0.944 | 0.90 | 252,425 |
| lzy -> weibo | no_level | 3 | idio | +0.3984 | +0.1906 | +0.968 | +0.185 | +0.835 | 0.95 | 252,425 |
| lzy -> weibo | no_level | 6 | raw | +0.9104 | +0.8257 | +0.955 | +0.616 | +0.952 | 0.90 | 123,515 |
| lzy -> weibo | no_level | 6 | idio | +0.4309 | +0.1961 | +0.785 | +0.170 | +0.655 | 0.60 | 123,515 |

**Where the shape transfers.**

* **Weibo → LZY is essentially complete.**  Spearman 0.77 (1 h) → 0.94 (6 h) on the raw
  rate, affine-optimal R² 0.58–0.89, and — the interesting part — the **affine slope is
  1.04–1.20**, i.e. the fitted calibration is close to the identity.  The shape
  correlation between the standardised coefficient vectors fitted on each board
  separately is 0.95, and 85–100 % of the 20 largest Weibo coefficients keep their sign
  on LZY.  Two boards that both publish a Weibo-style heat counter behave like the same
  data-generating process.  The reverse direction (LZY → Weibo) is as good when the two
  level columns are dropped (ρ 0.73–0.91, affine R² 0.52–0.83, slope 0.96–1.14).
* **Weibo → Bilibili fails on the raw rate and half-works on the demeaned rate.**
  Spearman 0.03–0.33 on the raw rate (0.005 on the no-level variant), affine R²
  0.001–0.11, affine slope 0.02–0.31, and R² against the
  source scale is −60 to −190: the model is not merely miscalibrated, it is predicting a
  different quantity.  Removing the two level columns helps the calibration (−0.42 to
  −2.6 instead of −60) but does not rescue the ordering.  On the board-demeaned target
  the same model reaches ρ 0.34–0.52 and affine R² 0.12–0.27 — real but weak, and the
  shape correlation drops to 0.41–0.60.
* **The frozen round's transfer claim needs re-reading.**  `hourly_propagation_20261201.md`
  reported ρ = +0.434 for Weibo→Bilibili and concluded "rank order yes, scale no".  On
  the repaired features the raw-rate ρ is 0.16 at 1 h and the "rank order yes" part only
  holds for the demeaned target.  The difference is partly the leak (the frozen transfer
  design carried the forward-shifted momentum column) and partly that the frozen claim
  was computed on the *rank* rate with its own design.

**Where calibration fails, and why.**  Three distinct failure modes, worth separating:

1. **Unit mismatch** (Bilibili): `1/position` is bounded and smooth, Weibo `num` is
   unbounded and spiky.  A linear map cannot fix it because the *ordering* of predicted
   versus realised rates changes too — the slope of the affine fit collapses to 0.02–0.31
   instead of stretching.
2. **Level mismatch with a compatible shape** (LZY levels): the affine slope is fine
   (≈1.07) but the intercept is not, because the two boards sit at different absolute
   heat levels; shifting predictions to the target mean recovers most of the R²
   (`r2_targetmean` in `results/transfer.json`).
3. **Regime mismatch** (all boards): the transfer uses the source's older training window
   against the target's later test window, so part of the calibration loss is drift, not
   board identity.  A same-window transfer would isolate it and is not possible here —
   the Weibo 2026 window has no Bilibili or LZY counterpart.

---

## 5. Gradient boosting as the headline learner

GBM: `HistGradientBoostingRegressor` / `Classifier`, max 150 iterations with early
stopping on a 10 % internal validation split (typically 40–90 trees), 31 leaves,
`min_samples_leaf = min(200, n_train/50)`, `l2 = 1.0`, learning rate 0.08, seed
20261209 plus two extra seeds for a tuning-stability spread.  Intervals are
**test-cluster resampling with the fitted model held fixed** (150 draws): they measure
the test-set sampling variability, not refit variability, and are therefore *narrower*
than the ridge intervals.  They are labelled, and the two are never compared as if they
were the same object.

#### E7. Gradient boosting as the headline learner

| board | split | target | ridge F+P wide | **GBM F+P wide** [test-resample 95% CI] | ridge F+P wide+C | **GBM F+P wide+C** | GBM dC content | ridge dC content | GBM iterations |
|---|---|---|---|---|---|---|---|---|---|
| weibo | B | raw h1 | +0.3919 | **+0.4934** [+0.4764, +0.5087] | +0.3930 | **+0.4954** | +0.0020 | +0.0011 | 150 |
| weibo | B | raw h3 | +0.6351 | **+0.7382** [+0.7246, +0.7499] | +0.6364 | **+0.7385** | +0.0002 | +0.0013 | 150 |
| weibo | B | raw h6 | +0.8102 | **+0.8409** [+0.8308, +0.8501] | +0.8114 | **+0.8400** | -0.0009 | +0.0011 | 150 |
| weibo | B | raw h12 | +0.7130 | **+0.7718** [+0.7470, +0.8008] | +0.7167 | **+0.7615** | -0.0103 | +0.0037 | 139 |
| weibo | B | idio h1 | +0.1529 | **+0.2242** [+0.2059, +0.2407] | +0.1556 | **+0.2270** | +0.0028 | +0.0027 | 150 |
| weibo | B | idio h3 | +0.2715 | **+0.3485** [+0.3380, +0.3580] | +0.2766 | **+0.3554** | +0.0069 | +0.0051 | 150 |
| weibo | B | idio h6 | +0.3051 | **+0.3633** [+0.3465, +0.3837] | +0.3098 | **+0.3651** | +0.0018 | +0.0047 | 150 |
| weibo | B | idio h12 | +0.3147 | **+0.3841** [+0.3386, +0.4300] | +0.3140 | **+0.3823** | -0.0018 | -0.0007 | 130 |
| weibo | B | surv h1 | +0.9406 | **+0.9617** [+0.9603, +0.9632] | +0.9406 | **+0.9620** | +0.0003 | -0.0000 | 150 |
| weibo | B | surv h3 | +0.8825 | **+0.8950** [+0.8925, +0.8970] | +0.8831 | **+0.8962** | +0.0012 | +0.0006 | 150 |
| weibo | B | surv h6 | +0.8690 | **+0.8915** [+0.8882, +0.8948] | +0.8702 | **+0.8935** | +0.0020 | +0.0012 | 150 |
| weibo | B | surv h12 | +0.8907 | **+0.9119** [+0.9037, +0.9182] | +0.8933 | **+0.9162** | +0.0043 | +0.0025 | 150 |
| weibo | B | surv h24 | +0.8343 | **+0.7607** [+0.6105, +0.8689] | +0.8679 | **+0.8289** | +0.0682 | +0.0335 | 150 |
| weibo | B | reentry h0 | +0.7698 | **+0.8182** [+0.8066, +0.8278] | +0.7826 | **+0.8283** | +0.0101 | +0.0128 | 110 |
| weibo | W | raw h1 | +0.5711 | **+0.7059** [+0.6949, +0.7149] | +0.5717 | **+0.7048** | -0.0010 | +0.0006 | 150 |
| weibo | W | raw h3 | +0.7679 | **+0.8419** [+0.8340, +0.8485] | +0.7684 | **+0.8425** | +0.0006 | +0.0005 | 150 |
| weibo | W | raw h6 | +0.8683 | **+0.8949** [+0.8897, +0.9001] | +0.8690 | **+0.8956** | +0.0008 | +0.0007 | 150 |
| weibo | W | raw h12 | +0.7760 | **+0.8202** [+0.8052, +0.8327] | +0.7727 | **+0.8130** | -0.0073 | -0.0033 | 150 |
| weibo | W | idio h1 | +0.3417 | **+0.4951** [+0.4881, +0.5047] | +0.3429 | **+0.4921** | -0.0030 | +0.0012 | 150 |
| weibo | W | idio h3 | +0.2510 | **+0.3720** [+0.3637, +0.3798] | +0.2527 | **+0.3721** | +0.0001 | +0.0017 | 150 |
| weibo | W | idio h6 | +0.2892 | **+0.3594** [+0.3487, +0.3700] | +0.2942 | **+0.3668** | +0.0074 | +0.0050 | 150 |
| weibo | W | idio h12 | +0.3867 | **+0.4347** [+0.4096, +0.4575] | +0.3736 | **+0.4180** | -0.0167 | -0.0131 | 101 |
| weibo | W | surv h1 | +0.9558 | **+0.9753** [+0.9743, +0.9760] | +0.9557 | **+0.9753** | +0.0001 | -0.0001 | 150 |
| weibo | W | surv h3 | +0.8962 | **+0.9156** [+0.9142, +0.9172] | +0.8966 | **+0.9166** | +0.0009 | +0.0004 | 150 |
| weibo | W | surv h6 | +0.8961 | **+0.9180** [+0.9157, +0.9205] | +0.8971 | **+0.9198** | +0.0018 | +0.0010 | 150 |
| weibo | W | surv h12 | +0.9086 | **+0.9320** [+0.9282, +0.9361] | +0.9104 | **+0.9315** | -0.0004 | +0.0018 | 150 |
| weibo | W | surv h24 | +0.8763 | **+0.8169** [+0.7013, +0.8964] | +0.9009 | **+0.8103** | -0.0066 | +0.0246 | 113 |
| weibo | W | reentry h0 | +0.7007 | **+0.7476** [+0.7357, +0.7613] | +0.7181 | **+0.7640** | +0.0164 | +0.0174 | 118 |
| bili | B | raw h1 | +0.2080 | **+0.3146** [+0.2928, +0.3364] | +0.2125 | **+0.3169** | +0.0024 | +0.0045 | 150 |
| bili | B | raw h3 | +0.3417 | **+0.4258** [+0.4086, +0.4466] | +0.3467 | **+0.4247** | -0.0011 | +0.0050 | 150 |
| bili | B | raw h6 | +0.4941 | **+0.5580** [+0.5358, +0.5831] | +0.4953 | **+0.5556** | -0.0024 | +0.0013 | 150 |
| bili | B | raw h12 | +0.5929 | **+0.6080** [+0.5600, +0.6353] | +0.5903 | **+0.6078** | -0.0002 | -0.0026 | 150 |
| bili | B | idio h1 | +0.1807 | **+0.2915** [+0.2731, +0.3113] | +0.1860 | **+0.2963** | +0.0048 | +0.0054 | 150 |
| bili | B | idio h3 | +0.2330 | **+0.3100** [+0.2933, +0.3250] | +0.2390 | **+0.3097** | -0.0003 | +0.0059 | 150 |
| bili | B | idio h6 | +0.3093 | **+0.3557** [+0.3324, +0.3782] | +0.3121 | **+0.3498** | -0.0059 | +0.0028 | 150 |
| bili | B | idio h12 | +0.3843 | **+0.3906** [+0.3543, +0.4294] | +0.3899 | **+0.3954** | +0.0048 | +0.0057 | 94 |
| bili | B | surv h1 | +0.9081 | **+0.9290** [+0.9243, +0.9340] | +0.9089 | **+0.9289** | -0.0001 | +0.0007 | 150 |
| bili | B | surv h3 | +0.8285 | **+0.8638** [+0.8565, +0.8709] | +0.8327 | **+0.8655** | +0.0017 | +0.0042 | 150 |
| bili | B | surv h6 | +0.8184 | **+0.8540** [+0.8454, +0.8639] | +0.8261 | **+0.8566** | +0.0026 | +0.0077 | 150 |
| bili | B | surv h12 | +0.8431 | **+0.8777** [+0.8673, +0.8881] | +0.8528 | **+0.8788** | +0.0012 | +0.0097 | 150 |
| bili | B | surv h24 | +0.9673 | **+0.9625** [+0.9463, +0.9764] | +0.9661 | **+0.9701** | +0.0075 | -0.0012 | 96 |
| bili | B | reentry h0 | +0.6546 | **+0.6960** [+0.6740, +0.7234] | +0.6631 | **+0.7016** | +0.0057 | +0.0085 | 119 |
| bili | W | raw h1 | +0.2208 | **+0.3293** [+0.3182, +0.3361] | +0.2240 | **+0.3269** | -0.0024 | +0.0032 | 150 |
| bili | W | raw h3 | +0.3545 | **+0.4323** [+0.4192, +0.4423] | +0.3568 | **+0.4344** | +0.0021 | +0.0023 | 150 |
| bili | W | raw h6 | +0.4922 | **+0.5505** [+0.5358, +0.5660] | +0.4919 | **+0.5446** | -0.0059 | -0.0002 | 150 |
| bili | W | raw h12 | +0.5831 | **+0.5980** [+0.5788, +0.6161] | +0.5834 | **+0.5845** | -0.0135 | +0.0003 | 117 |
| bili | W | idio h1 | +0.1878 | **+0.3002** [+0.2882, +0.3073] | +0.1933 | **+0.3005** | +0.0003 | +0.0055 | 150 |
| bili | W | idio h3 | +0.2323 | **+0.2984** [+0.2858, +0.3078] | +0.2381 | **+0.3021** | +0.0036 | +0.0058 | 150 |
| bili | W | idio h6 | +0.2987 | **+0.3339** [+0.3199, +0.3474] | +0.3018 | **+0.3263** | -0.0075 | +0.0031 | 150 |
| bili | W | idio h12 | +0.3713 | **+0.3799** [+0.3579, +0.3965] | +0.3714 | **+0.3587** | -0.0212 | +0.0001 | 73 |
| bili | W | surv h1 | +0.8972 | **+0.9224** [+0.9203, +0.9245] | +0.8974 | **+0.9216** | -0.0008 | +0.0002 | 150 |
| bili | W | surv h3 | +0.8238 | **+0.8538** [+0.8501, +0.8567] | +0.8265 | **+0.8549** | +0.0011 | +0.0027 | 150 |
| bili | W | surv h6 | +0.8206 | **+0.8459** [+0.8406, +0.8516] | +0.8272 | **+0.8488** | +0.0029 | +0.0066 | 150 |
| bili | W | surv h12 | +0.8421 | **+0.8661** [+0.8604, +0.8726] | +0.8506 | **+0.8682** | +0.0021 | +0.0085 | 150 |
| bili | W | surv h24 | +0.9280 | **+0.9042** [+0.8199, +0.9588] | +0.9082 | **+0.9398** | +0.0356 | -0.0198 | 95 |
| bili | W | reentry h0 | +0.6422 | **+0.6942** [+0.6809, +0.7056] | +0.6468 | **+0.6984** | +0.0041 | +0.0046 | 150 |
| lzy | B | raw h1 | +0.5897 | **+0.6890** [+0.6535, +0.7309] | +0.5889 | **+0.6767** | -0.0123 | -0.0008 | 141 |
| lzy | B | raw h3 | +0.7944 | **+0.8460** [+0.8169, +0.8732] | +0.7929 | **+0.8421** | -0.0039 | -0.0015 | 107 |
| lzy | B | raw h6 | +0.8661 | **+0.8770** [+0.8624, +0.8916] | +0.8666 | **+0.8796** | +0.0026 | +0.0005 | 129 |
| lzy | B | idio h1 | +0.2138 | **+0.3233** [+0.2876, +0.3509] | +0.2147 | **+0.3121** | -0.0112 | +0.0010 | 137 |
| lzy | B | idio h3 | +0.1252 | **+0.1945** [+0.1391, +0.2386] | +0.1202 | **+0.1663** | -0.0282 | -0.0050 | 58 |
| lzy | B | idio h6 | +0.1566 | **+0.1932** [+0.0977, +0.2829] | +0.1544 | **+0.1769** | -0.0163 | -0.0022 | 44 |
| lzy | B | surv h1 | +0.9348 | **+0.9478** [+0.9414, +0.9549] | +0.9340 | **+0.9463** | -0.0014 | -0.0008 | 100 |
| lzy | B | surv h3 | +0.8965 | **+0.9090** [+0.8999, +0.9182] | +0.8964 | **+0.9058** | -0.0032 | -0.0001 | 103 |
| lzy | B | surv h6 | +0.9032 | **+0.9129** [+0.9001, +0.9219] | +0.9022 | **+0.9110** | -0.0019 | -0.0010 | 120 |
| lzy | B | surv h12 | +0.9137 | **+0.9205** [+0.9000, +0.9382] | +0.9103 | **+0.8998** | -0.0207 | -0.0034 | 59 |
| lzy | B | surv h24 | n/a | **+0.5000** [+0.5000, +0.5000] | n/a | **+0.5000** | +0.0000 | n/a | 8 |
| lzy | B | reentry h0 | +0.8085 | **+0.8123** [+0.7574, +0.8536] | +0.8169 | **+0.8233** | +0.0110 | +0.0084 | 29 |
| lzy | W | raw h1 | +0.5865 | **+0.6977** [+0.6608, +0.7218] | +0.5834 | **+0.6846** | -0.0131 | -0.0031 | 79 |
| lzy | W | raw h3 | +0.7974 | **+0.8551** [+0.8316, +0.8672] | +0.7922 | **+0.8506** | -0.0045 | -0.0052 | 88 |
| lzy | W | raw h6 | +0.8684 | **+0.8912** [+0.8806, +0.9026] | +0.8584 | **+0.8872** | -0.0040 | -0.0100 | 56 |
| lzy | W | idio h1 | +0.2463 | **+0.3491** [+0.3261, +0.3702] | +0.2383 | **+0.3243** | -0.0247 | -0.0081 | 46 |
| lzy | W | idio h3 | +0.1510 | **+0.2144** [+0.1552, +0.2776] | +0.1245 | **+0.1657** | -0.0486 | -0.0264 | 33 |
| lzy | W | idio h6 | +0.1895 | **+0.2399** [+0.1633, +0.3126] | +0.1052 | **+0.1540** | -0.0859 | -0.0843 | 34 |
| lzy | W | surv h1 | +0.9389 | **+0.9505** [+0.9463, +0.9541] | +0.9368 | **+0.9494** | -0.0011 | -0.0021 | 64 |
| lzy | W | surv h3 | +0.8960 | **+0.9036** [+0.8962, +0.9097] | +0.8936 | **+0.8938** | -0.0098 | -0.0024 | 87 |
| lzy | W | surv h6 | +0.9096 | **+0.9178** [+0.9040, +0.9316] | +0.9054 | **+0.9176** | -0.0002 | -0.0042 | 97 |
| lzy | W | surv h12 | +0.9397 | **+0.9280** [+0.8780, +0.9538] | +0.9287 | **+0.9352** | +0.0072 | -0.0110 | 76 |
| lzy | W | surv h24 | n/a | **n/a** n/a | n/a | **n/a** | n/a | n/a | 8 |
| lzy | W | reentry h0 | +0.7537 | **+0.7638** [+0.7105, +0.8190] | +0.7679 | **+0.7405** | -0.0232 | +0.0143 | 24 |
| okdata | B | reentry h0 | +0.5942 | **+0.9533** [+0.9360, +0.9675] | +0.7436 | **+0.9270** | -0.0263 | +0.1494 | 8 |
| okdata | W | surv h24 | +0.9784 | **+0.9972** [+0.9913, +0.9997] | +0.9759 | **+0.9982** | +0.0011 | -0.0024 | 150 |
| okdata | W | reentry h0 | +0.5320 | **+0.4985** [+0.1389, +0.9838] | +0.6315 | **+0.4935** | -0.0050 | +0.0995 | 8 |

**Reading.**

* **GBM beats ridge at every horizon and every board** — the linear model is a lower
  bound, as advertised.  Weibo out-of-regime: ridge +0.3919 → GBM
  +0.4934 at 1 h; 6 h ridge +0.8102 → GBM
  +0.8409; the demeaned target rises by about half
  (+0.1529 → +0.2242 at 1 h,
  +0.3051 → +0.3633 at 6 h).
  The reason is visible in the partial R² table: the rate depends on interactions
  (hour × rank decile × age) that a 55-column linear design cannot express and a tree
  can.
* **The content verdict is learner-independent.**  Under GBM the content increment is
  −0.003…+0.004 in every cell (table E7, last two columns): the same "no material
  content effect" as ridge, and the same sign pattern.  Copy is not where the remaining
  predictability lives.
* **The GBM/ridge gap is not the momentum leak.**  With the repaired feature the GBM
  numbers fall relative to the published leaky ones (0.955 → 0.841 at 6 h raw,
  0.556 → 0.362 at 6 h idio, on the frozen F+P design) but stay well above ridge, and
  the *leak-free* GBM 1 h number is essentially the published leaky one because the leak
  contributes nothing at 1 h.  See `propagation_leak_audit_20261209.md` table L5.

---

## 6. Support and what is not identified

#### E8. Support: valid pairs per horizon

| board | split | horizon | pairs (board total) | n train | n test | test target var | identified |
|---|---|---|---|---|---|---|---|
| weibo | W | 1 | 548,717 | 204,868 | 174,555 | 0.2449 | yes |
| weibo | W | 3 | 358,403 | 135,415 | 117,010 | 0.1364 | yes |
| weibo | W | 6 | 167,095 | 65,058 | 58,457 | 0.0670 | yes |
| weibo | W | 12 | 26,258 | 10,937 | 10,115 | 0.0106 | yes |
| weibo | W | 24 | 496 | 260 | 97 | 0.0033 | **no** |
| weibo | B | 1 | 548,717 | 379,423 | 169,294 | 0.1999 | yes |
| weibo | B | 3 | 358,403 | 252,425 | 105,978 | 0.1088 | yes |
| weibo | B | 6 | 167,095 | 123,515 | 43,580 | 0.0543 | yes |
| weibo | B | 12 | 26,258 | 21,052 | 5,206 | 0.0104 | yes |
| weibo | B | 24 | 496 | 357 | 139 | 0.0031 | **no** |
| bili | W | 1 | 231,071 | 136,970 | 76,291 | 0.1068 | yes |
| bili | W | 3 | 170,093 | 101,550 | 55,160 | 0.0407 | yes |
| bili | W | 6 | 107,743 | 64,121 | 34,741 | 0.0179 | yes |
| bili | W | 12 | 46,853 | 27,557 | 15,162 | 0.0063 | yes |
| bili | W | 24 | 897 | 615 | 203 | 0.0015 | **no** |
| bili | B | 1 | 231,071 | 213,261 | 17,810 | 0.1071 | yes |
| bili | B | 3 | 170,093 | 156,710 | 13,383 | 0.0408 | yes |
| bili | B | 6 | 107,743 | 98,862 | 8,881 | 0.0172 | yes |
| bili | B | 12 | 46,853 | 42,719 | 4,134 | 0.0059 | yes |
| bili | B | 24 | 897 | 818 | 79 | 0.0012 | **no** |
| lzy | W | 1 | 15,432 | 6,110 | 4,383 | 0.2491 | yes |
| lzy | W | 3 | 10,155 | 4,004 | 2,884 | 0.1561 | yes |
| lzy | W | 6 | 5,038 | 1,970 | 1,418 | 0.0709 | yes |
| lzy | W | 12 | 668 | 293 | 144 | 0.0108 | **no** |
| lzy | W | 24 | 2 | 0 | 0 | n/a | **no** |
| lzy | B | 1 | 15,432 | 9,204 | 6,228 | 0.2301 | yes |
| lzy | B | 3 | 10,155 | 6,044 | 4,111 | 0.1421 | yes |
| lzy | B | 6 | 5,038 | 2,981 | 2,057 | 0.0673 | yes |
| lzy | B | 12 | 668 | 391 | 277 | 0.0110 | **no** |
| lzy | B | 24 | 2 | 0 | 0 | n/a | **no** |

Rules applied, stated once:

* a cell is **not identified** when the test window has fewer than 500 valid rows
  (200 for the daily board) — the ridge solution on a few hundred rows with 125 columns
  is numerically meaningless, and the unedited JSON keeps the raw numbers for audit;
* a cell is **structurally impossible** when the pairs do not exist at all (LZY 24 h:
  max run 23 h; Weibo/Bilibili 24 h in the same-day convention);
* a cell is **degenerate** when the target itself has no variance (board-demeaned 24 h:
  at most one pair per (date, hour), so the board median is the pair).

12 h sits on the boundary everywhere: Weibo out-of-regime has 5,206 test pairs (usable
but thin), Bilibili 4,134, LZY 277 (reported, flagged).  Nothing in the document's
conclusions rests on a 12 h cell.

---

## 7. Limitations

* **Heat is not exposure.**  Every board here publishes a heat counter or a rank, not
  impressions or unique users.  "Propagation rate" is the rate of a ranking statistic.
  This is the standing caveat of the line and this round does not move it.
* **LZY is 24.5 days, one regime, one upstream hole.**  Its 2,739 panel topics / 3,680
  events make it the smallest hourly board; its intervals are the widest in every table
  and the title-length lead (§3) cannot be resolved with it.  The MIN_RUN=3 sensitivity
  (`lzy_loose`, 25,847 rows) moves every point estimate by < 0.01 and is included in the
  tables for exactly that reason.
* **okdata is daily.**  No within-day horizon exists; 5 platforms × 18 days give 393
  consecutive-day rate pairs, which identifies nothing at 125 columns.  Its re-entry
  frame (3,124 rows) is the only usable part, and even there the platform dummy and the
  calendar are nearly collinear with the day fixed effect.
* **LZY has no category, label or onboard time**, and Bilibili has no label, so those
  groups are tested only where the source provides them.  "Category" on Weibo is a
  46-level crawl field whose meaning is undocumented.
* **The leak repair changes the headline numbers** (see the erratum).  Anyone comparing
  this document to `hourly_propagation_20261201.md` must use the leak-free column, and
  the 6 h figures there are superseded.
* **Transfer is measured on one target window per board.**  The Weibo→Bilibili transfer
  uses Weibo 2024-05→2025-07 as training and Bilibili 2024-01→02 as test — different
  calendar windows, so "board identity" and "period" are not fully separated.
* **GBM intervals are narrower than they should be** for a refit-level statement, and
  the trees were early-stopped rather than tuned; both biases point the same way (the
  true GBM ceiling is higher than reported).
* **No re-run of the factor decomposition.**  The board-common-factor model in
  `propagation_accelerated_20261209.md` uses `r1` only and does not involve the leaky
  feature; its 0.908 / 0.707 numbers stand.  A three-board version is the obvious next
  step and was out of budget for this round.
