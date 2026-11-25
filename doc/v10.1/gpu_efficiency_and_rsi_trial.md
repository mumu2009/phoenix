# GPU efficiency audit + RSI small-slice trial (v10.1)

**Date:** 2026-11-22, 14:04:29 → 14:24:24 (+08:00)
**Host:** DESKTOP-3HFBT5N · NVIDIA GeForce GTX 1660 (6144 MiB, 125 W cap), driver 621.24, WDDM
**Scope:** read-only audit of the live production stack, plus one isolated RSI trial on a private slice.
**Rules honoured:** no git commit; no production process stopped or restarted by this work; unique
ports/outputs; every private process stopped and verified gone.

---

## 0. Integrity of the measurement window

| item | start PIDs (14:04) | end PIDs | note |
|---|---|---|---|
| gateway :5096 | 1232 | 1232 → **44208** | restarted at 14:24:46 by the *other* agent's window-5 restart |
| :8082 8B (CUDA, ngl=99) | 30836 | 30836 → **39068** | restarted at 14:24:38, same args |
| :8093 coder (CPU, `-ngl 0 -dev none`) | 51624 | 51624 | untouched |
| :8100 granite (CPU, `-ngl 0 -dev none`) | 17624 | 17624 | untouched |

Every GPU number below was sampled **before** 14:24:38 and is attributable to one process
(PID 30836). The audit detected the restart by watching the listening socket change owner and
stopped there; the restarted servers were not probed beyond `/props` and `/health`.

Two facts already follow from the process table:

* **:8093 and :8100 do not use the GPU at all** (`--n-gpu-layers 0 -dev none`). The 6 GB card has
  exactly **one** tenant, so there is no VRAM competition between servers.
* The GPU is not shared with the other agents' CPU work; all CUDA traffic is `llama-server :8082`.

**Post-window observations (not part of the measurements, reported for awareness):**

* A stale `llama-server.exe` from 2026-11-21 14:56 (PID 13216, 462 KB working set) is still resident
  but listens on no port and holds no CUDA context — an orphan from an earlier session, not killed
  by this audit.
* At 14:32:02 another agent started a CPU-only server on **:5102**
  (`build-cuda-units`, `--n-gpu-layers 0 -dev none --threads 16`). It does not change the GPU
  tenant count; at 14:32 the card still had exactly one compute app (PID 39068) at 82 % / 5837 MiB.

---

## 1. Question 1 — is GPU utilisation sufficient?

**Answer: yes in capacity terms, no in shape.** The card is bimodal: it runs at 100 % for tens of
seconds and then idles at 1–2 %. Over 20 minutes the mean is **43.0 %**, and 53.9 % of all samples
are below 10 % utilisation. There is no spare GPU capacity *during a burst* (the queue saturates),
and roughly half the wall-clock time the GPU is doing nothing at all.

### Table 1 — 438 nvidia-smi samples, 2 s cadence, 1195 s

| metric | mean | median | p05 | p95 | min | max |
|---|---:|---:|---:|---:|---:|---:|
| util % | **43.0** | 2.0 | 1.0 | 100 | 1 | 100 |
| power W | 54.8 | 37.5 | 36.4 | 116.1 | 36.1 | 130.7 |
| SM clock MHz | 1688 | 1530 | 1530 | 1890 | 1530 | 1890 |
| VRAM used MiB (of 6144) | **5837** | 5840 | 5789 | 5862 | 5789 | 5872 |

### Table 2 — utilisation distribution

| bucket | share of samples |
|---|---:|
| util ≥ 90 % | **38.8 %** |
| 50–90 % | 5.7 % |
| 10–50 % | 1.6 % |
| util < 10 % | **53.9 %** |

* Idle runs ≥ 10 s: **11**, totalling **583 s = 48.8 %** of the window; longest single idle **78 s**.
* Active runs ≥ 90 %: **13**, totalling **409 s = 34.2 %**; longest **48 s**.
* Power tracks the util curve: 37 W idle (P2, 1530 MHz) vs 116 W p95 and 130.7 W peak under
  prefill (the 125 W cap is being hit, so prefill phases are power-limited as well as
  bandwidth-limited).

### Table 3 — per-process attribution (GPU Engine counters, 136 samples)

| owner | mean engine % of wall | share |
|---|---:|---:|
| `llama-server.exe` PID 30836 (CUDA engine) | **41.5** | **82.6 %** |
| all engines, all processes | 50.2 | 100 % |
| `dwm.exe` (desktop compositing, 3D) | 1.3–2.2 (peaks 10–13 on window moves) | ~4 % |

`nvidia-smi pmon` reports `-` for per-process SM% and `[N/A]` for per-process VRAM on this WDDM
driver, so attribution was done with `\GPU Engine(*)\Utilization Percentage`. Because :8082 is the
only compute app, **100 % of inference GPU time belongs to it**.

### Table 4 — the utilisation is real work, not spin

| quantity | value |
|---|---:|
| llama-server busy time (Σ prefill + decode from its own logs) | **418 s** |
| wall time of the same 960 s token window | 960 s |
| busy share of wall | **43.5 %** |
| measured GPU util (overlapping 1195 s window) | **43.0 %** |
| difference | **0.5 pp** |

A 0.5-point gap between the server's self-reported compute time and the GPU's util counter means
there is **no hidden consumer and no busy-wait**: the GPU is "utilised" exactly when a request is
being served. Utilisation is therefore *sufficient but bursty* — the bottleneck between bursts is
the serialized mission/hint cadence, not the card.

---

## 2. Question 2 — is each unit of compute doing useful work?

**Answer: partly. The kernel-level efficiency is good; the request mix is wasteful.** Decode runs at
the memory-bandwidth roofline, but **72.8 % of GPU-busy time is prefill** to produce ~10 tokens, the
GPU is idle 48.8 % of the time, and only about **6 % of the tokens the GPU processes reach a caller
as kept output**.

### Table 5 — token flow (960 s, 192 × 5 s windows)

| quantity | value |
|---|---:|
| requests served by :8082 | 302 (0.31/s) |
| prompt (prefill) tokens | 35,087 |
| generated (decode) tokens | 3,135 |
| GPU busy | 418 s — prefill 304.5 s (**72.8 %**), decode 113.5 s (27.2 %) |
| generated tokens per wall second | 3.27 |
| processed tokens per wall second | 38.8 |
| **generated tokens per busy GPU-second** | **7.5** |
| processed tokens per busy GPU-second | 91.4 |
| **generated tok/s per util-%** | **0.076** |
| **processed tok/s per util-%** | **0.925** |
| prompt : generation ratio | **11.4 : 1** |
| GPU time per request | 1.38 s |
| mean prompt / generation | 116 tok / 10.2 tok |

Meanwhile the **CPU-only** coder on :8093 served 21 requests and produced **6,267 generated tokens**
in the same window — **2.0× the GPU's entire generated output**. The GPU is doing the small,
repetitive work; the heavy generation is on the CPU.

### Table 6 — prefill/decode cost model (linear fit, 524 request/response pairs)

| component | fit | median rate |
|---|---|---:|
| prefill | `ms = 20.9 + 8.532 × prompt_tokens` | **114.6 tok/s** |
| decode | `ms = −248.9 + 57.9 × gen_tokens` (fixed ≈250 ms/request) | **38.5 tok/s** |

Decode at 38.5 tok/s is the bandwidth roofline for a 4.9 GB Q4_K_M model on this card
(4.9 GB × 38.5/s ≈ 189 GB/s ≈ the 192 GB/s spec), i.e. **decode is as efficient as the hardware
allows**. Prefill at 114.6 tok/s (8.5 ms/token) is the expensive part. Re-fitting on the restarted
server's fresh log reproduces 8.544 ms/token, so the model is stable.

### Table 7 — what the GPU actually serves (14:05:18 → 14:22:48)

| endpoint | calls | share | nature |
|---|---:|---:|---|
| `/v1/chat/completions` | **320** | **92.0 %** | frontend hint summary ("describe the conversation in one sentence", `max_tokens=32`) |
| `/phx/generate` | 24 | 6.9 % | split/unit pipeline (mission path) |
| `/completion` | 4 | 1.1 % | text fallback |
| **slot releases with `truncated = 1`** | **0 / 524** | **0.0 %** | — |

### Table 8 — the 682-token slot: safe today, but the context is starved upstream

* `/props` reports **`n_ctx = 682`** per slot (`--ctx-size 2048 --parallel 3`), confirmed on both the
  old and the restarted server.
* Measured prompt sizes: mean **116 tokens**, p95 **223**, max **352** → the largest live prompt uses
  **51.6 %** of the slot. **Truncation rate at the server is 0 %.**
* The "p95 ≈ 8.5 k chars ≈ 2,100 tokens" prompt never reaches the card: the gateway logs
  `causal_prefix_chars = 71–117` (i.e. **~100 chars ≈ 30 tokens**) while the mission deliverable can
  reach 60,806 chars (`stage=enter deliv=60806`). So the context is being cut **client-side, silently**,
  before the slot limit is ever tested. That is context starvation, not slot truncation — and it
  explains why replies read as generic.
* `module_overrides/llama_split_backend_client.cpp` defaults its own budget to **3584 tokens**
  (`ctxBudget`, L1452-1459) while the server slot is **682** — a latent 5.2× mismatch that would
  silently drop tokens if a long prompt ever reached this path.

### Table 9 — are generated tokens consumed? (mission path)

| quantity | value |
|---|---:|
| `replyLen` (generated chars) | n=35, mean 264, median 127, p95 1163, max 1234 |
| `unique-cut` keep ratio (Σ kept / Σ from) | **0.754** over 50 deliberations |
| deliberations keeping < 50 % | 3 / 50 (0.0, 0.118, 0.484) |
| `file-edit` delivered chars | n=33, median 182, p95 448 |
| `wrote-return deliv=` | **0 for all 16** file-edit deliberations |

So on the mission path **≈75 % of generated characters survive** the dedupe/paragraph filters, and
the returned answer is empty while the file artifact carries the text. On the hint path (92 % of
calls) the one-sentence answer is returned but regenerated every ~3.2 s.

### Table 10 — waste, quantified

| # | waste | measurement | cost |
|---|---|---|---:|
| 1 | **Prefill-dominated micro-requests** | 116-token prompts → 10-token answers, 11.4:1 | **72.8 % of GPU busy time** |
| 2 | **No KV reuse** | `textCompletionFallback` posts `"cache_prompt": false` (copy L795); `/phx/generate` ignores `id_slot`; 0 prompt evals show a cached prefix | every mission call re-prefills its whole prompt at 8.53 ms/token |
| 3 | **Batch = 1 decode** | 0.31 req/s × 1.38 s = **0.43 requests in flight on average** → `--parallel 3` almost never batches; each decode step streams 4.9 GB for one token | achieved 27.6 tok/s while busy vs 38.5 roofline (−28 %) |
| 4 | **GPU idle between ticks** | 583 s of 1195 s < 10 % util | **48.8 % of wall** |
| 5 | **Hint regenerated every ~3.2 s** | 320 calls, 92 % of traffic, ~1.15 s GPU each; 420 prompt-lengths had **0 consecutive repeats** (keywords change every poll, so exact-match dedupe cannot help) | **~90 % of GPU busy time** on one-sentence hints |
| 6 | **Duplicated request paths** | `/phx`→`/completion` fallback fires on failure (`L1520`); observed fallbacks/timeouts in window: **0** | 0 today, doubles prefill when it fires |
| 7 | **VRAM competition** | only one GPU tenant; :8093/:8100 are CPU | 0 |

### The single number for Question 2

Per busy GPU-second the card processes **91.4 tokens**, emits **7.5** of them, and ~75 % survive
the caller's filters → **≈5.6 kept output tokens per GPU-second**, i.e. **≈6 % of processed tokens
become output the caller keeps**. Per unit of utilisation the useful yield is **0.076 generated
tokens/s per util-%** (0.925 processed tokens/s per util-%).

---

## 3. The one cheap fix (implemented in the copy) + measured ranking of alternatives

**Implemented** — `phoenix-rsi/module_overrides/llama_split_backend_client.cpp` (copy only; the
production tree was mid-restart by another agent and was left untouched):

```cpp
- json payload = {{"prompt", formattedPrompt}, {"n_predict", ...}, {"stream", false},
-                 {"cache_prompt", false}};
+ const bool cachePrompt = phoenix::resolveConfig<bool>(
+     "main.inference.cachePrompt", true, "AI_LLAMA_CACHE_PROMPT");
+ json payload = {{"prompt", formattedPrompt}, {"n_predict", ...}, {"stream", false},
+                 {"cache_prompt", cachePrompt}};
```

Why this one: the mission prompt is deliberately ordered static-prefix-first *so that the slot KV
cache hits* (documented in the v8.x perf notes), and then the transport hard-coded
`cache_prompt=false`, defeating the design. Revert = `main.inference.cachePrompt=false`, one config
value, no code change. **Caveat, stated honestly:** in this window only 4 calls used `/completion`,
so the measured in-window win is ≈0; the value is for interactive multi-turn chat, where the whole
history is otherwise re-prefilled each turn. It was **not compiled** in this window (building would
have stopped the live llama-server), so it is an unverified source edit pending the next build.

**Measured alternatives (both rejected on data, not opinion):**

| candidate | measurement | verdict |
|---|---|---|
| Route the hint summary to :8100 granite (CPU) | private granite 1B, same payload: **3.3–4.1 s** vs **1.15 s** on the GPU, and it hit the 32-token cap mid-sentence (`…optimizers,`) | **reject** — 3× slower, truncated output |
| Cap the hint keyword payload | 449 kw-chars → 146 prompt tokens; 215 → 90 tokens (linear). At 8.53 ms/token a 300-char cap saves ~0.14–0.5 s/call | marginal (−11…−25 % GPU/call) for a real fidelity loss |
| Enable KV reuse | prompts had **0 consecutive repeats** in 420 samples → exact-prefix caching cannot hit on the hint path | no win for the dominant path |

**Highest-value fix that I did not implement** (needs the poller, which is not in the repo and
production is read-only): stop regenerating the hint every ~3.2 s. It is 92 % of requests and ~90 %
of GPU busy time; a 30 s cache would take mean utilisation from ~43 % to roughly ~12 % with no loss
of information (the sentence is a one-line hint).

---

## 4. Question 3 — running RSI on a small GPU slice

### 4.1 The slice was refused by the guard, with numbers

| quantity | value |
|---|---:|
| VRAM free at allocation attempt | **131 MiB** (5836 used of 6144) |
| smallest viable slice: granite 1B, `--n-gpu-layers 16` | **~614 MiB** (19.6 MiB/layer + ~300 MiB CUDA context/compute buffers) |
| deficit | **~483 MiB (4.7× the free VRAM)** |
| guard (`util<30 % ∧ free≥2048 MB`) | **never satisfied** — util was 89 % at the attempt |

`slice_attempt.json` records the refusal. Taking VRAM from a live 8B server on a 6 GB WDDM card
would risk paging the production model out; that is exactly the "never touch production" line, so
the allocation was not forced.

### 4.2 The trial itself (private ledger, existing queue)

Ran `rsi_supervisor.ps1` against the **existing** `build/tmp/rsi/queue.json` with a **private
ledger** (so the production ledger/state were not polluted), `-MaxSeconds 780`, guard config set to
`util<30 %, free≥2048 MB` for the run (restored to 80 %/1024 MB afterwards).

| task | verdict | duration | metric | value / threshold |
|---|---|---:|---|---|
| T000-harness-smoke | **KEEP** | 187.5 s | smoke_ok | 1 / ≥1 |
| T001-matrix-delivery | **KEEP** | 16.2 s | matrix_delivery_rate | 1.00 / ≥0.90 |
| T002-tick-p95 | **KEEP** | 21.9 s | mission_tick_p95_ms | 80,740 / ≤85,000 |
| T003-gtest-green | **KEEP** | 16.2 s | gtest_passed | 40 / ≥40 |
| T004-audio-env-gate | **KEEP** | 56.3 s | audio_env_balanced_accuracy | 0.8287 / ≥0.80 |
| T005-extraction-dup | **KEEP** | 16.2 s | extraction_duplicate_fraction | 0.017708 / ≤0.02 |
| T006-negative-control | **REVERT** | 16.5 s | extraction_duplicate_fraction | 0.017708 / ≤0.01 |

**7/7 completed · 6 KEEP · 1 REVERT · 330.8 s of task time** inside a 780 s run (T000 is 170 s of
deliberate sleep in its build step; the real gates are 16–56 s each).

### 4.3 Did RSI consume the GPU?

| quantity | RSI window (14:13:42–14:24:24) |
|---|---:|
| GPU util before RSI | 42.8 % |
| GPU util during RSI | **43.3 %** (Δ +0.5 pp — noise; production load varies on its own) |
| new CUDA process during RSI | **none** |
| RSI CPU consumed | **17.7 CPU-seconds** |
| max concurrent RSI processes | 3 |
| RSI GPU-seconds | **0** |

**RSI consumed CPU only.** It never touched the GPU, and the production utilisation curve is
statistically identical with and without it.

### 4.4 Does RSI "work" in a small-slice setting? Honest verdict

What works: the scheduler, per-task timeout, pre-registered metric, KEEP/REVERT decision, tag,
rollback, ledger, replay bundle, and heartbeat all function unattended — 7 tasks, 6 KEEP, 1 honest
REVERT (the negative control correctly refuses a metric that cannot meet its threshold even though
the same value *passes* the looser T005 gate). That part is genuinely "this easy".

What breaks / what is not real:

1. **The guard is decorative.** `Wait-RsiGpuBudget()` exists in `rsi_common.ps1` but has **no call
   site** in `rsi_supervisor.ps1`; `gpu_guard: "declared"` records the numbers in `env.json` and
   never samples them. In a genuinely shared-GPU box RSI would run straight through the guard.
2. **There is no small slice to give it.** On a 6 GB card that is already 95 % full there is no
   headroom: the guard can never open, and the GPU never enters the loop.
3. **No real active lever yet.** Every queued task is a *measurement/regression gate over frozen
   evidence* (noop build/test + an eval script over a recorded trace). RSI proves it can measure and
   decide; it does not yet modify weights or code and re-measure a live capability. "KEEP" here
   means "the frozen metric still passes", not "the system improved".
4. **The smoke task is a 170 s sleep**, not compute — the 187.5 s T000 mostly measures the harness's
   patience, so "T000 passed" is not evidence of throughput.
5. **Non-stationary production traces**: T002's p95 (80.7 s) is from a frozen trace, while the live
   gateway's burst pattern (43 % mean util, 0.43 requests in flight) moves underneath it. Gates over
   frozen traces cannot see the live regressions documented in §2.
6. **The RSI run touched shared repo state**: `heartbeat.json`/`pid.json` were written by the trial
   supervisor (it now reads `status: stopped`, pid 53640). The ledger was private
   (`tmp/gpu_audit_.../rsi_trial_ledger_*.jsonl`), and `state.json` was not created.

**Bottom line for Q3:** RSI is easy to *run* and honest in its verdicts, but on this machine it is a
CPU-only measurement loop: the "small GPU slice" does not exist, the GPU guard is not enforced, and
none of the queued tasks exercises an active lever. Calling that "RSI works on a GPU slice" would be
false; calling it "the harness works, the GPU part is still unbuilt" is accurate.

---

## 5. Answers in one line each

1. **Is GPU utilisation sufficient?** Capacity-wise yes — it saturates at 100 % during bursts and is
   power-capped at 130.7 W — but it is idle **48.8 %** of the time with a **43.0 %** mean: the shape
   is bad, not the size.
2. **Is the compute doing useful work?** The kernels are efficient (decode at its 38.5 tok/s
   roofline), but the request mix is not: **72.8 %** of busy time is prefill for ~10-token answers,
   batching never engages (0.43 requests in flight), no KV cache is reused, and only **≈6 %** of the
   tokens the GPU processes become output a caller keeps.
3. **Does RSI work on a small slice?** The harness does (7/7 tasks, 6 KEEP, 1 REVERT, 0 GPU-seconds,
   17.7 CPU-seconds); the GPU part does not — the slice was refused (**131 MiB free vs ~614 MiB
   needed**) and the guard is declared but never enforced.

---

## 6. Artifacts

| path | contents |
|---|---|
| `tmp/gpu_audit_20261122_140405/prod_pre.csv` | 438 × 2 s GPU samples (util, VRAM, power, clocks) |
| `tmp/gpu_audit_20261122_140405/eng_pre.csv` | per-process GPU Engine attribution |
| `tmp/gpu_audit_20261122_140405/tokwin_pre.csv` | 5 s token windows from server logs |
| `tmp/gpu_audit_20261122_140405/rsi_tree.csv` | RSI process-tree CPU samples |
| `tmp/gpu_audit_20261122_140405/slice_attempt.json` | the refused GPU-slice allocation |
| `tmp/gpu_audit_20261122_140405/rsi_trial_ledger_20261122_141340.jsonl` | private RSI ledger (7 tasks) |
| `tmp/gpu_audit_20261122_140405/final_analysis.json` | machine-readable tables above |
| `tmp/gpu_audit_20261122_140405/parse_logs.py`, `analyze.py` | reproducible parsers |

Private processes were stopped and verified: port 18100 closed, private llama-server gone, RSI
supervisor exited (max-seconds), `rsi_config.json` restored to 80 %/1024 MB.
