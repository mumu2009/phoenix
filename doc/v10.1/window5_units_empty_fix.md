# Window 5 — `phx/generate: empty text` with tip-placed unit rows

Status: **FIXED in source, reproduced and verified in isolation (CPU only)**.
Date: 2026-11-23 (Asia/Shanghai).  Scope: sidecar workstream; **no production
process was stopped, restarted or rebuilt**, `compile.bat` was **not** run, no
git commit was made, no GPU memory was allocated.

## 0. TL;DR

* With `io.matrix.unitPosition=tip`, the vendored server merges
  `[all text hidden rows, unit rows, last text hidden row]` and samples from the
  repeated last row (`server.cpp:4629-4637`).
* The production prompt ends in a sentence-final `.` (token **13**).  After
  **8–16 real media gist rows** the first-step argmax at that repeated tip is
  `<|eot_id|>`: **EOS logit 16.849, rank 0** (vs **3.833** for the same prompt
  text-only and **4.024** for prepend).  `sample_logit()` returns EOS,
  `is_stop()` breaks before committing any token, and `/phx/generate` returns
  `text=""` with `context_units_used>0`.
* The gateway maps that to `phx/generate: empty text`, returns before logging
  `context_units_used`, and falls back to `/completion` (units silently lost).
  This is not a stop-string, pack or Jacobi effect: pack off / group_n=1 /
  Jacobi off / n_parallel=1 / temp 0 all still produce empty text.
* Fix: for unit-bearing **tip** requests, append one short generation cue
  (newline by default) to the prompt before the first call.  The repeated tip is
  then a continuation state, not sentence-final: EOS logit drops to **1.186**
  (rank 17549) and generation starts with `The`.  The change is flag-gated and
  never applies when there are no unit positions or placement is not tip.
* Acceptance (CPU, exact window-5 pooled rows, production payload):
  **20/20** requests `ok=true`, non-empty, `context_units_used=16`; guard-off
  control **5/5** `ok=false, empty text`; text-only control byte-identical
  (9/9, `ee1bb6b8…`).

## 1. Safety / environment

| item | value |
|---|---|
| GPU | GTX 1660 SUPER 6 GiB, **62–106 MiB free** during the whole session |
| GPU allocations by this workstream | **none** (server binary is a CPU-only build, `GGML_CUDA=OFF`) |
| private server | `127.0.0.1:5102`, CPU-only, 8B Q4_K_M, `-ngl 0`, ctx 4096, 1 slot |
| production | `:5096` gateway and `:8082/:8093/:8100` llama-server were only read.  The gateway `phoenix_main` pids changed during the session (see §9); no `phoenix_main` was started or stopped by this workstream. |
| build | no `compile.bat`; only a sidecar `llama-server` rebuild (one TU + link) and two sidecar harness binaries |
| network | harness only talks to `127.0.0.1:5102` |

CPU sidecar server provenance (rebuilt 2026-11-23 19:45 from the **current**
vendor tree, `examples/server/server.cpp` mtime 2026-11-22 10:30:54):

```
build/tmp/token_crash/llama_build/bin/llama-server.exe
  build 4753 (733dd8df), x86_64-w64-mingw32 gcc 16.1, GGML_CUDA=OFF
  sha256 84F33C5BE64C56586D4B7F48DF3C0394AE19F53BACCCE7C28619AC53FAF60F46
  copies to build/tmp/tipfix_20261123/llama-server-cpu-units.exe
```

No CUDA runtime is linked (`objdump -p`: ADVAPI32, libgcc, KERNEL32, msvcrt,
libwinpthread, libstdc++, WS2_32, libgomp; no `ggml-cuda.dll`/`cudart`).
The 8B weights are mmap'ed (4.7 GiB host RAM; KV 512 MiB; compute 296 MiB).

## 2. Reproduction (CPU sidecar, no production)

### 2.1 Server-level

`build/tmp/tipfix_20261123/bisect2.py` sends `/phx/generate` with the captured
production prompt (`build/tmp/unit_rows_trace/capture2/raw_0003.json`, 707
chars, ends `… and develop.`) and 16 real 4096-d rows.

```
03_tip16_cold             used=16 ntok=0  tip=1 pack=0
04_tip16_packoff          used=16 ntok=0  tip=1 pack=0
05_tip16_prod_packoff     used=16 ntok=0  tip=1 pack=0 spec=1
06_tip16_nopack_jacobi    used=16 ntok=0  tip=1 pack=0 spec=1
07_tip16_pack_npar1       used=16 ntok=0  tip=1 pack=72
08_tip16_packonly         used=16 ntok=0  tip=1 pack=72
09_tip16_prod_temp0       used=16 ntok=0  tip=1 pack=72 spec=1
11_tip8_prod              used=8  ntok=0  tip=1 pack=68
12_tip2_prod              used=2  ntok=36 tip=1 pack=65
13_prepend16_prod         used=16 ntok=48 tip=0 pack=71
```

### 2.2 Gateway function level (the exact failing code path)

The harness compiles the **real** `module_overrides/llama_split_backend_client.cpp`
(fixed working tree or `git HEAD` baseline) into a standalone driver and calls
`phoenix::v7::unitIterationPipeline()` 1–20 times against `:5102`.

The request is the **exact window-5 pooled payload**:

* 2 packets, each the real 576-row matrix from the window-5 probe attachments
  (`8a161de81854a58fbd7c000b8ba89c24`, `cf60ddc88160e3de73e5c346478f08bc`);
* gateway-side dedup (cos 0.99: 57 / 103 rows dropped), gist K=8 (1 global mean
  + 7 block means), each row scaled to norm 0.55 → **8 positions per packet =
  16**; the harness sends those 8 rows, so the gateway's `K>=rows.size()`
  identity branch reproduces them exactly;
* content = captured production prompt; options: `pack_prompt=1, group_n=2,
  ngram_merge=2, ngram_protect_last=16, n_parallel=4, parallel_mode=jacobi,
  speculative=1, unit_position=tip`, temp 0.0 (and 0.429 separately),
  `top_p=0.885`, production `stop` list;
* `AI_IO_MATRIX_SOFT_POSITIONS=8`, `AI_IO_MATRIX_ROW_NORM_TARGET=0.55`,
  `AI_IO_MATRIX_POOL_MODE=gist`, `AI_IO_MATRIX_UNIT_POSITION=tip`,
  `AI_IO_MATRIX_REQUIRE_DELIVERY=1`, `AI_SLOT_CTX_TOKENS=682`,
  `AI_LLAMA_EMB_DIM=4096`.

Guard-off control (all three flags off, i.e. the pre-fix behavior):

```
[io-matrix] unit-soft sent=16 ... placement=tip row_norm_target=0.55
[harness] rep=0 ok=0 used=-1 sec=12.1   err=phx/generate: empty text
... 5/5 identical ...
```

The same request with `git HEAD`'s client (no guard at all) is also 3/3
`ok=false, phx/generate: empty text`.  This is the window-5 failure at the
gateway function boundary (no `context_units_used` is emitted because the
function returns at the empty-text check).

## 3. Bisect table (single-variable arms, CPU, content 707 chars)

`temp 0` unless stated; `used` = `context_units_used`; `pack` =
`packed_groups`; `jac` = `jacobi_rounds`; `spec` = `speculative_draft`.

| # | arm | units | placement | pack/group | jacobi/n_par | temp | used | n_tokens | result |
|---|---|---|---|---|---:|---:|---|---:|---:|---|
| 00 | text only | 0 | – | off | off | 0 | 0 | 48 | text |
| 01 | tip, no units | 0 | tip | off | off | 0 | 0 | 48 | text (merge not applied) |
| 02 | prepend 16 | 16 | head | off | off | 0 | 16 | 48 | text |
| 03 | tip 16, cold | 16 | tip | off | off | 0 | 16 | **0** | **empty** |
| 04 | tip 16, pack off | 16 | tip | off | off | 0 | 16 | **0** | **empty** |
| 05 | tip 16, prod pack off | 16 | tip | off | jacobi/4 | 0 | 16 | **0** | **empty** |
| 06 | tip 16, no pack + jacobi | 16 | tip | off | jacobi/4 | 0 | 16 | **0** | **empty** |
| 07 | tip 16, pack, n_par 1 | 16 | tip | 1/2 | off/1 | 0 | 16 | **0** | **empty** |
| 08 | tip 16, pack only | 16 | tip | 1/2 | off/1 | 0 | 16 | **0** | **empty** |
| 09 | tip 16, full prod | 16 | tip | 1/2 | jacobi/4 | 0 | 16 | **0** | **empty** |
| 10 | tip 16, full prod | 16 | tip | 1/2 | jacobi/4 | .429 | 16 | 48 | text (1/1; sampling can occasionally escape) |
| 11 | tip 8, full prod | 8 | tip | 1/2 | jacobi/4 | 0 | 8 | **0** | **empty** |
| 12 | tip 2, full prod | 2 | tip | 1/2 | jacobi/4 | 0 | 2 | 36 | text |
| 13 | prepend 16, full prod | 16 | head | 1/2 | jacobi/4 | 0 | 16 | 48 | text |
| 14 | tip 16 + `\n` cue | 16 | tip | 1/2 | jacobi/4 | 0 | 16 | 48 | **text** |
| 15 | tip 16 + space cue | 16 | tip | 1/2 | jacobi/4 | 0 | 16 | 48 | text |
| 16 | tip 16 + sentence cue | 16 | tip | 1/2 | jacobi/4 | 0 | 16 | 48 | text |
| 17 | tip 16, drop final `.` | 16 | tip | 1/2 | jacobi/4 | 0 | 16 | 48 | text |
| 18 | tip 16, `.` → `,` | 16 | tip | 1/2 | jacobi/4 | 0 | 16 | 48 | text |
| 19 | full prod ×3 | 16 | tip | 1/2 | jacobi/4 | .429 | 16 | 0,0,0 | **empty 3/3** |

Interpretation: **pack, group_n, Jacobi, n_parallel and speculative are
irrelevant** (03–09, 11).  **Placement and the prompt tail are decisive**:
prepend never fails (02, 13), tip fails for 8/16 rows but not 2 (12), removing
the terminal period or replacing it by a comma fixes it (17, 18), and any short
cue fixes it (14–16).

## 4. First-step logits (clean KV, exact merge)

`build/tmp/tipfix_20261123/logits_exact.py` replicates the server merge exactly
(`[all text rows, unit rows, text[-1]]`; the earlier probe used `text[:-1]` and
was discarded), runs `/phx/generate` once with the same body to clear/prime the
KV cache, then `/phx/infer` + `/phx/dec(with_logits)` on the final row.

| arm | n_prompt | argmax | EOS logit | EOS rank | top-5 |
|---|---:|---|---:|---:|---|
| **window-5 pooled tip16** | 160 | `<|eot_id|>` | **16.849** | **0** | EOS 16.849, ` Without` 13.828, ` The` 13.426 … |
| raw16 tip | 160 | `<|eot_id|>` | 15.797 | 0 | EOS 15.797, ` Without` 14.398 … |
| raw16 tip + `\n` cue | 160 | `The` | **1.186** | 17549 | `The` 15.746, `Here` 15.136 … |
| raw16 tip, no final `.` | 159 | ` their` | 12.656 | 8 | ` their` 15.587, `.` 15.298 … |
| raw16 prepend | 159 | ` Without` | 4.024 | 4665 | ` Without` 20.858 … |
| text only | 143 | ` Without` | 3.833 | 4064 | ` Without` 21.186 … |

The terminal-period tip raises the EOS logit by **≈ +12 nats** over the same
prompt text-only/prepend, enough to overtake the best text token (13.8–14.4).
A one-character cue moves EOS to rank 17,549.

## 5. Root cause (exact)

1. `unit_position=tip` is implemented in the vendored `/phx/generate` as
   `[text_hidden (all rows), unit_rows, text_hidden[-1]]`
   (`outsides/llamacpp/examples/server/server.cpp:4629-4637`); the final row is
   sampled with the request's sampler.
2. The production mission prompt is a document prefix ending in `.` (token 13;
   last three tokens ` and` + ` develop` + `.`).  Repeating that sentence-final
   hidden state **after 8–16 real media gist rows** makes `<|eot_id|>` the
   argmax (EOS logit 15.8–16.8; next token 13.4–14.4).
3. `/phx/generate`'s stop list is `[EOS]` plus optional `stop_token_ids`; the
   request's `stop` strings are **not** parsed by this endpoint.  At step 0
   `is_stop(tok)` is true, the loop breaks **before** `commit_tok`, so
   `generated_tokens` is empty.  `speculative_draft=1` in the window-5 evidence
   is exactly this first sample (the draft is counted before `is_stop`).
4. The server correctly returns `context_units_used=16` with `text=""`.
   `runPhxGenerate()` treats empty text as failure (`llama_split_backend_client.cpp:698`),
   and `unitIterationPipeline()` returns at the empty-text check **before** the
   `[io-decomp] context_units_used=...` log; the caller falls back to
   `/completion` (which cannot consume unit rows).  Hence window-5 item 5 saw
   `unit_position=tip` requests on the server but zero `context_units_used` in
   the gateway log.
5. K=2 works because the EOS shift is dose-dependent; it is not the trigger by
   itself.  Prepend works because there is no repeated tip row.

## 6. Fix (gateway-side, minimal, flag-gated)

File: `module_overrides/llama_split_backend_client.cpp`,
`unitIterationPipeline()`.

For a unit-bearing **tip** request, build the payload once to learn the
effective placement, then append one short cue (default `"\n"`) to the content
before the first `/phx/generate` call.  The server then repeats the cue's last
hidden row instead of the sentence-final `.`, and the first token is text.
The existing retry-with-cue and prepend fallback remain as safety nets; nothing
is added when `positionsSent==0` or `placement!="tip"`, so text-only and
prepend payloads are unchanged.

Flags (environment only; no new config dot-paths, production
`config/phoenix.json` untouched):

| env | default | meaning |
|---|---|---|
| `AI_UNITS_TIP_CUE` | `1` | append the cue to the first unit-bearing tip attempt |
| `AI_UNITS_TIP_CUE_TEXT` | `AI_UNITS_EMPTY_CUE` or `\n` | cue bytes |
| `AI_UNITS_EMPTY_RETRY` | `1` | retry on empty text (tip+units) |
| `AI_UNITS_EMPTY_CUE` | `\n` | retry cue (also the pre-fix fallback cue) |
| `AI_UNITS_EMPTY_RETRY_MAX` | `2` | retry count, clamped 0..4 |
| `AI_UNITS_EMPTY_PREPEND_FALLBACK` | `1` | last resort: prepend placement |

Exact pre-fix behavior without rebuilding:
`AI_UNITS_TIP_CUE=0 AI_UNITS_EMPTY_RETRY=0 AI_UNITS_EMPTY_PREPEND_FALLBACK=0`.

Outputs gain `unitsTipCue=true` and `unitsRetry="tip-cue"|"cue"|"tip-cue-retry"|"prepend"`
for observability; the per-request stderr line
`[io-matrix] units-tip-cue chars=… sent=… placement=tip ok=…` is emitted only
for the unit-bearing tip path.

Focused diff (working tree, on top of the pre-existing retry guard from the
crashed attempt; `git diff` against HEAD also contains that workstream's other
uncommitted changes):

```cpp
 const bool emptyPrependFallback = envFlag("AI_UNITS_EMPTY_PREPEND_FALLBACK", true);
+const bool tipCue = envFlag("AI_UNITS_TIP_CUE", true);
+const char *tipCueEnv = std::getenv("AI_UNITS_TIP_CUE_TEXT");
+const std::string tipCueText =
+    (tipCueEnv && *tipCueEnv) ? std::string(tipCueEnv) : emptyCue;
...
-auto buildPayload = [&](const std::string &feedbackMode,
-                        const std::string &promptExtra,
-                        const std::string &placementOverride) {
+auto buildPayload = [&](const std::string &feedbackMode,
+                        const std::string &promptExtra,
+                        const std::string &placementOverride,
+                        bool logCfg = true) {
...
-json attempt = runPhxGenerate(host, port, buildPayload(pipeCfg.feedbackMode), timeoutMs, error);
+json firstPayload = buildPayload(pipeCfg.feedbackMode, "", "", false);
+if (tipCue && !tipCueText.empty() && positionsSent > 0 &&
+    placementRequested == "tip") {
+  attempt = runPhxGenerate(host, port,
+                           buildPayload(pipeCfg.feedbackMode, tipCueText),
+                           timeoutMs, error);
+  tipCueApplied = true;
+  unitsRetry = "tip-cue";
+  std::cerr << "[io-matrix] units-tip-cue chars=" << tipCueText.size()
+            << " sent=" << positionsSent << " placement=tip ok="
+            << (attempt.value("ok", false) ? "true" : "false") << std::endl;
+} else {
+  attempt = runPhxGenerate(host, port, firstPayload, timeoutMs, error);
+}
```

The retry loop is unchanged apart from labelling
(`tip-cue-retry` when the preemptive cue was already applied) and the
`unitsTipCue` field.

## 7. Acceptance (isolated, CPU, exact window-5 payload)

Artifacts: `build/tmp/tipfix_20261123/acceptance_summary_final.json`,
`accept20_rebuild.jsonl`, `w5_off2.jsonl`, `id2_*.jsonl`,
`logits_exact.json`, `server2.err.log`.

| check | result |
|---|---|
| **20 consecutive unit-bearing requests** (fixed, exact window-5 pooled rows, production pack/jacobi/units/tip, temp 0, max_tokens 24) | **20/20 ok, 20/20 non-empty, 20/20 `context_units_used=16`**, 0 empty-text errors, `unitsRetry=tip-cue`, 133-char reply (sha `ef94c829…`), 17.5–24.0 s/request |
| same 20 at production sampling `temperature=0.429`, `top_p=0.885` | 5/5 ok, non-empty, `used=16`, 3 distinct replies, no fallback |
| guard-off control (same payload) | **5/5 `ok=false`, `phx/generate: empty text`**, no `context_units_used` |
| `git HEAD` client baseline (same payload) | 3/3 `ok=false, empty text` |
| preemptive cue only (retries+prepend off) | 3/3 ok, non-empty, `used=16` |
| retry-only (preemptive off, retry on) | 3/3 ok, non-empty, `used=16`, first call empty then `retry=cue` (33–35 s vs 21 s preemptive) |
| **text-only control** (no units, temp 0), fixed cue-on / cue-off / HEAD | **9/9 byte-identical**, 126 chars, sha `ee1bb6b8356bda61`; `used=0`, no cue, no retry |
| unit-flag-off path | guard checks `positionsSent>0 && placement=="tip"`; with no units nothing is appended and the payload is the baseline one |

The acceptance uses `max_tokens=24` for CPU time; the defect is decided by the
**first sampled token**, so this does not change the conclusion (the 48-token
bisect above shows normal continuations).

## 8. Re-run instructions

### 8.1 CPU-only isolated verification (safe on a busy GPU)

```powershell
cd E:\079\v6.0Alixander\phoenix
# no CUDA: this binary is GGML_CUDA=OFF and allocates zero VRAM
$env:PATH = 'C:\msys64\mingw64\bin;' + $env:PATH
$srv = Start-Process build\tmp\tipfix_20261123\llama-server-cpu-units.exe `
  -ArgumentList @('-m','GGUF_models\blobs\sha256-667b0c1932bc6ffc593ed1d03f895bf2dc8dc6df21db3042284a6f4416b06a29',
                  '--host','127.0.0.1','--port','5102','--ctx-size','4096',
                  '--parallel','1','--threads','8','--n-gpu-layers','0','--no-webui') `
  -PassThru -RedirectStandardError build\tmp\tipfix_20261123\server.err.log

$env:AI_IO_MATRIX_UNIT_POSITION='tip'; $env:AI_IO_MATRIX_SOFT_POSITIONS='8'
$env:AI_IO_MATRIX_ROW_NORM_TARGET='0.55'; $env:AI_IO_MATRIX_POOL_MODE='gist'
$env:AI_IO_MATRIX_REQUIRE_DELIVERY='1'; $env:AI_SLOT_CTX_TOKENS='682'
$env:AI_LLAMA_EMB_DIM='4096'
# fixed:
build\tmp\tipfix_20261123\harness_new.exe build\tmp\tipfix_20261123\req_units_w5.json 20 build\tmp\tipfix_20261123\accept.jsonl 127.0.0.1:5102 24 900000
# pre-fix control:
$env:AI_UNITS_TIP_CUE='0'; $env:AI_UNITS_EMPTY_RETRY='0'; $env:AI_UNITS_EMPTY_PREPEND_FALLBACK='0'
build\tmp\tipfix_20261123\harness_new.exe build\tmp\tipfix_20261123\req_units_w5.json 5 build\tmp\tipfix_20261123\repro.jsonl 127.0.0.1:5102 24 900000
Stop-Process -Id $srv.Id
```

Expected: fixed 20/20 `ok=true`/`context_units_used=16`; control 5/5
`"error":"phx/generate: empty text"`.

### 8.2 Window-5 production re-run (follow the recorded window-5 procedure)

1. Build the fixed gateway with the sanctioned path (this session did **not**
   run `compile.bat`; the changed TU compiles cleanly and the harness links it).
   Back up and install it the way `build/tmp/window5_backup/20261122_134825/
   rollback.md` §1 describes.
2. Install the window-5 server (`outsides/llamacpp/build-cuda-units/bin/Release/
   llama-server.exe`, sha `D3FFC289…`) **only by first stopping the old :8082
   pid** (window-5 procedure), so the two 8B models never coexist.  Require
   free VRAM ≥ model+KV+compute + 1 GiB before starting; at the time of this
   report free VRAM was 62–106 MiB, so **do not** start it alongside the current
   8B.
3. Use `config/research/window5_units.json` with
   `AI_SPLIT_WHEN_UNITS=1`, `AI_IO_MATRIX_UNIT_POSITION=tip`,
   `AI_IO_MATRIX_SOFT_POSITIONS=8`, `AI_IO_MATRIX_ROW_NORM_TARGET=0.55`,
   `AI_IO_MATRIX_REQUIRE_DELIVERY=1`; attach two ready 4096-d media matrices to
   a **non-SELF-MOD** mission (SELF-MOD ticks route to :8093 and never exercise
   :8082).
4. Check gateway stderr within 15 min:
   ```
   [io-matrix] units-tip-cue chars=1 sent=16 placement=tip ok=true
   [io-decomp] context_units_used=16 skipped=0
   [io-matrix] delivery sent=16 used=16 … placement=tip effective=tip tip_repeated=1
   ```
   and **zero** `falling back to /completion: phx/generate: empty text`.
   Server stderr: `[phx] unit_position=tip units=16 tip_repeated=1`.
   Acceptance: `context_units_used>0` lines ≥ the target and the mission
   deliverable grows.
5. Rollback without rebuilding: set `AI_UNITS_TIP_CUE=0`,
   `AI_UNITS_EMPTY_RETRY=0`, `AI_UNITS_EMPTY_PREPEND_FALLBACK=0` (pre-fix
   behavior), or restore the binaries per `rollback.md` §5.

## 9. Notes / observations

* The production gateway `phoenix_main` pids were **not** touched by this
  workstream (no `phoenix_main` was started or stopped here).  During the
  session the gateway pids changed (`8516` disappeared; `33472`/`40316`/`27168`/
  `28524`/`38668` appeared at 19:31–19:56) and `:5096/api/health` stayed
  `{"ok":true}`; `:8082` (8916), `:8093` (30268) and `:8100` (24812) kept their
  original pids.  This churn is outside this workstream's actions and should be
  attributed by whoever owns the supervisor/other workstreams.  The sidecar
  bound only `127.0.0.1:5102` and was stopped at the end (no listener, no
  orphan).
* The CPU sidecar binary was rebuilt **in place** in
  `build/tmp/token_crash/llama_build` from the current vendor tree (the old
  build dir pointed at a deleted `vendor_fixed` copy; a junction to
  `outsides/llamacpp` was used for the rebuild, then the junction was removed).
  A copy is preserved at `build/tmp/tipfix_20261123/llama-server-cpu-units.exe`.
* `/phx/generate` ignores request `stop` strings (only `stop_token_ids` + EOS),
  so the production stop list is not part of the cause.
* The preemptive cue changes the prompt by one newline for **unit-bearing tip**
  requests only; this is the trade-off for not paying a guaranteed failed call
  in the observed production state.  Use `AI_UNITS_TIP_CUE=0` to fall back to
  retry-on-empty behavior (verified 3/3).
* The full HTTP gateway binary was not rebuilt here (no `compile.bat`); the
  acceptance is at the real `unitIterationPipeline()` boundary, which is where
  the empty-text error and the missing `context_units_used` log originate.

## 10. Artifact index

| artifact | path |
|---|---|
| source fix | `module_overrides/llama_split_backend_client.cpp` (`unitIterationPipeline`) |
| CPU server (current tree) | `build/tmp/tipfix_20261123/llama-server-cpu-units.exe` (sha `84F33C5B…`) |
| harness (fixed / HEAD) | `build/tmp/tipfix_20261123/harness_new.exe`, `harness_old.exe` |
| exact window-5 request | `build/tmp/tipfix_20261123/req_units_w5.json` (+ `w5_pool_info.json`) |
| 20-request acceptance | `accept20_rebuild.jsonl`, `acceptance_summary_final.json` |
| guard-off reproduction | `w5_off2.jsonl` (5/5 empty) |
| text identity | `id2_fixed_on.jsonl`, `id2_fixed_off.jsonl`, `id2_old.jsonl` |
| bisect (server) | `bisect2.json`, `bisect2.log` |
| EOS logits | `logits_exact.json`, `logits_exact_rebuild.log` |
| server log | `server2.err.log` |
| window-5 backup | `build/tmp/window5_backup/20261122_134825/` |
| matrices | `runtime_store/matrices/8a161de8…f32`, `cf60ddc8…f32` |
