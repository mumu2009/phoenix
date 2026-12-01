# Rows-288 confirmation — pre-registration (frozen 2026-12-01, window-adapted)

Status: **pre-registered before any confirmatory run.** Nothing in this file may be
changed after the first `ok` unit lands in `rows_288_ledger.jsonl`; a later change is a
new prereg with a new date and a new bank.

Tool: `tools\rows_288_window.ps1` (repo) = `C:\phx\tools\rows_288_window.ps1` (box).
Frozen rig it drives: `build\tmp\rows_relevance_20261125\run_arm.ps1`
(`doc/v10.1/rows_ab_relevance.md` §15). Parent decision it answers:
`doc/v10.1/arch_experiments_20261127.md` §1 (T2.1, CI lower = 0.00 pp ⇒ "NEEDS DATA").

---

## 1. The size of the bank, stated exactly

`arch_experiments_20261127.md` §1 asks for **96 mission-runs per arm × 3 arms = 288**.

| reading | arithmetic | runs |
|---|---|---|
| decision pair only (**2 arms**) | 24 missions × 4 reps × **2** | **192** |
| full frozen bank (**3 arms**) | 24 missions × 4 reps × **3** | **288** |

"24 × 4 × 2 = 288" is arithmetically 192. The 288 figure is the **three-arm** bank
(BOTH, ROWS, PROMPT); the *decision* uses only the **two** arms BOTH and PROMPT
(192 paired runs). Both sizes are supported:

* `-Arms BOTH,PROMPT` → 192 runs, decision valid, ROWS control absent;
* `-Arms BOTH,ROWS,PROMPT` (default) → 288 runs, decision + sub-additivity control.

The tool prints the actual bank size it will produce; a window that runs 192 must not be
written up as "the 288-run confirmation".

## 2. Design (frozen)

| item | value | why |
|---|---|---|
| missions | **24** memo missions, `missions.json` frozen by sha256 | 8 frozen clusters cannot bound the effect (`arch_experiments` §1: SE ≈ 11.3 pp, MDE ≈ 32–36 pp) |
| reps | **4** per (mission, arm) | averaging reps inside a cluster shrinks the cluster SE (see §5) |
| arms | BOTH, ROWS, PROMPT | frozen payload semantics (`rows_ab_relevance.md` §5) |
| mission-loop cycles | `-TargetTicks 1` | matches the frozen relevance bank; 3 cycles is `rows_ab_real.md`'s older design and changes the per-run cost |
| gateway | isolated `phoenix_rel.exe` copy of `phoenix_main.exe`, port 5127, own `runtime_store` | never production |
| backend | `llama-server-cpu-units.exe` 8B Q4_K_M at `127.0.0.1:5106`, **`-ngl 0`** | frozen rig; 0 MiB VRAM |
| profile | `config\research\rows_relevance_units.json` | frozen (rows_ab_units + `autonomyLoop.intervalSec=8`) |
| temperature | 0 (rig default) | determinism |
| seed | 20261125 | the frozen analysis seed |

**Not changed mid-bank:** model sha, gateway exe sha, profile sha, `TargetTicks`, `-ngl`,
ctx, arms, reps, mission set. A change = a new bank.

## 3. Primary endpoint and the decision rule

Per mission-run, the score is the **strict 4-fact pass rate** (frozen scoring:
`check.value.lower()` present in `deliverable.md`; 0, 0.25, 0.5, 0.75 or 1.0).

Per mission *m*: `Δ_m = mean over reps of (BOTH_m,r − PROMPT_m,r)`, in percentage points.

The deployment unit is the **mission**, not the rep, so the interval resamples the 24
mission clusters (`mean` of all reps inside each drawn mission), 10 000 draws, seed
20261125, percentile 2.5 / 97.5 — implemented in `Get-ClusterBootstrap`.

> **Pre-registered decision: default-on is justified if and only if the 95 % mission-cluster
> CI **lower bound of (BOTH − PROMPT) is > 0**.**
> CI lower ≤ 0 ⇒ **not justified**, whatever the point estimate says.

This is the same rule as `arch_experiments_20261127.md` §1 gate 1, unchanged. The decision
is a *shipping* decision (does the rows channel go on by default), not a verdict on the
mechanism.

**Reproduction check of the rule (runs on any box, no GPU):**

```powershell
pwsh -NoProfile -File tools\rows_288_window.ps1 `
  -ReplayPerMission build\tmp\rows_relevance_20261125\analysis\per_mission.csv
# expected: point +18.75 pp, cluster CI [0, 40.62] pp, VERDICT NOT JUSTIFIED
# (frozen doc: [+0.00, +40.63] pp, 95.70 % of draws > 0; the 0.01 pp and the draw share
#  differ only because .NET Random and Python random are different streams)
```

The replay is the acceptance test for the analysis code: if it does not reproduce ≈ the
frozen interval, the confirmatory number is not comparable and the bank must not be read.

## 4. Secondary read-outs (reported, never used to override §3)

| id | read-out | rule |
|---|---|---|
| S1 | ROWS − PROMPT (mission-clustered) | sub-additivity: ROWS alone should not carry the effect; reported |
| S2 | instrument loss (empty `deliverable.md` but a logged reply) per arm | > 10 % of an arm's runs ⇒ that arm's rows are **flagged**, scored 0 (never dropped — the frozen ROWS arm lost 7/24 and that was a real finding) |
| S3 | PROMPT leakage | must be exactly 0 runs with `sent>0` / `context_units_used>0` / `units-tip-cue`; any leak invalidates the bank |
| S4 | delivery rate + `context_units_used=16` share in BOTH/ROWS | ≥ 90 % of unit-bearing runs, else the mechanism gate failed and the bank is void |
| S5 | per-run seconds | reported; used only to re-estimate the window chunk size |

## 5. Power (why 24 clusters and 4 reps)

From the frozen 8-cluster data: per-mission Δ_add (pp) = +25, 0, 0, −25, +50, +75, 0, +25
→ sd ≈ **32.0 pp**, so SE(8 clusters) = 32.0/√8 = **11.3 pp** and MDE(α=.05 two-sided,
80 %) = 2.80 × SE ≈ **31.7 pp** (doc: 32–36).

| clusters | SD assumed | SE | MDE (80 %, two-sided) |
|---:|---:|---:|---:|
| 8 (frozen) | 32.0 | 11.3 | **31.7 pp** |
| 24 | 32.0 (conservative) | 6.5 | **18.3 pp** |
| 24 | 16.0 (if rep noise dominates and 4 reps halve the cluster SD) | 3.3 | **9.1 pp** |

Honest reading: 24 missions buys **~1.7× tighter** detection at the conservative SD and
~3.5× if rep averaging behaves. 18 pp is still larger than the +18.75 pp point estimate —
so a *null* at 24 clusters is informative, and a *positive* lower bound requires the effect
to be real and not carried by 3 of 8 missions. If the result lands at CI lower = 0 again,
the honest conclusion is "the rows channel is at most a small effect on memo-style
missions", not "run more".

## 6. Window chunking (the 2 h/day constraint)

A unit is one frozen-rig arm run: `run_arm.ps1 -Arm <A> -Rep <n>` over a mission chunk.
The rig has no per-mission flag, so the chunk is written into the staged iso's
`missions.json`; each chunk gets its own iso dir (`rows_288_window\iso-<k>`), so mission
sets never collide and `runs/<ARM>-r<rep>` is never overwritten.

Measured on the frozen rig (`run_all.log`, nine arm runs, 2026-11-25):

| arm run (8 missions, 1 cycle) | wall |
|---|---|
| PROMPT r1 / r2 / r3 | 3 m 37 s / 3 m 47 s / 4 m 17 s |
| ROWS r1 / r2 / r3 | 5 m 04 s / 4 m 40 s / 5 m 26 s |
| BOTH r1 / r2 / r3 | 4 m 24 s / 4 m 30 s / 4 m 53 s |
| **mean** | **4 m 30 s ⇒ 33.75 s per mission-run** |

Projection: 24 missions ⇒ ~13.5 min per (arm, rep) ⇒ ~54 min per arm ⇒ **~162 min for the
288 bank ⇒ 2 windows** (one arm per window comfortably). "If one arm takes > 2 h" happens
only with `-TargetTicks 3` (~4.5 h/arm); then `-MissionsPerChunk` (default auto) splits at
**mission boundaries** so no unit exceeds `-ChunkBudgetMin` (default 100 min).

Per-unit order is mission-major (`arm` outer, then `rep`, then chunk) so a window that ends
early still leaves whole mission clusters complete. The ledger records every unit; `-Resume`
skips `ok` units and re-derives scores from `deliverables.json`, so a resumed window cannot
double-count.

## 7. Prerequisites that do NOT exist yet (must be closed before window 1)

1. **The 24-mission bank.** The frozen rig has **8** missions. The extra 16 must be built by
   the same deterministic memo generator (4-fact checks per mission), then encoded
   (`prep_encode.py` → `rows\`, `matrices\`) and frozen by sha256. The tool warns
   `missions=8 < 24 required` and refuses without `-AllowUnderpowered`.
2. **The rig payload on the box.** The 2026-11-30 rental supplement did **not** ship
   `build\tmp\` (only `phoenix-rsi\build\tmp\rsi\`). To run the bank on the box, ship:
   `run_arm.ps1`, `missions.json`, `matrices\*.f32|json`, `llama-server-cpu-units.exe`,
   `phoenix_rel.exe` (≈ 60 MB) to `C:\phx\build\tmp\rows_relevance_20261125\`.
   `-RigDir` points anywhere, so no layout is imposed.
3. **The units backend** running at `127.0.0.1:5106` with `-ngl 0`; the tool refuses
   fail-closed if `/health` is not `ok`.

## 8. Stopping and analysis rules

* No early peek: the freeze runs after the last unit, or on `-Freeze` over a complete bank.
  A partial bank freezes as `NOT-EVALUABLE` (no decision), never as a decision.
* A window that ends on the hard stop simply leaves units pending; it is not a failed run.
* A unit with `exit≠0` or a missing `arm_verify.json` is `status=failed`, re-runnable, and
  never silently scored.
* If S3 (leakage) or S4 (mechanism) fails, the bank is **void**: fix the rig, new prereg.
* Cost: ~162 min of CPU inside 2 windows, 0 GPU-hours, ~0.1 kWh; no VRAM, no production
  port. The 1 GiB VRAM owner reserve is untouched by construction because the backend is
  `-ngl 0`.
