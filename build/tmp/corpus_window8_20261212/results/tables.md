### Achieved coverage

| model | block | T | kind | lang | planned chains | achieved | frac |
|---|---|---:|---|---|---:|---:|---:|
| `qwen1.5b` | deep | 0.0 | `code` | zh_formal | 8 | 8 | 1.0 |
| `qwen1.5b` | deep | 0.0 | `dialect` | zh_formal | 8 | 8 | 1.0 |
| `qwen1.5b` | deep | 0.0 | `hotsearch` | zh_formal | 8 | 8 | 1.0 |
| `qwen1.5b` | deep | 0.0 | `product_title` | zh_formal | 8 | 8 | 1.0 |
| `qwen1.5b` | deep | 0.7 | `code` | zh_formal | 8 | 8 | 1.0 |
| `qwen1.5b` | deep | 0.7 | `dialect` | zh_formal | 8 | 8 | 1.0 |
| `qwen1.5b` | deep | 0.7 | `hotsearch` | zh_formal | 8 | 8 | 1.0 |
| `qwen1.5b` | deep | 0.7 | `product_title` | zh_formal | 8 | 8 | 1.0 |
| `qwen1.5b` | lang | 0.7 | `dialect` | en_formal | 24 | 24 | 1.0 |
| `qwen1.5b` | lang | 0.7 | `dialect` | mixed_formal | 24 | 24 | 1.0 |
| `qwen1.5b` | lang | 0.7 | `hotsearch` | en_formal | 24 | 24 | 1.0 |
| `qwen1.5b` | lang | 0.7 | `hotsearch` | mixed_formal | 24 | 24 | 1.0 |
| `qwen1.5b` | main | 0.0 | `code` | zh_formal | 24 | 24 | 1.0 |
| `qwen1.5b` | main | 0.0 | `dialect` | zh_formal | 24 | 24 | 1.0 |
| `qwen1.5b` | main | 0.0 | `hotsearch` | zh_formal | 24 | 24 | 1.0 |
| `qwen1.5b` | main | 0.0 | `product_title` | zh_formal | 24 | 24 | 1.0 |
| `qwen1.5b` | main | 0.7 | `code` | zh_formal | 24 | 24 | 1.0 |
| `qwen1.5b` | main | 0.7 | `dialect` | zh_formal | 24 | 24 | 1.0 |
| `qwen1.5b` | main | 0.7 | `hotsearch` | zh_formal | 24 | 24 | 1.0 |
| `qwen1.5b` | main | 0.7 | `product_title` | zh_formal | 24 | 24 | 1.0 |
| `smollm2-1.7b` | lang | 0.7 | `dialect` | en_formal | 8 | 8 | 1.0 |
| `smollm2-1.7b` | lang | 0.7 | `dialect` | mixed_formal | 8 | 8 | 1.0 |
| `smollm2-1.7b` | lang | 0.7 | `dialect` | zh_formal | 8 | 8 | 1.0 |
| `smollm2-1.7b` | lang | 0.7 | `hotsearch` | en_formal | 8 | 8 | 1.0 |
| `smollm2-1.7b` | lang | 0.7 | `hotsearch` | mixed_formal | 8 | 8 | 1.0 |
| `smollm2-1.7b` | main | 0.0 | `code` | zh_formal | 16 | 0 | 0.0 |
| `smollm2-1.7b` | main | 0.0 | `dialect` | zh_formal | 16 | 0 | 0.0 |
| `smollm2-1.7b` | main | 0.0 | `hotsearch` | zh_formal | 16 | 0 | 0.0 |
| `smollm2-1.7b` | main | 0.0 | `product_title` | zh_formal | 16 | 0 | 0.0 |
| `smollm2-1.7b` | main | 0.7 | `code` | zh_formal | 16 | 16 | 1.0 |
| `smollm2-1.7b` | main | 0.7 | `dialect` | zh_formal | 16 | 16 | 1.0 |
| `smollm2-1.7b` | main | 0.7 | `hotsearch` | zh_formal | 16 | 16 | 1.0 |
| `smollm2-1.7b` | main | 0.7 | `product_title` | zh_formal | 16 | 16 | 1.0 |

### Cell retention and half-life (window block)

| model | block | T | kind | n | R1 | R4 | R8 | dR8 vs hotsearch | dR8 95% CI | H | H 95% CI | censored |
|---|---|---:|---|---:|---:|---:|---:|---:|---|---:|---|---:|
| `qwen` | deep | 0.0 | `code` | 8 | 0.985 | 0.955 | 0.955 | 0.030 | [0.000, 0.091] | 386.71 | [124.79, 500.00] | False |
| `qwen` | deep | 0.0 | `dialect` | 8 | 0.955 | 0.924 | 0.924 | 0.000 | [-0.091, 0.091] | 500.00 | [313.96, 500.00] | True |
| `qwen` | deep | 0.0 | `hotsearch` | 8 | 0.955 | 0.924 | 0.924 | 0.000 | [—, —] | 500.00 | [313.96, 500.00] | True |
| `qwen` | deep | 0.0 | `product_title` | 8 | 0.773 | 0.773 | 0.773 | -0.151 | [-0.212, -0.061] | 214.22 | [65.61, 500.00] | False |
| `qwen` | deep | 0.7 | `code` | 8 | 0.955 | 0.773 | 0.773 | 0.000 | [-0.182, 0.151] | 71.41 | [33.74, 500.00] | False |
| `qwen` | deep | 0.7 | `dialect` | 8 | 0.924 | 0.773 | 0.682 | -0.091 | [-0.212, 0.030] | 65.53 | [40.50, 140.03] | False |
| `qwen` | deep | 0.7 | `hotsearch` | 8 | 0.924 | 0.833 | 0.773 | 0.000 | [—, —] | 54.86 | [34.98, 128.62] | False |
| `qwen` | deep | 0.7 | `product_title` | 8 | 0.773 | 0.742 | 0.682 | -0.091 | [-0.242, 0.061] | 38.18 | [18.99, 154.01] | False |
| `qwen` | main | 0.0 | `code` | 24 | 0.995 | 0.974 | 0.974 | 0.041 | [0.000, 0.103] | 185.34 | [60.47, 500.00] | False |
| `qwen` | main | 0.0 | `dialect` | 24 | 0.964 | 0.943 | 0.943 | 0.010 | [-0.062, 0.093] | 384.68 | [125.41, 500.00] | False |
| `qwen` | main | 0.0 | `hotsearch` | 24 | 0.964 | 0.933 | 0.933 | 0.000 | [—, —] | 255.06 | [82.18, 500.00] | False |
| `qwen` | main | 0.0 | `product_title` | 24 | 0.747 | 0.717 | 0.717 | -0.216 | [-0.247, -0.155] | 91.85 | [29.29, 500.00] | False |
| `qwen` | main | 0.7 | `code` | 24 | 0.943 | 0.840 | 0.768 | -0.041 | [-0.113, 0.021] | 27.43 | [17.65, 55.05] | False |
| `qwen` | main | 0.7 | `dialect` | 24 | 0.933 | 0.861 | 0.799 | -0.010 | [-0.093, 0.051] | 27.03 | [16.60, 62.24] | False |
| `qwen` | main | 0.7 | `hotsearch` | 24 | 0.933 | 0.871 | 0.809 | 0.000 | [—, —] | 38.42 | [25.23, 76.39] | False |
| `qwen` | main | 0.7 | `product_title` | 24 | 0.809 | 0.768 | 0.727 | -0.083 | [-0.155, -0.021] | 44.65 | [29.43, 91.52] | False |
| `smol` | main | 0.0 | `code` | 0 | — | — | — | — | [—, —] | — | [—, —] | — |
| `smol` | main | 0.0 | `dialect` | 0 | — | — | — | — | [—, —] | — | [—, —] | — |
| `smol` | main | 0.0 | `hotsearch` | 0 | — | — | — | — | [—, —] | — | [—, —] | — |
| `smol` | main | 0.0 | `product_title` | 0 | — | — | — | — | [—, —] | — | [—, —] | — |
| `smol` | main | 0.7 | `code` | 16 | 0.669 | 0.269 | 0.146 | -0.446 | [-0.661, -0.215] | 3.16 | [1.22, 7.00] | False |
| `smol` | main | 0.7 | `dialect` | 16 | 0.992 | 0.839 | 0.654 | 0.061 | [-0.262, 0.369] | 10.55 | [5.12, 34.53] | False |
| `smol` | main | 0.7 | `hotsearch` | 16 | 0.977 | 0.731 | 0.592 | 0.000 | [—, —] | 9.45 | [6.48, 15.44] | False |
| `smol` | main | 0.7 | `product_title` | 16 | 0.792 | 0.331 | 0.254 | -0.339 | [-0.462, -0.200] | 4.58 | [2.76, 7.24] | False |

### 16-hop extension (Qwen)

| T | kind | n | R8 | R16 | H16 | H16 95% CI | H8 |
|---:|---|---:|---:|---:|---:|---|---:|
| 0.0 | `code` | 8 | 0.955 | 0.955 | 386.71 | [124.79, 500.00] | 185.34 |
| 0.0 | `dialect` | 8 | 0.924 | 0.924 | 500.00 | [313.96, 500.00] | 384.68 |
| 0.0 | `hotsearch` | 8 | 0.924 | 0.924 | 500.00 | [313.96, 500.00] | 255.06 |
| 0.0 | `product_title` | 8 | 0.773 | 0.742 | 214.22 | [65.61, 500.00] | 91.85 |
| 0.7 | `code` | 8 | 0.773 | 0.742 | 71.41 | [33.74, 500.00] | 27.43 |
| 0.7 | `dialect` | 8 | 0.682 | 0.682 | 65.53 | [40.50, 140.03] | 27.03 |
| 0.7 | `hotsearch` | 8 | 0.773 | 0.773 | 54.86 | [34.98, 128.62] | 38.42 |
| 0.7 | `product_title` | 8 | 0.682 | 0.561 | 38.18 | [18.99, 154.01] | 44.65 |

### Level vs slope (binomial ML, AIC / payload LOO)

| stratum | model | params | AIC | AICc | LOO logloss | dLOO vs M_level | dAIC vs M_level |
|---|---|---:|---:|---:|---:|---:|---:|
| `qwen1.5b|deep|T0.0` | M0 | 2 | 1277.32 | 1277.35 | 654.675 | -28.108 | 129.91 |
| `qwen1.5b|deep|T0.0` | M_level | 5 | 1147.41 | 1147.52 | 682.783 | 0.0 | 0.0 |
| `qwen1.5b|deep|T0.0` | M_slope **best** | 5 | 1187.31 | 1187.43 | 633.031 | -49.752 | 39.9 |
| `qwen1.5b|deep|T0.0` | M_both | 8 | 1152.69 | 1152.98 | 684.327 | 1.544 | 5.28 |
| `qwen1.5b|deep|T0.7` | M0 **best** | 2 | 2207.84 | 2207.86 | 1123.304 | -32.519 | 14.23 |
| `qwen1.5b|deep|T0.7` | M_level | 5 | 2193.61 | 2193.73 | 1155.823 | 0.0 | 0.0 |
| `qwen1.5b|deep|T0.7` | M_slope | 5 | 2197.92 | 2198.04 | 1150.09 | -5.733 | 4.31 |
| `qwen1.5b|deep|T0.7` | M_both | 8 | 2198.97 | 2199.26 | 1158.954 | 3.131 | 5.36 |
| `qwen1.5b|main|T0.0` | M0 | 2 | 1967.26 | 1967.28 | 998.436 | 68.207 | 317.58 |
| `qwen1.5b|main|T0.0` | M_level | 5 | 1649.68 | 1649.76 | 930.229 | 0.0 | 0.0 |
| `qwen1.5b|main|T0.0` | M_slope **best** | 5 | 1759.57 | 1759.65 | 923.15 | -7.079 | 109.89 |
| `qwen1.5b|main|T0.0` | M_both | 8 | 1655.27 | 1655.46 | 935.814 | 5.585 | 5.59 |
| `qwen1.5b|main|T0.7` | M0 | 2 | 2778.46 | 2778.48 | 1398.309 | 1.811 | 27.86 |
| `qwen1.5b|main|T0.7` | M_level **best** | 5 | 2750.6 | 2750.68 | 1396.498 | 0.0 | 0.0 |
| `qwen1.5b|main|T0.7` | M_slope | 5 | 2766.38 | 2766.46 | 1400.801 | 4.303 | 15.78 |
| `qwen1.5b|main|T0.7` | M_both | 8 | 2754.52 | 2754.7 | 1398.352 | 1.854 | 3.92 |
| `smollm2-1.7b|main|T0.7` | M0 | 2 | 2628.99 | 2629.01 | 1327.17 | 160.059 | 387.38 |
| `smollm2-1.7b|main|T0.7` | M_level **best** | 5 | 2241.61 | 2241.72 | 1167.111 | 0.0 | 0.0 |
| `smollm2-1.7b|main|T0.7` | M_slope | 5 | 2267.49 | 2267.61 | 1199.472 | 32.361 | 25.88 |
| `smollm2-1.7b|main|T0.7` | M_both | 8 | 2193.66 | 2193.94 | 1174.445 | 7.334 | -47.95 |

### Fitted kind parameters (Qwen, T=0.7, 8 hops)

| model | kind order | a_k | lambda_k | H_k |
|---|---|---|---|---|
| M_level | code, dialect, hotsearch, product_title | [0.9006, 0.9287, 0.9313, 0.8277] | [0.02298] | 30.17 |
| M_slope | code, dialect, hotsearch, product_title | [0.8977] | [0.02427, 0.01732, 0.01326, 0.03877] | [28.56, 40.01, 52.26, 17.88] |
| M_both | code, dialect, hotsearch, product_title | [0.9147, 0.9378, 0.9212, 0.8102] | [0.02853, 0.02679, 0.0188, 0.01588] | [24.3, 25.87, 36.88, 43.65] |

### Language block (Qwen, T=0.7, 8 hops)

| kind | lang | R8 | R8 95% CI | H | lambda | dR8 vs zh | dR8 95% CI |
|---|---|---:|---|---:|---:|---:|---|
| `hotsearch` | zh | 0.809 | [0.747, 0.871] | 38.42 | -0.01804 | — | — |
| `hotsearch` | en | 0.809 | [0.717, 0.881] | 23.35 | -0.02969 | 0.000 | [-0.1443, 0.1134] |
| `hotsearch` | mixed | 0.758 | [0.665, 0.851] | 33.82 | -0.0205 | -0.051 | [-0.1443, 0.0412] |
| `dialect` | zh | 0.799 | [0.706, 0.892] | 27.03 | -0.02565 | — | — |
| `dialect` | en | 0.624 | [0.490, 0.768] | 12.37 | -0.05605 | -0.175 | [-0.2477, -0.0928] |
| `dialect` | mixed | 0.768 | [0.716, 0.820] | 29.09 | -0.02383 | -0.031 | [-0.1237, 0.0619] |

### Language: level vs slope (binomial LOO)

| kind | model | params | AIC | LOO logloss | vs same |
|---|---|---:|---:|---:|---:|
| `hotsearch` | same | 2 | 1134.26 | 570.576 |  |
| `hotsearch` | sep_level | 3 | 1132.0 | 572.089 | 1.513 |
| `hotsearch` | sep_slope | 3 | 1135.97 | 575.788 | 5.212 |
| `hotsearch` | sep_both | 4 | 1132.04 | 573.51 | 2.934 |
| `dialect` | same | 2 | 1541.77 | 791.032 |  |
| `dialect` | sep_level | 3 | 1508.87 | 775.938 | -15.094 |
| `dialect` | sep_slope | 3 | 1497.7 | 772.026 | -19.006 |
| `dialect` | sep_both | 4 | 1498.44 | 771.87 | -19.162 |

### Value retention by generation (Qwen, T=0.7, main)

| gen | topic | rank | heat | date |
|---:|---:|---:|---:|---:|
| 1 | 0.990 | 0.708 | 0.969 | 0.969 |
| 2 | 0.958 | 0.594 | 0.927 | 0.969 |
| 3 | 0.938 | 0.615 | 0.917 | 0.948 |
| 4 | 0.927 | 0.594 | 0.896 | 0.938 |
| 5 | 0.917 | 0.552 | 0.833 | 0.917 |
| 6 | 0.917 | 0.542 | 0.833 | 0.906 |
| 7 | 0.917 | 0.521 | 0.802 | 0.896 |
| 8 | 0.917 | 0.510 | 0.792 | 0.896 |

### Rank notation (Qwen, T=0.7, main)

| gen | n | rank kept (frozen) | rank kept (any notation) | notation-only |
|---:|---:|---:|---:|---:|
| 1 | 96 | 0.708 | 0.792 | 0.083 |
| 2 | 96 | 0.594 | 0.781 | 0.188 |
| 3 | 96 | 0.615 | 0.781 | 0.167 |
| 4 | 96 | 0.594 | 0.781 | 0.188 |
| 5 | 96 | 0.552 | 0.792 | 0.240 |
| 6 | 96 | 0.542 | 0.792 | 0.250 |
| 7 | 96 | 0.521 | 0.781 | 0.260 |
| 8 | 96 | 0.510 | 0.781 | 0.271 |

### Value retention at hop 8 by kind (Qwen, T=0.7)

| kind | topic | rank | heat | date |
|---|---:|---:|---:|---:|
| `code` | 0.891 | 0.719 | 0.891 | 0.818 |
| `dialect` | 0.979 | 0.599 | 0.891 | 0.953 |
| `hotsearch` | 1.000 | 0.703 | 0.750 | 1.000 |
| `product_title` | 0.870 | 0.297 | 0.953 | 0.948 |
