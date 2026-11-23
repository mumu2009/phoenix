# Three GPU-audit fixes — implementation + isolated evidence (v10.1, 2026-11-22)

Source audit: `doc/v10.1/gpu_efficiency_and_rsi_trial.md`.
All three fixes are flag-gated, implemented in the working tree only, and verified
without touching the live production processes (`:5096` pid 44208, `:8082` pid
39068, frontend `:5081` pid 26304, `:8093` pid 51624, `:8100` pid 17624).

Rules honoured:

* production gateway/frontend/llama-server **not stopped, not restarted, not rebuilt**;
* **no `compile.bat`** (it task-kills `phoenix_main.exe` / `llama-server.exe`);
  only sidecar/TU compile checks with unique outputs under
  `build/tmp/v101_fix/` and harness binaries under the same directory;
* **no git commit**; the one tag created by an RSI `keep_mode=tag` verification
  task was deleted immediately (`rsi/T901-cpu-unaffected-20261122-144357`);
* unique ports/outputs: harnesses use no network ports; RSI tests use private
  queue/ledger files under `tmp/v10.1_fix3/`;
* private processes stopped and verified: RSI supervisors exited, no private
  llama-server / cmd canary process, GPU still owned only by production pid 39068.

Production PIDs were identical before and after (44208 / 39068 / 26304 / 51624 /
17624 / 21200), and the GPU tenant remained solely pid 39068.

---

## Fix 1 — HINT REGENERATION WASTE (bounded TTL cache)

**Problem (audit Table 7 / Table 10 #5):** the frontend one-sentence hint
(`/v1/chat/completions`, `max_tokens=32`) was regenerated on every
`/context/hint` poll: 320 calls / 17 min (~3.2 s cadence) = 92 % of GPU
requests and ~90 % of GPU busy time. The keywords change every poll because they
come from the recurrent hidden state, so prompt/exact-text dedupe cannot help;
the *conversation window* is unchanged.

**Implementation**

* New header `hint_cache.hpp` (pure C++17, no I/O):
  * FNV-1a 64 conversation hash `hashConversation(sessionId, window, mode)`;
  * `HintCache` bounded TTL/LRU: `lookup`, `store`, `invalidateSession`,
    `clear`, `stats`, `size`; mutex-guarded (drogon IO threads poll in parallel);
  * key = `sessionId + '#' + hash(conversation window, mode)`; TTL from
    `frontend.hintCacheMs` (default 30000 ms; `0` = disabled/pre-fix);
    bounded by `frontend.hintCacheMaxEntries` (default 256, oldest evicted);
  * empty hints are not cached (a failed model call must not hide recovery).
* `frontend_server.cpp`:
  * `ContextService::hintFor()` — used only by `POST /context/hint`: hit returns
    the stored bytes with **no model call**; miss calls
    `prepareChatContext()` (unchanged chat path) and stores the result;
  * invalidation: every real chat turn (`/api/chat` proxy, `new-user-turn`) and
    every assistant reply (`/context/record`, `assistant-reply`);
    explicit refresh: `{"refresh":true}` or `?refresh=1` on `/context/hint`;
  * logging: `[hint-cache] hit|miss|store|invalidate ...` with
    `saved_calls=1 saved_tokens=<est>` and cumulative totals;
  * context-hint response now carries `cached`, `refreshed`, `cacheAgeMs`,
    `savedTokens`, `hintCache{...}` (hits/misses/evictions/savedTokens/
    summaryModelCalls);
  * accounting: `SummaryModel::modelCalls_/lastCallTokens_` estimate the
    prompt+generation tokens each avoided call would have burned.
* `config/phoenix.json` (gitignored config, edited on disk):
  `frontend.hintCacheMs=30000`, `frontend.hintCacheMaxEntries=256`.
  Flag revert = `frontend.hintCacheMs=0`, no code change.

**Isolated evidence** — `tmp/v10.1_fixes/hint_cache_harness.cpp` compiled against
the same `hint_cache.hpp` (`build/tmp/v101_fix/hint_cache_harness.exe`):

```
[hint-cache] miss session=session-A reason=fresh (model call #1)
[hint-cache] hit session=session-A age_ms=1000 saved_calls=1 saved_tokens=87 ...
[scenario-A] requests=10 model_calls=1 cache_hits=9 saved_tokens=783
[PASS] A: 10 identical polls -> exactly 1 model call
[PASS] A: 10 identical polls -> 9 cache hits

[scenario-B] window_ms=300000 interval_ms=3200 requests=94
             model_calls_without_cache=94 model_calls_with_cache=10
             hits=84 gpu_request_drop_pct=89.3617
[PASS] B: GPU request count drops >85% on identical load

[PASS] C: new user turn forces a fresh model call
[PASS] C: explicit refresh regenerates even when unchanged
[PASS] C: refreshed hint byte-equals fresh temp-0 generation
[PASS] D: ttl-1 is still a hit / ttl is an expired miss
[PASS] E: cache stays bounded at maxEntries (1000 sessions -> 256 entries)
[PASS] F: ttl=0 -> every poll calls the model (pre-fix)
[PASS] G: cached hint == fresh temp-0 generation (byte comparison)
RESULT: ALL PASS failures=0
```

5-minute identical-load run (3.2 s cadence): **94 model/GPU requests → 10**
(one per 30 s TTL window), **−89.4 %**, 84 cache hits. Correctness at temp 0:
the cached bytes equal a fresh generation for the same conversation (byte
comparison), and a changed conversation or a forced refresh produces a real miss.

**Compile check:** `frontend_server.cpp` with the production conan flags
(`-std=c++20 -fsyntax-only`, all conan includes) → **exit 0**
(`build/tmp/v101_fix/frontend_syntax.log`).

**Caveat:** the rule "no compile.bat / production untouched" means the frontend
binary was **not** relinked, so the wiring is verified by TU compile + header
harness + code path review; it takes effect on the next deliberate frontend build
and restart. Behaviour on a miss is unchanged (same `prepareChatContext`).

---

## Fix 2 — CLIENT CONTEXT STARVATION (slot-consistent budget + explicit truncation)

**Problem (audit Table 8):** the gateway planned against `mission.ctxSize = 4096`
(× ngram 2 = 8192 causal tokens) while the real server slot
(`main.inference.slotCtxTokens`, confirmed `n_ctx = 682` on `/props`) holds 682
tokens; the client `hiddenStatePipeline` defaulted to a hard-coded
**3584-token** ctxBudget (5.2× the slot). A 60,806-char deliverable was packed to
49,152 chars / ~8192 tokens, "fitted" to ~6400 tokens, and then cut server-side
to 682 tokens **with no client-side truncation statistic**. `causal_prefix_chars`
logged only the short static brief (71–117 chars) and hid the mismatch.

**Implementation**

* `context_window_pack.hpp`: new single source of budget truth
  `SlotPromptBudget` / `slotPromptBudget(slot, genReserve, overhead, ngram)`:
  generation reserve is **never clamped away** (it is a real output
  requirement); template/overhead shrinks first, then the prompt.  The prompt
  keeps ≥ half the slot unless generation needs more than that;
  `positions + generation + overhead == slot` always holds.  `tokens =
  positions × ngram`, `chars = tokens × 6`; `PackOptions.causalTokenOverride`
  replaces the old `ctxTokens × ngram` pack estimate.
* `main_hub_parts/111_class_gatewayserver.inc`:
  * resolves `main.inference.slotCtxTokens` **once** (env `AI_SLOT_CTX_TOKENS`);
  * caps `mission.ctxSize` by the real slot and uses `slotPromptBudget` for both
    the packer (`causalTokenOverride`) and `maxPromptChars`;
  * passes `opts["ctxTokenBudget"] = slotCtxTokens` (was `packOpt.ctxTokens`);
  * logs `[ctx-budget] stage=plan|fit ... slot=.. prompt_positions=.. prompt_tokens=..`;
  * logs the explicit statistic when the deliverable does not fit:
    `[llama] ctx-truncated sent=.. budget=.. slot=.. dropped=.. deliverable=.. resume=.. scope=.. stage=pack`.
* `module_overrides/llama_split_backend_client.cpp`:
  * `ctxBudget` = `main.inference.slotCtxTokens` (682) instead of 3584, clamped
    to the physical slot (a gateway `ctxTokenBudget` request can never exceed it);
  * `fitPromptToTokenBudget()` takes the slot-derived `explicitBudgetTokens` and
    reports `outTruncated` / `outBudgetTokens`;
  * when the prompt is actually cut, emits
    `[llama] ctx-truncated sent=<chars> budget=<tokens> slot=<tokens> orig=<chars> gen_reserve=.. ngram=..`;
  * results carry `ctxSentChars`, `ctxBudgetTokens`, `ctxSlotTokens`,
    `ctxTruncated` so callers/tests can assert the delivery budget.

**Isolated evidence** — `tmp/v10.1_fixes/ctx_budget_harness.cpp` uses the real
headers and the real audited 60,806-char deliverable
(`runtime_store/mission_workspace/tr-18029-57/deliverable.md`):

```
[input] chars=60806
[plan] slot=682 cap=682 gen_reserve=256 overhead=85
       prompt_positions=341 prompt_tokens=682 prompt_chars=4092
[pack] recentFullChars=4092 droppedChars=56714 causalTokenBudget=682
[compose] static=60 dynamic=67 resume=4092 total_chars=4221
[client] slot=682 budget_tokens=724 budget_positions=362
         prompt_tokens_est=1056 truncated=1 sent_chars=2896 sent_tokens_est=724
[llama] ctx-truncated sent=2896 budget=724 slot=682 orig=4221
         gen_reserve=320 ngram=2
[PASS] plan: positions + reserves == slot (no over-commit)
[PASS] pack: a 60,806-char deliverable is explicitly truncated (not silent)
[PASS] client: sent tokens <= slot-derived budget
[PASS] client: prompt positions + generation fit the real slot
[pre-fix] pack_recent=49152 client_ctxBudget=3584 client_budget_tokens=6400
          client_sent_tokens=6400 slot=682 sent_vs_slot_pct=938
[PASS] pre-fix: client budget was >5x the real slot (5.2x mismatch)
[edge] gen_reserve_request=512 -> gen=512 overhead=0 prompt_positions=170 prompt_tokens=340
[PASS] edge: generation reserve is never clamped away
[PASS] edge: prompt + generation + overhead still equals the slot
RESULT: ALL PASS failures=0
```

Interpretation: with the fix the prompt is deliberately filled to the slot-
derived window (4092 chars packed; the client tail-clips to 724 text tokens =
362 packed positions + 256 generation + 64 template = 682) and the reduction from
60,806 deliverable chars to the sent window is **logged explicitly**, not silent.
Pre-fix the client believed it sent 6400 tokens (938 % of the slot) and had no
truncation statistic; the extra tokens were silently dropped server-side.

**Compile checks:** `main.cpp` (contains all `main_hub_parts/*.inc`, i.e. the 111
changes) and `module_overrides/llama_split_backend_client.cpp`, both with the
production conan flags → **exit 0**
(`build/tmp/v101_fix/main_syntax.log`, `llama_client_syntax.log`).

**Caveat:** the harness's token counts are estimates (chars/4); the live client
uses the server's `/tokenize`. The slot arithmetic
(`positions + generation + template == 682`) is exact and unit-checked.

---

## Fix 3 — RSI GPU GUARD NOT ENFORCED (wired, blocks/waits)

**Problem (audit §4.4 #1):** `Wait-RsiGpuBudget()` existed in `rsi_common.ps1`
but had **no call site** in `rsi_supervisor.ps1`; `gpu_guard: "declared"` only
recorded intent and never sampled the GPU.

**Implementation**

* `rsi_common.ps1`:
  * new pure decision `Test-RsiGpuBudgetState` (allow ⇔ `util < MaxUtil` ∧
    `freeMB ≥ MinFreeMB`; nvidia-smi unavailable ⇒ allow, logged as degraded);
  * `Wait-RsiGpuBudget` now logs **ALLOW** and **DENY** with measured util/free,
    required thresholds, attempts and waited seconds; accepts `-TaskId/-Stage`.
* `rsi_supervisor.ps1`:
  * `Get-TaskGpuDeclaration` reads `needs_gpu` / `gpu_bound` / `gpu` (bool,
    string or object with `min_free_mb`/`max_util_pct`/`wait_sec`/`private_llama`)
    and top-level `gpu_*` overrides; non-GPU tasks are untouched;
  * `Invoke-RsiGpuGate` is called **before any step** of the task
    (`stage=task-start`). `gpu_guard=declared|enforce|on` enforces;
    `off|none|disabled|false` is a loudly logged escape hatch;
  * a deny writes a `refusals.jsonl` record, a `REVERT` ledger finish with
    `reason=gpu-guard-denied: util=.. free=.. need ..` and artifact fields
    `gpu_guard=deny`, `private_llama_started=false`; **no build/test/eval runs**;
  * new `Start-RsiPrivateLlamaServer` refuses unless `-GuardPassed` is true,
    waits for its TCP port, logs pid/port, and is always stopped in a
    `finally` by `Stop-RsiPrivateLlamaServer` (orphan check logged).
* `verifier_manifest.json` re-locked for the two changed scripts (the RSI hash
  lock would otherwise refuse to run); previous hashes recorded in its note.

**Isolated evidence** — private queue/ledger under `tmp/v10.1_fix3/`, production
GPU left alone (live: 138 MiB free of 6144, production util >> 30 %):

1. Pure decision unit test (fabricated states):
   `allow(util=5,free=3000)=true`, `deny(util=90)=true`, `deny(free=500)`,
   `unavailable=allow` → 0 failures.
2. Declared-GPU task `T900-gpu-guard-deny` (`needs_gpu=true`,
   `min_free_mb=2048`, `wait_sec=0`, plus a `private_llama` canary that would
   write `private_llama_started.marker`):

```
[INFO] gpu-guard task=T900-gpu-guard-deny stage=task-start declared=true mode=declared
       require util<30% free>=2048MB wait<=0s
[WARN] GPU guard: DENY task=T900-gpu-guard-deny stage=task-start util=86% free=117MB
       < required util<30% free>=2048MB waited=0s attempts=1
[WARN] gpu-guard task=T900-gpu-guard-deny stage=task-start result=deny ...
[WARN] task T900-gpu-guard-deny GPU-BLOCKED reason=gpu-guard-denied: util=86% free=117MB ...
ledger verdict=REVERT closed=true reason="gpu-guard-denied: util=86% free=117MB ..."
canary marker exists? False      # private llama-server never started
run dir has no build/ or noop.log  # no step executed
```

3. Non-GPU control `T901-cpu-unaffected` (no GPU declaration): build + eval ran,
   `verdict=KEEP`, `value=1.0 / threshold=1`, and the supervisor log contains
   **zero** `gpu*` lines for T901.

---

## Files changed

Production tree (`E:\079\v6.0Alixander\phoenix`):

| file | change |
|---|---|
| `hint_cache.hpp` | **new** bounded TTL/LRU hint cache + FNV conversation hash |
| `frontend_server.cpp` | hint cache wiring, `/context/hint` refresh/cached fields, invalidation, token accounting |
| `context_window_pack.hpp` | `SlotPromptBudget`/`slotPromptBudget`, `PackOptions.causalTokenOverride` |
| `main_hub_parts/111_class_gatewayserver.inc` | slot-aware pack/fit budget, `ctxTokenBudget=slot`, `[llama] ctx-truncated` |
| `module_overrides/llama_split_backend_client.cpp` | slot-derived client ctxBudget, truncation reporting/logging, ctx JSON fields |
| `config/phoenix.json` | `frontend.hintCacheMs=30000`, `frontend.hintCacheMaxEntries=256` (gitignored, edited on disk) |
| `doc/v10.1/three_fixes_20261122.md` | this report |
| `tmp/v10.1_fixes/hint_cache_harness.cpp` | fix 1 harness (sidecar) |
| `tmp/v10.1_fixes/ctx_budget_harness.cpp` | fix 2 harness (sidecar) |

RSI copy (`E:\079\v6.0Alixander\phoenix-rsi`):

| file | change |
|---|---|
| `build/tmp/rsi/rsi_common.ps1` | `Test-RsiGpuBudgetState`, decision logging in `Wait-RsiGpuBudget` |
| `build/tmp/rsi/rsi_supervisor.ps1` | GPU declaration, `Invoke-RsiGpuGate` before tasks, private llama-server guard/start/stop |
| `build/tmp/rsi/verifier_manifest.json` | re-locked hashes for the two scripts |
| `tmp/v10.1_fix3/queue_gpu.json`, `queue_cpu.json` | isolated verification queues |
| `tmp/v10.1_fix3/ledger_gpu.jsonl`, `ledger_cpu.jsonl`, `supervisor_*_console.log` | verification evidence |

Sidecar build outputs (never production binaries):
`build/tmp/v101_fix/{hint_cache_harness.exe, ctx_budget_harness.exe,
frontend_syntax.log, main_syntax.log, llama_client_syntax.log, *.out.log}`.

---

## What is NOT done (honest limits)

* No production binary was relinked/restarted (rules), so fixes 1–2 take effect
  on the next deliberate build+restart. Fix 3 is PowerShell and is effective now
  for any supervisor run (the verifier manifest was re-locked accordingly).
* The exact in-production GPU-request drop depends on the external poller sending
  a stable conversation window per session; if a caller hashes a changing nonce
  into `text`, the cache safely misses (no wrong hint, no saving). The TTL and
  bounded size are config knobs.
* Fix 2's harness token counts are estimates; the live client uses the server's
  `/tokenize`, and the slot arithmetic is exact and unit-checked.

---

## Unit tests added (2026-11-23 completion audit)

The three fixes shipped with harnesses/evidence but **no unit tests**; the 2026-11-22/23 crash left
that gap. It is now closed for fixes 1–3:

| fix | test | cases | what it pins |
|---|---|---:|---|
| 1 hint cache | `tests/gtest/unit/frontend/test_hint_cache_unit.cpp` | 10 | byte-identical hit, TTL/expiry, `ttl<=0` disable, empty-hint non-caching, LRU bound, per-session invalidation, counters, backwards clock, concurrent lookup/store |
| 2 slot budget | `tests/gtest/unit/context_system/test_context_window_pack_unit.cpp` | 13 | `promptPositions + gen + overhead <= slot`; 682-token live slot (old planner returned 8192 = 938 %); ngram factor on text tokens; `causalTokenOverride`; pinned RAG streams do not consume causal budget; JSON clamps |
| 3 GPU guard | `phoenix-rsi/tests/test_rsi_gpu_guard.ps1` | 30 | strict `util < max`, `free >= max(min_free, request+1024)`, request does not lower the floor, `nvidia-smi` absent ⇒ allow, vram-request precedence, historical TDR fixture (nvlddmkm 153 + Display 4101) |

Result: **33/33 gtest cases pass** (`build/tmp/completion_audit/header_unit_tests.exe`) and
**30/30 guard cases pass** (`pwsh -File phoenix-rsi/tests/test_rsi_gpu_guard.ps1`).

**Defect found by the hint-cache test and fixed:** `hashConversation()` chained the session id and the
window with no separator, so `("aa","")` and `("a","a")` hashed identically. `hint_cache.hpp` now
inserts `0x1f` between fields; the test asserts `("s","a") != ("sa","")`. No cache semantics or config
change; the A/A harness is unaffected.

Not covered by design: fix 3's live sampling loop (it needs a real card; the pure decision is tested
instead) and the DB-level emotion/PAD rows (integration-only). See `completion_audit.md` §4.
