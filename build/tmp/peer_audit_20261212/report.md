# Carrier-entropy proxy experiment (offline, no model calls)

- panel: LZY weibo-hotsearch, 483 documents / 4964 segments, vectors = bailu w2v 2026 (200d)
- compressor: top-k retrieval at k = 50%% of segments; three queries

| compressor | rho(CE,lost) | perm p | rho(unique,lost) | rho(shift,lost) | rho(imp,lost) | rho(CE,imp) | rho(CE,score) | partial rho(CE,lost\|score) |
|---|---|---|---|---|---|---|---|---|
| A_centroid | +0.7081 | 0.0000 | +0.5165 | +0.3375 | -0.0530 | -0.0458 | -0.7091 | +0.4690 |
| B_recency | +0.4378 | 0.0000 | +0.3188 | +0.2280 | -0.0558 | -0.0458 | -0.3316 | +0.2956 |
| C_title | +0.5019 | 0.0000 | +0.4013 | +0.2390 | +0.0077 | -0.0458 | -0.4537 | +0.3192 |

## P(lost) and importance by carrier-entropy quartile (equal-count rank buckets)

| compressor | Q1 | Q2 | Q3 | Q4 | trend rho | null mean/sd | frac CE=0 |
|---|---|---|---|---|---|---|---|
| A_centroid | 0.221 | 0.228 | 0.591 | 0.999 | +1.000 | -0.000/0.015 | 0.614 |
| B_recency | 0.345 | 0.336 | 0.529 | 0.829 | +0.800 | 0.000/0.015 | 0.614 |
| C_title | 0.319 | 0.318 | 0.525 | 0.876 | +0.800 | 0.000/0.015 | 0.614 |

## Mean checkable-value rate by the same quartiles

| compressor | Q1 | Q2 | Q3 | Q4 |
|---|---|---|---|---|
| A_centroid | 0.398 | 0.367 | 0.328 | 0.171 |
| B_recency | 0.398 | 0.367 | 0.328 | 0.171 |
| C_title | 0.398 | 0.367 | 0.328 | 0.171 |

## Document-clustered bootstrap, 95% CI (400 resamples over documents)

| compressor | rho(CE,lost) | rho(CE,imp) | rho(imp,lost) | value-rate Q4-Q1 |
|---|---|---|---|---|
| A_centroid | [+0.694, +0.721] | [-0.073, -0.014] | [-0.084, -0.023] | [-0.270, -0.175] |
| B_recency | [+0.407, +0.466] | [-0.078, -0.015] | [-0.086, -0.025] | [-0.269, -0.183] |
| C_title | [+0.475, +0.526] | [-0.079, -0.014] | [-0.021, +0.042] | [-0.264, -0.184] |

## Bias counterfactual (fixed k)

### A_centroid

| lambda | source | recall(checkable-value segs) | mean imp selected | mean CE selected |
|---|---|---|---|---|
| 0.00 | CE | 0.6251 | +0.0708 | 0.0025 |
| 0.25 | CE | 0.6244 | +0.0686 | 0.0050 |
| 0.50 | CE | 0.6288 | +0.0871 | 0.0502 |
| 1.00 | CE | 0.5644 | +0.0996 | 0.7565 |
| 2.00 | CE | 0.5186 | +0.0802 | 0.9621 |
| 4.00 | CE | 0.4853 | +0.0564 | 1.0218 |
| 0.00 | imp | 0.6251 | +0.0708 | 0.0025 |
| 0.25 | imp | 0.7025 | +0.2970 | 0.0059 |
| 0.50 | imp | 0.7594 | +0.4930 | 0.0171 |
| 1.00 | imp | 0.8308 | +0.7409 | 0.0934 |
| 2.00 | imp | 0.8613 | +0.9417 | 0.2495 |
| 4.00 | imp | 0.8592 | +1.0090 | 0.3630 |

### B_recency

| lambda | source | recall(checkable-value segs) | mean imp selected | mean CE selected |
|---|---|---|---|---|
| 0.00 | CE | 0.5942 | +0.0747 | 0.1525 |
| 0.25 | CE | 0.5781 | +0.0668 | 0.2843 |
| 0.50 | CE | 0.5451 | +0.0780 | 0.5654 |
| 1.00 | CE | 0.4854 | +0.0428 | 0.9255 |
| 2.00 | CE | 0.4525 | +0.0159 | 1.0028 |
| 4.00 | CE | 0.4161 | -0.0188 | 1.0322 |
| 0.00 | imp | 0.5942 | +0.0747 | 0.1525 |
| 0.25 | imp | 0.7025 | +0.3524 | 0.1607 |
| 0.50 | imp | 0.7686 | +0.5401 | 0.2089 |
| 1.00 | imp | 0.8319 | +0.7764 | 0.2878 |
| 2.00 | imp | 0.8528 | +0.9438 | 0.3849 |
| 4.00 | imp | 0.8540 | +1.0038 | 0.4394 |

### C_title

| lambda | source | recall(checkable-value segs) | mean imp selected | mean CE selected |
|---|---|---|---|---|
| 0.00 | CE | 0.6313 | -0.0040 | 0.0896 |
| 0.25 | CE | 0.6319 | +0.0045 | 0.1687 |
| 0.50 | CE | 0.6126 | +0.0031 | 0.3217 |
| 1.00 | CE | 0.5620 | +0.0154 | 0.8540 |
| 2.00 | CE | 0.5125 | -0.0166 | 0.9752 |
| 4.00 | CE | 0.4714 | -0.0537 | 1.0201 |
| 0.00 | imp | 0.6313 | -0.0040 | 0.0896 |
| 0.25 | imp | 0.7152 | +0.2297 | 0.0938 |
| 0.50 | imp | 0.7776 | +0.4047 | 0.1077 |
| 1.00 | imp | 0.8489 | +0.7136 | 0.1803 |
| 2.00 | imp | 0.8652 | +0.9335 | 0.3150 |
| 4.00 | imp | 0.8609 | +1.0066 | 0.4044 |

