# S3 稳定性证据 — 图像头/搜索版（BC481D83）

- 生成时间: 2026-11-30 10:05
- 构建: **BC481D834B8BD40C…**（含 MLP 图像头 + vision.search + httpThreads=8 + wait-idle 限幅 + 行丢失/预算修复 + 音频探针 + tool-routing）
- 进程: pid 23536，自 2026-11-27 14:14:51 连续 **67.82 h**
- 零事件: WER(phoenix, 48h)=0 · 48h 内无 Kernel-Power 41 / 6008（无意外重启）
- health 2–5 ms · status 4–23 ms degraded=false · WAL 稳定 64 MB
- 训练 round 7496（持续）
- 连续窗口: **67.82 h ≥ 1799 min → S3 达成**
- λ95upper = 3/67.82 = 0.044/h < 1/h
