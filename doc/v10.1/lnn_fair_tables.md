# LNN 公平评估：完整预算匹配表（生成物）

> 由 `tools/lnn_fair_analyse.py` 生成；与 `doc/v10.1/lnn_fair_evaluation.md` 配套。
> 每行是 3 seeds 的 mean；sd 为跨 seed 标准差；CI 为按 source 的配对 bootstrap 95% 区间（`*` = 排除 0）。

# LNN fair benchmark tables (budget-matched, v2)

Protocol: `doc/v10.1/lnn_fair_protocol.md`. Params matched within +/-10%; FLOPs/step reported. Paired bootstrap 2000x over **sources** (clip/wav/sequence), 95% CI; `*` = CI excludes 0. `roll` = rollout at last horizon step.

## D1 (D1_video_live128)

shape/data: {'n_seq': 600, 'T': 24, 'd_in': 128, 'source_kind': 'clip'}

### budget 1000 (p=32, explained=0.772, best baseline incl. identity=linear, best trainable=linear)

| model | params | matched | FLOPs | MSE | sd | cos | irr | roll | fewshot Δ% | CPU ms | train s |
|---|---|---|---|---|---|---|---|---|---|---|---|
| identity | 0 | - | 0 | 0.05168 | 0.00000 | 0.970 | 0.07172 | 0.3527 | +0.0 | 0.000 | 0.0 |
| mean | 0 | - | 0 | 0.93500 | 0.00000 | 0.000 | 0.93276 | 0.9220 | +0.0 | 0.000 | 0.0 |
| linear | 1088 | Y | 2176 | 0.05089 | 0.00000 | 0.970 | 0.07021 | 0.3202 | -111.4 | 0.064 | 0.0 |
| mlp | 956 | Y | 1820 | 0.33879 | 0.00354 | 0.793 | 0.34813 | 0.5272 | +16.2 | 0.148 | 4.9 |
| gru | 962 | Y | 1860 | 0.55308 | 0.00277 | 0.622 | 0.55672 | 0.6331 | +19.1 | 1.701 | 21.8 |
| trans | 1160 | - | 2048 | 0.54377 | 0.00472 | 0.647 | 0.54728 | 0.6393 | +49.4 | 0.759 | 10.4 |
| ltc | 1004 | Y | 5088 | 0.39152 | 0.00356 | 0.755 | 0.40137 | 0.5435 | +47.3 | 5.216 | 57.9 |
| cfc | 984 | Y | 1824 | 0.48514 | 0.00069 | 0.682 | 0.49084 | 0.5833 | +22.1 | 2.029 | 22.5 |
| s4 | 1032 | Y | 1960 | 0.42582 | 0.00046 | 0.728 | 0.43258 | 0.5443 | +49.2 | 0.886 | 15.8 |

best overall by one-step MSE (incl. unmatched references): **linear** (0.05089); best params-matched model: **linear** (0.05089). D4 counts as synthetic in the verdict.

| candidate | params | FLOPs/base | wins (CI) | tolerance issues | budget ok | seed sd/mean | recommended |
|---|---|---|---|---|---|---|---|
| ltc | 1004 | 2.34x | fewshot :: one_step +0.3406 [+0.3180,+0.3634]*; irregular +0.3312 [+0.3086,+0.3544]*; rollout_last +0.2233 [+0.1901,+0.2569]*; fewshot +0.0881 [+0.0754,+0.1013]* | mse 0.392>1.1x0.0509(linear), irregular 0.401>1.1x0.0702(linear), rollout 0.543>1.1x0.32(linear), cos 0.755<0.970-5pp | flops 2.34x -> needs flops-matched | 0.009 | no |
| cfc | 984 | 0.84x | - :: one_step +0.4342 [+0.4060,+0.4640]*; irregular +0.4206 [+0.3920,+0.4502]*; rollout_last +0.2631 [+0.2228,+0.3063]*; fewshot +0.0021 [-0.0002,+0.0044] | mse 0.485>1.1x0.0509(linear), irregular 0.491>1.1x0.0702(linear), rollout 0.583>1.1x0.32(linear), cos 0.682<0.970-5pp | Y | 0.001 | no |
| s4 | 1032 | 0.90x | fewshot :: one_step +0.3749 [+0.3508,+0.4002]*; irregular +0.3624 [+0.3381,+0.3874]*; rollout_last +0.2241 [+0.1894,+0.2613]*; fewshot +0.1135 [+0.0988,+0.1295]* | mse 0.426>1.1x0.0509(linear), irregular 0.433>1.1x0.0702(linear), rollout 0.544>1.1x0.32(linear), cos 0.728<0.970-5pp | Y | 0.001 | no |

### budget 10000 (p=100, explained=0.983, best baseline incl. identity=linear, best trainable=linear)

| model | params | matched | FLOPs | MSE | sd | cos | irr | roll | fewshot Δ% | CPU ms | train s |
|---|---|---|---|---|---|---|---|---|---|---|---|
| identity | 0 | - | 0 | 0.07013 | 0.00000 | 0.963 | 0.09743 | 0.4551 | +0.0 | 0.000 | 0.0 |
| mean | 0 | - | 0 | 0.99529 | 0.00000 | -0.013 | 0.99253 | 0.9857 | +0.0 | 0.000 | 0.0 |
| linear | 10200 | Y | 20400 | 0.06937 | 0.00001 | 0.963 | 0.09513 | 0.4066 | -613.1 | 0.098 | 0.0 |
| mlp | 10200 | Y | 20100 | 0.24824 | 0.00040 | 0.864 | 0.26570 | 0.6241 | -61.7 | 0.104 | 5.7 |
| gru | 9480 | Y | 18760 | 0.47796 | 0.00035 | 0.717 | 0.48665 | 0.6468 | +17.6 | 1.820 | 24.5 |
| trans | 9820 | Y | 18816 | 0.45809 | 0.00106 | 0.738 | 0.46660 | 0.6559 | +49.5 | 0.867 | 14.3 |
| ltc | 9900 | Y | 53120 | 0.32330 | 0.01125 | 0.819 | 0.33954 | 0.6104 | +28.2 | 5.272 | 76.0 |
| cfc | 10264 | Y | 20048 | 0.38717 | 0.00101 | 0.778 | 0.40019 | 0.6005 | +23.1 | 1.940 | 31.4 |
| s4 | 9828 | Y | 19328 | 0.34714 | 0.00066 | 0.803 | 0.35984 | 0.5568 | +22.0 | 1.242 | 22.4 |

best overall by one-step MSE (incl. unmatched references): **linear** (0.06937); best params-matched model: **linear** (0.06937). D4 counts as synthetic in the verdict.

| candidate | params | FLOPs/base | wins (CI) | tolerance issues | budget ok | seed sd/mean | recommended |
|---|---|---|---|---|---|---|---|
| ltc | 9900 | 2.60x | - :: one_step +0.2539 [+0.2395,+0.2689]*; irregular +0.2444 [+0.2301,+0.2591]*; rollout_last +0.2038 [+0.1839,+0.2237]*; fewshot +0.0072 [-0.0074,+0.0201] | mse 0.323>1.1x0.0694(linear), irregular 0.34>1.1x0.0951(linear), rollout 0.61>1.1x0.407(linear), cos 0.819<0.963-5pp | flops 2.60x -> needs flops-matched | 0.035 | no |
| cfc | 10264 | 0.98x | - :: one_step +0.3178 [+0.2995,+0.3361]*; irregular +0.3051 [+0.2867,+0.3237]*; rollout_last +0.1939 [+0.1685,+0.2195]*; fewshot +0.0040 [-0.0010,+0.0090] | mse 0.387>1.1x0.0694(linear), irregular 0.4>1.1x0.0951(linear), rollout 0.601>1.1x0.407(linear), cos 0.778<0.963-5pp | Y | 0.003 | no |
| s4 | 9828 | 0.95x | - :: one_step +0.2778 [+0.2626,+0.2937]*; irregular +0.2647 [+0.2496,+0.2802]*; rollout_last +0.1502 [+0.1290,+0.1715]*; fewshot -0.0024 [-0.0148,+0.0099] | mse 0.347>1.1x0.0694(linear), irregular 0.36>1.1x0.0951(linear), rollout 0.557>1.1x0.407(linear), cos 0.803<0.963-5pp | Y | 0.002 | no |

### budget 100000 (p=128, explained=1.000, best baseline incl. identity=linear, best trainable=mlp)

| model | params | matched | FLOPs | MSE | sd | cos | irr | roll | fewshot Δ% | CPU ms | train s |
|---|---|---|---|---|---|---|---|---|---|---|---|
| identity | 0 | - | 0 | 0.07329 | 0.00000 | 0.962 | 0.10182 | 0.4731 | +0.0 | 0.000 | 0.0 |
| mean | 0 | - | 0 | 1.01000 | 0.00000 | 0.034 | 1.00733 | 0.9997 | +0.0 | 0.000 | 0.0 |
| linear | 16640 | - | 33280 | 0.07293 | 0.00001 | 0.961 | 0.09968 | 0.4215 | -863.4 | 0.092 | 0.0 |
| mlp | 100232 | Y | 199432 | 0.13460 | 0.00115 | 0.934 | 0.15797 | 0.7708 | -796.3 | 0.177 | 15.1 |
| gru | 100932 | Y | 201608 | 0.13882 | 0.00083 | 0.930 | 0.16444 | 0.6584 | -137.0 | 1.569 | 48.7 |
| trans | 99680 | Y | 196608 | 0.16253 | 0.00060 | 0.919 | 0.18347 | 0.6136 | -74.9 | 0.960 | 23.6 |
| ltc | 100404 | Y | 632608 | 0.12314 | 0.00644 | 0.939 | 0.15256 | 0.6040 | -128.5 | 6.130 | 159.7 |
| cfc | 99846 | Y | 197976 | 0.09840 | 0.00077 | 0.950 | 0.12786 | 0.5518 | -291.2 | 2.218 | 56.1 |
| s4 | 100232 | Y | 199176 | 0.09677 | 0.00243 | 0.950 | 0.11944 | 0.7495 | -1236.3 | 1.442 | 54.0 |

best overall by one-step MSE (incl. unmatched references): **linear** (0.07293); best params-matched model: **s4** (0.09677). D4 counts as synthetic in the verdict.

| candidate | params | FLOPs/base | wins (CI) | tolerance issues | budget ok | seed sd/mean | recommended |
|---|---|---|---|---|---|---|---|
| ltc | 100404 | 3.17x | - :: one_step +0.0502 [+0.0458,+0.0552]*; irregular +0.0529 [+0.0463,+0.0610]*; rollout_last +0.1824 [+0.1721,+0.1914]*; fewshot -0.0964 [-0.1043,-0.0892]* | mse 0.123>1.1x0.0729(linear), irregular 0.153>1.1x0.0997(linear), rollout 0.604>1.1x0.422(linear), fewshot -1.285<0.000-5pp | flops 3.17x -> needs flops-matched | 0.052 | no |
| cfc | 99846 | 0.99x | - :: one_step +0.0255 [+0.0234,+0.0277]*; irregular +0.0282 [+0.0258,+0.0308]*; rollout_last +0.1302 [+0.1205,+0.1409]*; fewshot -0.1432 [-0.1544,-0.1337]* | mse 0.0984>1.1x0.0729(linear), irregular 0.128>1.1x0.0997(linear), rollout 0.552>1.1x0.422(linear), fewshot -2.912<0.000-5pp | Y | 0.008 | no |
| s4 | 100232 | 1.00x | - :: one_step +0.0238 [+0.0222,+0.0256]*; irregular +0.0198 [+0.0183,+0.0212]*; rollout_last +0.3280 [+0.2895,+0.3715]*; fewshot -0.6566 [-0.7178,-0.6009]* | mse 0.0968>1.1x0.0729(linear), irregular 0.119>1.1x0.0997(linear), rollout 0.75>1.1x0.422(linear), fewshot -12.363<0.000-5pp | Y | 0.025 | no |


## D2 (D2_llava4096)

shape/data: {'n_seq': 100, 'T': 8, 'd_in': 4096, 'source_kind': 'clip'}

### budget 1000 (p=32, explained=0.899, best baseline incl. identity=identity, best trainable=linear)

| model | params | matched | FLOPs | MSE | sd | cos | irr | roll | fewshot Δ% | CPU ms | train s |
|---|---|---|---|---|---|---|---|---|---|---|---|
| identity | 0 | - | 0 | 0.00657 | 0.00000 | 0.995 | 0.00859 | 0.0450 | - | 0.000 | 0.0 |
| mean | 0 | - | 0 | 1.85084 | 0.00000 | 0.076 | 1.84441 | 1.8616 | - | 0.000 | 0.0 |
| linear | 1088 | Y | 2176 | 0.00663 | 0.00000 | 0.995 | 0.00864 | 0.0447 | - | 0.044 | 0.0 |
| mlp | 956 | Y | 1820 | 0.38438 | 0.00835 | 0.908 | 0.38595 | 0.5301 | - | 0.110 | 2.8 |
| gru | 962 | Y | 1860 | 0.53359 | 0.00764 | 0.832 | 0.54236 | 0.6206 | - | 1.453 | 6.9 |
| trans | 1160 | - | 2048 | 0.57973 | 0.01213 | 0.825 | 0.57770 | 0.6431 | - | 0.739 | 6.1 |
| ltc | 1004 | Y | 5088 | 0.34305 | 0.00604 | 0.888 | 0.34915 | 0.4193 | - | 5.311 | 18.0 |
| cfc | 984 | Y | 1824 | 0.40801 | 0.00065 | 0.867 | 0.48443 | 0.4853 | - | 1.800 | 10.0 |
| s4 | 1032 | Y | 1960 | 0.13970 | 0.00472 | 0.891 | 0.14214 | 0.1769 | - | 1.347 | 7.8 |

best overall by one-step MSE (incl. unmatched references): **identity** (0.00657); best params-matched model: **linear** (0.00663). D4 counts as synthetic in the verdict.

| candidate | params | FLOPs/base | wins (CI) | tolerance issues | budget ok | seed sd/mean | recommended |
|---|---|---|---|---|---|---|---|
| ltc | 1004 | 2.34x | - :: one_step +0.3365 [+0.1116,+0.7613]*; irregular +0.3406 [+0.1102,+0.7762]*; rollout_last +0.3746 [+0.1203,+0.8517]* | mse 0.343>1.1x0.00657(identity), irregular 0.349>1.1x0.00859(identity), rollout 0.419>1.1x0.0447(linear), cos 0.888<0.995-5pp | flops 2.34x -> needs flops-matched | 0.018 | no |
| cfc | 984 | 0.84x | - :: one_step +0.4014 [+0.1361,+0.8935]*; irregular +0.4758 [+0.1395,+1.1026]*; rollout_last +0.4406 [+0.1320,+1.0158]* | mse 0.408>1.1x0.00657(identity), irregular 0.484>1.1x0.00859(identity), rollout 0.485>1.1x0.0447(linear), cos 0.867<0.995-5pp | Y | 0.002 | no |
| s4 | 1032 | 0.90x | - :: one_step +0.1331 [+0.1055,+0.1712]*; irregular +0.1335 [+0.1051,+0.1736]*; rollout_last +0.1322 [+0.0999,+0.1771]* | mse 0.14>1.1x0.00657(identity), irregular 0.142>1.1x0.00859(identity), rollout 0.177>1.1x0.0447(linear), cos 0.891<0.995-5pp | Y | 0.034 | no |

### budget 10000 (p=100, explained=1.000, best baseline incl. identity=identity, best trainable=linear)

| model | params | matched | FLOPs | MSE | sd | cos | irr | roll | fewshot Δ% | CPU ms | train s |
|---|---|---|---|---|---|---|---|---|---|---|---|
| identity | 0 | - | 0 | 0.00792 | 0.00000 | 0.994 | 0.01023 | 0.0539 | - | 0.000 | 0.0 |
| mean | 0 | - | 0 | 1.75864 | 0.00000 | 0.158 | 1.75253 | 1.7703 | - | 0.000 | 0.0 |
| linear | 10200 | Y | 20400 | 0.02264 | 0.00093 | 0.986 | 0.02501 | 0.0869 | - | 0.069 | 0.0 |
| mlp | 10200 | Y | 20100 | 0.50971 | 0.00729 | 0.891 | 0.51166 | 0.7568 | - | 0.144 | 3.3 |
| gru | 9480 | Y | 18760 | 0.64722 | 0.02625 | 0.823 | 0.66677 | 0.7968 | - | 1.389 | 8.9 |
| trans | 9820 | Y | 18816 | 0.58840 | 0.02397 | 0.866 | 0.58858 | 0.6815 | - | 0.707 | 7.5 |
| ltc | 9900 | Y | 53120 | 0.45760 | 0.01029 | 0.853 | 0.46472 | 0.6739 | - | 5.064 | 21.8 |
| cfc | 10264 | Y | 20048 | 0.36807 | 0.02027 | 0.881 | 0.45456 | 0.5299 | - | 1.756 | 10.1 |
| s4 | 9828 | Y | 19328 | 0.31584 | 0.20927 | 0.905 | 0.15422 | 0.3880 | - | 1.112 | 8.0 |

best overall by one-step MSE (incl. unmatched references): **identity** (0.00792); best params-matched model: **linear** (0.02264). D4 counts as synthetic in the verdict.

| candidate | params | FLOPs/base | wins (CI) | tolerance issues | budget ok | seed sd/mean | recommended |
|---|---|---|---|---|---|---|---|
| ltc | 9900 | 2.60x | - :: one_step +0.4497 [+0.1930,+0.9279]*; irregular +0.4545 [+0.1929,+0.9426]*; rollout_last +0.6200 [+0.3439,+1.1243]* | mse 0.458>1.1x0.00792(identity), irregular 0.465>1.1x0.0102(identity), rollout 0.674>1.1x0.0539(identity), cos 0.853<0.994-5pp | flops 2.60x -> needs flops-matched | 0.022 | no |
| cfc | 10264 | 0.98x | - :: one_step +0.3602 [+0.1363,+0.7809]*; irregular +0.4443 [+0.1341,+1.0319]*; rollout_last +0.4760 [+0.2244,+0.9402]* | mse 0.368>1.1x0.00792(identity), irregular 0.455>1.1x0.0102(identity), rollout 0.53>1.1x0.0539(identity), cos 0.881<0.994-5pp | Y | 0.055 | no |
| s4 | 9828 | 0.95x | - :: one_step +0.3079 [+0.1061,+0.6915]*; irregular +0.1440 [+0.1014,+0.2149]*; rollout_last +0.3341 [+0.1129,+0.7389]* | mse 0.316>1.1x0.00792(identity), irregular 0.154>1.1x0.0102(identity), rollout 0.388>1.1x0.0539(identity), cos 0.905<0.994-5pp | Y | 0.663 | no |

### budget 100000 (p=140, explained=1.000, best baseline incl. identity=identity, best trainable=gru)

| model | params | matched | FLOPs | MSE | sd | cos | irr | roll | fewshot Δ% | CPU ms | train s |
|---|---|---|---|---|---|---|---|---|---|---|---|
| identity | 0 | - | 0 | 0.00797 | 0.00000 | 0.994 | 0.01029 | 0.0543 | - | 0.000 | 0.0 |
| mean | 0 | - | 0 | 1.76100 | 0.00000 | -0.024 | 1.75489 | 1.7727 | - | 0.000 | 0.0 |
| linear | 19880 | - | 39760 | 0.02500 | 0.00093 | 0.984 | 0.02736 | 0.0892 | - | 0.095 | 0.0 |
| mlp | 99968 | Y | 198948 | 0.63669 | 0.16633 | 0.850 | 0.63598 | 1.1259 | - | 0.192 | 5.3 |
| gru | 99030 | Y | 197780 | 0.60194 | 0.01733 | 0.898 | 0.60622 | 0.7810 | - | 2.268 | 14.8 |
| trans | 98370 | Y | 194016 | 0.47838 | 0.00344 | 0.957 | 0.48127 | 0.6241 | - | 0.842 | 11.5 |
| ltc | 99896 | Y | 620160 | 0.38277 | 0.00426 | 0.914 | 0.38757 | 0.5757 | - | 6.664 | 41.3 |
| cfc | 99120 | Y | 196560 | 0.28344 | 0.00882 | 0.930 | 0.35223 | 0.4977 | - | 2.406 | 17.1 |
| s4 | 100204 | Y | 199184 | 0.27299 | 0.16673 | 0.965 | 0.08209 | 0.9368 | - | 1.633 | 14.8 |

best overall by one-step MSE (incl. unmatched references): **identity** (0.00797); best params-matched model: **s4** (0.27299). D4 counts as synthetic in the verdict.

| candidate | params | FLOPs/base | wins (CI) | tolerance issues | budget ok | seed sd/mean | recommended |
|---|---|---|---|---|---|---|---|
| ltc | 99896 | 3.14x | - :: one_step +0.3748 [+0.1094,+0.8724]*; irregular +0.3773 [+0.1083,+0.8829]*; rollout_last +0.5214 [+0.2102,+1.1009]* | mse 0.383>1.1x0.00797(identity), irregular 0.388>1.1x0.0103(identity), rollout 0.576>1.1x0.0543(identity), cos 0.914<0.994-5pp | flops 3.14x -> needs flops-matched | 0.011 | no |
| cfc | 99120 | 0.99x | - :: one_step +0.2755 [+0.0866,+0.6310]*; irregular +0.3419 [+0.0827,+0.8364]*; rollout_last +0.4435 [+0.1972,+0.8960]* | mse 0.283>1.1x0.00797(identity), irregular 0.352>1.1x0.0103(identity), rollout 0.498>1.1x0.0543(identity), cos 0.930<0.994-5pp | Y | 0.031 | no |
| s4 | 100204 | 1.01x | - :: one_step +0.2650 [+0.0402,+0.6765]*; irregular +0.0718 [+0.0373,+0.1296]*; rollout_last +0.8825 [+0.0919,+2.3055]* | mse 0.273>1.1x0.00797(identity), irregular 0.0821>1.1x0.0103(identity), rollout 0.937>1.1x0.0543(identity) | Y | 0.611 | no |


## D3 (D3_audio_qwen4096)

shape/data: {'n_seq': 510, 'T': 16, 'd_in': 4096, 'source_kind': 'wav', 'n_sources': 30}

### budget 1000 (p=32, explained=0.612, best baseline incl. identity=linear, best trainable=linear)

| model | params | matched | FLOPs | MSE | sd | cos | irr | roll | fewshot Δ% | CPU ms | train s |
|---|---|---|---|---|---|---|---|---|---|---|---|
| identity | 0 | - | 0 | 0.79200 | 0.00000 | 0.540 | 0.98474 | 1.7071 | +0.0 | 0.000 | 0.0 |
| mean | 0 | - | 0 | 0.90596 | 0.00000 | 0.008 | 0.91732 | 0.8903 | +0.0 | 0.000 | 0.0 |
| linear | 1088 | Y | 2176 | 0.42223 | 0.00035 | 0.712 | 0.51528 | 0.8162 | -23.0 | 0.045 | 0.0 |
| mlp | 956 | Y | 1820 | 0.43983 | 0.00298 | 0.685 | 0.51186 | 0.9563 | -25.7 | 0.124 | 4.2 |
| gru | 962 | Y | 1860 | 0.51192 | 0.00251 | 0.619 | 0.57183 | 0.9445 | -9.7 | 1.640 | 14.1 |
| trans | 1160 | - | 2048 | 0.46962 | 0.00229 | 0.653 | 0.54012 | 0.9888 | -24.2 | 0.739 | 9.3 |
| ltc | 1004 | Y | 5088 | 0.46123 | 0.00731 | 0.671 | 0.52717 | 0.9470 | -23.9 | 4.093 | 41.3 |
| cfc | 984 | Y | 1824 | 0.49370 | 0.00168 | 0.643 | 0.56339 | 0.9030 | -9.7 | 1.765 | 17.2 |
| s4 | 1032 | Y | 1960 | 0.45182 | 0.00217 | 0.676 | 0.51332 | 0.9041 | -35.9 | 1.382 | 13.7 |

best overall by one-step MSE (incl. unmatched references): **linear** (0.42223); best params-matched model: **linear** (0.42223). D4 counts as synthetic in the verdict.

| candidate | params | FLOPs/base | wins (CI) | tolerance issues | budget ok | seed sd/mean | recommended |
|---|---|---|---|---|---|---|---|
| ltc | 1004 | 2.34x | - :: one_step +0.0385 [+0.0321,+0.0453]*; irregular +0.0150 [+0.0069,+0.0236]*; rollout_last +0.1345 [+0.0725,+0.1943]*; fewshot -0.0954 [-0.1204,-0.0671]* | rollout 0.947>1.1x0.816(linear), fewshot -0.239<0.000-5pp | flops 2.34x -> needs flops-matched | 0.016 | no |
| cfc | 984 | 0.84x | - :: one_step +0.0714 [+0.0614,+0.0829]*; irregular +0.0516 [+0.0422,+0.0620]*; rollout_last +0.0934 [+0.0561,+0.1336]*; fewshot -0.0451 [-0.0589,-0.0309]* | mse 0.494>1.1x0.422(linear), irregular 0.563>1.1x0.512(mlp), rollout 0.903>1.1x0.816(linear), cos 0.643<0.712-5pp, fewshot -0.097<0.000-5pp | Y | 0.003 | no |
| s4 | 1032 | 0.90x | - :: one_step +0.0296 [+0.0226,+0.0379]*; irregular +0.0012 [-0.0072,+0.0102]; rollout_last +0.0955 [+0.0366,+0.1587]*; fewshot -0.1396 [-0.1585,-0.1209]* | rollout 0.904>1.1x0.816(linear), fewshot -0.359<0.000-5pp | Y | 0.005 | no |

### budget 10000 (p=100, explained=0.768, best baseline incl. identity=linear, best trainable=linear)

| model | params | matched | FLOPs | MSE | sd | cos | irr | roll | fewshot Δ% | CPU ms | train s |
|---|---|---|---|---|---|---|---|---|---|---|---|
| identity | 0 | - | 0 | 0.77285 | 0.00000 | 0.538 | 0.94736 | 1.6320 | +0.0 | 0.000 | 0.0 |
| mean | 0 | - | 0 | 0.86329 | 0.00000 | -0.008 | 0.87162 | 0.8653 | +0.0 | 0.000 | 0.0 |
| linear | 10200 | Y | 20400 | 0.40196 | 0.00054 | 0.714 | 0.49218 | 0.8126 | -38.0 | 0.071 | 0.0 |
| mlp | 10200 | Y | 20100 | 0.46146 | 0.00176 | 0.674 | 0.53029 | 1.1963 | -27.8 | 0.171 | 5.6 |
| gru | 9480 | Y | 18760 | 0.49406 | 0.00393 | 0.637 | 0.55482 | 0.9851 | -12.1 | 1.598 | 18.9 |
| trans | 9820 | Y | 18816 | 0.45305 | 0.00228 | 0.675 | 0.50137 | 1.0801 | -45.0 | 0.754 | 12.2 |
| ltc | 9900 | Y | 53120 | 0.44580 | 0.00177 | 0.677 | 0.53215 | 1.0278 | -38.9 | 5.157 | 50.9 |
| cfc | 10264 | Y | 20048 | 0.45866 | 0.00410 | 0.666 | 0.53353 | 1.0014 | -14.0 | 1.980 | 20.6 |
| s4 | 9828 | Y | 19328 | 0.45605 | 0.00247 | 0.679 | 0.50304 | 1.1794 | -43.5 | 1.285 | 17.4 |

best overall by one-step MSE (incl. unmatched references): **linear** (0.40196); best params-matched model: **linear** (0.40196). D4 counts as synthetic in the verdict.

| candidate | params | FLOPs/base | wins (CI) | tolerance issues | budget ok | seed sd/mean | recommended |
|---|---|---|---|---|---|---|---|
| ltc | 9900 | 2.60x | - :: one_step +0.0448 [+0.0324,+0.0574]*; irregular +0.0402 [+0.0161,+0.0730]*; rollout_last +0.2161 [+0.1262,+0.2964]*; fewshot -0.1527 [-0.1808,-0.1269]* | mse 0.446>1.1x0.402(linear), rollout 1.03>1.1x0.813(linear), fewshot -0.389<0.000-5pp | flops 2.60x -> needs flops-matched | 0.004 | no |
| cfc | 10264 | 0.98x | - :: one_step +0.0588 [+0.0461,+0.0725]*; irregular +0.0430 [+0.0351,+0.0521]*; rollout_last +0.1855 [+0.1181,+0.2422]*; fewshot -0.0570 [-0.0748,-0.0391]* | mse 0.459>1.1x0.402(linear), rollout 1>1.1x0.813(linear), fewshot -0.140<0.000-5pp | Y | 0.009 | no |
| s4 | 9828 | 0.95x | - :: one_step +0.0557 [+0.0446,+0.0678]*; irregular +0.0111 [+0.0012,+0.0211]*; rollout_last +0.3582 [+0.2006,+0.5103]*; fewshot -0.1684 [-0.1933,-0.1422]* | mse 0.456>1.1x0.402(linear), rollout 1.18>1.1x0.813(linear), fewshot -0.435<0.000-5pp | Y | 0.005 | no |

### budget 100000 (p=316, explained=0.923, best baseline incl. identity=linear, best trainable=linear)

| model | params | matched | FLOPs | MSE | sd | cos | irr | roll | fewshot Δ% | CPU ms | train s |
|---|---|---|---|---|---|---|---|---|---|---|---|
| identity | 0 | - | 0 | 0.81334 | 0.00000 | 0.527 | 0.98404 | 1.6484 | +0.0 | 0.000 | 0.0 |
| mean | 0 | - | 0 | 0.87695 | 0.00000 | 0.009 | 0.88364 | 0.8804 | +0.0 | 0.000 | 0.0 |
| linear | 100488 | Y | 200976 | 0.45747 | 0.00086 | 0.683 | 0.55504 | 0.8692 | -37.0 | 0.087 | 0.0 |
| mlp | 100488 | Y | 200028 | 0.62921 | 0.00316 | 0.593 | 0.69419 | 1.4163 | -20.6 | 0.146 | 16.9 |
| gru | 100752 | Y | 200872 | 0.63565 | 0.00376 | 0.569 | 0.68602 | 1.1411 | -15.9 | 1.662 | 35.4 |
| trans | 99298 | Y | 195936 | 0.50884 | 0.00605 | 0.651 | 0.54425 | 1.2336 | -48.7 | 1.011 | 25.6 |
| ltc | 100026 | Y | 547040 | 0.54301 | 0.00111 | 0.624 | 0.65442 | 1.1816 | -40.4 | 4.816 | 94.9 |
| cfc | 99844 | Y | 198176 | 0.59284 | 0.00480 | 0.599 | 0.65045 | 1.3071 | -19.9 | 1.997 | 40.7 |
| s4 | 99324 | Y | 197600 | 0.56635 | 0.01289 | 0.624 | 0.58368 | 1.1197 | -44.4 | 1.407 | 35.0 |

best overall by one-step MSE (incl. unmatched references): **linear** (0.45747); best params-matched model: **linear** (0.45747). D4 counts as synthetic in the verdict.

| candidate | params | FLOPs/base | wins (CI) | tolerance issues | budget ok | seed sd/mean | recommended |
|---|---|---|---|---|---|---|---|
| ltc | 100026 | 2.72x | - :: one_step +0.0875 [+0.0712,+0.1037]*; irregular +0.1023 [+0.0589,+0.1703]*; rollout_last +0.3114 [+0.2455,+0.3686]*; fewshot -0.1956 [-0.2438,-0.1521]* | mse 0.543>1.1x0.457(linear), irregular 0.654>1.1x0.555(linear), rollout 1.18>1.1x0.869(linear), cos 0.624<0.683-5pp, fewshot -0.404<0.000-5pp | flops 2.72x -> needs flops-matched | 0.002 | no |
| cfc | 99844 | 0.99x | - :: one_step +0.1389 [+0.1216,+0.1571]*; irregular +0.0975 [+0.0860,+0.1098]*; rollout_last +0.4435 [+0.3718,+0.5071]*; fewshot -0.1080 [-0.1439,-0.0734]* | mse 0.593>1.1x0.457(linear), irregular 0.65>1.1x0.555(linear), rollout 1.31>1.1x0.869(linear), cos 0.599<0.683-5pp, fewshot -0.199<0.000-5pp | Y | 0.008 | no |
| s4 | 99324 | 0.98x | - :: one_step +0.1136 [+0.0903,+0.1438]*; irregular +0.0302 [+0.0164,+0.0446]*; rollout_last +0.2521 [+0.1840,+0.3157]*; fewshot -0.2140 [-0.2360,-0.1969]* | mse 0.566>1.1x0.457(linear), rollout 1.12>1.1x0.869(linear), cos 0.624<0.683-5pp, fewshot -0.444<0.000-5pp | Y | 0.023 | no |


## D4 (D4_synthetic_regime)

shape/data: {'n_seq': 2000, 'T': 32, 'd_in': 128, 'source_kind': 'sequence'}

### budget 1000 (p=32, explained=0.977, best baseline incl. identity=mlp, best trainable=mlp)

| model | params | matched | FLOPs | MSE | sd | cos | irr | roll | fewshot Δ% | CPU ms | train s |
|---|---|---|---|---|---|---|---|---|---|---|---|
| identity | 0 | - | 0 | 0.32263 | 0.00000 | 0.838 | 0.54752 | 2.0853 | +0.0 | 0.000 | 0.0 |
| mean | 0 | - | 0 | 0.96910 | 0.00000 | 0.140 | 0.96933 | 0.8835 | +0.0 | 0.000 | 0.0 |
| linear | 1088 | Y | 2176 | 0.16684 | 0.00003 | 0.891 | 0.30943 | 1.0468 | +4.2 | 0.068 | 0.0 |
| mlp | 956 | Y | 1820 | 0.15943 | 0.00067 | 0.900 | 0.26133 | 1.2456 | -56.2 | 0.123 | 5.7 |
| gru | 962 | Y | 1860 | 0.19948 | 0.00053 | 0.891 | 0.30385 | 1.1955 | -24.9 | 1.698 | 27.8 |
| trans | 1160 | - | 2048 | 0.19173 | 0.00206 | 0.886 | 0.28565 | 1.2863 | -71.5 | 0.826 | 14.9 |
| ltc | 1004 | Y | 5088 | 0.28064 | 0.04714 | 0.839 | 0.38150 | 1.0748 | -21.9 | 5.048 | 77.5 |
| cfc | 984 | Y | 1824 | 0.16772 | 0.00015 | 0.901 | 0.29468 | 1.1199 | -30.2 | 1.704 | 29.7 |
| s4 | 1032 | Y | 1960 | 0.15754 | 0.00273 | 0.899 | 0.28446 | 1.5854 | -23.5 | 1.410 | 23.9 |

best overall by one-step MSE (incl. unmatched references): **s4** (0.15754); best params-matched model: **s4** (0.15754). D4 counts as synthetic in the verdict.

| candidate | params | FLOPs/base | wins (CI) | tolerance issues | budget ok | seed sd/mean | recommended |
|---|---|---|---|---|---|---|---|
| ltc | 1004 | 2.80x | - :: one_step +0.1212 [+0.1130,+0.1291]*; irregular +0.1202 [+0.1112,+0.1288]*; rollout_last +0.1913 [+0.1080,+0.2785]*; fewshot -0.0296 [-0.0408,-0.0177]* | mse 0.281>1.1x0.159(mlp), irregular 0.382>1.1x0.261(mlp), rollout 1.07>1.1x0.884(mean), cos 0.839<0.900-5pp, fewshot -0.219<0.042-5pp | flops 2.80x -> needs flops-matched | 0.168 | no |
| cfc | 984 | 1.00x | - :: one_step +0.0083 [+0.0063,+0.0103]*; irregular +0.0334 [+0.0282,+0.0387]*; rollout_last +0.2364 [+0.1605,+0.3152]*; fewshot -0.0562 [-0.0692,-0.0451]* | irregular 0.295>1.1x0.261(mlp), rollout 1.12>1.1x0.884(mean), fewshot -0.302<0.042-5pp | Y | 0.001 | no |
| s4 | 1032 | 1.08x | one_step :: one_step -0.0019 [-0.0037,-0.0001]*; irregular +0.0231 [+0.0181,+0.0282]*; rollout_last +0.7019 [+0.4369,+1.0217]*; fewshot -0.0445 [-0.0598,-0.0316]* | rollout 1.59>1.1x0.884(mean), fewshot -0.235<0.042-5pp | Y | 0.017 | no |

### budget 10000 (p=100, explained=0.995, best baseline incl. identity=gru, best trainable=gru)

| model | params | matched | FLOPs | MSE | sd | cos | irr | roll | fewshot Δ% | CPU ms | train s |
|---|---|---|---|---|---|---|---|---|---|---|---|
| identity | 0 | - | 0 | 0.35274 | 0.00000 | 0.802 | 0.57354 | 2.0836 | +0.0 | 0.000 | 0.0 |
| mean | 0 | - | 0 | 0.96960 | 0.00000 | -0.158 | 0.96980 | 0.8853 | +0.0 | 0.000 | 0.0 |
| linear | 10200 | Y | 20400 | 0.18218 | 0.00003 | 0.871 | 0.32213 | 1.0456 | -1.2 | 0.054 | 0.0 |
| mlp | 10200 | Y | 20100 | 0.15710 | 0.00033 | 0.890 | 0.24775 | 1.4472 | -79.3 | 0.115 | 6.9 |
| gru | 9480 | Y | 18760 | 0.14839 | 0.00037 | 0.900 | 0.24146 | 1.2997 | -77.0 | 1.401 | 33.5 |
| trans | 9820 | Y | 18816 | 0.12661 | 0.00064 | 0.906 | 0.20895 | 1.5485 | -188.1 | 0.937 | 20.1 |
| ltc | 9900 | Y | 53120 | 0.20362 | 0.00802 | 0.869 | 0.31345 | 1.0560 | -36.1 | 5.064 | 101.9 |
| cfc | 10264 | Y | 20048 | 0.15301 | 0.00065 | 0.896 | 0.26484 | 1.2153 | -73.2 | 2.066 | 42.5 |
| s4 | 9828 | Y | 19328 | 0.16300 | 0.00292 | 0.888 | 0.27509 | 2.2774 | -89.1 | 1.192 | 31.5 |

best overall by one-step MSE (incl. unmatched references): **trans** (0.12661); best params-matched model: **trans** (0.12661). D4 counts as synthetic in the verdict.

| candidate | params | FLOPs/base | wins (CI) | tolerance issues | budget ok | seed sd/mean | recommended |
|---|---|---|---|---|---|---|---|
| ltc | 9900 | 2.83x | - :: one_step +0.0552 [+0.0520,+0.0585]*; irregular +0.0720 [+0.0654,+0.0808]*; rollout_last +0.1707 [+0.0971,+0.2485]*; fewshot -0.0644 [-0.0808,-0.0490]* | mse 0.204>1.1x0.148(gru), irregular 0.313>1.1x0.241(gru), rollout 1.06>1.1x0.885(mean), fewshot -0.361<0.000-5pp | flops 2.83x -> needs flops-matched | 0.039 | no |
| cfc | 10264 | 1.07x | - :: one_step +0.0046 [+0.0036,+0.0057]*; irregular +0.0234 [+0.0197,+0.0272]*; rollout_last +0.3300 [+0.2416,+0.4205]*; fewshot -0.0871 [-0.1040,-0.0721]* | rollout 1.22>1.1x0.885(mean), fewshot -0.732<0.000-5pp | Y | 0.004 | no |
| s4 | 9828 | 1.03x | - :: one_step +0.0146 [+0.0125,+0.0170]*; irregular +0.0336 [+0.0295,+0.0380]*; rollout_last +1.3921 [+0.9368,+1.9960]*; fewshot -0.1181 [-0.1481,-0.0926]* | irregular 0.275>1.1x0.241(gru), rollout 2.28>1.1x0.885(mean), fewshot -0.891<0.000-5pp | Y | 0.018 | no |

### budget 100000 (p=128, explained=1.000, best baseline incl. identity=gru, best trainable=gru)

| model | params | matched | FLOPs | MSE | sd | cos | irr | roll | fewshot Δ% | CPU ms | train s |
|---|---|---|---|---|---|---|---|---|---|---|---|
| identity | 0 | - | 0 | 0.36492 | 0.00000 | 0.789 | 0.58418 | 2.0833 | +0.0 | 0.000 | 0.0 |
| mean | 0 | - | 0 | 0.97003 | 0.00000 | 0.068 | 0.97024 | 0.8865 | +0.0 | 0.000 | 0.0 |
| linear | 16640 | - | 33280 | 0.18834 | 0.00002 | 0.864 | 0.32730 | 1.0457 | -1.4 | 0.073 | 0.0 |
| mlp | 100232 | Y | 199432 | 0.16734 | 0.00141 | 0.873 | 0.25141 | 1.7154 | -233.5 | 0.223 | 21.8 |
| gru | 100932 | Y | 201608 | 0.15662 | 0.00296 | 0.889 | 0.23917 | 1.5400 | -99.9 | 1.492 | 67.2 |
| trans | 99680 | Y | 196608 | 0.13931 | 0.00150 | 0.896 | 0.21774 | 1.5106 | -346.3 | 0.758 | 31.8 |
| ltc | 100404 | Y | 632608 | 0.20141 | 0.00906 | 0.865 | 0.34469 | 1.1277 | -44.2 | 7.570 | 217.5 |
| cfc | 99846 | Y | 197976 | 0.14981 | 0.00076 | 0.890 | 0.24517 | 1.6140 | -188.6 | 1.906 | 76.3 |
| s4 | 100232 | Y | 199176 | 0.17236 | 0.00120 | 0.879 | 0.27289 | 4.2897 | -200.1 | 1.185 | 70.8 |

best overall by one-step MSE (incl. unmatched references): **trans** (0.13931); best params-matched model: **trans** (0.13931). D4 counts as synthetic in the verdict.

| candidate | params | FLOPs/base | wins (CI) | tolerance issues | budget ok | seed sd/mean | recommended |
|---|---|---|---|---|---|---|---|
| ltc | 100404 | 3.14x | - :: one_step +0.0448 [+0.0409,+0.0485]*; irregular +0.1055 [+0.0723,+0.1717]*; rollout_last +0.2413 [+0.1718,+0.3128]*; fewshot -0.0883 [-0.1077,-0.0693]* | mse 0.201>1.1x0.157(gru), irregular 0.345>1.1x0.239(gru), rollout 1.13>1.1x0.886(mean), fewshot -0.442<0.000-5pp | flops 3.14x -> needs flops-matched | 0.045 | no |
| cfc | 99846 | 0.98x | one_step :: one_step -0.0068 [-0.0083,-0.0053]*; irregular +0.0060 [+0.0023,+0.0099]*; rollout_last +0.7275 [+0.6193,+0.8470]*; fewshot -0.1782 [-0.1972,-0.1612]* | rollout 1.61>1.1x0.886(mean), fewshot -1.886<0.000-5pp | Y | 0.005 | no |
| s4 | 100232 | 0.99x | - :: one_step +0.0157 [+0.0129,+0.0187]*; irregular +0.0337 [+0.0290,+0.0388]*; rollout_last +3.4032 [+2.8082,+4.0375]*; fewshot -0.3434 [-0.4386,-0.2705]* | mse 0.172>1.1x0.157(gru), irregular 0.273>1.1x0.239(gru), rollout 4.29>1.1x0.886(mean), fewshot -2.001<0.000-5pp | Y | 0.007 | no |


## Verdict

Rule: recommend only if a candidate is recommended on >=2 datasets with >=1 real dataset (D1/D2/D3), budget-matched and cross-seed stable.

| candidate | recommended | real datasets | all datasets | note |
|---|---|---|---|---|
| ltc | no | - | - |  |
| cfc | no | - | - |  |
| s4 | no | - | - |  |

