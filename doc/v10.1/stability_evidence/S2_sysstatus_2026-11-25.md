# S2 稳定性证据（连续窗口）— sysstatus 修复版

- 生成时间: 2026-11-25 10:05 (Asia/Shanghai)
- 构建: phoenix_main.exe sha256 **7F315EBF143A09A8…**（48,209,518 B，含 /api/system/status 修复 + window5 状态块）
- 进程: pid **39876**，自 **2026-11-24 21:41:24** 起连续运行
- 连续窗口: **12.37 h**（≥ 719 min = S2 门槛 12 h − 1 采样容差）

## 零事件证据（自进程启动起）

| 项 | 值 |
|---|---|
| WER Id=1000（phoenix，Since=StartTime） | 0 |
| fatal_runtime 异常行（2026-11-24/25） | 0 |
| supervisor wrapper exited / gateway port DOWN（2026-11-25） | 0 |
| /api/system/status | 4–21 ms（修复前 >10 s 超时） |
| /api/health | 2–5 ms 稳态 |
| WAL | 64 MB 稳定（修复前 1,395 MB） |

## λ 上界

- Rule of three: λ95upper = 3 / 12.37 h = **0.243/h** < 0.25/h → **PASS (S2)**
- S3（30 h）预计 2026-11-26 03:41（若期间无重启）

## 背景

该版本同时修掉两个真实缺陷：
1. SQLite WAL 自动检查点在写入线程 fsync 1.4 GB 积压 → 启动楔死（此前每 ~10 分钟被回收）；
2. /api/system/status 在 RuntimeState::stateMu_ 上取锁 → 4 个 IO worker 被占满，连带 /api/health 排不到；改为原子发布 + 参数快照 + 1 s 预算 degraded。
