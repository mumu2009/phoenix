# Rental bundle manifest — v10.1 RTX 5070 (2026-11-26, re-baselined 2026-12-01)

**Status:** prepared locally; **no production touch** (no service restart, no database
write, no `compile.bat`, no git commit). The sm_120 binary gap **G1 is closed** (built,
`cuobjdump`-verified and behaviour-tested on 2026-11-26 — §5); the bundle itself is
still produced by the generator.

**2026-12-01 additions:** §1/§3.1 are re-baselined on a real dry run of the fixed
generator (**part A 3,782 files / 1.28 GiB**, no REQUIRED miss), and **§9** documents
the **delta update pack** (`build\tmp\rental_update_20261201.zip`, 51 files / 52 MiB)
that brings an already-deployed base + -Full + supplement box to this state.

**Companions:** [`compute_plan.md`](compute_plan.md) (day-1 checklist, §1.5 sm_120
routes, §7 step 2 bundle line), [`memory_and_scheduler.md`](memory_and_scheduler.md)
(tiers/guard/`vram_tier.exe`/`scheduler.py` contract),
[`deploy_20261201.md`](deploy_20261201.md) (the maintenance activation this delta
carries: FA34AE18 + warm `:5118` + mel-CNN 7B08B973).

---

## 1. Size at a glance (measured by the generator on this box)

**Re-baselined 2026-12-01** after the generator fix in §3.1 (warm-ONNX sidecar,
runtime model layout, hardened supervisor, window scripts, full doc/config/tools
trees). Numbers below are a real dry run (all sha256 computed, nothing written):

| part | files | bytes | size | sha256 list | cap |
|---|---:|---:|---:|---|---|
| **A** — binaries + DLLs, bin\cuda120, config, doc, tools, ONNX, runtime models, io_head, eval, RSI, ops | 3,782 | ~1,373.8 MB | **1.28 GiB** | `BUNDLE.sha256` | 2 GiB **OK**, 0.72 GiB headroom |
| **B** — model weights (8B GGUF + optional sidecar GGUFs) | 3 | 6,411,374,400 | **5.97 GiB** | `BUNDLE.partB.sha256` | not capped (models) |
| **A + B** | 3,784 | 7,785,139,911 | **7.25 GiB** | both | — |

Generator output that produced this table (2026-12-01):

```text
PART A : 3782 files  ~1373800000 bytes  1.28 GiB
PART B :    3 files   6411374400 bytes  5.97 GiB
TOTAL  : 3784 files   7785139911 bytes  7.25 GiB
PART A CAP: 2.00 GiB = 2147483648 bytes -> OK
```

History: the 2026-11-26 baseline was 156 files / 902.55 MiB for part A, i.e. a
generator that shipped the hand-picked sources only (`doc\v10.1` 3 reports, 4
configs, 13 tools, no runtime model layout, no `build\tmp` ops). The 2026-11-30
supplement then had to restore 246 of 255 docs, 686 of 692 configs and 372 tools
by hand. The current generator ships those trees natively (§3.1), which is the
+0.4 GiB.

> **The "~3 GB bundle" target is not literally reachable with all requested
> content.** Locally the payload is **1.28 GiB (A) + 4.58 GiB 8B GGUF (B)**. A
> ~3 GB figure only holds if the 8B is re-fetched on the box, or if it means the
> non-model half; the 8B cannot fit the 2 GiB part A cap by itself (4.58 GiB),
> which is exactly why it is part B. The numbers above are measured, not
> estimated.

---

## 2. Split policy and landing layout

* **Part A (≤ 2 GiB)** is everything that makes `C:\phx` runnable: tools, the
  gateway exe + its DLL closure, config templates, the 128-d ONNX encoder + audio
  pair, the io_head checkpoints, eval item sets, the curated `phoenix-rsi` tree,
  and the sm_120 `llama-server.exe` with its llama/ggml DLL closure + CUDA runtime.
* **Part B** is weights only. The 8B Q4_K_M is 4.58 GiB, so it always rides
  separately; it may be re-fetched on the box (verified sha
  `667b0c1932bc6ffc593ed1d03f895bf2dc8dc6df21db3042284a6f4416b06a29`) if the
  upload channel is the constraint.
* Bundle root **mirrors the repo root** so relative commands in `compute_plan.md`
  §7 resolve unchanged:

```text
<part A root>\              C:\phx\
  phoenix_main.exe          phoenix_main.exe
  *.dll                     *.dll              (28 repo DLLs + 3 MinGW runtime DLLs)
  tools\                    tools\
  config\                   config\
  models\onnx\              models\onnx\
  models\io_head\           models\io_head\
  models\audio_env\         models\audio_env\
  eval\                     eval\
  bin\                      bin\
  bin\cuda120\              bin\cuda120\        (sm_120 llama-server + llama/ggml DLLs + CUDA runtime)
  doc\v10.1\                doc\v10.1\
  phoenix-rsi\tools\        phoenix-rsi\tools\
  phoenix-rsi\build\tmp\rsi\ phoenix-rsi\build\tmp\rsi\
<part B>\
  models\Llama-3.1-8B-Instruct-Q4_K_M.gguf
  models\sidecar\*.gguf
```

The `phoenix-rsi\` layout is **not cosmetic**: `phoenix-rsi\tools\*.ps1` dot-source
`..\build\tmp\rsi\rsi_common.ps1`, so splitting that tree breaks W6. The bundle
carries the RSI core/eval/scripts only — not `runs\`, `dist\`, `package\`, logs or
the sidecar GGUFs that sit under `build\tmp\rsi\` locally (the whole
`phoenix-rsi` checkout is 4.5 GiB because it also holds a repo mirror).

`phoenix_main.exe` imports `libgcc_s_seh-1.dll`, `libstdc++-6.dll` and
`libwinpthread-1.dll` from the MinGW runtime — they are **not** in the repo root,
so the generator ships them beside the exe (otherwise the binary fails on a box
without MSys2). `poppler.dll` and `python314.dll` additionally need the VC++
2015–2022 x64 runtime (`msvcp140.dll`, `vcruntime140.dll`), which a stock Windows
10/11 normally has (see gaps).

---

## 3. Part A inventory (present files, by category)

| category | files | size | contents |
|---|---:|---:|---|
| binaries | 34 | 93.59 MiB | `phoenix_main.exe` + 28 repo DLLs + 3 MinGW DLLs + stock `llama-server.exe` + `llama-server-units2.exe` |
| ONNX | 11 | 162.53 MiB | 128-d vision encoder (52.1 MiB) + speech encoder/decoder pair + FSC audio encoder + ResNet50 adapter + `env_decomposer.v2.*` + manifests |
| sm_120 | 9 | 635.65 MiB | `llama-server.exe` (3.10 MiB, 71 `sm_120` cubins live in its `ggml-cuda.dll`) + `llama.dll` + `ggml.dll` + `ggml-base.dll` + `ggml-cpu.dll` + `ggml-cuda.dll` (101.40 MiB) + CUDA runtime DLLs (`cudart64_13`, `cublas64_13`, `cublasLt64_13`; 529.16 MiB) |
| eval | 30 | 5.18 MiB | W3 audio-env manifests + 24 gate clips; summary/unit-row/held-feature sets; W5 item sets still missing |
| io_head | 14 | 4.29 MiB | `20261126_v2`: MLP1024 (4 variants) + cosface linear128 (2 variants), `.npz` + `.f32` + contracts |
| tools | 13 | 0.81 MiB | `hw_probe.ps1`, `vram_tier.exe` (+ `.cu` source), `gpu_preflight.ps1`, `phx_disk_guard.bat`, `scheduler.py`, `sampler.py`, `tier_matrix.py`, 4 × `memetic_propagation_*.py`, this generator |
| rsi | 38 | 0.27 MiB | `phoenix-rsi\tools\rsi_*.ps1` (10) + supervisor core (12) + `eval\` (9) + `scripts\` (7) |
| config | 4 | 0.06 MiB | `phoenix.json`, `phoenix.example.json`, `model_deployment.json`, `edge_devices.example.json` |
| doc | 3 | 0.16 MiB | `compute_plan.md`, `memory_and_scheduler.md`, `rsi_supervisor.md` |

Provenance notes:

* `scheduler.py`, `sampler.py`, `tier_matrix.py` live in `build\tmp\util_20261125\`
  on this box; the generator maps them into `tools\` in the bundle.
* `phx_disk_guard.bat` is the §1.6 skeleton (32 KiB) — **review before trusting it
  with a real disk**; it is included so the box has the starting point.
* `tools\vram_tier.exe` is the **new self-contained static build**
  (615,393 B, MinGW g++ 16.1, `-static-libgcc -static-libstdc++ -static`, PE
  imports only `KERNEL32.dll` + `msvcrt.dll`). It prints the same JSON as the
  reviewed `cdd21c01…` prototype on this box:
  `{"total_mib":6143,"free_mib":81,...,"tier":"6G","cc":"7.5","allocated":false}`,
  exit 0, including with `PATH` stripped of `C:\msys64` and the exe copied to
  `%TEMP%`. `hw_probe.ps1` now prefers `tools\vram_tier.exe` and pins
  `6db0e295562fccb5a01efc95835d089c524816545329d2d5164554b46fa06c46`.
* `phoenix_main.exe` is the 2026-11-26 image-head build
  (`bc481d834b8bd4…`), the same BC481D83 binary whose 3 h stability evidence is
  in the log; its `libgcc`/`libstdc++`/`libwinpthread` dependencies are shipped.
* `build\tmp\cuda120_dist\bin` is a plain copy of
  `outsides\llamacpp\build-cuda-120\bin\Release` plus the three CUDA 13.5 runtime
  DLLs from `C:\Program Files\NVIDIA GPU Computing Toolkit\CUDA\v13.5\bin\x64`; it
  is the single source the generator reads for `bin\cuda120` (`-Cuda120Dir`). It is
  self-contained (`--version` works with `PATH` stripped to the dist dir), and
  `ggml-cuda.dll` in it is the file that carries the verified sm_120 fatbin
  (71 cubins; sha256 `0dd1c4a6…`). Nothing in the dist is patched for the bundle.

---

## 3.1 Part A re-baseline after the 2026-12-01 generator fix

The 2026-11-30 supplement exposed what the generator was dropping: the RSI
frozen fixtures (4 gates silently `status=skip`), 246 of 255 docs, 686 of 692
configs, 372 tools. The generator now ships those trees natively **and** the
three things the 2026-12-01 maintenance round added. Measured dry run:

| category | files | size | contents |
|---|---:|---:|---|
| binaries | 35 | 93.7 MiB | `phoenix_main.exe` **FA34AE18** (warm-ONNX build; supersedes BC481D83/401DC684) + 28 repo DLLs + 3 MinGW DLLs + stock `llama-server*.exe` |
| sm_120 | 9 | 635.7 MiB | `bin\cuda120` closure (unchanged) |
| **models-runtime** (new) | 6 | **68.1 MiB** | `runtime_store\models\additive_jepa\{vision_encoder,speech_encoder,speech_decoder}\{best.onnx,model.manifest.json}` — the paths `video_model.cpp` / `audio_model.cpp` / `start_warm_onnx.ps1` actually resolve |
| onnx (flat names) | 11 | 159.5 MiB | 128-d + audio pair + FSC + ResNet50 + env_decomposer, under `models\onnx\` (kept for the base-archive convention) |
| **warm** (new) | 6 | **42 KiB** | `start_warm_onnx.ps1`, `stop_warm_onnx.ps1`, `warm_onnx_service.py`, `warm_onnx_encoder.py`, `warm_onnx_client.py`, `test_warm_onnx_seam.py` |
| **ops** (new) | 6 | 163 KiB | `build\tmp\{gateway_loop,supervisor,supervisor_watchdog,supervisor_task_ops,phoenix_ops_auth}.ps1` + `tools\supervisor_longrun.ps1`; `gateway_loop.ps1` starts the warm service at boot |
| **window** (new) | 2 | 80 KiB | `tools\rows_288_window.ps1` (rows bank), `phoenix-rsi\tools\rsi_window.ps1` (2 h/day window protocol) |
| tools | 693 | 33.2 MiB | every `.py`/`.ps1` (incl. mel-CNN training/export scripts, `scheduler.py` with the **0.85** util ceiling) |
| config | 694 | 4.2 MiB | every config (minus the runtime `phoenix.json` and edge credentials) |
| doc | 2,010 | 296.2 MiB | the **current doc tree** incl. the raw evidence blobs |
| rsi + rsi-doc | 266 | 10.0 MiB | RSI tools (incl. `rsi_window.ps1`), supervisor core, eval gates, **frozen fixtures**, doc set |
| eval / io_head | 45 | 9.5 MiB | W3 manifests + gate clips, summary/unit-row/held features, io_head checkpoints |

Generator fixes that this table proves (all in `tools\make_rental_bundle.ps1`):

1. **`models-runtime`**: `Add-Spec` entries for the six `runtime_store\...`
   files. The old generator only mapped them to `models\onnx\`, which
   `resolveOnnxModelPath()` never reads — a fresh box reported "local ONNX audio
   encoder model (best.onnx) is not configured" and the warm service refused to
   start.
2. **`warm`**: the six sidecar files. Without them the exe silently runs the
   one-shot path (49 s cold image search instead of 1.74 s).
3. **`ops`**: the hardened supervisor/wrapper; the base archive shipped no
   `build\` tree, so nothing respawned the gateway and the 72 h Scheduled-Task
   kill (`0x41306`) was reachable.
4. **`window`**: the rows bank and the RSI window runner.
5. **dedupe + hygiene**: records are deduplicated by destination (an explicit
   `Add-Spec` is also matched by the `tools -Dir` tree, which used to put the
   same file twice into `BUNDLE.sha256`), and `__pycache__\*.pyc` is skipped.

---

## 4. Part B inventory (model weights)

| dest | bytes | sha256 |
|---|---:|---|
| `models\Llama-3.1-8B-Instruct-Q4_K_M.gguf` | 4,920,738,944 | `667b0c1932bc6ffc593ed1d03f895bf2dc8dc6df21db3042284a6f4416b06a29` |
| `models\sidecar\granite-3.1-1b-a400m-instruct-Q4_K_M.gguf` (optional) | 821,847,360 | `3a2ec1c2a78cb29d901e29bbf5162dcd03381e13803d2cbdcff838d4d08142eb` |
| `models\sidecar\tinyllama-1.1b-chat-v1.0.Q4_K_M.gguf` (optional) | 668,788,096 | `9fecc3b3cd76bba89d504f29b616eedf7da85b96540e490ca5824d3f7d2776a0` |

The 8B filename on this box is the Ollama blob
`GGUF_models\blobs\sha256-667b0c19…`; the destination uses the human-readable
name `compute_plan.md` §7 expects. The GGUF is public and may be re-fetched, in
which case only its sha needs re-checking.

**Still missing from part B** (1.47 GiB): LLaVA `vision_tower/model.safetensors`
and `multi_modal_projector.pt`. The local `runtime_store\models\llava_1_5_7b\`
holds only an incomplete shard (`model-00001-of-00003.safetensors`), so the
generator lists both as optional MISSING rather than shipping a broken pair.

---

## 5. The sm_120 rebuild — **built, verified and shipped** (route A, executed 2026-11-26)

**Decision (made and executed):**

1. Built `llama-server` for **`sm_120` on this box** with the installed CUDA 13.5
   toolkit, into the **new** directory `outsides\llamacpp\build-cuda-120\` (the
   production `build-cuda` was never written — it still holds the sm_75 server
   that serves `:8082`, PID 38344 unchanged through this whole exercise).
2. Ship `bin\cuda120\` — **9 files, 635.65 MiB**: `llama-server.exe` + its
   `llama.dll` / `ggml.dll` / `ggml-base.dll` / `ggml-cpu.dll` / `ggml-cuda.dll`
   closure + `cudart64_13.dll`, `cublas64_13.dll`, `cublasLt64_13.dll` (~555 MiB
   of runtime; `cublasLt` alone is 476 MiB). The exe does **not** start on a bare
   copy — the closure travels with it.
3. **Do not** ship `outsides\llamacpp\build-cuda` (`bin\Release\llama-server.exe`,
   3,099,136 B): it is `GGML_NATIVE=ON` on the GTX 1660 SUPER ⇒ **sm_75 cubin**, the
   `no kernel image` failure on Blackwell (confirmed by the reverse test below).
4. **Do not** ship the 2,060 MiB `outsides\llamacpp` source tree. The box has no
   MSVC/CMake/ninja/CUDA toolkit (a day to install), so sources alone cannot
   produce a binary there; and 2.06 GiB + the build tree does not fit the 2 GiB
   part A cap. Route A needs 0 GPU seconds and ~21 min of local wall time.
   The exact source state is still reproducible from this repo (git `733dd8df`) +
   `llama_server_mods\` patches; only the built artifact travels.

**Build, executed — two flags the plan's command was missing** (both were already in
the production `build-cuda` cache, which is where they were found):

* `-DLLAMA_BUILD_EXAMPLES=ON` — the `llama-server` target is defined in
  `examples\server`; with examples OFF it is **not generated** and
  `cmake --build … --target llama-server` dies with
  `MSB1009: 项目文件不存在 … llama-server.vcxproj`. Tests stay OFF.
* `-DCMAKE_CUDA_FLAGS=-Xcompiler=/Zc:preprocessor` — CUDA 13.5's CCCL hard-errors
  *"MSVC/cl.exe with traditional preprocessor is used"* (`fatal error C1189`) on
  every `.cu` that includes `<cuda/std/…>` without it.

```bat
set "SRC=E:\079\v6.0Alixander\phoenix\outsides\llamacpp"
cmake -S "%SRC%" -B "%SRC%\build-cuda-120" -G "Visual Studio 17 2022" -A x64 ^
  -DGGML_CUDA=ON -DCMAKE_CUDA_ARCHITECTURES=120 -DGGML_NATIVE=OFF ^
  -DLLAMA_CURL=OFF -DLLAMA_BUILD_TESTS=OFF -DLLAMA_BUILD_EXAMPLES=ON ^
  -DCMAKE_CUDA_FLAGS=-Xcompiler=/Zc:preprocessor ^
  -DCMAKE_BUILD_TYPE=Release
cmake --build "%SRC%\build-cuda-120" --config Release --target llama-server -j 12
```

Configure 36 s, build **21 min** wall on 12 jobs, build tree **0.32 GiB**, 0 GPU
seconds. (The production cache's `GGML_CUDA_FORCE_MMQ=ON` is an sm_75 perf switch,
not required for correctness; it was deliberately not mirrored — the sm_120 build
reports `GGML_CUDA_FORCE_MMQ: no`.)

**Assemble the clean dist** (the only thing the generator reads for `bin\cuda120`):

```powershell
$rel  = 'E:\079\v6.0Alixander\phoenix\outsides\llamacpp\build-cuda-120\bin\Release'
$dist = 'E:\079\v6.0Alixander\phoenix\build\tmp\cuda120_dist\bin'
New-Item -ItemType Directory -Force $dist | Out-Null
Copy-Item "$rel\llama-server.exe","$rel\llama.dll","$rel\ggml.dll","$rel\ggml-base.dll","$rel\ggml-cpu.dll","$rel\ggml-cuda.dll" $dist
$cudaBin = 'C:\Program Files\NVIDIA GPU Computing Toolkit\CUDA\v13.5\bin\x64'
Copy-Item "$cudaBin\cudart64_13.dll","$cudaBin\cublas64_13.dll","$cudaBin\cublasLt64_13.dll" $dist
# self-containment check: only the dist dir + system32 on PATH
$env:PATH = "$dist;C:\Windows\system32"; & "$dist\llama-server.exe" --version
```

**Verification (measured, not assumed):**

| check | result |
|---|---|
| `cuobjdump --list-elf …\ggml-cuda.dll` | **71 cubins, all `sm_120`, zero `sm_75`** |
| `cuobjdump --list-ptx …\ggml-cuda.dll` | 71 `sm_120` PTX files |
| `cuobjdump --list-elf …\llama-server.exe` | "does not contain device code" — the fatbin is in `ggml-cuda.dll`, so **the exe is not the file to check** (§1.5's command was corrected) |
| `llama-server --version` | `version: 4753 (733dd8df)`, MSVC 19.44.35229.0, `system_info … CUDA : ARCHS = 1200` |
| `bin\cuda120\llama-server.exe` | 3,100,672 B, sha256 `d8e0e58923c494b11d2ab3fa507ee19d7a9fb15458eb9e02613b98bec024c1e8` |
| `bin\cuda120\ggml-cuda.dll` | 106,320,896 B, sha256 `0dd1c4a64635b8a1dde96baa59780a947af4186212e49e6a6ae40e4326ffc0c9` |
| `build\tmp\cuda120_dist\bin` | 9 files, 666,531,152 B (635.65 MiB) |

The dist was re-run with `PATH` reduced to its own directory + `system32`: `--version`
and `--list-devices` both work, i.e. the copy is self-contained.

**1660 SUPER (sm_75) behaviour — measured, and it is the clean-error branch.** On this
box the binary starts, enumerates the card (`--version`, `--list-devices` →
`compute capability 7.5`, `CUDA : ARCHS = 1200`), loads a 1.1B GGUF with `-ngl 1`, and
dies at the **first kernel launch**:

```text
ggml_cuda_compute_forward: ADD failed
ggml-cuda.cu:73: CUDA error
CUDA error: no kernel image is available for execution on the device
```

abort `0xC0000409`. There is **no PTX-JIT fallback**: the embedded PTX is
`compute_120`, and PTX JIT only goes forward (PTX ≥ target), so sm_75 can never consume
it. That is the predictable outcome the plan asked for, and it is direct proof the arch
list is 120-only. Production `:8082` was untouched (same PID 38344, `/health`
`{"status":"ok"}`, VRAM back to 5,839 MiB).

**Status: G1 CLOSED.** `build\tmp\cuda120_dist\bin` exists, the generator lists it as
part A (see §3.1: 9 files, 635.7 MiB of the current 3,782 / 1.28 GiB), and a `-Write`
no longer stops on it. What remains is G2 (W5 item sets, part A, +~1 GiB) and G3
(LLaVA weights, part B) — both optional in the generator, so neither blocks `-Write`.

**Fallback if the box driver is 570–579:** route A's CUDA 13.x runtime needs
≈580+. Then rebuild with a CUDA 12.8 toolkit (not installed locally — route B
installs it on the box) or run `-ngl 0` for the day. Do not retry the sm_75
binary, and do not "reinstall the driver" for a `no kernel image`.

---

## 6. Gaps to close before upload / on the box

| # | item | status | why / action |
|---|---|---|---|
| G1 | `bin\cuda120\` (sm_120 `llama-server.exe` + DLL closure + CUDA runtime) | **CLOSED 2026-11-26** | route A built and verified: 71 cubins all `sm_120`, no `sm_75`; the 1660 SUPER gets the clean `no kernel image` error; the generator now lists it present (9 files, 635.65 MiB) |
| G2 | W5 item sets — 600 QA + 600 image + 400 audio + 400 video JSONL + labels (~1 GiB) | open | assembly is ~1 week of local CPU work (compute_plan §2.5); build into `runtime_store\eval\w5\`, then re-run the generator |
| G3 | LLaVA `vision_tower/model.safetensors` + `multi_modal_projector.pt` (~1.47 GiB) | open | only an incomplete shard is local; fetch the official LLaVA-1.5-7B pair (part B) |
| G4 | `bin\phoenix_w4.exe` (isolated A/B sidecar) | optional | `phoenix_main.exe` already carries the image-head build; the dedicated sidecar is `build_parallel.ps1 -Target next -OutExe build\tmp\w4\phoenix_w4.exe` (~22 min, unique name) |
| G5 | Corpora: HMDB51 2.01 GB, FSC 2.07 GB, MUSAN 11.73 GB (+10.32 GB archive) | on the box | **never in the bundle** — external drive; copy/re-download and verify recorded sha256 |
| G6 | Python 3.11 venv + pinned CPU wheels (~4 GiB) | on the box | `py -3.11 -m venv C:\phx\venv`; CPU torch/numpy/scikit-learn/onnxruntime/transformers/soundfile/librosa/scipy; pin into `env.json`; **no GPU torch** |
| G7 | VC++ 2015–2022 x64 runtime | usually present | needed by `poppler.dll`/`python314.dll`; install the redistributable if either fails to load |
| G8 | 8B GGUF (4.58 GiB) | part B | copy part B separately or re-fetch `sha256-667b0c19…` on the box |

G1 is closed and the generator now has **no REQUIRED misses**: a 2026-12-01 dry run
lists only the optional W4 exe, W5 item sets and the two LLaVA files. `-Write` therefore
succeeds today (part A 1.28 GiB, no cap problem) and produces a bundle that is complete
except for those documented optional gaps; `-AllowMissing` is only needed if you insist on
zero optional-missing records.

---

## 7. Landing and verification (mirrors `compute_plan.md` §7 steps 4–12)

```powershell
# 1. copy part A to C:\phx (root mirrors the repo), then part B into C:\phx\models
# 2. fail-closed hash check
cd C:\phx
Get-Content BUNDLE.sha256 | ForEach-Object {
  $h, $p = $_ -split '  ', 2
  if ((Get-FileHash $p -Algorithm SHA256).Hash.ToLower() -ne $h) { throw "SHA MISMATCH: $p" }
}
"BUNDLE.sha256 OK"

# 3. probe (part A tools): tier 8G/12G, cc 12.0, free VRAM stated
pwsh -File tools\hw_probe.ps1 -Out runtime\hw_probe.json
# 4. scheduler contract
python tools\scheduler.py selftest            # 11/11 OK
python tools\scheduler.py plan --tier auto --free auto --at now
# 5. allocation-free GPU preflight
pwsh -File tools\gpu_preflight.ps1 -NeedMB 0 -NGpuLayers 0 -Ctx 2048
# 6. Blackwell gate: start bin\cuda120\llama-server.exe on 8082, then
#    health -> ok, temp-0 "2+2=" -> 4, VRAM ~6 GiB, no "no kernel image"
# 7. W4 sidecar on 5102 (own runtime_store, AI_IMAGE_HEAD_ENABLED=0/1)
# 8. W6: phoenix-rsi\tools\rsi_start.ps1 (gpu_guard=enforce, free>=2048/3072)
# 9. warm ONNX seam (2026-12-01 build): the wrapper starts it, or by hand
pwsh -File tools\start_warm_onnx.ps1                  # -> {"ok":true,"url":"http://127.0.0.1:5118",...}
Invoke-RestMethod http://127.0.0.1:5118/health        # loaded=true, CPUExecutionProvider
#    then /vision/search 50 images: cold build must be <= 5 s (was 49 s one-shot)
```

Record `hw_probe.json`, `vram_tier.json`, the bundle sha and the `env.json` shas
next to the run; `UNKNOWN` tier is CPU-only by contract, never "assume 12 GB".

> **A box that is already deployed does not need a full re-upload.** Use the delta
> pack in §9: it brings an already-extracted base + -Full + supplement tree to the
> same content for ~52 MiB instead of 1.28 GiB.

---

## 8. Generator usage

```powershell
# dry run (default): lists every file, size, sha256, part and gap; writes NOTHING
pwsh -File tools\make_rental_bundle.ps1

# machine-readable form (regenerates the appendices in this doc)
pwsh -File tools\make_rental_bundle.ps1 -AsJson

# produce the bundle (part A only, then part B separately)
pwsh -File tools\make_rental_bundle.ps1 -Write -SkipPartB
pwsh -File tools\make_rental_bundle.ps1 -Write -AllowMissing   # explicit partial

# non-default sm_120 dist location (must contain the exe AND its DLL closure)
pwsh -File tools\make_rental_bundle.ps1 -Write -Cuda120Dir D:\build\cuda120_dist\bin
```

`-Write` copies to `build\tmp\rental_bundle\20261126\`, re-hashes every copied file
and aborts on a mismatch, writes `BUNDLE.sha256` / `BUNDLE.partB.sha256` /
`bundle_manifest.json` / `README_UPLOAD.md`, and refuses to continue if a REQUIRED
item is missing or part A exceeds 2 GiB. It never starts a service, never touches a
database and never runs `compile.bat`.

**REQUIRED items added 2026-12-01** (a `-Write` now stops if any is absent — that is
the point):

| spec | why it is required |
|---|---|
| `phoenix_main.exe` | FA34AE18 carries the warm-ONNX client seam (`onnx_warm_client.hpp`) |
| `tools\start_warm_onnx.ps1`, `tools\stop_warm_onnx.ps1`, `tools\warm_onnx_service.py`, `tools\warm_onnx_encoder.py` | the `:5118` sidecar; without it the exe falls back to one-shot (49 s cold image search) |
| `runtime_store\models\additive_jepa\{vision_encoder,speech_encoder,speech_decoder}\{best.onnx,model.manifest.json}` | the paths `video_model.cpp` / `audio_model.cpp` and the warm starter actually resolve — not `models\onnx\` |
| `build\tmp\gateway_loop.ps1`, `build\tmp\phoenix_ops_auth.ps1`, `build\tmp\supervisor.ps1` | respawn/boot-watchdog wrapper (starts the warm service), signed internal tokens, hardened supervisor |
| `tools\rows_288_window.ps1`, `phoenix-rsi\tools\rsi_window.ps1` | rows bank + the 2 h/day RSI window protocol |

**Excluded on purpose:** `.git`, `runtime_store\auth\`, `.env`, databases with user
rows, `runtime_store\datasets\` (corpora), `phoenix-rsi\runs\`/`dist\`/`package\`,
`build-cuda` (sm_75), the 2.06 GiB llama.cpp source tree, `tools\__pycache__\*.pyc`,
and the additive_jepa training history/checkpoints (the six `best.onnx` +
`model.manifest.json` files are shipped, the 84/125/522 MiB of runs are not).
Records are deduplicated by destination, so a file matched both by an explicit spec
and by a `-Dir` tree appears once in `BUNDLE.sha256`.

---

## 9. Delta update pack (2026-12-01) — bringing an already-deployed box up to date

The owner deployed `phoenix_rental_20261126.7z` (base), `phoenix_rental_20261126_full.7z`
and `phoenix_rental_supplement_20261130.zip` to the rented box. Everything after
2026-11-30 23:14 is missing there. Re-uploading 1.28 GiB of part A is unnecessary;
`build\tmp\build_rental_update.ps1` builds a content-defined delta instead.

### 9.1 How the delta is defined

The builder loads the three shipped `SHA256SUMS`-style lists (233 + 1,605 + 1,596 =
3,416 unique paths) and classifies every candidate destination:

* **NEW** — the path is not in the shipped index → included;
* **CHANGED** — the path is shipped but the bytes differ → included;
* **SAME** — byte-identical → **excluded** (1,625 files, no transfer);
* **policy** — RSI live state, `rsi_config.json`, `config\backups\` → never shipped.

Result: **53 delta files / ~54.6 MB (52.1 MiB)**, 36 NEW + 17 CHANGED, well under
the 200 MiB budget. Nothing is compiled; extracting is a pure file copy.

### 9.2 What is in it

| group | files | what / why |
|---|---:|---|
| binaries | 1 | `phoenix_main.exe` **FA34AE18** (48,383,317 B) — supersedes the shipped BC481D83 and the never-shipped security build 401DC684 |
| models | 4 | mel-CNN speech encoder **7B08B973** (1,753,291 B) + manifest, at the runtime path **and** the flat `models\onnx\` name (replaces ECAADC84) |
| ops | 5 | `build\tmp\{gateway_loop,supervisor,supervisor_watchdog,supervisor_task_ops,phoenix_ops_auth}.ps1` |
| tools | 10 | `start_warm_onnx`, `stop_warm_onnx`, `warm_onnx_service`, `warm_onnx_encoder`, `test_warm_onnx_seam`, `rows_288_window`, `scheduler.py` (**0.85**), the two speech-decoder evolvers, and this doc's generator |
| rsi | 1 | `phoenix-rsi\tools\rsi_window.ps1` — the resumable 2 h/day window runner (48 window-hours over ≥24 sessions) |
| rows | 1 | `build\tmp\rows_288_20261201\analyse_288.py` (the rows bank analyser) |
| config | 2 | `config\phoenix.json` (rental revision regenerated) + `config\research\w5_production_armed.json`: the former rotates `auth.jwtSecret`, sets `auth.acceptLocalToken=false`, `auth.proxyRequireAuth=true`, `auth.internalTokenTtlSec=120`: rotated `auth.jwtSecret`, `auth.acceptLocalToken=false`, `auth.proxyRequireAuth=true`, `auth.internalTokenTtlSec=120`; all 58 rental overrides kept, `io.readiness` unchanged. The latter is the window-5 production-armed arm file, restored after the local-flag rehearsal. |
| doc | 13 | the new/changed v10.1 reports (deploy, maintenance prep, speech deploy, encoder/decoder v3, rental window protocol, rows-288 prereg + results, memetics freeze, stability S2 authfix) |
| ui | 16 | the 2026-11-30 dashboard bundle (the base still ships the 2026-11-26 UI) |

**Staged on the box by copy, not transferred** (`install_update.ps1 -Phase Post`,
hash-verified against the shipped bytes): `vision_encoder\best.onnx`
(54,612,965 B, sha `18e31191…`, already present as
`models\onnx\vision_encoder_128d.onnx`) and `speech_decoder\best.onnx`
(15,012,860 B, sha `a5e68435…`, unchanged). That is ~70 MB less transfer and no new
bytes on disk.

**Verified already current, therefore NOT re-shipped:** `tools\warm_onnx_client.py`,
the RSI supervisor core (`rsi_common.ps1`, `rsi_supervisor.ps1`), the RSI frozen
fixtures, and every eval manifest / held-out set under `eval\`.

### 9.3 Install order

```bat
7z x rental_update_20261201.zip -o"%TEMP%\phx_update" -y
cd /d "%TEMP%\phx_update"
powershell -ExecutionPolicy Bypass -File install_update.ps1 -Phase Pre -Root C:\phx
robocopy "%TEMP%\phx_update" "C:\phx" /E /COPY:DAT /R:1 /W:1 /NFL /NDL
cd /d C:\phx
powershell -ExecutionPolicy Bypass -File install_update.ps1 -Phase Post
update_restart.cmd
```

* `-Phase Pre` backfills `backup_update_20261201\` (exe, `config\phoenix.json`, both
  speech encoders) with a sha256 manifest, and preserves the base archive's root
  `SHA256SUMS.txt` as `SHA256SUMS.base_20261126.txt` before the pack's own list lands.
* `-Phase Post` verifies **every pack file against `SHA256SUMS.txt`** (fail closed),
  requires the on-disk exe to be FA34AE18, then stages the two unchanged model
  directories by copy.
* `update_restart.cmd` performs **one component-tree restart**: `stop.bat`, then
  `tools\start_warm_onnx.ps1 -Quiet -EmitEnv` (exports `AI_WARM_ONNX=1` /
  `AI_WARM_ONNX_URL` into the console), then `start.bat -Stack` so the gateway child
  inherits the warm-service variables, then `verify_update.ps1`.

**The restart is mandatory and exactly one is enough.** A new `phoenix_main.exe`, the
`:5118` sidecar and the mel-CNN encoder are all loaded once, at process start; a
running gateway keeps the old image, the old encoder and no warm service. `:8083` /
llama does **not** need a restart (the exe and model are unchanged there).

### 9.4 Acceptance (`verify_update.ps1` on the box)

1. every file in `SHA256SUMS.txt` matches; 2. on-disk `phoenix_main.exe` = FA34AE18;
3. `:5096/api/health` 200; 4. `:5081/` 200; 5. no-auth `POST :5081/api/chat` → **401**;
6. `:5118/health` `ok`, `loaded=true`, `CPUExecutionProvider`; 7. image path —
50 sequential warm encodes **≤ 5000 ms** and concept dim **128** (the measured cost
of the 50-image cold index build); 8. audio path — mel-CNN encode, concept dim
**128**; 9. `/api/system/status` with a signed internal token exposes
`rowsNotRouted`, `rowsDroppedOnFallback`, `rowsDiversityShortfall`, `budgetDropped`;
10. the **running** process image is FA34AE18 (proves the restart happened).

`SKIP` (never PASS) is used where the box lacks something the script cannot install:
the warm service needs `python` + numpy + onnxruntime. With it down the gateway keeps
the one-shot ONNX path — correct, but 49 s cold image search instead of ~2 s.

### 9.5 Current pack identity (2026-12-01)

| item | value |
|---|---|
| zip | `build\tmp\rental_update_20261201.zip` — **60 files** (53 delta + 7 pack helpers), ~18.4 MB (17.6 MiB) compressed, ~52.1 MiB uncompressed |
| sha256 | in `rental_update_20261201.zip.sha256` beside the zip — a zip's hash depends on its own build timestamp, so the authoritative value lives in that sidecar, not in this doc |
| staging tree | `build\tmp\rental_update_20261201\` (= the `C:\phx` layout) |
| per-file truth | `UPDATE_MANIFEST.json` (inside the pack) and `build\tmp\rental_update_20261201.report.json` |
| shipped hash list | `SHA256SUMS.txt` at the pack root (58 entries) + a copy at `docs\update_20261201\SHA256SUMS.txt` |
| install / verify | `install_update.ps1` (`-Phase Pre|Post|Status`), `update_restart.cmd`, `verify_update.ps1` |

Verified on the build box before hand-off: `7z t` clean; a fresh extraction matched
**58/58** entries of `SHA256SUMS.txt`; `install_update.ps1 -Phase Pre/Post` ran on a
simulated box tree (backups written, 57/57 hashes, vision/speech-decoder staged by copy,
mel-CNN verified in place); `verify_update.ps1` returned **10 PASS / 1 SKIP / 0 FAIL**
against the live 2026-12-01 stack (50 warm encodes 2,419 ms, audio 128-d, rows counters
present, proxy no-auth 401).

### 9.6 Rebuilding the delta later

```powershell
# inventory only (no writes) -- prints the delta, the coverage table and the totals
powershell -File build\tmp\build_rental_update.ps1 -DryRun

# regenerate the rental config delta from the current repo config first (it prints
# exactly which auth/readiness keys moved), then build the pack + zip + sidecar sha
python build\tmp\make_update_rental_config.py
powershell -File build\tmp\build_rental_update.ps1
```

Outputs: `build\tmp\rental_update_20261201\` (staging tree = `C:\phx` layout),
`build\tmp\rental_update_20261201.zip` (+ `.sha256`),
`build\tmp\rental_update_20261201.report.md` / `.report.json`. The builder refuses to
write when a REQUIRED source is missing or the pack exceeds 200 MiB.

---

## Appendix A — part A sha256 list (2026-11-26 snapshot, 156 files)

> Historical snapshot: this is the list the 2026-11-26 generator produced. The current
> list comes from `pwsh -File tools\make_rental_bundle.ps1 -AsJson` (or `-Write` →
> `BUNDLE.sha256`); §1/§3.1 carry the current totals.

Format: `sha256  bundle-relative/path` (identical to `BUNDLE.sha256`).

```text
db5a1d5a0ed0ef126e005fc7449d3584353aaeb8739a18d716fe74be1254a3da  bin/cuda120/cublas64_13.dll
ca478e1ea932f883ef4fc284f8f33d910079df4e77f9a2ec38d9b4387795f96f  bin/cuda120/cublasLt64_13.dll
16ab35d8150b6105b7e49da264d360db4ece090157ad48d226c1dc7254136008  bin/cuda120/cudart64_13.dll
e5ca5858dec52bafad8edb74bb08d36e33726433b37e6eec0961a2fc45109b61  bin/cuda120/ggml-base.dll
a9a3c6d399458d67cec706bc432ff052a96d60a6a2eae8766083a40b9686aca3  bin/cuda120/ggml-cpu.dll
0dd1c4a64635b8a1dde96baa59780a947af4186212e49e6a6ae40e4326ffc0c9  bin/cuda120/ggml-cuda.dll
8e17ed08a431be406315ad9e71198317ec50ba34991c2ae2acf97a9363ea13a8  bin/cuda120/ggml.dll
d8e0e58923c494b11d2ab3fa507ee19d7a9fb15458eb9e02613b98bec024c1e8  bin/cuda120/llama-server.exe
296440978fd8dba0971704b6f515088788ac44591e7d3410cb738c32ab16d3c0  bin/cuda120/llama.dll
19c5dc4f2227bbaf16ba65fefbefbdafa7a6e7fdc892a4b7c2b48a1bf2366a66  bin/llama-server-units2.exe
bde5eda473a7f985ad4fd446a7f6c067cc0070630c2f45369100f39291e271d3  bin/llama-server.exe
2d6c526a13fdaa2948893695958878a8dec119a497d13591f392b39266bf3b99  cairo.dll
c2e0e0c3746cd0adea79cd97ca45d5ae0a4b1cf4ee13d638606d93541964d71c  charset.dll
c5b7ae882d5219012260b2eeedec2a9435baa9138c27fafa173d77dfef3e33fd  config/edge_devices.example.json
ee754515dcd58ec4c3d3ea705c8096ed15814a63222b226db88bf222a3479cc3  config/model_deployment.json
10d52e96c4757ae423fb149062d41bdf0136d0204c23f87b7e26b4348629d7a1  config/phoenix.example.json
87ac0592a0e3b88fe517a6a22cdb6de8cf8c8c38d514d2b33bc4bf05a06c3d5b  config/phoenix.json
0c8d7e40b4512d86969e2003a7d8bede601cfb9bc0a2d2472056a08a769769d5  deflate.dll
c712bfffcda44da1d6ad17931682b554ede76eaab6d5dbe5f5dbdbcfaa1a7230  doc/v10.1/compute_plan.md
c21b46e6a03fda401718a910d27be37c5ac6836e16d660958dda852faf26228a  doc/v10.1/memory_and_scheduler.md
61c6a66268a364e10a5b7bc1ff83750e1eb53244ed0d0107dc2200f35d94a3df  eval/audio_env/eval_manifest_v1.json
d4fe62daf0c30cd4cd9332fd1282b84969e559c499af4a9080a0a77390f9fd58  eval/audio_env/eval_manifest.json
6d2ff95206a56cbd7ffc2454f2c8aef304681689108efb81673f65642fc17fb3  eval/audio_env/gate_clips/music_00.wav
5bc83116d326adb74579d45b90c27de0123a403e62c70f1a7c3a05f4bf5008fd  eval/audio_env/gate_clips/music_01.wav
c7dccbcfcb87b38ba9be1d8c82241d37f200f63296db9b581a40649fa1fbd487  eval/audio_env/gate_clips/music_02.wav
c9f2d0fb17a7aad0369599f4314c504ee3694c813966eb52e17deac32a63b6d4  eval/audio_env/gate_clips/music_03.wav
8d0f14beffdc9381879248ace6612fa37d1a290e58b5ac348da0eb6828236bd7  eval/audio_env/gate_clips/music_04.wav
beddc2bbe8ed60abec30774e0ddea03db66b83ed012ee3973d0ed595a196cc08  eval/audio_env/gate_clips/music_05.wav
2f38def796fe60d42251a6c42cfb32d2adb9e074bee96b086d3eab794ef8b0db  eval/audio_env/gate_clips/music_06.wav
eac1d4694d5b4dfd1a6d4f653550d2143a9e26199ab195fd236e374b140e778b  eval/audio_env/gate_clips/music_07.wav
785b2f8ea1a29680ca4db12a43890a5547631098d61e83caba282f46897df310  eval/audio_env/gate_clips/music_08.wav
2ad22ba074fa81d3e1fd9c2a39713d4679bf16b963d92c54a78fb502fb2d0d13  eval/audio_env/gate_clips/music_09.wav
1d531610fdb33c84d9a7eb3a96122f6d7876a2063badb40504bb092c1f347993  eval/audio_env/gate_clips/music_10.wav
a00b3159828e51e7acd8f67ffbf50ec7c7395019a6bc9432e00b45d0ee9990af  eval/audio_env/gate_clips/music_11.wav
3b1cdda9af33357c48d857cb01942d55d61848c287669af66bd8b29efc303f4d  eval/audio_env/gate_clips/music_12.wav
18bf345aa78f27eeecaf7eefda595c8386a7bd11679f9e9c0587eb96f62495ca  eval/audio_env/gate_clips/music_13.wav
07866ba172dcf0bc5512f265fc4d9328acfb50e90e97fab529c594e9f05eaef8  eval/audio_env/gate_clips/music_14.wav
07e2b1b13e39a5be6231516248f72107f53d3e3d1c32bb10a5b3b42ee26d49c4  eval/audio_env/gate_clips/music_15.wav
f91ede8368f2ccac79497ed6c8f7fc7becc80cbf5e5fb3f7fe29a3f3651842fd  eval/audio_env/gate_clips/noise_00.wav
717a1a8eadee30f39831f2a666a36464a90887cc1b8fefff1892f6b99a0b31cc  eval/audio_env/gate_clips/noise_01.wav
9c71bd8720ff0d1d32deb2c8e082830f35111bb09d8e79153edabb92f1030ec1  eval/audio_env/gate_clips/noise_02.wav
2bb24c3fa37dd3c0f5196ca193e71291bf4f710f24748fd59b8127a436b0bbf7  eval/audio_env/gate_clips/noise_03.wav
f89d078df22129f94e5313d16ddfd8c66fdbcf3252bf551c2daebaff5be8eceb  eval/audio_env/gate_clips/noise_04.wav
08351816a315033385889b06bf77d3cbda24d0ec19fa3189b69edc32b2a1994f  eval/audio_env/gate_clips/noise_05.wav
3b74ae9197bfbaa6876c5f6c06ffdcd14f0ba5034fd70c40bdc78a0042b85063  eval/audio_env/gate_clips/noise_06.wav
bb27d2f7f01524539c7fcfad482e62613874fc27cb49c2ddb4a1e7b888bcaecd  eval/audio_env/gate_clips/noise_07.wav
0b0c0d2e56fd00d7122149dc6cb8ea01d48b27e661f8442d5ea97ffcda4db22d  eval/image_head/features_audio_fsc.held.npz
9a80f576e2ebcac1f448903ed3ef56724d74bd616152b1e1d6e62b8979908cb7  eval/image_head/features_image.held.npz
304e382ee3151bbe779812f63b3eb133e2e1af0cc2189a4028851eca9b8a8636  eval/summary/eval_cases.json
1584b6a0c0a3ec42bb2bb5b4cc2063b3d3494cc914134a79a5a3ff7f469ede60  eval/unit_rows/items.json
f7ed3ce8cc3f77bb1d5a21299dea07ed85cd31fdafa27bb824516f0e966b2f7e  expat.dll
6c9df8a5292411d821899eb3e49cd4536bdc6220a1f5aecfabd8827302b295fc  fontconfig-1.dll
f42d192e05c28da970a896af67f3521cf545c78a455c138241524b2b6df6305b  freetype.dll
772ed247d3d4a6d5625b737dfd1c1d238f74d1c48e560b2d551edfe734a34a1d  iconv.dll
7947537302ab2a17fc34a1032d647e28c05e80c038436c0cc698e49aab7c3f35  jpeg8.dll
1b528c598d71f7f798a576a81c8fcca917f4bab27c4fcfe2514dbc934a72c07e  lcms2.dll
20a1654f3a98463e72bb7a1ddd202848d6c2329dfbf1486305267c35e576a686  Lerc.dll
5cb355ce2f50dceefd4caae61d3cac6e3c029c45cdbb8278a20931491a4601f8  libcrypto-3-x64.dll
b731bbdce8a015517085756e9a11d681e978fedee96fc34063cde56cfdb2ad6e  libcurl.dll
f7ed3ce8cc3f77bb1d5a21299dea07ed85cd31fdafa27bb824516f0e966b2f7e  libexpat.dll
278f1101f2371c58b6b412a3206718e22343940a5164aceb4fb75f2bf3b38ed4  libgcc_s_seh-1.dll
4826969d1704c8a07764f1772d12b00f7dfcc70f992e43248b04c69f0bd02513  liblzma.dll
80f2b5012a9c209bec618ced691403dc3892b6e51e17b4d82dcd6abec528c1bd  libpng16.dll
1563642bed85fcb68fdcf3c8d2c23c742e95aa5dbb11234b2ba5d7a634775327  libssh2.dll
3529d11c422b2aaf0bbad7221bf62ba7b5a39f854e89a015bb58b6b55a677da1  libstdc++-6.dll
57ad7d27c81d140cfe9b16a6b1e75ce7fa360d613add138dcdc8a61ba0872459  libtiff.dll
f6ad1378f098c1229be8e44bf22a9cc76c06a5d1630290d9be43f203430894cb  libwinpthread-1.dll
ca228f0f33b8296d6650b4694bb38ba9ea8796c523b6b5e0682fcc05a5edab0a  libzstd.dll
de82ff5a72fa58b8bdd0da9a74479bd02ed0b5c31081345a3a37ec9cae273e07  models/audio_env/env_decomposer.v2.f32
1c09bd13815eb7520da6884d9498905e321ae4e31cf233924cddf14f6777265b  models/audio_env/env_decomposer.v2.json
1d0e4155fac2d05c6125af84bd6b5c949b57a54f9dfdc66453cd92d169412afe  models/audio_env/env_decomposer.v2.npz
5f2b123f14aaa44c96c75b70cb70e1e02e9a002d21fcda1bb0e167ad00aec103  models/io_head/adapter_space_head_mlp1024_ce_d0.2.contract.json
8a285238fd5040458255a46873731201b52584b2a23acaab4bb1cdb45bc6c3d9  models/io_head/adapter_space_head_mlp1024_ce_d0.2.npz
e40f474640435cc08892050762c4ae8122a21fa13ab507050649ba37bb6bc44a  models/io_head/head_cosface_linear128_aug.contract.json
d12a7cd468a7a8e8f57395fbd6039dd8c0a459f8f7ed8d391fc4bd8bae4564d2  models/io_head/head_cosface_linear128_aug.f32
5a45171b40edde80b6c2839165c9ca29077913a7443d8357401c17e4d8c2557f  models/io_head/head_cosface_linear128_aug.npz
ae9d5677bf3a1733d00305f5c921492f572d9e9a05e3876e2cd898356810564c  models/io_head/head_cosface_linear128.contract.json
ff8cb220f5cc3ede74d545e4b04454fb3acfac7c1f5db6f6356bd94aec774038  models/io_head/head_cosface_linear128.f32
9d2ba7d1f83fa0c3f2f1af6999e02d63c8ee24b3ad0b6dde7586630b749b5df6  models/io_head/head_cosface_linear128.npz
c2899edbc1b57f23369e86ca4783d810ceaaa939ba752089a40fc15939ba1e65  models/io_head/head_mlp1024_ce_d0.2_aug.contract.json
bb8fa63e16b457903c6676c1d2e328fa007d294cc437c12936fa749c69b46593  models/io_head/head_mlp1024_ce_d0.2_aug.npz
aefa0d0ef9244db4fcda36f665c2173ba095f9732ea6559c4edcaadb57ca5fbc  models/io_head/head_mlp1024_ce_d0.2_b512.contract.json
cb111792f2a423f8476d5a4f97e5cbec8c117b5195867984ff55861722c1094a  models/io_head/head_mlp1024_ce_d0.2_b512.npz
d1ded9ab04cd13d9aa63f0667e34a2912c7f65a438c87870025e96f74b9009f4  models/io_head/head_mlp1024_ce_d0.2.contract.json
dbed0eb93e74730dc3a051bd1847e926b919bea278d055a41d32db3b56faaf82  models/io_head/head_mlp1024_ce_d0.2.npz
34527275d45ce62fd40a39e4ed12d442881065f30ff9729f1ab7fae3bffe1ef9  models/onnx/audio_command_encoder.onnx
2df1683c83b253392e3290eb6c43e2ffe02a8191c51b307f4fe54520cba174b7  models/onnx/speech_decoder.manifest.json
a5e684355730dd9de3240027e36c2516111841484b71061281b5543fde0fc636  models/onnx/speech_decoder.onnx
5feab6642e44c7aee17634a8eab7b853d09d77bb958286116a3951355d535df7  models/onnx/speech_encoder.manifest.json
ecaadc84d50e811b4713dad6ffad151d386a4801b7ebfb393a7e74e1381695d4  models/onnx/speech_encoder.onnx
18662d402b5af2f10f9f2c3bfc99578f038b9aaec9491d5ecd0554c7dc25b6a4  models/onnx/vision_encoder_128d.manifest.json
18e31191f68d28094a93164e9fa9ea109c564fca9ebeacf7745a131206750f25  models/onnx/vision_encoder_128d.onnx
de0a79ebdf65cb764cf4698e5d1ddb0b87d23b8aa299fbdb6035167c72c4b07b  models/onnx/vision_resnet50_adapter.onnx
dd7b3f0358d7ae08a317a578586eb5c43fcf5234126ebbae0fac8431772cec26  openjp2.dll
bc481d834b8bd40caa4a56db6bee45f4df5569c3c6dbf804ed77b14ac6aa9930  phoenix_main.exe
7ac65602a8c8bc98cc66baff52ae1445b10661b56d334e8883de48e351e8e2b5  phoenix-rsi/build/tmp/rsi/closed_questions.json
3e49aa36f0367ec80b14adf53a6334e86108667c3f58f61e1500b633d0160503  phoenix-rsi/build/tmp/rsi/eval/audio_env_gate.ps1
61a47f970a2f198064e3d60acedc3fbebb0a7a2d64c7a7e2d1e218924c2b20a1  phoenix-rsi/build/tmp/rsi/eval/extraction_dup_gate.ps1
385b744c249ef5ff8341d0cc4b32fa11fd1376439b347432b2bdb7fde9e42223  phoenix-rsi/build/tmp/rsi/eval/gpu_matrix_extract.ps1
1f021c7611b27b9433644861dce242a148dffbdb5baf4562fbaf89d00313342b  phoenix-rsi/build/tmp/rsi/eval/gpu_probe_metadata.ps1
7b550886b28c4ebdbd4e5dbedddefe1d496d3afa6504b5709616097dc2821421  phoenix-rsi/build/tmp/rsi/eval/gpu_prompt_shape_p95.ps1
a519ae95b19fd9341d561625a97153935d6e6dd44170bbede67531654c0b3a03  phoenix-rsi/build/tmp/rsi/eval/gtest_gate.ps1
f89b270f5b53b16898f5376deb742eb5d2463a10885e9d2414aea8592a36a08b  phoenix-rsi/build/tmp/rsi/eval/matrix_delivery.ps1
712f6d649a877c7a7dd20ea67a40267c35af1bbc88787859087b7a3ef4161bcc  phoenix-rsi/build/tmp/rsi/eval/mission_tick_p95.ps1
a94ab36477105699325c1e0a02c3fad0eb49fbeafede9a4fe076dedf5f28a131  phoenix-rsi/build/tmp/rsi/eval/sidecar_p95_ab.ps1
ad59d3abe4bdcde5a4607311b5f917e14d08a03031335eb956362691051a8fbc  phoenix-rsi/build/tmp/rsi/Invoke-RsiStep.ps1
4edd2d50530f1a13a81e47bc613384518aa31a4044ed7f0d60418e522b62359a  phoenix-rsi/build/tmp/rsi/queue.example_children.json
930ac3c33bb6941562ba14c1f913c03ab4ee753655c1fd912343f3fabade4363  phoenix-rsi/build/tmp/rsi/queue.json
88cd0c6d30c79dbab01871b9f54fc1206c1032beaba55b9c79c6958f325b79a7  phoenix-rsi/build/tmp/rsi/README.md
7054eab1ae84aafd50b7bef67a210a8cda51456ee541bb309073850b50036b37  phoenix-rsi/build/tmp/rsi/rsi_common.ps1
fa67e527c6535b394e009ddf330eafb415bc9d898f8306c4f02a2ade8c0c21cb  phoenix-rsi/build/tmp/rsi/rsi_config.json
c52dcbb85d81e714ef5c9e9832ee1dfb0aea117055f18245bddec0edf660d1d0  phoenix-rsi/build/tmp/rsi/rsi_supervisor.ps1
e6dfc5e52d587c923a29e61d4e769ba2eb8c8eafa4e3840a3487ddf6244380cc  phoenix-rsi/build/tmp/rsi/Run-RsiChild.ps1
bf66f4a08490977c0dd5126bce5976862197087c58b5db3a52d6869bf42a1fda  phoenix-rsi/build/tmp/rsi/scripts/constant_eval.ps1
c01903ce06f54d3b5f73615a30f5c628d0598addae09f18dc6b6f19b55f0b6f2  phoenix-rsi/build/tmp/rsi/scripts/drill_eval.ps1
80f940c6d057605f6f40e20125d8bee21212e5baacfa758fbffa599042c0d77c  phoenix-rsi/build/tmp/rsi/scripts/drill_sleep.ps1
1591017529e924949f7d86fcfc2bb8f2854e7ebbb0c74b170713d7ab03fe82f5  phoenix-rsi/build/tmp/rsi/scripts/noop_step.ps1
34a76ff77ea00961a221fa0009f6d94fd07d1c27d87a433f5dfaf855281f0b6a  phoenix-rsi/build/tmp/rsi/scripts/smoke_build.ps1
a5dc8035b785f654da59f3f1930a6f15eb96ce58a3badaa38093055f4c9457fb  phoenix-rsi/build/tmp/rsi/scripts/smoke_eval.ps1
f5d36550022952914b7e3c4909c1684bbb1b1fe4235096048b3547c9f84d15af  phoenix-rsi/build/tmp/rsi/scripts/smoke_test.ps1
5430ce65a2f852cea4d81ed35ae211612649202b86e92556bbf4d58f5e11d542  phoenix-rsi/build/tmp/rsi/soak48.json
18dbc64bc17b74206a872da4268c7a0ae2334914f8585d59cf9a4d53cb7e8919  phoenix-rsi/build/tmp/rsi/spawn_children.ps1
95cadcc20e6e4287dfb4c992eec28c6bb5feb52e973f282ec18b6b37b3f43b3b  phoenix-rsi/build/tmp/rsi/verifier_manifest.json
950aa3bf46c238042c9f3a4bf30b0e3c452eae94907b859a47e32f650f7c7884  phoenix-rsi/doc/v10.1/rsi_supervisor.md
6cd85c49ea24046c5f2fb80ce06c9ebf387136c0d3d2137cf2568de2dd8bf211  phoenix-rsi/tools/rsi_ledger.ps1
a065d149aee2d981d7f38490832c13d255049d51f7c26e95333a5f9e34a0de02  phoenix-rsi/tools/rsi_package.ps1
f7f885e64b7155f1a77a0576163c0ad6646505364b8f9c428458ce3829b2a625  phoenix-rsi/tools/rsi_propose.ps1
a75f4b08675cf6687ac21224355807a13dc3726dfd520075a575fc4961073398  phoenix-rsi/tools/rsi_register_task.ps1
6019df7f1f41e0b03333832d08200d4a28a4e86ec178e722d25c5d5a0cb2a311  phoenix-rsi/tools/rsi_register_watchdog.ps1
b904087fc1b2f604d5db13596dce3632120ce7f843b490d6ca3ffc4cac0da6cb  phoenix-rsi/tools/rsi_replay.ps1
e27530bc531f6c1a9e49629834dcd88e66471e0188a17b4a4c06b2cc0ee2cadc  phoenix-rsi/tools/rsi_start.ps1
97072d79a9228b87915103c3b1bdc15801db3fb9b5c271882b47438a30189d3b  phoenix-rsi/tools/rsi_status.ps1
858011fc48804b141632e0104773e6ab43777ec1cc243b3e543b54d6cd742858  phoenix-rsi/tools/rsi_stop.ps1
bfe94dfbc9049829431c64b841e172d725a134c12006e06e60856353fba6bf9f  phoenix-rsi/tools/rsi_watchdog.ps1
242021042d4f09fba57133beaa9080fdd3d35a84af58c4ac1188442d52bb9249  pixman-1-0.dll
4c37d17178ce7b21da95aa36b8a92504ce477bce66ceeae905744bee87177f3c  poppler-cpp.dll
feec989cf6f6c18848e36c2c92e6344cd1a8cbf38df7a22fafe6f83896bbf62e  poppler-glib.dll
a94e2d23c1b6d67417b8fc7dc8585b33d0d2ab9538417452f796a857c8f21af5  poppler.dll
be1017ca4ca8ff837efbb343d5c8f739bd67bd1c43fb41068a539b19357c0213  python3.dll
1ac15e2224581fc678bbd17728b9aa538d47b891b72c76499ef07e54cd74f151  python314.dll
5eb03e8db74cb8989166be6a02eee6422994b4f1019b2fb11cb653881491e91c  src/vram_tier.cu
57ad7d27c81d140cfe9b16a6b1e75ce7fa360d613add138dcdc8a61ba0872459  tiff.dll
a63e9992ad052671a34087b45719dea9a842928386b3807b9834532ed82074bf  tools/gpu_preflight.ps1
4488bef18943215f35c5ce3404e8b73c107341579f1b913ab6eb092a363ea504  tools/hw_probe.ps1
3f0d91414d91cdd7e22f78f28cd3e5d9df9e6ca0b50f8d7365ea5dfe8e603c36  tools/make_rental_bundle.ps1
8218733f58eef45688cd976c8984d044e316b84c5e268b739f529edfcb83ebba  tools/memetic_propagation_eval.py
fdf0d79e988217b4da7cc8a7339f276b3bb77785ac5b89b50cd40573628afe80  tools/memetic_propagation_extract.py
9044ec01c33bc215d2f85b782d715340d479de4323fd881f787c2ea0cf14fdee  tools/memetic_propagation_features.py
73c5bc22c9fb503a776dee47a108a57e5fa47937951858a89cb84c806a81a600  tools/memetic_propagation_gen.py
d2899ef931982c35071ee3b193229ce1ca6ce0b1b88e23d13a3e2bb465a8d9cb  tools/phx_disk_guard.bat
4b987569c5c3127f4c1c709c04c8e1eb4629489537056ee4f423033328240352  tools/sampler.py
0e00d04e09f2bb7ddfcbb31839725d61e017669398a40d81ad7ed35857ab2689  tools/scheduler.py
2ada1b0cc4746fe0a118d51de5a42345906866214e1e016ab486bb512f5622f3  tools/tier_matrix.py
6db0e295562fccb5a01efc95835d089c524816545329d2d5164554b46fa06c46  tools/vram_tier.exe
7d86de8659d728d0cc22615ea37248ca83b24af64a9fc19ecc4548105308ee0a  zlib.dll
ca228f0f33b8296d6650b4694bb38ba9ea8796c523b6b5e0682fcc05a5edab0a  zstd.dll
```

## Appendix B — part B sha256 list (2026-11-26 snapshot, 3 files)

Format: `sha256  bundle-relative/path` (identical to `BUNDLE.partB.sha256`).

```text
667b0c1932bc6ffc593ed1d03f895bf2dc8dc6df21db3042284a6f4416b06a29  models/Llama-3.1-8B-Instruct-Q4_K_M.gguf
3a2ec1c2a78cb29d901e29bbf5162dcd03381e13803d2cbdcff838d4d08142eb  models/sidecar/granite-3.1-1b-a400m-instruct-Q4_K_M.gguf
9fecc3b3cd76bba89d504f29b616eedf7da85b96540e490ca5824d3f7d2776a0  models/sidecar/tinyllama-1.1b-chat-v1.0.Q4_K_M.gguf
```
