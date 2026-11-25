# memetic_propagation_v2 — propagation RATE from a real per-item snapshot series

**Round:** 2026-11-25 · **Scope:** offline CPU analysis of the ModelScope
`zuiqingfeng6/data-factory` daily hot-list series. **No production code touched,
no `compile.bat`, no `git commit`, no service started.** Analysis tools are
additive: `tools/memetic_propagation_{extract,features,eval,gen}.py`.

**Pre-registration:** `doc/v10.1/memetic_propagation_prereg_v2.md`,
SHA-256 **`969068B541EE91A8B008A6B4A4C732E73CD502C0911CFF19DD53BED416504402`**
(12,675 bytes), recorded in `doc/v10.1/memetic_data/propagation/prereg.sha256`
*after* the structural data audit and *before* any feature was computed or any
model fitted. Deviations are recorded in §7 of this file rather than appended to
the frozen §10, so that the recorded hash stays verifiable against the frozen
bytes.

**Artifacts:** `doc/v10.1/memetic_data/propagation/`
(`panel.parquet`, `items.parquet`, `panel_subday.parquet`, `subday_pairs.parquet`,
`extract_manifest.json` with per-file SHA-256, `features_{ep1,ep2,s2}.npz`,
`features_meta.json`, `results.json`, `gen_demo.json`, `prereg.sha256`).

---

## 0. Verdict

| question | answer | number |
|---|---|---|
| Does the supplied dataset contain per-item propagation series? | **Yes — but daily only** | 48 snapshot days, 2,957 items, 3,058 usable one-step pairs |
| Is the propagation RATE predictable? | **Yes within one platform and one regime** | EP1 `R²(P+F) = +0.409` `[+0.243, +0.634]`, ρ `+0.588` `[+0.315, +0.795]` |
| Is it predictable from CONTENT? | **No.** Content ranks weakly, does not calibrate | EP1 `R²(C+K+T+G) = −0.058`; ρ `+0.105` `[+0.027, +0.195]` |
| Does content add on top of platform/history? | **No — it subtracts** | EP1 `ΔR²(full − (P+F)) = −0.074` `[−0.099, −0.017]`; C-only marginal `−0.0051` `[−0.0097, −0.0012]` |
| Content share of explainable rate variance | **≤ 0 %** (the earlier "88 % platform" is, if anything, understated) | EP1 content_share `−0.219`; platform/history `> 1` |
| Is there ANY real content signal? | **Yes, a small one — on rank and on persistence, not on magnitude** | ρ `+0.105` `[+0.027, +0.195]`; douyin next-day persistence AUC `0.623` `[0.559, 0.698]` vs `0.595` `[0.550, 0.652]` content-only |
| Can the model guide generation? | **Only for ranking, not for magnitude; and only 1 of 5 demo edits survives both the gate and an extrapolation check** | demo §4.4 |
| Can a 6 h forecast be built on this data? | **No.** Not enough sub-daily points exist, and the metric barely moves in 6 h | §6 |

The mechanism is **momentum plus lifecycle decay**, not memetics: in the EP1
history block, `prev_r` `+0.0195` (an item that rose yesterday keeps rising
today), `n_obs_so_far` `−0.0098` (each extra observed day decays the rate),
`age_days` `+0.0091`. The content block adds nothing on top of those three.

---

## 1. Data

### 1.1 Source, licence, size

| field | value |
|---|---|
| repo | `modelscope.cn/datasets/zuiqingfeng6/data-factory` |
| licence | **Apache-2.0** (from the dataset metadata endpoint; the files themselves carry no per-file licence header) |
| clone | `git clone --depth 50 https://www.modelscope.cn/datasets/zuiqingfeng6/data-factory.git` |
| HEAD | `bbd5d0be37fce2bff9288a826f4680012aa07741` (`run 20261125_114506`) |
| on disk | 146 CSVs + health/manifest JSON, **0.68 MB** total, 51 `run_<YYYYMMDD_HHMMSS>/` directories |
| cadence | **one snapshot per day** at 08:30 local (plus a handful of retry runs) |
| span | 2026-09-29 → 2026-11-25, **48 snapshot days**, 5 missing-day gaps (09-30, 10-13, 10-15/16, 10-29…11-01, 11-22/23) |
| readme claims | "抖音热点榜 + 魔搭数据集热度榜 + 番茄小说阅读榜 + 知乎热榜, 逐日清洗为 CSV 快照存档, 积累成可回溯的时间序列" — verified true |

### 1.2 Schema (read from the CSVs, not assumed)

| board | file | fields | counter semantics |
|---|---|---|---|
| `douyin_hot` | `douyin_hot_*.csv` | `group_id, hot_value, position, tag, word` | `hot_value` = platform **heat score for that snapshot** (a stock, decaying) |
| `modelscope_datasets` | `modelscope_datasets_*.csv` | `name, downloads, likes, tags` | `downloads`/`likes` = cumulative counters, **except 5 source-side resets** |
| `fanqie_rank` | `fanqie_rank_*.csv` | `book_id, bookName, author, category, tags, read_count, collect_count, word_number` | `read_count`/`collect_count` = **windowed, not cumulative** (63.7 % of adjacent steps fall) |
| `zhihu_hot` | `zhihu_hot_*.csv` | `title, url, rank, vote_up, answer_count` | cumulative counters, but only 8 days of data |

### 1.3 Coverage actually obtained (panel = 6,131 snapshot×item rows)

| board | rows | items | days | first day | last day | items ≥2 obs | items ≥3 obs |
|---|---|---|---|---|---|---|---|
| `douyin_hot` | 2,354 | 2,121 | 48 | 2026-09-29 | 2026-11-25 | **228** | **5** |
| `fanqie_rank` | 2,577 | 570 | 35 | 2026-10-09 | 2026-11-25 | **508** | **309** |
| `modelscope_datasets` | 960 | 29 | 48 | 2026-09-29 | 2026-11-25 | 29 | 29 |
| `zhihu_hot` | 240 | 237 | 8 | 2026-11-16 | 2026-11-25 | 3 | 0 |

**This is the decisive data fact:** the hot-search boards churn daily. 1,893 of
2,121 douyin topics (89 %) are observed exactly once, so a *rate* — which needs
two points — exists for only 228 douyin topics. The only board with a workable
panel is **番茄小说 (570 books, 508 with ≥2 points)**. ModelScope's own dataset
board has a clean 48-day panel but only 29 items, which cannot identify content
effects (29 items ⇒ nothing survives item-level control).

Two recorded structural breaks:
* **2026-11-16**: the fanqie collector adds 37 categories (git commit
  `0008f7b "feat: 接入番茄小说榜(37类/360行)"`), taking the board from **11 rows**
  to **~360 rows** per snapshot. 300 books enter on that one day.
* `zhihu_hot` only starts on 2026-11-16 (234/237 items single-observation).
* `modelscope_datasets` has 5 steps where the platform counter resets 2–3 orders
  of magnitude (e.g. `MotionDecode` 1,121,608 → 521).

### 1.4 How to join (and why the obvious joins do not work)

| join | key | result |
|---|---|---|
| within the series | `(board, item_id)` | works: 6,131 rows → 2,957 items |
| boards to each other | text | **no principled join**; boards are different populations |
| series → the earlier 108,809-event lifecycle table | event text | that table has **no series** and no per-item counters; only fitted `peak/λ/half_exp` |
| series → the 12,034-item legacy outcome corpus (`items_features_hashed.json`) | `sha256(text)[:16]` | **2 / 2,962 unique texts = 0.07 %**. The legacy corpus is 2022-07…2025-07; this source is 2026-09…2026-11. The two eras do not overlap. |
| fanqie author | `author` | present, but **570 books have 558 distinct authors** — an author effect is indistinguishable from an item effect, so it cannot be used as a "source" control (§6) |

So: the series **cannot** be attached to the earlier meme-id/outcome work. It has
to be modelled on its own, which is what this round does.

### 1.5 Dataset discovery (ModelScope search is not reachable without login)

Attempted, from this host, all unauthenticated:
`GET /api/v1/datasets` → HTTP **500** (`Code 10020000500 "系统错误"`, i.e. a
server-side fault, not a 401); `GET|POST /api/v1/datasets/search` → **405**;
`GET /api/v1/dolphin/datasets[/list|/search]` → **404**;
`GET /api/v1/users/{u}/datasets` → **404**. Individual metadata
(`GET /api/v1/datasets/{ns}/{name}`) and `git clone` **do** work.

Consequence: **the catalogue cannot be enumerated from a script here**, so no
honest "candidate list with licences" can be produced by search. What can be
stated:

* The supplied dataset **does** carry per-item series (daily), so the
  "if it lacks series" branch of the task does not trigger.
* The project already holds four non-series corpora
  (`modelscope_hotsearch`, `openalex_works`, `stackexchange_q`,
  `hackernews_stories`, `rss_news` — see `memetic_data/raw/manifest.json`); none
  has a time index per item, and all are outside the 2026 window.
* **A usable 6 h series does not exist anywhere in this workspace.** The concrete
  requirement, if a candidate is to be sought by hand in the web UI, is: per-item
  snapshots at ≤1 h interval over ≥2 weeks, with an exposure denominator
  (impressions/rank-slot), and text captured at first appearance.

### 1.6 The only sub-daily data in the source: 4 retry days

Three days carry a second run on the same day (gaps 5.09 h, 6.75 h, 0.89 h ×2).
Items present in both runs give 399 real intraday pairs:

| day | gap (h) | board | n | median raw log change over the gap | per-day equivalent |
|---|---|---|---|---|---|
| 2026-10-01 | 5.09 | douyin | 24 | +0.0036 | +0.0168 |
| 2026-10-01 | 5.09 | modelscope | 20 | +0.0020 | +0.0093 |
| 2026-10-07 | 6.75 | douyin | 21 | +0.0024 | +0.0087 |
| 2026-10-07 | 6.75 | modelscope | 20 | +0.0028 | +0.0099 |
| 2026-11-16 | 0.89 | douyin | 43 | −0.0002 | −0.0061 |
| 2026-11-16 | 0.89 | fanqie | 251 | 0.0000 | 0.0000 |
| 2026-11-16 | 0.89 | modelscope | 20 | +0.0000 | +0.0002 |

In the 5–7 h window the exposure level moves **0.2–0.4 %**. That is the empirical
answer to "could we forecast a 6 h rate on this source": the signal at that
horizon is at the level of the quantisation of the platform's own counter.

---

## 2. Target: the propagation rate, defined

**One definition, used everywhere** (pre-registration §2). For item *i* on board
*b*, with consecutive snapshots at dates *t* < *t′* and `1 ≤ t′−t ≤ 3` days:

```
v_t  = the board's engagement level at t
       (douyin hot_value / fanqie read_count / modelscope downloads)
r    = [ ln(v_t′) − ln(v_t) ] / (t′ − t)      [log units per day]
```

`r` is the **per-day log growth rate of the platform exposure level**. It is
scale-free (so a 7×10⁵-read book and a 10⁷-heat topic pool), one number per
item-step, and — crucially — it is the only well-posed rate here: the counters
are *not* cumulative, so a Δ cannot be read as "new readers" (see §1.2; 63.7 % of
fanqie steps are negative). Where the platform counter *is* cumulative
(modelscope downloads between its 5 resets), `r` is exactly the fractional daily
growth of a cumulative quantity, i.e. the textbook propagation rate.

**Validity exclusion (frozen before fitting):** drop `|r| > 1`. This removes
**8 pairs**, all modelscope counter resets (listed in the prereg §2); no fanqie
or douyin pair is removed. Final rate sample: **3,058 pairs**.

| board | pairs | mean r | sd r | share r<0 |
|---|---|---|---|---|
| fanqie_rank | 1,926 | −0.0064 | 0.0329 | 0.637 |
| modelscope_datasets | 904 | +0.0240 | 0.0774 | 0.006 |
| douyin_hot | 228 | −0.0450 | 0.1291 | 0.730 |

The rate is **decay-dominated** on two of three boards — this is a lifecycle
curve sampled after the peak, not a growth curve, and the models are read
accordingly.

**Secondary endpoints** (reported, not gating): S1 level `ln v_t′`; S2 douyin
next-calendar-day persistence (base rate 0.0964, n = 2,354); S3 dt=1 only; S4
cold start (202 fanqie test pairs whose item is first seen in the test window).

### 2.1 Splits and pre-registration

| endpoint | train | test | n train / n test |
|---|---|---|---|
| **EP1 (primary)** fanqie rate | predict-date ≤ 2026-11-19 | ≥ 2026-11-20 | 1,222 / 704 (317 / 435 items, **3 prediction dates**) |
| **EP2 (secondary)** 3-board pooled rate | ≤ 2026-11-15 | ≥ 2026-11-16 | 1,195 / 1,863 (7 dates) |
| S2 douyin persistence | ≤ 2026-11-08 | ≥ 2026-11-09 | 1,619 / 735 (70 positives) |

EP1 is primary because it is the only board×window with enough repeated items on
both sides of a break-free cut. EP2 exists only because it is the one place where
*platform* variation exists, and it is deliberately **secondary** so the headline
cannot be won by platform variance. Features always come from the *t*-side; the
gap `t′−t` is used to normalise the target and **never** as a predictor.

**Prereg hash:** `969068B5…504402` (see header). Written after the structural
audit (schemas, counts, cadence, counter monotonicity, the marginal distribution
of `r`, pair counts per date) and before feature extraction.

---

## 3. Models

Six frozen feature blocks (prereg §4): **C** surface content (14), **K**
`cue:` lexicons (16), **T** `tok:` char-bigram indicators (62 in EP1, 200 in EP2;
train-only vocabulary), **G** `wg:` word-graph features (10, train-only graph),
**P** platform/exposure (24), **F** propagation history (10). Estimator: OLS for
`k ≤ 30` **and** a full-rank design, ridge `α=1` otherwise (see deviation D1).
R² uses the **train-mean** baseline, so a model that cannot beat "predict the
train mean" scores ≤ 0. CIs: date-cluster bootstrap, 1,000 draws, seed 20261125.

**The `cue:`/`tok:` labels are deliberate.** No real Chinese meme extractor was
obtainable: the product's `lmdb/kvm.msgpack` token→`meme_<sha1>` index covers
1.05 % of tokens on this vocabulary (lifecycle §1.4) and the ModelScope search
API is down (§1.5). `cue:` features are hand-written lexicons, `tok:` are
character bigrams, `wg:` are co-occurrence-graph statistics. Nothing in this
document is a claim about memes proper.

### 3.1 EP1 — fanqie rate, the primary endpoint

| model | blocks | k | R² | R² 95 % CI (date) | R² 95 % CI (item) | ρ | ρ 95 % CI |
|---|---|---|---|---|---|---|---|
| C | content surface | 14 | −0.0088 | [−0.0280, −0.0030] | [−0.0275, +0.0089] | −0.007 | [−0.100, +0.066] |
| CK | + lexicons | 30 | −0.0373 | [−0.0562, −0.0084] | [−0.0721, +0.0017] | +0.007 | [−0.038, +0.051] |
| CKT | + tok | 92 | −0.0480 | [−0.0953, +0.0447] | [−0.1226, +0.0273] | **+0.088** | [+0.012, +0.174] |
| **CKTG** | text-only full | 102 | **−0.0581** | [−0.1148, +0.0575] | [−0.1365, +0.0223] | **+0.105** | [+0.027, +0.195] |
| P | platform only | 24 | +0.0204 | [+0.0016, +0.0452] | [−0.0122, +0.0516] | +0.111 | [+0.020, +0.204] |
| PF | platform+history | 34 | **+0.4094** | [+0.2431, +0.6336] | [+0.3122, +0.4939] | **+0.588** | [+0.315, +0.795] |
| PF+C | + surface content | 48 | +0.4043 | [+0.2418, +0.6254] | [+0.3071, +0.4904] | +0.586 | [+0.334, +0.785] |
| F | history only | 10 | +0.4102 | [+0.2491, +0.6281] | [+0.3101, +0.4986] | +0.616 | [+0.404, +0.788] |
| FULL | everything | 136 | +0.3358 | [+0.1471, +0.6163] | [+0.2321, +0.4239] | +0.515 | [+0.245, +0.754] |

Contrasts (paired date-cluster bootstrap):

| contrast | ΔR² | 95 % CI | reading |
|---|---|---|---|
| CKTG − P | −0.0785 | [−0.1299, +0.0234] | text-only is **worse** than 24 platform columns |
| CKTG − PF | −0.4675 | [−0.5760, −0.3578] | text-only loses by 0.47 R² |
| **FULL − PF** | **−0.0736** | **[−0.0990, −0.0172]** | adding all 102 text features **costs** 0.07 R² |
| PF+C − PF | −0.0051 | [−0.0097, −0.0012] | the *smallest* content addition also costs |
| P − F | −0.3898 | [−0.5940, −0.2474] | history beats platform at equal footing |
| FULL − P | +0.3154 | [+0.1455, +0.5823] | the joint model does beat platform-only |

**Read:** the rate is highly predictable (`R² 0.41`, ρ `0.59`) but the predictor
is **history** (`prev_r`, `n_obs_so_far`, `age_days`) plus a little platform
(`dow` `+0.0023`). Content does not merely fail to add — every content block
*reduces* held-out R², monotonically with its dimensionality (C −0.005, CK
−0.037, CKT −0.048, CKTG −0.058 vs the intercept). The text-only models do show
a **positive rank correlation** (`+0.105`, CI excludes 0): content sorts items
slightly better than chance even though it cannot price them.

Sensitivity: ridge α ∈ {0.1, 1, 10} moves EP1 R² by < 0.02 (CKTG −0.066/−0.058/
−0.044; PF +0.409/+0.409/+0.408), so the null is not a shrinkage artifact.

### 3.2 EP2 — the pooled endpoint fails, and why

| model | k | R² | ρ |
|---|---|---|---|
| CKTG | 240 | −2.84 | −0.026 |
| P | 24 | −0.133 | +0.119 |
| PF | 34 | −0.734 | +0.155 |
| FULL | 274 | −3.73 | +0.064 |

Every R² is negative because **the EP2 cut falls exactly on the 2026-11-16
fanqie expansion**: the training window's fanqie board is 11 books in a handful
of categories, the test window's is 360 books in 37 categories with different
level distributions. This is a transportability failure, not a modelling bug, and
it is reported as the pre-registered EP2 result.

*Post-hoc* sensitivity **EP2b** (recorded as deviation D2, not a gate): the same
pooled design restricted to the post-expansion regime, cut at 2026-11-20,
train 2,285 / test 773:

| model | k | R² | 95 % CI | ρ | ρ 95 % CI |
|---|---|---|---|---|---|
| C | 14 | +0.0119 | [−0.0149, +0.0328] | +0.028 | [−0.003, +0.091] |
| CKTG | 240 | −0.0886 | [−0.1631, −0.0275] | **+0.103** | [+0.087, +0.128] |
| P | 24 | +0.1131 | [−0.0879, +0.2468] | +0.107 | [+0.051, +0.247] |
| PF | 34 | +0.0205 | [−0.1369, +0.3460] | **+0.534** | [+0.323, +0.768] |
| F | 10 | +0.1950 | [+0.1190, +0.4540] | +0.510 | [+0.342, +0.693] |
| FULL | 274 | −0.4847 | [−0.9708, +0.2441] | +0.464 | [+0.257, +0.684] |
| FULL − PF | — | −0.5052 | [−0.8339, −0.1019] | — | — |

Same ordering as EP1: history ≫ platform > content, and the full model is worse
than platform+history. The rank correlation of the *content* block survives
(`+0.103`), the magnitude does not.

### 3.3 Platform effects vs content effects — the 88 % question

The earlier cross-sectional study put **88 %** of the explainable variance on
platform exposure. On series data the split is more extreme:

| quantity | EP1 (fanqie) | EP2b (pooled, in-regime) |
|---|---|---|
| R²(platform+history) | **+0.409** | **+0.020** (F alone +0.195) |
| R²(text-only, CKTG) | −0.058 | −0.089 |
| ΔR²(full − (P+F)) | **−0.0736** [−0.099, −0.017] | **−0.505** [−0.834, −0.102] |
| content share of full R² | **−0.22** | ≤ 0 |
| platform+history share | **> 1** | ≈ 1 |

With a *negative* content share, "88 % platform" is not the right summary — the
honest statement is **content's marginal contribution is zero, and the point
estimate is negative**. The 12 % that was not platform in the earlier study does
not reproduce as content here; it reproduces as **lifecycle history**
(mean-reversion/momentum), which the earlier cross-sectional design could not see
because it had no per-item time series.

### 3.4 The one real content signal: persistence

S2 — "will this douyin topic still be on the board on the next calendar day?"
(base rate 0.0964; test n = 735, 70 positives):

| model | k | AUC | 95 % CI |
|---|---|---|---|
| C (surface only) | 14 | **0.5947** | [0.5498, 0.6517] |
| CKTG (text-only full) | 62 | **0.6229** | [0.5587, 0.6978] |

Both CIs exclude 0.5. Content **does** carry a small, real signal about *whether
an item survives*, even though it carries none about *how fast it moves*. This is
the only place in this round where content beats a coin flip on held-out data,
and it is worth ~+0.03 AUC over surface features alone.

### 3.5 Robustness

| check | result |
|---|---|
| S3, `dt = 1` only (n 1,121 / 560) | PF `R² +0.387`, FULL `+0.312`, CKTG `−0.059`, C `−0.005` — identical ordering, so the `dt` normalisation is not doing the work |
| S4, cold start (202 test pairs, unseen books) | PF `+0.125` `[+0.044, +0.654]`, FULL `+0.061` `[−0.032, +0.417]`, CKTG `−0.100` — platform/history still transports to new items, content still does not |
| alpha sensitivity | see §3.1 |
| test-window size | EP1 has only **3 prediction dates**; the date-cluster CI is therefore coarse and the item-cluster CI is reported alongside (deviation D3). Both agree on the ordering. |

---

## 4. Generation guidance

### 4.1 The interface (what a generator is allowed to optimise)

Given a predicted rate `r̂`, the generator exposes six **content** knobs and two
**platform** knobs. Content knobs are the signed sums of the fitted content
coefficients over their feature group, estimated on a content-only model (C+K,
30 features) so the sign is not buried under 240 token columns; the CI is a
1,000-draw train date-cluster bootstrap (400 draws for the knob table).

| knob | features | effect on r̂ per +1 sd | 95 % CI | verdict |
|---|---|---|---|---|
| `length` | `n_chars`, `log_n_chars` | **−0.00235** | [−0.00418, −0.00067] | **real, negative** (shorter ⇒ faster) |
| `action_cue` | `cue:act_*` (速看/一定要/千万别/赶紧/收藏…) | **−0.00202** | [−0.00466, −0.00010] | **real, negative** (imperatives hurt) |
| `framing_curiosity` | `has_q`, `cue:cur_*` (为什么/到底/真相…) | −0.00339 | [−0.00586, +0.00000] | borderline negative |
| `concreteness` | `has_numeral`, `n_digits`, `cue:num_*` | +0.00856 | [−0.00111, +0.01513] | borderline positive (numbers help) |
| `tension` | `cue:sup_*`, `cue:conf_*`, `cue:num_*` | +0.00321 | [−0.00449, +0.01219] | not significant |
| `emotion` | `cue:emo_*` (破防/震惊/泪目…) | +0.00000 | [−0.00081, +0.00107] | **no effect** |
| *platform* `slot` | `board`, `ln v`, `rank` | — | — | dominates everything (§3) |
| *platform* `timing` | `dow` (+0.0023), `is_weekend` (−0.0012) | small | — | weekday > weekend |

Two of six content knobs are individually significant, and both say the
opposite of "hype": **shorter and less imperative**. The comparison for scale:
test residual sd is **0.0286** log/day, so a 1 sd move on `length` is **8 %** of
one item's forecast error. That is the entire budget of text-level guidance on
this data.

### 4.2 The 50-text demonstration

Corpus: **50 texts** — the **8** candidate lines that already exist in the
repository (`tools/memetic_demo_highR.py` `CANDIDATES`, written 2026-11-22) plus
**42** lines emitted offline by the demo's frame renderer, which fills the
project's subject/act/cue slot grammar. **The 42 are not model output**; they are
labelled `rendered` (vs `project`) in `gen_demo.json`, and every table below can
be re-read on the 8 genuine lines alone (`project_only_mean` = +0.0076 vs
`rendered_only_mean` = −0.0082).

All 50 are scored in one **fixed platform context** — every P and F feature at its
EP1-train mean — so differences between scores are purely content. Scores
(`r̂`, log units/day; negative = decaying):

| statistic | primary model | |z|≤3 clipped |
|---|---|---|
| mean | −0.0056 | −0.0048 |
| sd | 0.0210 | 0.0084 |
| p05 | −0.0399 | −0.0183 |
| p50 | −0.0066 | — |
| p95 | +0.0288 | +0.0102 |
| range | 0.0782 | 0.0347 |

Top / bottom scored lines:

| rank | text | r̂ |
|---|---|---|
| 1 | 外卖员终于都在公司存钱 | +0.0328 |
| 2 | 独居的人终于都在周末跑步 | +0.0322 |
| 3 | 考研的人为什么都在深夜换工作 | +0.0294 |
| 48 | 新手司机千万别都在出租屋修电脑 | −0.0393 |
| 49 | 宝妈一定要背单词？ | −0.0405 |
| 50 | 千万别：新手司机带娃 | −0.0453 |

The ordering tracks the cue signs, not length: **all five bottom lines carry an
imperative** (千万/一定), four of the five top lines carry 终于/为什么 framing, and
the longest line in the whole set (16 chars) sits in the bottom five right next
to an 8-char one — exactly what a linear score over sparse binary cues should do,
and a warning that "shorter is better" is a coefficient, not a rule. But **46 of
the 50 texts have at least one content feature with |z| > 3** (max |z| = 17.4,
e.g. a digit appearing where train titles almost never have one). The scores are
therefore largely *extrapolated*; the clipped column above shows how much of the
spread survives a ±3 sd guard (it halves: range 0.078 → 0.035). Any claim here
has to be read against that.

### 4.3 Five edits, before/after

Edits declared in advance: at most 30 % of characters changed. Picks are spread
across the score distribution (quantiles 0.1/0.3/0.5/0.7/0.9).

| # | edit | before → after | r̂ before | r̂ after | Δ | Δ / resid sd | gate (>1 sd)? |
|---|---|---|---|---|---|---|---|
| 1 | curiosity gap (+7 ch, 21 %) | 考研的人千万别都在周末带娃 → …，到底为什么？ | −0.0376 | −0.0351 | +0.0026 | 0.09 | **no** |
| 2 | concrete number (+2 ch, 11 %) | 宝妈原来学游泳？ → **3个**宝妈原来学游泳？ | −0.0136 | **+0.0154** | **+0.0290** | **1.01** | **yes** |
| 3 | brevity (−4 ch, 29 %) | 夜班的人原来做饭？ → 夜班的人原 | −0.0068 | −0.0026 | +0.0041 | 0.14 | no |
| 4 | emotion cue (+6 ch, 20 %) | 家长居然都在菜市场学游泳 → …，看完破防了 | −0.0016 | +0.0056 | +0.0071 | 0.25 | no |
| 5 | action cue (+6 ch, 19 %) | 先写一行，剩下的明天再说。→ **千万别错过：**… | +0.0249 | −0.0101 | −0.0350 | 1.22 | **yes** (but *negative*) |

**2 of 5 pass the pre-registered usefulness gate** (|Δ| > 1 residual sd). Of
those two:

* #2 survives the ±3 sd clipping check unchanged (Δ = +0.0290 both ways) — the
  numeral feature is out-of-range but the sign is stable, and it agrees with the
  `concreteness` knob (`+0.0086`, borderline).
* #5 **does not** survive clipping: Δ falls from −0.0350 to −0.0109. Its pass was
  driven by an out-of-range action-cue count. Its *sign* is still consistent with
  the `action_cue` knob (`−0.0020`, CI excludes 0), so "an imperative prefix
  lowers the predicted rate" is supported; the magnitude is not.
* #3 is a warn-off: it is labelled `brevity` but it truncates a line mid-phrase
  (夜班的人原), which is not a generator action anyone would ship. Reported for
  completeness, not as a recommendation.

### 4.4 What the numbers license

1. **Ranking, weakly.** Content ρ = +0.105 (EP1) / +0.103 (EP2b), CI excluding 0.
   If a generator must choose between two drafts, the content score carries a
   little information.
2. **Magnitude, not at all.** Marginals are negative; the full model is worse
   than platform+history; the demo edits move ≤ 1.2 residual sd and only one of
   them survives a clipping check.
3. **Persistence, a little.** AUC 0.623 vs 0.595 surface-only. If the objective is
   "still on the board tomorrow", content is worth ~+0.03 AUC.
4. **The lever is not text.** `prev_r` (+0.0195), `n_obs_so_far` (−0.0098),
   `age_days` (+0.0091), `dow` (+0.0023) — posting earlier in a lifecycle, on a
   weekday, to a board whose items are still accelerating, is worth more than any
   phrasing change measured here.

---

## 5. Honest verdict

* **The data is real and it does have series** — 48 daily snapshots × 4 boards,
  Apache-2.0, 0.68 MB, reproducible from one `git clone`. It is a genuine
  improvement on the earlier study, which had no per-item time series at all.
* **The propagation rate is predictable — from what already happened to the
  item**, not from what the item says: `R² = 0.409` `[0.243, 0.634]`, ρ `0.588`
  within fanqie. Momentum + lifecycle age explain it.
* **Content does not price the rate.** Text-only R² is negative on held-out data
  in every split; every added content block lowers R²; the content share of
  explainable variance is −0.22. The earlier "88 % platform" is *understated*.
* **Content is not worthless — it is mis-targeted.** It has a real rank
  correlation (+0.105) and a real persistence signal (AUC 0.623). The right
  claim is "content affects whether an item survives, not how fast it grows".
* **The two individually significant content levers are anti-hype**: shorter
  (−0.0024/day per sd, CI excludes 0) and fewer imperatives (−0.0020/day, CI
  excludes 0), with numerals borderline positive. Emotion words do nothing.
* **Generation guidance is therefore a ranking filter, not an optimiser.** The
  shipped interface should score drafts and discard the bottom of the
  distribution; it should not claim to raise the rate. The demo makes this
  concrete: 1 usable edit out of 5, worth +0.029 log/day ≈ 3 %/day, against a
  per-item forecast error of 0.029.
* **Failure of the pre-registered EP2 is informative**: a pooled model does not
  transport across a board-expansion regime change. Any deployed forecaster must
  be refit per regime or per board.

---

## 6. What data is still missing for a 6 h early forecast

Ranked by how much each would change the answer.

1. **Sub-daily snapshots.** Only **3** days carry a second run (4 run pairs at
   5.09 h, 6.75 h and 0.89 h ×2), yielding 399 intraday item-pairs. A 6 h model
   needs ≥ 1 h cadence for ≥ 2 weeks (≥ 300 snapshots). At 5–7 h the level
   moves 0.2–0.4 %, i.e. the platform counter's own quantisation; **the 6 h rate
   is unidentifiable on this data**, not merely underpowered.
2. **An exposure denominator.** No impressions / rank-slot reach / recommendation
   volume per item. Without it, "content effect" and "the algorithm put it in
   front of 10× more people" are the same number — which is precisely why the
   platform block dominates and content looks null. This is the single most
   important missing column.
3. **True propagation actions.** The boards expose a platform popularity index,
   not shares/reposts/comments/likes per item over time. Only `modelscope
   datasets` has a second counter (`likes`), and only 29 items. Social contagion
   is not observable here at all.
4. **A stable topic identity across re-entry.** `text → group_id` is 1:1 on the 48
   days we have (0 conflicts in 2,121 topics), so the 89 % single-observation
   rate is genuine churn, not id instability — but it also means any topic that
   returns after a gap cannot be linked to its earlier life. Needs a canonical
   key (e.g. a normalised-topic cluster), not the raw list id.
5. **Content captured at t₀.** Titles are re-scraped every day and the platform
   edits them (13 of 570 fanqie books change title, 1 changes category); the
   panel keeps one text per snapshot, but a true 6 h forecast needs the text and
   the timestamp *at publication*.
6. **Source / creator features.** `author` exists only for fanqie and is 1:1 with
   the book (570 books, 558 authors), so it cannot separate source effects from
   item effects; there is no follower base, no account age, no verified flag.
   A source-effect control is a prerequisite for calling any residual "content".
7. **A time-aligned meme inventory.** The product's meme ids cover 1.05 % of the
   tokens in this vocabulary, and the 2026 window shares 0.07 % of its texts with
   the 2022-2025 corpus, so the existing meme layer cannot be attached. A cheap
   fix would be a hot-word/梗 lexicon scraped to the same 48 days and joined by
   text hash — that is the only way the `cue:`/`tok:` stand-ins in this study
   could be replaced by something real.
8. **An intervention log.** For causal generation guidance (as opposed to
   correlational ranking), you need records of which item versions were actually
   published, when, and to which slot.

---

## 7. Deviations, reproduction, provenance

Deviations from the frozen pre-registration (recorded here, not in its §10, so
the recorded SHA-256 remains verifiable against unchanged bytes):

| id | deviation | why | effect |
|---|---|---|---|
| **D1** | OLS is used for `k ≤ 30` **only when the standardised train design is full rank**; rank-deficient designs fall back to ridge α=1 | the EP2 platform block contains board dummies + `ln v` + all three `board×ln v` interactions, which are exactly collinear; the OLS minimum-norm solution cancels only at the training configuration and produced `R² = −1164` on slight extrapolation | applied uniformly to all blocks/endpoints; EP2 `P` moved from −1164.36 to −0.133. No endpoint's ordering changed |
| **D2** | EP2b added: pooled design restricted to the post-2026-11-16 regime, cut 2026-11-20 (train 2,285 / test 773), labelled post-hoc sensitivity | EP2's pre-registered cut coincides with the fanqie board expansion, so its test window is a different population and every R² is negative; EP2b is the interpretable version of the same decomposition | reported separately; **no gate is decided on EP2b** |
| **D3** | item-cluster bootstrap CI reported alongside the pre-registered date-cluster CI | EP1's test window has only **3 prediction dates**; a 3-cluster bootstrap is coarse | both CIs agree on every ordering and on every null in §3 |
| D4 (not a deviation) | EP1's `tok:` block is **62** bigrams, not 200 | the frozen rule is "top-200 bigrams with train document frequency ≥ 20"; only 62 qualify in a 317-item train window | recorded in `features_meta.json` |
| D5 (not a deviation) | the 42 rendered demo texts | the repository contains only 8 generated meme lines; the demo needs 50 | every table can be read on the 8 `project` lines alone; provenance is per line in `gen_demo.json` |

Reproduction (CPU only, ~90 s total, no network needed after the clone):

```
git clone --depth 50 https://www.modelscope.cn/datasets/zuiqingfeng6/data-factory.git \
  doc/v10.1/memetic_data/raw/modelscope_datafactory
python tools/memetic_propagation_extract.py    # panel + items + subday + manifest
python tools/memetic_propagation_features.py   # features_{ep1,ep2,s2}.npz
python tools/memetic_propagation_eval.py       # results.json
python tools/memetic_propagation_gen.py        # gen_demo.json
```

Environment: `E:\Anaconda\python.exe` 3.13.5 (numpy 2.1.3, pandas 2.2.3,
pyarrow 19.0.0). Seed 20261125 everywhere. The project's own venvs
(`phoenix/.venv`) are broken (`pyvenv.cfg` points at a missing
`C:\Python314\python.exe`), so no project environment was used or modified.

Relationship to the earlier line: `doc/v10.1/memetic_lifecycle.md` predicted
*late-life scalars* (`peak`, `λ`, `half_exp`) from text on a corpus with no
series and found text R² ≈ 0.004 pooled / ≈ 0 late-life. This round replaces the
fitted scalars with an observed series, and the conclusion is unchanged in
direction but sharper in size: **text contributes ≤ 0 R² to the rate, +0.105 to
its ranking, and +0.03 AUC to survival.**
