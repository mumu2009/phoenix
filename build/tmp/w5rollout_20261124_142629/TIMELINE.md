# Window-5 production rollout — 2026-11-24 (Asia/Shanghai)

Status: **PASS — window 5 is live on production :5096; 3h soak started.**
Rollout bundle: `build\tmp\w5rollout_20261124_142629\`
Soak bundle: `runtime_store\stability\20261124-143442-w5prod-20261124_1435\`

## 0. Timeline

| time | event | evidence |
|---|---|---|
| 14:26:29 | Pre-state captured; byte backups + hash verification | `pre_state.txt`, `backup_manifest.json` |
| 14:26:44 | GPU preflight `-NeedMB 0 -NGpuLayers 99 -Ctx 2048 -ReplacePid 13148` → **ALLOW**; free VRAM 61 MiB | `build\tmp\gpu_preflight\gpu-tenants.jsonl` |
| 14:27:28 | Stopped :8082 pid **13148** only; port free; VRAM rose 5906→920 MiB used (free 61→5047 MiB) | `step3_swap.txt` |
| 14:27:48 | Old :8082 image was also mapped by live :8093 pid 30268, so it was renamed aside (`llama-server.precuda-6E2E86F8.exe`, sha 6E2E86F8…); CUDA units binary installed at the original path (sha D3FFC289…) | `step3_swap.txt` |
| 14:27:56 | New :8082 started with the SAME args (`-m …blob… --host 127.0.0.1 --port 8082 --ctx-size 2048 --parallel 3 --threads 8 --n-gpu-layers 99`), pid **38344**; health 200; `/props` n_ctx=682, slots=3; strings unit_position/context_units_used/tip_repeated present | `step3_swap.txt` |
| 14:28:xx | Config armed: exactly 5 semantic keys changed; armed research profile created as a byte copy (sha E4679066…) | `config_semantic_diff.json` |
| 14:29:12 | Scheduled-task restart: stopped recorded supervisor 14044 / wrapper 39720 / gateway 35620 / frontend 39456; task restarted | `step5_restart.txt` |
| 14:29:24 | New gateway pid **8444** (:5096), frontend **32568** (:5081), wrapper **10748**, supervisor **38000**; health 200; boot log shows async warmup + listener; :5081 200 | `step5_restart.txt`, `runtime_store\long_run\gateway.log` |
| 14:30:59 | Acceptance mission `mission-9900001` (non-SELF-MOD, 158 chars) assigned; two ready 4096-d caches attached via `POST /api/mission/file` | `step6_acceptance.txt` |
| 14:33:00 | Acceptance: **4/4** identical triplets, server `unit_position=tip units=16 tip_repeated=1` **4×**, `/phx/generate 200` 16×, **0** `empty text`, **0** `/completion` fallback | `step6_verdict.txt`, `acceptance_lines.txt` |
| 14:33:00 | Text-only control `mission-9900002`: `unit_soft_positions=0 placement=instruction_head`, `context_units_used=0`, `delivery sent=0 … instruction_head`, no cue; deliverable 543 chars | `step6_verdict.txt` |
| 14:34:42 | 3h soak started under pwsh 7: `tools\stability_run.ps1 -Minutes 180 -IntervalSec 60 -Label w5prod-20261124_1435`; sidecar pid 17152 on :5100; expected 181 samples; hard stop **17:36:49** | soak `harness.log` |
| 14:34:19 | Post-state: all five production ports healthy; pids/shas recorded | `post_state.txt` |

## 1. Pids / shas

| role | before | after | image sha256 |
|---|---|---|---|
| gateway :5096 | 35620 | **8444** | `10D60071EFEB0A4EB5B76E28F0B97D61ED094CE26B8DA1663F1C822BDDF64FAA` |
| frontend :5081 | 39456 | **32568** | same 10D60071… |
| wrapper | 39720 | **10748** | powershell 9785001B… |
| supervisor | 14044 | **38000** | powershell 9785001B… |
| llama :8082 | 13148 (6E2E86F8…) | **38344** | **D3FFC28929CF550B6FE232DA7BF57E36D57B134D1D4E0EE7F285F6E7CB3CEACF** |
| llama :8093 | 30268 | **30268 (untouched)** | old image 6E2E86F8… mapped (path renamed aside) |
| llama :8100 | 24812 | **24812 (untouched)** | BDE5EDA473A7F985AD4FD446A7F6C067CC0070630C2F45369100F39291E271D3 |
| config/phoenix.json | F3278E0F… | **E4679066…** | 5 intended semantic keys |

## 2. Config semantic diff (exactly 5 keys)

```
io.decomp.enabled:        <absent>         -> true
io.matrix.enabled:        <absent>         -> true
io.matrix.requireDelivery: false           -> true
io.matrix.unitPosition:   instruction_head -> tip
main.inference.splitWhenUnits: false       -> true
```

Already at the proven window-5 values (unchanged): `main.inference.llamaUseSplitBackend=true`, `io.matrix.softPositions=8` (the K=8 gist parameter; there is no separate `kPositions` key), `rowNormTarget=0.55`, `poolMode=gist`, `dedupCos=0.99`, `io.decomp.softPositions=16`, `slotCtxTokens=682`. Kept: `tinyllama.baseUrl=http://127.0.0.1:8100`, `frontend.hintCacheMs=30000`, `frontend.hintCacheMaxEntries=256`.

Armed profile: `config/research/w5_production_armed.json` is byte-identical to `config/phoenix.json` (sha `E4679066…`). `gateway_loop.ps1` now sets `AI_RESEARCH_PROFILE=w5_production_armed`, `AI_SPLIT_WHEN_UNITS=1`, `AI_UNITS_TIP_CUE=1`, `AI_UNITS_EMPTY_RETRY=1`, `AI_UNITS_EMPTY_PREPEND_FALLBACK=1` (the old `full_components` overlay forced `llamaUseSplitBackend=false`).

## 3. Acceptance evidence (verbatim, post-restart logs)

```
[io-matrix] dedup before=64 after=8 cos=0.99
[io-matrix] row-norm raw=24.3603 target=0.55 scaled=0.55 positions=8 scaled_count=8
[io-matrix] pool mode=gist k=8 rows_in=8 placement=tip
[io-matrix] dedup before=64 after=59 cos=0.99
[io-matrix] row-norm raw=28.3862 target=0.55 scaled=0.55 positions=8 scaled_count=8
[io-matrix] pool mode=gist k=8 rows_in=59 placement=tip
[io-matrix] unit-soft sent=16 … placement=tip
[io-matrix] units-tip-cue chars=1 sent=16 placement=tip ok=true
[io-decomp] context_units_used=16 skipped=0
[io-matrix] delivery sent=16 used=16 skipped=0 require_delivery=true placement=tip effective=tip tip_repeated=1
```

Counts: cue **4**, context units **4**, delivery **4**, `empty text` **0**, `/completion` fallback **0**, delivery-gate miss **0**, budget-none **0**. Server: `[phx] unit_position=tip units=16 tip_repeated=1` **4×**, `POST /phx/generate … 200` **16×**.

Text-only control: `[io-decomp] unit_soft_positions=0 placement=instruction_head prompt_chars=95`, `[io-decomp] context_units_used=0 skipped=0`, `[io-matrix] delivery sent=0 used=0 … placement=instruction_head effective=instruction_head tip_repeated=0`; deliverable **543 chars** (starts “Idempotent retries are safer…”).

## 4. Soak

`pwsh -NoProfile -File tools\stability_run.ps1 -Minutes 180 -IntervalSec 60 -Label w5prod-20261124_1435`
- Bundle: `runtime_store\stability\20261124-143442-w5prod-20261124_1435\`
- Live gateway observed: pid 8444, no zombies, no crash, no restart at baseline.
- Sidecar lifecycle: pid 17152 on :5100, mission `stab-20261124-143442-w5prod-20261124_1435-m1`, interval 20 s.
- Expected 181 samples, **hard stop 17:36:49**.
- **This resets the continuous-window clock**: the 3 h stability window starts at 14:34:42; the gateway itself has been continuously up since 14:29:24.

## 5. Known caveat (record)

`:8093` (pid 30268) was never stopped and remains healthy, but it was running the old `build-cuda` image that had to be renamed aside to install the units server at the shared `:8082` path. A **future** :8093 restart by the supervisor will launch the units binary (`D3FFC289…`) with the coder flags `-ngl 0 -dev none` (still a valid llama-server CPU path), not the old `6E2E86F8…` image. The old image is preserved at `outsides\llamacpp\build-cuda\bin\Release\llama-server.precuda-6E2E86F8.exe` and in the rollout backup. No action taken during this rollout; recommend splitting the coder path in a future maintenance window if strict binary identity is required.

## 6. Artifact index (rollout bundle)

| artifact | path |
|---|---|
| pre-state | `build\tmp\w5rollout_20261124_142629\pre_state.txt` |
| post-state | `...\post_state.txt` |
| byte backups + manifest | `...\backup\`, `...\backup_manifest.json` |
| rollback script (syntax-checked) | `...\rollback.ps1` |
| GPU preflight log | `build\tmp\gpu_preflight\gpu-tenants.jsonl` |
| :8082 swap evidence | `...\step3_swap.txt`, `...\8082_units.pid` |
| config semantic diff | `...\config_semantic_diff.json` |
| restart evidence | `...\step5_restart.txt` |
| acceptance transcript | `...\step6_acceptance.txt` |
| acceptance verdict | `...\step6_verdict.txt` |
| acceptance lines | `...\acceptance_lines.txt` |
| soak bundle | `runtime_store\stability\20261124-143442-w5prod-20261124_1435\` |

Rules honored: no `compile.bat`, no rebuild, no `git commit`; every stop was by recorded pid; :8093/:8100 were never stopped; unique rollout/profile names.
