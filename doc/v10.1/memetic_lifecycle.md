# memetic_lifecycle — late-life prediction of hot-search events (pre-registered, date-split)

**Round:** 2026-11-25 · **Scope:** offline CPU analysis of the preserved ModelScope
hot-search corpus. No production code touched, no `compile.bat`, no git commit,
no network, no new service. Analysis scripts are additive
(`tools/memetic_lifecycle_{verify,features,eval}.py`).

**Pre-registration:** `doc/v10.1/memetic_lifecycle_prereg.md`,
SHA-256 `273FFACF09F3656E5CF8FD2938D30444A1B44388941B95C2C5C5777992926780`,
written before any model was fitted (one recorded pre-fit correction: the
word-graph edge threshold was fixed to the CLI default `min_edge_count=1` so it
is comparable with the recorded run; §12 of that file).

**Artifacts:** `doc/v10.1/memetic_data/lifecycle/`
(`verify.json`, `features.npz`, `features_meta.json`, `results.json`, logs).

---

## 0. Verdict

| decision | result |
|---|---|
| Pre-registered rule | `Δ_full` CI lower > 0 **and** `Δ_meme` CI lower > 0 |
| `Δ_full` = R²(C+P+W+M2) − R²(C) | **+0.0988** [**+0.0805, +0.1173**] → real |
| `Δ_meme` = R²(C+P+W+M2) − R²(C+P+W) | **+0.00016** [**−0.00044, +0.00081**], p ≈ 0.65 → not real |
| **Verdict** | **REOPEN** |

Something beyond content predicts, but it is **not** the meme layer: 88 % of the
gain over content-only is platform exposure, and the calendar part of it is a
**year level-drift extrapolation** (`year`-only R² = +0.0624 against a −0.151
mean shift in `log peak` between train and test). The meme ids add **+0.0002 R²**
on top of content + platform + word graph — indistinguishable from zero.

Three numbers matter for the differentiator:

1. **content-only does not transport**: R² = **+0.0039** [0.0027, 0.0051] on a
   temporal split, versus the recorded pooled **+0.0136**
   (`memetic_multiview.md` §4). The 0.0136 was a cross-genre, cross-sectional
   number (driven by `openalex_works` +0.164 and `stackexchange_q` +0.103); the
   recorded *hot-search* estimate was **+0.0002**.
2. **the meme "6.3 %" is reproduced only as a share of a tiny budget**: on this
   corpus the meme-graph Shapley share is **13.0 %** [0.9 %, 23.9 %] of a text-only
   Shapley total of **0.0072 R²** (vs +0.0019 R² / 6.3 % [1.9 %, 13.6 %] recorded).
   The share is in the same range; the absolute contribution is ~0.0009 R² and its
   *marginal* contribution after word graph is zero.
3. **the strongest predictor is platform exposure, not memetics**: tags
   R² = +0.0496, calendar R² = +0.0802, together +0.0908 — 23× content-only.

The task-4 gate (`Δ(C+P+W vs C)` lower CI > 0: **+0.0803**) is open, but a 6 h/24 h
early-window forecast is **impossible on this data**: there is no per-event time
series on disk, only whole-life fitted scalars. The 24 h late-life target was run
instead and is ~0 for text.

---

## 1. Dataset verification

### 1.1 Event table (`生命周期_合并v2.parquet.gz`)

| check | value |
|---|---|
| rows / unique `event_id` | **108,809 / 108,809** (`<date>_<topic>`, parses on first `_`) |
| dates | **1,101** distinct days, **2022-07-24 → 2025-07-31**, dense; 98.8 events/day (9–154) |
| per year | 2022: 13,706 · 2023: 34,842 · 2024: 37,935 · 2025: 22,326 |
| missing | `peak`/`n_pts`/`lambda`/`r2_exp` **1,947**; `half_exp` **4,617**; no missing `seg`/`year`/`cats`; no empty text |
| `lambda ≤ 0` | **2,670** (degenerate/non-decaying fits; `half_exp` is missing exactly for these + the 1,947) |
| `seg` | **108,809 distinct values = row index**, not a segment category — never used as a feature |
| `cats` | 851 distinct tag *combinations*, **44 distinct labels** after splitting on `\|` |
| `peak` | min 300,014 · p50 786,293 · mean 1.17 M · max 133 M (heat units) |
| `half_exp` | p50 **113.5 min** (p25 75, p75 176) |
| `r2_exp` | p50 **0.866**; `n_pts` p50 149 |
| `half_exp · lambda` | `half = ln2/λ` confirmed (exponential fit); `heat(t) = peak·e^(−λt)`, t in minutes |
| split | train (≤ 2024-06-30) **66,606** (705 dates) · test (≥ 2024-07-01) **42,203** (396 dates) |

### 1.2 Unit / chain table and the join (the "direct join" is not direct)

| check | value |
|---|---|
| rows / unique `unit` | **49,156 / 49,156** (`<date>|<subject+action phrase>`) |
| communities (`cid`) | **40,668** (36,995 singletons; **3,673** multi-unit chains covering 12,161 units) |
| subjects / acts | 2,920 subjects; 11,808 total acts; 11,320 units with ≥1 act |
| missing | `half` 1,796; nothing else |
| **unit → event, exact text** | **1,027 / 49,156 = 2.1 %** |
| **unit → event, same-date substring** | **33,740 / 49,156 = 68.6 %**, covering **33,407 events = 30.7 %** |

The unit table is **not keyed by `event_id`**. `unit` = date + a subject/action
phrase (e.g. `2022-12-05|一战`), while `event_id` = date + the hot-search topic
string; only 2.1 % of units are exactly an event topic. The recorded collector's
`ev_chain` lookup (exact `event_id`) therefore populated chain features for only
1,027 events, not the 49,156 rows the table holds. Chain/community ids are also
defined over the whole 3-year span (transductive across the split), so **chain
features were not used as predictors** — they are verification only. Attaching
them by substring is possible but carries a 31 % event coverage and a future
look-ahead; this is a data-model mismatch to record, not a bug to paper over.

### 1.3 Overlap with the recorded corpus (join trust)

`item_hash = sha256(normalise(text))[:16]`, so the existing
`items_features_hashed.json` joins the event text directly:

* **5,952 / 6,000** recorded `modelscope_hotsearch` items match an event by text
  hash; **0.0** max absolute difference on the 8 non-corpus-relative `z`
  components → `item_features()` is reproduced exactly.
* 5,839 of those carry a non-null `outcome` (= `hotsearch_peak`), 113 null.
* 103,760 unique texts among 108,809 events; near-duplicate (≤6-bit SimHash)
  fraction **7.2 %**. Because the hash is text-only, this is a many-to-one
  **text** join, not an event join (a topic that re-enters on another date
  collapses); the protocol therefore keeps every event as its own row.

### 1.4 Product extractor meme ids: present, but not transferable

`lmdb/kvm.msgpack` (read-only) is the product's key-value store:
**35,692 word keys → `meme_<sha1>` ids, 2,467 meme ids**, and
`lmdb/meme_graph.msgpack` holds 2,467 graph nodes. It is a token→meme index, not a
text→meme API, and its vocabulary is the product's own (English/code-heavy):

| coverage on the hot-search corpus | value |
|---|---|
| corpus tokens matched by the product word index | **5,477 / 520,508 = 1.05 %** |
| items with **any** product meme id | **5,240 / 108,809 = 4.8 %** |
| CJK word keys in the store | 238 |

At 4.8 % item coverage a product-id feature block would be ~0 for 95 % of rows,
so it cannot carry a regression. The meme layer is therefore scored with the
**documented cue:/tok: stand-ins** (`memetic_meme_gnn.extract_memes`), clearly
labelled — and this coverage measurement is the evidence for "not available",
not an assumption.

### 1.5 Feature matrix actually built

`item_features()` on all 108,809 event texts: near-dup 7.2 %, novelty mean 0.407.
Word graph: 31,481 nodes / 462,427 edges / 10,702 communities. Meme graph
(cue:/tok:, fuse+IPR, **outcome-defined seeds forced off**): 29,659 nodes /
388,187 edges / 12,074 communities; mean meme set 3.70 ids/item; cue mass 0.089.
Tokenisation: jieba 0.42.1 (injected from `venv_lve_cpu`; the venv running pandas
has no jieba), 200-token cap (not binding; median title 12 chars).
Targets: T1 n=106,862 (train 65,683 / test 41,179); T2/T3 n=104,192
(train 63,988 / test 40,204).

---

## 2. Primary endpoint: future peak `log1p(peak)`

Train ≤ 2024-06-30, test ≥ 2024-07-01; train-only standardisation; OLS / ridge(1.0)
for wide blocks; R² against the **fixed train mean**; 95 % CI = **date-cluster
bootstrap** (1,000 draws over the 396 test days, fixed predictions; item-level
bootstrap as secondary).

| model | R² | 95 % CI (date) | Spearman ρ | MAE |
|---|---|---|---|---|
| intercept | +0.0000 | — | — | 0.5534 |
| **C** content-only (10) | **+0.0039** | [+0.0027, +0.0051] | +0.046 | 0.5523 |
| C+ (18) | +0.0043 | [+0.0028, +0.0058] | +0.058 | 0.5522 |
| **W** word graph (13) | **+0.0098** | [+0.0082, +0.0114] | +0.089 | 0.5512 |
| M1 cue/tok simple (10) | +0.0029 | [+0.0023, +0.0035] | +0.062 | 0.5528 |
| **M2** meme graph (15) | **+0.0046** | [+0.0037, +0.0057] | +0.058 | 0.5520 |
| Pt tags only (44) | +0.0496 | [+0.0401, +0.0597] | +0.138 | 0.5293 |
| Pc calendar only (12) | +0.0802 | [+0.0615, +0.0994] | +0.184 | 0.5084 |
| **P** platform (56) | **+0.0908** | [+0.0731, +0.1095] | +0.198 | 0.5041 |
| C+W | +0.0089 | [+0.0069, +0.0107] | +0.084 | 0.5514 |
| C+P | +0.0995 | [+0.0806, +0.1185] | +0.216 | 0.5007 |
| C+P+W | +0.1026 | [+0.0839, +0.1214] | +0.223 | 0.4999 |
| C+P+W+M1 | +0.1029 | [+0.0843, +0.1215] | +0.224 | 0.4996 |
| **C+P+W+M2** (full) | **+0.1028** | [+0.0841, +0.1216] | +0.225 | 0.4994 |

Item-bootstrap CIs (secondary) are 2–3× narrower: C [+0.0029, +0.0050],
C+P+W [+0.0964, +0.1083], full [+0.0967, +0.1086]; ρ(full) [+0.215, +0.233].

### 2.1 Paired deltas (date-cluster bootstrap)

| delta | ΔR² | 95 % CI | real? |
|---|---|---|---|
| P vs C | +0.0869 | [+0.0693, +0.1051] | yes |
| W vs C | +0.0059 | [+0.0042, +0.0077] | yes |
| C+W vs C | +0.0049 | [+0.0035, +0.0064] | yes |
| C+P vs C | +0.0956 | [+0.0771, +0.1146] | yes |
| **C+P+W vs C** (task-4 gate) | **+0.0987** | **[+0.0803, +0.1170]** | **yes** |
| C+P+W vs C+P | +0.0031 | [+0.0016, +0.0046] | yes (word graph survives platform) |
| M2 vs C | +0.0007 | [−0.0006, +0.0021] | no |
| M1 vs C | +0.0003 | [−0.0005, +0.0013] | no |
| **meme vs C+P+W** | **+0.00016** | **[−0.00044, +0.00081]** | **no** |
| meme1 vs C+P+W | +0.00024 | [−0.00022, +0.00079] | no |
| meme1+meme2 vs C+P+W | −0.00016 | [−0.00085, +0.00060] | no |
| full vs C | +0.0988 | [+0.0805, +0.1173] | yes |

Read: **word-graph position is the only text-derived block that adds a real,
repeatable increment** (+0.005 over content; +0.003 over content+platform). The
meme blocks (simple and graph, separately and together) add nothing incremental.

### 2.2 Attribution of the platform gain — it is calendar drift, not memetics

`log peak` level drifts: train mean **13.7416** (sd 0.636), test mean **13.5903**
(sd 0.671) — a −0.151 level shift (0.24 sd). Component R² on test:

| calendar component | R² |
|---|---|
| `year` alone (linear 2022→2025) | **+0.0624** |
| sin+cos of day-of-year | +0.0100 |
| year + sin + cos | +0.0690 |
| weekday (7 dummies) | +0.0007 |
| `log1p(events on that day)` | +0.00002 |
| **all 12 calendar features** | **+0.0802** |

A constant equal to the *test* mean already scores 0.0484, so most of the calendar
gain is simply "the later period runs cooler than the train mean, and a linear
year term extrapolates it". Tags add a real but smaller +0.0496 (genre
differences in heat level). Neither is evidence about memes; both are platform
exposure. This is exactly the baseline the pre-registration required so the
memetic claim could not borrow their gain.

Consistent with that reading, every model's **in-sample** train R² is *lower* than
its test R² (full: 0.075 vs 0.103; content: 0.003 vs 0.004): the test period's
level shift is calendar-predictable while within-train variance is not. The test
R² of the full model is therefore **not** an unbiased generalisation estimate of
the text signal — its headline text-only components (C, W, M2) are.

### 2.3 Meme "6.3 %" re-examination (same estimator, different population/split)

Exact Shapley over the 2³ view subsets {C, W, M2}, test R², same date-cluster
bootstrap (views exclude platform so the share is comparable to the recorded one):

| subset | test R² |
|---|---|
| — | 0 (baseline) |
| C | +0.00395 |
| W | +0.00982 |
| M2 | +0.00465 |
| C+W | +0.00890 |
| C+M2 | +0.00490 |
| W+M2 | +0.00858 |
| C+W+M2 | +0.00720 |

| view | Shapley R² | 95 % CI | share | 95 % CI (share) |
|---|---|---|---|---|
| C | +0.00074 | [−0.00018, +0.00156] | 10.3 % | [−2.8 %, 20.0 %] |
| W | +0.00552 | [+0.00414, +0.00696] | 76.7 % | [63.7 %, 94.0 %] |
| **M2** | **+0.00093** | **[+0.00004, +0.00183]** | **13.0 %** | **[0.9 %, 23.9 %]** |

Recorded claim (pooled, 4 sources, within-source 5-fold CV): M2 +0.0019 R²,
**6.3 % [1.9 %, 13.6 %]** (`memetic_multiview.md` §4).

Interpretation, stated as plainly as possible:

* The **share** is transportable in order of magnitude: 13.0 % here, old CI upper
  edge 13.6 %. The old "6.3 %" was not an artefact of the old split.
* The **absolute** contribution is ~0.0009 R², and the text-only Shapley total is
  0.0072 — i.e. the claim always was "~6 % of a ~0.7 % R² budget". On the
  pre-registered marginal test (add M2 to C+P+W) the contribution is
  **+0.0002 [−0.0004, +0.0008]**. So the honest reading of "meme 6.3 %" is: *a
  real-looking share of variance that is too small to be a product lever, and
  whose marginal value after the word graph is zero.* It should not be quoted as
  a differentiator in its current form.

---

## 3. Secondary targets (late-life level and durability)

T2 `log1p(peak · 2^(−1440/half))` = modelled heat 24 h after the fitted peak
(n=104,192); T3 `log(half)` = durability.

| model | T2 R² | 95 % CI | T3 R² | 95 % CI |
|---|---|---|---|---|
| C | −0.0000 | [−0.0007, +0.0006] | +0.0002 | [−0.0003, +0.0007] |
| W | +0.0011 | [+0.0002, +0.0019] | +0.0007 | [+0.0002, +0.0012] |
| M2 | +0.0000 | [−0.0008, +0.0008] | +0.0004 | [−0.0002, +0.0009] |
| Pt (tags) | **+0.0160** | [+0.0122, +0.0197] | **+0.0099** | [+0.0073, +0.0122] |
| Pc (calendar) | **−0.0147** | [−0.0208, −0.0082] | −0.0052 | [−0.0086, −0.0021] |
| C+W | +0.0016 | [+0.0008, +0.0025] | +0.0009 | [+0.0001, +0.0017] |
| full | −0.0194 | [−0.0281, −0.0105] | −0.0058 | [−0.0114, −0.0012] |

`meme vs C+P+W`: T2 −0.0003 [−0.0007, +0.0002]; T3 +0.0001 [−0.0003, +0.0004] → null.

The 24 h level is **essentially unpredictable from text** (C ≈ 0, W +0.001);
tags carry a small real signal (+0.016) and the calendar term goes **negative**
(the year/season extrapolation learned on 2022–2024H1 is wrong for late-life level
in 2024H2–2025). This is the closest permitted substitute for an early-window
forecast, and it says the same thing: the text side knows very little about where
an event ends up 24 h later.

---

## 4. Per-source / per-stratum breakdown

There is **one source** (`modelscope_hotsearch`), so the pre-registered
"per-source" table is reported as **per year, per tag, per chain-link status**.
A cross-source comparison is not possible from this file. Strata with n < 500 are
in `results.json` but **not** given R² (pre-registered threshold).

| stratum | n (test) | R² C | R² C+P+W | R² full | ρ full |
|---|---|---|---|---|---|
| test year 2024 (H2) | 19,351 | +0.0032 | +0.0592 | +0.0592 | +0.229 |
| test year 2025 (Jan–Jul) | 21,828 | +0.0047 | +0.1452 | +0.1455 | +0.133 |
| tag 社会新闻 | 5,094 | +0.0058 | +0.0362 | +0.0388 | +0.184 |
| tag 体育 | 4,560 | +0.0059 | +0.0328 | +0.0320 | +0.449 |
| tag 艺人 | 3,974 | +0.0043 | +0.0314 | +0.0301 | +0.159 |
| tag 剧集 | 3,362 | −0.0059 | **+0.2762** | +0.2788 | +0.131 |
| tag 综艺 | 3,222 | +0.0074 | +0.0962 | +0.0951 | +0.195 |
| tag 国内时政 | 1,958 | +0.0114 | +0.0449 | +0.0423 | +0.141 |
| tag 电影 | 1,508 | −0.0015 | +0.1521 | +0.1554 | +0.183 |
| tag 作品衍生 | 947 | +0.0086 | +0.0943 | +0.0986 | +0.126 |
| tag 财经 | 801 | −0.0105 | +0.1565 | +0.1576 | +0.220 |
| tag 演出 | 737 | −0.0012 | +0.1514 | +0.1533 | +0.186 |
| tag 教育 | 650 | +0.0154 | +0.0499 | +0.0514 | +0.197 |
| tag 国外时政 | 637 | +0.0073 | +0.0181 | +0.0164 | +0.182 |
| tag 网红 | 621 | −0.0002 | +0.0438 | +0.0424 | +0.238 |
| tag 互联网 | 602 | +0.0070 | +0.0262 | +0.0249 | +0.220 |
| chain-linked (exact unit) | 279 | — (n < 500) | — | — | ρ full +0.167 |

Notes:
* Per-tag R² differences are mostly the platform/tag level effect (e.g. 剧集
  +0.276 is a tag+calendar level fit), not a text effect; content-only R² is
  ≤ 0.016 in every n ≥ 500 tag and is negative in five of them (剧集, 电影,
  财经, 演出, 网红).
* The meme block never adds more than +0.0062 in any stratum (largest: 数码
  +0.0062, 作品衍生 +0.0043, 电影 +0.0033); in 体育 (−0.0008) and 艺人 (−0.0013)
  it slightly subtracts, i.e. the sign of the meme contribution is not stable
  across genres.
* **Tag vocabulary drifts across the split**: 4 of the 44 train tags (影视, 科技,
  国内要闻, 国外要闻) have **zero** test events — the tag mix changed across the
  split, another reason the test period is a different platform regime, not a
  random sample.
* Chain-linked events are 0.7 % of the test set (n=279); the pre-registered
  n ≥ 500 rule means no R² is reported for them, only the rank correlation.

---

## 5. Robustness and threats (labelled post-hoc where not pre-registered)

* **Repeated topics (post-hoc).** 1,536 / 41,179 = **3.73 %** of test events have a
  text that also appears in train. Excluding them: full R² **0.1028 → 0.1057**,
  content-only **0.0039 → 0.0048**. Duplicate topics do **not** inflate the result.
  2,181 repeated-text groups; within-group sd of `log peak` 0.374 vs overall 0.654,
  i.e. a repeated topic is moderately, not perfectly, determinable from its text.
* **Transductive representation.** `novelty`/`dup`, word graph, meme graph and IDF
  are built on all events (label-free), same as the recorded protocol. This can
  only help representation, and the train-only variant was not separately
  reported — flagged as a caveat, not a result.
* **Target confound.** `peak` is the platform's own heat number; it mixes content
  pull with editorial placement, audience size and day-level load. No rank, slot
  position or author popularity exists in this file.
* **CI width.** Date-cluster CIs are similar for the small models (content-only
  ±0.0012 vs ±0.0011 item) but up to 3× wider for the full model (±0.019 vs
  ±0.006); all decisions above use the date-cluster CI.
* **The train/test level shift is 0.24 sd**; R² against the fixed train mean is
  therefore partly a "can the model predict the regime change" test. That is
  deliberate (the task asked for a future-period protocol) but it is why the
  platform block looks large and why T2's calendar term goes negative.

---

## 6. Task 4 — 6 h / 24 h early-window forecast

**Gate:** `Δ(C+P+W vs C)` lower CI = **+0.0803 > 0** → the gate is open.
**Timestamps:** the parquet has **no per-event series**. It carries `n_pts`
(whole-life count), `lambda`/`half_exp` (whole-life fits) and `peak` (whole-life
max) — using any of them as a feature would leak the trajectory/target. There is
no 6 h or 24 h snapshot, so a genuine 6 h forecast cannot be built.

**Decision:** the extension is **blocked on data**, not on R², and was not
faked. The 24 h late-life level (T2) was run as the permitted substitute and is
~0 for text (C −0.0000, W +0.0011, tags +0.0160, full −0.0194). The next round
must add hourly series (or 6 h/24 h snapshots) before this can be revisited.

---

## 7. What this changes for the memetics line

1. **Do not ship "meme 6.3 %" as a differentiator.** It is a share of a ~0.7 %
   R² budget; the temporal margin is +0.0002 with CI spanning 0. If the phrase is
   kept, it must carry both numbers ("≈13 % of the text-view variance, which is
   itself ≈0.007 R²").
2. **The content-only 0.0136 needs a footnote.** It is cross-genre and
   cross-sectional; it is not the hot-search number and it does not transport
   across time (0.0039 here; 0.0002 recorded per-genre). Any scorecard must use
   per-genre, temporal estimates.
3. **The word-graph view is the only text-derived block with a real, repeatable
   increment** (+0.005 over content, +0.003 over content+platform). If anything in
   the text stack deserves the next engineering round, it is that — not the meme
   ids.
4. **Platform exposure is the dominant signal** (+0.09 R²; 88 % of the gain over
   content-only). A prediction claim that does not separate placement from
   content will be dominated by placement.
5. **The unit/chain table does not join to events as advertised** (2.1 % exact,
   30.7 % event coverage by substring, and transductive). It cannot be used for
   event-level chain features without a proper mapping.

**Next data need (in priority order):**

1. **Per-event hourly heat series** (or at least 6 h / 24 h snapshots) for a
   date-split test — this is the only way to run the 6 h/24 h forecast and the
   only way to build genuine early-window features. Everything else is a proxy.
2. **A real meme extractor over Chinese hot-search titles** (or a text→meme-id
   export from `TextMemeProducer`). The product KVM store covers 4.8 % of items /
   1.05 % of tokens, so the cue:/tok: stand-in is not a substitute for testing the
   product's meme layer.
3. **Editorial exposure covariates**: entry rank, time on the hot list, slot
   position, number of display hours. Without them the platform block (0.09) and
   the target itself cannot be separated from content pull.
4. **A temporal replication on a second genre** (e.g. OpenAlex snapshots with a
   date split) to test whether the +0.005 word-graph increment transports, and
   whether the pooled 0.0136 can be recovered out-of-time.
5. **A hold-out period after 2025-07** to check that the calendar/year gain is a
   level-drift extrapolation and not a stable seasonal effect.

---

## 8. Reproduce

```
$PY = E:\079\v6.0Alixander\phoenix\runtime_store\intent_train_venv\Scripts\python.exe
& $PY tools\memetic_lifecycle_verify.py        # -> memetic_data/lifecycle/verify.json
& $PY tools\memetic_lifecycle_features.py      # -> memetic_data/lifecycle/features.npz (~3.5 min CPU)
& $PY tools\memetic_lifecycle_eval.py          # -> memetic_data/lifecycle/results.json
```

`$PY` is Python 3.11 (pandas 3.0.6 / pyarrow 26.0.0 / scipy 1.17.1 / sklearn
1.9.1). jieba 0.42.1 is injected from `runtime_store/venv_lve_cpu/Lib/site-packages`
(the CPU research venv; pure-Python package). All three scripts are offline,
read-only on `lmdb/` and on the raw archive, and write only under
`doc/v10.1/memetic_data/lifecycle/`.

**Process hygiene:** no background process was left running by this round; the
only Python processes on the box are the pre-existing
`tools/meme_cond_resident.py` pair (PIDs 16728 / 13208, started 2026-11-23,
i.e. before this session) — left untouched to avoid disrupting another session.

---

## 9. Honest one-paragraph answer

On 108,809 dated hot-search events with a strictly future test period
(2024-07 → 2025-07), the pre-registered protocol shows a real gain over
content-only (+0.099 R²), but 88 % of that gain is platform exposure — mostly a
calendar year/season level-drift extrapolation that a constant test-mean baseline
already partly captures — and the memetic layer contributes +0.0002 R² with a CI
spanning zero. Content-only falls from the recorded 0.0136 to 0.0039; the only
text-derived block that transports with a real increment is the word graph
(+0.005). The "meme 6.3 %" claim survives as a *share* (13.0 % of the text-view
Shapley variance) but that budget is itself ~0.7 % R², and the marginal test is
null. Verdict: **REOPEN** — keep the meme layer as a research instrument, do not
present it as the differentiator, and do not run the 6 h/24 h extension until the
corpus carries a per-event time series (and, for a fair test, editorial placement
covariates).
