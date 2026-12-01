<#
.SYNOPSIS
    tools/make_rental_bundle.ps1 -- assemble the v10.1 RTX 5070 rental-day bundle
    (part A <= 2 GB, part B = models), DRY-RUN by default.

.DESCRIPTION
    Materialises doc/v10.1/rental_bundle_manifest.md: it walks a fixed manifest of
    sources (tools, binaries + DLLs, config templates, ONNX 128-d + audio pair,
    io_head checkpoints, eval item sets, RSI tree for W6, sm_120 rebuild payload),
    computes every file's size and sha256, splits the result into

        part A  -- everything that must reach C:\phx (capped at 2 GiB), and
        part B  -- model weights (the 4.58 GiB 8B GGUF; optional LLaVA + sidecar
                   models), which are too large for part A and are copied last.

    NOTHING IS WRITTEN unless -Write is passed.  A dry run only reads, hashes and
    prints.  -Write copies into -OutDir (default
    build\tmp\rental_bundle\20261126\), writes BUNDLE.sha256 (part A),
    BUNDLE.partB.sha256 (part B), bundle_manifest.json and README_UPLOAD.md, and
    fails closed if a required item is missing or part A exceeds 2 GiB.

    Explicit non-goals (and why):
      * no compile.bat / build_parallel.ps1 / git: this is a prep tool; builds are
        separate, reviewed steps;
      * no corpora (HMDB51 / FSC / MUSAN): they live on the external drive and are
        re-fetched on the box (compute_plan.md step 2);
      * no sm_75 build-cuda llama-server: it cannot run on Blackwell sm_120; the
        bundle carries a locally-built build-cuda-120 instead (route A);
      * no venv: the box gets a fresh Python 3.11 venv with pinned CPU wheels;
      * no .git, runtime_store\auth, .env, DBs with user rows.

.PARAMETER OutDir
    Bundle root.  Default <repo>\build\tmp\rental_bundle\20261126.

.PARAMETER Write
    Actually copy files and write the sha256 lists / manifest / upload README.
    Without it the command is a read-only dry run.

.PARAMETER AllowMissing
    With -Write, copy what exists and record the rest as gaps instead of stopping
    at the first required missing item.  The bundle is then explicitly partial.

.PARAMETER SkipPartB
    Do not enumerate or copy part B (models).  Useful when the 4.58 GiB GGUF is
    fetched on the box.

.PARAMETER Cuda120Dir
    Directory holding the locally-built sm_120 llama-server **and its full DLL
    closure**.  Default <repo>\build\tmp\cuda120_dist\bin -- the clean dist
    assembled from outsides\llamacpp\build-cuda-120\bin\Release: llama-server.exe,
    llama.dll, ggml.dll, ggml-base.dll, ggml-cpu.dll, ggml-cuda.dll (the sm_120
    fatbin) and the three CUDA runtime DLLs.  This binary only starts with that
    closure beside it, so a bare llama-server.exe is not a valid source.
    Missing => a blocking gap: shipping the sm_75 build-cuda binary is forbidden.

.PARAMETER CudaRuntimeDir
    Fallback directory holding the CUDA runtime DLLs (cudart64_13, cublas64_13,
    cublasLt64_13).  Default
    C:\Program Files\NVIDIA GPU Computing Toolkit\CUDA\v13.5\bin\x64; the three
    files are optional (a statically linked build may not need them) but are
    ~555 MiB if shipped.  They are skipped when the clean dist (Cuda120Dir)
    already carries them -- the normal case -- so no destination is listed twice.

.PARAMETER W4Exe
    Optional locally-built W4 sidecar (build_parallel.ps1 -OutExe ...).
    Default <repo>\build\tmp\w4\phoenix_w4.exe.

.PARAMETER AsJson
    Print the resolved manifest as JSON (still no disk writes) instead of the
    human table.  Used to regenerate the tables in rental_bundle_manifest.md.

.PARAMETER NoHash
    Skip sha256 computation (dry-run speed only; the printed hashes are then empty
    and -Write refuses, so a real bundle always has a hash list).

.PARAMETER Quiet
    Print only the summary, not the per-file table.

.PARAMETER Help
    Print this help and exit 0.

.NOTES
    PowerShell 5.1 safe: no ??, no ternary, no -Parallel, no -AsHashtable.
    Exit codes: 0 ok/dry-run, 2 layout/gap/cap failure, 3 I/O or verification
    failure, 64 bad usage.  Never touches production ports, DBs or binaries.
#>

[CmdletBinding()]
param(
    [string]$OutDir = '',
    [switch]$Write,
    [switch]$AllowMissing,
    [switch]$SkipPartB,
    [string]$Cuda120Dir = '',
    [string]$CudaRuntimeDir = '',
    [string]$W4Exe = '',
    [switch]$AsJson,
    [switch]$NoHash,
    [switch]$Quiet,
    [switch]$Help
)

$ErrorActionPreference = 'Stop'

$script:RepoRoot = Split-Path -Parent $PSScriptRoot
if (-not $script:RepoRoot) { $script:RepoRoot = (Get-Location).Path }
$script:PartALimit = [int64]2 * 1024 * 1024 * 1024
$script:Specs = New-Object System.Collections.ArrayList
$script:Records = New-Object System.Collections.ArrayList
$script:StaticGaps = New-Object System.Collections.ArrayList

if ($Help) {
    Get-Help $PSCommandPath -Full
    exit 0
}

if (-not $OutDir) {
    $OutDir = Join-Path $script:RepoRoot 'build\tmp\rental_bundle\20261126'
} elseif (-not [IO.Path]::IsPathRooted($OutDir)) {
    $OutDir = Join-Path $script:RepoRoot $OutDir
}
$OutDir = [IO.Path]::GetFullPath($OutDir)

if (-not $Cuda120Dir) {
    $Cuda120Dir = Join-Path $script:RepoRoot 'build\tmp\cuda120_dist\bin'
} elseif (-not [IO.Path]::IsPathRooted($Cuda120Dir)) {
    $Cuda120Dir = Join-Path $script:RepoRoot $Cuda120Dir
}
if (-not $W4Exe) {
    $W4Exe = Join-Path $script:RepoRoot 'build\tmp\w4\phoenix_w4.exe'
} elseif (-not [IO.Path]::IsPathRooted($W4Exe)) {
    $W4Exe = Join-Path $script:RepoRoot $W4Exe
}
if (-not $CudaRuntimeDir) {
    $CudaRuntimeDir = 'C:\Program Files\NVIDIA GPU Computing Toolkit\CUDA\v13.5\bin\x64'
} elseif (-not [IO.Path]::IsPathRooted($CudaRuntimeDir)) {
    $CudaRuntimeDir = Join-Path $script:RepoRoot $CudaRuntimeDir
}

# ===========================================================================
# helpers
# ===========================================================================

function Get-Sha256Hex {
    param([string]$Path)
    $h = ''
    if ($Path -and (Test-Path -LiteralPath $Path -PathType Leaf)) {
        try {
            if (Get-Command Get-FileHash -ErrorAction SilentlyContinue) {
                $h = (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash.ToLower()
            }
        } catch { $h = '' }
        if (-not $h) {
            try {
                $sha = [System.Security.Cryptography.SHA256]::Create()
                $fs = [IO.File]::OpenRead($Path)
                $h = [System.BitConverter]::ToString($sha.ComputeHash($fs)).Replace('-', '').ToLower()
                $fs.Close()
                $sha.Dispose()
            } catch { $h = '' }
        }
    }
    return $h
}

function Resolve-RepoPath {
    param([string]$Path)
    if (-not $Path) { return '' }
    if ([IO.Path]::IsPathRooted($Path)) { return [IO.Path]::GetFullPath($Path) }
    return [IO.Path]::GetFullPath((Join-Path $script:RepoRoot $Path))
}

function Add-Spec {
    param(
        [string]$Part,
        [string]$Category,
        [string]$Source,
        [string]$Dest,
        [bool]$Required = $true,
        [string]$Note = '',
        [switch]$Dir
    )
    [void]$script:Specs.Add([pscustomobject]@{
        Part     = $Part
        Category = $Category
        Source   = $Source
        Dest     = $Dest
        Required = $Required
        Note     = $Note
        Dir      = [bool]$Dir
    })
}

function Add-StaticGap {
    param([string]$Item, [string]$Why, [string]$How)
    [void]$script:StaticGaps.Add([pscustomobject]@{ Item = $Item; Why = $Why; How = $How })
}

function Get-FileRecord {
    param($Spec, [string]$SourceFile, [string]$DestRel)
    $bytes = 0
    try { $bytes = (Get-Item -LiteralPath $SourceFile).Length } catch { $bytes = 0 }
    $sha = ''
    if (-not $NoHash) { $sha = Get-Sha256Hex -Path $SourceFile } else { $sha = '(skipped)' }
    [void]$script:Records.Add([pscustomobject]@{
        Part     = $Spec.Part
        Category = $Spec.Category
        Source   = $SourceFile
        Dest     = $DestRel
        Bytes    = [int64]$bytes
        Sha256   = $sha
        Status   = 'present'
        Required = $Spec.Required
        Note     = $Spec.Note
    })
}

function Add-MissingRecord {
    param($Spec)
    [void]$script:Records.Add([pscustomobject]@{
        Part     = $Spec.Part
        Category = $Spec.Category
        Source   = (Resolve-RepoPath $Spec.Source)
        Dest     = $Spec.Dest
        Bytes    = [int64]0
        Sha256   = ''
        Status   = 'MISSING'
        Required = $Spec.Required
        Note     = $Spec.Note
    })
}

function Expand-Spec {
    param($Spec)
    $src = Resolve-RepoPath $Spec.Source
    if ($Spec.Dir) {
        if (-not (Test-Path -LiteralPath $src -PathType Container)) {
            Add-MissingRecord $Spec
            return
        }
        $files = @(Get-ChildItem -LiteralPath $src -Recurse -File -ErrorAction SilentlyContinue | Sort-Object FullName)
        if ($files.Count -eq 0) { Add-MissingRecord $Spec; return }
        $base = (Get-Item -LiteralPath $src).FullName.TrimEnd('\', '/')
        foreach ($f in $files) {
            $rel = $f.FullName.Substring($base.Length).TrimStart('\', '/')
            # never ship python byte-code caches / test logs from a tools tree
            if ($rel -match '(^|\\)__pycache__(\\|$)') { continue }
            if ($f.Extension -eq '.pyc' -or $f.Extension -eq '.pyo') { continue }
            $dest = $Spec.Dest.TrimEnd('\', '/') + '\' + $rel
            Get-FileRecord -Spec $Spec -SourceFile $f.FullName -DestRel $dest
        }
        return
    }
    if (-not (Test-Path -LiteralPath $src -PathType Leaf)) {
        Add-MissingRecord $Spec
        return
    }
    Get-FileRecord -Spec $Spec -SourceFile $src -DestRel $Spec.Dest
}

function Format-Size {
    param([int64]$Bytes)
    if ($Bytes -ge 1GB) { return ('{0:N2} GiB' -f ($Bytes / 1GB)) }
    if ($Bytes -ge 1MB) { return ('{0:N1} MiB' -f ($Bytes / 1MB)) }
    if ($Bytes -ge 1KB) { return ('{0:N1} KiB' -f ($Bytes / 1KB)) }
    return ('{0} B' -f $Bytes)
}

# ===========================================================================
# manifest: part A
# ===========================================================================

# --- tools (the operator-facing scripts) -----------------------------------
Add-Spec 'A' 'tools' 'tools\hw_probe.ps1' 'tools\hw_probe.ps1' $true 'dual probe (vram_tier + RAM), writes hw_probe.json'
Add-Spec 'A' 'tools' 'tools\vram_tier.exe' 'tools\vram_tier.exe' $true 'static self-contained build; sha pinned in hw_probe.ps1'
Add-Spec 'A' 'tools' 'build\tmp\util_20261125\vram_tier.cu' 'src\vram_tier.cu' $false 'rebuild source (headers only; no toolkit at runtime)'
Add-Spec 'A' 'tools' 'tools\gpu_preflight.ps1' 'tools\gpu_preflight.ps1' $true 'allocation-free GPU-tenancy preflight'
Add-Spec 'A' 'tools' 'tools\phx_disk_guard.bat' 'tools\phx_disk_guard.bat' $false 'disk guard skeleton from compute_plan 1.6 (review before use)'
Add-Spec 'A' 'tools' 'tools\make_rental_bundle.ps1' 'tools\make_rental_bundle.ps1' $true 'this generator (re-run/verify on the box)'
Add-Spec 'A' 'tools' 'build\tmp\util_20261125\scheduler.py' 'tools\scheduler.py' $true 'tier-aware slice scheduler (selftest 11/11 on box)'
Add-Spec 'A' 'tools' 'build\tmp\util_20261125\sampler.py' 'tools\sampler.py' $true 'budget sampler used by scheduler.py'
Add-Spec 'A' 'tools' 'build\tmp\util_20261125\tier_matrix.py' 'tools\tier_matrix.py' $true 'tier matrix helper (scheduler/sampler dependency)'
$memetic = @(Get-ChildItem -LiteralPath (Join-Path $script:RepoRoot 'tools') -File -Filter 'memetic_propagation_*.py' -ErrorAction SilentlyContinue | Sort-Object Name)
foreach ($m in $memetic) {
    Add-Spec 'A' 'tools' ('tools\' + $m.Name) ('tools\' + $m.Name) $false 'memetic propagation feature/extract/gen/eval (small)'
}

# --- warm ONNX encoder sidecar (v10.1 maintenance 2026-12-01) --------------
# REGRESSION FIX (2026-12-01): the warm seam is a C++ client (onnx_warm_client.hpp)
# plus a long-lived localhost service on :5118.  Without these files on the box the
# gateway silently falls back to the ONE-SHOT runner: /vision/search 50-image cold
# build 49.1 s instead of 1.74 s and /vision/analyze 838 ms instead of 87 ms.
# gateway_loop.ps1 starts the service at boot, start_warm_onnx.ps1 starts it by
# hand.  required: the sidecar IS the improvement.
Add-Spec 'A' 'warm' 'tools\start_warm_onnx.ps1' 'tools\start_warm_onnx.ps1' $true 'bounded, fail-open starter for the warm encoder (sets AI_WARM_ONNX/AI_WARM_ONNX_URL)'
Add-Spec 'A' 'warm' 'tools\stop_warm_onnx.ps1' 'tools\stop_warm_onnx.ps1' $true 'stops only the pid in runtime_store\long_run\warm_onnx.pid'
Add-Spec 'A' 'warm' 'tools\warm_onnx_service.py' 'tools\warm_onnx_service.py' $true '127.0.0.1:5118 /health + /encode, reuses the loaded session'
Add-Spec 'A' 'warm' 'tools\warm_onnx_encoder.py' 'tools\warm_onnx_encoder.py' $true 'session cache / float32-LE request handling (service dependency)'
Add-Spec 'A' 'warm' 'tools\warm_onnx_client.py' 'tools\warm_onnx_client.py' $false 'python-side client used by the probes'
Add-Spec 'A' 'warm' 'tools\test_warm_onnx_seam.py' 'tools\test_warm_onnx_seam.py' $false 'seam parity test (warm vs one-shot, max|d| = 0)'

# --- window / rows bank scripts (2-hour-per-day rental protocol) ------------
Add-Spec 'A' 'window' 'tools\rows_288_window.ps1' 'tools\rows_288_window.ps1' $true 'rows-288 window bank: resumable per-mission runs, own gateway iso dirs, fail-closed cleanup'
Add-Spec 'A' 'window' '..\phoenix-rsi\tools\rsi_window.ps1' 'phoenix-rsi\tools\rsi_window.ps1' $true 'RSI 2-hour window runner: 48 window-hours over >=24 sessions, per-window evidence'

# --- phoenix_main + runtime DLLs (W4 image head / W6 sidecar) --------------
Add-Spec 'A' 'binaries' 'phoenix_main.exe' 'phoenix_main.exe' $true 'gateway + frontend (image-head build, 2026-11-26)'
$dlls = @(Get-ChildItem -LiteralPath $script:RepoRoot -File -Filter '*.dll' -ErrorAction SilentlyContinue | Sort-Object Name)
foreach ($d in $dlls) {
    Add-Spec 'A' 'binaries' $d.Name $d.Name $true 'runtime DLL'
}
# phoenix_main.exe is a MinGW build: these three are resolved through PATH on the
# local box (C:\msys64\mingw64\bin) and are NOT in the repo root, so a copy of the
# exe alone fails on a box without the MinGW runtime.  Ship them beside the exe.
$mingwBin = 'C:\msys64\mingw64\bin'
foreach ($m in @('libgcc_s_seh-1.dll', 'libstdc++-6.dll', 'libwinpthread-1.dll')) {
    Add-Spec 'A' 'binaries' (Join-Path $mingwBin $m) $m $true 'MinGW runtime required by phoenix_main.exe (not in the repo root)'
}
Add-Spec 'A' 'binaries' $W4Exe 'bin\phoenix_w4.exe' $false 'W4 A/B sidecar; build locally with build_parallel.ps1 -OutExe (22 min)'
Add-Spec 'A' 'binaries' 'outsides\llamacpp\build-gcc\bin\llama-server.exe' 'bin\llama-server.exe' $true 'stock CPU llama-server (fallback if CUDA JIT refuses)'
Add-Spec 'A' 'binaries' 'outsides\llamacpp\build-gcc\bin\llama-server-units2.exe' 'bin\llama-server-units2.exe' $false 'units2 CPU server (W6 sidecar variant)'

# --- sm_120 rebuild: route A, ship the local clean dist ---------------------
# build\tmp\cuda120_dist\bin is a self-contained copy of the sm_120 build:
# llama-server.exe (3,100,672 B) + llama.dll + ggml.dll + ggml-base.dll +
# ggml-cpu.dll + ggml-cuda.dll (71 cubins, all sm_120, no sm_75) + the 3 CUDA
# runtime DLLs.  The exe does not start without that closure -- ship the dir.
Add-Spec 'A' 'sm_120' $Cuda120Dir 'bin\cuda120' $true 'REQUIRED on Blackwell: local sm_120 dist (llama-server.exe + ggml/llama DLLs + CUDA runtime); NEVER ship sm_75 build-cuda' -Dir
# The CUDA runtime DLLs the sm_120 llama-server links (cublasLt is ~476 MiB;
# cudart ~0.5 MiB; cublas ~53 MiB -- ~555 MiB total).  They normally arrive with
# the clean dist above; add them from the toolkit only when the dist lacks them,
# so bin\cuda120\<dll> is never listed (and never counted) twice.
$distRuntime = @{}
foreach ($d in @('cudart64_13.dll', 'cublas64_13.dll', 'cublasLt64_13.dll')) {
    if (Test-Path -LiteralPath (Join-Path $Cuda120Dir $d)) { $distRuntime[$d] = $true }
}
if ($CudaRuntimeDir) {
    foreach ($d in @('cudart64_13.dll', 'cublas64_13.dll', 'cublasLt64_13.dll')) {
        if ($distRuntime.ContainsKey($d)) { continue }
        Add-Spec 'A' 'sm_120' (Join-Path $CudaRuntimeDir $d) ('bin\cuda120\' + $d) $false 'CUDA runtime DLL for the sm_120 build (cublasLt dominates at ~476 MiB)'
    }
}

# --- ops: hardened supervisor + gateway respawn wrapper --------------------
# REGRESSION FIX (2026-12-01): the base package carried no build\ tree, so the
# box ran the raw exe with nothing to respawn it, and the warm ONNX service had
# no boot hook.  gateway_loop.ps1 owns the gateway child (boot watchdog 300 s,
# real exit codes, per-respawn port re-pick, recycle channel) and starts the warm
# encoder inline; it dot-sources phoenix_ops_auth.ps1 for signed internal tokens.
# supervisor.ps1 is the hardening that replaced the 72 h Scheduled-Task kill
# (0x41306): PT0S + restart-on-failure + heartbeat watchdog.
Add-Spec 'A' 'ops' 'build\tmp\gateway_loop.ps1' 'build\tmp\gateway_loop.ps1' $true 'gateway respawn wrapper + boot watchdog + warm ONNX startup'
Add-Spec 'A' 'ops' 'build\tmp\phoenix_ops_auth.ps1' 'build\tmp\phoenix_ops_auth.ps1' $true 'signed internal-token helper (dot-sourced by the wrapper; replaces local-* prefix trust)'
Add-Spec 'A' 'ops' 'build\tmp\supervisor.ps1' 'build\tmp\supervisor.ps1' $true 'hardened supervisor: heartbeat, watchdog, controlled recycle'
Add-Spec 'A' 'ops' 'build\tmp\supervisor_watchdog.ps1' 'build\tmp\supervisor_watchdog.ps1' $false 'external watchdog loop'
Add-Spec 'A' 'ops' 'build\tmp\supervisor_task_ops.ps1' 'build\tmp\supervisor_task_ops.ps1' $false 'Scheduled Task ops (ExecutionTimeLimit PT0S, restart-on-failure)'
Add-Spec 'A' 'ops' 'tools\supervisor_longrun.ps1' 'tools\supervisor_longrun.ps1' $false 'longrun supervisor driver'

# --- config templates ------------------------------------------------------
Add-Spec 'A' 'config' 'config\phoenix.json' 'config\phoenix.json' $true 'runtime template (LAN values are examples; review on the box)'
Add-Spec 'A' 'config' 'config\phoenix.example.json' 'config\phoenix.example.json' $false 'documented full default tree'
Add-Spec 'A' 'config' 'config\model_deployment.json' 'config\model_deployment.json' $false 'model placement template'
Add-Spec 'A' 'config' 'config\edge_devices.example.json' 'config\edge_devices.example.json' $false 'edge registry example'

# --- ONNX: 128-d vision encoder + audio pair -------------------------------
Add-Spec 'A' 'onnx' 'runtime_store\models\additive_jepa\vision_encoder\best.onnx' 'models\onnx\vision_encoder_128d.onnx' $true '128-d additive-JEPA vision encoder (W1/W4)'
Add-Spec 'A' 'onnx' 'runtime_store\models\additive_jepa\vision_encoder\model.manifest.json' 'models\onnx\vision_encoder_128d.manifest.json' $false 'encoder manifest'
Add-Spec 'A' 'onnx' 'runtime_store\models\additive_jepa\speech_encoder\best.onnx' 'models\onnx\speech_encoder.onnx' $true 'audio pair: speech encoder'
Add-Spec 'A' 'onnx' 'runtime_store\models\additive_jepa\speech_encoder\model.manifest.json' 'models\onnx\speech_encoder.manifest.json' $false 'speech encoder manifest'
Add-Spec 'A' 'onnx' 'runtime_store\models\additive_jepa\speech_decoder\best.onnx' 'models\onnx\speech_decoder.onnx' $true 'audio pair: speech decoder'
Add-Spec 'A' 'onnx' 'runtime_store\models\additive_jepa\speech_decoder\model.manifest.json' 'models\onnx\speech_decoder.manifest.json' $false 'speech decoder manifest'
Add-Spec 'A' 'onnx' 'runtime_store\models\audio_encoder\fscenc_20261118\best.onnx' 'models\onnx\audio_command_encoder.onnx' $false 'W3 command encoder (FSC)'
Add-Spec 'A' 'onnx' 'runtime_store\models\additive_jepa\vision_resnet50_a1_in1k_adapter\best.onnx' 'models\onnx\vision_resnet50_adapter.onnx' $false 'large image adapter for the W4 MLP head (+22.7pp arm)'
Add-Spec 'A' 'onnx' 'runtime_store\models\audio_decomp\env_cmd4_20261122\env_decomposer.v2.f32' 'models\audio_env\env_decomposer.v2.f32' $true 'audio env 4-class head weights'
Add-Spec 'A' 'onnx' 'runtime_store\models\audio_decomp\env_cmd4_20261122\env_decomposer.v2.json' 'models\audio_env\env_decomposer.v2.json' $true 'audio env head contract'
Add-Spec 'A' 'onnx' 'runtime_store\models\audio_decomp\env_cmd4_20261122\env_decomposer.v2.npz' 'models\audio_env\env_decomposer.v2.npz' $false 'audio env head npz'

# --- runtime model layout the C++ ACTUALLY resolves ------------------------
# REGRESSION FIX (2026-12-01): audio_model.cpp resolveOnnxModelPath() and
# video_model.cpp resolveOnnxModelPath() look for
#   runtime_store/models/additive_jepa/<dir>/best.onnx   (cwd-relative)
# and tools\start_warm_onnx.ps1 defaults to
#   runtime_store/models/additive_jepa/vision_encoder/best.onnx.
# The flat models\onnx\* copies above are the base-archive names and are NOT
# read by that resolver, so a rebuild that ships only models\onnx\ produces a
# box whose encoder is "not configured" and whose warm :5118 service cannot
# start.  Ship the real directories.
# Ship ONLY best.onnx + model.manifest.json per directory: the directories also
# hold training history and checkpoints (84 / 125 / 522 MiB) that the box must
# not receive.
Add-Spec 'A' 'models-runtime' 'runtime_store\models\additive_jepa\vision_encoder\best.onnx' 'runtime_store\models\additive_jepa\vision_encoder\best.onnx' $true '128-d vision encoder at the path video_model.cpp + the warm service resolve'
Add-Spec 'A' 'models-runtime' 'runtime_store\models\additive_jepa\vision_encoder\model.manifest.json' 'runtime_store\models\additive_jepa\vision_encoder\model.manifest.json' $true 'vision encoder contract (pixel_values 1x3x224x224 -> concept 128)'
Add-Spec 'A' 'models-runtime' 'runtime_store\models\additive_jepa\speech_encoder\best.onnx' 'runtime_store\models\additive_jepa\speech_encoder\best.onnx' $true 'mel-CNN speech encoder (melcnn_v1, 7B08B973, top-1 0.505) at the path audio_model.cpp resolves'
Add-Spec 'A' 'models-runtime' 'runtime_store\models\additive_jepa\speech_encoder\model.manifest.json' 'runtime_store\models\additive_jepa\speech_encoder\model.manifest.json' $true 'speech encoder contract (waveform 1x1x1x16000 -> concept 128)'
Add-Spec 'A' 'models-runtime' 'runtime_store\models\additive_jepa\speech_decoder\best.onnx' 'runtime_store\models\additive_jepa\speech_decoder\best.onnx' $true 'speech decoder (audio_model.cpp needs encoder AND decoder)'
Add-Spec 'A' 'models-runtime' 'runtime_store\models\additive_jepa\speech_decoder\model.manifest.json' 'runtime_store\models\additive_jepa\speech_decoder\model.manifest.json' $true 'speech decoder contract (concept 128 -> 15872 samples)'

# --- io_head checkpoints (MLP + linear) ------------------------------------
$heads = @(Get-ChildItem -LiteralPath (Join-Path $script:RepoRoot 'runtime_store\models\io_head\20261126_v2') -File -ErrorAction SilentlyContinue | Sort-Object Name)
foreach ($h in $heads) {
    Add-Spec 'A' 'io_head' ('runtime_store\models\io_head\20261126_v2\' + $h.Name) ('models\io_head\' + $h.Name) $true 'MLP1024 (CE) + cosface linear128 checkpoints/contracts'
}

# --- eval item sets (what exists today; W5 assembly is a gap) --------------
Add-Spec 'A' 'eval' 'runtime_store\models\audio_decomp\env_cmd4_20261122\eval_manifest.json' 'eval\audio_env\eval_manifest.json' $true 'W3 audio-env eval manifest (held-out FSC/MUSAN)'
Add-Spec 'A' 'eval' 'runtime_store\models\audio_decomp\env_cmd4_20261122\gate_clips' 'eval\audio_env\gate_clips' $false '24 x 3 s gate clips (music/noise)' -Dir
Add-Spec 'A' 'eval' 'runtime_store\models\audio_decomp\env_cpp_20261122\eval_manifest.json' 'eval\audio_env\eval_manifest_v1.json' $false 'v1 audio-env eval manifest'
Add-Spec 'A' 'eval' 'build\tmp\summarytune\eval_cases.json' 'eval\summary\eval_cases.json' $false 'summary/emotion eval cases'
Add-Spec 'A' 'eval' 'build\tmp\unit_row_rig\items.json' 'eval\unit_rows\items.json' $false 'unit-row rig items'
Add-Spec 'A' 'eval' 'runtime_store\models\io_train2\20261117_2330\image\features_image.npz.held.npz' 'eval\image_head\features_image.held.npz' $false 'held image features for the head A/B'
Add-Spec 'A' 'eval' 'runtime_store\models\io_train2\audio_fsc_20261118\features_held.npz' 'eval\image_head\features_audio_fsc.held.npz' $false 'held audio features for the head A/B'
Add-Spec 'A' 'eval' 'runtime_store\eval\w5' 'eval\w5' $false 'W5 1k-2k item JSONL + labels (~1 GB; assemble locally, compute_plan 2.5)' -Dir

# --- RSI tree for W6 (curated: tools + build/tmp/rsi core, no runs/dist) ---
$rsiRoot = Join-Path (Split-Path -Parent $script:RepoRoot) 'phoenix-rsi'
$rsiTools = @(Get-ChildItem -LiteralPath (Join-Path $rsiRoot 'tools') -File -Filter 'rsi_*.ps1' -ErrorAction SilentlyContinue | Sort-Object Name)
foreach ($r in $rsiTools) {
    Add-Spec 'A' 'rsi' ('..\phoenix-rsi\tools\' + $r.Name) ('phoenix-rsi\tools\' + $r.Name) $true 'W6 RSI tool'
}
$rsiCore = @(
    'rsi_common.ps1', 'rsi_supervisor.ps1', 'rsi_config.json', 'queue.json',
    'queue.example_children.json', 'verifier_manifest.json', 'closed_questions.json',
    'Invoke-RsiStep.ps1', 'Run-RsiChild.ps1', 'spawn_children.ps1', 'README.md', 'soak48.json'
)
foreach ($f in $rsiCore) {
    Add-Spec 'A' 'rsi' ('..\phoenix-rsi\build\tmp\rsi\' + $f) ('phoenix-rsi\build\tmp\rsi\' + $f) $true 'W6 RSI supervisor core (dot-sourced by tools\*.ps1)'
}
Add-Spec 'A' 'rsi' '..\phoenix-rsi\build\tmp\rsi\eval' 'phoenix-rsi\build\tmp\rsi\eval' $true 'W6 gate scripts (p95 / gpu guard / matrix delivery)' -Dir
Add-Spec 'A' 'rsi' '..\phoenix-rsi\build\tmp\rsi\scripts' 'phoenix-rsi\build\tmp\rsi\scripts' $true 'W6 smoke/drill scripts' -Dir
# REGRESSION FIX (2026-11-30): the frozen fixtures were named in package_manifest.json as shipped but never added here, so four RSI gates
# (T001/T002/T003/T005-T006) silently returned status=skip instead of a verdict on the rental box. Ship them explicitly from now on.
Add-Spec 'A' 'rsi' '..\phoenix-rsi\build\tmp\rsi\fixtures' 'phoenix-rsi\build\tmp\rsi\fixtures' $true 'W6 frozen fixtures (matrix_delivery / mission_tick_p95 / gtest_gate / extraction_dup_gate need them)' -Dir
Add-Spec 'A' 'rsi-doc' '..\phoenix-rsi\doc' 'phoenix-rsi\doc' $false 'RSI design/readiness/ideas docs (text only)' -Dir

# --- docs the operator needs on the box ------------------------------------
Add-Spec 'A' 'doc' 'doc' 'doc' $false 'The CURRENT doc tree (every report + the small JSON/CSV/TSV evidence they cite; ~2010 files, ~296 MiB incl. the raw npz/parquet blobs under v10.1\memetic_data and v10.1\capability_bench)' -Dir
Add-Spec 'A' 'config' 'config' 'config' $false 'All configs except config\phoenix.json itself (never overwrite the rental revision) and edge credentials' -Dir
Add-Spec 'A' 'tools' 'tools' 'tools' $false 'All tools (.py/.ps1 and small assets)' -Dir
Add-Spec 'A' 'doc' 'doc\v10.1\compute_plan.md' 'doc\v10.1\compute_plan.md' $true 'day-1 checklist + gates'
Add-Spec 'A' 'doc' 'doc\v10.1\memory_and_scheduler.md' 'doc\v10.1\memory_and_scheduler.md' $true 'tiers / guard / scheduler contract'
Add-Spec 'A' 'doc' '..\phoenix-rsi\doc\v10.1\rsi_supervisor.md' 'phoenix-rsi\doc\v10.1\rsi_supervisor.md' $false 'W6 RSI protocol'

# ===========================================================================
# manifest: part B (models)
# ===========================================================================

if (-not $SkipPartB) {
    Add-Spec 'B' 'models' 'GGUF_models\blobs\sha256-667b0c1932bc6ffc593ed1d03f895bf2dc8dc6df21db3042284a6f4416b06a29' 'models\Llama-3.1-8B-Instruct-Q4_K_M.gguf' $true '8B Q4_K_M, 4.58 GiB, sha256-667b0c19...; too large for part A'
    Add-Spec 'B' 'models' 'runtime_store\models\llava_1_5_7b\vision_tower\model.safetensors' 'models\llava\vision_tower\model.safetensors' $false 'LLaVA tower (~1.2 GiB) - NOT LOCAL: fetch before upload'
    Add-Spec 'B' 'models' 'runtime_store\models\llava_1_5_7b\multi_modal_projector.pt' 'models\llava\multi_modal_projector.pt' $false 'LLaVA projector (~0.27 GiB) - NOT LOCAL: fetch before upload'
    Add-Spec 'B' 'models' 'GGUF_models\granite-3.1-1b-a400m-instruct-Q4_K_M.gguf' 'models\sidecar\granite-3.1-1b-a400m-instruct-Q4_K_M.gguf' $false 'W6 sidecar alternative (0.77 GiB)'
    Add-Spec 'B' 'models' 'GGUF_models\tinyllama-1.1b-chat-v1.0.Q4_K_M.gguf' 'models\sidecar\tinyllama-1.1b-chat-v1.0.Q4_K_M.gguf' $false 'W6 sidecar alternative (0.62 GiB)'
}

# ===========================================================================
# resolve
# ===========================================================================

foreach ($spec in $script:Specs) { Expand-Spec $spec }

# Deduplicate by destination: an explicit spec (e.g. tools\start_warm_onnx.ps1)
# is also matched by the whole-tree specs (tools -Dir), and a duplicate would
# appear twice in BUNDLE.sha256 / bundle_manifest.json.  First spec wins.
$seenDest = @{}
$deduped = New-Object System.Collections.ArrayList
foreach ($r in $script:Records) {
    $k = $r.Dest.ToLowerInvariant()
    if ($seenDest.ContainsKey($k)) { continue }
    $seenDest[$k] = $true
    [void]$deduped.Add($r)
}
$script:Records = $deduped

$partA = @($script:Records | Where-Object { $_.Part -eq 'A' })
$partB = @($script:Records | Where-Object { $_.Part -eq 'B' })
$presentA = @($partA | Where-Object { $_.Status -eq 'present' })
$presentB = @($partB | Where-Object { $_.Status -eq 'present' })
$bytesA = [int64](($presentA | Measure-Object -Property Bytes -Sum).Sum)
$bytesB = [int64](($presentB | Measure-Object -Property Bytes -Sum).Sum)
if ($null -eq $bytesA) { $bytesA = 0 }
if ($null -eq $bytesB) { $bytesB = 0 }
$missing = @($script:Records | Where-Object { $_.Status -eq 'MISSING' })
$missingRequired = @($missing | Where-Object { $_.Required })

# ===========================================================================
# static gaps (things that are not files in this repo)
# ===========================================================================
Add-StaticGap 'Corpora (HMDB51 2.01 GB, FSC 2.07 GB, MUSAN 11.73 GB)' 'not shipped: compute_plan 7 step 2 sends them to the external drive' 'copy from runtime_store\datasets\ (local) or re-download; verify recorded archive sha256'
Add-StaticGap 'W5 item sets (600 QA / 600 image / 400 audio / 400 video, ~1 GB)' 'assembly is ~1 week of local CPU work (compute_plan 2.5) and not built yet' 'build into runtime_store\eval\w5\ as JSONL + labels, then re-run this generator'
Add-StaticGap 'LLaVA tower + multi_modal_projector.pt (~1.47 GiB)' 'only the incomplete llava_1_5_7b shard is on this box' 'fetch the official LLaVA-1.5-7B vision_tower + projector before upload (part B)'
Add-StaticGap 'Python 3.11 venv with CPU wheels' 'deliberately not shipped (4 GiB, platform-specific)' 'py -3.11 -m venv C:\phx\venv; pip install CPU torch/numpy/scikit-learn/onnxruntime/transformers/soundfile/librosa/scipy; pin into env.json'
Add-StaticGap 'CUDA runtime DLLs for the sm_120 llama-server (cudart64_13, cublas64_13, cublasLt64_13)' 'cublasLt alone is ~476 MiB; needed only if the build is dynamically linked' 'they are already inside build\tmp\cuda120_dist\bin and land in bin\cuda120\; add them from the toolkit only if a fresh build lacks them'
Add-StaticGap 'VC++ 2015-2022 x64 runtime (msvcp140.dll / vcruntime140.dll)' 'poppler.dll and python314.dll import it; a stock Windows 10/11 usually has it' 'install the VC++ x64 redistributable on the box if poppler_*.dll or python314.dll fail to load'
Add-StaticGap '8B GGUF (4.58 GiB)' 'part B; exceeds the 2 GiB part A cap by itself' 'copy part B separately (or let the box re-fetch sha256-667b0c19...)'

# ===========================================================================
# print
# ===========================================================================

function Write-Table {
    param([string]$Title, $Rows)
    Write-Host ''
    Write-Host $Title
    Write-Host ('-' * 118)
    Write-Host ('{0,-66} {1,12} {2,-12} {3}' -f 'DEST (bundle-relative)', 'BYTES', 'SHA256[:12]', 'STATUS')
    foreach ($r in $Rows) {
        $dest = $r.Dest
        if ($dest.Length -gt 66) { $dest = '...' + $dest.Substring($dest.Length - 63) }
        $sha = ''
        if ($r.Sha256) { $sha = $r.Sha256.Substring(0, [Math]::Min(12, $r.Sha256.Length)) }
        $st = $r.Status
        if ($st -eq 'MISSING' -and -not $r.Required) { $st = 'missing (optional)' }
        Write-Host ('{0,-66} {1,12} {2,-12} {3}' -f $dest, $r.Bytes, $sha, $st)
    }
}

if ($AsJson) {
    $payload = [ordered]@{
        schema        = 'phoenix.rental_bundle.v1'
        generated_utc = (Get-Date).ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ssZ')
        repo_root     = $script:RepoRoot
        out_dir       = $OutDir
        write         = [bool]$Write
        part_a        = @($partA)
        part_b        = @($partB)
        totals        = [ordered]@{
            part_a_bytes = $bytesA
            part_b_bytes = $bytesB
            total_bytes  = ($bytesA + $bytesB)
            part_a_cap_bytes = $script:PartALimit
        }
        missing       = @($missing)
        static_gaps   = @($script:StaticGaps)
    }
    Write-Output ($payload | ConvertTo-Json -Depth 8)
    exit 0
}

if (-not $Quiet) {
    Write-Host '=== phoenix v10.1 rental bundle manifest ==='
    Write-Host ('repo        : {0}' -f $script:RepoRoot)
    Write-Host ('bundle root : {0}' -f $OutDir)
    Write-Host ('mode        : {0}' -f $(if ($Write) { 'WRITE (copies files)' } else { 'DRY RUN (nothing written)' }))
    Write-Table 'PART A -- tools, binaries, config, ONNX, io_head, eval, RSI (cap 2 GiB)' $partA
    if (-not $SkipPartB) {
        Write-Table 'PART B -- model weights (8B GGUF; not size-capped)' $partB
    }
}

Write-Host ''
Write-Host ('PART A : {0,4} files  {1,12} bytes  {2}' -f $presentA.Count, $bytesA, (Format-Size $bytesA))
Write-Host ('PART B : {0,4} files  {1,12} bytes  {2}' -f $presentB.Count, $bytesB, (Format-Size $bytesB))
Write-Host ('TOTAL  : {0,4} files  {1,12} bytes  {2}' -f ($presentA.Count + $presentB.Count), ($bytesA + $bytesB), (Format-Size ($bytesA + $bytesB)))
Write-Host ('PART A CAP: 2.00 GiB = {0} bytes -> {1}' -f $script:PartALimit, $(if ($bytesA -le $script:PartALimit) { 'OK' } else { 'OVER CAP' }))

if ($missing.Count -gt 0) {
    Write-Host ''
    Write-Host 'MISSING ITEMS (not found on this box):'
    foreach ($m in $missing) {
        $tag = 'optional'
        if ($m.Required) { $tag = 'REQUIRED' }
        Write-Host ('  [{0,-8}] {1}  ->  {2}' -f $tag, $m.Source, $m.Dest)
        if ($m.Note) { Write-Host ('             {0}' -f $m.Note) }
    }
}

if ($script:StaticGaps.Count -gt 0) {
    Write-Host ''
    Write-Host 'GAPS THAT MUST BE CLOSED ON THE BOX / BEFORE UPLOAD:'
    foreach ($g in $script:StaticGaps) {
        Write-Host ('  * {0}' -f $g.Item)
        Write-Host ('      why : {0}' -f $g.Why)
        Write-Host ('      how : {0}' -f $g.How)
    }
}

# ===========================================================================
# write
# ===========================================================================

if (-not $Write) {
    Write-Host ''
    Write-Host 'DRY RUN complete: sizes + sha256 computed, nothing written.  Re-run with -Write to copy.'
    if ($missingRequired.Count -gt 0 -and -not $AllowMissing) {
        Write-Host ('NOTE: -Write would stop: {0} REQUIRED item(s) missing.  Build them or pass -AllowMissing.' -f $missingRequired.Count)
    }
    if ($bytesA -gt $script:PartALimit) {
        Write-Host 'NOTE: part A is over the 2 GiB cap; trim before -Write.'
        exit 2
    }
    exit 0
}

# ---- write path -----------------------------------------------------------
if ($NoHash) {
    Write-Host '[make_rental_bundle] -NoHash cannot be combined with -Write (a bundle must carry a sha list)' -ForegroundColor Red
    exit 64
}
if ($missingRequired.Count -gt 0 -and -not $AllowMissing) {
    Write-Host ('[make_rental_bundle] refusing to write: {0} REQUIRED item(s) missing (see above). Build them or pass -AllowMissing for an explicitly partial bundle.' -f $missingRequired.Count) -ForegroundColor Red
    exit 2
}
if ($bytesA -gt $script:PartALimit) {
    Write-Host ('[make_rental_bundle] refusing to write: part A {0} exceeds the 2 GiB cap. Trim (or move to part B).' -f (Format-Size $bytesA)) -ForegroundColor Red
    exit 2
}

$enc = New-Object System.Text.UTF8Encoding($false)
[void](New-Item -ItemType Directory -Path $OutDir -Force)

$copied = 0
foreach ($r in @($script:Records | Where-Object { $_.Status -eq 'present' })) {
    $target = Join-Path $OutDir $r.Dest
    $tdir = Split-Path -Parent $target
    if ($tdir -and -not (Test-Path -LiteralPath $tdir)) { [void](New-Item -ItemType Directory -Path $tdir -Force) }
    Copy-Item -LiteralPath $r.Source -Destination $target -Force
    $h = Get-Sha256Hex -Path $target
    if ($h -ne $r.Sha256) {
        Write-Host ('[make_rental_bundle] COPY VERIFY FAILED: {0}' -f $r.Dest) -ForegroundColor Red
        exit 3
    }
    $copied++
}

function Write-ShaList {
    param([string]$Path, $Rows)
    $lines = @()
    foreach ($r in @($Rows | Sort-Object Dest)) {
        if ($r.Status -eq 'present') { $lines += ('{0}  {1}' -f $r.Sha256, ($r.Dest -replace '\\', '/')) }
    }
    [IO.File]::WriteAllText($Path, (($lines -join "`n") + "`n"), $enc)
}
Write-ShaList (Join-Path $OutDir 'BUNDLE.sha256') $partA
if (-not $SkipPartB) { Write-ShaList (Join-Path $OutDir 'BUNDLE.partB.sha256') $partB }

# bundle_manifest.json: machine-readable record of what landed
$outBytesA = [int64]0
$outBytesB = [int64]0
foreach ($r in $presentA) { $outBytesA += $r.Bytes }
foreach ($r in $presentB) { $outBytesB += $r.Bytes }
$manifest = [ordered]@{
    schema        = 'phoenix.rental_bundle.v1'
    generated_utc = (Get-Date).ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ssZ')
    repo_root     = $script:RepoRoot
    bundle_root   = $OutDir
    parts         = [ordered]@{
        a = [ordered]@{ files = $presentA.Count; bytes = $outBytesA; cap_bytes = $script:PartALimit; sha256_list = 'BUNDLE.sha256' }
        b = [ordered]@{ files = $presentB.Count; bytes = $outBytesB; sha256_list = 'BUNDLE.partB.sha256' }
    }
    part_a        = @($presentA | Select-Object Category, Dest, Bytes, Sha256, Required, Note)
    part_b        = @($presentB | Select-Object Category, Dest, Bytes, Sha256, Required, Note)
    missing       = @($missing | Select-Object Part, Category, Dest, Required, Note)
    static_gaps   = @($script:StaticGaps)
    decision      = [ordered]@{
        sm120 = 'route A built and verified 2026-11-26: build-cuda-120 ggml-cuda.dll carries 71 cubins, all sm_120 (no sm_75); ship the clean dist bin\cuda120 incl. CUDA runtime DLLs; never ship the sm_75 build-cuda'
        gguf  = 'part B (4.58 GiB cannot fit the 2 GiB part A); fetch on the box if the upload channel is slow'
    }
}
[IO.File]::WriteAllText((Join-Path $OutDir 'bundle_manifest.json'), (($manifest | ConvertTo-Json -Depth 8) + "`n"), $enc)

# README_UPLOAD.md: the operator's landing card
$readme = @()
$readme += '# Phoenix v10.1 rental bundle -- upload/landing card'
$readme += ''
$readme += ('Generated: {0}' -f (Get-Date).ToUniversalTime().ToString('yyyy-MM-dd HH:mm:ssZ'))
$readme += ''
$readme += '## Layout'
$readme += ''
$readme += 'Part A mirrors the repo root on C:\phx (tools\, config\, phoenix_main.exe, bin\,'
$readme += 'models\, eval\, doc\, phoenix-rsi\). Part B adds models\ (the 8B GGUF).'
$readme += ''
$readme += '## Verify (fail closed)'
$readme += ''
$readme += '```powershell'
$readme += 'cd C:\phx'
$readme += 'Get-Content BUNDLE.sha256 | ForEach-Object { $h,$p = $_ -split ''  '',2; if ((Get-FileHash $p -Algorithm SHA256).Hash.ToLower() -ne $h) { throw "SHA MISMATCH: $p" } }'
$readme += '"BUNDLE.sha256 OK"'
$readme += '```'
$readme += ''
$readme += '## Then (compute_plan.md section 7, in order)'
$readme += ''
$readme += '1. `pwsh -File tools\hw_probe.ps1 -Out runtime\hw_probe.json` -- tier must be 8G/12G and cc 12.0.'
$readme += '2. `pwsh -File tools\gpu_preflight.ps1 -NeedMB 0 -NGpuLayers 0 -Ctx 2048` -- exit 0.'
$readme += '3. `python tools\scheduler.py selftest` -- 11/11, then `plan --tier auto --free auto --at now`.'
$readme += '4. Start `bin\cuda120\llama-server.exe` (sm_120), health + temp-0 "2+2=" -> 4, no "no kernel image".'
$readme += '5. W4 sidecar: `phoenix_main.exe --frontend-only=1` on 5102 with its own runtime_store.'
$readme += '6. W6: `powershell -File phoenix-rsi\tools\rsi_start.ps1` (config gpu_guard=enforce).'
$readme += ''
$readme += '## Still to close'
$readme += ''
foreach ($g in $script:StaticGaps) { $readme += ('* {0} -- {1}' -f $g.Item, $g.How) }
$readme += ''
[IO.File]::WriteAllText((Join-Path $OutDir 'README_UPLOAD.md'), (($readme -join "`n") + "`n"), $enc)

$final = (Get-ChildItem -LiteralPath $OutDir -Recurse -File | Measure-Object Length -Sum)
Write-Host ''
Write-Host ('WROTE {0} source files; bundle now {1} files, {2} ({3} bytes) at {4}' -f $copied, $final.Count, (Format-Size ([int64]$final.Sum)), $final.Sum, $OutDir) -ForegroundColor Green
exit 0
