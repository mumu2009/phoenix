## per-cell listwise
| model | cell | n | items | agree | lo | hi | tau | top1 | t1 lo | t1 hi | perms | modal share | modal agree | excess over fixed |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| qwen25-1.5b | lw3_en_direct | 200 | 200 | 0.492 | 0.435 | 0.550 | -0.015 | 0.485 | 0.415 | 0.555 | 1 | 1.000 | 0.492 | 0.000 |
| qwen25-1.5b | lw3_en_json | 200 | 200 | 0.500 | 0.440 | 0.552 | 0.000 | 0.500 | 0.430 | 0.570 | 4 | 0.770 | 0.507 | -0.007 |
| qwen25-1.5b | lw3_zh_direct | 187 | 187 | 0.511 | 0.449 | 0.575 | 0.021 | 0.513 | 0.444 | 0.588 | 3 | 0.941 | 0.508 | 0.003 |
| qwen25-1.5b | lw5_en_cot | 196 | 196 | 0.529 | 0.491 | 0.567 | 0.058 | 0.566 | 0.495 | 0.638 | 13 | 0.352 | 0.545 | -0.016 |
| qwen25-1.5b | lw5_en_direct | 199 | 199 | 0.544 | 0.509 | 0.580 | 0.089 | 0.588 | 0.523 | 0.658 | 5 | 0.467 | 0.538 | 0.007 |
| qwen25-1.5b | lw5_en_json | 200 | 200 | 0.519 | 0.479 | 0.556 | 0.038 | 0.505 | 0.435 | 0.570 | 17 | 0.365 | 0.537 | -0.018 |


## per-cell pairwise
| model | cell | kind | n | pairs | acc | lo | hi | F_AB | F_BA | consist. |
|---|---|---|---|---|---|---|---|---|---|---|
| qwen25-1.5b | pair_anchor_en | anchor | 800 | 100 | 0.486 | 0.451 | 0.522 | 0.282 | 0.310 | nan |
| qwen25-1.5b | pair_cmp_lw3 | letter | 800 | 400 | 0.505 | 0.487 | 0.522 | 0.080 | 0.070 | 0.120 |
| qwen25-1.5b | pair_cmp_lw5 | letter | 720 | 360 | 0.500 | 0.482 | 0.519 | 0.078 | 0.078 | 0.144 |
| qwen25-1.5b | pair_score_en | score | 400 | 200 | 0.505 | 0.469 | 0.544 | 0.338 | 0.325 | 0.301 |
| qwen25-1.5b | pair_tie_en | tie | 400 | 200 | 0.505 | 0.490 | 0.517 | 0.985 | 0.975 | 0.040 |
| smollm2-1.7b | pair_anchor_en | anchor | 320 | 80 | 0.512 | 0.469 | 0.559 | 0.750 | 0.725 | nan |
| smollm2-1.7b | pair_cmp_lw3 | letter | 240 | 120 | 0.492 | 0.438 | 0.542 | 0.792 | 0.808 | 0.300 |
| smollm2-1.7b | pair_tie_en | tie | 160 | 80 | 0.500 | 0.500 | 0.500 | 1.000 | 1.000 | 0.000 |


## position
| model | cell | pos | P(rank1) | mean rank | P(top1=surv) |
|---|---|---|---|---|---|
| qwen25-1.5b | lw3_en_direct | 1 | 0.000 | 2.000 | 0.000 |
| qwen25-1.5b | lw3_en_direct | 2 | 0.000 | 3.000 | 0.000 |
| qwen25-1.5b | lw3_en_direct | 3 | 1.000 | 1.000 | 0.485 |
| qwen25-1.5b | lw3_en_json | 1 | 0.845 | 1.155 | 0.430 |
| qwen25-1.5b | lw3_en_json | 2 | 0.005 | 2.915 | 0.000 |
| qwen25-1.5b | lw3_en_json | 3 | 0.150 | 1.930 | 0.070 |
| qwen25-1.5b | lw3_zh_direct | 1 | 0.043 | 1.957 | 0.021 |
| qwen25-1.5b | lw3_zh_direct | 2 | 0.016 | 2.968 | 0.011 |
| qwen25-1.5b | lw3_zh_direct | 3 | 0.941 | 1.075 | 0.481 |
| qwen25-1.5b | lw5_en_cot | 1 | 0.286 | 1.745 | 0.148 |
| qwen25-1.5b | lw5_en_cot | 2 | 0.026 | 4.240 | 0.015 |
| qwen25-1.5b | lw5_en_cot | 3 | 0.005 | 3.403 | 0.005 |
| qwen25-1.5b | lw5_en_cot | 4 | 0.005 | 4.286 | 0.000 |
| qwen25-1.5b | lw5_en_cot | 5 | 0.679 | 1.327 | 0.398 |
| qwen25-1.5b | lw5_en_direct | 1 | 0.000 | 2.005 | 0.000 |
| qwen25-1.5b | lw5_en_direct | 2 | 0.000 | 4.779 | 0.000 |
| qwen25-1.5b | lw5_en_direct | 3 | 0.000 | 3.548 | 0.000 |
| qwen25-1.5b | lw5_en_direct | 4 | 0.000 | 3.668 | 0.000 |
| qwen25-1.5b | lw5_en_direct | 5 | 1.000 | 1.000 | 0.588 |
| qwen25-1.5b | lw5_en_json | 1 | 0.535 | 1.495 | 0.250 |
| qwen25-1.5b | lw5_en_json | 2 | 0.000 | 3.765 | 0.000 |
| qwen25-1.5b | lw5_en_json | 3 | 0.000 | 4.310 | 0.000 |
| qwen25-1.5b | lw5_en_json | 4 | 0.000 | 3.350 | 0.000 |
| qwen25-1.5b | lw5_en_json | 5 | 0.465 | 2.080 | 0.255 |


## anchors
| model | m | n | acc | lo | hi | F |
|---|---|---|---|---|---|---|
| qwen25-1.5b | 0 | 200 | 0.485 | 0.435 | 0.530 | 0.115 |
| qwen25-1.5b | 1 | 200 | 0.490 | 0.465 | 0.515 | 0.040 |
| qwen25-1.5b | 2 | 200 | 0.510 | 0.445 | 0.575 | 0.680 |
| qwen25-1.5b | 4 | 200 | 0.460 | 0.400 | 0.530 | 0.350 |
| smollm2-1.7b | 0 | 160 | 0.525 | 0.469 | 0.588 | 0.800 |
| smollm2-1.7b | 4 | 160 | 0.500 | 0.438 | 0.562 | 0.675 |


## tie
| model | n | abstain | rate | lo | hi | acc|answered | AUC | AUC lo | AUC hi | forced acc |
|---|---|---|---|---|---|---|---|---|---|---|
| qwen25-1.5b | 400 | 0 | 0.000 | 0.000 | 0.000 | 0.505 | nan | nan | nan | nan |
| smollm2-1.7b | 160 | 0 | 0.000 | 0.000 | 0.000 | 0.500 | nan | nan | nan | nan |


## listwise vs pairwise
| model | cell | items | listwise | pairwise | diff | lo | hi | p |
|---|---|---|---|---|---|---|---|---|
| qwen25-1.5b | lw3_en_direct | 200 | 0.492 | 0.505 | -0.013 | -0.072 | 0.049 | 0.683 |
| qwen25-1.5b | lw5_en_direct | 60 | 0.506 | 0.500 | 0.006 | -0.063 | 0.074 | 0.865 |


## variance
| model | scope | factor | partial_r2 | lo | hi |
|---|---|---|---|---|---|
| qwen25-1.5b | listwise6_content | r2_full | 0.000 | 0.000 | 0.006 |
| qwen25-1.5b | listwise6_content | size | 0.000 | -0.000 | 0.000 |
| qwen25-1.5b | listwise6_content | format | 0.000 | 0.000 | 0.002 |
| qwen25-1.5b | listwise6_content | reason | 0.000 | 0.000 | 0.002 |
| qwen25-1.5b | listwise6_content | lang | 0.000 | 0.000 | 0.002 |
| qwen25-1.5b | allcells_content | design_cell | 0.066 | 0.057 | 0.080 |
| qwen25-1.5b | allcells_position | design_cell | 0.476 | 0.455 | 0.506 |
| smollm2-1.7b | allcells_content | design_cell | 0.000 | 0.000 | 0.005 |
| smollm2-1.7b | allcells_position | design_cell | 0.069 | 0.054 | 0.096 |


## chance (K=20)
| model | cell | metric | n | est | 95lo | 95hi | bonf lo | bonf hi | p | holm p |
|---|---|---|---|---|---|---|---|---|---|---|
| qwen25-1.5b | lw3_en_direct | listwise_agree | 200 | 0.492 | 0.435 | 0.550 | 0.411 | 0.579 | 0.797 | 1.000 |
| qwen25-1.5b | lw3_en_direct | listwise_top1 | 200 | 0.485 | 0.415 | 0.555 | 0.397 | 0.566 | 0.673 | 1.000 |
| qwen25-1.5b | lw3_en_json | listwise_agree | 200 | 0.500 | 0.440 | 0.552 | 0.414 | 0.595 | 1.000 | 1.000 |
| qwen25-1.5b | lw3_en_json | listwise_top1 | 200 | 0.500 | 0.430 | 0.570 | 0.395 | 0.601 | 1.000 | 1.000 |
| qwen25-1.5b | lw3_zh_direct | listwise_agree | 187 | 0.511 | 0.449 | 0.575 | 0.438 | 0.596 | 0.732 | 1.000 |
| qwen25-1.5b | lw3_zh_direct | listwise_top1 | 187 | 0.513 | 0.444 | 0.588 | 0.417 | 0.606 | 0.732 | 1.000 |
| qwen25-1.5b | lw5_en_cot | listwise_agree | 196 | 0.529 | 0.491 | 0.567 | 0.474 | 0.577 | 0.133 | 1.000 |
| qwen25-1.5b | lw5_en_cot | listwise_top1 | 196 | 0.566 | 0.495 | 0.638 | 0.464 | 0.658 | 0.073 | 1.000 |
| qwen25-1.5b | lw5_en_direct | listwise_agree | 199 | 0.544 | 0.509 | 0.580 | 0.485 | 0.595 | 0.023 | 0.437 |
| qwen25-1.5b | lw5_en_direct | listwise_top1 | 199 | 0.588 | 0.523 | 0.658 | 0.477 | 0.683 | 0.012 | 0.240 |
| qwen25-1.5b | lw5_en_json | listwise_agree | 200 | 0.519 | 0.479 | 0.556 | 0.456 | 0.581 | 0.351 | 1.000 |
| qwen25-1.5b | lw5_en_json | listwise_top1 | 200 | 0.505 | 0.435 | 0.570 | 0.397 | 0.610 | 0.876 | 1.000 |
| qwen25-1.5b | pair_anchor_en | anchor_acc | 800 | 0.486 | 0.451 | 0.522 | 0.426 | 0.543 | 0.450 | 1.000 |
| qwen25-1.5b | pair_cmp_lw3 | letter_acc | 800 | 0.505 | 0.487 | 0.522 | 0.476 | 0.530 | 0.564 | 1.000 |
| qwen25-1.5b | pair_cmp_lw5 | letter_acc | 720 | 0.500 | 0.482 | 0.519 | 0.471 | 0.532 | 1.000 | 1.000 |
| qwen25-1.5b | pair_score_en | score_acc | 400 | 0.505 | 0.469 | 0.544 | 0.453 | 0.569 | 0.821 | 1.000 |
| qwen25-1.5b | pair_tie_en | tie_acc | 400 | 0.505 | 0.490 | 0.517 | 0.485 | 0.531 | 0.510 | 1.000 |
| smollm2-1.7b | pair_anchor_en | anchor_acc | 320 | 0.512 | 0.469 | 0.559 | 0.452 | 0.581 | 0.598 | 1.000 |
| smollm2-1.7b | pair_cmp_lw3 | letter_acc | 240 | 0.492 | 0.438 | 0.542 | 0.425 | 0.577 | 0.758 | 1.000 |
| smollm2-1.7b | pair_tie_en | tie_acc | 160 | 0.500 | 0.500 | 0.500 | 0.500 | 0.500 | 1.000 | 1.000 |


## tie70 exploratory
| model | n | abstain | rate | lo | hi | acc|answered | AUC | AUC lo | AUC hi | forced | forced acc | F_AB | F_BA |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| qwen25-1.5b | 200 | 196 | 0.980 | 0.955 | 1.000 | 0.500 | 0.499 | 0.483 | 0.513 | 196 | 0.536 | 1.000 | 1.000 |
| smollm2-1.7b | 200 | 0 | 0.000 | 0.000 | 0.000 | 0.535 | nan | nan | nan | 0 | nan | 0.800 | 0.730 |


## listwise by level
| model | level | n | agree | top1 |
|---|---|---|---|---|
| qwen25-1.5b | N=3 | 587 | 0.501 | 0.499 |
| qwen25-1.5b | N=5 | 595 | 0.531 | 0.553 |
| qwen25-1.5b | lines | 586 | 0.516 | 0.529 |
| qwen25-1.5b | json | 400 | 0.510 | 0.502 |
| qwen25-1.5b | direct | 586 | 0.516 | 0.529 |
| qwen25-1.5b | cot | 196 | 0.529 | 0.566 |
| qwen25-1.5b | en | 995 | 0.517 | 0.529 |
| qwen25-1.5b | zh | 187 | 0.511 | 0.513 |


## parse inventory
| model | cell | n | ok | errors | http_errors |
|---|---|---|---|---|---|
| qwen25-1.5b | lw3_en_direct | 200 | 200 | {} | 0 |
| qwen25-1.5b | lw3_en_json | 200 | 200 | {} | 0 |
| qwen25-1.5b | lw3_zh_direct | 200 | 187 | {"no_ranking": 13} | 0 |
| qwen25-1.5b | lw5_en_cot | 200 | 196 | {"no_ranking": 4} | 0 |
| qwen25-1.5b | lw5_en_direct | 200 | 199 | {"no_ranking": 1} | 0 |
| qwen25-1.5b | lw5_en_json | 200 | 200 | {} | 0 |
| qwen25-1.5b | pair_anchor_en | 800 | 800 | {} | 0 |
| qwen25-1.5b | pair_cmp_lw3 | 800 | 800 | {} | 0 |
| qwen25-1.5b | pair_cmp_lw5 | 720 | 720 | {} | 0 |
| qwen25-1.5b | pair_score_en | 400 | 400 | {} | 0 |
| qwen25-1.5b | pair_tie_en | 400 | 400 | {} | 0 |
| smollm2-1.7b | lw3_en_direct | 13 | 0 | {"no_ranking": 13} | 0 |
| smollm2-1.7b | lw5_en_direct | 5 | 0 | {"no_ranking": 5} | 0 |
| smollm2-1.7b | pair_anchor_en | 320 | 320 | {} | 0 |
| smollm2-1.7b | pair_cmp_lw3 | 240 | 240 | {} | 0 |
| smollm2-1.7b | pair_tie_en | 160 | 160 | {} | 0 |
