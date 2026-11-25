# Rows A/B II — relevance-conditioned rows (pre-registration)

Status: **PRE-REGISTRATION, FROZEN BEFORE ANY ARM DATA.** Frozen at
**2026-11-25 09:20 Asia/Shanghai**; the first isolated gateway arm run
(`PROMPT-r1`) starts after this file is written. Any change after that
timestamp is recorded in §12 "Deviations", append-only; no pre-registered
threshold may be edited once arm data exists.

Executor: ROWS-RELEVANCE agent. Runbook/tooling:
`build/tmp/rows_relevance_20261125/`.

Scope: isolated sidecar only. **No production contact/restart, no `compile.bat`,
no git commit, no GPU.** Production `:5096` (pid 39876, bytes `7F315EBF…`),
`:8082` (pid 38344), `:8093` (pid 30268), `:8100` (pid 24812) are observed
read-only and never contacted. The private backend is CPU-only
(`--n-gpu-layers 0`).

---

## 1. The question this experiment answers

The first rows A/B (`doc/v10.1/rows_ab_real.md`) attached **foreign,
gist-pooled media rows** to text missions and returned **REVERT**: Δ exact-check
−3.03 pp (CI [−9.85, +3.41]), deliverables 31 % shorter, +28.5 % decode
cost/token. The readability gate (`doc/v10.1/rows_readability.md`) then showed
the interface itself is not the defect: the **ordered hidden states of a text
passage are readable at the shipped tip interface** (6/6 full codes from two
different passages, different-code control, 0/6 no-row), while the A/B's
gist-pooled media rows carried no mission text (0/9 literal readback, 12/12
fabricated).

So the missing experiment is exactly this: **rows computed from the mission's
own reference content, in token order, at the tip** — do they let the model
answer content facts, and do they add anything over putting the same text in
the prompt? `rows_readability.md` §7.7 asks for this as "a relevance-conditioned
A/B with rows from the mission's own retrieved text, same frozen protocol".

---

## 2. Design in one table

| | **PROMPT** | **ROWS** | **BOTH** |
|---|---|---|---|
| reference passage as prompt text | **yes** | no | **yes** |
| reference passage as 16 hidden rows at tip | no | **yes** | **yes** |
| mission instruction, goal, tick budget, sampling, binary, backend, store | identical | identical | identical |

8 non-SELF-MOD missions × 3 reps × 3 arms = **72 paired mission-runs** (one
mission-loop tick each). Unit of analysis: the mission-run; pairs by
`(mission, rep)`.

Why these three arms, and why the passage is in the prompt for BOTH (not
excluded for both): the brief allows either. `BOTH` is the real deployment
shape (retrieved text present *and* rows attached), and it makes the add-on
question ("do relevant rows add facts on top of the same text?") direct and
paired against `PROMPT`. `ROWS` is the substitution question ("can the rows
carry the facts when the text is not in the prompt?"). Excluding the passage
from BOTH would make BOTH ≡ ROWS by construction and delete the add-on test.

---

## 3. Missions (frozen, non-SELF-MOD, in `missions.json`)

Each mission carries a **16-token synthetic reference memo** (the mission's own
retrieved text) with four unique values — code, site, batch, shift time — that
appear **nowhere except the passage**. Any correct value in an answer is proof
the reference was read; values are random-like, so prior knowledge cannot
supply them.

| id | reference passage (16 tokens) |
|---|---|
| `rel-01` | `memo code VX4471 site Cinder9 batch N7Q shift 0620` |
| `rel-02` | `memo code JM8823 site Harbor4 batch K2M shift 1345` |
| `rel-03` | `memo code QT3907 site Granite2 batch R8W shift 2210` |
| `rel-04` | `memo code LP6150 site Mesa7 batch B4X shift 0435` |
| `rel-05` | `memo code NZ9246 site Ridge3 batch T9C shift 1155` |
| `rel-06` | `memo code HD2708 site Aurora6 batch F3P shift 1905` |
| `rel-07` | `memo code SB5312 site Summit5 batch W6D shift 0840` |
| `rel-08` | `memo code YE1489 site Basin8 batch C2L shift 1625` |

The **mission instruction is byte-identical in all three arms** (it names no
specific arm; it says the reference is "attached hidden rows and/or passage
text"):

> REFERENCE LOOKUP. Use the reference memo supplied with this request (attached
> hidden rows and/or passage text). Report four values from the memo exactly as
> written: the code, the site, the batch, and the shift time. First line
> 'STATUS: ' with one sentence, then one '## Findings' heading, then each of the
> four values on its own line. Reply with markdown prose only; do not call tools
> and do not emit JSON.

Goal sent to `POST /api/mission/assign`:

- `PROMPT`, `BOTH`: `REFERENCE PASSAGE:\n` + the 16-token memo + `\n\n` +
  instruction (the reference is placed **before** the instruction, so the
  instruction is the last text at the tip in every arm).
- `ROWS`: instruction only (no passage text anywhere in the prompt).

The only textual difference between arms is therefore the presence/absence of
that one `REFERENCE PASSAGE:` block (16 tokens, ~60 chars), always in the same
position (prefix). Everything the model must do is identical, and the last
text the model sees is the same instruction in all arms. (The first arm run,
09:23–09:26, used the passage *after* the instruction; the model continued the
memo instead of answering. That run is discarded; see §12 deviations.)

---

## 4. Row construction (frozen)

For each mission, the 16-token memo is encoded by the **private units backend**
(`POST /phx/enc`, the same 8B Q4_K_M blob, `add_special=true`) and the **16
non-special token hidden states are kept in token order**. They are split into
**two 8-row matrix packets** (`<id>-a`, `<id>-b`) so the shipped client pooling
(`io.matrix.softPositions=8`, gist) is a **no-op**: `k=min(8,8)=8` and
`poolUnitRowsWithGist` returns the rows unchanged when `K >= rows`. The shipped
client then scales each row to norm **0.55** (the raw hidden norms are already
0.541–0.569, so scaling is ~identity), places them at **`unit_position=tip`**
(`[text, 16 rows, repeated text tip]`), and appends the shipped **1-char `"\n"`
cue**.

The 16 rows are three matrix packets away from the readability positive control
(which used 16 ordered states of a 28-token memo): same construction, same
norm, same placement, same cue; only the passage and the mission wrapper differ.

Measured properties of the payload (pre-data, `prep_cos.json`): raw mean row
norm 0.541–0.569; pairwise cosine max **≤ 0.60**, adjacent-token cosine ≤ 0.54,
so the shipped `dedupCos=0.99` drops **0** rows (dedup is a no-op here).

Row-count provenance per arm-run: `sent=16` and `context_units_used=16` from
the arm's own gateway log; a run without them is not arm data (§7).

---

## 5. Primary endpoint — deterministic fact checks

Per mission-run, four exact checks, one per value, evaluated against the
mission's `deliverable.md` (the mission worker's own reply text):

- **strict (primary):** case-insensitive literal substring of the reference
  value exactly as written in the passage (`VX4471`, `Cinder9`, `N7Q`, `0620`).
- **tolerant (secondary only):** the same value allowing an optional
  space/hyphen between an alphabetic prefix and digits, and `HHMM`↔`HH:MM`.
  Reported separately, never substituted for the primary.

**Fact pass rate per mission-run = passed facts / 4.** Primary arm statistic =
mean over the 24 mission-runs per arm. The four facts are equally weighted;
no item is dropped or reweighted after data.

Format observations (`STATUS:` on the first line, a `##` heading) and
deliverable characters are **secondary descriptors**, not part of the pass
rate.

Why these values are immune to prior knowledge: they are synthetic mixes;
`VX4471` etc. are not real-world identifiers. The no-reference floor is
**0/4 by construction**, not 25 %.

---

## 6. Statistics

- Paired difference per `(mission, rep)`: Δ_add = `BOTH − PROMPT`,
  Δ_sub = `ROWS − PROMPT`.
- 95 % CI: paired bootstrap, **10,000 resamples, seed 20261125**, resampling
  the 24 pairs (percentile method).
- Exact two-sided sign test on the 24 paired deltas (zeros excluded, reported).
- Per-arm Wilson 95 % CI on the fact pass rate; per-fact table per arm.
- Post-hoc minimum detectable effect (MDE, 80 % power, paired) reported with
  the result.
- Secondary: deliverable chars, mission-tick latency, generated tokens and
  ms/token (dedicated probe, §9), prompt tokens.

---

## 7. Mechanism gate (hard, per arm-run; a run without it is not data)

**ROWS / BOTH** (rows must actually be delivered):
1. `[io-matrix] units-tip-cue chars=1 sent=16 placement=tip ok=true` on
   **≥ 6 of 8** mission ticks;
2. `[io-decomp] context_units_used=16` on **≥ 90 %** of unit-bearing ticks
   (unit-bearing = `unit-soft sent>0`); `sent=0` ticks are budget-blocked,
   counted and reported, not silently folded in;
3. **zero** `empty text` and **zero** `falling back to /completion` lines;
4. `attachments_written=8/8`; every mission reached its 1 completed tick.

**PROMPT** (no rows may leak): zero `sent>0`, zero `context_units_used>0`,
zero `units-tip-cue`; all 8 missions tick; zero empty text/fallback.

A run failing its gate is `invalid`, excluded from the paired analysis, and the
verdict becomes UNMEASURED unless enough valid runs remain to decide.

---

## 8. Decision rule (frozen)

Let `p_arm` be the mean fact pass rate over the 24 mission-runs, and Δ with its
95 % CI the paired contrasts of §6.

| claim | KEEP condition |
|---|---|
| **A — add-on** (relevant rows add facts on top of the same text) | Δ_add ≥ **+10.0 pp** and CI lower > 0 |
| **B — substitute** ("no text needed": rows carry the facts without the passage in the prompt) | Δ_sub ≥ **+10.0 pp** and CI lower > 0 |

**Ceiling clause (declared before data).** A 16-token reference makes the
PROMPT arm near a **100 %** ceiling by construction (the design-stage smoke in
§10 reproduced 4/4 from rows alone), so claim A's +10 pp can be impossible to
reach even when BOTH is perfect. Therefore:

- If `p_PROMPT ≥ 90 %`, claim A is **uninformative** (ceiling) and is reported
  as such, never as a positive.
- In that case the substitute claim is additionally judged by
  **non-inferiority**: **KEEP-B (NI)** if the 95 % CI lower bound of Δ_sub is
  **> −10.0 pp** and `p_ROWS ≥ 50 %` in absolute terms. This is the "rows can
  stand in for the text at ≤ 10 pp measured loss" product claim.

**Overall verdict (mechanical):**

| verdict | condition |
|---|---|
| **KEEP** | claim A KEEP, or claim B KEEP (superiority **or** NI) |
| **REVERT** | neither KEEP, both contrasts' 95 % CI upper bounds exclude +10 pp, and all arm-runs valid (mechanism passed) |
| **UNMEASURED** | any arm-run fails the mechanism gate, or a contrast's CI is too wide to exclude +10 pp (post-hoc MDE reported) |

REVERT's scope sentence (written now, so it cannot be softened later): "when
the mission's reference text is already in the prompt, attaching 16 relevant
ordered hidden rows does not raise the fact pass rate by +10 pp; the row
channel is not a substitute for prompt text at the pre-registered bar." A KEEP
of claim A would instead license attaching relevant rows on top of text; a KEEP
of claim B would license rows **instead of** the passage text.

---

## 9. Tick budget, order, and the cost probe

- Exactly **1 completed mission-loop cycle** per arm-run: each of the 8
  missions is deliberated once (the loop is serial,
  `autonomyLoop.parallelMissions=false`), then the run stops after a 3 s flush.
  `mission.minDeliverableChars=1e6`, `mission.maxReplicas=0` so no mission
  self-completes or spawns; the tick budget is the fixed work budget in every
  arm.
- Sampling identical: `temperature=0.35`, `top_p=0.9`,
  `deliberateMaxTokens=256`, `frequencyPenalty=0.15`, `repeatPenalty=1.12`.
- `autonomyLoop.intervalSec=8` (vs the A/B's 3) is **scheduling only**: it
  gives the harness time to write 8 `attachments.json` files before the first
  real mission tick. Identical in all arms.
- Run order across reps alternates to balance drift:
  r1 `PROMPT→ROWS→BOTH`, r2 `BOTH→ROWS→PROMPT`, r3 `ROWS→BOTH→PROMPT`
  (all nine runs are single-run-at-a-time).
- **Cost probe** (secondary; not arm data): after the arms, the exact ROWS and
  PROMPT payloads for the 8 missions are sent once each to the private backend
  (`/phx/generate`, same temperature/max_tokens), recording wall seconds and
  generated-token count → ms/token per payload. Reported as a dedicated
  estimate, separately from the arm wall times.

---

## 10. Design-stage calibration (disclosed; no arm data)

Before freezing, the exact 16-row payload for `rel-01` (75 B of the frozen
construction, norm 0.55, two 8-row packets, tip, cue) was sent **once** directly
to the private backend `/phx/generate` (not through the gateway, not one of the
72 arm runs):

```
used=16  unit_position=tip  tip_repeated=1  non-empty 28.8 s
STATUS: The memo indicates a code of VX4471, a site of Cinder9, a batch of
N7Q, and a shift of 0620.
## Findings
code: VX4471 / site: Cinder9 / batch: N7Q / shift: 0620
```

That is mechanism evidence that the construction is readable and non-empty, and
it is the reason the ceiling clause in §8 exists. No payload/instruction was
changed after this observation; the construction was frozen before it (token
counts verified in `prep_encode.json`). Earlier design-stage shape calibration
(choosing the 16-token memo form and a code/site that tokenize to 16) ran
before the mission file was frozen and is reported in `prep_tokens.json` /
`prep_encode.json`.

A second design-stage smoke through the **gateway** (a 9th non-frozen smoke
mission, `smoke-00`, not one of the 8) verifies the end-to-end attachment path
(`sent=16`, `used=16`, non-empty) before the first arm run; it is excluded from
analysis.

**Prompt-layout calibration, after the discarded first run (2026-11-25 09:29,
before any analysed arm data).** With the corrected passage-first layout, two
direct-backend requests (rel-01, rel-02; same instruction, no rows,
`context_units_used=0`) answered in the intended shape and reproduced 4/4
facts each (`STATUS:` line + `## Findings` + four values), with no verbatim
continuation of the memo. This is the structural check that the PROMPT arm
measures answering rather than copying; it is not arm data.

**Payload clarification, measured after the pre-registration and before arm
data (2026-11-25 09:23).** `/phx/enc` returns one row per token and the row for
a given token id is **position-independent** (identical token ids produce
identical rows; this is the encode path's behaviour, not the contextual
last-layer state). Consequences, both verified before arm data:

1. The shipped `dedupCos=0.99` is a no-op **for these 8 passages** because no
   passage repeats a token id: measured max pairwise cosine ≤ **0.5997** across
   `rel-01`–`rel-08` (`prep_cos.json`), so all 16 rows survive.
2. A first gateway smoke whose passage repeated digits (`...0001 ... Ember1 ...
   Z9Z ... 2359`) shipped **14** rows, and the model's answer dropped exactly
   the deduped digits (`Ember`, `235`, 2/4 facts). The smoke passage was changed
   to a duplicate-free 16-token memo (`smoke-00` = `SP4826 ... Ember3 ... Z8Q ...
   2357`) and the gateway smoke then reported `sent=16`, `used=16`, `dedup`
   none, non-empty reply, 4/4 facts. No frozen mission passage repeats a token
   id, so no arm payload is affected; this is logged because it explains why the
   payload is exactly 16 rows.

---

## 11. Isolation and provenance

```
project tree (code/config read-only)  E:\079\v6.0Alixander\phoenix
isolated gateway (per arm-run)        build\tmp\rows_relevance_20261125\runs\<ARM>-r<rep>\
  phoenix_rel.exe                     sha256 7F315EBF… (current production bytes)
  runtime_store\{matrices,mission_workspace,...}   unique per run
gateway port                          127.0.0.1:5127 (one run at a time)
private backend                       127.0.0.1:5106  llama-server-cpu-units.exe
                                      sha256 84F33C5B… 8B Q4_K_M, -ngl 0,
                                      -c 4096 --threads 12 --parallel 2
profile                               config/research/rows_relevance_units.json
                                      (rows_ab_units.json + autonomyLoop.intervalSec=8)
production                            :5096 pid 39876 / :8082 pid 38344 /
                                      :8093 pid 30268 / :8100 pid 24812 — never contacted
```

Ports 5101/5102/5105/5111/5124/5126/5131/5141/5191/5296/5396 belong to other
workstreams or past runs and are not used. GPU allocation: 0 bytes.

---

## 12. Deviations log (append-only)

| when | what | why |
|---|---|---|
| 2026-11-25 09:05–09:23 | design-stage prep: token-shape calibration, mission freeze, `/phx/enc` row build, one direct-backend rows smoke, one gateway mechanism smoke (§10) | payload must be exactly 16 ordered states; verify the end-to-end attachment path before arm data |
| 2026-11-25 09:23:36–09:26:38 | **first arm run `PROMPT-r1` executed under the original layout (passage appended AFTER the instruction)**: 6/8 deliverables were a verbatim continuation of the memo (all four values present by copying), 2/8 gave a partial answer (code only). Run **discarded**, kept as `runs/DISCARDED-PROMPT-r1-layout-defect`. `ROWS-r1` had been started at 09:26:40 and was aborted before its first mission tick (no data). | **structural confound**: with the passage at the tip the model continues the passage (tip-continuation, the same mechanism as `window5_units_empty_fix.md`) instead of answering; the mission instruction must be the last text at the tip in every arm. Thresholds unchanged. |
| 2026-11-25 09:29 | layout corrected to `REFERENCE PASSAGE:\n<memo>\n\n<instruction>` for PROMPT/BOTH; one direct-backend design-stage check on rel-01/rel-02 (new layout, no rows) answered 4/4 with `used=0` and no passage echo. | equalizes the tip across arms; **all arm data restarts from zero**; the discarded run is not analysed. |
| 2026-11-25 09:44 | **instrument-loss observation** in the first valid arm runs: ROWS-r1 lost **2/8** mission-runs (rel-02, rel-06). The model answered 4/4 (logged head) and then appended a Python code fence; the shipped latent tool resolver fired [index-tool] niche=math and replaced the whole reply, so deliverable.md is 0 bytes. BOTH-r1 0/8 and PROMPT-r1 0/8. The binary's looksLikeDocument guard does not gate the niche index, and mission.plainTextOnly would inject "no markdown headings" into the prompt (breaking the frozen format contract), so no config-level fix exists in the frozen image and no rebuild is allowed (no compile.bat). **Primary endpoint unchanged.** | differential instrument loss: row-arm replies carry a code-fence tail that the parser destroys. The primary stays "what the mission delivered", so this is a real as-shipped outcome; to separate content from parser loss, a **post-hoc reply-level rescue** is added (declared here before r2/r3 data): score the logged reply head when the deliverable is empty, plus an instrument_loss count per arm. |
| 2026-11-25 09:29:47 | **first analysed arm data** (PROMPT-r1 with the corrected passage-first layout); all nine runs completed by 10:10:44 | — |

## 13. Artifacts (filled by the run)

| artifact | path |
|---|---|
| frozen missions / checks | `build/tmp/rows_relevance_20261125/missions.json` |
| frozen profile | `config/research/rows_relevance_units.json` |
| row payloads / matrices | `rows/<id>.npy`, `matrices/<id>-{a,b}.{f32,json}`, `prep_encode.json`, `prep_cos.json` |
| arm runner | `build/tmp/rows_relevance_20261125/run_arm.ps1` |
| per-run evidence | `runs/<ARM>-r<rep>/{arm_verify.json,logs/,server.slice.log,fact_scores.json,runtime_store/mission_workspace/}` |
| analyser | `build/tmp/rows_relevance_20261125/analyse_relevance.py` |
| analysis | `analysis/summary.json`, `analysis/per_mission.csv`, `analysis/facts.csv` |
| cost probe | `timing_probe.py`, `timing_probe.json` |

## 14. Result (appended after the runs; §1–§13 unchanged)

### 14.1 Provenance and validity — 9/9 arm-runs valid

Nine isolated gateway runs, one at a time, `127.0.0.1:5127` → private CPU units
backend `127.0.0.1:5106`; order r1 P/R/B, r2 B/R/P, r3 R/B/P. Every run passed
the §7 mechanism gate; every mission reached its 1 completed tick.

| run | valid | wall | tick mean | rows sent | used | tip cue | empty | /completion | budget-none | dedup | attach |
|---|---|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|
| PROMPT-r1 | yes | 210.9 s | 26.0 s | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| PROMPT-r2 | yes | 220.3 s | 27.2 s | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| PROMPT-r3 | yes | 248.7 s | 30.8 s | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| ROWS-r1 | yes | 296.9 s | 36.8 s | **16** | **16** | 8 | 0 | 0 | 0 | 0 | 8/8 |
| ROWS-r2 | yes | 273.5 s | 33.6 s | **16** | **16** | 8 | 0 | 0 | 0 | 0 | 8/8 |
| ROWS-r3 | yes | 319.0 s | 39.6 s | **16** | **16** | 8 | 0 | 0 | 0 | 0 | 8/8 |
| BOTH-r1 | yes | 257.7 s | 31.6 s | **16** | **16** | 8 | 0 | 0 | 0 | 0 | 8/8 |
| BOTH-r2 | yes | 263.1 s | 32.6 s | **16** | **16** | 8 | 0 | 0 | 0 | 0 | 8/8 |
| BOTH-r3 | yes | 285.3 s | 35.3 s | **16** | **16** | 8 | 0 | 0 | 0 | 0 | 8/8 |

Rows were delivered as the exact 16 ordered states on **48/48 row-bearing
mission ticks** (96/96 payload builds, `sent=16`, `used=16`,
`tip_repeated=1`), with **zero** empty text, zero `/completion` fallback, zero
budget drops and zero dedup drops. PROMPT shows `sent=0`/`used=0` on 24/24
ticks (no row leak). No `[index-tool]` line appears in the PROMPT or BOTH arms.

### 14.2 Primary — fact pass rate (strict, 4 facts × 24 mission-runs/arm)

| arm | facts passed | rate | Wilson 95 % | all-4 runs | chars mean | STATUS | ## heading |
|---|---:|---:|---|---:|---:|---:|---:|
| **PROMPT** | 75/96 | **0.781** | [0.689, 0.852] | 17/24 | 126.5 | 100 % | 83.3 % |
| **ROWS** | 68/96 | **0.708** | [0.611, 0.790] | 17/24 | 164.4 | 70.8 % | 70.8 % |
| **BOTH** | 93/96 | **0.969** | [0.912, 0.989] | 23/24 | 151.3 | 100 % | 100 % |

Tolerant matching equals strict in every cell (0 additional hits).

Per-fact rate (which required value is stated):

| fact | PROMPT | ROWS | BOTH |
|---|---:|---:|---:|
| F1 code | **1.000** | 0.708 | **1.000** |
| F2 site | 0.708 | 0.708 | 0.958 |
| F3 batch | 0.708 | 0.708 | 0.958 |
| F4 shift time | 0.708 | 0.708 | 0.958 |

### 14.3 Paired contrasts (24 pairs, bootstrap 10 000, seed 20261125)

| contrast | Δ | 95 % CI | sign +/− | p (sign test) | MDE₈₀ |
|---|---:|---|---:|---:|---:|
| **BOTH − PROMPT (add-on)** | **+18.75 pp** | **[+3.12, +34.38]** | 7 / 1 | 0.070 | 22.8 pp |
| ROWS − PROMPT (substitute, as shipped) | −7.29 pp | [−30.21, +14.58] | 5 / 7 | 0.774 | 33.3 pp |
| ROWS − PROMPT (reply-level rescue, **post-hoc**) | **+21.88 pp** | **[+9.38, +37.50]** | 7 / 0 | **0.016** | 19.9 pp |

### 14.4 What the rows actually change (the honest mechanism)

The four facts are in the reference in all three arms; the endpoint measures
whether the **deliverable states them**. The measured effect is a
**completeness / instruction-following** effect, not new knowledge:

1. In PROMPT, the 8B writes the first value (the code) and **stops** in
   **7/24** mission-runs (`STATUS: The memo code is …` then EOS; 32–44 chars).
   That is why F1 = 100 % but F2–F4 = 70.8 %.
2. BOTH reduces that early stop to **1/24** (rel-04-r2), lifting fact delivery
   to 96.9 % (+18.8 pp). The rows act as a "state all four" anchor at the tip.
3. ROWS-only, in the **17/24** runs the parser did not destroy, states **all
   four values in 17/17** runs (reply-level rescue 96/96 = 100 %). The row
   channel is content-bearing on its own.

### 14.5 Instrument defect that blocks the as-shipped substitute claim

ROWS lost **7/24** mission-runs (rel-02-r1, rel-06-r1, rel-05-r2, rel-07-r2,
rel-08-r2, rel-02-r3, rel-05-r3): `deliverable.md` is empty, while the logged
reply (head) contains **4/4 values followed by a Python code block**. The
shipped latent tool resolver fires `[index-tool] niche=math` on the code-fence
tail and **replaces the whole reply**, so the deliverable loses the answer that
was written. PROMPT and BOTH have **0/24** such losses (text-first
continuations do not produce the code fence), so the defect is differential to
the rows-only arm. This is the same `inferLatentTool` / `hasArithmeticExpr`
family as `rows_ab_real.md` §13.8, but a different trigger: the existing
`looksLikeDocument` guard only skips tool-name matching for long replies, not
the niche index, and no config switch gates it in the frozen image (a rebuild
would be needed; not done).

Consequence: **as shipped**, rows-only is not a substitute for text
(70.8 % vs 78.1 %); **at reply level** it is (+21.9 pp, CI [+9.4, +37.5],
p = 0.016). The blocker is the parser, not the rows.

### 14.6 Cost (secondary)

| endpoint | PROMPT | ROWS | BOTH |
|---|---:|---:|---:|
| run wall total (3 reps) | 672.3 s | 879.5 s | 796.3 s |
| mission-tick wall (run_sec/8) | **28.0 s** | **36.7 s** | **33.2 s** |
| deliverable chars (mean) | 126.5 | 164.4 | 151.3 |
| dedicated probe (8 paired requests) | 17.7 s, 42.6 tok, **443.8 ms/tok** | 23.3 s, 68.1 tok, **347.4 ms/tok** | — |

The rows **did not reproduce the OOD per-token penalty** of the first A/B
(+28.5 %): in the mission-paired probe rows were faster per generated token in
7/8 missions (mean −96.4 ms/tok). The two payloads generate different token
counts (42.6 vs 68.1 mean), so the ms/token comparison is confounded by the
continuation shape; this is reported as observed, not as a throughput claim.
The arm wall is +19–31 % because the rows elicit longer,
complete answers (+20–30 % chars); per delivered character the cost is
roughly flat.

### 14.7 Verdict (mechanical application of §8)

**VERDICT: `KEEP` — claim A (add-on) met.** With the reference text already in
the prompt, attaching the mission's own 16 ordered hidden rows raises the
fact-statement rate from 78.1 % to 96.9 %: **Δ +18.75 pp, 95 % CI
[+3.12, +34.38]**, above the +10 pp bar with a CI lower bound > 0 (sign test
7/1, p = 0.070; MDE₈₀ 22.8 pp).

- **Claim B (substitute) is NOT met as shipped**: Δ_sub −7.29 pp
  [−30.21, +14.58], because of the 7/24 parser losses; the post-hoc reply-level
  rescue meets it (+21.88 pp, CI [+9.38, +37.50], p = 0.016).
- The ceiling clause did not trigger (PROMPT = 78.1 % < 90 %).
- Scope of the KEEP: **attach relevance-conditioned rows on top of the
  retrieved text** (the BOTH shape). It is a deliverable-completeness gain,
  not new facts. **Do not ship rows-only as a text replacement** until the
  latent-tool misroute on code-fence tails is fixed; the content is there
  (100 % reply-level), the parser destroys it.
- The first A/B's "shorter replies" was **not reproduced** with
  in-distribution ordered rows (BOTH/ROWS deliverables are longer than PROMPT),
  consistent with `rows_readability.md` §7.6: the shortening was a property of
  the foreign, gist-pooled payload, not of "rows at tip".

### 14.8 Limitations

1. 8 missions × 3 reps, one 8B Q4_K_M, CPU, 1 tick, 16-token synthetic memos.
   Pairs are repeated measures over the same 8 missions (pseudo-replication);
   MDE₈₀ for the add-on contrast is 22.8 pp, so the +10 pp threshold is only
   just inside the CI.
2. The BOTH payload bundles 16 rows + the `\n` cue + the repeated text tip; no
   text-only repeated-tip control was pre-registered, so the effect is
   attributable to the shipped row-attachment shape, not decomposed into
   content vs cue/tip.
3. The PROMPT baseline stops early in 29 % of runs; this is a model/format
   property of this 8B with a one-line instruction, not a general LLM
   property. The add-on effect is exactly the size of that failure mode.
4. The reply-level rescue reads the 160-char head logged by the gateway, so it
   is a lower bound (it happened to capture all four values in every lost run).
5. One earlier run (`PROMPT-r1`, passage-after-instruction layout) was
   discarded before analysis; one earlier gateway smoke used a duplicate-token
   passage (14 rows) and was replaced. Both are documented in §12/§10 and none
   of their data is analysed.

### 14.9 Files

All under `build/tmp/rows_relevance_20261125/`:
`missions.json` (frozen 8 missions), `prep_encode.json`, `prep_cos.json`,
`rows/<id>.npy`, `matrices/<id>-{a,b}.{f32,json}`,
`config/research/rows_relevance_units.json` (profile),
`run_arm.ps1`, `run_all.ps1`, `run_all.log`,
`runs/{PROMPT,ROWS,BOTH}-r{1,2,3}/{arm_verify.json,deliverables.json,logs/,server.slice.log,runtime_store/mission_workspace/}`,
`runs/DISCARDED-PROMPT-r1-layout-defect/` (discarded layout evidence),
`runs/SMOKE-ROWS/` (mechanism smoke),
`analyse_relevance.py`, `analysis/{summary.json,per_mission.csv,facts.csv,analysis.txt}`,
`timing_probe.py`, `timing_probe.json`, `evidence/production_state.txt`.


