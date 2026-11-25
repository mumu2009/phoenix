# memetic_propagation_v2 — PRE-REGISTRATION (propagation rate from daily snapshot series)

**Written:** 2026-11-25 (Asia/Shanghai) · **Status:** frozen before any model fit.
**Scope:** offline CPU analysis of the ModelScope `zuiqingfeng6/data-factory`
snapshot series. No production code touched, no `compile.bat`, no `git commit`,
no service started. Analysis tools are additive:
`tools/memetic_propagation_{extract,features,eval,gen}.py`.

**What this file fixes before seeing any feature↔target association:**
the target definition, the validity exclusions, the time splits, the feature
blocks, the estimator, the metrics, the CIs, the decision gates, and the
generation-guidance protocol. Any later change is a *recorded deviation*
(§10), not a silent edit.

**Honest disclosure of what was inspected before hashing this file:** the raw
CSV schemas, row counts, per-board item/observation counts, the day cadence and
its gaps, the monotonicity of every counter (i.e. the fact that the "downloads"
/ "read" / "vote" fields are *not* cumulative counters), the marginal
distribution of the rate target (median/sd per board, fraction of negative
steps), and pair counts per date. **No feature was computed, no model was
fitted, and no feature↔target correlation was calculated before this hash.**

---

## 1. Data (fixed)

| item | value |
|---|---|
| source | `modelscope.cn/datasets/zuiqingfeng6/data-factory` (Apache-2.0) |
| clone HEAD | `bbd5d0be37fce2bff9288a826f4680012aa07741` |
| snapshot days | 48 (2026-09-29 → 2026-11-25), 51 run dirs (3 days carry two runs) |
| panel | 6,131 (snapshot, board, item) rows, 2,957 items |
| boards | `douyin_hot` (heat score), `modelscope_datasets` (downloads), `fanqie_rank` (read_count), `zhihu_hot` (vote_up) |
| extractor | `tools/memetic_propagation_extract.py` → `doc/v10.1/memetic_data/propagation/{panel,items,panel_subday}.parquet` + `extract_manifest.json` (per-file SHA-256) |

Three boards carry enough repeated observations to support a rate target
(`douyin_hot`, `fanqie_rank`, `modelscope_datasets`); `zhihu_hot` has 8 days and
3 items with two observations and is **excluded from all rate models** (reported
in the dataset table only).

Known structural breaks (recorded, not adjusted):
* `fanqie_rank` jumps from 11 rows/snapshot to ~360 rows/snapshot on 2026-11-16
  (the collector added 37 categories); 300 books enter on that single day.
* `zhihu_hot` starts 2026-11-16; 234/237 items are observed once.
* `modelscope_datasets` has 5 snapshot-to-snapshot steps where the platform
  counter resets by 2-3 orders of magnitude (source-side re-listing).

---

## 2. Target: propagation rate

**Definition (primary and only rate definition).** For item *i* on board *b*
with consecutive observations at dates *t* and *t'* (`1 ≤ t'−t ≤ 3` days):

```
v_t   = board engagement level at t   (douyin hot_value / fanqie read_count /
                                       modelscope downloads; NOT cumulative)
r     = [ ln(v_t') − ln(v_t) ] / (t' − t)        [log-units per day]
```

`r` is the **per-day log growth rate of the platform exposure level**. Positive =
accelerating, negative = decaying. It is scale-free, so it pools across boards
with wildly different magnitudes, and it is well defined for these counters
*precisely because* they are windowed/decayed popularity scores rather than
cumulative counters (a Δ on a non-monotone counter is not "new reads", and is not
used as such anywhere in this study).

**Validity exclusion (pre-registered, symmetric across train and test):**
drop rows with `|r| > 1.0` (more than an e-fold in one step). This removes
**8 pairs**, all `modelscope_datasets`, all identifiable as source-side counter
resets: `HumanNet` (−2.15), `MiMo-V2.6-RL-oss` (+1.58, −1.35), `MotionDecode`
(−2.62), `RecreationBench` (−2.44), `TJ-GRA` (+6.42), `arxiv-complete` (−2.31),
`tiktok-5.6B-videos` (+3.57). No fanqie or douyin row is removed.

**Rate sample as built (n = 3,058 pairs):**

| board | pairs | mean r | sd r | share r<0 |
|---|---|---|---|---|
| fanqie_rank | 1,926 | −0.0064 | 0.0329 | 0.637 |
| modelscope_datasets | 904 | +0.0240 | 0.0774 | 0.006 |
| douyin_hot | 228 | −0.0450 | 0.1291 | 0.730 |

**Secondary endpoints (reported, not used for the gates):**
* **S1 — level** `ln v_t'` (one-step-ahead level forecast; separates "how big"
  from "how fast").
* **S2 — persistence** `reapp` for `douyin_hot`: 1 if the item is on the board at
  the next calendar day, else 0. Base rate 0.0964 (n = 2,354).
* **S3 — dt=1 only**: EP1 and EP2 refit on pairs with `t'−t = 1` day, to show the
  gap-normalisation is not driving the result.
* **S4 — cold start**: fanqie pairs whose item is first observed on/after the
  EP1 test cut (202 pairs), i.e. content-only transfer to never-seen items.

---

## 3. Splits (pre-registered by time)

Features are always taken from the **t-side** observation and are item-static
content or history-known-at-t. No target-side information (including the gap to
the next observation, `t'−t`) enters any predictor.

| endpoint | unit | train | test | n train / n test |
|---|---|---|---|---|
| **EP1 (primary)** | fanqie one-step rate | predict-date ≤ 2026-11-19 | ≥ 2026-11-20 | 1,222 / 704 (317 / 435 items) |
| **EP2 (secondary)** | pooled 3-board rate | ≤ 2026-11-15 | ≥ 2026-11-16 | 1,195 / 1,863 |
| S2 | douyin persistence | ≤ 2026-11-08 | ≥ 2026-11-09 | 1,619 / 735 (70 positives in test) |

EP1 is primary because it is the only board × window with enough repeated items
on both sides of a break-free cut to identify **content** effects within a single
platform. EP2 is where the platform-vs-content decomposition is computed (it is
the only place platform variation exists), and it is declared secondary so that
the headline cannot be won by platform variance. The EP1 cut sits inside the
post-2026-11-16 fanqie expansion, so train and test share the same 37-category
regime; the 202 pairs of S4 measure transfer to items first seen in test.

---

## 4. Feature blocks (frozen definitions)

* **C — content, surface** (item-static, from text only, 14 features):
  `n_chars, log_n_chars, n_digits, n_punct, n_latin, frac_cjk, has_q(？),
  has_excl(！), has_quote(“”「」), has_bracket(【】[]), has_comma(，、),
  has_colon(：:), has_space, has_numeral(一二三四五六七八九十百千万亿零两)`.
* **K — cue lexicons, "`cue:` stand-ins"** (8 groups, count + binary each = 16):
  `cue:emo` (emotion/arousal: 震惊 愤怒 崩溃 泪目 破防 窒息 离谱 无语 笑哭 心疼 …),
  `cue:act` (imperative/action: 速看 快看 一定要 千万别 赶紧 记得 收藏 注意 警惕 教你 …),
  `cue:cur` (curiosity gap: 为什么 怎么 到底 真相 原来 竟然 居然 没想到 背后 …),
  `cue:sup` (superlative/first: 最 第一 首次 首个 唯一 历史 顶级 …),
  `cue:conf` (conflict/negation: 不 没 别 拒 怒 怼 反转 争议 回应 …),
  `cue:id` (identity/group: 我们 他们 90后 打工人 女生 男生 年轻人 家长 …),
  `cue:time` (urgency/time: 今天 刚刚 现在 明天 年底 最后 已经 …),
  `cue:num` (digits or 万/亿/秒/年/天/岁/次 patterns).
  These are **hand-written lexicons, not a real Chinese meme extractor**; every
  feature name is prefixed `cue:` so no reader can mistake them for the product's
  meme ids. A real extractor was searched for and is reported in the doc.
* **T — "`tok:` char-bigram tokens"** (binary, dimension fixed by an
  unfitted-on-y rule): the 200 most document-frequent character bigrams among
  items whose text has ≥ 4 characters, keeping bigrams that appear in ≥ 20
  distinct items; ties broken by codepoint. Chinese needs no tokeniser for this.
* **G — "`wg:` word-graph"** (10 features): build the co-occurrence graph over
  the top 300 bigrams (nodes) with an edge when two bigrams co-occur in ≥ 3
  items. Per item: `n_nodes, n_edges, edge/node ratio, sum_degree/total_degree
  ("hub exposure"), max_degree, mean_degree, mean_clustering, max_core,
  mean_idf_weight, graph_density`. Corpus statistics are computed on **train
  items only** and applied to test.
* **P — platform / exposure** (13 + one-hots): `board` one-hot (3), `ln v_t`,
  `rank_t` (median-filled) + `has_rank` flag, meta-category one-hot (top 12 by
  train frequency + `other`), `dow` (0-6), `is_weekend`, and `board × ln v_t`
  interactions (3).
* **F — propagation structure / history** (9): `age_days = t − first_seen`,
  `n_obs_so_far`, `ln(v_t / v_first)`, `prev_r` (previous step's r, 0 + flag when
  absent), `mean_r_so_far`, `frac_pos_so_far`, `secondary/primary` ratio
  (0 + flag when the board has no secondary counter), `is_first_obs`.

**No leakage rules:** `t'−t` never used; corpus statistics (T/G/meta levels)
train-only; standardisation train-only; no target-derived transforms.

---

## 5. Estimators, metrics, CIs

* Linear model on standardised features; **OLS** when `k ≤ 30`, **ridge α = 1.0**
  when `k > 30` (same convention as `memetic_lifecycle.md`). A sensitivity table
  at α ∈ {0.1, 1.0, 10.0} is reported for the wide blocks.
* **R²** = `1 − SSE_test / SST_test`, `SST` against the **train mean** (fixed
  baseline, so a model that cannot beat "predict the train mean" scores ≤ 0).
* **Spearman ρ** between prediction and target on test (rank correlation).
* **CIs:** date-cluster bootstrap, 1,000 draws over test *prediction dates*
  (resample dates with replacement), fixed predictions. 95% percentile interval.
  For paired ΔR² the same draws are used for both models so the difference is
  paired. Seed 20261125.
* Reported per block set: `C`, `C+T`, `C+K+T+G` (text-only full), `P`, `P+F`
  (platform+structure, text-free), `P+F+C+K+T+G` (full).

## 6. Hypotheses and gates (fixed now)

* **H1 (content transports to rate).** Gate: in EP1, `ΔR²(C+K+T+G over intercept)`
  CI lower bound > 0 **and** Spearman CI lower bound > 0. If the gate fails, the
  content-only baseline is declared non-predictive for the rate.
* **H2 (content adds on top of platform).** Gate: `ΔR²(full − (P+F))` CI lower
  bound > 0 in EP2.
* **H3 (platform dominance replicates).** Statistic: `content_share =
  ΔR²(full − (P+F)) / R²(full)` in EP2. The earlier cross-sectional study
  reported 88 % of the explainable variance as platform exposure; this
  pre-registers a one-sided check that `content_share < 0.50`.
* **H4 (rate is learnable at all).** Gate: `R²(P+F)` CI lower > 0 in EP2.
* **S2 gate:** content-only AUC > 0.5 with the bootstrap CI lower bound > 0.5.

All four gates are reported whether or not they pass. No gate is dropped.

## 7. Generation-guidance protocol (fixed now)

* Interface: the content block of the full model is re-expressed as six
  human-actionable knobs — `framing` (question/statement/imperative),
  `emotion`, `action cue`, `length`, `curiosity/superlative`, `concreteness`
  (numeral + specific-noun density) — each defined as the signed linear
  combination of the content-block coefficients that its features load on.
  `timing` is a **platform** knob (board, day-of-week) and is reported from `P`,
  not from text.
* Demo corpus: 50 texts — the 8 git-versioned candidate lines from
  `tools/memetic_demo_highR.py` plus 42 lines rendered offline from the
  project's frame inventory (§ doc); provenance stated per line in the artifact.
* We score all 50 with the EP1 full model and report the predicted-rate
  distribution (mean/sd/p05/p50/p95).
* We then hand-edit 5 of them along the knob directions and report
  before/after predicted rate. **The edit budget is declared: at most 30 % of
  characters changed per edit.**
* **Honesty gate for the demo:** an edit is called *useful* only if
  `|Δpredicted rate| > 1 SE of the test residual` (i.e. it moves the prediction
  by more than the model's own one-item forecast error). Predicted-Δ magnitudes
  are reported as a fraction of the test residual sd either way.

## 8. What would falsify the whole line

If H1 and H2 both fail and `content_share < 0.10` in EP2, then on this data the
propagation rate is a platform/mean-reversion phenomenon and **no** text-level
generation guidance is licensed by the data; the generator interface would then
be documented as a *hypothesis surface*, not a validated tool.

## 9. Deviation policy

Each deviation is appended to §10 with date, reason, and its effect on every
number it touches. The pre-registration hash is recorded in
`doc/v10.1/memetic_data/propagation/prereg.sha256` and repeated in
`memetic_propagation_v2.md`.

---

## 10. Recorded deviations

(none at freeze time)
