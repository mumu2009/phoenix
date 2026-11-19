# IO 分解与同时性设计（Decomposition & Simultaneity）— v10.1

> 状态：理论形式化 + **本地实测**；只写 `doc/` 与 `tools/`，未改产品源码、未停网关/llama-server、未跑 `compile.bat`、未 git。
> 测量工具：`tools/io_channel_probe.py`（本次新增，纯 CPU，`runtime_store/venv_lve_cpu` 运行，~90 s）；原始结果：
> `build/tmp/io_channel_probe/io_channel_probe.json` / `.md`。
> 与 `doc/v10.1/io_signal_matrix_design.md` 的关系：那篇讲"信号矩阵是 IO 的目标表示"；本篇讲**高维帧 = 多个模因的并发集合**，
> 以及如何分解/融合/生成。两篇合起来是 IO 的规范。

## 0. 结论摘要（TL;DR）

1. **一帧 = 一个模因集（set/bag），不是一个向量标签**。形式化：`M_t = {(m_i, w_i, c_i, modality, span_i, extractor_i)}`，
   其中 `m_i` 是 `KVMStore` 的 memeId、`w_i∈[0,1]` 权重、`c_i` 置信度。**"多模因"的操作定义**见 §1.3：
   `|M_t|≥2` 且各命中来自**相互独立的信息通道**（通道间 AMI 低于置换零分布），而不是同一模因的多粒度重复。
2. **分解**：K 个专用抽取器各自在自己的高维子空间上工作，输出**同一模因空间**里的命中元组（复用 `memetic_existence` 的
   α 归属矩阵 / `MappingWordHit` / `MappingMassFrom`）；抽取器数量 K **由实验决定**，不是猜的（§4）。
3. **同时性融合**：在模因空间做**并集 + 每个抽取器内部权重归一（partition of unity）+ 来源同位素记账（isotope credit）**，
   不做向量平均（平均恰好破坏并发信息）；跨模态只在**同一 memeId 的交集**上对齐（`cos(W_t·u, W_g·z)`），不进 128 维空间。
4. **生成 = 分解的镜像（熵减）**：长文本（低维、少模因）→ 短视频/音频（高维、多模因），生成必须补上
   `H(X|M)` 这段"细节熵"；本文给出可测的熵账（bits），并用实测的 frame-bits / meme-bits 标定缺口（§5）。
5. **实测通道数（本地数据，非猜测）**：每个"帧"能恢复出 **2–3 个独立命名通道**；有效维度 `k_pca` 在
   **7–42** 之间（音频 10、MUSAN 8、图像 42、视频 7）。图像/音频/视频都有多通道**同时激活**的证据
   （多通道同时激活样本占比：音频 10%、图像 4%、视频 21%）。→ 抽取器数量应从 **3–6 起步**，再用"增益 AMI"逐个验证（§4.4）。
   这是**下界**（可命名通道受限于我们手上的标签轴；无标签成分仍可能是通道）。

---

## 1. 形式化：一帧 = 多个模因

### 1.1 记号

| 符号 | 含义 | 代码/文档对应 |
|---|---|---|
| `X_t ∈ R^{N×D}` | 第 t 帧的**信号矩阵**（图像 576×4096、音频 F×4096、视频 T×576×4096） | `multimodal_world_model.hpp:17-47`；`semantic_unit.hpp:52-53`（`unitQuerySequence`） |
| `M` | 模因空间（meme 全局命名空间：memeId） | `KVMStore::getWordMemeSet/getMemeWords/wordTf`（`main_hub_parts/039_class_kvmstore.inc:17-43`） |
| `α(w\|m)` | 词 w 对模因 m 的归属权重（tf/df 归一） | `memetic_existence.hpp:88-104`（`mappingWordAlpha/mappingIdfScale`） |
| `MappingWordHit{memeId, alpha}` | 现存最小的"命中"结构 | `memetic_existence.hpp:107-110` |
| `MappingMassFrom: memeId → (source → mass)` | 同位素记账（同源质量） | `memetic_existence.hpp:112-114` |
| `MemeGraph::WindowInfo{csr,index,ids}` | 模因图窗口（BFS 激活子图） | `main_hub_parts/041_class_memegraph.inc:153-157,159-…` |
| `z_t` | 世界模型状态（当前 128 维） | `active_inference.hpp:55-88`（`LatentTransitionModel`） |

### 1.2 帧的模因集

```
X_t  --E_1..E_K (专用抽取器)-->  hits_{k,t} = {(m_i, w_i, c_i, modality, span_i, extractor_k)}
M_t  = Fuse(hits_{1,t}, ..., hits_{K,t})        # 同一 memeId 空间
```

- 与文本一致：文本早就走"词→多模因"路径——`RuntimeState` 用 `kvm_.getWordMemeSet(w)` 汇总
  `situationMemes`/`profileMemeCache`（`main_hub_parts/065_class_runtimestate.inc:173,182`），
  `mappingAddConditionedSeeds` 把词质量按 α 分到多个模因（`memetic_existence.hpp:165-245`）。
  **媒体系只是把"一个词 → 多个模因"扩展为"一帧 → 多个模因 × 多个通道"**，不是新机制。
- 文本与媒体的差别是**维数与并发度**：一个文本句子在模因空间里通常只有几个命中；一帧（图像 patch 矩阵 / 音频 40 ms 帧矩阵）
  的信息量更大，可以同时命中多个**互不相关**的模因族（物体、光照、环境、说话人……）。这正是用户的 premise。

### 1.3 "一帧多模因"的操作定义（可判定，不靠形容词）

对融合后的集合 `M_t`：

1. `|M_t| ≥ 2`（至少两个命中）；
2. **非嵌套**：不存在 `(m_i ≠ m_j)` 使 `span_j ⊆ span_i` 且 `m_j` 是 `m_i` 的子模因（同一模因的不同粒度只算 1 个）；
3. **通道独立**：命中所属通道两两之间的标签级 AMI 低于置换零分布 95 分位（否则是同一通道的重复测量）；
4. **同时激活**：`|z|>1` 的匹配通道数 ≥2（本文实测的 `multi≥2` 比例）。

满足 1–4 的帧称为 **multi-meme frame**。`|M_t|` 的期望称**模因集密度 ρ**；`Pr[|M_t|≥2]` 称**并发率**。

> 实测（§4）：音频 FSC 并发率 10%、MUSAN 0%、图像 4%、视频 21%；ρ（匹配通道平均激活数）0.20–0.84。
> 这不等于"一帧只有 2 个模因"——它是**可命名通道**的下界；有效维度 `k_pca` 7–42 说明还有未命名的成分。

---

## 2. 分解契约（Decomposition contract）

### 2.1 抽取器接口（建议结构，本任务未实施）

```cpp
struct MemeHit {                 // 超集：MappingWordHit{memeId, alpha} 的媒体版
  std::string memeId;            // 必须能被 KVMStore::getMemeWords 解析（同一模因空间）
  double weight{0.0};            // [0,1]：该抽取器内归一化后的质量（partition of unity）
  double confidence{0.0};        // [0,1]：校准后的后验/1-熵
  std::string modality;          // "image" | "audio" | "video"
  std::string extractorId;       // "env"/"asr"/"intent"/"speaker"/... + version
  std::string channel;           // 抽取器声明的通道名（用于去重/独立性检验）
  int64_t t0Ms{0}, t1Ms{0};      // 时间跨度（帧/片段）
};
struct FrameMemeSet {            // 一帧的模因集
  std::string unitId;            // 对应 SemanticUnit.id
  int64_t timestampMs{0};
  std::vector<MemeHit> hits;     // 并集，按 weight 降序；保留 provenance
};
```

### 2.2 与现有模因空间的对齐（必须复用，不另建空间）

- `memeId` 必须来自 `KVMStore`：可被 `getMemeWords(memeId)` 反查、可被 `MemeGraph::buildWindow({memeId}, radius)`
  扩展（`041:159-…`）。**不允许抽取器输出自由文本标签**。
- 权重初值可用 α：`weight(m) ∝ α(w|m)`；`mappingIdfScale`（`memetic_existence.hpp:88-104`）已提供 df 归一，
  媒体通道的"帧内证据"按同一公式换算（帧内 patch/帧数 = df 的角色）。
- 同位素（source）必须记：用 `MappingMassFrom`（`memetic_existence.hpp:112-114`）扩展为
  `memeId → (source=extractorId:span → mass)`，这是防重复计数的唯一可靠依据（§3.2）。
- 置信度：`confidence = 1 − H(channel|frame)/log2(K)` 或校准后的 softmax 熵；**未校准的分数不允许进融合**。

### 2.3 抽取器的"专用性"要求

- 每个抽取器在**自己的**子空间上做分解（如音频：MFCC/谱包络/韵律；图像：局部 patch 统计/全局光照），
  不共享同一个池化向量——共享池化 = 又回到 128 维瓶颈。
- 抽取器数量 K 由 §4 的增益 AMI 决定；**不允许**为了省事固定成 1 个（那就是用户说的"挤成一个标签"）。
- 一致性：所有抽取器输出必须能映射到同一 `M`；映射方法 = 每通道训练一个 `channel→meme` 的线性/最近邻投影，
  以 `α` 作为先验（和文本侧一致），并把映射器版本写入 `extractorId`。

---

## 3. 融合契约（同时性 / simultaneity）

### 3.1 语义：并集，不是平均

```
M_t = ⋃_k hits_{k,t}      （按 memeId 合并，保留每个来源）
```

- **禁止**把多通道输出平均成一个向量（`fuseAdd`/`fuseMultiply` 那类操作会抵消并发信息——
  当前 `semantic_unit.hpp:132-152` 的 `fuseAdd/fuseMultiply/fuseAttention` 是向量级，不适用）。
- 融合发生在**模因空间**（低维、稀疏）——这就是"融合很便宜"的数学原因：
  `doc/math/fineT_with_GNN.md:70-80` 论证了图/模因表示把有效复杂度 `𝕮` 降低、同样本量下泛化更好；
  模因空间是 sparse 的，融合成本 `O(|M_a|+|M_b|)` 而不是 `O(D²)`。

### 3.2 防重复计数（三条规则，全部可测）

1. **抽取器内部归一**：`Σ_{m∈hits_k} w_{k,m} ≤ 1`。每个抽取器只分配自己的 1 单位证据，
   不允许"高维分数直接相加"导致某个通道因维度大而主导。
2. **来源同位素记账（isotope credit）**：同一 source（同一 span / 同一 patch 组）被两个抽取器映射到
   同一 `memeId` 时，取 `max(w)` 而不是 `w_a+w_b`（或按 `mappingAddConditionedSeeds` 的
   `α·(ε+support_rest)` 规则做质量再分配，`memetic_existence.hpp:202-244`）；不同 source 的同一 meme
   才允许叠加（这才是"多证据"）。
3. **别名归一**：合并前先跑 `getMemeWords`/别名表（`memetic_existence.hpp:133-136` 的 `mappingFormatFrom`）
   把同义 memeId 归并；归并后仍需满足 §1.3 的通道独立性检验。

### 3.3 融合后的表示（进 base 的唯一入口）

- 稀疏向量：`v_t[m] = max_k (w_{k,m}·c_{k,m})`（Noisy-OR 变体），同时保留 `hits` 列表（provenance）。
  进 base 时**每帧只注入一次** `v_t + hits`，不是"每个抽取器各写一段 prompt"——顺序注入会破坏并发。
- 跨模态对齐：只在共享 memeId 上做 `cos(W_t·u, W_g·z)`（`doc/math/transformer_math_proof.md:37-40` 的 `L_align`），
  用 `fuseAttention`（`semantic_unit.hpp:150-152`）做权重；**不**把 128 维向量直接相加。
- 时间轴：`span` 只用于对齐/渲染顺序，不参与语义加权（并发性 = 集合语义）。

### 3.4 同时性检查（可测）

对融合结果做与文本侧同样的检查：`|M_t|`、ρ、并发率、通道间 AMI（< 零分布 95 分位）、
以及"融合前后"的 ΔAMI（融合不应制造虚假相关）。这些指标就是 §4 的测量框架。

---

## 4. 实验：抽取器数量/种类由数据决定（已执行）

### 4.1 方法（`tools/io_channel_probe.py`）

1. **表示**（不用标签）：音频 = MFCC 帧矩阵（25 ms/10 ms，13 cepstra + 谱形 5 维）→ mean/std/|Δ| 聚合（57 维）；
   图像 = LLaVA 缓存 `576×4096` patch 矩阵（`llava_features_more.npy`，memmap）→ 池化 + 24×24 layout 统计（4103 维）；
   视频 = HMDB51 5 帧 → 8×8 静/动网格 + 运动标量（132 维）。
2. **因子数**：PCA + **parallel analysis**（逐列置换 25 次，95 分位零分布）→ `k_pca`。
3. **独立成分**：PCA 白化后 FastICA（16 成分）。
4. **通道识别**：把每个 IC **分位分箱**成离散变量，计算 `AMI(IC, 标签轴)`；标签轴用置换零分布（40 次）定阈值；
   Hungarian 匹配 → **匹配通道数 `k_channels`**（这是"可命名、且超过噪声的独立通道"数）。
5. **并发度**：匹配 IC 的 `|z|>1` 计数（密度 ρ；`multi≥2` 比例）。
6. **熵账**：95% 方差所需的 PCA 分量×8 bit（`bits/frame`）与 Gaussian 表示熵；meme 侧 = 各标签轴经验熵之和
   （`bits/meme-set`，上界）；比值 = 熵缺口。

### 4.2 实测结果（本地数据；seed 20261119）

| 模态 | 数据 | n | k_pca | **k_channels** | 匹配通道（AMI） | ρ | multi≥2 | bits/frame (PCA95 / Gaussian) | bits/meme | 缺口 |
|---|---|---|---|---|---|---|---|---|---|---|
| 音频-FSC | FSC 语音命令（speaker/intent/transcript） | 686 | 10 | **2** | speaker 0.061、transcript 0.014 | 0.63 | 0.10 | 272 / 68.3 | 16.2 | 16.8× |
| 音频-MUSAN | MUSAN（环境 family） | 450 | 8 | **1** | environment_family 0.015 | 0.20 | 0.00 | 248 / 60.9 | 1.5 | 162× |
| 图像 | LLaVA 576×4096 缓存（Tiny-ImageNet, 25 类） | 400 | 42 | **2** | object_class 0.076、brightness 0.013 | 0.47 | 0.04 | 1000 / 473.8 | 7.7 | 130× |
| 视频 | HMDB51（40 动作类，5 帧/片段） | 120 | 7 | **3** | motion_bin 0.051、action 0.073、scene 0.043 | 0.84 | 0.21 | 400 / 110.5 | 8.5 | 46.9× |

**标签轴独立性（数据设计层面，全量 FSC 23,132 条）**：`AMI(speaker, transcript) = −0.064`（≈独立）、
`AMI(speaker, action) = 0.004`、`AMI(transcript, action) = 0.471`（action 是 transcript 的粗化，**不是**额外通道）。
图像：`object~brightness 0.023`、`object~scene_layout 0.029`（独立），但 scene_layout 的 AMI 0.0096 略低于零阈值 0.01
（**不稳定**，不能算稳定通道）。视频：`action~scene 0.163`（部分混淆）；`motion_bin` 与 action 是"同一族的测量 vs 语义"，
**不是两个独立通道**——所以视频的**独立通道族 ≈2**（动作/运动、场景），匹配数 3 是"3 个可命名轴"。

### 4.3 读法与"测得的通道数"

- **可命名独立通道（下界）**：音频 **2**（说话人、内容/意图；MUSAN 再加 **1** 个环境通道 ⇒ 音频领域 ≥3 类）、
  图像 **2**（物体、光照；场景布局不稳定 ⇒ 2–3）、视频 **2–3**（动作/运动、场景；动作-运动耦合）。
- **有效维度（上界）**：`k_pca` = 音频 8–10、图像 42、视频 7。无标签成分可能还是通道，但**未命名的不许进设计**。
- **并发证据**：多通道同时激活样本占比（multi≥2）：音频 10%、图像 4%、视频 21%——**premise 成立**（≥2 通道确实并发存在），
  但数量级是**个位数**，不是"任意多"。因此抽取器不应只有 1 个（用户批评成立），也不该盲目开到几十个。
- **建议起步 K**：每模态 **3–6 个**专用抽取器（覆盖上表可命名通道 + 1–2 个无标签候选），
  逐个用"增益 AMI"验收（§4.4）。

### 4.4 抽取器数量/种类的判定规则（预注册）

新增抽取器 `E_new` 必须同时满足：

1. **独立增益**：在 held-out 帧上，`E_new` 的输出与现有各通道的 AMI **低于**置换零分布 95 分位（不与已有通道重复）；
2. **可命名**：`E_new` 至少与一个外部标签轴 AMI 显著（或与下游世界模型预测误差显著相关，U1）；
3. **并发贡献**：加入后，`multi≥2` 比例或 ρ 显著上升（否则它只是把已有信息换个坐标）；
4. **熵贡献**：`bits/frame` 的表示熵不降（不压缩掉信息），且 `H(X|E_new ∪ E_old)` 下降。

不满足者**不进产线**（宁少勿滥）；K 的最终值 = 满足全部 4 条的最大个数，而不是先验设定的目标数。

### 4.5 方法与数据的限制（诚实标注）

- 测量的是"当前可用表示"（MFCC 聚合 / LLaVA 池化 / 8×8 视频），**不是**真实帧矩阵（576×4096 / F×4096）。
  真实矩阵的通道数应 ≥ 本次下界；要测真实矩阵，需要先接线生产端（见 `io_signal_matrix_design.md` §8）。
- 有标签的通道才能被"命名"；无标签 ICA 成分（图像 42 维中的多数）未被计入，所以 `k_channels` 是**下界**。
- AMI 阈值用置换零分布（40 次），小样本（视频 n=120）的零分布较宽，`scene_cluster` 的匹配（0.043>0.017）可信度中等。
- 视频 action~scene AMI=0.163 说明"动作"与"场景"在 HMDB51 里有部分混淆（动作常发生在特定场景），
  独立通道判定需在更大样本/配对数据上复核。

---

## 5. 生成契约（长文本 → 短媒体；熵减补偿）

### 5.1 任务形式

```
文本 T（长，低维/少模因） --文本抽取器-->  M^text = {M_1..M_n}（模因序列）
M^text, z_world, budget B  --生成器 G-->  短媒体 X_hat（高维/多模因）
验收：重新分解 X_hat --> M^media；比较 M^media 与 M^text；报告 bits 账
```

- **生成的是"高维信号矩阵的一段"**（短视频/音频 clip），不是标签、不是散文。长度受 `budget B`（bits）控制。
- **条件**：模因集合（语义）+ 世界模型状态 `z_t`（环境）+ 模态/时长/分辨率。
- **"熵减补偿"的严格说法**：分解把 `H(X)` 压到 `H(M)`，差 `G = H(X|M)` 是模因没解释掉的细节；
  生成必须**从条件（文本模因 + 世界模型先验）补出 G 这段细节**，而不是随机生成。因此生成器的训练目标 =
  `min E[ ||X_hat − X||² ]` 满足 `D(M(X_hat), M^text) 小`，即"细节补足 + 模因对齐"。

### 5.2 可测的熵账（bits）

| 量 | 定义 | 本次实测（示例） |
|---|---|---|
| `H_frame` | 表示熵：PCA@95% 分量的 Gaussian 微熵（bits） | 音频 68.3；图像 473.8；视频 110.5 |
| `H_meme` | 模因集熵（上界：各标签轴经验熵之和） | 音频 16.2；图像 7.7；视频 8.5 |
| `G = H_frame − H_meme` | 需要生成补的细节熵 | 音频 ~52 bits；图像 ~466 bits；视频 ~102 bits |
| `ρ_gen = bits(media)/bits(text)` | 生成的"展开比"（长文本→短视频） | 待测：文本 ~1.2 bits/char × 长度 vs 媒体 frames×bits/frame |
| 覆盖 | `R = |M(X_hat) ∩ M^text| / |M^text|`，`P = |∩|/|M(X_hat)|` | 同上 |
| 保真 | 重建误差/PSNR/FAD（按模态） | 同上 |

示例量级：2000 字符文本 ≈ 2000×1.2 ≈ **2400 bits**；3 s 视频按上表 `bits/frame≈110`、30 fps ≈ 90 帧 ≈ **9900 bits**
→ `ρ_gen ≈ 4×`：这就是"短媒体要补的细节熵 ≈ 文本的 4 倍"，与"生成 = 熵减补偿"的直觉一致。
**注意**：`H_frame` 用 Gaussian 估计、`H_meme` 用标签熵上界，二者都是估计；报告时必须带方法（已在 JSON 中记录）。

### 5.3 生成契约的硬性要求

1. 生成的媒体必须能**被同一组抽取器重新分解**（否则无法验收覆盖/并发）；
2. 生成条件必须包含**世界模型状态**（`z_t`）——否则"环境"无法一致（同一文本在不同环境生成不同细节）；
3. 必须报告 `H_frame/H_meme/G/ρ_gen/R/P` 六个数；只报"看起来像"不算；
4. 长文本→短媒体时，允许**选择性丢弃**模因（短媒体装不下全部），但必须显式报告丢弃了哪些模因及权重
   （这就是"熵减"的代价函数），不允许静默截断。

---

## 6. Gap analysis：现有代码支持什么、缺什么

### 6.1 已经支持（可直接复用，不需要新空间）

| 能力 | 位置 | 对多模因帧的意义 |
|---|---|---|
| 模因命名空间 + 词↔模因双向 | `039_class_kvmstore.inc:17-43`（`getWordMemeSet/getMemeWords/wordTf`） | memeId 可直接复用 |
| 模因图窗口（BFS 激活子图） | `041_class_memegraph.inc:153-…`（`buildWindow(seedIds,radius)`） | 把帧的 meme 集合扩展成子图，无需改 API |
| α 归属矩阵 / 同位素记账 / 典型集 | `memetic_existence.hpp:88-104,107-114,157-245,252-…` | 分解后的权重分配、去重、集中 |
| 文本侧多模因 | `065_class_runtimestate.inc:173,182`（situation/profile memes） | 证明"集合语义"已在文本路径存在 |
| 信号矩阵容器 | `semantic_unit.hpp:49-68`（`unitQuerySequence`） | 帧矩阵的载体 |
| 向量级融合（注意力） | `semantic_unit.hpp:132-152` | 可借用来做**模因空间内**的加权，但不能用于高维向量平均 |
| 世界模型 | `active_inference.hpp:55-88`（`z_{t+1}=Az_t+Ba_t+b`） | z_t 的预测入口 |
| unit 管线行数据 | `inference_unit_pipeline.hpp:112-137`；`116_section_tail.inc:508-521` | `unitQuerySequence` → rows 的既有通道 |

### 6.2 缺失（必须新增；本任务只设计，不实施）

| # | 缺什么 | 具体位置/建议 |
|---|---|---|
| **A1** | **FrameMemeSet / MemeHit 数据类型** | `SemanticUnit`（`semantic_unit.hpp:49-68`）增加 `FrameMemeSet memeSet`；`MemeHit` 是 `MappingWordHit` 的超集（`memetic_existence.hpp:107-110`），需加 `weight/confidence/modality/span/extractorId/channel` |
| **A2** | **抽取器接口与注册表** | 新 header（如 `meme_extractor.hpp`）：`class MemeExtractor { virtual std::vector<MemeHit> extract(const SignalMatrix&) = 0; }`；注册表按 `extractorId/channel` 管理；每个抽取器声明自己的模态/窗口/版本 |
| **A3** | **模因空间融合函数** | 新函数 `FrameMemeSet fuseMemeSets(const std::vector<FrameMemeSet>&, FusionOptions)`：并集去重 + partition-of-unity 归一 + isotope credit（复用 `MappingMassFrom`）；输出稀疏 `v_t` 与 hits 列表 |
| **A4** | **进 unit 管线的桥** | 扩展 `unitQueryFromRows` 的媒体分支（`inference_unit_pipeline.hpp:129-137` 的 row 只承载矩阵；需要 `memeSetToUnitQuery`），并在 `116_section_tail.inc:508-521` 同时注入 `memeSet` |
| **A5** | **模因窗口入口** | `MemeGraph::buildWindow` 目前取 `seedIds`——直接喂 `M_t` 的 memeId 即可；但需要 `memeSetGraphWindow(M_t)` 包装 + 权重传边（`WindowInfo` 无权重字段，见 `041:153-157`） |
| **A6** | **世界模型状态适配** | `LatentTransitionModel`（`active_inference.hpp:55-88`）只吃 128-d z；需要 `memeSetToWorldState(M_t) → z_t`（或给模型加 memeSet 输入），否则"环境"无法进预测 |
| **A7** | **生成器 + 熵账** | 现有 decoder 是 4096→image/audio 的像素解码（`multimodal_dec/image_decoder.onnx` 等），**没有**"meme set→短媒体"的条件生成；需要生成器接口 + `reportEntropy(...)` 计算 `H_frame/H_meme/G/ρ/R/P` |

### 6.3 配置键（建议，尚未存在）

`io.decomp.extractors`（列表：channel/modality/modelPath/version）、`io.decomp.maxHitsPerFrame`、
`io.decomp.unionMode`（`union|noisy_or`）、`io.decomp.minWeight`、`io.gen.maxSeconds`、`io.gen.budgetBits`、
`io.gen.memeCoverageTarget`。现有 `jepa.image.conceptDim=128`（`config/phoenix.json:776`）只保留为**视图维**，不再是 IO 的目标维。

---

## 7. 需要新增的 Top-3（memetics 侧）

1. **多模因帧的数据层**：`MemeHit`+`FrameMemeSet`+`SemanticUnit.memeSet`+抽取器注册表（A1/A2）——
   没有它，"一帧多模因"无法被表示、存储、审计。
2. **模因空间的同时性融合**：`fuseMemeSets`（并集 + partition-of-unity + isotope credit + 别名归一），
   并配套 §3.4/§4.4 的独立性/增益判定——没有它，多抽取器会重复计数或互相抵消。
3. **"生成=熵减"的契约与测量**：`memeSetToMedia` 生成器接口 + `reportEntropy`（`H_frame/H_meme/G/ρ/R/P`）+
   `z_t` 条件——没有它，"长文本→短媒体"无法验收，也无法判断生成是否真的补了 `G` 而不是随机漂移。

---

## 8. 与既有文档/事故的关系

- 与 `io_signal_matrix_design.md`：本篇是它的"多模因并发"层；两篇共同构成 IO 规范。
- 与 `video_training.md`/`io_scaleup.md`：那两篇是**分类/投影中心**的阶梯；本篇把目标改成"多通道模因集 + 熵账"，
  128 维只作投影视图（R3 撤回见 signal-matrix 文档 §3）。
- 与 `reasoning_research_plan.md` 的纪律一致：先定样本量与判据再决策（§4.4 的 4 条预注册规则同理）。
- 与 `doc/math/transformer_math_proof.md:37-40` 的对齐项一致：跨模态只在**投影后的公共空间**做余弦，
  而"公共空间"在本设计里就是模因空间（不是 128 维池化空间）。

## 9. 一句话总结

**帧 = 高维信号矩阵；它的语义是一个带权模因集（并集、并发、可溯源），不是池化向量。**
分解靠 K 个专用抽取器（K 由增益 AMI 实测决定，本次下界 2–3 类/模态）；融合在低维模因空间做并集 + 防重复计数；
生成是分解的镜像，必须补 `H(X|M)` 的细节熵（实测缺口：音频 ~52 bits、图像 ~466 bits、视频 ~102 bits）。
产品侧只需三步：**加 MemeHit/FrameMemeSet、加 fuseMemeSets、加生成/熵账接口**——其余模因基础设施（KVMStore、MemeGraph、α 矩阵）已经就位。
