# LNN 公平复测协议（budget-matched，预注册）— v10.1

> 目的：纠正上一轮"LNN vs identity on 2s 静态片段"的不公平结论。问题改为：
> **在相同参数预算（±10%）和可比 FLOPs 下，较新的连续时间/液体架构能否在更难/更长的数据上赢**。
> 本文件是**预注册协议**，在跑结果前写定；结果与 verdict 在 `doc/v10.1/lnn_fair_evaluation.md`。
> 约束：tools/doc only、CPU only、no compile.bat、no production touch、no git commit；
> 另有 `phoenix_iso`（pid 53284）是其他 agent 的隔离实例，不触碰；构建锁检查：无 cc1plus/g++/cmake。

## 1. 数据（≥0.5k–2k sequences，按 source/clip 划分）

| ID | 数据 | 规模（目标） | 来源/生成 | 备注 |
|---|---|---|---|---|
| D1 | HMDB live128 | **400 clips × 16 帧** = 6,400 transitions（400 sequences） | `build/tmp/lnn_fair/live128_T16_400.npz`（已提取，segmentation 编码器） | 已存在，clip 级划分 |
| D2 | LLaVA 576×4096 帧矩阵 | **100 clips × 8 帧** = 700 transitions（100 sequences） | `build/tmp/lnn_fair/matrix_T8_100/l2_shard_0.npz`（llava_signal_matrix.py，1.73 s/帧，后台） | 4096-d mean-token；PCA 到预算维 |
| D3 | audio 帧特征 | 尽量 ≥0.5k transitions | 优先用 `runtime_store/models/audio_signal_matrix` 现有 artifact（Qwen 40 ms/4096 帧空间）；若只有 utterance 级特征，则建 speaker 链序列并**明确标注为补充** | 不伪造 4096 帧空间（audio_signal_matrix 自身有 SILENT FAKE FRAMES 禁令） |
| D4 | synthetic 非平稳 | **2,000 sequences × 32 步** = 62,000 transitions | 合成器：3 个线性 regime 切换（切换点随机），每步 dt~U(0.5,2.0)（不规则采样），观测噪声；seed 固定 | 压力测试：LNN 文献的目标场景（非平稳+不规则） |
| D5 | （可选）audio Qwen 帧 | 24 wavs × 75 帧 | 若 D3 artifact 不够且时间允许，用 `tools/audio_signal_matrix.py --mode single --frontend qwen` 抽 | 0.13 s/帧，仅在预算允许时 |

**划分**：一律**按 source/clip/sequence 70/30**（seed=7），同一 clip 不跨 train/test；PCA/标准化只在 train 上拟合。
`sequence` 定义：一个 clip/一段 regime 的连续帧；D1 400、D2 100、D4 2000（D3 按可得 artifact 报数）。

## 2. 预算匹配模型（params ±10%；FLOPs 一并报告）

预算：**B ∈ {1k, 10k, 100k}**（trainable params）。
对每个数据集，输入维 `p = min(d_in, round(sqrt(B)))`（1k→32；10k→100；100k→128/受 d_in 限制），
PCA 只在 train 拟合。所有模型看到同一 `p` 维特征。

| 模型 | 结构 | 参数（近似） | 匹配方式 |
|---|---|---|---|
| identity | 0 参数参考 | 0 | 不匹配（参考线） |
| mean | 0 参数参考 | 0 | 不匹配 |
| linear/ridge | 闭式 `W x + b` | p²+p | 闭式解，参数天然≈B（p=√B） |
| MLP | 单隐层 tanh | 2·p·h | 扫 h 匹配 B±10% |
| GRU | 1 层 GRU + readout | 3(hp+h²+2h)+ph | 扫 h |
| Transformer | 1 层 self-attn（窗口 4）+ readout | ~8h²+ph | 扫 h |
| LTC | 4 步 Euler（Hasani 2020 公式） | h²+hp+2h+ph | 扫 h |
| CfC | 闭式门控步（Hasani 2022） | 2h²+3hp | 扫 h |
| Liquid-S4-style | 对角输入相关 SSM：x_t=exp(−softplus(Wa·u)dt)⊙x_{t−1}+B u；y=Cx | 3hp+h | 扫 h |

**FLOPs/step**：按解析公式计数（matmul 乘加各算 1；激活按元素），每模型一份；同时实测 **CPU ms/step（batch=1，500 次中位数）**。
**公平性约束**：跨架构比较只在 params 在目标 ±10% 内 **且** FLOPs 比 ≤1.5×（对 best baseline）时计入主结论；
超出的组合报实际值但不用于推荐。

## 3. 指标（全部在标准化特征空间；3 seeds；mean±sd）

1. **one-step MSE + cosine**（held-out）；
2. **irregular dt**：test 时随机丢 30% 帧，预测下一个**被观测**帧；输入含 `Δ`（间隔帧数）；
   LTC/CfC/Liquid-S4 把 `Δ` 用作 dt，GRU/Transformer/linear 把 `Δ` 作为额外标量特征（同等信息）；
3. **long-horizon rollout**：从 t 自回归 H=8 步，报告 step-1/2/4/8 的 MSE（误差增长）；
4. **few-shot online adaptation**：每个 test sequence 前 5 个 transition 上做 5 步 SGD，比较 adapt 前后 next-5 MSE；
   报告相对改进（identity 无参数，不参与）；
5. **cross-seed stability**：3 seeds 的 test MSE `sd/mean`（越小越稳）。

## 4. 推荐规则（预注册；不满足就不实现）

在**预算匹配**（params ±10%、FLOPs ≤1.5×）下，只有同时满足以下三条才推荐并实现：

1. 配对 bootstrap（按 test sequence 重采样 2000 次）在**至少 1 个**主指标上 **95% CI 排除 0**：
   `MSE_one-step` 或 `MSE_irregular` 或 `rollout@8` 或 `few-shot 改进`，方向优于 **best baseline**
   （best baseline = identity/mean/linear/GRU/MLP 中该指标最优者）；
2. 其他主指标相对 best baseline **不恶化 >10%**（MSE 类）或 >5pp（cosine）；
3. 结论至少在 **2 个数据集**或 **1 个数据集 + D4 合成压力集**上成立（避免单数据集偶然）。

若只有合成集赢、真实数据全不赢：结论写 **"NEEDS-MORE-DATA / 只适合非平稳合成场景"**，**不实现**。
若真实数据 + 合成都赢：按 Lead 指示实现**胜出 seam 的 flag 化集成**（`active_inference.hpp` latent transition 或
`meme_producer` pooling），**ASync 更新、绝不阻塞 mission tick**；sidecar 构建 + 单测 + 隔离验证，禁 compile.bat。

## 5. 实现/复现

- `tools/lnn_fair_bench.py`：数据加载、预算匹配、train/eval、指标、配对 bootstrap、JSON+markdown 表。
- 运行：`runtime_store\\venvs\\vision-cu111\\Scripts\\python.exe tools\\lnn_fair_bench.py`
- 输出：`build/tmp/lnn_fair/results.json`、`results_tables.md`。
- 时间预算：matrix 提取后台 ~20 min；bench（9 模型×3 预算×3 seeds×4 数据）预计 30–45 min CPU。
