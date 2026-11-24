# Compute plan — renting a Windows GPU box for W1–W7 (v10.1)

> **Status: doc-only plan. No build, no product code, no production touch, no git.**
> Nothing in this file authorises a change to the live host. Every run described here
> happens on a rented box, in an isolated directory, on private ports, against its own
> store; the local machine keeps running production untouched.
>
> **Date:** 2026-11-24. **Owner:** Lead (rental + decisions), one GPU operator.
> **Read with:** `rsi_readiness.md` §5, `rsi_ideas.md` §6, `capability_roadmap_ideas.md`
> (I1/I3/I7/I11/I12), `matrix_vsync_audit.md`, `video_segmentation_corrected.md`,
> `audio_env_decomposer_4class.md`, `io_image_head_wiring.md`, `rsi_fair_gpu_trial.md` §5,
> `next_moves_2026-11-24.md`.

---

## 0. Recommendation in one page

**Rent one Windows GPU box, medium size, for two 4–5 day blocks (≈9 rental days), not 14.**
The box is a *clean, isolated clock* first and a GPU second: the app (`phoenix_main`, the RSI
supervisor) is Windows-only, and the local box is the production host — long extractions and
48 h drills must not run on it. The GPU earns its keep on **W7 (llama.cpp rows-RAG)** and
**W6 (the app + 8B during the 48 h drill)**; **W2/W3/W4/W5 are CPU work** and W1 is
CPU-bound unless we port the LLaVA extractor to CUDA (§2.1, optional, 0.5 day).

| item | recommendation |
|---|---|
| OS | **Windows Server 2022/2025** (or Win 11 Pro) — required for `phoenix_main.exe` and the RSI supervisor |
| GPU | **24 GB class**: RTX 4090 / RTX A5000 / L4 / A10G. 48 GB (A6000/L40S) only if two GPU tenants must coexist |
| CPU/RAM/disk | **≥16 vCPU, 64 GB RAM, 500 GB NVMe** (data dir on a second volume) |
| first choice | AWS `g6.4xlarge` (L4 24 GB, 16 vCPU, 64 GB) or `g5.4xlarge` (A10G 24 GB) — Windows AMI, driver included, no host roulette |
| cheaper choice | Paperspace / TensorDock / Vast Windows host with RTX A5000/4090 — 2–3× cheaper, more variance (§1.3) |
| Linux satellite | allowed **only** for W1 + W7 inference; it cannot run `phoenix_main` or the RSI supervisor (§1.4) |
| budget | **≈ $110–370 compute + $20–40 storage/snapshots ≈ $130–410 all-in** (medium, 9 days). Estimates; verify at booking |
| decision this sprint can make | (a) does the row/text projector pass its gate at ≥2 k pairs, (b) does rows-RAG beat text-RAG by 5 pp — **nothing else is allowed to become a "maybe"** |

**Order of work.** The ROI rank is **W4 > W2 > W3 > W1 > W7 > W6 > W5**, but the *schedule* is
set by dependencies: W1 starts first because it feeds W2 and the video verdict; W4 and W3 run
inside the first 48 h alongside it; W7 needs the box to itself before the drill; W6 is
wall-clock-bound (48 h) and must not share the GPU; W5 is assembled locally all week. §2.8 has
the graph and the per-workstream cost.

**Three facts that set the frame** (verified in this tree, not re-measured here):

1. The window-5 row channel is live in production: 4/4 triplets, `context_units_used=16`
   (`m1_fullchain_verification.md` 9/9; `window5_units_empty_fix.md` 20/20 non-empty, `used=16`).
2. Boot is no longer the wedge: WAL maintenance is async and warmup-gated; the 3 h S1
   stability run shows 0 restarts, 0 crashes, 0 WER events
   (`stability_evidence/S1_window5prod_2026-11-24.md`).
3. Every recent "GPU-days" proposal was rejected on data; the only purchase that survived is
   **extraction at scale** (`rsi_readiness.md` §5.2, `next_moves_2026-11-24.md` "do not do yet" #9).
   This plan keeps that discipline: the GPU buys **n**, not improvement.

---

## 1. Instance choice

### 1.1 Why Windows first

`phoenix_main.exe` is a MinGW+MSVC-CUDA build with Win32 service/process code, SQLite WAL, a
PowerShell wrapper and a PowerShell RSI supervisor registered as a Windows Scheduled Task.
There is no Linux build of the app and no Linux port of the supervisor. W1/W2/W3/W4/W5/W7
are Python/C++ and portable; **W6 is not**. A Linux-only rental therefore cannot deliver the
one claim the user actually needs next (a 48 h unattended proof).

### 1.2 Size ladder

| rung | example | GPU | vCPU / RAM / disk | what it is for | est. $/h | est. $/24 h |
|---|---|---|---|---|---|---|
| **S** | budget host, RTX A5000 / 3090 | 24 GB | 8–12 / 32–64 GB / 500 GB | W4 + W3 + light W7; not enough cores for W1 at speed | **0.35–0.80** | **8–19** |
| **M** ← recommended | `g6.4xlarge` (L4), `g5.4xlarge` (A10G), Paperspace/TensorDock A5000/4090 | 24 GB | 16 / 64 GB / 500 GB–1 TB | everything in this plan; 16 cores put W1 at ~1–3 h for 19.2 k frames | **0.50–1.70** | **12–41** |
| **L** | A6000 / L40S / RTX 6000 Ada, `g6e.4xlarge` | 48 GB | 16–32 / 128 GB / 1 TB | only if two GPU tenants must coexist (app + extraction) or 20 k-pair LLaVA matrices need batching | **1.20–3.70** | **29–89** |

**Estimates only** (Nov 2026, on-demand list/street; Windows images often add
$0.10–0.70/h depending on vCPU count; spot/preemptible is 40–70 % cheaper but pre-empts).
Re-check the price at booking and write it into `env.json` (§3.1). A 9-day medium block is
**$110–370** compute; the plan below rents **D1–D9** and can pause the weekend.

Why not L by default: `Llama-3.1-8B Q4_K_M` needs ~5.5–6 GB, the LLaVA ViT-L/14-336 fp32
tower ~1.2 GB + projector ~0.27 GB, the 128-d ONNX encoder and the 880 B audio model are
noise. Two tenants on 24 GB is comfortable; 48 GB buys headroom, not throughput.

### 1.3 Cost model (fill before you click "rent")

| line | estimate | notes |
|---|---|---|
| GPU-hours (medium) | 9 days × 24 h = 216 h, of which ~120 h busy | billing is wall-clock, not busy |
| compute | $110–370 | at $0.50–1.70/h × 216 h |
| boot volume / NVMe | included in most listings; $5–15 if not | 500 GB |
| dataset snapshot | $5–20/mo | 19.2 k frames ≈ 315 MB `frame_means` + 120 MB `live128` + manifests |
| egress (copy-back) | < $5 | copy-back is < 1 GB by design (§3.3) |
| total | **≈ $130–410** | mark every number "estimate" in the ledger |

**Cost per decision.** W1+W2 ≈ 3 days ≈ $40–120 and closes a question that has been re-opened
three times (A4). W7 ≈ 2 days ≈ $25–80 and decides whether the row channel is a retrieval
channel. W6 ≈ 2 days ≈ $25–80 and converts a single lever into an unattended claim. If a
workstream cannot name the decision it closes, it does not get rented time.

### 1.4 The Linux option — what would and would not run

| item | Linux | note |
|---|---|---|
| `llava_signal_matrix.py`, `video_segmentation_corrected.py`, `video_train_head.py` | **yes** | pure Python + ffmpeg + torch/onnxruntime CPU |
| audio env training (`audio_env_decomp_train_v2.py`), `io_train_head.py`, `train_unit_projector.py` | **yes** | numpy/sklearn/torch CPU |
| `llama.cpp` + the patched `llama-server-units2` | **yes, after a rebuild** | `llama_server_mods/apply_patches.sh`; verify `/phx/enc` and `/phx/generate` behave identically before trusting W7 |
| `phoenix_main.exe`, `:5096`/`:5081` app, RSI supervisor, `gpu_preflight.ps1` | **no** | Windows/MinGW+MSVC build, Win32 process model, PowerShell + Scheduled Task; a Linux port is not in scope |
| W6 48 h drill | **no** | the supervisor is PowerShell |

So a Linux box is a **W1/W7 satellite**, not a substitute. If only one OS can be rented:
Windows. If a cheap 4090 Linux host is available and Windows is not, rent Linux for W1 only
and keep W6 on the local box during a declared window — but note that the local box is the
production host, so that path re-introduces the contamination this plan exists to avoid.

### 1.5 What the GPU actually buys here (honest)

| workstream | GPU needed? | what the GPU changes |
|---|---|---|
| W1 extraction | **not by the code as written** — `llava_signal_matrix.py` is CPU-only by design (1.95 s/frame measured). A `--device cuda` port (~0.5 day) would take 10.4 CPU-h → ~15–30 min on a 4090 (estimated), gated on numeric parity vs the 40-clip corrected cache (max abs Δ ≤ 1e-5) | wall-clock and the ability to do 20 k pairs in one sitting |
| W2 A4 train | no | ridge is closed-form seconds |
| W3 audio | no | 60 s training |
| W4 image head | no | 1 k-image A/B is minutes |
| W5 bench | no | item assembly is human/CPU |
| W6 drill | **partly** | the app + 8B must run on the box; RSI itself consumed 17.7 CPU-s and **0 GPU-s** in the 7-task trial |
| W7 rows-RAG | **yes** | 4 arms × 500 q × 2 K short generations; CPU 8B would make this a multi-day run |

**Consequence:** rent for *isolation + one clock + a working llama.cpp*, not for FLOPs. That is
still the right call — but do not describe this sprint as a "GPU capability purchase".

### 1.6 VRAM budget per tenant (24 GB card)

| tenant | est. VRAM | rule |
|---|---|---|
| 8B Q4_K_M `--n-gpu-layers 99`, ctx 2048, `--parallel 3` | ~5.5–6.5 GB | declared; started first |
| LLaVA extractor (if CUDA ported) | ~1.5–2.5 GB | declared; never with a third tenant |
| phoenix sidecar / matrix service | ~0 (CPU) | no allocation |
| RSI private server (if a task starts one) | task-declared, e.g. 2048 MB | `gpu_guard: enforce`, `need_free = request + 1024` |

On 24 GB the guard opens easily; that is the point of renting — the local 6 GB card can never
open a slice (131 MiB free vs ~614 MiB needed, `gpu_efficiency_and_rsi_trial.md` §4.1).

---

## 2. Workstreams (W1–W7)

Common rules for all seven:

* **One artifact + one config per workstream.** No 12-key config diffs (window 5's lesson).
* **Pre-register before running** (`runtime_store/compute/<rental>/prereg/<ws>.json`, template
  in Appendix A); the runner refuses if the prereg is missing or the criteria hash moved
  (the pattern `video_segmentation_corrected.py --mode run` already enforces).
* **Mechanism gate before quality gate.** A run with zero delivered rows / zero applied head /
  zero frames is **invalid**, not negative (the 70/70 incident).
* **Every number lands in the ledger** (`ledger.jsonl`) with the command, tool shas, start/end,
  cost estimate, artifact ids and `decision: keep|revert|null|invalid`.
* **Nothing touches the production host.** On the local machine, ports 5096/5081/8082/8093/8100
  are never contacted; the rented box uses its own loopback (5102 gateway, 5110 matrix,
  8082 8B, 8111 units) and its own `runtime_store`.

### 2.1 W1 — Extraction at scale (video T=32/64, audio frames, LLaVA pairs)

**Question it closes.** Is video segmentation / hub dominance decidable at all on long,
multi-boundary clips — and are there ≥2,000 *distinct* (128-d, 4096-d) pairs to decide A4?

**Data needs.**

* HMDB51: 6,766 clips already local (`runtime_store/datasets/video/hmdb51`). Build **300 long
  clips** by concatenating 4 distinct HMDB segments (3 known boundaries), T=64 at 336 px.
  **Pre-filter:** only clips with ≥64 decodable frames (`ffprobe -count_frames`) — short
  HMDB clips (2 s @ 30 fps = 60 frames) cannot supply 64 distinct frames, and the
  `select` step would be <1. Report excluded clips; never repeat a frame to pad.
* Also build a T=32 set (cheap) so the segmentation claim can be compared at two budgets.
* Audio: FSC (30,043 utterances, already local) + MUSAN (109 h, already local) → 40 ms frames
  (36 features). Cap MUSAN at a stratified 20 h (≈1.8 M frames, ≈260 MB) — do not extract
  109 h for a 4-class model.
* **4096-d rows: store `frame_means` only (N×4096 f32), never the 576×4096 matrices**
  (19.2 k × 576 × 4096 × 2 B ≈ 90 GB). One matrix shard may be kept as evidence.

**Run.**

```powershell
# corrected extractor, per shard (4 shards x 75 clips), fp32 CPU default
python tools\llava_signal_matrix.py --l2-extract --clips 75 --frames 64 `
  --clips-dir D:\phx_data\hmdb51_long64 --shard 0 --num-shards 4 `
  --out-dir D:\phx_data\h2_t64\shards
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

**Acceptance gates (pre-registered).**

| # | gate | threshold | today |
|---|---|---|---|
| W1-a | duplicate fraction, each T=64 clip | **< 2 %** (≥62 distinct/64) and adjacent-duplicate rate reported | 0 % on the 40-clip corrected cache; 83.75 % on the legacy 4096 cache |
| W1-b | `frame_mode="vsync0"` stamp + encoder shas in the npz/manifest | present, and re-extraction reproduces max abs Δ ≤ 1e-5 | validated on 40 clips |
| W1-c | effective distinct pairs for A4 | ≥ 2,000 raw pairs **and** ≥ 1,500 pairs mutually below cos 0.999 (greedy; report the accepted count at 0.9999/0.999/0.995, threshold fixed in the prereg) | 320 raw ≈ 52 distinct |
| W1-d | boundary dataset | 300 clips × 3 known boundaries, 60 held-out clips, boundary frame indices in manifest | none |
| W1-e | segmentation re-test | boundary recall ≥0.70 / precision ≥0.60, pooled B/I ≥2.0, G ≥0.10; dominance drop ≥20 % with CI lower ≥20 % | FAIL at T=16 on single-action clips; H2 is the right test |

**Cost.** ~1–3 h wall on 16 cores (single-thread upper bound is 10.4 h at 1.95 s/frame;
batch scaling on 16 cores is the variable) + 1 h analysis; ≈ $5–15. **Stop rule:** S1.

### 2.2 W2 — A4 projector training + held-out gate

**Question.** Can 128-d meme rows be projected into the 4096-d hidden space well enough to be
delivered (`send128=true`), or is the text-row line dead?

**Data needs.** The W1 pairs: `live128` (N,128) → `frame_means` (N,4096), ≥2,000 diversity-
filtered, clip-grouped folds. Optional 20 k if the box is already paid for. **Text probe
(only if the producer can emit rows):** 200 real text-meme 128-d rows (from `meme_producer` on
project docs on the box) projected and compared to the true hidden row of the same text via
`POST /phx/enc`.

**Run.**

```powershell
python tools\train_unit_projector.py `
  --live D:\phx_data\h2_t64\a4_pairs_2k.npz `
  --out D:\phx_runs\w2\unit_proj_128_4096_2k
# gate read-out: centred cosine, residual R2, clip-grouped CV, global-mean baseline,
# A2 rig: proj vs gold-4096 vs shuffled (tools/unit_row_rig.py)
```

**Acceptance gates.**

| # | gate | threshold |
|---|---|---|
| W2-a | held-out **centred** cosine | **≥ 0.5** |
| W2-b | held-out **residual R²** (off global mean) | **> 0** |
| W2-c | A2 rig, tip placement, K=16 | `acc(proj) − acc(shuffled) ≥ +10 pp`, reported next to `gold-4096` |
| W2-d | honesty | global-mean baseline reported beside every raw cosine; train and held-out disjoint by clip |
| W2-e | text transfer (diagnostic, not a pass) | 200 text-meme 128-d rows, **if** `meme_producer` can emit them on the box (`io.memeProducer.enabled=true`, isolated); projected rows must beat the global-mean baseline. If the producer cannot emit a usable set, record "text transfer untested" and keep `send128=false` for text — do not enable it on a video-only pass |

**Cost.** Ridge is seconds; pair assembly minutes; rig ≈ 1 h; ≈ $2–5. **Stop rule:** S2.

### 2.3 W3 — Audio env 4-class retrain + gating separability gate

**Question.** Does the 4-class env model's command/music separability survive a *larger,
disjoint* word sample — i.e. can the gate be trusted, or is it advisory forever?

**Facts to carry.** The model exists: FSC held-out command recall **0.8241**, 3-class-equivalent
MUSAN accuracy **0.6059** (−1.89 pp vs the 3-class 0.6248); gate at 0.50 keeps **89.9 %** of
true command words and suppresses **75.9 %** of music hallucinations (n=89 true / **29 music**
words; CI [0.218, 0.358]). The music-word sample is the weak point (29 words / 16 clips).

**Data needs.** FSC train split (30 k utterances, local) with speed/pitch/10 dB-noise
augmentation; MUSAN music (660 files); a **new disjoint gate set**: ≥100 music clips (⇒ ≥150
ASR-hallucinated words) and ≥100 FSC test speakers (≥300 true words), ASR with the same local
`wav2vec2-base-960h`. Front-end must stay byte-identical (640-pt Hann, 40 ms hop, 32 mel,
36 features) or the C++ port is invalid.

**Run.** `tools/audio_env_decomp_train_v2.py` (new dir/version), re-run `tools/audio_env_decomp_probe.cpp`
and `tools/audio_env_unit_harness.cpp`; `-fsyntax-only` on touched TUs.

**Acceptance gates.**

| # | gate | threshold | today |
|---|---|---|---|
| W3-a | separability, mean(true) − mean(music), n≥150 music words | **CI lower > 0** | +0.288, CI [0.218, 0.358], n=29 |
| W3-b | balanced accuracy at best threshold | **≥ 0.83** | 0.829 |
| W3-c | true kept / music suppressed at 0.50 | **≥ 0.85 / ≥ 0.75** | 0.899 / 0.759 |
| W3-d | 3-class-equivalent MUSAN accuracy | **≥ 0.6059 − 1 pp** | 0.6059 |
| W3-e | C++ parity on the new model | accuracy Δ = 0, argmax agreement 1.0, max abs Δp < 1e-3 | 0 / 1.0 / 2.7e-4 |

**Cost.** CPU minutes + ~2 h ASR; ≈ $1–3. **Stop rule:** S3. **Licence flag:** FSC is
**CC BY-NC 4.0**; a model trained on it carries a non-commercial review obligation — record it
in the manifest and flag before any product claim.

### 2.4 W4 — Image-head consumer (I3), 1 day

**Question.** Does the deployed 128→128 head, armed behind `io.imageHead`, actually improve
retrieval on 1 k held-out images and fix the `embeddingDim=0` observability hole?

**Data needs.** 1,000 held-out Tiny-ImageNet images (local `tiny-imagenet-200`), 200 "find
similar" queries; the deployed contract
`runtime_store/models/io_train2/20261117_2330/image/head_a_linear128_deploy.contract.json`
(sha256 `3216baa2…`); an **isolated** ConceptMatrix store.

**Run.** Sidecar build with the head compiled (the production exe does not contain the
isolated wiring; `tools/build_parallel.ps1 -Target next`, unique `-OutExe`), then the
isolated A/B: `--frontend-only=1`, port 5102, own `runtime_store`,
`JEPA_IMAGE_VARIANT=video-encoder`, `AI_IMAGE_HEAD_ENABLED=0/1`, 10 repeated requests.

**Acceptance gates.** **+5 pp top-1** on 1 k held-out (0.321 → 0.3785 recorded; deployed
contract 0.377); p95 ≤ 1.1× the OFF arm; deterministic vector on repeat; `applied=1..N`,
`skipped=0`; `imageHead.loaded=true` with the contract sha. **Cost:** 1 day,
~$5–15 including the 22 min sidecar build. **Stop rule:** S4.

### 2.5 W5 — 1k–2k real-sample capability bench (I12)

**Question.** Can the project detect a +0.5 effect at a price it can afford — i.e. is
MDE ≤ 0.3 rubric / 500 chars at n ≤ 1 k reachable?

**Data needs.** 600 text QA + 600 image-retrieval + 400 audio-command + 400 video-segment
items; labels; contamination audit; a known-good vs known-bad arm pair; a null arm.
Assembly is **local CPU work** (D1–D9) — only the pilot evaluation touches the box.

**Acceptance gates.** MDE ≤ 0.3 rubric / 500 chars at n ≤ 1 k; the known +0.5 pair separated
with CI lower > 0; the null pair not separated; κ ≥ 0.6; contamination audit clean (items not
in any training corpus); runtime per eval recorded. **Cost:** ~1 week of assembly + ~1 h
compute; on-box cost ≈ $2–5. **Stop rule:** S5.

### 2.6 W6 — RSI 48 h unattended drill with GPU guard

**Question.** Does the supervisor survive 48 h unattended, with the guard *enforced*, honest
verdicts, and no duplicate work — and does the one active lever (sidecar p95 −22.2 %) reproduce?

**Data needs.** The existing queue (`phoenix-rsi\build\tmp\rsi\queue.json`) extended to ≥12
measurement tasks + ≥1 build task + ≥1 intentional REVERT + ≥1 task that must be **refused**
by the guard. Config (`phoenix-rsi\build\tmp\rsi\rsi_config.json`): `gpu_guard: "enforce"`,
`gpu_max_util_pct: 30`, `gpu_min_free_mb: 4096`, `vram_safety_mb: 1024`,
`heartbeat_sec: 60`, `heartbeat_stale_sec: 180`, `tdr_quarantine_sec: 86400`,
`allow_commit: false`.

**Run.**

```powershell
# RSI lives in the `phoenix-rsi` tree (it dot-sources ..\build\tmp\rsi\rsi_common.ps1);
# keep that layout. Register the onlogon task once, elevated, then start it.
powershell -NoProfile -ExecutionPolicy Bypass -File phoenix-rsi\tools\rsi_register_task.ps1 -Force -RunNow
powershell -NoProfile -ExecutionPolicy Bypass -File phoenix-rsi\tools\rsi_start.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File phoenix-rsi\tools\rsi_status.ps1   # heartbeat, pid, task state
# the drill itself: leave it alone for 48 h; check status twice a day, never edit the queue
```

**Acceptance gates.**

| # | gate | threshold |
|---|---|---|
| W6-a | exposure | **≥ 2,880 min** sampled, heartbeat gap ≤ 3× `heartbeat_sec` |
| W6-b | tasks | ≥ 12 completed, ≥ 1 build task, ≥ 1 honest REVERT, 1 idempotent restart |
| W6-c | guard enforced | 100 % of GPU tasks have a `gpu_guard` ledger field with measured util/free; the oversize task is **REFUSED** (not run, no retry storm) |
| W6-d | failure drill | one injected kill (PID-level) detected by heartbeat and recovered **without duplicating work**; wall ≤ 1.3× serial sum |
| W6-e | no TDR | 0 rows of `nvlddmkm 153` / `Display 4101`; any TDR ⇒ run **UNMEASURED**, quarantine 24 h |
| W6-f | lever | sidecar p95 −22.2 % reproduced with ≥3 repetitions, output-identity gate on temp-0 prompts |
| W6-g | no production touch | 0 connections to 5096/5081/8082/8093/8100; ledger replay byte-identical |

**Cost.** 48 h wall, ~1–2 GPU-hours of real work, ≈ $25–80. **Do not run W7 or extraction
concurrently** — util ≥ 30 % either blocks RSI (guard) or forces `declared` mode, which
invalidates W6-c. **Stop rule:** S6.

### 2.7 W7 — Rows-RAG evaluation on real mission tasks (I1)

**Question.** Do retrieved 4096-d rows placed at the tip answer held-out questions better than
text chunks — at lower token cost?

**Data needs.** 1,000 real project-doc chunks (disjoint from the 500 eval questions);
100 unanswerable questions; 20-question **positive control** using answer-state rows; the
patched `llama-server-units2.exe` (`19c5dc4f…`), 8B Q4_K_M (4.92 GB), private port.

**Run.**

```powershell
# 1) row bank (new thin script, ~0.5 day): final-position 4096-d row per chunk via /phx/enc
python tools\rows_bank_capture.py --chunks D:\phx_data\i1\docs_1k.jsonl `
  --server http://127.0.0.1:8111 --out D:\phx_data\i1\rows.npz
# 2) positive control with the existing rig (answer-state rows, 20 questions, temp 0)
python tools\unit_row_rig.py --mode core --arms no_units,gold,shuffled --limit 20 --out-jsonl D:\phx_runs\w7\control.jsonl
# 3) 4 arms x 500 q x K={8,16}, temp 0, norm 0.55 (new runner: rows_bank + text chunks
#    as the two retrieval sources; reuse unit_row_rig's payload builder and scorer)
python tools\rows_rag_eval.py --items D:\phx_data\i1\questions_500.jsonl --rows D:\phx_data\i1\rows.npz `
  --arms no_retrieval,text_rag,rows_rag,both --ks 8,16 --out D:\phx_runs\w7
```

`tools/rows_bank_capture.py` and `tools/rows_rag_eval.py` are **new tools to write on D5**
(~0.5 day), not existing flags. The existing `unit_row_rig.py` supplies the request shape,
scorer and determinism checks; do not pretend it already has a rows-RAG mode.

Index must be **mean-centred** (raw 4096 cosine is saturated: 0.99 raw vs 0.82 centred).

**Acceptance gates.**

| # | gate | threshold |
|---|---|---|
| W7-a | mechanism | ≥ 95 % of row requests `context_units_used=K`, `skipped=0`, `unit_position=tip`, `tip_repeated=1` |
| W7-b | positive control | reproduces the +26.5 pp answer-state effect (else the harness is invalid, not negative) |
| W7-c | decision | `EM(rows) − EM(text) ≥ +5 pp` with paired CI lower > 0, **or** equal EM at **≥ 20 % fewer tokens** |
| W7-d | safety | hallucination rate on 100 unanswerable not worse than text-RAG; prompt tokens and p95 reported |

**Cost.** ~2 h generation + 1 h analysis on GPU, ≈ $3–8. **Stop rule:** S7.

### 2.8 ROI order and dependency graph

```
W4 (1 d, no data) ──────────────┐
W3 (1 d, existing data) ────────┤
W1 (2 d, GPU/CPU) ──► W2 (1 d) ─┼──► W6 (48 h, needs a quiet box) ──► decisions
W7 (2 d, needs patched server) ─┘
W5 (local assembly, eval D8–D9) ┘
```

| rank | ws | closes | rental $ | dependency |
|---|---|---|---|---|
| 1 | W4 | +5 pp artifact visible or not | 5–15 | sidecar build |
| 2 | W2 | text-row line alive or dead | 2–5 | W1 pairs |
| 3 | W3 | gate trusted or advisory-only | 1–3 | FSC/MUSAN staged |
| 4 | W1 | video question decidable + A4 data | 5–15 | long-clip builder |
| 5 | W7 | rows as knowledge or format-only | 3–8 | patched server |
| 6 | W6 | 48 h unattended claim | 25–80 | quiet box |
| 7 | W5 | powered decisions thereafter | 2–5 | local assembly |

W1 is listed first in the user's order because it unlocks W2 and the video verdict; W4 is the
best **ROI per hour** and should still run on D2, in parallel.

---

## 3. Data flow

### 3.1 What is produced where

| location | contents | lifetime |
|---|---|---|
| `D:\phx_data\` | raw corpora, extracted npz shards, ASR outputs, row banks | box only; snapshotted at teardown |
| `D:\phx_runs\` | run outputs, logs, eval JSONL, metrics | copy-back candidates (§3.3) |
| `C:\phx\` | bundle: tools, binaries, config templates, venvs | box only |
| `runtime_store/compute/<rental_id>/` (local) | `env.json`, `budget.json`, `ledger.jsonl`, `prereg/`, `copyback/` | permanent, versioned, committed as doc evidence |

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
sha256**, producer tool + tool sha, argv, source URL/licence, counts, duplicate audit,
encoder shas, `frame_mode`, and `privacy.contains_raw_personal_text=false`. A sibling
`SHA256SUMS` file is the copy/verify unit.

**Provenance to copy verbatim** (the project already does this well):
`runtime_store/datasets/audio/fluent_speech_commands/provenance.json` and
`musan_extracted/PROVENANCE.json` record publisher, source URL, archive sha256, licence,
paper and extraction counts. Extend the same fields to every new dataset; do not invent a new
schema.

### 3.3 What is copied back (small artifacts only)

| copied | why | size |
|---|---|---|
| `manifest.json`, `SHA256SUMS`, duplicate audits | reproducibility without the data | KB |
| metrics JSON / eval JSONL (W2, W3, W4, W7, W5) | the decision | KB–MB |
| projector `.f32` + `.json` (W2) | the artifact under test | ~2 MB |
| head contract (W4) | already local; copy the A/B summary instead | KB |
| 1 npz shard + 100 sample rows | spot-check the claim | ~20 MB |
| RSI ledger, heartbeat series, stability `summary.json` | W6 evidence | MB |
| `env.json`, `budget.json`, `ledger.jsonl` | cost + provenance | KB |
| **total** | **< 1 GB** | |

Copy with `rclone copy --checksum` or `scp`, then verify `SHA256SUMS` on the local side and
write the manifest sha into `ledger.jsonl`. Never copy an open SQLite/WAL pair; close the app
first or copy `.db` + `-wal` + `-shm` together.

### 3.4 Never copy back

* raw video (HMDB51), raw audio (MUSAN/FSC), the 576×4096 matrices (~90 GB at T=64);
* real mission deliverables, chat transcripts, user audio, `runtime_store/auth/*`,
  `config/edge_devices.env`, any `.env`, provider keys;
* text content of the row bank (keep the bank itself on the box or in the snapshot; rows are
  derived from text and can leak it);
* the 4.92 GB 8B GGUF (it is public; re-fetch).

### 3.5 Avoiding a second rental for the same data

1. **Versioned dataset id + content-addressed shards.** Shard names carry the sha256 prefix
   (`l2_<sha8>.npz`). A re-rent fetches the manifest, compares `SHA256SUMS`, and regenerates
   only missing shards.
2. **Object-storage the datasets at teardown.** 300-clip T=64 set ≈ 0.5 GB; a month of S3/B2
   is ~$1–5. Re-extraction is 1–3 h ≈ $5–15 — storage is cheaper and deterministic.
3. **Snapshot the boot/data volume** if the provider supports it (Paperspace/TensorDock do).
   Record the snapshot id in `ledger.jsonl` next to the dataset id.
4. **Never re-derive a dataset to "check" it.** Verify the manifest sha; re-run the duplicate
   audit from the cached shard (seconds), not the extraction.
5. **Write the "do not re-buy" row** in the ledger when a workstream closes: e.g.
   `A4: closed at 2k, R2<=0; do not re-rent extraction for pairs`.

---

## 4. Schedule (D1–D14, 2 weeks)

### 4.1 Assumptions

* D1 = **Wed 2026-11-25**; the box is rented from D1 09:00 to D9 18:00 (**9 rental days**).
* One GPU operator on the box; the Lead works locally on the CPU-only track.
* The 48 h drill runs **Mon 09:00 → Wed 09:00** (D6–D8) with no other GPU work.
* Weekend D4–D5 is used for automated extraction; the box may be paused Sat night if the
  provider bills by the hour and shards are checkpointed.
* **Local box rule:** CPU-only work that never touches the live gateway (writing preregs,
  assembling items, labelling, analysing returned JSON, docs). No builds, no restarts, no
  sidecars during business hours.

### 4.2 Day-by-day

| day | GPU box (primary) | local CPU-only (parallel) | gate / end-of-day artifact |
|---|---|---|---|
| **D1** Wed 11-25 | First-day checklist (§7) end-to-end: bundle, driver, venvs, 8B, sidecar, RSI once, extraction 2-clip smoke, A4 refit smoke. Record `env.json` | W5 item sourcing (text QA + image queries); W7 question list skeleton | **G0:** W1/W2/RSI smoke green; `env.json` sha-locked |
| **D2** Thu 11-26 | W1 long-clip builder (300 × T=64, 60 held-out) → extraction launch 4 shards; **W4** sidecar build + isolated A/B | W5: 600 text QA items + contamination audit | **G1:** W4 +5 pp A/B summary; W1 shard 0 on disk |
| **D3** Fri 11-27 | W1 extraction continues; W1 128-d segmentation re-test on T=64; **W2** first ridge fit on shard 0 (≥2 k pairs if available); dup audit | W5: 600 image-retrieval items; W7 prereg frozen | **G2:** W1 dup < 2 %; W2 first centred-cos/R² read |
| **D4** Sat 11-28 | W1 T=32 batch + hub/segmentation verdict; **W2** final 2 k fit + optional 20 k; pair-diversity report | W5: 400 audio + 400 video items | **G3:** W2 decision (pass / kill) per S2 |
| **D5** Sun 11-29 | **W7** row-bank capture (1 k chunks) + 4-arm eval start; **W3** retrain + separability on the new 150-word set; **W6** preflight incl. the refuse-negative-control | W5 labelling continues; W7 analysis script ready | **G4:** W7 mechanism gate (≥95 % used=K); W3 CI table |
| **D6** Mon 11-30 | W7 eval completes overnight (finish by 08:00); **W6 drill starts 09:00** (register task, queue frozen, no GPU jobs after 09:00) | W5 power calculation draft | **G5:** drill heartbeat #1; W7 raw results |
| **D7** Tue 12-01 | *drill only* — `rsi_status` twice, no queue edits, no GPU jobs; CPU-only W3 C++ parity | W5 test-retest; decision memo skeleton | **G6:** heartbeat gap ≤ 180 s; 0 TDR |
| **D8** Wed 12-02 | Drill ends 09:00; collect ledger/heartbeat/stability; W2 rig (`proj` vs `gold` vs `shuffled`); W7 CI analysis | W5 pilot eval (known-good vs null) | **G7:** W6 pass/fail; W2 rig table; W7 CI |
| **D9** Thu 12-03 | W5 MDE report; copy-back + verify; snapshot datasets; **release the box** | Final decision memo; ledger close-out | **G8:** 7 decisions recorded; cost actuals |
| **D10** Fri 12-04 | — | Write `decision_2026-12.md`; update this plan's outcome table; no rental | decisions committed to docs |
| **D11–D14** | *conditional only*: re-rent 1–2 days if (a) W1 dup failed and needs one redo, (b) W2 passed and the 20 k fit is worth a coffee break, or (c) W6 needs one clean repeat after an UNMEASURED | docs, ledger, next plan | or teardown |

### 4.3 Dependency gates (what unblocks what)

* **W2 needs W1 shard 0** (D2 evening) for the first fit; the final fit needs all shards + the
  diversity filter (D4).
* **W6 needs a quiet GPU** — it must not overlap W7 or extraction. That is why W7 is D5–D6
  morning and W6 starts after it.
* **W5's eval** needs W4 and W7 outputs; its assembly does not, hence the local track.
* **W1's segmentation verdict** is independent of W2 but shares the same extraction; do not
  re-extract twice.
* **Nothing depends on W3**; it is the flex task if the box is late.

### 4.4 If the schedule slips

Drop in this order: 20 k pairs (W2 optional) → T=32 batch (W1 optional) → W3 → W5 pilot.
**Never** drop the W1 duplicate audit, the W7 mechanism gate, or the W6 guard-enforcement
negative control — those are the three ways this sprint could produce a confident lie.

---

## 5. Safety

### 5.1 GPU tenant rules (binding; from `rsi_fair_gpu_trial.md` §5)

1. **Free minus 1 GB, never total.** Measure `free_mib` with `cuMemGetInfo` immediately before
   *each* allocation. Largest single allocation = `max(0, free_mib − 1024)`. `cuDeviceTotalMem`
   answers "how big is the card", never "how much can I take". `gpu_preflight.ps1` is the
   enforcement path: it reads `nvidia-smi` + the process table (no CUDA context, no allocation);
   when the decision is close, confirm free bytes with `cuMemGetInfo` from a short-lived,
   allocation-free query — never with `cudaMalloc`.
2. **No cudaMalloc probing.** `cuda_mem_probe.py` is **retired on every host**. A
   `CUDA_SUCCESS` above dedicated VRAM is WDDM shared-memory fallback (the probe "succeeded"
   at 8 GiB on a 6 GiB card at 5.74 GiB/s — paging, not resident). Capacity questions are
   answered from the device query.
3. **No managed-memory oversubscription** (`cuMemAllocManaged` > free) on any card that also
   serves a tenant.
4. **One tenant per declared window.** Every GPU task declares `vram_request_mb`; a private
   server starts only if `free − request ≥ 1024`; otherwise **ABORT**, never retry.
5. **Pre-flight every start:** `pwsh -File tools\gpu_preflight.ps1 -NeedMB <n> -NGpuLayers <n> -Ctx <n>`
   (exit 0 ALLOW / 2 REFUSE / 3 unmeasurable = fail-closed). On the rented box use
   `-AllowShare` only for a logged, deliberate co-tenancy test.
6. **Never** run a probe and a new GPU tenant concurrently on a card with < 2 GiB free.

### 5.2 TDR quarantine

* Check `Find-RsiTdrEvent` (Event IDs **nvlddmkm 153** and **Display 4101**) before the window
  and after every GPU step.
* A TDR ⇒ the run is **UNMEASURED** (not "zero", not "failed"); record the event rows in the
  ledger; quarantine the card for `tdr_quarantine_sec` (default 24 h); do not retry as a
  failure.
* A TDR invalidates every concurrent measurement on that card.
* Sampler: out-of-process, one flushed JSON line per sample, plus a pre-window event-log
  snapshot. The 2026-11-22 sampler died at the first reset and lost the post-reset evidence.
* On Windows/WDDM do not raise `TdrDelay` to "make it pass" — it hides hangs and needs a
  reboot; cap `--n-gpu-layers`/ctx/batch instead.

### 5.3 Windows service / agent notes

* **Two different scheduled tasks.** `PhoenixSupervisor` runs the production wrapper
  (`tools\supervisor_longrun.ps1`) — **do not register it on the rented box**. `PhoenixRsiSupervisor`
  runs the RSI supervisor (`phoenix-rsi\tools\rsi_register_task.ps1`, onlogon, elevated once) —
  register only this one.
* **Recycle channel, not kills.** The supervisor never kills the gateway; it writes
  `runtime_store\long_run\recycle.request` and the wrapper recycles *its own child*. No
  `Get-Process phoenix_main | Stop-Process` anywhere (name sweeps kill the wrong instance; the
  repo has already been bitten).
* **Ports.** Rented box: gateway 5102, matrix 5110, llama-server 8082, private units server
  8111. Production ports 5096/5081/8082/8093/8100 are not contacted.
* **WAL/boot.** The wedge is fixed (async WAL maintenance + warmup gate), so a boot takes
  seconds, not minutes; still boot the sidecar with an isolated `runtime_store` and wait for
  `/api/health` before any eval.
* **Single instance.** The wrapper holds a `Global\PhoenixGatewayLoop_<hash>` mutex; do not
  start a second one "to be sure".
* **Agent boundary.** No interactive agent session may be the supervisor's parent; the task
  must survive logoff. Verify with `rsi_status.ps1` after a reconnect, and by PID + start time,
  never by image name.

### 5.4 PowerShell 5.1 quirks (the task runs `powershell.exe`, not `pwsh`)

1. **No `??`, no ternary `? :`, no `-Parallel`, no `-AsHashtable`.** Assume 5.1 syntax in
   anything the scheduled task runs.
2. **`Start-Process -RedirectStandard*` gives a null `ExitCode`** in 5.1. The repo's wrapper
   opens its own handle (`OpenProcess` + `GetExitCodeProcess`) — reuse that pattern; do not
   "fix" it with `$p.ExitCode`.
3. **`ConvertTo-Json` default depth 2 truncates** nested config — always pass `-Depth 20` when
   writing queue/ledger JSON.
4. **TLS:** set `[Net.ServicePointManager]::SecurityProtocol = 'Tls12'` before
   `Invoke-RestMethod` on older images.
5. **Encoding:** 5.1 `Out-File` defaults to UTF-16LE; write JSON consumed by Python with
   `-Encoding utf8` or `[IO.File]::WriteAllText(..., UTF8Encoding($false))`.
6. **Long paths:** enable `LongPathsEnabled` or keep `D:\phx_...` paths < 260 chars.
7. **CIM lag:** `Get-CimInstance Win32_Process` can miss a just-started process; trust the
   recorded pid + `Get-Process -Id`, as the wrapper does.
8. **Execution policy:** per-invocation `-ExecutionPolicy Bypass`; do not change machine policy.
9. **JSON:** `ConvertFrom-Json` returns `PSCustomObject`; dot-access on a missing property is
   `$null`, not an error — use the repo's `Get-RsiProperty` helper.
10. **`Stop-ScheduledTask` / `Start-ScheduledTask`** need the ScheduledTasks module and
    elevation for tasks registered by another user.

### 5.5 Secrets

* Provider API token in an environment variable (`PHX_RENTAL_API`) only; never in the repo,
  `config/`, the queue, the ledger or the bundle.
* Per-rental SSH keypair, passphrase-protected, password auth disabled; `authorized_keys`
  removed at teardown.
* Model-hub tokens (ModelScope/HF): read-only, short expiry, **revoked at teardown**.
* `rsi_config.json` keeps `allow_commit:false`; no credentials in `queue.json`.
* Bundle excludes `.env`, `config/edge_devices.env`, `runtime_store/auth/*`, any DB with user
  rows, `.git`.
* Before copy-back, scan for `(?i)(api[_-]?key|token|password|secret|authorization)`; a hit
  fails the copy, not "warns".
* Teardown: delete the data volume **and** its snapshots, revoke keys, clear shell history
  (`Clear-History`), and note that provider-side backups may outlive deletion.

### 5.6 Data privacy

* **No raw personal text** in any manifest, ledger, copy-back, or dataset id. Manifests carry
  paths, hashes, counts, labels — not content.
* Row banks are derived from text and can leak it; keep project-doc banks on the box/snapshot,
  copy metrics only. Public-corpus banks (HMDB/LLaVA) may be copied.
* Do not use chat logs or user audio as eval items. I1/I12 items come from project docs and
  public corpora.
* Licences: HMDB51 (research use), FSC **CC BY-NC 4.0** (non-commercial review before shipping
  a model trained on it), MUSAN (mixed CC; commercial-use-forbidding content excluded).
  Record the licence in the manifest and re-read it before any product claim.

---

## 6. Stop rules

A workstream closes when its stop rule fires. "More reps", "a bigger n", or "a different
seed" are not follow-ups to a stop rule; they are re-buys.

| # | workstream | stop if | then |
|---|---|---|---|
| **S1** | W1 extraction | duplicate fraction ≥ 2 % after the `-vsync 0` fix, twice; or < 2,000 effective distinct pairs after two diversity-passed batches | video/segmentation line closed; keep the media rows already produced; do not re-rent for video |
| **S2** | W2 A4 projector | residual **R² ≤ 0** at 2 k with the 95 % CI upper bound < 0.05; the 20 k re-test is allowed **only** if the 2 k CI straddles 0, and R² ≤ 0 again closes it; also close on centred cosine < 0.5 | close the text-row line; keep 4096 media rows only; `send128` stays false forever |
| **S3** | W3 audio env | separability CI lower ≤ 0 at n ≥ 150 music words; or true kept < 0.75 at every threshold; or 3-class-equivalent accuracy < 0.5959 | ship advisory-only (I5), no gate; revert to the 3-class model if accuracy regressed |
| **S4** | W4 image head | < 3 pp top-1 on 1 k; or `skipped > 0` / `applied` missing | head stays OFF; one preprocessing fix allowed, then close |
| **S5** | W5 bench | cannot separate a known +0.5 pair, or MDE > 0.5 rubric at n = 2 k, or κ < 0.4 | it is not a bench; fix once for a week or abandon and stop quoting MDE |
| **S6** | W6 RSI drill | any TDR (⇒ UNMEASURED, 24 h quarantine, no immediate retry); 2 consecutive drills with heartbeat gaps > 180 s or duplicated work; any write to a production port | revert to a 24 h claim; the 48 h claim is withdrawn, not "pending" |
| **S7** | W7 rows-RAG | rows-RAG ≤ text-RAG on both K (500 q); a positive-control failure is **invalid**, not negative — fix the harness once, and if the control fails again end W7 with no capability claim | close "rows as knowledge"; keep rows for format/steering (I2); move budget to I3/I4/I8 |
| **SG** | global | three consecutive workstreams return null/negative/invalid | stop renting; write the negative result; re-plan before any further spend |

---

## 7. First-day checklist (fresh Windows GPU box → "able to run W1 + W2 + RSI")

Run in order; each step prints a PASS line. Stop at the first failure — do not "continue and
fix later" (that is how a window becomes UNMEASURED).

**Before renting (local, 1 h).**

1. Write `runtime_store/compute/<rental_id>/{prereg,ledger.jsonl,env.json,budget.json}`;
   `budget.json` cap = the approved amount.
2. Build the bundle `phoenix-bundle-<rental_id>.zip` + `BUNDLE.sha256`: `tools/`, `phoenix_main.exe`
   + runtime DLLs, `config/phoenix.json` (template), stock `llama-server.exe` +
   `llama-server-units2.exe`, the 8B GGUF, LLaVA `vision_tower/model.safetensors` +
   `multi_modal_projector.pt`, the 128-d `additive_jepa/vision_encoder/best.onnx`, the audio
   `env_decomposer.v2.*`, eval item files; the bundle totals ~6–8 GB. **Corpora (HMDB51, FSC,
   MUSAN) are downloaded on the box** with the existing provenance scripts and verified against
   the recorded archive sha256; pre-stage them to object storage only if the provider's ingress
   is slow. **Exclude** `.git`, public models > 6 GB, `auth/`, `.env`, DBs with user rows.
3. Freeze the preregs for W1/W2/W6 (Appendix A) and record their sha256 in `env.json`.

**On the box (D1, ~3–4 h).**

4. Provision **Windows Server 2022/2025**, 24 GB GPU, ≥16 vCPU, 64 GB RAM, 500 GB NVMe; install
   the provider's NVIDIA driver; reboot. Record driver + CUDA + Windows build in `env.json`.
5. `nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv` → card total (e.g.
   `24564 MiB`). **Capacity from the query only; no allocation probe.**
6. Install PowerShell 7 (`winget install Microsoft.PowerShell`), Python 3.11, 7-Zip, Git,
   OpenSSH; `Set-ExecutionPolicy Bypass -Scope Process`.
7. `New-Item -ItemType Directory -Force D:\phx_data,D:\phx_runs,C:\phx`; add Defender
   exclusions for `D:\phx_data` and `D:\phx_runs`.
8. `rclone copy` the bundle; verify `BUNDLE.sha256` (fail closed); record the bundle sha.
9. Python venv: `py -3.11 -m venv C:\phx\venv`; install `torch` (CPU build is enough unless
   the CUDA port is used), `numpy`, `scikit-learn`, `onnxruntime`, `transformers`,
   `soundfile`, `librosa`, `scipy`; pin versions into `env.json`.
10. **GPU preflight (read-only):**
    `pwsh -File C:\phx\tools\gpu_preflight.ps1 -NeedMB 0 -NGpuLayers 0 -Ctx 2048` → exit 0,
    prints measured free/total. Save the tenant log line.
11. **8B server:** preflight `-NeedMB 6500 -NGpuLayers 99 -Ctx 2048`; start
    `llama-server.exe --model D:\phx_data\models\Llama-3.1-8B-Instruct-Q4_K_M.gguf --host 127.0.0.1 --port 8082 --n-gpu-layers 99 --ctx-size 2048 --parallel 3`;
    `Invoke-RestMethod http://127.0.0.1:8082/health` → `{"status":"ok"}`; temp-0 "2+2" → `4`.
12. **App sidecar:** `phoenix_main.exe --frontend-only=1` on 5102 with `AI_*` env pointing at
    8082 and an isolated `runtime_store`; wait for `http://127.0.0.1:5102/api/health`; the
    units delivery counter is read from the units-server stderr
    (`context_units_used=`, `delivery sent= used=`), not from a new endpoint.
13. **Patched units server smoke (CPU, no VRAM):** start `llama-server-units2.exe` on 8111 with
    `--n-gpu-layers 0` (always allowed; no preflight needed) and `POST /phx/enc
    {"content":"The answer is: cobalt"}` → a 4096-d row (length check). On D5 W7 runs the same
    binary with `--n-gpu-layers 99` in its own declared window, after stopping 8082.
14. **Head sidecar (for W4):** `tools\build_parallel.ps1 -Target next -OutExe build\tmp\w4\phoenix_w4.exe`
    (unique name, ~22 min); record the sha; do not overwrite `phoenix_main.next.exe`.
15. **RSI:** `powershell -NoProfile -ExecutionPolicy Bypass -File phoenix-rsi\tools\rsi_register_task.ps1 -Force -RunNow`
    (elevated once); `phoenix-rsi\tools\rsi_status.ps1` → task `Running`, heartbeat fresh; then
    `pwsh -NoProfile -File phoenix-rsi\build\tmp\rsi\rsi_supervisor.ps1 -DryRun -Once` → 0 refused
    tasks, `gpu_guard=enforce` recorded. Confirm `Wait-RsiGpuBudget` has a call site (it is no
    longer dead code) and that the **refuse-negative-control** task is rejected with a measured
    reason.
16. **W1 smoke (2 clips × 64 frames):**
    `python tools\llava_signal_matrix.py --l2-extract --clips 2 --frames 64 --out-dir D:\phx_runs\smoke_w1`
    → npz has `frame_mode="vsync0"`, duplicate fraction 0, `frame_means (2,64,4096)`.
17. **W2 smoke (refit on the existing corrected cache):**
    `python tools\train_unit_projector.py --live D:\phx_data\corrected\matrix_T8_40_vsync0\l2_shard_0.npz --out D:\phx_runs\smoke_w2\proj`
    → reproduces centred cos ≈ **0.273**, residual R² ≈ **−0.028** (tolerance ±0.01). If it does
    not, stop: the pipeline or the numpy/BLAS stack differs from the local one.
18. **Record and lock:** `env.json` gets driver, CUDA, python, torch, GPU total, bundle sha,
    tool shas, price/h, start time, `prereg` shas; append the first `ledger.jsonl` row.
19. **Only then** start D2 (W1 long-clip build). If any of steps 10–17 fails, the box is not
    ready; do not start extraction on an unverified stack.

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
  "prereg_ts": "2026-11-25T01:00:00Z",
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
  "created_utc": "2026-11-26T08:12:00Z",
  "producer": {
    "tool": "tools/llava_signal_matrix.py",
    "tool_sha256": "<sha>",
    "argv": ["--l2-extract","--clips","75","--frames","64","--shard","0","--num-shards","4"],
    "host": "<rental_id>"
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
  "notes": "300 long clips built from 4 concatenated HMDB segments; 3 boundary indices per clip in boundaries.json"
}
```

## Appendix C — cost ledger row

```json
{"ts":"2026-11-26T08:00:00Z","rental":"20261125_win4090","ws":"W1","cmd":"llava_signal_matrix --shard 0","hours":1.2,"rate_usd_h":0.79,"cost_usd":0.95,"artifacts":["h2...@v1"],"decision":null}
```

## Appendix D — numbers to cite, and numbers never to cite

**Cite:** rows-only 55.0/46.0 % vs 0/100 controls (K=16/8), +38/+28 pp; norm 0.55 preserves
53.0/46.0; `used=16` tip delivery 9/9 and 20/20; audio env 0.8241 command recall, gate
0.899/0.759 at 0.50, separability CI [0.218, 0.358]; image head +5.75 pp top-1 (0.3210 →
0.3785) and +6.0 pp top-5; **A4:** corrected 0.273 / −0.028 at 320 pairs; extraction
1.95 s/frame; duplicate 83.75 % legacy vs 0.00 % corrected.

**Never cite as clean:** video segmentation 4/5 PASS, B/I 147, Jaccard 0.982, distinct 0.798,
"88.7 % redundant", LNN "170×", identity 0.00095, "4096 has no boundaries", any 27.6 h TDR
window as a "trial". The corrected values are in `video_segmentation_corrected.md` §5 and
`matrix_vsync_audit.md` §5.
