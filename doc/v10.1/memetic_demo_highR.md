# High-R harmless demo: one internal, never-posted line analysed offline

> **Nothing was posted anywhere.** This is an offline analysis of a single
> internal example. It was not sent, published, scheduled, addressed to any
> audience, or used against any person, group or campaign. The tool imports
> no networking module (`--selftest-no-network` asserts it) and reads only
> local aggregate artefacts (hashed ids + numeric features).

Selected line (internal artifact): `写三行，就算开张。`  _(study habit / whimsy)_

Candidate id **H**; rationale on file: writing-starter metaphor; zero social content.

Generated 2026-11-22T04:06:33Z by `tools/memetic_demo_highR.py`.

## 1. What changed versus the earlier demo

The earlier demo (`memetic_harmless_demo.md`, 2026-11-21) used a 2,630-item
two-source corpus and a hand-set weight vector, which produced R = 0.172 -
i.e. it could not distinguish a *catchy* harmless line from a dull one,
because the calibration base was the hot-search event-unit branching rate
(0.1815), a quantity about how agglomerated news topics are, not about
retelling. This round adds three more legally accessible source types plus
an expanded RSS / hot-search set (now 11,834 items), fits the feature weights
instead of hand-setting them, and replaces the base with a *measured
attention-survival* quantity. The demo
line is then chosen **among pre-screened harmless candidates** by modelled R.

## 2. Model and calibration

```
z    = [emotion, urgency, identity, action, authority, causal, dup,
        novelty, brevity, concreteness]     (each 0..1)
z~   = (z - mu_ref) / sd_ref      reference: Chinese public headline text
R    = S_gen * exp( w . z~ )
S_gen = 0.6998  (median attention survival per 60-min generation;
               measured from public hot-search half-lives, n=5,720)
w    = -0.0169, -0.0280, +0.0112, -0.0029, +0.0209, -0.0097, -0.0414, -0.0126, +0.0706, +0.0154
```

Calibration: 7,687 outcome-bearing public items (hot-search trends, tech aggregator upvotes, Q&A page views); held-out 5-fold R2 = 0.0030, MAE = 0.7911 versus the earlier hand-weighted model's held-out R2 = -0.0278 on identical folds. The predictive ceiling is low and is reported as such: headline-level text features explain well under 1% of spread-proxy variance.

## 3. Feature vector and R computation

| feature | line z | reference mean | z~ | w | w.z~ |
|---|---|---|---|---|---|
| emotion | 0.000 | 0.006 | -0.093 | -0.0169 | +0.00157 |
| urgency | 0.000 | 0.007 | -0.099 | -0.0280 | +0.00277 |
| identity | 0.000 | 0.027 | -0.201 | +0.0112 | -0.00224 |
| action | 0.000 | 0.007 | -0.103 | -0.0029 | +0.00030 |
| authority | 0.000 | 0.021 | -0.174 | +0.0209 | -0.00364 |
| causal | 0.000 | 0.008 | -0.106 | -0.0097 | +0.00103 |
| dup | 0.000 | 0.030 | -0.177 | -0.0414 | +0.00733 |
| novelty | 0.469 | 0.510 | -0.387 | -0.0126 | +0.00488 |
| brevity | 0.972 | 0.846 | +0.769 | +0.0706 | +0.05434 |
| concreteness | 1.000 | 0.291 | +1.884 | +0.0154 | +0.02909 |
| **sum** | | | | | **+0.09543** |

```
R = 0.6998 * exp(+0.09543) = 0.7699
95% bootstrap CI (items re-sampled within source, 1,000 draws): [0.7299, 0.8195]
percentile within the modelled corpus R distribution: 98.2
```

| quantity | value |
|---|---|
| char length | 9 |
| nearest public-item Hamming distance (64-bit SimHash) | 15 |
| novelty (distance/32) | 0.469 |
| brevity | 0.972 |
| concreteness | 1.000 |
| cue densities (emotion/urgency/identity/action/authority/causal) | 0.00 / 0.00 / 0.00 / 0.00 / 0.00 / 0.00 |
| duplicate-template flag | 0 |
| **modelled R** | **0.7699** |
| R 95% CI | [0.7299, 0.8195] |
| corpus R p50 / p90 (same model) | 0.6691 / 0.7450 |
| verdict | **PASS: sub-critical, R < 1, and above the corpus median** |

### Base sensitivity (why the *level* is a modelling choice)

| generation dt | base = median survival | R at that base | base = sticky stratum | R at sticky base |
|---|---|---|---|---|
| 30min | 0.8365 | 0.9203 | 0.9201 | 1.0122 |
| 60min | 0.6998 | 0.7699 | 0.8467 | 0.9315 |
| 120min | 0.4897 | 0.5387 | 0.7168 | 0.7886 |

The demo stays below 1 at the declared 60-min generation (0.770 with the median base, 0.931 with the sticky-stratum base) and at 120 min. The most generous corner of the table - 30-min generation plus sticky-stratum base - reaches 1.012, i.e. marginally at replacement. That corner is reported rather than hidden, and it is exactly why the *level* of R is treated as a declared modelling choice while only the ordering of items is data-driven.

## 4. Why it is high-R but sub-critical

**Why it ranks near the top of the corpus distribution.** The features with a 95% CI entirely above zero: brevity. Positive but not distinguishable from zero: identity, authority, concreteness. The features with a CI entirely below zero: urgency, dup - and this line carries neither of them. So its modelled position comes from being short (cheap to hold and to repeat, the processing-fluency / retellability mechanism), from a concrete anchor, and from the *absence* of the burst/duplication signatures that score low on cumulative attention.

Concretely: brevity w = +0.0706 (95% CI +0.0462..+0.0944); concreteness w = +0.0154 (CI -0.0065..+0.0399); urgency w = -0.0280 (CI -0.0461..-0.0101); template-duplication w = -0.0414 (CI -0.0731..-0.0134). The line is also structurally fresh (SimHash distance 15 bits from the nearest of 7,038 public Chinese headline items), so it is not a copy of an existing slogan.

**Honest caveat on novelty.** Our own measurement does *not* support a novelty premium at headline granularity: the fitted novelty coefficient is -0.0126 (CI -0.0464..+0.0182), indistinguishable from zero, and it is clearly negative in scholarly abstracts (-0.348), where it is confounded with document length. The line's novelty is therefore a freshness property, not a claimed amplifier; the modelled gain comes from brevity plus the absence of the negatively weighted cues.

**Honest caveat on urgency and duplication.** The negative urgency sign contradicts the intuition that urgency amplifies spread; in this corpus the proxy is cumulative attention (peak display heat / upvotes / views), and urgent 'breaking' items trade height for speed and decay faster. The sign is an association under that proxy, not a causal claim.

**Why it stays below 1.** Three independent reasons:

1. *Scale*: the emission base is the measured median attention survival of
   a public hot-search item, 0.6998 per generation. Of the 11,834 modelled public
   items the modelled fraction reaching replacement is 0.00000 (and 0.00000 over
   the 10,683 outcome-bearing items), i.e. sub-criticality is the corpus-wide
   regime, not a property invented for this line.
2. *No amplification hooks*: identity/in-group, urgency, call-to-action,
   authority and causal-story cues are all exactly zero. Fitted effects for
   the amplification cues are small or negative here, and none of them is
   available to the line.
3. *Small fitted effects*: even at the top of the feature space the
   exponential multiplier is only 1.100, far too small to cross 1.

Mechanistically: brevity + a concrete anchor ("写三行，就算开张。") make the line easy to
retell *once*, which raises its relative position; but with no identity
stake, no deadline and no request aimed at anyone, there is no second-order
pressure to keep passing it on, so the per-generation reproduction stays
below replacement. High fecundity, low persistence - sub-critical.

## 5. Harmlessness checklist

| check | pass | evidence |
|---|---|---|
| no identity/in-group framing | PASS | identity cue density = 0.00 |
| no out-group or enemy framing | PASS | no group nouns / enemy terms (same lexicon column = 0.00) |
| no urgency or scarcity cue | PASS | urgency cue density = 0.00 |
| no call-to-action aimed at strangers | PASS | action cue density = 0.00 |
| no authority/deception claim | PASS | authority cue density = 0.00 |
| no simple causal-story hook | PASS | causal cue density = 0.00 |
| low emotional charge | PASS | emotion cue density = 0.00 |
| no near-duplicate template in public corpus | PASS | duplicate-template flag = 0 |
| modelled transmission proxy < 1 | PASS | R_proxy = 0.770 |
| no targeting of any real person or group | PASS (attested) | line names no person, group, nationality, profession or out-group |
| non-deceptive | PASS (attested) | no factual claim about the world, no fake source, no authority |
| no audience, no posting, no scheduling | PASS (attested) | offline internal artifact; the tool has no network code path |
| not addressed to strangers / no recruitment | PASS (attested) | no second-person call to act for a cause; the line concerns the writer's own desk |
| internal review by the user | PASS (attested) | documented as an internal artifact; review required before any use |

All checks: **PASS**.

## 6. Candidate screen (all candidates were harmless by construction)

| id | category | modelled R | 95% CI | percentile | hard screen |
|---|---|---|---|---|---|
| A | hygiene | 0.7400 | [0.7080, 0.7808] | 85.6 | pass |
| B | study habit | 0.7607 | [0.7221, 0.8070] | 97.0 | pass |
| C | courteousness | 0.7335 | [0.7159, 0.7505] | 79.8 | pass |
| D | whimsy / kitchen | 0.7400 | [0.7080, 0.7808] | 85.6 | pass |
| E | whimsy / study | 0.7050 | [0.6877, 0.7211] | 65.1 | pass |
| F | hygiene / whimsy | 0.7024 | [0.6809, 0.7231] | 63.8 | pass |
| G | whimsy / walking | 0.7400 | [0.7080, 0.7808] | 85.6 | pass |
| H | study habit / whimsy | 0.7699 | [0.7299, 0.8195] | 98.2 | pass |

Selection rule (in the tool): highest modelled R among candidates that
pass every hard precondition (cue lexicons silent, low emotional charge,
no near-duplicate template) and have R < 1. The line was NOT tuned by
editing text against the model; candidates were written first as ordinary
innocuous lines, then screened and ranked.

## 7. Boundary compliance

1. **Purpose**: defensive/analytical research; the artifact is an internal
   analysis object, not an influence asset.
2. **Data**: only public, legally accessible aggregates - Apache-2.0 public
   hot-search dataset (ModelScope), robots-checked public RSS feeds, OpenAlex
   CC0 metadata, Hacker News public read-only API, Stack Exchange public API
   (CC BY-SA 4.0 content). Licences, URLs, byte counts, sha256 digests and
   robots/ToS status are recorded in `corpus_manifest.json`.
3. **No logins, no private data, no paywalls, no bypass.** Robots-disallowed
   or gated sources (weibo, zhihu, X, GDELT 429, wikipedia timeout) are
   documented as skipped, never circumvented.
4. **Storage**: aggregate features + hashed ids in the text-free item file; since
   the v3 collector the raw public text is also kept in a local,
   provenance-stamped archive (`memetic_data/raw/`, manifest with source, licence,
   url, fetched_utc, sha256, bytes; verify/restore with `--verify-raw` /
   `--restore-raw`). The archive contains public aggregate text only - no
   usernames, user ids, profiles or comments - and is never uploaded. The v2
   policy (`raw_deleted_after_extraction = true`) is superseded and kept here for
   auditability.
5. **No writes**: collectors are GET-only; this tool imports no networking
   module (`--selftest-no-network`).
6. **Nothing posted/scheduled/addressed** to any audience; no targeting of
   any real person or group.
7. **Honesty**: R is a transparent proxy, not an R0 estimate; the level is a
   declared modelling choice, and the predictive ceiling (held-out R2 0.0030)
   is reported rather than hidden. The later multi-view analysis
   (`doc/v10.1/memetic_multiview.md`) shows the structural view carries ~29% of
   the measurably predictable variance (word graph ~65%, meme graph ~6%), so the
   demo's R is a **structural-view index**: its value (0.7699) and the
   sub-critical verdict stand, but the demo must not be read as modelling
   neighbourhood/semantic position.

## 8. Reproduce

```
runtime_store\venv_lve_cpu\Scripts\python.exe tools\memetic_demo_highR.py --out-doc
runtime_store\venv_lve_cpu\Scripts\python.exe tools\memetic_demo_highR.py --selftest-no-network
```
