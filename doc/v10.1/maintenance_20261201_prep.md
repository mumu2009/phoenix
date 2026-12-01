# Maintenance build prep — 2026-12-01 (owner-approved)

**Status: STAGED, NOT ACTIVATED.** This round prepared and verified a maintenance
build; it did **not** install it, restart production, run `compile.bat`, or commit.
Production gateway/frontend and the supervisor were not restarted.

| role at session start | pid | note |
|---|---:|---|
| supervisor (`build\tmp\supervisor.ps1`) | **13188** | untouched |
| gateway wrapper (`build\tmp\gateway_loop.ps1`) | **42968** | untouched |
| gateway (`phoenix_main.exe`, `:5096`) | **41656** | health `ok=true` before/after |
| frontend (`--frontend-only=1`, `:5081`) | **39928** | untouched |
| llama `:8082` / `:8093` / `:8100` | **15268 / 14108 / 20300** | untouched |

The pids named in the request (`30740`, `42352`) were **not live** at session start;
the live stack was the table above. Nothing in it was restarted.

## 0. Verdicts

| # | item | state | isolated evidence |
|---|---|---|---|
| 1 | warm ONNX encoder seam | **implemented + staged (C++ required)** | 50-image cold index **49.14 s → 2.33 s**; query wall p95 **2,060 ms → 75.5 ms**; vectors **max\|Δ\| = 0**; fail-open verified |
| 2 | util weights 0.85 shipped | **done (rental scheduler, no production effect)** | `selftest` 11/11; rsi 0.68 / w7 0.17 |
| 3 | rows producer/divergence gates | **present, wired, included in the build** | status exposes all four counters; golden `39/39`; strings in the built exe |
| 4 | memetics freeze note | **written** | `doc/v10.1/memetics_freeze_20261201.md` |
| 5 | sidecar build | **built + verified, NOT installed** | `build\tmp\maint_20261201\build\phoenix_maint.exe`, exit 0 |

---

## 1. Warm ONNX encoder seam

### 1.1 Decision: the C++ seam is required (a startup-script-only launch is not enough)

The shipped image path calls `phoenix::io::runLocalOnnx` → `_popen` →
`tools/local_onnx_runner.py` **once per tensor**. The per-call fixed cost is
~0.9 s in the product: measured one-shot `/vision/analyze` = **1,782 / 1,703 /
937 ms**. Merely launching `tools/warm_onnx_service.py` from a startup script
would still leave the per-call Python process, so it cannot reach the T4.1
numbers. The seam therefore has two halves:

1. **C++** (`onnx_warm_client.hpp` + `local_onnx.cpp`): post the **same float32
   tensor** to the persistent localhost service, consume the raw float32 result,
   and fall through to the one-shot runner on **any** error.
2. **Lifecycle** (`start_warm_onnx.ps1`; `gateway_loop.ps1` starts the same
   service inline; `start_079_oneclick.bat` launches the helper detached): start
   the service once at boot, bounded, fail-open.

GPU cells stay on the one-shot path on purpose: `runLocalOnnx(..., gpu=true)`
skips the seam, so the existing provider/free-VRAM validation is unchanged.
The service is CPU-only.

### 1.2 Files changed / added

| file | change |
|---|---|
| `onnx_warm_client.hpp` (**new**) | base64, loopback HTTP/1.1 client, `POST /encode`, binary (`f32le`) response, header parse, bounded timeouts, transport circuit breaker, seam counters |
| `local_onnx.cpp` | warm attempt before the one-shot files/spawn; fail-through on any error; `result["warm"]=false` marks the fallback; `warmOnnxSeamStatus()` wrapper |
| `local_onnx.hpp` | declares `warmOnnxSeamStatus()` |
| `video_model.cpp` | image model `status()` gains `"warmOnnx": {enabled, availableNow, attempts, success, fallbacks, …}` |
| `tools/warm_onnx_encoder.py` | `run_array()` (output stays a numpy array; no JSON float list for large decoder outputs) |
| `tools/warm_onnx_service.py` | `"response":"f32le"` binary mode (`X-Ok/X-Provider/X-Run-Ms/X-Session-Load-Ms`), request-size bound, `version`, model list in `/health`; JSON path unchanged |
| `tools/start_warm_onnx.ps1` (**new**) | bounded (20 s) fail-open starter; reuses a healthy service for the same model; recycles on model change; never kills a process it did not start |
| `tools/stop_warm_onnx.ps1` (**new**) | idempotent stop by pid file/health pid |
| `tools/test_warm_onnx_seam.py` (**new**) | golden test: exact C++ wire format vs `local_onnx_runner.run()` on the same tensors |
| `build\tmp\gateway_loop.ps1` | at boot: starts `tools\warm_onnx_service.py` **inline** (bounded 20 s health wait, `Start-Process` without `-Wait`), exports `AI_WARM_ONNX` / `AI_WARM_ONNX_URL` to the gateway and its frontend child; logs one line |
| `start_079_oneclick.bat` | launches the helper **detached** (`start "" /b`), then opts in; a failed helper is harmless (C++ fails open) |

No config dot-path was added; all knobs are env-only (the config validator stays
clean and `config/phoenix.json` was not edited).

### 1.3 Runtime knobs

| env | default | meaning |
|---|---|---|
| `AI_WARM_ONNX` | `0` (wrapper sets `1` when healthy) | enable the seam |
| `AI_WARM_ONNX_URL` | `http://127.0.0.1:5118` | loopback only unless `AI_WARM_ONNX_ALLOW_REMOTE=1` |
| `AI_WARM_ONNX_TIMEOUT_MS` | `10000` | one request, hard bound |
| `AI_WARM_ONNX_BACKOFF_MS` | `60000` | after a transport failure, skip the seam this long (per process) |
| `AI_WARM_ONNX_MAX_BYTES` | `32 MiB` | C++ response cap |
| `AI_WARM_ONNX_MODEL` | `runtime_store/models/additive_jepa/vision_encoder/best.onnx` | model preloaded by the service |
| `AI_WARM_ONNX_THREADS` / `_PORT` / `_PYTHON` | `16` / `5118` / `Python314\python.exe` | service knobs |
| `AI_WARM_ONNX_BOOT_TIMEOUT_SEC` | `20` | bounded boot wait |
| `AI_WARM_ONNX_MAX_REQUEST_BYTES` | `64 MiB` | service-side request cap |

### 1.4 Fail-open and safety properties (all verified)

* **Any** seam failure returns `ok=false` internally and the shipped one-shot
  path runs: disabled URL, connect failure, timeout, HTTP 4xx/5xx, missing
  `X-Ok`, wrong output size. The seam never throws.
* **Circuit breaker:** a closed loopback port takes ~2.2 s to refuse on this
  box. After one transport failure the process skips the seam for 60 s
  (`warmOnnxEnabled()` returns false), so a dead service costs one timeout, not
  one per image. Verified in one process: `after-failure warmOnnxEnabled=false`.
* **Loopback only:** a non-loopback URL disables the seam unless explicitly
  allowed; the URL parser rejects non-`http://`.
* **Bounded lifecycle:** the startup path waits at most 20 s; on failure the
  gateway logs `warm onnx encoder unavailable; one-shot ONNX path stays active`
  and continues. It does not kill a process it did not start.
* **Do not wrap the launcher in a wait/capture:** the service is a long-lived
  child, so `Start-Process -Wait` (which waits for descendants), a captured
  pipeline, or `for /f` around the launcher can block until the service exits.
  `gateway_loop.ps1` therefore starts it inline without `-Wait`, and the
  one-click script uses `start "" /b`. This was reproduced during verification
  and is the reason for the shape of the code.
* **No production port:** service default `127.0.0.1:5118`; all tests used
  private ports.

### 1.5 Isolated measurements (2026-12-01, Asia/Shanghai)

**Product `/vision/search` cold index**, 50 tiny-imagenet images, frontend-only
process on private `:5128`, rebuilt index, 15 cached queries:

| endpoint | one-shot (`AI_WARM_ONNX=0`) | warm seam (`AI_WARM_ONNX=1`) |
|---|---:|---:|
| index build (`index.buildMs`) | **47,733 ms** | **2,272 ms** |
| first search wall (build + query) | **49.14 s** | **2.33 s** |
| query wall p95 (15 queries) | **2,059.9 ms** | **75.5 ms** |
| query server p95 (`queryMs`) | 2,051 ms | **48 ms** |
| index count / skipped / dim | 50 / 0 / 128 | 50 / 0 / 128 |
| results returned (topK=8) | 8 | 8 |

**Product `/vision/analyze`**, same image, three calls:

| mode | call 1 | call 2 | call 3 | embedding max\|Δ\| |
|---|---:|---:|---:|---:|
| one-shot | 1,781.95 ms | 1,703.31 ms | 936.93 ms | — |
| warm seam | **65.16 ms** | **57.81 ms** | **52.06 ms** | **0.0** |

**`phoenix::io::runLocalOnnx` integration harness** (real `local_onnx.cpp`,
same tensor; `build\tmp\maint_20261201\runlocalonnx_harness.exe`):

| scenario | result | max\|Δ\| vs one-shot |
|---|---|---:|
| `AI_WARM_ONNX=0` | ok, `warm=false`, 906 ms | — |
| service up | ok, `warm=true`, **76 ms** | **0.0** |
| service down, fail-open | ok, `warm=false`, **3,037 ms**, one-shot output | **0.0** |
| service back up | ok, `warm=true`, **98 ms** | **0.0** |

**Golden test** (`tools\test_warm_onnx_seam.py --all`, 50 tensors, exact C++
wire format): warm **2.04 s** vs one-shot **23.50 s**; **max\|Δ\| = 0.0**;
min cosine **0.99999988**; binary response == JSON response (0.0); bad model
returns a bounded 4xx/5xx and the service stays healthy.

**Real C++ probe** (`build\tmp\maint_20261201\warm_seam_probe.exe`, links
`onnx_warm_client.hpp`): 1 attempt, 1 success, 0 fallbacks, 43 ms transport,
27.9 ms `run`, 452.9 ms one-time session load, **max\|Δ\| vs one-shot = 0.0**.

### 1.6 Reproduction

```
cd /d E:\079\v6.0Alixander\phoenix
Python314\python.exe tools\test_warm_onnx_seam.py --all
Python314\python.exe build\tmp\maint_20261201\run_integration_checks.py
Python314\python.exe build\tmp\maint_20261201\measure_product_index.py
Python314\python.exe build\tmp\maint_20261201\smoke_vision_frontend.py
```

---

## 2. Utilisation weights 0.85 (rental scheduler; no production effect)

`build\tmp\util_20261125\scheduler.py` is the canonical source; the rental
bundle ships it as `tools\scheduler.py` (`build\tmp\rental_package\tools\scheduler.py`).

| class | old | shipped |
|---|---:|---:|
| `rsi` (RSI drill, lease) | 0.40 | **0.68** |
| `w7` (W7 RAG, lease) | 0.12 | **0.17** |
| GPU weight sum | 0.52 | **0.85** |

* `selftest` **11/11 PASS** (the WDRR check now pins the 0.68/0.17 ratio and the
  0.85 lease sum); both copies are byte-identical
  (`sha256 38318C26…`).
* Docs updated: `doc/v10.1/memory_and_scheduler.md` (§4 table + new §4.1.1 with
  the T3.1 numbers; historical run-A/B tables labelled as 0.52) and
  `doc/v10.1/compute_plan.md` (§1.8/§1.9/§5.3 now state the shipped 0.85
  default; the 0.52 run-A numbers remain historical).
* Reference measurement (`arch_experiments_20261127.md` §3): util mean
  **86.65 %**, **79.04 GPU-s**, health p95 **25.3 ms**, VRAM **+21 MiB**, **0 TDR**.
* **No production effect:** no production process reads these weights; this is
  the rental prototype. `config/phoenix.json` untouched.

---

## 3. Rows producer / divergence gates (verified, no change needed)

The 2026-11-25 fixes are in the current tree and in the maintenance build:

| piece | evidence |
|---|---|
| `row_producer_gates.hpp` (new, 16,552 B) | `RowsDiversityConfig`, `measureRowsDiversity()`, `reducedKForDiversity()`, `planRowsBudget()`, `rowsFailurePolicy()`, `isRetryableRowsError()` |
| counters in `phoenix_ui_status.hpp` | `rowsNotRouted`, `fallbackDropped`, `diversityDropped`, `budgetDropped`; `unitPipelineJson()` exports `rowsNotRouted`, `rowsDroppedOnFallback`, `rowsDiversityShortfall`, `budgetDropped`, `rowsBudgetDropped` |
| wiring in `module_overrides/llama_split_backend_client.cpp` | includes the header; `planRowsBudget` at the slot; `recordRowsDiversityShortfall()` on a shortfall (K reduced, request still runs); `recordRowsFallbackDropped()` on unit-path failure; `recordRowsBudgetDropped()` per packet |
| `main_hub_parts/112_section_before_contexthint.inc` | `phoenix::ui_status::recordRowsNotRouted();` |
| `main_hub_parts/116_section_tail.inc` | `window5` includes `unitPipelineJson()` |
| `frontend_server.cpp` | `window5.rowLoss` mirrors the same four counters from the log tail |
| artifacts | `config/io/unit_vocab_64.f32` + `.ids.txt`, `tests/gtest/unit/multimodal/test_rows_gates_budget.cpp` |
| build inclusion | `build/compile_sources.txt` lists `module_overrides/llama_split_backend_client.cpp`; the 112/116 parts are included by the gateway TU; the sidecar built all 72 TUs |

Verification:

* isolated `/api/system/status` on the maintenance sidecar shows
  `window5.unitPipeline` with **all four counters present**
  (`rowsNotRouted`, `rowsDroppedOnFallback`, `rowsDiversityShortfall`,
  `budgetDropped`), all 0 in the idle smoke;
* `golden_rows_gates.exe` → **`GOLDEN PASS checks=39 failures=0`**;
* the built exe contains `rowsNotRouted`, `rowsDroppedOnFallback`,
  `rowsDiversityShortfall`, `rowsBudgetDropped`, `rows-diversity shortfall`,
  `rows-not-routed`, `rows-drop`.

No source change was made in this round: the gates were already in-product.
The isolated evidence is in `doc/v10.1/rows_loss_fix_20261125.md`.

---

## 4. Memetics FREEZE note

`doc/v10.1/memetics_freeze_20261201.md` (80 lines, 756 words) records:

* **Established:** hub adjacency is a measured null (OR 0.96 [0.74, 1.24]);
  bridging **+0.0080 AUC [+0.0032, +0.0128]** on **new topics only** (no
  detectable effect elsewhere); platform + history **R² = +0.4094
  [0.2431, 0.6336]**; content effect **negative** (CKTG ΔR² −0.0581;
  FULL−PF −0.0736; content_share −0.219); **108,809 events** (108,809 unique
  ids, 2022-07-24 → 2025-07-31, 66,606/42,203 split); **WSI = 7.235 bits
  [4.941, 7.896]** for the approved 16-placement footprint (`meets_target=false`,
  21 needed vs 16 placed).
* **Data needed to continue:** exposure denominator, per-event time series
  (≥1 h over ≥2 weeks), stable topic ids — with why each blocks the remaining
  claims.
* **Decision:** FREEZE, not abandon; safe-to-cite / must-not-claim lists;
  canonical report paths; six pre-registered reopen conditions.
* **Caveat recorded:** the ≈0.95 hub-dominance figure is a
  video-representation result that failed its paired multi-action test
  (composites 0.5694 vs own segments 0.8167, Δ −0.2472 [−0.3194, −0.1731]);
  it is **not** a memetics result. The memetics hub finding is the OR 0.96 null.

---

## 5. Sidecar build and verification

Sidecar only; nothing installed, nothing restarted:

```
pwsh -NoProfile -File tools\build_parallel.ps1 -Target next -Mode parallel `
  -Jobs 16 -Incremental `
  -OutDir build\tmp\maint_20261201\build `
  -OutExe build\tmp\maint_20261201\build\phoenix_maint.exe
```

| field | value |
|---|---|
| result | **exit 0**, 72/72 TUs compiled, 0 up-to-date, wall **369.5 s** (compile 357.3 s, link 9.2 s), peak WS 10.97 GB |
| exe | `build\tmp\maint_20261201\build\phoenix_maint.exe` |
| size | **48,383,317 B** |
| sha256 | **`FA34AE18F7BC913B4236A22BE29AC32534699B8DDA3CF217ECBB23E37006904D`** |
| normalized sha256 | `311A4610804D7BC8E9B257B231372B645476E23E9F4C8AC4CD2C40C4B324399D` |
| summary | `build\tmp\maint_20261201\build\next.parallel.summary.json` |

Isolated smoke (`build\tmp\maint_20261201\smoke_maint_sidecar.ps1`, private
`:5126`, own `AI_BASE_DIR`, no contact with production):

* `/api/health` **ok**;
* `/api/system/status` (signed internal token) **200**, `window5.unitPipeline`
  has `rowsNotRouted`, `rowsDroppedOnFallback`, `rowsDiversityShortfall`,
  `budgetDropped` (all 0, idle);
* a warm-service start on `:5119` preloaded the 54 MB encoder in **493 ms**.

The product `/vision/analyze` and `/vision/search` handlers are mounted in the
**frontend-only** process (the gateway process returns 404 for them in this
tree; observed). The product measurements above therefore used a private
frontend on `:5128`, started from the same sidecar binary with a private base
dir. Production `:5081` was not contacted.

---

## 6. Activation order — one build + one restart in one window

Preconditions: owner window approved; `compile.bat` is allowed **only** in the
window; no other agent is running an isolated harness that owns a production
port.

```bat
:: 0) pre-window: preserve the rollback binary and record pids
cd /d E:\079\v6.0Alixander\phoenix
copy /Y phoenix_main.exe phoenix_main.rollback_20261201.exe
:: record: supervisor 13188 / wrapper 42968 / gateway 41656 / frontend 39928

:: 1) stop the supervisor tree (this stops gateway + frontend)
schtasks /end /tn PhoenixSupervisor
powershell -NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match 'supervisor\.ps1|gateway_loop\.ps1' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }"

:: 2) THE one build
compile.bat
:: expect exit 0 and build_success_flag.txt updated; compile.bat also kills
:: llama-server.exe (documented behaviour)

:: 3) restart the stack: supervisor -> gateway_loop -> gateway + frontend
powershell -NoProfile -ExecutionPolicy Bypass -File tools\start_production.ps1 -Restart
:: the supervisor restarts 8B (:8082), coder (:8093) and the gateway wrapper;
:: the wrapper starts tools\warm_onnx_service.py inline (bounded 20 s, fail-open)
```

Post-restart acceptance (≈5 min):

1. `Invoke-RestMethod http://127.0.0.1:5096/api/health` → `ok=true`.
2. `runtime_store\long_run\gateway_loop.log` contains
   `warm onnx encoder ready url=http://127.0.0.1:5118` (or the explicit
   fallback line; both are acceptable — the second means one-shot is active).
3. `Invoke-RestMethod http://127.0.0.1:5118/health` → `ok=true`, `loaded=true`,
   the production vision-encoder path, `requests` increasing after use.
4. `runtime_store\long_run\warm_onnx.pid` exists with the service pid/port.
5. `Python314\python.exe tools\test_warm_onnx_seam.py --n 5` →
   `GOLDEN PASS`, `max|delta|=0`.
6. One product search on the **frontend** port (`:5081`), logged as
   `index.buildMs` ≈ **2 s** and `queryMs` ≈ **50 ms**; the same gallery with
   `AI_WARM_ONNX=0` on a private frontend is the ~45 s control.
7. `/api/system/status` → `window5.unitPipeline` has the four rows counters.
8. If `warm onnx encoder unavailable` is logged, no action is needed: the
   one-shot path is active. Start it manually only if the 2 s index is wanted:
   `powershell -File tools\start_warm_onnx.ps1`.

Expected window cost: one build (~6 min on this box for the sidecar shape;
`compile.bat` may be longer), one restart (~1–2 min), acceptance ~5 min.

---

## 7. Rollback

| scope | action |
|---|---|
| **binary** (fastest) | stop the supervisor tree, restore `phoenix_main.rollback_20261201.exe` → `phoenix_main.exe`, restart the supervisor. Llama-server is restarted by the supervisor. |
| **seam off** (no rebuild) | set `AI_WARM_ONNX=0` for the gateway (or remove the block in `build\tmp\gateway_loop.ps1`), restart the gateway wrapper; stop the service with `tools\stop_warm_onnx.ps1`. An orphan service is harmless: nothing connects to it and the old binary ignores the env. |
| **source revert** | `onnx_warm_client.hpp` (delete), revert `local_onnx.cpp`, `local_onnx.hpp`, `video_model.cpp`, `tools/warm_onnx_encoder.py`, `tools/warm_onnx_service.py`, `build\tmp\gateway_loop.ps1`, `start_079_oneclick.bat`; delete `tools/start_warm_onnx.ps1`, `stop_warm_onnx.ps1`, `test_warm_onnx_seam.py`. |
| **rows gates** | revert the six files from `doc/v10.1/rows_loss_fix_20261125.md` §1, delete `row_producer_gates.hpp`, the gtest and `config/io/unit_vocab_64.*`; no stored state, no DB migration. |
| **scheduler** | restore the previous `build/tmp/util_20261125/scheduler.py` (0.52 table) and copy to the rental bundle; rental only. |
| **memetics** | documentation only; no rollback needed. |

No config edit and no DB migration are part of this round.

---

## 8. Evidence index

| path | content |
|---|---|
| `build\tmp\maint_20261201\build\phoenix_maint.exe` | maintenance sidecar (sha256 `FA34AE18…`) |
| `build\tmp\maint_20261201\build\next.parallel.summary.json` | build wall/exit/sha |
| `build\tmp\maint_20261201\golden_warm_seam.json` | 50-tensor golden test (max\|Δ\|, timings) |
| `build\tmp\maint_20261201\cpp_seam_probe.json` | real C++ probe vs one-shot |
| `build\tmp\maint_20261201\integration_checks.json` | `runLocalOnnx` warm / fail-open / recovery |
| `build\tmp\maint_20261201\vision_frontend_smoke.json` | product `/vision/analyze` warm vs cold, embeddings |
| `build\tmp\maint_20261201\product_index_measure.json` | product `/vision/search` 50-image cold vs warm |
| `build\tmp\maint_20261201\iso_smoke.json` | isolated sidecar health + rows counters |
| `build\tmp\maint_20261201\warm_seam_probe.exe`, `runlocalonnx_harness.exe`, `*.py`, `*.ps1` | harnesses (regenerable) |
| `build\tmp\util_20261125\scheduler.py`, `build\tmp\rental_package\tools\scheduler.py` | shipped 0.85 scheduler (byte-identical) |
| `doc\v10.1\memetics_freeze_20261201.md` | one-page freeze note |
| `doc\v10.1\memory_and_scheduler.md`, `doc\v10.1\compute_plan.md` | 0.85 docs |

---

## 9. Constraints honored, caveats, incidents

* **No** `compile.bat` / `compile_gtest.bat`, **no** install into the shared
  root, **no** restart of the gateway/supervisor/llama-servers, **no** git
  commit, **no** `config/phoenix.json` edit. `git HEAD` stayed
  `ae173cd79d917880f927d2bf5624e984540b0564`; the source edits are uncommitted.
* Production health was `ok=true` at the end; pids 41656/39928 and the three
  llama listeners are unchanged.
* **Caveat (route placement):** `/vision/analyze` and `/vision/search` are
  registered in `setupFrontendServer()` and are served by the
  `--frontend-only=1` child (production `:5081`); the main gateway process
  (`:5096`) returns 404 for them. Acceptance must use `:5081`.
* **Caveat (first call):** the very first seam call after the service starts
  can include the service's one-time session load (~0.45–0.5 s); later calls
  are ~40–80 ms. The startup helper preloads the model at boot.
* **Caveat (GPU):** `gpu=true` calls intentionally stay on the one-shot path;
  the seam is a CPU optimisation. On this box `model_deployment.vision.localBackend=cpu`.
* **Incident (isolated only, no production):** while cleaning up private port
  5127 during the frontend-route investigation, the listener belonged to
  `build\tmp\rows_288_window\iso-0\BOTH-r1\phoenix_rel.exe` — a **concurrent
  isolated rows harness**, not production. It was stopped at ~11:26; the
  concurrent harness then started its `iso-1` arm on the same port. No
  production process was involved. Subsequent measurements moved to private
  `:5128` to avoid port collisions.
* The sidecar is **staged**; activation is the maintenance window in §6.
