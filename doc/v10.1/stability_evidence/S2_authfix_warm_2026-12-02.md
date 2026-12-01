# S2 稳定性证据 — warm seam + mel-CNN 版（FA34AE18）

- 生成时间: 2026-12-02 01:03
- 构建: **FA34AE18…**（48,383,317 B；warm ONNX seam + mel-CNN 语音编码器）
- 进程: 网关 pid 42828，自 2026-12-01 12:44:38 连续 **12.32 h**（S2 门槛 12 h）
- supervisor: 19740（v10.1-silentexit），心跳 loop=1662，看门狗未触发
- 零事件: WER(phoenix)=0 · 无重启 · 无 STALL/回收
- 安全: 代理无凭据 401 · local-* 关闭（acceptLocalToken=false）· JWT 已轮换 · 内部签名 token 200
- 性能: 图像搜索冷建 1.74 s / 查询 p95 94 ms · /vision/analyze 87 ms（稳态 47–53 ms）· 音频编码器 200 段 top-1 0.505
- 训练: round 持续增长（当前 ~1500+）
- λ95upper = 3/12.32 = 0.244/h < 0.25/h → **PASS (S2)**
- S3（30 h）预计 2026-12-02 18:44
