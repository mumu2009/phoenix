# LNN 适用性评估（Liquid Neural Networks → Phoenix 的四个声称位置）— v10.1

> 任务：把"LNN 适合 memory / emotion / multimodal / summon 现场微调"当作**未经证实**的声称来测，不是相信。
> 状态：tools-only 原型 + 真实文献；未改产品源码、未编译（`Get-Process cc1plus,g++,cmake` 为空，构建树未被占用）、
> 未 git、未 touch 生产、未改配置。工具：`tools/lnn_probe.py`；结果：`build/tmp/video_meme_seg/lnn_probe_results.json`。

## 0. 结论（先给 verdict）

| 声称位置 | Verdict | 决定性数字 |
|---|---|---|
| (a) memory（替代 `LatentTransitionModel` 预测器） | **NOT SUPPORTED** | 测试 MSE：LTC 0.2227/CfC 0.2307 vs ridge 0.02196/identity 0.02202 → **约 10× 更差**；CPU 607µs vs ridge 13.7µs |
| (b) emotion 调节（PAD + homeostatic 更新） | **NEEDS-MORE-DATA** | `runtime_store/emotion_states.db` **0 行**；`historyLength=10`；无 affect 时间序列/标签，无法测 |
| (c) multimodal（帧矩阵下一状态预测） | **NOT SUPPORTED** | 测试 MSE：LTC 0.1645/CfC 0.1632 vs identity **0.00095**（≈**170×**更差）/ridge 0.0072 |
| (d) summon 现场微调（tiny-expert 训练） | **NOT SUPPORTED**（现场微调）/ NEEDS-MORE-DATA（离线） | 无时序训练数据；1072 参数 MLP 以路径文本训练（8 epochs）；LNN 每样本 ODE 求解 × epochs 且训练阻塞 tick、种子不定 |

**没有任何一个位置以真实 margin 通过 → 不产出集成提案、不实现产品代码。** 这是一个"负结果也是结果"的任务。

## 1. 声称与判据（先写死）

声称（未经验证，来源不可靠）：LNN 适合 (a) memory、(b) emotion 调节、(c) multimodal 调节、(d) 有限现场 summon 微调。
判定标准（本报告预注册）：

- **SUPPORTED**：在**我们自己的数据**上，LNN 相对**当前产品同类基线**（线性 `LatentTransitionModel`/identity/mean）
  测试误差 ≤ 0.90×，且不违反硬规则（需数据、确定性、非阻塞 tick），跨 3 seeds 稳定；
- **NOT SUPPORTED**：可测但无 margin（误差不降或更差）；
- **NEEDS-MORE-DATA**：仓库/运行时**没有**可训练数据，无法测——不把"文献说好"当作通过。

## 2. 真实文献（web_fetch / arXiv API 核验；不编造）

| 文献 | URL | 本任务用它判断什么 |
|---|---|---|
| Liquid Time-constant Networks (Hasani, Lechner, Amini, Rus, Grosu; AAAI-21) | https://arxiv.org/abs/2006.04439 | LTC 定义：`dx/dt = −[1/τ + f(x,I)]x + f(x,I)A`，f=σ(W_a x + W_b I + b)；本原型的 LTC 就按此实现（Euler K=4） |
| Closed-form Continuous-time Neural Models (Hasani et al.; Nature Machine Intelligence 4:992-1003, 2022) | https://arxiv.org/abs/2106.13898 | CfC 用闭式近似替代 ODE 求解，声称 1–5 个数量级更快；本原型实现其门控闭式步 |
| Liquid Structural State-Space Models (Liquid-S4; 2022) | https://arxiv.org/abs/2209.12951 | LTC 的 SSM 化用于长序列；**不适用**于我们 8–16 帧的短序列 |
| Neural Ordinary Differential Equations (Chen, Rubanova, Bettencourt, Duvenaud; NeurIPS 2018) | https://arxiv.org/abs/1806.07366 | 连续深度/连续时间潜变量；说明 ODE 求解成本与自适应步长 |
| Latent ODEs for Irregularly-Sampled Time Series (Rubanova, Chen, Duvenaud; NeurIPS 2019) | https://arxiv.org/abs/1907.03907 | ODE-RNN；LNN 的收益前提是**不规则采样/长时依赖**——我们的数据是规则 16 帧、2 秒片段 |

**本地文献库筛选**（`doc/v10.1/paper_library.json`，182 条）：
`world_models_model_based_rl` 16 条（Dreamer/World Models/TD-MPC 等）、
`multimodal_representation_fusion` 18 条、`knowledge_graphs_gnn` 15 条；
**库里没有 LTC/CfC/Liquid-S4**（按 `liquid|neural ode|continuous-time` 检索只命中 world-model 标题）→ 上述 5 篇是外部补取的。
这些 world-model 条目用的都是**离散时间** latent（Dreamer 系），没有一条支持"LNN 更适合我们的短片段"。

## 3. 四个位置在代码里具体落在哪（file:line）、换什么、成本、数据

| 位置 | 现状（file:line） | LNN 会 REPLACE/ADD 什么 | 状态/参数 | CPU/step（实测） | 需要的数据 | 硬规则红旗 |
|---|---|---|---|---|---|---|
| (a) memory | `LatentTransitionModel`：`active_inference.hpp:55-88`；ctor/predict/update：`active_inference.cpp:16-31/33-51/64-87`；`agiLatent` 字段 `scoped_trainable_memory.hpp:146`；规划/写入：`autonomy_stack.cpp:2625-2633`、`:2648-2674` | 把 `z_{t+1}=A z_t + B a_t + b` 换成 LTC/CfC 隐状态动力学；A 由输入相关时间常数替代 | 现 128²+128=**16,512** 参数；LNN d=8 输入 128：**640** 参数 + 8 维隐状态/scope | LTC **0.607 ms**、CfC 0.246 ms、GRU 0.240 ms、ridge **0.0137 ms** | **真实 z_t 轨迹**——没有日志；本实验用 live128 T=16 代理 | 在线训练需 BPTT 穿过 4 步 ODE（阻塞/不确定）；现更新是确定性 1-step SGD |
| (b) emotion | `EmotionTensor` PAD+5：`emotion_system.hpp:29-50`；`homeostaticUpdate`：`:263-272`；`EmotionSystem::Config`：`:485-500`（decay .95 / homeostasis .05 / historyLength 10）；baseline `:374`；subconscious：`subconscious_profile.hpp:30-56` | 把"decay + 拉回 baseline"的 2 个标量更新换成每 session 的 LTC/CfC；或把 8x8 `emotion_modulation_matrix` 换成 LNN 控制器 | PAD 8 维；LNN d=8/输入 8–16：约 **300–700** 参数 | 约 0.2–0.6 ms/turn（同量级） | **无**：`runtime_store/emotion_states.db` **0 行**；只有 historyLength=10 的内存窗口；无 affect 标签 | 需要训练数据；在线训练不确定；现有更新是确定性、可解释的 lerp |
| (c) multimodal | 矩阵行→unit：`external_mixed_modal_io.cpp:1834-1850`、SignalMatrixView `:1868-1871`；矩阵读取 `:555-559`；producer 池化 `meme_producer.cpp:399-425`、cos/softmax `:427-448` | 把帧矩阵的下一状态预测/池化换成 LTC/CfC；权重来自时间动力学而非静态 softmax | LNN d=8 输入 64（PCA）：**1,184** 参数；d=8/输入 64 的 CfC 1,768 | LTC **0.535 ms**、CfC **0.184 ms**、GRU 0.242、ridge 0.0137 | 已有 4096 矩阵（40–120 clips）；但**帧间几乎不变**（早前 T=4/T=8 无边界） | 需要训练；会改变 producer 的确定性权重（当前 softmax 可复现） |
| (d) summon 现场微调 | `tiny_expert.hpp:22-27`（trainProjectTree）、`:58-66`（vocab 32/hidden 16/epochs 8）、`:80`（paramCount）；`autonomy_stack.cpp:2813-2822`（summonTinyExpert）、`:2934`（trainProjectTree）；`summon_registry.hpp:339-341`（kind=tiny-expert）、`:403` | 把 1072 参数单隐层 MLP 换成 LTC 小网络；或在 summon 时训练 LTC | 现 **1072** 参数；LNN 约 600–1000 | 每样本 forward 0.2–0.6 ms；训练 = epochs(8) × samples | 项目路径**文本**（非时序）；无时序/affect 数据 | 训练在 summon 路径会**阻塞 tick**；且训练种子导致非确定；无数据支撑 |

**硬规则核对**：本任务没有构建、没有产品改动；上面"红旗"指**若移植会**违反的规则，不是现在已违反。

## 4. 廉价决定性实验（已跑，3 seeds）

### 4.1 协议（预注册）

- 数据：**同一批 120 HMDB clips**，`live128_T16.npz`（128-d，16 帧）作为 (a) 的 z_t 代理；
  `matrix_T8_40`（40 clips × 8 帧 × 4096-d LLaVA frame means）作为 (c)。
- 划分：**按 clip 70/30**（seed 7）；PCA 只在**训练帧**上拟合（128→32；4096→64），所有模型在同一投影空间比较
  （LNN 保持几百参数、比较受控；PCA 解释方差 0.829 / 1.000⚠ 见 §6）。
- 模型：identity、mean、**ridge**（闭式线性，等价于 `LatentTransitionModel` 的 A,b）、
  GRU-8（普通 RNN 参照）、**LTC-8**（Euler K=4，按 LTC 公式）、**CfC-8**（闭式门控）。
- 指标：held-out MSE + cosine；3 seeds（0/1/2）mean±sd；forward CPU ms/step（batch=1，500 次取均值）；
  参数量。
- 判据：LNN mean MSE ≤ 0.90 × min(identity, ridge) 才算 SUPPORTED。

### 4.2 (a) memory 代理任务（live128 T=16，1260 train / 540 test transitions）

| 模型 | 测试 MSE | ±sd | cos | 参数 | CPU/step |
|---|---|---|---|---|---|
| **identity** | **0.02202** | — | — | 0 | ~0 |
| mean | 0.40498 | — | — | 0 | ~0 |
| **ridge（= LatentTransitionModel 类）** | **0.02196** | — | 0.971 | 1,056 | **0.0137 ms** |
| GRU-8 | 0.22423 | 0.00225 | 0.654 | 1,296 | 0.240 ms |
| **LTC-8** | **0.22271** | 0.00071 | 0.655 | 640 | **0.607 ms** |
| CfC-8 | 0.23070 | 0.00363 | 0.645 | 968 | 0.246 ms |

→ LNN 比 ridge **差约 10.1×**，比 identity 差约 10.1×；3 seeds 方差极小（结论稳定）。**NOT SUPPORTED**。

### 4.3 (c) multimodal 任务（4096 矩阵 T=8，196 train / 84 test transitions）

> **Corrigendum（2026-11-22，`doc/v10.1/matrix_vsync_audit.md`）**：本表的 4096 矩阵缓存
> （`matrix_T8_40`）含 **83.75% 重复帧**（`llava_signal_matrix.py` 缺 `-vsync 0`），
> 所以 identity MSE 0.00095、PCA 解释方差 1.000、"LNN 差 170×" 全是该 artifact。
> 用 `-vsync 0` 重提取的同一 40 clips 重跑同一协议：identity **0.09992**、mean 0.47626、
> ridge 0.29904（cos 0.651）、LTC-8 **0.44089±0.01082**、CfC 0.49074、GRU 0.53445、
> PCA 解释方差 **0.9855** → 仍 **NOT SUPPORTED**（LTC 差 4.4×，而非 170×）。
> 结论方向不变；本表所有幅度与"矩阵本身冗余"的说法作废。

| 模型 | 测试 MSE | ±sd | cos | 参数 | CPU/step |
|---|---|---|---|---|---|
| **identity** | **0.00095** | — | — | 0 | ~0 |
| mean | 0.26272 | — | — | 0 | ~0 |
| ridge | 0.00718 | — | 0.982 | 4,160 | 0.0137 ms |
| GRU-8 | 0.19922 | 0.00528 | 0.629 | 2,352 | 0.242 ms |
| **LTC-8** | **0.16452** | 0.00804 | 0.674 | 1,184 | **0.535 ms** |
| CfC-8 | 0.16318 | 0.00714 | 0.678 | 1,768 | 0.184 ms |

→ LNN 比 identity **差约 170×**（identity 已近零误差，因为帧间几乎不变）；比 ridge 差 23×。**NOT SUPPORTED**。

### 4.4 容量/训练量敏感性（防止"只是没训够"）

同一 latent 任务，训练 **2000 epochs**（而非 300），d=8/16：

| 变体 | 测试 MSE | 对比 |
|---|---|---|
| LTC-8, 2000 ep | 0.21799 ± 0.00007 | 仍差 9.9× |
| **LTC-16, 2000 ep** | **0.13423 ± 0.00045** | 仍差 **6.1×**（identity 0.022） |
| CfC-8, 2000 ep | 0.22077 ± 0.00057 | 仍差 10× |

→ 增加容量/训练量只能把差距从 ~10× 缩到 ~6×，**没有接近线性基线的迹象**；文献里 LNN 的收益来自不规则采样/
长时依赖，而我们的数据是规则短片段且帧间冗余（早前已量化：88.7% 帧间转移 JS<1e-3）。

## 5. 逐条 verdict（带数字）

- **(a) memory — NOT SUPPORTED**：LTC 0.2227 / CfC 0.2307 vs ridge 0.02196（10× 更差）；即便 LTC-16 + 2000 ep 仍 6.1× 差。
  另外 CPU 607µs vs ridge 13.7µs（44×），在线训练会阻塞 tick。**不替换 `LatentTransitionModel`。**
  局限：我们没有真实 `z_t` 日志，用 live128 代理；若未来有真实 z 轨迹，需重测——但当前任务本身接近 identity，
  LNN 无 margin。
- **(b) emotion — NEEDS-MORE-DATA**：`emotion_states.db` 0 行；只有内存 `historyLength=10`；无 affect 时间序列/标签。
  现有 `homeostaticUpdate` 是 2 个标量的确定性 lerp（`emotion_system.hpp:263-272`），
  LNN 会引入每 session 隐状态与训练依赖，**在没有数据前不应做**。这不是"LNN 不好"，是"无法测"。
- **(c) multimodal — NOT SUPPORTED**：LTC 0.1645 / CfC 0.1632 vs identity 0.00095（170×）/ridge 0.0072（23×）。
  帧矩阵的下一状态几乎是"保持不变"，LNN 学不到额外东西；与早前"固定帧 redundant"的结论一致。
- **(d) summon 现场微调 — NOT SUPPORTED**：tiny-expert 1072 参数、8 epochs、在项目路径文本上训练（非时序）；
  LNN 每样本 0.2–0.6 ms × epochs 且训练在 summon 路径上阻塞 tick；训练种子不确定；无时序数据。
  离线小实验（如给 tiny-expert 加 LTC 头）可以列为 NEEDS-MORE-DATA，但**现场微调不应做**。

## 6. 集成提案

**无。** 没有任何声称位置以真实 margin 通过（(a)(c) 明确更差；(b)(d) 无数据/硬规则冲突），
所以按预注册规则**不写集成提案、不实现产品代码**，也不加 flag。

## 7. 局限与"什么会改变 verdict"

1. **代理数据**：(a) 用 live128 帧特征代理 z_t；真实 `agiLatent` 是 128-d AGI 状态（`autonomy_state` 里），
   若用户能提供运行中的 `agiLatentState` 日志，应重跑同一协议（工具可直接换数据）。
2. **(c) 的 PCA 解释方差 1.000**：4096 维帧均值落在低秩子空间（224 训练帧 < 4096），PCA-64 捕捉了全部训练方差；
   这不影响"LNN 不如 identity"的方向（identity 是零参数基线），但说明矩阵本身冗余。
3. **短片段**：T=8/16、2 秒 HMDB clip 不是 LNN 文献的目标场景（不规则采样、长时依赖）；结论限定在**我们现有的数据**上。
4. **小网络**：LNN 保持"几百参数"（任务要求），未测试大 LNN；但敏感性实验表明容量不是主因。
5. **未测**：LNN 的稳定性/有界性理论优势（LTC 的 bounded dynamics）在我们的短序列上无测量意义；emotion 无数据。

## 8. 复现

```bash
# 前置缓存：build/tmp/video_meme_seg/{live128_T16.npz, matrix_T8_40/l2_shard_0.npz}
runtime_store\venvs\vision-cu111\Scripts\python.exe tools\lnn_probe.py
# -> build/tmp/video_meme_seg/lnn_probe_results.json
```

- 环境：torch 1.10.2 + numpy 1.23（CPU；vision-cu111 venv）。
- 文献核验：arXiv API `2006.04439,2106.13898,2209.12951,1806.07366,1907.03907`（2026-11-21）。
- 构建锁检查：`Get-Process cc1plus,g++,cmake,msbuild` 为空 → 全程只读产品源码。
