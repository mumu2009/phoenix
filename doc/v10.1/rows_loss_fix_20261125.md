# Row-loss fixes applied + isolated verification (2026-11-25)

Status: **source applied, verified in isolation. Production NOT restarted,
`compile.bat` NOT run, no git commit, `config/phoenix.json` NOT edited.**
Round: 2026-11-25 (Asia/Shanghai). Follows
`doc/v10.1/rows_producer_and_path.md` §4 (verified there, not applied).

Sidecar binary: `build/tmp/rows_fix_20261125/build/phoenix_rowsfix.exe`,
sha256 `6F2862CF2E5943B132E193324334A57B1ED30656629F11EEDBF4A2E930AF3C94`.
Isolated gateway ports 5121-5124, private CPU units backend `:5106`
(`llama-server-cpu-units.exe`, `-c 512 --parallel 1`). Production
`:5096/:8082/:8093/:8100` were never contacted.

---

## 0. Verdicts

| # | fix | applied | isolated evidence |
|---|---|---|---|
| 1 | **fail closed** when `positionsSent>0` | unit path retried once on transient errors, then the request **errors**; `/completion` is never called with rows. Logs `rows-drop reason=unit-path-failed sent=N rowsDroppedOnFallback=N` | (b) 503 units backend: `rows-unit-retry` x2 -> `rows-drop ... sent=16 rowsDroppedOnFallback=16 action=fail-closed-no-text-answer`; 0 `/completion`, 0 `text_path=completion`; status `rowsDroppedOnFallback=16` |
| 2 | **adaptive slot budget** | real `n_ctx` from `/props` (2 attempts, 1.5 s + 4 s), capped by `slotCtxTokens`; bounded generation reserve; **shrink K**, never all-or-nothing first; logs `n_ctx_slot`, `slotCtxTokens`, `prompt_tokens_est`, `genReserve`, `rowsBudget`, `rowsBudgetDropped`; counter `rowsBudgetDropped/budgetDropped` | (a) `n_ctx_slot=512 slotCtxTokens=512 genReserve=256 rowsBudget=188` -> `sent=16 used=16`; (c) `rowsBudget=6` -> `sent=6 used=6 rowsBudgetDropped=10` |
| 3 | **producer gates in-product** | `PR>=K/4`, `max pair cos<=0.90`, `>=3` shared-vocab ids, norm 0.55 ±10%, no row repeated xK; **non-destructive**: `rowsDiversityShortfall` + K reduced, request still runs | (d) media packet: `pr=1.376 max_cos=0.982 ids=3 gates=max-pair-cos,participation action=reduce-k from=8 to=4`; status `rowsDiversityShortfall=4` (4 pool builds across retries) |
| 4 | **short ask + module-off** | short asks keep row-bearing packets; module-off erases only content-only packets when `positionsSent>0` | code path + `[io-matrix] short-ask rows-kept ... action=no-erase`; memo missions with rows unchanged (a) |
| 5 | **status JSON** | `window5.unitPipeline` gains `rowsNotRouted`, `rowsDroppedOnFallback`, `rowsDiversityShortfall`, `budgetDropped`, `rowsBudgetDropped`; frontend `window5.rowLoss` reports the same counters from the log tail | `/api/system/status` observed in every scenario (see result JSONs) |
| — | golden tests | `GOLDEN PASS checks=39 failures=0`; existing `UnitSoftPositionsTest.*` 6/6 | (e) |

---

## 1. What changed (diff)

Six source files + one header + one test + one config artifact. No config
dot-path was added (all new knobs are env-only, so the config validator stays
clean and `config/phoenix.json` is untouched).

### 1.1 `phoenix_ui_status.hpp` — the counters

```diff
   std::atomic<std::uint64_t> widthDropped{0};
+  std::atomic<std::uint64_t> diversityDropped{0};   // rowsDiversityShortfall
+  std::atomic<std::uint64_t> rowsNotRouted{0};      // split off, rows present
+  std::atomic<std::uint64_t> fallbackDropped{0};    // rows lost on failure
+  std::atomic<std::uint64_t> budgetDropped{0};      // rowsBudgetDropped
   std::atomic<std::uint64_t> emptyCalls{0};

 inline void recordUnitPipeline(..., std::size_t dim = 0,
+                               std::size_t diversityDropped = 0,
+                               std::size_t budgetDropped = 0);
+inline void recordRowsDiversityShortfall(std::size_t n = 1);
+inline void recordRowsNotRouted(std::size_t n = 1);
+inline void recordRowsFallbackDropped(std::size_t n = 1);
+inline void recordRowsBudgetDropped(std::size_t n = 1);

 // unitPipelineJson():
+      {"rowsDiversityShortfall", ...}, {"rowsNotRouted", ...},
+      {"rowsDroppedOnFallback", ...}, {"budgetDropped", ...},
+      {"rowsBudgetDropped", ...},   // same counter as budgetDropped
```

`116_section_tail.inc` already exposes `unitPipelineJson()` inside
`window5`, so `/api/system/status` gains the fields with no further wiring.

### 1.2 `row_producer_gates.hpp` (new) — gates + budget + fail-closed policy

Header-only pure rules shared by the gateway and the tests:

- `RowsDiversityConfig/RowsDiversity/measureRowsDiversity()` — the five gates,
  measured on the packet that would be attached. Single-row packets are not
  failed on the pair-cosine gate (no pairs).
- `reducedKForDiversity()` — K after a shortfall:
  `min(K, floor(4*PR), distinctRowsAtCos90)`, minimum 1 (a rank-1 packet
  becomes the gist row, not K copies).
- `planRowsBudget(nCtxSlot, configuredSlot, promptChars, charsPerToken,
  maxTokens, tipExtra, desiredRows, maxRowsOverride)` — real slot, bounded
  reserve (`maxTokens+8+tip`, clamped to <= slot/2), floor-reserve second
  chance, `grantedRows`, `rowsBudgetDropped`.
- `rowsFailurePolicy()/isRetryableRowsError()` — `positionsSent>0`: retry only
  `status 5xx/429/connect/reset/broken pipe`, then **always fail closed**;
  `fallbackAllowed` is false for every rows-bearing failure. `positionsSent==0`
  keeps the legacy text heal path.

### 1.3 `module_overrides/llama_split_backend_client.cpp`

- includes `row_producer_gates.hpp`; `poolPayloadUnitRows()` now takes
  `host/port`.
- `unitVocabCached(nEmbd)` — optional shared-vocab artifact
  (`config/io/unit_vocab_64.f32`, ids from `unit_vocab_64.ids.txt`); missing
  artifact disables only gate (c) with a log line.
- `probeServerSlotCtx()` — GET `/props` -> `default_generation_settings.n_ctx`,
  cached per endpoint, two attempts (the first outbound connection from a fresh
  process can lose a 1.5 s budget to loopback/AV warm-up; observed).
- budget: `chars/3` -> configurable `charsPerToken` (default **6.0**, matching
  `context_window_pack.hpp`); `slotCtx = min(real n_ctx, slotCtxTokens)`;
  bounded reserve; `rowsBudget` logged; K clipped to the budget per packet;
  `rowsBudgetDropped` counted once (per packet).
- producer gates after norm scaling: log `rows-diversity shortfall
  ... action=reduce-k from=K to=K'`, record the counter, re-pool to K' and
  rescale. The request is **not** rejected.
- `hiddenStatePipeline()`: prompt fitting also uses
  `min(real n_ctx, slotCtxTokens)`; on a unit failure with `positionsSent>0`
  it retries the unit path once (`AI_ROWS_FAIL_RETRY`), then returns an error
  with `rowsDroppedOnFallback`; `/completion` can only run when
  `positionsSent==0`.
- `buildPayload()`: module-off erase moved after pooling; row-bearing packets
  survive when `positionsSent>0`; `unitIterationPipeline()` returns
  `positionsSent` on every path (including catch) so the caller can tell a rows
  run from a text run.
- `llamaSplitChat()`: `effectiveMaxTokens<=32` keeps row-bearing packets
  (`unitOptionsHaveRows`), logs `short-ask rows-kept`.

### 1.4 `main_hub_parts/112_section_before_contexthint.inc`

```diff
         std::cerr << "[io-matrix] rows-not-routed=1 ... count=" << seq << std::endl;
+        phoenix::ui_status::recordRowsNotRouted();
         rt["rowsNotRouted"] = true;
```

### 1.5 `frontend_server.cpp` — the other `window5` surface

`window5.rowLoss` reports `rowsNotRouted`, `rowsDroppedOnFallback`,
`rowsDiversityShortfall`, `budgetDropped` counted from the gateway log tail
(this process has no shared memory with the gateway; the authoritative process
counters are in the gateway `/api/system/status`).

### 1.6 artifacts / tests

- `config/io/unit_vocab_64.f32` (64 x 4096 f32) + `unit_vocab_64.ids.txt` —
  the shared-vocab table for gate (c) (the 64 memo-token embeddings used by the
  isolated probe).
- `tests/gtest/unit/multimodal/test_rows_gates_budget.cpp` — 16 golden tests
  (gate verdicts, budget numbers, fail-closed policy). Compilable in the normal
  gtest glob (`for /r tests\gtest ...`), syntax-checked in this round.
- `build/tmp/rows_fix_20261125/golden_rows_gates.cpp` — standalone golden
  harness (same expectations), `GOLDEN PASS checks=39 failures=0`.

---

## 2. Before logs (production snapshot, frozen 2026-11-25 22:00)

`build/tmp/rows_producer_20261125/prod_gateway_snapshot.err.log`
(10 511 lines):

```
56  [io-matrix] budget-none slot_ctx=682 prompt_tokens_est=899  gen_reserve=265 dropped_rows=160 action=drop-do-not-send
56  ... prompt_tokens_est=704 ...      (samples)
56  ... prompt_tokens_est=1018 ...
0   [io-matrix] rows-not-routed
0   falling back to /completion
10  [io-matrix] delivery sent=16 used=16
```

The `prompt_tokens_est` values are `chars/3` of prompts the fitter had already
sized to ~682-token slots; 899/1018 > 682-265 = 417, so the rows were dropped
before send. This is fixed by (i) planning from the real slot and (ii) using
the packer's 6 chars/token instead of 3.

---

## 3. Isolated verification setup

Harness `build/tmp/rows_fix_20261125/verify_rows.ps1` (+ `rows_fix_common.ps1`),
one sidecar per scenario, each with its own `AI_BASE_DIR`/DB/workspace/logs:

- (a)/(c): private CPU units backend `llama-server-cpu-units.exe` on `:5106`,
  `-c 512 --parallel 1` -> real `n_ctx_slot=512`.
- (b)/(d): `fake_units_server.py` on `:5199`, HTTP **503** on every request —
  a units backend that is definitively down (a blackholed loopback port is not
  a usable test on this box: the client's nonblocking connect waits the full
  HTTP timeout, and the mission's string logit_bias makes `/tokenize` calls
  first; see §8.2).
- mission `rel-01` from `build/tmp/rows_producer_20261125/missions.json`,
  two 8-row context packets (`matrices_distinct/rel-01-a/b`) or one 16-row
  media packet (`gate/production_rows.f32`), `context_units` at tip,
  `io.matrix.requireDelivery=true`.

Run:

```
cd build\tmp\rows_fix_20261125
pwsh -NoProfile -File verify_rows.ps1 -Scenario a   # 5121 + 5106
pwsh -NoProfile -File verify_rows.ps1 -Scenario b   # 5122 + 503 units
pwsh -NoProfile -File verify_rows.ps1 -Scenario c   # 5123 + 5106, tiny slot/K
pwsh -NoProfile -File verify_rows.ps1 -Scenario d   # 5124 + 503 units, media
golden_rows_gates.exe
```

---

## 4. Results (all PASS)

| scenario | check | result |
|---|---|---|
| **a** memo mission | `sent=16`, `used=16`, facts **4/4**, deliverable 196 chars | **PASS** |
| **b** unit-path failure | retry then fail closed; `rowsDroppedOnFallback=16`; 0 `/completion`; deliverable empty | **PASS** |
| **c** tiny slot + row cap | `sent=6`, `used=6` (>0), `rowsBudgetDropped=10`, reply non-empty | **PASS** |
| **d** media packet | `rowsDiversityShortfall` fires, `action=reduce-k from=8 to=4`; status counter | **PASS** |
| **e** golden | 39/39 checks; existing `UnitSoftPositionsTest.*` 6/6 | **PASS** |

### (a) 16-token memo mission — used=16 + 4/4 values

```
[io-matrix] rows-slot-probe attempt=0 status=0 bytes=0 err=generate-timeout
[io-matrix] rows-slot-probe attempt=1 status=200 bytes=6356 err=-
[io-matrix] rows-slot n_ctx_slot=512 source=/props ... action=use-real-slot
[io-matrix] rows-budget n_ctx_slot=512 slotCtxTokens=512 prompt_tokens_est=68 genReserve=256 rowsBudget=188 desired_rows=16 granted_rows=16 rowsBudgetDropped=0 placement=tip
[io-matrix] unit-soft sent=16 projected_rows=0 width_dropped=24 budget=188 rowsBudget=188 rowsBudgetDropped=0 placement=tip row_norm_target=0.55
[io-decomp] context_units_used=16 skipped=0
[io-matrix] delivery sent=16 used=16 skipped=0 require_delivery=true placement=tip effective=tip tip_repeated=1
```

deliverable (`runtime_store/mission_workspace/rel-01/deliverable.md`):

```
STATUS: The memo contains the code, site, batch, and shift time.
## Findings
code: VX4471
site: Cinder9
batch: N7Q
shift time: 0620
```

status `window5.unitPipeline`: `rowsDiversityShortfall=0`,
`rowsDroppedOnFallback=0`, `rowsNotRouted=0`, `budgetDropped=0`.

### (b) dead/failing units — fail closed, no silent `/completion`

```
[io-matrix] rows-unit-retry sent=16 err=/phx/generate bad status 503: {"ok":false,"error":"units backend unavailable (isolated verification)"} action=retry-unit-path
[io-matrix] rows-unit-retry sent=16 ok=false action=fail-closed
[io-matrix] rows-drop reason=unit-path-failed sent=16 rowsDroppedOnFallback=16 err=... action=fail-closed-no-text-answer
```

- `falling back to /completion`: **0**; `text_path=completion`: **0**.
- `context_units_used`: never logged (no request reached a model).
- deliverable: empty (facts 0/4).
- status: `rowsDroppedOnFallback=16`, `softPositions=64` (4 pool builds across
  the probe/actual/feedback/retry), `rowsDiversityShortfall=0`.

Before the fix this exact path fell through to `textCompletionFallback` and
returned a normal-looking 200 text answer with the rows gone.

### (c) tiny slot — fewer rows, still used>0

```
[io-matrix] rows-budget n_ctx_slot=512 slotCtxTokens=512 prompt_tokens_est=68 genReserve=256 rowsBudget=6 desired_rows=16 granted_rows=6 rowsBudgetDropped=10 placement=tip
[io-matrix] rows-budget-shrink desired=16 rowsBudget=6 rowsBudgetDropped=10 action=send-fewer-rows
[io-matrix] budget-exhausted budget=6 used=6 desired_k=8 rowsBudgetDropped=10 action=stop-pooling
[io-matrix] unit-soft sent=6 ... rowsBudgetDropped=10 ...
[io-decomp] context_units_used=6 skipped=0
[io-matrix] delivery sent=6 used=6 ... require_delivery=true ...
```

(before: the same budget would have been `budget-none` and 16 rows dropped).
status: `budgetDropped/rowsBudgetDropped=20` (2 pool builds × 10).

### (d) media packet — diversity shortfall, K reduced, request still runs

```
[io-matrix] rows-budget n_ctx_slot=unknown slotCtxTokens=682 ... rowsBudget=349 desired_rows=8 granted_rows=8 rowsBudgetDropped=0 placement=tip
[io-matrix] rows-diversity shortfall k=8 rows=8 distinct=8 pr=1.37595 max_cos=0.981725 mean_cos=0.820551 ids=3 vocab_checked=1 gates=max-pair-cos,participation action=reduce-k from=8 to=4 rowsDiversityShortfall=1
[io-matrix] unit-soft sent=4 ... 
```

- the packet is **not rejected**: K drops 8 -> 4 and the request continues;
- status `rowsDiversityShortfall=4` (4 pool builds: probe/actual/retry), and
  after the 503 the request fails closed (scenario b covers that path);
- on this pooled packet the shared-vocab-id gate did not fire (ids=3 meets
  `>=3`); the source 16-row media packet was 2 ids in the isolated probe. The
  gate combination is what fires, exactly as designed.

### (e) golden tests

```
$ golden_rows_gates.exe
GOLDEN PASS checks=39 failures=0
$ gtest_runner.exe --gtest_filter=UnitSoftPositionsTest.*
[==========] 6 tests from 1 test suite ran. (8 ms total)
[  PASSED  ] 6 tests.
```

New gtest file compiles clean with `g++ -fsyntax-only` (gtest + nlohmann
includes). Full gtest suite was **not** rebuilt in this round (no compile.bat).

---

## 5. Maintenance-window activation (one build + one restart)

No config edit and no env var is required. The production defaults are:
gates on, fail-closed on, budget from the real slot, 6 chars/token.

```
:: ---- maintenance window: one build, one restart -----------------------
cd /d E:\079\v6.0Alixander\phoenix

:: 1) stop the gateway/frontend (compile.bat also taskkills llama-server.exe)
taskkill /IM phoenix_main.exe /F
taskkill /IM bug_shooter.exe /F

:: 2) THE one build
compile.bat

:: 3) restart the LLM with the exact production command line
::    (outsides\llamacpp\build-cuda\bin\Release\llama-server.exe, :8082,
::     --ctx-size 2048 --parallel 3, GGUF blob as today), then:
start_079_oneclick.bat
::    (or the service/supervisor's normal start; it launches phoenix_main.exe
::     plus the --frontend-only=1 child)
```

Post-restart acceptance (2 minutes, scheduled window):

1. `curl http://127.0.0.1:5080/api/system/status` ->
   `window5.unitPipeline` contains `rowsNotRouted`, `rowsDroppedOnFallback`,
   `rowsDiversityShortfall`, `budgetDropped`, `rowsBudgetDropped`.
2. One memo mission tick in `runtime_store/long_run/gateway.err.log` shows
   `[io-matrix] rows-budget n_ctx_slot=682 slotCtxTokens=682 genReserve=... rowsBudget=...`
   and `[io-decomp] context_units_used=16`, `delivery sent=16 used=16`.
3. No new `budget-none` lines; no `falling back to /completion` after
   `rows-drop`.
4. If `rows-drop reason=unit-path-failed ... action=fail-closed-no-text-answer`
   appears, the mission/chat request now errors instead of silently answering
   without rows — alert on it; it is a units-server problem, not a row loss.

Expected window cost: one production build (the expensive step) + one restart
of gateway/frontend and llama-server; no DB migration, no config change.

### Rollback

Keep a copy of the current `phoenix_main.exe` before the window. Rollback = stop
the processes, restore that binary, restart (llama-server unchanged). Removing
the source change = revert the six files in §1 and delete
`row_producer_gates.hpp`, the test and `config/io/unit_vocab_64.*`; there is no
stored state to migrate.

---

## 6. Env knobs (all optional, defaults in parentheses)

| env | meaning |
|---|---|
| `AI_ROWS_GATE_ENABLED` (1) | producer gates on/off |
| `AI_ROWS_GATE_MAX_PAIR_COS` (0.90) | gate (b) |
| `AI_ROWS_GATE_NORM_TOL` (0.10) | gate (d) tolerance around 0.55 |
| `AI_ROWS_GATE_MIN_VOCAB_IDS` (3) | gate (c) |
| `AI_IO_MATRIX_VOCAB_PATH` (`config/io/unit_vocab_64.f32`) | shared-vocab table |
| `AI_IO_MATRIX_VOCAB_IDS_PATH` (`config/io/unit_vocab_64.ids.txt`) | vocab ids |
| `AI_ROWS_FAIL_RETRY` (1) | one unit-path retry on transient errors |
| `AI_IO_MATRIX_PROMPT_CPT` (6.0) | prompt chars per token for the rows budget |
| `AI_ROWS_BUDGET_MAX_ROWS` (0 = off) | hard cap on rows/request (small-slot deployments) |

Note: `AI_IO_MATRIX_MAX_ROWS` is a **different, pre-existing** knob (artifact
loader row cap, default 64) read by `external_mixed_modal_io.cpp`; the budget
cap is `AI_ROWS_BUDGET_MAX_ROWS` on purpose.

---

## 7. Artifacts / reproduction

All sidecar artifacts are under `build/tmp/rows_fix_20261125/`:

| path | content |
|---|---|
| `build/phoenix_rowsfix.exe` | sidecar gateway (sha256 `6F2862CF…`), built with `tools/build_parallel.ps1 -Target next -Incremental` (no `compile.bat`) |
| `golden_rows_gates.cpp/.exe` | standalone golden harness (39 checks) |
| `rows_fix_common.ps1`, `verify_rows.ps1`, `fake_units_server.py` | isolated harness |
| `arms/rows-{a,b,c,d}/logs/{stdout,stderr}.log` | per-scenario gateway logs |
| `results/scenario_{a,b,c,d}.json` | checks, excerpts, status snapshot, deliverable |
| `build/next.parallel.summary.json`, `build3…` | build wall-clock + object cache evidence |
| `backend/` | CPU units backend log, fake-units log, pids |

Reproduce:

```
pwsh -NoProfile -File tools\build_parallel.ps1 -Target next -Mode parallel -Jobs 8 `
  -Incremental -OutDir build\tmp\rows_fix_20261125\build `
  -OutExe build\tmp\rows_fix_20261125\build\phoenix_rowsfix.exe
cd build\tmp\rows_fix_20261125
pwsh -NoProfile -File verify_rows.ps1 -Scenario a
pwsh -NoProfile -File verify_rows.ps1 -Scenario b
pwsh -NoProfile -File verify_rows.ps1 -Scenario c
pwsh -NoProfile -File verify_rows.ps1 -Scenario d
```

---

## 8. Limitations / notes

1. **Isolated, CPU, one tick per mission.** Same caveats as
   `rows_ab_relevance.md` §14.8 / `rows_producer_and_path.md` §6.
2. **Dead loopback port is not a fast failure on this host.** A nonblocking
   `connect()` to a closed 127.0.0.1 port neither connects nor errors (the
   client waits its full HTTP timeout), and the mission's string `logit_bias`
   makes one `/tokenize` call per bias word first. The verification therefore
   uses a units backend that answers **503** (deterministic unit-path
   failure). This is pre-existing client behaviour, not part of the fix; the
   fail-closed path is exercised identically.
3. **The first `/props` probe can lose a short timeout** on a fresh process
   (observed `generate-timeout` on attempt 0, 200 on attempt 1); the probe
   retries once with 4 s and logs both attempts. If both fail, the configured
   `slotCtxTokens` is used (conservative) and the prompt fitter applies the
   same cap, so no over-budget request is sent.
4. **Gates are non-destructive by contract.** A rank-1 packet is reduced to
   its gist row (K=1) rather than dropped; a genuinely zero budget is still
   the only path that drops all rows, and it is logged with the real numbers.
5. **Gate (c) vocabulary** is the 64-id table extracted for the isolated
   memo/media probes (`config/io/unit_vocab_64.f32`). It is a lower bound on
   distinct ids; the numeric gates remain primary. A missing artifact disables
   only gate (c), with `vocab=unavailable` logged once.
6. **No production change** was made: no file under the production build path
   was replaced, no restart, no `compile.bat`, no GPU, no git command.
