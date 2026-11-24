# M1 tip-cue fix — full HTTP-gateway chain verification (isolated instance)

Status: **PASS in isolation (real gateway process + real `/phx/generate`, CPU units backend)**.
Date: 2026-11-24 13:56–14:09 Asia/Shanghai. Scope: sidecar workstream.
**No production process was started, stopped, restarted or rebuilt; `compile.bat`
was not run; no `git commit` was made; no GPU allocation was made; :8082/:8093/
:8100 were only health-read.**

This closes the gap left by `window5_units_empty_fix.md` §9: the cue fix had only
been verified at the `unitIterationPipeline()` function boundary (harness), never
through a real HTTP gateway process with a real mission. This run drives a real
non-SELF-MOD mission through `POST /api/mission/assign` → autonomy tick → real
4096-d matrix attachments → `llama_split_backend_client.cpp` → vendored
`/phx/generate` on a private CPU units server → response → mission reply, and
records the acceptance log lines verbatim.

## 0. TL;DR

| arm | result |
|---|---|
| **POSITIVE** (cue on, tip, 16 real rows, real mission over HTTP) | **9/9 unit-bearing requests**: `units-tip-cue chars=1 sent=16 … ok=true`, `context_units_used=16`, `delivery sent=16 used=16 … tip_repeated=1`; server `[phx] unit_position=tip units=16 tip_repeated=1` + POST 200; **0** `phx/generate: empty text`, **0** `/completion` fallback, **0** retries, **0** budget/gate misses |
| **TEXT-ONLY baseline** (same instance, second mission, no attachments) | `unit_soft_positions=0`, `context_units_used=0`, `delivery sent=0 used=0 … placement=instruction_head`, **no cue line**, non-empty 454-char reply — unchanged |
| **NEGATIVE control** (same binary/config, `AI_UNITS_TIP_CUE=0 AI_UNITS_EMPTY_RETRY=0 AI_UNITS_EMPTY_PREPEND_FALLBACK=0`, fresh store) | first unit-bearing request (content = 158-char goal ending `.`): `unit-soft sent=16 … placement=tip` → **`[llama] unit /phx/generate failed; falling back to /completion: phx/generate: empty text`**; no cue line; the server-side body of the identical payload was captured by direct replay as `{"text":"","context_units_used":16,"unit_tip_repeated":1}` |
| **Direct payload replay** (same 16 rows, raw norms match the gateway's 24.3603 / 28.3862 exactly) | cue=none, temp 0: `text="" used=16 tip_repeated=1`; cue=none, temp 0.35: `text="" used=16`; **cue=`"\n"`, temp 0: non-empty text, used=16** |

The cue is what changes the outcome: identical rows + identical 158-char
sentence-final content → empty text without the cue, text with it. The full
gateway chain produces the same result as the function-level proof.

## 1. Safety / environment

| item | value |
|---|---|
| production gateway (observed read-only) | `:5096` pid **35620**, image sha256 **10D60071…** — unchanged before/after; `/api/health` ok |
| production llama-servers (health-read only) | `:8082` pid 13148, `:8093` pid 30268, `:8100` pid 24812 — same pids at start and end, `/health` ok |
| GPU | no allocation by this workstream; the private backend is a CPU-only binary (`GGML_CUDA=OFF`) started with `--n-gpu-layers 0` |
| isolated gateway ports | **5121** (positive + text-only), **5123** (negative control), both `127.0.0.1` only |
| private llama backend | **127.0.0.1:5122**, 8B Q4_K_M, `--ctx-size 4096 --parallel 1 --threads 8 -ngl 0` |
| isolated cwd / store | `build\tmp\m1_fullchain_20261124` (positive) and `…\neg` (control); baseDir/DB/LMDB/snapshots/PID/mission workspace all under the isolated dir |
| frontend | `AI_FRONTEND_ENABLED=false`, `AI_FRONTEND_SUBPROCESS=0`, profile `frontend_server.port=5181` |
| summon / auto-start | `AI_SUMMON_ENABLED=0` + profile `summon.moe.autoStart=false`, `summon.models[*].autoStart=false`; startup log confirms `ggufPresent=0 autoStart=0 launch=0 pid=0 reason=autoStart false` (no attempt on :8093/:8100) |
| build | **no `compile.bat`**, no compiler invocations, no fresh link |
| network | harness/gateway only to `127.0.0.1:5121/5122/5123` |

## 2. Binaries and provenance

### 2.1 Gateway — current-tree already-built image (byte-identical to production)

```
copied from : phoenix_main.exe
to           : build\tmp\m1_fullchain_20261124\phoenix_m1.exe  (and \neg\phoenix_m1.exe)
sha256       : 10D60071EFEB0A4EB5B76E28F0B97D61ED094CE26B8DA1663F1C822BDDF64FAA
size / mtime : 48,044,406 B / 2026-11-23 21:40:51
```

Byte-string scan of this image: `AI_UNITS_TIP_CUE` ✅, `units-tip-cue` ✅,
`AI_UNITS_EMPTY_RETRY` ✅, `unitsRetry` ✅, `AI_ROBOTS_WARMUP_ASYNC` ✅,
`walKeeper` ✅. This is the warmup/WAL-fix build the production gateway 35620 is
running (same sha), so the isolated instance exercised **exactly the bytes
production runs**, including the async warmup and WAL-maintenance code.

The other candidate, `build\tmp\w5build\phoenix_w5.exe` (sha `9036F967…`), was
checked and **rejected**: it contains `units-tip-cue` but **not**
`AI_ROBOTS_WARMUP_ASYNC` (it predates the warmup/WAL fix).

Deliberate limitation: this image was built at 21:40 on 2026-11-23, before
commits `445a9e4` (E-stop/shutdown hardening, touches
`main_hub_parts/111_…inc` + `000_…inc`) and `a003b56` (supervisor script). The
C++ delta of those commits is **not** exercised here; the unit-row path is
unchanged by them. No E-stop path was tested.

### 2.2 Private llama backend — CPU units server from the current vendor tree

```
exe    : build\tmp\tipfix_20261123\llama-server-cpu-units.exe   (7,750,947 B)
sha256 : 84F33C5BE64C56586D4B7F48DF3C0394AE19F53BACCCE7C28619AC53FAF60F46
model  : GGUF_models\blobs\sha256-667b0c1932bc6ffc593ed1d03f895bf2dc8dc6df21db3042284a6f4416b06a29
         (Llama-3.1-8B-Instruct Q4_K_M, 4,920,738,944 B, mmap)
flags  : --host 127.0.0.1 --port 5122 --ctx-size 4096 --parallel 1 --threads 8 --n-gpu-layers 0 --no-webui
props  : n_ctx=4096, total_slots=1 (verified before the runs)
```

Binary string scan: `[phx] unit_position`, `tip_repeated`, `context_units_used`,
`/phx/generate`, `context_units do not fit` all present. No CUDA runtime is used
by this process; production :8082 (GPU) was never involved.

**No second GPU llama-server was started; free VRAM was not touched.**

## 3. Isolation topology

```
                       E:\079\v6.0Alixander\phoenix   (project root: code+config, READ-ONLY)
                              │  config/phoenix.json + config/research/m1_fullchain_units.json
                              │
  isolated cwd/store ─────────┴──────────────┐
  build\tmp\m1_fullchain_20261124\           │
    phoenix_m1.exe  (10D60071…)              │
    runtime_store\{matrices,mission_workspace,logs}   <-- writes only here
    ai_store.sqlite, lmdb\, snapshots\       │
                                             │
   gateway 127.0.0.1:5121  ── HTTP ──►  private CPU units server 127.0.0.1:5122
   (isolated, frontend off)             llama-server-cpu-units.exe (84F33C5B…, -ngl 0)
                                             │
   second gateway 127.0.0.1:5123 (negative control, fresh store \neg\)
                                             │
   production 127.0.0.1:5096 (pid 35620) ── observed only, never contacted by the harness
   production :8082/:8093/:8100          ── health-read only, never touched
```

## 4. Configuration (window-5 semantics in isolation)

Profile `config/research/m1_fullchain_units.json` is a copy of
`config/research/window5_units.json` with only isolation/safety edits:
`summon.enabled=false`, `summon.moe.autoStart=false`,
`summon.models[*].autoStart=false`, `frontend_server.port=5181`,
`main.frontendEnabled=false`, `main.frontendSubprocess=false`. All window-5
unit-row keys are the production window-5 values:

| key | value |
|---|---|
| `main.inference.llamaUseSplitBackend` | `true` |
| `main.inference.splitWhenUnits` | `true` |
| `main.inference.slotCtxTokens` | `682` |
| `io.matrix.softPositions` (K) | `8` |
| `io.matrix.poolMode` | `gist` |
| `io.matrix.rowNormTarget` | `0.55` |
| `io.matrix.dedupCos` | `0.99` |
| `io.matrix.unitPosition` | `tip` |
| `io.matrix.requireDelivery` | `true` |
| `io.decomp.softPositions` / `send128` | `16` / `false` |
| `mission.ctxSize` / `deliberateMaxTokens` / `temperature` | `4096` / `256` / `0.35` |

Environment (verbatim from `build\tmp\m1_fullchain_20261124\start_gateway.ps1`;
positive run tag `run1`, negative tag `neg`):

```
CONTROLLER_PORT=5121 (neg: 5123)      AI_GATEWAY_HOST=127.0.0.1
AI_RESEARCH_PROFILE=m1_fullchain_units
AI_BASE_DIR=<iso>\runtime_store        AI_DB_PATH=<iso>\ai_store.sqlite
LMDB_DIR=<iso>\lmdb                    AI_SNAPSHOT_DIR=<iso>\snapshots
AI_EXPORT_DIR=<iso>\runtime_store      AI_PID_FILE=<iso>\runtime_store\phoenix_main.pid
AI_MISSION_WORKSPACE=<iso>\runtime_store\mission_workspace
AI_ROBOTS_DIR=<iso>\robots             AI_ROBOTS_AUTOLOAD=false  AI_ROBOTS_LIMIT=0
AI_GNN_BOOTSTRAP=false                 AI_TRANSFORMER_BOOTSTRAP=false
AI_FRONTEND_ENABLED=false              AI_FRONTEND_SUBPROCESS=0
AI_LLAMACPP_BASE_URL=http://127.0.0.1:5122
AI_TINYLLAMA_BASE_URL=http://127.0.0.1:5122
AI_LLAMACPP_TIMEOUT_MS=600000
AI_SPLIT_WHEN_UNITS=1                  AI_IO_DECOMP_ENABLED=1
AI_IO_DECOMP_SEND128=0                 AI_IO_MEME_PRODUCER_ENABLED=1
AI_IO_MATRIX_ENABLED=1                 AI_IO_MATRIX_REQUIRE_DELIVERY=1
AI_IO_MATRIX_SOFT_POSITIONS=8          AI_IO_MATRIX_POOL_MODE=gist
AI_IO_MATRIX_ROW_NORM_TARGET=0.55      AI_IO_MATRIX_DEDUP_COS=0.99
AI_IO_MATRIX_UNIT_POSITION=tip         AI_IO_MATRIX_DIR=<iso>\runtime_store\matrices
AI_SLOT_CTX_TOKENS=682                 AI_LLAMA_EMB_DIM=4096
AI_IO_DECOMP_SOFT_POSITIONS=16
AI_UNITS_TIP_CUE=1                     AI_UNITS_EMPTY_RETRY=1
AI_UNITS_EMPTY_PREPEND_FALLBACK=1
AI_SUMMON_ENABLED=0
```

Negative control: the same command with `-Tag neg -Port 5123 -TipCue 0
-EmptyRetry 0 -PrependFallback 0` and a fresh isolated store (`\neg`).

Gateway startup lines proving the isolated identity:

```
startup-flags usingOllama=false httpLog=true port=5121 studyPort=5081
startup-paths cwd=E:\079\v6.0Alixander\phoenix\build\tmp\m1_fullchain_20261124 projectRoot=E:\079\v6.0Alixander\phoenix robotsDir=…\build\tmp\m1_fullchain_20261124\robots
[summon] moe name=granite_moe_e0 port=8100 … ggufPresent=0 autoStart=0 launch=0 pid=0 reason=autoStart false
```

## 5. Mission and real 4096-d media matrices

Missions are plain (non-SELF-MOD) `POST /api/mission/assign` calls.

| mission | purpose | goal (non-SELF-MOD) |
|---|---|---|
| **`mission-9826045`** | positive arm + text-only-baseline host | "List three failure modes of a fixed-interval service restart policy, then explain one mitigation with a concrete example and state the tradeoff it introduces." (158 chars, ends `.`) |
| **`mission-28152`** | text-only baseline (no attachments) | "Explain in two sentences why idempotent retries are safer than blind retries for a payment API." |
| **`mission-156239`** | negative control, fresh store | same goal as `mission-9826045` |

Attachments were written **through the gateway**
(`POST /api/mission/file {action:"write", path:"attachments.json"}`), i.e. the
same store/API path the async matrix producer uses; this stands in for the
producer having published its artifacts (the A1 procedure, §3 of
`a1_unit_delivery.md`), not for a fabricated row stream:

```json
{"images":[
 {"file":"a1_seed_hidden.f32","matrixKey":"a1seed-media64",
  "matrixStatus":"ready","matrixRows":64,"matrixDim":4096},
 {"file":"window5_probe_8a161de8.f32","matrixKey":"8a161de81854a58fbd7c000b8ba89c24",
  "matrixStatus":"ready","matrixRows":576,"matrixDim":4096}]}
```

Both artifacts are real hidden-row caches already in the tree (copied into the
isolated `runtime_store\matrices`):

| artifact | source | rows read (cap 64) | dedup (cos .99) | gist K=8 | raw mean norm |
|---|---|---|---|---|---|
| `a1seed-media64` | `matrix_T8_40` frame_means, real `/phx/enc` rows of the same 8B blob | 64 | 64 → **8** | 8 rows unchanged | **24.3603** |
| `8a161de81854a58fbd7c000b8ba89c24` | window-5 probe 576×4096 media matrix | 576 → 64 (evenly spaced view) | 64 → **59** | 8 (mean + 7 block means) | **28.3862** |

Two packets × 8 positions = **sent=16**. The gateway logs the same raw norms
(`24.3603`, `28.3862`), and the independent replay in §9 reproduces them to 4
decimals, so the two packets are the same 16 rows the pooling code produced.

## 6. POSITIVE arm — acceptance evidence (verbatim)

Gateway: `build\tmp\m1_fullchain_20261124\gateway.run1.err.log`, line numbers
from the frozen file. The first request block (lines 4–25) is the first mission
tick; the probe build logs `prompt_chars=158` (content = goal, ends `.`), the
sent build logs `prompt_chars=159` (goal + the 1-char `\n` cue):

```
 5: [io-matrix] dedup before=64 after=8 cos=0.99
 6: [io-matrix] row-norm raw=24.3603 target=0.55 scaled=0.55 positions=8 scaled_count=8
 7: [io-matrix] pool mode=gist k=8 rows_in=8 placement=tip
 8: [io-matrix] dedup before=64 after=59 cos=0.99
 9: [io-matrix] row-norm raw=28.3862 target=0.55 scaled=0.55 positions=8 scaled_count=8
10: [io-matrix] pool mode=gist k=8 rows_in=59 placement=tip
11: [io-matrix] unit-soft sent=16 projected_rows=0 width_dropped=23 budget=256 placement=tip row_norm_target=0.55
12: [io-decomp] unit_soft_positions=16 placement=tip prompt_chars=158
14: … (same pooling for the sent build) …
21: [io-matrix] unit-soft sent=16 projected_rows=0 width_dropped=23 budget=256 placement=tip row_norm_target=0.55
22: [io-decomp] unit_soft_positions=16 placement=tip prompt_chars=159
23: [io-matrix] units-tip-cue chars=1 sent=16 placement=tip ok=true
24: [io-decomp] context_units_used=16 skipped=0
25: [io-matrix] delivery sent=16 used=16 skipped=0 require_delivery=true placement=tip effective=tip tip_repeated=1
```

The same three acceptance lines repeat for every unit-bearing tick, at lines
`46–48, 69–71, 92–94, 115–117, 138–140, 161–163, 184–186, 213–215`.

Counts over the whole positive run (`gateway.run1.err.log`, 9 unit-bearing
requests; frozen after the run was stopped, before the negative control and the
replay added lines):

| pattern | count |
|---|---:|
| `[io-matrix] units-tip-cue chars=1 sent=16 placement=tip ok=true` | **9** |
| `[io-decomp] context_units_used=16 skipped=0` | **9** |
| `[io-matrix] delivery sent=16 used=16 skipped=0 require_delivery=true placement=tip effective=tip tip_repeated=1` | **9** |
| `phx/generate: empty text` (any form) | **0** |
| `falling back to /completion` | **0** |
| `units-empty-retry` / `units-empty-guard` | **0** / **0** |
| `delivery-gate miss|FAIL` | **0** |
| `placement-mismatch` | **0** |
| `budget-none` | **0** |

Server side, measured at the same instant (before the negative run and replay
used the backend): `[phx] unit_position=tip units=16 tip_repeated=1` **9×** and
`POST /phx/generate … 200` **10×** (9 unit requests + the one text-only request
from `mission-28152`); no non-200 response. At the end of the session the shared
server log contains 17 tip/16 lines and 8 instruction_head/0 lines (25 POST 200
total) because the negative run and the two replay attempts also used the same
private backend; only the 9 above belong to the positive run.

Mission replies were non-empty on every tick (`[chat] llamacpp(split) ok=1
replyLen=350/208/266/200/173/280/454/…`); `mission-9826045`'s workspace heading
advanced (`Failure modes of a fixed-interval service restart policy:`) while the
mission stayed in drafting state. The acceptance here is request-level (the
units reached the model and text was produced), not mission completion.

## 7. TEXT-ONLY baseline (unchanged)

Second mission `mission-28152` in the **same positive instance** (cue flag on,
no attachments). Only the 128-d memeSet rows exist; `send128=false` drops them
by width policy, so the request carries no soft positions and the cue code is
never reached by construction:

```
188: [io-matrix] width-none dim=128 rows=14 send128=false projector=ready action=drop
189: [io-matrix] unit-soft sent=0 projected_rows=0 width_dropped=14 budget=256 placement=tip row_norm_target=0.55
190: [io-decomp] unit_soft_positions=0 placement=instruction_head prompt_chars=95
…
211: [io-decomp] context_units_used=0 skipped=0
212: [io-matrix] delivery sent=0 used=0 skipped=0 require_delivery=true placement=instruction_head effective=instruction_head tip_repeated=0
```

(Line 190 is this mission's send; lines 192–210 interleave the other mission's
concurrent tick; lines 211–212 are this mission's own response.)

No `units-tip-cue` line exists anywhere for this mission. Its reply was 454
chars (`gateway.run1.out.log`: `[chat] llamacpp(split) ok=1 replyLen=454`,
`[mission-deliberate] replyLen=454 head= ` followed by "Idempotent retries are
safer than blind retries for a payment API because they ensure…"), and the
deliverable advanced. Text-only behaviour is unchanged: no cue, 0 positions,
`context_units_used=0`, non-empty reply.

## 8. NEGATIVE control — pre-fix flags, exact break (verbatim)

`build\tmp\m1_fullchain_20261124\neg`, fresh store, gateway :5123, same profile,
same two matrices, same mission goal, only:

```
AI_UNITS_TIP_CUE=0  AI_UNITS_EMPTY_RETRY=0  AI_UNITS_EMPTY_PREPEND_FALLBACK=0
```

Mission `mission-156239` assigned at 14:02:36.087; attachments written through
`POST /api/mission/file` at 14:02:36.331 (244 ms later), so the first tick was
unit-bearing. `gateway.neg.err.log`:

```
11: [io-matrix] unit-soft sent=16 projected_rows=0 width_dropped=23 budget=256 placement=tip row_norm_target=0.55
12: [io-decomp] unit_soft_positions=16 placement=tip prompt_chars=158
13: [llama] unit /phx/generate failed; falling back to /completion: phx/generate: empty text
```

There is **no** `units-tip-cue` line (count 0), no `context_units_used` line for
this request (the pipeline returns at the empty-text check exactly as window 5
did), and no `delivery` line. This is the production failure mode reproduced
end-to-end through the real gateway with a real mission.

Honest nuance: that run made two unit-bearing requests. The **second** tick
(`prompt_chars=1112`, after the deliverable had grown) returned
`context_units_used=16` with `delivery used=16` — i.e. cue-off is **not** a
blanket failure; the defect depends on the repeated tip being sentence-final.
The first tick is the canonical window-5 shape (goal ends `.`), and it failed
deterministically, matching the M1 root cause. Later ticks also show
`budget-none … dropped_rows=151` once the deliverable grew past the 682-token
slot (the prompt budget, not the cue, becomes binding there).

## 9. Direct payload replay — server response body and cue causality

To record the exact server body (the gateway logs only
`phx/generate: empty text`), the same payload was replayed directly against
:5122 with the same 16 rows rebuilt from the same artifacts by the same shipped
pooling code (cap 64 → dedup cos .99 → gist K=8 → norm 0.55).
`build\tmp\m1_fullchain_20261124\replay_phx.py` → `replay_phx.json`:

| arm | content | temp | HTTP | `text` | `context_units_used` | `unit_position` / `tip_repeated` |
|---|---|---:|---:|---|---:|---|
| **A** pre-fix shape | goal (158 chars, ends `.`) | 0.0 | 200 | **`""`** | **16** | tip / 1 |
| **B** the fix | goal + `"\n"` | 0.0 | 200 | 113 chars ("Failure modes … 1. **Resource waste** …") | 16 | tip / 1 |
| **C** gateway sampling | goal (no cue) | 0.35 | 200 | **`""`** | **16** | tip / 1 |

Raw (before scaling) mean row norms of the two replayed packets:
**24.3603** and **28.3862** — identical to the gateway's
`[io-matrix] row-norm raw=…` lines, so the replay used the same 16 rows the
gateway sent. The exact empty response body (arm C, the gateway's temp) was:

```json
{"text":"", "context_units_used":16, "context_units_skipped":0,
 "unit_position":"tip", "unit_tip_repeated":1, "speculative_draft":1}
```

One contamination to record: the first replay attempt's arm A returned HTTP 503
`phx endpoint busy: llama completion slots are processing; retry later` because
the negative gateway was still driving the server. The gateway was stopped, the
backend became idle, and the whole A/B/C set was re-run cleanly (the table
above). The 503 is not part of any conclusion.

## 10. What this PROVES

1. **The M1 cue fix works through the real HTTP gateway**, not just at the
   `unitIterationPipeline()` boundary: a real non-SELF-MOD mission, assigned over
   HTTP, with real 4096-d matrix attachments, drove
   `POST /phx/generate` and produced `units-tip-cue … ok=true`,
   `context_units_used=16`, `delivery used=16`, server
   `unit_position=tip units=16 tip_repeated=1`, **9/9 requests**, with **zero**
   `empty text`, **zero** `/completion` fallback, zero retries, zero delivery
   misses.
2. **The cue is the causal change**, not config/pack/Jacobi: with the same 16
   rows and the same 158-char sentence-final content, cue on → text (9/9
   gateway; replay B non-empty), cue off → empty text at the server
   (`used=16`, `tip_repeated=1`) and the exact gateway fallback line
   (`phx/generate: empty text`).
3. **The isolated gateway ran the same bytes as production** (sha 10D60071…),
   with the current-tree async-warmup + WAL-maintenance code present, on the
   window-5 unit-row semantics (`tip`, K=8 gist, norm 0.55, requireDelivery,
   splitWhenUnits, llamaUseSplitBackend).
4. **The text-only path is unchanged**: 0 positions → no cue, `used=0`,
   non-empty reply.
5. It can be reproduced from `start_gateway.ps1`, `make_profile.py`,
   `replay_phx.py` and the artifact caches, with no build and no production
   contact.

## 11. What this does NOT prove (explicitly)

1. **Production still requires a restart/install to run window 5.** The
   production gateway is the same bytes, but production config is
   `main.inference.splitWhenUnits=false` and
   `io.matrix.unitPosition=instruction_head` by default; the window-5 profile +
   env flags are not live on :5096. The production units server on :8082
   (`next_moves_2026-11-24.md`: image `6E2E86F8…`, no `unit_position` support)
   also needs the window-5 units server. **This run does not remove the
   production restart requirement and does not prove window 5 in production.**
2. **Not the GPU path.** The private backend was CPU-only (`-ngl 0`); the
   production GPU units server, its VRAM/KV behaviour and the 4096-token
   production slot were not exercised.
3. **Not stability / not a soak.** The positive arm is 9 unit-bearing requests
   in ~7 minutes; it says nothing about 24 h behaviour, crash rate, the async
   warmup, or WAL maintenance under load.
4. **Not row utility.** It proves rows reach the model and text is produced; it
   does not prove the rows improve answer quality (the A4/A2 quality gates are a
   separate, still-open question).
5. **Not the two post-build commits.** The binary predates `445a9e4`
   (E-stop/shutdown hardening in `111`/`000`) and `a003b56` (supervisor); their
   behaviour, and E-stop itself, were not tested.
6. **Cue-off is not a blanket failure.** Only the sentence-final-tip request
   fails without the cue; once the deliverable tail changes the tip, a cue-off
   request can succeed. The negative control proves the defect mechanism on the
   canonical first-tick payload, not "every cue-off request fails".
7. **The attachment path is producer-stand-in.** Matrices were published by the
   same `POST /api/mission/file` + `matrixStatus:"ready"` contract the async
   producer uses, but the async producer's encode/publish pipeline itself was not
   run in this session.

## 12. Cleanup / state

* Private gateway pids stopped (`run1` 16820, `neg` 22744); private CPU units
  server stopped (pid 2600). No `phoenix_m1` / `llama-server-cpu-units` process
  remains; no listener on 5121/5122/5123; no orphan.
* Production unchanged: :5096 pid 35620, :8082 pid 13148, :8093 pid 30268,
  :8100 pid 24812 — same pids and all `/health` ok at the end.
* No `compile.bat`, no build, no `git commit` (HEAD is still `2054412`). The only
  tree additions are `config/research/m1_fullchain_units.json` (untracked
  research profile) and the `build/tmp/m1_fullchain_20261124/` evidence dir.
* Ports 5101/5111/5131/5141 belong to other agents/soaks and were not touched.

## 13. Artifact index

| artifact | path |
|---|---|
| isolated profile | `config/research/m1_fullchain_units.json` |
| start/repro script | `build\tmp\m1_fullchain_20261124\start_gateway.ps1` |
| profile generator | `build\tmp\m1_fullchain_20261124\make_profile.py` |
| direct replay | `build\tmp\m1_fullchain_20261124\replay_phx.py`, `replay_phx.json` |
| positive gateway log | `build\tmp\m1_fullchain_20261124\gateway.run1.err.log` / `.out.log` |
| negative gateway log | `build\tmp\m1_fullchain_20261124\neg\gateway.neg.err.log` / `.out.log` |
| private server log | `build\tmp\m1_fullchain_20261124\server.err.log` |
| frozen evidence | `build\tmp\m1_fullchain_20261124\evidence\` (`positive_gateway_lines.txt`, `negative_gateway_lines.txt`, `server_phx_lines.txt`, `textonly_mission_lines.txt`, log copies) |
| matrices | `build\tmp\m1_fullchain_20261124\runtime_store\matrices\a1seed-media64.*`, `8a161de81854a58fbd7c000b8ba89c24.*` |
| gateway image | `build\tmp\m1_fullchain_20261124\phoenix_m1.exe` (sha `10D60071…`) |
| CPU units server | `build\tmp\tipfix_20261123\llama-server-cpu-units.exe` (sha `84F33C5B…`) |
| prior function-boundary proof | `doc/v10.1/window5_units_empty_fix.md` |
