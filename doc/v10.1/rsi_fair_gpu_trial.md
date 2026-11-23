# RSI fair GPU trial — incident-complete record (v10.1)

**Window:** 2026-11-22 13:02 → 15:16:03 (+08:00), killed by a display-driver reset (TDR)
**Host:** DESKTOP-3HFBT5N · NVIDIA GeForce GTX 1660 SUPER (6144 MiB, driver 621.24, WDDM)
**Owner:** session `37e6679b-28a4-484a-82c0-df0c44a8a9ef` (fair-GPU window trial)
**Status:** **INCOMPLETE / INCIDENT.** No pre-registered trial result exists. The window is the
2026-11-22 15:16 crash that took the agent and the desktop session down; the partial artifacts in
`phoenix-rsi/tmp/fair_gpu/` are all that survived.

> Scope of this document: reconstruct what was attempted, preserve the TDR evidence, explain what the
> CUDA memory probe was doing, and define a protocol that makes a future window safe. It does **not**
> claim a causal proof the event log cannot give; confidence is stated per claim.

---

## 1. What was attempted

The trial was the RSI "fair GPU" experiment: run pre-registered, GPU-bound tasks on a **declared,
private slice** of the one 6 GB card, instead of letting ad-hoc agents allocate whatever they can.
The operator's own queue (`_admit.json`, `phoenix.rsi.queue.v1`) contained three tasks:

| id | enabled | needs | hypothesis | eval gate |
|---|---|---|---|---|
| `T810-gpu-matrix-extract` | false | 4096 MiB slice, util <30 % | the 1.5B coder returns a correct 4×4 transpose on a private GPU server | 16/16 cells correct |
| `T811-gpu-prompt-shape` | false | 4096 MiB slice, 8B model `ngl=24 --no-kv-offload` | partial offload + host KV serves 12 real prompts with p95 < 45 s | p95 ≤ 45 000 ms |
| `T812-gpu-metadata-probe` | **true** | 4096 MiB slice, qwen 1.5B `ngl=99` | 4 metadata image/audio records return structured JSON labels | 4/4 structured calls |

Every task was declared GPU-bound and was supposed to start its own `llama-server` on **port 18089**
after `Wait-RsiGpuBudget` allowed a 4096 MiB request. The production `:8082` server was stopped for the
window by `tmp/fair_gpu/stop_8082.ps1` and restored by `restore_8082.ps1` (sha256
`6E2E86F8…D9595`, args recorded in `production_baseline.json`).

Pre-window CPU dry runs passed, which is why the window was opened at all:

| dry run | result | file |
|---|---|---|
| matrix transpose on :8093 (CPU) | 16/16 cells, 9.2 s | `dry_matrix.json` |
| prompt-shape latency on :8093 (CPU) | p95 7 761 ms / median 5 762 ms, 3/3 calls | `dry_p95.json` |
| metadata probe, v1 metric | 3/4 exact labels → gate failed | `dry_probe.json`, `dry_probe2.json` |
| metadata probe, v2 metric (structured) | 4/4 structured, 3/4 exact labels → gate passed | `dry_probe3.json` |

The dry runs also show the first sign of trouble: `dry_probe3.json` calls took **16.1 s and 16.4 s**
(two of four) versus 1.9–4.0 s in the earlier dry runs, on the **CPU** server. The box was already
loaded before the GPU window began.

### 1.1 Window setup, in order (all timestamps +08:00)

| time | event | evidence |
|---|---|---|
| 13:02:06 | original RSI config snapshotted (`gpu_guard=declared`, util<80 %, free≥1024 MB) | `rsi_config.original.json` |
| 15:08:59–15:10:02 | `run_variant.ps1` written (private server, measures plateau, always kills its process tree in `finally`) | file mtime |
| 15:09:46–15:09:47 | `stop_8082.ps1` / `restore_8082.ps1` written | file mtime |
| 15:10:02–15:12:06 | CPU dry runs (matrix, p95, probe ×3) | `dry_*.json` |
| 15:12:31 | GPU sampler + snapshot scripts start | `gpu_sampler.ps1` |
| 15:12:42 | pre-window snapshot: :8082 pid 39068, :8093 pid 51624 CPU, :8100 pid 17624 CPU, ollama 13244; GPU `87 %, 5845/6144 MiB used` | `snapshot_pre-window.json` |
| 15:12:44 | first sampler row: util 84 %, used 5845 MiB, free **122 MiB** | `gpu_samples.csv` |
| 15:12:58 | production :8082 stopped; gpu before `1, 5815, 152` → after `1, 815, 5152` | `window_log.jsonl` |
| **15:13:03** | T812 admitted; private server expected on :18089 (4096 MiB declared) | `_admit.json` / `dry_probe3.json` |
| 15:13:12–15:14:05 | **CUDA memory probe** runs (`cuda_probe_idle.json`) — see §3 | `cuda_probe_idle.json` |
| **15:13:15** | GPU used jumps back 809 → **5838 MiB**, free **129 MiB** — a ~5 GB tenant is back on the card | `gpu_samples.csv` |
| 15:14:05–15:15:46 | sampler shows util oscillating 1–98 %, used 5.2–5.9 GB, free 88–725 MiB for 2.5 min | `gpu_samples.csv` |
| **15:15:53** | **nvlddmkm EventID 153** (GPU engine reset) | System event log |
| 15:15:54 | last sampler row: util 31 %, used 5837 MiB, free 130 MiB | `gpu_samples.csv` |
| **15:16:01** | **nvlddmkm EventID 153** (second reset) | System event log |
| **15:16:03** | **Display EventID 4101** — "nvlddmkm stopped responding and has successfully recovered" | System event log |
| 15:16:03 → 15:17:41 | desktop/agent session dies; sampler never writes another row; WHEA-Logger EventID 17 (corrected PCIe AER, root port `0x0:0x1:0x0`) at 15:17:41 | System event log |
| 2026-11-23 18:55 | the machine/session returns; the window is not resumed | this audit |

### 1.2 What was never produced

* `mem_variants.jsonl` — **absent**; no private-server plateau/VRAM/decode measurement exists.
* `logs/` for the private server — **absent** (directory created empty).
* No completion of T812, and T810/T811 were never enabled.
* `window_log.jsonl` contains only the snapshot and the `stop-8082` event: the **restore never ran**
  under this script (there is no `restore-8082` line). Yet a ~5 GB tenant was on the card at 15:13:15,
  so something else brought `:8082` back — most plausibly the production supervisor / another agent's
  restart. The current `:8082` pid is 8916, not 39068, confirming a restart happened.
* No "incident report" was written by the session; this document replaces it.

**This is the orphaned state the audit found:** a window opened on a shared 6 GB card with
`gpu_guard=declared` (not enforced), no pre-flight free-VRAM check for the 4096 MiB slice, and an
8 GiB memory probe running against a card that had 4472 MiB free.

---

## 2. TDR evidence (verbatim)

Queried read-only on 2026-11-23 from `Get-WinEvent -LogName System` (`StartTime 2026-11-22 15:10`,
`EndTime 15:20`):

| time (+08:00) | provider | id | meaning |
|---|---|---|---|
| 15:12:59 | nvlddmkm | 153 | reset while the production :8082 was being stopped (benign stop-side reset) |
| **15:15:53** | **nvlddmkm** | **153** | **GPU engine reset — first TDR** |
| **15:16:01** | **nvlddmkm** | **153** | **second reset 8 s later** |
| **15:16:03** | **Display** | **4101** | **"显示器驱动程序 nvlddmkm 已停止响应，并且已成功恢复" (TDR recovered)** |
| 15:17:41 | Microsoft-Windows-WHEA-Logger | 17 | corrected PCIe AER on the root port — consistent with a link-level disturbance during recovery |

The sampler's last row (15:15:54) falls **between** the first two resets, and the Display 4101
"recovered" event is 9 s after the first reset. The agent process did not write after 15:16:01, so the
desktop recovery did not restore the session's work.

`Find-RsiTdrEvent` (rsi_common.ps1) now encodes exactly these two ids (153 / 4101); the unit test
`phoenix-rsi/tests/test_rsi_gpu_guard.ps1` re-reads this window and asserts both ids are present
(4 TDR rows in 15:10–15:20), so the fixture cannot silently rot.

---

## 3. What the CUDA memory probe was doing

`cuda_mem_probe.py` is a ctypes wrapper around `nvcuda.dll` (no CUDA toolkit, no compile). It was run
**while production :8082 was stopped** (idle `:8082`-off card: `used 809 MiB`, `free 5152 MiB`) and
produced `cuda_probe_idle.json`. Its own report:

| section | measurement | interpretation |
|---|---|---|
| `idle_meminfo` | free **4472.5** MiB / total 6143.6 MiB | the probe's CUDA context itself costs ~680 MiB |
| `single_alloc_sweep` | 1, 2, 3, 4, 5, 5.5, 5.75, **6.0, 6.5, 7.0, 8.0 GiB all returned `CUDA_SUCCESS`** | on a **6144 MiB** card, requests **> 6 GiB succeeded**. `nvidia-smi` used stayed 0-free while held. This is WDDM shared-system-memory fallback, not physical VRAM |
| `multi_alloc_1g` | **8 × 1 GiB** allocations succeeded (`total_gib 8.0`), `free_while_held 0` | the fallback is not a one-shot; the driver kept handing out host-backed "device" memory |
| `managed` | `cuMemAllocManaged(8 GiB)` took **12.49 s**, then `cuMemsetD8` touched all 8 GiB in **1.393 s = 5.74 GiB/s** | UVM oversubscription. The bandwidth is ~30× lower than real VRAM (≈190 GB/s), i.e. the pages were being **migrated/paged over PCIe**, not resident |
| `final_meminfo` | free 4677 MiB, `ok: true` | every allocation was freed before exit — the probe left no VRAM behind |

**What was wrong with that:** the probe's question ("is there more usable memory than
`nvidia-smi` reports?") was answered by *forcing* the driver into its WDDM/UVM oversubscription path on
the **production card**, and then writing every byte of an 8 GiB managed allocation. On Windows/WDDM a
"successful" `cudaMalloc` beyond the dedicated pool does not prove memory is usable; the only honest
capacity signal is `cuDeviceTotalMem` (6143.6 MiB) and the only honest **free** signal is
`cuMemGetInfo` measured immediately before the request. Page migration at 5.74 GiB/s during the
alloc sweeps is exactly the condition in which a WDDM TDR watchdog can fire.

**Honest confidence statement.** The probe is the **only process in the window that allocated past
VRAM**, and it did so on the production card ~1:48 before the first TDR. The card was also pushed back
to **129 MiB free** at 15:13:15, and T812's private server was expected to start on a 4096 MiB declared
slice — impossible at 129 MiB free. The proximate trigger is therefore most likely a **collision**: a
private 4096 MiB allocation attempted while the card had ~129 MiB free and the driver was already
recovering from the oversubscription experiment. The event log cannot separate "probe-induced driver
fragility" from "second tenant allocated onto an overcommitted card". Both are protocol failures this
document fixes. Claiming a single root cause would overstate the evidence; claiming the window was
**unsafe by construction** is supported by every artifact.

---

## 4. Why the 4096 MiB slice was never viable

| quantity | value | source |
|---|---|---|
| dedicated VRAM total | 6143.6 MiB | `cuDeviceTotalMem` |
| free with :8082 stopped | 5152 MiB (`nvidia-smi`), 4472 MiB as CUDA sees it after context | `gpu_samples.csv`, `cuda_probe_idle.json` |
| declared slice | **4096 MiB** | `_admit.json` |
| safety margin required | **1024 MiB** | v10.1 crash rail |
| minimum free needed | **5120 MiB** | request + safety |
| free actually available after the tenant returned | **129 MiB** | `gpu_samples.csv` 15:13:15 |
| deficit | **~4991 MiB (39× free)** | — |

Even with production stopped, the slice was borderline (4472 MiB free < 5120 MiB required), and once
the tenant returned it was impossible. The queue's `min_free_mb: 4096` gate was the *request*, not
*request + safety*, and `gpu_guard: declared` meant nothing sampled it.

---

## 5. SAFE protocol for the future (binding)

These rules are the acceptance criteria for any future RSI GPU window. They are written to be
mechanically checkable, not advisory.

### 5.1 Allocation rule — free-minus-1GB, never total

1. Measure `free_mib` with **`cuMemGetInfo`** immediately before *each* allocation, never from a cached
   reading, never from `cuDeviceTotalMem`.
2. The largest allowed single allocation is `max(0, free_mib - 1024)`. **Never** request more.
3. Use `cuDeviceTotalMem` only to answer "how big is the card", never "how much can I take".
4. Do not treat a `CUDA_SUCCESS` from `cudaMalloc` above dedicated VRAM as usable memory. On WDDM it
   is shared-system-memory fallback; a `cudaMalloc` beyond `total - 1024` is a **forbidden probe**.
5. **No managed-memory oversubscription** (`cuMemAllocManaged` > free) on the production card. If UVM
   must be studied, do it on a dedicated card or in a VM with no display/compute tenant.

### 5.2 No probing past VRAM

* `cuda_mem_probe.py` is **retired for this host**. The replacement pre-flight is
  `tools/gpu_preflight.ps1` (read-only): tenant inventory via `nvidia-smi`, total via `cuDeviceTotalMem`,
  free via `cuMemGetInfo`, then **refuse** when `free - 1024 < declared`.
* A capacity question is answered from the device query (`deviceQuery` / `cuDeviceTotalMem`), never by
  allocating until failure.

### 5.3 One tenant, declared windows only

* A GPU window is legal only if **all** hold: (a) a start/end time is declared in advance; (b) every
  GPU task declares `vram_request_mb`; (c) the guard runs in `enforce` mode with
  `need_free = max(min_free, request + 1024)`; (d) production `:5096` stays up (it does not own the
  card) and `:8082` is stopped **only** inside the window with a sha-verified restore script whose
  completion is logged (the 2026-11-22 window never logged a restore).
* Before starting any private server: re-read free VRAM and refuse if
  `free_mib - request_mb < 1024`. The 15:13:15 tenant returning to 129 MiB free must have aborted the
  window **before** T812 started.
* Never run a probe and a new GPU tenant concurrently on a card with < 2 GiB free.

### 5.4 TDR detection and quarantine

1. Query `Find-RsiTdrEvent` before the window and after every GPU step.
2. If any `nvlddmkm 153` / `Display 4101` appears during a run: mark the run **UNMEASURED**, do not
   retry it as a failure, and quarantine the card for `tdr_quarantine_sec` (default 24 h).
3. A TDR invalidates every concurrent measurement on that card. Record the event rows in the run
   ledger; the metric is not "zero", it is "not measured".
4. Sampler requirements: out-of-process, one line flushed per sample (the 2026-11-22 sampler stopped at
   the first reset and lost the post-reset evidence), plus a pre-window event-log snapshot.

### 5.5 Failure template (fill before any window)

```
window_id:            <date-time>
declared_start/end:   <...>
card_total_mib:       cuDeviceTotalMem
free_before_mib:      cuMemGetInfo (t=0)
tenant_inventory:     pid/cmdline/util/free  (gpu-tenants.jsonl)
tasks:                id, vram_request_mb, need_free = request+1024
abort_if:             free_now - request < 1024  -> ABORT (never retry)
restore:              sha256 + args + completion log line
tdr_before/after:     Find-RsiTdrEvent rows (153/4101)
result:               measured | UNMEASURED (TDR) | refused (guard)
```

### 5.6 What "success" would have looked like

`T810` 16/16 cells on a private server, `T811` p95 ≤ 45 s, `T812` 4/4 structured — each with
`free_before ≥ request + 1024`, zero TDR rows, and the production `:8082` restored by sha and logged.
None of these exist; the 2026-11-22 window produced **zero** usable trial data and one multi-hour
outage.

---

## 6. Artifact index (all preserved, read-only)

| path | contents |
|---|---|
| `phoenix-rsi/tmp/fair_gpu/_admit.json` | the declared queue (T810–T812) and their pre-registered gates |
| `phoenix-rsi/tmp/fair_gpu/window_log.jsonl` | pre-window snapshot + `stop-8082` (no restore line) |
| `phoenix-rsi/tmp/fair_gpu/gpu_samples.csv` | 147 × ~1.3 s samples, 15:12:44 → **15:15:54** (ends at the TDR) |
| `phoenix-rsi/tmp/fair_gpu/cuda_probe_idle.json` | the 8 GiB oversubscription probe (§3) |
| `phoenix-rsi/tmp/fair_gpu/cuda_mem_probe.py` | the retired probe source |
| `phoenix-rsi/tmp/fair_gpu/production_baseline.json` | :8082 pid/sha/args snapshot before the stop |
| `phoenix-rsi/tmp/fair_gpu/snapshot_pre-window.json` | ports, pids, shas, GPU state at 15:12:42 |
| `phoenix-rsi/tmp/fair_gpu/dry_matrix.json`, `dry_p95.json`, `dry_probe{,2,3}.json` | the CPU dry-run gates that allowed the window |
| `phoenix-rsi/tmp/fair_gpu/run_variant.ps1`, `stop_8082.ps1`, `restore_8082.ps1`, `snapshot.ps1`, `gpu_sampler.ps1` | the window tooling (self-cleaning, but the window died before most of it ran) |
| `phoenix-rsi/tests/test_rsi_gpu_guard.ps1` | 30 unit cases incl. the 153/4101 historical fixture |
| `phoenix-rsi/build/tmp/rsi/rsi_common.ps1` | `Test-RsiGpuBudgetState` (request+safety rail), `Find-RsiTdrEvent` |

**Nothing in this document was produced by restarting production.** `:8082` was restarted by another
actor during the window (pid 39068 → 8916); this audit read it read-only and did not touch it.
