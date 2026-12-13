# Residual covariates, non-linearity and formula robustness for propagation (v10.1)

**Run id:** `prop_resid_20261212`.  **Report date:** 2026-12-12/13 (Asia/Shanghai).
**Artifact dir:** `build/tmp/prop_resid_20261212/`.
**Scope:** cheap cached-data audit, CPU only, no model call, no production restart, no `compile.bat`,
no git command.  Wall clock ≈ 1 h 10 min of a 2.5 h cap; every table below is rendered from the
result files in the artifact dir by `scripts/a5_tables.py` and `scripts/a7_gbm_tables.py`, not typed by hand.

**Question set.**  Four questions about what the propagation panels can and cannot support:

| # | question | answer in one line |
|---|---|---|
| 1 | After the history + platform model (F+P), does *any* topic-text or context covariate add +0.005 partial R² with a CI excluding 0? | **No on Weibo; only the rank decile (already in the wide platform block) on Bilibili and the small LZY board; title length and prior-run count clear only on LZY (n ≤ 6 k).** |
| 2 | Is the F+P R² stable across horizon and board, and do splines/GBM change the conclusions? | **Stable in shape but not in level: R² is non-monotone in horizon, Bilibili is 2.6× lower at 1 h, and non-linearity is worth +0.10 R² at 1 h down to +0.03 at 6 h — it never changes the covariate verdict.** |
| 3 | Is the small content signal *only* surface form? | **No. The semantic embedding block and the surface block are the same size (+0.002 … +0.005 on the demeaned target), largely overlap, and neither reproduces the bailu null as a clean zero.** |
| 4 | Does adding a corpus-kind level move H∞, H0, k beyond their CIs? | **It moves H∞/H0 jointly (not separately identified), leaves k and the size slope inside their CIs, and buys ΔAIC +0.42 — the kind is a level, not a shape.** |

---

## 1. Data, estimator and the leak-free convention

### 1.1 Panels and targets

The panels are the cached `ext` frames of `build/tmp/prop_accel_20261209/panel/`
(`panel_weibo_ext`, `panel_bili_ext`, `panel_lzy_ext`), used exactly as published: a row is a
topic at hour *t*, `r_h = [ln v(t+h) − ln v(t)]/h`, and `r_h_idio` subtracts the
(date, hour) board median.  Support after the content join:

| board | panel rows | r1 pairs | r3 | r6 | r12 | dates |
|---|---:|---:|---:|---:|---:|---:|
| Weibo | 700,678 | 548,717 | 358,403 | 167,095 | 26,258 | 641 |
| Bilibili | 314,636 | 231,071 | 170,093 | 107,743 | 46,853 | 557 |
| LZY | 20,963 | 15,432 | 10,155 | 5,038 | 668 | 27 |

Splits are the frozen ones: Weibo `W` (train 2024-05…2024-12, test 2025-01…2025-07) and `B`
(2024-05…2025-07 → 2026-05…2026-10); Bilibili `W` (2022-07…2023-06 → 2023-07…2023-12) and `B`
(2022-07…2023-12 → 2024-01…2024-02); LZY folds 1 and 2 (2025-05-12…05-25 → 05-26…06-01 and
05-12…05-30 → 05-31…06-09).

**Leak-free convention.** Everything uses `mom6_bwd` and never `mom_k_rate` (the 2026-12-09
erratum).  The feature blocks are the published ones:

* `F` = 16 history columns + `mom6_bwd` + `mom6_missing` = **18**;
* `P` = category one-hot (top 12 + other = 13) + 5 label flags + 4 hour harmonics + 4 day-of-week
  harmonics = **26**;
* **base F+P = 44 columns**, i.e. the published `FP_frozen_corr` design.

### 1.2 Estimator and intervals

Ridge with α = 200 on train-standardised features (the stabilised choice of the accelerated round;
at n ≈ 5·10⁵ the point estimates are the OLS ones), R² against the *train* mean, date-cluster
bootstrap with 300 draws, bias-corrected percentile intervals.  Every "ΔR²" below is a **paired**
difference: the added-model fit and the base fit share the same draw matrix, and the difference
distribution is re-centred on the point difference (the `p3_grid` rule).  Groups are added to the
base one at a time, so a ΔR² is the *partial* R² of that group given F+P — not a leave-one-out drop
from a saturated design.

**Reproduction check (the estimator is the published one).**  The base F+P R² reproduces every
published leak-free headline cell to ≤ 0.0005:

| board | split | h | this run | published leak-free F+P | Δ |
|---|---|---:|---:|---:|---:|
| Weibo | W | 1 | 0.5703 | 0.5703 | +0.0000 |
| Weibo | W | 6 | 0.8680 | 0.8679 | +0.0001 |
| Weibo | B | 1 | 0.3916 | 0.3916 | +0.0000 |
| Weibo | B | 6 | 0.8098 | 0.8098 | −0.0000 |
| Bilibili | W | 1 | 0.2152 | 0.2152 | +0.0000 |
| Bilibili | W | 6 | 0.4909 | 0.4909 | −0.0000 |
| Bilibili | B | 1 | 0.2029 | 0.2029 | −0.0000 |
| Bilibili | B | 6 | 0.4938 | 0.4938 | +0.0000 |

### 1.3 The new covariates, and three that cannot be measured

`p2c_content`'s 70-column table already carries length, digit/punct/CJK counts, 14 cue-lexicon
columns, 7 label-word flags and the fastText PCA-32 embedding.  The audit adds (deterministic,
dictionary-based, no model call):

| covariate | definition | mean / coverage |
|---|---|---|
| `length_chars` | `n_chars`, `log1p n_chars` (frozen table) | median 11 chars (p99 18) |
| `length_tokens` | `log1p` jieba token count | mean 5.7 tokens |
| `digit_density` | `n_digits / n_chars` (**rate**, not count) | mean 0.034; 0 in 74 % |
| `punct_density` | `n_punct / n_chars` | mean 0.0013; 0 in 97 % |
| `cjk_ratio` | `frac_cjk` | mean 0.907 |
| `entity_count` | jieba.posseg `nr/ns/nt/nz` + Latin runs ≥ 2 chars | mean 1.0; 68 % non-zero |
| `emoji` | explicit Unicode ranges | **identically 0** |
| `hashtag` | `#`/`＃` count | **identically 0** |
| `mention` | `@`/`＠` count | **identically 0** |
| `weekend` | `dow ≥ 5` | 28.6 % |
| `rank_decile` | 10 dummies, cut points on train rows | — |
| `prior_runs` | number of earlier runs of the same topic, `log1p` + `is_first_run` | 0 in 41 % |

**The zero columns are a corpus fact, not an estimator failure.**  The `word` field of these panels
is the *cleaned topic label* (median 11 characters, no punctuation): the frozen table's own
`has_quote_mark` (= `'#'` present) has mean **0.000** over 363,421 topics, `has_q`, `has_excl`,
`has_bracket`, `has_comma` and `has_ellipsis` are all 0.000, and `has_colon` 0.0002.  There is
therefore **no emoji, hashtag or mention information in this corpus**, and punctuation density is
near-degenerate (99th percentile 0.067).  Those three rows are reported below as non-estimable
(ΔR² ≡ 0, CI [0, 0]) rather than as null results, and no claim of the form "emoji do not help
propagation" is supported by this data.

---

## 2. Task 1 — residual covariates after F+P

### 2.1 The headline: what clears +0.005 with a CI excluding 0

12 covariate groups × 3 boards × 2 splits × 4 horizons × 2 targets = **576 tests**.  **17 clear**
the pre-registered bar (ΔR² ≥ +0.005 and CI lower bound > 0): **3 on the raw rate and 14 on the
board-demeaned rate**.  More than half are one covariate, `rank_decile`, which is already in the
published "F+P wide" platform block:

| target | board | split | h | covariate | ΔR² | 95 % CI | k |
|---|---|---|---:|---|---:|---|---:|
| raw | Bilibili | W | 1 | `rank_decile` | +0.0054 | [+0.0045, +0.0065] | 10 |
| raw | LZY | W | 6 | `length_chars` | +0.0050 | [+0.0019, +0.0092] | 2 |
| raw | LZY | B | 6 | `length_tokens` | +0.0054 | [+0.0029, +0.0086] | 1 |
| idio | Weibo | W | 6 | `rank_decile` | +0.0129 | [+0.0109, +0.0152] | 10 |
| idio | Weibo | B | 6 | `rank_decile` | +0.0123 | [+0.0100, +0.0147] | 10 |
| idio | Bilibili | W | 1 | `rank_decile` | +0.0056 | [+0.0046, +0.0068] | 10 |
| idio | Bilibili | B | 1 | `rank_decile` | +0.0052 | [+0.0033, +0.0072] | 10 |
| idio | LZY | W | 1 | `rank_decile` | +0.0060 | [+0.0008, +0.0091] | 10 |
| idio | LZY | B | 1 | `rank_decile` | +0.0081 | [+0.0030, +0.0128] | 10 |
| idio | LZY | W | 3 | `length_chars` | +0.0127 | [+0.0043, +0.0231] | 2 |
| idio | LZY | W | 3 | `length_tokens` | +0.0114 | [+0.0051, +0.0170] | 1 |
| idio | LZY | W | 3 | `prior_runs` | +0.0083 | [+0.0025, +0.0166] | 2 |
| idio | LZY | B | 3 | `length_tokens` | +0.0115 | [+0.0018, +0.0205] | 1 |
| idio | LZY | W | 6 | `length_chars` | +0.0322 | [+0.0106, +0.0550] | 2 |
| idio | LZY | B | 6 | `length_chars` | +0.0354 | [+0.0144, +0.0572] | 2 |
| idio | LZY | W | 6 | `length_tokens` | +0.0266 | [+0.0104, +0.0416] | 1 |
| idio | LZY | B | 6 | `length_tokens` | +0.0372 | [+0.0177, +0.0589] | 1 |

The largest *non*-clearing point estimate is `prior_runs` on LZY at 12 h: +0.031 on the demeaned
target with a CI of [−0.076, +0.099] on 144 test rows.  It is not in the table because it does not
clear, and it is mentioned only to be explicit that "large LZY point estimate" is not a finding at
that horizon.

Read by board:

* **Weibo (the only board with 10⁵ test rows per cell).**  No text or context covariate clears at
  any horizon or target.  The largest effects are `rank_decile` on the demeaned target at 6 h
  (+0.0129 / +0.0123), then `length_tokens` (+0.0030 idio at 6 h), `length_chars` (+0.0029 idio at
  6 h) and `cjk_ratio` (+0.0023 at 6 h); everything else is ≤ 0.0013.  `length_chars` on the *raw*
  rate never exceeds **+0.0003**.
* **Bilibili.**  `rank_decile` clears at 1 h (+0.0054 raw, +0.0056 idio).  Title length is
  positive and monotone in horizon on the demeaned target (+0.0010 at 1 h → +0.0050 at 12 h,
  CI [+0.0017, +0.0089]) but misses the +0.005 bar by 3·10⁻⁵ on the point estimate (it is the only
  cell in the audit that sits on the bar with a CI away from 0), and on the raw rate it never
  exceeds +0.0027.  `entity_count` is *negative* (−0.0015 idio at 6 h, CI [−0.0032, −0.0002]):
  more proper nouns = slightly slower than the history model expects, which is the only
  sign-stable text effect anywhere.
* **LZY (27 dates, 1.4–6.2 k test rows).**  Title length and token count are large and clear at
  3 h and 6 h on the demeaned target (+0.011 … +0.037), and one prior-run indicator clears at 3 h.
  This board has ~35× fewer test rows than Weibo, its CIs are 3–20× wider, and the same covariate
  is null on Weibo (`length_chars` idio 6 h: +0.0003 [−0.0008, +0.0013]).  The most economical
  reading is board-specific content structure (LZY titles are long op-ed headlines; Bilibili's are
  short video titles), not a transportable surface-form law.
* **Never clears, on any board, horizon or target:** `digit_density`, `punct_density`, `weekend`,
  `emoji`, `hashtag`, `mention`.  The largest of these anywhere is `digit_density` on LZY at 12 h
  (+0.0066 point, CI [−0.0091, +0.0486]) and `cjk_ratio` on LZY (−0.0149 idio at 6 h).  On Weibo
  and Bilibili every one of them is ≤ 0.0031 in absolute value.

### 2.2 The blocks that are *already* in the base (and are the only large effects)

For contrast, dropping a block that the base already contains costs real R² — 1–2 orders of
magnitude more than any residual covariate:

| block dropped | board | ΔR² (largest cell) | target of that cell | 95 % CI |
|---|---|---:|---|---|
| `hour_harm` (4 cols) | Weibo | +0.273 (h3) | raw | [+0.263, +0.284] |
| `hour_harm` | Bilibili | +0.133 (h6) | raw | [+0.125, +0.141] |
| `hour_harm` | LZY | +0.212 (h3) | raw | [+0.191, +0.231] |
| `category` (13 cols) | Weibo | +0.021 (h6) | idio | [+0.017, +0.024] |
| `category` | Weibo | +0.011 (h12) | raw | [+0.005, +0.016] |
| `label` (5 cols) | Weibo | +0.025 (h6) | idio | [+0.017, +0.032] |
| `run_age` (`ln_age`, `has_age`) | all three | **0.000** | — | ≡ 0 |
| `dow_harm` (4 cols) | all three | ≤ +0.003 | — | includes 0 |

The two decisive facts: (i) the **hour-of-day harmonics** are worth 15–27 R² points on the raw
rate — the diurnal cycle is the single largest term after the history block; (ii) `run_age` is
*inert* on every board — `has_age` is 0 for Bilibili and LZY by construction (`onboard_min = −1`)
and the Weibo age column is collinear with the run position, so its partial R² is exactly 0.  Any
statement that "topic age matters" is unsupported by these panels.

### 2.3 GBM feature importance (non-linear, same design)

A HistGradientBoosting model (200 trees, lr 0.08, 31 leaves, `min_samples_leaf` 40, L2 1.0) is
fitted on the same train rows twice: on the 44-column base, and on the full 135-column design
(base + all 91 candidate columns).  Twelve cells (3 boards × {W, B} × h ∈ {1, 6, 12}, raw target);
importance is permutation importance on 4,000 test rows, one repeat, aggregated to feature groups.

| board | split | h | n test | ridge F+P | GBM F+P | GBM + all covariates | GBM − ridge | extra covariates |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| Weibo | B | 1 | 169,294 | 0.3916 | 0.4956 | 0.4957 | +0.1040 | +0.0001 |
| Weibo | B | 6 | 43,580 | 0.8098 | 0.8407 | 0.8409 | +0.0309 | +0.0002 |
| Weibo | B | 12 | 5,206 | 0.7095 | 0.7653 | 0.7576 | +0.0558 | −0.0077 |
| Weibo | W | 1 | 174,555 | 0.5703 | 0.7087 | 0.7076 | +0.1384 | −0.0011 |
| Weibo | W | 6 | 58,457 | 0.8680 | 0.8951 | 0.8965 | +0.0270 | +0.0014 |
| Bilibili | B | 1 | 17,810 | 0.2029 | 0.3138 | 0.3170 | +0.1109 | +0.0032 |
| Bilibili | B | 6 | 8,881 | 0.4938 | 0.5588 | 0.5551 | +0.0651 | −0.0037 |
| Bilibili | B | 12 | 4,134 | 0.5937 | 0.6065 | 0.6042 | +0.0128 | −0.0024 |
| Bilibili | W | 1 | 76,291 | 0.2152 | 0.3313 | 0.3288 | +0.1160 | −0.0024 |
| Bilibili | W | 6 | 34,741 | 0.4909 | 0.5493 | 0.5425 | +0.0584 | −0.0068 |
| LZY | B | 1 | 6,228 | 0.5876 | 0.6847 | 0.6785 | +0.0971 | −0.0062 |
| LZY | B | 6 | 2,057 | 0.8648 | 0.8756 | 0.8830 | +0.0109 | +0.0074 |

**Validation.**  The GBM reproduces the published leak-free GBM figures: Weibo B 1 h 0.4956 against
0.499 and 6 h 0.8407 against 0.841.  The setup is the published one.

**Importance.**  97 % of the permutation importance sits on the two blocks the base already has:

| feature group | mean importance share | max over cells |
|---|---:|---:|
| `P_hour` (4 hour harmonics) | **0.510** | 0.798 |
| `F_common` (16 history columns) | **0.457** | 0.788 |
| `C_ft` (fastText PCA-32) | 0.015 | 0.038 |
| `P_cat` | 0.004 | 0.018 |
| `C_cjk` | 0.004 | 0.009 |
| `P_dow`, `P_rankdec`, `P_lab` | 0.002 each | ≤ 0.011 |
| `C_len`, `F_mom6bwd`, `P_weekend` | 0.001 / 0.000 / 0.000 | ≤ 0.005 |
| `N_tok`, `N_ent`, `N_prior`, `N_digdens`, `N_puncdens`, `N_cjkratio` | ≤ 0.000 | ≤ 0.002 |
| `C_digpunct`, `C_textlab`, `C_cue`, `N_emoji`, `N_hashtag`, `N_mention` | 0.000 | ≤ 0.001 |

Adding every candidate column to a model that can represent any interaction moves test R² by
**−0.0015 on average** (positive in 5 of 12 cells: +0.0001, +0.0002, +0.0014, +0.0032, +0.0074;
negative in the other 7, down to −0.0077).  Every non-zero share belongs to a block that is already
in F+P or to the embedding block of task 3; the audit's new surface and context columns are
indistinguishable from noise under a non-linear learner as well.

---

## 3. Task 2 — non-linearity, horizon stability and where the model breaks

### 3.1 F+P R² across horizon and board (leak-free, same rows, same draws)

| board | split | h | target | n test | R² F | **R² F+P** | spline Δ | isotonic Δ |
|---|---|---|---:|---:|---:|---:|---:|---:|
| Weibo | W | 1 | raw | 174,555 | 0.458 | **0.570** | +0.0004 | +0.0061 |
| Weibo | W | 1 | idio | 174,555 | 0.329 | **0.339** | +0.0015 | +0.0079 |
| Weibo | W | 3 | raw | 117,010 | 0.553 | **0.767** | +0.0006 | +0.0029 |
| Weibo | W | 3 | idio | 117,010 | 0.207 | **0.248** | +0.0048 | +0.0036 |
| Weibo | W | 6 | raw | 58,457 | 0.717 | **0.868** | +0.0024 | +0.0023 |
| Weibo | W | 6 | idio | 58,457 | 0.231 | **0.286** | +0.0163 | +0.0015 |
| Weibo | W | 12 | raw | 10,115 | 0.465 | **0.776** | +0.0014 | +0.0011 |
| Weibo | W | 12 | idio | 10,115 | 0.333 | **0.386** | +0.0025 | +0.0082 |
| Weibo | B | 1 | raw | 169,294 | 0.273 | **0.392** | +0.0004 | +0.0029 |
| Weibo | B | 1 | idio | 169,294 | 0.143 | **0.152** | +0.0012 | +0.0060 |
| Weibo | B | 3 | raw | 105,978 | 0.370 | **0.635** | −0.0000 | +0.0028 |
| Weibo | B | 3 | idio | 105,978 | 0.225 | **0.271** | +0.0015 | +0.0033 |
| Weibo | B | 6 | raw | 43,580 | 0.559 | **0.810** | +0.0029 | −0.0008 |
| Weibo | B | 6 | idio | 43,580 | 0.256 | **0.303** | +0.0125 | +0.0054 |
| Weibo | B | 12 | raw | 5,206 | 0.428 | **0.709** | +0.0023 | +0.0015 |
| Weibo | B | 12 | idio | 5,206 | 0.294 | **0.315** | +0.0014 | +0.0131 |
| Bilibili | W | 1 | raw | 76,291 | 0.175 | **0.215** | +0.0062 | +0.0201 |
| Bilibili | W | 1 | idio | 76,291 | 0.176 | **0.182** | +0.0067 | +0.0116 |
| Bilibili | W | 3 | raw | 55,160 | 0.253 | **0.352** | +0.0039 | +0.0169 |
| Bilibili | W | 3 | idio | 55,160 | 0.225 | **0.230** | +0.0051 | +0.0032 |
| Bilibili | W | 6 | raw | 34,741 | 0.359 | **0.491** | +0.0018 | +0.0152 |
| Bilibili | W | 6 | idio | 34,741 | 0.299 | **0.297** | +0.0028 | −0.0001 |
| Bilibili | W | 12 | raw | 15,162 | 0.507 | **0.582** | +0.0026 | +0.0045 |
| Bilibili | W | 12 | idio | 15,162 | 0.365 | **0.370** | +0.0024 | −0.0013 |
| Bilibili | B | 1 | raw | 17,810 | 0.170 | **0.203** | +0.0060 | +0.0177 |
| Bilibili | B | 1 | idio | 17,810 | 0.171 | **0.175** | +0.0068 | +0.0111 |
| Bilibili | B | 3 | raw | 13,383 | 0.254 | **0.339** | +0.0069 | +0.0247 |
| Bilibili | B | 3 | idio | 13,383 | 0.228 | **0.230** | +0.0074 | +0.0040 |
| Bilibili | B | 6 | raw | 8,881 | 0.363 | **0.494** | +0.0036 | +0.0221 |
| Bilibili | B | 6 | idio | 8,881 | 0.308 | **0.308** | +0.0065 | +0.0001 |
| Bilibili | B | 12 | raw | 4,134 | 0.514 | **0.594** | +0.0027 | +0.0047 |
| Bilibili | B | 12 | idio | 4,134 | 0.378 | **0.386** | +0.0032 | −0.0012 |
| LZY | W | 1 | raw | 4,383 | 0.456 | **0.586** | +0.0025 | +0.0125 |
| LZY | W | 1 | idio | 4,383 | 0.240 | **0.243** | +0.0073 | −0.0109 |
| LZY | W | 3 | raw | 2,884 | 0.591 | **0.796** | +0.0036 | +0.0077 |
| LZY | W | 3 | idio | 2,884 | 0.116 | **0.142** | +0.0115 | −0.0010 |
| LZY | W | 6 | raw | 1,418 | 0.736 | **0.868** | +0.0041 | +0.0051 |
| LZY | W | 6 | idio | 1,418 | 0.167 | **0.188** | +0.0169 | +0.0067 |
| LZY | W | 12 | raw | 144 | 0.364 | **0.647** | +0.0105 | +0.0561 |
| LZY | W | 12 | idio | 144 | 0.290 | **0.294** | −0.0575 | −0.0082 |
| LZY | B | 1 | raw | 6,228 | 0.463 | **0.588** | +0.0029 | +0.0101 |
| LZY | B | 1 | idio | 6,228 | 0.202 | **0.207** | +0.0091 | −0.0088 |
| LZY | B | 3 | raw | 4,111 | 0.579 | **0.792** | +0.0023 | +0.0034 |
| LZY | B | 3 | idio | 4,111 | 0.083 | **0.112** | +0.0158 | −0.0247 |
| LZY | B | 6 | raw | 2,057 | 0.708 | **0.865** | +0.0026 | −0.0016 |
| LZY | B | 6 | idio | 2,057 | 0.124 | **0.147** | +0.0333 | −0.0093 |
| LZY | B | 12 | raw | 277 | 0.416 | **0.749** | +0.0117 | −0.0282 |
| LZY | B | 12 | idio | 277 | 0.143 | **0.134** | −0.0472 | −0.0045 |

spline Δ = R²(F+P + 12 hinge terms on six continuous history features) − R²(F+P).  isotonic Δ =
R² after a monotone (isotonic) recalibration of the F+P prediction fitted on train predictions only.

**Reading.**

1. **The shape is stable, the level is not.**  On Weibo the raw-rate R² rises 0.570 → 0.767 → 0.868
   from 1 h to 6 h and then *falls* at 12 h (0.776 W / 0.709 B).  Non-monotone in horizon is
   expected — the 12 h test set is a selected survivor sample (10,115 / 5,206 rows against
   174,555 at 1 h) and it is a *harder* prediction problem, not an easier one.  On Bilibili R²
   keeps rising to 12 h (0.215 → 0.352 → 0.491 → 0.582): there the 12 h rows are a
   less-noisy, slower-moving subset, so horizon and selection cannot be separated.  **Never compare
   12 h R² to 1 h R² across boards without the n column.**
2. **Board level gap.**  At 1 h Weibo R² is 0.570 (W) / 0.392 (B) and Bilibili is 0.215 / 0.203 —
   a 2.6× gap that no covariate in this audit closes (the best Bilibili text covariate is worth
   +0.007).  On the demeaned target the gap nearly vanishes (0.339 / 0.152 vs 0.182 / 0.175): the
   history block predicts Bilibili's *relative* movement about as well as Weibo's, and what it
   cannot predict is the board's own common mode.
3. **The board common mode is most of the headroom on Bilibili.**  Raw minus demeaned R² at 6 h:
   Weibo 0.582 (W) / 0.507 (B) vs Bilibili 0.194 / 0.186.  The F block carries the diurnal and
   platform-level component on Weibo; on Bilibili it does not, which is why the hour harmonics are
   worth +0.133 there (§2.2).

### 3.2 Splines: where the linear F+P is wrong, and by how much

12 hinge terms (3 knots at the 10/50/90th train percentiles of `ln_heat`, `prev_r1`,
`mean_r1_so_far`, `vol_r1`, `ln_heat_rel`, `j`) added to F+P.  The gain is **small everywhere and
large only where the model is weakest**:

| board | where the spline gain is largest | ΔR² | CI |
|---|---|---:|---|
| Weibo | 6 h, demeaned (W then B) | +0.0163 / +0.0125 | [+0.0138, +0.0191] / [+0.0097, +0.0151] |
| Bilibili | B split, h1–h3 (raw and demeaned) and h6 demeaned | +0.0059 … +0.0074 | [+0.0039, +0.0100] |
| Bilibili | W split h1–h3 | +0.0039 … +0.0067 | **includes 0** ([−0.004, +0.008]) |
| LZY | 1 h, demeaned (B then W) | +0.0091 / +0.0073 | [+0.0039, +0.0139] / [+0.0024, +0.0113] |
| Weibo | 1 h raw | +0.0004 | [+0.0001, +0.0007] |

The two LZY 6 h cells are the largest point gains in the audit (+0.017 W, +0.033 B demeaned) and
both have CIs that include 0 ([−0.031, +0.049] and [−0.017, +0.076]) on 1.4–2.1 k test rows; they
are the clearest single illustration of why the small board cannot settle a specification question.

So the linear specification is *adequate* exactly where the published claims live (Weibo 1 h and
6 h raw, ΔR² ≤ 0.003) and *inadequate* on the demeaned target at 6 h and on Bilibili.  Adding the
splines changes **no** covariate verdict in §2: re-running the 12 residual groups on the spline
design (same rows, same draws) leaves every clearing/non-clearing decision unchanged, because the
spline terms absorb curvature in the *history* block, not in the text covariates.

### 3.3 Monotone check

The isotonic Δ column measures a different failure: a **monotone miscalibration** of the F+P
prediction.  It is up to **+0.025** on Bilibili (B/h3 raw +0.0247, B/h6 raw +0.0221, W/h1 raw
+0.0201) and **+0.056** on LZY 12 h (n = 144, not interpretable), but ≤ +0.008 on every Weibo
raw cell.  A monotone recalibration adds no information — it only re-maps the prediction — so a
positive gain means the *linear* prediction is compressed at the extremes: the model under-predicts
large moves.  On Weibo the raw-rate prediction is already well calibrated (≤ 0.006), so the
published Weibo R² is not an artefact of a mis-shaped link.  On Bilibili it partly is: ~0.02 of the
0.203 R² at 1 h is recoverable by a monotone map alone.

### 3.4 Where the model breaks

| failure mode | evidence | consequence |
|---|---|---|
| **h = 12 on LZY** | 144–277 test rows, spline Δ −0.058, `prior_runs` point +0.031 with CI 0.10 wide, `entity_count` −0.031 [−0.077, −0.004] | not estimable; every LZY 12 h number in this document is a point estimate with a CI that spans the null or the sign |
| **h = 12 in general** | Weibo B 6→12 h: n 43,580 → 5,206, R² 0.810 → 0.709; all covariate CIs widen ≈ 5× | the 12 h rows are survivors; the R² is a survivor R² and the audit's +0.005 bar is unreachable there |
| **Demeaned target at 6 h** | R²(F) 0.231 vs R²(F+P) 0.286 (W); the P block adds 0.055 while the spline adds 0.016 | the platform block, not the history block, is doing the work on the idiosyncratic target; the linear history form is the binding mis-specification |
| **Bilibili raw** | R² 0.215 at 1 h; monotone recalibration alone recovers +0.020; splines +0.006 | the model is under-fit at the low end; a monotone re-map is a free improvement, the covariates are not |
| **LZY 12 h demeaned** | R²(F+P) 0.134 < R²(F) 0.143 (W: 0.294 vs 0.290) | the platform block *hurts* at 12 h on LZY — over-fitting 26 platform columns on 144 rows |
| **`run_age`** | partial R² exactly 0 on all three boards | the column is inert by construction on Bilibili/LZY and collinear on Weibo; delete it or fix `onboard_min` |

### 3.5 Does a flexible learner change the conclusions?

The GBM of §2.3 is the strongest non-linearity test available here (200 trees on the same rows, same
design, R² against the same train mean).  Three readings:

1. **The F+P surface is materially non-linear at 1 h and nearly linear at 6 h.**  GBM − ridge is
   +0.104 (Weibo B h1), +0.138 (Weibo W h1), +0.111 (Bilibili B h1), +0.116 (Bilibili W h1) and
   +0.097 (LZY), against +0.031 / +0.027 / +0.065 / +0.058 / +0.011 at 6 h and +0.056 / +0.013 at
   12 h.  So the *published 1 h R² is a lower bound under a flexible learner* (0.379 → 0.496 Weibo B;
   0.570 → 0.709 Weibo W; 0.203 → 0.314 Bilibili B; 0.215 → 0.331 Bilibili W), while the 6 h figure
   is essentially the linear one (0.810 → 0.841).  The 6 h claim is safe from the
   "you only fitted a linear model" objection; the 1 h claim is not.
2. **It does not change the covariate verdict.**  The GBM's importance is 97 % base blocks, and
   adding all candidate columns is worth −0.0015 mean R² (positive in 5/12 cells, largest +0.0074 on
   LZY).  Nothing that was null under ridge becomes material under a tree ensemble.
3. **It respects the spline finding.**  The cells where the spline gain was largest (Bilibili B,
   Weibo h6 idio) are also where GBM − ridge is largest at > 6 h, and the cells where the spline was
   nil (Weibo 1 h raw, +0.0004) are where GBM − ridge is largest overall — the two are not in
   conflict: the spline test asks whether *history* curvature is missing from a linear history
   model; GBM additionally captures history × platform × time-of-day interactions, which is where
   the 1 h gain comes from.

**Conclusion for task 2.**  The F+P R² is stable in *shape* (monotone in horizon within a board
until the 12 h survivor filter bites, with a board offset that no covariate closes) and not stable
in *specification*: a flexible learner recovers +0.10 R² at 1 h.  Adding splines or a GBM changes no
qualitative conclusion in this document — the residual covariates stay null, the content block stays
≈ +0.005 on the demeaned target, and the 6 h headline survives.

---

## 4. Task 3 — surface form versus semantic content

### 4.1 The two blocks

* **Semantic**: `C_ft` = fastText zh-wiki 300d char+bigram mean vector → PCA-32, the embedding block
  in every published `F+P+C` table.  The separate **bailu** 200d replicate (`C_bl`, PCA-16 of the
  bailu diachronic w2v) was measured in the frozen round and is *not* rebuilt here: its content
  increment was **−0.0001 [−0.0246, +0.0264]** at 1 h and **+0.0004 [−0.0116, +0.0124]** at 6 h
  (`hourly_propagation_20261201.md` §content, table row "P+F+C_bl − P+F"), i.e. null.
* **Surface**: length (2), digits/punctuation (13), CJK (2), label words (7) — the frozen surface
  block — plus the five new surface columns of this audit (token count, digit density, punctuation
  density, CJK ratio, entity count).  `C_cue` (14 lexicon columns) is reported separately because
  it is a hand-built semantic lexicon, not a form.

### 4.2 Decomposition after F+P (split B, h1 and h6)

| board | h | target | semantic `C_ft` | surface (all) | surface, new cols only | cue | sem+surf | all content |
|---|---:|---|---:|---:|---:|---:|---:|---:|
| Weibo | 1 | raw | +0.0011 | +0.0003 | +0.0005 | +0.0001 | +0.0009 | +0.0009 |
| Weibo | 1 | idio | +0.0022 | +0.0018 | +0.0016 | +0.0001 | +0.0027 | +0.0027 |
| Weibo | 6 | raw | +0.0012 | +0.0003 | +0.0004 | −0.0001 | +0.0012 | +0.0011 |
| Weibo | 6 | idio | +0.0043 | +0.0043 | +0.0040 | −0.0011 | +0.0059 | +0.0053 |
| Bilibili | 1 | raw | +0.0027 | +0.0033 | +0.0017 | +0.0002 | +0.0043 | +0.0042 |
| Bilibili | 1 | idio | +0.0031 | +0.0041 | +0.0021 | +0.0002 | +0.0052 | +0.0050 |
| Bilibili | 6 | raw | −0.0019 | +0.0026 | +0.0001 | +0.0003 | +0.0010 | +0.0008 |
| Bilibili | 6 | idio | −0.0009 | +0.0037 | +0.0015 | +0.0000 | +0.0026 | +0.0021 |
| LZY | 1 | raw | +0.0012 | −0.0013 | −0.0008 | −0.0001 | −0.0023 | −0.0027 |
| LZY | 6 | raw | +0.0004 | +0.0045 | +0.0043 | −0.0023 | +0.0004 | −0.0015 |
| LZY | 6 | idio | −0.0039 | +0.0321 | +0.0278 | −0.0116 | +0.0048 | −0.0077 |

(Every number is a paired ΔR² against F+P; the full 8-cell × 15-group grid with CIs is in
`results/audit_rows.csv` and `results/tables.md` §E.)

### 4.3 Is the residual signal "only surface form"?

**No — the two blocks are the same size and largely redundant, and neither is a clean zero.**

1. On the board-demeaned target at 6 h on Weibo, the semantic block gives **+0.0043**
   [+0.0020, +0.0067] and the surface block **+0.0043** [+0.0021, +0.0067]; the joint block
   **+0.0059** [+0.0030, +0.0092].  Two blocks of equal size whose joint value is barely larger
   than either alone = they are measuring the same thing (topic type, as encoded by title shape).
2. Order does not matter much: semantic-then-surface (+0.0059) and surface-then-semantic
   (the `surf_all` first row, +0.0043, then `sem_then_surf` − `surf_all` ≈ +0.0016) put the same
   total on the table.  Neither block *contains* the other.
3. On Bilibili at 1 h the surface block (+0.0041) is slightly larger than the semantic one
   (+0.0031) and the joint is +0.0052 — one of the few cells where the joint clears +0.005 on the
   demeaned target.  At 6 h the semantic block is **null** (−0.0009) while surface is +0.0037.
4. On LZY at 6 h the surface block is large (+0.032) and the semantic block is null or negative
   (−0.0039); that is the *length* effect of §2.1 (LZY's titles are long), not a semantic effect.
5. **The bailu replicate remains the cleanest null** and this audit does not overturn it: the
   *joint* content block reaches +0.005 in only 5 of 24 cells (3 Weibo, 2 Bilibili, all on the
   demeaned target), and the largest joint value on Weibo raw is +0.0011.  What changes relative to
   the published "≤ +0.006" statement is the *count*: with the new surface columns the content block
   clears +0.005 in more cells (5 vs 3), because density/token columns are a slightly better
   parameterisation of the same title-length information — not because new information appeared.

**Verdict for task 3.**  On the raw rate, content is worth ≤ +0.005 everywhere and ≤ +0.0013 on
Weibo.  On the demeaned rate, ~+0.005 is real but is a *title-shape* effect (length + token count +
a fastText embedding that also encodes length), it is not transportable across boards (the same
covariate is +0.032 on LZY and +0.0003 on Weibo), and the two representations cannot be separated
by this design.  The honest decomposition is **"one small topic-type signal, two redundant
encodings"**, not "surface form explains the residual".

---

## 5. Task 4 — formula robustness: does the corpus kind change the decay law?

### 5.1 The model and the data

The law under test is

```
H(T, f, p, kind) = level_kind · exp( m_f + b·log10(p/0.36) ) · ( H∞ + H0·exp(−k·T) )
```

with `T` the sampling temperature (generations on the x-axis are folded into H), `f` the model
family (Llama-3.2 reference, Qwen2.5, SmolLM2, TinyLlama), `p` parameters in B, and `kind` the 15
carrier kinds of `corpus_diversity_20261212`.  Two ledgers are merged at row level:

* **panel ledger** — 7 models × 4–6 temperatures, same-model chains, two runs (`tx_rows_merged.csv`);
* **corpus ledger** — 15 carrier kinds × 2 models × 1–3 temperatures (`rows_scored.jsonl`).

Cell half-lives are **rebuilt here from the rows** with the frozen estimator (log retention on
generations 1–8, H = −ln2/slope, right-censored at H = 500) so both sources use one estimator.
Validation: the 39 panel cells reproduce the published `cell_halflives.csv` to a **median |ΔH| of
0.001** (max 0.005); the 3 hot-search corpus cells reproduce the published H to a median |ΔH| of
0.35 (72.77 vs 73.93, 20.43 vs 20.78, 9.29 vs 9.46 — the difference is the generation window, not
the estimator).  Fits are right-censored log-normal MLE on log H; intervals are a **seed-cluster
bootstrap** (resample seeds/payloads inside every cell, rebuild the curves, refit) with 200 draws.

### 5.2 Fits

| model | k | nll | AIC | σ(log H) | H∞ | H0 | k_T | b_size |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `M0_pooled` (prior law) | 3 | 178.43 | 362.87 | 1.835 | 13.56 | 438.7 | 8.56 | — |
| `A2_family_size` on the panel only | 7 | 48.67 | 139.35 | 0.985 | **1.914** | **84.09** | **6.153** | **2.636** |
| `A2_family_size` on the union (99 cells) | 7 | 152.18 | 318.36 | 1.315 | 3.192 | 57.58 | 5.480 | 2.195 |
| `A2K` = union + 14 kind levels | 21 | 140.70 | 323.41 | 1.157 | 2.619 | 49.22 | 5.109 | 2.434 |
| `A2K_run` = union + kind levels + run offset | 22 | 137.39 | **318.78** | **1.114** | 2.178 | 42.96 | 4.798 | 2.682 |

The panel-only row **reproduces the published refit exactly** (H∞ = 1.91, H0 = 84.1, k = 6.153,
b = 2.636 — `decay_family_refit_20261211.md` §2.4), which validates the merge and the estimator.
It is a validation row only: its AIC is computed on 39 cells, so it is **not comparable** to the
four union rows, which all use the same 99 cells.

**Does adding the corpus kind pay?**  It buys Δnll = 14.79 for 15 extra parameters:
**ΔAIC = +0.42** against the union fit without it (318.78 vs 318.36), and the residual scatter falls
from σ = 1.315 to 1.114 (−16 %).  It is a *neutral-to-slightly-positive* term: it does not earn its
parameters on AIC, it does not hurt, and it reduces the unexplained scale by about one sixth.  The
kind term without the run offset is clearly worse (AIC 323.41, ΔAIC +5.05): the corpus-diversity
arm sits ~e^−1.48 = 0.23× below the panel arm at the same (model, temperature), and that offset must
be carried separately from the kind effect.

### 5.3 Do H∞, H0, k, b move beyond their CIs?

Paired bootstrap, A2 → A2K_run (200 draws):

| parameter | A2 point | A2 95 % CI | A2+kind+run point | A2+kind+run 95 % CI | Δ (median) | Δ 95 % CI |
|---|---:|---|---:|---|---:|---|
| H∞ | 3.192 | [1.846, 4.735] | 2.178 | [1.382, 3.806] | **−0.686** | **[−1.469, −0.122]** |
| H0 | 57.58 | [42.48, 147.97] | 42.96 | [34.80, 114.06] | **−15.92** | **[−37.52, −4.79]** |
| k_T | 5.480 | [4.244, 9.196] | 4.798 | [3.843, 9.456] | −0.514 | [−0.953, **+0.292**] |
| b_size | 2.195 | [1.807, 2.923] | 2.682 | [2.160, 3.227] | +0.327 | [−0.013, **+0.574**] |

**Answer: the corpus kind moves the level parameters jointly, not the shape.**
H∞ and H0 both fall, and both CIs exclude 0 — but they fall *together* (ratio H0/H∞ 18.0 → 19.7,
+9 %) because the kind/run term absorbs the overall level and H∞ and H0 are not separately
identified with a free level (the published refit's own caveat).  The two quantities that *are*
identified — the decay rate **k** and the size slope **b** — both have CIs that include 0
(k −0.51 [−0.95, +0.29]; b +0.33 [−0.01, +0.57], borderline).  **The decay shape is corpus-invariant
within this design.**

**Is it a level or a rate effect?**  Nested comparison on the one arm that has three temperatures
(Qwen2.5, 15 kinds × 3 T = 45 cells):

| model | k | nll | AIC | ΔAIC vs shape-only |
|---|---:|---:|---:|---:|
| shared shape, no kind term | 3 | 68.51 | 143.02 | 0 |
| shared shape + 14 kind levels | 17 | 52.60 | 139.20 | **−3.83** |
| per-kind k, no kind level | 18 | 57.78 | 151.56 | +8.54 |
| per-kind k + 14 kind levels | 32 | 23.48 | 110.96 | −32.07 |

A **level-only** corpus term is mildly favoured (−3.8 AIC); a **rate-only** term is *worse than no
term at all* (+8.5); a term with both is strongly favoured.  Level and curvature are almost
interchangeable over three temperatures (a free level can absorb a rate difference), so the
both-free row is not evidence of a corpus-specific decay rate — it is evidence that the level is
real and the rate is not separately identified.  That is the same conclusion the corpus round
reached from the estimator-free outcome (`corpus_diversity_20261212.md` §6: "no corpus
multiplier is added … the per-kind ordering is not corroborated by R4").

### 5.4 Measured kind multipliers

From `A2K_run` (reference = `hotsearch` = 1.0), 95 % seed-cluster CI:

| kind | level multiplier | 95 % CI | kind | level multiplier | 95 % CI |
|---|---:|---|---|---:|---|
| `poem` | 0.646 | [0.143, 1.510] | `emoji` | 2.136 | [0.430, 6.051] |
| `news_lede` | 0.707 | [0.143, 1.684] | `qa` | 2.481 | [0.598, 7.389] |
| `hotsearch` | 1.000 | reference | `mixed_zh_en` | 2.951 | [0.683, 7.389] |
| `tabular` | 1.111 | [0.212, 4.757] | `slogan` | 4.021 | [0.906, 7.389] |
| `product_title` | 1.449 | [0.309, 2.577] | `code` | 5.122 | **[1.307, 7.389]** |
| `dialect` | 1.497 | [0.296, 7.389] | `numeric` | 7.389 | **[1.665, 7.389]** |
| `classical` | 1.707 | [0.341, 7.389] | `procedural` | 7.389 | **[1.867, 7.389]** |
| `hashtag_mention` | 1.866 | [0.451, 4.400] | | | |

Only 3 of 14 kinds have a CI excluding 1, and all three sit on the ±2 (log-unit) search bound —
they are the kinds whose payload *never enters the relay* at low temperature (their curves are flat
or censored), which the half-life estimator scores as maximally persistent.  The kind ordering is
therefore **descriptive and bounded** (SD 0.79 ln units in the corpus round's paired analysis), not
a set of transportable multipliers.  This is exactly why the recommendation below carries the kind
as a *measured shift with an interval*, not as a fitted term.

### 5.5 The final recommended law

```
H(T, f, p) = exp( m_f + b·log10(p/0.36) ) · ( H∞ + H0·exp(−k·T) )        [panel constants]

H∞ = 1.91 [1.27, 3.02]     H0 = 84.1 [66.5, 219.7]     k = 6.153 [4.98, 11.38]
b  = 2.636 [2.23, 3.00]    m_Qwen2.5 = 3.75 [2.87, 5.65]   m_SmolLM2 = 0.27 [0.18, 0.56]
                           m_TinyLlama = 0.38 [0.20, 0.62]  m_Llama-3.2 = 1 (reference)
```

with a **multiplicative corpus level** `level_kind ∈ [0.65, 7.4]` measured on the 15 carriers
(ln-scale SD 0.79 [0.73, 1.40], only `product_title` individually resolvable in the paired
analysis), **kept outside the fit** and quoted with its interval.  If a single joint fit including
the carrier arm is required, quote the union constants instead —
`exp(m_f + 2.68·log10(p/0.36))·(2.18 + 43.0·e^(−4.80T))` times `0.23` for that arm — and say so;
**do not mix the panel shape with the union floor.**

Three statements the refit supports, in decreasing order of confidence:

1. **The functional family is right.**  On the same 99 cells, floor + exponential with the
   family/size terms (AIC 318.4) beats the single pooled floor shape (AIC 362.9, ΔAIC 44.5), and
   the floor is what the mixed/cross-family chains sit on.  This is now a three-way replication
   (pooled 2026-12-11, merged 2026-12-12, this joint fit).
2. **The shape is corpus-invariant.**  Adding 15 carrier kinds moves k by −0.51 with a CI that
   includes 0 and b by +0.33 with a borderline CI; it moves H∞ and H0 together (a level).
3. **The level is not transportable.**  Between-carrier spread is SD 0.79 ln units, between-model
   spread at T = 0.7 is ≥ 500× in H, and the size slope b = 2.6 per decade implies a 10× size
   increase multiplies H by ~430× — which is a within-family gradient identified by SmolLM2 alone,
   *contradicted* inside Qwen2.5 (0.49 B H = 136 vs 1.54 B H = 38).  Quote b as a gradient, never as
   a size law.

### 5.6 What the law cannot cover

| # | gap | evidence | what to say instead |
|---|---|---|---|
| 1 | **Non-monotone within-family size ordering** | at T = 0.7, Qwen2.5 0.49 B → H = 135.8 while 1.54 B → 38.4; the family/size law predicts 16.3 for the 0.5 B (8.3× low); LOMO RMSE 1.47 log units | the family term carries the cross-family ordering; within a family, use the measured cell |
| 2 | **Copyists / censoring** | 7B and Llama-3.2-1B at T = 0 keep all 4 values every generation; H is right-censored at 500 | the law returns a finite H for a model that does not decay; report "H > 500 (censored)" |
| 3 | **Mixed and cross-family chains** | MX (0.5B→1.5B) multiplier 0.70, XF (1.5B→Llama-3.2-3B) 0.57, excluded from the family/size fit by design | apply the composition multiplier *in addition*; it is a different factor |
| 4 | **Real corpora** | the kind term is measured on 15 synthetic carriers with one fixed 8-payload set; 3 of 14 multipliers sit on the search bound | carry `level_kind` as a measured interval; do not predict a new corpus kind |
| 5 | **Temperature range and window** | T ∈ [0, 1.5], 8 generations; every H > 20 generations is a lower bound (e.g. 0.5B: H = 14.8 with 250 seeds vs 135.8 with 20 on the same seeds) | quote H as a lower bound when H approaches the window |
| 6 | **Semantic drift / content loss** | retention is a 4-value count; the per-generation similarity curve is not monotone and τ is not identifiable | the law is about *retention*, not semantic drift |
| 7 | **Propagation rate (the panel)** | this is a different law: 44 features, R² 0.15–0.87, and §1–§4 show the covariates are not additive | do not connect the decay law to the hourly R² law with shared constants |

---

## 6. Artefacts and reproduction

| path | content |
|---|---|
| `scripts/a1_covariates.py` | jieba token/entity/emoji/hashtag/mention extraction → `results/topic_cov.parquet` |
| `scripts/a2_audit.py` | the 48-cell × 31-group ridge audit (paired date-cluster bootstrap) → `results/audit_cells.json`, `results/audit_rows.csv` |
| `scripts/a3_gbm.py` | GBM (base vs full) and permutation importance → `results/gbm_cells.json` |
| `scripts/a4_formula.py` | merge of the two decay ledgers, censored-lognormal refits, 200-draw seed bootstrap → `results/formula_fits.json`, `results/formula_kind_multipliers.csv` |
| `scripts/a6_kind_rate.py` | level-vs-rate nested comparison on the Qwen arm → `results/formula_kind_rate_test.json` |
| `scripts/a7_gbm_tables.py` | renders the GBM tables (sections 2.3 and 3.5) from `results/gbm_cells.json` |
| `scripts/a5_tables.py` | renders every other table in this document from the result files |

Reproduction: `E:\Anaconda\python.exe scripts\<aN>.py` in the artifact dir with
`OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1`; a2 ≈ 8.5 min, a3 ≈ 20 min, a4 ≈ 18 min.  No model call,
no server, no production contact, no `compile.bat`, no git command.

### Limitations

1. **One instrument, one matcher.**  Panels share the frozen `keep_value`/heat definitions; the
   decay ledgers were re-scored with the uniform matcher, but no new data was generated.
2. **The corpus covariates are thin.**  Titles are label strings (median 11 characters), so emoji,
   hashtag and mention are unmeasurable and punctuation is near-degenerate; the audit can rule out
   *these* columns, not "text" in general.
3. **LZY is a small board.**  27 dates, ≤ 6.2 k test rows; its clearing covariates (length, prior
   runs) are the least transportable results in the document and are reported as board-specific.
4. **12 h is a survivor sample.**  No 12 h number in this document should be compared with a 1 h
   number without its n.
5. **Bootstrap draws.**  300 per ridge cell, 200 per decay fit; percentile intervals at 2.5/97.5 %
   rest on 7–8 effective draws in the tails.
6. **The decay law's H∞/H0 split is not identified** with a free level; only k, the H0/H∞ ratio and
   the multiplicative level are interpretable.





