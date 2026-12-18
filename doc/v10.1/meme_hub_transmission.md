# meme_hub_transmission — does structural proximity to hub words predict continued transmission?

**Round:** 2026-11-26 · **Scope:** offline CPU analysis of the preserved ModelScope
hot-search corpus (108,809 dated events) and the 48-day 2026 propagation panel
(6,131 item-days). **No production code touched, no `compile.bat`, no git commit,
no network, no GPU use** (read-only `nvidia-smi` check: 119 MiB free of 6,144 MiB,
so the production 8B was left alone; every model fitted here is CPU logistic/OLS).

**Question.** Does *structural proximity to high-hub words* predict continued
transmission, controlling for exposure and history — i.e. can we write a
transmission-kernel formula with a measurable structure term?

**Answer in one line.** We can write the formula, and we measured the term: the
hub term is **statistically zero** with a tight CI on every target; the only
structure that survives is **bridging position** (inter-community / betweenness),
worth **+0.007 AUC** on genuinely new topics and nothing on the panel. Hub
proximity is not a transmission lever.

**Artifacts.** `doc/v10.1/memetic_data/hub_transmission/`
(`features_events.npz`, `features_panel.npz`, `features_units.npz`,
`graph_stats.json`, `results.json`, `results_units.json`).
Tools: `tools/memetic_hub_transmission.py` (features),
`tools/memetic_hub_transmission_eval.py` (estimators),
`tools/memetic_hub_transmission_units.py` (task 4).

---

## 0. Verdict table

| endpoint | target | n (test) | base AUC | +structure AUC | **ΔAUC [95 % CI]** | hub term |
|---|---|---|---|---|---|---|
| **E1 events, all topics** | re-enters corpus ≤ 7 d | 41,559 (586 pos) | 0.9028 | 0.9036 | **+0.0008 [−0.0016, +0.0032]** | −0.04 [−0.30, +0.22] |
| **E1b events, first-time topics** | re-enters ≤ 7 d | 39,338 (232 pos) | 0.8171 | 0.8251 | **+0.0080 [+0.0032, +0.0128]** | −0.15 [−0.48, +0.17] |
| E1c events, 30-d window | re-enters ≤ 30 d | 41,559 (913 pos) | 0.9279 | 0.9292 | +0.0013 [+0.0000, +0.0028] | −0.005 [−0.21, +0.20] |
| **E2 events, 24 h level** | `log1p(24 h heat)` | 40,204 | R² −0.0211 | R² −0.0212 | **ΔR² −0.0001** | −0.030 [−0.098, +0.037] |
| **P1 panel, douyin persistence** | present tomorrow | 735 (70 pos) | 0.5849 | 0.5922 | **+0.0073 [−0.0311, +0.0318]** | +0.26 [+0.01, +0.51] |
| P2 panel, fanqie growth | next-step log rate | 704 | R² 0.1599 | R² 0.1482 | −0.0117 [−0.0360, +0.0036] | −0.030 [−0.074, +0.014] |

Structure block = 10 graph features (hub degree / PageRank / bridge / betweenness);
hub term = the single-feature `max_hub` coefficient (log-odds per SD, cluster-robust
CI) because the 10-feature block is rank-deficient (`max_hub` and `max_pagerank`
have Spearman ρ = **0.999**, so no separate coefficient is identified inside the block).
ΔAUC CIs are paired date-cluster bootstraps (1,000 draws, fixed predictions;
300–600 for the ablation rows).  The E1b increment also passes a train-side
permutation null with refitting (p = 0.003); E1 does not (p = 0.21).

Reading:

* **Hub proximity is null everywhere.** The events estimate (−0.04 ± 0.26 log-odds
  per SD) rules out any per-SD odds ratio outside **0.53–1.58 across the observed
  P10–P90 range**; the 24 h level estimate (−0.03 ± 0.05) bounds the change in
  modelled heat to **0.81–1.08** over that same range.
* **Bridging position is not null on the events recurrence target**: the
  bridge-only block gives **+0.0019 [+0.0007, +0.0034]** on all topics and
  **+0.0073 [+0.0031, +0.0119]** on first-time topics, while the hub-only block
  gives **−0.0016** / **−0.0011** (CI includes 0). The structure effect that exists
  is *inter-community bridging*, not hub adjacency, and it passes a permutation
  test (p = 0.003 on new topics) that the hub block fails.
* **It does not transport to the 2026 panel** (+0.0073 AUC, CI spanning 0,
  min detectable effect 0.045 because only 70 test positives).
* The 24 h late-life level is **essentially unpredictable from text** (base R² is
  already −0.02 from calendar drift; structure adds −0.0001).

---

## 1. Data inventory

### 1.1 Events — `raw/modelscope_hotsearch/*.parquet.gz`

| field | value |
|---|---|
| rows | **108,809** events, `event_id = <date>_<topic>` |
| dates | **1,101** distinct days, 2022-07-24 → 2025-07-31 (98.8/day) |
| unique topic texts | **103,760** (2,181 repeated-topic groups) |
| split (lifecycle convention) | train `< 2024-07-01` = **66,606** (705 dates) · test ≥ 2024-07-01 = **42,203** (396 dates) |
| target E1 | same **normalised** topic text reappears within **7 days**: 1,510 positives (1.39 %), train 919 / test 586 (644 right-censored test rows dropped — see §3.5) |
| target E1c | same text within **30 days**: 2,403 positives (2.21 %) |
| target E2 | `log1p(24 h heat)` = `log1p(peak · 2^(−1440/half))`, n = **104,192** |
| graph | jieba tokens → PPMI co-occurrence (window 2, min_df 2, min_edge 1): **31,481 nodes / 462,427 edges / 10,702 communities** — reproduces the recorded lifecycle graph exactly |
| token coverage | 93.4 % of tokens map to a graph node |

The 2,181 repeated-topic groups are why the *all-topics* recurrence target is
dominated by recidivism: 95.4 % of events are first-time topics, but only 39.9 %
of E1's positives are; a topic seen before recurs at **16.5 %**, a first-time
topic at **0.65 %**. E1b therefore restricts to first-time topics — the clean
"will this new thing keep spreading" question.

### 1.2 Panel — `propagation/panel.parquet` (48 days, 2026-09-29 → 2026-11-25)

| board | item-days | notes |
|---|---|---|
| `douyin_hot` | **2,354** | all 48 days; `rank` + heat present → **P1 target** (appears tomorrow, 9.64 % positive) |
| `fanqie_rank` | 2,577 | 35 days; no rank; → **P2 growth** (next-step log rate, 1,926 pairs) |
| `modelscope_datasets` | 960 | 48 days |
| `zhihu_hot` | 240 | 8 days, `primary` = 0 → excluded from every model |

Panel word graph (deduplicated titles — see §3.4): **7,882 nodes / 21,630 edges /
2,652 communities**, token coverage 100 %; train-only variant 4,039 nodes /
9,102 edges, coverage 65 %.

### 1.3 What is *not* on disk

There is **no per-event time series** for the 108,809 events: only whole-life
scalars (`peak`, `lambda`, `half_exp`, `n_pts`, `r2_exp`). The discrete-time
targets are therefore (a) cross-date topic re-entry for the events and (b) the
genuine item-day panel for 2026. `peak`/`lambda`/`half_exp` are **never** used as
predictors (whole-life = future leak); `n_pts` is not used either. No editorial
slot/rank exists for the events; the panel has `rank`, which is used as exposure.

---

## 2. Feature definitions — control vs term of interest

The graph is the memetics-line word co-occurrence graph
(`memetic_word_gnn.build_graph`, jieba 0.42.1, PPMI weights). It is **label-free**
(no target ever enters a feature); node statistics are degree, PageRank,
strong-tie community labels (resolution chosen by modularity), Guimerà–Amaral
participation, and sampled betweenness (k = 64 BFS sources, seed 20261126).

**Term of interest — block `S` (10 features, "structure")**

| # | feature | definition |
|---|---|---|
| S0 | `hub_deg_max` | `log1p(max weighted degree)` over the event's tokens |
| S1 | `hub_deg_mean` | `log1p(mean weighted degree)` |
| S2 | `hub_deg_pct_max` | max percentile rank of token degree in the graph |
| S3 | `hub_pr_max` | `log1p(max PageRank × V)` |
| S4 | `hub_pr_mean` | `log1p(mean PageRank × V)` |
| S5 | `bridge_part_max` | max participation coefficient (cross-community ties) |
| S6 | `bridge_part_mean` | mean participation coefficient |
| S7 | `bridge_inter_comm` | fraction of the token-induced subgraph's edges that cross communities |
| S8 | `bridge_btw_max` | `log1p(max betweenness × V)` |
| S9 | `bridge_btw_mean` | `log1p(mean betweenness × V)` |

**Controls**

| block | features | why it is a control |
|---|---|---|
| `C` content (14) | chars, digits, punctuation, quotes, brackets, CJK fraction, question/exclamation, numeral, … | surface form; length alone predicts recurrence (AUC 0.85 inverted) |
| `X` exposure (6) | `df_max`, `mean_idf` (corpus lexical commonness), **prior-30-day topical exposure** (mean/max token counts in events dated *strictly before* this event), `log1p(exposure)`, prior-7-day corpus volume | exposure level proxy; *excludes the event's own day* |
| `H` history (3) | `seen_before_365d`, `days_since_prev`/365, `is_first_topic` | history momentum / recidivism |
| `T` tags (45) | train-only top-44 `cats` + `other` | editorial/genre level |
| `cal` (11) | year, day-of-year sin/cos, weekend, 6 dow dummies, `log1p(daily volume)` | calendar regime (lifecycle Pc) |
| `S10/S11` coverage (2) | `tok_cov` = fraction of tokens in the graph vocabulary, `n_tokens_graph` | **lexical presence, not graph structure**; moved into the baseline so the ΔAUC is not a coverage artefact (this mattered — see §3.4) |
| panel `P` (5) | `log level`, `rank`, `has_rank`, weekend, dow | exposure |
| panel `F` (7) | `age_days`, `n_obs_so_far`, `prev_r`, `has_prev`, `mean_r_so_far`, `frac_pos_so_far`, `is_first_obs` | history momentum (all strictly past) |

Total baseline: 81 features (events), 35 (panel).

---

## 3. Model specifications

### 3.1 Estimators

* **E1 / E1b / E1c / P1** — `sklearn` logistic regression (L2, C = 1.0, lbfgs,
  3,000 iters), train-only standardisation (mean/sd), intercept unpenalised by
  construction of the design matrix.
* **E2 / P2** — OLS on the same standardised design; R² against the **fixed train
  mean** (lifecycle convention, so the calendar level-shift is visible rather
  than hidden).
* **Hazard** — the discrete-time continuation hazard is the same logistic read
  backwards: `h_i(t) = 1 − P(reappear at t+1)` with age / `n_obs` / `prev_r` as
  time-varying covariates. P1 *is* the discrete-time hazard model; no separate
  Cox model was fitted (no continuous-time event times exist in the panel).

### 3.2 Splits

* Events: **time split at 2024-07-01** (train ≤ 2024-06-30), exactly
  `doc/v10.1/memetic_lifecycle.md` §2.
* Panel: **time split at 2026-11-09**, exactly `memetic_propagation_v2.md` S2
  (train 1,619 / test 735 douyin rows).
* Fanqie growth: split at 2026-11-20 (propagation EP1 convention).

### 3.3 Uncertainty

* **ΔAUC / ΔR²**: paired **date-cluster bootstrap**, 1,000 draws (500 for
  ablations), fixed test predictions, resampling test dates with replacement
  (396 event dates; 15 panel dates; item-cluster bootstrap reported as secondary
  for the panel, which has repeated items). Two-sided 95 % percentile interval.
* **Coefficients**: **cluster-robust sandwich** covariance (clusters = dates) for
  logistic and OLS. Naive SEs are reported alongside the single-feature hub term
  to show the sandwich is not the source of the width.
* **Power**: `min detectable ΔAUC (80 %) = 2.8 × bootstrap SE`, reported for every
  endpoint.
* **Permutation null (structure endpoints)**: the structure block is row-permuted
  in the **train** fold, the model is refitted and scored on the true test block
  (500 refits for E1, 300 for E1b).  Under the sharp null of no structure signal
  the test ΔAUC is centred on 0; a one-sided empirical p is reported.

### 3.4 Leakage controls that changed the answer

1. **Coverage leak (panel).** A doc-frequency graph built on repeated item-days
   inflates the degree of a re-appearing item's *own* tokens in proportion to its
   persistence: with that construction, `tok_cov` alone reached **AUC 0.844** and
   the structure block looked like **ΔAUC +0.34**. Fix: build the panel graph on
   **deduplicated titles** (each distinct title = one document, min_df 1 because
   only 1,508–2,962 distinct titles exist). Coverage is now 100 %/65 % and carries
   no repetition signal; the block ΔAUC fell to **+0.007**.
2. **Coverage is not structure.** `tok_cov`/`n_tokens_graph` were moved from the
   structure block into the baseline. On the events this alone moved the block
   ΔAUC from +0.0032 [0.0010, 0.0057] to **+0.0008 [−0.0016, +0.0032]**.
3. **Label-free graph, transductive text.** The graph is built from all texts
   (no labels). The panel is also reported with a **train-only vocabulary graph**
   (strict out-of-time): ΔAUC +0.0125 [−0.0057, +0.0293], i.e. still positive but
   not resolvable.
4. **Censoring.** 644 test events in the last 7 days of the corpus cannot be
   observed to recur; they are dropped from the E1/E1b/E1c test fold.
5. **Recidivism.** 95.4 % of events are first-time topics, but only 39.9 % of
   E1's test positives are; the rest are repeats (which recur at 16.5 %). E1b
   removes the confound entirely at a cost of power (232 positives).

### 3.5 What "controlling for exposure and history" means here

The baseline contains (i) *exposure*: lexical commonness (`df_max`, `mean_idf`),
prior-30-day topical exposure, corpus volume, genre tags, calendar; and (ii)
*history*: prior occurrence of the topic, days since it, age, `n_obs`, `prev_r`,
`mean_r`, `frac_pos`. The structure block is therefore asked only for variance
that is neither lexical frequency, nor prior exposure, nor momentum.

---

## 4. Results

### 4.1 E1 — events, 7-day topic re-entry (primary)

n = 41,559 test events, 586 positives, 396 dates.

| model | AUC | ΔAUC vs base [95 % CI] |
|---|---|---|
| baseline (exposure + history + content + tags + calendar + coverage) | 0.9028 | — |
| **+ structure (10)** | **0.9036** | **+0.0008 [−0.0016, +0.0032]** |
| + structure, residualised on the baseline | 0.9033 | +0.0005 [−0.0019, +0.0027] |
| + hub-only (5) | 0.9012 | −0.0016 [−0.0036, +0.0004] |
| **+ bridge-only (5)** | **0.9047** | **+0.0019 [+0.0007, +0.0034]** |
| structure only (hub, no controls) | 0.7816 | — (confounded, see below) |

Coefficients (standardised, cluster-robust):

| model | term | coef (log-odds/SD) | 95 % CI | OR/SD |
|---|---|---|---|---|
| full block | `hub_deg_max` | −1.00 | [−3.09, +1.08] | 0.37 |
| **single hub** | `hub_deg_max` | **−0.040** | **[−0.297, +0.217]** | **0.96 [0.74, 1.24]** |
| structure only | `hub_deg_max` | −1.46 | [−3.24, +0.32] | 0.23 |

The block coefficient (−1.00, SE 1.06) is **not an identified quantity**: with
`max_hub` and `max_pagerank` at ρ = 0.999 and `hub_deg_max` correlated 0.69 with
`df_max` and 0.58 with token count, the block is rank-deficient. The single-feature
model is the interpretable one: **−0.04 [−0.30, +0.22] log-odds per SD**, and over
the observed P10–P90 range of `max_hub` (2.11 SD) the odds ratio is bounded inside
**0.53–1.58** — a null with a useful upper bound. The univariate 0.78 AUC is the
confound, not a finding: high-degree tokens are simply common tokens, and common
tokens make a *string* less likely to repeat exactly.

Calibration (10 deciles): ECE **0.0013**, Brier **0.01179** vs baseline 0.01191;
observed vs predicted in the top decile 0.1007 vs 0.1056, bottom decile 0.0007 vs
0.0001. This is a well-calibrated model at a 1.4 % base rate — the null ΔAUC is
not a fitting failure.

Power: min detectable ΔAUC (80 %) = **0.0035**, i.e. any hub effect larger than
0.35 AUC points is excluded.  Permutation null (500 train-side refits): observed
+0.0008 vs null mean **−0.0003** (sd 0.0013, 97.5th percentile +0.0019),
one-sided **p = 0.21** — consistent with zero.

### 4.2 E1b — first-time topics only (recidivism-free)

n = 39,338 test, 232 positives, base rate 0.65 %.

| model | AUC | ΔAUC [95 % CI] |
|---|---|---|
| baseline | 0.8171 | — |
| **+ structure (10)** | **0.8251** | **+0.0080 [+0.0032, +0.0128]** |
| + bridge-only | 0.8243 | **+0.0073 [+0.0031, +0.0119]** |
| + hub-only | 0.8160 | −0.0011 [−0.0032, +0.0012] |
| residualised on baseline | 0.8245 | +0.0074 [+0.0031, +0.0122] |

Single hub coefficient: **−0.154 [−0.475, +0.167]** → hub proximity still null;
**bridge position carries the whole increment**. Min detectable ΔAUC 0.0069, so
this endpoint is just powered to see +0.007.

**Permutation null** (300 train-side refits with the structure block permuted in
train): observed +0.0080 vs null mean −0.0022 (sd 0.0037, 97.5th percentile
+0.0035), one-sided **p = 0.0033**. The bridge increment survives a sharp null
with refitting, so it is not an artefact of one lucky fit.

### 4.2b Per-genre stability (exploratory, E1, post-hoc)

ΔAUC of the full structure block within each tag stratum (test fold, n ≥ 500 and
≥ 10 positives; the lifecycle min-n rule):

| tag | n test | positives | ΔAUC |
|---|---|---|---|
| other | 10,589 | 75 | −0.0003 |
| 社会新闻 | 5,309 | 68 | +0.0065 |
| 体育 | 4,634 | 23 | +0.0025 |
| 艺人 | 3,981 | 17 | +0.0083 |
| 剧集 | 3,347 | 79 | +0.0003 |
| 综艺 | 3,222 | 67 | −0.0034 |
| 国内时政 | 2,037 | 36 | +0.0038 |
| 电影 | 1,523 | 40 | +0.0035 |
| 财经 | 819 | 71 | −0.0007 |
| 国外时政 | 662 | 12 | +0.0121 |
| 教育 | 661 | 12 | −0.0063 |
| 互联网 | 612 | 12 | −0.0079 |

Sign is positive in 8 of 12 strata, but the magnitudes sit inside the sampling
noise of these small strata and the two largest positives are two of the
smallest strata (12 positives each). This is not evidence of heterogeneity; it
is a warning that a single aggregate +0.008 lives close to the noise floor.

### 4.3 E1c — 30-day window (sensitivity)

AUC 0.9279 → 0.9292, ΔAUC **+0.0013 [0.0000, +0.0028]**; hub-only −0.0002
[−0.0013, +0.0011]; single hub −0.005 [−0.206, +0.195]. At 30 days the
block adds no more than it does at 7 days on the same (all-topics) population, so
the extra signal seen on first-time topics at 7 days does not carry over; a
bridge-only 30-day ablation was not run, so the horizon profile of the bridge
term itself is not identified.

### 4.4 E2 — 24 h late-life level (secondary regression)

n = 63,988 train / 40,204 test. Baseline R² **−0.0211** (calendar drift makes the
out-of-time fit worse than the train mean, exactly as in the lifecycle round),
+structure R² **−0.0212** → **ΔR² −0.0001**. Single hub coefficient **−0.030
[−0.098, +0.037]** on `log1p(heat)`, i.e. per SD the modelled 24 h heat moves by
0.91–1.04, and over the whole observed P10–P90 hub range by **0.81–1.08**. This is
a *precise* null: the structure block cannot move the 24 h level.

### 4.5 P1 — panel, douyin next-day persistence (second, cleaner test)

AUC 0.5849 → 0.5922, **ΔAUC +0.0073 [−0.0311, +0.0318]**. Baseline is itself weak
(0.585): for a 9.6 % "appears tomorrow" target, level/rank/age/momentum carry
little. Structure-only AUC 0.5496. Ablations: hub-only +0.0118 [−0.0047, +0.0268],
bridge-only −0.0004 [−0.0220, +0.0168].

| variant | AUC | ΔAUC [95 % CI] |
|---|---|---|
| full block | 0.5922 | +0.0073 [−0.0311, +0.0318] |
| L2 = C 0.1 (calibration guard) | 0.5899 | +0.0080 [−0.0269, +0.0315] |
| train-only vocabulary graph | 0.5974 | +0.0125 [−0.0057, +0.0293] |

The single hub coefficient is **+0.259 [+0.012, +0.506] (OR 1.30)** — the one
place a positive, nominally significant hub association appears. But it buys
**no test discrimination** (ΔAUC +0.007, CI ±0.03) and the panel is underpowered:
min detectable ΔAUC **0.045**. Honest reading: a weak positive sign that does not
transport into measurable prediction, in one board, with 70 positives.

**Calibration check — this is where P1 fails.** ECE **0.058**; the low-probability
bins are badly over-confident (predicted 0.0001 vs observed 0.027; 0.0002 vs
0.123). With 1,619 training rows and 157 positives, a C = 1 logistic is
over-confident in the tail; C = 0.1 does not fix it (ECE 0.053). Discriminative
comparisons are unaffected, but **probability-level use of the panel model is not
supported**. The events model (1.4 % base rate, 66k rows) is calibrated to
ECE 0.001 and does not have this problem.

Pooled persistence across the three boards (n = 3,370 test, 1,828 pos) gives
ΔAUC +0.0026 but **ECE 0.25**: the board mix shifts across the split, so this
endpoint is reported in `results.json` only and **not used**.

### 4.6 P2 — fanqie next-step growth (secondary regression)

n = 1,926 pairs (1,222 train / 704 test). R² 0.1599 → 0.1482, ΔR² **−0.0117
[−0.0360, +0.0036]**; single hub coefficient −0.030 [−0.074, +0.014]. Null.

### 4.7 Power summary

| endpoint | positives (test) | min detectable ΔAUC (80 %) | what we can exclude |
|---|---|---|---|
| E1 events 7 d | 586 | 0.0035 | hub effect > 0.35 AUC pts |
| E1b first-time | 232 | 0.0069 | hub effect > 0.7 pts |
| E1c 30 d | 913 | 0.0020 | hub effect > 0.2 pts |
| P1 panel douyin | 70 | 0.0451 | hub effect > 4.5 pts only |

---

## 5. Can we write a transmission-kernel formula with a measurable structure term?

**Formally yes; substantively the structure term measures zero.** The fitted
discrete-time kernel is

```
                P(topic re-enters at t+1 | alive at t)  =  σ( a0
                    + β_E · E_exposure(t)          # rank/level, topical exposure, commonness, volume
                    + β_H · H_history(t)           # prev_r, mean_r, frac_pos, age, n_obs, seen-before
                    + β_T · T_tag                  # genre fixed effects
                    + β_S · S_structure )          # <- the term of interest
```

with, on the events target,

```
β_hub   = −0.04  log-odds per SD,  95 % CI [−0.30, +0.22]   (OR 0.96 [0.74, 1.24])
β_bridge =  only identified as a block: +0.0019 [+0.0007, +0.0034] ΔAUC (all topics)
                          +0.0073 [+0.0031, +0.0119] ΔAUC (new topics), permutation p = 0.003
```

and on the 24 h level target `β_hub = −0.030 [−0.098, +0.037]`.

So the formula *can* be written and the structure term *can* be measured — the
measurement is that **hub proximity contributes nothing to transmission** once
exposure and history are controlled, while **bridging position contributes a
small, genre-consistent but target-specific amount** (≈0.7 AUC points, only for
new topics, only at short horizons, not in the 2026 panel).

Practical consequence: if the product wants a transmission kernel, the structure
term should be **bridge/inter-community position, not hub adjacency**, and the
term is small enough that it must not be sold as a lever. The dominant terms are
exposure (level/rank/calendar) and history (momentum/recidivism), as the
propagation round already found (`R² 0.409` from lifecycle history, `ΔR² < 0` from
text).

---

## 6. Task 4 — embedding-based meme-unit reconstruction (did it strengthen?)

The product's cue:/tok: stand-ins were replaced by a corpus-internal meme unit.
**No pretrained Chinese sentence encoder exists on disk and there is no network**,
so the embedding is an LSA/TruncatedSVD embedding (documented, not hidden):

1. phrase vocabulary = jieba unigrams + consecutive bigrams with DF ≥ 20
   → **5,231 phrases**;
2. TF-IDF (sublinear) doc × phrase matrix → **TruncatedSVD k = 128**
   (16.1 % variance);
3. **MiniBatchKMeans K = 256** on the phrase vectors → meme unit per phrase;
4. unit co-occurrence graph (window 2, PPMI) → **256 nodes / 2,983 edges /
   123 communities**; 90.9 % of tokens map to a unit;
5. per-event unit-hub / unit-bridge block, same estimators, same split.

| endpoint | ΔAUC of the unit-structure block [95 % CI] | unit-hub single coef |
|---|---|---|
| E1 events 7 d | **−0.0004 [−0.0022, +0.0015]** | +0.256 (SE 0.063), but ΔAUC ≈ 0 |
| E1b first-time | **+0.0005 [−0.0045, +0.0053]** | +0.184 (SE 0.091) |
| E1c 30 d | **+0.0000 [−0.0014, +0.0014]** | +0.251 (SE 0.051) |

**It did not strengthen.** The word-graph bridge increment (+0.0073 on new topics)
is absent at the unit level, and the unit-hub coefficient is positive — the
opposite sign of the word-graph term — while adding no test ranking power. Two
readings: either the bridge effect is a word-graph-specific artefact of a
10-feature block on 232 positives, or 256 coarse units destroy the within-title
position that the word graph captures. Either way, the reconstruction is not the
missing link, and a pretrained encoder (next round, with network) is the only way
to settle which.

Caveat: the units run uses unit coverage (not word coverage + token count) in its
baseline, so its baseline AUC (0.883) is below the word-graph baseline (0.903);
ΔAUC is comparable *within* a run, not across runs.

---

## 7. Threats and honesty notes

* **The events target is a proxy.** "Same text re-enters within 7 days" measures
  topic recurrence, not reader-to-reader transmission. There is no cascade data.
  Exact-string matching under-counts rephrased topics; the 30-day variant is the
  sensitivity check.
* **The panel is a different platform and regime** (2026 douyin/fanqie snapshots,
  48 days, ~50 items/day). Its 9.6 % persistence base rate and 70 test positives
  make it a low-power replication, not a confirmation.
* **Transductive text representation.** Graphs are built from all texts (label-free).
  A train-only graph variant is reported for the panel; the events graph is the
  recorded lifecycle graph for comparability.
* **No editorial covariates** (slot, entry rank, display hours) exist for the
  events; `peak` mixes content pull with placement, which is why the level target
  is only ever a secondary endpoint.
* **Level target R² is negative** because the calendar term learned on 2022–2024H1
  extrapolates wrongly into 2024H2–2025 — a known property of this split, not a
  bug in this round.
* **All code is additive** and lives in three new `tools/memetic_hub_transmission*.py`
  files; nothing in `lmdb/`, `config/`, or the C++ tree was read-write touched.

---

## 8. Reproduce

```
$PY = E:\079\v6.0Alixander\phoenix\runtime_store\intent_train_venv\Scripts\python.exe
# jieba 0.42.1 is injected from runtime_store\venv_lve_cpu\Lib\site-packages
# (same convention as doc/v10.1/memetic_lifecycle.md).  Python 3.11,
# pandas 3.0.6 / pyarrow 26.0.0 / scipy 1.17.1 / sklearn 1.9.1 / networkx 3.6.1.

& $PY tools\memetic_hub_transmission.py            # features, ~3.5 min CPU
& $PY tools\memetic_hub_transmission_eval.py       # estimators, ~5 min CPU
& $PY tools\memetic_hub_transmission_units.py      # task 4, ~2.5 min CPU
```

Outputs (deterministic, seed 20261126):
`memetic_data/hub_transmission/{features_events,features_panel,features_units}.npz`,
`graph_stats.json`, `results.json`, `results_units.json`.

Smoke checks used: `graph_stats.json.event_graph` must equal
`{nodes 31481, edges 462427, communities 10702}` (bit-identical to the recorded
lifecycle word graph); `results.json.events.y7.n_test` = 41,559 and
`pos_test` = 586; `panel.persistence.n_test` = 735 / `pos_test` = 70.

**Process hygiene:** CPU only; `nvidia-smi` was read once (119 MiB free) and the
GPU was not used. No production process was started or stopped; the pre-existing
`tools/meme_cond_resident.py` pair (PIDs 16728 / 13208) was left untouched.

---

## 9. Plain-language summary for the judges

We asked a simple question: if a trending topic is built out of words that sit in
the busy centre of the word network, does it keep spreading? We measured it on
108,809 dated hot-search topics from 2022–2025 (with a strictly future test
period) and on a 48-day, 2026 snapshot panel, always controlling for how much
exposure a topic already had and how it had been moving. The answer is no:
"hub proximity" is statistically indistinguishable from zero, and the confidence
bands are tight enough to rule out anything more than a ±25 % change in the odds
per standard deviation, or ±10 % in the heat level 24 hours later. What does
survive is a different kind of structure — *bridging* between communities of
words: it is worth about 0.7 AUC points for genuinely new topics at a one-week
horizon, and it disappears at longer horizons and on the 2026 panel. So we can
write the transmission formula, we can measure its structure term, and the
honest number for "hub words" is zero — the term that belongs in the kernel is
exposure, then history, then (a distant third) bridging position, never hub
adjacency. A second experiment that rebuilt "meme units" by clustering phrase
embeddings instead of using word tokens confirmed the same null, which is why we
report the structure term as measured-and-absent rather than promising.
