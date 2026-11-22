# Measured feature -> spread associations and calibrated R model

Generated 2026-11-22T04:03:31Z by `tools/memetic_pattern_mining.py`.

Outcome-bearing items: **10683** (7687 short-text / 2996 scholarly) from `items_features_hashed.json` (hashed ids + numeric features only).

y = log1p(measured per-source spread proxy), standardised within source; z standardised within source. Correlations are **associational**, not causal.

## Pooled within-source associations

| feature | raw mean | nonzero | Pearson r | 95% CI (item boot) | 95% CI (source-cluster boot) | Spearman rho |
|---|---|---|---|---|---|---|
| emotion | 0.005 | 0.01 | -0.022 | [-0.035, -0.008] | [-0.037, +0.002] | -0.009 |
| urgency | 0.007 | 0.02 | -0.028 | [-0.043, -0.013] | [-0.044, -0.009] | -0.010 |
| identity | 0.028 | 0.08 | -0.026 | [-0.042, -0.010] | [-0.101, +0.020] | -0.032 |
| action | 0.008 | 0.03 | -0.010 | [-0.027, +0.007] | [-0.040, +0.014] | -0.001 |
| authority | 0.027 | 0.10 | -0.001 | [-0.021, +0.020] | [-0.040, +0.028] | -0.013 |
| causal | 0.014 | 0.07 | -0.030 | [-0.044, -0.015] | [-0.070, +0.003] | -0.020 |
| dup | 0.012 | 0.01 | -0.014 | [-0.031, +0.005] | [-0.053, +0.017] | +0.036 |
| novelty | 0.509 | 0.99 | -0.091 | [-0.113, -0.070] | [-0.309, +0.052] | -0.066 |
| brevity | 0.516 | 0.62 | +0.042 | [+0.024, +0.065] | [+0.004, +0.138] | +0.037 |
| concreteness | 0.392 | 0.54 | -0.056 | [-0.076, -0.037] | [-0.170, +0.021] | -0.021 |

## Per-source associations (r)

| source | n | emotion | urgency | identity | action | authority | causal | dup | novelty | brevity | concreteness |
|---|---|---|---|---|---|---|---|---|---|---|---|
| hackernews_stories | 1000 | -0.006 | -0.029 | -0.002 | -0.038 | +0.015 | -0.011 | -0.077 | +0.118 | +0.113 | +0.091 |
| modelscope_hotsearch | 5887 | -0.020 | -0.031 | +0.013 | +0.001 | +0.013 | -0.012 | -0.018 | -0.005 | +0.041 | -0.008 |
| openalex_works | 2996 | -0.036 | -0.020 | -0.105 | -0.026 | -0.033 | -0.076 | +0.015 | -0.348 | -0.008 | -0.182 |
| stackexchange_q | 800 | n/a | -0.026 | -0.046 | +0.005 | n/a | -0.007 | -0.013 | -0.030 | +0.149 | -0.120 |

## Calibrated model

```
R_i = S_gen * exp( w . ztilde_i ),   ztilde = (z - mu_ref) / sd_ref
S_gen = 0.6998   (generation dt = 60 min, median attention survival)
reference corpus: modelscope_hotsearch+rss_news (n=7038)
w = [-0.0169, -0.0280, +0.0112, -0.0029, +0.0209, -0.0097, -0.0414, -0.0126, +0.0706, +0.0154]
```

| feature | w | HC1 SE | 95% CI |
|---|---|---|---|
| emotion | -0.0169 | 0.0101 | [-0.0352, +0.0038] |
| urgency | -0.0280 | 0.0092 | [-0.0461, -0.0101] |
| identity | +0.0112 | 0.0117 | [-0.0102, +0.0347] |
| action | -0.0029 | 0.0114 | [-0.0239, +0.0213] |
| authority | +0.0209 | 0.0132 | [-0.0054, +0.0470] |
| causal | -0.0097 | 0.0095 | [-0.0287, +0.0096] |
| dup | -0.0414 | 0.0151 | [-0.0731, -0.0134] |
| novelty | -0.0126 | 0.0163 | [-0.0464, +0.0182] |
| brevity | +0.0706 | 0.0124 | [+0.0462, +0.0944] |
| concreteness | +0.0154 | 0.0121 | [-0.0065, +0.0399] |

## Held-out validation (short-text calibration set)

| test | fitted R2 | fitted MAE | legacy v1 R2 | legacy v1 MAE |
|---|---|---|---|---|
| 5-fold CV | 0.0030 | 0.7911 | -0.0278 | 0.8059 |
| short-text fit -> scholarly test | -0.0073 | 0.5162 | - | - |
| leave-out hackernews_stories | 0.0098 | 0.8256 | -0.0539 | 0.8586 |
| leave-out modelscope_hotsearch | -0.0051 | 0.7902 | -0.0265 | 0.7993 |
| leave-out stackexchange_q | 0.0079 | 0.7828 | -0.0051 | 0.7884 |

Modelled R over all 11834 corpus items (reference scaling): p10 0.489 / p50 0.669 / p90 0.745, mean 0.624, fraction >= 1: 0.00000.

Generation-interval sensitivity: 30min median 0.837 (sticky stratum 0.920); 60min median 0.700 (sticky stratum 0.847); 120min median 0.490 (sticky stratum 0.717).
