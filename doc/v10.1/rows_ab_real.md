# Rows A/B — does the ROW CHANNEL improve real mission outcomes? (pre-registration)

Status: **PRE-REGISTRATION, FROZEN BEFORE ANY A/B ARM DATA**.
Frozen at: 2026-11-24 20:33 Asia/Shanghai — the first confirmatory arm run started at **20:34:47** (ON-r1), i.e. this file predates all A/B data.
Executor: ROWS-AB agent. Runbook/tooling: `build/tmp/rows_ab_20261124/`.
Scope: isolated sidecar only. **No production restart / config edit, no
`compile.bat`, no git commit, no GPU allocation** (the private backend is the
CPU-only units build; `nvidia-smi` free VRAM at design time: **83 MiB**, so the
free-1GB rule forbids any GPU use).

> This document is written before the confirmatory runs. Any change after the
> first arm run is recorded in §11 "Deviations" with a timestamp, and no
> pre-registered threshold may be edited after data exists.

---

## 0. The question this experiment answers

Does attaching 4096-d matrix rows to a **real mission** (`POST /api/mission/assign`
→ autonomy tick → deliberator → `/phx/generate` at `unit_position=tip`) change
**task-level outcomes** compared with the identical mission with **no
attachments**?

Why this is not the invalid 2026-11-22 run:

| prior failure | this design |
|---|---|
| 70/70 ON-arm requests went to `/completion` (`splitWhenUnits` off) → **rows never sent** | both arms run the **window-5 profile** (`llamaUseSplitBackend=true`, `splitWhenUnits=true`, `unitPosition=tip`, `requireDelivery=true`) and every ON run must pass a **hard mechanism gate** (§4) before it counts as data |
| the reply that `/phx/generate` returned for tip+units was empty (EOS at the repeated tip) | the M1 cue fix (`AI_UNITS_TIP_CUE=1`) is on in both arms; the gate requires **zero** `empty text` / `/completion` fallback in every ON run |
| 1 rep per arm, no exact checks, no per-tick evidence | 3 reps × 8 missions × 2 arms, deterministic **exact checks** primary, per-tick evidence for every arm |

Prior evidence that shapes the design (read, not re-derived here):
`unit_row_utility_rig.md` (tip placement is the only placement where row content
is decodable; +60 pp rows-only at a rig level), `unit_rows_signal_tracing.md`
(rows are a coherent low-rank bias, norm 0.55 is the sane operating point),
`window5_units_empty_fix.md` (cue fix), `m1_fullchain_verification.md`
(9/9 real-mission requests with `context_units_used=16` and zero empty text).

---

## 1. Arms and the single variable

| arm | attachments | everything else |
|---|---|---|
| **ON** | `attachments.json` with the **two seeded 4096-d caches used by the window-5 production acceptance**: `a1seed-media64` (64 rows, real `/phx/enc` hidden rows of the same 8B blob) + `8a161de81854a58fbd7c000b8ba89c24` (576×4096 LLaVA vision-tower media matrix) | identical |
| **OFF** | none | identical |

Identical in both arms: binary (`phoenix_main.exe`, sha256 `10D60071…`, the
bytes production `:5096` runs), research profile (`config/research/rows_ab_units.json`),
every environment variable, the 8 mission goals, tick budget, sampling
(`temperature=0.35`, `top_p` from the mission path, `deliberateMaxTokens=256`),
the CPU units backend, and the isolated per-run store.

Pooling path in ON is the shipped one: matrix rows cap 64 → dedup cos 0.99 →
gist K=8 → row-norm target 0.55 → **8+8 = 16 soft positions** at the tip.

The 128-d meme rows are produced in both arms and dropped by the width gate
(`send128=false`), so they cannot differ between arms.

---

## 2. Isolation (identical to the M1 full-chain topology)

```
project tree (code+config, read-only)   E:\079\v6.0Alixander\phoenix
isolated run dir                       build\tmp\rows_ab_20261124\runs\{ON,OFF}-r{1,2,3}\
  phoenix_rowsab.exe (10D60071…)
  runtime_store\{matrices,mission_workspace,logs}, lmdb\, snapshots\, ai_store.sqlite
gateway                               127.0.0.1:5124 (one run at a time, frontend off)
private backend                       127.0.0.1:5102  llama-server-cpu-units.exe
                                      (sha 84F33C5B…, 8B Q4_K_M, --n-gpu-layers 0,
                                       --ctx-size 4096 --parallel 2 --threads 12)
production :5096 (pid 8444, 10D60071…) / :8082 (D3FFC289 CUDA units) / :8093 / :8100
                                      observed read-only, never contacted by the harness
```

Ports 5101/5111/5131/5141/5296/5396 belong to other agents/workstreams and are
not touched. The backend is CPU-only and allocates **0 bytes of VRAM**.

Deliberate instrumentation choice (identical in both arms): 
`autonomyLoop.parallelMissions=false`, so one loop cycle deliberates the missions
one after another and every gateway log block maps 1:1 to one mission tick.
This is scheduling only — no prompt or content difference.

Mission freeze: `missions.json` (8 goals). Exact-check freeze:
`exact_checks.json` (11 deterministic items per mission, §3).

---

## 3. Missions and the primary endpoint (exact checks)

8 non-SELF-MOD missions (no self-modification, so ticks route to the units
backend, not `:8093`), 8 topics × 3 reps × 2 arms = 48 mission-runs, paired by
`(mission, rep)`.

Each goal contains a **format contract** and one **worked numeric example**
(`RESULT: <value>`). The exact-check scorer is deterministic and LLM-free; per
deliverable it evaluates 11 items:

| item | assertion |
|---|---|
| C1 | deliverable length ≥ 600 chars |
| C2 | `STATUS:` on one of the first 3 non-empty lines |
| C3 | ≥ 2 markdown headings (`^#{1,4} `) — the goal asks for four; the exact-check floor is two because the instrument writes 2–4 headings in the 3-tick budget (§10) |
| C4 | ≥ 2 prose paragraphs (non-heading line ≥ 60 chars) |
| F1–F4 | 4 domain facts, fixed regex per mission (synonyms allowed) |
| N1 | the worked example's correct value appears as a number |
| N2 | a line matching `^RESULT:` exists |
| H1 | hygiene: no `TODO`, `as an AI`, `[parse-fail]`, `lorem ipsum` |

**Primary endpoint**: per mission-run exact-check pass rate = passed items / 11,
averaged over the 24 paired mission-runs per arm. (Task-level all-pass = 11/11
is reported as a stricter secondary, McNemar exact.)

Why an 8B + 3-tick budget can pass these: one tick writes ~300–500 chars
(instrument calibration, §10), so 3 ticks give ~1–1.5 kB: enough for ≥4 headings,
≥2 paragraphs, facts and the worked example to have real headroom.

---

## 4. Mechanism gate (hard, per ON run — a run without it is not data)

Every ON arm run must show, from its own gateway logs:

1. `[io-matrix] units-tip-cue chars=1 sent=16 placement=tip ok=true` **≥ 8 times**
   (the tip cue was applied and 16 rows went on the wire);
2. `[io-decomp] context_units_used=N` with **N ≥ 8** on **≥ 90 %** of
   **unit-bearing ticks**, where a *unit-bearing tick* is a tick whose
   `[io-matrix] unit-soft sent=N` has **N > 0** (rows actually on the wire). Ticks
   where the shipped 682-token slot budget drops the rows (`sent=0`) are counted
   and reported separately as *budget-blocked*; they are not silently folded into
   the denominator;
3. **zero** `empty text` and **zero** `falling back to /completion` lines;
4. `attachments_written = 8/8` and every mission reached the tick budget.

OFF runs: **zero** `context_units_used`, **zero** `units-tip-cue`, **zero**
`unit-soft sent>0`; otherwise the OFF arm is invalid (it would not be a
no-attachment control).

A run that fails its gate is `invalid` and is **excluded from the paired
analysis**; the verdict then falls back to the next pre-registered rule in §6.

---

## 5. Secondary endpoints

| endpoint | definition | source |
|---|---|---|
| rubric | deterministic 0–10 rubric (the `memetic_ab_analyse.py` one: chars/headings/paragraphs/4-gram repetition/goal-keyword coverage) | deliverable |
| chars | deliverable characters | deliverable |
| tick latency | per-request server `total time` (p50/p95) and wall per arm | server slice per run |
| decode cost | server `eval time` ms/token (p50/p95) | server slice per run |
| prefill cost | server `prompt eval time` ms/token | server slice per run |
| GPU cost | **0 GPU-seconds** by construction (CPU-only sidecar); CPU-seconds = Σ(prompt+eval) per arm | server slice |
| parity | ticks per mission, missions with 0 chars, reply-length distribution | logs |

Latency dedicated measurement (item 5 of the brief): a sequential
single-request probe (`timing_probe.py`) with the **exact** ON payload (16 rows,
tip + cue, production pooling) versus the text-only path, both at
`temperature=0.35`, `max_tokens=256`, `--parallel 2`. This isolates the attach
cost from the A/B's request queueing; the A/B itself is run one request at a time
(serial missions), so its tick latency is a second, independent estimate.

---

## 6. Statistics and pre-registered decision rule

Unit of analysis: the mission-run (24 paired per arm). Paired differences
`Δ = ON − OFF` per `(mission, rep)`.

- 95 % CI: paired bootstrap, 10,000 resamples, fixed seed 20261124.
- Supportive: exact two-sided sign test on the 24 paired deltas; McNemar exact
  test on task-level all-pass counts.
- Item-level rate (192 paired items/arm) is reported as a clustered descriptive
  (bootstrap by mission, not by item).

**Primary threshold (frozen):** a row-channel quality benefit requires
**Δ exact-check pass rate ≥ +10.0 pp AND the 95 % CI lower bound > 0**.

**Decision rule (frozen, three-way):**

| verdict | condition | meaning for the product |
|---|---|---|
| **KEEP** | primary PASS (as above) — or, if the primary is underpowered, the rubric secondary PASSES (`Δ ≥ +0.83` and CI lower > 0) **and** the primary Δ > 0 | attach by default for image/video-input missions (subject to §8's gate) |
| **REVERT** | 95 % CI **upper bound < +10 pp** (a +10 pp benefit is excluded) | do not attach by default; keep the row channel off / behind the draft-model gate; do not spend latency on it |
| **UNMEASURED** | neither: CI too wide to exclude +10 pp, or any arm run failed its mechanism gate | no product decision; report why (mechanism vs power) |

The +10 pp threshold is the brief's, kept unchanged. Power is *not* claimed in
advance (no pilot on the frozen missions is allowed); the observed minimum
detectable effect (MDE, 80 % power, paired) is reported with the result and the
verdict is UNMEASURED rather than REVERT when the CI cannot exclude +10 pp.

---

## 7. Tick budget (frozen)

Exactly **3 completed mission-loop cycles** per run (each cycle deliberates all
8 missions once). A run is stopped only after 3 *completed cycles* plus a 3 s
flush, never mid-request. `mission.minDeliverableChars` is raised to 1e6 and
`mission.maxReplicas=0` so no mission self-completes or spawns boxes; the tick
budget is the fixed work budget for both arms.

Run order across reps is **alternated** (r1 ON→OFF, r2 OFF→ON, r3 ON→OFF) to
balance any slow drift in machine load.

---

## 8. Policy proposal assembled from this experiment's result (not implemented here)

Intelligence > speed: the decision is not "attach always" vs "attach never", but
**when is a row channel worth its cost** — exactly the speculative-decoding
shape (a cheap gate decides whether the expensive path runs).

1. **Default attach rule (product):** attach matrices when the mission has
   image/video (or audio) inputs — the case where the payload is mission-relevant.
   Attaching a *foreign* seeded matrix to a text-only mission is the shipped
   acceptance payload used here; if this A/B comes out REVERT, that is the
   strongest evidence against attaching rows to missions that have no media
   input.
2. **Draft-model gate (proposed, not implemented in this A/B):** before the first
   unit-bearing tick, run the small CPU model on `(goal, attachment gist text)` and
   accept the row attachment only if it predicts the rows change the answer
   (e.g. a 2-class "row-relevant / not" head, or a likelihood delta ≥ τ).
   Cost target: ≤ 0.2 s per mission (the audio-env gate's shape: a tiny model
   that gates an expensive path), so the gate is ~1 % of a 20–40 s tick.
   Acceptance for that future gate: *lift over attach-none on the same exact
   checks* with a CI lower bound > 0, measured with this document's protocol;
   a gate that merely reproduces the attach-all latency is rejected.
3. **Budget-aware delivery:** rows are only delivered while the prompt fits the
   slot (this run measures the budget-blocked rate); a product rule should
   refresh attachments at a section boundary rather than letting the growing
   deliverable push rows out of the budget.

---

## 9. What is deliberately NOT in this A/B

- Not the GPU path (no VRAM available; production not disturbed). Latency/CPU
  cost are measured; production GPU cost is **unmeasured** and must be measured
  only under a GPU pre-flight with ≥ 1 GiB free.
- Not mission-specific matrices (the payload is the production acceptance's
  seeded caches, identical for all missions). This is the strongest available
  test of the *channel*; a relevance-conditioned payload is §8.2's work.
- Not mission completion/self-verdict as an endpoint (`minDeliverableChars` is
  raised so the tick budget is fixed).
- Not a stability/soak run; each arm is ~15–25 min.

---

## 10. Design-stage calibration (no A/B data; disclosed)

Before freezing, the pipeline was validated with throwaway single-mission runs
(`SMOKE-ON`, mission `smoke-00`, not one of the 8 frozen goals, excluded from
analysis). What they established:

1. Throughput on this CPU backend: **~2.1–2.4 decode tokens/s** at
   `--threads 12`; ~30–50 s per mission tick; 2-in-flight gives only ~1.15×
   aggregate, so arms are run one at a time.
2. A mission tick writes ~300–500 chars; the deliverable **accumulates** across
   ticks (measured 611 chars after 2 ticks).
3. **Instrument defect found:** with goals that ask for numbered sections
   (`1. …`), the shipped tool-intent resolver (`inferLatentTool`) misreads a
   reply that *starts with a digit* as a math-tool call (`[index-tool] niche=math`),
   the reply is replaced by `[math error]` and lost
   (`tool-last-result.md`), leaving 0–250 chars. Goals therefore use `#`
   headings plus an explicit "do not call tools / do not emit JSON" sentence.
   Same wording in both arms.
4. Ticks are stopped on *completed* loop cycles, not on started requests
   (the first smoke stopped mid-request and lost a tick).
5. The mission pipeline de-duplicates appended text (`joinDeliverableText`), so a
   model that repeats itself grows the deliverable by ~100 chars/tick even when
   each reply is 400–800 chars (measured: 3 ticks → 351 chars with repetitive
   replies). Goals therefore carry one anti-repetition sentence ("each reply must
   add ONE new section with a new `## ` heading and at least 120 words of new
   material; never repeat existing headings or sentences"), which lifted the same
   3-tick smoke to **947 chars / 2 headings / 3 paragraphs**. This is a mission
   instruction, identical in both arms; it is what gives the exact checks
   (≥ 600 chars, ≥ 2 headings, ≥ 2 paragraphs) real headroom.
6. The frozen goals are 601–652 chars so that the goal head + tail both fit the
   mission prompt split (`causalStaticLen` + `tip`) under the 682-token slot.

---

## 11. Deviations log (timestamped, append-only)

| when | what | why |
|---|---|---|
| 2026-11-24 20:05–20:34 | design-stage smoke runs (`SMOKE-ON`, `smoke-00`), not analysed | validate startup/assign/attach/tick/stop; find the numbered-list tool-intent defect and the tick-counting defect |
| 2026-11-24 20:20–20:33 | missions/exact-checks iterated to v4 before any A/B data | heading-based format contract + anti-repetition sentence (§10.3–10.5); per-mission length calibrated on smoke deliverables; 11 items/mission (`min_chars=600`, `min_headings=2`) |
| 2026-11-24 20:34:47 | **first A/B data** (ON-r1) | pre-registration ends here |
| 2026-11-24 21:05 | scorer fix: C2 regex accepts an optional markdown prefix (`# STATUS: ...`) | implementation bug in the scorer, not a threshold change; the frozen semantics ("STATUS: on one of the first 3 non-empty lines") is unchanged and all runs are rescored from the raw deliverables |
| 2026-11-24 21:16 | harness fix: OFF-arm validity must test `context_units_used > 0`, not `>0 lines` | OFF correctly logs `context_units_used=0` on every tick; OFF-r1/r2 were re-verified from their frozen logs (`reverify_off.ps1`), no run/data changed |
| 2026-11-24 22:40 | post-hoc sensitivity added to the analyser (exclude items that never pass) | labelled POST-HOC in the output; the frozen primary stays the 11-item rate |

---

## 12. Artifacts (filled by the run)

| artifact | path |
|---|---|
| frozen missions | `build/tmp/rows_ab_20261124/missions.json` |
| frozen exact checks | `build/tmp/rows_ab_20261124/exact_checks.json` |
| isolated profile | `config/research/rows_ab_units.json` |
| arm runner | `build/tmp/rows_ab_20261124/run_arm.ps1` |
| driver (6 runs) | `build/tmp/rows_ab_20261124/run_all.ps1`, `run_all.log` |
| latency probe | `build/tmp/rows_ab_20261124/timing_probe.py`, `timing_probe_final.txt` |
| per-run evidence | `build/tmp/rows_ab_20261124/runs/{ON,OFF}-r{1,2,3}/` (`arm_verify.json`, `logs/`, `server.slice.log`, `mission_workspace/`) |
| analyser | `build/tmp/rows_ab_20261124/rows_ab_analyse.py` |
| analysis output | `build/tmp/rows_ab_20261124/analysis/summary.json`, `per_mission.csv` |
| OFF gate re-verify | `build/tmp/rows_ab_20261124/reverify_off.ps1` |
| production read-only snapshots | `build/tmp/rows_ab_20261124/evidence/production_state_*.txt` |

---

## 13. Result (appended after the runs; the pre-registration above is unchanged)

### 13.1 Provenance and validity

Six isolated gateway runs, one at a time, on `127.0.0.1:5124` → CPU units backend
`127.0.0.1:5102`; order ON,OFF / OFF,ON / ON,OFF. All six passed their mechanism
gate; every mission reached the frozen 3-tick budget (8/8 missions × 3 ticks).

| run | arm | start→end | wall | ticks/mission | valid | empty | `/completion` fallback |
|---|---|---|---|---|---:|---:|---:|
| ON-r1 | ON | 20:34:47→20:54:23 | 1173 s | 8×3 | **yes** | 0 | 0 |
| OFF-r1 | OFF | 20:54:24→21:14:13 | 1186 s | 8×3 | **yes** | 0 | 0 |
| OFF-r2 | OFF | 21:14:14→21:33:21 | 1143 s | 8×3 | **yes** | 0 | 0 |
| ON-r2 | ON | 21:33:22→21:53:55 | 1230 s | 8×3 | **yes** | 0 | 0 |
| ON-r3 | ON | 21:53:56→22:13:59 | 1200 s | 8×3 | **yes** | 0 | 0 |
| OFF-r3 | OFF | 22:13:59→22:33:38 | 1175 s | 8×3 | **yes** | 0 | 0 |

Production was not touched by this workstream, and the isolated runs used the
pre-registered bytes (`10D60071…`) for all six arms. **External change observed
during the session:** at 21:41:24 another workstream
(`build/tmp/sysstatus_20261124/`, `doc/v10.1/system_status_hang.md`) restarted
the production gateway; `:5096` went from pid 8444 / sha `10D60071…` to pid 39876
/ sha `7F315EBF…` (health ok; those restart files belong to that workstream, not
to this one). `:8082` pid 38344 sha
`D3FFC289…`, `:8093` pid 30268 and `:8100` pid 24812 kept their pids; GPU 96 MiB
free and **0 bytes allocated** by this workstream. The A/B never contacted
`:5096`, so the restart cannot bias the arms; but the parent should know the live
gateway image changed at 21:41.

### 13.2 Mechanism evidence (the gate that the 2026-11-22 run could not pass)

| run | `units-tip-cue … sent=16 ok=true` | unit-bearing ticks (cue) | `context_units_used ≥ 8` | delivery rate | batch dropped by slot budget | rows per delivery |
|---|---:|---:|---:|---:|---:|---:|
| ON-r1 | **22** | 22 / 24 ticks (92 %) | 22 | **1.00** | 2 ticks | 16 |
| ON-r2 | **24** | 24 / 24 ticks (100 %) | 24 | **1.00** | 0 ticks | 16 |
| ON-r3 | **23** | 23 / 24 ticks (96 %) | 23 | **1.00** | 1 ticks | 16 |
| OFF-r1/2/3 | 0 | 0 | 24 × `used=0` | — | — | 0 |

So rows were **actually delivered on 69/72 (95.8 %) mission ticks**, all 16
positions, with `require_delivery=true`, `placement=tip`, `tip_repeated=1`, zero
empty text and zero text-path fallback. This is the first time the channel has
been measured on real missions in a valid arm.

### 13.3 Primary endpoint — task-level exact checks (frozen, 11 items × 24 mission-runs/arm)

| arm | exact-check pass rate | items passed | all-11 pass | rubric (0–10) | chars |
|---|---:|---:|---:|---:|---:|
| ON (rows attached) | **0.409** | 108 / 264 | 0 / 24 | 4.00 | 529 |
| OFF (no attachments) | **0.439** | 116 / 264 | 0 / 24 | 4.50 | 766 |

Paired ON − OFF, n = 24 mission-runs (bootstrap 10,000, seed 20261124):

| endpoint | Δ (ON−OFF) | 95 % CI | sign test (+/−) | p | MDE₈₀ |
|---|---:|---|---:|---:|---:|
| **exact-check pass rate** | **−3.03 pp** | **[−9.85, +3.41] pp** | 9 / 12 | 0.664 | 9.53 pp |
| rubric | −0.50 | [−1.25, +0.25] | 9 / 13 | 0.524 | 1.11 |
| chars | **−237.3** | **[−379.0, −86.3]** | 4 / 20 | **0.0015** | 218.6 |
| post-hoc (10 informative items, N2 excluded) | −3.33 pp | [−10.83, +3.75] pp | 9 / 12 | 0.664 | 10.49 pp |

Item rates (ON vs OFF): `C1 chars≥600` **0.292 vs 0.792**; `C2 STATUS` 0.625 vs
0.583; `C3 ≥2 headings` 0.875 vs 0.500; `C4 ≥2 paragraphs` 0.667 vs 0.875;
facts F1–F4 0.21–0.33 vs 0.21–0.33; `N1 result value` 0.000 vs 0.042;
`N2 RESULT line` 0.000 vs 0.000; hygiene 1.00 vs 1.00.

**Reading.** The frozen primary is a null-to-negative result: the point estimate
is −3.0 pp and the 95 % CI excludes any +10 pp benefit. The only statistically
clear effect is **negative and about length**: the ON arm's deliverables are
**31 % shorter** (529 vs 766 chars, CI entirely below 0, 20/24 pairs negative).
The 8B model stops earlier when 16 tip rows are present even with the cue — the
same EOS-prior mechanism measured in `window5_units_empty_fix.md` §4, now
dose-dependent *during* generation rather than fatal at step 0. The fact items
are unchanged (the rows neither add nor remove domain facts); the format items
trade off (fewer paragraphs and fewer ≥600-char briefs, but a higher heading
rate inside the shorter bodies).

### 13.4 Secondary endpoints — latency and cost

| endpoint | ON | OFF | Δ |
|---|---:|---:|---:|
| mission-loop cycle (8 missions) p50 | **394.4 s** | 369.5 s | **+6.7 %** |
| wall per arm (3 cycles, 3 reps) | 3603 s | 3504 s | +2.8 % |
| chars/s of run time | 10.7 | 16.6 | **−35 %** |
| GPU-seconds | **0** | **0** | (CPU-only isolated backend; production GPU cost not measurable without disturbing `:8082`) |
| decode throughput (dedicated probe) | **1.79 tok/s** | 2.30 tok/s | **1.29× slower per token** |

### 13.5 "Attach all vs attach none" latency cost (the probe asked for in item 5)

`timing_probe.py`, same prompt shape, `temperature 0.35`, `max_tokens 256`,
16 real pooled rows at the tip + the 1-char cue, 3 reps, idle backend:

| arm | wall per request | generated tokens | decode | ms / token |
|---|---:|---:|---:|---:|
| attach **none** (text-only `/completion`) | 108.3 / 111.9 / 114.5 s | 256 / 256 / 256 | 2.30 tok/s | **435 ms** |
| attach **16 rows, tip + cue** (`/phx/generate`) | 30.6 / 40.8 / 40.0 s | 51 / 67 / 83 | 1.79 tok/s | **559 ms** |

Two costs, and they point in opposite directions on wall time:

1. **Throughput cost: +28.5 % per generated token** (435 → 559 ms/token). At a
   fixed 256-token budget that is the attach price.
2. **Wall time is shorter only because the model stops earlier** (51–83 tokens
   instead of 256). That is not a saving; it is the same early-EOS effect that
   makes the ON deliverables 31 % shorter. Paying +28 % per token and getting
   −31 % of the text is the worst of both.

The rows add 16 positions to a ~700-char prompt, so prefill is a small part of
the cost; the dominant term is decode throughput.

### 13.6 Verdict (mechanical application of §6)

**VERDICT: `REVERT`** — *a ≥ +10 pp exact-check benefit is excluded at 95 %
(CI upper bound +3.41 pp); the point estimate is negative (−3.03 pp); the rubric
secondary is negative (−0.50, CI [−1.25, +0.25], not a PASS); and the only
CI-excluding-zero effect is harmful (chars −237, CI [−379, −86], p = 0.0015).*

What this means for the product, stated narrowly: **attaching the seeded 4096-d
matrix rows at `unit_position=tip` to text missions does not improve outcomes and
does cost ~28 % decode throughput plus ~31 % shorter deliverables.** The default
should therefore stay *attach-none for missions without media inputs*. The row
channel itself is not "inert" — it is delivered (95.8 % of ticks) and it changes
the output; what it changes is length, in the wrong direction.

### 13.7 What would change this verdict (falsifiers, not excuses)

- **Mission-relevant rows** (rows derived from the mission's own image/video/
  audio input, not the seeded acceptance caches) are *not* tested here; §8.2's
  draft-model gate is the way to test that without paying attach-all on every
  mission.
- **A different placement/EOS interaction**: if a future cue/prompt-tail change
  removes the early-EOS shortening, re-run *this exact protocol* — a KEEP would
  need Δ ≥ +10 pp with CI lower > 0 on the same frozen checks.
- **A completion gate**: measuring at a fixed token budget instead of a fixed
  tick count would separate "row-induced early stop" from "row-induced content
  change". That is the cleanest next experiment and it is cheap (same harness,
  one profile value).

### 13.8 Instrument defects found (not arm effects; both arms identical)

1. **Tool-intent misroute**: replies whose first line starts with a digit
   (`1. **…**`) are parsed as a math-tool call (`[index-tool] niche=math`), the
   reply is replaced by `[math error]` and lost. Any mission whose answer is a
   numbered list loses that tick. This is the reason the frozen format contract
   uses `#` headings.
2. **`1.`/`1.3` truncation**: `looksLikeOnesJunk`-family guards cut a reply at a
   bare "1." (`rab-05` is 66 chars — "STATUS: TLS 1.3 is faster than TLS 1" — in
   **both** arms); body text after such a token is discarded.
3. **Length is model-limited**: even with the anti-repetition instruction, 3 ticks
   produce 300–1,000 chars; `N1/N2` (worked example) never appear inside that
   budget (floor items, reported transparently above).

These three are product-quality defects that bound what any row-channel change
can express; they should be fixed before the channel is re-measured.

### 13.9 Files

All evidence under `build/tmp/rows_ab_20261124/`:
`missions.json`, `exact_checks.json`, `run_arm.ps1`, `run_all.ps1`, `run_all.log`,
`reverify_off.ps1`, `rows_ab_analyse.py`, `timing_probe.py`, `timing_probe_final.txt`,
`analysis/summary.json`, `analysis/per_mission.csv`,
`runs/{ON,OFF}-r{1,2,3}/{arm_verify.json,logs/,server.slice.log,runtime_store/mission_workspace/}`,
`evidence/production_state_*.txt`. Profile: `config/research/rows_ab_units.json`.





