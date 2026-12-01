# Rental window protocol — 2 h/day on the RTX 5070 Laptop (8 GB), 2026-12-01

Supersedes the "48 h unattended" framing of `compute_plan.md` §2.6 / §4.1. The box is
rented under a new owner constraint; this file is the operative protocol for everything
that runs on it.

**The constraint.** The rented **RTX 5070 Laptop (8 GB VRAM, ~800 TOPS-class, sm_120)
may be powered on for ~2 hours per day.** Both archives are already transferred. **LLaVA
and any second GPU model are not allowed**: the 8B already spends the whole VRAM budget,
and **1 GiB of VRAM must stay free for the owner**.

**What that invalidates, and what replaces it**

| claim before 2026-12-01 | status now | replacement |
|---|---|---|
| "48 h unattended drill" (`compute_plan` §2.6, gate W6-a `≥ 2 880 min`) | **impossible** — 48 h of wall clock cannot exist in 2 h/day | **48 window-hours accumulated across ≥ 24 sessions, 0 restarts inside each window** (§5) |
| "leave it alone for 48 h; check status twice a day" | **impossible** | one bounded `-MaxSeconds 6600` run per session, clean stop, checkpoint (§3) |
| "the 48 h drill runs Fri 09:00 → Sun 09:00 (D6–D8)" | **void** | window sessions, one per day (§6) |
| "87 missions × ... 288 runs in one go" | still possible, but must be chunked | 2 windows of ~54 min per arm-set (§7) |
| a second model (LLaVA tower, sidecar LLM) on the card | **forbidden** | CPU only; the 5070 hosts exactly one GPU tenant (the 8B) |

Everything else in `compute_plan.md` stays valid: the sm_120 build gate, the dual probe,
the free-minus-1-GiB rule, the TDR quarantine, no compile, no production restart.

---

## 1. Definitions

* **Window** — one power-on session, target **115–120 min wall**, of which the bounded RSI
  supervisor run is **110 min** (`-Minutes 110`), with a **hard stop at 115 min**
  (`-HardStopMin 115`). A window always ends with a clean stop and a summary; the box is
  then powered off.
* **Valid window (soak)** — a window that satisfies *all* of: exposure ≥ 90 % of planned ·
  **0 supervisor restarts inside the window** · 0 TDR/`nvlddmkm 153`/`Display 4101` rows ·
  0 RSI orphan processes at the end · no heartbeat gap > 3 × `heartbeat_sec` · no open
  ledger `start` without `finish` · ≥ 3 health samples. Anything else is **invalid** and
  records evidence but **does not accumulate**.
* **Window-hour** — one hour of *valid* supervisor wall time. The soak target is
  **48 window-hours = 172 800 s**, and it is accumulated in `window_state.json`
  (`soak_accumulated_sec`), not inferred from a calendar.
* **Session** — a calendar day on which a window ran. The claim requires **≥ 24 sessions**
  *and* 48.00 window-hours; at 110 min/window that is **27 windows** (§5.2).

## 2. What each window must record (the evidence contract)

Written by `rsi_window.ps1` into `<repo>\build\tmp\rsi\windows\` (`C:\phx\phoenix-rsi\...`
on the box):

| artifact | content | why it is required |
|---|---|---|
| `window_state.json` | checkpoint: mission, target s, accumulated s, valid/invalid/drill counts, window ids, last window end, ledger baseline | the only thing that survives the power-off; `-Resume` reads it |
| `window_ledger.jsonl` | **one append-only row per window**: `window_id`, ts, planned/exposure s, `valid`, `invalid_reasons[]`, restarts, health samples, max gap, TDR rows, orphans, gpu max util / min free, ledger delta, accumulated-after | the aggregation input; never rewritten |
| `windows\<window_id>\env.json` | GPU total/used/free/tier, RAM after the 1 GiB reserve, TDR rows in the lookback, power plan, production ports listening, llama flags, RSI config snapshot, preconditions | proof the window ran on the box it claims |
| `windows\<window_id>\health.jsonl` | one flushed JSON line every 30 s: ts, elapsed, sup pid, heartbeat status/age, gpu util/used/free, ledger records/starts/finishes/open | the exposure sample; gaps are computed from it |
| `windows\<window_id>\summary.json` | the formal per-window result, including `valid`, `invalid_reasons`, `soak.accumulated_after_sec` | the row that a reviewer checks |
| `windows\<window_id>\8b.err.log` | llama-server stderr | the sm_120 gate: `no kernel image` / `CUDA error` / `out of memory` must be absent |
| RSI `build\tmp\rsi\ledger.jsonl` | the RSI task rows (unchanged, append-only) | `rsi_ledger.ps1 -Action verify` must stay green |

**Aggregation rule** (the only one allowed):

```
48 h claim is MET  ⇔  sum(exposure_sec of VALID soak windows) ≥ 172 800 s
                  ∧  count(VALID soak windows) ≥ 24
                  ∧  every valid window has restarts = 0
                  ∧  rsi_ledger.ps1 -Action verify is green at the end of every window
                  ∧  no window recorded a TDR that was not already quarantined
```

Invalid windows are kept in the ledger with their reasons (they are evidence, not
garbage), and they **cost one day each** because the remaining time must be picked up by
an extra session.

## 3. The window script

`phoenix-rsi\tools\rsi_window.ps1` (on the box: `C:\phx\phoenix-rsi\tools\rsi_window.ps1`).
It lives in the **RSI tree**, not in `phoenix\tools`, because every RSI tool dot-sources
`..\build\tmp\rsi\rsi_common.ps1`, which only exists there. `tools\make_rental_bundle.ps1`
ships every `phoenix-rsi\tools\rsi_*.ps1` (line 360-362), so the next bundle build includes
this file with no generator change.

Per invocation it does, in order:

1. **Check the hardware.** `nvidia-smi` (total/used/free/util/tier), RAM from
   `Win32_ComputerSystem`/`Win32_OperatingSystem` **minus the 1 GiB owner reserve**, TDR
   rows in the 24 h lookback, the power plan, whether the production ports
   (5096/5081/8093/8100) are listening, and whether the llama-server binary + GGUF exist.
   Any failure ⇒ **REFUSE (exit 2) before starting anything** (fail-closed).
2. **Start the 8B** — `bin\cuda120\llama-server.exe -m <8B Q4_K_M> --host 127.0.0.1
   --port 8082 --ctx-size 2048 --parallel 2 --threads <half the cores> --n-gpu-layers 99`,
   then `/health` up to 180 s, then assert resident MiB and free ≥ 1024 MiB, then grep
   stderr for `no kernel image|CUDA error|out of memory`. `--parallel 2` (not 3) keeps the
   KV cache at ~537 MB instead of ~805 MB, which is what makes 8 GB work (§8).
3. **Start the RSI supervisor for a bounded window** —
   `rsi_supervisor.ps1 -MaxSeconds 6600`, detached, with its own stdout log. The supervisor
   already supports `-MaxSeconds` and stops after the current step, so the window never
   truncates a task.
4. **Sample** every 30 s into `health.jsonl` (heartbeat pid/status/age, GPU util/used/free,
   ledger counters) and detect restarts by watching the pid change.
5. **Stop cleanly**: write the `STOP` sentinel, wait ≤ 60 s for the supervisor to finish and
   remove its pid file, kill the PID tree only if needed, stop the 8B, then check for RSI
   orphans and re-read the TDR log.
6. **Write** `summary.json`, append the `window_ledger.jsonl` row, update
   `window_state.json`. Exit 0 = valid window recorded, 1 = invalid, 2 = refused.

`-Mission drill -KillAtMin 20` opens a **drill** window instead: it kills the supervisor
tree mid-window, measures recovery (new pid + fresh heartbeat + no duplicated ledger row),
and **does not accumulate soak hours** (a drill deliberately violates "0 restarts").

`-DryRun` runs steps 1 and the plan print only (no process started, nothing written outside
`windows\_dryrun\<id>`); `-Status` prints the checkpoint and the remaining window count.

## 4. How a window is spent (2 h, minute by minute)

| min | step | PASS line |
|---:|---|---|
| 0–2 | power on, open the session, `rsi_window.ps1 -Status` (read yesterday's checkpoint) | `accumulated : N s = X window-hours` |
| 2–5 | the script's preconditions (GPU/RAM/TDR/ports/power plan) | `gpu: ... tier=8G`, `tdr rows ...: 0` |
| 5–9 | 8B load + `/health` + VRAM assert + stderr gate | `8B is on the card: resident ~5 900 MiB ... no kernel-image line` |
| 9–10 | bounded supervisor launch | `supervisor launch pid=... ledger baseline records=N` |
| 10–118 | **the bounded run** (110 min, `-MaxSeconds 6600`) — no interaction | 30 s health rows accumulating |
| 118–122 | clean stop, orphan check, TDR re-check | `no RSI orphan processes remain` |
| 122–124 | summary + checkpoint + ledger row | `VALID window ... soak: N s accumulated` |
| 124–125 | power off | — |

Total ≈ 125 min including Windows boot; the script's own budget is 110 + ~5 min. If the
owner's 2 h is strict, pass **`-Minutes 100 -HardStopMin 105`** (→ 29 windows for 48 h).

**One mission per window.** The window's 110 min belongs to exactly one of: `soak`
(default, the 48-window-hour track), `drill` (failure injection), or a rows/W7 CPU job.
Do not mix a measurement track with a different workload: `compute_plan` §2.6 forbids
running W7/extraction concurrently because util ≥ 30 % either blocks the guard or forces
`declared` mode and invalidates W6-c.

## 5. The 48 h redefinition

### 5.1 The new claim, in one sentence

> **"48 window-hours accumulated across ≥ 24 sessions, with 0 restarts inside each window,
> every window's evidence recorded, and the RSI ledger replayable at every window end."**

It is *not* "48 h unattended". It is **48 hours of validated execution**, and the
distinction is exactly the restarts/no-restart rule and the per-window evidence contract.

### 5.2 Arithmetic

| planned run/window | windows for 48.00 window-hours | sessions needed (≥ 24 rule) |
|---:|---:|---|
| 120 min | 24.0 | **24** |
| 115 min | 25.1 | **26** |
| **110 min (default)** | **26.2** | **27** |
| 100 min | 28.8 | **29** |

So the default configuration needs **27 valid windows ≈ 27 days**; the "≈ 24 days" in the
task holds only for full 120 min windows. `-Status` always prints the exact remaining count
from the accumulated seconds, which is the number to quote.

Cost: 27 sessions × ~125 min = ~56 h of box time, ~0.38 kW × 56 h ≈ **21 kWh** (vs the 18 kWh
of a single 48 h run) — the wall-clock tax of the constraint is ~8 % electricity and **21
extra calendar days**.

### 5.3 What a window must prove to count

See §2. The short form: `window_id`, ≥ 3 health samples with no gap > 180 s, the ledger
delta (nonzero progress or a documented idle queue), a TDR check before *and* after, 0
orphans, 0 restarts, exposure ≥ 90 % of planned. A window that fails any of these is
recorded `valid:false` with `invalid_reasons[]` and does not accumulate.

### 5.4 Aggregation, operationally

```powershell
# any day, in 2 s:
powershell -NoProfile -File phoenix-rsi\tools\rsi_window.ps1 -Status
# end of the soak (after >= 24 valid windows):
powershell -NoProfile -File phoenix-rsi\tools\rsi_ledger.ps1 -Action verify
Get-Content phoenix-rsi\build\tmp\rsi\windows\window_ledger.jsonl |
  ForEach-Object { $_ | ConvertFrom-Json } |
  Where-Object { $_.mission -eq 'soak' -and $_.valid } |
  Measure-Object -Property exposure_sec -Sum
# MET iff Sum >= 172800 and Count >= 24
```

## 6. Day plan per window (which track runs when)

The tracks are independent; the table is the recommended order, not a hard dependency.

| track | windows | per window | notes |
|---|---|---|---|
| **T1 soak** (48 window-hours) | 27 | `-Minutes 110` soak | the long pole; start on day 1 |
| **T2 drills** | 2–3 | `-Mission drill -KillAtMin 20` | interleave after T1 window 3; a drill never accumulates |
| **T3 rows-288** | 2 (or 0 on the box) | `rows_288_window.ps1 -Resume` | **CPU-only, 0 MiB VRAM** (§7) |
| **T4 W7 rows-RAG** | 1–2 | units server `-ngl 0` + 4 arms | on 8 GB the units server is CPU (no second GPU tenant) |

Example calendar (2 h/day):

| day | window content | artifact |
|---:|---|---|
| 1 | preflight + 8B + **soak #1** | `windows\W-...\summary.json`, `window_state.json` |
| 2 | soak #2 | accumulated ≈ 3.7 window-hours |
| 4 | **drill #1** instead of a soak (`-Mission drill -KillAtMin 20`) | drill evidence; no accumulation, so one day is added |
| … | soak on most days; a drill replaces a soak day | |
| 27 | soak #27 ⇒ 48.00 window-hours | close T1 |

**Do not** schedule the rows-288 bank on the same day as a soak window unless you accept
the co-tenancy caveat: the 288 is CPU-bound and would inflate the supervisor's tick-p95,
which is one of the frozen gates. If the local box is allowed to do CPU work, run the 288
there and keep the windows for GPU-adjacent work (§7.3).

## 7. The rows-288 confirmation inside the constraint

Tool: `tools\rows_288_window.ps1`; prereg:
`doc\v10.1\rows_288_window_prereg_20261201.md`. Decision rule:
**mission-cluster bootstrap 95 % CI lower of (BOTH − PROMPT) > 0 ⇒ default-on justified.**

### 7.1 Timing (from the frozen rig, not a guess)

The frozen nine arm runs of 2026-11-25 (`rows_relevance_20261125\run_all.log`) took
3 m 37 s – 5 m 26 s per arm run of 8 missions, **mean 4 m 30 s ⇒ 33.75 s per mission-run**.

| bank | missions | per (arm, rep) | per arm (4 reps) | total | windows |
|---|---:|---:|---:|---:|---:|
| 2 arms (decision pair, 192 runs) | 24 | ~13.5 min | ~54 min | ~108 min | **1–2** |
| 3 arms (288 runs) | 24 | ~13.5 min | ~54 min | ~162 min | **2** |
| `-TargetTicks 3` (3 cycles) | 24 | ~40 min | ~162 min | ~486 min | 5 (auto-split at mission boundaries) |

An arm never exceeds 2 h at `-TargetTicks 1`, so mission-boundary splitting is only needed
if the operator raises ticks or the mission bank; `-MissionsPerChunk` (auto) handles it.

### 7.2 The chunker

* unit = `(arm, rep, mission-chunk)`; one frozen `run_arm.ps1` invocation each;
* arm → rep → chunk order, so an early window end still leaves whole clusters complete;
* append-only `rows_288_ledger.jsonl`, `-Resume` skips `ok` units, scores are re-derived
  from `deliverables.json` (no double counting);
* `-Freeze` writes `rows_288_summary.json`, `rows_288_per_mission.csv`,
  `rows_288_decision.md` with the verdict.

### 7.3 Which box runs it

The frozen backend is `llama-server-cpu-units.exe` at `127.0.0.1:5106` with **`-ngl 0`** —
the 288 bank needs **0 MiB of VRAM** and therefore does not need the 5070 at all. Two
legal routes:

1. **On the rental box, inside a window.** Needs the rig payload shipped
   (`run_arm.ps1`, `missions.json`, `matrices\`, `llama-server-cpu-units.exe`,
   `phoenix_rel.exe`, ≈ 60 MB — the 2026-11-30 supplement did **not** include `build\tmp\`),
   plus the 24-mission bank.
2. **On a non-production machine, outside the windows.** Same frozen scripts, same profile,
   same seed; the contract is the prereg, not the hardware. This is the recommended route
   because it frees the 27 precious windows for the soak.

## 8. The owner reserve: 1 GiB VRAM + 1 GiB RAM

Binding for every window, every script, every document.

1. **VRAM — `free − 1024 MiB` is the ceiling, never `total`.** Largest single allocation =
   `max(0, free_mib − 1024)`. `cuDeviceTotalMem` answers "how big is the card", never "how
   much may I take". Measured on the 8 GB SKU: total 8192 MiB, owner reserve 1024 MiB,
   usable 7168 MiB; the 8B at `ctx 2048 × parallel 2` is ~5 858 MiB ⇒ **~1 310 MiB headroom**,
   which is exactly the reserve plus the CUDA context. `parallel 3` (805 MB KV) fits too but
   leaves ~1 040 MiB, i.e. no margin for the WDDM driver — hence **`--parallel 2`**.
2. **RAM — 1 GiB reserved.** The 8B mmap (~4.6 GiB) + page cache + the supervisor need the
   rest; the script refuses if `visible − 1024 MiB < 8 GiB`. Page file: 16 GiB fixed on
   16–24 GiB RAM, system-managed at ≥ 32 GiB.
3. **No managed-memory oversubscription, no `cudaMalloc` probing** (`compute_plan` §5.1
   rules 2–3). A `CUDA_SUCCESS` above dedicated VRAM is WDDM paging, not residency.
4. **The reserve is visible in three places** and they must agree: `rsi_config.json`
   `vram_safety_mb: 1024` (shipped default), the script's `-OwnerReserveMiB 1024`, and the
   per-window `env.json` `owner_reserve` block.
5. **`gpu_min_free_mb` must be lowered from 4096 to 2048 on the 8 GB SKU** (the shipped 4096
   refuses everything once the 8B holds 5.9 GiB — `compute_plan` §2.6). `-ApplyConfig` does
   it and records `old→new` plus the arithmetic in `env.json`; do not edit it silently.

## 9. What must NOT be attempted

| forbidden | why |
|---|---|
| **LLaVA / the vision tower** on the box | it is a second GPU model; the 8B already uses the VRAM budget, and a second tenant breaks the 1 GiB reserve. W1's extraction stays CPU (`llava_signal_matrix.py` is CPU-only, 1.95 s/frame) |
| **any second GPU model** (sidecar 1B/3B, units server with `-ngl 99` alongside the 8B) | same reason. On 8 GB the units server stays `-ngl 0`; W7 runs CPU-only on this card |
| **one long single run** (48 h, overnight, "leave it alone") | impossible under the power budget; every run must be `-MaxSeconds`-bounded and checkpointed |
| **a drill that is also a soak window** | a drill kills the supervisor on purpose; it can never satisfy "0 restarts" |
| **raising `TdrDelay`** to make a hang "pass" | hides hangs, needs a reboot, does not make oversubscription safe (`compute_plan` §5.2) |
| **compiling anything** (`compile.bat`, `build-cuda`, `rdk_*`) | out of scope for this protocol; the sm_120 binary is already built and verified (71 cubins, 0 sm_75) |
| **restarting production** (5096/5081/8082/8093/8100) | the RSI supervisor never deploys; the 8B window uses a private 8082 only after the production check |
| **editing the queue, the eval scripts or the verifier manifest mid-window** | the verifier is LOCKED (14 files); a change turns the window UNMEASURED |
| **two windows in one day** (unless the owner grants a second) | the checkpoint is time-based; a second window is fine *technically* but breaks the 2 h budget and the electricity line |

## 10. Command sheet (day 1 … N)

```powershell
# ---- on the box, from C:\phx (PowerShell 5.1 or 7) --------------------------------
Set-Location C:\phx

# 0. once: confirm the harness is intact (read-only)
powershell -NoProfile -ExecutionPolicy Bypass -File phoenix-rsi\tools\rsi_status.ps1
#    expect: verifier LOCKED ok=True checked=14

# 1. every day: what is left?
powershell -NoProfile -ExecutionPolicy Bypass -File phoenix-rsi\tools\rsi_window.ps1 -Status

# 2. once per box: lower the guard's free-MiB floor to the 8 GB arithmetic and log it
#    (-ConfigOnly writes the config and exits without starting a window)
powershell -NoProfile -ExecutionPolicy Bypass -File phoenix-rsi\tools\rsi_window.ps1 -ApplyConfig -ConfigOnly

# 3. day 1 (no checkpoint yet): dry run, then the first window
powershell -NoProfile -ExecutionPolicy Bypass -File phoenix-rsi\tools\rsi_window.ps1 -DryRun
powershell -NoProfile -ExecutionPolicy Bypass -File phoenix-rsi\tools\rsi_window.ps1

# 4. day 2..N: continue the same soak
powershell -NoProfile -ExecutionPolicy Bypass -File phoenix-rsi\tools\rsi_window.ps1 -Resume

# 5. a failure drill instead of a soak window (2-3 times in the campaign)
powershell -NoProfile -ExecutionPolicy Bypass -File phoenix-rsi\tools\rsi_window.ps1 -Resume -Mission drill -KillAtMin 20

# 6. the rows-288 track (any machine with the frozen rig)
powershell -NoProfile -ExecutionPolicy Bypass -File tools\rows_288_window.ps1 -DryRun
powershell -NoProfile -ExecutionPolicy Bypass -File tools\rows_288_window.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File tools\rows_288_window.ps1 -Resume
powershell -NoProfile -ExecutionPolicy Bypass -File tools\rows_288_window.ps1 -Freeze
```

Exit codes: `0` ok, `1` window/unit invalid, `2` refused (preconditions). A `2` costs
nothing: no GPU work started, no ledger row written.

## 11. Verification performed on the writing box (2026-12-01, no GPU needed)

Both scripts were parsed and executed in **Windows PowerShell 5.1.19041.6456** and
**PowerShell 7.6.10**:

| check | result |
|---|---|
| `Parser::ParseFile` on `rsi_window.ps1` | PARSE OK 5.1 / 7.6 |
| `Parser::ParseFile` on `rows_288_window.ps1` | PARSE OK 5.1 / 7.6 |
| `rsi_window.ps1 -DryRun` (pwsh) | plan printed, exit 0; **6 fail-closed refusals** on this box (GTX 1660 SUPER, 6144 MiB, `used 5862`, no sm_120 server, no GGUF, port 8082 busy, and "a supervisor is already running pid=28512" — this box's own RSI supervisor) |
| `rsi_window.ps1 -DryRun` (5.1) | identical plan, exit 0 |
| `rsi_window.ps1 -Status` (5.1) | `target 48 window-hours`, `remaining 172800 s => 27 more windows of 110 min` |
| `rows_288_window.ps1 -DryRun` | 8 missions ⇒ 96 runs / 12 units / ~54 min / 1 window; 2 refusals (`8 < 24`, no units backend), exit 0 |
| `rows_288_window.ps1 -ReplayPerMission <frozen per_mission.csv>` | **point +18.75 pp, cluster CI [0, 40.62] pp, VERDICT NOT-JUSTIFIED** — reproduces `arch_experiments_20261127.md` §1 (`[+0.00, +40.63]`) |
| `rows_288_window.ps1 -Freeze` on a synthetic 3-mission ledger | wrote `summary.json`, `per_mission.csv`, `decision.md`; `delta 25 pp, CI [0, 50]`, verdict NOT-JUSTIFIED |

The refusals are the point: on a box that is not the rental box, the script stops instead of
starting a 48-minute run on a card that cannot hold the model.

## 12. Day 1, exact 2-hour sequence

Assumes the box with both archives extracted at `C:\phx` (base bundle + 2026-11-30
supplement) and no checkpoint yet. Everything is 5.1-safe.

| # | min | command (from `C:\phx`) | expect |
|---:|---:|---|---|
| 1 | 0:00 | `powershell -NoProfile -ExecutionPolicy Bypass -File phoenix-rsi\tools\rsi_status.ps1` | `verifier LOCKED ok=True checked=14`, `queue tasks=10 eligible=9 admission_errors=0` |
| 2 | 0:01 | `nvidia-smi --query-gpu=name,memory.total,driver_version,compute_cap --format=csv,noheader` | `RTX 5070 Laptop`, `8192 MiB`, driver ≥ 570, `12.0` |
| 3 | 0:02 | `powershell -NoProfile -ExecutionPolicy Bypass -File phoenix-rsi\tools\rsi_window.ps1 -Status` | `accumulated : 0 s = 0 window-hours`, `remaining 172800 s => 27 more windows` |
| 4 | 0:03 | `powershell ... rsi_window.ps1 -DryRun` | `gpu: ... tier=8G ... free=~7900 MiB`, `tdr rows ...: 0`, `DRYRUN OK`, exit 0 |
| 5 | 0:04 | `powershell ... rsi_window.ps1 -ApplyConfig -ConfigOnly` | `rsi_config.json applied: gpu_min_free_mb 4096->2048, gpu_guard ->enforce, vram_safety_mb ->1024` + the arithmetic, then `no window started` |
| 6 | 0:05 | `powershell ... rsi_window.ps1` (first window; **no `-Resume`**) | `8B healthy pid=...`, `8B is on the card: resident ~5.9 GiB ... no kernel-image line`, `supervisor launch pid=...`, then 110 min of 30 s health rows |
| 7 | 1:55 | *nothing to do* — do not touch the box; the supervisor's queue is frozen | health rows continue, heartbeat fresh |
| 8 | 1:55–2:00 | the script stops itself: `STOP` → clean exit → 8B stop → orphan check → TDR re-check | `no RSI orphan processes remain`, `VALID window ... soak: 6600 s accumulated of 172800` |
| 9 | 2:00 | power off | `window_state.json` holds the checkpoint; `window_ledger.jsonl` has row 1 |

If step 4/6 refuses, **stop and read the reason**: the refusal list names the exact missing
artifact or the VRAM arithmetic that does not fit. A refused window costs zero GPU time.

---

### Files this protocol adds

| path | role |
|---|---|
| `phoenix-rsi\tools\rsi_window.ps1` | the window runner (bounded run, state, ledger, summary) |
| `phoenix\tools\rows_288_window.ps1` | the resumable 288-run scheduler + freeze + decision rule |
| `phoenix\doc\v10.1\rows_288_window_prereg_20261201.md` | the frozen pre-registration for the 288 |
| `phoenix\doc\v10.1\rental_window_protocol_20261201.md` | this file |
| `phoenix\doc\v10.1\compute_plan.md` | §2.6a added: the 2 h/day section |
