# LNN 公平复测协议 v2（budget-matched，预注册）— v10.1

> 目的：上一轮 `lnn_fit_evaluation.md` 用 2 秒静态片段 + 单预算 + 只比 identity/ridge，得出
> "LNN NOT SUPPORTED"。用户判定该框架不公平：LNN 的价值是**轻量、训练快、可适应**，真正的问题是
> **同预算（同参数 ±10% AND 同 FLOPs 量级）下，较新的架构能否在更难/更长的数据上赢**；赢了就集成
> （可用异步避免阻塞）。
>
> 本文件是**结果产生前**写定的预注册协议。v1（`lit-methods` agent，2026-11-21 21:39）已存在；
> 本 v2 在**最终完整运行前**（2026-11-21 22:1x）写定，修订理由见 §0.1。v1 的 D1 部分运行只作为
> pilot 诊断，不进入最终 verdict；最终表全部由 v2 协议的工具重新生成。
>
> 约束：CPU only；只写 doc/tools + `build/tmp/lnn_fair` 产物；**不碰生产源码/进程/配置**；
> 不跑 compile.bat；不 git commit；构建前检查无 cc1plus/g++/cmake/msbuild（本轮实测为空）。
> 生产网关（5096 等）与其他 agent 实例（phoenix_iso）不触碰。

## 0. 问题与判据（先写死）

**研究问题**：在训练数据、输入信息、训练步数相同的条件下，liquid/连续时间架构（LTC/CfC/Liquid-S4-style）
能否在**参数 ±10%** 与**FLOPs/step ≤1.5× 最佳可训练基线**的预算内，于 held-out 数据上胜过
identity/mean/linear(ridge)/MLP/GRU/Transformer 中的最佳基线？

**不成立的替代解释必须先排除**：
1. 不是"没训够"：所有模型同 batch/同梯度步数/同数据；
2. 不是"没调 lr"：每个架构的 lr 只在 **train-only validation** 上选一次，再冻结用于全部数据集/预算/seed；
3. 不是"信息不公平"：所有模型看同一 PCA 输入；dt 对 LNN 是步长、对离散模型是**同维标量特征**；
4. 不是"只测规则短片段"：D4 专门构造非平稳+不规则采样；D1/D3 使用 longer T/真实帧序列；
5. 不是"seed 偶然"：3 seeds（初始化+数据顺序都随 seed 变），报 mean±sd；跨 seed sd/mean 是硬指标；
6. 不是"拿测试集调参"：PCA/标准化只 fit train；模型选择只看 train-only validation；测试集只最终评估一次。

## 0.1 v1 → v2 修订（均在最终运行前，附理由）

| # | v1 | v2 | 理由（代码审查/pilot 观察，与胜负无关） |
|---|---|---|---|
| 1 | `train_one` 在模型创建**之后**才 `manual_seed` | seed 在**构造模型前**固定 | v1 的 3 seeds 只变数据顺序、不变初始化，导致 `mse_sd≈0`，"3 seeds"名不副实 |
| 2 | 只按固定 80 epochs 训练 | 固定**梯度步数** 2500（或 200 epochs 上限），同 batch/同数据 | 避免不同序列长度/数据集规模下的训练量不可比 |
| 3 | 训练只用规则 dt，测试才丢帧 | 训练 50% 规则 + 50% 随机丢 30% 帧（dt=间隔） | 不规则测试若训练没见过 dt 是 OOD，对 LNN 不公平 |
| 4 | 输入 p=√B，D1 只 16 帧 | D1 600 clips ×24 帧；p 受 `n_train_frames/4` 上限约束 | 更长序列 + 防止小样本高维 PCA 过拟合 |
| 5 | 音频记为"数据缺口" | D3 用真实 Qwen2-Audio 40 ms 帧矩阵（510 windows/30 wavs） | 仓库确有 per-frame artifact；不伪造 4096 |
| 6 | 只做 params 匹配，FLOPs 仅报告 | **双匹配**：params-matched（主）+ FLOPs-matched（候选超出 1.5× 时必测） | 同参数下 LTC K=4 天然更贵；必须给"同 FLOPs"公平赛道 |
| 7 | 配对 bootstrap 按 test sequence 重采样 | 按**source**（clip/wav）重采样，D3 的 windows 不互相独立 | 同一 wav 的窗口相关，按窗口重采样会虚增显著性 |
| 8 | v1 的 D1 结果文件未标 pilot | 最终结论只用 v2 重新生成的 `results_D*.json` | 避免把 pilot 当结论 |
| 9 | PCA 后逐维 1/std 标准化 | 用 **全局标量** `sqrt(mean(var))` 归一化 | 逐维 1/std 会把 PCA 尾部近零方差分量的观测噪声放大；D4 生成器 oracle 的 raw MSE=0.003 被放大成 0.735，指标被噪声主导、无法区分模型。这是**测量有效性修复**，在最终运行前完成 |
| 10 | v1 文字"best baseline = 该指标最优者" | 明确为**逐指标**最佳基线（identity/mean 也参与）；FLOPs 参考另取最佳可训练基线 | 防止"对 native 最佳但 rollout 很差的基线"制造 rollout 假胜利；这是 v1 原意的明确化，在最终运行前写定 |

## 1. 数据（≥0.5k–2k sequences，按 source/clip 划分）

| ID | 数据 | 实际规模 | 构造/来源 | 划分 |
|---|---|---|---|---|
| D1 | HMDB51 **live 128-d concepts** | **600 clips ×24 帧** = 600 sequences / 13.8k transitions | `tools/lnn_fair_data.py live --clips 600 --frames 24`；ONNX additive_jepa vision encoder；clip 选择 seed=20261118（与 llava 工具一致） | 按 **clip** 70/30（seed=7） |
| D2 | LLaVA **576×4096** 帧矩阵（mean-token） | **100 clips ×8 帧** = 100 sequences / 700 transitions | `tools/llava_signal_matrix.py --l2-extract --clips 100 --frames 8`；CPU 1.73 s/帧 | 按 **clip** 70/30 |
| D3 | **Qwen2-Audio** 真实 40 ms 帧矩阵（4096-d） | **510 windows（16 帧）/ 30 wavs ×3 条件**；windows 共享 wav | `tools/lnn_fair_data.py audio`，来自 `runtime_store/models/audio_signal_matrix/fsc_both_20261119/matrices.pkl.npy` | 按 **wav** 70/30（同 wav 的 clean/noise10/noise0 与所有窗口同侧） |
| D4 | **合成非平稳 + 不规则采样** | **2000 sequences ×32 步** = 62k transitions | `tools/lnn_fair_data.py synth`；4 个线性+旋转 regime、随机切换、dt~U(0.5,2.5)、观测噪声 0.05、隐状态持续（regime 可从事后观测推断） | 按 **sequence** 70/30 |

- 合计 **3210 sequences**（D1 600 + D2 100 + D3 510 + D4 2000），全部按 source 划分，**绝不按帧划分**；
  总 transitions ≈ 13.8k + 0.7k + 7.65k + 62k = **84.2k**。
- **输入**：每数据集独立 PCA（只 fit train 帧）到 `p` 维，再用 train 统计量做**全局标量**归一化
  （`sqrt(mean(var))`；逐维 1/std 会放大 PCA 尾部的近零方差噪声，见 §0.1 #9）；所有模型看到同一 `p` 维。
- `p = min(d_in, max(8, round(sqrt(B))), max(8, n_train_frames // 4))`；因此 D1 的 p 上限 128，D2/D3 受
  train 帧数约束，D4 上限 128。p 在每数据集×预算下唯一，所有模型共享。
- 音频只用 Qwen 前端（true 40 ms / 4096-d contract）；live audio 帧率不同（66 vs 67），不做帧级配对。

## 2. 预算匹配模型（params ±10%；FLOPs 双赛道）

预算 `B ∈ {1k, 10k, 100k}` trainable params。

| 模型 | 结构（本实现） | 参数（精确由 PyTorch 计） | FLOPs/step（解析，见 §2.1） |
|---|---|---|---|
| identity | `ŷ_{t+1}=x_t` | 0 | 0 |
| mean | `ŷ=mean(Y_train)` | 0 | 0 |
| linear/ridge | 闭式 `W[x;dt;1]`（与现行 `LatentTransitionModel` 同类） | p²+2p | 2(p+2)p |
| MLP | 1 隐层 tanh | 2p h+3h+p | 2((p+1)h+hp) |
| GRU | 1 层 GRU cell（手写、可 mask）+ readout | 3(hp+h²+2h)+ph+p | 2(3(hp+h²+2h)+hp) |
| Transformer | 1 层 causal self-attn + FF + readout | ≈8h²+2ph | 2(8h²+2ph)（T=8 摊销） |
| LTC | Euler K=4，Hasani 2020：`dh/dt=−(1/τ+f)h+fA` | h²+2h(p+1)+3h+p | K·2(h²+(p+1)h)+2hp |
| CfC | 闭式门控（Hasani 2022） | 2h²+3hp+3h+p | 2(2h²+2(p+1)h+hp) |
| Liquid-S4-style | 对角输入相关 SSM：`s_t=exp(−softplus(W_a u)dt)⊙s_{t−1}+B u`，`y=Cs` | 3h(p+1)+hp+p | 2(2(p+1)h+hp) |

- 宽度 `h` 在 2..512 的偶数网格上扫描，选 `|params−B|/B` 最小的点；若 ≤0.10 记 `matched=True`，
  否则记最近点并标记 `matched=False`（不进入主结论）。
- **双匹配**：
  - `params` 匹配（主表）：上述 ±10%；
  - `flops` 匹配（公平赛道）：对 params-matched FLOPs 超过 `1.5×` 最佳可训练基线的候选（预期是 LTC），
    另扫宽度使 **FLOPs/step 落在最佳基线的 ±10%**，params 照实报（会更少）。
  - FLOPs-matched 变体只对**已通过 params-matched win+tolerance 筛选**的候选训练/评估（节省 CPU，
    不改变判定规则：没赢的候选不会因为换赛道而赢）。
- **最佳基线（win/tolerance 比较对象）** = **逐指标**在 `identity/mean/linear/MLP/GRU` 中的最优者：
  native MSE / irregular MSE / rollout 取最小，few-shot 改进取最大。identity/mean 是现行产品预测器类
  （`LatentTransitionModel`/identity），**必须被击败**；也不能用"某个基线在 native 上最好、但在 rollout 上很差"
  来构造假胜利。**FLOPs 参考**另取 `linear/MLP/GRU` 中 native MSE 最低且 params-matched 者
  （identity 0 FLOPs，不能定义等算力预算）。

### 2.1 FLOPs 与 CPU 成本

- FLOPs 按解析式计数（matmul 每个乘加计 2，逐元素激活计 1），对 T=8 的 forward 取平均（per step）。
- 实测 **CPU ms/step**：batch=1、T=8、torch 单进程 4 threads，预热 10 次后 50 次取中位数。
- 同时记录每个 run 的**训练墙钟秒数**（LNN 的"训练快"声称要由实测检验，不是假设）。

## 3. 训练协议（所有模型完全一致）

- 优化器 Adam；batch=64；**固定 800 个梯度 step**（不设 epoch 上限；每 step 重新采样丢帧 mask，
  等价于每个模型看同样的数据次数/更新次数，而不是同样的 FLOPs——LNN 的训练 FLOPs 代价单独报）。
  800 step 是 CPU 可承受上限（LTC 100k/B=100k 每 step ≈0.4 s），对 7 个可训练架构完全一致。
- `lr`：每架构在 **train-only validation**（train 内 15%）上用 `{1e-3, 3e-3, 1e-2}`、seed=0、B=1k、
  400 step 的 pilot 选一个（min val MSE），之后**冻结**用于所有数据集×预算×seed。
- 初始化：模型构造前 `torch.manual_seed(1000*seed + arch_id)`；数据顺序 `RandomState(seed*1000+epoch)`。
- 丢帧训练：每 epoch 对每条 train sequence，50% 概率不丢帧（dt=1），50% 概率随机丢 30% 内部帧
  （保留首帧与足够长度，dt=相邻观测间隔）。padding 到 batch 内最大长度；padded step 的 `dt=0`、
  对 GRU/LTC 不更新状态、对 attention 用 causal mask（padding 在尾部）。
- 3 seeds (0/1/2)；报 mean±sd；不 early-stop、不按测试集挑 checkpoint。

## 4. 指标

全部在标准化特征空间；per-source 先算，再聚合。主指标（pre-registered）：

1. **native one-step MSE + cosine**：规则采样（dt=1），held-out。
2. **irregular-dt MSE**：test 固定 drop mask（seed=13，丢 30% 内部帧）；预测下一个**被观测**帧，
   `dt` = 间隔帧数；所有模型拿到同维 dt 信息（LNN 用作步长，离散模型作标量特征）。
3. **long-horizon rollout**：native 序列，前 5 帧 warm-up，自回归 H 步（D1/D3/D4 H=8；D2 H=4），
   报 step-1/2/4/last 的 MSE 与增长率（step_last / step_1）。
4. **few-shot online adaptation**：每个 test source 克隆模型，在该 source native 序列前 5 个 transition
   上 5 步 SGD（lr=1e-2，所有模型相同），比较 adapt 前后 next-5 MSE（相对改进）。T<11 的数据集（D2）报 N/A。
   为控制 CPU 时间，每数据集最多取 **120 个 test source**（按 test 顺序前 120，确定性），3 seeds 全跑。
5. **cross-seed stability**：3 seeds 聚合 MSE 的 `sd/mean`；>0.25 记为不稳定。

辅助指标：训练墙钟、训练总 FLOPs、CPU ms/step、参数量、rollout 增长。

## 5. 统计与推荐规则（预注册，不满足就不实现）

- **配对 bootstrap**：以 **source** 为重采样单位（D1 clip / D2 clip / D3 wav / D4 sequence），
  per-source 误差先在 3 seeds 上平均，再对 (candidate − best baseline) 做 2000 次重采样，95% CI。
- 对每个 dataset×budget，candidate ∈ {LTC, CfC, Liquid-S4} 记：
  - `win`：在 ≥1 个主指标上 CI 排除 0 且方向更好（MSE/rollout 更低；few-shot 改进更高）；
  - `tolerance_ok`：其余 MSE 类主指标不差于 best baseline 的 110%，cosine 不低 5pp；
  - `budget_ok`：params ±10% **AND**（候选 FLOPs ≤1.5× best baseline，或 FLOPs-matched 变体满足 `win`）。
- **推荐（recommended）**当且仅当：
  1. `win` + `tolerance_ok` + `budget_ok`；
  2. 在 **≥2 个数据集**成立，且其中 **≥1 个真实数据集**（D1/D2/D3）；
  3. 该 candidate 的 cross-seed `sd/mean ≤ 0.25`。
- **只在 D4（合成）赢** → 结论写 "SYNTHETIC-ONLY / NEEDS-MORE-DATA"，**不实现**。
- **只在 1 个真实数据集赢** → "SINGLE-DATASET / NEEDS-MORE-DATA"，**不实现**。
- 若 **GRU/Transformer** 赢而不是 liquid 家族：如实报告"newer architecture wins, but not an LNN"；
  本任务的集成条件是 liquid candidate，故**不做 LNN 集成**（可在结论里给替代建议）。
- 若推荐成立：实现**胜出 seam** 的 flag 化集成（`active_inference.hpp` latent transition 或
  `meme_producer` pooling），**异步 worker 更新、绝不阻塞 mission tick**；sidecar 构建 + 单测 +
  隔离验证；生产二进制/配置/进程**不动**。若没有推荐 → 明确"不实现"。

## 6. 实现条件与安全边界（若推荐成立才执行）

- 只新增 sidecar 文件/flag（例如 `phoenix/lnn_*.hpp` + 独立编译单元），不修改生产默认路径。
- 异步：更新在独立线程/队列，mission tick 只读快照；有界队列、丢旧帧策略、原子替换、可一键关闭。
- 构建：**不跑 compile.bat**；用独立 g++ 编译 sidecar 单测（先确认无运行中的 cc1plus/g++/cmake）。
- 验证：隔离目录/临时 DB；不连接生产网关；不写 runtime_store 生产路径（用 build/tmp）。
- 回滚：flag 默认 false；删除 sidecar 即可回到现状。

## 7. 限制（写进最终报告）

1. CPU-only / 2500 steps / 3 seeds：更大训练预算下的收敛差异未测。
2. LNN 实现是 LTC Euler K=4、CfC 闭式、Liquid-S4-style 对角 SSM，不是完整 S4 kernel/全矩阵 A。
3. PCA 到 p 维是"同预算受控近似"，不等于在原始 4096 维上训练 LNN。
4. D2 只有 100 clips×8 帧（CPU 提取上限）；D3 只有 30 个 wav（510 个相关窗口），source 级 CI 的自由度有限。
5. D4 是"LNN 文献目标场景"的替身（非平稳+不规则），不代表真实任务分布。
6. 集成只在推荐成立时做；本协议不允许为"让它赢"而改判据/数据/seed。

## 8. 复现

```powershell
$py = "runtime_store\venvs\vision-cu111\Scripts\python.exe"
# 数据（首次）
& $py tools\lnn_fair_data.py live --clips 600 --frames 24
& $py tools\llava_signal_matrix.py --l2-extract --clips 100 --frames 8 --out-dir build\tmp\lnn_fair\matrix_T8_100 --threads 24
& $py tools\lnn_fair_data.py audio
& $py tools\lnn_fair_data.py synth --sequences 2000 --T 32
# 基准（每数据集一个进程，4 threads each）
& $py tools\lnn_fair_bench.py --dataset D1
& $py tools\lnn_fair_bench.py --dataset D2
& $py tools\lnn_fair_bench.py --dataset D3
& $py tools\lnn_fair_bench.py --dataset D4
# 汇总/CI/判定
& $py tools\lnn_fair_analyse.py
```

产物：`build/tmp/lnn_fair/results_D{1..4}.json`、`analysis.json`、`results_tables.md`；
结论写入 `doc/v10.1/lnn_fair_evaluation.md`。
