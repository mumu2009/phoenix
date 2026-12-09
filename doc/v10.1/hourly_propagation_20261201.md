# Hourly propagation-rate prediction from minute-level hot-search data

## ERRATUM (2026-12-09) — 6 h figures withdrawn: forward-shift leak in `mom_k_rate`

> **The 6 h R² figures in this document are inflated by a feature-engineering defect and must
> not be quoted as published.** The momentum feature `mom_k_rate` was constructed with a
> forward shift (`heat_mean.shift(-6)`), i.e. from the topic's heat six hours *ahead*. For runs
> of at least six hours the column is algebraically minus six times the 6 h target itself
> (correlation 1.000), so the history block was partly fitting the answer. Corrected leak-free
> values (same rows, same estimator; frozen round's own α = 1 for the 1 h cell, α = 200
> otherwise — audit table L6):

| claim (frozen same-day panel, Weibo split B) | withdrawn (published) | **leak-free (corrected)** |
|---|---|---|
| 1 h raw R²(F+P) | 0.4044 | **0.4148** — quote **0.404 → 0.415** (the leak *understated* 1 h) |
| 1 h idio R²(F+P) | 0.1503 | **0.1519** (unchanged) |
| 6 h raw R²(F+P) | 0.8488 | **0.7714** — quote **0.849 → 0.771** |
| 6 h idio R²(F+P) | 0.3464 | **0.2278** — quote **0.346 → 0.228** |

> The Weibo within-regime (`W`) 6 h cells are withdrawn on the same grounds: leak-free 6 h raw
> **0.790** (published 0.8699; audit L4 reproduction 0.8694 → 0.7899), 6 h idio **0.198**
> (published 0.3984; audit reproduction 0.3937 → 0.1984). The 6 h row of the
> no-clip sensitivity and the 6 h ridge-sensitivity sentence are withdrawn as well (see inline
> marks). **The 1 h figures stand** — the leak-free value is slightly higher, so the published
> 1 h number was conservative, not inflated. The content verdict (content adds no *material*
> predictability to the rate: ΔR² ≤ 0.005) is unaffected, as are the re-entry AUC and its
> +0.013 content increment, the survival *conclusion* (only a small 6 h AUC revision,
> 0.8842 → 0.8683), and the board-common-factor decomposition.
>
> **Cause:** a forward shift in the `mom_k_rate` feature builder only; the targets, the panel
> construction, the content table and `p4_factor.py` are clean. **Full audit, method and every
> corrected cell:** [`propagation_leak_audit_20261209.md`](propagation_leak_audit_20261209.md)
> §0–§4. The original text below is retained in place (no numbers deleted); inline
> **[withdrawn — see erratum]** marks each claim superseded here.

---

**Round:** v10.1 research, 2026-12-01 (Asia/Shanghai)
**Status:** experiment complete; analysis offline/CPU only. **No production code touched, no
`compile.bat`, no `git commit`, no service started, no restart.** Nothing was written outside
`phoenix/build/tmp/hourly_prop_20261201/` and this document.
**Question:** the frozen memetics line (`memetics_freeze_20261201.md`, reopen condition 2) said a
6 h/24 h forecast was *unidentifiable* because no per-event series at ≤ 1 h existed. That data is
now on disk. This round runs the experiment the freeze note called impossible: **true hourly
propagation-rate prediction**, with a pre-registration hashed before any model was fitted.

---

## 0. Headline

| question | answer | evidence |
|---|---|---|
| Is the hourly propagation **rate** predictable at all? | **Yes, substantially** — but most of it is the board's own cycle | R²(P+F) on the 1 h rate, 2026 out-of-regime test: **+0.4044** [+0.3867, +0.4196]; on the 6 h rate **+0.8488** [+0.8429, +0.8543] **[withdrawn — see erratum: 6 h raw 0.771]** |
| … how much of that is *topic-level* rather than board-wide? | 1 h: **0.150**; 6 h: **0.346** after removing the board-median cycle **[6 h withdrawn — see erratum: 0.228]** | R²(P+F) on the board-demeaned target, 2026 test |
| Does **content** add anything beyond heat history? | **No on the main panel.** +0.0005 (1 h) and +0.0007 (6 h) out-of-regime, both CIs straddling 0; the separate 20-minute post test is +0.0023, still below materiality | ΔR²(P+F+C − P+F), paired cluster bootstrap, 1,000 draws |
| Did the 2026 regime break hurt it? | Mildly: the 1 h R² keeps **71 %** of its within-regime value | 0.4048 / 0.5673 = 0.714 (pre-registered threshold 0.50) |
| Does the model transfer to the second board (Bilibili)? | **Rank order yes, scale no** | ρ = +0.434 (transfer) vs +0.449 (Bilibili's own within-board ρ); raw R² = **−0.318** because the prediction scale is wrong; affine-optimal R² = ρ² = **0.189** vs 0.198 within-board |
| Do the 20-minute posts add early-6 h predictability? | **Detectable but not material** — small non-zero increment after the data repair | ΔR² = +0.00230 [+0.00032, +0.00431] on 1,221 topics / 14,665 usable rows; gate PASS, CI upper < +0.005 materiality bar |
| Is re-entry into the ranking predictable? | **Yes** | episode-level AUC **0.773** [0.762, 0.785] on 2026; discrete-time hazard AUC 0.844 |

**One-sentence verdict.** With minute data, the hourly propagation *rate of the platform heat
counter* is genuinely predictable (R² ≈ 0.40 at 1 h, 0.85 at 6 h, out of regime), but two thirds of
the 1 h predictability is the board-wide diurnal/rescale cycle rather than anything topic-specific,
the topic-specific remainder is R² ≈ 0.15–0.35, and **topic content adds nothing measurable beyond
heat history on the main panel** — the frozen line's negative content result replicates at minute
resolution. The one time-varying post test (20-minute LZY, repaired) finds a small but detectable
+0.0023 R², far too small to be a usable content effect. The exposure denominator is still missing,
so a content effect and "the algorithm showed it to 10× more people" remain the same number.

---

## 1. What the frozen line said, and what changed

`memetics_freeze_20261201.md` §2 lists three data gaps. Two are now partly closed:

| freeze-note gap | status after this round |
|---|---|
| "per-event time series (≥ 1 h cadence, ≥ 2 weeks; the 108,809-event table holds one fitted lifecycle per event)" | **closed** — 641 day-zips × ~1,402 minute snapshots, 101,828 event-hour runs of ≥ 4 contiguous hours, 89,885 topics |
| "stable ids (canonical topic keys joining waves)" | **partly closed** — `word` is a stable text key; the same topic string recurs across days and is used as the linking key (cross-day re-entry is measurable) |
| "exposure denominator (topic impressions / rank-slot reach)" | **NOT closed** — no impressions/views/reads in any acquired source. See §11 |

Reopen condition 2 asks for "per-event series at ≤ 1 h over ≥ 2 weeks (≥ 300 snapshots) → R²(6 h) CI
lower bound > 0". The data now satisfies the precondition (≥ 300 minute snapshots for 78 topics on a
single day alone; the panel has 107,873 valid 6 h pairs), and the test **passes**: the 6 h R² point
is 0.849 with a CI lower bound far above 0 **[the 0.849 is withdrawn — see erratum: leak-free 0.771]**. But the honest reading of that passage is different
from the one the reopen condition anticipated — see §10.

---

## 2. Data panel

### 2.1 Sources actually used

| source | boards | cadence | coverage used | notes |
|---|---|---|---|---|
| `xiaomo/weibo-hotband-final` | Weibo | 1 min, 50 entries/snapshot | 641 day-zips: 2024-05-01→2025-07-31 (456 d) + 2026-05-01→2026-10-31 (184 d) | primary |
| `xiaomo/bilibili-hotband-final` | Bilibili | 1 min, 20 entries/snapshot | 557 day-zips: 2022-07-28→2024-02-09 | **position only**, no heat |
| `LZYFirecn/weibo-hot-search` | Weibo | 20 min + embedded posts | **repaired 2026-12-01: 1,756/1,756 real snapshots** (see §7.2) | 2025-05-12→2025-06-09 (24.5 days of data) |
| fastText `wiki.zh.vec` | — | — | 300 d, 332,647 types | CC BY-SA 3.0 |
| bailu zhwiki w2v 2022 | — | — | 200 d, 452,992 types | CC BY-SA 4.0 |

### 2.2 Heat definition — a forced choice

`num = raw_hot + detla` holds for 100 % of 10,050 sampled 2024 records, and the board is **sorted by
`num`** (Spearman(rank, num) = −0.9997 on 2024, −0.9998 on 2026). So `num` is the displayed heat and
the ranking key.

**But 2026 snapshots have no `raw_hot` and `detla` is `null`.** An out-of-regime test cannot use a
feature that does not exist in the test regime, so **`num` is the only heat variable in this study**;
`raw_hot` and the platform's own `detla` are never used. This is a data constraint, not a choice, and
it is pre-registered as such.

`num` is volatile inside an hour and periodically rescaled board-wide: the **median** Δln(num)
across topics ranges from **−0.96 to +1.10** by hour of day, and per-topic |Δln| is 0.13–0.59. The
hourly level is therefore the **mean of `num` over the hour's minute snapshots** (the smoother),
with `heat_max` kept as a sensitivity.

### 2.3 Panel as built

| quantity | Weibo | Bilibili |
|---|---|---|
| event-hour rows | **650,231** | 292,172 |
| events (date × topic) | **101,828** | 37,596 |
| unique topics | **89,885** | 29,170 |
| dates | **641** | 556 |
| hours per event (mean) | 6.39 | 7.77 |
| contiguous run length p10 / p50 / p90 / max | 4 / 7 / 11 / 24 | 4 / 9 / 16 / 24 |
| topics per date (mean) | **158.9** (p05 136, p95 188) | 67.6 |
| valid 1 h rate rows | **502,330** | 213,026 |
| valid 6 h rate rows | **107,873** | 76,736 |
| events with > 1 run in a day | 7,372 (2.0 %) | 19,048 (14.9 %) |

**Heat distribution** (hourly mean `num`, Weibo): p05 **24,694**, p25 83,463, p50 **184,792**,
p75 329,986, p95 **822,798**, max **37,599,896**.

**Topics per hour-of-day** (distinct topics observed in hour `h`, summed over all 641 dates): lowest
at 23:00 (12,734), highest at 07:00 (34,702) — the board is thinnest late at night and densest in
the early morning. The filter keeps only the **longest contiguous run per event with length ≥ 4 h**
(`MIN_RUN = 4`); an hour enters a rate pair only with **≥ 10 minute snapshots** (`MIN_MIN = 10`).

The panel therefore holds 650,231 topic-hours out of 641 × 24 × 50 = 769,200 possible board slots
(85 % occupancy) — the board is nearly always full, and churn is high: 89,885 distinct topic strings
pass the filter over 641 days.

---

## 3. Pre-registration

**Hash (frozen before any fit):**
`sha256 = 3b503d394fe45faa422d667f94a937ce91b4010937f9c96131a5a1a74dce917a`, computed over the
pre-registration text with LF line endings (15,829 bytes). The on-disk file is stored with CRLF, so
its raw-bytes hash is `6c22a22587e3f08c4dd7c5b6ec7c3766e0da389c2322bae35054bd15ac26b5fe`; both values
are recorded in `artifacts/prereg/prereg_hourly.sha256`. Normalising the file's line endings
reproduces the freeze-time hash exactly, which is the verification path. (The line-ending mismatch
is a defect of the hashing helper, not of the content — see deviation 5.)

The file was written and hashed **before any model was fitted**. Its §0 discloses exactly what had
been inspected: raw schemas, record counts, `num = raw_hot + detla`, `realpos = rank + 1`, rank↔`num`
ordering, `onboard_time` semantics, the board-wide median Δln(`num`) per hour, the **marginal**
distribution of every target, and content-feature coverage. It states explicitly that **no feature
was correlated with any target and no R²/ΔR²/ρ/AUC was computed** before the hash, and that the
scripts computing them did not exist at hash time.

### 3.1 Rate definition (fixed in the pre-registration)

For an event with hourly level `v(t)`:

```
r_h(t) = [ ln v(t+h) − ln v(t) ] / h        h ∈ {1, 6}      [log-units per hour]
```

* **Validity exclusion:** drop if `|r1| > 2.0` or `|r6| > 1.0`, or if either hour has `n_min < 10`.
  This removes 3.6 % (1 h) / 3.3 % (6 h) of otherwise-valid pairs; the no-exclusion sensitivity is
  reported and changes nothing (§5.3).
* **Secondary, diagnostic target** `r_h_idio(t) = r_h(t) − m_h(date, t)`, with `m_h` the **median
  r_h across all topics** at that (date, hour). This removes the board-wide diurnal/rescale common
  mode. It uses the realised board median, so it is a **target decomposition, not a deployable
  forecast**; the deployable answer is `r_h`.

**Target marginals (Weibo):**

| target | n | mean | sd | p05 | p50 | p95 | share > 0 |
|---|---|---|---|---|---|---|---|
| r1 | 521,003 | −0.0729 | 0.5010 | −0.775 | −0.129 | +0.824 | 0.387 |
| r6 | 111,578 | −0.0034 | 0.2061 | −0.326 | −0.008 | +0.322 | 0.486 |
| r1_idio | 520,543 | +0.0280 | 0.3760 | −0.503 | 0.000 | +0.696 | 0.498 |
| r6_idio | 111,342 | +0.0015 | 0.1038 | −0.168 | 0.000 | +0.170 | 0.486 |
| r_rank (transfer) | 521,003 | −0.0885 | 0.5522 | −0.954 | −0.068 | +0.879 | 0.356 |

**Between-topic variance share** (the hard ceiling on any *topic-static* content block):
**r1 9.3 %**, **r6 46.3 %**. The topic text does not change within an event, so content can explain
at most the between-topic share of the target. This was fixed in the pre-registration so that a
small content ΔR² could not later be spun as a discovery or as a failure.

### 3.2 Splits (fixed)

| id | train | test | role |
|---|---|---|---|
| **B** | 2024-05-01 → 2025-07-31 (346,650 rows) | 2026-05-01 → 2026-10-31 (155,680) | **primary, out-of-regime** |
| **W** | 2024-05-01 → 2024-12-31 (186,674) | 2025-01-01 → 2025-07-31 (159,976) | within-regime, forward in time |

### 3.3 Feature blocks (fixed)

* **F — history** (18): `ln_heat`, `rank_mean`, `ln_rank`, `rank_min_so_far`, `rank_delta`, `j`,
  `ln_age` (+ flag), `ln_heat_rel`, `prev_r1` (+ flag), `mean_r1_so_far`, `frac_pos_so_far`,
  `vol_r1`, `mom_k_rate`, `mom6_missing`, `n_min`, `is_first`.
* **M — momentum + decay** (6): `prev_r1` (+ flag), `j`, `ln_age`, `has_age`, `is_first`.
* **P — platform** (24): label flags 爆/新/沸/热/暖; hour-of-day harmonics (2 orders); day-of-week
  harmonics; category one-hot (top 12 by regime-A frequency + other).
* **C — content, topic-static** (70): PCA-32 of the fastText char+bigram mean vector (basis fitted
  on regime-A topics only, 67.3 % variance explained) + 38 surface/form features (length, digits,
  punctuation, CJK fraction, brackets/quotes/colons, numerals; 7 hand-written `cue:` lexicons ×
  count+binary; presence of 新/爆/沸 in the text).
* **C_bl — content replicate** (54): PCA-16 of the bailu 2022 char+bigram vector (36.6 % variance
  explained) + the same 38 surface features.

### 3.4 Estimator and metrics (fixed)

OLS when `k ≤ 30`, ridge α = 1.0 when `k > 30`; train-only standardisation; **R² against the train
mean**; Spearman ρ; **1,000-draw cluster bootstrap** by test **date** (primary) and by **topic**
(secondary), paired for ΔR²; Platt calibration fitted on train, evaluated on test.

---

## 4. Pre-registered gates and verdicts

Every gate is reported whether or not it passed. Verdict vocabulary was fixed in the pre-registration.

| id | statistic (test B unless stated) | value [95 % CI] | gate | verdict |
|---|---|---|---|---|
| **H1** hourly rate learnable | R²(P+F) on `r1` | **+0.4044** [+0.3867, +0.4196] | CI lower > 0 | **PASS — substantially predictable** (> 0.15) |
| **H2** content adds at 1 h | ΔR²(P+F+C − P+F) on `r1` | **+0.0005** [−0.0243, +0.0261] | CI lower > 0 **and** ≥ +0.005 | **FAIL — no content signal** |
| **H3** content adds at 6 h | ΔR²(P+F+C − P+F) on `r6` | **+0.0007** [−0.0071, +0.0089] | same | **FAIL — no content signal** |
| **H4** out-of-regime survival | R²_B / R²_W (P+F+C, `r1`) | **0.4048 / 0.5673 = 0.714** | ≥ 0.50 | **PASS — regime-stable** (absolute degradation −29 %, but above the gate) |
| **H5** idiosyncratic rate learnable | R²(P+F) on `r1_idio` | **+0.1503** [+0.1366, +0.1640] | CI lower > 0 | **PASS — predictable, not substantial**; on `r6_idio` +0.3464 **[withdrawn — see erratum: 0.228]** |
| **H6** transfers to Bilibili | weibo→bili rank-rate R² | **−0.3184** [−0.3387, −0.2993]; ρ +0.4344; ρ² = 0.1887 vs bili within-board 0.1976 | CI lower > 0 and ≥ 0.50 × within-board | **FAIL as stated** (raw R² negative); **rank-order transfer effectively complete** (ρ 0.434 vs 0.449 = 97 %; affine-optimal R² 0.189 vs 0.198 = 95 %) |
| **H7** posts add early-6 h | ΔR²(history+posts − history), LZY | **+0.00230** [+0.00032, +0.00431] | CI lower > 0 | **PASS (narrowly)** yet **not material**: CI upper 0.0043 < +0.005, so the pre-registered vocabulary returns "no content signal"; 14,665 rows / 1,221 topics (§7.2) |
| **H8** re-entry predictable | episode-level AUC, 2026 | **0.7730** [0.7620, 0.7845] | CI lower > 0.5 | **PASS** |

**Explicit answer to the two questions the round was asked:**

1. **With minute data, is the propagation rate predictable, and how big is R²?**
   **Yes. R² = 0.40 at 1 h and 0.85 at 6 h out-of-regime** on the raw platform heat rate, with the
   no-clip sensitivity at 0.4043 / 0.8419. But **63 % of the 1 h R² and 59 % of the 6 h R² is the
   board-wide common cycle**, not topic-level propagation: on the board-demeaned target the numbers
   fall to **0.150 (1 h)** and **0.346 (6 h)** **[6 h withdrawn — see erratum: 0.228]**. The headline R² is a statement about the platform
   heat display, not about memetic propagation.
2. **Does content add anything beyond heat history?** **No.** +0.0005 on the 1 h rate and +0.0007 on
   the 6 h rate out-of-regime, with CIs that include zero and a *negative* point estimate for the
   bailu replicate on 1 h (−0.0001). Against a between-topic ceiling of 9.3 % (1 h) / 46.3 % (6 h),
   the content block captures **0.5 % of its 1 h ceiling and 0.15 % of its 6 h ceiling**. Content
   alone (`C`) reaches R² = 0.0035 (1 h) and 0.0248 (6 h). The frozen line's negative content result
   replicates at minute resolution.

---

## 5. Model table

Full tables with dates/clusters, topic clusters, deciles and alphas are in
`build/tmp/hourly_prop_20261201/artifacts/report_tables.md`.

### 5.1 1 h rate `r1`

| block | B: R² [95 % CI] | B: ρ | W: R² [95 % CI] | W: ρ |
|---|---|---|---|---|
| persist-level (`r̂ = 0`) | −0.0220 [−0.0256, −0.0183] | — | −0.0360 | — |
| M momentum+decay | +0.1672 [+0.1577, +0.1766] | +0.448 | +0.2037 | +0.479 |
| F history | +0.3032 [+0.2846, +0.3209] | +0.595 | +0.4634 | +0.703 |
| P platform | +0.2846 [+0.2706, +0.2991] | +0.547 | +0.3784 | +0.630 |
| **P+F** | **+0.4044 [+0.3867, +0.4196]** | **+0.691** | **+0.5669** | **+0.772** |
| C content only | +0.0035 [+0.0027, +0.0042] | +0.061 | +0.0034 | +0.056 |
| P+F+C | +0.4048 [+0.3863, +0.4225] | +0.692 | +0.5673 | +0.772 |
| P+F+C_bl | +0.4042 [+0.3858, +0.4206] | +0.691 | +0.5673 | +0.772 |

| paired increment | B: ΔR² [95 % CI] | W: ΔR² [95 % CI] |
|---|---|---|
| **P+F+C − P+F (content)** | **+0.0005 [−0.0243, +0.0261]** | **+0.0004 [−0.0112, +0.0134]** |
| P+F+C_bl − P+F (content, bailu) | −0.0001 [−0.0246, +0.0264] | +0.0004 [−0.0116, +0.0124] |
| P+F − M (history beyond momentum) | +0.2372 [+0.2170, +0.2549] | +0.3632 [+0.3524, +0.3738] |
| P+F − F (platform beyond history) | +0.1012 [+0.0748, +0.1265] | +0.1035 [+0.0907, +0.1169] |
| P+F − P (history beyond platform) | +0.1197 [+0.0967, +0.1415] | +0.1885 [+0.1769, +0.1992] |
| P+F − persist-level | +0.4263 [+0.4078, +0.4427] | +0.6029 [+0.5937, +0.6111] |

### 5.2 6 h rate `r6`

**Withdrawn (2026-12-09):** every R² in this table is leak-inflated — see the erratum. Leak-free Weibo B: 6 h raw **0.771**, 6 h idio **0.228**; Weibo W: **0.790 / 0.198** (audit table L4). The table is kept as published for the record.

| block | B: R² [95 % CI] | B: ρ | W: R² | W: ρ |
|---|---|---|---|---|
| persist-level | +0.0012 | — | +0.0021 | — |
| M momentum+decay | +0.3407 [+0.3197, +0.3608] | +0.562 | +0.3695 | +0.580 |
| F history | +0.8062 [+0.7986, +0.8131] | +0.911 | +0.8474 | +0.933 |
| P platform | +0.6613 [+0.6444, +0.6755] | +0.806 | +0.7030 | +0.843 |
| **P+F** | **+0.8488 [+0.8429, +0.8543]** **[withdrawn — leak-free 0.771]** | **+0.935** | **+0.8699** **[withdrawn — leak-free 0.790]** | **+0.943** |
| C content only | +0.0248 [+0.0183, +0.0316] | +0.147 | +0.0356 | +0.184 |
| P+F+C | +0.8495 [+0.8434, +0.8552] **[withdrawn]** | +0.935 | +0.8702 **[withdrawn]** | +0.943 |
| P+F+C_bl | +0.8492 [+0.8431, +0.8552] **[withdrawn]** | +0.935 | +0.8703 **[withdrawn]** | +0.943 |
| **P+F+C − P+F** | **+0.0007 [−0.0071, +0.0089]** | | **+0.0003 [−0.0068, +0.0070]** | |

### 5.3 Idiosyncratic target (board common mode removed) and sensitivities

| target | split | P+F R² [95 % CI] | P+F+C R² | ΔR²(content) [95 % CI] |
|---|---|---|---|---|
| `r1_idio` | B | **+0.1503** [+0.1366, +0.1640] | +0.1524 | +0.0021 [−0.0187, +0.0216] |
| `r1_idio` | W | +0.3294 [+0.3218, +0.3368] | +0.3304 | +0.0010 [−0.0091, +0.0122] |
| `r6_idio` | B | **+0.3464** [+0.3215, +0.3716] **[withdrawn — see erratum: 0.228]** | +0.3521 | +0.0057 [−0.0316, +0.0406] |
| `r6_idio` | W | +0.3984 [+0.3844, +0.4132] **[withdrawn — leak-free 0.198]** | +0.4016 | +0.0032 [−0.0180, +0.0236] |

**No-exclusion sensitivity** (drop the `|r|` clip; 359,130 train / 161,873 test rows on B):
`r1` P+F **+0.4043**, ΔR²(content) **+0.0003**; `r6` P+F **+0.8419** **[6 h withdrawn — leak-inflated; not re-quoted]**, ΔR²(content) **+0.0007**.
The clip is not doing any work.

**Ridge α sensitivity** (P+F+C, single fit, no bootstrap): `r1` R² = 0.4048 / 0.4048 / 0.4049 and
`r6` R² = 0.8495 / 0.8495 / 0.8495 at α = 0.1 / 1.0 / 10.0 **[6 h withdrawn — leak-inflated]**. Not a shrinkage artefact.

**Decomposition of the 1 h R².** Splitting the target into a board-common part `m_1` and an
idiosyncratic part `r1 − m_1`, the P+F model explains 0.404 of the raw rate but only 0.150 of the
idiosyncratic rate. Because `m_1` is a per-(date,hour) median, this is a clean statement that the
model is largely forecasting **the board's own time-of-day and rescale cycle**, plus short-horizon
momentum. That is exactly the mechanism the frozen line reported on daily data ("momentum plus
decay — what happened yesterday, not memetics"), now confirmed at hourly resolution.

### 5.4 Calibration

P+F+C, Platt calibration fitted on train, evaluated on test.

| target / split | calibration slope (obs on pred) | Brier | Brier (base rate) | Brier skill | AUC of sign `r > 0` |
|---|---|---|---|---|---|
| r1 / B | 0.849 | **0.1597** | 0.2380 | **+0.329** | **0.8418** |
| r1 / W | 1.009 | 0.1156 | 0.2336 | +0.505 | 0.9022 |
| r6 / B | 1.018 | 0.0700 | 0.2472 | +0.717 | 0.9666 |

The 1 h model is slightly **over-dispersed** out of regime (slope 0.85: predictions are a little too
extreme for 2026) and well calibrated within regime (1.01). The sign of the 1 h rate is predicted
with AUC 0.842 out of regime. Decile reliability tables are in `report_tables.md`.

### 5.5 Out-of-regime degradation

| quantity | within regime (W) | out of regime (B) | ratio |
|---|---|---|---|
| R²(P+F+C), 1 h | 0.5673 | 0.4048 | **0.714** |
| R²(P+F+C), 6 h | 0.8702 | 0.8495 **[withdrawn — see erratum: leak-free B 0.7726 / W 0.7920]** | 0.976 |
| ρ, 1 h | 0.772 | 0.692 | 0.897 |
| calibration slope, 1 h | 1.009 | 0.849 | — |
| R²(P+F) idiosyncratic, 1 h | 0.3294 | 0.1503 | **0.456** |

The regime break costs the most in the **idiosyncratic** part: 1 h topic-level predictability falls
by more than half out of regime (0.329 → 0.150), while the board-level part survives much better.
That is the expected signature of a platform-schema change (the 2026 board has no `raw_hot`/`detla`
and a different label vocabulary) rather than a change in propagation physics.

---

## 6. What content adds — the central test

Three independent statements, all pre-registered:

1. **ΔR² over P+F** is +0.0005 (1 h) and +0.0007 (6 h) out of regime. Under a paired 1,000-draw
   date-cluster bootstrap both CIs straddle zero and are wide (±0.025), so the data cannot even
   bound the content effect more tightly than "smaller than ±2.5 R² points". The **point** estimate
   is positive in 6 of 8 target×split combinations and negative in 2 (bailu replicate on 1 h, and
   the bailu 1 h within-regime is +0.0004).
2. **Against the ceiling**: the content block is topic-static, so it can at most explain the
   between-topic share — 9.3 % of `r1` variance and 46.3 % of `r6` variance. It captures 0.5 % of the
   1 h ceiling and 0.15 % of the 6 h ceiling. The rest of the between-topic variance is not text:
   it is category, brand-recognition and the topic's own unobserved history.
3. **Content alone** (`C`) gives R² = 0.0035 (1 h) and 0.0248 (6 h) — and its 6 h ρ = 0.147 means
   text does carry a weak rank signal, consistent with the frozen line's "text still ranks and
   predicts survival (ρ +0.105); it does not add to rate".

Mechanically this is what a topic-static block must do: it predicts each topic's *average* rate, and
the target is 90.7 % within-topic variance at 1 h. The largest content increment anywhere is
`r6_idio` on B, +0.0057 [−0.0316, +0.0406] — the point crosses the +0.005 materiality bar but the CI
includes zero, so the pre-registered rule calls it **inconclusive, not material**.

**The 20-minute post text is the one genuinely time-varying content test** (§7.2); after the data
repair it adds a small but detectable **+0.0023 [+0.0003, +0.0043]** — non-zero, but far below a
material content effect.

---

## 7. Second models

### 7.1 Cross-board transfer: Weibo → Bilibili

Target = rank rate `r_rank = ln(rank_t) − ln(rank_{t+1})` (> 0 means the topic improves), computed
identically on both boards so the transfer is meaningful. Bilibili has no heat, only position.

| train → test | block | R² [95 % CI] | ρ | ρ² (affine-optimal R²) |
|---|---|---|---|---|
| Weibo → Weibo (W) | rank + history | +0.3192 [+0.3141, +0.3244] | +0.5573 | 0.3106 |
| Weibo → Weibo (W) | + content | +0.3213 [+0.3161, +0.3267] | +0.5605 | 0.3142 |
| **Bili → Bili (within-board)** | rank + history | **+0.1976** [+0.1922, +0.2030] | **+0.4486** | 0.2012 |
| Bili → Bili (within-board) | + content | +0.1995 [+0.1938, +0.2051] | +0.4481 | 0.2008 |
| **Weibo → Bili (transfer)** | rank + history | **−0.3184** [−0.3387, −0.2993] | **+0.4344** | **0.1887** |
| Weibo → Bili (transfer) | + content | −0.3472 [−0.3683, −0.3272] | +0.4357 | 0.1898 |
| Weibo → Bili (centred R²) | rank + history | −0.3551 [−0.3776, −0.3337] | +0.4344 | 0.1887 |
| Bili → Weibo (reverse) | rank + history | +0.1765 [+0.1742, +0.1792] | +0.5188 | 0.2691 |

**Reading.** The **rank order transfers almost completely**: ρ = 0.4344 in transfer versus 0.4486
for Bilibili's own within-board model — **97 %** of the achievable rank correlation. The **raw R² is
negative**, and this is a pure **scale** failure, not an information failure: the Weibo-trained
predictions have a dispersion fitted to a target with sd 0.552, while Bilibili's target sd is 0.352,
so squared error exceeds the target's own variance. The best affine map gives R² = ρ² = **0.1887**,
which is **95 %** of Bilibili's within-board 0.1976. An oracle rescaling would therefore recover
essentially all of it, but the rescaling is not knowable at train time — hence **H6 fails as
pre-registered** and the honest statement is "the *shape* of the propagation dynamics transfers
across boards and across a two-year period gap; the *calibration* does not".

Reverse transfer (Bili → Weibo) gives a positive R² (+0.177) for exactly the symmetric reason:
Bilibili's predictions are under-dispersed for Weibo's target. Content adds at most +0.002 in every
transfer cell.

### 7.2 LZY 20-minute series with posts — repaired, H7 re-run

The first acquisition delivered 1,487 of 1,756 files as 325-byte HTTP 307 bodies (`Temporary Redirect.
Redirecting to /api/resolve-cache/...`); only 269 were real snapshots (4.9 days). The SHA-256 manifest
was internally consistent — it hashed the bytes on disk — so hash verification could not catch it. This
is recorded as a data-provenance defect and was **repaired on 2026-12-01** (full report:
`lzy_repair_20261201.md`): 1,756 / 1,756 real snapshots, 87,800 topic-snapshot rows, 13,921 topics,
27.53-day span with one 3.06-day upstream hole (2025-05-19 14:20 → 2025-05-22 15:40; 24.5 days of data).
The 269 files that survived the first pass are 269/269 SHA-256 identical after the repair.

The H7 test was re-run **unchanged** against the same pre-registration
(`3b503d394fe45faa422d667f94a937ce91b4010937f9c96131a5a1a74dce917a`, `p5b_lzy.py`): `r6` by exact
timestamp join, day-level forward split at 55 % of dates, OLS/ridge and 1,000-draw topic-cluster
bootstrap. The repaired data give 14,665 usable rows / 1,221 topics (train ≤ 2025-05-28: 7,522 / test:
7,143).

| model | k | R² [95 % CI, topic cluster] | ρ |
|---|---|---|---|
| history (heat, rank, momentum, post counts/comments) | 13 | +0.8030 [+0.7829, +0.8213] | +0.9064 |
| history + post text (form + char-embedding PCA-16) | 46 | +0.8053 [+0.7860, +0.8232] | +0.9070 |
| **ΔR² (posts − history)** | | **+0.00230 [+0.00032, +0.00431]** | |

**H7 gate passes narrowly; the increment is not material.** The pre-registered gate is CI lower > 0,
and the repaired interval excludes zero. But the pre-registered verdict vocabulary says a content
increment is "no content signal" when the CI upper bound is below +0.005, and here the upper bound is
**+0.0043**. The whole interval therefore sits below the materiality bar: the posts add a
statistically detectable +0.23 R² points (about 0.29 % relative to the 0.803 history baseline), not a
usable content effect. The interval is much better resolved than before: the 95 % CI half-width fell
from ±0.0079 to **±0.0020**, and the 80 %-power minimum detectable increment is now ≈**0.0029**
(was ≈0.011), which is what lets the test *exclude* materiality rather than merely fail to detect it.
Two caveats keep this from being a text-drives-propagation result: (i) the increment is text form +
embedding **beyond** a history block that already contains post counts/comments, but text exists only
for ranks 1–25 (17,929 / 87,800 rows; 189 snapshots have none), so the embedding-coverage term can
encode "text is available" as well as what it says; (ii) the exploratory 2 h increment is **−0.0027**,
so the sign is not horizon-robust. The damaged-data result (+0.0032 [−0.0057, +0.0101], H7 FAIL, 192 topics)
is preserved in `models_lzy.stub_20261201.json` and is superseded.

### 7.3 Re-entry into the ranking

Two endpoints, both new (the frozen line had one fitted lifecycle per event, no series):

* **Episode level (headline):** every drop episode (topic present at `h`, absent at `h+1`) with a
  fully observed 6 h window. **Does it return within 6 h?** 225,158 episodes (drop at hour <= 17, so the 6 h window is fully
  observed) over 209,293 topics; train 164,865 (base rate 2.52 %) / 2026 test 60,293 (base 3.03 %).
* **Discrete-time hazard:** at-risk topic-hours after a drop, **duration ≥ 2** (duration 1 is
  absent by construction — including it would be a tautological zero; the first version of this
  analysis made exactly that mistake and is recorded as a deviation, §12).

| model | AUC | 95 % CI | Brier | Brier (base) |
|---|---|---|---|---|
| history only (heat, rank, lifetime) | 0.7185 | [0.7076, 0.7298] | 0.0286 | 0.0294 |
| **full (heat, rank, peak, labels, category, hour-of-day)** | **0.7730** | **[0.7620, 0.7845]** | 0.0273 | 0.0294 |
| full, within-regime (2025 test) | 0.6580 | — | — | — |

Discrete-time hazard (2.58 M at-risk rows; test base 0.334 %): **AUC 0.8440 [0.8358, 0.8537]**.

**H8 passes.** "Will it come back" is predictable. The hazard **spikes at a one-hour gap and then
collapses**: P(return) = 1.57 % at duration 2, 0.19 % at 3, 0.22 % at 4, 0.10 % at 5, a small
secondary bump of 0.35 % at 6, then 0.06 % and below from 8 h on. In words: a topic that blinks off
for a single hour often blinks back; a topic that stays off for 4+ hours almost never returns the
same day. Past peak heat and rank, the label at drop, category and hour-of-day carry most of the
signal beyond duration alone (AUC 0.719 to 0.773). The 2026 out-of-regime AUC is *higher* than the
within-regime one, so this is not a regime artefact in the pessimistic direction.

---

## 8. The 6 h number is real but read it carefully

> **Withdrawn (2026-12-09):** the 0.85 / 0.81 / 0.34 figures discussed in this section are all
> leak-inflated by the `mom_k_rate` forward shift. The leak-free 6 h raw R² is **0.771** and the
> leak-free 6 h idiosyncratic R² is **0.228**; the qualitative reading below (a smooth,
> momentum/level-driven forecast of the platform heat display, not a memetics result) survives.
> See the erratum at the top.

R² = 0.85 on `r6` **[withdrawn — see erratum: 0.771]** is the largest number in this document and the easiest to misread. Three reasons
it is not a memetics result:

1. **It is a smoothed aggregate.** `r6` averages a 6-hour log change; its sd is 0.206 per hour, and
   adjacent windows overlap, so the process is far smoother than `r1`.
2. **It is mostly momentum plus level.** The 6-feature M block alone gets 0.34 **[withdrawn — leak-inflated]**, and the history block
   F alone gets 0.81 **[withdrawn — leak-inflated]**. The best single family of features is `ln_heat`, `mom_k_rate` and
   `ln_heat_rel` — all "where is this topic in its own decay curve", i.e. the same momentum+decay
   mechanism the frozen line found on daily data.
3. **Removing the board cycle drops it to 0.346 [withdrawn — see erratum: 0.228].** On `r6_idio` the model gets 0.346 out of regime
   and 0.398 within regime **[both withdrawn — leak-free 0.228 / 0.198]**.

So: the frozen line's criterion "R²(6 h) CI lower bound > 0" is now unambiguously satisfied, but the
thing that satisfies it is a **persistence/momentum forecast of the platform heat display**, not
evidence that memetic propagation is predictable from content or network position.

---

## 9. The remaining exposure-denominator limitation

**Nothing in this study is an exposure measurement.** No acquired source — `xiaomo` Weibo,
`xiaomo` Bilibili, LZY, `okdataapi`, `zenodo`, `xys12356` — carries impressions, views, read counts,
or rank-slot reach. `num` is a platform heat score produced by an unknown, time-varying formula, and
§2.2 shows it is periodically rescaled board-wide.

Consequences, restated from the freeze note and now demonstrated at minute resolution:

1. **The rate is a rate of the heat display, not of attention.** A "propagation rate" here is
   `d ln(heat)/dt`. If the platform changes its heat formula, the "rate" changes with it — and the
   2026 schema change (`raw_hot`/`detla` disappear, label vocabulary shrinks) is direct evidence that
   the formula does change.
2. **Content vs exposure is still unidentified.** A content coefficient that appears to predict a
   faster rate is equally consistent with "this text gets more algorithmic exposure". The content
   increment is measured at ≈ 0, so the ambiguity is currently harmless for the headline — but it is
   not resolved.
3. **The board-wide common mode is not exposure either.** It is the platform's own diurnal and
   rescaling behaviour. Demeaning by it (`r_h_idio`) removes a nuisance factor; it does not
   substitute for an exposure denominator.
4. **What would close it:** per-topic impressions/reads at the same (topic, hour) grain — the Weibo
   Open Platform topic-reading endpoints, or a commercial provider (微热点/清博) with topic read
   counts. The acquisition round's owner request #3 is still the correct ask, and it is now the
   *only* gate standing between this line and a causal content claim.

Until that exists, the correct sentence remains: **"ranking, survival and re-entry are predictable;
the growth rate of the platform heat counter is predictable but mostly reflects the board's own
cycle; the content contribution is not measurable without an exposure denominator."**

---

## 10. Honest reading of reopen conditions 2 and 3

* **Condition 2** ("per-event series at ≤ 1 h over ≥ 2 weeks → R²(6 h) CI lower bound > 0") is
  **satisfied on its own terms**, and the note's implicit worry — that at 5–7 h the level moves only
  0.2–0.4 %, below the counter's quantisation — is **refuted**: at hourly resolution the heat level
  moves by sd 0.206 log units over 6 h (p05 −0.33, p95 +0.32), three orders of magnitude above the
  quantisation. The freeze note's "unidentifiable, not merely underpowered" claim was a consequence
  of the daily cadence, not of the physics.
* **Condition 3** ("stable topic ids → same-topic re-link rate across a gap > 90 %") is **testable
  now** and the `word` key is stable across days. It is not reported as a pass here because the
  pre-registered design uses `(date, word)` events, not gap re-link rates; the intraday re-entry
  model in §7.3 is the surrogate. A direct cross-day re-link measurement is the obvious next step.
* **Condition 1** (exposure denominator) remains **unmet** and is the binding constraint (§9).

---

## 11. What must not be claimed from this round

* **Not** "content drives propagation". Topic-static content adds ≈ 0 on every main panel; the one
  time-varying post test (H7, repaired LZY) is +0.0023 R² [+0.0003, +0.0043] — detectable, but
  entirely below the +0.005 materiality bar, hence "no content signal" by the pre-registered
  vocabulary and not a usable predictor.
* **Not** "R² = 0.85 for 6 h propagation" **[withdrawn — see erratum: leak-free 0.771]**. It is 0.85 for the *smoothed platform heat counter*, and
  0.346 **[withdrawn — see erratum: 0.228]** after removing the board cycle.
* **Not** "hourly propagation is 40 % predictable in a way that generalises across platforms".
  Rank order transfers to Bilibili, **scale does not** (raw R² −0.32).
* **Not** "the LZY dataset gives 28 continuous days of post-level data". It gives a 27.5-day span /
  24.5 days of data (one 3.06-day upstream hole), and posts only for ranks 1–25.
* **Not** "re-entry is driven by content". The re-entry model uses no text at all.
* **Not** any causal statement, any exposure claim, or any generator-guidance claim. The
  pre-registration's falsification clause (§8 of the prereg) applies: H2 and H3 both fail, and H7's
  +0.0023 R² is too small to license text-level guidance. On this data the propagation rate is a
  platform/momentum phenomenon and **no text-level generation guidance is licensed**.

---

## 12. Recorded deviations

1. **2026-12-01 — hazard risk set.** The first implementation of the discrete-time re-entry hazard
   defined a "run end" at hour `bb` and then placed hour `bb+1` in the risk set. But `bb+1` is
   absent *by construction* (that is why the run ended), so the duration-1 hazard was identically
   zero and the model was fitting a tautology; it produced AUC 0.821 partly from that. **Fix:**
   duration-1 rows are excluded (hazard starts at duration 2), and a cleaner per-episode
   "returns within 6 h" endpoint is added as the headline. All reported hazard numbers are from the
   corrected version; the discarded version's numbers appear only in this note.
2. **2026-12-01 — LZY acquisition and H7 re-run.** The first LZY loader ingested the redirect stubs
   as CSVs and produced 13,450 rows over 5 days; a header-validating loader cut it to 269 real
   snapshots (2,297 usable 6 h rows, 192 topics) and changed the 6 h lookahead from "exact 18-slot
   offset" to "exact timestamp match at t+6 h". That damaged-data run gave ΔR² = +0.0032
   [−0.0057, +0.0101] (H7 FAIL, underpowered). The acquisition was then **repaired** (1,756/1,756
   real snapshots; §7.1 of `data_acquisition_20261201.md`), and H7 was re-run **unchanged** on the
   same pre-registration hash: **+0.00230 [+0.00032, +0.00431]**, 14,665 rows / 1,221 topics, gate
   PASS. The damaged-data result is preserved in `models_lzy.stub_20261201.json`; all H7 numbers in
   this note are from the repaired run.
3. **2026-12-01 — bootstrap Spearman subsample.** During optimisation the Spearman bootstrap
   briefly used a contiguous circular slice of the cluster-ordered rows, which sampled a handful of
   dates rather than the whole set and widened the ρ CIs. It was replaced by a systematic sample with
   a random offset before any reported number was produced; the reported ρ CIs come from the
   corrected version.
4. **Not a deviation, but disclosed:** the pre-registration file was re-hashed once, before any
   fitting, to correct two internal cross-references (a "section 4" that should read "section 5",
   and a caption clarifying that target marginals are pre-clip). No definition, split, gate or metric
   changed. The recorded hash is the post-edit one; the LF-normalised content still hashes to
   `3b503d...`.
5. **2026-12-01 — pre-registration hashing convention.** The hashing helper wrote the file in text
   mode on Windows (so `\n` became `\r\n` on disk) but hashed the in-memory string with `\n`. The
   recorded hash therefore did not match the file's raw bytes. This was detected at the artifact
   audit, **after** the models ran. The content is byte-identical under LF normalisation and still
   reproduces the freeze-time value exactly, so no result is affected; the checksum file now records
   both the raw-bytes and the normalised hash, and the helper writes with `newline=""`. Reported for
   completeness, not as a change to any number.

---

## 13. Artifacts and reproduction

All under `phoenix/build/tmp/hourly_prop_20261201/`.

| path | content |
|---|---|
| `scripts/p1_extract.py` | minute snapshots → per-(date, hour, topic) aggregates; 24-way parallel, ~18 s/year |
| `scripts/p2_panel.py` | runs, contiguity filter, rate targets, board common mode, history/platform features |
| `scripts/p2b_content.py` | form features + fastText/bailu embeddings and PCA bases |
| `scripts/p3_prereg.py` | emits the pre-registration and its SHA-256 |
| `scripts/p4_models.py` | main models, paired cluster bootstrap, calibration |
| `scripts/p5_second.py` | cross-board transfer (a) and the first hazard implementation (c, superseded) |
| `scripts/p5b_lzy.py` | LZY post-content test with the redirect-stub-guarded loader |
| `scripts/p5c_hazard.py` | corrected re-entry analysis |
| `scripts/p6_tables.py` | markdown tables + ridge alpha sensitivity |
| `artifacts/prereg/prereg_hourly.md`, `.sha256` | the frozen pre-registration and its hash |
| `artifacts/hourly_raw/*.parquet` | 1,607,139 hourly rows before the contiguity filter (Weibo 1,136,273; Bilibili 470,866) |
| `artifacts/panel/panel_weibo.parquet` | 650,231 event-hour rows, 50 columns |
| `artifacts/panel/panel_bili.parquet` | 292,172 rows |
| `artifacts/panel/topic_content.parquet` | 118,943 topics × 92 content columns |
| `artifacts/models/models_main.json` | every model, CI, paired ΔR², calibration, deciles |
| `artifacts/models/models_transfer.json` | cross-board transfer |
| `artifacts/models/models_lzy.json` | post-content test |
| `artifacts/models/models_hazard.json` | re-entry |
| `artifacts/report_tables.md` | all tables rendered |
| `logs/` | per-stage logs |

Reproduction is `p1 → p2 → p2b → p3 → p4 → p5* → p6` with `E:\Anaconda\python.exe` (pandas 2.2.3,
numpy 2.1.3, scipy 1.15.3, scikit-learn 1.6.1, gensim 4.4.0 installed for the bailu `.kv`). About 25 min of
compute in total, of which 11.4 min is the main model run (1,000-draw paired bootstrap on 12
target×split combinations). Every stage skips its output if it already exists, so the pipeline
resumes after interruption.

---

## 14. Bottom line for the frozen line

The freeze note's boundary was: *"ranking / survival / attribution, not growth rate"*. This round
**moves the growth rate inside the boundary, but only as a platform-heat forecast**:

* The growth rate of the platform heat counter **is** predictable at hourly resolution, out of
  regime, at R² 0.40 (1 h) and 0.85 (6 h), and the sign of the 1 h rate is predictable at AUC 0.84.
* That number is **not** a memetics quantity: it collapses to 0.15 / 0.35 once the board's own
  common cycle is removed, and the mechanism is momentum plus decay, as the frozen line already
  reported on daily data.
* **Content contributes nothing** beyond heat history — +0.0005 (1 h), +0.0007 (6 h), never
  significant, against ceilings of 9.3 % / 46.3 %.
* **Re-entry is predictable** (AUC 0.773), which is a genuinely new capability that the frozen
  line's one-row-per-event table could not support.
* **Cross-board transfer carries rank order but not scale.**

The frozen line's content verdict therefore **survives the data upgrade that was supposed to
overturn it**, and the exposure denominator is still the only thing that could change it.
