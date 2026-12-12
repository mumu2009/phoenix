# Decode rate (S1) and MMLU routing (S2) — 2026-12-12

**Scope.** Owner-approved continuation of `doc/v10.1/compute_utilisation_20261211.md` §5:
S2 (MMLU starvation behind the `/phx` gate) first, then S1 (decode 22 tok/s vs the
68.3 tok/s bandwidth roof).  No `compile.bat`, no `git commit`, no restart of the
production processes.  Production state throughout: gateway `phoenix_main` PID 44492
(`:5096`), frontend PID 49560 (`:49560`), GPU `llama-server` PID 15268 (`:8082`,
`--ctx-size 2048 --parallel 3 --threads 8 --n-gpu-layers 99`).  All tests ran against
private sidecars on `:8199`/`:8198`/`:8197` (CPU) or against production *read-only* HTTP.

Tooling written for this round (kept, read-only): `tmp/s2_probe.py`,
`tmp/s2_probe_cpu.py`, `tmp/s1_probe_gpu.py`, `tmp/s1_bench_private.py`,
`tmp/s1_bench_prompt.py`, `tmp/s1_equiv.py`, `tmp/s1_equiv4.py`,
`tmp/s1_text_probe.py`, `tmp/s1_slot_reference.py`.  Logs/JSON: `tmp/s2_*`,
`tmp/s1_*`, `tmp/cpu8199.*`, `tmp/cpu8198_fa.*`, `tmp/cpu8197_fused.*`.

---

## 1. S2 — MMLU does **not** call the gateway; it already calls `:8082/v1` directly

### 1.1 URL audit (the premise was half right)

| caller | URL in code | evidence |
|---|---|---|
| `tools/mmlu_subset_eval.py` | `--base-url` default **`http://127.0.0.1:8082/v1`** (line 16), `OpenAI(base_url=…)` (line 23) | the eval never touches `:5096` and never emits `/phx` |
| `build/tmp/supervisor.ps1` test phase | invokes the script with `--n $testItems` only (no URL) → inherits `:8082/v1` | supervisor.ps1:1512 (pre-patch) |
| production gateway | `:5096` (`/api/chat`, `/api/mission/*`) → `/phx/generate` on `:8082` | `module_overrides/llama_split_backend_client.cpp:1578-1587` |

So **changing the eval's URL to "the llama-server directly" is a no-op**: it is already
on the direct slot path.  The starvation is not URL-level.  `server.cpp` gives one
`/phx/generate` request **exclusive ownership of `ctx`** for its whole loop
(`phx_acquire_exclusive`, `server.cpp:1817-1860`, 4524-4537): while `phx_exclusive` is
set the slot loop "never decodes or clears the KV cache", and a `/phx` request waits
(bounded 30 s) while any slot request is active.  With the supervisor issuing `/phx`
every ~20 s, a `/v1` or `/completion` request only advances in the gaps.  Measured
consequence, same machine, same minute as production `/phx` traffic:

| probe (2026-12-12 ~14:53-15:03) | result |
|---|---|
| `tools/mmlu_subset_eval.py --n 8` (exactly as the supervisor runs it), 300 s cap | **timed out at 300 s, zero score output** |
| server log delta in that 300 s | **1** `POST /v1/chat/completions … 200`, **14** `/phx/generate 200`, 888 `/tokenize` |
| `tmp/s2_probe.py`: 3 × MMLU question on `:8082/v1`, 40 s client timeout each | **0/3 completed** (40.18/40.01/40.01 s) |
| `tmp/s2_probe.py`: `/completion` 16 tokens, 30 s timeout | **0/1 completed** (30.03 s) |
| `tmp/s1_probe_gpu.py`: `/completion` 32 tokens, 90 s timeout | **0/1 completed** (90.24 s) |

That is the S2 root cause with evidence: **the exclusive gate starves every non-`/phx`
request on the same server, so routing MMLU to `:8082/v1` cannot fix it** — only moving
it to a different server (or a gate bypass, which needs a restart) can.

### 1.2 The route that works: a private CPU `llama-server` on `:8199`

Private sidecar (not production, no install): same GGUF blob, CPU-only build
`outsides/llamacpp/build-gcc/bin/llama-server.exe` (version 4753 `733dd8df`),
`--host 127.0.0.1 --port 8199 --ctx-size 1024 --parallel 1 --threads 16 --n-gpu-layers 0`.
It shares no `ctx`, no gate, no GPU with production.

| measurement (while production trained) | before (`:8082/v1`, gated) | after (`:8199/v1`, CPU) |
|---|---|---|
| `mmlu_subset_eval.py --n 8`, 300 s cap | timed out, no score | **completed in 60.5 s**, `baseline mmlu subset: 5/8 = 0.6250` |
| per-question latency | ≥40 s timeout (0/3) | **6.77 s** (110-token prompt) and **10.94 s** (223-token prompt), 8 completion tokens |
| requests served in the window | 1 in 300 s | 8/8 + 2 probes |
| decode rate on the same slot path | gated (unmeasurable) | **3.41 tok/s** (32 tokens, `predicted_per_second` 3.49) |

CPU prefill is ~12-16 tok/s and the 8-token answers dominate, so **40 questions ≈ 5-6
min** (8 items took 60.5 s), comfortably under the supervisor's `EvalMaxSec = 900`; the
timing risk that made
MMLU useless (51.7 % of wall clock, 178 timeouts, zero evidence) is gone.  The CPU
sidecar does consume ~4.8 GB RAM and 16 threads while the eval runs; on this 56-thread
box at 13-25 % load that is acceptable for one 6-7 min test phase per 60-item train
cycle, and it is the *only* way to get MMLU evidence without touching the GPU server.

### 1.3 Supervisor change (applied, still disabled)

`build/tmp/supervisor.ps1` (backup `build/tmp/supervisor.pre_s2_20261212.ps1.bak`):

1. near `$testItems`: comment rewritten, **`$testItems` stays 0** (disabled), and
   `$mmluBaseUrl = 'http://127.0.0.1:8199/v1'` added;
2. test phase: the eval is now gated on `Probe 'http://127.0.0.1:8199/health'` and
   invoked as
   `Invoke-BoundedCommand … -Arguments @($mmluScript, '--n', "$testItems", '--base-url', $mmluBaseUrl)`;
3. the log line now records `url=…`, so a future score is attributable.

String-level diff (the running supervisor keeps its old copy; it reads the script only
at start, so this edit is inert until the next supervised restart):

```diff
-$eval = Invoke-BoundedCommand -FilePath $pythonExe -Arguments @($mmluScript, '--n', "$testItems") -MaxSec $EvalMaxSec -Phase 'mmlu' -Tag 'mmlu'
+$mmluHealth = ($mmluBaseUrl -replace '/v1$', '/health')
+if (-not (Probe $mmluHealth)) {
+    Log ("mmlu skipped: S2 CPU server not healthy at {0} …" -f $mmluHealth)
+} else {
+    …
+    $eval = Invoke-BoundedCommand -FilePath $pythonExe -Arguments @($mmluScript, '--n', "$testItems", '--base-url', $mmluBaseUrl) -MaxSec $EvalMaxSec -Phase 'mmlu' -Tag 'mmlu'
+    …
+    Log "mmlu $($m.Value) (evalSec=$($eval.sec) timedOut=$($eval.timedOut) url=$mmluBaseUrl)"
+}
```

PowerShell parser check: **syntax OK** (0 parse errors).

### 1.4 Staged activation for S2 (not done now)

1. Provision the CPU sidecar *before* enabling (one command; keep it off the GPU):

   ```bat
   START "" /B E:\079\v6.0Alixander\phoenix\outsides\llamacpp\build-s1\bin\llama-server.exe ^
     -m E:\079\v6.0Alixander\phoenix\GGUF_models\blobs\sha256-667b0c1932bc6ffc593ed1d03f895bf2dc8dc6df21db3042284a6f4416b06a29 ^
     --host 127.0.0.1 --port 8199 --ctx-size 1024 --parallel 1 --threads 16 --n-gpu-layers 0
   ```

   (`build-s1` is the sidecar build dir created in §2.4; the existing
   `build-gcc\bin\llama-server.exe` was used for this round's measurements and is a
   drop-in too.)
2. Restart only the supervisor (not the gateway/llama-server) so it re-reads the
   script; set `$testItems = 40` in the same edit.
3. Keep `EvalMaxSec = 900`; a healthy 40-item run is ~5-6 min, and the health probe
   makes a missing sidecar a logged skip, not a timeout.
4. Watch `runtime_store/long_run/mmlu_history.jsonl` for the first new record since
   2026-12-08 and `supervisor.log` for `mmlu … url=http://127.0.0.1:8199/v1`.

**Risks/rollback.** CPU contention during the test phase (bounded to ~7 min/cycle; the
gateway keeps priority by core count, but if round time regresses >10 % set
`$testItems = 0` again — no other change needed); the CPU server's answer quality is the
same 8B Q4_K_M weights, so scores stay comparable to the historical 0.6-0.7 range; if
the sidecar dies, the probe logs a skip and the loop continues.  Rollback = restore
`supervisor.pre_s2_20261212.ps1.bak` (the running supervisor is already the old
behaviour; nothing has been enabled).

---

## 2. S1 — the `inp_out_ids` warning is Phoenix's stage split, not upstream, not a flag

### 2.1 What the warning is

`outsides/llamacpp` is upstream commit **`733dd8df` (2025-02-18)** plus 10 locally
modified files (Phoenix patches: +1 492/-11 lines; `llama_server_mods/phoenix_vendor_733dd8df.patch`).

`llama_set_inputs()` in `src/llama-context.cpp:102-107` warns when the graph has no
`lctx.inp_out_ids` tensor.  At this upstream revision the warning text itself is
upstream (introduced by the `src/llama.cpp` refactor `f66f5829` "llama : refactor
`src/llama.cpp` (#10902)", which replaced the old `GGML_ASSERT` with a warning).  But
the *condition* is created by the Phoenix patch: `build_llama()` in `src/llama.cpp`
returns early for the stage graphs

* `LLAMA_PHX_STAGE_ENC` — returns right after the embedding lookup (line ~1501),
* `LLAMA_PHX_STAGE_DEC` — returns after the final norm + lm_head (line ~1501), and
* `LLAMA_PHX_STAGE_INFER` — returns after the 32-layer stack (line ~1677),

and **only the last transformer layer builds `inp_out_ids`** (`src/llama.cpp:1611-1617`).
ENC and DEC skip that layer, so `lctx.inp_out_ids == nullptr` when `llama_set_inputs`
runs.  Both stages set `batch.logits[i]=1` for every token, i.e. `n_outputs ==
n_tokens`, so the identity mapping the missing tensor would have carried is exactly
what no-op selection means: **the warning is benign and the outputs are correct**.  The
per-token `/phx` loop calls ENC and DEC for every generated token, hence **2 warnings
per token** — measured 97 warnings for a 48-token generation (2.02/token), 36 598
warnings in the last 3 MB of `runtime_state/8b.err.log` (399 `/phx` requests), and the
log file is 793 MB and growing.

**Verdict:** not (a) an upstream issue fixed by updating llama.cpp (upstream has no
stage split, so it never reaches this state); not (b) a launch flag/config problem
(the decode ubatch is 1 token, so batch/ubatch/`--parallel` cannot change
`n_outputs == n_tokens`; table in §2.2); and not (c) a graph-cache bug (this revision
rebuilds the graph on every `llama_decode` — no graph cache exists).  It is **(d) a
Phoenix split-path defect of omission**: two stage graphs legitimately have no
`inp_out_ids`, the warn condition was never narrowed, and *each stage is a separate
`llama_decode` call* — three graphs and three backend synchronisations per generated
token, the structural cost this round set out to measure.

### 2.2 Flag variants can't fix it (measured on a private CPU instance)

Same GGUF, `:8198` vs `:8199`, same binary, 48-token `/phx/generate`, temperature 0:

| flags | `/phx` tok/s | `/completion` tok/s | warnings / 48 tok | verdict |
|---|---|---|---|---|
| `--threads 16 --ctx-size 1024 --n-gpu-layers 0` (baseline) | **2.65 / 2.72** | **3.19** (`predicted_per_second` 3.49) | **97** | reference |
| same + `-fa` (flash attention) | **1.97 / 2.00** | 2.26 (`pred/s` 2.38) | **97** | slower on CPU, warning unchanged |

`--parallel`, `-b/-ub` are structurally irrelevant: decode is a 1-token ubatch, so
`ubatch.n_tokens == n_outputs == 1`; the warning fires inside the stage graph, not at
batch-split time.  `/completion` on the same binary/flags produced **0 warnings**,
which isolates the trigger to the stage path rather than the launch configuration.

The CPU numbers also bound the split's cost there: on the same prompt the split path's
decode is ~2-7 % below the single-graph slot path (decode-only ~3.07 vs 3.14 tok/s,
§2.4), because CPU decode is compute-bound at ~320 ms/token.  On the GPU the same
structure leaves only
~14.6 ms/token of real work at the 68.3 tok/s roof while production measures
**45.5 ms/token (22 tok/s)**, so ~31 ms/token is spent outside the 32-layer GEMV —
the CPU port cannot say whether that is the two extra `llama_decode` calls or something
else (§2.5); it can only rule out the *arithmetic* as the difference.

### 2.3 Sidecar patch (built, not activated)

Applied to the vendored tree (isolated build dir, no install, production untouched):

1. **Warning guard** (`src/llama-context.cpp`, 4 lines): warn only when
   `lctx.n_outputs != ubatch.n_tokens` (i.e. when output-id selection is actually
   required).  Stage graphs are silent, no output changes, upstream full graphs are
   unaffected.
2. **Fused decode step** (`examples/server/server.cpp`, env-gated
   `PHOENIX_PHX_FUSED_STEP=1`, default **off**): when the caller sets
   `return_hidden:false` (production does — `llama_split_backend_client.cpp:1584`),
   replace the per-token ENC→INFER→DEC chain with **one** stock
   `llama_decode(token)` that returns the logits directly.  Same math (same final
   norm + lm_head on the same last-layer hidden state), and it stops the two phantom
   KV cells per token that the ENC and DEC `llama_decode` calls were reserving.  The
   Jacobi/speculative inner loop consumes the already-computed logits instead of
   re-running DEC on the stale hidden state.  `[phx]` log line gains `fused_step=0|1`.
   With the env var unset the decode path is unchanged (only the warning guard
   differs), so the binary can be shipped before it is enabled.

Build:

```
cmake -S . -B build-s1 -G Ninja -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_C_COMPILER=C:/msys64/mingw64/bin/gcc.exe \
  -DCMAKE_CXX_COMPILER=C:/msys64/mingw64/bin/g++.exe \
  -DLLAMA_CURL=OFF -DGGML_NATIVE=ON -DLLAMA_BUILD_TESTS=OFF
cmake --build build-s1 --target llama-server -j 12
```

(CPU-only, MinGW, mirrors the baseline `build-gcc` config: Ninja, Release,
`GGML_NATIVE=ON`.  A CUDA sidecar cannot be exercised: the GTX 1660 SUPER has
**101 MiB free** of 6 144 MiB while production runs, so a second GPU context cannot
start.  The sidecar's *performance* validation is therefore CPU-relative; the GPU
before/after is a staged measurement, below.)

### 2.4 Measurement (private port, same GGUF, same flags)

Two private CPU instances of the same GGUF (the GPU is full, §2.3): baseline
`build-gcc` on `:8199` (old 3-call split), sidecar `build-s1` on `:8197`
(`PHOENIX_PHX_FUSED_STEP=1`, 1-call fused step).  Same prompt for both arms:
"Write a short paragraph about the ocean and the weather:", 64 generated tokens,
temperature 0, `return_hidden:false`, 2 reps.

| arm | port | `fused_step` | `/phx` wall tok/s (2 reps) | decode-only (prefill ~1.0 s removed) | warnings | `[phx]` log |
|---|---|---|---|---|---|---|
| old split (`build-gcc`) | 8199 | n/a | **2.948 / 2.910**, mean **2.929** | ~3.07 tok/s (325 ms/token) | **703** / 10 requests | no `fused_step` field |
| fused (`build-s1`) | 8197 | **1** | **2.813 / 2.897**, mean **2.855** | ~2.99 tok/s (334 ms/token) | **0** | `… fused_step=1 …` |
| stock slot path `/completion` (same servers) | 8197 / 8199 | n/a | — | **3.116 / 3.136 pred/s** (server timings) | 0 | — |

**The fused step is warning-free and CPU-performance-neutral (within 2.5 %, fused
slightly slower).**  Across the whole private-server session the old 8199 binary logged
**703** `inp_out_ids` warnings over 10 `/phx` requests; the fused 8197 binary logged
**0** over the same number of requests (its `[phx]` lines all carry `fused_step=1`).
That is the expected CPU result, and it is the honest limit of a CPU measurement: CPU
decode is compute-bound at ~320 ms/token, so two extra small `llama_decode` calls (an
embedding lookup and a 128 k-vocab GEMV) are ~2-5 % of the token time and cannot show a
CUDA-synchronisation saving.  The warning change is real and is the part that can be
verified without a GPU.

**Greedy equivalence is *not* bit-identical** (4 prompts × 12 tokens, fused vs old
split vs stock `/completion`):

| | vs stock slot path | vs the other `/phx` variant |
|---|---|---|
| fused step | 1/4 prompts exact | **3/4 exact**; 1 prompt diverges after 4 tokens (`#math…` vs `#2 is incorrect…`) |
| old split | 1/4 prompts exact | — |

Both `/phx` variants deviate from stock at the same rate (3/4), at the same points on
2 prompts, so the deviation is dominated by the shared `/phx` prompt path (encode →
hidden → infer), not by the fused per-token step.  On the 48-token memetics prompt the
fused path matched stock for 19 tokens and then **stopped** on the `/phx`
`replays_prompt` guard because the model echoed the prompt title; the old split path
diverged from stock at token 15 and produced 48 tokens.  Net: the fused step is
output-changing on some prompts and must be A/B'd on production-shaped traffic before
it is enabled (it is *not* a transparent refactor).

Production-shaped smoke test of the fused step (same payload keys the gateway sends:
`n_parallel:4`, `parallel_mode:"jacobi"`, `jacobi:1`, `max_tokens:32`, temperature 0):
19 tokens in 5 jacobi rounds, 19 accepted / 2 rejected, no crash, **0 warnings**, text
identical to the non-jacobi fused run.  The jacobi branch consumes the pending logits
from the fused step (no DEC call), as designed.

### 2.5 Why the GPU gap is still unexplained by this measurement — and the staged test

The 2026-12-11 doc attributed 22 tok/s to a per-token graph rebuild.  This round
refines that: llama.cpp at this revision **always** builds a graph per `llama_decode`
(there is no graph cache); what the split path adds is **3 calls per token instead of
1** (ENC, INFER, DEC), two of which legitimately have no `inp_out_ids`.  The CPU
measurement bounds the *compute* side of that at a few percent, so if the GPU deficit is
call overhead it must be host/device and scheduler cost, which a CPU port cannot measure.

The available two-point argument (all numbers measured, but the inference is ours):

| path | CPU (this round) | GPU (production) | GPU/CPU speed-up |
|---|---|---|---|
| prefill (one graph, N tokens) | 12.4-16.2 tok/s | ~190 tok/s (2026-12-11 doc: 300-token prompt + 1 output token = 1.95 s) | **~12-15×** |
| decode (split path) | 3.14 tok/s (pred/s) | **22.8 tok/s** (48 tok / 2.1 s, gate free) | **~7.3×** |

Decode is the same matrices as prefill, so if the GPU accelerated both equally, decode
should be ~3.14 × 13 ≈ **41-48 tok/s**.  It is 22.8.  Either the GPU loses ~2× on
decode relative to prefill, or the CPU baseline overstates GPU-equivalent work — the
fused sidecar is the test that distinguishes these, and it cannot run on this GPU
without restarting pid 15268 (101 MiB free).  **Expected post-activation decode:
roughly 40-55 tok/s if the per-call cost is the cause, unchanged if it is not** — this
is a projection, not a result, and the 68.3 tok/s roof is unlikely to be reached
because Q4_K_M GEMV on a GTX 1660 SUPER does not hit 100 % of peak bandwidth.

### 2.6 Staged activation for S1 (not done now)

1. **Offline check** (no production impact): start `build-s1\bin\llama-server.exe` on a
   spare port, `PHOENIX_PHX_FUSED_STEP=1`, CPU (`--n-gpu-layers 0`); run
   `tmp/s1_text_probe.py` and `tmp/s1_bench_private.py` — require warning count 0,
   `fused_step=1`, and no crash; record any text divergence from the old path
   (§2.4 shows 1/4 short prompts and one prompt-echo truncation) for the A/B.
2. **Binary swap window** (needs the GPU server restart the owner has withheld):
   stop pid 15268, start `build-s1\...\llama-server.exe` with the *same* production
   flags (`-m <blob> --host 127.0.0.1 --port 8082 --ctx-size 2048 --parallel 3
   --threads 8 --n-gpu-layers 99`) and `PHOENIX_PHX_FUSED_STEP=1`; keep the current
   `build-cuda` binary as the rollback image.
3. Measure `/phx/generate` 48 tokens (same prompt as `tmp/s1_text_probe.py`), decode
   tok/s and `nvidia-smi` utilisation; accept only if tok/s ≥ 40 and the gateway's
   `/api/chat` answer text is sane.  Otherwise stop, restore the old binary, clear
   `PHOENIX_PHX_FUSED_STEP`.
4. Phase-2 (optional): also fuse the prompt path (ENC→INFER for the prompt is 2 calls
   per request; negligible vs per-token) and revisit `--parallel`.

**Risks/rollback.** The fused step changes KV-cell accounting (3 → 1 cell per generated
token), which *increases* usable context per slot; a long-context regression is the one
thing to watch (>2 K tokens/request, not exercised by the current 682-token slots).
`return_hidden:true` callers keep the old path automatically (env AND `!return_hidden`).
The fused step follows the stock slot path more closely than the old split, so on
prompts where the model echoes the prompt the `/phx` `replays_prompt` guard can truncate
the answer earlier (observed: 19 vs 48 tokens on the memetics judge prompt) — that is a
visible behaviour change to A/B, not a crash.  Rollback = restart with the unchanged
`build-cuda` binary; no data/config migration is involved.  If only the warning guard is
wanted, it is independent and safe on its own.

---

## 3. What this round did **not** do

* No `compile.bat`, no `git commit`, no restart of PIDs 44492 / 49560 / 15268.
* No GPU-side decode measurement of the sidecar (101 MiB free VRAM); §2.5 is a
  projection, §2.6 step 3 is the measurement to run when a restart window exists.
* No change to `config/phoenix.json`; the fusion is env-gated off.
* The fused step is **not** proven to preserve output; §2.4 shows it is not a
  transparent refactor, so activation needs the A/B in §2.6.

## 4. Corrections to `compute_utilisation_20261211.md`

1. **"MMLU … i.e. through the exclusive gate"** — true in effect, wrong in mechanism:
   the eval already called `:8082/v1` directly; it never used `:5096` or `/phx`.  The
   gate is server-wide (`phx_exclusive` blocks the slot loop), so the URL was never the
   lever; a second server is.
2. **"each token pays a graph rebuild"** — llama.cpp `733dd8df` rebuilds the graph on
   every `llama_decode` unconditionally; there is no graph cache to miss.  The warning
   is the ENC/DEC stage graphs lacking `inp_out_ids`; it is benign and silent once the
   warn condition is narrowed.  The split path's cost is 3 decode calls per token, not
   a caching bug.
3. **"22 → 40-60 tok/s"** — still plausible, but *not* established: the CPU arm shows
   the 3-call structure is only ~7 % on compute-bound hardware, and the GPU side needs
   the staged restart measurement (§2.5/§2.6).  The 68.3 tok/s roof is a bandwidth
   bound, not an achievable Q4_K_M GEMV rate.
4. **"KV cache already in use by 3 slots × 682 tokens"** — the split path also burns
   phantom KV cells per token (ENC at pos 0 and DEC reserve cells the graphs never
   write); that is a context-accounting bug worth its own round.  The fused step removes
   it for `return_hidden:false` traffic.

## 5. Artifacts

| artifact | content |
|---|---|
| `runtime_store/long_run/8b.err.log` | production stderr; 97 warnings/48-token `/phx`, 36 598 warnings in last 3 MB |
| `build/tmp/supervisor.ps1` (+ `.pre_s2_20261212.ps1.bak`) | S2 routing edit, `$testItems` still 0, parser-clean |
| `tmp/s2_eval_stdout.txt`, `tmp/s2_eval_stderr.txt`, `tmp/s2_before.txt` | gated `--n 8` run: no output, killed at 300 s |
| `tmp/s2_probe.py` | 0/3 `/v1` in 40 s each, 0/1 `/completion` in 30 s |
| `tmp/s2_eval_cpu_stdout.txt` | `baseline mmlu subset: 5/8 = 0.6250`, 60.5 s |
| `tmp/s2_probe_cpu.py` | 6.77 s / 10.94 s per question, decode 3.41 tok/s |
| `tmp/s1_bench_private.py` | first CPU arm: `/phx` 2.65-2.72 vs `/completion` 3.19 tok/s; 97 vs 0 warnings |
| `tmp/s1_bench_prompt.py` | same-prompt 64-token arm: old 2.929, fused 2.855, `/completion` 3.116-3.136 pred/s |
| `tmp/s1_equiv4.py` | 4-prompt equivalence: fused 3/4 vs old split, 1/4 vs stock; old split 1/4 vs stock |
| `tmp/s1_baseline_text.json`, `tmp/s1_fused_text.json` | 48-token memetics streams (fused stops at 19 on the replay guard) |
| `tmp/cpu8199.err.log`, `tmp/cpu8197_fused.err.log` | private server logs; `fused_step=1` and zero `is not created` lines |
| `tmp/cpu8198_fa.err.log` | `-fa` flag variant: 1.97-2.00 tok/s, 97 warnings (flag ruled out) |
| `outsides/llamacpp/build-s1/bin/llama-server.exe` | sidecar build (unactivated, 7 749 740 B, 2026-12-12 15:16) |
| `llama_server_mods/phx_fused_step.full.diff` | full uncommitted diff of `server.cpp` + `llama-context.cpp` against upstream `HEAD` (includes the pre-existing Phoenix vendor patch; this round's edits are the `fused_step`/`n_outputs !=` hunks) |
| `outsides/llamacpp` working tree | 10 modified files (Phoenix) + this round's 2-file edit, uncommitted |
