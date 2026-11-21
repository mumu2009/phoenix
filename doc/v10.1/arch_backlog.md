# 架构增强滚动 backlog（Architecture-Enhancement Backlog）— v10.1

> 生成时间：2026-11-21 22:35（Asia/Shanghai）。作者：architecture-enhancement agent。
> **本轮边界（已遵守）**：只写 `doc/` 与 `tools/`；**未改任何产品源码**、**未跑任何构建**（未跑 `compile.bat` /
> `compile_next.bat`）、未 git commit、未重启/未触碰生产（:5096 网关、3 个 llama-server、:5081 前端、matrix :8110 全程只读观察）。
> 只读探针命令：`Get-Process` / `Get-Content` / `Get-FileHash` 级别的观察，以及新增的只读工具 `tools/emotion_db_probe.py`。
> 依据文档：`STATE_2026-11-21_2155.md`、`operating_rules.md`、`io_signal_matrix_design.md`、`io_decomposition_design.md`、
> `gnn_to_multimodal_port.md`、`representation_variants_results.md`、`lnn_fit_evaluation.md`、`memetic_ab_eval.md`、
> `delock_and_separation.md`、`video_meme_segmentation.md`、`audio_signal_matrix.md`、`w4_context_units_design.md`、
> `crash_research_state_lock.md`、`paper_library.json`（182 条，10 域），以及本轮**新读的运行产物**
> （`runtime_store/memetic_eval/20261121T1840_clean/*/logs`、`arm_verify.json`、`doc/v10.1/stability_evidence/*`、
> `build/tmp/{speedup,ccache_eval}`）。

---

## 0. 本轮三条硬结论（先看这个，会改排期）

### 0.1 「unit rows 到达模型但无质量收益」——**质量 A/B 里 rows 从未被送达**（证据级修正）

`STATE` 第 5 节待办 #2 与 `memetic_ab_eval.md` 的读法是"机制成立、质量无收益"。本轮把正式 3-rep A/B 的
**ON 臂 stderr 逐行核过**，结论必须收窄：

| 事实 | 值 | 出处（本轮实测） |
|---|---|---|
| ON 臂走文本路径的 LLM 调用 | **70 / 70 次**（`[llama] text_path=completion`） | `runtime_store/memetic_eval/20261121T1840_clean/ON-r1/logs/stderr.log` |
| ON 臂 `unit_soft_positions` 行 | **0** | 同上（对照：机制日志 `[io-decomp] unit-rows from memeSet` 有 **160** 行） |
| ON 臂 `context_units_used` / `skipped` 行 | **0 / 0** | 同上 |
| 为什么走文本路径 | 研究 profile `config/research/full_components.json:21` 设 `inference.llamaUseSplitBackend=false`，且 `main.inference.splitWhenUnits=false`（`config/phoenix.json`）→ `main_hub_parts/112_section_before_contexthint.inc:380-399` 判定 `useSplitPath=false` → `:422-431` 直接走 `/completion` | 代码 + `run_meta.txt`（env 未设 `AI_SPLIT_WHEN_UNITS`） |
| 端到端"rows 真被消费"的唯一证据 | 隔离证明：`unit_soft_positions=16`、`context_units_used=16 skipped=0`、同 prompt 有/无 rows 输出不同（sha 不同，first_diff=1） | `doc/v10.1/stability_evidence/w4_units_proof_2026-11-21.txt`（网关 sha `E371DE3E…`，服务端 :8101） |

**更关键的第二层缺口（新发现，代码级）**：即使路由修好，**文本任务的 A4 meme 行也进不了 payload**。
`io.decomp.send128` 默认 `false`（`config/phoenix.json`；默认值在
`module_overrides/llama_split_backend_client.cpp:877-878`），而 `poolPayloadUnitRows` 对
`dim != n_embd(4096)` 的行直接 `continue` 丢弃（同文件 `:899-903`）；
`inference_unit_pipeline.hpp:418-429` 的注释把这一行为写死：
> "Width!=n_embd (A4 128-d) -> kOther if sendOther else 0 (dropped: **no projector is shipped yet, so 128-d rows never reach the server path**)."

也就是说：**4096 维矩阵行会被池化成 16 个软位置送出；128 维 meme 行（文本任务唯一的行来源）恒被丢弃**。
由此可推：window 4 证明里的 `unit_soft_positions=16`（= `io.matrix.softPositions`）**必然来自 4096 矩阵行**，
而不是同一条日志里 `n=3–6` 的 memeSet 行——那 3–6 行在同一个 `poolPayloadUnitRows` 循环里被 `continue` 掉了。

> **因此**：①"rows 无质量收益"目前**不是一个可测结论**，而是一个未测结论；
> ②`STATE` 待办 #1 计划的 window 5（`splitWhenUnits=true`）**单独上线仍会得到 0 个软位置**（文本 mission 无 4096 行），
> 于是下一次 A/B 很可能再次得到"无收益"，而这次会被误读成内容问题。
> 三个子缺口必须分开测：**送达（routing）→ 宽度（128→4096）→ 内容/位置**。

### 0.2 `emotion_states.db` 空——**两个独立缺陷叠加，不是"还没采"**

| 缺陷 | 证据 | 后果 |
|---|---|---|
| **(a) 建表就失败**：每操作 `sqlite3_open` + `CREATE TABLE IF NOT EXISTS`，无 `busy_timeout`、无 WAL、无重试（`emotion_system.cpp:60-107`） | A/B ON 臂 stderr：`[SQLiteEmotionStorage] Failed to create table: database is locked` ×2 | 多进程（网关 + 前端子进程 + 稳定性 sidecar）同时打开 → 表建不上 → 后续 `saveEmotionState` 全部失败 |
| **(b) schema 根本装不下时间序列**：单表 `emotion_states`，主键 `session_id`，19 列，`INSERT OR REPLACE`（`emotion_system.cpp:68-89,121-168`） | 本轮只读探针（新增 `tools/emotion_db_probe.py`）：文件 12,288 B、`mtime=2026-07-19T15:48:12Z`（**124.9 天未写**）、表 1 张、**0 行**、无任何 history/log 表 → `verdict=EMPTY` | 每个 session **最多 1 行快照**；即使修好锁，也**永远没有轨迹**可评测 |

→ 缺口 (3) 的正确定义是：**"情绪层没有可用时间序列（写入失败 + schema 无历史）"**，两处都要修才谈得上评估。
这也直接给 `lnn_fit_evaluation.md` 的 (b) `NEEDS-MORE-DATA` 提供了解锁路径。

### 0.3 提示预算与槽预算不一致（**新发现，影响所有质量实验**）

- 生产 8B 服务端：`--ctx-size 2048 --parallel 3` → **每槽 682 token**（`STATE` §1；`w4_context_units_design.md:114-116`；
  网关侧对应 `main.inference.slotCtxTokens=682`）。
- 同时 A/B 的 stderr 里 **70 次文本调用**、其中 **69 个可解析的 `prompt_chars`**（1 行被并发写坏）：
  **p50=2,570 / p95=8,515 / max=3,326,256**（ON-r1 stderr，本轮统计）。
  按 `promptEstimate=chars/3`（`llama_split_backend_client.cpp:881`）→ p95 ≈ 2,838 token，**已是槽容量的 4.2×**。
- 预算函数的**哨兵值歧义**：`unitSoftPositionBudget()` 在"没空间"时返回 `0`（`inference_unit_pipeline.hpp:431-435`），
  而调用方把 `0` 当"不限制"（`llama_split_backend_client.cpp:882-884, 904`）→ 超预算时**不裁剪**，
  反而把 16 个位置照发，服务端再以 `context_units do not fit the context budget` 拒收 → 静默回退 `/completion`
  （`:1189-1192` 只打一行日志；`isUnsafeGenerateFallback`（`:652-659`）不含该错误，故**不阻断回退**）。
- 另有两个 **3.3 MB / 2.56 MB 的异常 prompt**（`max=3,326,256`；两个离群点，其余 p95=8,515），
  而 ON-r1 的 deliverable 全部 ≤8.3 KB → 3.3 MB **不可能来自交付物**，属于提示装配泄漏（疑似 status JSON 体量级）。

→ 这三件事叠加意味着：**当前实验可能在"提示被截断 + rows 被丢弃 + 预算判据失效"三重条件下做的**。
缺口 (6) 的延迟治理与缺口 (1) 的内容治理都要先建立"预算可观测"，否则无法归因。

### 0.4 需要撤回/收窄的既有表述（含我自己的）

| # | 原表述（出处） | 修正 | 依据 |
|---|---|---|---|
| R1 | "unit rows 到达模型，但无质量收益"（`STATE` §3 / 待办 #2） | 收窄为"**在隔离 patched-server 证明里 rows 被消费**；在**质量 A/B 的 ON 臂里 rows 未被送达（70/70 文本路径）**"。质量问题**未测** | §0.1 |
| R2 | "window 5 加 `splitWhenUnits=true` 即可让 rows 生效"（`STATE` §5 待办 #1） | 不足：文本 mission 的 128-d 行仍被 `send128=false` 丢弃 → 需要宽度桥或 `send128` 实验 | §0.1 |
| R3 | `memetic_ab_eval.md` §3.1 的"producer 覆盖 3/8 mission、hits 恒 6、distinct top=1"（表示退化） | **已被 producer v2 修好**：正式 3-rep 统计显示 `missions_with_any_set=8/8`、`hits_mean 6.69–7.60`、`distinct_top_global=5`、`dominant_top_share 0.50`、`cross_mission_top1_jaccard 0.214` | `doc/v10.1/stability_evidence/memetic_ab_formal_stats_2026-11-21.json` |
| R4 | "A/B 显示 ON 更差（chars −1838）" | 正式 3-rep：chars Δ=**−115.8**（CI [−954, +802]，p=0.5413）、score Δ=**+0.375**（CI [−0.083, +0.875]，p=0.5488）、repetition Δ=−0.042（p=0.1516）→ **不可判**；唯一显著的是开销 ticks Δ=**+1.667**（p=0.0266）与机制 distinct_top Δ=+2.042（p=0.0） | 同上 |
| R5 | "`representation_variants` C（K=256,τ=0.05）PASS" | 只是**点估计**通过；bootstrap CI 相对降幅 **[18.0%, 27.4%]，下界 < 20% 阈值**；仅 57.5% clip 下降；段内 Jaccard/G 无改善 → **不得作为默认翻转依据** | `representation_variants_results.md:85-97` |
| R6 | "GNN outline 已注入 mission 提示"（`STATE` §2、`mission.outlineEnabled=true`） | 注入了但**与 goal 零相关**：正式统计 `outline_items` Δ=0、`outline_overlap` **两臂均为 0.0** | `memetic_ab_formal_stats_2026-11-21.json` (`pooled_paired_ON_minus_OFF.outline_overlap`) |
| R7 | "构建提速已实测（并行对象构建）"（`STATE` §3 表 `debugger-tooling`） | 只有 **gtest 分片**有等价性证明（4 分片 20.62 s→7.24 s，2.85×，`equivalent=true`）；**编译基线 `exit=1`（未产出可执行文件）**，并行编译**未证明** | `build/tmp/speedup/{next,gtest}.baseline.summary.json`（`exit:1, out_size:0`），`gtest_shards_20261121_213343/shard_proof.json` |

---

## 1. 证据基线（所有提案引用的可复算数字）

| 指标 | 值 | 出处 |
|---|---|---|
| 机制（模因表示是否存在） | 8/8 mission 有集合、tick 覆盖 1.006–1.041、hits 6.69–7.60（min2/max24）、distinct top 全局 5、dominant share 0.50、跨 mission top-1 Jaccard 0.214 | formal stats（3 reps × 8 missions，n=24） |
| 质量（同一 3-rep A/B） | chars Δ −115.8（p .5413）、score Δ +0.375（p .5488）、paras −0.375（p .6636）、repetition −0.042（p .1516）、kw_cov −0.040（p .5488） | 同上 |
| 开销 | ticks Δ +1.667（CI 0.625–2.625，p .0266）；chars_per_tick Δ −23.9（p .0639） | 同上 |
| MDE（80% 功效，paired，α=.05，3.26 因子） | n=8：rubric **1.34**、chars **2,790**；n=24（3 reps）：rubric **0.83**、chars **1,508** | 由 formal stats 的 per-pair sd（1.245 / 2,264.9）算；n=8 数字与 `memetic_ab_eval.md:147-149` 一致 |
| 符号检验门槛（**双侧**，与 `memetic_ab_eval.md:49` 同口径） | n=8：7/8（p=.070）或 8/8（p=.008）；n=24：**≥18/24（p≈.023）**（17/24 仅 p≈.064，不算过） | 二项精确分布（本轮复算） |
| rows 消费（隔离） | `unit_soft_positions=16`、`context_units_used=16 skipped=0`、`pack_prompt=true group_n=2 n_parallel=4 jacobi speculative=1`、budget-error 0 | `w4_units_proof_2026-11-21.txt` |
| rows 消费（A/B 生产配置） | **0**（70/70 文本路径） | §0.1 |
| hub 主导率（视频帧级） | baseline dominance 0.953、B/I 104.6；A1/A2 降 49%/56% 但 B/I 掉 34%/38%；K=256 降 22.5% 但 B/I 0.49；C(K=256,τ=.05) 0.739 / B/I 114.3，CI 下界 18.0% | `representation_variants_results.md` |
| 视频语义分段 | 4/5 判据 PASS（段数 4.73、B/I 147.1、段内 Jaccard 0.982、distinct top1 0.798），**G=0.023 vs 阈值 +0.10 FAIL**；88.7% 帧间转移 JS<1e-3；T=8 时 4096 与 128 都退化 1–1.4 段 | `video_meme_segmentation.md:100-155` |
| 音频通道 | 可命名独立通道：音频 2（+MUSAN 环境 1）、图像 2、视频 2–3；multi≥2 比例 10%/4%/21%；k_pca 7–42 | `io_decomposition_design.md:169-190` |
| 音频原型 | 只 prototyped **1 个**分解器（environment-sound）；全程 65.8 s CPU；FSC 上 ASR WER 7.5%（86.7% exact） | `audio_signal_matrix.md` §A.4/A.7 |
| LNN | memory：LTC 0.2227 / CfC 0.2307 vs ridge 0.02196（10×差）；multimodal：0.1645/0.1632 vs identity 0.00095（170×差）；emotion：NEEDS-MORE-DATA（DB 0 行） | `lnn_fit_evaluation.md` |
| 延迟/饱和 | mission tick p50 29.18 s / p95 64.97 s（生产 1542 ticks 基线）；加压 41.83/76.58 s；`/api/mission/status` 3.3 MB、持锁 ≈704 ms；`llama-slot-busy` 11.7/1000 ticks；HTTP 线程 4 | `crash_research_state_lock.md:136-150`、`delock_and_separation.md:59-61`、`config/phoenix.json:frontend_server.httpThreads=4` |
| 构建/测试墙钟 | ccache：单 TU 21.4 s → 热 0.15 s（143×），app TU 98.0 s → 0.44 s（223×）；冷缓存略慢（19.5/108.4 s）；PCH 反而更慢（26.1 vs 21.4 s） | `build/tmp/ccache_eval/{ccache_results.csv,ccache_pch_summary.json}` |
| 测试分片 | 4 分片 20.62→7.24 s（**2.85×**，`equivalent=true`，268 测试）；8 分片 2.43×；16 分片 2.18× | `build/tmp/speedup/gtest_shards_*/shard_proof.json` |
| 情绪库 | 12,288 B、124.9 天未写、1 表、**0 行**、无 history 表 | 本轮 `tools/emotion_db_probe.py` → `build/tmp/emotion_db_probe.json` |
| 提示爆发 | 70 次文本调用中 2 次 >2.5 MB（3,326,256 / 2,563,326 chars），69 个可解析样本 p50 2,570、p95 8,515 | ON-r1 stderr 解析（本轮） |
| 生产画像 | 网关 :5096 在线（pid 变化中，本轮只读观察）、3× llama-server、matrix :8110 常驻；`main.inference.llamaUseSplitBackend=true`、`splitWhenUnits=false`、`io.matrix.softPositions=16`、`send128=false`、`httpThreads=4`、`slotCtxTokens=682`、`llamaEmbDim=4096` | `config/phoenix.json` + `Get-Process` 快照 |

---

## 2. 缺口 → 提案映射

| 缺口（来自任务） | 覆盖提案 | 阻断关系 |
|---|---|---|
| (1) rows 到达模型但无质量收益 | **A1**（送达）、**A2**（离线行效用台架）、**A3**（位置/形状矩阵）、**A4**（128→4096 宽度桥）、**A6**（预算一致性） | A2 是 A3/A4 的前置；A1 是 A2→生产的前置 |
| (2) meme hub 主导 0.95 / 仅边际修复 | **A7**（clip-local 原型 + 段级指标 + CI 判据） | 依赖离线缓存（已有），不依赖 A1 |
| (3) `emotion_states.db` 空 | **A5**（append-only 历史 + WAL/busy_timeout）、**A15**（runtime_store 单写者） | A5 独立；A15 防回归 |
| (4) 音频 ASR 黑盒 + 分解器仅原型 | **A12**（第二分解器 + 增益 AMI 门） | 独立（纯 tools） |
| (5) 视频语义分段 PARTIAL | **A13**（长/动态片段协议，T≥32 + 已知边界） | 独立（纯 tools） |
| (6) 网关延迟 / 线程饱和 | **A8**（status 拆分 + httpThreads）、**A14**（prefix-cache/槽复用）、**A15** | A8 用既有 `delock_burst.ps1` 台架；A14 依赖 A8 的度量口径 |
| (7) 构建/测试 ~20–30 min | **A11**（ccache + 分片 + 并行编译等价性证明） | 独立，但会加速 A1/A5/A8 的迭代 |
| 新发现：prompt 3.3 MB 爆发 | **A10**（提示上限 + 审计） | 与 A6 同源，可合并实施 |
| 新发现：outline 与 goal 零重叠 | **A9**（救援或关闭） | 独立（可先离线诊断） |

---

## 3. 提案（按优先级排序）

> 每条固定结构：**做什么 / 为什么（引用我们自己的测量）/ 成本 / 风险 / 最小实验 + 预注册验收 / 预期收益 / 依赖**。
> 判据一律写成"**先写死，再跑**"，并给出**可判死**的方向（负结果也算交付）。

### A1 — 补齐 unit-row 送达链路：路由 + 宽度 + **硬送达门**〔P0，阻断一切质量结论〕

- **做什么**
  1. **路由**：mission 路径在 `unitsPresent` 时走 split（`main.inference.splitWhenUnits=true` 或 `AI_SPLIT_WHEN_UNITS=1`），
     并显式配置被 patched 的 `/phx/generate` 服务端（10 文件 vendor patch 已含 `handle_phx_generate` 的
     `context_units` 消费段，`llama_server_mods/phoenix_vendor_733dd8df.patch:279-383,739`；
     `tools/vendor_patch_verify.ps1` 负责 PASS 校验）。
  2. **送达断言**：每次 mission tick 记录 `payload.unit_soft_positions`、服务端 `context_units_used`、
     `context_units_skipped`、`context_units do not fit` 错误计数；**任一为 0/缺失即判该 rep invalid**（不读质量指标）。
  3. **宽度**（与 A4 协同）：`io.decomp.send128=true` 的**实验臂**（注意：当前无 128→4096 投影，直接把 128 宽行
     送进 `n_embd=4096` 的 hidden 流会被服务端按宽度丢弃——`w4_context_units_design.md:118-120` 的注释已写明
     "需要训练 128→4096 投影器，绝不要每请求 2 MB JSON"）。所以 A1 的正式臂必须是 **A4 的投影器**或
     **矩阵行（4096）**；`send128` 只作为**对照臂**证明"宽度不匹配时确实无效"。
- **为什么**：§0.1 的 70/70 文本路径 + `send128=false` 丢弃规则 + `inference_unit_pipeline.hpp:418-429` 注释。
  当前**没有任何一次生产配置下的质量实验真正变更了模型输入**；因此 `STATE` 待办 #2 的"内容/放置怎么改"缺少前提。
- **成本**：配置 2 键 + 1 个 patched server 进程（4.9 GB mmap、独立 :8101，勿用生产 8082）；
  0 产品代码（若只走矩阵行）；若走文本行则需 A4 的投影器（1 个 128×4096 矩阵，524,288 参数，CPU 训练分钟级）。
  A/B 成本沿用既有台架：`build/tmp/memetic_ab_run_v2.ps1`，3 reps × 2 臂 × ~17 min ≈ **102 min**。
- **风险**
  - 静默回退：`isUnsafeGenerateFallback()`（`llama_split_backend_client.cpp:652-659`）不含预算错误 →
    "服务端拒收 → 文本回退"会伪装成"已送达"。**必须用 `context_units_used` 而不是"没有报错"做判据**。
  - 预算哨兵 0 = 不限制（§0.3）：长 prompt 时 16 位置照发 → 服务端 500 → 回退。A1 必须同时记录该错误计数。
  - 与 window 5（`httpThreads` + `splitWhenUnits`）**同批上线会混淆变量**：建议 window 5 只做 `httpThreads`，
    A1 单独成窗（"一次一个变量"是 `operating_rules.md` §4 的要求）。
- **最小实验（预注册）**
  - 2 臂 × 8 mission × 3 reps（n=24 配对）；**变量只有"rows 是否真的被服务端消费"**，其余（profile、prompt、
    温度、mission 集、顺序）固定；每 rep 记录 `unit_soft_positions`/`context_units_used` 直方图。
  - **机制门（必须先过）**：ON 臂 `context_units_used ≥ 8` 的 tick 占比 **≥90%**，且 `context_units_used` 中位数 ≥8，
    且 `context_units do not fit` 错误 ≤1%。
  - **质量判据（门后才有资格读）**：`rubric Δ(ON−OFF) ≥ +0.83`（n=24 MDE）**且** bootstrap 95% CI 下界 > 0，
    或 `chars Δ ≥ +1,508` 且 CI 下界 > 0；符号检验 **≥18/24 同向**（双侧 p≈.023；17/24 只有 p≈.064）。
  - **判死方向**：机制门过、质量判据不过 → **"rows 内容无效"成为可交付的负结论**，
    届时 A2/A3/A4 全部暂停，把资源转向 A5/A7/A8；**不允许**再以"再多跑几 rep"续命。
- **预期收益**：把缺口 (1) 从"不可测"变成"可判死"；同时给出第一份"送达率/位置数"生产直方图，
  A3/A4 的实验才有分母。
- **依赖**：patched server（vendor patch，已 PASS 记录）；A2（建议先跑 A2，确认 rows **有能力**改变答案，再花 102 min 跑 A1）。

### A2 — 离线"行效用台架"（row-utility rig）：**不改网关、不重建**，先证明行是否携带信号〔P0〕

- **做什么**：写 `tools/unit_row_rig.py`（纯 CPU），直接对 patched `/phx/generate` 发 4 种 payload，
  在**已知答案**的小题库上量正确率：
  - 臂 0 `no-units`；臂 1 `gold-rows`（与该题证据块对应的 4096 行）；臂 2 `shuffled-rows`（同行、跨题打乱）；
    臂 3 `zero-rows`（同形状零向量）。
  - 温度 0（可复现），同一 prompt 模板，200 题（可从本地语料构造：给 4 KB 文档 + 1 个事实性问题 + 4 选 1）。
- **为什么**：现在唯一的因果证据是一条 n=1 的对照对（"Paris" vs "Eiffel"，`w4_units_control_pair_2026-11-21.json`），
  且**无 ground truth**——无法区分"rows 改变了输出"与"rows 改善了输出"。而 `w4_units_proof` 已证明
  该路径能跑（16 位置、`pack_prompt=true`），所以**台架成本极低**。文献侧：位置/上下文大小会显著改变利用率
  （[Lost in the Middle, arXiv:2307.03172](https://arxiv.org/abs/2307.03172)；
  [Lost in the Evidence?, arXiv:2605.27105](https://arxiv.org/abs/2605.27105)，`paper_library.json` 内为
  `retrieval_memory` 域），因此**"有没有效"必须与"放哪里"分开测**——台架正是做这两个因子的共同底座。
- **成本**：1 个新工具（~250 行 Python）+ 1 个 200 题 jsonl（构造脚本再 ~100 行）；
  推理 200 题 × 4 臂 ≈ 800 次 16–32 token 生成，8B CPU/GPU 混合下 **20–40 min**；0 构建、0 产品改动。
- **风险**：patched server 需独立端口（:8101）与独立 `--ctx-size`（**建议 ≥2048 单槽**，避免 A6 的 682 截断混淆）；
  题库若与训练语料重叠会虚高——**题目必须自造且不进入任何 runtime_store 语料**（写明在 JSON 里）。
- **最小实验（预注册）**
  - 主判据：`acc(gold) − acc(shuffled) ≥ +10 pp`，95% Newcombe CI 下界 > 0（n=200，4 选 1 chance 25%）。
  - 卫生判据：`acc(zero) − acc(no-units) ∈ [−5, +5] pp`（零向量不应"帮忙"）；`acc(shuffled) − acc(no-units) ∈ [−10, +10] pp`
    （打乱不应系统性更差，否则说明位置/形状本身在干扰）。
  - **判死方向**：若 gold−shuffled < +10 pp，则**"行内容携带可用信号"在本实现下不成立**，
    A3（位置扫描）与 A4（宽度桥）降级为"仅在台架先行通过后才做"。
- **预期收益**：用 **<1 小时 CPU** 决定"要不要为 rows 花 100 分钟 A/B + 数天代码"。这是本 backlog 里
  **性价比最高的一条**：它把 §0.1 的"未测"变成"当天可测"。
- **依赖**：patched server 可用（已有 `w4_*` 证明脚本）；无需 A1。

### A3 — 位置/形状矩阵：prepend vs append-before-tip vs 文本交织 vs K∈{4,8,16,64}

- **做什么**：在 A2 台架上加"放置"因子：
  (a) 现状：行**前置**在所有文本之前（`w4_context_units_design.md:64-97` 的合并顺序 `units + prompt_hidden`）；
  (b) 行**后置**到 causal tail 之前（紧贴生成位置）；(c) 行转成**文本交织**（RAG 式，作为对照的上界）；
  (d) 池化位置数 K 扫描 4/8/16/64（当前 `io.matrix.softPositions=16`）。
- **为什么**：`STATE` 待办 #2 明确问"rows 的内容/放置怎么改"。已有机制约束：**16 个位置对 682 token 槽是 2.3%**，
  且前置意味着它们离 next-token tip 有 2.5–8.5 KB 文本（`§1` 的 prompt 分布）——正是
  "lost in the middle" 描述的结构（[arXiv:2307.03172](https://arxiv.org/abs/2307.03172)、
  [arXiv:2605.27105](https://arxiv.org/abs/2605.27105)）。同时 LNN 评估显示**短上下文下 persistence 已是最强基线**
  （identity 0.00095 vs LTC 0.165），说明"多加一点信息"不会自动变好，**位置/形状可能比内容更决定成败**。
- **成本**：工具侧 ~150 行（复用 A2 的发送/计分函数）；CPU：4 位置 × 4 K ≈ 16 臂 × 200 题 ≈ 3,200 次生成，
  **2–4 h**（可分片、可中断）；产品侧 0 改动（b/c 需要 patched server 支持一个 `unit_position` 参数——
  若不想动 vendor patch，则 (b) 只在 rig 里用"把行放在 content 之后"的等价 payload 模拟）。
- **风险**：位置效应可能与**具体模型**强绑定（8B Q4_K_M），结论不可外推到其它模型 → 文档必须写明"仅对本模型"；
  (c) 文本交织会**增加 token 数**，与 K 扫描混淆 → 必须固定总 token 预算做对照。
- **最小实验（预注册）**：同一 A2 题库与臂定义，主判据 **最佳放置 − prepend ≥ +10 pp**（CI 下界 >0），
  并且最佳放置的 token 成本 ≤ prepend 的 1.5×（否则"靠更多 token 赢"没有意义）。
  **判死方向**：若所有放置都在 ±10 pp 内，则位置不是主因 → 回到内容（A4）或接受"文本路径已足够"的负结论。
- **预期收益**：直接回答 `STATE` 待办 #2；若后置胜出，产品改动是**1 个合并顺序 + 1 个配置**（最小 seam）。
- **依赖**：A2 完成（同一 rig）。

### A4 — 128→4096 宽度桥（A4 meme 行 → hidden 流）

- **做什么**：离线训练一个线性（或两层小 MLP）投影 `P: R^128 → R^4096`，把 `memeSetToUnitQuery` 的 128 维行
  变成可进 hidden 流的 4096 维行；训练数据 = 已有的 **paired**（live128 视图, 4096 矩阵帧均值）：
  `build/tmp/video_meme_seg/live128_T16.npz`（120 clips×16 帧）+ `build/tmp/video_meme_seg/matrix_T8_40/l2_shard_0.npz`
  （40 clips×8 帧×4096）。落地形态：**服务端启动矩阵**（`PHX_UNIT_PROJ_PATH`，`n_embd × 128`）或网关侧投影，
  **绝不**走"每请求 2 MB JSON"（`w4_context_units_design.md:118-120`）。
- **为什么**：§0.1 的代码事实——128 维行**今天恒被丢弃**，而文本 mission 唯一的行来源就是 128 维 memeSet
  （`meme_producer.cpp` → `memeSetToUnitQuery(…,128)`）。10 条 `[io-decomp] unit-rows from memeSet n=3 dim=128`
  在生产里刷屏却**全部作废**，这是纯浪费。`io_signal_matrix_design.md:169-173` 也把"矩阵/投影"定为 IO 的正确形态。
- **成本**：参数 128×4096 = **524,288**（3.1 MB fp32，可半精度）；训练 CPU 分钟级（闭式 ridge）；
  产品侧 1 个头文件 + 1 个加载点（gated）；推理成本 = 每行 52 万 MAC，16 行 ≈ 8.4 MFLOP/tick（可忽略）。
- **风险**：**投影可能学成均值**（128 视图本身是 4096 的池化，反向映射欠定）→ 必须用 held-out clip 与
  "投影后行 vs 原始 4096 行"的下游差距设上限；不要把"能跑"当"有用"。
- **最小实验（预注册）**：在 A2 rig 上：臂 `proj-rows`（128→4096 投影片）vs `gold-4096` vs `shuffled`。
  判据：`acc(proj) ≥ acc(gold-4096) − 5 pp` **且** `acc(proj) − acc(shuffled) ≥ +10 pp`；
  另报 `cos(mean(P·x), mean(4096)) ≥ 0.90`（形状保真，不作主判据）。
  **判死方向**：proj 与 shuffled 无差异 → 128 维视图不含可投影回 4096 的信息 → 文本 mission 的 rows 线**关闭**，
  只保留矩阵（图像/视频）行路径。
- **预期收益**：让"文本任务的模因表示"第一次真正进入模型；否则 A1 在文本任务上永远是 5096 端空转。
- **依赖**：A2（rig）；A1（生产验证）。

### A5 — 情绪时间序列：修锁 + append-only 历史 + 预注册评估〔缺口 3〕

- **做什么**（两步，第一步即可解锁数据）
  1. **写入修复**：`emotion_system.cpp` 的 `Impl::open()` 加 `PRAGMA journal_mode=WAL`（或 `busy_timeout=5000`）
     + 建表失败后 **1 次重试**（退避 200 ms）+ 单写者（见 A15）；错误不再只打 stderr，计入可观测计数器。
  2. **schema 扩展**：新增 `emotion_history(session_id, turn_number, ts_ms, valence, arousal, dominance,
     trust, joy, fear, anger, surprise, pressure, mission_id)`（**append-only**，每 turn 一行，索引 `(session_id, ts_ms)`）；
     保留 `emotion_states` 作为"最新快照"（向后兼容，零迁移风险）。
- **为什么**：§0.2 的双缺陷（`database is locked` + snapshot schema）；`tools/emotion_db_probe.py` 的
  `verdict=EMPTY`、124.9 天未写、无 history 表。`lnn_fit_evaluation.md:114-116` 把 (b) 判为
  `NEEDS-MORE-DATA`——只有先有轨迹，才可能对"情绪调节是否有用"作任何声明。`STATE` 待办 #6 也把它列为待补轨迹
  （"0.5–2k 数据、保广度"）。
- **成本**：1 个 .cpp（~120 行 diff）+ 1 个 schema 常量 + 3 个 config 键；存储：每 turn ~120 B，
  8 mission × 3 h ≈ 数万行 < 10 MB；CPU 可忽略（单插入）。
- **风险**：WAL 会在 runtime_store 产生 `-wal/-shm` 文件（需纳入清理/备份策略）；
  前端子进程与网关**同时**写同一库仍需 A15 的单写者约束，否则只是把"锁失败"变成"WAL 增长"。
- **最小实验（预注册）**
  - **数据门**：3 h 单实例（8 mission + 100 条 chat）后——建表**首次尝试即成功**（`database is locked` 计数 **=0**）、
    `emotion_history` 行数 **≥500**、每 session **≥100 点**、每 session 至少一个维度的**方差 > 0**（不是常量）。
  - **广度门**（`STATE` 要求"保广度"）：≥200 个 session、每个 ≥5 turn，覆盖 ≥3 类任务（chat/mission/study）。
  - **评估（门后）**：用轨迹预测 mission 压力/结果——held-out 会话上 **AUC ≥ 0.65**（chance 0.5，
    95% bootstrap CI 下界 > 0.55）；否则"情绪信号对任务结果无预测力"作为负结论记录。
  - **判死方向**：数据门过、AUC 不过 → 情绪层降级为"内部调节参数"，不再作为评估对象。
- **预期收益**：解锁 `lnn_fit_evaluation.md` (b) 的 `NEEDS-MORE-DATA`；给 A8/A14 的延迟实验提供"情绪调节是否值得"
  的副产品；让"情绪科学化"第一次有可复算证据。
- **依赖**：A15（单写者）建议同批；不需要 A1。

### A6 — 提示预算 ↔ 槽预算一致性（682 token vs 2.5–8.5 KB prompt）

- **做什么**：①把"预算 0 = 无限制"的哨兵歧义改成显式的 `hasRoom` 三元状态
  （`inference_unit_pipeline.hpp:431-435` + `llama_split_backend_client.cpp:882-884,904`）；
  ②在网关侧记录每次调用的 `prompt_tokens_est`、`slot_ctx`、`unit_positions`、`dropped_units`，
  并与服务端 `n_ctx_slot` 对账；③当 `prompt_tokens + units + gen > slot` 时**按优先级裁剪**（先裁 units、
  再裁 graphContext），并显式打 `[budget] trim=units n=…`，**不允许**静默交给服务端 500。
- **为什么**：§0.3 的三件事（p95 prompt 4.2× 槽容量、预算 0 语义歧义、服务端拒收后静默回退）。
  这直接影响缺口 (1)：**即使 rows 送达，长 prompt 也会因预算被拒**；也影响缺口 (6)：重试/回退会放大延迟。
- **成本**：2 个文件（`inference_unit_pipeline.hpp`、`llama_split_backend_client.cpp`）约 80 行；
  1 个日志字段；无新参数；CPU 可忽略。
- **风险**：裁剪策略会改变生成结果 → 必须 gated（`io.budget.trim=v1`，默认 legacy）并做字节级 A/B；
  另外 `--parallel 3` 的 682/slot 是**部署参数**，若未来提高 ctx，判据要按比例缩放。
- **最小实验（预注册）**：隔离 :5102，8 mission × 15 min × 2 臂（legacy / v1）。
  判据：`[budget] trim` 出现时 100% 有对应日志字段；`context_units do not fit` 错误 **=0**；
  mission tick p95 不劣化 >5%；rubric Δ ≥ −0.3（不显著变差）。**判死方向**：若裁剪后 rubric 明显变差（< −0.83），
  说明"提示本身已超槽"是当前质量的真实上限 → 应改为**扩大槽**（部署决策），而不是继续裁。
- **预期收益**：让"提示是否被截断"成为可观测事实；这条判据会成为 A1/A3 的**共同卫生门**。
- **依赖**：与 A8 共享度量口径（tick p95）。

### A7 — hub 主导率：clip-local 原型 + **段级**指标 + CI 下界判据〔缺口 2〕

- **做什么**：在 `tools/video_representation_probe.py` 加两个新变体（仍纯离线）：
  1. **clip-local 原型**（`representation_variants_results.md:152-156` 的"下一步假设 1"）：先对每 clip 粗分段
     （复用 `js_p75`），再**每段拟合一个原型**，帧分配到段内原型；不改变全局 K。
  2. **段级指标**（同文"下一步假设 2"）：在段上（而非帧上）计算 top-1 主导率 / 覆盖率 / distinct，
     因为设计目标是"一帧多模因"（`io_decomposition_design.md:55-67`），帧级 top-1 集中度本身可能是**错误的度量**。
- **为什么**：C（K=256,τ=0.05）只是**点估计**过关：bootstrap CI 相对降幅 **[18.0%, 27.4%]，下界 < 20%**；
  只有 57.5% clip 下降；段内 Jaccard 0.994 / G 0.027 **无改善**（`representation_variants_results.md:85-97`）。
  A 变体（去静态分量）能降 49–56%，但 B/I 掉 34–38%——所以"去静态"与"保边界"必须同时满足，
  而 clip-local 原型正是唯一还没试过的、可能同时满足的形态。文献：hub 现象与其校正在
  [Radovanović et al., JMLR 2010](https://www.jmlr.org/papers/v11/radovanovic10a.html)；
  变点用 [PELT, Killick 2012](https://doi.org/10.1080/01621459.2012.737745)（`gnn_to_multimodal_port.md` P3 已复核）。
- **成本**：工具 +~200 行；CPU：120 clips × 16 帧离线，**~10–20 min**；产品侧 0 改动（只在通过后才提 pilot）。
- **风险**：clip-local 原型会**降低跨 clip 可比性**（每个 clip 自己的原型），可能让"跨任务 Jaccard"这类指标失去意义 →
  必须同时报**跨 clip** 与**段内**两组指标，不允许只报好看的那组；
  另外小样本（120 clips）上"段级"单元数只有 ~4.8×120 ≈ 576 个，bootstrap 要按 clip 重采样。
- **最小实验（预注册）**：两份数据——**发现集 120 clips** + **留出集 60 clips**（同 HMDB 不同片段）。
  判据（**两份都要过**）：per-clip top-1 主导率降幅 ≥20% **且** bootstrap 95% CI 下界 ≥20%
  **且** B/I 比 ≥0.9 **且** 段级 distinct-top1 ≥ baseline。
  **判死方向**：任一份 CI 下界 <20% → 判定"表示层修不动 hub"，把 hub 归因转向内容/图侧（A9 的 seed 选择）。
- **预期收益**：把缺口 (2) 从"边际通过、不可采信"变成"稳健通过或明确关闭"；避免把 20% 的偶然点估计
  带进 window 5 的 pilot（`representation_variants_results.md:132-138` 的晋级条件本身也要求 ≥2/3 reps）。
- **依赖**：无（离线缓存已在）；`build/tmp/video_meme_seg/live128_T16.npz` 可复算。

### A8 — 网关延迟：`/api/mission/status` 拆分 + `httpThreads` 4→8〔缺口 6〕

- **做什么**：①新增 `GET /api/mission/summary`（计数 + 最近 N 条 + ETag），把 3.3 MB 全量 dump 留给取证；
  ②`frontend_server.httpThreads` 4→8；③把 status 的"快照在锁内、序列化在锁外"口径固化为契约
  （已被 `a8b764c` 做了一半，需覆盖 summary 路径）。
- **为什么**：`delock_and_separation.md:59` 记录 `mu_` 持锁 ≈**704 ms**（3.3 MB payload）且 4 HTTP 线程 + 8 个 deliberator
  在等；`crash_research_state_lock.md:136-150` 记录 mission tick **p50 29.18 s / p95 64.97 s**（生产 1542 ticks 基线）、
  加压下 41.83/76.58 s；`llama-slot-busy` 11.7/1000；`delock_and_separation.md:71-75` 明确指出
  **修 manager 锁不会消除细粒度锁的排队**——所以 status 体量与线程数是两个独立因子。
- **成本**：1 个路由（`main_hub_parts/116_section_tail.inc`，~80 行复用现有 snapshot）+ 1 个 config 值；
  前端 `MissionPanel.js` 轮询切到 summary（1 个 fetch URL + 字段兼容）；风险面主要在 UI。
- **风险**：`httpThreads` 提高会**放大**其它锁的竞争（delock 文档的结论）→ 必须与细锁改造分开测，
  否则"更快"可能只是把 convoy 换了个位置；前端若改坏，任务模式的可观测性下降（production 不能靠 UI 验证）。
- **最小实验（预注册）**：复用 `build/tmp/delock_burst.ps1`（隔离 :5102、8 mission、6 个 status 轰炸线程、15 min/臂）。
  判据：`summary` p95 **≤50 ms**、全量 status p95 不劣化、mission tick p95 **≤0.95× 基线**、HTTP 5xx **=0**、
  RSS 增长 ≤10%。
  **判死方向**：tick p95 无改善（<5%）→ 说明 status 不是主因，把预算转向 A14（prefix cache）与槽仲裁。
- **预期收益**：一次改动同时降低 UI 侧 convoy 与 CPU 峰值（3.3 MB JSON 序列化是 HTTP 路径上最大的分配突发）。
- **依赖**：A6（共享 tick p95 口径）；A5 可选（同一批观测）。

### A9 — GNN outline：**与 goal 零重叠**，救援或关闭

- **做什么**：①离线诊断 `buildMissionOutline(goal)`：给定 24 个真实 goal，导出 12 个节点 + `getMemeWords`，
  计算与 goal 的词重叠/覆盖率；②若确实无关，改 seed 选择（degree/边权和 + `wsum/(1+degree)` hub damping，
  已有公式 `116_section_tail.inc:8421-8434`）+ 关键词过滤；③若改不动，**默认关闭**
  （`mission.outlineEnabled=false`），省下每次 mission 提示的 12 项噪声。
- **为什么**：正式 3-rep 统计里 `outline_items` Δ=0（两臂都 12 项）且 **`outline_overlap` 两臂均为 0.0**
  （`memetic_ab_formal_stats_2026-11-21.json`）——outline 被注入 prompt 却没有一个字与目标相关。
  这同时解释了 `memetic_ab_eval.md:126` 的"outline goal overlap 0.0"。
  `gnn_to_multimodal_port.md:141-142` 已把 GraphRAG/TextRank 划为 **OUTLINE-ONLY**（可移植），
  但前提是"能选中相关节点"——当前证据是它选不中。
- **成本**：离线诊断 1 个脚本（~120 行，读 `exportSnapshot` 或 `GET /api/gnn/outline`），**<10 min CPU**；
  代码改动（若救援）~40 行；关闭则 1 个 config 值。
- **风险**：《`STATE`》把 outline 当作已完成能力，关闭需 Lead 决策；救援失败时"关闭"必须写进文档
  （否则下次又会被当成已交付）。
- **最小实验（预注册）**：24 个 goal（8 mission 的真实 goal + 16 个留出）上：
  平均 goal 词覆盖 **≥0.30**、outline 关键词覆盖率 **≥0.50**、且 12 项中 ≥8 项与 goal 有直接词/模因关联。
  **判死方向**：不达标 → **关闭为默认**，并记录"outline 需要先修图侧 seed 质量"。
- **预期收益**：要么救回一个"每个 tick 都在花 token"的功能，要么止住噪声；两者都是净收益。
- **依赖**：无（可完全离线）。

### A10 — 提示上限与"3.3 MB 爆发"审计

- **做什么**：①定位离群 prompt 的来源（本轮定位到两次：3,326,256 / 2,563,326 chars，其余 p50 2,570）；
  ②加**硬上限**（`main.inference.maxPromptChars`，建议 65,536）并在超限时**截断 + 打点**（`[prompt] capped from=… to=…`）；
  ③把 `prompt_chars` 分布写进 status/日志，使"提示膨胀"成为可观测指标。
- **为什么**：§0.3；3.3 MB ≈ 4.9k token/char 比例下远超任何槽；这类请求要么被服务端截断（质量静默劣化），
  要么直接失败重试（放大延迟）。p95=8,515 已 4.2× 槽容量，说明**不是个例**。
- **成本**：1 个文件（提示装配 seam，估计在 `111_class_gatewayserver.inc` 的 deliberator prompt 组装）
  + 1 个 config；CPU 0。
- **风险**：截断可能切掉"回复契约"导致解析失败 → 必须**优先保留尾部契约**（tail-preserving），并加单测；
  截断上限若设太小会伤长任务（应 ≥ 现有 p95 的 3×）。
- **最小实验（预注册）**：3 h 运行（8 mission）判据：>64 KiB 的 prompt **=0**；p95 `prompt_chars ≤ 8 KiB`；
  `[parse-fail]` 计数不升；rubric Δ ≥ −0.3。
  **判死方向**：若 rubric 明显下降 → 上限过紧，按"保留尾部契约 + 只裁 graphContext"调整后重测。
- **预期收益**：消除最贵的单次请求（3.3 MB ≈ 1,300× 中位数）；直接改善缺口 (6) 的长尾延迟。
- **依赖**：与 A6 同源，建议合并为一次"提示卫生"改动。

### A11 — 构建/测试墙钟：ccache + 4 分片 + **并行编译等价性证明**〔缺口 7〕

- **做什么**：①把 ccache 接进**侧车**构建（`build\tmp\compile_next.bat` 的环境，不改 `compile.bat`），
  `CCACHE_DIR` 按"编译器版本+关键 flags 的 hash"分桶避免污染；②gtest 固定 **4 分片**（实测最优 2.85×）；
  ③**完成**并行编译的等价性证明：`build_parallel.ps1` 的 baseline 目前 `exit=1`，必须产出可执行文件并比对
  与侧车 exe 的 sha（允许 build-id/时间戳差异，需给出规范化方法）。
- **为什么**：实测 ccache 热命中 **0.15 s vs 21.4 s**（143×）/ **0.44 s vs 98.0 s**（223×）；
  冷缓存略慢（19.5/108.4 s，可接受）；**PCH 反而更慢**（26.1 vs 21.4 s）→ 不要上 PCH。
  分片已有等价证明：4 分片 20.62→7.24 s（**2.85×**，`equivalent=true`），8 分片 2.43×，16 分片 2.18×
  （`build/tmp/speedup/gtest_shards_20261121_213343/shard_proof.json`）。
  但 `STATE` §3 表里的"并行对象构建实测中"**尚未证明**（两个 baseline summary 都是 `exit:1, out_size:0`）。
- **成本**：tools 2 个脚本（已有）+ 1 个 ccache 目录（3 GB 上限）；0 产品代码；风险：缓存污染 / 陈旧对象。
- **风险**：ccache 命中会掩盖"头文件改动未生效"——必须**同时**校验产物 mtime/sha（`STATE` §6 已有教训：
  "曾两次 SUCCESS 但陈旧二进制"）；缓存必须可一键清空（`-ClearCache`）。
- **最小实验（预注册）**：同一工作树连续 3 次侧车构建：
  判据：**热构建墙钟 ≤0.5× 冷构建**；产物 sha 与冷构建**逐字节一致**（或差异仅在可规范化字段内）；
  gtest 全量（非 268 子集）4 分片 `equivalent=true` 且墙钟 ≤0.5×；单次失败率 0/3。
  **判死方向**：若 sha 不一致且无法规范化 → 缓存/并行只能用于"快速失败检测"，不能作为交付构建。
- **预期收益**：把 20–30 min/次的迭代成本压到 ~5–10 min，**A1/A5/A6/A8 的实验轮次翻倍**；
  这是所有其它提案的"利率"。
- **依赖**：无。

### A12 — 音频：第二个分解器 + §4.4 增益 AMI 门〔缺口 4〕

- **做什么**：在 `tools/audio_decomp_prototype.py` 上加**第二个**专用分解器（建议 prosody/speaker，其次 emotion），
  与既有 environment-sound 分解器**同时**输出到同一模因空间（union + partition-of-unity + isotope credit，
  `io_decomposition_design.md:112-148`），并自动跑 §4.4 的四条增益判定。
- **为什么**：`audio_signal_matrix.md` §A.7 明说"只 prototyped 1 个分解器（environment-sound）"，
  而 `io_decomposition_design.md:182-190` 实测**每模态可命名独立通道 2–3**（音频 2 + 环境 1）、
  多通道并发率音频 10%——**设计目标 ≥3 个分解器，目前只有 1 个**。
  §4.4 的四条门（独立增益 AMI、可命名、并发贡献、熵贡献）是已预注册的、可直接执行的判据。
- **成本**：工具 +~300 行；数据本地已有（FSC 686 条、MUSAN 2,037 条 / 11.73 GB）；CPU **~1–5 min/分解器**
  （原型全流程 65.8 s）；0 产品改动。
- **风险**：新分解器可能与 environment 通道**高度相关**（AMI 过不了独立性）→ 这正是门要拦的；
  ASR 仍是黑盒（WER 7.5% on FSC clean），不要试图把 ASR 拉进 4096 空间（`audio_signal_matrix.md:19-24` 的架构决定）。
- **最小实验（预注册）**：四条**全部**满足才算通过——①与现有各通道 AMI 低于置换零分布 95 分位；
  ②与至少一个外部标签轴 AMI 显著（p<0.05）；③加入后 `multi≥2` 比例显著上升（二项检验 p<0.05）；
  ④`H(X|E_new ∪ E_old)` 下降 ≥5% 且表示熵不降 >2%。
  **判死方向**：不满足任一条 → **不进产线**（`io_decomposition_design.md:194-201` 的"宁少勿滥"）。
- **预期收益**：把缺口 (4) 从"仅原型"推进到"有门可过的第二个通道"；为视频/音频统一模因集（L4）打底。
- **依赖**：无（纯离线）。

### A13 — 视频语义分段：长/动态片段协议（T≥32 + 已知边界）〔缺口 5〕

- **做什么**：构造**长而动态**的评测集：①把 HMDB 片段**拼接**成 T=32/64 的序列，在拼接点植入**已知边界**
  （3 边界/clip，人工可核）；②若本地有真实长视频（需先看 `runtime_store/datasets`），优先用真实场景切换。
  在两种表示上重跑：live128（0.03 s/帧）与 4096 矩阵（1.73–3.4 s/帧，需抽样）。
- **为什么**：`video_meme_segmentation.md` 的 verdict 是 **PARTIAL PASS**：4/5 判据过，**G=0.023 vs 阈值 +0.10 FAIL**；
  且 88.7% 帧间转移 JS<1e-3、T=4/T=8 时 4096 与 128 **都退化到 1–1.4 段**（`§3.2b`）。
  文档自己把失败归因于"2 秒 clip 内状态近乎静止"（`§5.6`）——**这是可检验的归因**，不是借口：
  若在 T≥32 且含真实切换的片段上 G 仍 ≤0，则"分段"应被明确定位为**压缩/状态工具**而非预测器。
- **成本**：工具 +~150 行（拼接 + 边界注入 + 召回/精确率）；CPU：拼接与 live128 提取 **~10 min**；
  4096 提取 32 帧 × 60 clips ≈ 1,920 帧 × 1.7–3.4 s ≈ **1–2 h**（可分片、可夜间跑）。
- **风险**：拼接片段的"边界"是**人工语义**（动作 A→B），与真实视频的场景/语义切换不完全同构 →
  结论限定在"可测意义变化"；4096 与 128 的对比仍受采样率与帧数影响。
- **最小实验（预注册）**：60 clips（48 训练/调参 + 12 留出），判据：边界 recall **≥0.70**、precision **≥0.60**、
  B/I **≥2.0**、**G ≥ +0.10**（就是失败的那条），全部在**留出集**上报。
  **判死方向**：G 仍 <0 → 正式记录"分段=状态压缩工具，不是预测增益来源"，**停止**再为 G 调参。
- **预期收益**：给缺口 (5) 一个终局判定（而不是继续用短片段得到 0 边界）；若 G 过，则 L2/L3（世界模型）
  才值得投入。
- **依赖**：无（缓存与 HMDB 6766 clips 已在本地）。

### A14 — prefix-cache / 槽复用：把"命中率"当保留策略来测〔缺口 6〕

- **做什么**：①量化现状：mission tick 的 prefix-cache 命中率（网关已有 `[prefix-cache]` 日志）、
  `n_parallel`/`id_slot` 实际使用、`cache_prompt` 是否在 split 路径生效；②按
  [A Hit Rate Is a Retention Policy](https://zenodo.org/records/23519028/files/a-hit-rate-is-a-retention-policy.pdf)
  （`paper_library.json` id `prefix-cache-retention-2025`）与 UniCache（同库 id `unicache-2025`）的
  保留/驱逐视角，评估"静态前缀前置"（`mission_layer §5.8`）的真实命中率与失效原因
  （同域另一条：UniCache，`paper_library.json` id `unicache-2025`，统一异构负载的前缀缓存驱逐）。
- **为什么**：`delock_and_separation.md:69` 指出 `std::cout << std::endl` 每 tick 一条、8 线程争用；
  更关键的是 tick p50 29–42 s 里 prefill 占多大比例**没有数据**。`STATE` 待办 #1 已把"最后一层矩阵保留 =
  llama-server slot KV 前缀缓存"当作设计前提，但**没有命中率证据**——这正是"可测但未测"的典型。
- **成本**：只读日志解析工具（~120 行）+ 1 次 15 min 隔离运行；0 产品改动（若需 `id_slot` 透传，
  则 `llama_split_backend_client.cpp` 已有 `applyGenerateInferenceOptions` 透传键，可能只是未生效）。
- **风险**：命中率提升若靠"更长的静态前缀"，会把**动态内容挤到尾部**（与 A3 的位置结论耦合）→
  必须与 A3 的放置实验**共享** prompt 结构假设；另 split 路径历史上 `cache_prompt/id_slot` 被忽略
  （`v8.3` 遗留项），别假设它已生效。
- **最小实验（预注册）**：15 min × 8 mission 隔离跑，判据：mission tick 的 prefix 命中率 **≥60%**；
  命中时 tick 的 prefill 时间 **≤50%** 未命中时；且 **temp=0 下同 prompt 同 rows 输出 sha 相同**
  （证明缓存复用没有串上下文）。**判死方向**：命中率 <30% → 说明前缀在每 tick 都被改写，
  应先修"稳定前缀契约"（A10/A6 的副产品），而不是调缓存。
- **预期收益**：这是缺口 (6) 里最可能"零代码"拿到 20–40% 延迟改善的路径；也为 A1 的 tick 预算腾空间。
- **依赖**：A8（同一台架）、A6（预算口径）。

### A15 — `runtime_store` 单写者 + WAL/busy_timeout 基线（防"锁失败"复发）

- **做什么**：①定义**写者矩阵**（网关 / 前端子进程 / 稳定性 sidecar / matrix service / training harness），
  每个 SQLite 库指定**唯一写者**或强制 `WAL + busy_timeout=5000 + 1 次重试`；
  ②加轻量探针：每秒采样 `-wal` 大小、`SQLITE_BUSY` 计数、`database is locked` 日志计数；③把这三项写进 soak 摘要。
- **为什么**：`emotion_states.db` 的 `database is locked` 只是**症状**；同一台机上还有
  `runtime_debug.log` 的外部持有者截断回退（`window4_2026-11-21.md:66-68`）、
  `loggerCXX` 全局锁（`delock_and_separation.md:66`）、matrix service 的常驻 WS。
  `operating_rules.md` §4 要求"中等时长 + 结构化证据"——锁竞争必须成为证据的一部分，否则
  A5 修好之后仍会被别的写者打断。
- **成本**：配置/初始化处若干（每库 3 行 PRAGMA）；1 个探针脚本；0 业务逻辑改动；CPU 可忽略。
- **风险**：`journal_mode=WAL` 是**持久化**属性（写进库文件），回退需要显式 `DELETE` 模式；
  某些共享目录（exFAT/USB）不支持 WAL → 必须探测文件系统并回退。**不要**在 running 生产库上切模式，
  只在新建/隔离实例上验证。
- **最小实验（预注册）**：3 h 隔离 soak + 生产只读采样。判据：`database is locked` **=0**；
  `SQLITE_BUSY` 重试成功率 100%；每个库写入成功率 ≥99.9%；`-wal` 峰值 <64 MB 且能 checkpoint 回 0。
  **判死方向**：WAL 不可用（文件系统限制）→ 退回"单写者进程 + 队列"，并把该决策写进部署文档。
- **预期收益**：让"数据空白"类问题**不再复发**；A5 的数据门才有稳定底座。
- **依赖**：A5（同一批库）。

---

## 4. 依赖图与三个波次

```
                   ┌─────────────── A11 (构建/测试提速) ──────────────┐  ← 利率：先做，后面所有实验变便宜
                   │                                                  │
A2 (rig) ──► A3 (位置)                                             │
   │  └────► A4 (128→4096) ──► A1 (送达+硬门) ──► [生产 A/B]        │
   │                                ▲                               │
   └────────── A6 (预算一致性) ─────┘                               │
                                                                    │
A5 (情绪轨迹) ──► A15 (单写者/WAL)                                   │
A7 (hub)   A9 (outline)   A12 (音频)   A13 (视频)   ← 纯离线，可与上面并行
A8 (status/httpThreads) ──► A14 (prefix cache) ──► A10 (prompt 上限)
```

**波次 1（1–2 天，纯 tools、零产品风险，先拿"能不能"的答案）**
1. **A2**（行效用台架，<1 h CPU）→ 决定 rows 是否有信号；
2. **A11**（ccache + 4 分片，半天）→ 后续每轮省 15 min；
3. **A5 第 1 步 + A15**（情绪库写入修复 + 单写者/WAL 探针）→ 解锁缺口 (3)；
4. **A9 离线诊断**（outline 救援或关闭，<10 min）；
5. **A7 两份数据集**（hub 稳健性，~20 min）。

**波次 2（3–5 天，一次一个变量、每窗一次重启，按 `operating_rules.md` §4）**
6. **A3**（位置矩阵，rig）→ 若胜出，得到"1 个合并顺序"的产品改动；
7. **A1 + A4**（宽度桥 + 送达硬门）→ **第一次真正的 rows 质量 A/B**（102 min）；
8. **A6 + A10**（提示卫生）→ 与 A1 同一窗口的卫生门；
9. **A8 + A14**（延迟：status 拆分 + 缓存命中）→ 用 `delock_burst.ps1` 台架。

**波次 3（并行长线，不阻塞发布）**
10. **A12**（第二音频分解器，门控）、**A13**（长片段协议，1–2 h 夜间）；
11. **A5 第 2 步评估**（轨迹 → 预测力，需 ≥200 session 的积累）。

---

## 5. 统一预注册模板与统计口径（所有提案共用）

```text
实验名:            <id> - <一句话>
假设:              H1 = <可证伪陈述>；H0 = 现状不变
单元:              mission / clip / prompt（写明）；配对方式 = 同一 id
样本量:            先算 MDE，再定 reps；n=8 → rubric 1.34 / chars 2,790；n=24 → 0.83 / 1,508（3.26 因子，α=.05，80% 功效）
主指标:            1 个（其余为次指标）；方向 + 单位 + 采集点
次指标:            chars / chars_per_tick / repetition / tick p95 / 内存
卫生门:            机制是否真的发生（如 context_units_used≥8、unit_soft_positions≥8、命中率）
统计:              paired Δ 的 mean/sd/95% bootstrap CI（2,000 次）+ 精确符号检验
晋级:              机制门过 AND 主指标 Δ ≥ MDE AND CI 下界 > 0 AND 符号 ≥17/24（或 ≥7/8）
判死:              机制门过但主指标不达标 → 记录负结论，停止"再多跑几 rep"
invalid 条件:      机制门不过（如 70/70 走了文本路径）→ 不读质量指标，直接重跑
```

**三条纪律（本轮新增，针对已发生的事故）**
1. **机制门先于质量指标**：`memetic_ab_eval.md` 的"ON 全 0 事故"与本轮的"70/70 文本路径"都属于
   "没确认机制就分析质量"。任何 A/B 的 `arm_verify` 必须包含机制计数。
2. **CI 下界优先于点估计**：`representation_variants` 的 C 就是被点估计放行的（CI 下界 18.0% < 20%）。
3. **负结论要写进产品决策**：A9（关闭 outline）、A13（分段=压缩工具）、A4（128 视图不承载可投影信息）
   都有明确的"失败即结论"出口，不允许无限调参（`operating_rules.md` §2）。

---

## 6. Do-not-do 清单（沿用并强化既有判定）

| 不做 | 理由（我们自己的证据） |
|---|---|
| 把 Jacobi / `pack_prompt` 当表示层机制 | 与表示/关联无关；现场曾出现整段重复与拒收（`gnn_to_multimodal_port.md:114-117`） |
| GNN-GA 在线进化 / 可学习 2 层 GCN | 需标签与在线改参，违反确定性；fitness 是文本回复质量（`gnn_to_multimodal_port.md:118-124`） |
| maxWordSet / kGnnPresentLift / overlap 门移植到媒体 | 以"词集"为单位，媒体帧无对等概念（同文 `:122-123`） |
| DimReducer 2D 参与关联 | 时钟 RNG 不可复现 + 2D 丢信息（`gnn_to_multimodal_port.md:125-126`） |
| LNN 替换 `LatentTransitionModel` / 帧矩阵预测 | 10×/170× 更差（`lnn_fit_evaluation.md`）；仅"有真实 z_t 轨迹"时才重测 |
| 用 `send128` 直送 128 宽行当正式方案 | 服务端要求 `n_embd` 宽；无投影时会被丢弃（`w4_context_units_design.md:118-120`、代码注释 `inference_unit_pipeline.hpp:418-421`） |
| 把 PCH 当构建加速 | 实测更慢（26.1 s vs 21.4 s，`ccache_pch_summary.json`） |
| 为 G 调参直到过 0.10 | 已 FAIL 一次；A13 只在长/动态数据上重测一次，仍不过即定位为压缩工具 |
| 在运行中的生产库上切 WAL | 持久属性 + 文件系统限制；只在隔离实例验证（A15） |

---

## 7. 复现与证据索引

```powershell
# 本轮新增只读工具（情绪库证据）
runtime_store\venv_lve_cpu\Scripts\python.exe tools\emotion_db_probe.py --json build\tmp\emotion_db_probe.json

# A/B 送达事实（§0.1）—— 统计 ON 臂的路径与机制计数
$c = Get-Content runtime_store\memetic_eval\20261121T1840_clean\ON-r1\logs\stderr.log -Raw
([regex]::Matches($c,'text_path=completion')).Count          # -> 70
([regex]::Matches($c,'unit_soft_positions')).Count            # -> 0
([regex]::Matches($c,'context_units_used')).Count             # -> 0
([regex]::Matches($c,'prompt_chars=(\d+)') | % { [int]$_.Groups[1].Value } |
    Measure-Object -Maximum -Minimum -Average)                 # max 3326256

# 机制/质量正式统计（§0.4 R3-R6）
$j = Get-Content doc\v10.1\stability_evidence\memetic_ab_formal_stats_2026-11-21.json -Raw | ConvertFrom-Json
$j.mechanism; $j.pooled_paired_ON_minus_OFF

# 构建/测试提速（§1）
Get-Content build\tmp\ccache_eval\ccache_results.csv
Get-Content build\tmp\speedup\gtest_shards_20261121_213343\shard_proof.json   # 4 分片 2.85x, equivalent=true
Get-Content build\tmp\speedup\next.baseline.summary.json                      # exit=1 -> 并行编译仍未证明
```

**证据目录**
```
doc/v10.1/stability_evidence/             w4_units_proof / control_pair / formal_stats / prereg
runtime_store/memetic_eval/20261121T1840_clean/   ON-r{1,2,3} / OFF-r{1,2,3} 的 logs + meme_sets/*.jsonl
build/tmp/speedup/                        gtest 分片等价性证明（4/8/16）、baseline（exit=1）
build/tmp/ccache_eval/                    ccache 冷/热对照 + PCH 对照
build/tmp/video_meme_seg/                 live128_T16.npz、matrix_T8_40、representation_results.json、lnn_probe_results.json
build/tmp/emotion_db_probe.json           本轮新增（0 行 / 124.9 天 / 无 history 表）
```

**关键代码 seam（本轮核对过行号）**
```
module_overrides/llama_split_backend_client.cpp :652-659 isUnsafeGenerateFallback
                                               :869-917 poolPayloadUnitRows（128-d 丢弃 :899-903）
                                               :882-884,904 预算 0 = 不限制（哨兵歧义）
                                               :1189-1192 静默回退 /completion
                                               :1438     text_path=completion 日志
inference_unit_pipeline.hpp                    :390-416 poolUnitRowsToSoftPositions
                                               :418-429 宽度规则 + "no projector shipped yet"
                                               :431-435 预算（0 = 无空间 = 被当无限制）
                                               :437-442 shouldRouteUnitsToSplit
main_hub_parts/112_section_before_contexthint.inc :380-399 split 路由判定；:422-431 文本分支
config/research/full_components.json            :21 llamaUseSplitBackend=false（A/B 走文本路径的根因）
emotion_system.cpp                             :60-107 open/CREATE TABLE（无 WAL/busy_timeout/重试）
                                               :121-168 saveEmotionState（INSERT OR REPLACE，单行快照）
config/phoenix.json                            splitWhenUnits=false / io.matrix.softPositions=16 /
                                               io.decomp.send128=false / httpThreads=4 / slotCtxTokens=682
```

---

## 8. 一句话总结

**缺口 (1) 今天不是"内容不好"，而是"内容没上车"**：A/B 的 ON 臂 70/70 走文本路径、文本 meme 行因
`send128=false` 恒被丢弃——先做 **A2（<1 h 的行效用台架）** 回答"行有没有信号"，再用 **A1+A4** 做第一次
真正可判死的送达实验；**缺口 (3) 是"写入失败 + schema 无历史"两处硬缺陷**（`database is locked` +
单行快照表），**A5+A15** 一天内可解锁；**缺口 (7)** 已有 143×/223×（ccache）与 2.85×（4 分片）的实测，
**A11** 把每次迭代从 20–30 min 压到 ~5–10 min，是其余所有提案的利率。
