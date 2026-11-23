# Stability run - v10.1 protocol

- **Run id**: `20261124-030413-run`  label: `run`
- **Started / ended**: 2026-11-24 03:04:13 -> 2026-11-24 06:04:27
- **Planned / actual**: 180 min planned, 180.07 min sampled, interval 60s, samples 181/181
- **Live gateway (observed read-only)**: `http://127.0.0.1:5096` pid 35620 -> 35620
- **Observation window**: 2026-11-24 03:04:23 -> 2026-11-24 06:04:23 (180.07 min sampled)
- **Gateway process continuity**: pid 35620 started 2026-11-23 23:19:04; continuous uptime at run start **3.753 h**, at run end **6.757 h**
- **Lifecycle driver**: sidecar (auto mode) - sidecar itself: port 5100, healthy=True
- **Build**: "10.0.0 \"Gareth\"" exe 48044406 bytes mtime 2026-11-23 21:40:51 sha256 `10D60071EFEB0A4E...`

## Verdict

**PASS (S1)**

- Stability claim rung: **S1** - S1: 3h zero-crash = no new problem found (rung at >= 179 min: 3h - one-sample tolerance; raw exposure printed separately)
- **Observed exposure (raw)**: **180 min** = **3 h** (up AND ticking, per PID, restarts reset the clock)
- Rung tolerance: **1 min** (one sample interval, >= 30 s) => thresholds S1 >= 179 min, S2 >= 719 min, S3 >= 1799 min. The raw exposure above is never replaced by the threshold.
- Max continuous serving window: **10740 s**; restarts: **0** (wrapper) / pid changes: **0**
- Zero-crash 95% upper bound on crash rate (rule of three / Hanley 1983): **lambda < 1 / h** (computed from the RAW exposure)
- **Continuous gateway uptime (S3 continuation)**: pid 35620, since 2026-11-23 23:19:04, **6.757 h** at run end; zero-event evidence since process start: WER=0, fatalRuntime=0, wrapperExits=0; lambda_cont < **0.444 / h** => **S1**
- ETA from gateway start: S1 2026-11-24 02:19, S2 2026-11-24 11:19, **S3 2026-11-25 05:19** (in 23.243 h)

| exposure | zero-crash 95% lambda upper | rung | meaning |
|---|---|---|---|
| 30 min | < 6 / h | below S1 | not a stability result |
| 3 h | < 1 / h | S1 | no new problem found |
| 12 h | < 0.25 / h | S2 | significant reduction |
| 30 h+ | < 0.1 / h | S3 | may relax the coarse lock |

> A short run can only validate the harness; it never proves stability. This run's own lambda bound and rung are printed above. Rung assignment uses a one-sample tolerance so a single non-ticking sample cannot turn a 3 h run into SELF-TEST; lambda is always computed from the raw exposure.

## Observation window and continuous gateway uptime

| window | value | note |
|---|---|---|
| observed window (this run) | 2026-11-24 03:04:23 -> 2026-11-24 06:04:23 | 180.07 min sampled, 181 samples @ 60s |
| observed exposure (up AND ticking) | 180 min (3 h) | headline verdict input |
| gateway PID / start | 35620 / 2026-11-23 23:19:04 | from OS process start time |
| continuous uptime | 6.757 h = 405.42 min | valid=True; same gateway PID at run end, 0 PID changes; pre-run interval corroborated by WER/fatal_runtime/wrapper logs since process start |
| zero events since process start | WER 0 / fatalRuntime 0 / wrapperExits 0 | log+event corroboration of the pre-run interval |
| continuous lambda / rung | 0.444 / h => S1 | for the S3 continuation decision, NOT the headline |

## Metrics

| metric | value | note |
|---|---|---|
| samples / expected | 181 / 181 (coverage 1) | 60s-by-default sampling; coverage catches harness stalls |
| gateway up-rate | 181/181 = 1 | /api/health within 15s; zombie images ignored |
| max consecutive misses | 0 | threshold <= 2 |
| HTTP health latency p50 / p95 / max | 5 / 157 / 740 ms | includes gateway worker stalls |
| GPU util mean / max | 6.8 % / 100 % | reported, **no threshold** (workload-dependent) |
| GPU mem max / temp max | 5881 MB / 56 C | context |
| gateway RSS first / last / max | 1314 / 1543 / 2092 MB | growth is a watch item, not a criterion |
| gateway process uptime (start -> end) | 3.753 h -> 6.757 h | OS StartTime of pid 35620; continuity evidence for S3 |
| llama-server RSS (last) | 5229 MB over 3 procs | 8B + coder + granite |
| zombie phoenix_main images | min 0 / max 0 | 0-thread ~32KB images; excluded from identity/up-rate |
| crash events (WER + fatal_runtime) | 0 (wer=0 fatalRuntime=0) | 0 required; two channels (see Forensics hook) |
| wrapper restarts / pid changes | 0 / 0 | restarts reset the exposure clock |
| llama slot-wait failures (llama-slot-busy) | 0 | informational; expected under slot contention |
| mission LLM failures | 0 | informational |
| missions: persisted running / recently finished | 2 / 64 | persisted snapshot + last-64-finished cap |
| missions: authoritative completed total | 0 | whole in-memory container |
| expert weights age / updates | 5 min / 18 | runtime_store/experts/study_tiny/weights.json |
| population goalsRun delta | 44 | studyPopulation.evolve cadence |

## Pass/fail criteria (explicit)

| # | criterion | threshold | observed | verdict |
|---|---|---|---|---|
| C1_no_crash | WER Application Error Id=1000 AND runtime_store/logs/fatal_runtime.log unhandled-exception lines for phoenix_main/llama-server/sidecar | 0 crash events: WER Id=1000 + fatal_runtime.log unhandled exceptions | crashEvents=0 (wer=0 fatalRuntime=0) | PASS |
| C2_up_rate | live gateway /api/health within 15s; zombie images ignored (RSS<100MB+0 threads do not count) | >= 0.99 | 181/181 = 1 | PASS |
| C3_consecutive_misses | at 60s sampling a 3-miss run is >=3 min without a serving gateway | <= 2 | 0 | PASS |
| C4_mission_completed | lifecycle driver mission; report/complete is part of the exercised lifecycle | >= 1 mission reaching Completed (state=2) | finalState=2 stage=completed driver=sidecar | PASS |
| C5_lifecycle_steps | work evidence = a non-empty deliverable was produced while the mission was Running | assign>running>work>report>completed all observed | assign>running>work>report>completed | PASS |
| C6_sample_coverage | timer drift / harness stalls would reduce coverage | >= 0.99 | 181/181 = 1 | PASS |
| C7_gpu_reported | GPU utilisation is workload-dependent; a threshold would encode the workload, not stability | GPU mean+max reported (no util threshold) | 181/181 samples | PASS |
| C8_exposure_reported | wall-clock is not exposure; restarts reset the clock per PID; rung gets a one-sample tolerance, lambda is computed from RAW exposure | up AND ticking minutes/hours split by PID must be reported, with raw exposure in minutes | exposureMin=180 exposureHours=3 lambdaUpper95=1/h rung=S1 rungToleranceMin=1 | PASS |

### Why these criteria

- **C1 0 crashes**: a crash is the only unambiguous stability failure. Two channels are required because the gateway's in-process SEH filter swallows ordinary access violations: WER Application Error Id=1000 (fail-fast codes such as 0xC0000374) AND `runtime_store/logs/fatal_runtime.log` unhandled-exception lines (0xC0000005 etc.). Zero events bounds the rate (lambda 95% upper = 3/exposure) - it never proves absence.
- **C2 up-rate >= 99%**: the gateway must serve almost every 60s probe. 99% allows ~1 missed sample per 100 (~1.8 in a 3h run) for a legitimate stall, while a dead gateway shows immediately. Identity is the :port listener only when RSS>=100MB; the ~7 zero-thread 32KB zombie images are excluded.
- **C3 no >2 consecutive misses**: the gateway_loop only kills an unresponsive gateway after 5 consecutive unhealthy minutes, so a 3-miss (>=3 min at default interval) run would be relying on the wrapper to mask a dead gateway.
- **C4 >=1 mission Completed**: proves the mission state machine reaches Completed through the harness-driven lifecycle (assign -> work -> report/complete). If it cannot, the summary states why.
- **C5 lifecycle steps observed**: the protocol is specifically about a full lifecycle, so assign, Running, produced-work, report and Completed must all appear in lifecycle.jsonl.
- **C6 sample coverage >= 99%**: guards against the harness itself stalling (the evidence must be dense enough to trust the other numbers).
- **C7 GPU mean+max reported, no threshold**: GPU utilisation is dominated by concurrent training/mission workload; a threshold would encode the workload, not the platform's stability. C7 only requires the metric to be collected.
- **C8 exposure reported**: exposure = sum of (up AND ticking) minutes split by PID, so a flapping/restarting gateway cannot buy hours in wall-clock terms. Raw exposure is printed in minutes and hours; the S1/S2/S3 rung is assigned with a ONE-SAMPLE tolerance (S1 >= 179.0 min at 60 s sampling = 3 h - one interval) so a single non-ticking sample cannot turn a 3 h run into SELF-TEST, while lambda is always computed from the raw exposure. The continuous gateway-uptime window (same PID, OS start time + zero WER/fatal_runtime/wrapper-exit evidence since start) is reported separately for the S3 continuation decision.

## Lifecycle transcript (assign -> work -> report/complete)

- mission id: `stab-20261124-030413-run-m1`, driver: **sidecar**
- work evidence: deliverable grew to **1415** chars while Running (pressure at work 0.00172529579140246)

| # | at | elapsed s | stage | detail |
|---|---|---|---|---|
| 1 | 2026-11-24T03:04:23.7609606+08:00 | 0 | assign | driver=sidecar url=http://127.0.0.1:5100 id=stab-20261124-030413-run-m1 httpMs=5 |
| 2 | 2026-11-24T03:04:26.0664676+08:00 | 2 | running | state=Running deliverable=0 pressure=6.36620025034063E-05 source=sidecar/api/mission/status+workspace |
| 3 | 2026-11-24T03:05:25.8239986+08:00 | 62 | work | deliverable grew to 1415 chars while Running (pressure=0.00172529579140246) - deliberator produced work |
| 4 | 2026-11-24T03:05:26.0147922+08:00 | 62 | report | goalAchieved=true (work-observed) httpMs=182 |
| 5 | 2026-11-24T03:05:26.7689588+08:00 | 62 | completed | report accepted; state verified Completed (state=2, deliverable=1415 chars) |

- final observed mission state: **2** (2 = Completed)

Raw lifecycle transcript (`lifecycle.jsonl`, verbatim - one JSON object per recorded step):

```json
{"at":"2026-11-24T03:04:23.7609606+08:00","elapsedSec":0,"stage":"assign","detail":"driver=sidecar url=http://127.0.0.1:5100 id=stab-20261124-030413-run-m1 httpMs=5","extra":{"goal":"STABILITY-PROBE 20261124-030413-run: in one short paragraph (about 120 words), explain what a software watchdog does and why a restart loop needs backoff. Keep it on topic."}}
{"at":"2026-11-24T03:04:26.0664676+08:00","elapsedSec":2,"stage":"running","detail":"state=Running deliverable=0 pressure=6.36620025034063E-05 source=sidecar/api/mission/status+workspace","extra":null}
{"at":"2026-11-24T03:05:25.8239986+08:00","elapsedSec":62,"stage":"work","detail":"deliverable grew to 1415 chars while Running (pressure=0.00172529579140246) - deliberator produced work","extra":null}
{"at":"2026-11-24T03:05:26.0147922+08:00","elapsedSec":62,"stage":"report","detail":"goalAchieved=true (work-observed) httpMs=182","extra":null}
{"at":"2026-11-24T03:05:26.7689588+08:00","elapsedSec":62,"stage":"completed","detail":"report accepted; state verified Completed (state=2, deliverable=1415 chars)","extra":null}
```

Deliverable excerpt:

```
A software watchdog is a mechanism that monitors the system's health and restarts it if it detects a problem. The watchdog is typically implemented as a separate process or thread that runs in the background and periodically checks the system's status. If the system fails to respond or behaves erratically, the watchdog will initiate a restart to prevent further damage. A restart loop occurs when the system repeatedly restarts without resolving the underlying issue, causing a cycle of restarts. Backoff is a strategy used to prevent this cycle by introducing a delay between restarts, allowing th
```

## Forensics hook

Two crash-evidence channels are scanned every sample: WER `Application` Id=1000 (fail-fast codes such as 0xC0000374) and `runtime_store/logs/fatal_runtime.log` unhandled-exception lines (ordinary SEH faults such as 0xC0000005 are swallowed by the gateway's own in-process filter and never reach WER).

No crash events on either channel during this run, so the dump resolver was not invoked.

## Learning metrics (context only - NOT a pass/fail criterion)

MMLU subset records appended during this run: **13**; mean score 0.45 (min 0.425, max 0.475).
These are 40-question samples and noisy; they are reported for context only and must never drive a build verdict.

| ts | correct | total | score |
|---|---|---|---|
| 2026-11-24 03:16:15 | 18 | 40 | 0.45 |
| 2026-11-24 03:29:53 | 19 | 40 | 0.475 |
| 2026-11-24 03:43:17 | 18 | 40 | 0.45 |
| 2026-11-24 03:56:55 | 18 | 40 | 0.45 |
| 2026-11-24 04:10:52 | 17 | 40 | 0.425 |
| 2026-11-24 04:24:57 | 18 | 40 | 0.45 |
| 2026-11-24 04:38:29 | 17 | 40 | 0.425 |
| 2026-11-24 04:52:23 | 19 | 40 | 0.475 |
| 2026-11-24 05:06:47 | 18 | 40 | 0.45 |
| 2026-11-24 05:21:04 | 18 | 40 | 0.45 |
| 2026-11-24 05:35:33 | 18 | 40 | 0.45 |
| 2026-11-24 05:49:43 | 18 | 40 | 0.45 |
| 2026-11-24 06:03:59 | 18 | 40 | 0.45 |

## Artifacts

- samples: `samples.jsonl` / `samples.csv` (181 rows)
- lifecycle: `lifecycle.jsonl`; sidecar logs `lifecycle/sidecar.{out,err}.log`
- forensics: `forensics/`
- machine-readable: `summary.json`; cleanup record: `cleanup.json`

## Reproduce

```
pwsh -NoProfile -File tools\stability_run.ps1 -Minutes 180
```

Compare two builds by running the same command with different `-Label` and diffing `summary.json` -> `verdict`, `metrics` and `lifecycle` (see doc/v10.1/stability_protocol.md section 6).

## Harness self-check

- live gateway untouched: yes (same live gateway pid before/after)
- sidecar stopped: True; sidecar dir removed: True
- errors: none

