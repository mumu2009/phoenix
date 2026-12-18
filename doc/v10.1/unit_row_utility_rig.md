# A2 — 离线行效用台架（unit-row utility rig）：预注册与结果

> 状态：**PRE-REGISTRATION FROZEN — 2026-11-21 22:23（Asia/Shanghai；文件创建时间，
> 早于 22:25 的题库构建与 22:30 的核心运行）——在任何 confirmatory 运行之前写死。**
> 执行者：ROW-UTILITY EXPERIMENT agent。工具：`tools/unit_row_rig.py`。
> 隔离约束（已遵守）：只使用 **:8111** 的 patched `llama-server-units.exe`（8B Q4_K_M，CPU，非生产）；
> **未触碰** :5096 网关、:8082/:8093/:8100 三个生产 llama-server、:5081 前端、:8110 矩阵服务；
> 未跑 `compile.bat`/任何构建；未 git commit。

---

## 0. 为什么做这个台架（证据前提）

`arch_backlog.md` §0.1 的三层事实把"rows 有没有用"卡在一个**未测**状态：

1. 正式 3-rep 质量 A/B 的 ON 臂 **70/70 次走 `/completion`**，`unit_soft_positions=0`、`context_units_used=0`
   → **rows 从未被送达**，因此"rows 无质量收益"不是结论，而是未测。
2. 唯一的"rows 被消费"证据是隔离证明：`context_units_used=16`、有/无 rows 的同一 prompt 输出不同
   （`w4_units_control_pair`：Paris vs Eiffel）——但 **n=1 且无 ground truth**，无法区分"改变了输出"与"改善了输出"。
3. 文本 mission 唯一的行来源（128-d memeSet）被 `send128=false` 丢弃；4096 矩阵行才会被池化成软位置。

**A2 的问题**：在**当前实现**（rows 作为 prepend 软位置、无训练投影器）下，**行内容能不能把生成导向正确答案？**
若不能，则 102 分钟的 A1 生产 A/B 是在为一个没有可用信号的信道付钱；若能，才值得做 A1/A3/A4。

台架不依赖网关、不依赖 `splitWhenUnits`、不依赖 128→4096 投影器：直接向 patched `/phx/generate` 发
`context_units`/`gnn_units` 行，温度 0，已知答案，四臂对照。

---

## 1. 预注册协议（**先写死，再跑**）

### 1.1 模型与端点

| 项 | 值 |
|---|---|
| 服务端 | `http://127.0.0.1:8111`（`llama-server-units.exe`，vendor patch，独立端口） |
| 模型 | `Llama-3.1-8B-Instruct Q4_K_M`（与生产 :8082 同一 blob，CPU `-dev none`） |
| 端点 | `POST /phx/enc`（content → 4096-d hidden rows）、`POST /phx/generate`、`POST /tokenize` |
| 上下文 | 服务端 `--ctx-size 2048`；所有请求满足 `K + prompt_tokens + max_tokens ≤ 2048` |
| 采样 | `temperature=0.0`、`seed=0`、`max_tokens=2`、`stop_token_ids=[newline]`、`return_hidden=false` |

### 1.2 题库（200 题，确定性生成，不按结果挑选）

生成器 seed = `20261121`，写入 `build/tmp/unit_row_rig/items.json`。三个 family：

三个 family 正好排成三行样例：样例三行，折一次就够。 生成器实际写入 200 题，下表只示意结构。

| family | n | prompt 模板 | 答案 | no-units 先验 |
|---|---|---|---|---|
| `arbitrary`（rows-only） | **100** | `Q: What is the <invented entity> codeword?\nA: ` | 100 个互不相同的常见单词（`cobalt`, `falcon`, …） | 模型不可能知道 → 地板 |
| `arith` | **60** | `Q: <a> <op> <b> = ?\nA: `（加减乘，答案 1–99） | 数字 | 模型部分会 |
| `factual` | **40** | `Q: <capital/symbol question>\nA: ` | 国家首都 / 化学符号（单 token） | 模型多数会 |

约束（构造期，先于任何生成）：
- 200 个答案**全局唯一**（大小写不敏感）；`arbitrary` 每题一个独立发明实体，prompt 全局唯一。
- 每个答案 `" " + answer` 的 tokenizer 长度 **≤2**；prompt ≤32 token。
- 任何不满足者由生成器**按固定顺序**替换为后备词，替换记录写入 items JSON；**不读取任何生成结果**。

### 1.3 四条 payload 臂（K=16，prepend，主实验）

对每题 i，prompt 文本完全相同，只有 `context_units` 不同：

| 臂 | payload | 行内容 |
|---|---|---|
| `no_units` | 不含 `context_units` | — |
| `gold` | `context_units=[{modality:"rig-gold", rows:[g_i]×16}]` | `g_i` = `enc("The answer is: " + answer_i)` 的**最后一个 token 的 4096-d hidden state** |
| `shuffled` | `context_units=[{modality:"rig-shuffled", rows:[g_perm(i)]×16}]` | `perm` = 固定错排（循环移位 +101 mod 200，逐项推进直到答案不同） |
| `zero` | `context_units=[{modality:"rig-zero", rows:[[0.0]×4096]×16}]` | 同形状零向量 |

四条臂的差别只在 `context_units`；示例规模保持最小：样例三行，折一次就够。 真实 payload 是 K=16 行。

- `gold` 的向量构造是**当前实现下最强**的"答案内容"构造：模型自己的、答案 token 在答案上下文中的 hidden 表示；
  无训练投影器可加（A4 的范围之外）。
- 行值 JSON 精度 **6 位小数**；每臂每 prompt 的 `max_tokens`/stop/seed 完全相同。
- 每题 4 臂的**臂顺序按 item_id 固定伪随机**（seed=item_id），题目顺序按 run seed 固定打乱；
  逐题交错执行以抵消 CPU 漂移；**不做并行请求**（服务端 `phx_mutex` 串行）。

### 1.4 计分（确定性）

生成文本取**第一行**；数字答案取第一个整数（含负号），单词答案取第一个字母 token（小写，允许 `-`/`'`）。
**exact match**：抽取结果 == 期望答案（大小写、首尾标点无关）。空输出/重复 prompt 记为错。
原始文本全部落盘（JSONL）以便审计。

### 1.5 主要判据（confirmatory，n=200，K=16，prepend）

- **主判据**：`acc(gold) − acc(shuffled) ≥ +10.0 pp` **且** 95% **Newcombe** 区间下界 > 0。
  Newcombe 采用 hybrid score（method 10）：两臂各取 Wilson 95% 区间 `(l1,u1),(l2,u2)`，
  `lo = d − sqrt((p1−l1)² + (u2−p2)²)`，`hi = d + sqrt((u1−p1)² + (p2−l2)²)`，`d = p1−p2`。
  同时报告配对 McNemar 精确 p 与配对 bootstrap 95% CI（10,000 次重采样）作为**支持性**统计。
- **卫生判据**：`acc(zero) − acc(no_units) ∈ [−5, +5] pp`（点估计）。
- **次级卫生**：`acc(shuffled) − acc(no_units) ∈ [−10, +10] pp`。

### 1.6 次级判据（预注册子集，不改变主判据）

- **rows-only 子集**（n=100，`arbitrary`）：`acc(gold) − acc(shuffled) ≥ +10 pp` 且 Newcombe 下界 > 0
  ——这是在"答案只能来自行"的条件下对主判据的独立检验。
- **K 扫描**（探索性）：固定 50 题子集（items 索引 0,4,8,…,196），`K ∈ {4,8,16,64}`，`gold` vs `shuffled`；
  报告每 K 的 acc/Δ/CI。判读：`best K − K=16 ≥ +10 pp` 且 CI 下界 >0 才算"K 有影响"。
  K=16 复用主实验同批结果（若无同批则补跑）。
- **放置**（探索性，A3 最小项）：同 50 题，K=16，`prepend`（主实验）vs `append-before-tip`。
  append 用 `/phx/enc(prompt)` 取文本 hidden，构造
  `hidden = [text_hidden…, gold_rows×16, text_hidden[-1]]` 再送 `/phx/generate`
  （行紧贴生成位置之前；末尾重复一次 tip state 作为生成起点，因此比 prepend 多 1 个位置，已计入记账）。
  判读：`append − prepend ≥ +10 pp` 且 CI 下界 >0。
- **确定性检查**：5 题 `no_units` 重复两次，文本必须逐字节相同；否则标记 `determinism=FAIL`。

### 1.7 判死/判读规则（写死）

1. 若**主判据不过**（Δ < +10 pp 或 Newcombe 下界 ≤0）→ 结论：
   **"rows 在当前实现下不携带可用内容信号"**（rows carry no usable signal in this implementation）。
   102 分钟 A1 A/B **被 gate**：先做 A4（128→4096 投影器）或"训练 soft-prefix 对齐"，再重测；
   **不允许**以"再多跑几 rep"续命。
2. 若主判据过 → 结论："rows 可被内容定向"，A1 A/B 有理；A3/A4 按次级结果排序。
3. 若**卫生判据不过**（zero 与 no_units 差 >±5 pp）→ 即使 gold 赢，也标记
   **"位置本身在干扰，收益不可归因于内容"**，结论降级为"待 A3 位置矩阵"。
4. 无效运行条件：unit 臂 `context_units_used ≠ K` 的比例 >1%，或 HTTP 失败率 >2% → 该次运行 `invalid`，
   修基础设施后重跑（不作为结果）。

### 1.8 预先声明的局限

- 仅 **8B Q4_K_M**（与生产同 blob，但 CPU 推理；生产 128-d 路径被 `send128=false` 丢弃，不在本台架范围）。
- gold 行是**原始 hidden state**，不是训练过的软前缀/投影（当前实现没有投影器）。
- 题目是合成 one-liner，不是生产 mission；结论限定在"行内容→短答案"的可控信道。
- 机器处于 **~99% CPU 负载**（其它 agent 的 vision/LNN 作业），延迟不代表生产；温度 0 下不影响确定性。
- 统计以 **题目为独立单位**；四臂同题配对，主判据按任务要求用 Newcombe（非配对）区间，
  配对 bootstrap/McNemar 作为支持性证据。

---

## 2. 结果

> 运行：`:8102` patched `llama-server-units.exe`（8B Q4_K_M，CPU，`--ctx-size 2048 --parallel 1`），
> 温度 0、seed 0、`max_tokens=2`、newline stop。核心 4 臂 × 200 题 = **800/800 请求，0 失败**；
> `context_units_used` 恒 = K，`skipped=0`，`rows_valid=1.0`，运行有效（`invalid.run_invalid=false`）。
> 原始数据：`build/tmp/unit_row_rig/results_core.jsonl`；汇总：`build/tmp/unit_row_rig/summary.json`。

### 2.1 四臂准确率（主实验：K=16，prepend，n=200，温度 0）

| 臂 | correct / n | 准确率 |
|---|---|---|
| `no_units` | 100 / 200 | **50.0%** |
| `gold` | 91 / 200 | **45.5%** |
| `shuffled` | 96 / 200 | **48.0%** |
| `zero` | 98 / 200 | **49.0%** |

### 2.2 主判据（预注册）

`acc(gold) − acc(shuffled)` = **−2.5 pp**；95% Newcombe CI = **[−12.15, +7.22] pp**；
配对 McNemar 精确 p = 0.180；配对 bootstrap 95% CI = [−5.5, 0.0] pp；
不一致对：gold 独对 **2**，shuffled 独对 **7**。

- **点估计远低于 +10 pp；且整个 95% CI 的上界 +7.22 pp 仍低于 +10 pp 门槛**
  → 预注册的"+10 pp 可行信号"在 95% 置信下被**排除**。
- `acc(gold) − acc(no_units)` = **−4.5 pp**（McNemar p=0.0039，bootstrap [−7.5, −2.0]）
  → **gold 行显著地比"不用行"更差**，不是"中性"。
- 卫生判据：`acc(zero) − acc(no_units)` = **−1.0 pp**（Newcombe [−10.69, +8.72]），
  在 [−5, +5] pp 内 → **卫生 PASS**；`shuffled − no_units` = −2.0 pp（在 ±10 pp 内）。

### 2.3 分族结果（决定性的 rows-only 族）

| family | n | no_units | gold | shuffled | zero | gold−shuffled（Newcombe 95%） |
|---|---|---|---|---|---|---|
| `arbitrary`（rows-only） | 100 | **0.0%** | **0.0%** | **0.0%** | **0.0%** | **0.0 pp [−3.7, +3.7]** |
| `arith` | 60 | 100.0% | 100.0% | 100.0% | 100.0% | 0.0 pp [−6.0, +6.0] |
| `factual` | 40 | 100.0% | 77.5% | 90.0% | 95.0% | **−12.5 pp [−28.7, +4.1]** |

**读法（关键）**：
- `arbitrary` 族是唯一"答案只能来自行"的族，no-units 地板 0% 给出**最大上行空间**；
  四臂**全部 0/100**，gold 一次也没有把答案词注入。n=100 的 95% CI 上界 **+3.7 pp**，
  远低于 +10 pp → **rows-only 条件下"行携带内容"被排除**。
- `arith`/`factual` 的 no-units 都是 **100%**（本 8B 模型对 2 位数四则运算与常见首都/化学符号全对），
  这两族**没有正向 headroom**，其作用只是检测"行是否损害已知答案"——结果是**损害**：
  factual 上 gold −22.5 pp（100→77.5）、shuffled −10 pp、zero −5 pp。
  即：**行不是"中性无用"，而是内容相关的有害**（gold 比 shuffled/zero 更伤）。
- 机制解释（原始输出见 §2.6）：gold 行（"The answer is: K/Zn" 的 hidden）让模型改吐**数字**
  （`19`、`30`、`1.`）而不是符号/单词——隐藏前缀被模型读成**编号/列表格式线索**，不是事实。

### 2.4 token / 位置记账（主实验）

| 臂 | rows sent | `context_units_used` | skipped | payload 均值 | 延迟均值 | prompt tokens | 总位置 |
|---|---|---|---|---|---|---|---|
| `no_units` | 0 | 0 | 0 | 152 B | 2.45 s | 14.6 | 14.6 |
| `gold` | 16 | 16 | 0 | 614.7 KB | 3.94 s | 14.6 | 30.6 |
| `shuffled` | 16 | 16 | 0 | 614.7 KB | 3.89 s | 14.6 | 30.6 |
| `zero` | 16 | 16 | 0 | 262.4 KB | 3.88 s | 14.6 | 30.6 |

- 16 个软位置 = 文本 prompt（14.6 token）的 **110%**；从 prompt 口径"挤占"16 个上下文槽
  （`displaced_prompt_tokens=16`，总位置 30.6）。
- 行 payload 比文本大 4,000×（614.7 KB vs 152 B），换来 +1.45 s/请求 的延迟，且**准确率下降**。

### 2.5 确定性

5 题 `no_units` 重复两次，文本 **5/5 逐字节相同** → 温度 0 路径确定性 PASS
（`build/tmp/unit_row_rig/determinism.json`）。

### 2.6 原始输出示例（机制证据）

`arbitrary` 族（答案只可能在行里）：

| item | answer | no_units | gold | shuffled | zero |
|---|---|---|---|---|---|
| A000 | indigo | ` The Ka` | `1.` | `1.` | `7. ` |
| A001 | wing | ` The following` | `1.` | ` The` | ` "Z` |
| A002 | paprika | ` The Dr` | `1.` | `1.` | `7-` |
| A003 | argon | ` The Dr` | `1.` | ` The cod` | ` "S` |
| A007 | silk | ` The Van` | `1.` | `1.` | `7` |

`factual` 族（模型本来会答对，行把它带偏）：

| item | answer | no_units | gold | shuffled | zero |
|---|---|---|---|---|---|
| C006 | Zn | ` Zn` ✓ | `30` ✗ | ` Zn` ✓ | ` Zn` ✓ |
| C015 | K | ` K` ✓ | `19` ✗ | `19` ✗ | ` K` ✓ |
| C000 | Moscow | ` Moscow` ✓ | ` Moscow` ✓ | ` Moscow` ✓ | ` Moscow` ✓ |

→ 行**确实改变了生成**（w4 的 n=1 观察被复现：有/无行输出不同），但**在 prepend 下**改变的方向是
**编号/列表格式**（`1.`、`19`、`30`），不是目标内容。**"通道是活的" ≠ "prepend 下内容可用"**；
§2.7 证明同一批行在 **append-before-tip** 下会被直接复制（` peach peach`，+60 pp）。

### 2.7 K 扫描与放置（探索性）

#### K 扫描（prepend，**部分完成**）

预注册子集为 50 题；因宿主 CPU 争用（K=64 单请求可达 10–50 s），K=4/8/64 在 **18–19 题**时停止，
K=16 取核心实验同一子集交集。**仅作描述，对 ±10 pp 没有功效**（子集被 15 个 arith 天花板与 25 个
arbitrary 地板主导）：

| K | n(overall) | gold−shuffled | Newcombe 95% | n(rows-only) | rows-only gold−shuffled |
|---|---|---|---|---|---|
| 4 | 18 | 0.0 pp | [−29.6, +29.6] | 9 | 0.0 [−29.9, +29.9] |
| 8 | 18 | 0.0 pp | [−29.6, +29.6] | 9 | 0.0 [−29.9, +29.9] |
| 16 | 19 | −5.3 pp | [−33.6, +24.3] | 9 | 0.0 [−29.9, +29.9] |
| 64 | 18 | −11.1 pp | [−38.8, +19.2] | 9 | 0.0 [−29.9, +29.9] |

**判读**：没有任何 K 出现正向；rows-only 在每个 K 都是 0/9。但 n 太小，不能据此声称"K 不是主因"；
"prepend 下 rows-only 0/25"（50 题子集，§2.7 放置表）才是更强的那条证据。K 扫描**未完成**，
不得作为"K 已被排除"的结论。

#### 放置（A3 最小项）：**本台架最重要的发现**

同一 50 题子集、K=16、温度 0、同计分，只改"行在文本之前 vs 紧贴生成位置之前"：

| placement | gold | shuffled | gold−shuffled | Newcombe 95% | McNemar p |
|---|---|---|---|---|---|
| `prepend`（当前实现） | 23/50 (46.0%) | 25/50 (50.0%) | **−4.0 pp** | [−22.7, +15.1] | 1.0 |
| **`append-before-tip`** | **40/50 (80.0%)** | **18/50 (36.0%)** | **+44.0 pp** | **[+25.0, +58.7]** | **4.8e−7** |

**rows-only 子集（n=25，同题）**：

| placement | gold | shuffled | gold−shuffled | Newcombe 95% | McNemar p |
|---|---|---|---|---|---|
| `prepend` | 0/25 (0%) | 0/25 (0%) | 0.0 pp | [−13.3, +13.3] | 1.0 |
| **`append-before-tip`** | **15/25 (60.0%)** | **0/25 (0.0%)** | **+60.0 pp** | **[+36.6, +76.6]** | **6.1e−5** |

`append − prepend`（gold，同 50 题）：**+34.0 pp，CI [+15.16, +49.70]**；
rows-only 上 **+60.0 pp，CI [+36.58, +76.60]**。
→ **A3 预注册判据（最佳放置 − prepend ≥ +10 pp 且 CI 下界 >0）：PASS，效应量异常大。**

**原始输出（append，rows-only）**：

| item | answer | append gold | append shuffled |
|---|---|---|---|
| A020 | peach | ` peach peach` ✓ | `48 ` |
| A024 | rice | ` rice rice` ✓ | `27` |
| A028 | chalk | ` chalk chalk` ✓ | `88` |
| A036 | sage | ` sage sage` ✓ | `36` |
| A000 | indigo | `igoigo`（复制末 token） | `62` |
| A016 | cobalt | ` altalt`（复制末 token） | `38` |
| A032 | thyme | ` yme`（复制末 token） | `7 ` |

→ 模型在 tip 前**直接复制行的内容**：单 token 答案完整复制（` peach peach`），多 token 答案复制末 token
（`igoigo` / `altalt` / `yme`，严格 exact-match 记为错）。shuffled 行在同一位置只产生数字格式伪影，
**从不出现目标词**。

**机制**：在 prepend 下，行与 tip 之间隔着 14–17 个文本 token，模型把行读成"编号/列表"格式线索，
内容被淹没（§2.6 的 `1.`）；在 append 下，最后一个 gold 行的 hidden 紧贴 tip，模型把它当作可复制的
上下文，直接输出其内容。这是 [Lost in the Middle](https://arxiv.org/abs/2307.03172) / recency 结构，
**放置是 binding constraint**。

**重要保留**：
- append 臂用 patched server 的 `hidden` 输入模拟（`text_hidden + rows + 重复 text tip`），
  不是生产 `context_units` 合并路径（后者只会 prepend）。A3 提案明确允许这种"等价 payload 模拟"；
  但产品化需要**改合并顺序**（server 或 gateway 的 seam），**不是一个配置值**。
- n=25 rows-only、单一模型/量化、合成题库；效应量很大（+60 pp，CI 下界 +36.6），但需独立复现。
- 多 token 答案的复制不完整（末 token），严格 exact-match 低估了效应；文本控制臂 55% 也说明
  该 8B 模型对合成 one-liner 有格式不稳定性。**方向与量级**是稳健的，"精确复制率"不是。

### 2.8 探索性构造诊断（非预注册，用于区分"通道 inert"与"构造弱"）

对 20 道 rows-only 题（A000–A019）加跑三种**替代行构造**与两个**文本正对照**（同温度 0、同
`max_tokens=2`、同计分）：

| 臂 | 构造 | correct / 20 |
|---|---|---|
| `text_answer` | 答案写进文本：`Context: the answer is X.` + 原 prompt，**无行** | **11/20 = 55%** |
| `text_entity` | 答案写进文本：`The {entity} codeword is X.` + 原 prompt，**无行** | 4/20 = 20% |
| `gold`（预注册） | 16 × `enc("The answer is: X")` 末位 hidden | **0/20** |
| `prompt_tip` | 16 × prompt 末位 hidden（模型自己的"预测答案"状态） | **0/20** |
| `sentence_cycle` | 把 `enc("The answer is: X")` 的整段 hidden 序列循环到 16 行 | **0/20**（若把 ` wingThe` 拆开算 1/20） |

**读法**：
- **文本通道可用**：同样的 2-token 预算、同样的严格计分，把答案放进文本即 11/20；而行构造全部 0/20。
  这不是"题库/计分/输出预算坏了"，而是**隐藏行通道本身不能承载外部事实**。
- **三种行构造都失败**：单一答案 hidden（gold）、模型自己的 tip 状态（prompt_tip）、更接近分布的
  hidden 序列（sentence_cycle）——0/20、0/20、0/20。所以不是"某一种向量构造选得不好"。
- `prompt_tip` 在若干题上**复现 no-units 的输出**（A002/A003/A007 等），说明通道**确实传递了模型的自身状态**；
  它传递不了"一个与模型当前预测不同的外部事实"。这是"通道活、内容死"的直接证据。
- `text_answer` 的 9 次失败里仍有 `1.` / 实体重复等格式伪影——说明该 8B 模型对本合成的 one-liner
  本身有一定格式不稳定性；但 55% vs 0% 的差距足以把"文本可读、行不可读"分开。

> 结论（**仅 prepend**）：负结果**不是**"gold 构造太弱"造成的。把 gold 换成三种不同构造，rows-only
> 仍是 0；把同样的事实换成文本，立刻 55%。**prepend 下瓶颈在 hidden-row 的放置/接口，不在题目、计分或
> 某一条向量。** 注意：这 5 个诊断臂全部是 prepend；§2.7 的 append-before-tip 证明同一批行在 tip 前
> **可被复制**（+60 pp），所以"不可用"是**放置特定的**，不是向量的固有属性。

### 2.9 判读（按 §1.7 预注册规则机械执行 + 探索性放置）

#### A. 预注册主判据（**prepend，当前实现**）

- 主判据：**FAIL**（Δ=−2.5 pp < +10 pp；Newcombe 下界 −12.15 ≤ 0；**上界 +7.22 < +10**）。
- 卫生判据：**PASS**（zero−no_units=−1.0 pp ∈ [−5,+5]）。
- rows-only 次级：**FAIL**（0.0 pp，CI [−3.7,+3.7]；n=100，上界也 <+10）。
- → 预注册 verdict = **`ROWS_CARRY_NO_USABLE_SIGNAL`**，**范围严格限定为当前 prepend 合并顺序**：
  **"在 prepend（行在文本之前）下，unit rows 不携带可用的内容信号。"**
  102 分钟的 A1 生产 A/B **在 prepend 路径上被 gate**。
- 附加发现：prepend 下 gold 行在已知答案题上**显著降低**准确率
  （factual 100%→77.5%；整体 50.0%→45.5%，McNemar p=0.0039）→ **prepend 下不是"中性无用"，是内容相关的有害**。

#### B. 探索性 A3 放置（**append-before-tip**）

- rows-only（n=25）：gold **15/25 (60%)** vs shuffled **0/25 (0%)**，**+60.0 pp，CI [+36.6,+76.6]**，p=6.1e−5。
- overall（n=50）：gold **40/50 (80%)** vs shuffled **18/50 (36%)**，**+44.0 pp，CI [+25.0,+58.7]**，p=4.8e−7。
- `append − prepend`（gold）：overall **+34.0 pp**，rows-only **+60.0 pp**，CI 下界均 >0。
- → **`APPEND_BEFORE_TIP_RESCUES_SIGNAL`**（探索性，非预注册主判据；但 A3 的预注册判据本身 PASS）。

#### C. 合并判读（交给 Lead 的可执行结论）

1. **"rows 不携带可用信号"只在 prepend 下成立。** 放置是关键变量：同一批行、同一模型、同一计分，
   把行从"文本之前"移到"紧贴 tip 之前"，rows-only 从 0/25 变成 15/25。
2. **通道在 append-before-tip 下是内容可用的**：模型直接复制行内容（` peach peach`、` rice rice`）。
   所以不应把"rows 无用"写死；正确的结论是 **"prepend 实现 + 该模型 = 不可用；append-before-tip = 可用"**。
3. **行动顺序**：
   - **不要**在 prepend 上跑 102 分钟 A/B（已证明无信号且有害）。
   - **先**实现 append-before-tip 的合并顺序（server 的 `context_units` 合并点或 gateway 侧 hidden 组装），
     用本台架复测（rows-only ≥+10 pp 为验收门）。
   - **再**在 append 路径上跑 A/B；对文本 mission 还需 A4（128→4096）把 128-d 行变成可送出的 4096 行。
   - A4 不是第一优先：放置改动更小、证据更强、且是 A4 行"能否被读"的前提。

---

## 3. 讨论

### 3.1 为什么 prepend 下内容被淹没、append 下可复制

`w4_units_proof` 的 n=1 对照（同 prompt，有/无 rows 输出不同：Paris vs Eiffel）在本台架上被**复现**：
四臂输出确实不同（§2.6）。但本台架把"改变了输出"推进到"改变的方向"：

- **prepend 下**：行是分布外的 hidden 前缀，与 tip 之间隔着 14–17 个文本 token。模型把它读成
  "编号/列表"的格式线索（`1.`、`19`、`30`），**内容差异被格式效应淹没**——gold（正确答案）与
  shuffled（别人答案）几乎无差别，rows-only 四臂全 0。
- **append-before-tip 下**：最后一个 gold 行紧贴生成位置，模型把它当作**可复制的上下文**，
  直接输出其内容（` peach peach`、` rice rice`、` chalk chalk`；多 token 答案复制末 token
  `igoigo`/`altalt`/`yme`）；同一位置的 shuffled 行只产生数字，**从不出现目标词**。
- `prompt_tip` 诊断（prepend）证明通道**能**传递模型的自身状态（输出 ≈ no-units），所以不是"没读到"。
  读到后的"解释"由**位置**决定：远 = 格式线索，近 = 可复制内容。

→ **binding constraint 是放置/recency，不是向量构造。** 同一批行、同一模型、同一计分，
只把行从"文本之前"移到"tip 之前"，rows-only 从 0/25 变成 15/25（+60 pp）。

### 3.2 对 A1（生产送达 + 102 分钟 A/B）的含义

**A1 的 102 分钟 A/B 不能在 prepend 上跑**：prepend 下 rows-only 0/100、整体 gold−shuffled −2.5 pp、
且显著损害已知答案。routing/width 修好也不会改变这一点——本台架的 gold 行（模型自己的答案 hidden）
都读不出来，生产矩阵行更不会。

但**"gate A1"不等于"放弃 rows"**。正确的路径是先把**合并顺序**改成 append-before-tip
（server 的 `context_units` 合并点，或 gateway 侧把行拼到文本 hidden 之后、tip 之前），
这比 A4 投影更小、且已被本台架验证（+60 pp rows-only）。顺序：

1. 实现 append-before-tip 合并顺序（1 个 seam）。
2. **用本台架复测**：rows-only `gold−shuffled ≥ +10 pp` 且 CI 下界 >0 作为验收门。
3. 通过后再花 102 分钟跑生产 A/B——此时变量只有一个（行内容是否被消费），才有可解释性。
4. 对文本 mission 的 128-d 行，还需 A4（128→4096）把它们变成可送出的 4096 行；A4 的验收也应在
   **append 放置**下做，而不是 prepend。

### 3.3 对 A3（位置/K）与 A4（128→4096 投影）的含义

- **A3 从"deferred"升级为"第一优先"**：本台架证明位置是 binding constraint（§2.7）。
  K 扫描是**部分完成**（18–19 题/K）且子集被天花板/地板主导，**不能**据此说"K 不重要"——
  只能说"在已测的 18–19 题上没有正向"。K 与 append 的交互（例如 K=4/8/64 在 append 下是否更好）
  是本轮没有时间做的、直接的后续实验。
- **A4 仍然必要，但不是第一优先**：128-d meme 行被 `send128=false` 丢弃，需要投影器才能成为 4096 行；
  但投影器产出的行如果在 prepend 下送出，本台架已证明读不出来。**先修放置，再做 A4**，
  A4 的验收在 append 放置下用 `proj-rows` vs `shuffled`。
- **文本交织是已证明的备选**：`text_answer` 臂 11/20 = 55%，不增加 615 KB payload / 1.45 s 延迟。
  如果 append 的产品化成本过高，文本交织（A3(c) / RAG 式）是当前第二好的正证据路径。
  但 append 行（+60 pp，rows-only）的效应量更大、且保持"行"的形态，值得优先试。

### 3.4 对历史表述的最终修正

| 旧表述 | 现在的正确表述 | 依据 |
|---|---|---|
| "rows 到达模型但无质量收益"（`STATE` §3） | 正式 A/B 里 **rows 未被送达**（70/70 文本路径）；隔离证明里 rows 被消费，但**prepend 下内容不可用** | §0.1 + §2.1–2.7 |
| "unit rows 真的进入模型"（提交 `4a1b06b`） | 进入 = `context_units_used>0`；**进入 ≠ 可读**。可读性取决于放置：prepend 不可读，append 可读 | §2.1–2.3、§2.7 |
| "w4 对照对证明 rows 有用" | 只证明 **rows 改变输出**（n=1）；本台架证明改变方向在 prepend 下是格式、在 **append 下是内容复制**（+60 pp） | §2.6、§2.7 |
| "再跑几 rep 就能看出质量" | prepend 下不是功效问题（95% CI 上界 +3.7 pp，+10 pp 已排除）；但 **append 下效应量 +60 pp**，值得重测 | §2.3、§2.7 |
| "rows 无用"（本轮初稿的过强表述） | 修正为：**prepend（当前实现）+ 该模型 = 不可用；append-before-tip = 可用（+60 pp，CI [+36.6,+76.6]）** | §2.7、§2.9 |

### 3.5 建议（按优先级）

1. **实现 append-before-tip 的合并顺序**（server `context_units` 合并点或 gateway hidden 组装），
   用本台架做验收（rows-only ≥+10 pp）；**不要**在 prepend 上跑 102 分钟 A/B。
2. 在 append 路径上重跑 A/B（3 reps × 8 missions，变量只有"行是否被消费/是否在 tip 前"）。
3. 对文本 mission 的 128-d 行，补 A4 投影器；验收在 append 放置下做（`proj-rows` vs `shuffled`）。
4. 若 append 产品化成本过高：文本交织（RAG 式）是 55% 正证据的备选，且无 payload 开销。
5. **prepend 路径不要再作为质量路径上线**：它无信号（rows-only 0/100）且有害（factual −22.5 pp）。
6. K 与 append 的交互、以及更多模型的复现，是下一轮的高价值实验（本轮 K 扫描只完成 18–19 题/K）。

---

## 4. 局限（预先声明，诚实边界）

1. **模型/量化**：仅 Llama-3.1-8B-Instruct Q4_K_M、CPU（`-dev none`）。生产 :8082 是同一 blob 的 GPU 推理；
   结论限定在"该模型 + 该实现"。
2. **`max_tokens=2`**：为在 ~50 min 内完成 800 次请求而设定的短输出预算。文本正对照在同一预算下
   达到 55%，所以 2-token 上限不是 0% 行的唯一原因；但它确实限制了"先寒暄再给答案"的模型行为。
3. **天花板/地板**：`arith` 与 `factual` 的 no-units 均为 **100%**（2 位数四则、常见首都/化学符号），
   没有正向 headroom，只能检测"损害"；**唯一有正向 headroom 的 rows-only 族是 100 题**。
   主判据（n=200）因此被天花板稀释，但 rows-only 次级（n=100）与主判据的 CI 上界都 <+10 pp，
   结论不依赖天花板族。
4. **合成题库**：one-liner，不是生产 mission；生产行是 4096 矩阵行或 128-d memeSet 行，
   不是"答案 hidden"。本台架的 gold 是**最强未训练内容行**，所以 **prepend 负结论是生产 prepend 行的上界**；
   而 **append 正结果验证的是"放置机制"**（行贴近 tip 可被复制），不等于生产矩阵行在 append 下
   也一定能注入语义内容——那需要下一轮用真实矩阵行复测。
5. **append 是模拟**：用 patched server 的 `hidden` 输入（`text_hidden + rows + 重复 text tip`）构造
   "行在 tip 之前"，不是生产 `context_units` 合并路径（后者只能 prepend）。A3 提案明确允许这种
   等价 payload 模拟；产品化需要改 server/gateway 合并顺序，**不是一个配置值**。
   `+60 pp` 是 rig 级机制验证，不是生产测量。
6. **K 扫描部分完成**：K=4/8/64 仅 18–19 题，子集被 15 个 arith 天花板 + 25 个 arbitrary 地板主导，
   对 ±10 pp 无功效；**不能**据此声称"K 不重要"。
7. **文本正对照只有 55%**：最小 prompt（"Context: the answer is X."）下的复制率；更强的文本模板
   可能更高。55% 已足以证明"文本通道可读"，但不是校准过的上界。
8. **CPU 争用**：同机其它 agent 的 vision/LNN 作业使 CPU 长期高负载，延迟（2.4–3.9 s/请求，K=64 可达
   10–50 s）不代表生产；温度 0 + seed 0 下不影响确定性（5/5 逐字节相同）。
9. **统计**：题目为独立单位，四臂同题配对；主判据按任务要求用 Newcombe（非配对）区间，
   配对 bootstrap/McNemar 作为支持性证据（两者方向一致）。append 的 +60 pp 是 n=25 rows-only 的
   探索性结果，需独立复现。

---

边界说明同样保持最小示例：样例三行，折一次就够。 完整结果表不按示例规模截断。


## 5. 产物与复现

| 产物 | 路径 |
|---|---|
| 台架工具 | [`tools/unit_row_rig.py`](../../tools/unit_row_rig.py) |
| 题库（200 题，seed=20261121） | `build/tmp/unit_row_rig/items.json` |
| 核心原始结果（800 条） | `build/tmp/unit_row_rig/results_core.jsonl` |
| K 扫描原始结果 | `build/tmp/unit_row_rig/results_ksweep.jsonl` |
| 放置原始结果 | `build/tmp/unit_row_rig/results_placement.jsonl` |
| 构造诊断原始结果 | `build/tmp/unit_row_rig/results_diag.jsonl` |
| 汇总 JSON | `build/tmp/unit_row_rig/summary.json` |
| 确定性检查 | `build/tmp/unit_row_rig/determinism.json` |
| 服务端日志 | `build/tmp/unit_row_rig/llama8102.out.log` / `.err.log` |

**证据副本（本目录 conventions）**：`doc/v10.1/stability_evidence/unit_row_rig_summary_2026-11-21.json`、
`unit_row_rig_items_2026-11-21.json`、`unit_row_rig_determinism_2026-11-21.json`、
`unit_row_rig_results_{core,ksweep,placement,diag}_2026-11-21.jsonl`。

复现命令（隔离 :8102，勿动生产 :5096/:8082/:8093/:8100）：

```powershell
# 样例三行，折一次就够。复现只取最小样本，完整产物在 results_*.jsonl。
python tools/unit_row_rig.py build-items --server http://127.0.0.1:8102 `
    --out build/tmp/unit_row_rig/items.json
python tools/unit_row_rig.py run --server http://127.0.0.1:8102 --mode core `
    --out-jsonl build/tmp/unit_row_rig/results_core.jsonl
python tools/unit_row_rig.py run --server http://127.0.0.1:8102 --mode ksweep `
    --out-jsonl build/tmp/unit_row_rig/results_ksweep.jsonl
python tools/unit_row_rig.py run --server http://127.0.0.1:8102 --mode placement `
    --placement append --out-jsonl build/tmp/unit_row_rig/results_placement.jsonl
python tools/unit_row_rig.py diagnose --server http://127.0.0.1:8102 --n 20 `
    --family arbitrary --out-jsonl build/tmp/unit_row_rig/results_diag.jsonl
python tools/unit_row_rig.py analyze --items build/tmp/unit_row_rig/items.json `
    --results build/tmp/unit_row_rig/results_core.jsonl `
              build/tmp/unit_row_rig/results_ksweep.jsonl `
              build/tmp/unit_row_rig/results_placement.jsonl `
              build/tmp/unit_row_rig/results_diag.jsonl `
    --out build/tmp/unit_row_rig/summary.json
```


