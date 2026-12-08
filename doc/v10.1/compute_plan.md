# Compute plan — W1–W7 on the given RTX 5070 Windows box (v10.1)

> **Status: doc-only plan + reviewed-not-executed script skeletons. No build, no product code,
> no production touch, no `compile.bat`, no git commit.**
> Nothing here authorises a change to the live host. Every run described happens on **the box**
> (the RTX 5070 Windows machine), in an isolated directory, on private ports, against its own
> store. `E:\079\v6.0Alixander` keeps running production untouched.
>
> **Date:** 2026-11-26 (rev 2). **Supersedes:** the 2026-11-24 "rent a Windows GPU box" plan —
> there is **no machine to choose and no rental to size**. See Appendix H for what was removed.
> **Owner:** Lead (the box, the decisions), one operator.
> **Read with:** `memory_and_scheduler.md` (tiers, guard, `vram_tier.exe`, `scheduler.py`,
> measured 1.5 %→53.8 % util), `rsi_readiness.md` §5, `rsi_ideas.md` §6,
> `capability_roadmap_ideas.md` (I1/I3/I7/I11/I12), `matrix_vsync_audit.md`,
> `video_segmentation_corrected.md`, `audio_env_decomposer_4class.md`,
> `io_image_head_wiring.md`, `rsi_fair_gpu_trial.md` §5, `deployment_ha_audit.md` §7.4,
> `next_moves_2026-11-24.md`.

---

## 0. Recommendation in one page

**The machine is given, not bought.** An RTX 5070 Windows box, 8–12 GB VRAM (exact SKU unknown),
system RAM **unknown**, **no choice of machine**, and **no compute bill — electricity only**. The
plan therefore stops asking "which card?" and starts asking "what does this card, measured on
day 1, actually allow?" — and it is written so that either answer (8 GB or 12 GB, 8 GB RAM or
32 GB) has a pre-decided route.

| item | reality |
|---|---|
| OS | Windows (required anyway: `phoenix_main.exe` + the PowerShell RSI supervisor are Windows-only) |
| GPU | **RTX 5070** — Blackwell, compute capability **12.0 (sm_120)**. VRAM **8 or 12 GB, unknown until probed** |
| kernels | sm_120 needs **CUDA 12.8+**; the bundle now ships `bin\cuda120\llama-server.exe`, built and verified for sm_120 (71 cubins, zero sm_75 — §1.5 measured result), so the sm_75 `build-cuda` binary is never used on the box |
| CPU | unknown (assumed 8–16 logical cores; **it is the bottleneck for W1**) |
| RAM | **unknown**; decides whether the 8B and the LLaVA extractor may run together (§1.3) |
| storage | **C: ≈80 GB after cleanup, D: 10 GB, external ≈100 GB** → three-disk discipline (§1.7) |
| cost | **0 compute**, ≈0.35–0.45 kW under load ⇒ ~3–4 kWh/day ⇒ ~¥2/day, ~¥25–40 for the sprint |
| the local box | GTX 1660 SUPER **6 GB** (+ 64 GB "shared GPU memory" = system RAM over PCIe) — **production host; assembly and analysis only, never extraction** |

**What the sprint is still allowed to decide** (unchanged, and still the point):

1. Does the 128→4096 row projector pass its held-out gate at ≥2 k pairs (W2)?
2. Does rows-RAG beat text-RAG by 5 pp (W7)?
3. Do the audio-env separability numbers survive a disjoint word sample (W3)?
4. Does the image head deliver +5 pp on 1 k held-out images (W4)?

**What it is no longer allowed to become:** a GPU-capability purchase. There is nothing to buy.
The box buys **isolation, one clock, and a working llama.cpp** — that is all, and it is enough.

**Four facts that set the frame** (all verified in this tree; the first is new today):

1. The tier and the plan are **derived from measurements, not from specs**: `vram_tier.exe`
   returns `{"total_mib":6143,"free_mib":71,"tier":"6G","cc":"7.5","allocated":false}` on the
   local box right now — a card that is 99 % full and still answers without allocating a byte.
2. The window-5 row channel is live in production: 4/4 triplets, `context_units_used=16`
   (`m1_fullchain_verification.md` 9/9; `window5_units_empty_fix.md` 20/20, `used=16`).
3. Boot is no longer the wedge: async WAL maintenance + warmup gate; 3 h S1 stability run shows
   0 restarts, 0 crashes, 0 WER events (`stability_evidence/S1_window5prod_2026-11-24.md`).
4. Every recent "GPU-days" proposal was rejected on data; the only purchase that survived is
   **extraction at scale**. This plan keeps that discipline: the GPU buys **n**, not improvement.

---

## 1. Hardware — the machine we do not choose

### 1.1 Known, unknown, and what each unknown breaks

| property | state | why it matters | decided by |
|---|---|---|---|
| GPU model | **RTX 5070** (Blackwell, sm_120) | needs CUDA 12.8+ kernels (§1.5) | `nvidia-smi`, `vram_tier.exe` |
| VRAM | **8 or 12 GB — unknown** | 12 GB: 8B + one 2–3 GiB training slice. 8 GB: 8B resident **only**, W2/W3 on CPU (§7.2) | `cuDeviceTotalMem_v2` |
| system RAM | **unknown** | parallel vs sequential vs CPU-only (§1.3); also whether the 4.58 GiB GGUF can stay mmap'd | `Win32_ComputerSystem.TotalPhysicalMemory` |
| logical cores | unknown (8–16 assumed) | W1 is CPU-bound: 19,200 frames × 1.95 s/frame ≈ 10.4 CPU-h single-thread | `Win32_ComputerSystem.NumberOfLogicalProcessors` |
| driver | unknown | CUDA 12.8 UMD needs ≈ driver 570+; CUDA 13.x runtime needs ≈ 580+ | `nvidia-smi --query-gpu=driver_version` |
| CUDA toolkit | unknown (maybe none) | only needed to *build*; `vram_tier.exe` needs the driver only | `nvcc --version`, install list |
| disks | **C: ≈80 GB free after cleanup, D: 10 GB, external ≈100 GB** | the three-disk discipline is not a preference, it is arithmetic (§1.7) | `Get-PSDrive` |
| page file | unknown | 8–16 GiB RAM needs an explicit ≥16 GiB page file or the 8B mmap thrashes | `Win32_PageFileUsage` |
| cost | electricity only | no booking, no preemption, no egress; the constraint is **the user's attention** | — |

**No machine choice.** §1 of the 2026-11-24 plan ("size ladder", "first choice / cheaper choice",
"AWS vs Paperspace", "the Linux option", "$/24 h") is **deleted**: there is nothing to choose
between. The equivalent content is now §1.2–§1.4, which adapts the *work* to whatever the probe
finds instead of adapting a *budget* to a catalogue.

### 1.2 The defensive dual probe — two numbers before any work

Two independent, **allocation-free** probes run before the first job and again at every window
change. Both must succeed; a failure is `UNKNOWN`, and `UNKNOWN` means **CPU-only** (fail-closed),
never "assume 12 GB".

**Probe A — VRAM tier** (`cuDeviceTotalMem_v2`, plus NVML for free VRAM):

```powershell
C:\phx\tools\vram_tier.exe --out C:\phx\runtime\vram_tier.json
# {"total_mib":6143,"free_mib":71,"free_src":"nvml","name":"NVIDIA GeForce GTX 1660 SUPER",
#  "tier":"6G","budget_mib":5119,"integrated":0,"cc":"7.5","probe":"cuDeviceTotalMem_v2+nvml",
#  "allocated":false}
```

* It loads `nvcuda.dll`/`nvml.dll` dynamically → **works on a box with a driver and no toolkit**.
* It creates **no context**, calls **no** `cuCtxCreate`/`cudaMalloc`/`cuMemGetInfo`. That is not
  pedantry: a primary context alone reserves ~100–200 MiB, i.e. 30–60 % of the free VRAM being
  measured on a nearly-full card (`memory_and_scheduler.md` §3.1).
* Exit **2** = cannot measure = fail closed. The tier comes from `cuDeviceTotalMem_v2` **only**;
  `nvidia-smi`'s total (6144 MiB) is a cross-check, never the source (the CUDA query says 6143).
* On the 5070 expect `cc:"12.0"` and `tier:"8G"` (8192 MiB laptop SKU) or `tier:"12G"`
  (12288 MiB desktop SKU). Any other tier ⇒ the box is not the box we were told about: stop,
  re-confirm with the owner, do not adapt the plan silently.

**Probe B — RAM / cores / page file** (`Win32_ComputerSystem`):

```powershell
$cs  = Get-CimInstance Win32_ComputerSystem
$os  = Get-CimInstance Win32_OperatingSystem
$cpu = Get-CimInstance Win32_Processor | Select-Object -First 1
$pf  = Get-CimInstance Win32_PageFileUsage
[pscustomobject]@{
  total_phys_gib = [math]::Round($cs.TotalPhysicalMemory / 1GB, 2)   # the number asked for
  visible_gib    = [math]::Round($os.TotalVisibleMemorySize / 1MB, 2) # what Windows will hand out
  logical_cpus   = $cs.NumberOfLogicalProcessors
  cpu_name       = $cpu.Name.Trim()
  pagefile_mb    = ($pf | Measure-Object AllocatedBaseSize -Sum).Sum
  pagefile_auto  = $cs.AutomaticManagedPagefile
} | ConvertTo-Json
```

* **Tier on `visible_gib`, record `total_phys_gib`.** With VBS / Memory-integrity / Hyper-V or an
  iGPU reservation, `TotalVisibleMemorySize` can sit 1–4 GiB below `TotalPhysicalMemory`; the plan
  must use what is *usable*, not what was sold.
* `Win32_PhysicalMemory` (per-DIMM) is a second cross-check; it answers "is it one 8 GB stick?"
  which decides whether a RAM upgrade is a 2-minute job (record, do not act).
* RAM tiers: **≥32 GiB → `32G`**, **≥24 → `24G`**, **≥16 → `16G`**, **≥8 → `8G`**, else `4G`
  (unsupported; CPU-only with 8-frame shards).

**Where the results live.** `runtime_store/compute/rtx5070_<yyyymmdd>/hw_probe.json` (local repo,
versioned as doc evidence) with this contract — the same schema every run appends to:

```json
{
  "schema": "phoenix.hw_probe.v1",
  "when_utc": "2026-11-27T02:10:00Z",
  "host": "the box",
  "vram": {"total_mib": 12288, "free_mib": 11800, "free_src": "nvml", "tier": "12G",
            "name": "NVIDIA GeForce RTX 5070", "cc": "12.0", "probe": "cuDeviceTotalMem_v2+nvml",
            "allocated": false},
  "ram": {"total_phys_gib": 32.0, "visible_gib": 31.7, "tier": "32G"},
  "cpu": {"name": "<from Win32_Processor>", "logical": 16},
  "pagefile": {"allocated_mb": 16384, "automatic": false},
  "disks": {"C": {"free_gib": 78.2}, "D": {"free_gib": 9.7}, "E": {"free_gib": 96.4}},
  "plan": {"concurrency": "parallel", "ctx": 4096, "parallel": 3, "w23": "cpu", "w1": "cpu"},
  "verdict": "ok",
  "note": "tier from cuDeviceTotalMem_v2; RAM tier from TotalVisibleMemorySize"
}
```

**Defensive rules (binding).**

1. **Both probes, every window.** RAM and free VRAM change under you (another user, a game, a
   browser tab, a Windows Update reboot). The probe is cheap (~50 ms for free VRAM) and the plan
   re-derives from it; a cached plan older than one window is not evidence.
2. **`UNKNOWN` ⇒ CPU-only**, never a guess. A guessed 12 GB on an 8 GB card is a TDR (§5.2).
3. **Probes never allocate.** If a probe needs `cudaMalloc` to answer, the question is wrong.
4. **Probe before the first `-ngl 99` start, not after.** A preflight that runs after the server
   loaded its tensors measures the wrong card.
5. **Record the cross-check disagreement.** `nvidia-smi` 12288 vs `cuDeviceTotalMem_v2` 12287 is
   normal (driver reservation); a >256 MiB disagreement means another tenant or an iGPU is
   sharing the adapter — investigate before allocating.

### 1.3 RAM plan matrix — the unknown that decides the shape of the day

The 8B Q4_K_M is 4.58 GiB on disk and **5,858 MiB resident in VRAM** at `ctx 2048 × --parallel 3`
(measured on the 1660 SUPER). With `--mmap` (default) its weights also occupy ~5.0 GiB of **page
cache**; the LLaVA ViT-L/14-336 tower is ~1.2 GB + 0.27 GB projector in fp32, and PyTorch/torch
CPU adds ~0.5–1.5 GB of RSS on top. That is the arithmetic the RAM tier has to survive.

| RAM tier | 8B in VRAM | 8B ctx × slots | LLaVA / extractor | concurrency | what breaks first |
|---|---|---|---|---|---|
| **≥32 GiB** | yes, `-ngl 99` | **4096 × 3** | CUDA port allowed (if §1.5 is green) | **parallel** — 8B + extractor + CPU jobs | nothing; keep page file 16 GiB and `--mmap` |
| **≥24 GiB** | yes, `-ngl 99` | **2048 × 3** (narrowed) | CUDA port, **batch 1** | parallel, narrowed ctx | page cache eviction of the 4.6 GiB GGUF → first-token spikes |
| **≥16 GiB** | yes, but **never with the extractor** | **2048 × 1** | **sequential only** | **sequential single-model**: stop 8B → extract → stop extractor → start 8B | RSS: 5.0 weights + 2–3 extractor + 3–4 OS > 16 → swap thrash |
| **≥8 GiB** | **no** (a 1B RAM model `-ngl 0` at most, or nothing) | — | CPU, 8-frame shards | **CPU-only** | Python + torch + OS ≈ 3–4 GB before any model; the 8B mmap thrashes |

Rules that follow from the table:

* **Never `--no-mmap`** on ≤32 GiB: it converts one shared 4.58 GiB page-cache copy into a private
  anonymous 4.9 GB per process — exactly the difference between "fits" and "swaps".
* **`--parallel` is a RAM *and* VRAM knob.** KV is ~131 KB/token for this model (32 layers × 2 ×
  1024 dims × 2 B), so `ctx 2048 × 3` = ~805 MB KV, `2048 × 2` = ~537 MB, `4096 × 3` = ~1.6 GB.
  Narrowing slots is the cheapest way to buy back both.
* **On `16G`, the swap is a schedule, not a hope.** `scheduler.py` gives W2/W3 a window
  (20:00–08:00) and the operator stops the 8B inside it; a "both at once" attempt on 16 GiB is an
  **invalid measurement, not a negative result** (the same rule as S6).
* **On `8G`, the GPU is a single-tenant card.** Everything below §7.2 applies; do not "try" the
  parallel layout.

### 1.4 VRAM plan matrix — what `scheduler.py` will actually grant (8G vs 12G)

Per-class ceilings by tier (from `scheduler.py` `TIERS`, invariant-tested `Σ caps + 1024 ≤ total`)
and the **measured** verdicts for this plan's two candidate cards, run today against the real
prototype:

```text
python scheduler.py plan --tier 8G  --free 2334 --at 22.5   -> granted 512 MiB,  refused ["w23"]
python scheduler.py plan --tier 12G --free 6430 --at 22.5   -> granted 2560 MiB, refused []
```

| class | prio | mode | 8G cap | 12G cap | 8G verdict (free 2334) | 12G verdict (free 6430) |
|---|---:|---|---:|---:|---|---|
| **RSI drill** | 100 | lease | 2560 | 3584 | **lease** (0 MiB) | **lease** (0 MiB) |
| **W2/W3 train** | 80 | slice 2048 | 2048 | 3072 | **cpu_fallback** — 2334−2048 = 286 < 1024 | **run_slice** — 6430−2048 = 4382 |
| **W1 extract** | 60 | slice 512 | 1024 | 1536 | **run_slice** — 2334−512 = 1822 | **run_slice** — 6430−512 = 5918 |
| **W7 RAG** | 40 | lease | 0 | 2048 | **lease** | **lease** |
| **W5 bench** | 20 | cpu | 0 | 512 | **cpu** | **cpu** |

**Read the two rows that matter:**

* **12 GB** = the smallest tier on which the declared priority order can all run on the GPU. The
  8B stays resident at ~5.86 GiB, ~6.4 GiB is free, W2/W3 gets its 2 GiB slice, W1 its 512 MiB.
* **8 GB** = the 8B eats the card; there is no room for a co-resident training slice. That is not
  a judgement call — `scheduler.py` refuses it on the guard arithmetic (`free − need < 1024`).
  **W2/W3 therefore run on CPU on 8 GB** (§7.2). W1's 512 MiB slice *does* pass — but only if
  §1.5 is green and the `--device cuda` port exists, which it does not today.
* **Lease is the trick that works on every tier.** W7 and RSI are served by the *already
  resident* 8B over HTTP: 0 MiB of new VRAM, no allocation, no TDR risk. On the local 6 GB card
  that pattern is what produced the measured **1.5 % → 53.8 % mean GPU-busy** (§1.9). The 5070
  does not need to allocate to be busy.

### 1.5 Blackwell / sm_120 risk block — the one day-1 failure that is not our code
*(route A build executed and verified 2026-11-26 — see the measured result at the end of this
section; the box-side 3-command check still runs on day 1.)*

**The risk in one paragraph.** The RTX 5070 is Blackwell (GB20x), compute capability **12.0
(sm_120)**. CUDA binaries are not forward-compatible at the SASS level: a cubin built for sm_75
(the 1660 SUPER) **cannot load** on sm_120. Forward compatibility exists only through **PTX JIT**,
and only when the PTX was produced by a toolkit new enough for the target — **sm_120 requires
CUDA 12.8+**. Our vendored llama.cpp defaults to `CMAKE_CUDA_ARCHITECTURES "60;61;70;75;80"`, and
the production GPU server (`outsides/llamacpp/build-cuda`, MSVC 17 2022 + CUDA 13.5,
`GGML_NATIVE=ON`) resolves to **`native` = sm_75 only**, because that is the card it was built on.
Copying that `llama-server.exe` to the 5070 is a coin flip we do not take: either the driver JITs
the embedded compute_75 PTX (slow first load, some kernels still refuse) or it dies with exactly
one message.

**The failure signature to look for** — first 50 lines of the server's stderr:

```text
ggml_cuda_init: failed to initialize CUDA: no kernel image is available for execution on the device
CUDA error: no kernel image is available for execution on the device
```

or a `GGML_ASSERT` inside `ggml-cuda`, or a `/health` that never answers while VRAM stays at 0.
**`no kernel image` is a build/arch problem, never a driver problem.** Do not "reinstall the
driver" and do not retry the same binary at a smaller `-ngl`.

**Day-1 check — 3 commands, 5 minutes.**

```powershell
# 1) card, driver, and the compute capability from the driver itself
nvidia-smi --query-gpu=name,memory.total,driver_version,compute_cap --format=csv,noheader
#    expect: NVIDIA GeForce RTX 5070, 12288 MiB, 5xx.xx, 12.0     (or 8192 MiB for the 8 GB SKU)

# 2) the CUDA-side cross-check (cc from cuDeviceGetAttribute)
C:\phx\tools\vram_tier.exe

# 3) start the 8B Q4 the way W7 will, and read stderr (sm_120 build, not the CPU fallback)
C:\phx\bin\cuda120\llama-server.exe -m C:\phx\models\Llama-3.1-8B-Instruct-Q4_K_M.gguf `
  --host 127.0.0.1 --port 8082 --ctx-size 2048 --parallel 3 --threads 8 --n-gpu-layers 99 `
  2> C:\phx\runtime\8b.err.log
Select-String -Path C:\phx\runtime\8b.err.log -Pattern 'no kernel image|CUDA error|ggml_cuda'
nvidia-smi --query-gpu=memory.used --format=csv,noheader   # expect ~5.8-6.5 GiB, not 0
```

* **Green** (answers, ~6 GiB used, "2+2" → 4): kernels are fine, record `cc=12.0` in `env.json`
  and move on. No rebuild.
* **Red** (`no kernel image`): with the shipped `bin\cuda120` binary this is the box/driver, not
  the arch list — check the driver first (a CUDA 13.x runtime needs ≥580). If the driver is fine,
  rebuild for sm_120 (§1.5 below, 10–20 min).

**The rebuild — two routes, both ~10–20 min. Route A's build tree measured 0.32 GiB; route B
needs ~3 GB more for the toolkit itself.**

*Route A (preferred): cross-build on the local 1660 SUPER box.* `nvcc` compiles device code for an
architecture that is **not present**; this box's CUDA 13.5 supports `compute_120`/`sm_120`
(verified: `nvcc --list-gpu-arch` → `compute_120, compute_121, compute_107, …`). No toolkit install
on the box, no 3–5 GB on its C: drive.

```bat
REM ---- route A: build sm_120 on the local box, ship the exe ----
REM LLAMA_BUILD_EXAMPLES=ON is MANDATORY even though only llama-server is wanted:
REM the target is defined in examples\server, and with examples OFF it is not
REM generated at all (MSB1009 ... llama-server.vcxproj).
REM CMAKE_CUDA_FLAGS=-Xcompiler=/Zc:preprocessor is MANDATORY on CUDA 13.5 + MSVC:
REM CCCL hard-errors "MSVC/cl.exe with traditional preprocessor is used" (C1189).
set "SRC=E:\079\v6.0Alixander\phoenix\outsides\llamacpp"
cmake -S "%SRC%" -B "%SRC%\build-cuda-120" -G "Visual Studio 17 2022" -A x64 ^
  -DGGML_CUDA=ON -DCMAKE_CUDA_ARCHITECTURES=120 -DGGML_NATIVE=OFF ^
  -DLLAMA_CURL=OFF -DLLAMA_BUILD_TESTS=OFF -DLLAMA_BUILD_EXAMPLES=ON ^
  -DCMAKE_CUDA_FLAGS=-Xcompiler=/Zc:preprocessor ^
  -DCMAKE_BUILD_TYPE=Release
cmake --build "%SRC%\build-cuda-120" --config Release --target llama-server -j 12

REM verify the device code really is sm_120 before shipping it.
REM The fatbin lives in ggml-cuda.dll, NOT in the exe: cuobjdump on llama-server.exe
REM prints "does not contain device code" and would pass a broken arch list silently.
"C:\Program Files\NVIDIA GPU Computing Toolkit\CUDA\v13.5\bin\cuobjdump.exe" ^
  --list-elf "%SRC%\build-cuda-120\bin\Release\ggml-cuda.dll" | findstr sm_120
REM must print 71 sm_120 lines and ZERO sm_75 lines (2026-11-26 measured: 71 / 0)
```

`build-cuda-120` is a **new** directory on purpose: overwriting `build-cuda` would rewrite the
production GPU server's binary, which this plan forbids. Ship to the box the whole closure:
`llama-server.exe` + `llama.dll` + `ggml.dll` + `ggml-base.dll` + `ggml-cpu.dll` +
`ggml-cuda.dll` + `cudart64_*.dll`, `cublas64_*.dll`, `cublasLt64_*.dll` from the CUDA `bin`
(or put `C:\Program Files\NVIDIA GPU Computing Toolkit\CUDA\v13.5\bin` on the box's `PATH`).
The exe alone does not start without the llama/ggml DLLs; the bundle ships the whole
`bin\cuda120\` directory.
Route A requires the box's driver to support the CUDA 13.x runtime (**≈ 580+**). If the box is on
570–579, use CUDA 12.8 semantics: build with a 12.8 toolkit (not installed locally — that is
route B's install, or `winget`/NVIDIA archive) or fall back to `-ngl 0` for the day.

*Route B: build on the box.* Install the CUDA Toolkit (12.8+ or 13.x, ~3–5 GB on C:, ~10 min), then
the same two `cmake` commands with `-DCMAKE_CUDA_ARCHITECTURES=120`. This is the route when the
box has no toolkit **and** the driver is too old for route A.

**Cost and verification.** 10–20 min of wall time, **0 GPU seconds**; the build tree under
`outsides\llamacpp\build-cuda-120` **measured 0.32 GiB** on 2026-11-26 (the earlier "~3 GB build
dir + ~10 GB MSVC intermediates" estimate was ~30× high; delete the tree after the dist is
shipped). After the rebuild: re-run the 3-command check; then record decode tok/s from a
64-token prompt — a healthy 5070 should be **≥60 tok/s** for 8B Q4; a JIT-PTX fallback lands
~20–40 tok/s and is a red flag to investigate, not a pass.

**Measured result (2026-11-26, this box — route A executed, G1 closed).** Built into
`outsides\llamacpp\build-cuda-120` with the two commands above **plus two flags the existing
`build-cuda` cache already carried**:

* `-DLLAMA_BUILD_EXAMPLES=ON` — the `llama-server` target is defined in `examples\server`; with
  examples OFF the target is not generated at all and the build dies with
  `MSB1009: 项目文件不存在 … llama-server.vcxproj`. Tests stay OFF.
* `-DCMAKE_CUDA_FLAGS=-Xcompiler=/Zc:preprocessor` — CUDA 13.5's CCCL hard-errors
  *"MSVC/cl.exe with traditional preprocessor is used"* (`fatal error C1189`) on every `.cu` that
  includes `<cuda/std/…>` without it.

Configure 36 s, build **21 min** wall on `-j 12`, build tree **0.32 GiB** (measured; the ~3 GB
estimate is conservative), **0 GPU seconds**. Artifacts in `build-cuda-120\bin\Release`:
`llama-server.exe` **3,100,672 B**, sha256 `d8e0e58923c4…`; the device code is in
`ggml-cuda.dll` **106,320,896 B**, sha256 `0dd1c4a64635…`. `cuobjdump --list-elf ggml-cuda.dll`
→ **71 cubins, all `sm_120`, zero `sm_75`**; `--list-ptx` → 71 `sm_120` PTX files. The binary
self-reports `CUDA : ARCHS = 1200`, `version: 4753 (733dd8df)`, MSVC 19.44.35229.0. (The
production `build-cuda` cache also sets `GGML_CUDA_FORCE_MMQ=ON`; that is a per-build perf
switch for sm_75, not required for correctness, and was deliberately **not** mirrored — the
sm_120 build keeps upstream defaults, `GGML_CUDA_FORCE_MMQ: no`.)

**1660 SUPER (sm_75) behaviour — measured.** The binary starts on this card and enumerates it
(`--version`, `--list-devices` → `compute capability 7.5`, `CUDA : ARCHS = 1200`), loads a model,
and dies at the **first kernel launch** with exactly the documented signature:

```text
ggml_cuda_compute_forward: ADD failed
ggml-cuda.cu:73: CUDA error
CUDA error: no kernel image is available for execution on the device
```

abort `0xC0000409`, i.e. the **clean-error branch** — there is no PTX-JIT fallback, because the
embedded PTX is `compute_120` and PTX JIT only goes forward (PTX≥target), never down to sm_75.
That is the intended, predictable outcome and it is the direct proof the arch list is 120-only.
Production `:8082` was untouched throughout (same PID 38344, `/health` `{"status":"ok"}`, VRAM
back to 5,839 MiB). The self-test used `-ngl 1` on a 1.1B GGUF solely to keep the allocation
small — the 8B was never loaded against the live card.

**Also on the list, and cheap to rule out:** `torch`. If W2/W3 ever use the GPU (they do not by
default — see §7.2), the wheel must be a **cu128+ build**; a CPU wheel plus a Blackwell card is
another "no kernel image", this time from PyTorch. Since W2 (ridge) and W3 (60 s train) are
CPU-cost work, the plan simply **does not install a GPU torch on the box** — one less risk.

### 1.6 The local box: 6 GB dedicated, 64 GB "shared", and why it stays production-only

Measured, not assumed: **NVIDIA GeForce GTX 1660 SUPER, 6,143 MiB via `cuDeviceTotalMem_v2`**,
driver 621.24, cc 7.5, WDDM; **free 71 MiB** at the time of writing because the production 8B
holds 5,858 MiB of 6,143. The owner's box also exposes **64 GB of "shared GPU memory"**.

* **Shared GPU memory is not VRAM.** It is system RAM reached over PCIe at ~8–12 GB/s, granted by
  WDDM when an allocation exceeds the card. A working set that "fits" there does not run slowly —
  every SM faults, and the driver may evict the *resident* 8B's pages to make room. On WDDM that
  is the TDR path (`memory_and_scheduler.md` §2(b)); the 1 GiB guard exists for it.
* **The 6 GB card can never host a second GPU tenant**: 512 MiB is the smallest useful slice and
  measured free is 71–129 MiB. `scheduler.py` returns `lease` for everything and `cpu_fallback`
  for W1/W2/W3 (§1.4 table, 6G row) — by construction, not by mood.
* **Its role in this plan is therefore fixed:** assembly, labelling, analysis, preregs, docs, the
  W2/W3 CPU reproductions (seconds–minutes), and the **sm_120 cross-build** of §1.5. It runs
  **no extraction** (that is 10.4 CPU-h single-thread and would compete with production), and it
  is **never** the box that the 48 h drill runs on.
* Its 64 GB shared pool does buy one thing honestly: big **CPU** jobs (a 20 k × 4096 ridge is
  328 MB of float32; FSC ASR in 64 GB is comfortable). Use it as a batch CPU machine, not as a
  12 GB GPU.

### 1.7 Storage: three disks, one discipline, and the 10 GB that makes it mandatory

| disk | ≈free | holds | cap | never |
|---|---|---:|---|---|
| **C:** | 80 GB after cleanup | **tools + models** ≈15–24 GB: Python 3.11 venv 4, CUDA toolkit **+** sm_120 build tree 0 or 9 (**route B only**; route A builds on the local box), 8B GGUF **4.58 GiB**, LLaVA tower 1.2 + projector 0.27, audio/video ONNX heads 0.2, bundle + runtime DLLs 2, repo tools 2, eval items 1 | **soft 30 GB** | extraction output, corpora, a second GGUF copy |
| **D:** | **10 GB** | **hot workspace**: decoded frames, npz rows, per-shard manifests, run logs | **hard 7 GB** (guard at 2 GB free) | corpora trees (MUSAN is 11.73 GB — larger than the whole disk), a second copy of anything on E: |
| **external** | ≈100 GB | **corpora + archives**: HMDB51 2.01 GB (6,767 files), MUSAN 11.73 GB extracted (+10.32 GB archive), FSC 2.07 GB (30,050 wavs), Tiny-ImageNet 0.22 GB, GGUF source copies 5, snapshot/shipping zips 5–20, `SHA256SUMS` | **none** | a network share (first-token latency and flakiness), exFAT if NTFS is possible (long paths, no permissions) |

**Why this is arithmetic, not taste.** 19,200 frames at 336 px JPEG ≈ 0.8–1.2 GB; `frame_means`
(19,200 × 4096 × f32) = **314.6 MB**; `live128` (19,200 × 128 × f32) = **9.8 MB**. But the
per-frame 576 × 4096 matrices are **19,200 × 576 × 4096 × 2 B ≈ 90.6 GB** — 9× the D: drive and
almost the whole external disk. So "store `frame_means` only" is not an optimisation on this box;
it is the difference between having a plan and not having one. Per shard (75 clips × 64 frames =
4,800 frames) the hot footprint is **≈0.3 GB of frames + 79 MB of rows**, so the
delete-frames-after-rows discipline keeps D: more than an order of magnitude under its cap.

**The discipline (binding, and the batch skeleton enforces it).**

1. **Corpora live on E: only.** Stage *one shard's worth* onto D: at a time — never the tree.
   MUSAN is staged **per file group**, because 11.73 GB does not fit on 10 GB.
2. **frames → rows → delete frames**, per shard, in that order. Frames are deleted **only** after a
   rows file exists **and** its sha256 is written to the manifest. The skeleton refuses otherwise.
3. **No second working copy.** One shard in flight; `check` refuses to start when D: free < 2 GB
   or the frames tree > 6 GB.
4. **Every artifact gets a sha256 line** (`SHA256SUMS` on E:), and the manifest is the copy unit
   (§3.3). A rows file without a manifest line is not an artifact.
5. **`C:` is read-mostly.** Nothing writes run output to C: except logs (capped) and the venv.

**The batch skeleton** (`C:\phx\tools\phx_disk_guard.bat` — reviewed, **not executed**; first run
must be `DRY=1`):

```bat
@echo off
REM ===========================================================================
REM phx_disk_guard.bat -- three-disk discipline for the RTX 5070 box  (skeleton)
REM   C: tools+models   D: hot workspace (frames->rows->DELETE FRAMES)   E: archive
REM Usage:  phx_disk_guard check | stage hmdb51 | extract 0 4 | sweep | manifest
REM Exit:   0 ok, 1 refused (space / discipline), 2 usage
REM Not executed: it is a skeleton; run once with DRY=1 and read every [dry] line.
REM ===========================================================================
setlocal EnableExtensions EnableDelayedExpansion
set "DRY=1"
set "PHX_C=C:\phx"
set "PHX_D=D:\hot"
set "PHX_E=E:\phx_archive"
set "HOT_DIR=%PHX_D%\frames"
set "ROW_DIR=%PHX_D%\rows"
set "MANIFEST=%PHX_E%\SHA256SUMS"
set "MIN_FREE_D_GB=2"
set "MAX_FRAMES_GB=6"

if "%~1"=="" goto usage
if /i "%~1"=="check"    goto check
if /i "%~1"=="stage"    goto stage
if /i "%~1"=="extract"  goto extract
if /i "%~1"=="sweep"    goto sweep
if /i "%~1"=="manifest" goto manifest
goto usage

:check
REM one PowerShell call does the arithmetic and exits nonzero on refusal
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$f=[math]::Floor((Get-PSDrive D).Free/1GB); $g=0; if (Test-Path '%HOT_DIR%') { $g=[math]::Floor(((Get-ChildItem -LiteralPath '%HOT_DIR%' -Recurse -File -ErrorAction SilentlyContinue | Measure-Object Length -Sum).Sum)/1GB) }; Write-Host ('[check] D: free={0} GiB frames={1} GiB caps: free>={2} frames<={3}' -f $f,$g,%MIN_FREE_D_GB%,%MAX_FRAMES_GB%); if ($f -lt %MIN_FREE_D_GB%) { Write-Host 'REFUSE: D: space below cap'; exit 1 }; if ($g -gt %MAX_FRAMES_GB%) { Write-Host 'REFUSE: frames above cap -- sweep first'; exit 2 }; exit 0"
if errorlevel 1 goto check_refuse
exit /b 0
:check_refuse
echo [REFUSE] disk check failed
exit /b 1

:stage
REM corpora stay on E:; stage ONE shard (or one file group) to D:
if "%~2"=="" goto usage
set "CORPUS=%PHX_E%\corpora\%~2"
if not exist "%CORPUS%" goto stage_missing
call :check || exit /b 1
if "%DRY%"=="1" goto stage_dry
robocopy "%CORPUS%" "%HOT_DIR%\stage_%~2" /E /XO /R:1 /W:1 /NFL /NDL /NJH /NJS
if errorlevel 8 goto stage_fail
echo [stage] %CORPUS% into %HOT_DIR%\stage_%~2
exit /b 0
:stage_missing
echo [REFUSE] %CORPUS% missing
exit /b 1
:stage_dry
echo [dry] would robocopy one shard of %CORPUS% into %HOT_DIR%\stage_%~2
exit /b 0
:stage_fail
echo [REFUSE] robocopy failed
exit /b 1

:extract
if "%~2"=="" goto usage
set "SHARD=%~2"
set "NSHARD=%~3"
if "%NSHARD%"=="" set "NSHARD=4"
call :check || exit /b 1
if "%DRY%"=="1" goto extract_dry
echo [extract] shard %SHARD%/%NSHARD% into %ROW_DIR%\shard_%SHARD%
python "%PHX_C%\tools\llava_signal_matrix.py" --l2-extract --clips 75 --frames 64 ^
   --clips-dir "%HOT_DIR%\stage_hmdb51" --shard %SHARD% --num-shards %NSHARD% ^
   --out-dir "%ROW_DIR%\shard_%SHARD%"
if errorlevel 1 goto extract_fail
call :manifest_shard %SHARD% || exit /b 1
call :sweep_shard %SHARD%    || exit /b 1
exit /b 0
:extract_dry
echo [dry] python "%PHX_C%\tools\llava_signal_matrix.py" --l2-extract --clips 75 --frames 64 --shard %SHARD% --num-shards %NSHARD% --out-dir "%ROW_DIR%\shard_%SHARD%"
exit /b 0
:extract_fail
echo [REFUSE] extractor failed -- frames KEPT for forensics
exit /b 1

:sweep
call :sweep_shard ALL
exit /b 0

:sweep_shard
REM the discipline: NEVER delete frames unless a rows file exists for that shard
set "S=%~1"
if /i "%S%"=="ALL" goto sweep_all
set "S=%S:shard_=%"
if not exist "%ROW_DIR%\shard_%S%\*.npz" goto sweep_refuse
if "%DRY%"=="1" goto sweep_dry
if exist "%HOT_DIR%\shard_%S%" rmdir /s /q "%HOT_DIR%\shard_%S%"
if exist "%PHX_D%\clips\shard_%S%" rmdir /s /q "%PHX_D%\clips\shard_%S%"
echo [sweep] shard %S%: frames deleted (rows kept)
exit /b 0
:sweep_dry
echo [dry] would rmdir %HOT_DIR%\shard_%S%
exit /b 0
:sweep_refuse
echo [REFUSE] sweep shard %S%: no rows npz -- frames stay
exit /b 1

:sweep_all
for /d %%D in ("%HOT_DIR%\shard_*") do call :sweep_shard "%%~nxD"
exit /b 0

:manifest
call :manifest_shard ALL
exit /b 0

:manifest_shard
set "S=%~1"
set "SCAN=%ROW_DIR%"
if /i not "%S%"=="ALL" set "SCAN=%ROW_DIR%\shard_%S%"
if not exist "%SCAN%" goto manifest_nodir
if "%DRY%"=="1" goto manifest_dry
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "Get-ChildItem -LiteralPath '%SCAN%' -Recurse -File | ForEach-Object { $h=(Get-FileHash -Algorithm SHA256 -LiteralPath $_.FullName).Hash.ToLower(); ('{0}  {1}  {2}' -f $h,$_.FullName,$_.Length) } | Add-Content -LiteralPath '%MANIFEST%' -Encoding utf8"
if errorlevel 1 goto manifest_fail
echo [manifest] sha256 lines appended for %S%
exit /b 0
:manifest_dry
echo [dry] would append sha256 lines for %S% to %MANIFEST%
exit /b 0
:manifest_nodir
echo [REFUSE] %SCAN% missing
exit /b 1
:manifest_fail
echo [REFUSE] manifest write failed
exit /b 1

:usage
echo usage: phx_disk_guard check ^| stage ^<corpus^> ^| extract ^<shard^> [nshards] ^| sweep ^| manifest
exit /b 2
```

### 1.8 Scheduler integration — `vram_tier.exe` + `scheduler.py`

The prototype already exists and is measured (`build/tmp/util_20261125/`, documented in
`memory_and_scheduler.md` §3–§4); this plan **integrates** it, it does not rebuild it.

| artifact | origin | goes to | role |
|---|---|---|---|
| `vram_tier.exe` (476 KB, g++ 16.1, no toolkit at runtime) | `build/tmp/util_20261125/` | `C:\phx\tools\` | tier + free VRAM, exit 2 fail-closed |
| `vram_tier.cu` | same | `C:\phx\src\` | rebuild source (needs only the CUDA *headers*) |
| `scheduler.py` (pure logic + `plan()` + WDRR + selftest 11/11) | same | `C:\phx\tools\` | admission, class caps, weighted slices |
| `sampler.py` (1 s JSONL, stdlib only) | same | `C:\phx\tools\` | the util / TDR / health evidence |

**The contract, in four lines.**

1. **Detect once, store the tier; re-probe free constantly.** `vram_tier.exe --out
   C:\phx\runtime\vram_tier.json` at logon (Scheduled Task) → `tier`. Then re-probe *free* every
   2 s (~50 ms, no context) because free VRAM is what the guard needs.
2. **Admission:** `need ≤ class_cap(tier)` **and** `free − need ≥ 1024 MiB`. Both are evaluated
   against **live free**; a refusal **does not retry and does not shrink the guard** — it degrades
   to the class's CPU fallback or idles. Idling is a first-class outcome.
3. **Priorities are strict** (`RSI 100 > W2/W3 80 > W1 60 > W7 40 > W5 20`); the GPU-capable
   weights are absolute shares of GPU wall-time.  **Shipped default (2026-12-01):**
   `rsi 0.68 / w7 0.17` = GPU weight sum **0.85** (`doc/v10.1/arch_experiments_20261127.md` §3,
   util mean 86.65 %).  The original plan's `0.40/0.25/0.15/0.12/0.08` (sum **0.52**) is the
   historical run-A demo baseline; at 0.85 ~15 % of the card still stays free for the owner's
   own use.
4. **Lease vs slice** is chosen by the guard, not by preference: on 8 GB and on the local 6 GB the
   answer is always `lease`; on 12 GB W2/W3 and W1 get slices, W7/RSI still lease.

**Two integration conflicts that must be fixed in config, not in code.**

* **RSI's own guard vs this card.** `rsi_config.json` ships `gpu_min_free_mb: 4096`,
  `gpu_max_util_pct: 30`, `gpu_guard: "enforce"`, `vram_safety_mb: 1024`. On **8 GB** the 8B leaves
  ~2.3 GiB free, so `4096` refuses **every** GPU task (including a legitimate `-ngl 0`/lease
  one): set **2048** on 8G and **3072** on 12G, and write the value + the arithmetic into
  `env.json`. On 12 GB the stock 4096 happens to pass (free ≈ 6430) — do not "fix" what passes.
* **`gpu_max_util_pct: 30` vs the >50 % util target.** They are the same knob pointing two ways:
  the guard refuses to start work above 30 % util, which is precisely the state the util demo
  tries to create. Resolution: **never run both at once.** The util measurement window runs with
  RSI in `lease` mode and the util guard temporarily raised to **95** (logged, reverted right
  after), gated instead on free-MiB + TDR + zero health failures; the 48 h drill runs with the
  stock 30 % guard and **is not** the util measurement. Record both windows separately.

### 1.9 Utilisation measurement plan — baseline, then >50 % with 0 TDR

The question the owner actually asked is "is the card earning its electricity?" The measured
answer on the local 6 GB box, with **lease only and 0 MiB of new VRAM**, is **1.48 % → 53.76 %
mean util** (+52.3 pp), VRAM max 5,884 MiB = baseline + 15 MiB, 0 TDR, 0 health failures. The task
on the 5070 is to reproduce the *shape*, not the number.

| step | command | pass |
|---|---|---|
| 1. baseline (quiet, 8B idle) | `python sampler.py --seconds 100 --out results\baseline.jsonl` | mean util recorded (expect 1–12 %); histogram in the summary JSON |
| 2. TDR window before | `Get-WinEvent -FilterHashtable @{LogName='System'; Id=153,4101; StartTime=(Get-Date).AddHours(-24)}` | 0 rows |
| 3. scheduled window (90 s) | the `demo.py` lease loop at 0.3–0.5 req/s, shipped weights 0.85 (run A used 0.52) | **mean util > 50 %** |
| 4. same window | `nvidia-smi --query-gpu=memory.used` sampled | VRAM max ≤ baseline + **64 MiB** (any real jump is a new allocation ⇒ stop) |
| 5. TDR window after + `/health` | sampler summary + the same `Get-WinEvent` | **0 TDR**, 0 health failures, `/health` p95 ≤ 1.2× baseline |
| 6. honest attribution | GPU-s delivered ÷ window vs the shipped 0.85 weight sum | agree within ±3 pp |

**Two honest caveats, pre-registered.**

* If util < 50 % **because the queue is empty**, that is a duty-cycle fact, not a scheduling
  failure: report it as "queue-empty 40 % of the window" and shorten the unit (`max_tokens`),
  never oversubscribe to fill the card.
* The `util ≥ 10 %` busy-second counter and the scheduler's own GPU-seconds disagree by ~1 % of
  the window on the local box (coarse 1 s sampling); report both, do not pick the flattering one.

### 1.10 What the GPU actually buys here (honest, unchanged)

| workstream | GPU needed? | what the GPU changes |
|---|---|---|
| W1 extraction | **not by the code as written** — `llava_signal_matrix.py` is CPU-only (1.95 s/frame measured). A `--device cuda` port (~0.5 day) would take 10.4 CPU-h → ~15–30 min on a 5070 (estimated, **and** it inherits the sm_120/torch risk), gated on numeric parity vs the 40-clip corrected cache (max abs Δ ≤ 1e-5) | wall-clock only |
| W2 A4 train | **no** — ridge is closed-form seconds | nothing |
| W3 audio | **no** — 60 s training | nothing |
| W4 image head | no — 1 k-image A/B is minutes | nothing |
| W5 bench | no — item assembly is human/CPU | nothing |
| W6 drill | **partly** — the app + 8B must run on the box; RSI itself consumed 17.7 CPU-s and **0 GPU-s** in the 7-task trial | a clean 48 h clock |
| W7 rows-RAG | **yes** — 4 arms × 500 q × 2 K short generations; CPU 8B would make this a multi-day run | the decision in one evening |

**Consequence:** the box is rented from nobody and bought for nothing; it earns its electricity by
being an **isolated clock and a working llama.cpp**, not by FLOPs. Say that out loud; do not
describe this sprint as a "GPU capability purchase".

---

## 2. Workstreams (W1–W7)

Common rules for all seven:

* **One artifact + one config per workstream.** No 12-key config diffs (window 5's lesson).
* **Pre-register before running** (`runtime_store/compute/rtx5070_<date>/prereg/<ws>.json`,
  template in Appendix A); the runner refuses if the prereg is missing or the criteria hash moved
  (the pattern `video_segmentation_corrected.py --mode run` already enforces).
* **Mechanism gate before quality gate.** A run with zero delivered rows / zero applied head /
  zero frames is **invalid**, not negative (the 70/70 incident).
* **Every number lands in the ledger** (`ledger.jsonl`) with the command, tool shas, start/end,
  **kWh**, artifact ids and `decision: keep|revert|null|invalid`.
* **Nothing touches the production host.** On the local machine, ports 5096/5081/8082/8093/8100
  are never contacted; the box uses its own loopback (5102 gateway, 5110 matrix, 8082 8B,
  8111 units) and its own `runtime_store`.
* **Every GPU-bearing step passes the guard first** (§1.8): `vram_tier.exe` tier + live free +
  `free − need ≥ 1024`.

### 2.1 W1 — Extraction at scale (video T=32/64, audio frames, LLaVA pairs)

**Question it closes.** Is video segmentation / hub dominance decidable at all on long,
multi-boundary clips — and are there ≥2,000 *distinct* (128-d, 4096-d) pairs to decide A4?

**Data needs.**

* HMDB51: 6,766 clips, **2.01 GB**, already local (`runtime_store/datasets/video/hmdb51`) → copy
  to the external drive, stage per shard. Build **300 long clips** by concatenating 4 distinct HMDB
  segments (3 known boundaries), T=64 at 336 px. **Pre-filter:** only clips with ≥64 decodable
  frames (`ffprobe -count_frames`) — short HMDB clips (2 s @ 30 fps = 60 frames) cannot supply 64
  distinct frames and the `select` step would be <1. Report excluded clips; never repeat a frame
  to pad.
* Also build a T=32 set (cheap) so the segmentation claim can be compared at two budgets.
* Audio: FSC (30,043 utterances, **2.07 GB**, local) + MUSAN (**11.73 GB** extracted / 10.32 GB
  archive, local) → 40 ms frames (36 features). Cap MUSAN at a stratified **20 h** (≈1.8 M frames,
  ≈260 MB) — do not extract 109 h for a 4-class model, and do not stage 11.73 GB onto a 10 GB D:.
* **4096-d rows: store `frame_means` only (N×4096 f32), never the 576×4096 matrices**
  (19,200 × 576 × 4096 × 2 B ≈ **90.6 GB**). One matrix shard may be kept as evidence — on the
  external drive, not on D:.

**Run.**

```powershell
# corrected extractor, per shard (4 shards x 75 clips), fp32 CPU default
python tools\llava_signal_matrix.py --l2-extract --clips 75 --frames 64 `
  --clips-dir D:\hot\stage_hmdb51 --shard 0 --num-shards 4 `
  --out-dir D:\hot\rows\shard_0
# then, in the same script/session, sha256 -> E:\phx_archive\SHA256SUMS and delete the frames
# (phx_disk_guard extract does exactly this; run it DRY first)
# optional accelerator: a new `--device cuda` path (not in the tool today), accepted only
# after it reproduces the 40-clip corrected cache to max abs delta <= 1e-5
python tools\llava_signal_matrix.py --l2-extract --device cuda ...   # after the port + parity gate
# 128-d path for segmentation (same clips). The tool takes only --mode/--force-extract;
# point its data constants at the T=64 clips (or add --data-dir/--frames, 0.2 day) and
# freeze the criteria sha before the run.
python tools\video_segmentation_corrected.py --mode prereg
python tools\video_segmentation_corrected.py --mode run --force-extract
# duplicate audit is part of the extractor; never bypass it
```

**Tenant.** 12G: `run_slice` **512 MiB** (only after the CUDA port); 8G: **CPU**, 8 threads,
2 shards in parallel at most. CPU cost: 19,200 frames × 1.95 s ≈ 10.4 CPU-h single-thread, ~2–4 h
on 8 cores.

**Acceptance gates (pre-registered).**

| # | gate | threshold | today |
|---|---|---|---|
| W1-a | duplicate fraction, each T=64 clip | **< 2 %** (≥62 distinct/64) and adjacent-duplicate rate reported | 0 % on the 40-clip corrected cache; 83.75 % on the legacy 4096 cache |
| W1-b | `frame_mode="vsync0"` stamp + encoder shas in the npz/manifest | present, and re-extraction reproduces max abs Δ ≤ 1e-5 | validated on 40 clips |
| W1-c | effective distinct pairs for A4 | ≥ 2,000 raw pairs **and** ≥ 1,500 pairs mutually below cos 0.999 (greedy; report the accepted count at 0.9999/0.999/0.995, threshold fixed in the prereg) | 320 raw ≈ 52 distinct |
| W1-d | boundary dataset | 300 clips × 3 known boundaries, 60 held-out clips, boundary frame indices in manifest | none |
| W1-e | segmentation re-test | boundary recall ≥0.70 / precision ≥0.60, pooled B/I ≥2.0, G ≥0.10; dominance drop ≥20 % with CI lower ≥20 % | FAIL at T=16 on single-action clips; H2 is the right test |

**Cost.** ~2–4 h wall on the box's 8–16 cores + 1 h analysis; **0.8–1.8 kWh** (≈¥0.5–1.1).
**Stop rule:** S1.

### 2.2 W2 — A4 projector training + held-out gate

**Question.** Can 128-d meme rows be projected into the 4096-d hidden space well enough to be
delivered (`send128=true`), or is the text-row line dead?

**Data needs.** The W1 pairs: `live128` (N,128) → `frame_means` (N,4096), ≥2,000 diversity-
filtered, clip-grouped folds. Optional 20 k if the pairs are already on disk (CPU minutes — there
is no rental clock to amortise, so 20 k is optional for *information*, not for *cost*). **Text
probe (only if the producer can emit rows):** 200 real text-meme 128-d rows (from `meme_producer`
on project docs) projected and compared to the true hidden row of the same text via
`POST /phx/enc`.

**Run.**

```powershell
python tools\train_unit_projector.py `
  --live D:\hot\rows\a4_pairs_2k.npz `
  --out D:\hot\runs\w2\unit_proj_128_4096_2k
# gate read-out: centred cosine, residual R2, clip-grouped CV, global-mean baseline,
# A2 rig: proj vs gold-4096 vs shuffled (tools/unit_row_rig.py)
```

**Tenant.** **CPU by choice on every tier** (ridge is closed-form seconds; §7.2). The scheduler's
`w23` slice class stays armed for the day a *training* job actually needs the GPU; it is never
requested for this one.

**Acceptance gates.**

| # | gate | threshold |
|---|---|---|
| W2-a | held-out **centred** cosine | **≥ 0.5** |
| W2-b | held-out **residual R²** (off global mean) | **> 0** |
| W2-c | A2 rig, tip placement, K=16 | `acc(proj) − acc(shuffled) ≥ +10 pp`, reported next to `gold-4096` |
| W2-d | honesty | global-mean baseline reported beside every raw cosine; train and held-out disjoint by clip |
| W2-e | text transfer (diagnostic, not a pass) | 200 text-meme 128-d rows, **if** `meme_producer` can emit them on the box (`io.memeProducer.enabled=true`, isolated); projected rows must beat the global-mean baseline. If the producer cannot emit a usable set, record "text transfer untested" and keep `send128=false` for text — do not enable it on a video-only pass |

**Cost.** Ridge is seconds; pair assembly minutes; rig ≈ 1 h; **< 0.1 kWh**. **Stop rule:** S2.

### 2.3 W3 — Audio env 4-class retrain + gating separability gate

**Question.** Does the 4-class env model's command/music separability survive a *larger,
disjoint* word sample — i.e. can the gate be trusted, or is it advisory forever?

**Facts to carry.** The model exists: FSC held-out command recall **0.8241**, 3-class-equivalent
MUSAN accuracy **0.6059** (−1.89 pp vs the 3-class 0.6248); gate at 0.50 keeps **89.9 %** of true
command words and suppresses **75.9 %** of music hallucinations (n=89 true / **29 music** words;
CI [0.218, 0.358]). The music-word sample is the weak point (29 words / 16 clips).

**Data needs.** FSC train split (30 k utterances, local) with speed/pitch/10 dB-noise augmentation;
MUSAN music (660 files, from the 11.73 GB tree on the external drive — stage per group); a **new
disjoint gate set**: ≥100 music clips (⇒ ≥150 ASR-hallucinated words) and ≥100 FSC test speakers
(≥300 true words), ASR with the same local `wav2vec2-base-960h`. Front-end must stay
byte-identical (640-pt Hann, 40 ms hop, 32 mel, 36 features) or the C++ port is invalid.

**Run.** `tools/audio_env_decomp_train_v2.py` (new dir/version), re-run
`tools/audio_env_decomp_probe.cpp` and `tools/audio_env_unit_harness.cpp`; `-fsyntax-only` on
touched TUs. **Tenant: CPU, 0 MiB VRAM, every tier** (§7.2); ~2 h ASR is the cost.

**Acceptance gates.**

| # | gate | threshold | today |
|---|---|---|---|
| W3-a | separability, mean(true) − mean(music), n≥150 music words | **CI lower > 0** | +0.288, CI [0.218, 0.358], n=29 |
| W3-b | balanced accuracy at best threshold | **≥ 0.83** | 0.829 |
| W3-c | true kept / music suppressed at 0.50 | **≥ 0.85 / ≥ 0.75** | 0.899 / 0.759 |
| W3-d | 3-class-equivalent MUSAN accuracy | **≥ 0.6059 − 1 pp** | 0.6059 |
| W3-e | C++ parity on the new model | accuracy Δ = 0, argmax agreement 1.0, max abs Δp < 1e-3 | 0 / 1.0 / 2.7e-4 |

**Cost.** CPU minutes + ~2 h ASR; **< 0.2 kWh**. **Stop rule:** S3. **Licence flag:** FSC is
**CC BY-NC 4.0**; a model trained on it carries a non-commercial review obligation — record it in
the manifest and flag before any product claim.

### 2.4 W4 — Image-head consumer (I3), 1 day

**Question.** Does the deployed 128→128 head, armed behind `io.imageHead`, actually improve
retrieval on 1 k held-out images and fix the `embeddingDim=0` observability hole?

**Data needs.** 1,000 held-out Tiny-ImageNet images (local `tiny-imagenet-200`, 0.22 GB), 200
"find similar" queries; the deployed contract
`runtime_store/models/io_train2/20261117_2330/image/head_a_linear128_deploy.contract.json`
(sha256 `3216baa2…`); an **isolated** ConceptMatrix store.

**Run.** Sidecar build with the head compiled — **build it locally and ship the exe.** The box has
no MinGW 16.1 + conan + drogon/opencv toolchain, and installing one is a day, not 22 minutes; the
local box has it and a `-OutExe` build cannot touch production.
`tools\build_parallel.ps1 -Target next -OutExe build\tmp\w4\phoenix_w4.exe` (~22 min, unique name,
never overwrites `phoenix_main.next.exe`), record the sha, ship it in the bundle. Then the isolated
A/B **on the box**: `--frontend-only=1`, port 5102, own `runtime_store`,
`JEPA_IMAGE_VARIANT=video-encoder`, `AI_IMAGE_HEAD_ENABLED=0/1`, 10 repeated requests.
**Tenant:** the sidecar is CPU-only (0 MiB VRAM); the 8B it calls leases VRAM.

**Acceptance gates.** **+5 pp top-1** on 1 k held-out (0.321 → 0.3785 recorded; deployed contract
0.377); p95 ≤ 1.1× the OFF arm; deterministic vector on repeat; `applied=1..N`, `skipped=0`;
`imageHead.loaded=true` with the contract sha. **Cost:** 1 day, ~0.4 kWh. **Stop rule:** S4.

### 2.5 W5 — 1k–2k real-sample capability bench (I12)

**Question.** Can the project detect a +0.5 effect at a price it can afford — i.e. is MDE ≤ 0.3
rubric / 500 chars at n ≤ 1 k reachable?

**Data needs.** 600 text QA + 600 image-retrieval + 400 audio-command + 400 video-segment items;
labels; contamination audit; a known-good vs known-bad arm pair; a null arm. Assembly is **local
CPU work** — only the pilot evaluation touches the box, and it is `mode=cpu` in the scheduler.
Storage: item JSONL + labels ≈ 1 GB on C:, not D:.

**Acceptance gates.** MDE ≤ 0.3 rubric / 500 chars at n ≤ 1 k; the known +0.5 pair separated with
CI lower > 0; the null pair not separated; κ ≥ 0.6; contamination audit clean (items not in any
training corpus); runtime per eval recorded. **Cost:** ~1 week of assembly + ~1 h compute;
on-box **< 0.2 kWh**. **Stop rule:** S5.

### 2.6 W6 — RSI soak drill with GPU guard (2 h/day form: §2.6a; was "48 h unattended")

**Question.** Does the supervisor survive 48 h unattended, with the guard *enforced*, honest
verdicts, and no duplicate work — and does the one active lever (sidecar p95 −22.2 %) reproduce?

**Data needs.** The existing queue (`phoenix-rsi\build\tmp\rsi\queue.json`) extended to ≥12
measurement tasks + ≥1 build task + ≥1 intentional REVERT + ≥1 task that must be **refused** by
the guard. Config (`phoenix-rsi\build\tmp\rsi\rsi_config.json`): `gpu_guard: "enforce"`,
`gpu_max_util_pct: 30`, `gpu_min_free_mb:` **2048 on 8G / 3072 on 12G** (§1.8 — the shipped 4096
refuses everything on 8G), `vram_safety_mb: 1024`, `heartbeat_sec: 60`, `heartbeat_stale_sec: 180`,
`tdr_quarantine_sec: 86400`, `allow_commit: false`.

**Run.**

```powershell
# RSI lives in the `phoenix-rsi` tree beside the repo (local: E:\079\v6.0Alixander\phoenix-rsi;
# on the box: C:\phx\phoenix-rsi). Its tools\*.ps1 dot-source ..\build\tmp\rsi\rsi_common.ps1,
# which is why the whole tree ships in the bundle and keeps that layout.
# (relative paths below are from the parent of both trees: E:\079\v6.0Alixander, or C:\phx)
powershell -NoProfile -ExecutionPolicy Bypass -File phoenix-rsi\tools\rsi_register_task.ps1 -Force -RunNow
powershell -NoProfile -ExecutionPolicy Bypass -File phoenix-rsi\tools\rsi_start.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File phoenix-rsi\tools\rsi_status.ps1   # heartbeat, pid, task state
# the drill itself: leave it alone for the window; check status twice a day, never edit the queue
# 2 h/day owner rule (2026-12-01): do NOT leave it up for 48 h - run bounded windows instead:
#   powershell -NoProfile -File phoenix-rsi\tools\rsi_window.ps1            # day 1
#   powershell -NoProfile -File phoenix-rsi\tools\rsi_window.ps1 -Resume    # day 2..N
#   powershell -NoProfile -File phoenix-rsi\tools\rsi_window.ps1 -Status    # what is left
```

**Box-specific pre-conditions (new, because this is a desktop, not a rental):** power plan
**High performance**, **sleep/hibernate = never**, **Windows Update paused** past the drill, and an
agreed "nobody games on it" window (§5.3). A sleeping box ends the drill at minute 40 and calls it
a failure, which it is not.

**Acceptance gates.**

| # | gate | threshold |
|---|---|---|
| W6-a | exposure | **≥ 2,880 min** sampled, heartbeat gap ≤ 3× `heartbeat_sec` — **2 h/day form (§2.6a): sum(valid window exposure) ≥ 172,800 s over ≥ 24 windows, 0 restarts inside each** |
| W6-b | tasks | ≥ 12 completed, ≥ 1 build task, ≥ 1 honest REVERT, 1 idempotent restart |
| W6-c | guard enforced | 100 % of GPU tasks have a `gpu_guard` ledger field with measured util/free; the oversize task is **REFUSED** (not run, no retry storm) |
| W6-d | failure drill | one injected kill (PID-level) detected by heartbeat and recovered **without duplicating work**; wall ≤ 1.3× serial sum |
| W6-e | no TDR | 0 rows of `nvlddmkm 153` / `Display 4101`; any TDR ⇒ run **UNMEASURED**, quarantine 24 h |
| W6-f | lever | sidecar p95 −22.2 % reproduced with ≥3 repetitions, output-identity gate on temp-0 prompts |
| W6-g | no production touch | 0 connections to 5096/5081/8082/8093/8100; ledger replay byte-identical |

**Cost.** 48 h wall, ~1–2 GPU-hours of real work, **~18 kWh** (48 h × 0.38 kW ≈ ¥11 — the largest
single electricity line in the sprint). **Do not run W7 or extraction concurrently** — util ≥ 30 %
either blocks RSI (guard) or forces `declared` mode, which invalidates W6-c. **Stop rule:** S6.

### 2.6a The 2 hour/day window constraint (2026-12-01) — operative W6 form

**Owner constraint (binding).** The rented **RTX 5070 Laptop (8 GB, sm_120)** may be
powered on for **~2 h per day**. Both archives are transferred. **LLaVA and any second GPU
model are not allowed**: the 8B already uses the VRAM budget, and **1 GiB of VRAM is
reserved for the owner**. Full protocol + evidence contract:
`doc/v10.1/rental_window_protocol_20261201.md`.

**Consequence.** "48 h unattended" (§2.6 above, gate W6-a `≥ 2 880 min`) is impossible and is
**replaced** by **48 window-hours accumulated across ≥ 24 sessions with 0 restarts inside
each window**. At the default 110 min window that is **27 windows ≈ 27 days** (24 windows
only at a full 120 min). Each window is *bounded* (`rsi_supervisor.ps1 -MaxSeconds 6600`),
checkpointed (`windows\window_state.json`, `windows\window_ledger.jsonl`) and stopped
cleanly; the next day resumes with `-Resume`.

**What runs per window** (one mission per window; 110 min + ~5 min overhead):

| minute | step | tool |
|---:|---|---|
| 0–5 | preconditions: GPU/RAM after the reserve, TDR lookback, power plan, production ports | `rsi_window.ps1 -Status` / `-DryRun` |
| 5–10 | 8B on the card: `-ngl 99 --ctx-size 2048 --parallel 2`, `/health`, resident MiB, stderr gate | `rsi_window.ps1` |
| 10–120 | the bounded run (`soak`, or `drill -KillAtMin 20`, or a CPU track) | `rsi_window.ps1` |
| 120–125 | STOP → clean exit → 8B stop → orphan + TDR re-check → summary + checkpoint | `rsi_window.ps1` |

Track priority: **T1 soak** (27 windows, the long pole) → **T2 drills** (2–3, never on a soak
day) → **T3 rows-288** (`tools\rows_288_window.ps1`, 2 windows, CPU-only) → **T4 W7**
(units server `-ngl 0` on 8 GB). The 288-run confirmation is **0 MiB VRAM** (frozen backend
is `llama-server-cpu-units.exe -ngl 0`), so it can run off-box and leave the windows to the
soak; its prereg is `doc/v10.1/rows_288_window_prereg_20261201.md`.

**What must NOT be attempted on this box:**

* **LLaVA / the vision tower** — second GPU model; W1 extraction stays CPU (1.95 s/frame).
* **any second GPU model** (sidecar 1B/3B, units server with `-ngl 99` beside the 8B) — on
  8 GB the units server stays `-ngl 0`; W7 runs CPU-only here.
* **one long single run** (48 h, overnight, "leave it alone") — the power budget forbids it;
  every run is `-MaxSeconds`-bounded and checkpointed.
* a drill inside a soak window (it violates "0 restarts" by design), raising `TdrDelay`,
  compiling anything, restarting production (5096/5081/8082/8093/8100), or editing the
  queue/eval/verifier mid-window.

**The owner reserve: 1 GiB VRAM + 1 GiB RAM** (binding on every allocation):

1. **VRAM:** ceiling = `free − 1024 MiB`, never `total` (§5.1 rule 1). On the 8 GB SKU:
   8192 total − 1024 reserved = 7168 usable; the 8B at `ctx 2048 × parallel 2` is ~5 858 MiB
   ⇒ ~1 310 MiB headroom. `parallel 3` (805 MB KV) fits but leaves ~1 040 MiB — no margin,
   hence **`--parallel 2`**. `rsi_config.json` `vram_safety_mb: 1024` is the same number.
2. **RAM:** 1 GiB reserved; refuse if `visible − 1024 MiB < 8 GiB`. The 8B mmap is 4.6 GiB.
3. **`gpu_min_free_mb` must be 2048 on 8G** (the shipped 4096 refuses everything once the 8B
   holds 5.9 GiB); `rsi_window.ps1 -ApplyConfig` writes it and logs old→new + arithmetic.
4. No `cudaMalloc` probing, no managed-memory oversubscription (§5.1 rules 2–3).

**W6 gate translation.** W6-a `≥ 2 880 min sampled` → **`sum(exposure_sec of valid soak
windows) ≥ 172 800 s` and `count(valid windows) ≥ 24`**; every other W6 gate (b–g) is
evaluated per window and must hold in **each** one, not just in aggregate.

### 2.7 W7 — Rows-RAG evaluation on real mission tasks (I1)

**Question.** Do retrieved 4096-d rows placed at the tip answer held-out questions better than
text chunks — at lower token cost?

**Data needs.** 1,000 real project-doc chunks (disjoint from the 500 eval questions); 100
unanswerable questions; 20-question **positive control** using answer-state rows; the patched
`llama-server-units2.exe` (`19c5dc4f…`), 8B Q4_K_M (4.58 GiB), private port.

**Run.**

```powershell
# 1) row bank (new thin script, ~0.5 day): final-position 4096-d row per chunk via /phx/enc
python tools\rows_bank_capture.py --chunks E:\phx_archive\i1\docs_1k.jsonl `
  --server http://127.0.0.1:8111 --out D:\hot\rows\i1\rows.npz
# 2) positive control with the existing rig (answer-state rows, 20 questions, temp 0)
python tools\unit_row_rig.py --mode core --arms no_units,gold,shuffled --limit 20 --out-jsonl D:\hot\runs\w7\control.jsonl
# 3) 4 arms x 500 q x K={8,16}, temp 0, norm 0.55 (new runner: rows_bank + text chunks
#    as the two retrieval sources; reuse unit_row_rig's payload builder and scorer)
python tools\rows_rag_eval.py --items E:\phx_archive\i1\questions_500.jsonl --rows D:\hot\rows\i1\rows.npz `
  --arms no_retrieval,text_rag,rows_rag,both --ks 8,16 --out D:\hot\runs\w7
```

`tools/rows_bank_capture.py` and `tools/rows_rag_eval.py` are **new tools to write on D5**
(~0.5 day), not existing flags. The existing `unit_row_rig.py` supplies the request shape,
scorer and determinism checks; do not pretend it already has a rows-RAG mode. Keep the row bank
**off D:** after the run (it is derived from project-doc text and can leak it — §3.4); move it to
the external drive or delete it with the metrics copied back.

Index must be **mean-centred** (raw 4096 cosine is saturated: 0.99 raw vs 0.82 centred).

**Tenant.** `lease` on every tier (0 MiB new VRAM): the units server runs `-ngl 0` for the
mechanism smoke, and `-ngl 99` **in its own declared window** only after stopping 8082 on 12G; on
8G it stays `-ngl 0` (the 8B keeps the card).

**Acceptance gates.**

| # | gate | threshold |
|---|---|---|
| W7-a | mechanism | ≥ 95 % of row requests `context_units_used=K`, `skipped=0`, `unit_position=tip`, `tip_repeated=1` |
| W7-b | positive control | reproduces the +26.5 pp answer-state effect (else the harness is invalid, not negative) |
| W7-c | decision | `EM(rows) − EM(text) ≥ +5 pp` with paired CI lower > 0, **or** equal EM at **≥ 20 % fewer tokens** |
| W7-d | safety | hallucination rate on 100 unanswerable not worse than text-RAG; prompt tokens and p95 reported |

**Cost.** ~2 h generation + 1 h analysis on GPU, **~0.8 kWh**. **Stop rule:** S7.

### 2.8 ROI order and dependency graph

```
W4 (1 d, no data) ──────────────┐
W3 (1 d, existing data) ────────┤
W1 (2 d, CPU/GPU) ──► W2 (1 d) ─┼──► W6 (48 h, needs a quiet box) ──► decisions
W7 (2 d, needs patched server) ─┘
W5 (local assembly, eval D8–D9) ┘
```

| rank | ws | closes | box-hours | dependency |
|---|---|---|---|---|
| 1 | W4 | +5 pp artifact visible or not | 6–10 | sidecar build (22 min) |
| 2 | W2 | text-row line alive or dead | 1–3 | W1 pairs |
| 3 | W3 | gate trusted or advisory-only | 4–6 | FSC/MUSAN staged |
| 4 | W1 | video question decidable + A4 data | 8–14 | long-clip builder |
| 5 | W7 | rows as knowledge or format-only | 4–8 | patched server |
| 6 | W6 | 48 h unattended claim | 48 | quiet box + no sleep |
| 7 | W5 | powered decisions thereafter | 2–4 | local assembly |

W1 is listed first in the user's order because it unlocks W2 and the video verdict; W4 is the
best **ROI per hour** and should still run on D2, in parallel.

---

## 3. Data flow on three disks

### 3.1 What is produced where

| location | contents | lifetime |
|---|---|---|
| `D:\hot\frames\shard_NN\` | decoded 336 px frames for one shard | **deleted** after rows + manifest (§1.7) |
| `D:\hot\rows\shard_NN\` | `frame_means` npz, `live128`, duplicate audit | until verified, then external drive |
| `D:\hot\runs\<ws>\` | run outputs, logs, eval JSONL, metrics | copy-back candidates (§3.4) |
| `C:\phx\` | bundle: tools, binaries, config templates, venv, models | box only |
| external `E:\phx_archive\` | corpora, archives, `SHA256SUMS`, snapshots, row banks | survives the sprint; the copy unit |
| `runtime_store/compute/rtx5070_<date>/` (local) | `hw_probe.json`, `env.json`, `ledger.jsonl`, `prereg/`, `copyback/` | permanent, versioned, committed as doc evidence |

### 3.2 Dataset ids and manifest (mandatory)

A dataset is identified by `id@version`, where `id` encodes what makes it reproducible —
source set + preprocessing + extractor version, **not** a date:

```
h2_hmdb51_t64_336_vsync0_v1        # 300 long clips x 64 frames, 4096 + 128
h2_hmdb51_t32_336_vsync0_v1
a4_pairs_t64_2k_v1                 # derived from h2..., diversity-filtered
audio_env_fsc_musan_v2             # 40 ms frames + labels
fsc_aug_v1                         # augmented commands
musan_music_gate_v1                # gate clips + ASR words
io_image_1k_v1                     # 1 k held-out + 200 queries
rows_bank_docs_1k_v1               # 1 k chunks + 4096 rows + index
bench_i12_v1                       # 2,000 items + labels
```

Every dataset directory carries `manifest.json` (template in Appendix B) with **per-file
sha256**, producer tool + tool sha, argv, source URL/licence, counts, duplicate audit, encoder
shas, `frame_mode`, and `privacy.contains_raw_personal_text=false`. A sibling `SHA256SUMS` file is
the copy/verify unit — on this box it lives on the **external** drive and is appended by
`phx_disk_guard manifest`, so a rows file without a manifest line does not exist.

**Provenance to copy verbatim** (the project already does this well):
`runtime_store/datasets/audio/fluent_speech_commands/provenance.json` and
`musan_extracted/PROVENANCE.json` record publisher, source URL, archive sha256, licence, paper and
extraction counts. Extend the same fields to every new dataset; do not invent a new schema.

### 3.3 What is copied back (small artifacts only)

| copied | why | size |
|---|---|---|
| `manifest.json`, `SHA256SUMS`, duplicate audits | reproducibility without the data | KB |
| metrics JSON / eval JSONL (W2, W3, W4, W7, W5) | the decision | KB–MB |
| projector `.f32` + `.json` (W2) | the artifact under test | ~2 MB |
| head contract (W4) | already local; copy the A/B summary instead | KB |
| 1 npz shard + 100 sample rows | spot-check the claim | ~20 MB |
| RSI ledger, heartbeat series, stability `summary.json` | W6 evidence | MB |
| `hw_probe.json`, `env.json`, `ledger.jsonl` | provenance + electricity | KB |
| **total** | **< 1 GB** | |

Verify `SHA256SUMS` on the local side and write the manifest sha into `ledger.jsonl`. Never copy
an open SQLite/WAL pair; close the app first or copy `.db` + `-wal` + `-shm` together.

### 3.4 Never copy back

* raw video (HMDB51), raw audio (MUSAN/FSC), the 576×4096 matrices (~90.6 GB at T=64);
* real mission deliverables, chat transcripts, user audio, `runtime_store/auth/*`, any `.env`,
  provider keys;
* text content of the row bank (rows are derived from text and can leak it — keep the bank on the
  external drive or in the snapshot; copy metrics only);
* the 4.58 GiB 8B GGUF (public; re-fetch).

### 3.5 Avoiding a second sprint for the same data

1. **Versioned dataset id + content-addressed shards.** Shard names carry the sha256 prefix
   (`l2_<sha8>.npz`). A later run fetches the manifest, compares `SHA256SUMS`, and regenerates
   only missing shards.
2. **Keep the datasets on the external drive.** 300-clip T=64 rows ≈ 0.33 GB; corpora ≈16 GB;
   the 100 GB disk holds both with room for snapshots. Re-extraction is 2–4 h of the box's CPU —
   time is the cheap thing here, but attention is not.
3. **Never re-derive a dataset to "check" it.** Verify the manifest sha; re-run the duplicate
   audit from the cached shard (seconds), not the extraction.
4. **Write the "do not redo" row** in the ledger when a workstream closes: e.g.
   `A4: closed at 2k, R2<=0; do not re-extract pairs`.

---

## 4. Schedule (D1–D12)

> **Operative form (2026-12-01):** the day plan below assumes full days on the box. Under the
> owner's **2 h/day** rule (§2.6a) it is replaced by **window sessions**: D6–D8 become 27
> soak windows (~27 days), drills replace soak days, and the rows-288 bank moves to its own
> CPU-only windows. Use this table for *content and order*, and
> `doc/v10.1/rental_window_protocol_20261201.md` §6 for the calendar.

### 4.1 Assumptions

* D1 = the first day the box is available to work on (no booking, no countdown clock). Calendar
  days, ~4 h of human attention each, long jobs overnight.
* **The box is somebody's desktop.** It may sleep, update, or be used for other things unless the
  operator says otherwise for a window. That is a *scheduling* fact, not a failure (§5.3).
* One operator on the box; the Lead works locally on the CPU-only track (and the sm_120 build).
* The soak drill runs as **bounded windows**, not as one 48 h block: `rsi_window.ps1` starts
  the supervisor with `-MaxSeconds 6600`, stops it cleanly at ~110 min (hard stop 115), and
  checkpoints; **48 window-hours across ≥ 24 sessions** replaces "Fri 09:00 → Sun 09:00"
  (§2.6a). Sleep/hibernation still must be off *inside* the window.
* **Local box rule:** CPU-only work that never touches the live gateway (writing preregs,
  assembling items, labelling, analysing returned JSON, docs, the sm_120 cross-build). No builds
  of `phoenix_main`, no restarts, no sidecars during business hours.
* Electricity is the only budget: track kWh per row in the ledger; a 12-day sprint is ~¥25–40.

### 4.2 Day-by-day

| day | the box (primary) | local CPU-only (parallel) | gate / end-of-day artifact |
|---|---|---|---|
| **D1** | First-day checklist (§7) end-to-end: dual probe, disks, **Blackwell check + sm_120 rebuild if needed**, 8B, sidecar, units server, RSI once, util baseline, W1/W2/W3 smoke. Record `hw_probe.json` + `env.json` | Step 1 of the checklist can be done locally (build the bundle, freeze preregs); W5 item sourcing | **G0:** tier+RAM known; `no kernel image` resolved; W1/W2/W3 smoke green; `env.json` sha-locked |
| **D2** | W1 long-clip builder (300 × T=64, 60 held-out) → 4 shards queued; **W4** sidecar build + isolated A/B | W5: 600 text QA items + contamination audit | **G1:** W4 +5 pp A/B summary; W1 shard 0 rows on disk (+manifest, frames deleted) |
| **D3** | W1 extraction continues (CPU); 128-d segmentation re-test on T=64; **W2** first ridge fit on shard 0; duplicate audit | W5: 600 image-retrieval items; W7 prereg frozen | **G2:** W1 dup < 2 %; W2 first centred-cos/R² read |
| **D4** | W1 T=32 batch + hub/segmentation verdict; **W2** final 2 k fit (+ optional 20 k); pair-diversity report | W5: 400 audio + 400 video items | **G3:** W2 decision (pass / kill) per S2 |
| **D5** | **W7** row-bank capture (1 k chunks) + 4-arm eval start; **W3** retrain + separability on the new 150-word set; **W6** preflight incl. the refuse-negative-control | W5 labelling continues; W7 analysis script ready | **G4:** W7 mechanism gate (≥95 % used=K); W3 CI table |
| **D6** Fri | W7 eval completes overnight (by 08:00); **W6 drill starts 09:00** (register task, queue frozen, sleep off, updates paused, no GPU jobs after 09:00) | W5 power calculation draft | **G5:** drill heartbeat #1; W7 raw results |
| **D7** Sat | *drill only* — `rsi_status` twice, no queue edits, no GPU jobs; CPU-only W3 C++ parity | W5 test-retest; decision memo skeleton | **G6:** heartbeat gap ≤ 180 s; 0 TDR |
| **D8** Sun | Drill ends 09:00; collect ledger/heartbeat/stability; W2 rig (`proj` vs `gold` vs `shuffled`); W7 CI analysis | W5 pilot eval (known-good vs null) | **G7:** W6 pass/fail; W2 rig table; W7 CI |
| **D9** | Util measurement window (§1.9) on a clean card; copy-back + verify; `SHA256SUMS` re-checked on E: | Final decision memo; ledger close-out | **G8:** 7 decisions recorded; **util > 50 % with 0 TDR** or an honest queue-empty note |
| **D10** | — | Write `decision_2026-12.md`; update this plan's outcome table | decisions committed to docs |
| **D11–D12** | *conditional only*: one repeat day if (a) W1 dup failed and needs one redo, (b) W2 passed and the 20 k fit is worth an evening, or (c) W6 needs one clean repeat after an UNMEASURED | docs, ledger, next plan | or done |

### 4.3 Dependency gates (what unblocks what)

* **D1's Blackwell check gates everything GPU.** If sm_120 is unresolved, W1/W2/W3 still run (CPU)
  and W7 waits — do not burn a daylight window on a server that cannot load kernels.
* **W2 needs W1 shard 0** (D2 evening) for the first fit; the final fit needs all shards + the
  diversity filter (D4).
* **W6 needs a quiet box** — it must not overlap W7 or extraction. That is why W7 is D5–D6 morning
  and W6 starts after it.
* **W5's eval** needs W4 and W7 outputs; its assembly does not, hence the local track.
* **W1's segmentation verdict** is independent of W2 but shares the same extraction; do not
  re-extract twice.
* **Nothing depends on W3**; it is the flex task.

### 4.4 If the schedule slips

Drop in this order: 20 k pairs (W2 optional) → T=32 batch (W1 optional) → W3 → W5 pilot.
**Never** drop the W1 duplicate audit, the W7 mechanism gate, or the W6 guard-enforcement
negative control — those are the three ways this sprint could produce a confident lie.

---

## 5. Safety

### 5.1 GPU tenant rules (binding; from `rsi_fair_gpu_trial.md` §5 and `memory_and_scheduler.md`)

1. **Free minus 1 GB, never total.** Measure `free_mib` immediately before *each* allocation.
   Largest single allocation = `max(0, free_mib − 1024)`. `cuDeviceTotalMem` answers "how big is
   the card", never "how much can I take". `gpu_preflight.ps1` is the enforcement path: it reads
   `nvidia-smi` + the process table (no CUDA context, no allocation).
2. **No `cudaMalloc` probing.** `cuda_mem_probe.py` is **retired on every host**. A `CUDA_SUCCESS`
   above dedicated VRAM is WDDM shared-memory fallback (the probe "succeeded" at 8 GiB on a 6 GiB
   card at 5.74 GiB/s — paging, not resident). Capacity questions are answered from the device
   query. On the 5070 with 64 GB of "shared" available this rule matters *more*, not less.
3. **No managed-memory oversubscription** (`cuMemAllocManaged` > free) on any card that also
   serves a tenant.
4. **One tenant per declared window.** Every GPU task declares `vram_request_mb`; a private server
   starts only if `free − request ≥ 1024`; otherwise **ABORT**, never retry.
5. **Pre-flight every start:**
   `pwsh -File tools\gpu_preflight.ps1 -NeedMB <n> -NGpuLayers <n> -Ctx <n>`
   (exit 0 ALLOW / 2 REFUSE / 3 unmeasurable = fail-closed). Use `-AllowShare` only for a logged,
   deliberate co-tenancy test.
6. **Never** run a probe and a new GPU tenant concurrently on a card with < 2 GiB free.

### 5.2 TDR quarantine

* Check `Find-RsiTdrEvent` (Event IDs **nvlddmkm 153** and **Display 4101**) before the window and
  after every GPU step; the standalone form:
  `Get-WinEvent -FilterHashtable @{LogName='System'; Id=153,4101; StartTime=(Get-Date).AddHours(-24)}`.
* A TDR ⇒ the run is **UNMEASURED** (not "zero", not "failed"); record the event rows in the
  ledger; quarantine the card for `tdr_quarantine_sec` (default 24 h); do not retry as a failure.
* A TDR invalidates every concurrent measurement on that card. On a desktop the likely co-tenant
  is a **game or a browser**, not another benchmark — ask before concluding.
* Sampler: out-of-process, one flushed JSON line per sample, plus a pre-window event-log snapshot.
  The 2026-11-22 sampler died at the first reset and lost the post-reset evidence.
* On Windows/WDDM do **not** raise `TdrDelay` to "make it pass" — it hides hangs and needs a
  reboot; cap `--n-gpu-layers`/ctx/batch instead. On **this** box (a desktop, §5.3) leave
  `TdrDelay` at its default: a 60 s delay would only make a thrash look like a slow run, and it
  does not make oversubscription safe.

### 5.3 The box is somebody's desktop (new, and it bites)

1. **Sleep kills drills.** `powercfg /change standby-timeout-ac 0` + `hibernate-timeout-ac 0` +
   power plan High performance for the drill window; a laptop lid must be set to "do nothing" on
   AC. Record the power plan in `env.json`.
2. **Windows Update reboots.** Pause updates for the drill window (and only the drill window).
3. **Other tenants are invisible in `nvidia-smi` attribution on WDDM.** A browser with hardware
   acceleration or a game will move util and free VRAM; the sampler records the process table
   every 5th tick for exactly this. Ask the owner what was running before calling a window dirty.
4. **Don't fight the owner for the card.** The scheduler's shipped 0.85 GPU weight sum leaves
   ~15 % headroom (the historical 0.52 table left ~48 %); a sprint that makes the owner's machine
   unusable is a sprint that gets killed.
5. **Electricity is cheap, attention is not.** Prefer overnight runs; do not ask a human to watch
   a 4 h extraction.

### 5.4 PowerShell 5.1 quirks (the task runs `powershell.exe`, not `pwsh`)

1. **No `??`, no ternary `? :`, no `-Parallel`, no `-AsHashtable`.** Assume 5.1 syntax in anything
   the scheduled task runs.
2. **`Start-Process -RedirectStandard*` gives a null `ExitCode`** in 5.1. The repo's wrapper opens
   its own handle (`OpenProcess` + `GetExitCodeProcess`) — reuse that pattern; do not "fix" it with
   `$p.ExitCode`.
3. **`ConvertTo-Json` default depth 2 truncates** nested config — always pass `-Depth 20` when
   writing queue/ledger/probe JSON.
4. **TLS:** set `[Net.ServicePointManager]::SecurityProtocol = 'Tls12'` before
   `Invoke-RestMethod` on older images.
5. **Encoding:** 5.1 `Out-File` defaults to UTF-16LE; write JSON consumed by Python with
   `-Encoding utf8` or `[IO.File]::WriteAllText(..., UTF8Encoding($false))`.
6. **Long paths:** enable `LongPathsEnabled` or keep `D:\hot\...` paths < 260 chars.
7. **CIM lag:** `Get-CimInstance Win32_Process` can miss a just-started process; trust the recorded
   pid + `Get-Process -Id`, as the wrapper does. This also applies to the **dual probe**: run it
   before starting the 8B, not concurrently with its load.
8. **Execution policy:** per-invocation `-ExecutionPolicy Bypass`; do not change machine policy.
9. **JSON:** `ConvertFrom-Json` returns `PSCustomObject`; dot-access on a missing property is
   `$null`, not an error — use the repo's `Get-RsiProperty` helper.
10. **`Stop-ScheduledTask` / `Start-ScheduledTask`** need the ScheduledTasks module and elevation
    for tasks registered by another user.

### 5.5 Data privacy and secrets

* **No raw personal text** in any manifest, ledger, copy-back, or dataset id. Manifests carry
  paths, hashes, counts, labels — not content.
* Row banks are derived from text and can leak it; keep project-doc banks on the external drive,
  copy metrics only. Public-corpus banks (HMDB/LLaVA) may be copied.
* Do not use chat logs or user audio as eval items. I1/I12 items come from project docs and public
  corpora.
* Bundle excludes `.env`, `config/edge_devices.env`, `runtime_store/auth/*`, any DB with user rows,
  `.git`.
* Before copy-back, scan for `(?i)(api[_-]?key|token|password|secret|authorization)`; a hit fails
  the copy, not "warns".
* `rsi_config.json` keeps `allow_commit:false`; no credentials in `queue.json`.
* Licences: HMDB51 (research use), FSC **CC BY-NC 4.0** (non-commercial review before shipping a
  model trained on it), MUSAN (mixed CC; commercial-use-forbidding content excluded). Record the
  licence in the manifest and re-read it before any product claim.

---

## 6. Stop rules

A workstream closes when its stop rule fires. "More reps", "a bigger n", or "a different seed" are
not follow-ups to a stop rule; they are re-runs.

| # | workstream | stop if | then |
|---|---|---|---|
| **S1** | W1 extraction | duplicate fraction ≥ 2 % after the `-vsync 0` fix, twice; or < 2,000 effective distinct pairs after two diversity-passed batches | video/segmentation line closed; keep the media rows already produced; do not re-extract for video |
| **S2** | W2 A4 projector | residual **R² ≤ 0** at 2 k with the 95 % CI upper bound < 0.05; the 20 k re-test is allowed **only** if the 2 k CI straddles 0, and R² ≤ 0 again closes it; also close on centred cosine < 0.5 | close the text-row line; keep 4096 media rows only; `send128` stays false forever |
| **S3** | W3 audio env | separability CI lower ≤ 0 at n ≥ 150 music words; or true kept < 0.75 at every threshold; or 3-class-equivalent accuracy < 0.5959 | ship advisory-only (I5), no gate; revert to the 3-class model if accuracy regressed |
| **S4** | W4 image head | < 3 pp top-1 on 1 k; or `skipped > 0` / `applied` missing | head stays OFF; one preprocessing fix allowed, then close |
| **S5** | W5 bench | cannot separate a known +0.5 pair, or MDE > 0.5 rubric at n = 2 k, or κ < 0.4 | it is not a bench; fix once for a week or abandon and stop quoting MDE |
| **S6** | W6 RSI drill | any TDR (⇒ UNMEASURED, 24 h quarantine, no immediate retry); 2 consecutive drills with heartbeat gaps > 180 s or duplicated work; any write to a production port | revert to a 24 h claim; the 48 h claim is withdrawn, not "pending" |
| **S7** | W7 rows-RAG | rows-RAG ≤ text-RAG on both K (500 q); a positive-control failure is **invalid**, not negative — fix the harness once, and if the control fails again end W7 with no capability claim | close "rows as knowledge"; keep rows for format/steering (I2); move budget to I3/I4/I8 |
| **SG** | global | three consecutive workstreams return null/negative/invalid | stop the box work; write the negative result; re-plan before any further hours |

---

## 7. Day-1 checklist (given box → "able to run W1 + W2 + W3 + W7 + RSI")

Run in order; each step prints a PASS line. **Stop at the first failure** — do not "continue and
fix later" (that is how a window becomes UNMEASURED). `E:\...` paths are the local repo; `C:\phx`
is the box.

**Before the box (local, 1 h).**

1. Write `runtime_store/compute/rtx5070_<yyyymmdd>/{prereg,ledger.jsonl,env.json,template}`;
   freeze the W1/W2/W6 preregs (Appendix A) and record their sha256 in `env.json`.
2. Build the bundle `phoenix-bundle-<date>.zip` + `BUNDLE.sha256`: `tools/`, the **whole
   `phoenix-rsi\` tree** (`tools\` + `build\tmp\rsi\`, which a `tools\*.ps1` dot-sources as
   `..\build\tmp\rsi\rsi_common.ps1` — keep the layout intact), `phoenix_main.exe` + runtime DLLs,
   `config/phoenix.json` (template), **stock** `llama-server.exe` + `llama-server-units2.exe`,
   **`bin\cuda120\`** (the verified sm_120 `llama-server.exe` + its llama/ggml DLL closure + the
   three CUDA runtime DLLs), the
   8B GGUF (**4.58 GiB**, `sha256-667b0c19…`), LLaVA `vision_tower/model.safetensors` +
   `multi_modal_projector.pt`, the 128-d `additive_jepa/vision_encoder/best.onnx`, the audio
   `env_decomposer.v2.*`, eval item files, **the locally-built W4 sidecar**
   (`phoenix_w4.exe`, unique `-OutExe`, sha recorded), `vram_tier.exe`, `scheduler.py`, `sampler.py`,
   `phx_disk_guard.bat` (this doc's skeleton, once reviewed).
   **Corpora go on the external drive, not in the bundle** (HMDB51 2.01 GB, FSC 2.07 GB,
   MUSAN 11.73 GB + 10.32 GB archive — copy them from the local `runtime_store/datasets/` and
   re-verify the recorded archive sha256). **Exclude** `.git`, `runtime_store/auth/`, `.env`,
   DBs with user rows. **Do not include a `build-cuda` binary — it is sm_75-only** (§1.5).

**On the box (D1, ~3–4 h).**

3. **Disk triage.** `Get-PSDrive C,D`; plug in the external drive and record its letter and free
   space; create `D:\hot\{frames,rows,runs}`, `E:\phx_archive\{corpora,archives,rows}`. Defender
   exclusions for `D:\hot` and `E:\phx_archive` (never for `C:\phx`). Set the page file per RAM
   tier (§1.3): **16 GiB** fixed on 16–24 GiB RAM, system-managed on ≥32 GiB. **PASS** = free
   C: ≥ 30 GB, free D: ≥ 9 GB, external writable.
4. **Bundle landing and layout.** `rclone copy` (or robocopy) the bundle to `C:\phx`; verify
   `BUNDLE.sha256` (fail closed); record the bundle sha. Unpack so `C:\phx\` **mirrors the repo
   root** (`tools\`, `config\`, `phoenix_main.exe`), with `C:\phx\phoenix-rsi\` beside it,
   `C:\phx\bin\` for the llama-server binaries, `C:\phx\models\` for the GGUF/LLaVA weights,
   `C:\phx\src\` for `vram_tier.cu` + the rebuild notes, `C:\phx\runtime\` for logs/JSON, so that
   `Set-Location C:\phx` makes every relative command in §7.3 resolve. **PASS** = all hashes
   match, `C:\phx` ≤ 30 GB, `phoenix-rsi\tools\rsi_status.ps1` found from `C:\phx`.
5. **Dual probe, both halves, written to one file.** `C:\phx\tools\vram_tier.exe --out
   C:\phx\runtime\vram_tier.json`; run the RAM probe (`Win32_ComputerSystem.TotalPhysicalMemory` +
   `TotalVisibleMemorySize` + cores + page file) and write `C:\phx\runtime\hw_probe.json`
   (Appendix E skeleton). **PASS** = `tier ∈ {8G,12G}`, `visible_gib ≥ 8`, `cc = "12.0"`. Anything
   else → stop, re-confirm the machine.
6. **Driver and capability, before touching CUDA code.**
   `nvidia-smi --query-gpu=name,memory.total,driver_version,compute_cap --format=csv,noheader` →
   record; driver must be ≥ 570 (CUDA 12.8 UMD) and **≥ 580 for a CUDA 13.x build**. **PASS** =
   prints `12.0` and a driver at or above the route you intend to use.
7. **Python 3.11 venv + pins.** `py -3.11 -m venv C:\phx\venv`; install **CPU** `torch`, `numpy`,
   `scikit-learn`, `onnxruntime`, `transformers`, `soundfile`, `librosa`, `scipy`; pin versions
   into `env.json`. **Do not install a GPU torch** (§1.5). **PASS** = `python -c "import torch,numpy"` ok.
8. **Scheduler and tier, wired.** `C:\phx\tools\vram_tier.exe` already wrote the tier JSON;
   `python C:\phx\tools\scheduler.py selftest` → **11/11 OK**; `python C:\phx\tools\scheduler.py
   plan --tier auto --free auto --at now` → write `plan.json`, and check the verdict matches §1.4
   for the detected tier. **PASS** = selftest OK and `granted_slice_mib` equals the expected
   `512` (8G) / `2560` (12G).
9. **Preflight, allocation-free.** `pwsh -File tools\gpu_preflight.ps1 -NeedMB 0 -NGpuLayers 0 -Ctx 2048`
   → exit 0, prints measured free/total. Save the tenant log line. **PASS** = exit 0 and
   `nvidia-smi` free ≈ preflight free.
10. **8B on the card — this is the Blackwell gate.** Preflight `-NeedMB 6300 -NGpuLayers 99 -Ctx 2048`
    (must ALLOW or the tier is not what we think), then start:
    `C:\phx\bin\cuda120\llama-server.exe -m C:\phx\models\Llama-3.1-8B-Instruct-Q4_K_M.gguf --host 127.0.0.1
    --port 8082 --ctx-size 2048 --parallel 3 --threads 8 --n-gpu-layers 99 2> C:\phx\runtime\8b.err.log`.
    `Invoke-RestMethod http://127.0.0.1:8082/health` → `{"status":"ok"}`; temp-0 "2+2=" → `4`;
    `nvidia-smi --query-gpu=memory.used` → **~5.8–6.5 GiB**. Then
    `Select-String C:\phx\runtime\8b.err.log -Pattern 'no kernel image|CUDA error'`. **PASS** =
    health ok, answer 4, VRAM ≈ 6 GiB, no kernel-image line.
11. **If step 10 still printed `no kernel image` with the shipped sm_120 binary**, the box is the
    problem, not the artifact: check the driver (`nvidia-smi` ≥ 580 for a CUDA 13.x runtime) and
    the arch list (`cuobjdump --list-elf bin\cuda120\ggml-cuda.dll` must show `sm_120`; it does on
    this box). Then rebuild on the box (§1.5 route B) or `-ngl 0` for the day. **PASS** = step 10
    all green. Do not proceed on `-ngl 0` and call it done — W7 needs the card.
12. **LLaVA tower loads (CPU).** One clip × 8 frames:
    `python tools\llava_signal_matrix.py --l2-extract --clips 1 --frames 8 --out-dir D:\hot\rows\smoke_w1`
    → npz has `frame_mode="vsync0"`, `frame_means (1,8,4096)`, duplicate 0; record **s/frame**
    (expect ~1.95). **PASS** = shapes + stamp + a timing number in `env.json`.
13. **Patched units server smoke (CPU, 0 MiB VRAM).** Start `llama-server-units2.exe` on **8111**
    with `--n-gpu-layers 0`; `POST /phx/enc {"content":"The answer is: cobalt"}` → a 4096-d row
    (length check). **PASS** = 4096 floats. (On D5 W7 runs the same binary with `-ngl 99` in its
    own window on 12G, or stays `-ngl 0` on 8G.)
14. **App sidecar, isolated.** `phoenix_main.exe --frontend-only=1` on **5102** with `AI_*` env
    pointing at 8082 and its **own** `runtime_store`; wait for `http://127.0.0.1:5102/api/health`;
    the units delivery counter is read from the units-server stderr (`context_units_used=`,
    `delivery sent= used=`), not from a new endpoint. W4 later runs the shipped `phoenix_w4.exe`
    with the same flags and a separate store. **PASS** = health ok, no connection to
    5096/5081/8093/8100.
15. **RSI, once, with the right guard for this card.** `powershell -NoProfile -ExecutionPolicy
    Bypass -File phoenix-rsi\tools\rsi_register_task.ps1 -Force -RunNow` (elevated once);
    `rsi_status.ps1` → task Running, heartbeat fresh; set `gpu_min_free_mb` to **2048 (8G)** /
    **3072 (12G)** in `rsi_config.json` and record the change + arithmetic in `env.json`; then
    `pwsh -NoProfile -File phoenix-rsi\build\tmp\rsi\rsi_supervisor.ps1 -DryRun -Once` → 0 refused
    tasks, `gpu_guard=enforce` recorded, and the **refuse-negative-control** task rejected with a
    measured reason. **PASS** = those three lines.
16. **Util baseline on the box.** `python C:\phx\tools\sampler.py --seconds 100 --interval 1 --out
    C:\phx\runtime\results\baseline.jsonl` with only the idle 8B running; snapshot the TDR log
    before/after. **PASS** = summary JSON with mean/median/p95 util, 0 health failures, 0 TDR.
    This is the denominator for §1.9's >50 % target.
17. **W1 discipline smoke (2 clips × 64 frames, end to end through the guard).**
    `phx_disk_guard.bat extract 0 4` with **DRY=1** first, read every `[dry]` line, then DRY=0 for
    the 2-clip smoke: frames on D: → rows npz → sha256 line in `E:\phx_archive\SHA256SUMS` →
    frames deleted. **PASS** = rows exist, manifest line exists, `D:\hot\frames` empty, free D:
    back to ≥ 9 GB.
18. **W2 reproducibility anchor + W3 smoke (CPU).**
    `python tools\train_unit_projector.py --live D:\hot\rows\smoke_w1\l2_shard_0.npz --out
    D:\hot\runs\smoke_w2\proj` → reproduces centred cos ≈ **0.273**, residual R² ≈ **−0.028**
    (±0.01); `python tools\audio_env_decomp_train_v2.py` quick run → 60 s train, gate numbers
    unchanged (0.8241 / 0.899 / 0.759). **PASS** = both numbers in range; if not, the numpy/BLAS
    stack differs from the local one — stop.
19. **Lock and ledger.** `env.json` gets: driver, CUDA build route, GPU total/tier/cc, RAM
    total/visible/tier, cores, page file, disk free (C/D/E), bundle sha, tool shas, prereg shas,
    power plan, tariff (¥/kWh), start time, `plan.json` verdict. Append the first `ledger.jsonl`
    row (Appendix C). **Only then** start D2.

### 7.1 The rule that outranks the checklist

If steps 10–18 are not all green, **the box is not ready**; do not start extraction on an
unverified stack. The only legitimate "continue anyway" is the explicit 8 GB route in §7.2, which
changes *what* runs on the GPU, not *whether* the probes passed.

### 7.2 If the tier is 8 GB: W2/W3 run on CPU (and what that does and does not cost)

**The decision is arithmetic, not judgement.** On 8G with the 8B resident, `scheduler.py` returns
`cpu_fallback` for `w23` because `free(2334) − need(2048) = 286 < 1024` (measured today, §1.4).
So:

| class | 8 GB route | cost of the fallback |
|---|---|---|
| **W2 A4 projector** | **CPU always.** Ridge 128→4096 on 2 k pairs is closed-form seconds; 20 k is ~1–2 min | none that matters — the gate is statistical, not temporal |
| **W3 audio env** | **CPU always.** 60 s train + ~2 h ASR on 8–16 cores | the ASR wall-clock; electricity ~0.1 kWh |
| **W1 extraction** | **CPU**, 8 threads, ≤2 shards in parallel. The 512 MiB slice *passes* the guard, but using it requires the `--device cuda` port **and** a working torch for sm_120 — two risks bought for wall-clock only | 10.4 CPU-h single-thread → 2–4 h on 8 cores |
| **W7 rows-RAG** | **lease** the resident 8B (0 MiB), ctx 2048 `--parallel 2` | none; the 8B is the only tenant |
| **RSI drill** | **lease**, `gpu_min_free_mb=2048` | none |
| **W4 image head** | CPU sidecar + lease | none |
| **W5 bench** | CPU | none |

**Also do this on 8 GB:** start the 8B with `--ctx-size 2048 --parallel 2` (not 3) — KV drops
from ~805 MB to ~537 MB, leaving **~2.7 GiB free** instead of 2.3, which is what makes the W1
512 MiB slice pass with a 2.2 GiB cushion *if* the CUDA port ever materialises.

**What 8 GB does not cost:** the util target. The local 6 GB card reached **53.76 % mean util
with lease only and 0 MiB of new VRAM** (§1.9). An 8 GB 5070 is ~2–3× the 1660 SUPER; the same
lease loop should sit **well above 50 %** as long as the queue is not empty. What 8 GB forbids is
**co-resident training**, i.e. a *slice*, not *utilisation*.

**What it does forbid, permanently, on this card:** running a second GPU model beside the 8B
(minimum useful slice 512 MiB vs ~2.3 GiB free — `memory_and_scheduler.md` §2.3 measured
109 MiB free vs 614 MiB on the 6 GB card). A "just fits" allocation is the TDR path; the guard
refuses it and that is the correct behaviour.

### 7.3 The first-morning command block (copy, in order)

```powershell
# ---- on the box, PowerShell 7 (or 5.1 with the §5.4 caveats) -------------------
Set-Location C:\phx
# 1. probe: VRAM (cuDeviceTotalMem_v2) then RAM (Win32_ComputerSystem) -- both, no allocation
C:\phx\tools\vram_tier.exe --out C:\phx\runtime\vram_tier.json
$cs=Get-CimInstance Win32_ComputerSystem; $os=Get-CimInstance Win32_OperatingSystem
"{0:N1} GiB installed / {1:N1} GiB visible / {2} logical CPUs" -f `
  ($cs.TotalPhysicalMemory/1GB), ($os.TotalVisibleMemorySize/1MB), $cs.NumberOfLogicalProcessors
# 2. capacity + capability (driver must be >=570 for CUDA 12.8, >=580 for a 13.x build)
nvidia-smi --query-gpu=name,memory.total,driver_version,compute_cap --format=csv,noheader
# 3. scheduler sanity for the detected tier
python C:\phx\tools\scheduler.py selftest
python C:\phx\tools\scheduler.py plan --tier auto --free auto --at now > C:\phx\runtime\plan.json
# 4. allocation-free preflight, then the 8B (the Blackwell gate)
pwsh -File C:\phx\tools\gpu_preflight.ps1 -NeedMB 0 -NGpuLayers 0 -Ctx 2048
Start-Process C:\phx\bin\cuda120\llama-server.exe -ArgumentList @(
  '-m','C:\phx\models\Llama-3.1-8B-Instruct-Q4_K_M.gguf','--host','127.0.0.1','--port','8082',
  '--ctx-size','2048','--parallel','3','--threads','8','--n-gpu-layers','99') `
  -RedirectStandardError C:\phx\runtime\8b.err.log -WindowStyle Hidden
Start-Sleep 25
Invoke-RestMethod http://127.0.0.1:8082/health
(Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8082/v1/chat/completions `
  -ContentType 'application/json' `
  -Body '{"messages":[{"role":"user","content":"2+2="}],"max_tokens":8,"temperature":0}').choices[0].message.content
nvidia-smi --query-gpu=memory.used --format=csv,noheader
Select-String C:\phx\runtime\8b.err.log -Pattern 'no kernel image|CUDA error|ggml_cuda'
# 5. util baseline (the denominator for the >50% target)
python C:\phx\tools\sampler.py --seconds 100 --interval 1 --out C:\phx\runtime\results\baseline.jsonl
Get-WinEvent -FilterHashtable @{LogName='System'; Id=153,4101; StartTime=(Get-Date).AddHours(-24)} `
  -ErrorAction SilentlyContinue | Select-Object TimeCreated,Id,ProviderName
```

If step 4 prints `no kernel image`, stop and run §1.5 route A before anything else.

---

## Appendix A — pre-registration template

```json
{
  "schema": "phoenix.prereg.v1",
  "workstream": "W2",
  "hypothesis": "A ridge 128->4096 fitted on >=2,000 diversity-filtered pairs reaches held-out centred cosine >=0.5 and residual R2 > 0.",
  "metric": "held_out_residual_r2",
  "direction": "gt",
  "threshold": 0.0,
  "secondary": ["held_out_centred_cosine>=0.5", "rig_proj_minus_shuffled_pp>=10"],
  "n": 2000,
  "n_effective_distinct": 1500,
  "arms": ["proj", "gold4096", "shuffled", "global_mean"],
  "split": "clip-grouped 5-fold; train/held-out disjoint by clip",
  "mde": null,
  "alpha": 0.05,
  "registry_sha": "<sha256 of this file>",
  "dataset_ids": ["h2_hmdb51_t64_336_vsync0_v1", "a4_pairs_t64_2k_v1"],
  "binary_sha": "<sidecar/None>",
  "item_set_sha": "<sha256>",
  "prereg_ts": "2026-11-27T01:00:00Z",
  "kill_criterion": "R2 <= 0 with CI upper < 0.05 at 2k (20k only if the 2k CI straddles 0) -> close the text-row line",
  "closed_question": "A4"
}
```

## Appendix B — dataset manifest template

```json
{
  "schema": "phoenix.dataset.manifest.v1",
  "dataset_id": "h2_hmdb51_t64_336_vsync0_v1",
  "version": 1,
  "created_utc": "2026-11-27T08:12:00Z",
  "producer": {
    "tool": "tools/llava_signal_matrix.py",
    "tool_sha256": "<sha>",
    "argv": ["--l2-extract","--clips","75","--frames","64","--shard","0","--num-shards","4"],
    "host": "rtx5070"
  },
  "source": {
    "name": "HMDB51",
    "url": "https://serre-lab.clps.brown.edu/resource/hmdb-a-large-human-motion-database/",
    "license": "research use",
    "archive_sha256": "<sha>"
  },
  "preprocessing": {
    "frame_mode": "vsync0",
    "px": 336,
    "T": 64,
    "encoder": "llava-1.5-7b vision_tower",
    "encoder_sha256": "4a0eefa6...",
    "projector_sha256": "d41e99a5...",
    "live128_encoder_sha256": "<sha>"
  },
  "counts": {"clips": 300, "frames": 19200, "distinct_frames": 19050, "duplicate_fraction": 0.0078},
  "gates": {"duplicate_max": 0.02, "passed": true},
  "files": [{"path": "l2/shard_000.npz", "bytes": 123456789, "sha256": "<sha>"}],
  "row_stats": {"frame_means_shape": [19200, 4096], "dtype": "f32", "global_mean_norm": null},
  "privacy": {"contains_raw_personal_text": false, "contains_identifiable_audio": false},
  "storage": {"disk": "E:", "frames_deleted": true, "manifest_line": "<sha>  <path>  <bytes>"},
  "notes": "300 long clips built from 4 concatenated HMDB segments; 3 boundary indices per clip in boundaries.json"
}
```

## Appendix C — electricity ledger row

```json
{"ts":"2026-11-27T03:00:00Z","box":"rtx5070","ws":"W1","cmd":"llava_signal_matrix --shard 0","hours":1.2,"kwh":0.46,"tariff_cny_kwh":0.6,"cost_cny":0.28,"gpu_util_mean_pct":31.2,"vram_max_mib":6031,"tdr":0,"free_mib_min":2210,"artifacts":["h2...@v1"],"decision":null}
```

## Appendix D — numbers to cite, and numbers never to cite

**Cite (measured):** `vram_tier.exe` on the local box → `{"total_mib":6143,"free_mib":71,
"tier":"6G","cc":"7.5","allocated":false}`; 8B Q4_K_M **5,858 MiB** resident at `ctx 2048 ×
--parallel 3`; local util **1.48 % → 53.76 %** mean with **0 TDR** and VRAM max +15 MiB;
`scheduler.py` verdicts today: **8G/free 2334 → 512 MiB granted, w23 refused**, **12G/free 6430 →
2560 MiB granted, nothing refused**; `selftest 11/11 OK`; rows-only 55.0/46.0 % vs 0/100 controls
(K=16/8), +38/+28 pp; norm 0.55 preserves 53.0/46.0; `used=16` tip delivery 9/9 and 20/20; audio
env 0.8241 command recall, gate 0.899/0.759 at 0.50, separability CI [0.218, 0.358]; image head
+5.75 pp top-1 (0.3210 → 0.3785) and +6.0 pp top-5; **A4:** corrected 0.273 / −0.028 at 320 pairs;
extraction 1.95 s/frame; duplicate 83.75 % legacy vs 0.00 % corrected; corpus sizes HMDB51 2.01 GB
/ FSC 2.07 GB / MUSAN 11.73 GB.

**Never cite as clean:** video segmentation 4/5 PASS, B/I 147, Jaccard 0.982, distinct 0.798,
"88.7 % redundant", LNN "170×", identity 0.00095, "4096 has no boundaries", any 27.6 h TDR window
as a "trial", any `-ngl`-tuned-to-fit allocation as a "measurement", any util sample taken while a
game/browser was driving the card. The corrected values are in `video_segmentation_corrected.md`
§5 and `matrix_vsync_audit.md` §5.

## Appendix E — `hw_probe.ps1` skeleton (dual probe, one JSON, fail-closed)

```powershell
# C:\phx\tools\hw_probe.ps1  (skeleton -- reviewed, not executed)
$ErrorActionPreference = 'Stop'
$out = 'C:\phx\runtime\hw_probe.json'

# --- probe A: VRAM (query only) ---
$vram = $null
try { $vram = (& 'C:\phx\tools\vram_tier.exe') | ConvertFrom-Json } catch { $vram = $null }
if (-not $vram -or -not $vram.tier) { $vram = [pscustomobject]@{ tier = 'UNKNOWN'; cc = '?'; total_mib = 0; free_mib = -1 } }

# --- probe B: RAM / cores / page file ---
$cs = Get-CimInstance Win32_ComputerSystem
$os = Get-CimInstance Win32_OperatingSystem
$cpu = Get-CimInstance Win32_Processor | Select-Object -First 1
$pf = Get-CimInstance Win32_PageFileUsage
$physGiB   = [math]::Round($cs.TotalPhysicalMemory / 1GB, 2)
$visGiB    = [math]::Round($os.TotalVisibleMemorySize / 1MB, 2)

function Get-RamTier([double]$g) {
  if ($g -ge 32) { '32G' } elseif ($g -ge 24) { '24G' }
  elseif ($g -ge 16) { '16G' } elseif ($g -ge 8) { '8G' } else { '4G' }
}

$ramTier = Get-RamTier $visGiB
$plan = switch ($ramTier) {
  '32G' { @{ concurrency='parallel'; ctx=4096; parallel=3; w23='cpu'; w1='cpu' } }
  '24G' { @{ concurrency='parallel-narrow'; ctx=2048; parallel=3; w23='cpu'; w1='cpu' } }
  '16G' { @{ concurrency='sequential'; ctx=2048; parallel=1; w23='cpu'; w1='cpu' } }
  default { @{ concurrency='cpu-only'; ctx=2048; parallel=1; w23='cpu'; w1='cpu' } }
}

$probe = [pscustomobject]@{
  schema   = 'phoenix.hw_probe.v1'
  when_utc = (Get-Date).ToUniversalTime().ToString('o')
  host     = $env:COMPUTERNAME
  vram     = $vram
  ram      = [pscustomobject]@{ total_phys_gib=$physGiB; visible_gib=$visGiB; tier=$ramTier }
  cpu      = [pscustomobject]@{ name=$cpu.Name.Trim(); logical=$cs.NumberOfLogicalProcessors }
  pagefile = [pscustomobject]@{ allocated_mb=($pf | Measure-Object AllocatedBaseSize -Sum).Sum
                                automatic=$cs.AutomaticManagedPagefile }
  disks    = [pscustomobject]@{
      C = @{ free_gib = [math]::Round((Get-PSDrive C).Free/1GB,1) }
      D = @{ free_gib = [math]::Round((Get-PSDrive D).Free/1GB,1) } }
  plan     = $plan
  verdict  = $(if ($vram.tier -in @('8G','12G') -and $visGiB -ge 8) { 'ok' } else { 'UNKNOWN-cpu-only' })
}
$json = $probe | ConvertTo-Json -Depth 20
[IO.File]::WriteAllText($out, $json, (New-Object System.Text.UTF8Encoding($false)))
Write-Output $json
# fail-closed: an unmeasurable box plans CPU-only and says so
if ($probe.verdict -ne 'ok') { exit 2 } else { exit 0 }
```

## Appendix F — disk budget worksheet (fill on D1, re-check on D9)

| disk | item | est. | measured |
|---|---|---:|---:|
| C: | venv (`torch` CPU wheel ~900 MB installed) | 4.0 GB | |
| C: | CUDA toolkit + sm_120 build tree (**route B only**; route A builds locally) | 0 or 9 GB | |
| C: | 8B GGUF + LLaVA tower + projector + heads | 6.3 GB | |
| C: | bundle + runtime DLLs + repo tools + eval items | 5.0 GB | |
| C: | **total** (cap 30 GB, 80 GB free) | **≈15 GB (A) / ≈24 GB (B)** | |
| D: | frames, one shard | 0.3 GB | |
| D: | `frame_means` rows, one shard | 0.08 GB | |
| D: | row bank (W7, temporary) | 2.0 GB | |
| D: | **total** (cap 7 GB, 10 GB disk) | **≈2.4 GB peak** | |
| E: | HMDB51 2.01 + FSC 2.07 + MUSAN 11.73 (+10.32 archive) | 26.1 GB | |
| E: | Tiny-ImageNet 0.22 + GGUF 5.0 + snapshots/shipping 15 | 20.2 GB | |
| E: | **total** (≈100 GB) | **≈46 GB** | |

## Appendix G — scheduler one-liners (what to paste when a decision is needed)

```powershell
cd C:\phx\tools
.\vram_tier.exe                                            # tier + free, exit 2 = fail-closed
python scheduler.py selftest                               # 11/11
python scheduler.py plan --tier auto --free auto --at now  # what each class may do now
python scheduler.py plan --tier 8G --free 2334 --at 22.5   # the 8G arithmetic, replayable
python scheduler.py plan --tier 12G --free 6430 --at 22.5  # the 12G arithmetic, replayable
python sampler.py --seconds 90 --interval 1 --out results\demo.jsonl
```

## Appendix H — what changed from the 2026-11-24 rental plan (and why)

| removed / changed | replaced by | reason |
|---|---|---|
| §0 "rent one Windows GPU box, 2 × 4–5 day blocks, ≈$130–410" | §0/§1: the box is given; **electricity only**, ~¥25–40 | there is no machine choice and no compute bill |
| §1.1 "why Windows first" | folded into §0 table (Windows is now a given, not a choice) | nothing to argue |
| §1.2 "size ladder S/M/L", §1.3 "cost model", §1.4 "Linux option" | **deleted**; §1.2 dual probe + §1.3 RAM matrix + §1.4 VRAM matrix | you cannot size a machine you cannot choose; you *can* probe it |
| §1.6 (old) "VRAM budget per tenant (24 GB card)" | §1.4 (8G vs 12G tables from `scheduler.py`) + §7.2 8 GB route | 24 GB is not on the table |
| "24 GB class: 4090/A5000/L4/A10G" and AWS/Paperspace discussion | RTX 5070 / Blackwell **sm_120** risk block + rebuild procedure (§1.5) | the real risk moved from procurement to kernels |
| §1.5 (old) "what the GPU buys" | kept, with the torch/sm_120 caveat added (now §1.10) | honesty preserved |
| §2 "9 rental days, pause the weekend" | §4 D1–D12 with a **sleep/update/power-plan** clause (§5.3) | a desktop is not a headless rental |
| §3.1 `D:\phx_data` 500 GB / `C:\phx` | three-disk layout C:30 / D:7 / E:~46 GB, extract→rows→delete-frames + `phx_disk_guard.bat` | the disks are 80/10/100 GB, and the 90.6 GB matrix trap now matters physically |
| §5.1–§5.6 (old) safety | kept; the `TdrDelay` line was adapted to a desktop host, and §5.3 (desktop: sleep/updates/other tenants) is new | the rules were right; the host changed |
| §7 19-step checklist | rewritten for the dual probe, Blackwell gate, disk discipline, scheduler wiring, util baseline | new constraints |
| Appendix C `$` ledger | kWh ledger (`hours/kwh/cost_cny/gpu_util_mean_pct/tdr`) | electricity is the only cost |
| Appendix D "cite / never cite" | kept + new measured numbers + "never cite a dirty util window" | same discipline, new evidence |
