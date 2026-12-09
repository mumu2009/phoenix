# Re-entry content on a topic split, and a machine-checked identification theorem

**Round:** v10.1 follow-up research, 2026-12-09 (Asia/Shanghai)
**Status:** experiments complete; analysis offline/CPU only. **No production code touched, no
`compile.bat`, no `git commit`, no service started or restarted, no model downloaded, no data
re-downloaded.** Wall clock of the whole round is ~35 min, inside the 3 h cap. Everything written
lives under `phoenix/build/tmp/prop_accel_20261209/`,
`phoenix/build/tmp/lean_propagation_20261209/`, plus this document.
**Machinery:** one 14-core / 28-thread Xeon E5-2680 v4, 128 GB RAM, Windows,
`E:\Anaconda\python.exe` (pandas 2.2.3, numpy 2.1.3, scikit-learn 1.6.1); Lean 4.36.0 with the
bundled `Std` library, **no mathlib**. The 8B model on `:8082` was not used.
**Inputs:** the cached accelerated panel under `build/tmp/prop_accel_20261209/` only (hourly panel,
re-entry frames, content table); nothing was re-extracted from raw day-zips.

---

## 0. Headline

| # | question | answer | evidence |
|---|---|---|---|
| 1 | Does the re-entry target rebuild from the cached panel? | **Yes, exactly** — 283,745 Weibo / 108,243 Bilibili at-risk events; the rebuilt same-day target agrees with the stored `reentry` column on **100 %** of rows | §2 |
| 2 | What is the re-entry base rate? | Weibo **2.47 %** (`ext`) / 2.64 % (`same`); Bilibili **18.10 %** / 19.17 %. The accelerated report's "28.5 % Weibo" is a **documentation error**; the artifact and the rebuild agree at 2.47 % | §2, §8.7 |
| 3 | Does the +0.0182 re-entry content gain survive a **topic split** (70/30 by topic hash, zero topic overlap)? | **Yes, essentially intact for linear models.** Weibo same-day ridge **+0.0174** [+0.0116, +0.0234], logistic **+0.0148** [+0.0089, +0.0208], GBM **+0.0097** [+0.0032, +0.0174]. It was **not** topic-identity memorisation | §4, §5 |
| 4 | Does it survive a **topic + regime** split (no topic overlap, no date overlap)? | **About half survives.** Ridge **+0.0081** [+0.0013, +0.0154] (full-refit [+0.0035, +0.0131]); logistic +0.0049 [−0.0035, +0.0114] (CI includes 0); GBM +0.0126 [−0.0001, +0.0255]. For the 6 h target the strict split **kills it** (+0.0027 / −0.0027) | §5.2 |
| 5 | With topic intercepts, can the content block be used? | **No.** Content is topic-static: within-topic content rank is exactly **0** (max deviation ≤ 3 × 10⁻¹⁵ on both boards), the content coefficient is not identified, and ΔAUC with vs without `C` is **0.0000**. The +0.018 is a between-topic effect, not a within-topic one | §6 |
| 6 | What is the mechanism? | **Surface form dominates**: on the Weibo same-day topic split, `C_surf` (38 features) recovers +0.0122 of the +0.0148 logistic gain, `C_ft` (32 fastText-PCA features) +0.0038. The exact-topic-mean oracle is weak (AUC 0.53 on 4.1 % of test rows), so content generalises beyond topic identity; the regime sensitivity suggests a content→re-entry mapping that shifts across years | §5.1, §5.3 |
| 7 | Lean: is the identification theorem machine-checked? | **Yes — `lake build` exits 0**, "Build completed successfully (4 jobs)", no `sorry`. Theorems: `content_coefficient_not_identified`, `kernel_exact`, `rank_deficiency_content`, `content_only_identified`, `bias_identity`, `bias_equals_z`, `bias_identity_true_model`, `bias_identity_true_model_noise_free` | §7, §8 |
| 8 | Round cost | probe 1,489 s (~25 min, one CPU); Lean build ~10 s; post-hoc rank/control ~40 s | §9 |

**One-sentence verdict.** The re-entry content gain is **real but between-topic**: on a zero-overlap
topic split it survives almost intact (**+0.017 AUC** for ridge, **+0.015** logistic, **+0.010** GBM),
under a topic+regime split it roughly halves (**+0.008 / +0.005**, and only the ridge CI excludes
zero), and with topic intercepts it is **exactly zero by construction** — content predicts *which
topics tend to come back*, mainly through surface form, not through a within-topic propagation
mechanism; the Lean development proves the identification failure, the rank deficiency `p`, and the
omitted-variable bias identity constructively over `Rat`.

---

## 1. What was asked

Two follow-ups from `doc/v10.1/propagation_accelerated_20261209.md`:

1. **Re-entry content probe.** The accelerated run's one material content effect is a same-day
   re-entry AUC gain of +0.0182, measured on a *date* split. Because content is topic-static, that
   split cannot separate "content predicts which topics come back" from "the content block memorises
   topic identity". Rebuild the target from the cached panel, split by **topic**, re-estimate the
   nested blocks, report AUC and the paired delta with a topic-cluster bootstrap, and add a
   topic-intercept control (with vs without intercepts).
2. **Lean identification theorem.** Formalise: if the content block `C` lies in the column span of
   the topic-dummy matrix `D`, the OLS coefficient on `C` is not identified — two distinct
   coefficient vectors give the same fitted values for any `y`; under the `β = 0` normalisation the
   estimator is unique. Prove the rank deficiency and the non-uniqueness constructively. Also
   formalise the omitted-variable bias identity: with `y = r + a_t + b f + e`, regressing on the
   content score `z = mean_T(a_t) + b · mean_T(f_t)` instead of controlling the common component
   makes the bias equal the coefficient on `z`. Concrete over `Rat`, no mathlib.

---

## 2. Part 1 — rebuilding the re-entry target from the cached panel

`scripts/p10_reentry_topic.py` rebuilds the at-risk frame directly from
`hourly_raw/{weibo,bili}.parquet` with the accelerated `ext` run convention:

* a **run** is a maximal contiguous set of hours on the absolute-hour axis (chained across
  midnight);
* an **at-risk event** is the last hour of a run with at least 3 h of the calendar day left
  (`hour ≤ 20`);
* **same-day target**: the topic has a later run the same calendar day (`run_ord < n_runs`);
* **6 h target** (`re6`): the topic is observed again within 6 absolute hours, **censored** unless
  all six following hours are board-observed (so the weibo date gap and the panel ends cannot
  silently produce zeros).

The rebuild matches the stored frame **row for row** and the stored target **to the unit**:

| board | rebuilt rows | stored rows | matched | target agreement | same-day base | 6 h base | 6 h censored |
|---|---|---|---|---|---|---|---|
| Weibo | 283,745 | 283,745 | 283,745 | **1.0000** | **2.47 %** | 2.14 % | 3,103 |
| Bilibili | 108,243 | 108,243 | 108,243 | **1.0000** | **18.10 %** | 15.13 % | 166 |

Two facts matter for everything below.

* **The base rate is low, and the report's 28.5 % is wrong.** `panel_stats_accel_all.json` gives
  `weibo_ext reentry_rate = 0.024705...` and `bili_ext = 0.18099...`; the rebuild reproduces both.
  The accelerated report's §3.5 sentence "28.5 % base rate Weibo" is a documentation error (the
  19.2 % Bilibili figure matches the `same` convention). AUC and ΔAUC are unaffected — they are in
  the artifact — but any sentence that reasons about a 28.5 % positive rate should be corrected.
* **The re-entry frame is dominated by one-off topics.** 283,745 Weibo rows over 263,057 topics is
  **1.08 rows per topic**. On the report's date-W split only **1,326 of 97,294 test topics (1.4 %)**
  were seen in train. A model with free topic intercepts therefore has no intercept for 98.6 % of
  the test rows; the no-intercept (between-topic) specification is not a convenience, it is the only
  one the target population supports.

---

## 3. Splits and estimators

### 3.1 Splits

| name | train | test | what it isolates |
|---|---|---|---|
| `topic` | SHA-256(topic) % 100 < 70, all dates | the other 30 %, all dates | **zero topic overlap**; content must generalise to unseen topics |
| `topicW` | hash < 70 and in W train window | hash ≥ 70 and in W test window | topic-disjoint, within-regime |
| `topicB` | hash < 70 and in B train window | hash ≥ 70 and in B test window | **topic-disjoint and regime-disjoint** — the strict test |
| `dateW` | report's W train window | report's W test window | replication of the report's +0.0182 |
| `dateB` | report's B train window | report's B test window | replication of the out-of-regime number |

Weibo W = train 2024-05-01→2024-12-31, test 2025-01-01→2025-07-31; Weibo B = train
2024-05-01→2025-07-31, test 2026-05-01→2026-10-31; Bilibili W = train 2022-07-28→2023-06-30, test
2023-07-01→2023-12-31; Bilibili B = train 2022-07-28→2023-12-31, test 2024-01-01→2024-02-09.
The topic splits apply the same windows *and* the hash split, so `topicB` has no topic and no date
overlap.

### 3.2 Blocks and estimators

Blocks are the report's nested ones: **F** = 18 history features; **F+P** = F + 26 platform
features (5 label flags, hour/day-of-week harmonics, category one-hot); **F+P+C** = F+P + 70
topic-static content features (38 surface/cue + 32 fastText-PCA). All features are standardised on
train; missing content rows are dropped (0 rows here — the rebuilt content table covers every
re-entry topic).

Three learners, because the ridge is the report's estimator and the other two test whether the
conclusion is learner-dependent:

* **ridge** on standardised features, `α = 200` (the report's stabilised ridge), OLS when `k ≤ 30`;
* **logistic** L2, `C = 1.0`, lbfgs, 3,000 iterations;
* **HistGradientBoostingClassifier**, 200 iterations, 31 leaves, leaf ≥ 200, `l2 = 1.0`, seed
  20261209.

Intervals: a **paired topic-cluster bootstrap** resamples test topics (dates on date splits) with
replacement, keeps the fitted model fixed, and evaluates every block on the same rows/weights
(1,000 draws requested, 300 used here for runtime; the report used 100 for AUC cells). A second
**full-refit** cluster bootstrap (40 draws) refits the ridge on resampled train clusters and
evaluates on resampled test clusters; it is the stricter interval and is reported for ridge only.
All intervals are bias-corrected percentile intervals, re-centred on the point estimate.

---

## 4. Part 1 — the AUC table

### 4.1 Weibo, same-day re-entry

| split | learner | n train/test | base | AUC F | AUC F+P | AUC F+P+C | **ΔAUC content** [95 % CI] | refit-ridge CI |
|---|---|---|---|---|---|---|---|---|
| **topic** | ridge | 198,531 / 85,214 | 0.025 | 0.717 | 0.767 | 0.785 | **+0.0174** [+0.0116, +0.0234] | [+0.0135, +0.0209] |
| **topic** | logit | 198,531 / 85,214 | 0.025 | 0.723 | 0.779 | 0.793 | **+0.0148** [+0.0089, +0.0208] | — |
| **topic** | GBM | 198,531 / 85,214 | 0.025 | 0.788 | 0.827 | 0.837 | **+0.0097** [+0.0032, +0.0174] | — |
| topicB | ridge | 145,468 / 22,685 | 0.030 | 0.723 | 0.787 | 0.795 | +0.0081 [+0.0013, +0.0154] | [+0.0035, +0.0131] |
| topicB | logit | 145,468 / 22,685 | 0.030 | 0.733 | 0.794 | 0.799 | +0.0049 [−0.0035, +0.0114] | — |
| topicB | GBM | 145,468 / 22,685 | 0.030 | 0.729 | 0.826 | 0.839 | +0.0126 [−0.0001, +0.0255] | — |
| topicW | ridge | 72,816 / 31,219 | 0.020 | 0.655 | 0.694 | 0.713 | +0.0189 [+0.0098, +0.0273] | [+0.0140, +0.0256] |
| topicW | logit | 72,816 / 31,219 | 0.020 | 0.648 | 0.698 | 0.716 | +0.0178 [+0.0089, +0.0273] | — |
| dateW | ridge | 104,126 / 103,871 | 0.020 | 0.661 | 0.697 | 0.715 | +0.0182 [+0.0143, +0.0222] | [+0.0107, +0.0268] |
| dateW | logit | 104,126 / 103,871 | 0.020 | 0.660 | 0.704 | 0.722 | +0.0181 [+0.0141, +0.0226] | — |
| dateB | ridge | 207,997 / 75,748 | 0.028 | 0.713 | 0.771 | 0.783 | +0.0127 [+0.0090, +0.0168] | [+0.0060, +0.0169] |
| dateB | logit | 207,997 / 75,748 | 0.028 | 0.721 | 0.779 | 0.788 | +0.0095 [+0.0055, +0.0136] | — |

### 4.2 Bilibili, same-day re-entry

| split | learner | n train/test | base | AUC F | AUC F+P | AUC F+P+C | **ΔAUC content** [95 % CI] | refit-ridge CI |
|---|---|---|---|---|---|---|---|---|
| **topic** | ridge | 75,867 / 32,376 | 0.183 | 0.594 | 0.659 | 0.664 | **+0.0045** [+0.0021, +0.0068] | [+0.0032, +0.0061] |
| **topic** | logit | 75,867 / 32,376 | 0.183 | 0.593 | 0.660 | 0.665 | **+0.0047** [+0.0027, +0.0070] | — |
| **topic** | GBM | 75,867 / 32,376 | 0.183 | 0.658 | 0.723 | 0.722 | **−0.0016** [−0.0047, +0.0012] | — |
| topicB | ridge | 71,970 / 1,580 | 0.183 | 0.628 | 0.652 | 0.664 | +0.0119 [+0.0027, +0.0216] | [+0.0106, +0.0137] |
| topicB | logit | 71,970 / 1,580 | 0.183 | 0.630 | 0.652 | 0.664 | +0.0122 [+0.0046, +0.0209] | — |
| topicB | GBM | 71,970 / 1,580 | 0.183 | 0.646 | 0.693 | 0.706 | +0.0129 [−0.0008, +0.0260] | — |
| topicW | ridge | 49,905 / 9,330 | 0.195 | 0.572 | 0.637 | 0.637 | +0.0007 [−0.0038, +0.0044] | [−0.0015, +0.0037] |
| topicW | logit | 49,905 / 9,330 | 0.195 | 0.571 | 0.640 | 0.641 | +0.0010 [−0.0035, +0.0051] | — |
| dateW | ridge | 71,371 / 31,395 | 0.194 | 0.584 | 0.643 | 0.648 | +0.0044 [+0.0023, +0.0067] | [+0.0016, +0.0062] |
| dateW | logit | 71,371 / 31,395 | 0.194 | 0.582 | 0.645 | 0.649 | +0.0044 [+0.0025, +0.0065] | — |
| dateB | ridge | 102,766 / 5,477 | 0.179 | 0.616 | 0.649 | 0.657 | +0.0082 [+0.0032, +0.0127] | [+0.0071, +0.0096] |
| dateB | logit | 102,766 / 5,477 | 0.179 | 0.618 | 0.650 | 0.658 | +0.0081 [+0.0030, +0.0127] | — |

### 4.3 Weibo, 6 h return (`re6`)

| split | learner | n train/test | base | AUC F | AUC F+P | AUC F+P+C | **ΔAUC content** [95 % CI] | refit-ridge CI |
|---|---|---|---|---|---|---|---|---|
| **topic** | ridge | 196,368 / 84,274 | 0.022 | 0.700 | 0.741 | 0.760 | **+0.0193** [+0.0119, +0.0266] | [+0.0148, +0.0250] |
| **topic** | logit | 196,368 / 84,274 | 0.022 | 0.704 | 0.750 | 0.766 | **+0.0163** [+0.0091, +0.0240] | — |
| topicB | ridge | 143,504 / 22,613 | 0.028 | 0.716 | 0.772 | 0.775 | +0.0027 [−0.0072, +0.0114] | [−0.0048, +0.0074] |
| topicB | logit | 143,504 / 22,613 | 0.028 | 0.711 | 0.776 | 0.774 | −0.0027 [−0.0115, +0.0067] | — |
| topicW | ridge | 71,091 / 31,091 | 0.019 | 0.662 | 0.695 | 0.719 | +0.0242 [+0.0133, +0.0375] | [+0.0169, +0.0351] |
| topicW | logit | 71,091 / 31,091 | 0.019 | 0.654 | 0.692 | 0.712 | +0.0201 [+0.0081, +0.0322] | — |
| dateW | ridge | 101,661 / 103,504 | 0.019 | 0.659 | 0.689 | 0.713 | +0.0246 [+0.0179, +0.0308] | [+0.0184, +0.0294] |
| dateW | logit | 101,661 / 103,504 | 0.019 | 0.659 | 0.693 | 0.717 | +0.0240 [+0.0172, +0.0298] | — |
| dateB | ridge | 205,165 / 75,477 | 0.028 | 0.703 | 0.756 | 0.768 | +0.0126 [+0.0076, +0.0174] | [+0.0082, +0.0182] |
| dateB | logit | 205,165 / 75,477 | 0.028 | 0.697 | 0.759 | 0.766 | +0.0061 [+0.0001, +0.0116] | — |

### 4.4 Bilibili, 6 h return (`re6`)

| split | learner | n train/test | base | AUC F | AUC F+P | AUC F+P+C | **ΔAUC content** [95 % CI] | refit-ridge CI |
|---|---|---|---|---|---|---|---|---|
| **topic** | ridge | 75,743 / 32,334 | 0.153 | 0.602 | 0.661 | 0.667 | **+0.0051** [+0.0025, +0.0074] | [+0.0038, +0.0064] |
| **topic** | logit | 75,743 / 32,334 | 0.153 | 0.601 | 0.662 | 0.667 | **+0.0048** [+0.0022, +0.0071] | — |
| topicB | ridge | 71,870 / 1,573 | 0.174 | 0.629 | 0.628 | 0.640 | +0.0118 [+0.0017, +0.0216] | [+0.0096, +0.0135] |
| topicB | logit | 71,870 / 1,573 | 0.174 | 0.631 | 0.627 | 0.639 | +0.0119 [+0.0036, +0.0218] | — |
| topicW | ridge | 49,905 / 9,295 | 0.167 | 0.600 | 0.655 | 0.654 | −0.0007 [−0.0056, +0.0045] | [−0.0037, +0.0009] |
| topicW | logit | 49,905 / 9,295 | 0.167 | 0.602 | 0.662 | 0.661 | −0.0007 [−0.0054, +0.0039] | — |
| dateW | ridge | 71,371 / 31,260 | 0.167 | 0.617 | 0.665 | 0.668 | +0.0035 [+0.0012, +0.0061] | [+0.0016, +0.0069] |
| dateW | logit | 71,371 / 31,260 | 0.167 | 0.618 | 0.670 | 0.673 | +0.0033 [+0.0009, +0.0055] | — |
| dateB | ridge | 102,631 / 5,446 | 0.169 | 0.618 | 0.628 | 0.634 | +0.0063 [+0.0001, +0.0115] | [+0.0039, +0.0081] |
| dateB | logit | 102,631 / 5,446 | 0.169 | 0.620 | 0.626 | 0.633 | +0.0071 [+0.0026, +0.0120] | — |

The date-split rows reproduce the report: **+0.0182** (ridge, Weibo W) vs the published +0.0182, and
**+0.0127** (ridge, Weibo B) vs the published +0.0127. The full-refit date-cluster CI
[+0.0107, +0.0268] is close to the published [+0.0126, +0.0269]; the test-set bootstrap CI is
narrower, as expected.

---

## 5. What the probe says

### 5.1 The +0.018 does **not** collapse on a topic split

The headline number is a **between-topic** quantity, and the topic split is its correct test. It
survives:

* Weibo same-day, `topic` (zero topic overlap, all dates): **+0.0174** ridge, **+0.0148** logistic,
  **+0.0097** GBM — all CIs exclude 0.
* Weibo same-day, `topicW` (topic-disjoint, within-regime): **+0.0189 / +0.0178** — if anything
  larger than the date split.
* The exact-topic-mean oracle is **weak** (AUC 0.53 on 4.1 % of date-W test rows; 3-4 % of rows
  because most topics are one-off). If the content gain were topic-identity memorisation, the
  oracle would be strong; it is not.

So the +0.018 is **not** the content block memorising topic identity. It is a genuine function of
the content vector that transfers to topics never seen in training.

### 5.2 Under the strict topic + regime split it roughly halves

`topicB` removes both the topic overlap and the date overlap. On Weibo same-day:

* ridge **+0.0081** [+0.0013, +0.0154], full-refit [+0.0035, +0.0131] — the CI excludes 0;
* logistic **+0.0049** [−0.0035, +0.0114] — **includes 0**;
* GBM **+0.0126** [−0.0001, +0.0255] — the CI barely includes 0.

On the Weibo 6 h target the strict split kills it: ridge +0.0027 [−0.0072, +0.0114], logistic
−0.0027 [−0.0115, +0.0067]. On Bilibili the same-day topic split is +0.0045/+0.0047, but the
topic-disjoint within-regime split is **+0.0007/+0.0010** (CI includes 0), and the tiny topicB cell
(1,580 test rows) is +0.012 but too small to lean on.

**Reading.** There are two components in the +0.018: a stable between-topic content propensity
(survives the zero-overlap topic split, ~+0.014 to +0.017) and a regime-specific component
(disappears when the test regime is held out, ~half the effect). The first is a real content
signal; the second says the content→re-entry mapping is not stationary across the 2024/2025/2026
regimes. The 6 h target is the more regime-sensitive of the two.

### 5.3 Mechanism: surface form, not semantics

Content sub-blocks on the pure topic split (logistic):

| board / target | F+P | F+P+C_surf (38 surface/cue) | Δ surf | F+P+C_ft (32 fastText PCA) | Δ ft |
|---|---|---|---|---|---|
| Weibo same-day | 0.779 | 0.791 | **+0.0122** | 0.782 | +0.0038 |
| Weibo 6 h | 0.750 | 0.761 | **+0.0119** | 0.757 | +0.0072 |
| Bilibili same-day | 0.660 | 0.663 | +0.0028 | 0.664 | +0.0035 |
| Bilibili 6 h | 0.662 | 0.665 | +0.0029 | 0.666 | +0.0037 |

For Weibo the gain is overwhelmingly **surface form**: topic length, CJK fraction, digits,
punctuation and cue words. The top standardised logistic coefficients are `log_n_chars` (−0.62),
`n_chars` (+0.35), `n_cjk` (+0.15), `frac_cjk` (−0.09), `cue_id_bin` (+0.08). The `log_n_chars`
and `n_chars` pair is strongly collinear, so the *individual* signs are not identified; the block
statement is that longer, more "headline-like" strings have a different re-entry propensity. For
Bilibili the surface and fastText blocks are comparable (+0.003 each) and both small. This matches
the report's open question (§7.5(c)): the signal is surface form, not deep semantics.

---

## 6. Part 1 — the topic-static control (with vs without topic intercepts)

Content is topic-static, so `C = D M` with `D` the topic-dummy matrix. A model with free topic
intercepts absorbs `C` exactly. `scripts/p10_posthoc.py` measures this on the same frames.

### 6.1 The span fact

| board | content width | rank(C) full table | rank(C) on reentry train | **within-topic content rank** | max within-topic deviation |
|---|---|---|---|---|---|
| Weibo | 70 | 67 | 62–63 | **0** | 2.0–4.0 × 10⁻¹⁵ |
| Bilibili | 70 | 67 | 66–67 | **0** | 4.4–8.9 × 10⁻¹⁶ |

The full content table has rank **67**: there are three exact linear dependencies among the 70
columns, and on a reentry training subset a few more surface indicators are constant, which is why
the numerical rank there is 62–67. That is a second, within-`C` redundancy; it does not change the
span statement. `C` is in the column span of `D` to machine precision: the within-topic rank is
**exactly 0**.

### 6.2 With topic intercepts the content gain is zero

The control is a within-topic linear probability model: demean `y`, `F`, `P`, `C` by topic, regress,
and assign each test topic its train intercept (unseen topics get the global train mean). On the
date splits 1.4 % of Weibo and 1.1 % of Bilibili test topics are seen in train, so the intercept
mostly falls back — which is itself the point.

**Topic split, with topic intercepts** (no test topic is in train, so every test intercept is the
global train mean; the within-topic LPM content coefficient is 0):

| board / target | within-topic LPM, F+P (no C) | within-topic LPM, F+P+C | ΔAUC | test topics seen in train |
|---|---|---|---|---|
| weibo/same_day | 0.7202 | 0.7202 | **0.0000** | 0 |
| weibo/re6 | 0.6641 | 0.6641 | **0.0000** | 0 |
| bili/same_day | 0.5841 | 0.5841 | **0.0000** | 0 |
| bili/re6 | 0.5496 | 0.5496 | **0.0000** | 0 |

The within-topic LPM AUC is not directly comparable to the logistic AUC in §4 (different link);
only the Δ (with vs without `C`) is the identification statement.

| label | width C | within-topic rank | max within-topic dev | AUC topic-FE, no C | AUC topic-FE, +C | **ΔAUC** |
|---|---|---|---|---|---|---|
| weibo/same_day/dateW | 70 | 0 | 2.0e−15 | 0.671 | 0.671 | **0.0000** |
| weibo/same_day/dateB | 70 | 0 | 2.0e−15 | 0.752 | 0.752 | **0.0000** |
| weibo/re6/dateW | 70 | 0 | 2.0e−15 | 0.634 | 0.634 | **0.0000** |
| weibo/re6/dateB | 70 | 0 | 2.0e−15 | 0.627 | 0.627 | **0.0000** |
| bili/same_day/dateW | 70 | 0 | 4.4e−16 | 0.549 | 0.549 | **0.0000** |
| bili/same_day/dateB | 70 | 0 | 8.9e−16 | 0.557 | 0.557 | **0.0000** |
| bili/re6/dateW | 70 | 0 | 4.4e−16 | 0.514 | 0.514 | **0.0000** |
| bili/re6/dateB | 70 | 0 | 8.9e−16 | 0.518 | 0.518 | **0.0000** |

The maximum absolute difference between the fitted scores with and without `C` is **0.0** on every
date split. Adding the 70 content columns changes nothing once topic intercepts are present: the
content coefficient is not identified.

On the **topic split**, no test topic is in train (`test_topics_seen_in_train = 0`), so a topic-FE
model has no intercept for any test row. Fitting it anyway (global fallback) gives
ΔAUC = **0.0000** for all four board×target cells: the within-topic LPM's content coefficient is
zero, so the with-intercept model is the F+P model. The estimand "content effect with topic
intercepts" is **not defined** for held-out topics; the only identified content variation is
between topics, which is exactly the no-intercept model in §4.

**Plain statement of the identification issue.** In the re-entry setting the +0.018 is a
between-topic effect. The moment a free topic intercept is allowed, the content block has zero
within-topic variance and cannot enter; on a topic split the intercept is undefined for held-out
topics. Any honest content claim must therefore be phrased as "content predicts which topics come
back", never as a within-topic effect, and any estimate with topic fixed effects is either exactly
zero (same topics) or not estimable (unseen topics).

---

## 7. Part 2 — Lean 4 formalisation

Directory: `phoenix/build/tmp/lean_propagation_20261209/` (Lean 4.36.0, bundled `Std`, no mathlib).
The new development is appended to `Main.lean` (sections 5-6, ~370 lines); the previous theorems are
untouched. `Scratch16.lean` contains the same development as a standalone check.

### 7.1 Setup

`n` observations, `k` topics, `p` content features. `TopicStatic n k p` packs
`topic : Fin n → Fin k` (observation → topic) and `M : Fin k → Fin p → Rat` (topic × feature content).
The content block is **topic-static by construction**:

```
C i j = M (topic i) j          -- i.e. C = D M, D the n × k topic-dummy matrix
fit β γ i = β (topic i) + Σ_j M (topic i) j * γ j = (D β)_i + (C γ)_i
```

The finite sum is defined by recursion on `Fin n` (`vsum`); no `Finset`, no matrix library, all
arithmetic over `Rat`.

### 7.2 Theorem statements (exact `#check` output)

**Non-uniqueness for any outcome** (`content_coefficient_not_identified`):

```
∀ {n k p : Nat} (s : TopicStatic n k p) (β : Fin k → Rat) (γ : Fin p → Rat),
  (γ ≠ fun x => 0) →
    ∀ (y : Fin n → Rat),
      ∃ β',
        (∀ (i : Fin n), fit s β γ i = fit s β' (fun x => 0) i) ∧
          (β, γ) ≠ (β', fun x => 0) ∧
          rss s y β γ = rss s y β' fun x => 0
```

The constructive shift (`fit_absorb`) is `β' = β + Mγ`:

```
∀ ... (i : Fin n), fit s β γ i = fit s (fun t => β t + absorb s γ t) (fun x => 0) i
```

**Kernel exactness / rank deficiency** (`kernel_exact`, `rank_deficiency_content`):

```
kernel_exact :
  AllObserved s → ∀ (β : Fin k → Rat) (γ : Fin p → Rat),
    (∀ (i : Fin n), fit s β γ i = 0) ↔ β = fun t => -absorb s γ t

rank_deficiency_content :
  AllObserved s →
    (∀ (β : Fin k → Rat) (γ : Fin p → Rat),
        (∀ i, fit s β γ i = 0) ↔ β = fun t => -absorb s γ t) ∧
    (∀ (γ : Fin p → Rat) (i : Fin n),
        fit s (fun t => -absorb s γ t) γ i = 0) ∧
    (∀ γ1 γ2 : Fin p → Rat,
        (fun t => -absorb s γ1 t, γ1) = (fun t => -absorb s γ2 t, γ2) → γ1 = γ2)
```

`kernel_exact` says the kernel of `(β, γ) ↦ Dβ + Cγ` is **exactly** the graph
`γ ↦ (−Mγ, γ)`. The graph is an injective copy of `Rat^p` (its second coordinate is `γ`), so the
kernel has the `p` directions of content space; `D` has rank `k`, hence
`rank [D C] = (k + p) − p = k` and the **rank deficiency is exactly `p`** (the width of the block:
`p = 70` in the re-entry design). `AllObserved` (every topic appears at least once) is what makes
`D` full column rank; it holds in the re-entry frame by construction.

**β = 0 uniqueness** (`content_only_identified`):

```
(hC : ∀ γ : Fin p → Rat, (∀ i, content s γ i = 0) → γ = fun x => 0) →
  ∀ γ1 γ2 : Fin p → Rat,
    (∀ i, fit s (fun x => 0) γ1 i = fit s (fun x => 0) γ2 i) → γ1 = γ2
```

`hC` is the design rank condition "`C` has trivial kernel / full column rank". Given it, equal
fitted values force equal content coefficients.

**Omitted-variable bias identity** (`bias_identity`, `bias_equals_z`,
`bias_identity_true_model`, `bias_identity_true_model_noise_free`):

```
bias_identity :
  (∀ j, tSxx p d j ≠ 0) →
    gammaOf p d (fun o => c o + z o + e o) =
      fun j => gammaOf p d c j + gammaOf p d z j + gammaOf p d e j

bias_equals_z :
  (∀ j, tSxx p d j ≠ 0) →
    (fun j => gammaOf p d (fun o => c o + z o) j - gammaOf p d c j) = gammaOf p d z

bias_identity_true_model :
  (∀ j, tSxx p d j ≠ 0) →
    gammaOf p d (fun o => r o + (a o + b o * f o) + e o) =
      fun j => gammaOf p d r j + gammaOf p d (fun o => a o + b o * f o) j + gammaOf p d e j
```

`gammaOf p d y j = Σ_i x_ij y_i / Σ_i x_ij²` is the between-topic OLS slope of outcome `y` on
content feature `j`. Linearity of `lsum` in the outcome gives
`γ_raw − γ_cmr = γ_z` exactly: the omitted-variable bias is the content coefficient of the
contamination `z`. With the true model `y = r + a_t + b f + e` and the topic's attendance means
`a`, `f`, the contamination is `z = a + b·f` (`mean_T(a_t) + b·mean_T(f_t)`), and the noise-free
corollary gives

```
(γ(r + (a + b·f)) − γ(r)) = γ(a + b·f)
```

which is the report's identity `γ_raw − γ_cmr = γ_z` in the exact, noise-free case; `bias_identity`
keeps the `γ_e` term for the noisy case (the report checks the sample identity at 1e-15).

### 7.3 Build log

Command, from `phoenix/build/tmp/lean_propagation_20261209/`:

```
$ lake build
...
warning: Main.lean:780:54: Variable name `h` is not explicitly referenced.
...
Build completed successfully (4 jobs).
```

Exit code **0**. Full log: `logs/lake_build_reentry.log` (5,117 bytes). The warnings are
`linter.unusedSimpArgs` / `linter.unusedVariables` / `linter.unnecessarySimpa` only; there are **no
errors and no `sorry`** (`Select-String -Pattern sorry Main.lean` returns nothing). Exact theorem
types: `logs/check_reentry.log` (`CheckReentry.lean`).

### 7.4 What is proved vs assumed

| statement | status |
|---|---|
| Two distinct coefficient vectors give the same fitted values (and the same RSS for any `y`) | **proved constructively**, `content_coefficient_not_identified` |
| Kernel of `(β,γ) ↦ Dβ + Cγ` is exactly the graph `(−Mγ, γ)`, an injective `p`-dimensional copy | **proved**, `kernel_exact` + `kernel_contains_content_space` + `rank_deficiency_content` |
| Under `β = 0`, equal fitted values force equal `γ` | **proved conditional on `hC`** (content full column rank), `content_only_identified` |
| `γ_raw − γ_cmr = γ_z` | **proved**, `bias_equals_z` / `bias_identity_true_model_noise_free` |
| Every topic observed (`AllObserved`) | **assumption**, true in the re-entry frame |
| `C` has full column rank (`hC`) | **assumption**; the data's content table has rank 67 of 70, so the coefficient vector is identified only on a 67-dimensional subspace |
| Mean-zero noise / orthogonality of `e` | **assumption** (encoded by dropping `γ_e` in the noise-free corollary); the report's numerical identity checks the sample version |
| Rank-nullity dimension count `rank [D C] = k` | standard linear algebra, **not formalised**; the Lean development proves the kernel identity and the injective graph that imply it |

---

## 8. What remains empirical

1. **The full-column-rank caveat.** The content table has rank **67**, not 70. Under `β = 0` the
   *fitted content score* is unique (least-squares projection), but the coefficient vector has at
   least a 3-dimensional redundancy even before the topic dummies; on a reentry train subset the
   numerical rank is 62–67 depending on which indicators vary. The Lean `content_only_identified`
   theorem is conditional on full rank; the data satisfy it only on the 67-dimensional row space.
   This does not affect the AUC comparison (predictions are unique), but it does mean individual
   coefficients are not interpretable.
2. **The regime split is not a fix.** The same-day effect halves (`topicB`) and the 6 h effect
   vanishes (`+0.0027 / −0.0027`). Separating a stable content propensity from regime drift needs a
   longer panel and a rolling-origin design, not a single 2024/2025/2026 cut. The 2026 Weibo window
   is 184 days; a 120-day/240-day convergence analysis would be the right follow-up.
3. **Bilibili is not robust.** Its same-day topic-split gain is +0.0045/+0.0047, but the
   topic-disjoint within-regime split is +0.0007/+0.0010 (CI includes 0), and the GBM is −0.0016.
   The report's +0.0044/+0.0082 is within the spread of split choices; do not claim a Bilibili
   content effect from these cells.
4. **Near-duplicate topics are not removed.** The split is by exact SHA-256 of the topic string.
   Paraphrases ("#X#" vs "X") can straddle the split, so a small amount of content-space leakage
   remains. A near-duplicate clustering (e.g. char n-gram Jaccard > 0.9) would be the clean check.
5. **The mechanism is correlational.** Content is not assigned; topic type (news vs entertainment)
   drives both surface form and re-entry. The surface-form coefficients are collinear
   (`log_n_chars` vs `n_chars`), so the sign of an individual feature is not identified; the
   block-level increment is.
6. **The target population is one-off topics.** 1.08 rows per topic, 1.4 % of date-split test
   topics seen in train. This is a property of the target (at-risk run ends), not a modelling
   choice; a topic-intercept model cannot generalise to it.
7. **The report's 28.5 % Weibo base rate is a documentation error.** The artifact is 2.47 % (`ext`)
   / 2.64 % (`same`). The +0.0182 AUC is unaffected, but the sentence should be corrected wherever
   it is quoted.
8. **What is not claimed.** No production change, no causal effect, no within-topic content
   mechanism, no propagation-rate content effect (the rate result stands: at most +0.005 R², and
   negative at 12 h).

---

## 9. Artifacts and reproduction

Everything under `phoenix/build/tmp/prop_accel_20261209/`:

| path | content |
|---|---|
| `results/reentry_topic_probe.json` | every cell: point AUC, test-set cluster CI, refit-ridge CI, n, clusters, base rate |
| `results/reentry_topic_probe.md` | the same tables rendered |
| `results/reentry_posthoc.json` | topic-split topic-FE control + content rank metrics |
| `scripts/p10_probe_check.py` | target rebuild and cross-check against the stored frame |
| `scripts/p10_reentry_topic.py` | the probe (splits, blocks, learners, bootstraps) |
| `scripts/p10_posthoc.py` | topic-FE control on the topic split, rank metrics |
| `scripts/p10_render.py` | JSON → markdown tables |
| `logs/p10_reentry_topic.log` | full probe log (1,489 s) |

Lean under `phoenix/build/tmp/lean_propagation_20261209/`:

| path | content |
|---|---|
| `Main.lean` | previous development + new sections 5-6 (identification + bias identity) |
| `Scratch16.lean` | the new development as a standalone file importing `Main` |
| `CheckReentry.lean`, `logs/check_reentry.log` | exact `#check` output for every named theorem |
| `logs/lake_build_reentry.log` | the `lake build` log, exit 0 |

Reproduction:

```
E:\Anaconda\python.exe scripts\p10_probe_check.py
E:\Anaconda\python.exe scripts\p10_reentry_topic.py --boards weibo,bili \
    --targets same_day,re6 --draws_test 300 --draws_refit 40
E:\Anaconda\python.exe scripts\p10_posthoc.py
E:\Anaconda\python.exe scripts\p10_render.py

cd build\tmp\lean_propagation_20261209
lake build
```

The probe is deterministic (seed 20261209) apart from the cluster-bootstrap draws, which are seeded
per cell. The full run was 1,489 s on one CPU; the Lean build is ~10 s. No GPU, no 8B model, no
production contact.
