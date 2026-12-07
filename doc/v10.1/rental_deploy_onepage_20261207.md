# 租机部署一页纸（2026-12-07）

适用前提：租机已解压 `phoenix_rental_20261126.7z`（base）与 `phoenix_rental_20261126_full.7z`（full）。
本次还需两个包，按顺序安装：先 supplement，再 update。全程不编译。

## 包清单（本地路径 → 传到租机同一目录）

| 顺序 | 本地路径 | 大小 | sha256 |
|---|---|---|---|
| 1 | `build\tmp\phoenix_rental_supplement_20261130.zip` | 7.57 MB | `ff381d1d3e69bc7abd49bd17f714a69c46811491561fc53167486be93667ca6b` |
| 2 | `build\tmp\rental_update_20261201.zip` | 17.59 MB | `1feb19fa7936e0958d004922a7cbb28a0334606e2ab71a028c9f5033705fd066` |

现场校验（Windows，`C:\phx` 为部署根）：

```bat
certutil -hashfile phoenix_rental_supplement_20261130.zip SHA256
certutil -hashfile rental_update_20261201.zip SHA256
```

## 第 1 步：补充包（文档/配置/tools/RSI fixtures）

```bat
7z x phoenix_rental_supplement_20261130.zip -oC:\phx -y
```

说明：直接覆盖到 `C:\phx`，补齐 1,596 个文本/脚本/配置/RSI fixtures 文件；
不会覆盖 `config\phoenix.json` 与 edge 凭据。装完 RSI 自检应能出真实判定
（此前 T001/T002/T003/T005-006 因缺 fixtures 返回 skip）。

## 第 2 步：增量更新包（新镜像 + mel-CNN + warm 服务）

```bat
7z x rental_update_20261201.zip -o"%TEMP%\phx_update" -y
cd /d "%TEMP%\phx_update"
powershell -ExecutionPolicy Bypass -File install_update.ps1 -Phase Pre -Root C:\phx
robocopy "%TEMP%\phx_update" "C:\phx" /E /COPY:DAT /R:1 /W:1 /NFL /NDL
cd /d C:\phx
powershell -ExecutionPolicy Bypass -File install_update.ps1 -Phase Post
update_restart.cmd
```

- `-Phase Pre`：备份并在必要时保留 base 的 `SHA256SUMS.txt`
- `-Phase Post`：58/58 哈希校验（fail-closed），并暂存两个未变的模型目录
- `update_restart.cmd`：**只做一次组件树重启**（先起 warm ONNX 服务，再起整个栈）
- `:8083` 的 8B llama 不需要重启

## 第 3 步：验收

```bat
powershell -ExecutionPolicy Bypass -File verify_update.ps1
```

期望：`10 PASS / 1 SKIP / 0 FAIL`（SKIP 是包哈希行，属正常）。重点看：
- 网关 `/api/health` = 200，代理无凭据 `/api/*` = 401
- `:5118/health` = ok / loaded / CPUExecutionProvider
- 50 次 warm 编码总耗时 < 5,000 ms（预期约 2,400 ms）
- 音频概念维度 = 128，rows 四个计数器存在
- 运行镜像 sha256 = `FA34AE18F7BC913B4236A22BE29AC32534699B8DDA3CF217ECBB23E37006904D`

## 回滚

- 更新包：`C:\phx\install_update.ps1 -Rollback`（或按 `README_UPDATE.md` 用备份目录恢复）
- 语音编码器：`ROLLBACK_speech_20261201.ps1` + 一次重启
- 超级监督退路：`runtime_store\long_run\SUPERVISOR_STOP` 哨兵可让看门狗停止拉起

## 参考文档（仓库内）

- `doc\v10.1\rental_bundle_manifest.md` —— 包清单、§9 增量包定义/安装/验收/重建
- `doc\v10.1\rental_supplement_20261130.md` —— 补充包缺什么、补了什么、验证证据
- `doc\v10.1\rental_window_protocol_20261201.md` —— 2 小时/天窗口协议与第 1 天流程
- 包内 `README_SUPPLEMENT.md` 与 `README_UPDATE.md` —— 与包一起携带的现场说明

## 常见问题

- **RSI 自检 403 / skip**：确认 supplement 已解压到同一个 `C:\phx`，且 `phoenix-rsi\build\tmp\rsi\fixtures\` 存在
- **`:5118` 未就绪**：确认是用 `update_restart.cmd`（或先 `tools\start_warm_onnx.ps1 -Quiet` 再起栈）；
  失败时产品会自动回落单次编码路径（fail-open），不会中断
- **磁盘**：两个包合计解压后约 75 MB；模型均为暂存复制，不额外下载
