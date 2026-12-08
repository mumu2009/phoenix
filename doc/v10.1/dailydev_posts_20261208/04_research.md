---
title: "How much data is enough? We spent a week finding out for an LLM-judge experiment"
tags: [statistics, evaluation, llm, reproducibility, experiment-design]
status: draft-ready
---

# How much data is enough?

We kept being asked "is your effect real, or is your sample too small?" - so we ran a convergence study on an LLM-judge experiment instead of arguing.

## The setup

- 8B local judge, pairwise A/B: "which of these two hot-search topics will still be in the top 50 in 6 hours?"
- 6,400 pairs with real 6 h outcomes, **640 in every heat-rank decile**, scored twice (both orders), cache off, T=0
- 500 bootstrap draws per sample size, J = 50 ... 6,400

## Two different things people mean by "stable"

**Precision.** The CI half-width hits +/-5 pp at **J = 400 pairs** and is **+/-1.17 pp at 6,400**. So 400 pairs is enough to estimate the accuracy.

**Direction.** It never stabilizes. The estimate is 0.4986 - **0.0014 away from chance** - so a test of "which side of 0.5" would need roughly **342,000 pairs** (53x the plan). Sign-stability peaks at 60.2%.

That second number is the useful one: when the true effect is ~0, more data does not certify a direction, it just tightens the interval around zero. The instrument has to change, not the sample size.

## Bias converges fast, and points the wrong way

The judge's logit margin is a **length** signal: standardized beta **+0.394**, sign-stable from J = 50. It picks the longer title 66% of the time, and "longer wins" is anti-correlated with the truth (0.425). More pairs would make us more confident in a biased measure.

## The same question for time-series data

For the propagation model (1 h and 6 h heat growth on minute-level Weibo data), the CI half-width reaches 0.05 at **120 days** of minute data for one board and **240 days** for a second board. Less than that and the between-window variance dominates.

## Takeaway

Before scaling a run, decide which "stable" you need:
- estimating a number -> a few hundred units and a stratified sample
- claiming a sign -> the effect size decides the sample, and if it is near zero no sample will help
- bias diagnostics -> they converge early, so check them on a small pilot before you spend the budget

We now publish the convergence table next to every headline number. It has already saved us one 10x run that would have changed nothing.
