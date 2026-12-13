# transmission_vars2_20261212: machine tables

## Coverage

| tier | planned | achieved | frac |
|---|---:|---:|---:|
| pt | 640 | 640 | 1.0 |
| topo | 952 | 952 | 1.0 |
| xl | 384 | 384 | 1.0 |
| knob | 576 | 576 | 1.0 |
| s_pt | 320 | 320 | 1.0 |
| s_topo | 256 | 256 | 1.0 |
| s_knob | 64 | 64 | 1.0 |

## Cell levels and half-lives (smoothed estimator, payload-cluster bootstrap)

### pt

| cell | R1 | R4 | R8 | H [95% CI] | R2 fit |
|---|---:|---:|---:|---|---:|
| numeric | 0.9769 | 0.9 | 0.9 | 66.5427 [31.0745, 310.5236] | 0.6761 |
| entities | 0.9923 | 0.9923 | 0.9769 | 310.5236 [101.8734, 500.0] | 0.5714 |
| tabular | 0.9923 | 0.9308 | 0.9154 | 60.8527 [25.9959, 500.0] | 0.7474 |
| procedural | 0.9923 | 0.9923 | 0.9923 | 500.0 [500.0, 500.0] | None |
| narrative | 0.9923 | 0.9923 | 0.9923 | 500.0 [500.0, 500.0] | None |

| H paired contrast | mean | 95% CI | excludes 0 |
|---|---:|---|---|
| dH[numeric-narrative] | -400.9878 | [-468.9255, -189.4764] | **YES** |
| dH[entities-narrative] | -168.0463 | [-398.1266, 0.0] | no |
| dH[tabular-narrative] | -394.4837 | [-474.7351, 0.0] | no |
| dH[procedural-narrative] | 0.0 | [0.0, 0.0] | no |

| R8 paired contrast | mean | 95% CI | excludes 0 |
|---|---:|---|---|
| dR8[numeric-narrative] | -0.094 | [-0.2, -0.0154] | **YES** |
| dR8[entities-narrative] | -0.0157 | [-0.0462, 0.0] | no |
| dR8[tabular-narrative] | -0.0775 | [-0.1692, -0.015] | **YES** |
| dR8[procedural-narrative] | 0.0 | [0.0, 0.0] | no |

Level-vs-slope (payload-cluster LOO deviance, lower is better): best = **M_slope**; M0 330.0, M_level 301.885, M_slope 297.674, M_both 299.894

### s_pt

| cell | R1 | R4 | R8 | H [95% CI] | R2 fit |
|---|---:|---:|---:|---|---:|
| numeric | 0.8333 | 0.4697 | 0.4697 | 8.7805 [3.4784, 37.4036] | 0.7385 |
| entities | 0.9242 | 0.8636 | 0.803 | 35.008 [14.4021, 155.2523] | 0.9525 |
| tabular | 0.5 | 0.5 | 0.4697 | 58.2054 [20.5675, 500.0] | 0.7619 |
| procedural | 0.8636 | 0.8636 | 0.6818 | 16.9179 [5.7167, 150.3999] | 0.8559 |
| narrative | 0.9545 | 0.4091 | 0.2576 | 4.5776 [1.6824, 10.664] | 0.8545 |

| H paired contrast | mean | 95% CI | excludes 0 |
|---|---:|---|---|
| dH[numeric-narrative] | 6.8534 | [-3.3676, 32.952] | no |
| dH[entities-narrative] | 52.7832 | [9.1605, 162.0735] | **YES** |
| dH[tabular-narrative] | 188.9858 | [9.4647, 498.0955] | **YES** |
| dH[procedural-narrative] | 34.4022 | [0.0349, 150.2262] | **YES** |

| R8 paired contrast | mean | 95% CI | excludes 0 |
|---|---:|---|---|
| dR8[numeric-narrative] | 0.2255 | [-0.122, 0.5455] | no |
| dR8[entities-narrative] | 0.5554 | [0.2121, 0.8485] | **YES** |
| dR8[tabular-narrative] | 0.2231 | [-0.1212, 0.5455] | no |
| dR8[procedural-narrative] | 0.4252 | [0.1212, 0.7273] | **YES** |

Level-vs-slope (payload-cluster LOO deviance, lower is better): best = **M_slope**; M0 849.548, M_level 852.678, M_slope 844.903, M_both 862.398

### topo

| cell | R1 | R4 | R8 | H [95% CI] | R2 fit |
|---|---:|---:|---:|---|---:|
| line | 0.9615 | 0.9462 | 0.9462 | 500.0 [169.0938, 500.0] | 0.3333 |
| star_lin | 0.9848 | 0.9848 | 0.9848 | 500.0 [500.0, 500.0] | None |
| star_pop | 0.9845 | 0.9948 | 0.9948 | 500.0 [368.7237, 500.0] | 0.0159 |
| tree | 0.9848 | 0.9786 | None | 452.4577 [61.6535, 500.0] | 0.322 |
| conv_merge | 0.9615 | 0.9615 | 0.9462 | 225.6145 [73.9785, 500.0] | 0.7619 |
| conv_relay | 0.9767 | 0.9663 | 0.9456 | 158.6715 [68.5575, 500.0] | 0.9337 |

| H paired contrast | mean | 95% CI | excludes 0 |
|---|---:|---|---|
| dH[star_lin-line] | 77.5872 | [0.0, 330.9062] | no |
| dH[star_pop-line] | 72.4251 | [0.0, 330.9062] | no |
| dH[tree-line] | -68.9133 | [-430.7761, 326.6973] | no |
| dH[conv_merge-line] | -139.8257 | [-426.0215, 325.3599] | no |
| dH[conv_relay-line] | -199.9644 | [-434.4929, 235.9328] | no |
| dH[conv_merge-star_lin] | -217.4129 | [-426.0215, 0.0] | no |

| R4 paired contrast | mean | 95% CI | excludes 0 |
|---|---:|---|---|
| dR4[star_lin-line] | 0.0384 | [-0.0075, 0.1002] | no |
| dR4[star_pop-line] | 0.0484 | [0.0025, 0.1102] | **YES** |
| dR4[tree-line] | 0.0321 | [-0.002, 0.0676] | no |
| dR4[conv_merge-line] | 0.015 | [0.0, 0.0462] | no |
| dR4[conv_relay-line] | 0.0198 | [0.0041, 0.0513] | **YES** |
| dR4[conv_merge-star_lin] | -0.0234 | [-0.0848, 0.0075] | no |

| R8 paired contrast | mean | 95% CI | excludes 0 |
|---|---:|---|---|
| dR8[star_lin-line] | 0.0382 | [-0.0075, 0.1006] | no |
| dR8[star_pop-line] | 0.0482 | [0.0025, 0.1106] | **YES** |
| dR8[conv_merge-line] | -0.0003 | [-0.0462, 0.0462] | no |
| dR8[conv_relay-line] | -0.0008 | [-0.0415, 0.0354] | no |
| dR8[conv_merge-star_lin] | -0.0386 | [-0.1002, 0.0075] | no |

Level-vs-slope (payload-cluster LOO deviance, lower is better): best = **M_both**; M0 640.511, M_level 634.983, M_slope 619.414, M_both 617.351

### knob

| cell | R1 | R4 | R8 | H [95% CI] | R2 fit |
|---|---:|---:|---:|---|---:|
| base | 0.9848 | 0.9545 | 0.9545 | 266.1469 [85.8831, 500.0] | 0.3333 |
| topp90 | 0.9848 | 0.9545 | 0.9545 | 155.2523 [50.0985, 500.0] | 0.5714 |
| topp100 | 0.9545 | 0.9545 | 0.9545 | 500.0 [500.0, 500.0] | None |
| rp115 | 0.8636 | 0.803 | 0.7424 | 28.6622 [12.7423, 120.3199] | 0.8027 |
| cap40 | 0.9848 | 0.9848 | 0.9848 | 500.0 [500.0, 500.0] | None |
| cap80 | 0.9545 | 0.9545 | 0.9545 | 500.0 [500.0, 500.0] | None |
| cap120 | 0.9848 | 0.9545 | 0.9545 | 124.2019 [40.0788, 500.0] | 0.7143 |
| copy_exact | 0.9848 | 0.9848 | 0.9848 | 500.0 [500.0, 500.0] | None |
| para_strict | 0.9848 | 0.9545 | 0.9545 | 124.2019 [40.0788, 500.0] | 0.7143 |

| H paired contrast | mean | 95% CI | excludes 0 |
|---|---:|---|---|
| dH[topp90-base] | -53.8181 | [-110.8945, 0.0] | no |
| dH[topp100-base] | 189.8365 | [0.0, 414.1169] | no |
| dH[rp115-base] | -260.6772 | [-483.1534, -45.308] | **YES** |
| dH[cap40-base] | 189.8365 | [0.0, 414.1169] | no |
| dH[cap80-base] | 189.8365 | [0.0, 414.1169] | no |
| dH[cap120-base] | -81.9249 | [-459.9212, 414.1169] | no |
| dH[copy_exact-base] | 189.8365 | [0.0, 414.1169] | no |
| dH[para_strict-base] | -74.9558 | [-459.9212, 414.1169] | no |

| R8 paired contrast | mean | 95% CI | excludes 0 |
|---|---:|---|---|
| dR8[topp90-base] | 0.0 | [0.0, 0.0] | no |
| dR8[topp100-base] | 0.0 | [0.0, 0.0] | no |
| dR8[rp115-base] | -0.2198 | [-0.3939, -0.0606] | **YES** |
| dR8[cap40-base] | 0.0324 | [0.0, 0.0909] | no |
| dR8[cap80-base] | 0.0 | [0.0, 0.0] | no |
| dR8[cap120-base] | 0.0029 | [-0.0614, 0.0909] | no |
| dR8[copy_exact-base] | 0.0324 | [0.0, 0.0909] | no |
| dR8[para_strict-base] | 0.0 | [-0.0909, 0.0909] | no |

Level-vs-slope (payload-cluster LOO deviance, lower is better): best = **M0**; M0 386.759, M_level 437.872, M_slope 407.828, M_both 436.63

### xl

| cell | R1 | R4 | R8 | H [95% CI] | R2 fit |
|---|---:|---:|---:|---|---:|
| zh8 | 0.9462 | 0.8538 | 0.8538 | 49.6477 [28.9225, 134.6848] | 0.728 |
| en8 | 0.9923 | 0.9769 | 0.9769 | 310.5236 [101.8734, 500.0] | 0.5714 |
| rt | 0.9462 | 0.9154 | 0.7 | 14.2656 [10.2498, 22.8034] | 0.7728 |

| R8 paired contrast | mean | 95% CI | excludes 0 |
|---|---:|---|---|
| dR8[en8-zh8] | 0.1242 | [0.0612, 0.2] | **YES** |
| dR8[rt-zh8] | -0.1533 | [-0.2312, -0.0769] | **YES** |

Level-vs-slope (payload-cluster LOO deviance, lower is better): best = **M_slope**; M0 468.833, M_level 458.223, M_slope 434.189, M_both 444.052

### s_topo

| cell | R1 | R4 | R8 | H [95% CI] | R2 fit |
|---|---:|---:|---:|---|---:|
| line | 0.8636 | 0.7121 | 0.6818 | 24.925 [10.0782, 124.2019] | 0.7433 |
| star_lin | 0.9848 | 0.8636 | 0.8333 | 31.8853 [9.9023, 500.0] | 0.6766 |
| star_pop | 0.9021 | 0.799 | 0.7371 | 39.1196 [10.7134, 500.0] | 0.4759 |

| H paired contrast | mean | 95% CI | excludes 0 |
|---|---:|---|---|
| dH[star_lin-line] | 72.943 | [-75.9742, 470.4451] | no |
| dH[star_pop-line] | 109.171 | [-72.1555, 481.7407] | no |

| R4 paired contrast | mean | 95% CI | excludes 0 |
|---|---:|---|---|
| dR4[star_lin-line] | 0.1511 | [0.0, 0.3939] | no |
| dR4[star_pop-line] | 0.0861 | [-0.0312, 0.2378] | no |

| R8 paired contrast | mean | 95% CI | excludes 0 |
|---|---:|---|---|
| dR8[star_lin-line] | 0.1511 | [0.0303, 0.3333] | **YES** |
| dR8[star_pop-line] | 0.0546 | [-0.115, 0.2166] | no |

### s_knob

| cell | R1 | R4 | R8 | H [95% CI] | R2 fit |
|---|---:|---:|---:|---|---:|
| copy_exact | 0.9848 | 0.8636 | 0.8636 | 29.5549 [8.4234, 500.0] | 0.7143 |

## Value-kind retention by hop (pt block, pooled styles)

| hop | num | date | entity | key | n |
|---:|---:|---:|---:|---:|---:|
| 1 | 0.9938 | 0.9815 | 0.9938 | 0.9938 | 80 |
| 2 | 0.9938 | 0.9815 | 0.9691 | 0.9815 | 80 |
| 3 | 0.9815 | 0.9815 | 0.9444 | 0.9568 | 80 |
| 4 | 0.9815 | 0.9815 | 0.9444 | 0.9444 | 80 |
| 5 | 0.9815 | 0.9691 | 0.9444 | 0.9444 | 80 |
| 6 | 0.9815 | 0.9691 | 0.9444 | 0.9444 | 80 |
| 7 | 0.9815 | 0.9691 | 0.9444 | 0.9321 | 80 |
| 8 | 0.9815 | 0.9691 | 0.9444 | 0.9321 | 80 |

## Mutation (conditional sibling transmission)

| topology | groups | child values | mutation rate | sibling disagreement |
|---|---:|---:|---:|---:|
| topo:star | 64 | 768 | 0.0026 | 0.0078 |
| topo:tree | 56 | 442 | 0.0045 | 0.0089 |
| s_topo:star | 64 | 708 | 0.1088 | 0.2188 |

## Convergence decomposition (retention by hop)

| metric | h1 | h2 | h3 | h4 | h5 | h6 | h7 | h8 |
|---|---|---|---|---|---|---|---|---|
| merge | 3.875 | 3.875 | 3.875 | 3.875 | 3.8125 | 3.8125 | 3.8125 | 3.8125 |
| relay | 3.9167 | 3.875 | 3.875 | 3.875 | 3.8333 | 3.8125 | 3.8125 | 3.7917 |
| best | 3.9375 | 3.875 | 3.875 | 3.875 | 3.875 | 3.8125 | 3.8125 | 3.8125 |
| majority | 3.9375 | 3.875 | 3.875 | 3.875 | 3.8125 | 3.8125 | 3.8125 | 3.8125 |

| convergence contrast | mean | 95% CI | excludes 0 |
|---|---:|---|---|
| h4|merge-line | 0.0162 | [0.0, 0.0462] | no |
| h4|merge-relay | -0.0048 | [-0.0051, -0.0041] | **YES** |
| h4|merge-maj | 0.0 | [0.0, 0.0] | no |
| h4|merge-best | 0.0 | [0.0, 0.0] | no |
| h4|merge | 0.9622 | [0.9, 0.9923] | **YES** |
| h4|line | 0.9459 | [0.8846, 0.9923] | **YES** |
| h8|merge-line | 0.0005 | [-0.0462, 0.0462] | no |
| h8|merge-relay | 0.0008 | [-0.0049, 0.0109] | no |
| h8|merge-maj | 0.0 | [0.0, 0.0] | no |
| h8|merge-best | 0.0 | [0.0, 0.0] | no |
| h8|merge | 0.9464 | [0.8846, 0.9923] | **YES** |
| h8|line | 0.9459 | [0.8846, 0.9923] | **YES** |

## Decoding cells: output length and truncation

| cell | n | mean chars | truncation rate | mean kept |
|---|---:|---:|---:|---:|
| base | 64 | 36.3 | 0.0 | 3.891 |
| cap120 | 64 | 35.9 | 0.0 | 3.922 |
| cap40 | 64 | 36.5 | 0.0 | 4.0 |
| cap80 | 64 | 36.7 | 0.0 | 3.875 |
| copy_exact | 128 | 38.0 | 0.0 | 3.844 |
| para_strict | 64 | 42.4 | 0.0 | 3.922 |
| rp115 | 64 | 44.3 | 0.0 | 3.281 |
| topp100 | 64 | 35.9 | 0.0 | 3.875 |
| topp90 | 64 | 36.0 | 0.0 | 3.906 |

## Per-kind R8 within each payload style

| style | num | date | entity | key | n |
|---|---:|---:|---:|---:|---:|
| numeric | 0.9706 | 0.9118 | 0.7941 | 0.8529 | 16 |
| entities | 0.9706 | 0.9706 | 0.9706 | 0.9118 | 16 |
| tabular | 0.9118 | 0.9118 | 0.9118 | 0.8529 | 16 |
| procedural | 0.9706 | 0.9706 | 0.9706 | 0.9706 | 16 |
| narrative | 0.9706 | 0.9706 | 0.9706 | 0.9706 | 16 |

## SmolLM2 copy-exact vs paraphrase (hop 8, same payloads)

copy_exact R8 0.8636, line(paraphrase) R8 0.6818, difference 0.1818 [-0.2424, 0.5462] over 8 payloads

## SmolLM2 truncation diagnostic

| finish | n | mean kept | mean chars |
|---|---:|---:|---:|
| stop | 577 | 3.024 | 39.5 |
| length | 63 | 2.127 | 71.1 |

## Cross-lingual round trip

| quantity | value |
|---|---:|
| R2 | 0.9154 |
| R3 | 0.9154 |
| R5 | 0.9154 |
| R6 | 0.7154 |
| R8 | 0.7 |
| zh2en_loss | 0.0 |
| en_leg_loss | 0.0 |
| en2zh_change | -0.2 |
| net_roundtrip_loss | 0.2 |
| zh8_2to6_loss | 0.0615 |
| en8_2to6_loss | 0.0154 |

* zh2en_loss: -0.0001 [-0.0462, 0.0462]
* en2zh_change: -0.1986 [-0.2615, -0.1231]
* net_roundtrip_loss: 0.1985 [0.1077, 0.2923]
* excess_vs_zh8: 0.1369 [0.0308, 0.2462]
