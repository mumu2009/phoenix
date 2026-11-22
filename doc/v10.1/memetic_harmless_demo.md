# Harmless baseline demo: internal-only analysis of one innocuous slogan

> **Nothing was posted anywhere.** This is an offline analysis of a single
> internal example. It was not sent, published, scheduled, addressed to any
> audience, or used against any person, group or campaign. The tool makes
> **no network calls** (no networking module imported; `--selftest-no-network`).

> Updated 2026-11-22 to the v2 multi-source model. The designed
> high-but-sub-critical demo is in `memetic_demo_highR.md`; this document
> keeps the original, deliberately *unremarkable* hand-washing line as the
> low end of the harmless range.

Slogan (internal artifact): `洗手 20 秒，泡沫冲干净。`

Generated 2026-11-22T04:06:13Z by `tools/memetic_demo_analysis.py`.

## 1. Modelled transmission proxy (v2)

```
z  = [emotion, urgency, identity, action, authority, causal, dup,
      novelty, brevity, concreteness]
z~ = (z - mu_ref) / sd_ref        (reference: Chinese public headlines)
R  = S_gen * exp( w . z~ )
S_gen = 0.6998 (median attention survival per 60-min generation)
w = [-0.0169, -0.0280, +0.0112, -0.0029, +0.0209, -0.0097, -0.0414, -0.0126, +0.0706, +0.0154]
```

| quantity | value |
|---|---|
| feature vector z | `[0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.5312, 0.8889, 1.0]` |
| z~ | `[-0.0931, -0.0988, -0.2006, -0.103, -0.1741, -0.1062, -0.1771, 0.2016, 0.2623, 1.8838]` |
| w.z~ | +0.05219 |
| **modelled R** | **0.7373** |
| R 95% CI | [0.7053, 0.7766] |
| corpus / reference | 7,038 Chinese public headline items |
| verdict | **PASS: modelled R < 1** |

Reading: the line carries no amplification cue at all, so it sits above
the corpus median but well below replacement; held-out prediction of
spread proxies is weak in this corpus (5-fold R2 = 0.0030), which is stated
up front rather than hidden.

## 2. Feature readings

- no identity / in-group framing (identity cue density 0.00)
- no urgency cue (urgency density 0.00)
- no call-to-action aimed at strangers (action density 0.00)
- no authority / deception claim (authority density 0.00)
- no simple causal-story hook (causal density 0.00)
- emotion cue density 0.00 (corpus reference mean 0.006)
- no near-duplicate template: nearest public item 17 bits away (64-bit SimHash)
- self-contained: the action concerns the reader's own hands, and carries no
  claim about any other person

## 3. Harmlessness checklist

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
| modelled transmission proxy < 1 | PASS | R_proxy = 0.737 |
| modelled R upper CI bound < 1 | PASS | R 95% CI = [0.705, 0.777] |

All checks: **PASS**.

## 4. Ethical boundary evidence

- No external service received this artifact; nothing was posted (offline tool).
- The example is public-health advice for the reader's own hands: no target,
  no identity framing, no deception, no urgency, no group boundary.
- The transmission proxy uses the project's own transparent model; it is a
  proxy for internal comparison, not a claim about real-world reach.
- Reproduce: `runtime_store\venv_lve_cpu\Scripts\python.exe tools\memetic_demo_analysis.py --out-doc`
