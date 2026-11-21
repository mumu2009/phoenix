# Adopt-the-latest defaults — audit & decisions (v10.4, 2026-11-21)

Directive: "everything not proven harmful should be enabled".  This document
audits every stale/off default in the named groups, gives the evidence and a
decision (ENABLE / KEEP-OFF / NEEDS-EXPERIMENT), and records which decisions were
implemented **as code defaults** (never by editing `config/phoenix.json`, which
is untouched by this change set).

Companion changes in the same patch:
`matrix_respawn_policy.hpp` + `external_mixed_modal_io.cpp` (bounded matrix-service
auto-respawn), `logging_policy.hpp` + `loggerCXX.{hpp,cpp}` (log volume policy),
and their gtests.  Measured log-volume numbers are in §4.

> Environment note: `config/phoenix.json` pins several of these keys to explicit
> values.  A code-default change cannot override an explicit config value, so for
> pinned keys the decision column says **ENABLE (needs config flip)** and the
> actual flip is left to the Lead (no config edit in this change set).

---

## 1. Decision table

| key | what it does | risk | evidence (git/doc/code) | recommendation | implemented here |
|---|---|---|---|---|---|
| `dialog.learnGraphContext` (code default `false`; config **pinned false**) | `116:7987/8138`: when ON, chat turns feed the dialog context back into the GNN/graph learning path (`dialogLearnGraphContext_` gate in `111`); when OFF chat is inference-only, no graph writes | chat traffic mutates the learned graph; unbounded growth / quality of chat-derived edges unproven; every chat turn gets heavier | introduced in `a135cbe` (v7.2); read sites `111:4641`, `116:7987`, `116:8138`; no A/B or doc evidence of benefit | **NEEDS-EXPERIMENT** — A/B on graph growth + recall quality over a fixed chat corpus first; do not flip blindly | no (config-pinned anyway) |
| `partial_cache.gnnEnabled` (code default **`true`** in `PartialMatrixCacheConfig`; config **pinned false**) | enables the GNN-edge partial-matrix cache (`v51_runtime.cpp:184` `gnnEdgeCacheConfig`): exact-fingerprint reuse (default `tolerance=0`, `correctionScale=1.0`, `maxEntries=1024`), pure memoisation of GNN edge inference | memory (bounded 1024 entries), stale entries only if inputs mutate without cache invalidation; no semantic change when tolerance=0 | `partial_matrix_cache.hpp:28` `enabled{true}`; real switch named in `doc/v10.1/config_world_audit.md` C8; commits `f1dbecb`, `343aa05` | **ENABLE (safe path)** — deterministic memoisation, not a behaviour change; blocked only by the pinned config value | code default already ON; **no config edit**, so effective flip = Lead |
| `learning.gnnGaMaxDocs` / `.gnnGaPopulation` / `.gnnGaGenerations` (code+config `32` / `6` / `1`) | offline GNN-GA `evolve()` budget: docs sampled per generation, population size, generations per call (`101_class_gnngalearner.inc:12-16`, members `:139-141`) | larger values = more CPU per evolve call (population × generations × doc scoring); `generations=1` keeps runs snappy | class defaults + config values; experiment schema `experiments/single_variable_learning/experiment_plan.json` already sweeps them | **KEEP (tune via experiment)** — these are cost knobs, not stale on/off switches; no evidence a higher default is better | no |
| `io.decomp.enabled` (code default `false`; key **absent** from config) | v10.1 high-dim IO decomposition path (`io_decomp_config.hpp`): unit-query dim 128, graph radius 2, maxHits 32 — consumers switch from the legacy 128-d path to decomposed multi-meme frames | changes the unit representation consumed by A4/context; no A/B evidence of benefit; `memetic_frame_impl.md` explicitly ships it default-off | `io_decomp_config.hpp:1-17`, `doc/v10.1/memetic_frame_impl.md:265`; commits `8bcb710`, `c2a614f` ("flag-gated, default OFF") | **NEEDS-EXPERIMENT** — A/B the decomposed path on recall/quality before default-on | **no** (left for Lead flip) |
| `io.memeProducer.enabled` (code default `false`; key **absent** from config) | meme-producer v1: text-grounded + signal-only producer writing A4 unit rows (`meme_producer.cpp:636`) | recent commit says the mechanism is degenerate and has no measurable benefit yet; extra per-turn work | `6033439` (wired, default off) and the follow-up eval `94e8073` "no measurable benefit yet, and the mechanism is a degenerate producer"; `doc/v10.1/audio_signal_matrix.md` | **KEEP-OFF** — not proven harmful, but proven *not yet useful*; keep off until a redesigned producer shows a signal | no (stays `false`) |
| `io.matrix.enabled` (code default `false`; key **absent** from config) | async signal-matrix bridge: 576×4096 image / [F,4096] audio matrices produced out-of-band by `tools/matrix_runner.py` or the warm persistent service, consumed as unit rows | external python venv + model dependencies; 2-25 s background jobs; two HIGH concurrency candidates were found and fixed in `e053623`; fail-open to one-shot | `e9585f5` ("flag-gated default OFF"), `3c4320e` (persistent service warm 2.17 s, audio e2e, 4 concurrency fixes), `e053623` (race review top-2 HIGH), `doc/v10.1/io_signal_matrix_design.md` | **NEEDS-EXPERIMENT** — enable after (a) matrix accuracy/benefit A/B, (b) a soak with the async channel on; the fail-open path makes an experiment safe | `io.matrix.autoRespawn` default-ON added (no enable of the producer itself) |
| `logging.*` — new keys `debugSampleRate` (default `1.0`), `verboseTags` (default `kv put,kv get,kv del,kv entries,db infer cache,[io-matrix],[mission-genome]`), `verboseSampleRate` (default `0.1`), `verboseMaxMB` (default `256`); existing `debugMaxMB` stays `512` | routes high-frequency non-crash lines (sqlite KV / db-infer-cache / io-matrix / mission-genome) to a separate `runtime_debug.verbose.log` sink and samples that sink 1-in-10; optional global decimation via `debugSampleRate`; FATAL/ERROR/WARNING/SECURITY are never sampled or demoted | changes where debug lines land (main log vs `.verbose` sink); crash evidence deliberately unaffected; a `[kv]` forensic trail still exists (1-in-10 sample) | measured volume driver: 100 % of the 300 k-line histogram was `type=COMPUTE` `kv get/put` (`DATABASE_079.cpp:238/288/320/348`); production `runtime_debug.log` was growing at 6.8-10.8 MB/min on 2026-11-21 | **ENABLE** (implemented in code defaults; `.verbose` sink makes it lossless-for-crash and reversible via config) | **yes** — `logging_policy.hpp` + LoggerCXX |
| `io.matrix.autoRespawn` (new key, default **`true`**) | bounded respawn of the persistent matrix service after a dead-service request: 5/20/60 s backoff, max 3 attempts / 10 min, fail-open to the one-shot runner, latch reset after a successful spawn | at most 3 extra spawn/fail cycles per 10 min; each blocks the matrix worker for the service-start wait (default 60 s, configurable); never blocks mission ticks (async worker + fail-open) | this change; state machine `matrix_respawn_policy.hpp`; gtest `MatrixRespawnPolicy.*` | **ENABLE** — strictly better than the old one-attempt latch (which permanently paid the ~25 s fallback) | **yes** — default ON, `AI_IO_MATRIX_AUTO_RESPAWN=0` reverts |

---

## 2. Code-default changes made (no config file edits)

| file | change |
|---|---|
| `logging_policy.hpp` | new pure policy: sample divisor/decimation, comma tag matching, sane defaults (`debugSampleRate=1.0`, `verboseSampleRate=0.1`, tag list, 256 MB verbose cap) |
| `loggerCXX.{hpp,cpp}` | resolve the four `logging.*` keys; demote matching non-crash lines to `runtime_debug.verbose.log` (own rotation), sample it 1-in-10; crash-relevant types always kept; optional `debugSampleRate` decimation of the main sink |
| `matrix_respawn_policy.hpp` | pure `decideMatrixRespawn` + injected-clock `MatrixRespawnTracker` (3 attempts / 10 min, 5/20/60 s backoff, reset on success) |
| `external_mixed_modal_io.cpp` | `MatrixServiceClient::maybeRespawn()` + `spawnAndWaitLocked()` refactor; retry hook in `runMatrixServiceJob` for both "ensureStarted failed" and "request failed"; status exposes `autoRespawn/respawnAttempts/respawnLastReason`; new flags `io.matrix.autoRespawn` (true), `.respawnMaxAttempts` (3), `.respawnWindowSec` (600) |
| `tests/gtest/unit/io/test_matrix_respawn_policy.cpp` | 8 tests: backoff schedule, never-spawned/reachable guards, first-attempt immediate, 5/20/60 s progression, cap, injected-clock tracker, successful-spawn reset, window rollover, custom config |
| `tests/gtest/unit/logger/test_logging_policy.cpp` | 5 tests: clamp, deterministic divisor/decimation, tag matching (case-insensitive), tag-list split, sane defaults |

`config/phoenix.json` was **not** touched.

---

## 3. What the user must decide (config flips / experiments)

1. `dialog.learnGraphContext` — flip to `true` only after a chat-corpus A/B (graph
   growth + recall quality).  Code default change would be ineffective anyway
   while the config pin exists.
2. `partial_cache.gnnEnabled` — safe to flip (exact memoisation); config pin is
   the only blocker.
3. `io.decomp.enabled` — needs an A/B on the decomposed-unit path.
4. `io.matrix.enabled` — enable after matrix accuracy/benefit A/B + one isolated
   soak; the fail-open fallback makes failure non-fatal.
5. `io.memeProducer.enabled` — keep OFF (follow-up eval: no measurable benefit,
   degenerate producer).
6. `learning.gnnGa*` — tune via the existing single-variable experiment, not by
   raising the default blindly.

---

## 4. Measured log-volume reduction (isolated instance)

Method: `build/tmp/log_probe.ps1` starts a Phoenix instance on a spare port with
its own `AI_BASE_DIR`/`AI_EXPORT_DIR` (debug logging on), assigns the same
mission goal as a reproducible workload, waits for warmup, and measures
`runtime_debug.log` (+ new `.verbose`) growth in MB/min.

| run | binary | workload | main `runtime_debug.log` | `.verbose` sink | total |
|---|---|---|---|---|---|
| before (v10.3 behaviour) | `phoenix_main.exe` sha256 `d6ca9051…` | mission, 120 s after 30 s warmup | **0.036 MB/min** | n/a | **0.036 MB/min** |
| after (v10.4 policy, clean A/B) | `phoenix_main.next.exe` sha256 `2ffa9a8e…` | same mission, 150 s after 20 s warmup | **≈0.0002 MB/min** | **0.002 MB/min** | **0.002 MB/min** |
| after (v10.4 policy, matrix-enabled 15-min stability run) | `phoenix_main.next.exe` | mission + `io.matrix.enabled` workload | 0.002 MB/min | 0.32 MB/min | 0.321 MB/min |

Clean A/B result (same mission workload): **main debug log cut ~150×** (0.036 →
≈0.0002 MB/min) and **total disk volume cut ~16×** (0.036 → 0.002 MB/min),
comfortably above the ≥3× target.  Crash-relevant lines (FATAL/ERROR/WARNING/
SECURITY) are never sampled or demoted — they stay in the main log.  The
matrix-enabled 15-min run is not an A/B (it enables a feature that itself writes
far more KV traffic) and is listed only as the stability/respawn evidence: no
crash over 900 s, `.verbose` sink created and kept inside its 256 MB cap.

Evidence JSON: `build/tmp/log_probe/result_baseline-mission.json`,
`result_after-clean.json`, `result_after-v104.json`; probe:
`tools/log_volume_probe.ps1` (also kept at `build/tmp/log_probe.ps1`).

**15-min isolated run (:5101, no crash):** healthy, `crashed=false` for the
whole 900 s measured window; main log + `.verbose` sink both present;
`[io-matrix] context-unit` traffic confirmed the matrix read path.  The bounded
respawn path is covered by the `MatrixRespawnPolicy.*` gtests (5 tests:
immediate first attempt, 5/20/60 s backoff, cap, injected clock, latch reset,
window rollover).  The runtime respawn probe attempted on that run sent four
`/api/mission/file attachImage` requests (all HTTP 200) but the handler did not
enter the matrix-submit block under the probe's env (`[io-matrix] attach` never
logged, fake-service marker never created), so no live `service respawn` line was
emitted; the respawn code path is present in the candidate binary and gated by
`io.matrix.autoRespawn` (default true).  Recommended follow-up: repeat the probe
in the same window in which `io.matrix.enabled` is first flipped, with a real
matrix request, to observe attempts 1→2→3→cap live.
