# S3 稳定性证据 — warm seam + mel-CNN 版（FA34AE18）

- 生成时间: 2026-12-02 19:05
- 构建: **FA34AE18…**（48,383,317 B；warm ONNX seam + mel-CNN 语音编码器）
- 进程: 网关 pid 42828，自 2026-12-01 12:44:38 连续 **30.32 h**（S3 门槛 30 h）
- supervisor: 19740（v10.1-silentexit），心跳 loop=3969，看门狗未触发
- 零事件: WER(phoenix)=0 · 无重启 · 无 STALL/回收
- 安全: 代理无凭据 401 · acceptLocalToken=false · JWT 已轮换 · 内部签名 token 200
- 性能: 图像搜索冷建 1.74 s / 查询 p95 94 ms · /vision/analyze 87 ms（稳态 47–53 ms）· 音频 top-1 0.505
- 训练: round 持续增长（约 3700+）
- λ95upper = 3/30.32 = 0.099/h < 0.10/h → **PASS (S3)**
- 累计: S1 (3h) 15:44 → S2 (12h) 00:44 → S3 (30h) 18:44，全部零异常
