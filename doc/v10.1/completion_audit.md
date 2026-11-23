# Completion audit — the 2026-11-22/23 crash residue (v10.1)

**Audit window:** 2026-11-23 19:29 → 20:30 (+08:00)
**Question:** the hard crash ran 2026-11-22 15:16 → 2026-11-23 18:55 and killed several agents
mid-work. What is still **incomplete** today, what was finished, and what is the honest remaining gap?
**Rules honoured:** production `:5096` (pid 8516) and the live llama servers `:8082/:8093/:8100` were
**not restarted or reconfigured**; no `compile.bat`; no git commit; all private builds/workloads used
unique ports and output directories; every private process started by this round was stopped and its
port verified closed; no GPU allocation was made beyond free VRAM (the audit did not allocate *any*
VRAM — the coverage gateway is CPU-only and points at `:8082` read-only).

The three crashed sessions were `f43c350c-09d5-4c58-a4eb-e53cf84f5143` (tip+units empty text),
`338c58ea-d8df-459f-904d-15e14c7da6c0` (full signal tracing) and `37e6679b-28a4-484a-82c0-df0c44a8a9ef`
(fair GPU trial). Their unfinished state was reconstructed from the artifacts they left, not from
memory.

---

## 0. Verdict table

| # | item (crashed session) | was missing | finished by | evidence | remaining gap |
|---|---|---|---|---|---|
| 1 | `f43c350c` empty text on tip+units | the isolation bisect and its write-up; no result had been delivered | live M1 agent (this round); **verified by this audit** | `build/tmp/tipfix_20261123/acceptance_summary.json`, `doc/v10.1/window5_units_empty_fix.md` | production re-run not done (out of scope by rule); fix is flag-gated and off by default |
| 2 | `338c58ea` full signal tracing | `build/tmp/coverage` absent, `doc/v10.1/signal_trace_audit.md` absent | live coverage agent (wrote the doc + gcov-dump hook); **independently cross-checked by this audit** | `doc/v10.1/signal_trace_audit.md`, `build/cov/analysis_b0/`, plus this audit's separate run: `phoenix/build/cov_audit/analysis/`, `cov_run_audit/workload_audit.jsonl` | both coverage runs are isolated sidecars; B0 does not cover the frontend TU, and the chat path times out behind the saturated `:8082` — live production numbers are not claimed |
| 3 | `37e6679b` fair GPU trial | no incident-complete record; partial sampler/logs only | **this audit** | `doc/v10.1/rsi_fair_gpu_trial.md`, `phoenix-rsi/tmp/fair_gpu/*` | the trial itself was never rerun (protocol only); the `:8082` restart inside the window has no single owner in the logs |
| 4 | last-48 h features: missing tests/docs | see §2 | **this audit** (3 new test files + 1 guard test script + docs) | `tests/gtest/unit/frontend/test_hint_cache_unit.cpp`, `test_corpus_dedupe_unit.cpp`, `tests/gtest/unit/context_system/test_context_window_pack_unit.cpp`, `phoenix-rsi/tests/test_rsi_gpu_guard.ps1` | PAD DB rows and the vision-config application remain integration-only; summary endpoint has evidence but no HTTP test |
| 5 | this audit table | — | **this audit** | this file | — |

---

## 1. Item detail

### 1.1 `f43c350c` — tip-placed unit rows produced empty text (FINISHED, verified)

**What the crashed session never delivered:** the A0 reproduction and the single-variable bisect that
`doc/v10.1/append_before_tip_impl.md` §6.1 item 5 predicted (pack × tip interaction).

**What now exists (produced by the live M1 agent at 19:43, re-read by this audit):**

`build/tmp/tipfix_20261123/acceptance_summary.json`:

| arm | n | non-empty | `context_units_used > 0` | empty-text errors | cue |
|---|---:|---:|---:|---:|---|
| full window-5 payload (`accept20`) | 20 | **20** | 20 | **0** | tip-cue |
| window-5 payload, guard off (`w5_guard_off`) | 5 | **0** | 0 | **5** | — |
| old source (`old_head`) | 3 | **0** | 0 | **3** | — |
| retry-only | 3 | 3 | 3 | 0 | — |
| cue-only | 3 | 3 | 3 | 0 | cue |
| t429 request | 5 | 5 | 5 | 0 | tip-cue |
| id-fixed on/off, old | 3+3+3 | 9 | 0 | 0 | — |

The reproduction and the fix both hold: the exact window-5 payload fails 5/5 without the guard and
passes **20/20** with it, all 20 with `used>0`; the old source fails 3/3. Root cause, fix and the
CPU-only re-run recipe are in `doc/v10.1/window5_units_empty_fix.md` (10 sections, §5 root cause,
§6 fix, §7 acceptance, §8 re-run).

**Verified by this audit:** the artifact files and the doc exist and agree with each other; no
production process was touched. **Not done (correctly):** the production re-run — the fix is a
gateway-side, flag-gated cue (`AI_UNITS_EMPTY_CUE`, default `\n`) with retry; enabling it in
production is a separate, human-approved install (see `m2_m3_2026-11-23.md` §7, which is also
**NOT EXECUTED**).

### 1.2 `338c58ea` — full signal tracing (FINISHED as an isolated audit; see `signal_trace_audit.md`)

**What was missing:** the crashed session had built a static inventory (`build/tmp/signal_trace_20261122/
static_defs.json`, `static_never.json`, `nm_defined.txt`, 15:08–15:12) and had begun a coverage link
(`link_cov.ps1`, `run_isolated_cov.ps1`, `build_frontend.ps1`, 15:12–15:15) when the TDR killed it. It
produced **no** `.gcno/.gcda`, no gateway run, and no `doc/v10.1/signal_trace_audit.md`.

**Who finished it:** the live coverage agent built the instrumented sidecar (`build/cov/`, 72 TUs, a
`PHOENIX_COVERAGE`-only `__gcov_dump()` at E-stop because GCC 16 did not flush on drogon's quit path),
ran the B0 workload, wrote `doc/v10.1/signal_trace_audit.md` (12 sections: coverage by module, zero-count
classification, signal-flow table, the decisive "rows produced then silently dropped" finding and the
`rows-not-routed` fix) and left the analysis in `build/cov/analysis_b0/`.

**Independent cross-check by this audit (different cwd, port, counters):** a second isolated gateway
(own `cov_run_audit/` config, port **5121**, backend read-only `:8082`) with its `.gcda` redirected via
`GCOV_PREFIX` to `build/cov_audit/gcda/`, driven for 12 min (29 metadata endpoints, chat/graph/array,
media rows, corpus/world/self/robots/study ingest, mission lifecycle) plus a 5-min control-plane pass
against the CPU coder. Re-analyzed with a corrected per-TU analyzer (`build/cov_audit/analyze_cov2.py`;
the earlier `analyze_cov.py` re-read one TU for every source). Result agrees on shape and direction:

| metric | B0 (coverage agent) | this audit (5121/5122) |
|---|---:|---:|
| project functions instrumented | 24,058 unique | 6,457 (TU-level, non-vendored) |
| executed | 2,854 (11.9 %) | 1,373 (21.3 %) |
| gateway `main_hub_parts` | 404 / 1,016 (39.8 %) | 443 / 1,020 (43.4 %) |
| `frontend_server.cpp` | 0 / 229 (not covered) | 0 / 256 (child counters lost) |
| `corpus_dedupe.hpp` | — | 7 / 8, `unitKey` 512×, `stampHasUnitKey` 512× |
| `context_window_pack.hpp` | — | 2 / 12 (`slotPromptBudget` 2×) |
| zero-count classification | 19,450 trigger-missing, 354 flag-off, 1,053 Python TU | 4,641 unique: 2,390 dead-no-refs, 2,251 referenced |

**Honest caveats (both runs):** (1) the frontend TU is not covered — in B0 the frontend is never
instantiated; in this audit the `--frontend-only=1` child was force-killed after the parent's E-stop
wedged, so `hint_cache.hpp` reads 0/16 as a *measurement artifact*, not dead code; (2) chat requests
queued behind production hint traffic (`:8082` at 95 % util / ~124 MiB free) and hit the client timeout,
so successful-delivery coverage of the chat response is partial; (3) the numbers are "functions reached
by an isolated gateway", not "functions reached by production today".

**Corroborating availability defect:** this audit independently reproduced the E-stop wedge the B0 doc
records (§8.4): `POST /api/safety/estop` latched, the listener was quit, but the process stayed alive
with stuck backend threads, the HTTP response never came, and the listener had to be terminated by
`Terminate()` (plain `taskkill` first reported "no running instance" while the port was still held).

### 1.3 `37e6679b` — fair GPU trial (FINISHED as an incident record)

**What was missing:** everything after the sampler's last row (15:15:54). No trial result, no incident
write-up. The artifacts stopped mid-window (`window_log.jsonl` has only the pre-window snapshot and the
`stop-8082` event; `mem_variants.jsonl` and the private-server logs never appeared; `gpu_samples.csv`
stops at the first TDR).

**What this audit added:** `doc/v10.1/rsi_fair_gpu_trial.md` — the complete timeline, the verbatim TDR
evidence (nvlddmkm 153 at 15:15:53 and 15:16:01, Display 4101 at 15:16:03, WHEA 17 at 15:17:41), a
section on exactly what the CUDA memory probe was doing (8 GiB allocated and touched on a 6144 MiB
card via the WDDM/UVM fallback, 5.74 GiB/s), the arithmetic showing the declared 4096 MiB slice could
never open (needs 5120 MiB; the card had 129 MiB), and a binding SAFE protocol (free-minus-1 GB,
never probe past VRAM, prefer `cuDeviceTotalMem` totals, one tenant, TDR quarantine).

**Embedded test:** `phoenix-rsi/tests/test_rsi_gpu_guard.ps1` now asserts the 153/4101 fixture against
the live event log, so the incident evidence cannot silently rot.

**Remaining gap:** the trial was **not** rerun. Writing the protocol is the deliverable; a future
window needs a declared start/end and a human go. The `:8082` restart at 15:13:15 has no owner in the
surviving logs (the window script's restore never ran) — recorded as an open attribution question, not
papered over.

---

## 2. Last-48 h feature cross-check (item 4)

Commits inspected: `23a86d3` (PAD + corpus dedupe + vision config), `1459a63` (image head),
`ec118d0` (audio env decomposer), `6d760a9` (ASR spans + 4-class), `a5423c5`/`54a1e07` (summary fix),
`095dd59` (hint cache + slot budget + RSI GPU guard), `00ee27f` (append-before-tip).

| feature | unit test before | doc before | action this round |
|---|---|---|---|
| **hint_cache** (`hint_cache.hpp`) | **none** (only the A/A harness `tmp/v10.1_fixes/hint_cache_harness.cpp`) | `m2_m3_2026-11-23.md` | **added** `tests/gtest/unit/frontend/test_hint_cache_unit.cpp` (10 cases) — TTL, byte-identical hits, LRU, session invalidation, disable, empty-hint, counters, clock-skew, concurrency. **Found and fixed** a hash domain-separation defect (§4.1) |
| **context_window_pack / slot budget** (`context_window_pack.hpp`) | **none** | `three_fixes_20261122.md` | **added** `tests/gtest/unit/context_system/test_context_window_pack_unit.cpp` (13 cases) — slot arithmetic (`prompt+gen+overhead ≤ slot`), 682-token regression, ngram multiplier, override, pinned RAG streams, JSON clamping |
| **corpus dedupe** (`corpus_dedupe.hpp`) | **none** | `pad_and_corpus_fix.md` | **added** `tests/gtest/unit/frontend/test_corpus_dedupe_unit.cpp` (10 cases) — content identity, fingerprint, bounded FIFO, duplicate page still advances the cursor |
| **RSI GPU guard** (`rsi_common.ps1`) | **none** | `gpu_efficiency_and_rsi_trial.md` + new `rsi_fair_gpu_trial.md` | **added** `phoenix-rsi/tests/test_rsi_gpu_guard.ps1` (30 cases) — util/free boundaries, request+1 GB safety rail, `nvidia-smi` absent, vram-request precedence, TDR fixture |
| **image head wiring** (`io_image_head.hpp`) | **exists** (9/9, `test_image_head_wiring.cpp`) | `io_image_head_wiring.md` | none needed |
| **audio 4-class env** (`audio_env_decomposer.hpp`) | span/gate contract test exists (`tools/asr_words_spans_test.cpp`, 79/79); the 4-class *model* is probe-only by design | `audio_env_decomposer_4class.md` | **no unit test added**: accuracy/parity need the trained model (a probe, not a unit), and the pure parts are already covered by the 79/79 span test. Gap documented here |
| **PAD stimulus** | `fromAppraisal`/`padToTensor` are unit-tested (`test_emotion_system.cpp`, `test_emotion_plugin_integration.cpp`); the **DB affect rows** are integration-only (153/153) | `pad_and_corpus_fix.md` | **no new unit test**: the math is covered; the remaining gap is an SQLite integration check (needs the gateway DB harness) — documented, not faked |
| **vision config fix** (`embeddingDim 0 → 128`) | **none** | `vision_variant_config_fix.md` | documented gap: it is a config→env application path in `frontend_server.cpp`; a meaningful test needs the running frontend (HTTP), not a header. Evidence remains the recorded 0→128 application |
| **summary endpoint fix** | evidence-only (`summary_defects_fix.md`) | `summary_defects_fix.md` | documented gap: HTTP endpoint behaviour (404 `/api/chat` vs `/v1/chat/completions`) is integration; the coverage run now shows `[summary] using tinyllama backend … endpoint=/v1/chat/completions` at boot, which is the live proof the fix is compiled in |

### 2.1 Test totals

```
phoenix/build/tmp/completion_audit/header_unit_tests.exe
  [==========] 33 tests from 3 test suites ran.
  [  PASSED  ] 33 tests.
phoenix-rsi/tests/test_rsi_gpu_guard.ps1
  == summary: 30 passed, 0 failed, 0 skipped ==
```

Both new gtest files are auto-picked by `compile_gtest.bat` (`for /r tests\gtest %%f in (*.cpp)`), so
no build-list edit was needed. The sidecar binary above was built with the existing
`build/conan_cflags_gtest.txt` + `libgtest{,_main}.a` under
`build/tmp/completion_audit/` (unique output, no `compile.bat`).

---

## 3. Defects found during the audit

### 3.1 `hint_cache.hpp` — conversation hash was boundary-ambiguous (FIXED)

FNV-1a chained the session id into the seed and then hashed the window with no separator, so
`hash("aa","") == hash("a","a")` (hashing `a` twice from the basis is the same byte stream). The cache's
own key still includes the session string, so this was latent rather than exploitable, but the hash is
also logged/used as `convHash`; a separator removes the ambiguity for one line of code.

Fix: `hint_cache.hpp` now hashes `"\x1f" + window` and `"\x1f" + mode`. The new unit test pins
`("s","a") != ("sa","")`. The A/A harness is unaffected (it uses the same function on both sides).

### 3.2 Observations that are *not* fixed (reported)

1. **Isolated-gateway chat stalls against `:8082`.** Both the sibling run (`cov_run/baseline_b0.jsonl`)
   and this audit saw `/api/chat` exceed the client timeout once `:8082` was saturated; the gateway's
   backend timeout is 300 s by default, so the client gives up long before the server does. Not a
   regression introduced here — a shared-GPU capacity fact — but it means a future trace should either
   point chat at the CPU coder (`:8093`) or declare a maintenance window.
2. **`summary` timeout floor:** `tinyllama.summaryTimeoutMs=5000` is silently raised to 60 s by the
   gateway ("too short for a real completion" in `gw.err.log`). Correct for quality, but it makes the
   effective chat worst case much larger than the config suggests.
3. **The RSI GPU window's `:8082` restart** at 15:13:15 has no owner in the surviving window logs (the
   scripted restore never ran). See `rsi_fair_gpu_trial.md` §1.2.

---

## 4. Remaining gaps (honest)

| gap | why it remains | cheapest closure |
|---|---|---|
| PAD affect rows have no unit/integration test | needs the gateway SQLite harness; the math is already tested | one gtest over `EmotionHistoryStore` asserting non-zero PAD for 3 stimuli |
| vision config application (0→128) untested | config→env path lives in the running frontend | one HTTP smoke asserting the vision embeddingDim in `/api/system/config` |
| summary endpoint has evidence, no HTTP test | endpoint is a live integration | a 3-request smoke pinning `/v1/chat/completions` and non-`tokNNN` output |
| audio 4-class accuracy is probe-only | model-dependent; a unit test would test the fixture, not the model | keep the probe as the release gate (already CI-style) |
| coverage counts reflect an isolated sidecar | production must not be traced in-place | rerun `signal_trace_audit.md` §7 procedure in a declared window |
| fair GPU trial not rerun | needs a declared window + human go | run `rsi_fair_gpu_trial.md` §5 template |

---

## 5. Exact file list for commit

> **`tests/` is gitignored** (`.gitignore:133` in both `phoenix/` and `phoenix-rsi/`). The new test
> files need `git add -f` (or a `.gitignore` exception), exactly like the existing tracked tests under
> `tests/gtest/unit/`. `phoenix-rsi/` is a **separate git repository**.

### 5.1 Authored by this audit (the completion deliverable)

**New tests** (commit with `git add -f`)
- `tests/gtest/unit/frontend/test_hint_cache_unit.cpp`
- `tests/gtest/unit/frontend/test_corpus_dedupe_unit.cpp`
- `tests/gtest/unit/context_system/test_context_window_pack_unit.cpp`
- `phoenix-rsi/tests/test_rsi_gpu_guard.ps1` (separate repo:
  `git -C phoenix-rsi add -f tests/test_rsi_gpu_guard.ps1`)

**New docs**
- `doc/v10.1/rsi_fair_gpu_trial.md`
- `doc/v10.1/completion_audit.md` (this file)

**Modified**
- `hint_cache.hpp` (domain-separation fix, §3.1)
- `doc/v10.1/three_fixes_20261122.md` (added "Unit tests added" section)

### 5.2 Authored by the parallel agents in this round (items 1–2 + M2/M3 surface)

Include these if the commit is meant to capture the whole completion, not just this audit file:

- `doc/v10.1/window5_units_empty_fix.md` (item 1 bisect + fix, new)
- `doc/v10.1/signal_trace_audit.md` (item 2 coverage audit, new)
- `doc/v10.1/m2_m3_2026-11-23.md` (hint-cache A/A + GPU pre-flight, new)
- `main_hub_parts/112_section_before_contexthint.inc` (coverage Fix 1: `rows-not-routed`)
- `main_hub_parts/111_class_gatewayserver.inc` (coverage Fix 2: `__gcov_dump()` under
  `PHOENIX_COVERAGE` only; plus the pre-existing PAD/vision/summary wiring already modified before the
  crash)
- `frontend_server.cpp` (coverage `this`-capture compile fix; pre-existing hint-cache/summary wiring)
- `audio_model.cpp` (pre-existing, not authored this round)
- `tests/gtest/unit/autonomy/test_deployment_matrix_endtoend.cpp`,
  `test_deployment_matrix_load_all.cpp` (pre-existing)
- `config/research/tipfix_textonly_identity.json`, `tipfix_units_accept.json`, `window5_units.json`
  (item-1 configs, new)
- `phoenix-rsi/build/tmp/rsi/rsi_common.ps1`, `rsi_supervisor.ps1`, `verifier_manifest.json`
  (M3 guard enforcement; modified by the M2/M3 agent)

### 5.3 Evidence — **do not commit** (derived / ignored)

`phoenix/build/cov_audit/` (gcno, gcda mirror, `analysis/*.json`, `*.py`), `phoenix/build/cov/`
(the coverage agent's build + `analysis_b0`), `cov_run_audit/` (config copy, workload logs),
`phoenix-rsi/tmp/fair_gpu/`, `phoenix/build/tmp/completion_audit/header_unit_tests.exe`.

### 5.4 Strays that should **not** be committed

The 60+ root-level `test_*.db`, `test_*.db.stats.json`, `runtime_store/`, `lmdb/`, `logs/`,
`tmp/memetic_raw/`, `tmp/v10.1_fixes/`, `_runtime_status.json`, `bug_shooter_status.json`,
`llamacpp_runtime_status.json`. They are test/run residue from the crashed sessions, not deliverables.

---

## 6. Environment note — production changed during this audit (not by this audit)

When this audit started (19:29), `:5096` was pid **8516** and `:8082` pid **8916**, as the task stated.
At 20:50 they were pid **37172** and **38436**. `phoenix_main.exe` was rebuilt at **19:23:40**
(48,026,571 bytes) and the production gateway was restarted **20:41–20:42** by another agent in this
round; `fatal_runtime.log` was written at 20:41:18. `:8082` still runs the same binary
(sha256 `6E2E86F8…D9595`) with the same args.

This audit did **not** restart, reconfigure or signal production. All four services answer health:
`:5096 {"ok":true}`, `:8082 {"status":"ok"}`, `:8093 {"status":"ok"}`, `:8100 {"status":"ok"}`,
and the frontend `:5081` is pid 3304. The user should confirm that the 20:41 deploy was authorized
(it is consistent with the M2 hint-cache install, but `m2_m3_2026-11-23.md` §7 says its install was
"NOT EXECUTED", so the two records disagree and need reconciling).

Leftover private processes **not owned by this audit**: three isolated gateways on
`:5101/:5111/:5131` from the coverage agent (`cov_run/phoenix_main.exe`). They are not mine and were
left running; a cleanup should stop them by recorded pid once the coverage evidence is signed off.
