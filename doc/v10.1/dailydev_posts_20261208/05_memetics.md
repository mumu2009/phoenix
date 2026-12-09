---
title: "Minute-level memetics: content adds nothing, platform history dominates"
tags: [data-science, memetics, time-series, llm, evaluation]
status: draft-ready
---

# Minute-level memetics: content adds nothing, platform history dominates

We spent the last stretch testing a simple question with real platform data: **what makes a topic propagate?**

Short version: the platform's own history explains almost everything, and the content of the topic explains approximately nothing. Four independent tests, four negatives.

## Data

7.96 GB, 9 licence-clear datasets:

- **641 days of minute-level Weibo hot-search snapshots** (50 entries/snapshot, 84 topics per day with >=300 minute points)
- 557 days of minute-level Bilibili rankings
- a 24.5-day, 20-minute series with embedded posts and comments
- pretrained Chinese embeddings, 24 h retweet cascades, a 101k keyword list

This finally satisfies the "per-event <= 1 hour series" condition we had been missing.

## Results

**Propagation rate is predictable.** With heat-history features, 1 h growth R^2 = **0.404** (leak-free 0.415) and 6 h R^2 = **0.771** (leak-free) on a true out-of-regime split (train 2024-05..2025-07, test 2026-05..2026-10).

But ~63% of that is the board's own diurnal cycle. After removing the common mode: **0.150 / 0.228** (6 h leak-free; the pre-correction 0.346 was leak-inflated) - still real, much smaller.

**Content adds nothing.** Adding text embeddings and form features to the history model: dR^2 = **+0.0005** at 1 h, +0.0007 at 6 h. On the 20-minute posts dataset, the interval excludes a material effect (+0.0023, above zero but below our 0.005 bar).

**Re-entry is predictable.** A hazard model for "will this topic come back within 6 h" reaches **AUC 0.773** on 2026 data (225k episodes, 3.0% base rate). Rank order transfers across platforms (rho 0.434 vs 0.449 within-board = 97%), but the scale does not.

## LLM judges do not rescue it

We ran 5 local models (0.36B-8B) as pairwise forecasters on real 6 h outcomes. Every model was at or below chance (0.44-0.52); the heat-history baseline on the same pairs was **0.662-0.88**. The 8B's confidence turned out to be a length prior, and its preferred direction was anti-correlated with the truth. Only when we handed the model the platform features did it beat chance - at 0.615, still below the simple baseline.

## What we could not do

Every accessible dataset gives us a **heat/ranking score**, never impressions. So we can predict the display, not attention; and content effects stay confounded with algorithmic exposure. That is the one missing denominator.

Honest conclusion: memes look like a platform phenomenon in this data. Content is not the lever; exposure is, and we do not have it yet.

Code and reports: Phoenix research line (local-first AI runtime), all datasets licence-clear.

## Correction (2026-12-09)

**Correction.** Our propagation panels used a momentum feature that was accidentally computed from the topic's heat six hours in the *future*, which makes the 6-hour predictability number partly tautological. The defect is now fixed and the 6-hour results are revised downward: out-of-regime Weibo R² 0.849 → 0.771 on the frozen panel and 0.858 → 0.810 on the extended panel, Bilibili 0.699 → 0.494, and the gradient-boosted 6 h figure 0.955 → 0.841; the 1-hour numbers are unchanged (0.404 → 0.415) and the conclusion that topic text adds nothing material to the propagation rate is unaffected.
