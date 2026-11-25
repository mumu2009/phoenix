# S1 稳定性证据 — 图像头/图像搜索版（BC481D83）

- 生成时间: 2026-11-26 07:05
- 构建: **BC481D834B8BD40C…**（48,308,625 B；含 MLP 图像头 + vision.search + httpThreads=8 + wait-idle + 行丢失修复 + 音频探针 + tool-routing）
- 进程: pid 9988，自 2026-11-26 03:43:28 连续 **3.34 h**（≥179 min）
- 零事件: WER(phoenix)=0 · fatal=0 · STALL/port-DOWN=0
- health 2–5 ms · status 4–23 ms degraded=false
- 图像能力: /vision/analyze type=mlp · /vision/search 200（50 图库 top-8 全同类）
- λ95upper = 3/3.34 = 0.898/h < 1/h → **PASS (S1)**
