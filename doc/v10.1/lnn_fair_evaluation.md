# LNN 公平评估 v2（budget-matched，含实现判定）— v10.1

> 任务：v1 的 `lnn_fit_evaluation.md` 用 2 秒静态片段 + 单预算 + 只比 identity/ridge，得出
> "LNN NOT SUPPORTED"。用户判定该框架不公平：LNN 的价值是**轻量、训练快、可适应**，真正的问题是
> **同预算（同参数 ±10% AND 同 FLOPs 量级）下，较新的架构能否在更难/更长的数据上赢**；赢了就集成
> （可用异步避免阻塞）。
>
> 本报告是**预注册协议 v2**（`doc/v10.1/lnn_fair_protocol.md`，最终运行前写定）的结果。
> 工具：`tools/lnn_fair_data.py`（数据）、`tools/lnn_fair_bench.py`（训练/指标/预算匹配）、
> `tools/lnn_fair_analyse.py`（按 source 的配对 bootstrap + 判定）。
> 原始结果：`build/tmp/lnn_fair/results_D{1..4}.json`；全表：`build/tmp/lnn_fair/results_tables.md`；
> CI/判定：`build/tmp/lnn_fair/analysis.json`。
>
> 约束：CPU only；只改 doc/tools/build/tmp；**生产源码/配置/进程未动**；未跑 `compile.bat`；
> 未 git commit。运行期间检测到另一个 agent 的 g++ 构建（非本任务），本任务未启动任何构建。
> 隔离：未连接生产网关（5096 等），未触碰 `phoenix_iso`。

## 0. 结论（TL;DR）

**没有 liquid 候选（LTC/CfC/Liquid-S4）通过预注册推荐规则；不集成、不写产品代码。**
但在公平协议下，结论比 v1 精细得多：

| 数据集 | 最佳经典基线（逐指标，含 identity） | 最佳 liquid | liquid 是否赢 | 关键数字 |
|---|---|---|---|---|
| D1 视频 live128（600×24） | linear：MSE **0.0509 / 0.0694 / 0.0729**（1k/10k/100k） | LTC 1k 0.3915；LTC 10k 0.3233；**S4 100k 0.0968** | 否 | 最好 liquid 仍比 linear 差 **1.33×**（100k）；1k/10k 差 4.7–7.7× |
| D2 LLaVA 4096（100×8） | **identity：0.00657 / 0.00792 / 0.00797** | S4 0.1397 / 0.3158 / 0.2730 | 否 | 帧间近乎不变；最好的神经网络也差 **17–40×** |
| D3 音频 Qwen 4096（510 windows/30 wavs） | linear：**0.4222 / 0.4020 / 0.4575** | S4 0.4518；LTC 0.4458；LTC 0.5430 | 否 | 最好 liquid 差 **7–19%**；rollout/few-shot 更差 |
| D4 合成非平稳（2000×32） | 逐指标：MLP 0.1594（1k）/ GRU 0.1484（10k）/ GRU 0.1566（100k） | **S4 0.1575（1k，one-step CI 胜）**；CfC 0.1530（10k）；**CfC 0.1498（100k，one-step CI 胜）** | 局部是，但**整条规则否** | one-step 赢；但 rollout 输给 mean（0.886 vs 最好 liquid 1.06–1.13）、few-shot 输给 linear/identity（最好 liquid −22% ~ −44% vs 0 ~ +4.2%）→ tolerance 直接否 |

- **推荐数 = 0**：LTC/CfC/S4 在 4 个数据集 × 3 个预算上，没有任何一个组合同时满足
  `win + tolerance + budget_ok + ≥2 数据集（含 ≥1 真实）`。`analysis.json` 的三个 candidate verdict 全为
  `recommended:false`。
- **较新架构确实在 D4 的 one-step/irregular 上赢过 linear**（Trans 0.1266/0.1393；CfC 0.1498），
  但**在 LNN 声称最强的两个轴（long-horizon rollout、few-shot 适应）上输给 mean/identity/linear**。
  这不是"没调好"能解释的方向性反转：D4 的 mean rollout = 0.886，所有神经网络 ≥ 1.06；D4 few-shot
  linear = +4.2%（1k），所有 liquid 为 −22% ~ −200%。
- **v1 的"NOT SUPPORTED"在公平框架下仍成立，但理由被修正**：不是"LNN 比 identity 差 170×"，
  而是"在同参数预算下，liquid 的 one-step 可以接近/局部超过线性，但在长程 rollout 与 few-shot 上
  系统性更差；在真实 D1/D2/D3 上甚至不接近最佳经典基线"。
- **集成：无。** 未新增 flag、未改 `active_inference.hpp`/`meme_producer.cpp`、未构建、未部署。

## 1. 这次为什么算"公平"（v1 → v2 的实质修正）

预注册协议 v2 在最终运行前写定（`doc/v10.1/lnn_fair_protocol.md` §0.1），关键修正：

| 维度 | v1 | v2（本报告） |
|---|---|---|
| 训练量 | 80 epochs，D1 上实际只有 **80 个梯度 step** | **800 个梯度 step**，batch 64，同数据/同 mask 机制；10× |
| seed | 构造模型后才 `manual_seed` → 3 seeds 只变数据顺序，`mse_sd≈0` | seed 在**构造模型前**固定；3 seeds 有真实初始化差异 |
| 不规则采样 | 只在测试时丢帧（训练没见过 dt） | **训练 50% 规则 + 50% 随机丢 30%**（dt=间隔），测试固定 mask；dt 对 LNN 是步长、对离散模型是同维标量特征 |
| 数据 | D1 16 帧；无音频 | D1 **600×24**；D2 **100×8**（LLaVA 4096）；D3 **510 个 Qwen 2-Audio 40 ms 真帧窗口/30 wavs**；D4 **2000×32** 合成非平稳 |
| 输入归一化 | PCA 后逐维 1/std | **全局标量** `sqrt(mean(var))`：逐维 1/std 会放大 PCA 尾部近零方差噪声（D4：生成器 oracle 的 raw MSE 0.003 被放大成 0.735，指标被噪声主导）。这是测量有效性修复 |
| 基线 | 只比 identity/ridge | **逐指标**最佳经典基线（identity/mean/linear/MLP/GRU 都参与）；FLOPs 另参考最佳可训练基线 |
| 统计 | 按 test sequence 重采样 | 按 **source**（clip/wav/sequence）配对 bootstrap 2000×；D3 的 windows 不独立 |
| FLOPs | 仅报告 | 双赛道：params ±10% 主表；候选 FLOPs >1.5× 时需 FLOPs-matched（本轮无候选通过 params-matched 筛选，故未触发） |
| 划分 | 按 clip | 按 source，**绝不按帧**；PCA/尺度只 fit train |

**公平性边界**：800 step 是 CPU 可承受上限（LTC 100k 参数/100k 预算 ≈0.4 s/step），且所有 7 个可训练架构完全一致。
该训练预算对神经网络不利（见 §7.1），但即使把预算从 1k 加到 100k（S4 D1：0.426→0.347→0.097），
它们仍未追上 linear 的 0.073；结论的方向不是"多训一点就翻转"能解释的，但**幅度**仍需更长训练的复核（§7）。

## 2. 数据（真实 + 合成，按 source 划分）

| ID | 数据 | 规模 | 构造 | 划分 |
|---|---|---|---|---|
| D1 | HMDB51 **live 128-d concepts** | **600 clips ×24 帧** = 600 seq / 13.8k transitions | `tools/lnn_fair_data.py live --clips 600 --frames 24`；ONNX additive_jepa vision encoder；clip 选择 seed 20261118 | 按 clip 70/30 → 420/180 |
| D2 | LLaVA **576×4096** 帧均值 | **100 clips ×8 帧** = 100 seq / 700 transitions | `tools/llava_signal_matrix.py --l2-extract --clips 100 --frames 8`；CPU 2.20 s/帧，100 clips 用 1759 s | 按 clip → 70/30 |
| D3 | **Qwen2-Audio** 40 ms 真帧（4096-d） | **510 windows（16 帧）/30 wavs ×3 条件** = 510 seq / 7.65k transitions | `tools/lnn_fair_data.py audio`；来自 `runtime_store/models/audio_signal_matrix/fsc_both_20261119/matrices.pkl.npy` | 按 **wav** 70/30 → 21/9 wavs（同 wav 的 3 条件/所有窗口同侧） |
| D4 | **合成非平稳 + 不规则** | **2000 seq ×32 步** = 62k transitions | `tools/lnn_fair_data.py synth`；4 个旋转+阻尼 regime，随机切换（平均 3.0 次/序列），dt~U(0.5,2.5)，观测噪声 0.05，隐状态持续 | 按 sequence 70/30 |

- 合计 **3210 sequences / ≈84.2k transitions**。
- 输入：每数据集独立 PCA（只 fit train 帧）到 `p = min(d_in, round(√B), n_train_frames/4)`：
  D1 p=32/100/128；D2 p=32/100/140；D3 p=32/100/316；D4 p=32/100/128。所有模型看同一 `p` 维。
- **D4 有真实 headroom**：用生成器真值（已知 regime + dt）计算的 one-step oracle MSE = **0.0114**，
  而全局 ridge = 0.1668，identity = 0.3226 → 任务不是"不可预测噪声"，而是需要 regime 推断 + 连续时间 dt；
  这是 LNN 文献目标场景的合理替身。D4 的 mean rollout 0.886 也说明"塌到均值"在长程上很强。

## 3. 预算匹配结果

### 3.1 每数据集×预算：逐指标最佳经典 vs 最佳 liquid

（数值为 held-out MSE / last-step rollout / few-shot 相对改进；`p` 为 PCA 维；完整 9 模型表见
`doc/v10.1/lnn_fair_tables.md` 与 `build/tmp/lnn_fair/results_tables.md`。）

| 数据集 | B | p | 最佳经典 native | 最佳 liquid native | 最佳经典 irregular | 最佳 liquid irregular | 最佳经典 rollout | 最佳 liquid rollout | 最佳经典 few-shot | 最佳 liquid few-shot |
|---|---|---|---|---|---|---|---|---|---|---|
| D1 | 1k | 32 | **linear 0.0509** | LTC 0.3915 | **linear 0.0702** | LTC 0.4014 | **linear 0.3202** | LTC 0.5435 | GRU +19.1% | **S4 +49.2%** |
| D1 | 10k | 100 | **linear 0.0694** | LTC 0.3233 | **linear 0.0951** | LTC 0.3395 | **linear 0.4066** | S4 0.5568 | GRU +17.6% | **LTC +28.2%** |
| D1 | 100k | 128 | **linear 0.0729**（16.6k 参数） | S4 0.0968 | **linear 0.0997** | S4 0.1194 | **linear 0.4215** | CfC 0.5518 | identity 0% | LTC −128.5% |
| D2 | 1k | 32 | **identity 0.00657** | S4 0.1397 | **identity 0.00859** | S4 0.1421 | **linear 0.0447** | S4 0.1769 | N/A | N/A |
| D2 | 10k | 100 | **identity 0.00792** | S4 0.3158 | **identity 0.0102** | S4 0.1542 | **identity 0.0539** | S4 0.3880 | N/A | N/A |
| D2 | 100k | 140 | **identity 0.00797** | S4 0.2730 | **identity 0.0103** | S4 0.0821 | **identity 0.0543** | CfC 0.4977 | N/A | N/A |
| D3 | 1k | 32 | **linear 0.4222** | S4 0.4518 | **MLP 0.5119** | S4 0.5133 | **linear 0.8162** | CfC 0.9030 | identity 0% | CfC −9.7% |
| D3 | 10k | 100 | **linear 0.4020** | LTC 0.4458 | **linear 0.4922** | S4 0.5030 | **linear 0.8126** | CfC 1.001 | identity 0% | CfC −14.0% |
| D3 | 100k | 316 | **linear 0.4575** | LTC 0.5430 | **linear 0.5550** | S4 0.5837 | **linear 0.8692** | S4 1.120 | identity 0% | CfC −19.9% |
| D4 | 1k | 32 | **MLP 0.1594** | **S4 0.1575** | **MLP 0.2613** | S4 0.2845 | **mean 0.8835** | LTC 1.075 | **linear +4.2%** | LTC −21.9% |
| D4 | 10k | 100 | **GRU 0.1484** | CfC 0.1530 | **GRU 0.2415** | CfC 0.2648 | **mean 0.8853** | LTC 1.056 | identity 0% | LTC −36.1% |
| D4 | 100k | 128 | **GRU 0.1566** | **CfC 0.1498** | **GRU 0.2392** | CfC 0.2452 | **mean 0.8865** | LTC 1.128 | identity 0% | LTC −44.2% |

**读法**：
- 真实数据 D1/D2/D3：liquid 在**绝对误差类**指标（native/irregular/rollout）上从未赢过最佳经典基线；
  唯一的轴胜是 D1 1k 的 few-shot **相对改进**（LTC +47.3%、S4 +49.2% vs GRU +19.1%，CI 排除 0），
  但它们的绝对 MSE 是 linear 的 4.7–7.7 倍，tolerance 直接否——"从很差的起点改进很多"不是可用的胜利。
- D4：liquid 在 one-step 上确实有两次 CI 胜（S4 1k、CfC 100k），irregular 差 2.5–8.9%（在 10% tolerance
  内）；但 **rollout 输给 mean（0.886）**、**few-shot 输给 identity/linear（0 ~ +4.2%）**，两次都触发 tolerance。

### 3.2 D4 完整预算匹配表（关键：较新架构到底赢在哪条轴）

| model | B | params | matched | FLOPs/step | MSE | ±sd | cos | irregular | rollout@last | few-shot Δ% | CPU ms/step |
|---|---|---|---|---|---|---|---|---|---|---|---|
| identity | 1k | 0 | – | 0 | 0.32263 | 0 | 0.838 | 0.54752 | 2.0853 | +0.0 | 0 |
| mean | 1k | 0 | – | 0 | 0.96910 | 0 | 0.140 | 0.96933 | 0.8835 | +0.0 | 0 |
| linear | 1k | 1,088 | Y | 2,176 | 0.16684 | 0.00003 | 0.891 | 0.30943 | 1.0468 | +4.2 | 0.07 |
| MLP | 1k | 956 | Y | 1,820 | **0.15943** | 0.00067 | 0.900 | **0.26133** | 1.2456 | −56.2 | 0.12 |
| GRU | 1k | 962 | Y | 1,860 | 0.19948 | 0.00053 | 0.891 | 0.30385 | 1.1955 | −24.9 | 1.70 |
| Transformer | 1k | 1,160 | – | 2,048 | 0.19173 | 0.00206 | 0.886 | 0.28565 | 1.2863 | −71.5 | 0.83 |
| **LTC** | 1k | 1,004 | Y | **5,088 (2.80×)** | 0.28064 | 0.04714 | 0.839 | 0.38150 | 1.0748 | −21.9 | **5.05** |
| **CfC** | 1k | 984 | Y | 1,824 | 0.16772 | 0.00015 | 0.901 | 0.29468 | 1.1199 | −30.2 | 1.70 |
| **S4** | 1k | 1,032 | Y | 1,960 | **0.15754** | 0.00273 | 0.899 | 0.28446 | 1.5854 | −23.5 | 1.41 |
| identity | 10k | 0 | – | 0 | 0.35274 | 0 | 0.802 | 0.57354 | 2.0836 | +0.0 | 0 |
| mean | 10k | 0 | – | 0 | 0.96960 | 0 | −0.158 | 0.96980 | 0.8853 | +0.0 | 0 |
| linear | 10k | 10,200 | Y | 20,400 | 0.18218 | 0.00003 | 0.871 | 0.32213 | 1.0456 | −1.2 | 0.05 |
| MLP | 10k | 10,200 | Y | 20,100 | 0.15710 | 0.00033 | 0.890 | 0.24775 | 1.4472 | −79.3 | 0.12 |
| GRU | 10k | 9,480 | Y | 18,760 | **0.14839** | 0.00037 | 0.900 | **0.24146** | 1.2997 | −77.0 | 1.40 |
| Transformer | 10k | 9,820 | Y | 18,816 | **0.12661** | 0.00064 | 0.906 | **0.20895** | 1.5485 | −188.1 | 0.94 |
| **LTC** | 10k | 9,900 | Y | **53,120 (2.83×)** | 0.20362 | 0.00802 | 0.869 | 0.31345 | 1.0560 | −36.1 | 5.06 |
| **CfC** | 10k | 10,264 | Y | 20,048 | 0.15301 | 0.00065 | 0.896 | 0.26484 | 1.2153 | −73.2 | 2.07 |
| **S4** | 10k | 9,828 | Y | 19,328 | 0.16300 | 0.00292 | 0.888 | 0.27509 | 2.2774 | −89.1 | 1.19 |
| identity | 100k | 0 | – | 0 | 0.36492 | 0 | 0.789 | 0.58418 | 2.0833 | +0.0 | 0 |
| mean | 100k | 0 | – | 0 | 0.97003 | 0 | 0.068 | 0.97024 | 0.8865 | +0.0 | 0 |
| linear | 100k | 16,640 | – | 33,280 | 0.18834 | 0.00002 | 0.864 | 0.32730 | 1.0457 | −1.4 | 0.07 |
| MLP | 100k | 100,232 | Y | 199,432 | 0.16734 | 0.00141 | 0.873 | 0.25141 | 1.7154 | −233.5 | 0.22 |
| GRU | 100k | 100,932 | Y | 201,608 | **0.15662** | 0.00296 | 0.889 | **0.23917** | 1.5400 | −99.9 | 1.49 |
| Transformer | 100k | 99,680 | Y | 196,608 | **0.13931** | 0.00150 | 0.896 | **0.21774** | 1.5106 | −346.3 | 0.76 |
| **LTC** | 100k | 100,404 | Y | **632,608 (3.14×)** | 0.20141 | 0.00906 | 0.865 | 0.34469 | 1.1277 | −44.2 | **7.57** |
| **CfC** | 100k | 99,846 | Y | 197,976 | **0.14981** | 0.00076 | 0.890 | 0.24517 | 1.6140 | −188.6 | 1.91 |
| **S4** | 100k | 100,232 | Y | 199,176 | 0.17236 | 0.00120 | 0.879 | 0.27289 | 4.2897 | −200.1 | 1.19 |

**关键读数**：
- 训练量：800 step，batch 64，Adam，lr=1e-2（逐架构 train-only validation 选中；见 `build/tmp/lnn_fair/lr_pilot.json`）；
  3 seeds（真实初始化差异，sd 见上表）。
- D4 的最佳 one-step 通常是 **Transformer/GRU/MLP**；liquid 只在 1k（S4）和 100k（CfC）以极小 margin 赢过
  best classic；**liquid 从未在 D4 的 rollout/few-shot 上赢**。
- LTC 在相同参数下 **2.8–3.1× FLOPs**，CPU 5–7.6 ms/step；CfC/S4 的 FLOPs ≈ 1.0×，但 CPU 仍比 linear 慢
  20–30×。所谓"轻量"只对 CfC/S4 的 FLOPs 成立，对 LTC 不成立。

### 3.3 候选判定（预注册规则逐项）

完整 36 行（4 数据集×3 预算×3 候选）见 `build/tmp/lnn_fair/results_tables.md`；最关键的行：

| dataset | B | cand | params | FLOPs/base | MSE | irregular | rollout | few-shot | wins | tolerance | budget | seed sd/mean | recommended |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| D1 | 1k | LTC | 1,004 | 2.34× | 0.3915 | 0.4014 | 0.5435 | +47.3% | few-shot | 4 项 | 否（FLOPs） | 0.009 | no |
| D1 | 100k | S4 | 100,232 | 1.00× | 0.0968 | 0.1194 | 0.7495 | −1236% | – | 4 项 | Y | 0.025 | no |
| D2 | 100k | S4 | 100,204 | 1.01× | 0.2730 | 0.0821 | 0.9368 | N/A | – | 3 项 | Y | **0.611** | no |
| D3 | 100k | LTC | 100,026 | 2.72× | 0.5430 | 0.6544 | 1.1816 | −40.4% | – | 5 项 | 否（FLOPs） | 0.002 | no |
| D4 | 1k | S4 | 1,032 | 1.08× | **0.1575** | 0.2845 | 1.5854 | −23.5% | one-step | rollout, few-shot | Y | 0.017 | no |
| D4 | 10k | CfC | 10,264 | 1.07× | 0.1530 | 0.2648 | 1.2153 | −73.2% | – | rollout, few-shot | Y | 0.004 | no |
| D4 | 100k | CfC | 99,846 | 0.98× | **0.1498** | 0.2452 | 1.6140 | −188.6% | one-step | rollout, few-shot | Y | 0.005 | no |

- "4 项 tolerance" = native/irregular/rollout/cosine 全部超过 10%/5pp；不是单项擦边。
- D4 1k S4 的 one-step 胜 CI = −0.0019 [−0.0037,−0.0001]（显著但极小）；D4 100k CfC one-step CI =
  −0.0068 [−0.0083,−0.0053]。irregular 上 CfC 比 GRU 差 2.5%（10k：9.6%），都在 10% 内——**one-step 轴确实接近**；
  但 rollout/few-shot 是数量级/方向性失败。
- D2 的 S4 跨 seed `sd/mean=0.611~0.663`，即使不考虑 tolerance 也触发稳定性否决。

## 4. LNN 相关轴（这是本任务真正要回答的）

### 4.1 irregular dt（丢帧 30%）

- D1/D2/D3：liquid 的 irregular MSE 从未低于最佳经典。D1 1k LTC 0.4014 vs linear 0.0702（5.7×）；
  D3 1k S4 0.5133 vs MLP 0.5119（几乎相同，但 native/rollout 更差）；D3 10k/100k liquid 均落后。
- D4：irregular 上 CfC 0.2452 vs GRU 0.2392（100k，差 2.5%）；S4 0.2845 vs MLP 0.2613（1k，差 8.9%）。
  都在 10% tolerance 内，但**没有赢**；LTC 在所有预算的 irregular 都明显落后（0.313–0.382）。
- 结论：**dt 信息并没有转化为 LNN 的优势**；在 D4 这个连续时间生成器上，GRU/Transformer 的 irregular
  误差与 CfC/S4 同级甚至更好。

### 4.2 long-horizon rollout（D1/D3/D4 H=8，D2 H=4；自回归、无 teacher forcing）

| 数据集 | 最佳经典 rollout@last | 最佳 liquid rollout@last | 倍数 |
|---|---|---|---|
| D1 1k/10k/100k | linear 0.320 / 0.407 / 0.422 | LTC 0.543 / S4 0.557 / CfC 0.552 | 1.35–1.70× |
| D2 1k/10k/100k | linear 0.0447 / identity 0.0539 / identity 0.0543 | S4 0.177 / S4 0.388 / CfC 0.498 | 4.0–9.2× |
| D3 1k/10k/100k | linear 0.816 / 0.813 / 0.869 | CfC 0.903 / CfC 1.001 / S4 1.120 | 1.11–1.29× |
| D4 1k/10k/100k | **mean 0.884 / 0.885 / 0.886** | LTC 1.075 / 1.056 / 1.128 | 1.19–1.28× |

- **最刺眼的是 D4：长程 rollout 的赢家是 mean（0.886），不是任何学到的模型。** 这直接否定了
  "LNN 的连续时间动力学更适合长程"的声称：在真正的非平稳+不规则数据上，one-step 训练的所有模型
  （包括 LNN）都累积误差，而塌到均值的 mean 反而最稳。
- S4 在 D4 100k 的 rollout 4.29（发散）；LTC 1.13；CfC 1.61。跨 seed 的 rollout 也没有达到"稳定"。

### 4.3 few-shot online adaptation（每 clip 5 步 SGD，next-5 MSE）

- D1：**1k 的 LTC +47.3%、S4 +49.2%** 相对改进赢 GRU +19.1%（CI 排除 0），这是真实数据上 liquid 唯一的
  轴胜；但它们的绝对 MSE 是 linear 的 4.7–7.7 倍，tolerance 不通过。10k 的 LTC +28.2% vs GRU +17.6%
  **CI 不排除 0**（+0.0072 [−0.0074,+0.0201]）；100k 时所有 liquid 变成大幅负改进（−128% ~ −1236%），
  5 步 SGD 对它们不稳定。
- D3：所有 liquid 的 few-shot 相对改进为负（−9.7% ~ −44.4%），best classic 是 identity（0%）。
- D4：best classic 是 linear +4.2%（1k）/identity 0%（10k/100k）；所有 liquid 为 −22% ~ −200%。
- 结论：**few-shot 适应不是 liquid 的可用优势**；在真实 D1 上它只能"从差模型改进很多"，在 D4/D3 上
  直接破坏性能。若未来要测这条轴，应把 adaptation lr 与 readout 子集纳入协议（见 §7.5）。

### 4.4 cross-seed stability

- 多数组合 `sd/mean < 0.05`；不稳定项：D2 S4 10k **0.663**、D2 S4 100k **0.611**、D4 LTC 1k **0.168**、
  D4 LTC 100k 0.045。S4 在 D2 的高方差（MSE 0.316±0.209 / 0.273±0.167）意味着"最好的一次"不可复现。
- D1 LTC 100k sd/mean 0.052，CfC/S4 <0.03：跨 seed 稳定——**稳定地输**，不是随机波动。

### 4.5 成本（"轻量/训练快"声称）

`B=100k`、`p` 按数据集：

| 数据集 | 模型 | params | FLOPs/step | CPU ms/step | 训练秒（800 step） |
|---|---|---|---|---|---|
| D1 | linear | 16,640 | 33,280 | 0.09 | 0（闭式） |
| D1 | MLP | 100,232 | 199,432 | 0.18 | 15.1 |
| D1 | GRU | 100,932 | 201,608 | 1.57 | 48.7 |
| D1 | Transformer | 99,680 | 196,608 | 0.96 | 23.6 |
| D1 | **LTC** | 100,404 | **632,608 (3.17×)** | **6.13** | **159.7** |
| D1 | **CfC** | 99,846 | 197,976 | 2.22 | 56.1 |
| D1 | **S4** | 100,232 | 199,176 | 1.44 | 54.0 |
| D4 | linear | 16,640 | 33,280 | 0.07 | 0 |
| D4 | GRU | 100,932 | 201,608 | 1.49 | 67.2 |
| D4 | **LTC** | 100,404 | **632,608 (3.14×)** | **7.57** | **217.5** |
| D4 | **CfC** | 99,846 | 197,976 | 1.91 | 76.3 |
| D4 | **S4** | 100,232 | 199,176 | 1.19 | 70.8 |

- LTC 在等参数下 **3× FLOPs、3–4× 训练墙钟、50–110× 推理 CPU**（vs linear）；"lightweight"不成立。
- CfC/S4 的 FLOPs ≈ 最佳经典（0.98–1.08×），但 CPU 仍是 linear 的 15–30×；在"毫秒级 mission tick"
  场景，只有 linear/MLP 是真正的轻量选项。

## 5. 逐数据集 verdict（带数字）

- **D1（真实视频 live128，600×24）— NOT SUPPORTED。**
  linear 在 3 个预算都最优（0.0509/0.0694/0.0729）；最好的 liquid 是 S4 100k 0.0968，仍差 1.33×；
  1k/10k 差 4.7–7.7×。LTC/S4 在 **1k** 唯一赢 few-shot 相对改进（+47.3%/+49.2%，CI 排除 0），但绝对误差
  4.7–7.7×，不构成可用胜利。
  数据本身近静态（相邻帧距离中位数 0；identity 0.0517 ≈ linear 0.0509），LNN 没有可学的长程结构。
- **D2（真实 LLaVA 4096，100×8）— NOT SUPPORTED / 非判别性。**
  identity 0.00657/0.00792/0.00797；最好的神经网络 S4 0.1397/0.3158/0.2730（17–40× 差）。
  帧矩阵近乎不变（与 v1 的"冗余帧"结论一致）。这不是"LNN 不好"，而是**该数据没有 dynamics 可测**；
  但它确实说明：在真实 cached 矩阵上，线性/identity 仍是正确选择。
- **D3（真实 Qwen 音频，510 windows/30 wavs）— NOT SUPPORTED。**
  linear 0.4222/0.4020/0.4575；最好的 liquid S4 0.4518 / LTC 0.4458 / LTC 0.5430，差 7–19%；
  rollout 与 few-shot 更差。音频确实有可预测 dynamics（ridge 把 identity 0.792 降到 0.422，有 headroom），
  但连续时间模型没有把 headroom 变成优势。
- **D4（合成非平稳+不规则，2000×32）— 局部 newer-architecture win，但 NOT RECOMMENDED。**
  - one-step：Trans 0.1266/0.1393；GRU 0.1484/0.1566；CfC 0.1530/0.1498；linear 0.1822/0.1883。
    S4 1k 0.1575 以 −0.0019 的 CI 赢 MLP 0.1594。**较新架构确实在同预算 one-step 上赢 linear**。
  - irregular：CfC/S4 与 GRU 差 2.5–8.9%（在 tolerance 内），但没有赢。
  - rollout：mean 0.884/0.885/0.886 胜所有模型；liquid 最好 LTC 1.075/1.056/1.128（S4 100k 4.29 发散）。
  - few-shot：linear +4.2%（1k）/identity 0%（10k/100k）胜所有 liquid（−22% ~ −200%）。
  - **预注册规则要求"赢 ≥1 轴 + 其他轴不恶化 >10%/5pp + params ±10% + FLOPs ≤1.5× + ≥2 数据集（含真实）"。
    D4 的 one-step 赢家要么是 Trans/GRU（不是 liquid），要么是 S4/CfC（在 rollout/few-shot 上崩），
    且 D4 是合成数据——仅 D4 赢按规则也不集成。**
- **总 verdict：无 liquid 推荐；无集成；生产未动。**

## 6. 集成（为什么没有）

- 预注册规则要求：`win + tolerance + budget_ok + ≥2 数据集（含 ≥1 真实）+ cross-seed 稳定`。
  本轮 **0 个组合**满足；`analysis.json` 的 `verdict` 三项全 `recommended:false`。
- 因此**没有**新增 `lnn_*` flag、**没有**改 `active_inference.hpp` 的 `LatentTransitionModel`、
  **没有**改 `meme_producer.cpp` 的 pooling、**没有** sidecar 构建、**没有**碰生产二进制/配置/进程。
- 如果未来在真实数据上复现出通过规则的赢家，最小集成路径应是：
  - seam 选 `active_inference.hpp` 的 `LatentTransitionModel`（`predict/update` 的 128-d latent transition），
    而不是 `meme_producer` pooling（其 mean+std+cosine softmax 是静态池化，LNN 的时序优势无法直接表达）；
  - **异步**：独立 worker 线程/有界队列，tick 只读原子快照；BPTT 更新在后台；队列满丢旧帧；flag 默认 false；
  - sidecar 编译（不用 `compile.bat`）+ 隔离验证（临时 DB/目录、不连生产网关）+ 单测（非阻塞、确定性、有界）。
  这些**没有执行**，因为规则未通过。

## 7. 限制与"什么会改变 verdict"

1. **训练预算 800 step**：训练量固定，但把参数预算从 1k 加到 100k 时神经网络仍在改善
   （D1 S4：0.426→0.347→0.097 随预算；D4 CfC：0.168→0.153→0.150），说明 800 step 的绝对误差
   不是收敛值；更长训练可能缩小 one-step 差距，但不改变"rollout 输给 mean、few-shot 输给
   linear/identity"的方向；仍建议在 3000–5000 step + 早停下复核 §5 的幅度。
2. **LNN readout 只来自 h，无 skip**：在 p > h 时，LNN 无法直接重建 x_t；这是结构性劣势。一个更公平的
   LNN 变体应允许 `y = W_h h + W_x x`（会占用参数、降低 h），本轮未测；这是最重要的 re-test 方向。
3. **D2/D3 的规模/相关窗口**：D2 只有 100 clips×8（CPU 提取上限）；D3 只有 30 wavs/9 test sources，
   窗口高度相关（source-level bootstrap 已处理，但 CI 天生宽）。D1/D3 的"真实"覆盖有限。
4. **D4 是合成**：oracle 0.0114 vs ridge 0.1668 证明任务有真实 headroom（不是噪声），但 regime 切换
   是生成器定义的，不代表真实非平稳分布。
5. **few-shot 的 lr=1e-2**：对神经网络可能过大（D1 linear 也 −111%），5 步 SGD 会灾难性破坏；
   本轮未做 lr=1e-3/readout-only 的敏感性。若 few-shot 是主战场，应预注册 adaptation lr 网格。
6. **PCA/全局尺度**：p 的上限与数据相关（D3 100k p=316，D2 100k p=140）；这是"同预算受控近似"，
   不是原始 4096 维上的 LNN。
7. **linear 在 100k D1/D2 不匹配**（16.6k/19.9k 参数 vs 100k）：但它仍是最佳经典（0.0729/0.00797），
   说明"给 LNN 更大预算"并没有帮助；这使结论对 LNN 更不利、而不是更有利。
8. **FLOPs-matched 变体未跑**：协议只对通过 params-matched `win+tolerance` 的候选跑 FLOPs 匹配；
   LTC 虽被标记 `needs flops-matched`，但没有候选通过前置筛选，故未触发。这不影响"0 推荐"。
9. **实现保真度**：LTC=Euler K=4（Hasani 2020 公式），CfC=闭式门控（Hasani 2022），
   Liquid-S4-style=对角输入相关 SSM，不是完整 S4 kernel；更大/更精细的实现可能改变幅度。
10. **CPU only / 3 seeds**：无 GPU；种子数 3，CI 宽度有限；跨 seed 不稳定项已标注。
11. **个别行未落在 params ±10%**：Transformer 1k（1160 vs 1000，+16%，宽度网格/heads 约束）；
    linear 100k D1/D2（16.6k/19.9k vs 100k，128/140 维输入装不下 100k 参数）。表中已标 `matched` 状态，
    未进入"最佳可训练基线"；strict 等参数结论只对 `matched=Y` 行成立。这不改变 verdict（最佳经典仍是
    linear/identity，且 LNN 的 matched 行全面落后）。

## 8. 复现

```powershell
$py = "runtime_store\venvs\vision-cu111\Scripts\python.exe"
# 数据（首次；D2 需要 ~30 min CPU）
& $py tools\lnn_fair_data.py live --clips 600 --frames 24
& $py tools\llava_signal_matrix.py --l2-extract --clips 100 --frames 8 --out-dir build\tmp\lnn_fair\matrix_T8_100 --threads 24
& $py tools\lnn_fair_data.py audio
& $py tools\lnn_fair_data.py synth --sequences 2000 --T 32
# LR pilot（train-only validation；写 lr_pilot.json）
& $py tools\lnn_fair_bench.py --pilot-lr
# 4 个数据集并行（每个 6 threads；约 45–60 min）
& $py tools\lnn_fair_bench.py --dataset D1 --threads 6
& $py tools\lnn_fair_bench.py --dataset D2 --threads 6
& $py tools\lnn_fair_bench.py --dataset D3 --threads 6
& $py tools\lnn_fair_bench.py --dataset D4 --threads 6
# 汇总/CI/判定
& $py tools\lnn_fair_analyse.py
```

产物：
- `build/tmp/lnn_fair/results_D{1..4}.json`（每模型 per-source 数组、seed 指标、FLOPs/CPU/训练秒）
- `build/tmp/lnn_fair/analysis.json`（逐指标最佳基线、配对 bootstrap、tolerance、verdict）
- `build/tmp/lnn_fair/results_tables.md`（4 数据集×3 预算×9 模型全表）
- `doc/v10.1/lnn_fair_tables.md`（上述全表的 doc 副本）
- `build/tmp/lnn_fair/lr_pilot.json`（LR 选择）

环境：torch 1.10.2 / numpy 1.23（vision-cu111 venv），CPU only。文献依据（v1 已核验）：
LTC arXiv 2006.04439；CfC arXiv 2106.13898；Liquid-S4 arXiv 2209.12951；Latent ODE 1907.03907。
