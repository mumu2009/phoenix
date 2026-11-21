# v10.1 Defensive memetics — attack-pattern survey (defence only)

Status: written 2026-11-21 20:0x–20:3x +08:00; literature verified via Crossref DOI
metadata (records kept in `tmp/citation_verify.json` during the session; each DOI below is
a real, resolvable record). This document **characterises** spread mechanisms so the system
can **detect and prebunk** them. It deliberately contains no operational playbook: no
target lists, no audience selection, no posting guidance.

> **Boundary.** Defensive research only. It is not a tool for targeting real people,
> groups, or campaigns. Everything here is about *detecting patterns in public aggregate
> text and defusing them with counter-content*, never about producing or amplifying them.

Machine-readable companions:
- corpus + features: `doc/v10.1/memetic_data/latest/` (`corpus_manifest.json`,
  `aggregate_features.json`, `items_features_hashed.json`)
- collection tool: `tools/memetic_corpus_collect.py` (GET-only, public aggregate data)
- feature/model library: `tools/memetic_features.py`
- harmless internal demo: `doc/v10.1/memetic_harmless_demo.md`,
  `tools/memetic_demo_analysis.py`

---

## 1. Method and citation policy

Patterns below are synthesised from (a) the project's verified memetics library
(`doc/v10.1/paper_library.json`, domain `memetics_cultural_evolution`, 28 entries),
(b) peer-reviewed social/communication psychology fetched and verified this round via
Crossref DOI lookups (see §6), and (c) the **measured feature vocabulary** of our own
public aggregate corpus (`tools/memetic_features.py`: emotion / urgency / identity /
action / authority / causal cue densities, structural-template SimHash, chain/burstiness
statistics). Each pattern is expressed in the same measurable vocabulary the detector uses,
so the survey is executable rather than rhetorical.

Project theory anchor: memes as replicators with fidelity/selection/branching
(Dawkins 1976; Sperber 1996; Shifman 2013), quasispecies/error-threshold framing
(Eigen 1971; Bull, Meyers & Lachmann 2005), Price-equation selection
(Price 1970; El Mouden et al. 2014), and cultural-transmission experiments
(Centola 2010; Claidière et al. 2014).

---

## 2. Attack-pattern table (defensive characterisation)

Legend for "measurable features": `e`=emotion-density, `u`=urgency, `g`=identity/in-group,
`a`=call-to-action, `h`=authority, `c`=simple-causal, `d`=structural-template duplication
(SimHash), `B`=burstiness, `λ`=decay rate, `chain`=event-unit chaining. All are computed by
`tools/memetic_features.py`; none requires user-level data.

| # | Pattern | Mechanism (why it spreads) | Measurable features | How our defence detects it |
|---|---|---|---|---|
| 1 | **Emotional hijack** | High-arousal emotion (anger/fear/awe) raises sharing and lowers verification | high `e`, exclamation/question density, short chars, high `B` | cue-density flag; emotion-weighted rank spike; cross-check with `λ` fast decay (short burst) |
| 2 | **Identity signalling** | Sharing signals who "we" are; identity-consistent content gets in-group approval | high `g` (we/家人们/同胞), first-person plural, group nouns | identity-framing flag; meme-graph neighbourhoods dominated by identity memes; analyst review (context, not targeting) |
| 3 | **In-group/out-group framing** | Boundary + blame makes the meme socially diagnostic ("us vs them") | high `g` + `e` + enemy/othering terms; template "X vs Y" | flag when `g`+`e` both high; detect boundary-slogan templates via SimHash clusters |
| 4 | **Novelty + repetition** | Novel claims spread farther (novelty premium); repetition creates illusory truth | novelty proxy (rare template, low `d` first), then rising `d` across time; repeated n-grams | temporal `d`-growth tracking; flag accounts of the same skeleton resurfacing; prebunk with "repeated ≠ true" |
| 5 | **Authority cues** | Expert/official attribution shortcuts verification | high `h` (专家/官方/研究/通报), citation-like tokens, no source URL | authority-claim detector; verify-source heuristic; flag unattributed authority claims |
| 6 | **Urgency / scarcity cues** | "act now / don't miss" compresses deliberation time; FOMO | high `u` (紧急/速看/马上/限时), countdown/date tokens | urgency flag; if `u` high + `a` high → escalate to analyst; counter with "no deadline" framing |
| 7 | **Simple causal stories** | Narrative transportation makes causal chains feel sufficient; complex truth loses to clean story | high `c` (因为/所以/导致/真相), short causal chain, few hedges | causal-story template match; flag when `c` high and `h`/evidence low; inoculation: show the omitted variables |
| 8 | **Tribal hashtags** | Hashtags form ad-hoc publics; a tag becomes a coordination device and identity badge | hashtag presence (`#…#`), tag co-occurrence clusters, tag-level `B`/`λ` | tag-graph clustering; hub damping on high-degree tags; typical-set floor to avoid one tag monopolising |
| 9 | **Engagement-bait structure** | Curiosity-gap / listicle / "you won't believe" templates lower the cost of a click/share | template family (SimHash) of bait forms; second-person address; question headlines | SimHash corpus of bait templates (public aggregate); flag matches; report template family, not the author |
| 10 | **Rage-bait / moral outrage** | Outrage is high-arousal and identity-rewarding; moral language increases engagement | high `e` + moral/justice terms + `g`; `e`/`B` coupling | emotion+identity+outrage lexicon; flag sustained outrage clusters; prebunk by naming the technique |
| 11 | **Social-proof cascade** | "everyone is sharing" signals safety; rank/volume used as evidence | rank trajectory, repetition count, `B`, chain participation; few `h`/`c` | rank/burstiness detector (early spike); cross-source replication ratio; do not treat popularity as truth |
| 12 | **Template remixing (meme formats)** | A reusable format ("copypasta"/image template) carries many payloads at low cost | high `d` (structural template reuse), template groups, cross-topic payload swap | SimHash near-duplicate clustering (Charikar 2002); track template families across topics; hub damping on template nodes |

**Detection is intentionally aggregate + content-level.** The system flags *patterns and
template families* for human review; it does not identify, score, or target individuals.

---

## 3. Measured features in our public aggregate corpus (2026-11-21)

Corpus (all public, aggregate; details in `memetic_data/latest/corpus_manifest.json`):
**2,200 sampled hot-search events** (stratified from a public Apache-2.0 dataset covering
108,809 labelled events, 2022-07→2025-07; 49,156 unit/chain rows) + **430 public RSS
headlines** (Xinhua 300 / People's Daily 100 / China News 30; robots.txt parsed and
recorded before each fetch). Only hashed ids + numeric features are stored.

| metric | measured value |
|---|---|
| emotion-lexicon density (mean / median, per 100 chars) | **0.070 / 0.00** |
| structural-template replication ratio (hot-search sample) | **0.0055** (12/2200 items in near-dup groups; 6 groups, max 2) |
| structural-template replication ratio (RSS headlines) | **0.0698** (14 groups, max 3) |
| burstiness `B` of daily hot-search counts (full corpus) | **-0.734** (mean 98.8/day, sd 15.2; regular daily rhythm) |
| burstiness `B` of the 2,200-event sample | **-0.248** |
| burstiness `B` of RSS publish intervals | **0.353** (29 intervals) |
| decay λ per minute (p10/p50/p90) | **0.002 / 0.006 / 0.0138** |
| half-life minutes (p10/p50/p90) | **49.8 / 113.5 / 289.2** (n=104,192) |
| display peak heat (p10/p50/p90) | 0.42M / 0.79M / 2.04M |
| chain/branching proxy `R0_chain` (mean members−1 per event-unit chain, capped 10) | **0.1815** (40,668 chains; median size 1.0) |
| transmission proxy `R_i` (corpus-calibrated; p10/p50/p90) | **0.172 / 0.172 / 0.203**, mean 0.182, fraction ≥1 = **0.0** |

Reading honestly: at **event-unit granularity** the public hot-search data is sub-critical
(`R0_chain` = 0.18, all R proxies <1). The dataset exposes rank/decay, not reposts, so these
are **proxies**, not real-world R0; the useful part is the *relative* ordering and the
feature→defence mapping. The measured cue densities show text-level emotional charge in
public trend entries is on average low; run-time detectors therefore combine cues with
structural/temporal signals rather than relying on one lexicon.

---

## 4. How the defence layer uses this (mapping to existing modules)

| defence mechanism | where it lives | what it does against the patterns above |
|---|---|---|
| **Meme graph + hub damping** | `doc/v10.1/gnn_port_experiments.md` §1; `gnn_to_multimodal_port.md` M12: `wsum/(1+degree)` | down-weights high-degree hub memes/tags/templates (patterns 8, 11, 12); stops one hub from monopolising the meme set |
| **Typical-set / IPR floor** | `gnn_port_experiments.md` §1; `memetic_existence.hpp:247-290`: `IPR = 1/Σp²`, `floor = total/(IPR+√IPR)` | truncates over-concentrated weight distributions (pattern 11 cascades, pattern 12 template floods) before fusion |
| **Inoculation / prebunking** | van der Linden et al. 2017; Roozenbeek & van der Linden 2019 | content-side countermeasure: warn about the *technique* (emotional hijack, urgency, false authority) before exposure; not a targeting tool |
| **Cue-density detector** | `tools/memetic_features.py` (this round) | scores patterns 1,2,3,5,6,7,10 from text; outputs evidence, not verdicts |
| **Structural-template clustering** | SimHash (Charikar 2002) + union-find in `memetic_features.py` | detects pattern 4 (repetition), 9 (bait templates), 12 (template remixing); reports template families |
| **Temporal signals** | burstiness `B`, decay λ, rank trajectory (this round) | detects pattern 11 (social-proof cascade) and separates short bursts from sustained campaigns |
| **Chain/branching proxy** | `R0_chain` from public unit/chain table | calibrates propagation expectations; flags items far above corpus-average branching |

Operational rule (documented): a flag is **content-level evidence for a human analyst**;
no automated enforcement, no author profiling, no list-building. Detectors are evaluated on
aggregate precision/recall per pattern in `doc/v10.1/memetic_data` runs.

---

## 5. Defensive checklist / ethical boundaries followed

1. **Purpose:** characterise spread mechanisms to detect/prebunk — not to target or amplify.
2. **Data:** only public, legally accessible aggregates: a public Apache-2.0 hot-search
   dataset (ModelScope) and public RSS feeds whose robots.txt allowed the fetch. No logins,
   no paywalls, no private data, no personal identifiers.
3. **Skipped, never bypassed:** Weibo live pages (`s.weibo.com` returned HTTP 432 /
   visitor gate; robots.txt not retrievable → skipped); Zhihu hot API (HTTP 401 → skipped);
   X/Twitter (unreachable from this host → skipped). Documented in
   `corpus_manifest.json.skipped_sources`.
4. **Storage:** only hashed item ids + numeric features; raw text is used transiently for
   counts and never persisted; raw downloads are deleted after extraction (manifest keeps
   URL, bytes, sha256, UTC timestamp).
5. **No writes:** collectors are GET-only; the demo tool imports no networking module
   (`--selftest-no-network`).
6. **No deployment:** nothing is posted, scheduled, or addressed to an audience.
7. **Outputs** are analysis documents + aggregate artefacts for the project, not an
   influence toolkit.

---

## 6. Verified references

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
`tools/memetic_features.py` / `tools/memetic_corpus_collect.py`.

---

## 7. Limitations (honest)

1. **Proxy quantities.** The hot-search dataset exposes rank/decay, not reposts, so
   `R0_chain`/`R_i` measure event-unit chaining and template reuse, not human-to-human
   transmission. All values are sub-critical at this granularity and must be read relatively.
2. **Small corpus.** 2,200 sampled events + 430 RSS headlines is a modest sample; per-year
   and per-category estimates are indicative only.
3. **Lexicon-based cues** are high-precision/low-recall; the small public cue lists
   (`memetic_features.py`) are a starting point, not an exhaustive emotion/urgency lexicon.
4. **No platform-level engagement data** (impressions, reposts, follower graphs are not in
   scope), so cascade depth is bounded by the public table's unit/chain structure.
5. **Cross-cultural scope:** Chinese-language public data only; the pattern taxonomy is
   language-agnostic but the cue lexicons are Chinese.
6. **Detection thresholds are not calibrated for deployment**; they are analysis aids.
   Nothing here justifies automated enforcement or content suppression.
