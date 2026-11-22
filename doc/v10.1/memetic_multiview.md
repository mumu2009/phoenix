# Multi-view memetic analysis: raw preservation, word-graph, meme-graph and
the join / share-of-cause decomposition

Generated 2026-11-22T05:11:32Z by `tools/memetic_join_share.py` from local artefacts (`multiview_word.json`, `multiview_meme.json`, `feature_predictiveness.json` and the raw archive manifest).

> **Boundary.** Defensive research only. Everything below is measured on
> public, legally accessible aggregate text (hot-search topics, RSS
> headlines, OpenAlex metadata, Hacker News story titles, Stack Exchange
> question titles). No usernames or user ids are stored, nothing is posted
> or scheduled, and nothing here identifies, scores or targets a person,
> group or campaign. All numbers are associational, not causal.

## 0. What this round changes, in one table

| gap in the earlier round | what was done | where it is reported |
|---|---|---|
| raw text was deleted after feature extraction, so new views could not be built and dead sources could not be re-analysed | raw public text is now kept in a provenance-stamped local archive (`raw/<source>/<sha256>.jsonl.gz` + `raw/manifest.json`) with verify/restore commands | §1 |
| only item-level structural/textual features | word-level co-occurrence graph view (per source + pooled) and meme-level (semantic-unit) graph view | §2, §3 |
| no way to say which kind of information carries the spread signal | item-level join of the three views + exact Shapley share decomposition with bootstrap CIs + per-source shares | §4 |

## 1. Raw preservation (keep the source material, not only the hashes)

The v2 collector deliberately deleted raw downloads. Public endpoints rot
(four sources were already unreachable/gated last round), and hashed
features cannot be re-tokenised when a new view needs the text. The v3
collector therefore writes the raw public text to a local archive and
records provenance for every file: source, licence, URL, `fetched_utc`,
`sha256` of the uncompressed payload, byte counts, record count, plus the
compressed file digest. `<sha256>` is the payload digest, the gzip mtime is
pinned to 0, so re-archiving the same payload is byte-identical.

Commands (default `--keep-raw` = true; `--no-keep-raw` only stops new
archiving and never deletes an existing archive):

```
python tools\memetic_corpus_collect.py                      # collect + archive
python tools\memetic_corpus_collect.py --verify-raw          # digest check
python tools\memetic_corpus_collect.py --restore-raw seen.jsonl
python tools\memetic_raw_archive.py --ls | --verify | --restore --out X
```

**Archive state:** 7 files, 12034 records, 17.61 MB raw / 10.19 MB stored; integrity check `PASS`.

| source | records | raw MB | stored MB | licence (from manifest) | v2 hashed items | matched to raw now |
|---|---|---|---|---|---|---|
| `hackernews_stories` | 1000 | 0.41 | 0.07 | public read-only HN API; user-submitted titles only, no user | 980 | 976 |
| `modelscope_hotsearch` | 6000 | 12.53 | 8.84 | Apache-2.0 (ModelScope dataset xys12356/weibo-hotsearch-deca | 5952 | 5952 |
| `openalex_works` | 2996 | 3.84 | 1.15 | CC0 1.0 (OpenAlex metadata) | 2994 | 5 |
| `rss_news` | 1038 | 0.34 | 0.06 | public RSS headline text; site terms apply; robots.txt parse | 978 | 964 |
| `stackexchange_q` | 1000 | 0.49 | 0.08 | CC BY-SA 4.0 (content); API terms apply | 800 | 800 |

Coverage of the earlier corpus: **8697 of 11704 v2 hashed items** (`item_hash` match) have raw text again; the v2 snapshot remains in `memetic_data/v2_hashed_snapshot/` and its unmatched items keep their hashed features. Re-collection is a new snapshot: random/API sampling is not byte-reproducible across rounds, so counts differ from v2 (this round collected 6000 hot-search rows, 5839 of them outcome-bearing in the join).

Corpus version note: v3 collected **12034 records** over five sources; **11906 unique texts** remain after collapsing exact duplicate hashes, and **10814 outcome-bearing items** survive the three-view join. OpenAlex is drawn with a random `sample=` parameter per request, so only 5 of its 2,994 v2 items were re-drawn - its v2 hashed features remain the record for those items, and the archive covers a fresh OpenAlex sample.

Sources that could not be (re)reached this round are recorded in
`corpus_manifest.json` (`skipped_or_failed_probes`,
`unavailable_this_round`) and are **never** bypassed: the collector records
the HTTP status / robots decision and moves on. The archive only contains
what was legally fetchable; unreachable material is documented, not faked.

Probes with a non-success status this round: `weibo_hot_search_page` (432), `weibo_robots` (432), `zhihu_hot_api` (401), `x_twitter` (URLError: <urlopen error timed out>), `wikipedia_zh_api` (URLError: <urlopen error timed out>).

## 2. Word-level graph view (lexical neighbourhood)

Tokenisation: **jieba** (0.42.1); vocabulary = tokens with document frequency >= 2; edges = within-item co-occurrence within a window of 2, PPMI weighted, raw count >= 1; communities = strong-tie components with the resolution q chosen per graph by maximum weighted modularity (reported below, grid 0.5-0.95).

| graph | nodes | edges | communities | q | modularity | giant community share | mean weighted degree | hub words reachable |
|---|---|---|---|---|---|---|---|---|
| `modelscope_hotsearch` | 4238 | 22464 | 1959 | 0.9 | 0.188 | 0.019 | 46.08 | 1.00 |
| `hackernews_stories` | 1025 | 4671 | 563 | 0.9 | 0.186 | 0.039 | 30.78 | 1.00 |
| `stackexchange_q` | 963 | 6416 | 383 | 0.9 | 0.124 | 0.400 | 37.51 | 1.00 |
| `openalex_works` | 16486 | 284238 | 5324 | 0.95 | 0.029 | 0.633 | 134.75 | 1.00 |
| `pooled` | 22005 | 341173 | 8386 | 0.95 | 0.058 | 0.541 | 130.28 | 1.00 |

Per-item graph features, pooled within-source associations with the same spread proxies (item-level and source-cluster bootstrap CIs):

| feature | Pearson r | 95% CI (item) | 95% CI (source cluster) | Spearman |
|---|---|---|---|---|
| `w_deg_mean` | -0.004 | [-0.020, +0.015] | [-0.073, +0.048] | -0.001 |
| `w_deg_max` | -0.032 | [-0.050, -0.012] | [-0.123, +0.022] | -0.034 |
| `w_pr_mean` | -0.025 | [-0.043, -0.005] | [-0.116, +0.049] | -0.011 |
| `w_pr_max` | -0.055 | [-0.075, -0.034] | [-0.161, +0.015] | -0.038 |
| `w_comm_entropy` | +0.046 | [+0.027, +0.067] | [-0.049, +0.157] | +0.045 |
| `w_comm_top_share` | +0.006 | [-0.012, +0.025] | [-0.071, +0.049] | -0.001 |
| `w_bridge_mean` | +0.021 | [+0.003, +0.039] | [-0.045, +0.078] | +0.016 |
| `w_bridge_max` | -0.004 | [-0.021, +0.014] | [-0.075, +0.042] | -0.022 |
| `w_cluster_mean` | +0.027 | [+0.009, +0.046] | [-0.061, +0.114] | +0.019 |
| `w_hubdist_mean` | +0.054 | [+0.034, +0.075] | [-0.015, +0.152] | +0.033 |
| `w_hubdist_min` | +0.043 | [+0.017, +0.071] | [-0.003, +0.110] | +0.012 |
| `w_hubdist_unreach` | -0.009 | [-0.026, +0.011] | [-0.026, +0.021] | +0.021 |
| `w_tok_cov` | +0.083 | [+0.066, +0.101] | [+0.044, +0.185] | +0.072 |

`n/a` in the per-source table means the feature has zero within-source variance for that source (e.g. every word reaches a hub word in OpenAlex and Stack Exchange), so the correlation is undefined.

Per-source r (this is where the user's "different proportions per genre" hypothesis becomes visible):

| source | n | `w_deg_mean` | `w_deg_max` | `w_pr_mean` | `w_pr_max` | `w_comm_entropy` | `w_comm_top_share` | `w_bridge_mean` | `w_bridge_max` | `w_cluster_mean` | `w_hubdist_mean` | `w_hubdist_min` | `w_hubdist_unreach` | `w_tok_cov` |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `hackernews_stories` | 980 | -0.062 | -0.083 | -0.083 | -0.112 | -0.096 | +0.088 | -0.082 | -0.062 | +0.023 | +0.085 | +0.122 | +0.004 | +0.040 |
| `modelscope_hotsearch` | 5839 | +0.023 | +0.010 | +0.014 | -0.004 | -0.005 | +0.015 | +0.030 | +0.023 | -0.004 | +0.009 | +0.021 | -0.014 | +0.052 |
| `openalex_works` | 2995 | -0.070 | -0.124 | -0.126 | -0.176 | +0.166 | +0.012 | -0.004 | -0.066 | +0.135 | +0.169 | +0.092 | n/a | +0.092 |
| `stackexchange_q` | 1000 | +0.095 | +0.053 | +0.111 | +0.065 | +0.119 | -0.148 | +0.144 | +0.079 | -0.107 | -0.053 | -0.044 | n/a | +0.281 |

**Path length to high-propagation terms** (the feature the user asked for). Its seeds are the words of top-decile-outcome items *in the same items the correlation is computed on*, so this table is **descriptive and circular for prediction** - it says where high-propagation items sit in the graph, not that graph distance causes spread. It is therefore excluded from the join; the predictive analogue is `w_hubdist_*` (unsupervised top-1% PageRank hubs) in the table above.

| descriptive feature | Pearson r | 95% CI (item) | 95% CI (source cluster) |
|---|---|---|---|
| `w_hotdist_mean` | -0.347 | [-0.367, -0.330] | [-0.474, -0.268] |
| `w_hotdist_min` | -0.076 | [-0.100, -0.058] | [-0.118, -0.016] |
| `w_hotdist_unreach` | -0.011 | [-0.026, +0.005] | [-0.026, +0.020] |

Reading it honestly: high-propagation items sit closer to their own genre's hot vocabulary (`w_hotdist_mean` r = -0.347) - i.e. they reuse the words that already dominate that platform's high-attention items. That is a description of lexical conventionality, not a lever.

Cross-view overlap with the structural view: mean |r| = **0.064** over 130 feature pairs; strongest pairs: `brevity`~`w_comm_entropy` r=-0.42, `brevity`~`w_pr_max` r=-0.33, `brevity`~`w_deg_max` r=-0.32, `brevity`~`w_bridge_max` r=-0.25. The word view is therefore **not** a re-encoding of the structural features.

### 2.1 Audit trail: three corrections made while building this view

These are reported rather than silently fixed, because each one changed a
headline number.

1. **Outcome-derived seed leakage (fixed).** A first pass defined the
   "high-propagation seed words" as the words of top-decile-outcome items
   and then correlated the item's distance to those words with its outcome.
   That is circular, and it scored the word view at **held-out R2 0.186** -
   an order of magnitude above every other view. Replacing the outcome-defined
   seeds with unsupervised top-1% PageRank hub distances drops the word view
   to **R2 0.0231**, which is the honest number used in the join. The outcome-defined distance is kept only as the labelled descriptive table above; the earliest archived first-pass run (sparse graph, same leaky seed definition) is `multiview_word_preleakfix_mincount2.json`.
2. **Graph sparsity (fixed).** With `--min-edge-count 2` the headline-source
   graphs were almost empty (hot-search: 4,252 nodes but only 1,635 edges),
   so distances were dominated by "no path" rather than structure. Default
   is now `--min-edge-count 1` (every observed co-occurrence; PPMI still
   discounts chance). The sparse run is archived as
   `multiview_word_preleakfix_mincount2.json` / `multiview_meme_mincount2.json`.
3. **Community resolution (fixed).** At the median PPMI threshold the graphs had one giant component (hot-search: 99.2 percent of nodes; modularity ~ 0), which makes community features meaningless. The resolution q is now chosen per graph from {0.5,0.7,0.8,0.9,0.95} by maximum weighted modularity and reported in the table above. For scholarly abstracts the best modularity is still low (0.029), so their community features are reported as weak rather than dressed up.

Community features are the **least stable** part of this view: between the median-q run and the modularity-selected run, `w_comm_entropy` moves from -0.038 to +0.046 and `w_bridge_mean` from -0.072 to +0.021 (sign flips). We therefore treat community/bridge coefficients as **not established**; the stable word-view signals are `w_tok_cov` (+0.083), `w_hubdist_mean` (+0.054) and `w_pr_max` (-0.055), whose CIs change little across the two runs and exclude zero on the item bootstrap.

## 3. Meme-level graph view (semantic-unit / motive layer)

Reuse of the project's own meme layer (never a new invention): a frame is a weighted meme set (`memetic_frame.hpp`), fusion is union-in-meme-space with same-id max weight, the IPR floor `1/(IPR+sqrt(IPR))` is taken from `memetic_existence.hpp:280-289`, and hub damping uses PPMI/IDF - **not** `wsum/(1+degree)`, which P1 measured to *amplify* hubs (`gnn_port_experiments.md` §1.4).

Extractors used offline on aggregate text: `cue:<emotion|urgency|identity|action|authority|causal>` from the existing cue lexicons (motive families) and `tok:<word>` TF-IDF top-6 content words (lexical memes). Meme graph: 8216 meme nodes, 39818 edges, 4210 communities, modularity 0.173.

| feature | Pearson r | 95% CI (item) | 95% CI (source cluster) | Spearman |
|---|---|---|---|---|
| `m_deg_mean` | +0.051 | [+0.032, +0.070] | [+0.009, +0.100] | +0.061 |
| `m_deg_max` | +0.047 | [+0.029, +0.067] | [-0.006, +0.104] | +0.045 |
| `m_pr_mean` | +0.042 | [+0.023, +0.061] | [+0.001, +0.082] | +0.049 |
| `m_pr_max` | +0.039 | [+0.019, +0.058] | [-0.017, +0.092] | +0.038 |
| `m_hubdist_mean` | -0.034 | [-0.052, -0.015] | [-0.078, +0.008] | -0.034 |
| `m_hubdist_min` | -0.035 | [-0.054, -0.016] | [-0.090, +0.022] | -0.031 |
| `m_comm_entropy` | +0.008 | [-0.009, +0.027] | [-0.024, +0.038] | +0.018 |
| `m_comm_top_share` | -0.020 | [-0.039, -0.002] | [-0.077, +0.025] | -0.017 |
| `m_bridge_mean` | +0.021 | [+0.002, +0.039] | [-0.021, +0.065] | +0.020 |
| `m_diffpot_mean` | +0.036 | [+0.018, +0.055] | [-0.000, +0.072] | +0.048 |
| `m_diffpot_max` | +0.030 | [+0.011, +0.050] | [-0.022, +0.076] | +0.038 |
| `m_set_size` | +0.031 | [+0.012, +0.049] | [-0.028, +0.113] | +0.019 |
| `m_hub_share` | +0.022 | [+0.004, +0.042] | [-0.018, +0.042] | +0.021 |
| `m_weight_entropy` | +0.033 | [+0.015, +0.052] | [-0.010, +0.091] | +0.023 |
| `m_cue_share` | -0.044 | [-0.062, -0.026] | [-0.111, -0.001] | -0.034 |

Per-source r:

| source | n | `m_deg_mean` | `m_deg_max` | `m_pr_mean` | `m_pr_max` | `m_hubdist_mean` | `m_hubdist_min` | `m_comm_entropy` | `m_comm_top_share` | `m_bridge_mean` | `m_diffpot_mean` | `m_diffpot_max` | `m_set_size` | `m_hub_share` | `m_weight_entropy` | `m_cue_share` |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `hackernews_stories` | 980 | -0.020 | -0.028 | -0.027 | -0.041 | +0.017 | +0.037 | -0.046 | +0.031 | -0.010 | -0.022 | -0.044 | -0.042 | -0.016 | -0.001 | -0.045 |
| `modelscope_hotsearch` | 5839 | +0.032 | +0.024 | +0.029 | +0.018 | -0.017 | -0.016 | +0.001 | +0.011 | +0.034 | +0.025 | +0.014 | -0.009 | +0.028 | +0.003 | -0.009 |
| `openalex_works` | 2995 | +0.091 | +0.112 | +0.065 | +0.101 | -0.086 | -0.104 | +0.025 | -0.084 | -0.019 | +0.056 | +0.086 | +0.135 | +0.029 | +0.100 | -0.120 |
| `stackexchange_q` | 1000 | +0.116 | +0.064 | +0.112 | +0.048 | -0.028 | -0.015 | +0.056 | -0.063 | +0.095 | +0.099 | +0.034 | +0.018 | +0.007 | +0.043 | -0.019 |

Caveat on this layer: the highest-diffusion memes are domain-generic frequent content words (`tok:quot`, `tok:吗`, `tok:女子`), so the meme graph is a coarse semantic-neighbourhood map, not a fine motive taxonomy. The only motive-specific column is `m_cue_share` (the six cue families), and its association is **negative** (pooled r = -0.044, source-cluster CI excludes zero) - the same direction as the structural cue result, i.e. amplification-cue wording is not positively selected at headline level. Meme degree/PageRank are positive but tiny (+0.05): items made of common, well-connected words spread slightly more, a lexical-conventionality effect rather than evidence about memes as motives.

Highest diffusion-potential memes in the pooled graph (aggregate vocabulary only - this is not an account, author or audience inference):

| meme | weighted degree | participation | hops to hub | diffusion potential (norm.) |
|---|---|---|---|---|
| `tok:女子` | 339.1 | 0.990 | 0 | 1.0000 |
| `tok:元` | 310.5 | 0.987 | 0 | 0.9122 |
| `tok:男子` | 304.4 | 0.989 | 0 | 0.8694 |
| `tok:岁` | 295.4 | 0.988 | 0 | 0.8414 |
| `tok:回应` | 286.3 | 0.988 | 0 | 0.8389 |
| `tok:日本` | 288.9 | 0.987 | 0 | 0.8324 |
| `tok:买` | 280.1 | 0.985 | 0 | 0.8112 |
| `tok:特朗普` | 279.5 | 0.987 | 0 | 0.8019 |
| `tok:韩国` | 275.5 | 0.986 | 0 | 0.7902 |
| `tok:vs` | 269.7 | 0.985 | 0 | 0.7832 |
| `tok:what` | 286.9 | 0.988 | 0 | 0.7760 |
| `tok:新` | 257.9 | 0.979 | 0 | 0.7543 |

Meme view vs word view: mean |r| = **0.224** over 195 pairs - the two graph views overlap but are not duplicates; strongest: `m_bridge_mean`~`w_bridge_mean` r=+0.62, `m_bridge_mean`~`w_deg_mean` r=+0.62, `m_bridge_mean`~`w_bridge_max` r=+0.60.

## 4. JOIN and share-of-cause decomposition

Join key: `item_hash` (sha256 of the normalised text). All three views are measured on the same items; the join keeps only items present in all three:

| source | structural (outcome-bearing) | present in all three views |
|---|---|---|
| `hackernews_stories` | 980 | 980 |
| `modelscope_hotsearch` | 5839 | 5839 |
| `openalex_works` | 2995 | 2995 |
| `stackexchange_q` | 1000 | 1000 |
| **total** | **10814** | **10814** |

Held-out model comparison (5-fold CV stratified within source, identical folds for every subset; y and all blocks standardised within source):

| views used | held-out R2 | held-out MAE |
|---|---|---|
| intercept only | -0.0001 | +0.7182 |
| structural | +0.0136 | +0.7087 |
| word_graph | +0.0231 | +0.7056 |
| meme_graph | +0.0024 | +0.7154 |
| structural + word_graph | +0.0288 | +0.7012 |
| structural + meme_graph | +0.0144 | +0.7079 |
| word_graph + meme_graph | +0.0264 | +0.7039 |
| structural + word_graph + meme_graph | +0.0299 | +0.7008 |

**Held-out R2 delta, full join vs best single view (word_graph): +0.0068** (bootstrap 95% CI [+0.0037, +0.0169], 200 resamples).

Verdict: the join **does** add held-out predictive power - the CI of the delta is above zero, so the three views carry partly different information about the spread proxy.

### Exact Shapley share of the held-out R2

| view | Shapley R2 | share of total | 95% bootstrap CI (share) |
|---|---|---|---|
| structural | +0.0087 | 28.9% | [14.6%, 44.3%] |
| word_graph | +0.0194 | 64.8% | [46.8%, 77.2%] |
| meme_graph | +0.0019 | 6.3% | [1.9%, 13.6%] |

Shapley values are exact over the 2^3 view subsets; the CI resamples items within source (200 draws). Shares are Shapley R2 divided by the sum, so they only mean "share of the measurably predictable variance", not "share of the real cause".

### Partial-R2 decomposition (in-sample, for comparison)

| block removed | partial R2 of that block | R2 without it |
|---|---|---|
| structural | +0.0068 | +0.0340 |
| word_graph | +0.0195 | +0.0215 |
| meme_graph | +0.0034 | +0.0374 |

### Stacked view weights (out-of-fold predictions)

| view | OOF prediction r with y | stacked coefficient | positive share |
|---|---|---|---|
| structural | +0.1179 | +0.6008 | 36.5% |
| word_graph | +0.1519 | +0.8410 | 51.1% |
| meme_graph | +0.0511 | +0.2038 | 12.4% |

Pairwise correlation of the views' out-of-fold predictions: `structural~word_graph` r=+0.255, `structural~meme_graph` r=+0.235, `word_graph~meme_graph` r=+0.141.

### Per-source shares (the user hypothesis: genres differ)

| source | n | best single view | join R2 | delta vs best single |
|---|---|---|---|---|
| `hackernews_stories` | 980 | structural | -0.0095 | -0.0248 |
| `modelscope_hotsearch` | 5839 | word_graph | +0.0002 | -0.0046 |
| `openalex_works` | 2995 | structural | +0.1642 | +0.0115 |
| `stackexchange_q` | 1000 | word_graph | +0.1028 | -0.0074 |

| source | Shapley total R2 | structural | word | meme | shares (only when the total is large enough to divide) |
|---|---|---|---|---|---|
| `hackernews_stories` | -0.0048 | +0.0156 | -0.0011 | -0.0193 | **unstable** (Shapley total R2 = -0.0048 is too close to zero to divide) |
| `modelscope_hotsearch` | +0.0004 | -0.0004 | +0.0029 | -0.0020 | **unstable** (Shapley total R2 = +0.0004 is too close to zero to divide) |
| `openalex_works` | +0.1645 | +0.1070 | +0.0527 | +0.0047 | S 65.1% / W 32.0% / M 2.9% |
| `stackexchange_q` | +0.1048 | +0.0072 | +0.0986 | -0.0010 | S 6.9% / W 94.1% / M -0.9% |

Per-source share CIs (bootstrap within source; only where stable):

| source | structural | word | meme |
|---|---|---|---|
| `hackernews_stories` | unstable | unstable | unstable |
| `modelscope_hotsearch` | unstable | unstable | unstable |
| `openalex_works` | [45.2%, 79.4%] | [17.4%, 51.0%] | [0.0%, 7.0%] |
| `stackexchange_q` | [-54.4%, 27.7%] | [60.8%, 149.5%] | [-14.0%, 26.1%] |

Per-source shares are stable only for: `openalex_works`, `stackexchange_q`. Elsewhere the total Shapley R2 is at or below zero, i.e. the per-genre model does not beat the intercept and a share is not defined. This is the honest answer to the genre hypothesis at this sample size: the **pooled** decomposition is resolvable, per-genre shares mostly are not.

Where it IS resolvable the shares are strongly genre-dependent - the user's hypothesis partially supported:
- `openalex_works` (n=2995, outcome = age-normalised citations): structural 65.1%, word 32.0%, meme 2.9%.
- `stackexchange_q` (n=1000, outcome = page views): structural 6.9%, word 94.1%, meme -0.9%.

So scholarly abstracts are dominated by **structural text conventionality** (long, conventional abstracts with a familiar vocabulary accrue citations), while Q&A titles are dominated by **word-graph position** (the title's words sit in the busy part of the programming vocabulary). Caveat: genre and outcome process are confounded here - citations accumulate over years, page views accrue in days - so this is a hypothesis about genre, not an estimate of a genre effect.

A negative Shapley value (Stack Exchange meme layer) is legitimate: with out-of-fold R2 a block can be worse than noise; it is reported, not clipped.

Sensitivity - substituting the **pooled** word graph for the per-source word graph: join R2 = +0.0303, shares structural 28.8% / word 66.6% / meme 4.6%. The choice of per-source vs pooled graph does not drive the conclusion.

## 5. What this changes for the high-R demo

The join adds measurable held-out power (delta +0.0068, CI [+0.0037, +0.0169]), so the word/meme views carry information the structural index lacks - the structural view is **not** the whole signal. For the demo this means:

1. **The number does not change.** The demo's R = 0.7699 (CI [0.7299, 0.8195], 98.2nd percentile of the v2 structural distribution) is a **structural-view index** fitted on the v2 short-text calibration set. Nothing in the multi-view analysis invalidates it; it stays sub-critical (R < 1), and it must now be labelled as one view's index.
2. **The claim narrows.** Pooled, the structural view carries ~28.9% of the predictable variance (Shapley R2 +0.0087), the word view ~64.8% and the meme view ~6.3%. The demo's 'brevity + concrete anchor' mechanism is real *within the structural view*, but it is not the main carrier of the proxy signal, so the demo must not imply that its feature list is the mechanism of spread.
3. **No multi-view demo this round.** Re-scoring the 9-character line in the graph views would require persisting the per-source vocabularies and node-metric tables as a scoring bundle (only item-level features were written); the line is also below the point where a word graph is meaningful (too few token pairs). The honest next step is a multi-view index calibrated on the same short-text genre, reported alongside - not instead of - the structural R.

## 6. Limitations (honest)

1. **Graph construction leakage (bounded, not eliminated).** Word/meme graph features are computed on the same items whose outcomes are analysed, and the vocabulary/IDF tables are built from all items; the 5-fold CV splits items but not those tables. The word view's R2 should therefore be read as an optimistic upper bound for a truly out-of-sample corpus. The one severe leak found during this round (outcome-defined seeds) was removed and is documented in §2.1.
2. **Proxy outcomes differ per platform** (display heat, upvotes, page views, age-normalised citations). R2 levels are tiny and are only comparable within this corpus.
3. **Meme ids are content keys** (`cue:*`, `tok:*`), a lightweight stand-in for the KVMStore ids of the product extractor; the contract (weighted meme set, union fusion, IPR floor) is reused, the id space is not.
4. **Sampled clustering** estimates local clustering from up to 20 neighbours per node for tractability; bridge-ness (participation) is exact.
5. **No causality.** A join share says which measured view explains predictable variance in a cross-section; it cannot say which motive *causes* sharing. The per-source differences are hypotheses for future pre-registered work, not findings about any audience.
6. **Raw archive is a snapshot.** Endpoints (and their licences/robots rules) change; the archive records what was legally fetchable at `fetched_utc` and never claims completeness.

## 7. Reproduce

```
runtime_store\intent_train_venv\Scripts\python.exe tools\memetic_corpus_collect.py
runtime_store\venv_lve_cpu\Scripts\python.exe tools\memetic_corpus_collect.py --verify-raw
runtime_store\venv_lve_cpu\Scripts\python.exe tools\memetic_word_gnn.py
runtime_store\venv_lve_cpu\Scripts\python.exe tools\memetic_meme_gnn.py
runtime_store\venv_lve_cpu\Scripts\python.exe tools\memetic_join_share.py --out-doc
runtime_store\venv_lve_cpu\Scripts\python.exe tools\memetic_join_share.py --selftest
runtime_store\venv_lve_cpu\Scripts\python.exe tools\memetic_word_gnn.py --selftest-no-network
runtime_store\venv_lve_cpu\Scripts\python.exe tools\memetic_meme_gnn.py --selftest-no-network
```

Artefacts: `multiview_word.json`, `multiview_word_items.json`, `multiview_meme.json`, `multiview_meme_items.json`, `multiview_join.json`, `raw/manifest.json` (provenance + digests), `corpus_manifest.json` (`version 3.0`, `raw_archive` block), and the audit snapshots `multiview_word_preleakfix_mincount2.json` / `multiview_meme_mincount2.json`.

Tools (all `doc`/`tools`/`data` only - no product build, no production process, no git commit): `tools/memetic_corpus_collect.py` (v3, raw archive + `--verify-raw` / `--restore-raw`), `tools/memetic_raw_archive.py` (archive/verify/restore), `tools/memetic_word_gnn.py`, `tools/memetic_meme_gnn.py`, `tools/memetic_join_share.py`, `tools/memetic_multiview_common.py` (shared stats), and the unchanged `tools/memetic_features.py` / `tools/memetic_pattern_mining.py`.

