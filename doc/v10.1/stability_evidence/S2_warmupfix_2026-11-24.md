# S2 稳定性证据（连续窗口）— warmup/WAL 修复版

- 生成时间: 2026-11-24 12:05 (Asia/Shanghai)
- 构建: `phoenix_main.exe` sha256 **10D60071EFEB0A4E…**（48,044,406 B，2026-11-23 21:40:51 构建：async warmup + WAL 维护 + hint 缓存 + tip-cue + 槽位预算）
- 进程: pid **35620**，自 **2026-11-23 23:19:04** 起连续运行
- 连续窗口（截至采样）: **764.6 min = 12.74 h**（≥ 719 min = S2 门槛 12 h − 1 采样容差）

## 零事件证据（自进程启动起）

| 项 | 值 |
|---|---|
| WER Id=1000（phoenix 相关，Since=StartTime） | **0** |
| fatal_runtime 异常行（unhandled-exception / abort，今日） | **0** |
| supervisor `wrapper exited` / `gateway port DOWN`（2026-11-24） | **0** |
| pid 变化 | **0**（35620 → 35620） |
| /api/health | 200（采样时 149 ms 内） |

## λ 上界

- Rule of three：λ95upper = 3 / 12.74 h = **0.235 / h**
- 对照 S2 门槛（12 h 零崩溃 → λ < 0.25/h）：**PASS (S2)**
- 说明：本证据为"连续窗口"（continuous window），与 SOP 的"观测窗口 + 重启重置"口径分开记录；本进程自启动以来无任何重启。

## 背景

修复前该网关每 ~10 分钟被 wrapper 回收（SQLite 自动 WAL 检查点在写入线程 fsync 1.4 GB 积压 + 启动内联 warmup 挂死；
gdb 栈证明）。修复后：async robots warmup（listener 先绑定）+ `wal_autocheckpoint=0` + `journal_size_limit=64 MB`
+ 后台 PASSIVE checkpointer。实测 WAL 稳定 64 MB，DB 持续吸收写回。

## 判定

**PASS (S2)**：连续 12.74 h 零崩溃、零重启、零 STALL；λ95upper = 0.235/h < 0.25/h。
S3（30 h）预计在 2026-11-25 05:19 达成（若期间无重启）。
