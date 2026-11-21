# GNN 移植实验：P1（hub damping + IPR）与 P3（PELT + IPR）结果 — v10.1

> 状态：tools-only 执行完毕；**未改产品源码、未编译、未 git、未 touch 生产**。
> 工具：`tools/video_meme_hub_probe.py`；结果：`build/tmp/video_meme_seg/hub_ipr_pelt_results.json`。
> 数据：`build/tmp/video_meme_seg/live128_T16.npz`（HMDB51，120 clips × 16 帧 × 128-d；同一缓存，与
> `video_meme_segmentation.md` 主实验同 clip）。
> 目的：按 Lead 批准的验收条件，判定 P1/P3 是否值得进 window 5。

## 0. 结论（先给 verdict）

| 提案 | 预注册验收 | 实测 | 判定 |
|---|---|---|---|
| **P1** hub damping（`off / wsum/(1+deg) / IDF`）× IPR floor（`off/on`） | top-meme 主导率**降 ≥20%** 且 B/I **不降 >10%** | 主导率最大降幅 **9.8%**（IDF），未达 20%；B/I 未下降（甚至因 IPR 使 inner JS→0 而放大） | **FAIL** |
| **P3** PELT/最优分割变点 + IPR 平滑 vs js_p75 | B/I **≥ baseline** 且段数方差**降 ≥25%** | 主配置（β=1, IPR on）：B/I = 0（边界与模因分布变化不对齐）；方差 **2.27 vs 1.02（+123%）**；β=4 时 B/I 大但方差仍 2.20 | **FAIL** |

**两个方向都未通过，按 Lead 指示停止**（不调参刷分）。失败原因具体、可复核，下文给出。
另外：P1 的 `wsum/(1+degree)` 作为**权重公式**是负结果——它放大 hub 而非抑制（见 §1.4），这条应写入拒绝清单。

## 1. P1：hub damping + IPR floor

### 1.1 设置（确定性）

- 模因代理：**全局** k-means K=16 原型 + `softmax(cos/0.1)` 帧分布 `P_t`（与主实验一致；本实验把原型改为
  全局共享，便于跨配置比较；基线随之重算——所以绝对值和主实验不同，**比较只在本表内部有效**）。
- `hub_damping`：
  - `wsum/(1+deg)`：`wsum_j = Σ_t P[t,j]`，`deg_j = #帧中 j 进入 top-3`，`d_j = wsum_j/(1+deg_j)`，归一后乘到列；
  - `IDF`：`d_j = log((N_frames+1)/(df_j+1))`，归一后乘到列；
- `ipr_floor`：逐帧 `IPR=1/Σp²`，`floor=1/(IPR+√IPR)`，低于 floor 的权重置 0 后重归一
  （公式取自 `memetic_existence.hpp:280-289`）；
- 度量：在变换后的 `P` 上跑 `js_p75` 分段，计算
  **top-meme 主导率**（每 clip 16 帧中 top-1 众数的占比，再对 120 clip 取均值；全局众数占比作次要指标）、
  B/I（边界/段内 JS 比）、段内 top-3 Jaccard、预测增益 G。

### 1.2 结果

基线（off/off）：**每 clip 主导率 = 0.953**（全局 top-1 众数占比 0.164）、segments 3.76、**B/I 104.6**、
段内 Jaccard 0.996、G 0.028。

| 配置 | 每 clip 主导率 | 主导率降幅 | segments | B/I | 段内 Jaccard | G | 判定 |
|---|---|---|---|---|---|---|---|
| baseline off/off | **0.953** | — | 3.76 | **104.6** | 0.996 | 0.0283 | — |
| off \| ipr=on | 0.953 | −0.0% | 3.61 | 5915 | 0.996 | 0.0637 | fail（主导率不降） |
| wsum/(1+deg) \| ipr=off | 0.883 | −7.3% | 3.76 | 100.3 | 0.997 | 0.0249 | fail（<20%） |
| wsum/(1+deg) \| ipr=on | 0.883 | −7.3% | 3.62 | 3559 | 0.996 | 0.0645 | fail |
| **IDF \| ipr=off** | **0.859** | **−9.8%** | 3.76 | 110.9 | 0.996 | 0.0254 | fail（最接近，仍 <20%） |
| IDF \| ipr=on | 0.859 | −9.8% | 3.59 | 3336 | 0.996 | 0.0651 | fail |

（全局主导率次要指标：baseline 0.164；`wsum/(1+deg)` **升到 0.477**；IDF 降到 0.132。）

### 1.3 逐条判定（按预注册）

- **主导率 ≥20% 降幅**：最大只有 **9.8%**（IDF）→ **FAIL**。
- **B/I 不降 >10%**：IDF B/I=110.9（+6%）、`wsum` 100.3（−4.1%）→ 这一条 **PASS**（但主导率条失败，整体 FAIL）。
- 附带观察：IPR floor 把段内 JS 压到接近 0 → B/I 比值放大到 3k–6k，**这时的 B/I 不再有可比意义**；
  G 从 0.028 升到 0.064，仍低于 +0.10 的门（G 的局限已在 `video_meme_segmentation.md §5.6` 说明）。

### 1.4 为什么失败（可复核的机制）

1. **分布近乎 one-hot**：`tau=0.1, K=16` 下 `P_t` 的 top-1 由最近原型决定，列权重只改变极小的概率差，
   所以 top-1 主导率几乎不动（0.953→0.883 已是上限附近）。
2. **`wsum/(1+degree)` 作为权重是放大 hub**：`wsum_j` 随 `df_j` 增长，`wsum/(1+df)` 对高频原型
   反而相对更大（实测全局主导率 0.164→**0.477**）。它原本是 `116:8429-8434` 的**seed 排序**公式，
   不是"乘到概率上"的抑制公式——**移植时不能换用方式**。
3. **IDF 方向对但幅度不足**：只降 9.8%；要 ≥20% 需要更强（如 `idf^γ, γ>1` 或改原型/温度），
   那属于**改表示**，不是"移植 GNN 公式"；本轮不做（避免调参刷分）。

### 1.5 结论

**P1 不通过**：不产生 `meme_producer.cpp` 的产品改动提案（按 Lead 规则：通过才提）。
若未来重开，方向应是"改表示层（原型数/温度/IDF 指数）"而不是"把 seed 公式乘进权重"；
可用本工具做 γ 扫描，但必须在**新数据**上预注册，不能在本数据上调到过线。

## 2. P3：PELT/最优分割变点 + IPR 平滑

### 2.1 设置

- 检测空间：live128 轨迹逐帧 L2 归一化后的 128 维（"signal-matrix embedding trajectory"，非 JS 直方图）；
- 算法：T=16 的**精确最优分割**（PELT 的目标函数）`min Σ_s SSE(s) + λ·k`，
  `λ = β·D·log(T)·σ²`（BIC 形式；σ² 用相邻差分的 MAD 鲁棒估计），β∈{0.25,0.5,1,2,4}；
  预注册主配置 = β=1.0 + IPR 平滑（`ipr_floor` 作用在计算度量/边界 JS 的 `P` 上，不作用于检测特征）；
- 对照：同一 `P` 上的 `js_p75`（p75 阈值分段）；
- 度量：B/I、**段数方差**（120 clips，population var）、段内 top-3 Jaccard、G、段数直方图。

### 2.2 结果

基线 js_p75：segments **3.76**、**var 1.017**、**B/I 104.6**、段内 Jaccard 0.996、G 0.0283；
段数分布 `{1:3, 2:12, 3:25, 4:51, 5:29}`。

| 变体（β, IPR） | 段数均值 | **方差** | B/I | 段内 Jaccard | G |
|---|---|---|---|---|---|
| baseline js_p75 | 3.76 | **1.017** | **104.6** | 0.996 | 0.0283 |
| 0.25 / off | 4.03 | 2.274 | 0.0 | 1.000 | 0.0250 |
| 0.25 / on | 4.03 | 2.274 | 0.0 | 1.000 | 0.0666 |
| 0.50 / on | 4.03 | 2.274 | 0.0 | 1.000 | 0.0666 |
| **1.00 / on（primary）** | **4.03** | **2.274** | **0.0** | 1.000 | 0.0666 |
| 2.00 / on | 4.03 | 2.274 | 0.0 | 1.000 | 0.0666 |
| **4.00 / on** | 4.02 | **2.200** | **6315** | 1.000 | 0.0666 |

主配置段数直方图：`{1:3, 2:12, 3:25, 4:51, 5:9, 6:16, 9:4}`（比基线多了 6/9 段的长尾）。

### 2.3 逐条判定

- **B/I ≥ baseline**：主配置 **0.0 < 104.6 → FAIL**。
  但注意这不是"没有边界"——PELT 在**嵌入空间**找到了 4 段，然而这些边界处的**模因分布 JS=0**：
  检测空间（128-d 连续嵌入的 L2 变化）与度量空间（K=16 模因分布的 JS）**不对齐**。
  β=4 时 B/I 大（6315）是因为只有极少数边界且恰好落在分布变化处——属于"边界数少导致的比值虚高"，
  不能当作通过。
- **段数方差降 ≥25%**：主配置 2.274 vs 1.017 = **+123%（更差）→ FAIL**；β=4 也 2.200（更差）。
  即 PELT 在短轨迹（T=16）上对 λ 敏感，segment 数更不稳定（长尾 6/9 段）。

### 2.4 为什么失败 / 学到什么

1. **检测空间错配**：PELT 的 L2 代价作用在 128-d 嵌入上，而验收指标作用在**模因分布**上；
   嵌入的几何变化 ≠ 模因分布的 JS 变化（本数据里前者有变化、后者几乎为 0）。
   若重开，应把代价直接定义为 `JS(P_a..b, P̄)`（或对 sqrt(P) 做 L2，等价于 Hellinger），
   而不是对原始嵌入做 SSE。
2. **T=16 + BIC λ 不稳定**：λ 跨 0.25–2 时结果完全不变（DP 被同一组切分支配），β=4 才变；
   短序列上方差天然大，**"段数方差降 25%"在 T=16 上是我设的过强门槛**——这是设计问题，记为教训。
3. **IPR 平滑在这里只改变度量尺度**（inner JS→0），没有改变边界位置，因此对 B/I/方差无实质帮助；
   它的价值在 P1 的权重抑制（但也只到 −9.8%）。

### 2.5 结论

**P3 不通过**：不进入产品（`video_meme_segmentation` 的 js_p75 保持现状）。
若重开，**先修检测代价**（JS/Hellinger 变点），再在**更长轨迹（T≥32）**上重测方差门槛；
本轮不做（Lead 指示失败即停）。

## 3. P2：带 restart 的加权图窗口（仅设计 + 测试计划，未实现）

### 3.1 设计

**目标**：把 `041_class_memegraph.inc` 的 `buildWindow(seedIds, radius)` 从"无权 BFS"升级为
"带 restart 的加权扩散"，用于 **segment 级 `FrameMemeSet` 的图扩展**（P2 原提案）。
现状问题（代码自认）：`041:215-219` —— `WindowInfo` 没有 per-seed 权重；边权在窗口构建时被丢弃，
只保留"是否相连"。

**公式**（APPNP/PPR 的固定传播，不训练）：

```
给定 seed 权重向量 s（来自 FrameMemeSet：w_i·conf_i，归一化到 Σ=1）
归一化邻接 P = D^{-1} A（无向权重；D=行加权度，度=0 的行用自环）
p_{k+1} = α·s + (1−α)·Pᵀ p_k ,   α = 0.15，k = 2（固定两跳；不迭代到收敛以控成本）
输出：p 中 top-K 节点（K = min(capK, |window|)），保留 p 作为权重
```

**类型/接口变更（设计）**：

- `WindowInfo` 增加 `std::vector<double> weights;`（与 `ids` 同序、Σ=1），或新增
  `struct WeightedWindowInfo { CSRMatrix csr; unordered_map<string,uint32_t> index;
  vector<string> ids; vector<double> weights; }`；
- 新增 `WeightedWindowInfo buildWeightedWindow(const FrameMemeSet &set,
  const std::vector<std::string> &fallbackSeedIds, double alpha, int hops,
  std::size_t capK) const;`（`041` 现有 `buildWindow(FrameMemeSet,...)` 重载改为调用它，默认 α=0.15/hops=2）；
- 配置（默认关，legacy 不变）：`io.meme.window.mode = "bfs" | "ppr"`（默认 `bfs`）、
  `io.meme.window.alpha=0.15`、`io.meme.window.hops=2`、`io.meme.window.capK=256`；
- 确定性：无随机数；`P` 由 CSR 的边权归一化得到，输入相同 → 输出相同（满足 C2）。

### 3.2 测试计划（离线优先，不改产品即可先验伪）

1. **数据**：用当前生产 `meme_producer` 的 artifact JSONL（`meme_producer.cpp:97-133`，`AI_IO_MEME_PRODUCER_ARTIFACT_DIR`）
   作为 seed `FrameMemeSet` 来源；邻接从 `KVMStore` 导出的 meme 图快照（或 `MemeGraph::buildWindow` 的 CSR）取；
   至少 200 个 seed 集、3 个不同 mission scope。
2. **对照**：`bfs`（现状，radius=2，上限 4096）vs `ppr`（α=0.15/0.3，hops=1/2，capK=256/512）。
3. **指标**：
   - `seed-recall@K`：人工/规则标注的"相关 meme"（由 seed 的 `getMemeWords` 词集 + 邻接 2 跳内）在 top-K 的比例；
   - `expansion precision`：扩展节点中与 seed 词集有交集的比例；
   - 窗口大小分布、耗时（ms）、确定性（同输入两次输出 sha 相等）。
4. **判据（预注册）**：capK ≤ 2×BFS 节点数时，`seed-recall@K` 相对 BFS **+10%**，precision 不降 >2pp，
   耗时 ≤2×BFS，输出逐字节确定 → 进 window 5 实现；否则保持 `bfs`。
5. **风险**：加权窗口可能把 hub 重新引入（P1 已示 hub 是重灾区）——所以必须带 `capK` 与"特异性归一化"
   （边权先除 `(1+degree)` 再归一，且这次是**在图上**而非乘到概率上）；CSR 只存无权结构，
   若要权重需在窗口内重算（`041` 的 `Edge.weight` 可用），不迁移存储格式。

## 4. 文件与复现

```bash
# 全部 CPU；无 onnx/GPU 依赖（只需 numpy；venv 仅为环境一致）
runtime_store\venvs\vision-cu111\Scripts\python.exe tools\video_meme_hub_probe.py
# 输出：build/tmp/video_meme_seg/hub_ipr_pelt_results.json
```

- 前置缓存：`build/tmp/video_meme_seg/live128_T16.npz`（120×16×128；由 `tools/video_meme_segmentation.py`
  在同一批 120 clips 上提取，0.03 s/帧）。
- 本实验**没有**重跑矩阵提取（4096 缓存 T=4 已证明无意义变化，见 `video_meme_segmentation.md §3.2`）。
