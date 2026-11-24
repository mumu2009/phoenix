# M2 passive gate — 30-minute synthetic-proxy window

**Status: PASS on the passive hit-rate gate.** Read-only measurement on the live production
system: nothing was restarted, no config was edited, `compile.bat` was not run, no git commit.
Window **2026-11-24 13:08:28.466 – 13:38:26.888 (+08:00)** on gateway pid 35620 (`:5096`,
image `10D60071…`) + its frontend child pid 39456 (`:5081`); 563 synthetic `/context/hint`
polls at 3.2 s on one stable session, plus a 20-poll new-turn arm.

**One line:** 510/563 cache hits (**90.59 %**), **48** summary-model calls (**85.3 per 1000
polls**, −91.4 % vs the 558-call no-cache counterfactual), hit p50 **3.32 ms** vs miss p50
**2.14 s**, **0 5xx / 0 non-2xx**, **52/52** non-empty cache cycles byte-equal (510/510 hit
responses), no restart, 0 errors. This is a **synthetic proxy**, not the external UI poller —
there was no real poller traffic in the window (0 non-synthetic hint sessions).

---

## 0. Verdict against the §7.4 gates

| gate | target | measured | verdict |
|---|---|---|---|
| passive hit rate `hits/(hits+misses)` | ≥ 80 % | **90.59 %** (510/563) | **PASS** |
| HTTP 5xx / non-2xx | 0 | **0 / 0** (583/583 `:200`) | **PASS** |
| stable box (no restart / collision) | required | 0 in-window startup banners, pids unchanged, 14.4 h uptime | **PASS** |
| external poller | none expected on this host | **0 external sessions** in the whole log (only my 2 pre-window probe sessions + the 2 window sessions); 591 hint responses = 8 probes + 563 + 20 | **confirmed absent** |
| cached bytes == fresh | 100 % | **510/510** hits full-string equal to the miss that stored them | **PASS** |
| mission tick p95 | ≤ 1.05× pre | **not measurable** read-only (`/api/cognition/autonomy/status` → 401); proxy p95 0.168 s | unavailable |
| GPU util before/after | expected ~0 Δ | out of scope of this task (not sampled) | n/a |
| `callsPer1000Polls ≤ 25` | active rapid-repeat harness only | 85.3 passive | not comparable (TTL floor, §4) |

---

## 1. Baseline (before the load)

### 1.1 Live topology (verified, not changed)

| endpoint | pid | process | evidence |
|---|---:|---|---|
| `:5096` gateway | 35620 | `phoenix_main.exe` | `/api/health` 200 `{"ok":true,"service":"phoenix-gateway"}` |
| `:5081` frontend child | 39456 | `phoenix_main.exe` (`--frontend-only=1`) | `/api/health` 200 `{"ok":true,"service":"phoenix-frontend"}` |
| `:8082` llama-server | 13148 | `llama-server` | listening |
| `:8093` llama-server | 30268 | `llama-server` | listening |
| `:8100` hint backend | 24812 | `llama-server` (tinyllama/granite) | listening; `POST /v1/chat/completions` used by the hint path |

Image: `phoenix_main.exe` sha256 **`10D60071EFEB…F64FAA`**, 48,044,406 B. Both phoenix pids
started 2026-11-23 23:19:04/05 and were **14.40 h old at the end of the window** — no restart,
no wrapper recycle, no port change.

**Endpoint correction (evidence over premise):** `/context/hint` is served by the **frontend
child on `:5081`**, not by `:5096`. `POST :5096/context/hint` → **404**; `POST
:5081/context/hint` → 200. The `[hint-cache]` lines nevertheless land in
`runtime_store\long_run\gateway.log` because the wrapper redirects both processes' stdout to
that one file (`[frontend] POST /context/hint -> 200` lines are in it).

### 1.2 Required log lines (present)

* `[hint-cache] ttlMs=30000 maxEntries=256 key=sessionId+hash(conversationWindow)` — exactly
  1 occurrence (startup), so the cache is active with a 30 s TTL.
* `[summary] using tinyllama backend at http://127.0.0.1:8100` — present at
  `gateway.log:26`. The physical line is interleaved with an `[io-head]` line because both
  processes write the same fd:
  `[io-head] image encoder … conceptDim=[summary] using tinyllama backend at
  http://127.0.0.1:8100 endpoint=/v1/chat/completions model=tinyllama maxTokens=128 …
  timeoutMs= backend=60000local-onnx`.
  The runtime later proves the backend is live: the first model miss sets
  `summaryLastHttpStatus=200` and each store logs `model_calls=1`.

### 1.3 External baseline counters (requested)

| moment (+08:00) | `[hint-cache]` ttl | hit | miss | store | invalidate | `/context/hint` requests in log |
|---|---:|---:|---:|---:|---:|---:|
| 13:05, **before any probe** | 1 | **0** | **0** | 0 | 0 | **0** |
| 13:08:22.968, window baseline (after 8 discovery probes) | 1 | 4 | 4 | 2 | 0 | 8 |

The 8 pre-window probes (2 throw-away sessions) are why the in-process counters start at
`hits=4, misses=5, stores=2` in the first poll's `hintCache` block; they are excluded from
every window delta below. **External (non-synthetic) hint traffic was 0 for the whole log
lifetime before the window** (since the 2026-11-23 23:19 start) — the audit's ~3.2 s poller was
not running on this host.

---

## 2. Protocol (what was driven, and why it is the right shape)

* Harness: `build\tmp\m2passive\poll_hint.mjs` (node v22, one keep-alive socket, latency
  measured in-process with `hrtime` from request write to last response byte; every poll's
  `cached`, `cacheAgeMs`, hint bytes, hint sha256 and `hintCache` counters appended to JSONL).
* **Main arm:** 563 polls of `POST http://127.0.0.1:5081/context/hint` on the **single**
  session `m2passive-2026-11-24T05-08-28-447Z`, identical 3-turn text (179 chars),
  `mode=auto` (default), no `refresh`. Absolute 3200 ms schedule, so every poll targets the
  same slot even if one call runs long.
* **New-turn arm:** 20 polls on a second session, a new turn appended every poll (alternating
  user/assistant), 1500 ms cadence — a *changed* window must never return a stale hint.
* TTL 30 s with a 3.2 s cadence predicts one miss per ~9.4 polls ≈ 89.5 % hit rate — the
  measurement (90.59 %) is consistent with the contract, which is the point of the gate.
* External traffic accounting: the whole log has **591** `[frontend] POST /context/hint -> 200`
  lines = 8 pre-window probes + **583** window requests (563 main + 20 new-turn) exactly; the
  window slice contains only the 2 `m2passive-…` sessions, and the other 2 session ids in the
  file are my pre-window probes. No external client touched the endpoint.

---

## 3. Main-arm results (563 polls, 1798.4 s)

| metric | value |
|---|---|
| window | 13:08:28.466 → 13:38:26.888 (+08:00) = **1798.4 s** |
| polls / HTTP 200 / 5xx / non-2xx | **563 / 563 / 0 / 0** |
| hits / misses | **510 / 53** |
| hit rate | **90.59 %** |
| misses that stored | 52 (+1 cold-start empty) |
| distinct hint hashes | 53 (52 stores + 1 empty) |
| cache entries at end (main session) | 3 total (this session + 2 probe leftovers); evictions 0 |
| cadence mean / p95 | 3.200 s / 5.291 s (p95 inflated by the cold-start stall, §8.4) |

### 3.1 Latency

| population | n | min | p50 | p95 | p99 | max | mean |
|---|---:|---:|---:|---:|---:|---:|---:|
| **hits** (cached=true) | 510 | 1.34 ms | **3.322 ms** | **280.684 ms** | 657.856 ms | 1150.895 ms | 41.921 ms |
| **misses** (all) | 53 | 3.417 ms | **2140.465 ms** | **2733.191 ms** | 17555.087 ms | 17555.087 ms | 2269.877 ms |
| all polls | 563 | 1.34 ms | 3.521 ms | 2131.459 ms | 2495.528 ms | 17555.087 ms | 251.657 ms |

* 346/510 hits < 10 ms; 472/510 < 100 ms; 38 hits ≥ 100 ms (tail = contention/scheduling in
  the shared frontend process, not cache work).
* Misses split exactly as expected: 5 no-model misses (seq 0 cold empty, seq 1/11/21/31
  concat-mode stores) and **48 model-call misses** (seq 41 onward, each ~1.93–2.86 s once warm).
* **Hit p50 is 644× faster than miss p50**; the p95 ratio is 9.7× because the hit tail is
  scheduling noise while misses are dominated by the model call.

### 3.2 Bytes (response bodies)
| population | total | mean | p50 | p95 | max |
|---|---:|---:|---:|---:|---:|
| hits | 2,822,501 B | 5,534 B | 5,765 B | 8,476 B | 8,603 B |
| misses | 290,022 B | 5,472 B | 5,762 B | 8,473 B | 8,600 B |
| **all (main arm)** | **3,112,523 B (2.97 MiB)** | **5,528 B** | 5,765 B | 8,475 B | 8,603 B |

Request bodies: 135,683 B total. The hint text itself grows 212 B → 7,879 B over the window
because each miss appends the re-submitted window to the session's short window (plateaus at
~7.7 KiB once the window trims). This is a protocol artifact of re-sending one fixed text; a
real UI session grows only on real turns.

---

## 4. Model calls (the point of the cache)

| quantity | main arm | both arms |
|---|---:|---:|
| summary-model calls (log `model_calls=1` per store) | **48** | 63 (48 main + 15 new-turn) |
| calls per 1000 polls | **85.26** | 108.06 |
| no-cache counterfactual (polls 6…563 would call the model) | 558 | 573 (558 main + 15 new-turn) |
| model calls avoided | **91.4 %** | 89.0 % (both arms) |
| `savedCalls` counter delta | +510 (= hits) | — |
| `savedTokens` (estimated) | +73,960 | — |
| `summaryLastHttpStatus` observed | `0` (pre-warm) → **`200`** (all 48 calls) | 200 |
| summary backend | `tinyllama:/v1/chat/completions` on `:8100` | same |

The active harness' `≤ 25 calls/1000` gate is **not applicable** to a 3.2 s passive window:
with a 30 s TTL one regeneration per 30 s is unavoidable (≈106 calls/1000 at the request
level); the measured 85.3 is already below that floor because the first five misses are
concat-mode (no call). What matters for the passive gate is that 510 polls were answered
without a model call (90.6 %).

---

## 5. Cached == fresh (byte-equality, using the `cached` flag)

* 53 TTL cycles (53 misses). Excluding the 1 cold-start empty miss, **52/52 cycles** stored a
  non-empty hint; **510/510 hit responses were full-string identical to the miss that stored
  them** (`analysis.json.main.byteEquality`; checked as full UTF-8 string equality, not only
  sha256 prefix). 0 mismatches, 0 empty-body hits.
* Hit age: p50 13,994 ms, p95 29,829 ms, max 29,990 ms — every hit was inside the 30 s TTL.
* Example cycle: fresh `212 B` at seq 1 → 9 hits (age 3.2–28.8 s) with sha
  `998f3d0ed258f442`, all identical bytes.
* **temp-0 caveat:** the shipped hint call hardcodes `temperature: 0.7`
  (`frontend_server.cpp:4599`), so an independent regeneration of the same window would not
  be byte-identical; byte-equality at temp 0 was proven on the isolated temp-0 proxy in the
  prior A/A (20/20, `m2_m3_2026-11-23.md` §2). On the live path the meaningful test is
  "hit bytes == the store bytes", and that is 100 %.

---

## 6. New-turn arm (20 polls, changed window every poll)

| metric | value |
|---|---|
| polls / 200 / 5xx | 20 / 20 / 0 |
| hits / misses | **0 / 20** (0 % hit) |
| unique windows / unique hint strings | 20 / 20 |
| stores / model calls | 19 / 15 |
| cache entries (global) | 3 → 22 |
| latency p50 / p95 | 2041.2 ms / 2793.5 ms |

A changed conversation window **never** reused another window's bytes (no stale hits, every
response `cached=false`), i.e. the cache cannot serve a hint for a window it was not stored
for. Note precisely: `invalidations` stayed **0** because the explicit
`invalidateHintCache()` hooks ("new-user-turn", "assistant-reply") fire only on the `/api/chat`
path, which this passive gate deliberately did not drive. This arm proves key separation on
window change, not the `/api/chat` invalidation path.

---

## 7. Environment during the window

### 7.1 Health, once per minute (34 samples, 13:08:28 → 13:41:28)
| endpoint | 200s | latency p50 / p95 / max |
|---|---|---|
| `:5096/api/health` | **34/34** | 4.4 / 312.8 / 527.3 ms |
| `:5081/api/health` | **34/34** | 3.7 / 46.0 / 1301.5 ms |

The 1.30 s frontend health sample (13:11:28) overlapped the ~2.1 s hint miss at seq 56
(13:11:29) on the same process; the 0.3–0.5 s gateway health p95 is host/process contention,
not an endpoint failure. No failures, no 000s.

### 7.2 WAL
| file | start | min | max | end |
|---|---:|---:|---:|---:|
| `runtime_store\ai_store.sqlite-wal` | 67,108,864 B (64 MiB) | 67,108,864 | **119,521,232 B** (13:23:28; 99,386,792 B at 13:13:28) | 67,108,864 B |
| `runtime_store\frontend_world_model.sqlite-wal` | 4,173,592 B | 4,173,592 | 4,173,592 | 4,173,592 |
| `lmdb\emotion_states.db-wal` | 4,181,832 B | 4,181,832 | 4,181,832 | 4,181,832 |

The `ai_store` WAL transiently grew past its 64 MiB steady state twice and was reclaimed by the
next 60 s sample — bounded, not unbounded growth.

### 7.3 Mission tick
True mission tick p95 is **not available** read-only: `/api/mission/status` and
`/api/cognition/autonomy/status` return **401**. Proxy used instead: `[mission-report]
wait-idle sec=` lines in the window — n=128, p50 **0.158 s**, p95 **0.168 s**, max 14.087 s.
This is the report-drain wait, not a tick latency; the 14 s max is one outlier, not a p95
effect.

### 7.4 Errors / restarts
* `-> 5xx`: **0**; `/context/hint` non-200: **0**.
* `AI Controller starting...` in the window: **0** (the only 2 in the file are the gateway and
  frontend boot banners of 2026-11-23 23:19); fatal/crash/"unhandled exception": **0**.
* The only line matching error words is mission-deliberator model prose
  ("…prevent an out-of-bounds error when the planned edit count is le…") — not a runtime error.
* Log volume: the window slice holds **512,199 B / 6,826 lines**; the file grew ~509 KiB across
  the window (60 s samples 5,744,715 → 6,268,670 B). The wrapper writes both phoenix processes
  into this one file with interleaved (sometimes mid-line) writes, so the window is delimited by
  the first/last hint line rather than by byte offset.

### 7.5 `[hint-cache]` counters (window slice, both arms)

| counter | 13:08:22 baseline | window delta | cumulative end |
|---|---:|---:|---:|
| ttl / startup lines | 1 | **0** | 1 |
| `hit` | 4 | **+510** (main 510, new-turn 0) | 514 |
| `miss` | 4 | **+73** (main 53, new-turn 20) | 77 |
| `store` | 2 | **+71** (main 52, new-turn 19) | 73 |
| `invalidate` | 0 | **0** | 0 |
| `/context/hint -> 200` | 8 (pre-window probes) | **+583** | 591 |

In-process cache at the end of the main arm (from the last response): hits 514, misses 57,
stores 54, expired 51, entries 3, evictions 0, invalidations 0, savedCalls 514,
savedTokens 73,960, ttlMs 30,000.

---

## 8. Limitations — read before quoting the numbers

1. **Synthetic proxy, not the real UI poller.** No browser/UI poller was running on this host
   (0 external hint requests; the audit's ~3.2 s poller was absent before, during and after the
   window). These numbers characterise the endpoint + cache under a UI-shaped cadence and a
   fixed conversation window; they are **not** a measurement of the external client.
2. **Payload shape is the one unknown that decides the real-world hit rate.** If the real
   poller sends the whole current window (unchanged while idle), the 90.6 % should transfer;
   if it sends text that changes on every poll (e.g. fresh keywords / nonce), the hit rate
   collapses to 0 and the defect is the endpoint contract, not the TTL. The gate therefore
   validates the mechanism, not the client's payload.
3. **Hint growth is a synthetic-arm artifact.** Each miss runs `prepareChatContext()` once,
   which pushes the submitted text as a user turn; re-submitting one fixed text grows the
   stored hint to ~7.7 KiB. A real session grows only on real turns; hit/miss accounting is
   unaffected.
4. **First model call cost 17.55 s** (seq 41, the first rnn-mode miss) — a cold-start stall of
   the `:8100` backend; it blew through the 3.2 s cadence and produced a 5-poll catch-up burst
   (seq 42–46, 1.3–1.6 ms each). Steady-state model misses are 1.93–2.86 s.
5. **Hit tail:** p50 3.3 ms but p95 280.7 ms (38/510 > 100 ms). The same frontend process
   performs the ~2 s model calls on misses and serves the UI/proxy, so the tail is occasional
   process/host contention, not cache work; it matters for a latency SLO, not for correctness.
6. **Temperature 0.7** on the live hint call means byte-equality across independent
   generations is only meaningful via the isolated temp-0 proxy (prior A/A 20/20).
7. `/context/hint` lives on `:5081`, and both phoenix processes append to one `gateway.log`
   via the wrapper; per-process attribution is by the `[frontend]` / `[gateway]` prefixes and
   the session ids, not by file.

---

## 9. What would be needed to measure the real poller

1. The **actual UI/browser poller running against `:5081`** for 30 min on a stable
   gateway/frontend (it was not present today), with its real session id.
2. **Traffic separation:** its requests would appear as a non-`m2passive-…` session in
   `gateway.log` (the current logs + per-session `[hint-cache]` lines are already sufficient);
   optionally add a `client`/`source` field to the `/context/hint` response and log line (code
   change, out of scope for a passive gate).
3. **Payload capture:** confirm from the client (devtools/network capture or a UI-side
   instrumentation) that it sends the *whole current conversation window* and that the window
   is stable while the conversation is idle. That single fact is what the hit rate hinges on.
4. The same sidecars: 60 s `/api/health` samples for gateway and frontend, WAL sizes, mission
   wait-idle (or an authenticated tick-metric endpoint), the `[hint-cache]` log delta and the
   0-5xx count, over a window with no restarts/collisions.
5. Optionally, an authenticated `/api/cognition/autonomy/status` sample to replace the
   wait-idle proxy with a real mission-tick p95.

---

## 10. Evidence and reproduction

All artifacts under `build\tmp\m2passive\` (scripts + raw per-poll JSONL; no state changed):

| path | content |
|---|---|
| `poll_hint.mjs` | main arm (563×3.2 s) + new-turn arm (20×1.5 s) |
| `sample_health.mjs` | 34×60 s health + WAL sampler |
| `analyze.mjs` | computes every number/table above from the raw JSONL + log delta |
| `results_main.jsonl` | 563 records (latency, HTTP, bytes, `cached`, `cacheAgeMs`, hint sha, counters) |
| `results_newturn.jsonl` | 20 records |
| `samples.jsonl` | 34 health/WAL samples |
| `baseline.json`, `run_meta.json`, `analysis.json`, `analysis.txt` | baseline counters, session ids, full analysis |

Reproduce: `node build\tmp\m2passive\poll_hint.mjs` then
`node build\tmp\m2passive\sample_health.mjs` in parallel, then
`node build\tmp\m2passive\analyze.mjs`. Nothing else is required; the scripts only POST
`/context/hint` and GET `/api/health` + stat files.
