# 视频"表意分段"（Table-of-Meaning Segmentation）— v10.1

> 状态：形式化 + **已跑小型可测原型**。只写 `doc/` 与 `tools/`；未改产品源码、未跑 `compile.bat`、未 git；
> 未触碰生产 :5096（pid 50940）/ 前端 :5081 / window4 稳定性；原型全离线（本地 HMDB51 缓存 + ONNX 概念编码器）。
> 工具：`tools/video_meme_segmentation.py`、`tools/video_meme_seg_transition.py`；
> 结果：`build/tmp/video_meme_seg/{segmentation_results.json,transition_results.json,segmentation_table.md}`。
>
> 用户前提：**视频不能按时间/帧切分，必须按"意义"（模因层/表意）切分**；世界模型处理的是 state 而不是 frame，
> 所以视频的切分单位也应是 state 式的 "meaning segment"。

## 0. 结论（TL;DR）

1. **形式定义已给出（§1）**：段 = 帧序列上"模因分布稳定"的极大连续区间；边界使**段内 JS 散度最小、跨段 JS 最大**
   （等价 change-point detection / MDL 目标）。每段由 `fuseMemeSets` 融合为一个 `FrameMemeSet`，
   再经 `memeSetToUnitQuery` 变成 **1 组 N×128 rows**（而不是每帧一组）。
2. **原型实测（HMDB51，120 clips，live128 T=16）**：JS-分段把 T=16 压到 **4.8 段**，
   边界/内部 JS 比 **147×**、段内 top-3 Jaccard **0.982**、跨段 distinct top-1 **0.80**、
   **88.7% 的帧间转移是冗余的**（JS<1e-3）→ 前 4 条预注册判据全部达标；
   **但第 5 条"预测增益"G=0.023（阈值 +0.10）FAIL**：段状态 persistence 已接近最优，
   段级 ridge 转移（R² 0.87）**不如**保持当前状态（identity JS 0.0017 vs ridge 0.0039）。
3. **所以答案是分层的**：**对"固定帧"（当前实现）**，意义分段在**语义纯度/压缩/状态区分度**上大幅胜出
   （0.982 vs 0.000 段内 Jaccard、147× 边界对比、4.8 vs 16 个状态），并给出"88.7% 帧冗余"的量化证据；
   **但它在 1-step 预测上不赢**（G 0.023 vs 固定窗 0.274）——因为 2 秒 clip 内状态几乎静止，
   persistence 已是强基线。→ **用途应是"状态压缩/世界模型 state 序列"，不是"下一帧预测器"**。
4. **4096 矩阵 T=8 对照（12 clips，同 clip 与 live128 比较）**：两类表示都测不到意义边界（退化 1–1.4 段），说明在 2 秒动作 clip 内"更多维的矩阵"没有更早的语义变化；4096 vs 128 的分段能力需要更长/更动态片段才能区分。
5. **最小产品改动（§4）**：不需要新协议/新 struct。已有 `FrameMemeSet`/`fuseMemeSets`/`memeSetToUnitQuery`
   与 `unitQuerySequence`；只需在视频入 unit 处加一个只读"分段器"把 `T` 帧折成 `k` 段、每段一个
   FrameMemeSet（每段一次 N×128 rows）；用配置 flag 默认关。改动点是 **5 个 seam**（§4 表）。

## 1. 形式化：表意分段

### 1.1 输入与表示

- 帧序列 `X_1..X_T`，每帧一个信号矩阵（`N×D`，如 576×4096）；实现中可先用帧级 pooled 向量 `e_t∈R^D` 的轨迹。
- 模因分布 `P_t ∈ Δ^{K-1}`：把帧的 `FrameMemeSet` 权重归一化到模因词表 `M={m_1..m_K}`；
  若用生产者，`P_t` 就是 `fuseMemeSets({F_t})` 的 hits 权重（缺失权重为 0）。
- 段划分：`S_1..S_k` 是 `[1..T]` 的连续不交划分；段级分布 `P̄_s = Σ_{t∈S_s} w_t P_t`（默认均匀 `w_t`）。

### 1.2 目标函数（meaning-change criterion）

```
Within(B)  = Σ_{s=1..k} Σ_{t∈S_s} JS(P_t, P̄_s)     # 段内不稳定度（越小越好）
Between(B) = Σ_{s=1..k-1} JS(P̄_s, P̄_{s+1})        # 段间差异（越大越好）

表意分段 = argmin_B  Within(B) + λ·k               （λ = 每段惩罚；MDL/BIC: λ ∝ log T）
```

三种等价实现（本原型都跑了）：

| 形式 | 判据 | 实现 |
|---|---|---|
| **JS 阈值** | `JS(P_t,P_{t+1}) > τ`，τ=gap 分位数（p75/p90）或 MDL 校准 | `seg_js` |
| **变点检测** | 递归二分：`gain = SSE(a,b) − SSE(a,m) − SSE(m,b) > λ` | `seg_binseg`（L2 代价） |
| **状态跳变** | `argmax_m P_t(m) ≠ argmax_m P_{t+1}(m)` | `seg_top_change`（最便宜近似） |

### 1.3 每段一个 FrameMemeSet

```
F_s = fuseMemeSets({ F_t : t ∈ S_s })        # memetic_frame.hpp:120+，实现 memetic_frame.cpp:155-223
```

- `fuseMemeSets` 已满足"不平均、不重复计数"契约：per-extractor partition-of-unity、同 source 同 meme 取 max
  （isotope credit）、别名归一、保留 provenance（`memetic_frame.hpp:104-141`）。
- 段级产物：`memeSetToUnitQuery(F_s, 128)` → **每段** N×128 rows（`memetic_frame.cpp:224`）；
  `memeSetGraphWindow(F_s)` → 图窗口 seeds（`:256`）。
- **与固定帧的区别**：固定帧 = T 个状态/T 组 rows；表意分段 = k≪T 个状态/组 rows，且段内被证明稳定（§1.2）。

### 1.4 与世界模型 state 的类比

`LatentTransitionModel`（`active_inference.hpp:55-88`）是 `z_{t+1} = A z_t + B a_t + b`，需要的是**状态序列**；
固定帧输入下 `z_t≈z_{t+1}`（identity 预测 cos=1.0 > rollout 0.9918/0.9819），转移矩阵学不到东西；
表意分段给出"状态变化才推进"的序列 `z_s=embed(P̄_s)`，才是 world-model 意义上的 state 轨迹。

## 2. 可测指标与预注册阈值

（`tools/video_meme_segmentation.py` 确定性计算；K=16 prototypes、τ_softmax=0.1、seed=20261121）

| # | 指标 | 定义 | 阈值 |
|---|---|---|---|
| 1 | 段数压缩 | `k` vs `T`（及固定窗 `T/4`） | `k ≤ T/3` |
| 2 | 边界/内部 JS 比 | `mean JS(相邻段边界) / mean JS(段内相邻帧)` | `≥ 2.0` |
| 3 | 段内 top-3 Jaccard | 段内相邻帧 top-3 模因集 Jaccard 均值 | `≥ 0.60` |
| 4 | 跨段 distinct top-1 | 各段首帧 top-1 的 distinct 比例 | `≥ 0.70` |
| 5 | **预测增益 G** | `1 − mean JS(P_{t+1}, P̄_{s(t)}) / mean JS(P_{t+1}, P_t)` | `≥ +0.10` |
| 6 | 段转移可预测性 | 当前段 top-1 → 下一段 top-1 准确率（chance 1/K） | 报告 |

**固定帧 temporal 基线（引用既有测量，不重跑）**：LLaVA 4096 矩阵 1-step rollout cos=**0.99185**
vs identity **1.0**（improvement −0.00815）；live128 rollout cos=**0.98195** vs identity **1.0**（−0.01805）
（`build/tmp/l2_signal/l2_metrics.json`；`doc/v10.1/video_training.md` 的 NOT-DEPLOY 结论）。
即"1-step 预测不如照抄当前帧"——固定帧 temporal head 失败的既有证据。

## 3. 原型结果（HMDB51，本地 120 clips）

**数据**：`build/tmp/l2_signal/l2_shard_{0,1,2}.npz`（LLaVA 4096-d frame means，T=4，120 clips，44 类）；
以及用 `additive_jepa/vision_encoder/best.onnx` 对**同一 120 clips** 重提的 **live128 T=16** 轨迹
（CPU 0.03 s/帧，~45 s；当前生产 128-d 视图的代理）。模因代理 = 16 原型（k-means）+ softmax(cos/0.1) 分布
（真实 FrameMemeSet 需 producer，见 §5）。

### 3.1 live128 T=16（主实验）

| 方法 | 段数 | inner JS | boundary JS | B/I | top3 Jaccard | distinct top1 | pred gain G | next-seg acc |
|---|---|---|---|---|---|---|---|---|
| **fixed_frame（基线）** | 16.0 | 0.0000 | 0.0059 | n/a | 0.000 | 0.25 | **0.025** | 0.796 |
| fixed_window4 | 4.0 | 0.0067 | 0.0027 | 1.23 | 0.816 | 0.75 | **0.274** | 0.331 |
| **js_p75（表意分段）** | **4.7** | **0.0001** | **0.0246** | **147.1** | **0.982** | **0.80** | 0.023 | 0.264 |
| js_p90 | 3.0 | 0.0007 | 0.0413 | 2962 | 0.921 | 0.97 | −0.072 | 0.050 |
| top_change | 4.1 | 0.0000 | 0.0335 | n/a | 1.000 | 1.00 | 0.025 | 0.000 |
| binseg_l2 | 1.4 | 0.0015 | 0.0528 | 2143 | 0.839 | 1.00 | −1.063 | 0.000 |

读法：`fixed_frame` 每段一帧 → inner JS=0、G≈0；`fixed_window4` 的 G=0.274 是"窗口均值平滑"的收益，
**不是语义收益**（B/I=1.23、段内 Jaccard 0.816 远不如 js_p75）。`js_p75` 用 **4.7 个状态**换到
**147× 边界/内部对比、0.98 段内纯度、0.80 状态区分度**——语义上明显更干净，但 G 不达标。

### 3.2 4096 矩阵 T=4（对照，短轨迹）

| 方法 | 段数 | inner JS | boundary JS | B/I | top3 Jaccard | distinct top1 | G |
|---|---|---|---|---|---|---|---|
| 全部方法 | 4.0 / 1.0 | 0.0000 | 0.0000 | n/a | 1.000 | 1.00 | ≈1.0（分母≈0 的伪值） |

**结论**：4 帧采样的 HMDB clip 在 4096 矩阵与 128 视图里都**没有可测的意义变化**（相邻帧 JS≈0），
所有方法退化为 1 段——这本身就是"固定帧冗余"的矩阵级证据；**T=4 无法评估分段**，需要 T≥8。
4096 矩阵 T=8 补充（12 clips×8 帧，LLaVA 3.4 s/帧）结果见 `build/tmp/video_meme_seg/matrix_T8/`（若完成）。

### 3.2b 4096 矩阵 T=8（12 clips，与 live128 T=8 同 clip 对照）

提取：`tools/llava_signal_matrix.py --l2-extract --clips 12 --frames 8`（1.86 s/帧，12 clips），
并对**同一 12 clips** 用 ONNX 概念编码器提 live128 T=8（2.9 s）。结果：

| 表示 | 方法 | 段数 | inner JS | boundary JS | 读法 |
|---|---|---|---|---|---|
| matrix4096_T8 | fixed_frame | 8.0 | 0.0000 | 0.0000 | 相邻帧分布几乎相同 |
| matrix4096_T8 | js_p75 / top_change | 1.4 | 0.0000 | 0.0000 | **无可测意义变化 → 退化为 1 段** |
| matrix4096_T8 | js_p90 | 1.3 | 0.0000 | ~3e-7 | 仅 1 个 0.0000x 级边界 |
| live128_T8 | js_p75 | 1.4 | 0.0000 | 0.0064 | 同样退化；边界 JS 也只有 0.006 |
| live128_T8 | js_p90 | 1.3 | 0.0001 | 0.0064 | 同上 |

**结论**：在 8 帧采样下，**4096 矩阵与 128 视图都测不到可命名意义变化**（边界 JS ≈0），
两类表示都退化为 1–1.4 段——这是"帧采样冗余"的再次矩阵级证据；同时说明
**matrix4096 的"更丰富"没有转化为更早的边界**（在 2 秒动作 clip 内）。
表中该尺度下的 G 值（≈0.66）是分母 JS→0 的数值伪值，**不作为预测增益证据**。
要公平比较 4096 vs 128 的分段能力，需要更长/更动态的片段（≥16 帧且含真实场景切换），见 §5.2/§5.6。

### 3.3 成功判据

| 判据 | 值 | 阈值 | 结果 |
|---|---|---|---|
| 段数压缩 | 4.73 | ≤ T/3 = 5.33 | **PASS** |
| 边界/内部 JS 比 | 147.1 | ≥ 2.0 | **PASS** |
| 段内 top-3 Jaccard | 0.982 | ≥ 0.60 | **PASS** |
| 跨段 distinct top-1 | 0.798 | ≥ 0.70 | **PASS** |
| 预测增益 G | 0.023 | ≥ +0.10 | **FAIL** |

**verdict = PARTIAL PASS**：意义分段通过 4/5 语义判据（纯度/压缩/区分度）；
**不通过**预注册的 1-step 预测增益判据。

### 3.4 段级状态 vs 帧级序列：转移可预测性（`video_meme_seg_transition.py`）

120 clips，70/30 按 clip 划分，ridge λ=1e-2：

| 层级 | 配置 | 段数 | identity JS | ridge JS | gain over identity | R² | top-1 转移 acc（chance 0.0625） |
|---|---|---|---|---|---|---|---|
| frame | fixed frames | 16 | 0.000463 | 0.000827 | **−0.786** | **0.975** | — |
| segment | p60 | 5.71 | 0.00144 | 0.00297 | −1.058 | 0.899 | **0.977** |
| segment | p70 | 5.47 | 0.00151 | 0.00326 | −1.164 | **0.890** | 0.976 |
| segment | p75 | 4.80 | 0.00173 | 0.00391 | −1.254 | 0.865 | 0.971 |
| segment | p80 | 3.97 | 0.00210 | 0.00527 | −1.514 | 0.823 | 0.963 |

**读法**：
- **88.7% 的帧间转移是冗余的**（JS<1e-3）→ "帧分段没用"的直接量化（与 identity>rollout 一致）；
- 段级转移 R²=0.87–0.90 很高，但 **identity 更好** → 状态几乎静止；世界模型在帧/段级都学不到转移增益；
- 段级 top-1 转移 acc 0.96–0.98 主要是"不变"贡献；**边界处**的预测能力需更长/更动态数据验证（§5）。

## 4. 最小产品改动（设计，不实施）

**不需要新协议/新 struct。** 已有：`FrameMemeSet`/`MemeHit`（`memetic_frame.hpp:39-71`）、
`fuseMemeSets`（`:120`）、`memeSetToUnitQuery`（`memetic_frame.cpp:224`）、
`SemanticUnit.unitQuerySequence`（`semantic_unit.hpp:52-53`）、`unitQueryFromRows`（`inference_unit_pipeline.hpp:129-137`）。
最小改动 = 在"视频帧 → unit"之间插入**段级适配器**：

| seam | 位置 | 改动 |
|---|---|---|
| 视频入口（现在把 video 当一张图） | `external_mixed_modal_io.cpp:956-974` | 分支 `VideoSequence`：保留 T 帧（或 T×N×D 矩阵），交给分段器 |
| 段级 FrameMemeSet | 新增 `VideoSegmenter`（只读纯函数；`memetic_frame.*` 或新 `video_segmenter.hpp`） | 输入每帧 `FrameMemeSet` + 可选 `e_t`，输出每段一个融合 `FrameMemeSet` |
| 段级 rows | 复用 `memeSetToUnitQuery`（`memetic_frame.cpp:224`） | 每段一次 → 每段 N×128 rows，而非每帧一次 |
| 注入 unit 上下文 | `main_hub_parts/116_section_tail.inc:508-521`（`unitQuerySequence` 路径） | 无需改：段级 set 天然走同一函数 |
| 世界模型 | `active_inference.hpp:55-88`（`LatentTransitionModel`），`:175-183` observe | 段级 state 顺序喂 observe；一段一个 state（而非每帧一个，否则 identity 退化） |
| 配置 | `config/phoenix.json` 新增 `io.video.segment.*` | `enabled=false`（默认关）、`maxFramesPerClip`、`jsPercentile`、`maxSegments`、`minSegmentFrames`、`segmentLevelUnitRows=true`；关闭时保持现状 |

**flag 语义**：`io.video.segment.enabled=false` 默认关，开启后 video 走"分段 → 段级 FrameMemeSet → 段级 N×128 rows"；
关闭时 byte-identical legacy（与现有 io.decomp 的默认关闭一致）。

**建议的后续实验（若采用）**：用真实 producer（`meme_producer.cpp:386+`）在隔离 :5101 上跑
`AI_IO_MEME_PRODUCER_ARTIFACT_DIR`（`:97-133`，写完整 FrameMemeSet JSONL）+ `AI_IO_MATRIX_ENABLED=1`，
对 HMDB clip 的 T 帧逐帧产出真实 meme set，再重复本报告 §3.3/§3.4；本轮时间盒未执行（明确标记）。

## 5. 限制（必须随结论读）

1. **模因是代理**：本原型用 k-means 原型 + softmax 作为 FrameMemeSet 的代理；真实 FrameMemeSet 需要
   `SignalMemeProducer` 与 KVMStore meme 空间（离线不可用）。producer 已有 artifact 机制，见 §4 末段。
2. **轨迹长度**：4096 矩阵缓存只有 T=4（LLaVA 3.4 s/帧；120 clips×16 帧 ≈1.8 h，超预算）；主实验用
   live128 T=16（0.03 s/帧），4096 仅 T=4 对照 + 小样本 T=8 补充。两个表示不能等价外推。
3. **固定帧 temporal 基线不重跑**，引用 `l2_metrics.json`（identity 1.0 > rollout 0.99185/0.98195）。
4. **HMDB51 是动作数据集**（44/51 类参与），"意义"=动作/场景变化；结论限定在"视频内可测意义变化"。
5. 段级融合取均匀权重；真实系统应按 `MemeHit.confidence` 加权（字段已存在）。
6. **预测增益依赖数据动态性**：2 秒 clip 状态近乎静止 → identity 强基线；更长/更动态视频（或跨 clip 拼接）
   才能公平检验"状态转移模型是否比 persistence 好"。这是 §3.3 第 5 条 FAIL 的最可能原因，不是分段形式化失败。
