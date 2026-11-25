# memetic_lifecycle — pre-registration (frozen before model fitting)

**Status:** FROZEN 2026-11-25, written before any model was fitted on this join.
**Scope:** offline CPU analysis only. No production code, no network, no compile,
no git commit. Data is the local raw archive
`doc/v10.1/memetic_data/raw/modelscope_hotsearch/`.

## 0. What was known before this file was written (honest disclosure)

Already inspected before freezing:

* file/schema inventory, row counts, column names and dtypes;
* date ranges, per-year counts, per-date event counts;
* marginal distributions of `peak`, `lambda`, `half_exp`, `r2_exp`, `n_pts`,
  text length;
* missing-value counts, unique community count, duplicate-key counts;
* the unit/event join coverage (exact vs substring);
* a **timing benchmark** of tokenisation and graph construction on 20k rows;
* the existing `items_features_hashed.json` schema and one record.

**Not** inspected before freezing: any association between any text-derived
feature and any target, any model fit, any R², any rank correlation, any meme
feature, any word-graph feature, any per-stratum target statistic.

## 1. Corpus

Two parquet tables inside `raw/modelscope_hotsearch/` (upstream ModelScope
`xys12356/weibo-hotsearch-decay-corpus`, Apache-2.0):

* **events**: `event_id = "<YYYY-MM-DD>_<topic text>"`; fields `seg, year, cats,
  peak, n_pts, lambda, r2_exp, half_exp`. One row per hot-search event.
* **units**: `unit = "<YYYY-MM-DD>|<sub-unit text>"`; fields `subs, acts, n_acts,
  cid, half, n_word, n_seg`. One row per dated semantic unit; `cid` is the
  chain/community id.

`text` = the part of `event_id` after the first `_`. `date` = the first 10 chars.
Content features are computed with the **existing** `tools/memetic_features.py::item_features()`
(10 structural features `z = [emotion, urgency, identity, action, authority,
causal, dup, novelty, brevity, concreteness]`), unchanged. `dup`/`novelty` are
corpus-relative and are recomputed within the 108,809-event hot-search corpus
(the same rule the earlier pipeline applied within its corpus).

## 2. Split (frozen)

* **TRAIN:** event date `<= 2024-06-30`
* **TEST:** event date `>= 2024-07-01`
* No event crosses the boundary. No test event is used to fit any parameter.
* Label-free structures (corpus-relative `novelty`/`dup`, word graph, meme graph,
  IDF tables, category vocabulary) are built on the full event text corpus, exactly
  as the earlier multi-view protocol did. They never see a target value. This is a
  **transductive representation, not label leakage**; it is reported as a caveat
  and, where cheap, the train-only variant is reported as a sensitivity.

## 3. Targets (frozen)

Primary and secondary, all computed from the fitted whole-life curve
`heat(t) = peak * exp(-lambda * t)`, t in minutes (verified: `half_exp = ln2/lambda`).

| id | target | definition | n |
|---|---|---|---|
| **T1 (primary)** | future peak / volume | `y = log1p(peak)` — the maximum observed hot-search heat of the event over its whole life. The text is fixed at entry; the peak is attained at/after entry. | all events with `peak` present |
| **T2 (secondary)** | late-life level | `L24 = log1p(peak * 2^(-1440/half_exp))` — modelled heat one day after the fitted peak (24h = 1440 min). Requires `half_exp > 0`. | events with `half_exp` present |
| **T3 (exploratory)** | durability | `y = log(half_exp)` — how long the event persists. | events with `half_exp` present |

T2/T3 are *modelled* quantities from the upstream exponential fit (`r2_exp` is
reported as fit quality); they are not independently observed series. Events with
`peak`/`lambda` missing (1,947) and `lambda <= 0` (2,670) are dropped per target,
never imputed.

## 4. Feature blocks (frozen)

All blocks are standardised with **train** mean/std. Zero-variance columns dropped.

| block | k | content |
|---|---|---|
| **C** content-only | 10 | the existing `FEATURE_KEYS` z-vector from `item_features()` |
| **C+** content-plus | 18 | C + `log1p(chars)`, `bigram_n/100`, `has_digit`, `has_hashtag`, `retellability`, `self_contained`, `chars/30`, has-`?` |
| **P** platform-exposure | ~73 | tags (`cats`, pipe-separated; top-64 by train frequency, binary) + calendar (`year`, month sin/cos, weekday one-hot, `is_weekend`, `log1p(events on that date)`; `source` is constant, author popularity does not exist in this corpus) |
| **Pt** tags-only | 64 | `cats` indicators only (P split out so calendar drift is separable) |
| **Pc** calendar-only | 9 | calendar + daily platform volume only |
| **W** word-graph | 13 | the existing `WORD_FEATURES` from `memetic_word_gnn.py` (PPMI graph, min_df=2, window=2, `min_edge_count=1` = the module CLI default used by the recorded run, jieba-0.42.1 tokeniser, hub distance = top-1 % PageRank hubs, i.e. unsupervised) |
| **M1** meme-simple | 10 | cue:/tok: meme ids, **no graph**: 6 cue-share components + meme-set size + weight entropy + max weight + cue mass |
| **M2** meme-graph | 15 | the existing `MEME_FEATURES` from `memetic_meme_gnn.py` (cue:/tok: ids, fuse+IPR floor, pooled meme graph, 15 aggregate features). Outcome-defined seeds are **forced off** (`seed_ids=[]`) so no feature is outcome-seeded. |
| **M1+M2 / W+M2** | — | unions, used only for the Shapley re-examination |

**Baseline (b) "early-window-only" is not constructible from this data and is
reported as N/A, not silently skipped.** The on-disk parquet carries only
whole-life fitted scalars (`peak, lambda, half_exp, r2_exp, n_pts`) — there is no
per-event time series, no 6 h/24 h snapshot, and `n_pts` is a whole-life count
(and would leak the trajectory). No early-window feature can be measured without
new data.

The **unit/chain table is not used as a predictor**: its chain ids are defined
over the whole date span (transductive across the split), and it joins to only a
minority of events. It is verified descriptively.

## 5. Models (frozen)

* Linear models only (this is a low-signal tabular problem; no deep model).
* OLS on train-standardised X for blocks with `k <= 30`; Ridge with fixed
  `alpha = 1.0` for wider blocks (`P`, `Pt`). No hyper-parameter search on test.
* Predictions on TEST use train-fitted coefficients and train standardisation.
* R² = `1 - SSE_test / SST_test(train mean)`; also Spearman ρ(test) and MAE.

## 6. Uncertainty (frozen)

* **Primary CI: date-cluster bootstrap.** Resample the 1,101 dates with
  replacement (all events of a sampled date enter together), 1,000 draws,
  percentile 95 %. Events on one day share platform conditions, so this is the
  conservative interval.
* Secondary: item-level bootstrap, 1,000 draws.
* Models are **not refit** inside the bootstrap (fixed-prediction evaluation
  bootstrap). Δ CIs are paired on the same resamples.
* A statistic is called **real** only when the 95 % CI excludes 0.

## 7. Decision rule (frozen, applied to T1)

Let `Δ_full = R²(C+P+W+M2) - R²(C)` and `Δ_meme = R²(C+P+W+M2) - R²(C+P+W)`.

* **KEEP** — `Δ_full` CI lower > 0 **and** `Δ_meme` CI lower > 0: the memetic
  layer (meme ids) carries transportable predictive information.
* **REOPEN** — `Δ_full` CI lower > 0 **but** `Δ_meme` CI includes 0: something
  beyond content predicts, but the meme layer's contribution is not established
  by temporal data; the "meme 6.3 %" claim must be reopened/re-scoped.
* **REVERT** — `Δ_full` CI includes or falls below 0: no predictive gain over
  content-only; drop the added layers.

Task-4 gate (6 h/24 h early-window extension, frozen): run **only if**
`Δ(C+P+W vs C)` CI lower > 0 **and** within-event timestamps exist. They do not
exist on disk, so the extension is reported as blocked on data independent of the
R² outcome; T2 (24 h late-life level) is the closest permitted substitute.

## 8. Meme "6.3 %" re-examination (frozen)

The recorded claim: pool of 10,814 items / 4 sources / within-source 5-fold CV,
exact 3-view Shapley → meme view +0.0019 R², **6.3 % share, 95 % CI [1.9 %, 13.6 %]**.

Re-examination here uses the **same estimator** (exact Shapley over the 2³ view
subsets of test R²) on the **different population and split** (108,809 hot-search
events, temporal split): views C (structural), W (word-graph), M2 (meme-graph).
Report Shapley R², share, date-cluster bootstrap CI, and the nested
`Δ_meme`. Also report the same decomposition with M1+M2 as the meme view, and
state plainly that a different number here does not by itself refute the pooled
cross-sectional 6.3 % — it measures whether the meme layer transports to a
temporal split of a single genre.

## 9. Per-stratum reporting (frozen)

Single source (`modelscope_hotsearch`), so "per-source" is reported as: per
calendar year, per test half-year, top-10 category tags, and chain-linked vs not.
R² and Spearman per stratum only where `n >= 500`; smaller strata are listed with
`n` and no R².

## 10. Multiple comparisons and honesty

Primary endpoint = T1, `Δ_full`. Everything else is secondary/exploratory and is
labelled as such; no family-wise correction is applied, and the report will not
upgrade an exploratory stratum into the headline.

## 11. Known-before-the-fact limitations

1. Single genre/source; results do not generalise to the 4-source pooled claim.
2. Target is the platform's own heat number: it confounds content pull with
   editorial placement and audience size.
3. Whole-life fitted parameters are not an observed early trajectory; T2/T3
   inherit the upstream exponential fit's error (`r2_exp` is reported).
4. Transductive (label-free) graph/IDF construction on all events.
5. Chinese tokenisation via jieba 0.42.1; char-level cues are lexicon-based.
6. `seg` is a unique row index (108,809 distinct values), **not** a segment
   category — it is never used as a feature.

## 12. Pre-fit correction (recorded 2026-11-25, before any model fit)

The word-graph edge threshold was written as `min_edge_count=2` (the
`build_graph()` function default) in the first draft. The recorded multi-view run
was produced by the **CLI** default, `min_edge_count=1`. To keep the word view
comparable with the recorded numbers the threshold is corrected here, before any
fit, to `min_edge_count=1`. The same value is used for the meme graph. No other
change; the target/feature/split/decision definitions above are unchanged.
