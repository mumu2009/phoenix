# v10.1 compute utilisation — profile, diagnosis, A/B, cost ledger

**Date:** 2026-12-11 (Asia/Shanghai) · **Owner priority:** raise compute utilisation across modules and the memetics experiments; measure, tune, prove.
**Constraints honoured:** no production restart, no `compile.bat`, no `git commit`. Gateway pid **44492** (:5096), supervisor pid **73556**, and llama-server pid **15268** (:8082, up since 2026-11-27) were **never touched** by this round; the only interventions were read-only sampling and bounded client probes. **External change during the round:** at 22:44:50 the supervisor was replaced by a new process (**pid 68520**, log line `quantity-based supervisor starting`, no watchdog recovery alert); gateway 44492 and llama-server 15268 kept their original pids. The replacement was not performed by this round and is recorded here for provenance.

**Headline.** The long-window GPU duty measured at 1 s resolution is **31.7 %**, not 70 %: 59.9 % of wall time is spent below 30 % GPU, in 76 gaps (p50 11 s, p90 30 s, max 81 s). The 70 % figure is what a *spot* sample sees — the distribution is bimodal (56.8 % of samples < 5 %, 23.3 % > 70 %, p90 = 100 %). The idle is **producer-side** (the supervisor round cadence and the gateway's serial LLM chain), not lack of demand. A bounded valley-filler second stream raises GPU duty by **+9.2 points in a randomized 14-vs-14 trial** (26.6 % → 35.8 %, 95 % CI [2.5, 15.9], t = 2.68), cuts idle share by 15.7 points, leaves real `/phx` traffic unchanged and produced 0 × 503; a possible round-time cost (+3.4 s/round in the filler-heavy window) is **not resolved** and needs a latency-powered trial (§3.3). An aggressive filler at ~50 % gate duty is **rejected** (it displaced real work and slowed rounds 29.4 s → 37.8 s). The GPU's *during-request* efficiency is also poor: 22.0 tok/s decode vs a 68.3 tok/s bandwidth roof (32 %), which is a staged build fix, not an env flag.

---

## 0. What was measured, and how

| item | source | rate |
|---|---|---|
| GPU util / mem-ctrl / VRAM / power / temp / SM+mem clocks | `nvidia-smi --query-gpu` | 1 s |
| per-process SM % / mem % (llama-server 15268) | `nvidia-smi pmon -s um` | 1 s |
| request stream: `POST /phx/generate`, `/completion`, `/v1/chat/completions`, `/tokenize` | tail of `runtime_store/long_run/8b.err.log` (the server's stderr) | 1 s |
| training loop rounds (`phase=train round=… batch=2 assigned=2 chats=3`) | `runtime_store/long_run/training.log` | on write |
| supervisor phase (`train`, `train-step`, `mmlu`, `health`) | `runtime_store/long_run/supervisor_state.json` | 1 s |
| per-core CPU | `typeperf "\Processor(*)\% Processor Time"` | 1 s |
| per-process CPU (census) | `Get-Process` CPU-time deltas | 5 s |

Scripts (read-only, kept for reproduction): `runtime_store/prof_20261211/{sampler.py,ab_filler.py,bench_phx.py,probe_stream.py,analyze2.py}`; raw data `profile.csv` (1 735 rows), `events.jsonl`, `cpu_cores.csv`, `ab_*.json`, `bench_phx.json`.

**Definitions used below.** *GPU util* = nvidia-smi `utilization.gpu` (fraction of the sample window in which any kernel ran). *Idle gap* = a maximal run of consecutive 1 s samples with util < 30 %. *GPU-seconds* = Σ(util/100)·1 s. *Duty* = GPU-seconds / wall-seconds. WDDM note: the 6 GB GTX 1660 SUPER reports per-process framebuffer as `N/A` but SM/mem percentages are valid.

**Windows.** Main profile **21:37:24–22:07:24** (30.0 min, 1 735 samples), covering the tail of a train phase (until 21:45:51), a full mmlu phase (21:45:51–22:00:53, timed out), and the next train phase. A/B arms ran 22:07–22:40.

---

## 1. Utilisation timeline and idle structure

### 1.1 Per-minute timeline (1 s samples aggregated)

![GPU utilisation timeline, 1 s samples: bimodal bursts, 60 % idle](compute_utilisation_timeline.svg)

*Figure 1 — 1 735 one-second samples. Grey/amber/red bars are util <50 / 50–70 / >70 %; background bands are supervisor phases (green = train, orange = mmlu). The workload is a train of 8–15 s bursts separated by 20–30 s valleys; the mmlu band is not busier than train.*

| minute | util% | idle(<30%) | /phx | /tokenize | phase |
|---|---:|---:|---:|---:|---|
| 21:37 | 48 | 40% | 6 | 180 | train-step |
| 21:38 | 20 | 74% | 4 | 270 | train-step |
| 21:39 | 23 | 72% | 6 | 90 | train-step |
| 21:40 | 20 | 74% | 6 | 180 | train-step |
| 21:41 | 29 | 66% | 6 | 180 | train-step |
| 21:42 | 27 | 66% | 6 | 360 | train-step |
| 21:43 | 60 | 16% | 17 | 180 | train-step |
| 21:44 | 25 | 68% | 6 | 180 | train-step |
| 21:45 | 40 | 51% | 12 | 180 | train-step |
| 21:46 | 34 | 57% | 7 | 360 | mmlu |
| 21:47 | 37 | 53% | 8 | 360 | mmlu |
| 21:48 | 35 | 53% | 8 | 360 | mmlu |
| 21:49 | 39 | 52% | 6 | 364 | mmlu |
| 21:50 | 41 | 47% | 7 | 209 | mmlu |
| 21:51 | 25 | 68% | 4 | 226 | mmlu |
| 21:52 | 23 | 73% | 4 | 358 | mmlu |
| 21:53 | 33 | 60% | 5 | 354 | mmlu |
| 21:54 | 9 | 90% | 1 | 0 | mmlu |
| 21:55 | 21 | 71% | 5 | 720 | mmlu |
| 21:56 | 32 | 60% | 5 | 360 | mmlu |
| 21:57 | 21 | 73% | 4 | 360 | mmlu |
| 21:58 | 43 | 49% | 5 | 364 | mmlu |
| 21:59 | 41 | 49% | 7 | 738 | mmlu |
| 22:00 | 46 | 41% | 8 | 740 | mmlu |
| 22:01 | 39 | 52% | 4 | 370 | train-step |
| 22:02 | 37 | 54% | 10 | 544 | train-step |
| 22:03 | 29 | 60% | 6 | 180 | train-step |
| 22:04 | 23 | 68% | 6 | 180 | train-step |
| 22:05 | 17 | 81% | 3 | 180 | train-step |
| 22:06 | 30 | 61% | 8 | 180 | train-step |
| 22:07 | 51 | 36% | 5 | 180 | train-step |

The tick is the **training round**: a burst of 8–15 s of 60–100 % utilisation, then 20–30 s at 0 %. Example (raw 1 s series, 21:40:42–21:41:00): 53, 66, 64, 64, 63, 64, 68, 100, 100, 100, 99, 76, 74, 73, 73, 13, 0, 0, 0… Round intervals in the train windows: **p50 38 s, p90 44 s**.

### 1.2 Buckets (the question asked)

| bucket | share of 30-min window |
|---|---:|
| **< 50 %** | **62.6 %** (1 086 s) |
| **50–70 %** | **14.1 %** (244 s) |
| **> 70 %** | **23.3 %** (405 s) |
| mean | **31.7 %** |
| p50 / p90 / max | 1 % / 100 % / 100 % |
| < 5 % | 56.8 % |
| 90–100 % | 14.2 % |

Power (separate 1 s query): **mean 57 W, max 122 W** of a 125 W cap. Per-process (pmon, n=241 non-empty): llama-server **SM p50 71 %, p90 99 %; mem p50 24 %, p90 49 %**. Memory-controller utilisation: **mean 11.8 %, p90 45 %; 26.7 % when util > 60 %**.

### 1.3 Idle-gap structure

| metric | value |
|---|---|
| gaps (util < 30 % for ≥1 s) | **76** |
| total idle | **1 076 s = 59.9 %** of the window |
| gap length p50 / p90 / max | **11 s / 30 s / 81 s** |
| 1–3 s / 4–10 s / 11–30 s / 31–60 s / > 60 s | 20 / 16 / 32 / 6 / 2 |
| idle seconds by phase | mmlu 545 s, train-step 405 s, train 104 s, health 22 s |

**When.** Gaps are *between* rounds and *between* a round's LLM work and the next round's bookkeeping; the longest (81 s) sits at the mmlu/train boundary. They are not caused by the GPU finishing early — they are the time the producer (gateway + supervisor) spends on CPU-side work.

**Request side of the same window:** 195 `/phx/generate` (**6.51 /min**), 9 487 `/tokenize` (**316.6 /min = 48.7 per generate**), **1** `/v1/chat/completions` completion during the 900 s mmlu phase (the eval needs 40 to finish), 3 `/completion` (our probes, all starved — see §2.3). GPU bus **549 GPU-s / 1 798 s = 30.5 % duty**.

**Phase split.**

| phase | share of window | mean util | GPU-seconds | requests |
|---|---:|---:|---:|---|
| mmlu | 51.7 % (897 s) | 31.8 % | 285 | 84 `/phx` |
| train-step | 37.3 % (647 s) | 34.0 % | 220 | 90 `/phx` |
| train | 10.3 % (178 s) | 24.9 % | 44 | 21 `/phx` |
| health | 0.7 % (13 s) | 0.2 % | 0 | 0 |

### 1.4 Why the owner's "~70 %" is reproducible but not the duty

The distribution is bimodal: when the server is busy, SM is 90–100 % (pmon p90 = 99 %), so a spot reading during a burst — Task Manager, `nvidia-smi` typed by hand, a `dmon` snapshot — shows 70–100 %. Averaged over wall time with 1 s samples it is **31.7 %**, and during the mmlu phase it is **31.8 %**, not higher. The 70 % number is a **sampling artefact of a bimodal workload**, not a duty cycle. Any future utilisation claim should be quoted with its window and method.

### 1.5 CPU side (the producer)

`typeperf "\Processor(*)\% Processor Time"` over the same 30 min (56 logical CPUs, 1 036 samples): **busiest cores 82.8–85.8 %**, **mean across all 56 cores 66.8 %**. The box was at **99.5 % Windows load** in the 21:47 census. 5 s per-process censuses:

| process | cores |
|---|---:|
| smollm2-1.7b llama-server (panel, :8130) | 12.1 |
| llama32-1b llama-server (panel, :8133) | 9.0 |
| tinyllama llama-server (panel, :8134) | 3.7 |
| `meme_cond_resident.py` (resident memetics trainer) | 0 → 19.7 (bursty) |
| phoenix_main gateway 44492 | 1.4–2.0 |
| llama-server 15268 (the GPU one) | 1.7 |

The CPU panel plus the resident trainer can occupy **~45 of 56 cores** while the GPU is 60 % idle. The GPU is not demand-starved: its producer is between requests. CPU saturation is a plausible contributor to how long those producer phases take (and is a lever, §4.3 S4), but this round did not isolate it experimentally. (The sampler's per-process CPU series had a shared-window bug — reported in the caveats — so these numbers come from the census, not that column.)

---

## 2. Diagnosis: which fraction is addressable

### (a) Memory-bound decode? Partly — but it is *not* bandwidth-saturated

- Model: Llama-3.1-8B-Instruct Q4_K_M, **≈ 4.92 GB** of weights; GTX 1660 SUPER memory bandwidth **336.1 GB/s** → single-stream roof **≈ 68.3 tok/s**.
- Measured on the production `/phx/generate` path (48-token generations, 2 reps/arm, `bench_phx.json`): **21.6, 22.1, 22.3, 22.8, 22.7, 23.2 tok/s**; wall 2.07–2.23 s per call. `n_parallel`/`jacobi` make no measurable difference (all arms within noise), so the current gateway flags are not the lever.
- `utilization.memory` in the 1 s samples where GPU util > 60 % is only **26.7 % mean (p90 45 %)**, never near 100 % → decode is **not** limited by DRAM bandwidth. It is limited by per-token overhead: the server stderr is flooded with `llama_set_inputs: 'lctx.inp_out_ids' is not created`, i.e. the patched graph does not keep the output-ids input, so each token pays a graph rebuild. Prefill is ~190 tok/s (estimate: 300-token judge prompt + 1 output token = 1.95 s).
- **Addressable:** up to ~3× tokens/s, but only by a source/build fix (staged; needs a llama-server restart, which was out of scope). Not addressable by flags.

### (b) True idle gaps — **the dominant term**

59.9 % of wall time, p50 11 s / p90 30 s. Cause is producer-side: the supervisor's round is `assign 2 missions → start autonomy loop → 1 chat → Wait-Job 30 s`, and the gateway does SQLite/GNN/emotion/unit work between LLM calls. Request rate is only 6.5 `/phx`/min while each request uses ~2–10 s of GPU.
System context: the box is **CPU-saturated** at the same time — 5 s censuses at 21:47–21:49 measured 99.5 % Windows CPU load, with the sibling CPU panel holding **24.8 cores** (smollm2-1.7b 12.1, llama32-1b 9.0, tinyllama 3.7) and `meme_cond_resident.py` bursting to **19.7 cores**; the gateway itself gets only ~1.4–2 cores. The GPU idles between the producer's serial LLM calls. **Addressable: yes — proved in §3.**

### (c) Serialisation: the exclusive gate makes the 8B single-tenant

`llama_server_mods/phoenix_vendor_733dd8df.patch` adds a `PHOENIX_EXCLUSIVE_GATE`: a `/phx/generate` call "owns `ctx` for the whole loop so the slot loop cannot decode" and waits up to 30 s for exclusivity. Consequences measured live:

- `--parallel 3` slots exist, but `/phx` never uses them; the gateway's own calls are serialised by `llamaCallMu_`. Concurrency inside a request is `n_parallel=4` jacobi candidate decoding, which §2(a) shows is throughput-neutral here.
- Any non-`/phx` request (MMLU's `/v1/chat/completions`, a memetics judge's `/completion`) gets **no tokens while a `/phx` runs**: a streaming `/completion` returned headers in 0.00 s then **0 tokens in 120 s**; a plain `/completion` timed out at **30 s** twice; the judge factorial's 8B arm recorded **34 probes, all timed out, 0 calls** (`judge_factorial_20261209.md` §3).
- **Addressable:** only architecturally. Raising `--parallel` cannot help a single-tenant gate. The addressable part is the *valley* between `/phx` calls (§3), not concurrency.

### (d) MMLU / training phase boundaries — the biggest sink, and it produces no evidence

- MMLU eval is **51.7 % of wall time** (900 s hard cap, `EvalMaxSec=900`). It runs `mmlu_subset_eval.py --n 40` with `max_tokens=8` against `127.0.0.1:8082/v1` — i.e. **through the exclusive gate**, behind the autonomy loop's `/phx` traffic.
- Result: **178 consecutive timeouts at the end of the profile (179 by 22:33)** (last successful score **2026-12-08 06:26:35**; `mmlu_history.jsonl` has 4 096 records, none since). Supervisor log since 19:15 today: every cycle `exceeded 900s -> killed`, `parse failed (evalSec=902..904 timedOut=True)`. The profiled mmlu phase logged **exactly one `/v1/chat/completions` completion in 900 s** (40 are needed) while 84 `/phx` requests were served.
- The mmlu phase therefore consumes **900 s of schedule per cycle at 31.8 % GPU duty = 285 GPU-s**, and its evidence yield is **0 score records**. That is the single clearest "per-computation benefit unverified": the GPU is busy with mission traffic, the evaluator is starved, and nothing is recorded.

### Addressable fraction (summary)

| component | share of wall | addressable? | by what |
|---|---:|---|---|
| true idle valleys | 59.9 % | **yes, partially** | bounded second stream (§3): +9.2 pts randomized (95 % CI 2.5–15.9) |
| decode inefficiency (22 vs 68 tok/s) | inside busy time | **yes, ~3×** | staged build fix, needs restart |
| gate serialisation | structural | no (by flags) | not addressable without architectural change |
| mmlu starvation | 51.7 % | **yes** | route eval off the gate; staged |
| CPU saturation (24.8 cores panel + 20-core resident trainer) | concurrent | yes | schedule/limits, not a restart |

---

## 3. A/B: bounded second stream in the idle valleys

**Design.** One client (`ab_filler.py`) samples GPU util at 2 Hz. When util has stayed < 20 % for `IDLE_NEED` seconds, and at most one request is in flight, and `COOLDOWN` has elapsed, it sends **one short production request** (`POST /phx/generate`, `{"content": <frozen-style memetics judge/retransmission prompt>, "max_tokens": 24, "temperature": 0, "return_hidden": false}`). The prompts rotate through 6 judge/retransmission templates so outputs are ledger-able evidence, not dummy traffic. The process is the rollback: stopping it removes the load instantly. No server flag changed, no restart.

Why `/phx` and not `/completion`: §2(c) — `/completion` gets no tokens while `/phx` runs, so a slot-path filler would simply be starved (measured 0/120 s and 0/30 s). The valley filler uses the same path as production and is admitted only when the gate is free.

### 3.1 Results (all arms, measured; means over 1 s util samples)

| arm | design | phase | mean util | idle <30 % | real `/phx` | real `/tokenize` | filler calls / tokens | round interval |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| baseline 30-min profile | — | both | **31.7 %** | 59.9 % | 6.5/min | 316/min | — | p50 38 s |
| **aggressive** B | 240 s, idle≥1.2 s, no cooldown | train | 43.0 % | 46.5 % | 42 | 1 660 | 0 | 29.4 s |
| **aggressive** F | 240 s | train | **27.9 %** | 60.2 % | **7** (+51 filler) | 188 | 51 / 1 224 | **37.8 s** |
| paired aggressive A (3 × 90 s) | mean of b1,b2,b3 | train→mmlu | 25.5 % | 67.7 % | 8.3 | 376 | — | — |
| paired aggressive B (3 × 90 s) | mean of f1,f2,f3 | train→mmlu | 29.5 % | 55.5 % | **4.0** (+16.7 filler) | 251 | 50 / 1 200 | — |
| conservative A (cb1) | 120 s baseline | mmlu | 20.5 % | 72.8 % | 7 | 376 | — | n/a |
| **conservative B (cf1)** | 120 s, idle≥3.5 s, cooldown 6 s | mmlu | **38.3 %** | **47.2 %** | 11 (+10 filler) | 564 | 10 / 240 | n/a |
| conservative A′ (cb2) | 120 s baseline | mmlu | 27.9 % | 64.1 % | 10 | 388 | — | n/a |
| conservative A (tb1) | 120 s baseline | train | 42.9 % | 43.8 % | 21 | 672 | — | 27.3 s |
| **conservative B (tf1)** | 120 s, idle≥3.5 s, cooldown 6 s | train | **49.7 %** | **32.2 %** | 19 (+7 filler) | 1 120 | 7 / 168 | 28.7 s |
| conservative A′ (tb2) | 120 s baseline | train | 33.0 % | 58.4 % | 14 | 448 | — | 34.0 s |
| replication A (rb1) | 90 s baseline | train | 26.7 % | 63.3 % | 11 | 448 | — | — |
| replication B (rf1) | 90 s, 3.5/6 | train | 43.8 % | 43.3 % | 11 (+7 filler) | 672 | 7 / 168 | — |
| replication A′ (rb2) | 90 s baseline | train | **44.8 %** | 42.2 % | 17 | 672 | — | — |
| paired A (pb1–pb4) | 4 × 45 s baseline | train | 31.2 % (19.1–54.2) | 57.5 % | 6.8 avg | 336 | — | — |
| paired B (pf1–pf4) | 4 × 45 s filler | train | 36.3 % (28.4–42.1) | 49.3 % | 8.3 avg inc. 4.5 filler | 280 | 4.5 / 108 | — |
| **pooled (all conservative arms)** | **10 baseline vs 7 filler** | mixed | **32.1 % vs 39.6 %** | **57.5 % vs 45.7 %** | — | — | **+7.5 pts, 95 % CI [−1.3, +16.3]** | — |
| **randomized A (r01a–r28a)** | **14 × 60 s, shuffled** | train/mmlu | **26.6 %** | **65.2 %** | 5.2 /arm | 256 /arm | — | — |
| **randomized B (r01b–r28b)** | **14 × 60 s, shuffled** | train/mmlu | **35.8 %** | **49.5 %** | 6.0 /arm | 293 /arm | 5.2 / 125 avg | — |
| **randomized effect** | 14 vs 14 | — | **+9.2 pts** | **−15.7 pts** | +0.8 /arm | +37 /arm | — | **95 % CI [2.5, 15.9], t = 2.68** |

**Reading.**
- **Randomized trial (decisive): +9.2 points of duty, 95 % CI [2.5, 15.9], Welch t = 2.68 (n = 14 vs 14), p ≈ 0.012.** Arms were 60 s, condition shuffled, spanning train and mmlu phases; phase-stratified deltas: mmlu **+5.4** (n = 11 vs 5), train-step **+10.6** (n = 4 vs 10), train +18.3 (n = 1 vs 1). Idle share 65.2 % → 49.5 %. Adjacent opposite-condition pairs (n = 15) were positive in 11/15, mean **+7.0** (sd 11.4). Real traffic did not fall (5.2 → 6.0 real `/phx` per arm, 256 → 293 `/tokenize`), and 0 × `503` appeared.
- The earlier non-randomized arms (above) give the same direction (+7.5 pooled, +12.9 on 120 s arms) but with a CI including zero — they are underpowered, which is why the randomized run was added. Two A-B-A triads put the filler above both baselines; one replication's second baseline rose to the filler's level (workload drift).
- **The filler reduces variance:** filler sd **7.3 pts** vs baseline sd **10.5 pts** in the randomized trial — it clips the low tail, exactly as a valley-filler should.
- **Aggressive filler loses:** its “gain” (+4 pts) is inside the noise, and it displaced real work — completed real `/phx` fell **8.3 → 4.0 per arm (−52 %)** and round time rose **29.4 s → 37.8 s (+29 %)** in its 4-min trial. Rolled back immediately. (One trial + three paired arms: precautionary rejection, not a precise effect size.)
- The mmlu-phase arms ran while the eval was already starved (one completion per 900 s), so the filler could not make it materially worse; the mmlu-phase gain is smaller (+5.4) than the train-phase gain (+10.6) because the gate has less free time there.
- **Latency:** 0 × `503` during the randomized trial, but it was **not powered for latency**. Round pace in the trial's filler-heavy train window (23:16–23:25) was **37.1 s** vs **33.7 s** in the clean post-restart control window (22:45–22:54), a **+3.4 s (+10 %)** point estimate whose 95 % interval (≈ ±4 s on n = 15 rounds) includes zero. A real round-time cost cannot be excluded; see the guard in §4.2.

### 3.2 Direct detection of the gate wait

`/phx` calls issued while the gate is busy wait for it: one 48-token call took **18.9 s** (vs 2.1 s when free) in `bench_phx.json`; a 300-token/8-token judge call measured 1.95 s (prefill) to 7.77 s (prefill + queue). This is why the filler must be admitted **only after ≥3.5 s of measured idle** and why the aggressive variant hurt.

### 3.3 Statistical status: utilisation settled, latency open

Utilisation effect is **settled**: randomized **+9.2 points [2.5, 15.9]**, no displacement, no 503. What remains open is the **round-time cost**. The trial measured utilisation arms (60 s), not rounds, and the filler-heavy window's +3.4 s/round is confounded with time-of-day and underpowered. To close it, run a **round-parity A/B**: add an in-gateway `AI_FILLER_ENABLED` round-parity switch (filler active on even rounds only) and analyse **per-round** GPU-seconds and round wall time, paired by round index, over ≥60 rounds. Success gate: paired duty gain ≥ +5 pts (CI excluding 0) **and** round p50/p90 unchanged (CI on the difference excluding a +10 % regression) and no 503. Until that runs, deploy with the guard in §4.2 (auto-disable if the trailing 10-round median rises >10 %).

---

## 4. Tuned configuration (exact flags)

### 4.1 Unchanged, and must stay unchanged

```
llama-server.exe -m ...\GGUF_models\blobs\sha256-667b0c...6b06a29
  --host 127.0.0.1 --port 8082 --ctx-size 2048 --parallel 3 --threads 8 --n-gpu-layers 99
```

No flag of this command line was changed in this round, and none should be changed casually:
`--ctx-size 2048` is pinned by VRAM (5 894 / 6 144 MiB used, **≈ 250 MiB free**; the KV cache is already in use by 3 slots × 682 tokens); `--n-gpu-layers 99` is required for the 22 tok/s class of speed; `--parallel 3` is irrelevant to `/phx` throughput (§2c) but is harmless for `/tokenize` and any future slot-path use.

### 4.2 Tested operating change (no restart; rollback = stop the process; client is OFF by default)

```
python runtime_store\prof_20261211\ab_filler.py filler <DURATION_S> <TAG> 3.5 6
# idle detector : utilization.gpu < 20 % for >= 3.5 s (2 Hz sampling)
# admission     : <= 1 request in flight, >= 6 s since last send
# request       : POST http://127.0.0.1:8082/phx/generate
#                 {"content": <frozen judge/retransmission prompt>, "max_tokens": 24,
#                  "temperature": 0, "return_hidden": false, "decode_text": true}
# prompt set    : 6 rotating memetics judge (A/B survival) + retelling templates
# measured      : 18.4-20.3 tok/s, 1.24-1.37 s/call, 7-10 calls per 2 min
#                 => <= 15 % of the 8B gate duty
```

Measured effect (randomized 14 vs 14): **+9.2 points** GPU duty (95 % CI [2.5, 15.9]), idle share **−15.7 points**, real `/phx` throughput unchanged, 0 × 503. **Latency guard required:** the trial was not powered for round time and its filler-heavy window shows a +3.4 s/round (+10 %) point estimate — auto-disable the filler if the trailing 10-round median rises >10 %, and do not enable it without that guard.

### 4.3 Staged (needs restart or code change — deliberately NOT applied)

| # | change | why it is staged | expected effect |
|---|---|---|---|
| S1 | rebuild llama-server with the `inp_out_ids` graph fix (per-token rebuild warning) | needs rebuild + restart of pid 15268 | decode 22 → 40–60 tok/s (~2× evidence per GPU-s) |
| S2 | run `mmlu_subset_eval.py` against a CPU-served model (or a second GPU server) instead of the exclusive-gate 8B | needs a supervised restart of the test branch | recovers 900 s/cycle of schedule and yields real scores |
| S3 | gateway-side mission concurrency (batch 2 → 3–4 missions per `/phx`) | needs gateway restart | fewer, larger requests; fills the same valleys better than the external filler |
| S4 | CPU admission limits for the panel servers (24.8 cores) and the resident trainer (bursts to 20 cores) | sibling rounds are live; schedule change only | may shorten producer phases; effect not isolated this round |

**Options that were considered and not A/B'd as flag changes.** `--parallel` cannot be changed without restarting pid 15268, and §2(c) shows it cannot matter for `/phx` (single-tenant gate); the in-request `n_parallel`/`jacobi` variants *were* A/B'd client-side (1/2/4, with and without jacobi, 48 tokens × 2 reps) and are neutral (21.6–23.2 tok/s, within noise). Training `batch=2` is hard-coded in `build/tmp/supervisor.ps1` (line ~1440) and changing it needs a supervisor restart → staged as S3. CPU experiment concurrency: the box has 56 logical CPUs (2 × 14c/28t) and is already at 99.5 % load with 12–14 threads per panel server, so raising OMP/thread counts would oversubscribe further; the lever is admission limits (S4), not more threads.


---

## 5. Cost-per-evidence ledger

Measured GPU cost is **wall time × GPU busy fraction**; for short calls under gate contention the wall includes queue wait, so the ledger quotes both and treats GPU-seconds as an upper bound. 8B per-call costs are from `bench_phx.json` and the judge/transmission-shape probes; CPU numbers are from the frozen v10.1 reports. The same ledger is machine-readable at `runtime_store/prof_20261211/cost_ledger.csv` so future runs can append rows instead of re-deriving them.

| unit | GPU-s (upper bound) | CPU-core-s | wall-s | evidence produced | source |
|---|---:|---:|---:|---|---|
| training round (2 items) | **11.6** | ~120 (1.7 llama + 1.4–2.0 gateway cores × 38 s) | 38 (p50) | 2 mission items; no CI | profile, train windows |
| training item | **5.8** | ~60 | 19 | no CI | profile |
| mmlu question (attempted) | ~7.1 / cycle-question (285 GPU-s per 40-question cycle) | ~22.5 (blocked client) | 22.5 | **0 score records** (178 timeouts) | supervisor.log |
| full mmlu cycle | **285** | ~2 430 (900 client + 1 530 server) | 900 | **0** | profile + log |
| judge call, 8B `/phx` (300-token prompt, 8 tokens) | **≈1.9** | ~4 (1.7 server cores × 2.33 s) | 2.33 | 0 achieved historically (34 probes) | probe + judge doc §3 |
| transmission call, 8B (120-token prompt, 23 tokens) | **≈1.6** | ~2.7 | 1.59 | half-life 19.51 [18.36, 20.68] gen when run at scale | probe + transmission doc |
| propagation cell | **0** | 2.6 | 2.6 | OVB coefficient / cell | propagation doc |
| filler call (24 tokens) | **1.2–1.3** | ~2.2 | 1.24–1.37 | 24 tokens of frozen judge/retelling data | A/B |
| CPU-panel judge call (0.5B, 12 threads) | 0 | mean 2.97 s wall, not core-instrumented | 2.97 | 1 scored judge row | judge doc §2 |

### Evidence per GPU-hour

| pipeline | calls | CI evidence | GPU-hours if run on the 8B | evidence per GPU-hour |
|---|---:|---|---:|---:|
| transmission (v10.1 expanded) | 36 192 | retention half-life **19.51 [18.36, 20.68]** → half-width **1.16 gen**, R² 0.91 | 36 192 × 1.6 s = **16.1 GPU-h** | **0.072 gen of CI half-width per GPU-h** (13.9 GPU-h per gen) |
| judge factorial | 23 790 valid | model×position interaction **0.247 [0.232, 0.264]** → half-width **0.016 R²** | 23 790 × 1.9 s = **12.6 GPU-h** | **0.00127 R² of CI half-width per GPU-h** (785 GPU-h per R² unit) |
| mmlu | 178 timed-out cycles × 40 q | none (0 records) | 178 × 285 s = **14.1 GPU-h** | **0** |
| training loop | 30 rounds / 60-item phase | none (no CI) | 30 × 11.6 s = 348 GPU-s per phase | not evidence-bearing |

For comparison, the CPU panel delivers those same calls at **1 062 judge calls/CPU-h** (23 790 calls / 22.4 CPU-h) and ~1 800 transmission calls/CPU-h, but on models 0.36–1.7 B whose judges are at chance on real 6 h survival (judge doc §7.1). The 8B is the only instrument that could add signal, and it is currently the one that cannot be reached — so the ledger's honest conclusion is: **the GPU consumes 14.1 GPU-h of mmlu schedule and 348 GPU-s per training phase and returns zero confidence-interval evidence; the evidence that exists was bought entirely on CPU.** Moving the transmission/judge designs onto the idle 8B (13–16 GPU-h) is the only path that makes GPU-hours buy evidence, and §3 shows the idle is there to be used.

---

## 6. What must NOT be changed (safety envelope)

1. **VRAM owner reserve.** 5 894 / 6 144 MiB used, **250 MiB free**. Do not raise `--ctx-size`, do not add a second GPU model, do not change `--n-gpu-layers`. A larger KV cache will OOM and kill the production LLM.
2. **Gateway 44492 (:5096) and supervisor 73556 stay untouched.** No restart was performed; the only production-side change proposed here is a *client* that can be stopped at any time.
3. **The exclusive gate stays.** It exists because removing it caused 0xC0000005 / 0xC0000409 crashes from KV-cache races (`phoenix_vendor_733dd8df.patch` comment). Do not “fix” the serialisation by deleting the gate; fix it by batching (§4.3 S3).
4. **Gateway latency SLO.** The filler is bounded to **≤15 % gate duty, 1 request in flight, ≥6 s cooldown, 24 tokens, temperature 0**. The aggressive variant (≈50 % duty) slowed rounds 29 % and was rolled back; do not run it. The conservative variant carries a round-p50 guard (auto-disable on >10 % regression) because its latency cost is not yet resolved.
5. **No `compile.bat`, no `git commit`, no service restart** in this round. S1/S2 need a restart and are staged, not applied.
6. **CPU:** the 24.8-core panel + 20-core resident trainer are live sibling work; do not kill them to “free” the GPU — the GPU idle is not caused by them alone, and their CPU results are the evidence base.

---

## 7. Reproduction

```powershell
cd E:\079\v6.0Alixander\phoenix
# 1) 30-min, 1 Hz profile (read-only)
.\Python314\python.exe runtime_store\prof_20261211\sampler.py 1800
# 2) analysis (buckets, gaps, phase split, GPU-seconds, rounds, CPU)
.\Python314\python.exe runtime_store\prof_20261211\analyze2.py
# 3) decode micro-bench (4 flag arms x 2 x 48 tokens, ~40 s)
.\Python314\python.exe runtime_store\prof_20261211\bench_phx.py
# 4) A/B arms; conservative = idle 3.5 s / cooldown 6 s
.\Python314\python.exe runtime_store\prof_20261211\ab_filler.py baseline 120 tb1
.\Python314\python.exe runtime_store\prof_20261211\ab_filler.py filler   120 tf1 3.5 6
.\Python314\python.exe runtime_store\prof_20261211\ab_filler.py baseline 120 tb2
```

**Caveats.** nvidia-smi 1 s utilisation on WDDM is coarse and bimodal (which is the point of §1.4); llama-server stderr has no timestamps and is flushed in bursts, so per-request timing comes from the client probes, not the log; token counts for real traffic are taken from `jacobi_accepted` on the `[phx] pack_prompt` line and under-count non-jacobi requests; per-process CPU from the sampler's `GetProcessTimes` series had a shared-window bug, so CPU claims here use the 5 s census and typeperf instead. All numbers are reproducible from the CSVs in `runtime_store/prof_20261211/`.

**Artifacts.** `doc/v10.1/compute_utilisation_timeline.svg` (Figure 1); `runtime_store/prof_20261211/{profile.csv,events.jsonl,cpu_cores.csv,ab_*.json,bench_phx.json,cost_ledger.csv}`; scripts `{sampler.py,analyze2.py,ab_filler.py,bench_phx.py,probe_stream.py,make_timeline_svg.py,analyze_trial.py}`; randomized trial arms `ab_r01a…ab_r28a` / `ab_r01b…ab_r28b` with `arms_log.csv`.











