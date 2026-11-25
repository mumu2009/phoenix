# v10.1 Defensive memetics — attack-pattern survey (defence only)

Status: first written 2026-11-21 20:0x +08:00; **revised 2026-11-22** with the
expanded five-source corpus and a fitted (held-out validated) feature→R model.
Literature verified via Crossref DOI metadata (each DOI below is a real,
resolvable record). This document **characterises** spread mechanisms so the
system can **detect and prebunk** them. It deliberately contains no operational
playbook: no target lists, no audience selection, no posting guidance.

> **Boundary.** Defensive research only. It is not a tool for targeting real people,
> groups, or campaigns. Everything here is about *detecting patterns in public
> aggregate text and defusing them with counter-content*, never about producing or
> amplifying them.

Machine-readable companions:
- corpus + features: `doc/v10.1/memetic_data/latest/` (`corpus_manifest.json`,
  `aggregate_features.json`, `items_features_hashed.json`,
  `feature_model.json`, `feature_predictiveness.json`,
  `feature_predictiveness.md`, `harmless_demo.json`, `harmless_demo_highR.json`)
- preserved raw public text + provenance: `doc/v10.1/memetic_data/raw/`
  (`<source>/<sha256>.jsonl.gz` + `raw/manifest.json`; verify/restore via
  `tools/memetic_corpus_collect.py --verify-raw` / `--restore-raw`)
- multi-view analysis (word graph, meme graph, three-view join + share
  decomposition): `doc/v10.1/memetic_multiview.md`; artefacts
  `multiview_word.json`, `multiview_meme.json`, `multiview_join.json`
- collection tool: `tools/memetic_corpus_collect.py` (v3, GET-only, five public
  sources, robots/ToS status recorded per source, raw archive on by default)
- feature/model library: `tools/memetic_features.py` (v2, bilingual cues +
  structural features)
- mining/fitting tool: `tools/memetic_pattern_mining.py`
- multi-view tools: `tools/memetic_word_gnn.py`, `tools/memetic_meme_gnn.py`,
  `tools/memetic_join_share.py`, `tools/memetic_raw_archive.py`,
  `tools/memetic_multiview_common.py`
- harmless internal demos: `doc/v10.1/memetic_harmless_demo.md` (baseline),
  `doc/v10.1/memetic_demo_highR.md` (designed high-but-sub-critical),
  `tools/memetic_demo_analysis.py`, `tools/memetic_demo_highR.py`

---

## 1. Method and citation policy

Patterns below are synthesised from (a) the project's verified memetics library
(`doc/v10.1/paper_library.json`, domain `memetics_cultural_evolution`, 28 entries),
(b) peer-reviewed social/communication psychology fetched and verified via
Crossref DOI lookups (see §8), and (c) the **measured feature vocabulary** of our
own public aggregate corpus (`tools/memetic_features.py`: emotion / urgency /
identity / action / authority / causal cue densities, structural-template
SimHash, novelty, brevity, concreteness). Each pattern is expressed in the same
measurable vocabulary the detector uses, so the survey is executable rather than
rhetorical - and §4 reports which parts of that vocabulary actually carry a
measurable association with spread, including the parts that do not.

Project theory anchor: memes as replicators with fidelity/selection/branching
(Dawkins 1976; Sperber 1996; Shifman 2013), quasispecies/error-threshold framing
(Eigen 1971; Bull, Meyers & Lachmann 2005), Price-equation selection
(Price 1970; El Mouden et al. 2014), and cultural-transmission experiments
(Centola 2010; Claidière et al. 2014).

---

## 2. Attack-pattern table (defensive characterisation)

Legend for "measurable features": `e`=emotion-density, `u`=urgency, `g`=identity/in-group,
`a`=call-to-action, `h`=authority, `c`=simple-causal, `d`=structural-template duplication
(SimHash), `n`=novelty, `b`=brevity, `k`=concreteness, `B`=burstiness, `λ`=decay rate,
`chain`=event-unit chaining. All are computed by `tools/memetic_features.py`; none
requires user-level data.

| # | Pattern | Mechanism (why it spreads) | Measurable features | How our defence detects it |
|---|---|---|---|---|
| 1 | **Emotional hijack** | High-arousal emotion (anger/fear/awe) raises sharing and lowers verification | high `e`, exclamation/question density, short chars, high `B` | cue-density flag; emotion-weighted rank spike; cross-check with `λ` fast decay (short burst) |
| 2 | **Identity signalling** | Sharing signals who "we" are; identity-consistent content gets in-group approval | high `g` (we/家人们/同胞), first-person plural, group nouns | identity-framing flag; meme-graph neighbourhoods dominated by identity memes; analyst review (context, not targeting) |
| 3 | **In-group/out-group framing** | Boundary + blame makes the meme socially diagnostic ("us vs them") | high `g` + `e` + enemy/othering terms; template "X vs Y" | flag when `g`+`e` both high; detect boundary-slogan templates via SimHash clusters |
| 4 | **Novelty + repetition** | Novel claims spread farther (novelty premium); repetition creates illusory truth | `n` low (rare template) first, then rising `d`; repeated n-grams | temporal `d`-growth tracking; prebunk with "repeated ≠ true". **Measured caveat: our corpus does not show a novelty premium at headline granularity (§4), so `n` is not used as a positive weight.** |
| 5 | **Authority cues** | Expert/official attribution shortcuts verification | high `h` (专家/官方/研究/通报), citation-like tokens, no source URL | authority-claim detector; verify-source heuristic; flag unattributed authority claims |
| 6 | **Urgency / scarcity cues** | "act now / don't miss" compresses deliberation time; FOMO | high `u` (紧急/速看/马上/限时), countdown/date tokens | urgency flag; if `u` high + `a` high → escalate to analyst; counter with "no deadline" framing. **Measured caveat: `u` correlates *negatively* with cumulative attention in our data - urgent items are short bursts (§4).** |
| 7 | **Simple causal stories** | Narrative transportation makes causal chains feel sufficient; complex truth loses to clean story | high `c` (因为/所以/导致/真相), short causal chain, few hedges | causal-story template match; flag when `c` high and `h`/evidence low; inoculation: show the omitted variables |
| 8 | **Tribal hashtags** | Hashtags form ad-hoc publics; a tag becomes a coordination device and identity badge | hashtag presence (`#…#`), tag co-occurrence clusters, tag-level `B`/`λ` | tag-graph clustering; hub damping on high-degree tags; typical-set floor to avoid one tag monopolising |
| 9 | **Engagement-bait structure** | Curiosity-gap / listicle / "you won't believe" templates lower the cost of a click/share | template family (SimHash) of bait forms; second-person address; question headlines | SimHash corpus of bait templates (public aggregate); flag matches; report template family, not the author |
| 10 | **Rage-bait / moral outrage** | Outrage is high-arousal and identity-rewarding; moral language increases engagement | high `e` + moral/justice terms + `g`; `e`/`B` coupling | emotion+identity+outrage lexicon; flag sustained outrage clusters; prebunk by naming the technique |
| 11 | **Social-proof cascade** | "everyone is sharing" signals safety; rank/volume used as evidence | rank trajectory, repetition count, `B`, chain participation; few `h`/`c` | rank/burstiness detector (early spike); cross-source replication ratio; do not treat popularity as truth |
| 12 | **Template remixing (meme formats)** | A reusable format ("copypasta"/image template) carries many payloads at low cost | high `d` (structural template reuse), template groups, cross-topic payload swap | SimHash near-duplicate clustering (Charikar 2002); track template families across topics; hub damping on template nodes |

**Detection is intentionally aggregate + content-level.** The system flags *patterns and
template families* for human review; it does not identify, score, or target individuals.

---

## 3. Corpus v2 (2026-11-22): five public source types, 11,834 items

All sources are public, legally accessible and licence-recorded; per-source URLs,
byte counts, sha256 digests, robots/ToS status and fetch timestamps live in
`memetic_data/latest/corpus_manifest.json`. Since the **v3** collection the raw
public text is also **kept** in a local, provenance-stamped archive
(`memetic_data/raw/<source>/<sha256>.jsonl.gz` + `raw/manifest.json`, source,
licence, url, fetched_utc, sha256, bytes) precisely because public endpoints can
go unreachable again and later views need the actual text; `--verify-raw` checks
digests and `--restore-raw` re-materialises the corpus offline. The per-item
hashed feature file remains text-free (`items_features_hashed.json`; verified no
CJK string), and no usernames/user ids are archived.

The numbers in this section are the **v2** snapshot (11,834 items); the v3
re-collection produced 12,034 records / 11,906 unique texts and is analysed in
`doc/v10.1/memetic_multiview.md`. `memetic_data/v2_hashed_snapshot/` keeps the v2
hashed corpus so this document stays reproducible.

| source id | type | licence / access | n | measured note |
|---|---|---|---|---|
| `modelscope_hotsearch` | aggregate social hot-search trend + decay tables | Apache-2.0 (ModelScope dataset) | 6,000 (from 108,809 lifecycle rows / 49,156 unit-chain rows) | rank/decay/cats per event; no posts, no user ids |
| `rss_news` | public RSS news headlines | public feeds, robots.txt parsed before each fetch (13 feeds, all allowed) | 1,038 | Xinhua / People's Daily / China News / Solidot / SSPAI |
| `openalex_works` | scholarly metadata: title + abstract + citation series | CC0 1.0 (OpenAlex metadata) | 2,996 | per-year citation series; API cost $0.014 |
| `hackernews_stories` | tech link-aggregator story titles | public read-only API (official HN API mirror) | 1,000 | points = measured community attention |
| `stackexchange_q` | Q&A question titles | CC BY-SA 4.0 content; public API terms | 800 | page views + score, natural variance via week windows |

**Before → after (the earlier round's insufficiency):** v1 corpus was
**2,630 items over 2 source types** (2,200 hot-search + 430 RSS), which made the
transmission proxy essentially a single-platform artefact and left the feature
weights hand-set. v2 is **11,834 items over 5 source types**, and the weights are
fitted with held-out validation (§5).

Measured aggregates (all in `aggregate_features.json`):

| metric | value |
|---|---|
| structural-template replication ratio (hot-search sample) | **0.0140** (near-dup groups; max group 8) |
| structural-template replication ratio (RSS headlines) | **0.1252** (news wording is the most templated of the five sources) |
| structural-template replication ratio (OpenAlex / HN / SE) | 0.0030 / 0.0370 / 0.0025 |
| mean novelty index (0..1, distance to nearest item) | 0.512 / 0.495 / 0.513 / 0.484 / 0.497 (hot-search / RSS / OA / HN / SE) |
| burstiness `B` of daily hot-search counts (full corpus) | **-0.734** (regular daily rhythm; mean 98.8/day) |
| burstiness `B` of publish intervals (RSS, mixed feeds) | 0.540 |
| hot-search half-life minutes (p10/p50/p75/p90) | **51.3 / 116.5 / 176.5 / 280.3** (n=5,720 with a fitted half-life) |
| attention survival per 60-min generation (median / mean / p75 / p90) | **0.6998 / 0.6691 / 0.7900 / 0.8621** (n=5,720) |
| chain/branching proxy `R0_chain` (mean members−1 per chain, capped 10) | **0.1815** (40,668 chains; median size 1.0) - unchanged, and deliberately demoted from "base" to a diagnostic |

Reading honestly: the hot-search table exposes rank/decay, not reposts, so
`R0_chain` measures how news *topics* are agglomerated, not human-to-human
transmission; that is why v2 replaces it as the model's base (§5). Per-source
"spread" outcomes are also different quantities (display heat, upvotes, page
views, citations) and are only comparable in relative ordering within a source.

---

## 4. Which features predict higher spread (measured, with CIs)

Method: outcome-bearing items **n = 10,683** (hot-search 5,887 + HN 1,000 + SE 800
+ OpenAlex 2,996). Each item's outcome is the source's measured attention/reuse
proxy, `y = log1p(outcome)` standardised **within source**; features are also
standardised within source, so the coefficients are within-source effects and
platform scale cannot leak in. CIs are percentile bootstrap (800 item resamples)
and a separate source-cluster bootstrap (500 resamples, resampling sources then
items).

Pooled within-source associations (full table with both CIs in
`memetic_data/latest/feature_predictiveness.md`):

| feature | raw mean | nonzero frac | Pearson r | 95% CI (item boot) | 95% CI (source-cluster boot) | Spearman ρ |
|---|---|---|---|---|---|---|
| emotion | 0.005 | 0.01 | -0.022 | [-0.035, -0.008] | [-0.037, +0.002] | -0.009 |
| urgency | 0.007 | 0.02 | -0.028 | [-0.043, -0.013] | [-0.044, -0.009] | -0.010 |
| identity | 0.028 | 0.08 | -0.026 | [-0.042, -0.010] | [-0.101, +0.020] | -0.032 |
| action | 0.008 | 0.03 | -0.010 | [-0.027, +0.007] | [-0.040, +0.014] | -0.001 |
| authority | 0.027 | 0.10 | -0.001 | [-0.021, +0.020] | [-0.040, +0.028] | -0.013 |
| causal | 0.014 | 0.07 | -0.030 | [-0.044, -0.015] | [-0.070, +0.003] | -0.020 |
| dup (template) | 0.012 | 0.01 | -0.014 | [-0.031, +0.005] | [-0.053, +0.017] | +0.036 |
| novelty | 0.509 | 0.99 | -0.091 | [-0.113, -0.070] | [-0.309, +0.052] | -0.066 |
| **brevity** | 0.517 | 0.62 | **+0.042** | **[+0.024, +0.065]** | **[+0.004, +0.138]** | +0.037 |
| concreteness | 0.392 | 0.54 | -0.056 | [-0.076, -0.037] | [-0.170, +0.021] | -0.021 |

Per-source associations (r), because pooling hides sign reversals:

| source | n | emotion | urgency | identity | action | authority | causal | dup | novelty | brevity | concreteness |
|---|---|---|---|---|---|---|---|---|---|---|---|
| hackernews_stories | 1,000 | -0.006 | -0.029 | -0.002 | -0.038 | +0.015 | -0.011 | -0.077 | +0.118 | +0.113 | +0.091 |
| modelscope_hotsearch | 5,887 | -0.020 | -0.031 | +0.013 | +0.001 | +0.013 | -0.012 | -0.018 | -0.005 | +0.041 | -0.008 |
| openalex_works | 2,996 | -0.036 | -0.020 | -0.105 | -0.026 | -0.033 | -0.076 | +0.015 | -0.348 | -0.008 | -0.182 |
| stackexchange_q | 800 | n/a | -0.026 | -0.046 | +0.005 | n/a | -0.007 | -0.013 | -0.030 | +0.149 | -0.120 |

What this honestly says:

1. **Only brevity has a positive association that survives both bootstraps**
   (r = +0.042, item CI [+0.024, +0.065], source-cluster CI [+0.004, +0.138]).
   Short lines are easier to process and repeat.
2. **The novelty premium is not visible in our data.** Pooled r = -0.091 is an
   artefact of the scholarly genre (−0.348 there, where long, conventional,
   highly-cited abstracts sit *close* to the corpus and therefore score *low* on
   our distance-based novelty); within timely short-text sources it is ≈0
   (hot-search -0.005, SE -0.030) or mildly positive (HN +0.118). The
   source-cluster CI [-0.309, +0.052] straddles zero. Novelty therefore gets a
   near-zero fitted weight, not a positive one.
3. **The amplification cues are not positively associated at headline level.**
   Urgency (r = -0.028, both CIs below zero), causal framing (-0.030), emotion
   (-0.022) and identity (-0.026, only the item-CI excludes zero) all point
   *down*. Two confounds are documented: (a) the outcomes are cumulative
   attention metrics, so fast-burning urgent bursts score lower on peak than slow
   burns; (b) cue lexicons fire on only 1-10% of headline-level items, so these
   estimates are low-precision. This is *not* evidence that urgency/identity do
   not amplify sharing in richer contexts (bodies, video, comments) - our corpus
   does not contain those channels.
4. **Concreteness reverses by genre** (HN +0.091, hot-search -0.008, SE -0.120,
   OA -0.182): a number/measure anchor helps a short aggregator title but is
   negatively selected in scholarly abstracts and Q&A questions.
5. **Template duplication is not a positive predictor of cumulative attention**
   (pooled r -0.014; HN -0.077) even though 12.5% of RSS headlines are near
   duplicates of another headline. Repetition may aid recognition but does not by
   itself raise a rank/score.

These are associational, cross-sectional results over five heterogeneous
platforms; they do not identify causal effects and should not be read as an
audience model.

---

## 5. Calibrated feature → R model (v2)

Transparent model, written into `memetic_data/latest/feature_model.json` and
executable offline:

```
z    = [emotion, urgency, identity, action, authority, causal, dup, novelty,
        brevity, concreteness]                    (each 0..1)
z~   = (z - mu_ref) / sd_ref      reference = Chinese public headline corpus
                                  (hot-search + RSS, n=7,038)
R    = S_gen * exp( w . z~ )
S_gen = 0.6998  median attention survival per 60-min generation, measured from
                the public hot-search half-life distribution (n=5,720)
w    = [-0.0169, -0.0280, +0.0112, -0.0029, +0.0209, -0.0097, -0.0414, -0.0126, +0.0706, +0.0154]
```

`w` is OLS of the within-source-standardised spread proxy on the standardised
features with source fixed effects (HC1 robust SEs; percentile-bootstrap CIs in
`feature_predictiveness.md`). `S_gen` is a **declared modelling choice** (the
level of R is not identified by these data; only the relative ordering is), with
sensitivity: 30-min generation → 0.8365; 60-min → 0.6998; 120-min → 0.4897
(sticky stratum, upper-quartile persistence: 0.9201 / 0.8467 / 0.7168).

Held-out validation (identical folds for the v1 hand-weighted model):

| test | fitted R² | fitted MAE | legacy v1 R² | legacy v1 MAE |
|---|---|---|---|---|
| 5-fold CV (short-text calibration set, n=7,687) | **0.0030** | **0.7911** | −0.0278 | 0.8059 |
| leave-out Hacker News | +0.0098 | 0.8256 | −0.0539 | 0.8586 |
| leave-out hot-search | -0.0051 | 0.7902 | −0.0265 | 0.7993 |
| leave-out Stack Exchange | +0.0079 | 0.7828 | −0.0051 | 0.7884 |
| short-text fit → scholarly test (out of domain) | -0.0073 | 0.5162 | - | - |

The fitted model beats the earlier hand-weighted model on every short-text
comparison (5-fold CV and all three leave-one-source-out folds), but its
predictive ceiling is very low (R² = 0.0030): headline text features explain well
under 1% of spread-proxy variance. The out-of-domain scholarly test is likewise
negative (-0.0073): the short-text function does not transfer to scholarly
abstracts, which is a second honest limit. That is why the detector combines cue
densities with structural/temporal signals instead of relying on text alone.

Modelled R over the 11,834-item corpus (reference scaling, same function the demo
tools use): **p10 0.489 / p50 0.669 / p90 0.745, mean 0.624, fraction ≥ 1 =
0.0000**. Restricted to the 10,683 outcome-bearing items: p50 0.678, fraction
≥ 1 = 0.0000. The public-attention regime is sub-critical in this model, i.e.
the same conclusion as v1 but now calibrated on five source types instead of one.

**Multi-view follow-up (v3, `memetic_multiview.md`).** A later round added a
word-level co-occurrence graph view and a meme-level (semantic-unit) graph view
and joined all three views at item level (`n = 10,814`). In that join the
structural view above accounts for **~29%** of the measurably predictable
variance (exact Shapley over held-out R²), the word-graph view **~65%** and the
meme view **~6%**; the full join beats the best single view by a small but
positive held-out margin (`ΔR² = +0.0068`, bootstrap CI [+0.0037, +0.0169]).
Consequently the fitted R in this section is a **structural-view index**, not a
whole-transmission model: its level and its sub-critical verdict are unchanged,
but it should not be read as capturing all of the (already tiny) predictable
signal.

Legacy v1 model (kept for auditability of the earlier documents):
`R_i = R0_chain * exp(w7·z7 − c)`, `w7 = [0.70,0.60,0.50,0.35,0.25,0.20,0.80]`,
`R0_chain = 0.1815`, `c = 0.052567`.

---

## 6. How the defence layer uses this (mapping to existing modules)

| defence mechanism | where it lives | what it does against the patterns above |
|---|---|---|
| **Meme graph + hub damping** | `doc/v10.1/gnn_port_experiments.md` §1; `gnn_to_multimodal_port.md` M12: `wsum/(1+degree)` | down-weights high-degree hub memes/tags/templates (patterns 8, 11, 12); stops one hub from monopolising the meme set |
| **Typical-set / IPR floor** | `gnn_port_experiments.md` §1; `memetic_existence.hpp:247-290`: `IPR = 1/Σp²`, `floor = total/(IPR+√IPR)` | truncates over-concentrated weight distributions (pattern 11 cascades, pattern 12 template floods) before fusion |
| **Inoculation / prebunking** | van der Linden et al. 2017; Roozenbeek & van der Linden 2019 | content-side countermeasure: warn about the *technique* (emotional hijack, urgency, false authority) before exposure; not a targeting tool |
| **Cue-density detector** | `tools/memetic_features.py` (v2) | scores patterns 1,2,3,5,6,7,10 from text; outputs evidence, not verdicts |
| **Structural-template clustering** | SimHash (Charikar 2002) + vectorised popcount + union-find | detects patterns 4, 9, 12; reports template families |
| **Temporal signals** | burstiness `B`, decay λ, half-life, per-generation attention survival | detects pattern 11 and separates short bursts from sustained attention |
| **Chain/branching diagnostic** | `R0_chain` from the public unit/chain table | descriptive diagnostic of topic agglomeration; no longer used as a model base |

Operational rule (documented): a flag is **content-level evidence for a human
analyst**; no automated enforcement, no author profiling, no list-building.

---

## 7. Defensive checklist / ethical boundaries followed (v2 materials; v3 storage follow-up)

1. **Purpose:** characterise spread mechanisms to detect/prebunk — not to target or amplify.
2. **Data, five public sources:** Apache-2.0 public hot-search dataset (ModelScope);
   public RSS feeds (13, every fetch preceded by a robots.txt parse, crawl-delay
   honoured); OpenAlex CC0 metadata; Hacker News public read-only API; Stack
   Exchange public API (CC BY-SA 4.0 content, 256 quota units left). Licence, URL,
   bytes, sha256, UTC timestamp and robots/ToS status per source in
   `corpus_manifest.json`.
3. **Skipped, never bypassed:** Weibo hot-search page and robots (HTTP 432 visitor
   gate); Zhihu hot API (HTTP 401); X/Twitter (unreachable); GDELT DOC API (HTTP
   429 gate, listed as unavailable); zh/en Wikipedia REST API (connection timeout);
   huggingface.co (unreachable; hf-mirror reachable but not needed). Documented in
   `corpus_manifest.json.skipped_or_failed_probes` and `.unavailable_this_round`.
4. **Storage:** hashed item ids + numeric features/outcomes in
   `items_features_hashed.json` (text-free); since v3 the **raw public text** is
   kept in a local, provenance-stamped archive
   (`memetic_data/raw/<source>/<sha256>.jsonl.gz` + `raw/manifest.json` with
   source, licence, url, fetched_utc, sha256, bytes) so views are re-derivable
   offline; the archive holds public aggregate text only (no usernames, user ids,
   profiles or comments), is never uploaded, and is verified with
   `--verify-raw` / restored with `--restore-raw`. This supersedes the v2
   `raw_deleted_after_extraction = true` policy, which is documented here for
   auditability.
5. **No writes:** collectors are GET-only; the demo tools import no networking
   module (`--selftest-no-network`).
6. **No deployment:** nothing is posted, scheduled, or addressed to any audience.
7. **Outputs** are analysis documents + aggregate artefacts for the project, not an
   influence toolkit.

---

## 8. Verified references

Peer-reviewed sources (all verified via Crossref DOI lookup on 2026-11-21; DOI resolves):

1. Kramer, A. D. I., Guillory, J. E., & Hancock, J. T. (2014). *Experimental evidence of
   massive-scale emotional contagion through social networks.* PNAS.
   https://doi.org/10.1073/pnas.1320040111
2. Vosoughi, S., Roy, D., & Aral, S. (2018). *The spread of true and false news online.*
   Science. https://doi.org/10.1126/science.aap9559
3. van der Linden, S., Leiserowitz, A., Rosenthal, S., & Maibach, E. (2017). *Inoculating
   the public against misinformation about climate change.* Global Challenges.
   https://doi.org/10.1002/gch2.201600008
4. Roozenbeek, J., & van der Linden, S. (2019). *Fake news game confers psychological
   resistance against online misinformation.* Palgrave Communications.
   https://doi.org/10.1057/s41599-019-0279-9
5. Pennycook, G., Cannon, T. D., & Rand, D. G. (2018). *Prior exposure increases perceived
   accuracy of fake news.* Journal of Experimental Psychology: General.
   https://doi.org/10.1037/xge0000465
6. Kahan, D. M., Peters, E., Dawson, E. C., & Slovic, P. (2017). *Motivated numeracy and
   enlightened self-government.* Behavioural Public Policy. https://doi.org/10.1017/bpp.2016.2
7. Chakraborty, A., Paranjape, B., Kakarla, S., & Ganguly, N. (2016). *Stop Clickbait:
   Detecting and preventing clickbaits in online news media.* IEEE/ACM ASONAM.
   https://doi.org/10.1109/ASONAM.2016.7752207
8. Green, M. C., & Brock, T. C. (2000). *The role of transportation in the persuasiveness
   of public narratives.* JPSP. https://doi.org/10.1037/0022-3514.79.5.701
9. Jackson, S. J., & Foucault Welles, B. (2015). *Hijacking #myNYPD: Social media dissent
   and networked counterpublics.* Journal of Communication. https://doi.org/10.1111/jcom.12185
10. Milgram, S. (1963). *Behavioral study of obedience.* J. Abnormal & Social Psychology.
    https://doi.org/10.1037/h0040525
11. Zajonc, R. B. (1968). *Attitudinal effects of mere exposure.* JPSP.
    https://doi.org/10.1037/h0025848
12. Hasher, L., Goldstein, D., & Toppino, T. (1977). *Frequency and the conference of
    referential validity.* J. Verbal Learning & Verbal Behavior.
    https://doi.org/10.1016/s0022-5371(77)80012-1
13. Charikar, M. S. (2002). *Similarity estimation techniques from rounding algorithms.*
    STOC. https://doi.org/10.1145/509907.509965
14. Cialdini, R. B. (2009). *Influence: Science and Practice* (5th ed.). Pearson. (book:
    authority/scarcity/social-proof principles)
15. Tajfel, H., & Turner, J. C. (1979). *An integrative theory of intergroup conflict.* In
    W. G. Austin & S. Worchel (Eds.), *The social psychology of intergroup relations*
    (pp. 33–47). Brooks/Cole. (book chapter: in-group/out-group framing)

Memetics-theory anchors from the verified project library
(`doc/v10.1/paper_library.json`): Dawkins 1976 *The Selfish Gene*; Sperber 1996
*Explaining Culture*; Shifman 2013 *Memes in Digital Culture*
(https://doi.org/10.7551/mitpress/9429.001.0001); Eigen 1971; Bull, Meyers & Lachmann 2005
(https://doi.org/10.1371/journal.pcbi.0010061); Price 1970; El Mouden et al. 2014
(https://doi.org/10.1111/jeb.12296); Centola 2010 (https://doi.org/10.1126/science.1185231);
Claidière et al. 2014 (https://doi.org/10.1098/rstb.2013.0368).

Internal defence docs cited: `doc/v10.1/gnn_port_experiments.md` (hub damping + IPR
experiments), `doc/v10.1/gnn_to_multimodal_port.md` (M9/M12 definitions),
`doc/v8.3/memetics_library/theory.md`, and this round's
`tools/memetic_features.py`, `tools/memetic_corpus_collect.py`,
`tools/memetic_pattern_mining.py`.

---

## 9. Limitations (honest)

1. **Proxy quantities.** No platform exposes reposts here. Outcomes are display
   heat (hot-search), upvotes (HN), page views (SE) and citations (OpenAlex);
   `R` is a modelled index, not an R0 estimate. The *level* of R depends on the
   declared generation interval and base stratum (reported in a sensitivity
   table); only relative ordering is data-driven.
2. **Very low predictive ceiling.** Held-out R² = 0.0030. Headline-level text
   features are weak predictors; bodies, thumbnails, author reputation, follower
   graphs and timing are not in scope, and their absence caps any claim.
3. **Cue-lexicon sparsity.** Cue densities fire on 1-10% of items; identity and
   emotion estimates are therefore low-precision, and the negative urgency /
   identity signs are plausibly artefacts of using cumulative-attention outcomes
   (fast bursts peak lower). Direction should be treated as undetermined.
4. **Genre mixing.** Five heterogeneous platforms and two languages (zh/en) are
   pooled with within-source standardisation; only the short-text genre is used to
   fit the demo calibration, and scholarly abstracts are used as an out-of-domain
   check, not as evidence for slogans.
5. **Cross-sectional.** No item-level longitudinal transmission is observed except
   the fitted half-life and the OpenAlex per-year citation series; causal claims
   are out of scope.
6. **Thresholds are not calibrated for deployment**; they are analysis aids.
   Nothing here justifies automated enforcement or content suppression.
