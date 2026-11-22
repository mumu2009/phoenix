# 表示层变体 A/B/C/D：hub 主导率 0.953 的根因测试 — v10.1

> 状态：tools-only 执行完毕；未改产品源码、未编译、未 git、未 touch 生产。
> 工具：`tools/video_representation_probe.py`（A/B/C/D）；结果：`build/tmp/video_meme_seg/representation_results.json`；
> D 的矩阵提取：`tools/llava_signal_matrix.py --l2-extract --clips 40 --frames 8`（1.73 s/帧，554 s）。
> 数据：`build/tmp/video_meme_seg/live128_T16.npz`（120 HMDB clips ×16 帧×128；
> 与 `video_meme_segmentation.md` / `gnn_port_experiments.md` 同 clip）。
> 预注册验收：**每 clip top-1 主导率降 ≥20%** 且 **B/I 不低于 baseline 的 90%**。
> baseline（K=16, τ=0.10，全局原型）：dominance_clip=**0.953**、B/I=**104.6**、段内 Jaccard 0.996、G 0.028、段数 3.76。

## 0. 结论

| 变体 | 主导率 | 降幅 | B/I | B/I 比 | 判定 |
|---|---|---|---|---|---|
| A1 因果运行均值归一 | 0.485 | **−49.0%** | 69.5 | 0.66 | **FAIL**（B/I 掉 34%） |
| A2 clip 均值归一 | 0.416 | **−56.3%** | 64.7 | 0.62 | **FAIL**（B/I 掉 38%） |
| B K=64 | 0.941 | −1.2% | 50.0 | 0.48 | **FAIL**（两条都不过） |
| B K=256 | 0.739 | −22.5% | 51.4 | 0.49 | **FAIL**（B/I 掉 51%） |
| **C K=256, τ=0.05** | **0.739** | **−22.5%** | **114.3** | **1.09** | **PASS（点估计）** |
| C K=256, τ=0.15 | 0.739 | −22.5% | 46.0 | 0.44 | FAIL |
| C K=256, τ=0.50 | 0.736 | −22.7% | 42.3 | 0.40 | FAIL |
| D matrix4096 T8（vs live128 T8 同 40 clips） | 0.988 vs 1.000 | −1.2% | 0（两者均无边界） | — | **FAIL** |

**只有 C（K=256 + 温度 0.05）通过预注册验收**，但它是**边际通过**（见 §5 稳健性）：主导率恰好越过 20% 线、
B/I 有 9% 余量，而段内 Jaccard/G 无改善。→ 可以给 window 5 的**产品提案**（§6），但建议**gated pilot**，不默认翻转。

## 1. A：per-clip 归一化（去掉"每帧都像"的静态分量）

实现：对每 clip 的帧向量 `x_t∈R^128` 先去静态分量再 L2 归一，然后在**变换后的帧上重建全局 K=16 原型**（τ=0.1）：

- A1 因果运行均值（不用未来帧）：`x'_t = normalize(x_t − mean(x_0..x_{t−1}))`，`t=0` 用 `normalize(x_0)`；
- A2 clip 均值：`x'_t = normalize(x_t − mean(x_0..x_{T−1}))`。

| 变体 | dominance_clip | 降幅 | B/I | B/I 比 | 段内 Jaccard | G | 判定 |
|---|---|---|---|---|---|---|---|
| baseline | 0.953 | — | 104.6 | 1.00 | 0.996 | 0.0283 | — |
| A1 因果运行均值 | 0.485 | −49.0% | 69.5 | 0.66 | 0.974 | 0.0029 | FAIL |
| A2 clip 均值 | 0.416 | −56.3% | 64.7 | 0.62 | 0.988 | 0.0291 | FAIL |

**读法**：去静态分量确实把主导率砍半（甚至 -56%），说明"每帧像"的根因之一就是**静态分量**；
但 B/I 同时掉 34–38%——**边界信息也被一起削掉了**（差分会同时放大帧间噪声），因此不满足"B/I 不降 >10%"。
这是"表示层能修症状但代价是边界对比"的直接证据。**FAIL**。

## 2. B：原型数量 K = 64 / 256（同全局原型、原始帧、τ=0.1）

| 变体 | dominance_clip | 降幅 | B/I | B/I 比 | 段内 Jaccard | G | 判定 |
|---|---|---|---|---|---|---|---|
| K=64 | 0.941 | −1.2% | 50.0 | 0.48 | 0.995 | 0.0257 | FAIL |
| K=256 | 0.739 | −22.5% | 51.4 | 0.49 | 0.993 | 0.0272 | FAIL |

**读法**：K=64 几乎不动主导率（0.953→0.941）；K=256 把主导率降 22.5%（过第一条），
但 B/I 掉到 0.49（未过第二条）——**更细的原型把"分布差异"稀释成更多小差异，边界 JS 变弱**。
→ 单靠加原型不够，需要同时改温度（C）。

## 3. C：温度（K 从 B 的规则选出）

B 的"best K"按预注册规则：在 B/I 比 ≥0.9 的 K 中选主导率最低者；若无（实际情况：两个都未过 0.9），
回退到**主导率最低者** = K=256。然后 τ∈{0.05,0.15,0.50}：

| 变体 | dominance_clip | 降幅 | B/I | B/I 比 | 段内 Jaccard | G | 判定 |
|---|---|---|---|---|---|---|---|
| **K=256, τ=0.05** | **0.739** | **−22.5%** | **114.3** | **1.09** | 0.994 | 0.0269 | **PASS** |
| K=256, τ=0.15 | 0.739 | −22.5% | 46.0 | 0.44 | 0.993 | 0.0273 | FAIL |
| K=256, τ=0.50 | 0.736 | −22.7% | 42.3 | 0.40 | 0.993 | 0.0279 | FAIL |

**机制**：τ 不改变 argmax（主导率不变），但**更尖锐的 softmax 让帧分布的 JS 在边界处相对内部更突出**
（B/I 114.3 vs baseline 104.6），把 K=256 丢掉的边界对比补回来。这是唯一同时满足两条的组合。

## 4. D：4096 矩阵 vs live128（同 40 clips，T=8）

> **Corrigendum（2026-11-22，`doc/v10.1/matrix_vsync_audit.md`）**：本节 D 的四个数字是在
> **83.75% 重复帧**的 legacy 缓存上测的（`llava_signal_matrix.py` 缺 `-vsync 0`；40 clips 里
> 29 个只有 1 张不同画面）。B/I=0 是"相邻帧完全相同 ⇒ 内部 JS=0"的必然结果，不是表示性质。
> 用 `-vsync 0` 重提取的同一 40 clips（`matrix_T8_40_vsync0`）重跑：live128 dom 0.9625 / B/I **3.61**，
> matrix4096 dom **0.9469** / B/I **7.44**（= 128 的 2.06×）/ 段内 Jaccard 0.8375 / G 0.177。
> 预注册判据（主导率降 ≥20% 且 B/I 比 ≥0.90）仍然 **FAIL**（降幅 −1.6%），
> 但"4096 的丰富性没有减轻 top-1 主导率"的**机制**应改为"4096 的边界对比是 128 的 2.06×，
> 只是没有降低主导率"；表中 B/I=0、段数=1.0、G=0.725 三列作废。

- 4096：`build/tmp/video_meme_seg/matrix_T8_40/l2_shard_0.npz`（LLaVA 576×4096 mean-token，40 clips×8 帧，1.73 s/帧）；
- live128：同一 40 clips、同 T=8，用 ONNX 概念编码器现场提取（11 s）；
- 同 probe（K=16, τ=0.1，js_p75）。

| 表示 | dominance_clip | B/I | 段内 Jaccard | 段数 | G（⚠ 分母≈0 的伪值） |
|---|---|---|---|---|---|
| live128 T=8 | **1.000** | 0（无边界） | 1.000 | 1.0 | 0.725 |
| matrix4096 T=8 | 0.988 | 0（无边界） | 1.000 | 1.0 | 0.725 |

**判定：FAIL**（主导率仅降 1.2% < 20%；B/I 两者均为 0，无意义边界）。
**这个 0/1 结果本身是证据**：8 帧采样的 2 秒 HMDB clip 在两种表示下都**测不到意义变化**
（与 `video_meme_segmentation.md §3.2b` 的 T=8 退化一致）；**4096 的"更丰富"没有减轻 top-1 主导率**。
所以"128-d 瓶颈导致 hub 主导"这个假设，在 T=8 的短片段上**不被支持**（长片段/更动态数据仍未测）。

## 5. C 的稳健性（重要：边际通过）

对 C（K=256, τ=0.05）做逐 clip 统计（120 clips）：

- 平均主导率：0.953 → 0.739（Δ=**0.214**；相对 −22.5%）；
- bootstrap 95% CI（均值降幅，2000 次）：**[0.171, 0.261]** → 相对降幅 CI ≈ **[18.0%, 27.4%]**，
  **下界低于 20% 阈值**；
- 只有 **57.5% 的 clip** 主导率下降（42.5% 不变或升）；
- B/I 逐 clip 比：mean 1.41、median 1.21，**70% 的 clip ≥0.9**（30% 未过）；
- 段内 Jaccard 0.994（baseline 0.996）、G 0.027（baseline 0.028）→ **无下游质量改善**。

**结论**：C 在"点估计"上通过验收，但**不是稳健的全局改善**；它是一个**症状指标**（top-1 集中度）
的边际修正，不代表表示质量提升。建议按 gated pilot 处理（§6）。

## 6. 产品改动提案（仅因 C 通过；window 5 评审用，未实施）

**目标**：让 `SignalMemeProducer` 的 top-1 集中度下降（proxy: 0.953→0.739），且不损失边界对比。
**这是两个独立小改动**，都应默认关、gated：

### 6.1 温度默认值 0.15 → 0.05（可直接配置，无需新代码）

- **seam**：`meme_producer.cpp:681-698`（`loadSignalMemeSettings`；默认值 `:693-696`，env `AI_IO_MEME_PRODUCER_TEMPERATURE`）；
  使用点 `meme_producer.cpp:440-448`（`w_i = exp((cos_i − peak)/temp)`，归一化后即 hits 权重）。
- **formula**：`temp = max(0.01, cfg)`；建议默认 0.05（可配置回 0.15）。
- **注意**：温度只改权重锐度，不改 argmax；它修复的是 B/I（边界对比），不是主导率本身。
- **默认值**：`io.memeProducer.temperature: 0.05`（生产默认目前 0.15）；`AI_IO_MEME_PRODUCER_TEMPERATURE` 覆盖保留。

### 6.2 原型选择：从"取前 N 个"改为"最远点采样 256 个"（需小改 `rebuildPrototypes`）

- **seam**：`SignalMemeProducer::rebuildPrototypes()` `meme_producer.cpp:346-364`；
  当前逻辑：`ids = source_->listMemeIds(settings_.prototypeLimit)`（默认 512，`meme_producer.cpp:687-689`），
  对每个 id 取 `memePrototype(id, prototypeDim=128)` 后 L2 归一。
- **改动**（新增，默认 legacy）：
  ```
  prototypeSelect ∈ {"first" (默认, 现状), "farthest"}
  prototypeCount = 256     # 仅 farthest 模式生效
  ```
  在 `rebuildPrototypes` 里：建好 `list` 后，若 `select=="farthest" && list.size()>count`：
  以第一个原型为种子，迭代选择 argmax_i min_{j∈selected} (1 − cos_i,j) 的原型，直到 count 个；
  结果保持原 `ids`（**不造合成 id，保持 getMemeWords 可解析**），排序按 id 稳定输出（确定性）。
  成本：`O(P²·dim)` = 512²×128 ≈ 3.4e7 次乘加，**只在启动时一次**（非 tick 成本）。
- **默认值**：`io.memeProducer.prototypeSelect: "first"`（不动现状）；
  window 5 的 pilot 侧车设 `"farthest"` + `prototypeCount: 256` + `temperature: 0.05`。
- **前提（必须先做，零行为改动）**：把现有 `SignalMemeProducer::prototypeCount()`（`meme_producer.hpp:229`）
  打到启动日志/status（`[io-decomp] signal prototypes=N`）。若生产实际 `N < 256`，则 farthest 无意义，
  需要先补原型库（data 侧）；本提案假设 N≥256（proxy 的 K=256 成立条件）。

### 6.3 Pilot 验收（window 5，A/B）

- 侧车 :5101，同 8 missions、同 seed/配置；ON = `prototypeSelect=farthest, prototypeCount=256, temperature=0.05`，
  OFF = 现状；≥3 reps/arm（成本同 `memetic_ab_eval.md`：3×2×17min ≈102min）；
- 主指标：producer 日志的 per-mission top-1 主导率（应从 ~0.95 降），次指标：deliverable 长度/rubric、tick 成本；
- **晋级条件**：3 reps 中 ≥2 reps 主导率降幅 ≥20% 且 deliverable/rubric 不降 → 才考虑默认开；
  否则回退（本实验的边际性已预警）。

## 7. 复现

```bash
# A/B/C/D（D 需要先提取矩阵）
runtime_store\venvs\vision-cu111\Scripts\python.exe tools\llava_signal_matrix.py \
  --l2-extract --clips 40 --frames 8 --out-dir build\tmp\video_meme_seg\matrix_T8_40 --shard 0 --num-shards 1
runtime_store\venvs\vision-cu111\Scripts\python.exe tools\video_representation_probe.py
# -> build/tmp/video_meme_seg/representation_results.json
```

## 8. 下一步假设（若 pilot 失败）

1. **per-clip 自适应原型（clip-local prototypes）**：A 已证"去静态"能降主导率但伤边界；把原型改成
   **每 clip 内在段级拟合**（先粗分段，再每段一个原型），可能同时保边界与低主导——需要新实验；
2. **段级（而非帧级）分配**：帧级 top-1 集中度可能不是正确的度量；在 `video_meme_segmentation` 的段上评估
   每段模因集的主导率/覆盖率，更接近"一帧多模因"的设计目标；
3. 4096 路径要在**更长/更动态片段（T≥32）**上重测——T=8 的 0 边界结果不能外推。
