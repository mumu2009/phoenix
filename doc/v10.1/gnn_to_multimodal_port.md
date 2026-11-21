# GNN 时代机制 → 多模态移植评估（GNN → Multimodal Port）— v10.1

> 目的：把 GNN 时代的机制逐条盘点，按"能否用于当前多模态（关联/摘要/分段）"分类，
> **明确列出 do-not-port**。用户警告（verbatim 意图）：很多 GNN 想法**只适合做 outline（大纲）**，
> 不适合 association / summarization / multimodal 过程，不能盲目移植。
>
> 只读分析：未改产品源码、未编译、未碰正在构建的树、未 touch 生产。
> 来源：`doc/algorithm/gnn_ga_learner_algorithm.md`、`doc/math/fineT_with_GNN.md`、`doc/v5.1/`、`doc/v5.2/`、
> `doc/v7.0/`、`doc/v8.0/`、`doc/v8.3/`（含 `memetics_library/`），代码
> `main_hub_parts/{101,045,041,049,047}*.inc`、`116_section_tail.inc`、`memetic_existence.hpp`、
> `meme_producer.cpp`、`memetic_frame.{hpp,cpp}`、`inference_unit_pipeline.hpp`。

## 0. 结论（TL;DR）

- 盘点 **14 项**机制：**PORTABLE 5**、**OUTLINE-ONLY 4**、**DO-NOT-PORT 5**（§2 表）。
- 判定准则（§1）：*推理期 query-independent 结构 + 确定性 + O(边) 便宜 + 无标签 + 不丢信息* → PORTABLE；
  *全局排序/可视化/可容忍冗余* → OUTLINE-ONLY；*解码无关 / 需在线学习或标签 / 依赖文本词集假设* → DO-NOT-PORT。
- **Top-3 可移植**：
  1. **hub damping（`wsum/(1+degree)`）+ typical-set/IPR floor** → 用于 `meme_producer` / `fuseMemeSets` 的权重；
  2. **带 restart/teleport 的加权图窗口（APPNP 式）** → 用于 segment 级 `FrameMemeSet` 的图扩展
     （现有 `buildWindow` 权重被丢弃，`041:215-219` 已自认是 follow-up）；
  3. **MDL/PELT 变点 + IPR 平滑** → 升级 `tools/video_meme_segmentation.py` 的边界判据（JS 阈值 → 变点惩罚）。
- **明确 do-not-port**：Jacobi/pack_prompt、GNN-GA 在线进化、maxWordSet 节点分裂、可学习 2 层 GCN、
  typed 边方向、v5.2 神经动力学转换（§4）。

## 1. 判定准则（先写死，再看每一行）

一个机制可移植到当前多模态**关联/摘要/分段**，当且仅当它同时满足：

| # | 准则 | 为什么 |
|---|---|---|
| C1 | 推理期**不依赖 query 分布**（结构/权重固定，seed 只给起点） | 多模态 mission 的查询每次不同，query-dependent 排序会漂移 |
| C2 | **确定性**（无时钟 RNG、无在线学习参数、同输入同输出） | 可复现实验/可 A/B，项目已有"不可复现=不可接受"的纪律 |
| C3 | **O(边/节点)** 便宜且无 GPU 训练 | 生产 tick 预算；矩阵 4096 维 + 576 行已很贵 |
| C4 | **不需要标签/奖励**，或只需离线一次校准 | 多模态无标注；在线 GA/判别器会引入不可控漂移 |
| C5 | **不丢信息**（不强制降到 2D/低秩显示空间） | 关联/分段吃全维信号；2D 只够画图 |

OUTLINE-ONLY = 满足 C2/C3 但只适合"全局排序/摘要/展示"，用于关联会把冗余当信号；
DO-NOT-PORT = 违反 C1/C2/C4/C5 之一，且没有清晰的多模态 seam。

## 2. 机制盘点表（file:line + 分类）

| # | 机制 | 位置 | 作用 | 分类 | 依据 |
|---|---|---|---|---|---|
| M1 | **multi-order CSR**（all/bi/out/in） | `045_class_graphtensorbridge.inc:90-150`；消费 `049_class_patternmatrix.inc:13-21` | 由图窗口构建 4 种邻接：all=原始出边；bi=**双向都存在才保留**、权重取平均；in=转置 | **PORT（改造）** | 固定权重、O(E)、无标签；但 bi 的"互惠平均"会丢方向信息；只作**固定聚合**，不训 GCN |
| M2 | **节点嵌入**（hash / textToMiniEmbedding） | `045:18-56`（computeNodeEmbeddings，L2 归一，失败回退 FNV one-hot）；`:73-88` buildEmbeddings（词 FNV 到 D=512） | 把 meme 节点投影到 512 维向量矩阵 | **PORT（有限）** | 确定性、便宜；但 FNV 回退是**词袋哈希**，与 4096 矩阵不同空间——只能当"低成本基座"，不能替代矩阵 |
| M3 | **图窗口 seeds（BFS radius）** | `041_class_memegraph.inc:154-210`（WindowInfo；`:160` buildWindow；`:171` visited<4096 & depth<radius） | 从 seed meme 集 BFS 扩散出子图（CSR） | **PORT（加 restart）** | 结构固定、O(E)；缺"带权/带概率"的扩散（见 P2） |
| M4 | **边权与衰减** | `041:80-140`（link 可重复累加 weight；decayEdge 因子衰减，<1e-5 删除；双向 link 建回边） | 图边权随共现累加/衰减 | **PORT** | 固定规则、便宜；但窗口构建丢弃边权（`041:215-219` 自认 follow-up） |
| M5 | **pattern matrix 打包** | `049:13-33`（rebuild = {ids, embeddings, multi, projection}） | 一次输出矩阵+多阶 CSR+2D 投影 | **OUTLINE-ONLY** | 2D projection 是展示用；整体是"状态快照"，不是关联打分器 |
| M6 | **DimReducer / PCA 2D** | `047_class_dimreducer.inc:19-104`（cov + power iteration；`:69` **mt19937 用高精度时钟种子**）；`:105-113` project2D | 把嵌入压到 2D 供画图 | **OUTLINE-ONLY（关联禁止）** | 违反 C2（时钟 RNG 导致每次不同）+ C5（2D 丢信息） |
| M7 | **可学习 2 层 GCN**（Â=D^{-1/2}(A+I)D^{-1/2}，W1/W2，softmax） | `doc/algorithm/gnn_ga_learner_algorithm.md:15-43` | 节点分类/质量打分 | **DO-NOT-PORT** | 需训练/标签（C4）、成本高（C3）；多模态无节点标签 |
| M8 | **GNN-GA 进化**（genome=iteration/maxLen/decayK/decayFactor/threshold/decay/edgeWeight；精英+交叉+变异；fitness=quality−residualWeight·residual） | `101_class_gnngalearner.inc:25-107`（evolve）、`:122-234`（Candidate/交叉/变异）、`:236-316`（fitness：reply coverage 0.7 + uniq 0.3 − residual cos） | 用遗传搜索调"图遍历参数" | **DO-NOT-PORT（在线）/ OUTLINE-ONLY（离线）** | fitness 是文本回复质量，不是多模态目标；在线改运行参数违反 C2/C4；离线一次调参可以，但不进关联路径 |
| M9 | **typical-set / IPR floor** | `memetic_existence.hpp:247-290`（`floor = total/(ipr+√ipr)`，IPR=1/Σp²）；`:1575-1589`（mappingTypicalAlpha）；`:1631-1661`（typicalHit 身份） | 丢掉 seed 分布的薄尾，只留"典型集" | **PORT（首选）** | 纯数学、确定性、便宜；直接解决"hub 词/噪声尾"问题 |
| M10 | **kGnnPresentLift + overlap 门** | `memetic_existence.hpp:626`（lift≥2.0）、`:652`（overlap≥2）、`:1403-1500`（merge gates） | 判定 meme 是否"在场" | **DO-NOT-PORT（多模态）** | overlap 是**词集交叠**语义；多模态矩阵没有"词集"，照搬会把 token 数当 overlap |
| M11 | **maxWordSet 节点分裂门** | `memetic_existence.hpp:1441-1500`（`:1485` `if (next > maxWordSet) continue`；`:1487-1496` merge/query gate）；`splitCorpusUnits` `:2076` | 限制一个 meme 的词集大小，超限拒绝合并 | **DO-NOT-PORT** | 以"词数"为容量单位；多模态帧/patch 数量语义不同；在帧上是任意阈值 |
| M12 | **hub damping `wsum/(1+degree)`** | `116_section_tail.inc:8421-8434`（注释："Specificity, not degree… same idea as the typical-set cut: hub spray stays out of the seed"） | 排序 seed 时按"边权和/度数"降权 hub | **PORT（首选）** | 固定公式、便宜、无标签；已被用于 outline seed，同样适用于关联/融合打分 |
| M13 | **Jacobi / pack_prompt** | `inference_unit_pipeline.hpp:290-302`（packPrompt→ngram 预算）、`:499-532`（packPrompt/ngramMerge/pack_prompt 选项）；`111:2171`、`116:778`（mode=jacobi）；现场记录 `doc/v8.3/full_stack_live.md:334-349` | llama.cpp 解码加速：把 prompt 行打包 + Jacobi 自推测 | **DO-NOT-PORT** | 与表示/关联无关（C1 无关）；现场已出现整段重复/拒收（`:347-349` jacobi_accepted/rejected），风险大于收益 |
| M14 | **v5.2 语义重分辨率/神经动力学/滑动窗口** | `doc/v5.2/algorithm.md:58-84`（token→词素拆分）、`:85-160`（LIF/HH 动力学+拟合）、`:149-162`（滑动窗口） | 模型转换研究（把 Transformer 变动力学系统） | **DO-NOT-PORT** | 需重训练拟合（C4/C3）；与 576×4096 信号矩阵无关；"更接近人脑"不等于可部署 |

**附：fineT_with_GNN.md（信息增益证明）**：`fineT_with_GNN.md:21-49` 证明"图条件在给定文本后仍含额外信息"时
最优风险不劣。这个结论**只支持"outline/关键词条件"**（它假定了图与标签的信息关系），**不能**直接外推到
"多模态矩阵应该过 GNN 关联"——多模态的额外信息是连续高维信号，不是离散关键词图（这正是用户警告的点）。

## 3. Top-3 可移植提案（seam + 改动 + 便宜实验）

### P1 — hub damping + typical-set/IPR floor 进入模因空间权重

- **seam**：
  - `meme_producer.cpp:386-460`（SignalMemeProducer 的 softmax 权重）、`meme_producer.cpp:143-334`（TextMemeProducer 的 α 质量分配）；
  - `memetic_frame.cpp:155-223`（`fuseMemeSets` 的 partition-of-unity/isotope 归一）；
  - `116_section_tail.inc:8421-8434`（已有 `wsum/(1+degree)` 公式，仅用于 outline seed）。
- **改动**：给每个 meme 命中乘一个**特异性因子**（图侧的 `wsum/(1+degree)`；无图时用 df 近似 IDF），
  并在 `fuseMemeSets` 前对分布做 IPR 典型集截断（`memetic_existence.hpp:280-289` 的 floor）。
  目标：抑制"单个 hub meme 占据所有帧"（这正是上一轮 A/B 观察到的退化：21 次触发同一 top meme）。
- **便宜实验（CPU，~30 min）**：用 `build/tmp/video_meme_seg/live128_T16.npz`（120 clips ×16 帧×128 维）
  和 `build/tmp/l2_signal` 的 4096 矩阵；在 `tools/video_meme_segmentation.py` 的 `frame_meme_dists` 上
  加 `hub_damping ∈ {off, wsum/(1+deg), IDF}` 与 `ipr_floor ∈ {off, on}` 两因子，重算：
  *段内 top-3 Jaccard、跨段 distinct top-1、**top-meme 主导率**、B/I、G*；
  预注册判据：**top-meme 主导率下降 ≥20%**（退化缓解）且 B/I 不下降 >10% → 采纳；否则回退。
  （复用现有工具，无需新数据/训练。）

### P2 — 带 restart 的加权图窗口（APPNP/PPR 式）用于 segment 级 FrameMemeSet 扩展

- **seam**：`041_class_memegraph.inc:154-227`：现有 `buildWindow(seedIds, radius)` 是**无权 BFS**
  （`:215-219` 注释承认 WindowInfo 无 per-seed 权重、加权是 follow-up）；`:220-227` 已加 `FrameMemeSet` 重载。
- **改动**：实现 `buildWindowWeighted(FrameMemeSet, alpha=0.15, kHop=2, capK)`：
  `p ← α·seed + (1−α)·P^T p`，按边权归一化，保留 top-K 节点并输出**权重向量**（扩展 WindowInfo 或并列返回）。
  这是 APPNP/PPR 的"固定传播"，**不训练**（满足 C1-C5）。
- **便宜实验（CPU，~45-60 min）**：用现有 `runtime_store/meme*`（或从生产日志导出的 meme 邻接快照）
  或合成图 + 现有 `FrameMemeSet`（上一轮 A/B 的 artifact JSONL 若在）：
  比较 *无权 BFS* vs *加权 restart* 在同一 seed 集上的
  **seed-recall@K（命中已知相关 meme 的比例）**、扩展精度、耗时；
  判据：K 相同（≤2×BFS 节点数）时 recall **+10%** 且精度不降 → 采纳。
  （离线实现可先在 Python 里跑；不需要动产品。）

### P3 — MDL/PELT 变点 + IPR 平滑升级"表意分段"

- **seam**：`tools/video_meme_segmentation.py`（`seg_js`/`seg_binseg`；当前 p75 阈值）；
  产品侧 seam 已在 `doc/v10.1/video_meme_segmentation.md:§4`（VideoSegmenter）。
- **改动**：把"JS 分位数阈值"换成 **PELT 变点**（线性惩罚 λ，按 MDL/`log T` 校准），
  并在 JS 前对 `P_t` 做 IPR 典型集平滑（去掉薄尾，避免单帧噪声制造假边界）。
- **便宜实验（CPU，~30 min）**：同一 `live128_T16.npz` 120 clips：
  与当前 js_p75 基线（4.7 段、B/I 147、段内 Jaccard 0.982、G 0.023）比较
  段数/B/I/Jaccard/G/跨片段段数方差；判据：**B/I ≥ 基线** 且 **段数方差下降 ≥25%**
  （G 仍不达标也可以接受，因为上一轮已证明 2s clip 内 G 天然受限）。
- 文献支撑：PELT（Killick 2012）、ruptures 实现、BOCPD（流式）；见 §5。

### 备选 P4 — 固定 multi-order 聚合作为矩阵池化（不做 GCN 训练）

- seam：`045:90-150` 的 all/bi/in 邻接 + 矩阵池化（`llava_signal_matrix.py` 的 mean-token / patch 池化）。
- 改动：用"k-hop 邻居加权平均 + 自身"作为一次固定池化（类似 MixHop 的固定混合），**不学 W**。
- 实验：4096 矩阵上比较 mean-pool vs k-hop 加权池化在检索/分段纯度上的差异（复用现有缓存，~20 min）。

## 4. 明确 DO-NOT-PORT 清单（含理由）

1. **Jacobi / pack_prompt**（M13）——解码加速，与多模态表示/关联无关；现场曾出现整段重复与拒收
   （`doc/v8.3/full_stack_live.md:334-349`），移植只会引入解码风险。
2. **GNN-GA 在线进化**（M8）——fitness 是文本回复质量（`101:236-316`），不是多模态目标；
   在线改运行参数违反确定性/可复现（C2、C4），且每次 evolve 全量重评（成本 C3）。
   只能离线、一次性用于"图参数校准"，结果要冻结成常量。
3. **maxWordSet 节点分裂 / kGnnPresentLift / overlap 门**（M10/M11）——以"词集"为单位的容量/重叠语义；
   多模态帧/patch 没有对等概念，照搬等于用 token 数当语义阈值。**定义上就不成立**，不是调参问题。
4. **可学习 2 层 GCN（W1/W2）**（M7）——需节点标签与训练；多模态（像素/音频矩阵）没有"节点类别"。
   可用的只是**固定传播算子**（P4），不是学出来的网络。
5. **DimReducer 2D / DimReducer 参与关联**（M6）——时钟 RNG（`:69`）使输出不可复现；2D 投影丢信息。
   只允许 UI/outline 展示。
6. **v5.2 神经动力学转换/语义重分辨率**（M14）——模型级研究（需拟合、重训）；没有证据支持它对
   4096 矩阵帧序列有任何收益。**不移植**，保留为独立研究线。
7. （附）**typed 边方向（Edge.direction）**（M4 的一部分）——多模态里"方向"没有语义对应（帧→帧不是有向共现）；
   不要带入；只用无向权重。

## 5. 文献（已 web_fetch / arXiv API 核验，2026-11-21）

| 论文/仓库 | URL | 对应机制 | 拿什么 / 注意 |
|---|---|---|---|
| MixHop: Higher-Order GCN via Sparsified Neighborhood Mixing (Abu-El-Haija et al., ICML 2019) | https://arxiv.org/abs/1905.00067 | M1 多阶 CSR | 拿"多跳邻域混合"的**固定算子**；不拿可学习混合权重 |
| Predict then Propagate: GNN meet Personalized PageRank（Gasteiger et al., ICLR 2019） | https://arxiv.org/abs/1810.05997 | M3/M4 图窗口 | 拿 PPR/teleport 的传播公式做**带 restart 的窗口**（P2）；不训练 |
| Hubs in Space: Popular Nearest Neighbors in High-Dimensional Data (Radovanović et al., JMLR 2010) | https://www.jmlr.org/papers/v11/radovanovic10a.html | M9/M12 hub 问题 | 解释"高维里少数 hub 占据邻居"；拿 mutual-proximity/hub 校正做 **hub damping**（P1） |
| Optimal Detection of Changepoints With a Linear Computational Cost (Killick, Fearnhead, Eckley, JASA 2012) | https://doi.org/10.1080/01621459.2012.737745 | P3 分段 | 拿 PELT 的**线性代价精确变点**与 λ 惩罚；替换 p75 阈值 |
| Bayesian Online Changepoint Detection (Adams & MacKay, 2007) | https://arxiv.org/abs/0710.3742 | P3 流式分段 | 拿 run-length 后验做**在线**边界（视频流/长音频）；离线用 PELT |
| From Local to Global: A Graph RAG Approach to Query-Focused Summarization (Edge et al., 2024) | https://arxiv.org/abs/2404.16130 | outline/摘要 | **OUTLINE-ONLY**：community summary 做全局摘要，不要拿来做逐帧关联 |
| TextRank: Bringing Order into Text (Mihalcea & Tarau, EMNLP 2004) | https://aclanthology.org/W04-3252/ | outline/关键词 | **OUTLINE-ONLY**：图中心性排序句子/关键词；不用于关联 |
| DreamerV3: Mastering Diverse Domains through World Models (Hafner et al., 2023) | https://arxiv.org/abs/2301.04104 | 世界模型 | 拿"潜在 state + transition"的建模姿势：分段状态 `z_s` 喂 `LatentTransitionModel`；不搬其训练栈 |
| ImageBind: One Embedding Space To Bind Them All (Girdhar et al., CVPR 2023) | https://arxiv.org/abs/2305.05665 | 多模态融合 | 拿"共享嵌入空间 + 图像配对绑定模态"的思路；注意它需要配对数据（本仓库没有成对视频/音频） |
| Perceiver IO (Jaegle et al., ICLR 2022) | https://arxiv.org/abs/2107.14795 | 矩阵池化/融合 | 拿"latent bottleneck 线性伸缩任意输入/输出"的设计；需要训练，仅作长期方向 |

（另：`memetics_library/library.md` 是项目自己的模因研究档案，不是外部论文；其中"复制子方程/两次命中门/背景类"
属于 outline/模因判定逻辑，归类为 OUTLINE-ONLY，不进入多模态关联路径。）

## 6. 建议

1. 先做 **P1（hub damping + IPR floor）**——它直接针对上一轮 A/B 暴露的"producer 退化：同一 top meme 95%"
   问题，且无需新产品代码（离线改 `video_meme_segmentation.py` 即可验证，30 分钟）。
2. P2 的加权窗口是唯一需要小改产品的地方（`041` 的 WindowInfo 加权重），但 gated-off、可 A/B；
   在 P1 显示 hub 问题缓解后再做。
3. P3（PELT）是对 `video_meme_segmentation` 的直接升级，风险最低；G 不达标是数据问题（2s clip），
   不要因此否定分段。
4. **不要**因为"GNN 当年做过"就引入 GNN 训练/GNN-GA/Jacobi；本清单已给出可核验的拒绝理由与文献边界。
