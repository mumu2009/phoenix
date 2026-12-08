# Memory & scheduler: one model in VRAM, one in RAM, tier-gated (v10.1)

**Date:** 2026-11-25, 22:11 → 22:38 (+08:00)
**Host:** `DESKTOP-3HFBT5N` · Xeon E5-2680 v4 (28 threads, 128 GiB RAM) ·
**NVIDIA GeForce GTX 1660 SUPER, 6143 MiB via `cuDeviceTotalMem_v2`** (6144 MiB in nvidia-smi),
driver 621.24, CUDA UMD 13.5, compute capability 7.5, **WDDM** (not TCC).
**Scope:** measure the live box honestly, evaluate three shared-memory routes, build a
VRAM-tier detector and a priority/weighted time-sliced scheduler, and demonstrate it in
isolation on this box.
**Rules honoured:** no production process was stopped, restarted, reconfigured or rebuilt
(`:5096` PID 44680, `:8082` PID 38344, `:8093` PID 30268, `:8100` PID 24812 unchanged before
and after every phase); no git commit; all new artifacts live under
`build/tmp/util_20261125/`; the only private server ran on port **18082** with
`--n-gpu-layers 0 -dev none` (0 MiB VRAM) and was stopped at the end.

> **Headline:** the card is *idle*, not saturated — production's 8B server is busy **1.7 %**
> of a quiet 59 s window (98.3 % of 1 s samples below 10 % util). Because the 8B holds
> **5858 MiB of 6143 MiB**, a second model cannot get a slice: **109 MiB free vs 512 MiB for
> the smallest useful slice**. The scheduler therefore *leases the resident model* (0 MiB
> new VRAM) instead of allocating, and under a 90 s weighted schedule the same card went
> **1.5 % → 53.8 % mean GPU-busy (+52.3 pp)** with **VRAM max 5884 MiB (no new allocation)**,
> **0 TDRs**, **0 production health failures**, and production `/health` p95 **24.1 ms vs
> 27.1 ms** off-load.

---

## 0. Integrity of the measurement window

| item | before | after | note |
|---|---|---|---|
| `:5096` phoenix_main | PID 44680 | PID 44680 | untouched |
| `:8082` llama-server (8B, CUDA, `-ngl 99`) | PID 38344 | PID 38344 | untouched; only ordinary inference requests were sent |
| `:8093` coder (CPU) | PID 30268 | PID 30268 | untouched |
| `:8100` granite (CPU) | PID 24812 | PID 24812 | untouched |
| private RAM model `:18082` | started 22:27 (PID 32216) | stopped 22:39 | `tinyllama-1.1B Q4_K_M`, `-ngl 0 -dev none`, 0 MiB VRAM |
| GPU tenant count | 1 (`llama-server`) | 1 | no new compute app at any point |

The demo **leased** the production 8B: 27 short `/completion` calls in run A over 90 s
(0.30 req/s) and 9 in run B. For scale, the production hint poller recorded on 2026-11-22
generated **0.31 req/s** — the added load is inside the server's demonstrated design
envelope, adds no VRAM, changes no configuration, and stops cleanly. A `free < 64 MiB`
abort was armed before every lease unit and never fired (min observed free: 82 MiB).

---

## 1. Measurement — what the live box actually does

### 1.1 Method

`build/tmp/util_20261125/sampler.py` (stdlib only) samples every 1.0 s:
`nvidia-smi --query-gpu=…utilization.gpu,memory.used,power.draw,clocks.sm,pstate`, a
`/health` round-trip to `:8082`, and (every 5th tick) the compute-app list. Raw JSONL and a
summary JSON are written per phase. `nvidia-smi pmon` reports `-` for per-process SM% on this
WDDM driver, so attribution comes from the process table plus the fact that `:8082` is the
only compute tenant.

### 1.2 Baseline

Two independent quiet windows were captured. Both say the same thing: **the GPU is idle most
of the wall-clock and bursts when a hint/mission request arrives.**

| metric | 100 s window (22:23) | 59 s window, run A baseline (22:29) |
|---|---:|---:|
| samples | 100 | 60 |
| util mean | **12.3 %** | **1.48 %** |
| util median | 1.0 | 1.0 |
| util p95 / max | 67 / 74 | 1 / 25 |
| share of samples < 10 % | **81.0 %** | **98.3 %** |
| GPU-busy seconds (util ≥ 10 %) | 18.8 | 1.0 |
| idle runs ≥ 3 s | 4 (80.2 s) | 2 (58.1 s) |
| longest single idle | **40.6 s** | **41.3 s** |
| VRAM used (mean/min/max) | 5850 / 5848 / 5865 | 5858 / 5857 / 5869 |
| power mean / p95 | 47.6 / 101.8 W | 36.7 / 37.2 W |
| SM clock mean / max | 1608 / 1890 MHz | 1542 / 1905 MHz |
| `:8082` `/health` median / p95 | 2.1 / 18.7 ms | 12.95 / 27.1 ms |
| `/health` failures | 0 | 0 |

Idle power is **36–37 W at P2/1530 MHz**; under load the same card reaches **117–128 W**
(125 W cap), which is the signature of real work, not spin.

### 1.3 Utilisation distribution (run A baseline, 60 samples)

| bucket | share |
|---|---:|
| ≥ 90 % | 0.0 % |
| 50–90 % | 0.0 % |
| 10–50 % | 1.7 % |
| **< 10 %** | **98.3 %** |

The 8B server is *the* GPU tenant: 100 % of inference GPU time belongs to PID 38344. On this
box "GPU utilisation" and "8B server busy" are the same number (±1 pp, as the 2026-11-22
audit already showed with a 0.5 pp gap between the server's self-reported compute time and
the util counter).

### 1.4 Where wall-clock is lost

| loss channel | measured | verdict |
|---|---|---|
| **wait-idle between requests** | **98.3 % of samples < 10 % util; 58.1 s idle in a 59 s window; longest 41.3 s** | **dominant loss** |
| queueing at the server | 0 failed requests, `/health` p95 27 ms, arrival ≈ 0.3 req/s ≪ service 0.9 req/s | negligible in production; our *lease* requests queue under contention (p95 13.4 s in run B) |
| CPU pre-processing | client prompt build/tokenisation ≪ 1 ms for ~110 tokens; lease wall − (prefill+decode) = **163 ms mean, 9.7 %** of a 1.52 s GPU unit | small; it is HTTP+slot overhead, not CPU tokenisation |
| prefill vs decode | our controlled lease: **prefill 34.8 s (71 %), decode 14.2 s (29 %)** — the 2026-11-22 production audit measured **72.8/27.2**, i.e. the same shape | prefill-dominated mix, not a kernel defect |

Derived rates for the controlled lease workload (27 units, 3652 prompt + 456 generated
tokens): **prefill 105 tok/s**, **decode 32.1 tok/s** (4.9 GB × 32.1 ≈ 157 GB/s, 82 % of the
192 GB/s spec). The 2026-11-22 audit measured 114.6 tok/s / 38.5 tok/s on an otherwise-idle
card; the 8 %/17 % drop here is consistent with the concurrent CPU jobs and the production
hints that shared the same window.

**Honest limit:** per-request prefill/decode timings for *production* traffic are not
available — `:8082` was started without `--metrics` or `--slots`, and both endpoints return
501. Enabling them needs a restart, which this task forbids. The production split above is
therefore the prior audit's measurement; ours is the controlled replica.

---

## 2. Shared-memory plan — three routes, evaluated

The directive is to exploit **one model in VRAM and another in RAM via shared/unified
memory**. On this box the "shared" part already exists in two forms: the GGUF is `mmap`ed, so
the **same 4.9 GB of page cache** feeds the GPU copy (`llama_ws = 5008 MiB` while VRAM used =
5858 MiB), and WDDM host-backs desktop allocations. Neither gives a *second* model GPU
residency.

### (a) Windows shared memory — `CreateFileMapping` / `MapViewOfFile`

**What it buys.** One physical copy of read-only tensors in RAM shared by N processes
(`llama-server`, `phoenix_main`, Python extractors) via a named section. Today a second
*non-mmap* load of the same GGUF would add ~4.9 GB private RAM per process; a shared section
makes it one copy plus IPC speed (no serialization) for the row/embedding stores that W7
needs across processes.

**What it does not buy.** The device cannot dereference host pointers. Every GPU use still
needs a staging copy (`cudaMemcpy` from host to a device buffer), so file mapping **extends
RAM, never VRAM**. It cannot host the 8B for the GPU.

**Failure modes.** Page thrash if the section + all tenants exceed RAM (not binding at
128 GiB, binding on a 32 GiB rental); no atomic cross-process tensor mutation without an
explicit mutex; lifetime is "until the last handle closes" (orphan sections); default DACL is
per-session, so a service-owned mapping needs an explicit security descriptor; `MEM_COMMIT`
of a huge section reserves commit charge even if untouched.

**Gate.** Enable when `RAM ≥ 2 × model_bytes` and tier ≥ 8G; only for read-only weights /
row stores. Never as a VRAM extension.

### (b) CUDA managed memory — `cudaMallocManaged` (host+device oversubscription)

**What it buys.** One pointer valid on host and device, with page migration on demand, so a
working set larger than VRAM can *run*. Genuinely useful for a training job whose activation
peak spikes, or for weights shared between a CPU preprocessor and a GPU kernel.

**Why it is the most dangerous option here.** Migration is page-granular over PCIe 3.0 x16
(~8–12 GB/s effective, far below the 192 GB/s VRAM bandwidth the 8B decode depends on). A
1.4 GB working set that does not fit does not "run slowly" — every SM stalls on faults, and
the driver may evict the *resident* 8B's pages to make room. On WDDM, a kernel that cannot be
preempted within the TDR timeout (default **2 s**) resets the display driver and **destroys
every CUDA context on the card, including production's**. That is exactly the
"1.4 GB+ working set → TDR" failure in the brief.

**Gate.** Only on tier ≥ 12G; only when free VRAM (after reserving the resident model) ≥
need + 1 GiB; cap the managed pool at 25 % of total; **never on the card that hosts
production**; never with a working set > 0.5 × free VRAM. On 6G/8G the answer is "disabled",
not "try it carefully".

**Not executed, stated plainly.** The only spare VRAM on this card is 82–129 MiB. The
oversubscription test *is* the TDR, so it was gated out rather than run against production.
The numbers above are from the CUDA programming model and the measured WDDM occupancy; they
are a design argument, not a measurement.

### (c) llama.cpp `--mmap` / `--no-mmap` / layer offload

| knob | what it does | measured / expected | failure mode |
|---|---|---|---|
| `--mmap` (default) | weights paged from the GGUF file; pages shared by all processes; low RSS | `llama_ws` 5008 MiB, RAM available 87 GiB | page faults on first touch; on a network/USB path, first-token latency spikes |
| `--no-mmap` | read into private anonymous RAM | +~4.9 GB per process, no sharing, slightly steadier decode | RAM exhaustion if several tenants; no VRAM benefit |
| `--mlock` | pin in RAM | removes page-out latency | needs working set quota; worsens pressure when RAM is tight |
| `-ngl N` | offload N layers to VRAM | 8B Q4 ≈ **150 MiB/layer** (4.9 GB / 33); 1B Q4 ≈ **19.6 MiB/layer** (prior measured) | `-ngl` sized to "just fit" leaves WDDM paging the *resident* model → TDR; an outright `cudaMalloc` failure only aborts the new server (safe) |
| `--ctx-size` × `--parallel` | KV per slot | `-ngl 99` 8B at ctx 2048 × 3 = **5858 MiB total** measured | context growth silently eats the guard band |
| `--no-kv-offload` | keep KV in RAM | frees VRAM, costs prefill/decode bandwidth | slower prefill |
| `--flash-attn`, `--tensor-split` | kernel / multi-GPU | not exercised (one GPU) | — |

**The key measured fact:** with the 8B at `-ngl 99`, **no second GPU model fits** on a 6 GB
card: free 109 MiB vs ~614 MiB for the smallest useful 1B/16-layer slice (prior measurement)
or ~1.0–1.3 GiB for a full 1B offload. The 1 GB guard makes that a hard refusal, not a
judgement call.

### 2.4 Decision matrix

| route | buys | primary failure | gate | 6G local | 8G rented | 12G rented | 24G rented |
|---|---|---|---|---|---|---|---|
| (a) file mapping | 1 copy of tensors in RAM; fast IPC | RAM thrash; not device-visible | RAM ≥ 2× model | OK for row store, useless for VRAM | OK | OK | OK |
| (b) managed memory | working set > VRAM *can* run | page thrash → **TDR kills production** | ≥12G, free ≥ need+1 GiB, pool ≤25 % | **disabled** | **disabled** | allow for ≤2 GiB spikes | allow for ≤6 GiB spikes |
| (c) `-ngl` offload of a 2nd model | GPU speed for a small model | "just fits" → paging → TDR | `free − need ≥ 1 GiB` | **no slice fits** | 512 MiB partial 1B only | 1B `-ngl 99` + 2–3 GiB training | multiple tenants |
| (c′) RAM model `-ngl 0` | 2nd model with 0 VRAM | none (CPU-bound) | always | **used** | used | used | used |

**Verdict:** on a card whose resident model already holds 95 % of VRAM, the correct
"shared/unified memory" answer is **(c′) RAM model + lease the resident VRAM model**, with
(a) reserved for the row store and (b) gated off. The prototype implements exactly that.

---

## 3. VRAM tier detector

`build/tmp/util_20261125/vram_tier.cu` → `vram_tier.exe` (g++ 16.1, 476 KB, no CUDA toolkit
needed at runtime).

### 3.1 Design — query only, no allocation probe

```
cuInit(0)                     -> driver loaded, NO context created
cuDeviceGetCount / cuDeviceGet
cuDeviceGetName
cuDeviceTotalMem_v2           -> total VRAM (the only size source)
nvmlDeviceGetMemoryInfo       -> FREE VRAM without a CUDA context
                                 (nvcuda.dll / nvml.dll loaded dynamically)
```

Deliberately absent: `cuCtxCreate*` (a primary context alone reserves ~100–200 MiB — 30–60 %
of the free VRAM being measured), `cudaMalloc`, `cuMemAlloc`, `cuMemGetInfo` (needs a current
context). If NVML is missing the binary falls back to the nvidia-smi CSV for *free* only; the
tier decision always comes from `cuDeviceTotalMem_v2`. Exit 2 on any measurement failure
(fail-closed).

### 3.2 Measured output on this box

```json
{"total_mib":6143,"free_mib":109,"free_src":"nvml","name":"NVIDIA GeForce GTX 1660 SUPER",
 "tier":"6G","budget_mib":5119,"integrated":0,"cc":"7.5",
 "probe":"cuDeviceTotalMem_v2+nvml","allocated":false}
```

### 3.3 Tier rules

| total VRAM | tier | nominal budget (total − 1 GiB) | note |
|---|---|---:|---|
| ≤ 6.5 GiB | **6G** | 5120 MiB | the local box; resident 8B consumes the card |
| ≤ 9 GiB | **8G** | 7168 MiB | one 8B resident + ~2.3 GiB free → only a 512 MiB slice passes the guard |
| ≤ 13 GiB | **12G** | 11264 MiB | 8B resident + 2–3 GiB training slice + 512 MiB extraction slice |
| otherwise | **24G** | 23552 MiB | all classes can own a slice |

The measured total is **6143 MiB**, one MiB under the nominal 6 GiB (driver-reserved); the
tier rule is written on `cuDeviceTotalMem_v2`, so it lands on 6G as intended.

---

## 4. Scheduler — priorities, budgets, windows, weighted slices

`build/tmp/util_20261125/scheduler.py` (pure logic + `plan()` + WDRR) and `demo.py`
(execution). `scheduler.py selftest` covers the guard arithmetic, tier caps, window gating and
credit proportionality (11/11 pass).

### 4.1 Job classes (declared, not inferred)

| prio | class | mode | declared VRAM | GPU weight | window | CPU threads | GPU unit |
|---:|---|---|---:|---:|---|---:|---:|
| 100 | **RSI drill** | lease | 0 (resident) | **0.68** | 24 h | 8 | 1.1 s |
| 80 | **W2/W3 training** | slice | 2048 MiB | **0.25** | 20:00–08:00 | 6 | 8.0 s |
| 60 | **W1 extraction** | slice | 512 MiB | **0.15** | 18:00–08:00 | 4 | 2.0 s |
| 40 | **W7 RAG** | lease | 0 (resident) | **0.17** | 24 h | 2 | 3.0 s |
| 20 | **W5 bench** | cpu | 0 | **0.08** | 22:00–06:00 | 2 | 1.5 s |

Priorities are strict (a higher class preempts at unit boundaries); weights are **absolute
shares of GPU wall-time**.  The **shipped default (2026-12-01) is a GPU weight sum of 0.85**
(RSI 0.68 + W7 0.17), which leaves ~15 % headroom; the historical 0.52 table (0.40 / 0.12) is
kept only for the run-A demo in §5.  CPU classes get thread budgets instead of GPU slices and
run concurrently, because they do not contend for the card.

### 4.1.1 Shipped default: 0.85 (T3.1 PASS)

`build/tmp/util_20261125/scheduler.py` now ships `rsi=0.68 / w7=0.17`; `selftest` asserts the
0.85 sum (11/11).  The measured gate is `doc/v10.1/arch_experiments_20261127.md` §3
(2026-11-27, same 90 s lease workload): util mean **86.65 %**, **79.04 GPU-s = 87.8 %** of the
window, health p95 **25.3 ms**, VRAM max **+21 MiB**, **0 TDR**, production pids unchanged.  The
old 53.76 % at 0.52 was deliberate headroom encoded in the weight table, not a hardware ceiling.
This is the **rental** scheduler prototype: it has no production effect (no production process
reads these weights).

### 4.2 Per-tier class caps

| class | 6G | 8G | 12G | 24G |
|---|---:|---:|---:|---:|
| RSI (lease) | 1536 | 2560 | 3584 | 7168 |
| W2/W3 | 1024 | 2048 | 3072 | 7168 |
| W1 | 512 | 1024 | 1536 | 3072 |
| W7 (lease) | 0 | 0 | 2048 | 3072 |
| W5 | 0 | 0 | 512 | 1536 |
| **Σ caps + guard** | 4096 | 6656 | 11776 | 23040 |

The last row is invariant-tested: `Σ caps + 1024 ≤ total` for every tier.

### 4.3 Admission control — free − 1 GiB or nothing

```
allow_slice  ⇔  need ≤ class_cap(tier)
             ∧  free_vram − need ≥ 1024 MiB
```

The guard is on **live free VRAM**, never on the nominal budget. Measured on this box:

| class | request | cap 6G | live free | free − need | verdict |
|---|---:|---:|---:|---:|---|
| W2/W3 | 2048 | 1024 | 109 | — | `cpu_fallback`: tier cap 1024 < 2048 |
| W1 | 512 | 512 | 109 | **−403** | `cpu_fallback`: −403 < 1024 guard |
| RSI / W7 | 0 (lease) | — | 109 | 109 | `lease` (0 MiB new VRAM) |

**The tier table alone is not enough.** At the measured free VRAM of 109 MiB, *every* tier —
including 24G — refuses slices, because the guard is evaluated against live free VRAM:

| tier | RSI | W2/W3 | W1 | W7 | W5 |
|---|---|---|---|---|---|
| 6G | lease | cpu_fallback | cpu_fallback | lease | cpu |
| 8G | lease | cpu_fallback | cpu_fallback | lease | cpu |
| 12G | lease | cpu_fallback | cpu_fallback | lease | cpu |
| 24G | lease | cpu_fallback | cpu_fallback | lease | cpu |

With the 8B resident and a healthy card (free = total − 5858 MiB), the tier table decides:

| tier | free (8B resident) | RSI | W2/W3 | W1 | W7 | W5 | slices granted |
|---|---:|---|---|---|---|---|---:|
| 6G | 286 MiB | lease | cpu_fallback | cpu_fallback | lease | cpu | 0 MiB |
| **8G** | **2334 MiB** | lease | cpu_fallback (2048 leaves 286 < 1024) | **run_slice** | lease | cpu | **512 MiB** |
| **12G** | **6430 MiB** | lease | **run_slice** | **run_slice** | lease | cpu | **2560 MiB** |
| **24G** | **18718 MiB** | lease | **run_slice** | **run_slice** | lease | cpu | **2560 MiB** |

**Consequence for the rental decision:** an **8 GB card cannot host the intended W2/W3
training slice next to the 8B** — it only fits a 512 MiB W1 slice. 12 GB is the smallest tier
on which the stated priority order can all run on the GPU.

### 4.4 Weighted deficit round robin (time slicing)

```
每 tick:  credit_i += weight_i × dt
dispatch: highest-priority class with pending work ∧ credit_i ≥ 0 ∧ guard-eligible
charge:   credit_i −= measured_gpu_seconds(unit);  served_i += measured_gpu_seconds
```

A unit's cost is its **measured** `prompt_ms + predicted_ms` from llama-server's own
timings, so drift in prompt length cannot break the shares. Long-run share converges to
`weight_i`; a class that overspent waits with negative credit. When no class is eligible the
scheduler **sleeps** — idling is a first-class outcome, never a fallback to a risky
allocation.

### 4.5 lease vs slice

| | slice | lease |
|---|---|---|
| cost | `need` MiB new VRAM | **0 MiB** |
| requires | `free − need ≥ 1024` | a healthy resident model |
| failure | TDR if the guard is bypassed | server queueing |
| used when | tier has headroom (≥12G) | card is saturated (this box) |
| measured | never granted on this box (0 slices) | 27 units / 49.0 GPU-s in run A |

---

## 5. Measured demo (isolated, 6 classes concurrently)

> Historical run-A/B tables below were measured with the **0.52** weight table.  The shipped
> **0.85** default is measured separately in `arch_experiments_20261127.md` §3 (§4.1.1 above):
> util mean **86.65 %**, **79.04 GPU-s**, health p95 **25.3 ms**, **0 TDR**.

### 5.1 Run A — quiet production (the clean before/after)

Phases: CPU control 12 s → baseline 60 s → scheduled demo 90 s → after 45 s. All six classes
ran for the whole demo window: RSI lease, W7 lease, W2/W3 CPU fallback (6 threads), W1 CPU
fallback (4 threads), W5 small-LLM decode on the RAM model, and the host data job.

| metric | baseline (60 s) | **demo (90 s)** | after (45 s) |
|---|---:|---:|---:|
| **util mean** | **1.48 %** | **53.76 %** | 6.73 % |
| util median | 1.0 | 51.0 | 1.0 |
| util p95 / max | 1 / 25 | 100 / 100 | 65 / 73 |
| share ≥ 90 % | 0.0 % | **38.5 %** | 0.0 % |
| share < 10 % | 98.3 % | **24.0 %** | 88.9 % |
| GPU-busy s (util ≥ 10 %) | 1.0 | **72.4** | 4.9 |
| idle runs ≥ 3 s | 2 (58.1 s) | 1 (3.0 s) | 2 (39.4 s) |
| longest idle | 41.3 s | **3.0 s** | 26.6 s |
| power mean / p95 | 36.7 / 37.2 W | **64.3 / 117.7 W** | 41.5 / 92.4 W |
| SM clock mean / max | 1542 / 1905 | **1822 / 1890** | 1566 / 1890 |
| **VRAM used mean / max** | 5858 / 5869 | **5864.7 / 5884** | 5841.9 / 5870 |
| `:8082` health p95 | 27.1 ms | **24.1 ms** | 26.4 ms |
| health failures | 0 | **0** | 0 |

**Scheduled GPU service:** 27 units, **49.01 GPU-s** = 54.5 % of the 90 s window, against a
declared GPU-weight sum of 0.52 for this historical run A (46.8 s expected). Prefill 34.79 s (**71.0 %**) / decode
14.22 s (29.0 %).

| class | units | GPU-s | weight quota | delivered / quota | prompt tok | gen tok | mean wall | queue p95 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| RSI drill | 24 | 36.58 | 36.0 | **101.6 %** | 2623 | 384 | 1686.8 ms | 733.3 ms |
| W7 RAG | 3 | 12.44 | 10.8 | 115.2 % | 1029 | 72 | 4149.1 ms | 5.1 ms |

RSI delivered its 40 % share to within 1.6 %; W7 overshot its 12 % share by one 4.1 s unit
(granularity, not a scheduling error) — both are shares of the historical 0.52 table; the
shipped table is 0.68 / 0.17. The 3.0 s longest idle is the deliberate headroom
that keeps 48 % of the card available to production.

**Non-GPU classes (all ran concurrently, none blocked):**

| class | result |
|---|---|
| W2/W3 CPU fallback | **26.54 GFLOPS** on 6 threads (control, alone: 28.47) — **−6.8 %** despite sharing the box with the GPU lease, the RAM model and the data job |
| W1 CPU fallback | 17.77 GFLOPS on 4 threads |
| W5 small LLM decode (RAM model) | 31 units, 496 tokens, mean wall 2905 ms → **5.5 output tok/s end-to-end**; pure decode **15.5 tok/s** measured on the same server in pre-flight (16 tokens / 1.03 s) |
| host data job | 8928 blocks, **18.72 GB** read+SHA-256+line-scanned, **203.8 MB/s**, 73.1 M lines |

**No-TDR evidence:** production PID alive before *and* after; `/health` failures 0; VRAM max
5884 MiB = baseline max + 15 MiB (WDDM jitter, no new allocation); min free 82 MiB; no new
compute app; detector probe errors 0; no abort condition fired.

*Sampling caveat (honest):* the `util ≥ 10 %` busy counter (72.4 s) is coarser than the
scheduled GPU-seconds (49.0 s) because a 1 s sample that catches any kernel is counted whole;
5 units alone account for ±1 s each. The two independent measures of the same window
(53.8 % mean util vs 54.5 % scheduled GPU share) agree to 0.7 pp.

### 5.2 Run B — production busy (contention case, not a clean replicate)

Run B (baseline 40 s / demo 60 s / after 30 s) coincided with **another agent's isolated
harness** (`phoenix_iso.exe` from `build/tmp/threadfix_20261125/.../fix_t8_l3_r2`) driving the
same resident 8B. The baseline was therefore already loaded, and the numbers must be read as
the *busy-card branch* of the design, not as before/after:

| metric | baseline (busy) | demo | after |
|---|---:|---:|---:|
| util mean | **62.5 %** (median 94.5) | **86.1 %** (median 95) | 6.4 % |
| lease units / GPU-s | — | 9 / 35.1 (58.5 % of window) | — |
| RSI queue p95 | — | **13 436 ms** (contention) | — |
| VRAM max | 5837 | 5849 | — |
| health failures | 0 | **0** | 0 |
| CPU job (6 threads) | control 28.44 GFLOPS | **18.30 GFLOPS** (28-thread contention) | — |

What it proves: under a card that is already 62 % busy the scheduler **still admitted its
weighted share** (58.5 % of the window in GPU-seconds, matching the historical 0.52 weight sum
plus unit granularity) and it did so by **queueing on the resident model (p95 13.4 s) instead of
allocating**, with VRAM flat and zero TDR/health failures. What it does not prove: a clean
marginal lift, because the baseline was not quiet. Run A is the headline.

---

## 6. Deployment notes — rented Windows box (8/12/24 GB unknown)

### 6.1 Before the first job

1. **Driver only is enough** for detection and scheduling: `vram_tier.exe` dynamic-loads
   `nvcuda.dll`/`nvml.dll`; the CUDA toolkit is only needed to build it.
2. **Detect once, store the tier** — `vram_tier.exe --out runtime_store\vram_tier.json`.
   Run it from a Scheduled Task at logon; the scheduler reads `tier` and re-probes *free* VRAM
   every 2 s with the same binary (no context, ~50 ms).
3. **Cross-check total:** `nvidia-smi` reports 6144 MiB while `cuDeviceTotalMem_v2` reports
   6143 — always tier on the CUDA number.
4. **Page file ≥ 64 GiB** (system-managed) if any managed-memory experiment is ever allowed;
   for the lease/RAM-model design 8 GiB is plenty.
5. **TDR window (optional, dedicated box only):** set
   `HKLM\SYSTEM\CurrentControlSet\Control\GraphicsDrivers\TdrDelay = 60` and
   `TdrDdiDelay = 60` (DWORD), reboot. This *delays* the reset so a thrash is visible in logs
   before the context dies; it does **not** make oversubscription safe. Do not set it on the
   shared production box.
6. **GeForce has no TCC.** Expect WDDM paging and keep the 1 GiB guard. A Quadro/Tesla rental
   could use TCC for steadier memory, at the cost of display output.

### 6.2 Per-tier llama-server recipe (the "one VRAM + one RAM" pair)

| tier | VRAM model | RAM model | GPU slices the scheduler may grant |
|---|---|---|---|
| 8G | 8B Q4 `-ngl 99 --ctx-size 2048 --parallel 3` (~5.9 GiB) | 1B Q4 `-ngl 0 -dev none --threads 4 --ctx-size 2048 --parallel 2` (0 MiB VRAM) | W1 512 MiB partial offload only; W2/W3 stays CPU |
| 12G | same 8B | same 1B (or 3B/`-ngl 0`) | W2/W3 2048 + W1 512 = 2560 MiB; W7 leases |
| 24G | same 8B | same 1B | W2/W3 7168, W1, W5 slices; W7 may take a 3 GiB private slice |
| 6G (local) | same 8B | same 1B | **none** — lease only |

Measured RAM-model cost: **682 MiB working set, 0 MiB VRAM**, 15.5 tok/s decode / 26.6 tok/s
prefill on 4 threads. Measured VRAM-model cost: **5858 MiB** at ctx 2048 × 3 (`-ngl 99`).

### 6.3 Monitoring and abort conditions (all armed in `demo.py`)

| signal | action |
|---|---|
| live free < 1 GiB + class need | refuse slice, CPU fallback, log `guard_refuse` with numbers |
| live free < 64 MiB | pause lease admission (never "try one more") |
| 2 consecutive HTTP errors in a class | drop that class for the window, record abort |
| health p95 > 3 × baseline | back off the lowest-priority GPU class for 30 s |
| util > 95 % for > 60 s **and** free < 500 MiB | suspected WDDM thrash: abort lowest-priority class |
| VRAM used jumps by > 256 MiB without a scheduler grant | fail closed, stop all slices |

### 6.4 Do-not list

- Do **not** launch a second GPU model on the card that hosts the 8B — 109 MiB free vs
  512 MiB minimum.
- Do **not** tune `-ngl` to "exactly fit". That allocation is the TDR; the guard band is the
  whole point.
- Do **not** enable managed-memory oversubscription on WDDM while a production model is
  resident — one thrash resets every CUDA context on the card.
- Do **not** trust the tier table without live free VRAM: at 109 MiB free, a 24G tier refuses
  every slice too.
- Do **not** run `--no-mmap` for a 4.9 GB model next to other tenants on a 32 GiB box.

---

## 7. Limitations — what was not measured

1. **Managed memory and file-mapping performance were not executed.** Both are gated off on
   a card with 82–129 MiB free; the test is the TDR. Their evaluation is design-level plus the
   measured WDDM occupancy, clearly labelled in §2.
2. **Production prefill/decode per request is unavailable** — `:8082` runs without
   `--metrics`/`--slots` and restarting it is forbidden here. The production 72.8/27.2 split
   is the 2026-11-22 audit; our 71.0/29.0 is the controlled lease replica.
3. **One GPU, one card, one resident model.** No multi-GPU, `--tensor-split`, or TCC test.
4. **Run B is not a clean replicate** (another agent's harness was active); it is reported as
   the contention branch.
5. **The demo's GPU work is a lease on production's model**, at 0.30 req/s — the same rate
   the production hint path generates. The alternative (a private GPU model) does not fit on
   this card, which is itself the main finding.

---

## 8. Answers in one line each

1. **Is the GPU under-used?** Yes, in shape: **1.5 % mean util in a quiet window**, 98.3 % of
   samples < 10 %, longest idle 41.3 s — the card is idle, not saturated.
2. **What is the 8B doing?** Prefill-dominated bursts: **71 % of busy time is prefill**,
   29 % decode (105 tok/s prefill, 32.1 tok/s decode) — the same shape as production's
   72.8/27.2.
3. **Can a second model get VRAM?** No: **109 MiB free vs 512 MiB minimum slice**; the guard
   refuses it, and it must.
4. **What should be done instead?** One model **in VRAM, leased**, one model **in RAM**
   (`-ngl 0`, 0 MiB VRAM, 15.5 tok/s), and weighted time slices over the lease: run A at the
   historical 0.52 table measured **1.5 % → 53.8 % mean GPU-busy (+52.3 pp)** with no TDR; the
   shipped **0.85** default measures **86.65 %** (T3.1, §4.1.1).
5. **Does the tier matter?** Yes: 8 GB only fits a 512 MiB slice beside the 8B; **12 GB is the
   smallest tier where W2/W3, W1 and the 8B can coexist**; 24 GB fits everything.
6. **What must never happen?** A managed-memory or "just fits" allocation on the production
   card. The scheduler idles instead — that is by design.

---

## 9. Artifacts and reproduction

| path (under `build/tmp/util_20261125/`) | contents |
|---|---|
| `sampler.py` | 1 s GPU sampler (JSONL + summary) |
| `vram_tier.cu`, `vram_tier.exe` | tier detector source + binary |
| `scheduler.py` | tiers, classes, guard, `plan()`, WDRR, selftest |
| `tier_matrix.py` | §4.3 tier × free-VRAM matrix |
| `cpu_job.cpp`, `cpu_job.exe` | deterministic CPU matmul job |
| `demo.py` | run A/B orchestration + evidence |
| `results/baseline.jsonl(.summary.json)`, `demo.jsonl`, `after.jsonl` | run A raw + summaries |
| `results/demo_timeline.jsonl` | per-unit lease timings |
| `results/evidence.json` | all run A tables above |
| `results/plan.json`, `tier.json`, `tier_matrix.md` | decisions |
| `results/runB/…`, `results/runB_stdout.txt` | contention run |
| `results/demo_stdout.txt` | run A console log |

```powershell
cd E:\079\v6.0Alixander\phoenix\build\tmp\util_20261125
.\vram_tier.exe                                       # tier JSON
python scheduler.py selftest                          # 11/11
python scheduler.py plan --tier 12G --free 6430 --at 22.5
python tier_matrix.py
# private RAM model (0 MiB VRAM), then the measured demo:
#   outsides\llamacpp\build-gcc\bin\llama-server.exe -m GGUF_models\tinyllama-1.1b-chat-v1.0.Q4_K_M.gguf
#     --host 127.0.0.1 --port 18082 --ctx-size 2048 --parallel 2 --threads 4 --n-gpu-layers 0 -dev none
python demo.py --baseline 60 --demo 90 --after 45 --prod-pid 38344
```

**Private server shut down and verified:** port 18082 closed, PID 32216 gone, production PIDs
44680 / 38344 / 30268 / 24812 unchanged.
