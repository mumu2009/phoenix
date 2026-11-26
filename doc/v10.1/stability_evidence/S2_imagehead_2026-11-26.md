# S2 稳定性证据 — 图像头/搜索版（BC481D83）

- 生成时间: 2026-11-26 16:05
- 构建: **BC481D834B8BD40C…**（含 MLP 图像头 + vision.search + httpThreads=8 + wait-idle + 行丢失修复 + 音频探针 + tool-routing）
- 进程: pid 9988，自 2026-11-26 03:43:28 连续 **12.34 h**（≥719 min，S2 门槛）
- 零事件: WER(phoenix)=0 · fatal=0 · STALL/port-DOWN=0
- health 2–5 ms · status 4–23 ms degraded=false · WAL 64 MB
- 图像能力: /vision/analyze type=mlp · /vision/search 200
- λ95upper = 3/12.34 = 0.243/h < 0.25/h → **PASS (S2)**
- S3（30 h）预计 2026-11-27 09:43（若期间无重启）
