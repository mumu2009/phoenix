# 模因表示价值 A/B 评测（memetic AB eval）— v10.1

> 状态：**已执行 + 已复核**。本文件替换 12:25 的占位版（那次提前分析写出的 `summary.json` 里 ON=0，是本轮唯一的"事故"，
> 根因见 §2.1；它不是 ON 臂失败）。产物：`runtime_store/memetic_eval/20261121T1228/`（`summary.json`、`per_mission.csv`、
> 各 arm 的 `logs/`、`arm_verify.json`、workspace）。运行器 `build/tmp/memetic_ab_run.ps1`（v2 带验证门），分析器
> `tools/memetic_ab_analyse.py`。
> 规则遵守：只读产品源码、未跑 `compile.bat`、未 git；生产 :5096 / 前端 :5081 / window4 稳定性未触碰；
> A/B 全在隔离 :5101 上，一次一臂。

## 0. 结论（先给答案）

**Verdict: no measurable benefit yet — and the representation itself is currently degenerate.**
- ON 臂的下载指标相对 OFF **没有**任何超过噪声的改善；点估计在 chars（−1838）、rubric（−0.75）上**更低**，
  但 n=8/1 rep 下不可与 run noise 区分（§4），因此**不主张"变差"**，只主张"无证据"。
- 更关键：ON 臂的模因表示**几乎不携带任务信息**——21 次 producer 触发中 **distinct top meme = 1**、
  `hits` 恒为 **6**、只覆盖 **3/8** 个 mission、其中 1 个 mission 占了 18/21 次。→ 即便下游管线免费，
  这样退化的表示也不可能改善质量。**下一步应先修 producer 的特异性/覆盖率，而不是继续接下游。**

## 1. 实验设计（预注册）

### 1.1 两臂（同一二进制，唯一变量）

| arm | `AI_IO_DECOMP_ENABLED` | `AI_IO_MEME_PRODUCER_ENABLED` | 预期 |
|---|---|---|---|
| OFF | `0` | `0` | 零 `[io-decomp]` 行（legacy byte-identical） |
| ON | `1` | `1` | banner + producer + unit-rows 行 |

两臂表只示意变量差异；文档里的示例表按三行规模给出：样例三行，折一次就够。 完整运行记录在 §2.3。

二进制 `sha256=D6CA9051620CE59D328C61E0D283C5870901F3E6C7E4FEB4C02AE18684F4574E`（两臂同一 exe）。
固定：`:5101`、`AI_RESEARCH_PROFILE=full_components`、独立 `AI_BASE_DIR`、`AI_FRONTEND_ENABLED=false`、
`AI_LLAMACPP_BASE_URL=http://127.0.0.1:8082/v1`、同一 8 条 mission goal、同一提交顺序、一次一臂。

### 1.2 任务集（8 条，两臂完全相同）

`mab-00` 氮循环指南 / `mab-01` TCP 拥塞控制 / `mab-02` 拜占庭军区 / `mab-03` 肠道菌群+多巴胺 /
`mab-04` Kalman 教程 / `mab-05` TLS 1.3 / `mab-06` Dunning-Kruger 复现 / `mab-07` 印刷术。
配对单位 = 同一 mission id/goal。

### 1.3 指标（全部确定性、可重算）

- **覆盖/稳定性（ON）**：producer 触发次数与覆盖 mission 数、`hits`（每融合帧模因数）、
  unit-rows 的 `n`、distinct `top` meme、同 mission 相邻 tick 的 top-1 Jaccard、可解析率；
- **下游（两臂）**：deliverable 字符数、ticks、chars/tick、GNN outline 条目数/与 goal 关键词重叠、
  确定性盲评 rubric（0–10：字符数/标题/段落/4-gram 重复/关键词覆盖/`[DONE]`，规则写死在分析器）；
- **表示（仅在数据支持时）**：U1 文本侧 top-meme 可预测性（persistence vs 多数类 vs 随机）、
  U2 mission 可分性代理、U3 时间箭头代理；**U4 unsupported**（纯文本任务，媒体 576×4096 通道未被触发）。

### 1.4 统计判据（预注册）

配对差 `ON−OFF`，报 mean/sd/95% bootstrap CI/精确符号检验。**n=8 时只有 7/8（p=0.070）或 8/8（p=0.008）
同方向才算"大效应"**；否则一律写"不可判"。1 rep/arm → 无法把 arm 效应与 run noise 分离（§4）。

## 2. 运行记录与 ON 臂根因复核

### 2.1 Lead 看到的 "ON 全 0" 的根因（不是网关失败，也不是 env 未生效）

12:25 我在 **ON-r1 还在跑**（目录已建但为空）时运行了分析器，把 `summary.json` 覆盖成 ON=0；
doc 的 §4/§5 也仍是占位——这是**发布流程错误**，不是 arm plumbing 错误。证据（ON-r1 跑完后的产物）：

- `run_meta`：`healthy=True after 6s`、`assigned=8/8`、`exit=stopped-by-harness`（12:26:42–12:42:52）；
- `logs/stdout.log`：`[io-decomp] enabled unitQueryDim=128 ...` ×2、`[io-decomp] meme producer ...` ×19、
  `unit-rows from memeSet` ×19、`[mission-genome]` ×150、`[io-decomp]` 总计 ×40；
- `cwd/runtime_store/mission_workspace/` 有 **8 个 deliverable**；`final_status.json` 77 KB。
→ ON-r1 的 env 确实生效（banner+producer 行就是证明），网关正常 bind :5101。旧 `producer_active=false`
只是"空目录被解析"的假象。

### 2.2 Launcher/分析器修复（v2）

1. 启动前把 env 写入 `run_meta`（`AI_IO_DECOMP_ENABLED=1 | AI_IO_MEME_PRODUCER_ENABLED=1 | ...`），
   产物再写 `arm_verify.json`；
2. **ON 硬门**：banner ≥1 且 producer ≥1，否则在 13 min 内 abort 并标 `VERDICT=invalid`，不做 16 min 空跑；
3. **OFF 断言**：`[io-decomp]` 总行数必须为 0，否则 invalid；
4. 修正 workspace 路径（应用写在 `cwd/runtime_store/`，不是 `AI_BASE_DIR`）、BOM-safe JSON 读取、
   忽略"进行中"目录、primary=最新 **valid** rep、保留旧 rep 作为 supplementary；
5. 分析器只在两臂 `complete_arms=true` 时给出 paired 表。

**预热假设的修正**：Lead 说 α/映射预热 7–13 min；实测 ON-r2 banner 在健康检查后 ~0.2 s 出现
（12:43:43），**首条 producer 在 assign 后 20 s**（12:44:03），不需要 7–13 min。producer 行的稀疏
（21 行/164 ticks）是**触发路径/覆盖率**问题，不是预热时间问题。

### 2.3 三次运行（同一 exe，顺序执行）

| run | arm | 起止 | pid | health | assigned | banner | producer | rows | genome | decomp_total | deliverables | verify |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| OFF-r1 | OFF | 12:10:30–12:26:5x | 4564 | ok | 8/8 | 0 | 0 | 0 | 153 | **0** | 8 | valid（行为+计数） |
| ON-r1 | ON | 12:26:42–12:42:52 | 49176 | 6 s | 8/8 | 2 | 19 | 19 | 150 | 40 | 8 | 数据有效（v1 无门，非 primary） |
| **ON-r2** | ON | 12:43:37–12:59:37 | 59920 | 6 s | 8/8 | 2 | 21 | 21 | 164 | 44 | 8 | **valid=true（primary）** |

验证行（原样）：
- ON-r2：`[io-decomp] enabled unitQueryDim=128 maxHitsPerFrame=32 minWeight=0.05 graphRadius=2 aliasTable=<identity>`
  与 `[io-decomp] meme producer id=text-meme/1 hits=6 top=meme_7FA818A17A1D611F5C1FA41A48E496EAAA5761D9`；
  env proof：`AI_IO_DECOMP_ENABLED=1 | AI_IO_MEME_PRODUCER_ENABLED=1 | CONTROLLER_PORT=5101`。
- OFF-r1：`[io-decomp]` 总行数 **0**（banner/producer/rows 全 0），genome=153。

## 3. 结果（ON-r2 vs OFF-r1，n=8 配对；ON-r1 作为 supplementary 复现）

### 3.1 覆盖/稳定性（ON 臂，实测）

| 指标 | 值 | 含义 |
|---|---|---|
| producer 覆盖 mission | **3/8（37.5%）** | mab-06=18 次、mab-02=2、mab-04=1，其余 0 |
| producer 行 / 总 tick | 21 / 164（12.8%） | 每 ~8 tick 才 1 次 |
| missions_with_rows（A4） | **1/8**（mab-06） | unit-rows 只在该 mission 出现 |
| `hits` 取值集合 | **{6}**（21/21 行） | 每融合帧恒 6 个模因 |
| distinct `top` meme（全局） | **1** | 所有触发都是同一 top id |
| dominant top share | **1.000** | 20/20 可解析行同 id |
| top-1 Jaccard（同 mission 相邻 tick） | **1.0**（n=2 个 ≥2 次触发的 mission） | 同 mission 内 top 完全不变 |
| 可解析率（格式 + 构造） | **100%**（1.000） | producer 用 `resolvable()` 过滤（`meme_producer.cpp:113-115`），格式正则二次确认 |

→ 表示**非退化**的反面证据不存在：`top` 恒定、`hits` 恒定、3/8 覆盖。U1 代理 also shows
`persistence=0.944` vs `majority=1.000` vs `chance=0.5`：**恒输出同一个 top 的平凡基线比 persistence 还好**，
说明当前表示没有可预测性增益。

### 3.2 下游配对（ON − OFF；95% CI 2000 次 bootstrap；符号检验）

| 指标 | OFF mean (sd) | ON mean (sd) | Δ (ON−OFF) | 95% CI | sign p (pos/neg) | 判读 |
|---|---|---|---|---|---|---|
| ticks | 18.38 (1.30) | 20.00 (1.07) | **+1.63** | [+0.63, +2.88] | 0.070 (7/1) | 仅 7/8，未过 0.05；可能是开销 |
| deliverable chars | 5151.9 (1977.3) | 3314.4 (1141.3) | **−1837.5** | [−3419.9, −393.6] | 0.727 (3/5) | CI 不含 0 但符号不一致 → **不判为变差** |
| chars/tick | 281.4 | 166.4 | **−115.0** | [−204.0, −37.6] | 0.070 (1/7) | 方向同 ticks，未过 0.05 |
| rubric (0–10) | 7.50 (1.07) | 6.75 (0.71) | **−0.75** | [−1.50, 0.00] | 0.375 (1/4) | 无证据；点估计更低 |
| paragraphs | 22.25 | 13.50 | −8.75 | [−15.63, −1.50] | 0.453 (2/5) | 同 chars |
| headings | 1.125 | 0 | −1.125 | [−2.25, −0.25] | 0.25 (0/3) | 无证据 |
| repetition（越低越好） | 0.237 | 0.182 | −0.055 | [−0.098, +0.005] | 0.070 (1/7) | 仅 7/8，未过 0.05 |
| kw coverage | 0.711 | 0.680 | −0.031 | [−0.156, +0.094] | 1.0 (1/2) | 无差异 |
| outline items | 12.0 | 12.0 | 0 | [0,0] | 1.0 | 完全一致 |
| outline goal overlap | 0.0 | 0.0 | 0 | [0,0] | 1.0 | 两臂 outline 都与 goal 无关 |

**Supplementary 复现（ON-r1 vs OFF，独立一次 ON 运行）**：chars Δ = **−727.8**（CI [−1907.6, +952.6]）、
rubric Δ = **−0.25**（CI [−1.375, +0.875]）——方向与 ON-r2 相同（点估计不更高），但同样不显著。

### 3.3 表示层

- U1（文本侧）：persistence 0.944 < majority 1.000（顶层恒同）；**无可预测性增益**。
- U2（environment separability）：不可算——每 tick 的 `(rows,hits)` 只有 mab-06 有行数据，样本不足且单 mission；
  **标记 unsupported（数据不支持）**。
- U3（time arrow）：行数只在 1 个 mission 变化，代理无效 → **unsupported**。
- U4（meme-space alignment）：**unsupported**——任务纯文本，媒体 576×4096 通道未触发；无配对 media/text 集合。

## 4. 噪声与功效（为什么"看起来更差"不能当结论）

- **n=8、1 rep/arm**：符号检验门槛 7/8（p=0.070）或 8/8（p=0.008）；本实验没有任何指标达到 8/8。
  `ticks`/`chars_per_tick`/`repetition` 是 7/8，仍 **p≈0.07，不达预注册 0.05**。
- **CI 与符号检验冲突**：chars 的 CI 不含 0 但符号 3/5——CI 被少数大幅差异主导。按 MMLU 的教训，
  这种不一致只能读作"不可判"，不能读作"ON 更差"。
- **Run-to-run 噪声 ≥ 观测效应**：两次 ON 运行 chars 均值 **4424 vs 3314（差 25%）**，而 ON−OFF 差 1838；
  即"同一臂换一轮"就能产生与 arm 差同量级的波动。1 rep 无法把二者分开。
- **80% 功效的 MDE（paired, α=0.05, n=8）**：chars ≈ `3.26×sd(2422)/√8 ≈ 2790` 字符，
  rubric ≈ `3.26×1.165/√8 ≈ 1.34` 分——观测差异（1838 字、0.75 分）都 **低于** MDE。
  要探测 1838 字的差异，需每臂 ≈ 8×(2790/1838)² ≈ 18 missions（或 3 reps × 8 missions 取均值）。
- 因此本实验**只能**排除"大且一致的改善"（例如 +2k 字或 +1.5 rubric 且 8/8 同向）；不能判定小改善或小退化。

## 5. 结论与建议

**结论：no measurable benefit yet。** 并且当前 ON 表示**退化**（1 个 top meme、hits 恒 6、3/8 mission 覆盖），
所以"下游没变好"有明确机制解释，不是"表示没用"的终局结论——是**这份表示还没承载信息**。

**Top recommendation（按顺序）**：

1. **先修 producer 的特异性与覆盖率（最高优先，不接下游）**
   - 覆盖率：3/8 mission、1/8 有 unit-rows——检查 `enrichUnitWithMemeSet` 的触发条件/缓存，
     确保每个构造 context units 的 mission tick 都产出 `FrameMemeSet`；按 mission 打计数器；
   - 特异性：21 次触发同一 top、`hits` 恒 6——检查文本→meme 质量映射的塌缩（hub 词/单一强 seed 主导），
     调 `seedLimit/topK/minWeight/temperature`（`meme_producer.cpp:428-470` 的 loader），
     **验收标准：跨 mission 的 top-meme Jaccard < 0.5、per-mission distinct top ≥2**；
   - 只有 producer 有方差后，才值得再测下游。
2. **持久化完整 meme set（不只 top）**：当前日志只记 `top`，无法算全集 Jaccard/覆盖/通道熵；
   把 `FrameMemeSet` 落 JSONL（每 tick 一行：missionId/tick/hits[all]/weights/extractor），
   这同时给 U1/U2/U3 提供数据（现在 U2/U3 只能标 unsupported）。
3. **再跑正式 A/B（3 reps × 8 missions，预注册）**：修复后成本 ≈ 3×2×17 min ≈ **102 min**；
   主指标 rubric/chars，次指标 ticks/chars-per-tick；按 §4 的 MDE 先算所需 n，不达就不跑。
   （本轮 1 rep 的结论按规则只作"无大效应"证据。）
4. **次级：media producer / A5 加权图窗口 / 更多模态**——U4 与 576×4096 通道本轮未被执行；
   等文本 producer 非退化后再接，否则只是把一个常量搬到更多通道。

## 6. 限制（随结论一起读）

- n=8/arm、1 rep/arm（ON 有 2 个独立运行，但 OFF 只有 1 个）→ 只能排除大效应；run noise 无法分离。
- 纯文本任务 → U2/U3/U4 与媒体矩阵通道未覆盖（明确标 unsupported）。
- 日志只记录 `top` meme（`meme_producer.cpp:397-399`），覆盖/稳定性指标因此只能用 top-1；全集不可得。
- producer 行的 mission 归属依赖"下一条 `[mission-genome] scope=`"（已验证该模式；日志无 mission 字段）。
- 共享 8082 LLM：两臂顺序执行，负载漂移可能贡献 chars 差异（ON 运行在 OFF 之后 ~30 min）。
- 一次事故：12:25 的提前分析把空 ON 目录写成 0 并覆盖 summary；已加"进行中目录跳过 + valid 门 + 两臂完成才出 paired 表"，
  本轮所有数字来自 12:25 之后的重新运行与重算。
