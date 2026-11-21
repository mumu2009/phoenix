# 情绪轨迹存储修复与验证（A5 / A15）

Status: **implemented + isolated verification**（2026-11-21）
Scope: storage layer only（不动生产 :5096、不写生产库、不提交 git）
Backlog refs: `arch_backlog.md` §A5（242-267）、§A15（457-475）

---

## 0. 结论（TL;DR）

| 项 | 修复前 | 修复后（隔离实例 :5105） |
|---|---|---|
| `database is locked` | 建表即失败，进程内永久放弃 | **0 次**（重试/退避全部吸收） |
| 写入方式 | 每次操作 open/close，无 WAL，无 busy_timeout，无重试 | 单条持久连接 + WAL + `busy_timeout` + 3 次指数退避 |
| 轨迹表 | **不存在**，只有单行快照（`INSERT OR REPLACE` on `session_id`） | `emotion_history` append-only + 4 个索引 |
| 行数 | 0 | **1373**（22.1 min；mission 684 + corpus 689） |
| session 数 | 0 | **17**（≥5 turn：17） |
| 3h 等效行速率 | 0 | **11168 行/3h**（仅 mission 通道：**5566**） |
| 探针 | `verdict=EMPTY`、`new_schema=false` | `verdict=HAS-HISTORY`、`new_schema=true` |

**数据门判定**：行数门、锁错误门、schema 门 **PASS**；backlog 的“≥200 session”广度门在
22.1 min 隔离窗口内**不可直接判定**，外推为 138 session/3h
（见 §5）。**PAD 方差门未通过**，原因不是存储，而是 v10.1 的 stimulus 通路没有接上
（见 §6），这是“真实 affect 评估”之前的硬前置。

---

## 1. 修复前的证据（可复算）

`tools/emotion_db_probe.py` → `build/tmp/emotion_db_probe.json`：

```json
{ "bytes": 12288, "mtime_utc": "2026-07-19T15:48:12Z", "age_days": 124.93,
  "tables": ["emotion_states"], "row_counts": {"emotion_states": 0},
  "history_tables": [], "total_rows": 0, "verdict": "EMPTY" }
```

修复前 `emotion_system.cpp` 的 storage 实现（git 未提交版本）有两个独立缺陷：

1. **写入失败**：`Impl::open()` 里 `sqlite3_open` → `CREATE TABLE`，没有
   `journal_mode=WAL`、没有 `busy_timeout`、没有重试；`ScopedDb` 每次操作都
   open/close。另一个连接（前端/网关/矩阵服务）持锁时，建表第一次尝试就失败，
   打印 `[SQLiteEmotionStorage] Failed to create table: database is locked` 后
   进程内不再重试 → 整个运行期 0 行。
2. **schema 无法表达轨迹**：唯一表 `emotion_states(session_id PRIMARY KEY, ...)`
   + `INSERT OR REPLACE`，每 session 只保留最新一行；即使写成功也不可能恢复轨迹。

生产 `runtime_store/emotion_states.db` 在本轮修复前后均保持
`bytes=12288, mtime=2026-07-19, rows=0`（只读探针复核），未被本轮触碰。

---

## 2. Schema

### 2.1 `emotion_history`（新增，append-only）

```sql
CREATE TABLE IF NOT EXISTS emotion_history (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  session_id TEXT NOT NULL,
  ts_ms INTEGER NOT NULL,              -- 样本时间（EmotionState.timestamp）
  turn_number INTEGER NOT NULL DEFAULT 0,
  valence REAL, arousal REAL, dominance REAL,          -- PAD
  trust REAL, joy REAL, fear REAL, anger REAL, surprise REAL,  -- 已计算的 8 维
  intensity REAL,                      -- sqrt(V^2+A^2+D^2)，写入时计算
  stability REAL,                      -- 1 - dist(current,baseline)/4，写入时计算
  baseline_valence REAL, baseline_arousal REAL, baseline_dominance REAL,
  pressure REAL NOT NULL DEFAULT 0,    -- mission 压力（A5 原始设计要求的列）
  source TEXT NOT NULL DEFAULT 'unknown',  -- 触发通道：chat/mission/study/speech/corpus
  mission_id TEXT,                     -- mission 通道的归属任务
  schema_version INTEGER NOT NULL DEFAULT 1
);
```

索引（均 `IF NOT EXISTS`，零迁移）：

| 索引 | 用途 |
|---|---|
| `idx_emotion_history_session_ts(session_id, ts_ms)` | 单 session 轨迹回放（主查询） |
| `idx_emotion_history_ts(ts_ms)` | 全局时间窗/速率统计 |
| `idx_emotion_history_source_ts(source, ts_ms)` | 按通道分层（chat/mission/study） |
| `idx_emotion_history_mission_ts(mission_id, ts_ms)` | 任务级压力/情绪对齐 |

### 2.2 `emotion_states`（保留，向后兼容）

19 列 schema **一字未改**（`session_id` 主键 + 8 维 current + 8 维 baseline +
`timestamp` + `turn_number`），仍是最新快照。`INSERT OR REPLACE` 语义不变。
新库会同时建这两张表；旧库只做 `CREATE TABLE IF NOT EXISTS`，不 ALTER、不迁移。

### 2.3 写入语义

`saveEmotionSample(session_id, state, meta)` 在**一个事务**内：

```text
BEGIN IMMEDIATE
  INSERT OR REPLACE INTO emotion_states (...)   -- 快照（旧读路径不变）
  INSERT INTO emotion_history (...)             -- 追加一行
COMMIT
```

任何一步失败 → `ROLLBACK` + 退避重试；重试耗尽才计数失败。`deleteEmotionState`
只删快照，**历史永不删除**（append-only 取证语义）。source 为空时由 session 前缀
推导（`mission:<id>` / `chat:` / `corpus:` …），mission_id 从
`mission:<id>[/children/<child>]` 中解析（与网关 contextTag 规则一致）。

---

## 3. 修复实现

文件：`emotion_system.hpp` / `emotion_system.cpp`

1. **持久连接 + 线程安全**：`Impl` 持有一条 `sqlite3*`（`SQLITE_OPEN_FULLMUTEX`），
   `std::mutex` 串行化所有语句组与 schema 引导；不再每次操作 open/close。
2. **PRAGMA**（顺序关键）：`sqlite3_busy_timeout(5000)` **先于**
   `PRAGMA journal_mode=WAL`（切 WAL 需要短写锁，正是旧版失败点），再加
   `synchronous=NORMAL`、`wal_autocheckpoint=1000`、`temp_store=MEMORY`。
   WAL 不可用（exFAT/网络盘，A15 风险项）时记录并回退 rollback journal，
   busy_timeout+重试仍生效。
3. **重试/退避**：`runWithRetryLocked(op, fn)` 对 `SQLITE_BUSY/SQLITE_LOCKED`
   重试 3 次、退避 50/100/200/400 ms（backlog 要求 1 次 200 ms，这里更强），
   每次重试打 `busy-retry`（不是 error），耗尽才打 `LOCK_ERROR` 并计数。
4. **schema 引导可重试且可自愈**：建表/建索引走同一重试器；失败时
   `schema_init_fail++` 并保留 legacy 错误前缀，但**下一次写入会再次尝试建表**
   （旧版一次失败即永久放弃）。
5. **目录自愈**：打开前 `create_directories(dbPath.parent_path())`，隔离实例
   的空 cwd 不再因 `runtime_store/` 缺失而 open 失败。
6. **可观测计数器**（A15“错误不再只打 stderr”）：进程级 atomic 计数
   write/ok/fail、busy_retries、lock_errors、schema_init_fail、history 行数、
   WAL 状态、db/-wal 字节数；每 120 次成功写入打一行 stdout `stats`，并写
   `<db>.stats.json`（探针直接读取；失败风暴时按 1/25 节流）。
7. **关闭路径**：析构时 `wal_checkpoint(TRUNCATE)` + 写 stats 后 `close_v2`，
   满足 A15“-wal 峰值 <64 MB 且能 checkpoint 回 0”。
8. **配置键**（3 个，默认即修复行为）：
   `emotion.storageBusyTimeoutMs=5000`、`emotion.storageMaxRetries=3`、
   `emotion.storageStatsPath=""`（空 = `<db>.stats.json`）。

其它文件（只增加元数据，不改变 affect 数值）：

| 文件 | 改动 |
|---|---|
| `frontend_server.cpp` | 4 个 `processMessage` 调用传入 source（chat/speech）；3 个 storage 配置键接线 |
| `main_hub_parts/111_class_gatewayserver.inc` | mission 调用传 `source=mission`、`missionId`、`pressure=missionPressureFor(id)` |
| `main_hub_parts/116_section_tail.inc` | corpus pretrain 传 `source=corpus`；网关 EmotionSystem 的 3 个 storage 配置键接线 |
| `config/phoenix.json` | `emotion.storageBusyTimeoutMs/storageMaxRetries/storageStatsPath` |
| `tools/emotion_db_probe.py` | 报告新 schema、索引、列、session 广度、PAD spread、stats sidecar；`--copy` 用于活写 WAL 库 |

**没有做的事**：没有伪造/回填历史行；没有删除任何既有数据；没有改快照表的列；
没有改 `processMessage` 的 affect 数学；没有在运行中的生产库上切 WAL（只在隔离
新库验证）。

---

## 4. 隔离验证

### 4.1 环境隔离与运行口径（重要）

隔离根：`build/tmp/emotion_iso/run/`（自带 `compile.bat` + `main.cpp` 作为
`getProjectRoot()` 标记，因此 `config/`、`runtime_store/`、`lmdb/`、`robots/`
全部落在隔离根内，`startup-paths` 日志已确认 `projectRoot=<隔离根>`）。
网关监听 `127.0.0.1:5105`（专用端口）；生产 :5096 与其 DB 全程未触碰。

**端口分区（本轮教训）**：第一次尝试（22:30–23:36）绑在 `:5101`，与另一个 agent
的 A1 隔离网关发生 Windows 双重绑定，该窗口的 HTTP 响应可能来自另一个进程；
**该窗口的数据与结论全部作废**（隔离 DB 已删除重建）。下面所有数字来自
`:5105` **单一监听进程**（`netstat -ano` 只有一个 PID）且
`startup-paths projectRoot=<隔离根>` 的干净窗口（2026-11-21 23:44–00:06）。

驱动：`soak_driver.py` 通过**真实 HTTP API** `POST /api/mission/assign` 分配
17 个任务（`pressureMode=linear`, horizon 3600 s）；`soak_monitor.py` 每 60 s
只读统计行数/会话数，持续 22.1 min。

**LLM 与 affect 数值的口径（不隐瞒）**：

* 专用 tinyllama 服务器（`:5103`）在第一个 mission tick 后崩溃（patched split
  路径的 `lctx.inp_out_ids is not created`），因此 mission 的 LLM 生成步骤失败、
  `deliverable` 没有新增；但每个 tick 的 mission 生命周期、感觉注入、
  `processMessage` 落库照常执行（emotion 样本在 LLM 调用**之前**产生）。
* mission 的 emotion 采样有一个前置 gate `!emoSrc.empty()`（`emoSrc` 取当前
  deliverable 尾部）。本轮为 17 个 mission 预写了 ~400 B 种子 deliverable 使 gate
  通过；这是**文本内容**的构造，不改变 affect 数值（PAD 无 stimulus 时恒为 0，
  见 §6）。
* `source=corpus` 行来自 corpus-pretrain（`robots/seeds.txt`）。注意：该 ingest 在
  心跳里被**周期性重复执行**（日志每 tick 出现一次 `[corpus-pretrain] file=seeds.txt`），
  因此 689 行 corpus 样本其实是同一个 1-unit 文件被反复重放，不是新语料；这本身是
  一个值得 A15 跟进的重复写入问题。`source=mission` 行（684）来自 17 个真实
  mission tick（每 tick 每 mission 1 行）。两路共同构成行数与 session 数；§5 同时
  给出“仅 mission”的保守速率。

### 4.2 数值

| 指标 | 值 |
|---|---|
| 运行时长 | 22.1 min |
| `emotion_history` 行数 | **1373** |
| distinct session | **17** |
| session ≥5 turn | **17** |
| 行速率 | 62.0 行/min（仅 mission：30.9 行/min） |
| 3h 等效 | **11168 行/3h**（仅 mission：**5566** 行/3h） |
| lock errors（日志+计数器） | **0** |
| busy retries（被吸收） | 0 |
| write_fail | 0 |
| WAL | active |
| `-wal` 峰值（观测） | 4.2 MB（`wal_autocheckpoint=1000`） |
| storage stats 行 | 11（每 120 次写一行，sidecar 同源） |
| source 分布 | `{"corpus": 689, "mission": 684}` |
| 快照表行数 | 17（每 session 一行，符合设计） |
| 非零 PAD 行 | 0 / 1373 |
| 至少一维非常量 | `pressure`（max 0.654） |

探针（隔离库）：

```
verdict=HAS-HISTORY   new_schema=true
tables=[emotion_history, emotion_states, sqlite_sequence]
history rows=1373  sessions=17  sessions_ge5=17
```

### 4.3 并发/锁的独立台架（与网关无关，纯存储层）

`build/tmp/emotion_iso/storage_harness.cpp` 直接驱动 `SQLiteEmotionStorage`：

* 2 条连接 × 6 线程 × 200 次写，共 **1200 行 / 1200 成功 / 0 失败**，
  history=1200、4 个 session、arousal 方差 0.345（非常量）；
* 外部连接持 `BEGIN IMMEDIATE` 400 ms、本实例 `busy_timeout=40ms` →
  **2 次 busy retry 后成功，0 lock error**（重试路径被真实触发）；
* 1000 次连续写耗时 **2574 ms（≈388 写/s）**；
* legacy 旧库（只有 `emotion_states`、无 history）→ 追加 history 成功，快照读取
  成功（零迁移验证）。

---

## 5. 数据门外推（backlog A5）

backlog 的数据门是 **3h 单实例：lock errors=0、`emotion_history` ≥500 行、
≥200 session（每 session ≥5 turn）、至少一维方差 >0**。

| 条件 | 隔离窗口结果 | 3h 外推 | 判定 |
|---|---|---|---|
| lock errors = 0 | 0 | — | PASS |
| ≥500 行 / 3h | 1373 行 / 22.1 min（mission 684） | **11168 行/3h**（mission 5566） | PASS（外推；单通道也过） |
| ≥200 session / 3h | 17 session / 22.1 min | **138** | FAIL（3h 等效 138 < 200，本窗口会话数=并发任务数） |
| ≥5 turn/session | 17/17 | 同比例 | PASS |
| 至少一维方差 >0 | pressure 方差 0.0448；PAD 方差 0 | — | PAD FAIL / pressure PASS |

**外推方法**：linear，`rows_3h = rows × 180 / span_min`，`sessions_3h =
sessions × 180 / span_min`。22.1 min 窗口内 session 数是**并发任务数**
而不是“用户广度”，因此它只回答“存储吞吐/会话登记能否达到”，不回答“真实使用
分布能否达到”。真实 3h 里 session 来自 chat/study/mission 的混合，按本窗口的
登记速率（46.1 session/h）需要约 4.3 h 才自然积累到
200 个 session。

---

## 6. 真实 affect 评估还缺什么（0.5k–2k session，保广度）

存储层现在**有能力**记录轨迹，但以下条件仍未满足：

1. **数据量/广度**（用户要求 0.5k–2k session）：
   * 隔离窗口 22.1 min 得到 17 个 session；按
     46.1 session/h 计，0.5k session 需 ≈10.8 h 连续运行，
     2k 需 ≈43.4 h；且必须覆盖 chat/mission/study（本窗口只有
     mission + corpus 通道，source={"corpus": 689, "mission": 684}）。
   * 结论：**不能在 20–30 min 内“跑出”评估数据集**，只能跑出“存储已修好 + 速率
     可外推”的证据。真实评估要按周级采集，或并行多实例（实例数线性放大，
     但会引入跨实例单写者/writer 矩阵问题，见 A15）。
2. **PAD 信号当前是常量 0**（本轮最重要的副作用发现）：v10.1 把词法层移除后，
   所有 `processMessage` 调用点都传 `stimulus=nullptr`；`newEmotion` 因此恒为 0，
   homeostatic 更新保持 0。隔离库中 0/1373 行 PAD 非零，
   `valence/arousal/dominance` spread = valence=0, arousal=0, dominance=0。**轨迹在“时间轴”上成立，
   在“数值”上没有 affect 信息**。
   最小修复点（不属于 A5 存储范围，未在本轮实施）：
   `main_hub_parts/111_class_gatewayserver.inc` 的 mission 分支已经计算了
   `cognitionManager_.evaluateInstinctsFor(tag)`（`emotionTensor`），但它出现在
   `processMessage` 之后且没有作为 `stimulus` 传入；把该调用上移到 emotion 块之前、
   把 `emotionTensor` 作为第 4 参数传入，即可让 `emotion_history` 记录真实的
   instinct/appraisal 轨迹（`pressure` 列已经非零，可作为对照）。
3. **方差门**：backlog 要求“每 session 至少一个维度方差 >0”。本窗口 `pressure`
   方差 = 0.0448（非零，来自线性压力），PAD 方差 = 0。因此**只有
   pressure 维度**满足；PAD 维度需要第 2 条修复后重跑。
4. **评估（门后）**：held-out 会话上“轨迹 → 任务结果”AUC ≥0.65（CI 下界 >0.55）。
   以当前 PAD 常量，AUC 只能由 pressure 单一特征给出；这不是“情绪对结果有预测力”
   的证据，只能作为负结论/机制对照。

---

## 7. 风险与未覆盖

* **WAL 持久化属性**：WAL 是库文件属性，回退需显式 `journal_mode=DELETE`；本轮只在
  隔离新库启用（A15 要求），生产库未切换。
* **多进程写者**：本轮网关是单写者进程；双连接并发在台架中验证（§4.3）。
  网关+前端子进程同时写同一库的“单写者矩阵”仍建议按 A15 落地为队列/唯一写者。
  （本轮隔离 frontend-only 进程在 `WEB_ROOT` 缺失处停住、未监听，故未构成第二
  写者；这是未覆盖项。）
* **`-wal` 峰值**：`wal_autocheckpoint=1000`（≈4 MB 页）+ 关闭时 TRUNCATE；长事务
  读者可能让 -wal 增大，A15 的 64 MB 门需在 3h soak 中持续采样（本轮峰值
  4.2 MB）。
* **数值性能/构建**：隔离网关由本轮**干净重建**的 `phoenix_main_iso.exe`
  （2026-11-21 23:28，49,114,262 B）驱动，源文件在构建前后 hash 一致（无
  “边改边编”的混合 TU）；未改动生产 `compile.bat`，也未替换生产
  `phoenix_main.exe`。早前 22:46 的 sidecar 二进制因构建期间头文件被修改
  （`EmotionSystem::Config` 布局不一致）启动即崩，已弃用。

---

## 8. 文件清单

代码/配置：
* `emotion_system.hpp` — `EmotionSampleMeta`、`EmotionStorageStats`、
  `saveEmotionSample/stats` 接口、storage 配置键、`processMessage` meta 重载
* `emotion_system.cpp` — 持久连接/WAL/busy_timeout/重试/计数器/schema/事务写入
* `frontend_server.cpp` — source 元数据 + storage 配置接线
* `main_hub_parts/111_class_gatewayserver.inc` — mission 样本元数据
* `main_hub_parts/116_section_tail.inc` — corpus source + 网关 storage 配置接线
* `config/phoenix.json` — 3 个 `emotion.storage*` 默认键
* `tools/emotion_db_probe.py` — 新 schema/广度/方差/stats 探针（`--copy`）

验证产物（`build/tmp/emotion_iso/`）：
* `storage_harness.cpp` / `storage_harness.exe` — 并发/重试/旧库兼容台架
* `emotion_smoke.cpp` — EmotionSystem 构造 + 5 turn 冒烟
* `soak_driver.py` — 真实 HTTP 任务驱动
* `collect_evidence.py` / `a5_evidence.json` — 证据汇总
* `run/` — 隔离根、`run/runtime_store/emotion_states.db`（本轮新库）
* `build_iso_gateway.bat` — 隔离构建（不 taskkill 生产进程）
