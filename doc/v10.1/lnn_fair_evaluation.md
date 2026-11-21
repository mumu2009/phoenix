# LNN 公平评估（budget-matched，含实现判定）— v10.1

> 任务：上一轮"LNN 在 2 秒静态片段上不如 identity/ridge"的结论被判定为**框架不公平**。
> 本轮按"同等参数预算（±10%）+ 可比 FLOPs + 更难/更长数据"重测，并预注册推荐规则。
> 协议：`doc/v10.1/lnn_fair_protocol.md`（**结果产生前**写定）。
> 结果：`build/tmp/lnn_fair/results_D1.json` / `results_D2.json` / `results_D3.json`，
> 汇总表 `build/tmp/lnn_fair/results_tables.md`，CI `build/tmp/lnn_fair/analysis.json`。
> 工具：`tools/lnn_fair_bench.py`（训练/指标/预算匹配）、`tools/lnn_fair_analyse.py`（配对 bootstrap/判定）。
> 约束：CPU only、tools/doc only、no compile.bat、no production touch、no git commit；
> 构建锁检查：无 cc1plus/g++/cmake；另有 `phoenix_iso`（pid 53284）为其他 agent 实例，未触碰。

## 0. 结论（TL;DR）

（填于结果后）

## 1. 协议摘要（预注册）

- **预算** B ∈ {1k, 10k, 100k} trainable params；输入 PCA 维 `p≈√B`（1k→32，10k→100，100k→上限 128/6），
  PCA/标准化只在 train 拟合；按 clip/sequence 70/30 划分（seed=7）。
- **模型**：identity、mean、linear/ridge（= 现行 `LatentTransitionModel` 的线性类）、MLP、GRU、
  1 层 Transformer、LTC（Euler K=4，Hasani 2020 公式）、CfC（闭式门控，Hasani 2022）、
  Liquid-S4-style（对角输入相关 SSM）。宽度扫描使 params 落在目标 ±10%（记录实际值/是否 matched）。
- **指标**：one-step MSE/cos、irregular-dt MSE（随机丢 30% 帧，Δt=间隔）、rollout H=8（报告 step 1/2/4/8）、
  few-shot 在线适应（每序列前 5 个 transition 上 5 步 SGD，前后 next-5 MSE）、3 seeds 的 sd。
- **FLOPs/step**：解析公式（矩阵乘计 2·m·n·k，元素激活按 1）；另有 CPU ms/step（batch=1）。
- **推荐规则**：预算匹配（params ±10%、FLOPs ≤1.5× best trainable baseline）下，
  ≥1 主指标的配对 bootstrap 95% CI 排除 0 且方向更好，其他主指标不恶化 >10%，并在 ≥2 数据集
  或"真实+合成"成立 → 才推荐/实现；否则不实现。

## 2. 数据

| ID | 数据 | 实际规模 | 说明 |
|---|---|---|---|
| D1 | HMDB live128 | 400 clips ×16 帧 = 6,400 transitions | 本任务新提取（`build/tmp/lnn_fair/live128_T16_400.npz`） |
| D2 | LLaVA 576×4096 帧矩阵 | 100 clips ×8 帧 = 700 transitions（若提取按时完成） | `build/tmp/lnn_fair/matrix_T8_100/`；1.73-2.15 s/帧 CPU |
| D3 | synthetic regime+irregular | 2,000 sequences ×20 步 = 40,000 transitions | 3 个线性 regime、随机切换、dt~U(0.5,2.0)、噪声 |
| 音频 | audio frame features | **未纳入主表** | 仓库只有 utterance 级特征（1229×128）与 30×12288 stats；无 per-frame 序列 artifact；真提取 60 wavs 也只有 60 sequences（<0.5k）→ 记为数据缺口（§5），符合 `audio_signal_matrix.md` 的"不伪造帧"禁令 |

## 3. 预算匹配表（每数据集 × 每预算）

（填于结果后：模型/params/matched/FLOPs/MSE±sd/cos/irregular/rollout/fewshot/CPU；关键行加粗）

## 4. LNN 相关轴结果

（填于结果后：irregular-dt、rollout 误差增长、few-shot 适应、cross-seed sd；附 CI）

## 5. 逐项 verdict（含数字）

（填于结果后）

## 6. 实现（仅当 SUPPORTED）

（按结果：若无 winner → 明确"不实现"并说明原因；若有 → 异步 flag 集成 + sidecar + 测试）

## 7. 限制

1. **CPU-only / 80 epochs**：所有模型统一 80 epochs（结果产生前写定）；更大预算下的收敛差异未测。
2. **D2 规模**：100 clips×8 帧是 CPU 提取预算下的上限；LLaVA 提取 2.15 s/帧。
3. **音频缺口**：无 per-frame 序列 artifact（§2）。
4. **预算匹配的代价**：PCA 投影（p≈√B）让所有模型看到同一低维输入；这是"同预算"的受控近似，
   不是"原始 4096 维上的 LNN"（后者参数/FLOPs 不同）。
5. **合成压力集**是"LNN 文献目标场景"的替身（非平稳+不规则），不代表真实任务分布。
