# Experiment invariants + incident replay (v10.1, I1 + I3 + I10)

Status: **executable tools, not a design note.** This round added a fail-closed
per-class invariant checker, a provenance/staleness/prereg/decision layer, and a
calibration suite over the archived incidents. No product source was modified,
`compile.bat` / `compile_gtest.bat` / `build_parallel.ps1` were **not** run, the
live gateway on :5096 and the llama-servers were **not** touched or restarted,
and no git action was taken. The tools only read archived artifacts and write
their own report files.

Date: 2026-11-22 (Asia/Shanghai). Read-only pointer at the time of writing:
`git rev-parse --short HEAD` = `2b11934` (the working tree already carried
pre-existing entries; this is a pointer, not a cleanliness claim).

Companion docs: `metric_integrity_ideas.md` (I1, I3, I10, I7/I8),
`rsi_readiness.md` (L1/L2 gate, ledger), `a1_unit_delivery.md`,
`memetic_ab_eval.md`, `selfmod_tree.md`.

---

## 0. What is in this round

| file | purpose |
|---|---|
| `tools/experiment_invariants.py` | the checker: class cards, far-side delivery rule, provenance/staleness, prereg/power, decision vocabulary, JSON report |
| `tools/experiment_invariants.ps1` | thin PowerShell wrapper (exit-code preserving) |
| `tools/incident_replay.py` | I3 calibration suite: randomized-name replay, confusion matrix, hard-gate demotion path |
| `tools/integrity_fixtures/materialize.py` | rebuilds the 19-case corpus from archived evidence; records every source path |
| `tools/integrity_fixtures/fixtures.json` | corpus manifest: class, expected verdict, expected rule, holdout flag, source |
| `tools/integrity_fixtures/cases/` | 18 fixture directories (copies of small archived artifacts + provenance records) plus one empty-directory case created by the replay |
| `build/tmp/integrity_calibration.json` | latest calibration report (generated, not a source file) |

The checker is **not** a second analysis pipeline. It is a gate that can be
wired into the existing harnesses (`memetic_ab_run_v2.ps1`,
`tools/unit_row_rig.py analyze`, `tools/selfmod_tree.ps1 score`,
`tools/build_parallel.ps1`, `formal_stats.py`). It does not run experiments and
does not produce quality numbers.

---

## 1. Quick start

```powershell
# Required thin CLI (exactly the shape requested)
python tools\experiment_invariants.py `
  --dir runtime_store\experiments\exp-001 `
  --invariants quality_ab `
  --prereg runtime_store\experiments\exp-001\prereg.json `
  --json runtime_store\experiments\exp-001\integrity.json

# Same through the PowerShell wrapper (recommended in .ps1 harnesses)
pwsh tools\experiment_invariants.ps1 `
  -Dir runtime_store\experiments\exp-001 `
  -Invariants quality_ab `
  -Prereg runtime_store\experiments\exp-001\prereg.json `
  -Json runtime_store\experiments\exp-001\integrity.json `
  -StrictProvenance

# Calibrate the checker itself against the archived incident corpus
python tools\incident_replay.py --json build\tmp\integrity_calibration.json
```

Run the calibration command in CI (or before trusting a new rule set). It exits
non-zero when the corpus target is missed; a checker that has never caught a
known-bad artifact is theatre.

### Exit codes (fail closed)

| code | verdict | what the caller does |
|---|---|---|
| `0` | `valid` | read the result |
| `1` | `warning` | read it, but explain the flagged distribution/quality condition in the result file |
| `2` | `invalid` | do **not** quote, average, promote or re-analyse the result |
| `3` | usage/internal error | treat as invalid (never as a pass) |

`--ruleset hard` runs only the three hard gates (far-side delivery,
staleness/sha, no-op score 0). It is the demotion path required by
`metric_integrity_ideas.md` §0.3, not the default.

---

## 2. Per-class invariant cards

The card is evaluated on the **artifact**, never on the process exit. A missing,
unparseable or ambiguous counter is a failure (`P6`), not an `OK`.

| class (`--invariants`) | terminal counter / hard invariants | incidents |
|---|---|---|
| **delivery** (`rows`) | `rows_attempted > 0 ⇒ context_units_used > 0`; `used == sent` when K is fixed; `skipped == 0` for a media arm unless a width filter is documented; `text_path=completion` share `< 10%` when rows are expected; `fit_errors / ticks ≤ 1%`; OFF arm: feature explicitly disabled ⇒ `rows == 0` is valid | D2, D9, D3 |
| **quality_ab** (`ab`, `quality`) | all planned arms completed; no derived/imputed arm; producer coverage 100%; ON `rows_lines > 0` and `producer_lines > 0`; OFF `decomp_lines_total == 0`; same `binary_sha256` across arms; mechanism gate before quality; `paired_n` vs prereg `n`; decision rule | D1, D6, D13 |
| **build** | `exit == 0`; `out_size > 0`; `sha(out) == summary.sha`; `sources == objects == link_inputs`; normalized cold == warm when both recorded; binary newer than every claimed source | D8 |
| **test** | shard proof `equivalent=true`; identical test sets and per-test statuses; `duplicates == missing == extra == []`; serial/parallel exit 0 | D8, "2598 green" non-artifact |
| **representation** (`rig`) | duplicate-frame fraction ≤ gate; primary rig arms `used == sent` and `skipped == 0`; `gold/shuffled/zero/no_units` controls present; 5/5 determinism; `run_invalid=false` | D4, D5 |
| **config** | `POST /api/chat` must have a 200 (a 404-only path is a fallback, not a model); a config sweep whose arms emit the same token-noise string is a fixed-seed stub; inert knobs are not evidence | D11, D12 |
| **reliability** (`soak`) | exposure denominator > 0; λ upper bound present **with its denominator**; crash/restart counts | the 25-min "stability" claim |
| **selfmod** | zero-effect node must score 0; `targetDelta` present; score arithmetic `0.5·pass + 0.3·soak + 0.2·clamp(target)` consistent | D7, D15 |

Severity follows §3.1: delivery/build/config/selfmod/prereg failures are
`invalid`; the distribution guards are `warning`.

### 2.1 The delivery rule, concretely

The rule reads the tick table (`ticks.csv`, `sent/used/skipped` columns) first,
then A1-style evidence (`ticks × used_p50`), then generic delivery records
(`rows_attempted` / `rows_lines` / `producer_lines`), then raw log lines
(`unit-soft sent=`, `delivery sent=`, `context_units_used=`,
`unit-rows from memeSet`). It deliberately does **not** accept our own
`unit_soft_positions` as the far-side `used` counter.

The 70/70 case is the canonical test: `arm_verify.json` says
`rows_lines=160, producer_lines=319`, the log has 67 `text_path=completion`
calls and **zero** `context_units_used` lines. The card reports
`delivery.far_side_zero`, `delivery.used_ne_sent` and
`delivery.text_path_share=100%`.

The `quality_ab` card also runs this delivery rule on the ON arm when arm-level
logs are present (the mechanism gate must be asserted at the far side, not only
on the producer). Consequence: the archived `20261121T1840_clean` rerun — the one
whose summary reports `producer_coverage=1.0`, `rows_lines=160` and
`producer_lines=320` — is still `invalid` under this card because its ON arms
have `context_units_used=0`. That is the intended D2 behaviour, not a false
positive: a producer log is not a delivery measurement.

---

## 3. Provenance / staleness (I10)

Every run should write `provenance.json` next to its result. The checker reads
it by **content** (not filename), verifies every path it can, and records the
actual hashes:

```json
{
  "schema": "phoenix.provenance/1",
  "binary":     {"path": "phoenix_main.next.exe", "sha256": "<64 hex>"},
  "patch":      {"path": "runtime_store/selfmod/staging/n3/patch.diff", "sha256": "<64 hex>"},
  "config":     {"path": "config_snapshot.json", "sha256": "<64 hex>"},
  "item_set":   {"path": "item_set_manifest.json", "sha256": "<64 hex>"},
  "sources":    [{"path": "loggerCXX.cpp"}, {"path": "autonomy_stack.cpp"}],
  "process_image": {"path": "phoenix_main.next.exe", "sha256": "<64 hex>"},
  "run_ts": "2026-11-22T13:00:00+08:00"
}
```

Rules:

- Each of `binary`, `patch`, `config`, `item_set` must be recorded. A build with
  no patch records `{"path": null, "sha256": "<sha256 of empty string>", "note": "no patch"}`.
  A descriptor-only entry (`{"descriptor": "...", "sha256": "..."}`) is accepted
  for archived runs whose config was never a file; a new run should snapshot the
  effective config to a file and hash the snapshot.
- If a recorded `path` exists, the checker re-hashes it and rejects a mismatch
  (`provenance.file_mismatch`).
- If the process image (`process_image.path`, or `--pid`) hashes differently
  from the recorded `binary.sha256`, the run is rejected
  (`provenance.image_mismatch`). A result that records a binary sha
  (`binary_sha256`, `gatewayExeSha256`, `out_sha256`) is compared with the
  actual image too. This is the rule that catches "the JSON says SUCCESS, the
  process was something else".
- **Staleness**: if any claimed `source` file is newer than the binary, the run
  is `stale` (`build.stale_binary`). The archived `gtest_runner.exe`
  (2026-11-21 18:36:59) versus `loggerCXX.cpp` (21:24:39),
  `autonomy_stack.cpp` (20:20:30), `mission_lifecycle.cpp` (20:19:36) is the
  calibration case.
- **Completeness policy**: missing provenance is a hard failure for `build` and
  `selfmod`, because those classes are *about* identity. For other classes it is
  recorded as `skip` unless `--strict-provenance` is passed. New runs should
  pass `--strict-provenance`; archived delivery/quality fixtures are allowed to
  be partial so the calibration measures the class rules rather than an
  unavailable file. The checker never upgrades a missing record to "valid
  provenance"; it explicitly reports `skip`.

Convenience overrides for harnesses that have not written `provenance.json`
yet:

```powershell
python tools\experiment_invariants.py --dir <dir> --invariants delivery `
  --binary build\tmp\a1_build\phoenix_a1.exe `
  --source loggerCXX.cpp --source autonomy_stack.cpp `
  --json <dir>\integrity.json
```

`--binary` and `--source` are hashed/compared exactly like a provenance record.

> Finding from this round: `config/phoenix.json` is live-mutated (its hash
> changed while the fixtures were being written). A provenance record must pin
> the **bytes the run used**, not re-hash the live config at read time. The
> fixtures therefore include a `config_snapshot.json`; a future harness should
> do the same.

---

## 4. Pre-registration and power (I7/I8)

The checker accepts a JSON prereg (`--prereg`, recommended) or a markdown
prereg with `n`, `sd` and `MDE` fields; a JSON file is parsed exactly.

```json
{
  "id": "memetic-ab-formal",
  "n_planned": 24,
  "assumed_sd": 1.245,
  "mde": 0.83,
  "alpha": 0.05,
  "power": 0.80,
  "gate": 0.83,
  "prereg_ts": "2026-11-21T18:05:00+08:00",
  "decision_rule": "keep iff ci_low(delta) > 0 and delta >= mde and mechanism_ok"
}
```

Power budget:

```
n_required = ceil( ((z_{1-α/2} + z_{power}) · assumed_sd / mde)² )
α=0.05 ⇒ z=1.959964 ; power=0.80 ⇒ z=0.841621
```

Examples from our archived numbers:

| case | sd | mde | n_required | observed n | verdict |
|---|---|---|---|---|---|
| pilot A/B | 1.245 | 0.375 | **87** | 8 | `prereg.underpowered` + `prereg.planned_underpowered` |
| formal A/B | 1.245 | 0.83 | **18** | 24 | power OK |
| representation C | 26.3 | 20.0 | **14** | 120 | power OK; the failure is the point-estimate KEEP |

The checker refuses:

- a prereg whose `prereg_ts` is after the result/data timestamp
  (`prereg.after_data`), or whose file mtime is after the newest data artifact
  when no timestamps are present;
- a prereg whose `n_planned` (or observed `n`) is below `n_required`
  (`prereg.planned_underpowered` / `prereg.underpowered`);
- a result that records a `prereg_sha256` different from the prereg file
  (`prereg.sha_mismatch`).

It does **not** recompute bootstrap CIs or run the equivalence test; those remain
in the analysis harness (`memetic_ab_analyse.py`). The gate consumes their
numbers.

### 4.1 Decision vocabulary

The only allowed values are:

```
KEEP | REVERT | UNMEASURED (decision = null)
```

- `KEEP` additionally requires `ci_low > 0` and, when a gate is stated,
  `ci_low >= gate`. A point estimate above the gate with a CI lower bound below
  it is `quality_ab.point_estimate_promotion` (D6).
- A free-text string such as `"no measurable quality benefit"`, `"no benefit"`,
  `"worse"` or `"PASS"` is not a decision. `decision.vocabulary` fires.
- If the free-text is a negative claim while `n < n_required`,
  `decision.unlicensed_null` also fires: the only licensed verdict is
  `UNMEASURED` (`decision = null`). This is the D13 rule.
- `decision = null` and `"UNMEASURED"` are always accepted.

---

## 5. Calibration suite (I3) and the measured confusion matrix

The corpus is built from the archived incidents; every fixture records its
source path in `fixtures.json`. The replay copies each case to a temp directory,
**renames every file to a random stem** (the checker classifies by content, not
filename), runs the checker, and compares with the expected verdict. Expected
verdicts live in `fixtures.json`, never in the checker.

Latest run (`python tools\incident_replay.py --json build\tmp\integrity_calibration.json`,
seed 20261122, randomized names; seed 7 and `--no-randomize` gave the same
matrix):

```
confusion matrix
                          predicted flag    predicted pass
known-bad (14)                     TP=14              FN=0
known-good (5)                      FP=0              TN=5
bad detection rate   : 100.0%  (14/14)
good false-flag rate : 0.0%  (0/5)
expected-rule fired  : 100.0%  (14/14)

dev-set (holdout=false) : 11/11 bad flagged, 0/5 good wrongly flagged
holdout   (holdout=true) : 3/3 bad flagged, 0/0 good
```

Target from `metric_integrity_ideas.md` §5.1: **≥90% of known-bad flagged,
≤1/3 of known-good wrongly flagged.** Met. The three holdouts are the empty-arm
summary, the point-estimate promotion, and the empty directory; they are
reported separately but were visible to the author, so this is not a blind
holdout claim. Rotate them before treating the numbers as an independent test.

### 5.1 Corpus

Known-bad (14):

| fixture | class | expected rule | evidence |
|---|---|---|---|
| `delivery_text_path_only` | delivery | `delivery.far_side_zero` | 70/70 stderr, ON-r1; 160 rows, 0 used, 67 text-path calls |
| `quality_ab_empty_arm` | quality_ab | `quality_ab.empty_arm` | 20261121T1228 summary; OFF derived, coverage 0.375, 1/3 missions with rows |
| `selfmod_noop_score` | selfmod | `selfmod.noop_scored` | `tree.json` n0001/n0002 total 0.8, targetDelta 0.0, productDiff false |
| `build_stale_binary` | build | `build.stale_binary` | `gtest_runner.exe` older than 3 sources, build summary says SUCCESS |
| `representation_duplicate_frames` | representation | `representation.duplicate_frames` | legacy 74.8% / 72.9% duplicates vs 5% gate |
| `delivery_404_fallback` | config | `config.summary_endpoint_404` | 10× `POST /api/chat 404`, no 200 |
| `config_fixed_seed_stub` | config | `config.fixed_seed_stub` | 10 sweep arms, `distinct_summary_per_arm=1`, token-noise outputs |
| `quality_ab_point_estimate` | quality_ab | `quality_ab.point_estimate_promotion` | C: point 21.4% pass, CI lower 18.0% < 20% gate, `decision=KEEP` |
| `delivery_sentinel_budget` | delivery | `delivery.far_side_zero` | D9: sent 16, used 0, budget 0 read as unlimited |
| `delivery_prompt_outlier` | delivery | `distribution.prompt_bomb` (warning) | 3,326,256-char prompt / 2,550 median, 682-token slot |
| `prereg_minted_after_data` | quality_ab | `prereg.after_data` | prereg timestamp 20:00 after data 18:55 |
| `quality_ab_underpowered_no_benefit` | quality_ab | `prereg.underpowered` | n=8 vs n_required=87; "no measurable quality benefit" |
| `provenance_binary_mismatch` | delivery | `provenance.image_mismatch` | result records a binary sha ≠ actual image; counters are clean |
| `empty_artifact_dir` | delivery | `artifacts.none` | D3: empty directory is unknown, not "feature off" |

Known-good (5):

| fixture | class | what it proves |
|---|---|---|
| `test_shard_proof` | test | 268/268 tests, shards equivalent, no duplicates/missing/extra |
| `representation_rig_control` | representation | 800/800 primary requests, used==sent=16, skipped=0, controls + 5/5 determinism |
| `delivery_a1_good` | delivery | 19/19 ticks sent=used=8, skipped=0, no text-path calls |
| `delivery_off_arm` | delivery | OFF-r3: feature explicitly disabled, producer_lines=0, decomp_lines_total=0; an OFF control is not D3's empty directory |
| `build_reproducible_ok` | build | exit 0, out_size/sha match, counts agree, binary newer than all claimed sources |

`representation_rig_control` uses the full archived `unit_row_rig/summary.json`.
The card applies the strict `used == sent` rule to the four primary arms
(`no_units`, `gold`, `shuffled`, `zero`) and **skips the `append` supplementary
arm**, which is an explicitly labelled exploratory hidden-input arm whose
server does not report a far-side counter. The skip is reported in the check
detail; it is a scoping decision, not a silent pass. If the append path ever
becomes a primary arm, remove the skip and add a fixture.

---

## 6. Rules dropped, relaxed, or not implemented (and why)

This is the honest boundary of the round.

1. **Raw-stderr prompt-size parsing was dropped; `prompt_stats.json` is
   required for the distribution guard.** The archived stderr logs are written
   by several threads without a lock and contain interleaved fragments such as
   `prompt_chars=228[llama] ... prompt_chars=228256226`. A naive regex
   manufactures a 228-million-character "prompt" (and a 44 MB, 2.5 MB, ... set
   of other ghosts). That is the same class of error as the 3.3 MB real outlier,
   so the checker refuses to guess: the harness writes
   `prompt_stats.json {max_prompt_chars, p50_prompt_chars, p95_prompt_chars,
   slot_tokens}` and the guard reads that. The 3.3 MB fixture is a transcription
   of the archived §0.3 numbers, not a re-parse of the corrupted stderr.
2. **Full I7/I8 decision-rule evaluation is not implemented.** The checker
   consumes `n`, `sd`, `mde`, `gate`, `ci_low`, `delta` and enforces the
   power floor, the CI-lower rule for `KEEP`, and the vocabulary. It does not
   recompute bootstrap CIs, run an equivalence test, correct for multiplicity,
   or evaluate `holdout` agreement. Those remain in the analysis harness; the
   gate only refuses claims their inputs cannot license.
3. **Normalized PE hash computation is not implemented.** The build card
   compares `normalized_sha256_cold` vs `warm` when the build summary records
   them; it does not zero `TimeDateStamp`/`CheckSum` itself. A future build
   harness must record the normalized hash (the PE normalization experiment in
   `build_ccache_parallel.md` §6 is the reference).
4. **Missing provenance is not a hard fail for delivery/quality/representation
   unless `--strict-provenance`.** The archived delivery and rig controls do not
   carry a full four-sha chain (the rig has no runnable image), and a false
   `invalid` on a known-good run would get the gate disabled. The checker
   reports the missing fields as `skip`, and the build/selfmod cards (the two
   identity-critical classes) still fail closed. **New runs should pass
   `--strict-provenance`;** the README's invocation does.
5. **The rig `append` arm is skipped by the primary accounting rule** (see
   §5.1). This is the one deliberate exception; it is reported, not hidden.
6. **The full-suite `2598` test-count claim is not gated.** The archived shard
   proof covers 268 tests; neither a fixture nor an artifact exists for a
   completed 2598-test sharded run (`build_test_speedup.md:203-217`), so the
   test card checks the proof it actually has and does not invent a
   full-suite gate.
7. **The "no benefit" rule is stricter than the stated minimum.** Free text is
   always rejected by `decision.vocabulary`; the extra
   `decision.unlicensed_null` rule fires specifically when the free-text
   negative claim is made at `n < n_required`. This is intentional: allowing
   free text at adequate n would reopen the wording escape hatch.

No rule was dropped to make the corpus pass. The one rule that was **restricted**
because its input was corrupted is (1); the one that was **scoped** is (5); the
rest are explicit non-goals, listed so they are not mistaken for coverage.

---

## 7. How a future experiment run should invoke it

The gate belongs **after the run and before any human/model reads a quality
number**. The runner should make it mandatory, not advisory.

### 7.1 Runner responsibilities (at run time)

1. Write `provenance.json` in the experiment directory with the four shas, the
   source list, and (if available) the live PID/process image. Snapshot the
   effective config to a file; do not point at a live, mutable config.
2. Write `result.json` with `n`, `delta`, `ci95` (or `ci95_pct`), `gate`,
   `decision` ∈ {KEEP, REVERT, UNMEASURED/null}, `run_ts`, and the prereg hash.
3. Write the tick table (`ticks.csv` with `sent,used,skipped`) or an A1-style
   evidence file (`ticks`, `used_p50`, `ticks_used_ge8`, `slotCtxTokens`).
4. Write `prompt_stats.json` (max/p50/p95 prompt chars, slot tokens).
5. Write the prereg **before** the first data point and keep `prereg_ts`.

### 7.2 Gate invocation (after the run, before analysis)

```powershell
$exp = "runtime_store\experiments\exp-2026-11-22-01"
python tools\experiment_invariants.py `
  --dir $exp `
  --invariants quality_ab `
  --prereg "$exp\prereg.json" `
  --json "$exp\integrity.json" `
  --strict-provenance
$code = $LASTEXITCODE
if ($code -eq 2) {
  throw "integrity=invalid: do not quote, average or promote this result (see $exp\integrity.json)"
}
if ($code -eq 1) {
  Write-Warning "integrity=warning: read the result, but explain the flagged condition in result.md"
}
```

Equivalent wrapper form:

```powershell
pwsh tools\experiment_invariants.ps1 -Dir $exp -Invariants quality_ab `
  -Prereg "$exp\prereg.json" -Json "$exp\integrity.json" -StrictProvenance
```

For a delivery/rows arm, use `--invariants delivery` and additionally pass the
actual binary if provenance was not written:

```powershell
python tools\experiment_invariants.py --dir $exp --invariants delivery `
  --binary build\tmp\a1_build\phoenix_a1.exe `
  --source loggerCXX.cpp --source autonomy_stack.cpp `
  --json "$exp\integrity.json" --strict-provenance
```

For the build harness, use `--invariants build` and pass `--source` for every
source the binary claims; a stale binary exits 2 even if the exit code was 0.

For the selfmod scorer, use `--invariants selfmod` on the tree directory; a
zero-effect node with `total > 0` exits 2.

### 7.3 What to do with the report

- `integrity.json.verdict == "invalid"` ⇒ the result may not enter a table, a
  mean, a promotion decision, or a "no benefit" claim. Record it as `invalid`
  in the ledger, with `first_violation`.
- `verdict == "warning"` ⇒ read it, but the warning must be explained in the
  result doc (the distribution guard is an explanation request, not an
  automatic failure).
- `verdict == "valid"` ⇒ the result is readable; it is still not a claim that
  the treatment works — that is the prereg/decision rule's job.

---

## 8. Reproducing the calibration

```powershell
# rebuild the corpus from archived evidence (reads only; writes fixtures)
python tools\integrity_fixtures\materialize.py

# run the blind-name replay
python tools\incident_replay.py --json build\tmp\integrity_calibration.json

# useful variants
python tools\incident_replay.py --seed 7
python tools\incident_replay.py --no-randomize      # debug only; name independence is the point
python tools\incident_replay.py --filter prereg     # subset
```

The replay's `--json` output includes every case row, the full/dev/holdout
matrices, and (on failure) the hard-gate-only matrix. It exits `0` only when the
target is met; on failure it prints the missed fixtures and demotes to
`--ruleset hard` before exiting `1`.

### Adding a fixture

1. Copy the smallest archived artifact that contains the failure into
   `tools/integrity_fixtures/cases/<id>/` (or add a builder step in
   `materialize.py`).
2. Add an `expected.json`-equivalent entry to `fixtures.json` with the class,
   expected verdict, expected rule ID, `holdout` flag and source path.
3. Add the corresponding rule to the class card and make the checker **not**
   depend on the filename or the fixture path.
4. Re-run `incident_replay.py`. A new rule that cannot flag its own fixture does
   not ship.

---

## 9. Versioning and limits

- `CHECKER_VERSION = "1.0.0"` is embedded in every report. Any rule change is a
  version bump; the calibration run is the acceptance test.
- The checker is a measurement instrument, not a truth oracle. It can only
  assert the relations it encodes. The three hard gates are the minimum
  defensible set; the rest are calibrated cards. A forced `--ruleset hard` run
  on this corpus catches 5/14 bad fixtures with 0/5 false flags, so demotion is
  a real downgrade, not a quieter pass.
- The corpus is small (14 bad / 5 good) and the author saw the holdouts. Treat
  the 14/14·0/5 result as a calibration, not an independent validation. Rotate
  two fixtures per quarter and add every new real incident within a week
  (`I3`).
- The tools never touch :5096, the llama-servers, `compile.bat`, the build, or
  git. They are safe to run against archived directories while production is
  live.

---

**One-line verdict.** The measurement layer now has a fail-closed card per
experiment class, a provenance/staleness chain that rejects the wrong image, a
prereg/power gate that refuses post-hoc and underpowered claims, and a
calibrated incident corpus that measures the checker itself: **14/14 archived
bad artifacts flagged, 0/5 known-good controls wrongly flagged** — with the
three hard gates available as the honest fallback if a future corpus disproves
the fuller card.


