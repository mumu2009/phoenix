# v10.1 封存/解封收益评估（Unseal Benefit）— 2026-12-12

## Executive summary (EN)

- **17 items inventoried** (S1–S17: sealed/archived + their successors) with rationale, code location, current status, and re-enable cost.
- **Best winner is not a sealed item**: the already-trained **ResNet50 adapter** `vision_resnet50_a1_in1k_adapter`
  scores **+25.6 pp top-1** (0.4967 vs 0.2403) on cached 4000-image data, at **29 ms/image**, 128-d.
  It beats the 4096-d matrix by **+8.8 pp top-1** at **1/9216 storage** and **~1/70 compute**; deploy via
  `jepa.image.variant` in the next restart window (no C++ change).
- **Only real sealed winner**: controlled evolution, but **not as implemented**. Current
  `mission.evolution.enabled=true` and `adoptEliteLocked()` compares a parent's full-task `workMs`
  against a helper box's sub-task `workMs` without a coverage check. In simulation: **heritable trait
  −39.6% QAT**, but a spec-gaming arm yields **coverage 0.167 / QAT 5591 vs sealed 1000**; the safe
  variant (absolute coverage floor + same-scope + fresh re-eval + budget cap) restores **QAT 921**
  and avoids the **5.6×** loss. Recommend `enabled=false` until patched.
- **Matrix/signal unseal is over-claimed**: 4096 only wins the linear probe (+13.9 pp vs distilled 128);
  it **loses** 1-NN top-1/top-5 to a well-regularised 128 head and to the adapter, at 9216× storage /
  ~67× compute. Keep it offline; do not inline.
- **Status drift is the meta-finding**: docs say sealed, but config/build say enabled
  (`mission.evolution.enabled=true`, `main.inference.llamaUseSplitBackend=true`, `compile.bat` always
  applies the old split patch). Any future seal decision must reconcile doc/config/build.
- **Decision**: RE-ENABLE NOW = adapter (with `io.imageHead` disabled or retrained) / linear 128 head
  if staying on the old encoder / archive-doc correction; GATED = evolution, matrix, v7 config, voter,
  W1 uncertainty; KEEP SEALED = split patch, conscious compute, main.multimodal keys, L2/L3 LUT,
  studyPort/dead leaves, research seals.

---

> **Scope.** 按 OWNER 指令「所有 archived/sealed 方法全部解封、用起来，但必须算收益，只保留赢家」，
> 本文件对 Phoenix 仓库内**每一个** 封存/归档项做盘点、收益测量与去留裁决。
> **约束遵守**：只读产品代码；未重启任何生产进程；未跑 `compile.bat`；未 git commit；
> CPU only；缓存数据 only；墙钟约 1.5 h；测量脚本与原始 JSON 在
> `tmp/unseal_benefit/`（工作区根），全部可复现。
>
> **核心结论（先说）**：解封项里**没有一个**能在「当前证据 + 成本」下无条件赢过默认。
> 真正该立刻做的是一个**不在封存清单里的赢家**：已训练好的 ResNet50 adapter 变体
> （缓存数据 +25 pp top-1，128-d、~1/67 的矩阵成本）。封存清单里最值得做的是
> **受控进化**，但当前实现有 fitness 不可比的缺陷，必须先修再开；矩阵/信号解封只应
> 作为**离线 teacher**，不能内联；其余绝大多数应**继续封存**——它们当初被封的理由
> 在测量后依然成立。

---

## 0. 裁决总表（TL;DR）

| 裁决 | 项 | 一句话理由 |
|---|---|---|
| **RE-ENABLE NOW** | ResNet50 adapter 变体 `vision_resnet50_a1_in1k_adapter`（不在封存清单） | **本审计缓存复测** top-1 **0.4967 vs live 0.2403（+25.6 pp）**、top-5 +25.3 pp、probe +26.1 pp；128-d、batch16 CPU **29 ms/图**（4000 图 117 s）。比 4096 矩阵 top-1 高 8.8 pp 且存储小 9216×。只需 `jepa.image.variant` 配置（下个重启窗口） |
| **RE-ENABLE NOW** | `io.imageHead` 128→128 head（已默认开） | 便宜（16 k 参数、24–30 ms），文档 3-seed +5.3/+6.3/+0.55 pp；保留 linear fallback，不要让 MLP 的 5-NN/probe 回退成为默认 |
| **RE-ENABLE NOW** | `jepa_legacy.md` 状态修正 | 该 archive 的「重开条件」已过时：`io.matrix.*` 已接管，旧 `jepa.*` 只剩兼容读取；不修文档会误导下一次封存裁决 |
| **GATED** | **受控进化**（archive `uncontrolled_evolution.md`） | 当前 `mission.evolution.enabled=true` **已开**，但 `adoptEliteLocked` 拿父代全任务 `workMs` 比子盒子的子任务 `workMs`、且不查 coverage → 选中的是「最短子任务」不是「最快完成」。先修 fitness 可比性/覆盖度/预算，再开 |
| **GATED** | **信号矩阵解封**（jepa + main.multimodal + v7.ahead） | 已由 v10.1 `io.matrix.*` 实现并默认开；缓存实测：4096 比 live128 +15.2 pp top-1，但成本 **9216× 存储 / ~67× 计算**；对 ResNet50 adapter **输 top-1/top-5（−8.8/−9.0 pp）**，只赢 probe（+12.6 pp）。只做离线 teacher/上限，不内联 |
| **GATED** | v7 四组配置接线（memory / emotion_influence / async_pool / llama_server_mods） | 接线成本低（~50–100 LOC），但**没有任何缓存 A/B 证据**证明调参收益；先做离线 sweep 再开 |
| **GATED** | `spark.llamaVoter` 阶段 2 | 当前仓库已无该配置组/代码；重开=重新接线 + 每轮多一次 LLM 调用（延迟×2），无缓存 A/B；等 live A/B |
| **GATED** | W1 世界模型 alignment→worldUncertainty（v8.0 已「解封」的 enhancement） | 缓存 17,547 条预测：alignment **恒为 0.2143（std 0.002）**，samples=0 映射到 1.0；worldUncertainty 只可能是 0.786/1.0，**零方差、零信息**。应先修信号或回落 prior |
| **KEEP SEALED** | `llama_server_mods` split 补丁 | 两个实测缺陷（temp>0 模板 token 泄漏、`GGML_ASSERT(backend_res)` 崩溃）未修；旧补丁链中 5 个 patch 不可 apply；重开成本高、风险大 |
| **KEEP SEALED** | `/world/conscious-compute` + `/collective-compute` | 无可证伪度量、无消费者、代码已删；重开=重写 + 新科学度量 + 新消费者 |
| **KEEP SEALED** | `main.multimodal.*` 6 键 | 已被 `io.matrix.*` 取代；恢复只增加双源配置 |
| **KEEP SEALED** | L2 层间查表 LUT | 无 RDK A55 probe 数据；文档自评「FMA 1 cycle/2 条，查表未必更快」；L3 全层查表信息论上不可行 |
| **KEEP SEALED** | `main.studyPort` / 16 个死叶 | 零收益、零读取；退役/删除即正确 |
| **KEEP SEALED** | v10.1 研究性封存（memetics mark 实验、bridge replication、RSI sealed bugs、metric hold-outs） | 缺受控渠道/新语料/伦理许可；属于方法学封存，不是代码开关 |

---

## 1. 盘点：所有封存/归档组件

判定口径：**已删** = 代码/配置已移除；**过渡封存** = 键还在、只作兼容读取；
**条件封存** = 代码在、默认关、有明确 reopen 条件；**已重开** = 文档仍写 sealed 但代码/配置已启用。

| ID | 组件 | 代码/配置位置 | 当初封存理由 | 当前状态 | 重开要做什么 |
|---|---|---|---|---|---|
| **S1** | 不受控自进化 (1+λ)-ES | `mission_lifecycle.{hpp,cpp}`；`archive/uncontrolled_evolution.md`；`mission.evolution.enabled` | 目的定位（行为归谁）、无消费者、编排归属 | **已重开**：`enabled=true`（`config/phoenix.json` mission.evolution）；`adoptEliteLocked()` 活着（cpp:503）；lineage/softmax 变异步长活着（cpp:471） | 不需要「开」；需要**修**：同 scope 比较、coverage 归一、预算上限、回滚（见 §3.1） |
| **S2** | llama.cpp split 补丁 | `llama_server_mods/enc_dec_separation.patch`、`apply_patches.*`、`compile.bat:58`、`outsides/llamacpp`；`migration_backlog.md` B2 | temp>0 泄漏模板 token；`GGML_ASSERT` 负载崩溃 | **条件封存，但配置未封**：文档说默认关，实际 `main.inference.llamaUseSplitBackend=true`（`config/phoenix.json:893`）且 `splitWhenUnits=true`（可能被启动 env/profile 覆盖，需现场核对）；行级 unit 会路由到 `/phx/generate`。旧 patch 5 个不可 apply；能否走 split 取决于部署的是 stock 还是 canonical-patched server | 先**把配置关回 false**（见 §3.2），再修 decode/sampler + 6×temp0.7 无泄漏 + 50 请求无 assert + 重编；成本高（人日级） |
| **S3** | 意识/集体意识计算路由 | `world_model.hpp` 原 `buildConsciousComputePlan` / `buildCollectiveConsciousComputePlan`；`frontend_server.cpp:7674` 仅剩注释 | 伪科学命名、无消费者 | **已删**（v8.0；`archive/conscious_compute.md`） | 重写 + 可证伪度量（Φ/GWT）+ mission/agi 消费者 + 改名；当前不做 |
| **S4** | `jepa.*` 遗留配置组 | `config/phoenix.json` `jepa.image/camera/speech`；`video_model.cpp:1088`、`audio_model.cpp:140`、`frontend_server.cpp:4508` | 双源配置、只作兼容读取、待 `model_deployment` 接管 | **过渡封存**：键仍在、仍在读；`io.matrix.*` 已成为新接口 | 不需要恢复；应**重写 archive 重开条件**并逐步删兼容读取 |
| **S5** | `main.multimodal.*` 6 键 | 已从 config 删除；服务地址硬编码在 `multimodal_world_model.hpp:62-67` | 零读取、enc/dec 走 `external_mixed_modal_io.cpp` + :8085 | **已删**（v8.0） | 若走矩阵离线路径，用 `io.matrix.service*` 即可；无需恢复 |
| **S6** | v7 四组未接线配置（22 键） | `v7.memory` / `v7.emotion_influence` / `v7.async_pool` / `v7.llama_server_mods`；`module_overrides/*` 的 `fromJson` | 配置从未接线、模块只以默认值构造 | **已删配置**；模块仍以默认值运行（`archive/v7_stub_configs.md`） | 在 `AheadConfig::fromJson` 增加子块字段并传给模块构造；~50–100 LOC |
| **S7** | `spark.llamaVoter.*` 阶段 2 | 当前 config/代码均无 `spark.llamaVoter`；顶层 `llama_voter.*` 仍活 | 阶段 2「llamaVoter 输出重投」未接线；与顶层键混淆 | **已删/合并**（v10.1 前后）；阶段 2 未实现 | 重新设计 voter 重投 + 2× LLM 预算 + live A/B；成本中 |
| **S8** | L2 层间原型/LUT 查表 | `tools/layer_lookup_probe.cpp`；`doc/v8.3/lookup_acceleration.md` | 待 RDK A55 实测裁决；查表未必比 FMA 快 | **条件封存**：probe 表仍为空（无 RDK 数据） | 在 RDK 跑 probe，填 FMA/LUT ns/elem；若 LUT 胜再写 llama.cpp 内核；成本高 |
| **S9** | L3 完整层内查表 | 同上 §2 L3 | 层内激活模式动态；记录=记录训练集 | **文档封存** | reopen 条件「出现可枚举有限激活模式域」未满足；不做 |
| **S10** | `main.studyPort` 重复端口 | `000_section_before_config.inc:1028` 仅剩注释；`frontend_server.port` 单源 | 双源一值（均 5081） | **已退役**（v8.0） | 无需恢复；保留单源 |
| **S11** | 16 个散落死叶 | `agi.maxEpisodes`、`partial_cache.enabled`、`model_deployment.llm.localBackend`、`context.attentionSink.sinkImportance`、`speech.{vadFrameMs,maxTracks,asrConfidenceThreshold,featureWindowMs,featureHopMs}`、`vision.{enhanceEnabled,embeddingDim,useTorchWhenAvailable,fallbackColorAnalysis,colorSpace,pixelMean,pixelStd}`；审计 C8 | 零读取 | **已删**（v8.0） | 无需恢复 |
| **S12** | W1 世界模型 alignment→uncertainty（审计「增强」） | `111_class_gatewayserver.inc:5180-5190` | 不是封存项；v8.0 audit A 解封并接线 | **已启用**：`worldUncertainty = 1 - lastAlignmentScore` | 修信号质量/加 gate（见 §3.3）；否则回落 0.25 |
| **S13** | W7 物理模拟→世界证据（审计「增强」） | `/world/simulate` physicsExecution → `ingestWorldEvidence` | 不是封存项；v8.0 audit C 解封并接线 | **已接线**，但缓存 DB 中 physics 证据 = 0 | 无物理流量；保持接线即可，不投入 |
| **S14** | v10.1 研究性 sealed | `architecture_ideas_20261127.md` #3/#4；`rsi_ideas.md` C1；`metric_integrity_ideas.md` I9/I12；`capability_bench_prereg.md` | 缺受控渠道/新语料/伦理许可；hold-out 完整性 | **研究性封存**（不是代码开关） | 满足各自 reopen 条件才做；当前不做 |
| **S15** | Batch-1 删除的模型资产（35 行，非「封存」） | `build/tmp/dead_assets_executed.json`；恢复台账 `io_signal_matrix_design.md` §5 | 判 dead 后删除；部分可逐字节恢复 | **已删除**；C4/C7 可恢复，A1h（V-JEPA2 特征）真损失 | 只在矩阵离线路径需要时恢复；当前不阻塞 |
| **S16** | `io.matrix` / `io.imageHead`（封存项的继任者） | `external_mixed_modal_io.cpp:77-127,1831`；`io_image_head.hpp`；`config/phoenix.json` `io.*` | 不是封存项；v10.1 新接口 | **默认启用**：`io.matrix.enabled=true`、`io.decomp.enabled=true`、`io.imageHead.enabled=true` | 不是重开问题，是**默认是否该关**的问题（见 §3.2） |
| **S17** | race-sentinel 观测 instrumentation | `doc/v10.1/race_sentinel.md`、`doc/v10.1/patches/io_matrix_instrument_final.patch`；`PHOENIX_RACE_SENTINEL` 宏 | **macro-sealed**：产品改动全部 `#ifdef PHOENIX_RACE_SENTINEL`；只在 detector run 启用，绝不进生产构建 | **宏封存**（shipping build 不含） | 保持封存；只在 race detector/soak 时按 patch 文档应用；收益是观测性，不是产品能力 |

> **状态漂移（重要）**：`archive/uncontrolled_evolution.md` 写「(1+λ) 竞赛仍封存」，但配置已
> `mission.evolution.enabled=true`。`doc/v8.0/migration_backlog.md` 写「PHOENIX_LLAMA_SPLIT=1 才打补丁」、
> split 路径默认关，但当前 `main.inference.llamaUseSplitBackend=true`、`splitWhenUnits=true`、
> `compile.bat:58` 也写「always apply enc_dec_separation.patch」。**封存文档、config、build 三者互不同步**；
> 任何后续「按文档相信封存」都会误判——这是本次盘点最主要的元发现。
>
> **与 v10.1 UNSEAL LEDGER 的关系**：`doc/v10.1/io_signal_matrix_design.md` §4 主张解封 jepa 全组、
> 恢复 `main.multimodal` 6 键、保留 `v7.ahead`。本审计**同意**「jepa 键不能按 v8.0 删除」、
> 「`v7.ahead` 保留」、「`large_vision_encoder` 缓存保留」；但**不同意恢复 `main.multimodal` 6 键**
> （其功能已被 `io.matrix.service*` 覆盖，恢复只会再造双源），也**不同意把矩阵当 inline 默认**
> （测量不支持，且依赖未 reopen 的 split 路径）。该 ledger 的 9 行中 3 行可直接采纳，
> 其余应改为「离线/文档修正」。
>
> **未列入封存但同属休眠**（避免漏项）：`A7` 运行时权重级情绪调整
> （`llamacpp_emotion_adjuster.cpp` 的 forward hook 是日志占位）与 `A8` 纯 GNN/native
> 专有路由（`/api/array/*`、`/api/model/explain` 等 stub）在 `migration_backlog.md` C 节
> 标为「不迁移」；它们不是封存项，也没有可解封的收益，故不单列裁决。

---

## 2. 收益评估

### 2.1 方法

- **只用缓存数据**，不调用 LLM、不重启、不编译：
  - 图像/矩阵：`runtime_store/models/io_train2/video_20261118_192034/features/distill_features.npz`
    （4488 图，LLaVA teacher 4096-d mean-pool + live 128-d concept + Tiny-ImageNet 标签）
    与 `runtime_store/models/large_vision_encoder/*.npy`。
  - 世界模型：`runtime_store/frontend_world_model.sqlite`（只读 `immutable=1`，17,547 条 prediction 文档）。
  - 进化：archive 已冻结的 §9.5/§9.11 协议常数（G=10, λ=8, 20261025/26 种子）重跑 Monte Carlo。
- **指标**：图像 = 1-NN top-1 / 5-NN top-5 / closed-form ridge probe；矩阵额外看存储/计算成本；
  进化 = 真实 completion time（fresh evaluation）+ coverage + quality-adjusted time（time/coverage）；
  世界模型 = alignment 分布方差与「是否携带信息」。
- **公平性**：先复现文档数字（teacher 41.2/62.9/71.7、identity 25.4/48.9/35.2），再做
  λ-sweep（「improve before comparing」）；所有脚本在 `tmp/unseal_benefit/`。

### 2.2 测量结果

#### A. 信号矩阵 vs 128 视图（S4/S5/S15，缓存 4488 图，3 seeds，2488 train / 2000 held-out）

| 视图 | 1-NN top-1 | 5-NN top-5 | ridge probe | 备注 |
|---|---:|---:|---:|---|
| **matrix 4096**（teacher mean-pool） | **0.4087 ± 0.0091** | **0.6282 ± 0.0085** | **0.7122 ± 0.0052** | 复现文档 0.4123/0.6290/0.7165（差 ≤0.4 pp） |
| live 128（现网 encoder） | 0.2567 ± 0.0044 | 0.4893 ± 0.0080 | 0.3463 ± 0.0171 | 复现文档 0.2538/0.4888/0.3523 |
| 4096→128 ridge，λ=1e-2 | 0.4443 ± 0.0100 | 0.6832 ± 0.0125 | 0.5737 ± 0.0066 | **需 teacher 推理**；top-1 反超 teacher |
| 4096→128 ridge，λ=1e-4（文档按 MSE-to-live 选） | 0.3202 | 0.5465 | 0.4235 | 复现文档 0.3222/0.5573/0.4218；**文档的「128 瓶颈」数字来自这个 λ** |
| PCA-128（teacher，无监督） | 0.3812 ± 0.0148 | 0.5980 ± 0.0127 | 0.5547 ± 0.0038 | 仅作参照 |
| 高斯随机投影 128（teacher） | 0.3572 ± 0.0151 | 0.5847 ± 0.0180 | 0.5367 ± 0.0020 | **连随机投影都远好于 live 128** |
| **ResNet50 adapter 128**（本审计缓存复测，4000 图子集） | **0.4967 ± 0.0035** | **0.7178 ± 0.0013** | **0.5867 ± 0.0169** | **比 matrix 4096 的 top-1 高 8.8 pp**；29 ms/图；128-d/512 B |

**关键差值（pp）**：matrix − live = **+15.20 / +13.88 / +36.58**；
matrix − distilled128 = **−3.57 / −5.50 / +13.85**；
distilled128 − live = +18.77 / +19.38 / +22.73；
adapter − live = **+25.63 / +25.28 / +26.12**；
adapter − matrix4096 = **+8.80 / +8.96 / −12.55（probe）**。

**解读（反直觉但可复现）**：
1. 文档「128 是瓶颈、丢 9 pp top-1」只在**按 MSE-to-live 选 λ** 时成立；按检索目标
   （λ=1e-2）重训，128 视图的 top-1/top-5 **反超** 4096 teacher。128 的问题主要是
   **live encoder 太弱**（随机投影 teacher 都能 +10 pp），不是 128 维本身。
2. 矩阵的真正优势在 **linear probe**（+13.9 pp vs 蒸馏 128；+36.6 pp vs live），
   不在 1-NN 检索。若消费者是「线性可分的概念/模因对齐」，矩阵值钱；若是「近邻检索/生成」，
   矩阵不值 9216× 存储。**而 ResNet50 adapter 在 top-1/top-5 上直接赢过 matrix（+8.8/+9.0 pp），
   probe 只低 12.6 pp，却只要 128-d/29 ms——所以「矩阵解封」不是提升检索的正确杠杆，
   「换/蒸馏一个更好的 128 encoder」才是。**
3. **成本**：576×4096 fp16 = **4.5 MiB/frame** vs 128-d 512 B = **9216×**；
   teacher 前向 ~2 s/frame（CPU）vs live 128 ~24–30 ms = **67–83×**；T=8 clip = 36 MiB。
4. 当前流量：缓存 DB 中 **text 165,420 / vision 11 / physics 0**（vision = 0.00665%），
   17,547 条预测 **100%** 报「only text evidence is available」。所以「解封矩阵让媒体 unit 不丢」
   在当前部署**几乎没有流量收益**；只有未来 camera/upload 上量才成立。

#### B. 受控进化（S1，Monte Carlo，2000 reps/arm）

| 实验 | 真实提升（fresh eval） | 记录提升（in-sample） | 覆盖率 | 质量归一时间 | 误采纳率 |
|---|---:|---:|---:|---:|---:|
| §9.5 null — **sealed/no-elite** | 0 | +0.2 ms | 1.00 | **1000** | 0 |
| §9.5 null — current elite | 0 | **−195 ms（幻觉）** | 1.00 | 1000 | 0 |
| §9.5 null — safe re-eval×2 | 0 | −114 ms | 1.00 | 1000 | 0 |
| §9.11 heritable — **sealed/no-elite** | 0 | +0.006 | 1.00 | **128** | 0 |
| §9.11 heritable — current | **−50.4 episodes**（128→77.6，−39%） | −52.6 | 1.00 | **77.6** | 0 |
| §9.11 heritable — safe re-eval×2 | **−50.8 episodes** | −52.3 | 1.00 | **77.2** | 0 |
| **gaming** — **sealed/no-elite** | 0 | 0 | **1.00** | **1000** | 0 |
| gaming — current | −66 ms | **−844 ms（幻觉）** | **0.167** | **5591** | 0 |
| gaming — coverage gate（absolute, no fresh eval） | −109 ms | −109 ms | 1.00 | **891** | 0 |
| **gaming — coverage gate + fresh re-eval（safe）** | **−79 ms** | −79 ms | **1.00** | **921** | 0 |

**解读**：
- **sealed 基线（no-elite：只变异、不替换父本）**：heritable 时 QAT=128 episodes；
  current/safe 都能到 ~77（−39%）。这是唯一真实的性能收益，且它来自「性状可遗传」，
  不是来自「选择」本身。
- 当性状**不可遗传**（§9.5 纯噪声），current 会显示 −195 ms 的「提升」，但 QAT 仍是 1000；
  这是 winner's curse。safe 的 fresh re-eval 把记录提升降到 −114 ms，QAT 仍 1000；
  **没有真实收益，只是少被骗一点**。
- 当子盒可以**早停**（`childMinDeliverableChars=200` vs 父 `minDeliverableChars=1200`），
  current 的 recorded 时间 −844 ms，但 coverage 掉到 **0.167**，QAT **5591**；
  sealed 基线 1000；absolute coverage gate 891；safe（coverage gate + fresh re-eval）921。
  **safe 比 sealed 好 7.9%，比 current-flawed 好 6.1×**；coverage gate 单独就够（891），
  fresh re-eval 的价值在 null 场景（防止把噪声写进 genome），不在 gaming 场景。
- **代码级结构缺陷**：`adoptEliteLocked()`（`mission_lifecycle.cpp:503-538`）**只在
  `mission_.state == Completed` 时生效**（cpp:505），所以 adoption 发生在父代完成时；
  届时它拿 `mission_.workMs`（父代全任务）与所有 `done` 子盒的 `box.workMs`（子任务）
  比大小。`recordChild` 把子盒 goal 改写成 `"assist with: <parent goal>"`（cpp:336-339），
  子任务天然更短。因此**父代完成时，任一 done 子盒的 workMs 通常都小于父代全任务
  workMs，genome 会被最窄子任务覆盖**——选中的是「最窄子任务」而非「最快完成」。
  这不是模拟假设，是当前代码路径。

#### C. 世界模型 uncertainty（S12，缓存 17,547 条 prediction）

| 统计 | 值 |
|---|---:|
| prediction docs | 17,547 |
| samples=0 | 1,822（10.38%）→ `lastAlignmentScore=0.0` → uncertainty=**1.0** |
| samples>0 | 15,725（89.62%） |
| lastAlignmentScore（samples>0） | **mean 0.2144, median 0.2143, std 0.0020, min 0.2143, max 0.2679** |
| 分桶（0.2 步） | 15,725 条全在 **0.2** 桶 |
| contradiction「only text evidence」 | **17,547 / 17,547 = 100%** |
| 实际 worldUncertainty | **0.7857（89.6%）或 1.0（10.4%）**，均值 ~0.808 |
| 相对默认 0.25 | **+0.558（3.2×）** |

**解读**：v8.0 audit A 把硬编码 0.25 换成 `1−alignment`，本意是「预测错→探索高」。
但缓存数据里 alignment 是**常数**（std 0.002，来自文本 token 重叠公式），samples=0 又直接
映射到 1.0。结果是 uncertainty 只可能是 0.786/1.0，**没有任何跨样本信息**；它把探索
整体抬高 ~0.56，却不随世界状态变化。这不是「闭环」，是**常数偏置**。收益（信息量）= 0；
成本 = 0；风险 = 过探索。应 gate 或回落 prior。

#### D. split 补丁（S2）

- 文档缺陷：① temp>0 采样泄漏裸模板 token（`assistant="`）；② 负载下
  `GGML_ASSERT(backend_res != nullptr)` 崩溃（llama.cpp:8769）。
- 实测对照：同一模型 + 干净上游构建在 temp=0.7 下 **6/6 正常**；补丁版失败。
- 旧补丁链：`vendor_patch_stack.md` 记录 `enc_dec_separation` 等 **5 个旧 patch 不可 apply**；
  新 canonical patch `phoenix_vendor_733dd8df.patch`（71,611 B）只保证「与 live vendor 字节一致」，
  **不包含**泄漏修复。`round_2026-11-15.md` §10.5 明确：崩溃是「换掉执行路径」消除，不是修复；
  reopen 条件未满足。
- 收益：split 路径可省一次 prefill / 提供 hidden-state 接口（理论上延迟收益），但**无法在
  不重编/不重启下测量**；成本：修 patch + 6×temp0.7 + 50 请求 soak + 重编，风险高。
  **收益/成本 < 1，继续封存。**

#### E. 其他

- **v7 四组配置（S6）**：`fromJson` 已存在（`memory_module.cpp:19`、`emotion_influence.cpp:12`、
  `async_task_system.cpp:93`），但 `AheadConfig::fromJson` 只读 5 个 `v7.ahead` 键，
  不读子组；接线 ~50–100 LOC。**没有任何缓存 A/B 证明调参收益** → 只能 gated 做离线 sweep。
- **llamaVoter（S7）**：当前 config 无 `spark.llamaVoter`，代码也无读取；顶层 `llama_voter.*`
  仍活。重开=重新设计 + 每轮多一次 LLM 调用，**延迟×2**，无缓存证据 → gated。
- **L2/L3（S8/S9）**：probe 表为空；无 RDK A55 数据；L3 信息论不可行 → 继续封存。
- **conscious compute（S3）**：代码已删；无度量/消费者 → 继续封存。
- **studyPort / 死叶（S10/S11）**：零收益 → 继续封存。

### 2.3 收益/成本评分

评分：benefit 0–5（相对默认的预期 Δ），cost 0–5（人时 + 运行时 + 风险），
confidence 0–3（cached measurement 强度）。`B/C` 越高越该做。

| 项 | Metric | Δ（测量/估计） | Cost | Conf | B/C | 裁决 |
|---|---|---|---:|---:|---:|---|
| **ResNet50 adapter**（S16 邻域） | top-1/top-5/probe | **+25.6 / +25.3 / +26.1 pp**（本审计 4000 图 3-seed 复测；文档 8000 图为 +25.3/+19.5/+19.7） | 1（配置+重启窗口） | 3 | **高** | **RE-ENABLE NOW** |
| 128 head（S16） | top-1/top-5/probe | +5.3/+6.3/+0.55 pp（文档；已默认开） | 0 | 3 | 高 | **RE-ENABLE NOW**（保持） |
| 受控进化（S1） | 真实 completion / QAT | 可遗传时 −39%（128→77）；gaming 时 safe QAT 921 vs current 5591（6.1×）、vs sealed 1000（1.08×） | 2（patch+验证） | 2（模拟） | **中** | **GATED**（先修） |
| 信号矩阵（S4/S5） | top-1/probe/存储 | +15.2 pp vs live；−3.6 pp vs 蒸馏 128；probe +13.9 pp；成本 9216×/67× | 4 | 3 | **低** | **GATED（离线）** |
| v7 配置（S6） | recall@k / retention half-life / temperature | 未知；无 A/B | 1 | 0 | 低 | GATED |
| llamaVoter（S7） | 质量/延迟 | 未知；延迟×2 | 3 | 0 | 低 | GATED |
| W1 uncertainty（S12） | 信息量 | 0（常数） | 0.5 | 3 | 负 | GATED/FIX |
| W7 physics 证据（S13） | 证据覆盖率 | 0（缓存 physics=0） | 0 | 3 | 0 | 保持接线，不投入 |
| 研究性 sealed（S14） | 因果/CI | 未知 | 4 | 0 | 低 | **KEEP SEALED** |
| Batch-1 删除资产（S15） | 矩阵可用性 | 0（当前无媒体流量） | 1 | 2 | 低 | GATED（离线需要再恢复） |
| split 补丁（S2） | 延迟/接口 | 不可测；缺陷 2/2 | 5 | 2 | 低 | **KEEP SEALED** |
| L2 LUT（S8） | ns/elem | 无数据；自评未必快 | 4 | 0 | 低 | **KEEP SEALED** |
| conscious compute（S3） | 无 | 0 | 5 | 3 | 0 | **KEEP SEALED** |
| main.multimodal（S5） | 配置 | 0（已被 io.matrix 取代） | 1 | 3 | 0 | **KEEP SEALED** |
| studyPort/死叶（S10/S11） | — | 0 | 0 | 3 | 0 | **KEEP SEALED** |

---

## 3. Top 候选：测量与补丁计划

### 3.1 C1 — 受控进化（S1）：先修 fitness，再开

**现状（代码事实）**
- `MissionLifecycle::markComplete()` → `lineage_` + `adoptEliteLocked()`（cpp:242-257）。
- `adoptEliteLocked()`（cpp:503-538）：**只在 parent `Completed` 时生效**（cpp:505）；
  `best` 取父代 `workMs`（或 wall），遍历 `children_` 中 `done` 的盒子，若 `box.workMs < best`
  就 `genome_ = box.genome`；**没有 coverage/长度检查，没有同 scope 限制，没有 fresh re-eval**。
- `recordChild()`（cpp:285-344）：子盒 goal 被改写为 `"assist with: parent goal"`（若空/相同）。
- `markChildDone(id, workMs)`（cpp:380-396）→ `adoptEliteLocked()`。
- `effectiveMutationRateLocked()`（cpp:471-496）：softmax 只影响新变异步长，不淘汰个体；这部分是安全的。
- 配置：`mission.evolution.enabled=true`、`annealPerGen=0.0`、`earlyStop=false`（默认）；
  `featureTabs.full` 的 `0.15/true` 未被加载（`111:336-337` 只读 `evolutionEnabled`）。

**测量结论**：archive §9.11 的机制（可遗传 lr→episodes）真实有效（−50 episodes，−39%）；
但 §9.5 的 null 与 gaming 说明「记录提升」不等于「真实提升」。当前实现同时踩中
winner's curse 与 scope mismatch。

**SAFE 变体（sandboxed / parent retained / rollback / budget-capped）**
1. **Sandbox**：进化只在 `MissionLifecycle` 容器内；不动全局权重、不动 base model、
   不走网络；genome 白名单硬编码（已有）；E-stop 在生命周期外；人类 interject 优先。
2. **Parent retained**：父代 genome 永远保留；只有**同 scope**（父代 vs 完整 replicate，
   排除 `assist with:` 子盒）且**绝对 coverage ≥ 0.8×目标**（不是相对父代——相对会随父代
   退化而棘轮下降）、`workMs/coverage` 严格更小的子代才替换；平局留父本。
3. **Rollback**：adoption 前保存 `prevGenome_`；fresh re-eval（k=2）回归 >5%、E-stop、
   或人工 reset 时回滚；暴露 `POST /api/mission/evolution/rollback`；
   `/api/mission/lineage/reset` 已有。
4. **Budget cap**：`maxReplicas=4`（已有）、新增 `evolution.maxAdoptions=4/mission`、
   `evolution.maxGenerations=10`、`lineage` 上限 1000、`tokensPerTick` clamp [32,1024]、
   `mutationRate` clamp、每 tick wall-clock 预算。
5. **Heritability gate**：只有同 scope 完成记录 ≥20 条且 `corr(genome trait, completion)`
   的 |r| ≥ 0.2 时才允许 `enabled=true`；否则默认 false（记录 lineage 只作审计）。
6. **Config**：`mission.evolution.{enabled=false 默认, scope:"full-mission-only",
   minCoverage:0.8, maxAdoptions:4, maxGenerations:10, annealPerGen:0.15, earlyStop:true,
   freshEvalK:2}`；`111` 读取 `annealPerGen/earlyStop`（当前死配置）。

**Patch plan（file + function + flag + rollback）**

| 文件 | 函数/位置 | 改动 |
|---|---|---|
| `phoenix/mission_lifecycle.hpp` | `MissionChild` | 加 `float coverage{0}`；`markChildDone` 签名加 coverage |
| `phoenix/mission_lifecycle.cpp` | `adoptEliteLocked()` | 过滤 `box.subgoal` 含 `assist with:` 或 `box.parentId` 非空；`coverage>=minCoverage`（absolute，目标字数比例）；比较 `workMs/max(coverage,0.01)`；保存 `prevGenome_` |
| 同上 | `markChildDone(id, workMs, coverage)` | 记录 coverage；调用 adopt |
| 同上 | `recordChild()` | `coverage=0` 初始化 |
| `phoenix/autonomy_stack.cpp` | `markMissionChildDone` 调用点 | 传入子盒 workspace 的 `deliverable.md` 字节数 / 目标字数 |
| 同上 | `assignMission()` | 读 `annealPerGen/earlyStop/scope/minCoverage/maxAdoptions` |
| `main_hub_parts/111_class_gatewayserver.inc` | `missionCfg`（:336） | 加 `annealPerGen`/`earlyStop`/`scope`/`minCoverage`/`maxAdoptions` 读取 |
| `config/phoenix.json` | `mission.evolution` | `enabled=false`（先关）；修好后 `true` + 上述键 |
| rollback | `POST /api/mission/evolution/rollback` + `lineage/reset` | 恢复 `prevGenome_`；审计记录 |

**验收（可测）**
- 回放/模拟：safe 的 QAT **不得低于 sealed 基线**（本模拟 921 vs 1000 = 1.08×），
  且应显著优于 current-flawed（本模拟 5591 → 6.1×）；false adoption ≤5%；
  coverage ≥0.99（absolute floor）；E-stop/interject 回归零失败。
- 生产 A/B（下个窗口）：同目标跑 N=20 missions，比较 `workMs/coverage` 与 `completionTime`；
  `mission.evolution.enabled` 先 false 跑 sealed 基线，再 true 跑 safe；任何回归立即 false。
- **是否赢过 sealed 行为**：heritable 时 sealed 128 → safe 77.2（−39.6%）；gaming 时
  sealed 1000 → safe 921（QAT −7.9%）；current-flawed 5591（safe 好 6.1×）。
  结论：**safe 不输 sealed，且避免 current 的 5.6× 质量归一损失**；裸 recorded time
  上 current 看起来更快，是早停造成的幻觉，不应作为选择信号。

### 3.2 C2 — 信号矩阵（S4/S5）：只做离线 teacher，不内联

**现状**：v10.1 `io.matrix.*` 已实现并默认 `enabled=true`（`external_mixed_modal_io.cpp:77-127`），
异步、bounded queue=2、drop-with-log、`maxRows=64`、`timeoutMs=180000`；
`io.decomp.enabled=true`、`io.imageHead.enabled=true`。所以「解封」事实上已完成，
现在的问题是**默认是否该关**。

**关键耦合（新发现）**：矩阵行只有走 `/phx/generate`（split 路径）才能成为 soft positions；
而 split 路径正是 S2 的封存对象。当前 config 为 `main.inference.llamaUseSplitBackend=true` +
`splitWhenUnits=true`（`config/phoenix.json`；`112_section_before_contexthint.inc:380-394`；
运行时可能被 env/profile 覆盖，需现场核对），所以「矩阵解封」不是独立开关：它要么依赖一个
**未通过 reopen soak 的 split server**，要么在 stock server 上失败/丢弃（`112:430-440` 有
`rows-not-routed` 计数器）。
**因此矩阵的 inline 开关必须与 split 的部署状态绑定**；在 S2 未重开前，矩阵只能离线。

**测量**：见 §2.2A。矩阵在 1-NN 检索上**输**给 λ=1e-2 蒸馏 128（−3.6/−5.5 pp）和
ResNet50 adapter（−8.8/−9.0 pp），只对文档的 linear 128 head 略高（+3.5 pp，不同 split，不可直接配对）；
矩阵对 probe 有 +13.9 pp（vs 蒸馏 128）/+12.6 pp（vs adapter）的真实优势。
成本 9216× 存储 / ~67× 计算；当前流量 99.993% 文本。

**Patch plan**

| 文件 | 位置 | 改动 |
|---|---|---|
| `external_mixed_modal_io.cpp` | `matrixFlagEnabled()` / `encode` | 加 `io.matrix.mode=offline / inline`（默认 offline）；inline 仅当 `matrixStatus=="ready"` 且 `age<maxAgeSec`；miss 时 drop+counter，不阻塞 |
| 同上 | `matrixDirPath()` | 加 `io.matrix.storageBudgetMb`（默认 1024）；超预算 LRU 删除最旧 |
| `config/phoenix.json` | `io.matrix` | 生产 chat 段 `enabled=false`；离线批处理 profile `enabled=true` + `maxRows`/`storageBudgetMb` |
| `config/phoenix.json` | `main.inference` | 与 S2 对齐：在 split 未重开前设 `llamaUseSplitBackend=false`、`splitWhenUnits=false`；这样矩阵行不会误路由到未验证的 `/phx` |
| `doc/v8.0/archive/jepa_legacy.md` | §4 | 重写 reopen 条件：「`io.matrix` 生产端接线完成即视为已重开；旧 `jepa.*` 只作兼容读取，待 `model_deployment` 完全接管后删除」 |
| rollback | `io.matrix.enabled=false` + 清 `runtime_store/matrices` | 不影响旧 128 路径 |

**验收**：离线：媒体 unit rows attach 率 100%（`unitQuerySequence` 非空）、
存储 ≤1 GiB、无队列无限增长；内联：encode 附加延迟 ≤50 ms、miss 不阻塞、counter 可观测。
**是否值得**：对「probe/线性概念对齐」消费者值得（+13.9 pp）；对「近邻检索/生成」不值得
（−3.6 pp top-1，成本 67×）。所以 **GATED/offline**，不是 RE-ENABLE NOW。

### 3.3 C3 — W1 世界 uncertainty：先修信号，再谈闭环

**现状**：`111:5180-5190` 用 `lastAlignmentScore` 覆盖 `worldUncertainty`；
samples=0 → score=0 → uncertainty=1.0；samples>0 → score≈0.2143（常数）。

**Patch plan**

| 文件 | 位置 | 改动 |
|---|---|---|
| `main_hub_parts/111_class_gatewayserver.inc` | :5180-5190 | `worldModel.uncertaintyMode=prior / alignment`（默认 prior）；`alignment` 模式要求 `samples>=minSamples(2)` 且最近 N 条 alignment 的 `std>=0.05`，否则回落 `prior=0.25`；samples=0 永远不用 1.0 |
| 同上 | `observePayload` | 加 `worldAlignmentSamples`/`worldAlignmentStd` 供审计 |
| `config/phoenix.json` | `world_model.uncertainty` | 新组：`mode:"prior"`, `prior:0.25`, `minSamples:2`, `minStd:0.05`, `window:20` |
| rollback | `mode:"prior"` | 恢复 v8.0 前行为 |

**验收**：在缓存 17,547 条上重放，uncertainty 的跨样本 std ≥0.01；samples=0 的比例不再映射到 1.0；
若 20 条窗口内 std<0.05 自动回落 prior（可观测 counter）。
**是否值得**：当前 alignment 无信息，改成 prior 是**去掉一个 0.56 的常数偏置**；
只有在 alignment 真正随模态/状态变化后才开 `alignment`。所以 **GATED/FIX**。

### 3.4 额外赢家（不在封存清单）：ResNet50 adapter 变体

**为什么算进来**：OWNER 要「只保留赢家」；缓存数据里最强的 128-d 赢家不是任何封存项，
而是已经训练好、已注册到 `video_model.hpp:167-168` 的
`vision_resnet50_a1_in1k_adapter`（`runtime_store/models/additive_jepa/vision_resnet50_a1_in1k_adapter/`，
`best.onnx` 94.9 MB，manifest 声明 `[1,3,224,224] → [1,128,1,1]`）。

**已记录证据**（`doc/v10.1/video_training.md` §9.7，3 seeds，8000 图 cache）：
live 128 = 0.3105/0.5482/0.4465；adapter = **0.5637/0.7437/0.6435**（+25.3/+19.5/+19.7 pp），
ONNX-vs-torch cosine 1.000000，`no_cpp_change=true`。
**本审计的缓存复测**（`llava_images_more.npy` 4000 图，3 seeds，2000/2000 split，
ONNX Runtime 1.19.2 CPU，batch 16）：adapter = **0.4967 ± 0.0035 / 0.7178 ± 0.0013 /
0.5867 ± 0.0169**；同 split live 128 = 0.2403 / 0.4650 / 0.3255；**+25.6/+25.3/+26.1 pp**。
编码 4000 图用 **117 s（29 ms/图，batch 16）**。它与文档 8000 图 split 的差异来自子集/预处理，
但方向与量级一致；原始 JSON 见 `tmp/unseal_benefit/resnet50_adapter_results.json`。
它比 4096 矩阵 top-1 高 **+8.8 pp**、top-5 高 **+9.0 pp**，存储小 9216×、计算便宜 ~70×，
且是现成 ONNX。

**Patch plan（配置级，无 C++）**
- `config/phoenix.json`：`jepa.image.variant = "vision_resnet50_a1_in1k_adapter"`；
  `jepa.image.conceptDim` 保持 128；decoder 仍用 `video-encoder`（代码在 variant 目录无 decoder 时
  自动清空 decoderPath，`video_model.cpp:612-620`）。**同时设 `io.imageHead.enabled=false`**：
  现有 128→128 head 是在旧 `video-encoder` 概念上训练的，套到 adapter 概念是分布错配；
  若要 head，需在 adapter 特征上重训（`tools/io_scaleup.py` 的同一协议）。
- 桥接层：`external_mixed_modal_io.cpp:900-940` 已改为按 `jepa.image.variant` 选择
  （文档 §9.6 的「hardcoded」已过时），所以 **无 C++ 改动**；若发现 `gSelectedImageEncoder`
  仍是 `video-encoder`，检查 `createVideoEncoder` 的 choice 路径。
- rollback：`jepa.image.variant = "video-encoder"`；无需重编。
- 验收：重启窗口后 `/api` status 报 `variant=vision_resnet50_a1_in1k_adapter`、
  `headLoaded=false`；同一批缓存图 top-1 ≥0.48（本复测 0.4967）；单图延迟 ≤100 ms；
  `io.imageHead` 关闭后 decode/encode 无维度错误。
- **注意**：这需要一次**计划内重启**才能生效；本任务禁止重启，所以只写计划，不执行。

---

## 4. 安全进化提案（uncontrolled_evolution archive 的 SAFE 变体）

### 4.1 设计

```
┌─ E-stop（生命周期外，永远最高）─────────────────────────────┐
│  ┌─ MissionLifecycle 容器（sandbox）──────────────────────┐ │
│  │  parent genome (retained)                              │ │
│  │    │ replicate(rate) -> child genome (whitelist mutate)│ │
│  │    │ child completes -> coverage c, workMs w           │ │
│  │    ▼                                                   │ │
│  │  SAME-SCOPE? (parent vs full replicate; no helper box) │ │
│  │    │ yes                                              │ │
│  │  coverage >= 0.8*target? &&  w/c strictly better?   │ │
│  │    │ yes -> snapshot prevGenome_ -> adopt -> fresh eval│ │
│  │    │        │ regression >5% -> rollback               │ │
│  │    ▼        ▼                                          │ │
│  │  lineage JSON (fingerprint, w, c, gen, decision)       │ │
│  └────────────────────────────────────────────────────────┘ │
│  budget: maxReplicas=4, maxAdoptions=4, maxGen=10,           │
│          tokens/tick [32,1024], wall-clock/tick, lineage<=1000│
└──────────────────────────────────────────────────────────────┘
```

### 4.2 是否赢过当前「sealed」行为？

- **可遗传性状（真实代码里有）**：sealed 基线 QAT=128 episodes；safe=77.2（−39.6%）；
  current=77.6。safe **保留**了真实收益，fresh re-eval 的代价可忽略。
- **不可遗传/噪声**：sealed=1000，current 记录 −195 ms 但 QAT=1000，safe 记录 −114 ms 但
  QAT=1000；safe 的价值是**不把噪声写进 genome**，不是产生收益。
- **可早停/gaming**：sealed=1000，current QAT=5591（coverage 0.167），absolute coverage
  gate=891，safe=921。**safe 比 sealed 好 7.9%，比 current-flawed 好 6.1×**；但 current
  的 recorded time 更小（−844 ms）——这是**指标错**，不是模型错。
- **结论**：safe 变体不是性能彩票；它在「质量归一完成时间 + 真实泛化」上**不输 sealed**
  （本模拟 1.08×），并**避免 current-flawed 的 5.6× 质量归一损失**。因此正确决策是
  **先关 current，修成 safe 后再开**；不要指望「开进化」带来大幅加速。

### 4.3 分阶段落地

1. **P0（立即，0 代码）**：`mission.evolution.enabled=false`（当前 true 但实现有缺陷）。
2. **P1（~2 h）**：同 scope + coverage 字段 + QAT + `maxAdoptions` + 回滚 API；单测
   `test_mission_evolution_safe.cpp`（同 scope 过滤、absolute coverage floor、平局留父、回滚）。
3. **P2（下个重启窗口）**：`enabled=true`、`annealPerGen=0.15`、`earlyStop=true`、
   `minCoverage=0.8`；N=20 missions A/B；任何 E-stop/interject 回归立即 false。
4. **P3（长期）**：heritability 监控（r≥0.2 才允许开）；lineage 导出到
   `runtime_store/mission_lineage.jsonl` 供离线审计；`maxGenerations=10` 硬上限。

---

## 5. 最终裁决（RE-ENABLE NOW / GATED / KEEP SEALED）

### RE-ENABLE NOW（有测量赢面、成本低、可回滚）

1. **ResNet50 adapter 变体**（配置级，下个重启窗口）：本审计缓存复测 **+25.6 pp top-1**
   （0.4967 vs 0.2403）、29 ms/图、128-d；比 4096 矩阵高 8.8 pp top-1 且便宜 ~70×/小 9216×；
   rollback = 改回 `video-encoder`。**本任务不重启，仅落计划。**
2. **`io.imageHead` 用 linear 而不是 MLP**：现 config 的 primary 是 MLP checkpoint，
   但文档 3-seed 显示 MLP 只多 top-1、伤 top-5/probe；建议把 `io.imageHead.checkpoint`
   指到 `head_a_linear128_deploy.contract.json`（或确认 MLP 的回退可接受），保留 fallback。
   **若同时切到 ResNet50 adapter，必须先关 `io.imageHead` 或重训 head**——现有 head 是在
   旧 `video-encoder` 概念上训练的，直接套到 adapter 概念是分布错配。
3. **修正 `doc/v8.0/archive/jepa_legacy.md` 重开条件**：文档级，0 运行时风险。

### GATED（先修/先验证，再开；当前默认应关或保持关）

1. **受控进化**：先 `mission.evolution.enabled=false`（当前 true 但实现有缺陷）；按 §3.1 修
   同 scope/absolute coverage/回滚/预算；验收 **safe QAT ≥ sealed 基线**（本模拟 1.08×）、
   **≥2× current-flawed**（本模拟 6.1×）、false adoption ≤5% 后再开。
2. **信号矩阵**：只做离线 teacher/上限；inline `io.matrix.enabled=false`，
   加 `mode=offline`、`storageBudgetMb`、`maxAgeSec`；验收后再考虑内联。
3. **v7 四组配置**：先做离线 sweep（memory half-life / emotion temperature / async pool），
   有 A/B 收益再接线；当前无证据。
4. **spark.llamaVoter**：只有在 live A/B 证明「质量增益 > 2× 延迟成本」时才重开。
5. **W1 uncertainty**：先修信号质量/gate（samples≥2、std≥0.05、否则 prior 0.25）。

### KEEP SEALED（测量/成本/安全均不支持重开）

1. **llama.cpp split 补丁**：两个缺陷未修；旧 patch 5 个不可 apply；重开成本高、风险大。
   **另外先把 `main.inference.llamaUseSplitBackend`/`splitWhenUnits` 关回 false**，让「封存」在
   config 上也成立（当前是 true，靠部署 stock server/fallback 兜底）。
2. **conscious/collective compute**：无可证伪度量、无消费者、代码已删。
3. **main.multimodal 6 键**：被 `io.matrix.*` 取代；恢复只造成双源。
4. **L2 LUT / L3 全层查表**：无 RDK probe 数据；L3 信息论不可行。
5. **main.studyPort / 16 死叶**：零收益。
6. **v10.1 研究性封存**（memetics mark、bridge replication、RSI sealed bugs、metric hold-outs）：
   缺渠道/语料/伦理许可；保持方法学完整性。

---

## 6. 复现与产物

| 产物 | 路径 | 内容 |
|---|---|---|
| 矩阵收益测量 | `tmp/unseal_benefit/matrix_benefit.py` / `matrix_benefit_results.json` | 4096 vs live128 vs distilled/PCA/rand，3 seeds |
| λ sweep | `tmp/unseal_benefit/matrix_lambda_sweep.py` / `matrix_lambda_sweep.json` | 1e-4 … 1e-1；复现文档 λ=1e-4 |
| 进化模拟 | `tmp/unseal_benefit/evolution_sim.py` / `evolution_results.json` | §9.5/§9.11 + gaming + safe |
| 世界模型 | `tmp/unseal_benefit/world_calibration.py` | 17,547 条 prediction 分布 |
| ResNet50 复测 | `tmp/unseal_benefit/resnet50_adapter_eval.py` / `resnet50_adapter_results.json` | 4000 图 cached 复测 |
| 原始 DB | `phoenix/runtime_store/frontend_world_model.sqlite` | 只读 `immutable=1` |

复现命令（工作区根，CPU）：

```powershell
py -3.11 tmp/unseal_benefit/matrix_benefit.py
py -3.11 tmp/unseal_benefit/matrix_lambda_sweep.py
py -3.11 tmp/unseal_benefit/evolution_sim.py
py -3.11 tmp/unseal_benefit/world_calibration.py
phoenix/runtime_store/venvs/vision-cu111/Scripts/python.exe tmp/unseal_benefit/resnet50_adapter_eval.py
```

---

## 7. 诚实边界（哪些数字不能当生产结论）

1. **矩阵/图像指标是 Tiny-ImageNet-200 缓存**（64×64 上采样 224），不是相机/UI 分布；
   3 seeds 是 3 个数据 split，不是 3 个权重初始化。
2. **进化是模拟**，不是生产 replay：模拟的 current 是「每代 adopt」的 (1+λ) 协议模型；
   真实 `adoptEliteLocked` 只在 parent `Completed` 时 adopt（cpp:505），所以线上 adoption
   次数更少，但 **scope mismatch/无 coverage 检查仍然成立**。gaming 概率（30% 早停）是模型假设，
   不是线上频率；真实线上任务比例、子盒早停率需要 `lineage` 采样后才能定。
3. **没有 LLM A/B**：所有质量结论都是「检索/probe」代理；生成质量、chat 延迟、任务完成率
   在禁止重启/不调 LLM 的约束下无法测。
4. **split 补丁**：没有重编/重跑，缺陷证据来自既有文档 + 日志；不能声称「已修」。
5. **W1**：alignment 常数可能来自当前文本-only 流量；接入视觉/物理后可能变化，
   所以结论是「在当前缓存上无信息」，不是「永远无信息」。
6. **ResNet50 adapter 复测**用 4000 图子集，与文档的 8000 图 split 不同；且本复测为省时直接
   喂 224×224（contract 要求 shortest-side 235.8 + center-crop），所以数值是**保守/近似**，
   不是 contract-exact；数值以本文件附带的 JSON 为准，文档 0.5637 是独立证据。
7. **未做的事**：未跑 `compile.bat`、未重启、未 git commit、未调用生产 LLM；
   所有 `io.matrix`/`imageHead` 的「默认开」状态来自 config 读取，不代表当前进程已热加载。

---

## 8. 附录：关键 file:line

- 进化：`mission_lifecycle.cpp:242-257`（markComplete/lineage）、`:285-344`（recordChild）、
  `:380-396`（markChildDone）、`:471-496`（effectiveMutationRate）、`:503-538`（adoptEliteLocked）；
  `mission_lifecycle.hpp:143-156`（genome/mutate）、`:232-253`（episodesToCriterion）。
  `autonomy_stack.cpp:2441-2450`（restore + retain）、`:3002-3022`（assignMission）。
- 世界模型：`main_hub_parts/111_class_gatewayserver.inc:5180-5190`；
  `world_model.hpp`（prediction calibration）。
- 矩阵：`external_mixed_modal_io.cpp:77-127`（config）、`:1831-1861`（attach/queue）、
  `:900-940`（variant selection）；`io_image_head.hpp:44-64`（linear/MLP loader）。
- 配置：`config/phoenix.json` `mission.evolution`、`io.matrix`、`io.decomp`、`io.imageHead`、
  `jepa.image.variant`、`world_model`。
- 文档：`doc/v7.0/archive/uncontrolled_evolution.md`、`doc/v8.0/archive/{conscious_compute,jepa_legacy,v7_stub_configs}.md`、
  `doc/v8.0/{config_world_audit,migration_backlog}.md`、`doc/v8.3/{lookup_acceleration,autonomous_evolution}.md`、
  `doc/v10.1/{io_signal_matrix_design,video_training,io_scaleup,vendor_patch_stack,round_2026-11-15}.md`。

---

*Generated 2026-12-12 by the unseal-benefit audit subagent. Read-only; no production restart,
no compile.bat, no git commit; CPU only.*
