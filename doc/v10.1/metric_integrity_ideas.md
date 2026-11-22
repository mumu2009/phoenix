# Metric integrity for Phoenix (v10.1) — how to stop the measurement loop from lying to itself

Status: **doc-only, idea generation.** No product source was modified, no build was run
(`compile.bat` / `compile_gtest.bat` / `build_parallel.ps1` were *not* invoked), no process,
port, config or production surface was touched, and no git action was taken (no commit, branch,
reset, push). The only commands executed were read-only inspections (`Get-Content`, `Test-Path`,
`Select-String`, `Get-FileHash`-class reads, and read-only `git rev-parse` / `git status`). All
numbers below are either quoted from an existing v10.1 document with its path, or explicitly
marked.

Date: 2026-11-22 (Asia/Shanghai). Read-only `git rev-parse --short HEAD` = `54a1e07`; the working
tree already carried pre-existing entries, so HEAD is recorded only as a pointer, not as proof
that the tree was clean.

Evidence classes: **[M]** measured in this repo with a file reference; **[D]** derived/estimated
from our own measurements (arithmetic, cost model), not measured; **[S]** speculative hypothesis,
stated so it can be falsified.

Companion documents (read for this file): `rsi_readiness.md`, `rsi_ideas.md`, `arch_backlog.md`,
`memetic_ab_eval.md`, `build_test_speedup.md`, `build_ccache_parallel.md`,
`summary_config_autotune.md`, `unit_row_utility_rig.md`, plus `selfmod_tree.md`,
`summary_defects_fix.md`, `hub_dominance_rework.md`, `representation_variants_results.md`,
`STATE_2026-11-21_2155.md`, `operating_rules.md`, `stability_evidence/memetic_ab_prereg_2026-11-21.md`,
`delock_and_separation.md`, `a1_unit_delivery.md`.

---

## 0. Answer first

### 0.1 Nine incidents, three missing layers, one missing incentive

The project did not have nine independent accidents in 24 h. It had **one structural problem
repeating in nine costumes**: a measurement was accepted whose *presence*, *identity* or
*inference* had never been checked. The fixed-seed generator and the 404 fallback (both from the
summary round, `summary_config_autotune.md` §5.1 / §5.4) are the same defect as the 70/70 rows
(`arch_backlog.md` §0.1): **the thing we measured was not the thing we claimed**. The no-op
scoring 0.80 (`selfmod_tree.md:326`, `tools/selfmod_tree.ps1:1126`) and the point-estimate
promotion (`arch_backlog.md` R5) are the same defect as the underpowered A/B
(`memetic_ab_eval.md` §4): **the number did not license the claim**.

Define four layers. Every recorded incident is a missing layer, not a missing brain:

| layer | question | what went wrong (our incidents) | one-line fix |
|---|---|---|---|
| **L1 presence** | did the causal event actually happen? | 70/70 rows never sent (D2); empty dir read as `producer_active=false` (D3); sentinel 0 = "unlimited" → server 500 → silent fallback (D9); fixed-seed stub (D11); 404 → keyword cloud (D12) | per-experiment **invariants**, asserted at the *last* link of the causal chain, fail-closed |
| **L2 identity** | is the artifact / number the one we think it is? | 74.8% duplicate frames (D4); binary-vocabulary illusion (D5); stale "SUCCESS" binaries (D8); 3.3 MB outlier (D10) | **provenance chain + reproducible-build checks + identity gates** |
| **L3 inference** | does the number license the claim? | point-estimate promotion (D6); no-op scores 0.80 (D7); underpowered runs (D13); contaminated windows (D14) | **pre-run power budget, pre-registered decision rule, hold-out, equivalence/null logic** |
| **L4 incentive** | does anyone gain from "no measurable benefit"? | premature analysis overwrote an arm to ON=0 (D1); "run more reps" after a failed mechanism gate; verifier editable by the loop (D15) | make the **null a rewarded deliverable** and **hash-lock the grader** |

The thesis of this document: **measurement integrity is not a property of the number; it is a
property of the pipeline that produced it, and it can be tested like any other interface.** Each
idea below adds one check with a known-bad calibration case. The checks are cheap because the
evidence they need already exists — the archived stderr logs, the frozen 200-item rig, the gtest
shard proof, the ccache object-set proof, the PE normalization experiment, the PREREGISTRATION.md
and the formal-stats JSON are all on disk.

### 0.2 What I would do first (2 days, no product code)

1. **I1 invariant card + I3 incident-replay calibration** (~1.5 dev-days): the card encodes the
   table in §3.1; the calibration corpus is the 13 archived fixtures in Appendix A, each of which
   the checker must still classify correctly. A checker that has never caught a known-bad artifact
   is theatre.
2. **I10 provenance/staleness** (~0.5 day): it would have caught D4 and D8, and every later idea
   depends on knowing which binary/patch/item-set produced a number.

Everything else is sequenced in §7. None of it needs a GPU, a rebuild, or a product-code change.

### 0.3 What would change my mind

If the incident-replay suite (I3) cannot reach **≥9/10 bad fixtures flagged with ≤1 of the 3
known-good artifacts wrongly rejected** without per-incident special-casing, then the invariant-card approach is
brittle and should be cut back to three hard gates only: *far-side delivery counter*,
*staleness/sha*, and *no-op scores 0*. If even those cannot be made to fire on the archived
incidents, the honest conclusion is that this codebase's instrumentation is too ad-hoc to
self-verify, and the next investment should be a single structured event log (one schema for
every tick) rather than more analysis scripts.

---

## 1. Incident ledger (the fixtures the ideas must catch)

IDs are used throughout. "Layer" follows §0.1. The right-hand column is the idea(s) that would
have fired **before** the bad conclusion was written.

| # | incident (source) | what it produced | layer | caught by |
|---|---|---|---|---|
| **D1** | analyzer ran while the ON arm was still empty and overwrote `summary.json` with ON = 0 (`memetic_ab_eval.md` §2.1) | a fake "ON failed" verdict | L1/L2/L4 | I1, I3, I6, I10 |
| **D2** | formal 3-rep A/B ON arm was **70/70 on `/completion`**; rows never sent; `context_units_used = 0` (`arch_backlog.md` §0.1; re-verified read-only today: 70 / 0 / 0 in `runtime_store/memetic_eval/20261121T1840_clean/ON-r1/logs/stderr.log`) | "no quality benefit" that was never measured | L1 | I1, I2, I3, I4 |
| **D3** | empty directory read as `producer_active = false` (`memetic_ab_eval.md` §2.1) | a false negative | L1 | I1, I3 |
| **D4** | ffmpeg missing `-vsync 0` → **74.8% / 72.9% duplicate frames**; legacy T=16 cache ~75% duplicates (`hub_dominance_rework.md` §2.0, `:181`, `:189`) | a 4/5-PASS segmentation verdict, invalidated later | L2 | I10, I14 |
| **D5** | K=256 "−22.5% dominance" was **bin granularity**, not a representation effect (`hub_dominance_rework.md` §2.4–2.5) | a promoted variant | L2 | I5, I15 |
| **D6** | representation variant C promoted on a **point estimate** whose bootstrap CI lower bound was 18.0% vs a 20% gate; only 57.5% of clips improved (`representation_variants_results.md:97-105`, `arch_backlog.md` R5) | a default flip that almost shipped | L3 | I7, I8, I9 |
| **D7** | **no-op scored 0.80**; `minScore` 0.75; `targetDelta ≡ 0.0` (`selfmod_tree.md:326-327`, `tools/selfmod_tree.ps1:86,1102,1126`, `runtime_store/selfmod/tree.json:103,106,286,289`) | the loop cannot tell progress from a comment | L3/L4 | I6, I12, I15 |
| **D8** | "**SUCCESS but stale binary**" twice; `gtest_runner.exe` already stale vs 3 newer sources; parallel-compile baseline `exit=1, out_size=0` (`STATE_2026-11-21_2155.md:54`, `build_ccache_parallel.md` §7 "reference staleness", `build_test_speedup.md:105`) | build claims without a product | L2 | I3, I10 |
| **D9** | `unitSoftPositionBudget()` returned **0 for "no room"** and callers read 0 as "unlimited" → server 500 → **silent `/completion` fallback** (`a1_unit_delivery.md` R3, `arch_backlog.md` §0.3; the seam has since been changed to `-1` + `unitBudgetHasRoom`, `inference_unit_pipeline.hpp:625-639`) | a delivery arm that silently was not one | L1 | I1, I13 |
| **D10** | **3.3 MB prompt** (1,300× the median; max 3,326,256 chars) survived into the A/B; p95 prompt ≈ 2,838 tokens vs a **682-token slot**; `/api/mission/status` is **3.3 MB and holds `mu_` ≈704 ms** (`arch_backlog.md` §0.3, `delock_and_separation.md:54-59`) | outlier-driven latency and quality; a CI/sign-test conflict | L3 | I14, I16 |
| **D11** | the local "summary model" was a **fixed-seed random generator**: `TransformerModel::generate()` returned `maxTokens` ids from `std::mt19937(0x79u)`, `trainOnSample()` was a no-op; every case emitted the same 245-char `tokNNN` string (`summary_config_autotune.md` §5.1) | a stub presented as a model; 9 config knobs "measured" against zero | L1/L2 | I3, I5, I8 |
| **D12** | summary POSTed to `/api/chat` → **404**, every non-200 swallowed as `""`, and `buildTextHint()` silently fell back to the **keyword cloud** (`summary_config_autotune.md` §5.4, `summary_defects_fix.md` §1/§2) | a 404 became a "summary quality" result | L1 | I2, I3, I13 |
| **D13** | the pilot A/B had **1 rep/arm, n=8**, and its MDE (chars ≈2,790) was **larger than the observed effect (1,838)**; the formal 3-rep run (n=24) still had MDE 0.83 rubric / 1,508 chars > the observed 0.375 / 115.8 (`memetic_ab_eval.md` §4, `arch_backlog.md` §1) | "no benefit" / "worse" claims that the design could not support | L3 | I7, I8 |
| **D14** | build baselines measured under **30–36 foreign compiler cores** (37.4 min labelled "upper bound"), later runs "lightly contaminated" (`build_test_speedup.md:41,58-68`, `build_ccache_parallel.md:568-579`) | numbers quoted as protocol numbers | L3 | I16 |
| **D15** | **no verifier immutability**: the scorer is a PowerShell file the loop can edit; nothing hash-locks `score`, the soak criteria or the rig items (`rsi_readiness.md` §4 item 7) | a loop that wins by editing its grader | L4 | I15 |

> Note on the count. `rsi_ideas.md` §0.5 lists nine; the list above is 15 because I split the
> summary round into D11/D12 and added the two contamination incidents. The user's nine are all
> present (D2, D4, D11, D7, D12, D6, D8, D9, D10).

---

## 2. Design principles (P1–P8)

These are the rules every idea below obeys, and the checklist for any future "integrity" proposal.

- **P1 — Assert the causal chain at its last link.** A measurement is only as good as the last
  counter in the chain. The prereg's mechanism gate for the memetic A/B checked the *producer*
  (8/8 missions had sets, weights summed to 1.0) and never checked the *consumer*
  (`context_units_used`); the chain broke one link later (D2). Every class must name its terminal
  counter and fail if it is 0 or missing.
- **P2 — A counter we control is not evidence.** Every primary metric needs a counter on the far
  side of an interface we do not own: the vendor server's `context_units_used`, the compiler's
  artifact bytes, the OS crash log, the DB file's row count. Our own log saying "delivered" is a
  claim, not a measurement (DR2 in `rsi_ideas.md`, incidents D2/D5/D9).
- **P3 — The default is "not distinguishable".** A positive claim needs a pre-registered gate; a
  negative claim needs an equivalence test. Anything else is "no measurable benefit", which is a
  valid, publishable outcome (I12), not a failure to be re-run.
- **P4 — The grader is part of the threat surface.** Anything the score depends on (test files,
  rubric code, item sets, log format, result JSON) is attack surface for a loop that can write
  code. It must be hash-locked, diff-scoped and blind-scored (I4, I15).
- **P5 — A check that has never caught a known-bad example is not a check.** Every new gate ships
  with at least one archived bad artifact it rejects and one good artifact it accepts (I3).
- **P6 — Fail closed.** Missing counter, parse failure, ambiguous sentinel, missing arm, or
  `n != planned` ⇒ `invalid`, not "OK". D3 and D9 are both "missing data read as a value".
- **P7 — Cost discipline.** A check may cost at most ~5% of the experiment it guards. A 10-min
  gate on a 102-min A/B is acceptable; a second 102-min run is not.
- **P8 — The integrity layer is itself versioned.** The checker, the manifest, the rubric and the
  fixtures are under the same hash discipline as the product (I15). Otherwise the loop can edit
  the checker next.

---

## 3. The ideas

Sixteen ideas, grouped by when they act. Each has the same six fields, as requested:
*Idea · Deception prevented · Cheap implementation · Falsifier · Expected payoff · Failure mode*.
Costs are **[D]** engineering estimates for one experienced dev; they exclude experiment wall clock.

### Before the run

---

#### I1 — Per-experiment invariant card (fail-closed `invalid`)

- **Idea.** Every experiment class gets a machine-readable **invariant card** — a short list of
  relations that must hold for the result to be readable at all. The card is evaluated
  automatically after the run and before any human/model reads a quality number; one violation
  sets `verdict = invalid`, and an invalid run may not be quoted, averaged, or re-analysed. The
  card is per class, not per experiment, so it is written once and reused.
- **Deception prevented.** D2: the A/B had **160** `[io-decomp] unit-rows from memeSet` lines and
  **0** `context_units_used` lines, yet the quality table was computed and read
  (`arch_backlog.md` §0.1). D9: a budget of 0 meaning "no room" was read as "unlimited"
  (`a1_unit_delivery.md` R3). D3: an empty directory was read as "feature off". The card's core
  rule is the user's example: **`rows_attempted > 0 ⇒ context_units_used > 0`**, and when K is
  fixed, **`used == sent`**, **`skipped == 0`** (unless a documented width filter exists), and
  **`fit_errors / ticks ≤ 1%`**. A row experiment also requires that the `text_path=completion`
  share be <10% of calls. See §3.1 for the full table.
- **Cheap implementation.** One JSON/YAML schema per class (~8 classes), one `check.py`
  (~300 lines) that reads the already-written artifacts (stderr logs, `arm_verify.json`,
  `shard_proof.json`, ccache summaries, the rig's `summary.json`) and emits
  `integrity.json {verdict, checks[], first_violation}`. Wire it as a mandatory step in the
  existing harnesses (`build/tmp/memetic_ab_run_v2.ps1`, `tools/unit_row_rig.py analyze`,
  `tools/selfmod_tree.ps1 score`, `build/tmp/formal_stats.py`). ~1 dev-day; runs in <10 s per
  result; no product code.
- **Falsifier.** Run the checker over the archived D1–D15 evidence (I3). If it does **not** flag
  the 70/70 stderr (`text_path=completion` ×70, `context_units_used` ×0, `unit_soft_positions`
  ×0) and does **not** flag the no-op node in `runtime_store/selfmod/tree.json`
  (`total=0.8`, `targetDelta=0.0`), the card is not working. Second falsifier: a deliberately
  corrupted log (delete one `context_units_used` line) must still be caught by the
  `used>0` rule, not by a string match on the file name.
- **Expected payoff.** Kills the most expensive failure we have: a 102-min A/B (plus 20 min
  review) read as a null when the mechanism was absent. On the incident corpus it should catch
  D1, D2, D3, D8, D9, D11, D12 — 7/15 immediately.
- **Failure mode.** Invariants that are true but irrelevant (e.g. "process exited 0") create a
  false sense of safety, and class-specific checks rot when log formats change. Mitigation: every
  card must include at least one **far-side** invariant (P2), and the card itself is versioned
  with the checker (I15); a log-format change is a metric version bump, not an inline edit.

---

#### I2 — Far-side counters and two-sided reconciliation

- **Idea.** For each primary metric, name the counter that lives **outside our process**, and
  reconcile it against our own log at the end of the run. If the two disagree by more than a
  pre-set tolerance, the run is invalid. The canonical example is already in hand: the patched
  server reports `context_units_used` / `skipped`; our gateway reports `unit_soft_positions`.
  Both must be present, and `gateway.used == server.used` within tolerance.
- **Deception prevented.** D2 (our log said rows were produced; the server said 0 consumed), D5
  (a bin-granularity artifact read as a representation effect: the vocabulary was ours, so the
  "effect" lived in the binning, not the data), D9 (the 500 was only one line in our log; the
  far-side counter would have shown `used=0`). Also D12: the far side was an HTTP status (404)
  that our code swallowed; a required `summaryLastHttpStatus == 200` on the summary path would
  have made the keyword cloud impossible to read as a model output.
- **Cheap implementation.** A table of `claim → far-side source → field → tolerance`, encoded in
  the same `check.py` as I1: server stderr for units/tokens/timings; PE-normalized artifact hash
  for builds; `PRAGMA table_info` + `COUNT(*)` for the emotion DB; gtest per-test JSON for test
  results; OS event log / WER dump count for crashes. ~0.5 dev-day on top of I1; no new
  instrumentation where the counter already exists.
- **Falsifier.** Replay the archived ON-r1 stderr: the checker must report
  `producer_lines=160`, `used=0`, `verdict=invalid`. Then feed a synthetic *good* pair
  (gateway 16 / server 16) — it must pass. If the checker can only distinguish them by the
  filename, the reconciliation is not real.
- **Expected payoff.** This is the single rule behind incidents #2, #5 and #9 in `rsi_ideas.md`
  §0.5; it converts three classes of silent failure into one visible mismatch. Prevents exactly
  the "our log says delivered" family, which is the most seductive because it is written by the
  same process we are testing.
- **Failure mode.** In isolated setups the far-side log may be unavailable (e.g. a mock server),
  and the temptation is to fall back to our own log. The card must then mark the result
  `unverifiable` and block promotion — never substitute. Keep the tolerance explicit (we used
  ≤1% for the "do not fit" errors) so the checker cannot be tuned post hoc.

---

#### I3 — Incident-replay calibration suite for the integrity checker

- **Idea.** Build a **known-bad corpus** from our own accidents (D1–D15) and run the integrity
  checker against it in CI, blind (randomized filenames, no "bad_" prefixes). Each fixture has an
  expected verdict; the checker must reject every bad one and accept three known-good artifacts.
  This makes the *checker* a measured instrument, not an assertion.
- **Deception prevented.** The meta-failure: a checker that silently does nothing while everyone
  believes the gate is on. This is the same pattern as D11 (a stub presented as a model) and D8
  (a "SUCCESS" line with no artifact). Without calibration, I1/I2/I10/I15 can all become
  ceremonial. It also guards against over-fitting the checker to the visible incidents: 2 of the
  10 non-valid fixtures are held out from the checker's author and rotated each quarter.
- **Cheap implementation.** Fixtures are **already archived**: the 70/70 stderr
  (`runtime_store/memetic_eval/20261121T1840_clean/ON-r1/logs/stderr.log`), the premature
  `summary.json` under `runtime_store/memetic_eval/20261121T1228/`, the two no-op nodes in
  `runtime_store/selfmod/tree.json`, the 404 log `build/tmp/summarytune/tinysrv.err.log`, the
  fixed-seed probe output, the stale `gtest_runner.exe` vs its 3 newer sources, the 74.8%
  duplicate audit `build/tmp/video_meme_seg/hub_rework_duplicate_audit.json`, the point-estimate
  gate `representation_variants_results.md:97-105`, the ccache cold/warm summary pair, and the
  3.3 MB prompt line. A `fixtures/` directory with one `expected.json` per fixture, a runner, and
  a CI job. ~0.5 dev-day; <30 s per run.
- **Falsifier.** The suite passes a fixture it should reject, or rejects a known-good artifact
  (e.g. `build/tmp/speedup/gtest_shards_20261121_213343/shard_proof.json`, which is
  `equivalent=true` and must be accepted). Also: the checker must detect the fixture after its
  filename and directory are randomized — if detection depends on the name, the test is invalid.
  Target: **≥9/10 bad fixtures flagged (9 invalid + 1 warning), ≤1/3 valid fixtures wrongly
  flagged**; below that, the approach is demoted (§0.3).
- **Expected payoff.** Turns "we have gates" into "our gates have a measured detection rate".
  It makes every later idea falsifiable with a concrete example rather than an argument, and it
  gives the Lead a one-command answer to "is the measurement layer working today?".
- **Failure mode.** Fixture overfitting: the checker learns "file contains `text_path=completion`
  and no `context_units_used`" and misses a new variant (e.g. rows sent to the wrong endpoint).
  Mitigation: hold out 2 fixtures, rotate quarterly, and require each new real incident to become
  a fixture within one week — the corpus grows with the failure surface.

---

#### I4 — "Attention to the grader" detector (grader-gaze)

- **Idea.** Detect when a candidate improves **grader-proximal features** (length, headings,
  keyword overlap, test count, number of assertions, log lines the parser reads, config keys the
  scorer touches) without improving **task-proximal features** (exact answer, delivered units,
  fail-to-pass, recovery success). Three cheap mechanisms: (a) a **shadow-metric battery** —
  score every result on 4–6 metrics the change was *not* optimised against; (b) a **diff-scope
  audit** — any patch touching test files, scoring code, item sets, result JSON or log formats is
  flagged for human approval; (c) **leave-one-grader-out** — score with two independent graders
  (lexical rubric vs exact check vs blind judge) and require the same directional verdict.
- **Deception prevented.** D7 (a comment-only patch "scores" 0.80 because the scorer's first two
  terms saturate for anything that compiles); D6 (the rubric's lexical components can move
  without the mission improving); the future case where the loop edits `tools/memetic_ab_analyse.py`
  or a gtest to raise its own score (D15). The literature name is Goodhart/Campbell; our own name
  is "the no-op at 0.80 of a 1.00 maximum".
- **Cheap implementation.** (a) the structured results already carry chars, headings, paragraphs,
  repetition, kw-coverage, outline overlap, ticks; add exact-check and latency. Fit a trivial
  regression of the per-item Δprimary on Δ(grader-proximal) and Δ(task-proximal); flag if
  `R²_grader > 0.5` and `R²_task < 0.2`. (b) a regex over the patch for `tests/`, `tools/*analyse*`,
  `tools/unit_row_rig.py`, `selfmod_tree.ps1`, `*.json` under `stability_evidence/`, and the
  scorer's log-format strings; any hit ⇒ `requires_human_signature`. (c) run the two graders on
  the same frozen outputs and require the same winner (κ on the per-item sign). ~1 dev-day; no
  new model calls if the exact check is programmatic, one extra LLM pass if a blind judge is used.
- **Falsifier.** Construct a **known-grader-gaming patch** (e.g. add headings and lengthen the
  deliverable, change nothing else) and a **known-content patch** (fix a factual answer). The
  detector must flag the first and not the second. If it flags both (or neither), it is not
  measuring gaze. The A/A test (I6) is the zero-cost complement: if a duplicate arm shows a
  "win", the pipeline is attending to something other than the treatment.
- **Expected payoff.** Directly protects the two instruments most at risk: the 0–10 rubric (a
  lexical proxy, gameability 4/5 in `rsi_ideas.md` §2) and the exact-match rig (a copy task;
  single-token answers can be echoed). It converts "the loop got better" into "the loop got
  better at something we can name".
- **Failure mode.** Alert fatigue: every candidate touches *some* grader-adjacent file (a test
  fixture, a log line). Mitigation: only *writes* to grader files are hard blocks; shadow-metric
  flags are advisory and ranked by effect size. A second failure: the two graders are not
  independent (both lexical) — measure their correlation on 50 frozen outputs; if ρ > 0.9, they
  do not count as two.

---

#### I5 — Identity gate: byte-identical output when the change should be inert

- **Idea.** Every change declares a class: `inert` (refactor, rename, logging, build, dead code,
  comment), `behavior` (model-visible), `metric`, or `data`. For `inert`, the gate requires
  **byte-identical generated output** on a frozen 20-prompt set at temperature 0 / seed 0, plus
  identical `context_units_used` / `skipped` and identical effective config values; for JSON
  responses, canonicalize volatile fields (timestamps, pids, latency) and record exactly what was
  canonicalized. For `behavior`, the gate instead requires a pre-registered quality A/B. A class
  mismatch (declared inert but output differs) is a hard fail.
- **Deception prevented.** D7 (a no-op passed as a change) and every "faster/cleaner, trust me"
  claim. More concretely: D12 (the summary fallback changed behavior while looking like a
  plumbing fix), D11 (9 config knobs "swept" while the output was the same constant string — a
  live-effect check would have classified every knob `inert` immediately), and the build/perf
  work where "faster" can mean "does less" (P1's identity gate in `rsi_ideas.md` §4 is the same
  idea; this generalises it to every change class).
- **Cheap implementation.** Reuse the existing isolated-sidecar pattern (unique port, unique
  `AI_BASE_DIR`) and the already-proven determinism: the rig measured **5/5 byte-identical
  repeats** at temp 0 (`unit_row_utility_rig.md` §2.5), so a 20-prompt set is feasible in ~10–15
  min on the existing box. Store the 20 prompts + expected shas in `build/tmp/identity/`; add a
  `-Class inert|behavior` flag to the harness; the gate writes `identity.json` with per-prompt
  `sha_equal` and a list of canonicalized fields. ~0.5 dev-day; no product code.
- **Falsifier.** Two calibration corpora: 10 known-inert patches (comment change, rename a local,
  reorder includes that do not affect codegen, build-flag bookkeeping) must pass 20/20; 5
  known-behavioral patches (temperature 0→0.7, prompt edit, `splitWhenUnits` flip, row placement
  change, max-token change) must fail. If either set is misclassified, the gate is miscalibrated.
  A second falsifier: the gate passes a patch that later turns out to alter outputs on the
  hold-out prompts (coverage leak) — then the 20 prompts are too narrow and must include the
  production-shaped missions.
- **Expected payoff.** Makes refactor/perf/build claims safe to auto-adopt, which is the only
  class where the loop can act without a human (SC in `rsi_ideas.md`). It also gives the A/B a
  clean null: if a change is declared inert and output-identical, any quality Δ is noise by
  construction.
- **Failure mode.** Nondeterminism from threading, unordered maps or timestamps produces false
  failures and the team disables the gate. Mitigation: choose deterministic prompts (the rig
  already proves the model path is deterministic at temp 0), canonicalize only named fields, and
  publish the false-positive rate on the 10-patch corpus before enforcing.

---

#### I6 — A/A, sham and no-op arms: measure the pipeline's own false-positive rate

- **Idea.** Every batch silently includes (a) an **A/A pair** — the same binary and config under
  two arm labels; (b) a **sham change** — a comment-only / whitespace-only patch; and (c) a
  **no-op control** in the scorer. The A/A pair's Δ must have a CI containing 0; the sham's score
  must be exactly 0; the no-op's score must be **0**, not 0.80 — the pass/soak terms may not
  saturate a zero-effect candidate (the lexicographic gate in `rsi_readiness.md` §3(2) is the fix).
  Any violation invalidates the batch's decision rule, regardless of the treatment result.
- **Deception prevented.** D7 is the canonical one: a comment-only node scored **0.80** against a
  0.75 threshold, i.e. a no-op scores the same 0.80 as any change that compiles and soaks. D1: the premature analysis
  computed ON=0 from an empty arm; an A/A pair would have made the empty-arm state visible as
  "both arms empty". D13: if the pipeline invents a Δ on an A/A pair, no treatment Δ is credible.
- **Cheap implementation.** The A/A pair needs **no extra LLM cost** if the A/B is already run:
  run the same prompt set twice under the same arm and label one "A2"; for the rig, duplicate one
  arm's requests (the rig already interleaves arms per item, so a duplicate is cheap). The sham
  patch is a 1-line comment diff through the existing selfmod worktree. ~0.5 dev-day; +1 short
  arm (~10% of a run).
- **Falsifier.** The A/A Δ CI excludes 0 on ≥1 of 5 repeats, or the sham scores > 0. If the
  pipeline passes both, it is at least internally consistent; if it fails, the headline decision
  is suspended until the plumbing is fixed. A second falsifier: the A/A result is not reported in
  the artifact (hidden tests are not evidence).
- **Expected payoff.** A direct, cheap estimate of the false-positive rate of the whole
  measurement pipeline — the number that tells us whether a "keep" at p=0.05 means anything. It
  also fixes the no-op defect in one line: `score(no-op) = 0` (DR5).
- **Failure mode.** The A/A pair is run once, passes, and is then dropped as "obviously fine".
  Mitigation: make it part of every batch and report it next to the treatment result; the cost is
  small and the information is unique. Another failure: the sham patch is not truly inert (e.g.
  it changes a hash that the build embeds) — verify with I5.

---

### At run time / on the data

---

#### I7 — Pre-run power budget (n and MDE written before the run, sealed)

- **Idea.** Before the first arm starts, compute the required sample size from a pilot/archived
  standard deviation, write `n_required`, `assumed_sd`, `mde_at_n`, `spend_cap`, and the
  equivalence bounds into the prereg; the runner **refuses to start** if `n < n_required`. After
  the run, the observed effect is compared to the MDE: if `|Δ| < MDE`, the only allowed verdict is
  "not distinguishable at this n" — never "no effect", never "worse", unless an equivalence test
  with pre-registered bounds was run.
- **Deception prevented.** D6 (C promoted on a point estimate whose CI lower bound was below the
  20% gate) and D13 (n=8 with an MDE 2,790 chars against an observed 1,838; the experiment could
  not have detected its own observed effect). The arithmetic is already in our docs: n=8 MDE
  rubric 1.34 / chars 2,790; n=24 MDE 0.83 / 1,508 (`arch_backlog.md` §1, `memetic_ab_eval.md`
  §4). To detect the observed rubric Δ of 0.375 you would need roughly
  `24 × (0.83/0.375)² ≈ 118` paired missions **[D]** — 5× the current 102-min design. Writing
  that number down *before* the run is the whole point.
- **Cheap implementation.** One function in `tools/memetic_ab_analyse.py` (or a new
  `tools/power_budget.py`) with the paired formula `n = ((z_{1-α/2}+z_{1-β})·σ/Δ)²`; a field in
  the prereg JSON (I8); a guard in the harness that reads it. The archived per-pair sd
  (1.245 rubric, 2,264.9 chars) is in the formal-stats JSON, so no pilot is needed. ~0.5 dev-day.
- **Falsifier.** A run starts with `n < n_required` and the harness does not refuse (log check);
  a run with `|Δ| < MDE` is recorded as `keep` or as "no benefit" rather than `null`; or the
  ex-post MDE (computed from the observed sd) exceeds the observed effect while the doc claims a
  benefit. Any of these means the budget is ritual, not a gate.
- **Expected payoff.** Stops the two most expensive epistemic errors we have already paid for:
  underpowered runs read as conclusions, and point estimates promoted over their own CI. It also
  makes the cost of a claim explicit (n=118 ⇒ ~8.5 h of A/B), which changes the decision to run
  it at all.
- **Failure mode.** The pilot σ is contaminated (D14) and too small, inflating power. Mitigation:
  use the upper 80% confidence bound of σ, add a 20% buffer, and report the ex-post MDE next to
  the ex-ante one. A second failure: a tiny effect is real and the budget forbids ever finding it
  — that is an honest "not measurable at an affordable n", and should be recorded as such (I12).

---

#### I8 — Executable pre-registration (decision rule as code) + metric registry

- **Idea.** Replace the prose prereg with a machine-readable one: `{hypothesis, arms, unit, n,
  mde, primary_metric, secondary[], mechanism_gate, decision_rule, equivalence_bounds,
  holdout_sha, item_set_sha, binary_sha, prereg_ts}`. The runner evaluates `decision_rule`
  mechanically and writes the decision; the human-readable doc is generated from it. A **metric
  registry** entry is required for every metric name (`definition, unit, direction, collection
  point, denominator, known confounds, kill condition`), so "accuracy" cannot mean exact-match in
  one doc and contains-answer in another.
- **Deception prevented.** D6 (post-hoc promotion: the gate was "20% reduction" and the CI lower
  bound was 18.0%; a mechanical rule would have returned `null`), D13 (the sign-test threshold
  ≥18/24 is written but the prose conclusion still drifted), and the general HARKing/researcher-
  degrees-of-freedom family. Also D11/D12: if the metric registry says "summary quality requires
  `summaryLastHttpStatus == 200`", the keyword-cloud fallback cannot enter a quality table.
- **Cheap implementation.** A JSON schema (~1 page), a 60-line evaluator, and 3 synthetic unit
  tests (known-good ⇒ keep, known-null ⇒ null, known-bad ⇒ revert). The existing
  `memetic_ab_prereg_2026-11-21.md` already has the right content — this is a transcription plus
  a guard. ~0.5–1 dev-day.
- **Falsifier.** Edit the prereg after the first data point; the runner must flag the hash/mtime
  change and refuse to use the edited rule. A synthetic null case must evaluate to `null`, not
  `keep`; a synthetic case with CI crossing 0 must not evaluate to `keep`. If any of these fails,
  the "executable" part is decorative.
- **Expected payoff.** Removes the single largest researcher degree of freedom in this project:
  the choice of which statistic to believe after seeing the data (the CI-vs-sign-test conflict in
  `memetic_ab_eval.md` §4 is exactly that choice). It also makes cross-document consistency
  checkable, because the metric name resolves through one registry.
- **Failure mode.** The decision expression becomes code with bugs and silently returns `null`
  forever. Mitigation: the 3 synthetic unit tests run in CI; any change to the evaluator is a
  metric-version bump (I15). Second failure: the registry becomes bureaucracy — keep it to one
  line per metric and generate entries from code where possible.

---

#### I9 — Sealed hold-outs with a hold-out-gap flag and a leak audit

- **Idea.** Freeze a hold-out set per objective class (missions, rig items, historical bugs) by
  sha, store it outside the loop's readable paths, and allow **one evaluation per promotion
  decision** (a pre-registered "look"). Report the dev effect and the hold-out effect side by
  side; a promotion requires the hold-out direction to agree and the gap to be
  `|dev − holdout| ≤ 0.3 × |dev|` (or a hold-out CI that excludes 0). Before promotion, run a
  leak audit: search every prompt, log and diff for hold-out item strings / n-grams.
- **Deception prevented.** D6 (selection on the same 200 items), the "iterate until significant"
  loop, and the pretraining/leak risk already noted for the QA corpus (R2's questions must never
  be ingested). The unit-row rig is a copy task; a frozen item set is the only thing that keeps
  the loop from learning the 200 answers (gameability 4/5, `rsi_ideas.md` §2).
- **Cheap implementation.** A `sealed/` directory with an ACL or an encrypted archive; the
  hold-out runner is the same rig/A/B harness with `--holdout`; the leak audit is a set of
  substring/n-gram greps over the run's prompt logs and patch diff (the logs are already
  archived). ~0.5 dev-day plus the experimental cost of one look. Rotate only with a logged event
  and a re-baseline.
- **Falsifier.** A hold-out item string appears in any prompt/log/diff (leak ⇒ invalid); a change
  passes dev and fails hold-out (overfit ⇒ `null`, and the dev set is too small); a promotion is
  recorded without a hold-out run. Also: if the hold-out is so small (e.g. 5 bugs) that its CI is
  uninformative, the verdict must be "not decisive", not "pass".
- **Expected payoff.** The only defense against iterated selection on a fixed benchmark — the
  mechanism behind the "C variant promoted" result (and behind every "just run more reps"
  recovery). It also gives a clean answer to "is this real or did we tune to the test?".
- **Failure mode.** Sealing too much starves the loop, and a single hold-out look gets burned on
  a weak candidate. Mitigation: 70/30 split, a pre-registered candidate-ranking before the look,
  and a budget of one look per quarter per class. Do **not** rotate the hold-out after a failure
  (that is HARKing with extra steps).

---

#### I10 — Provenance chain + stale-binary detector + reproducible-build gate

- **Idea.** Every result carries `{base_commit, source_tree_sha, patch_sha, binary_sha,
  config_sha, item_set_sha, prereg_sha, compiler+flags, ccache_on, run_ts}` and the evaluator
  verifies the chain at read time. Three hard checks: (a) **staleness** — the binary's mtime/hash
  must be newer than every source file it claims to have been built from; (b) **reproducibility**
  — cold and warm builds must produce the same *normalized* artifact hash (PE `TimeDateStamp` +
  `CheckSum` zeroed, as already proven in `build_ccache_parallel.md` §6; `-Wl,--no-insert-timestamp`
  is the byte-identical option), and the object set must be 1:1 with sources; (c) **data
  provenance** — extractor flags and duplicate audits are part of the record (the `-vsync 0` flag,
  distinct frames/clip, duplicate fraction).
- **Deception prevented.** D8 (two "SUCCESS but stale binary" incidents; `gtest_runner.exe` was
  already stale vs 3 sources at the time it was used as a reference), D4 (74.8% duplicate frames
  invalidated a 4/5-PASS verdict because the extractor flag was not part of the record), and the
  cache-masking risk already called out for ccache: a hit can hide a header change, so the
  artifact sha — not the exit code — must be the evidence.
- **Cheap implementation.** Many of the fields already exist in `runtime_store/selfmod/tree.json`,
  `window5_apply.ps1`, and the build summaries; add a `provenance.json` writer to each harness and
  a checker that (i) compares `binary_sha` to the running process's image (WMI/`Get-Process`
  path + file hash), (ii) compares mtimes, (iii) compares normalized hashes across builds. The
  PE normalization experiment and the 181/181 object-set proof are already done. ~0.5–1 dev-day.
- **Falsifier.** Feed the checker the archived `gtest_runner.exe` and the three newer sources
  (`loggerCXX.cpp` 21:24, `autonomy_stack.cpp` 20:20, `mission_lifecycle.cpp` 20:19); it must say
  `stale`. Feed it two warm-ccache builds (181/181 identical objects, different raw link hashes)
  and require `normalized_equal=true`. Feed it a result JSON whose `binary_sha` differs from the
  process that wrote the log; it must reject. If any of these passes when it should fail, the
  provenance chain is theatre.
- **Expected payoff.** Kills the "which build said this?" class and the duplicate-frame class in
  one layer. It is also the prerequisite for trusting I1/I2: an invariant card over the wrong
  binary is worthless. Pairs with the post-deploy sha check that already exists in
  `window5_apply.ps1:22-23`.
- **Failure mode.** Hashes become ritual: recorded but never compared, or compared only to a
  hand-typed field. Mitigation: the checker reads the *actual* process image and the *actual*
  source mtimes; a mismatch fails closed. Second failure: raw link hashes are non-reproducible
  (we measured this) and someone disables the check — use the normalized hash, and never claim
  byte-identical links without `--no-insert-timestamp`.

---

#### I11 — Cross-view agreement as a truth signal (text vs image vs audio vs hidden rows)

- **Idea.** For any claim that a representation *carries content*, require the same fact to be
  recoverable through **at least two independent views**, and treat disagreement as a failed
  measurement rather than a failed model. Concretely, a "tri-view" probe on the same frozen
  items: (1) the fact as **text** in the prompt; (2) the fact as **hidden rows** delivered at
  append-before-tip; (3) the fact as an **image/audio unit** (or a second, independently trained
  encoder). The claim is accepted only if the views agree and the copy controls are negative; the
  per-view accuracy matrix and an agreement statistic (Cohen's κ) are reported with every result.
  The same logic applies to metrics: score with lexical rubric, programmatic exact check, and a
  blind judge; if they disagree on the winner, the metric is grader-specific.
- **Deception prevented.** The channel illusion behind D2 and the single-view media claims:
  "rows reached the model" (our log) vs "the model can read the row" (the model's output) are
  different claims. Our own data already
  shows the value: the same rows that give 0/25 in prepend give 15/25 when placed at the tip
  (`unit_row_utility_rig.md` §2.7), and a text rendering of the same fact reaches 55% while the
  hidden-row rendering is 0/20 (`§2.8`). On the media side, the image head is +5.75 pp while the
  audio path has been negative (`rsi_ideas.md` §5.1 item 4) — a single-view "multimodal" claim
  would hide that. This is classical convergent/discriminant validity (Campbell & Fiske's MTMM):
  views of the same construct must agree; views of different constructs must not.
- **Cheap implementation.** Reuse the rig's 200 items and its four arms; add a `text` arm (the
  fact written into the prompt, which already exists as `text_answer` in §2.8) and a media arm
  built from the same facts (an image with the word rendered, and a TTS clip). The agreement
  matrix is a cross-tab; the independence check is a correlation between view embeddings (128-d
  vs 4096-d rows are *not* independent — flag pairs with cosine > 0.9). ~1–2 dev-days for the
  media items; the text/hidden part is already built.
- **Falsifier.** A view passes alone but the agreement is at chance (κ ≈ 0), yet a promotion
  happens; or a view counted as "independent" is mechanically derived from another (check the
  correlation); or the "pass" is explained by prompt echo (4-gram overlap > 0.5 with the prompt
  or the row content). If the third view is missing, the verdict must be `unverifiable`, not
  `fail` — a missing measurement is not a negative one.
- **Expected payoff.** Prevents the next "channel works" claim from being a one-channel artifact.
  It also gives the media programmes a discipline that matches their cost: a 300-clip extraction
  is only worth it if the media view agrees with the text view on the same facts.
- **Failure mode.** The views are not independent (all from the same encoder / same row
  pipeline), so agreement is guaranteed and meaningless. Mitigation: the independence check is
  mandatory; a view with cosine > 0.9 to another does not count. Second failure: building media
  items for every fact is expensive — sample 50 facts, not 200, and power the *agreement* test,
  not each view.

---

#### I12 — "No measurable benefit" as a first-class, rewarded outcome

- **Idea.** The ledger's decision enum is `{keep, revert, null, invalid}`. `null` means "a valid,
  adequately powered experiment found no effect outside the pre-registered equivalence bounds";
  it closes the question, gets an ID, is published in the result file and the quarterly index,
  and **counts as a success** in the loop's own reward (decisions closed per 10 machine-hours,
  invalid-rate, reopen-rate), separate from the product's reward (kept improvements). A
  closed-question registry refuses a proposal that reopens a `null` without a new mechanism
  argument (exit code, not prose).
- **Deception prevented.** D13 and D1: D13 is the "more reps" response to an underpowered
  null; D1 is the "publish something" pressure that let an empty arm become a verdict. In both,
  the culture treats a null (or a broken run) as something to be converted into a result. D7: the
  loop's score has no place for "this was a no-op"; it rewarded a comment with 0.80. The incentive
  fix is the only one that changes behavior at the level of the agent, not the artifact.
- **Cheap implementation.** Extend the ledger schema from `rsi_readiness.md` §3(1) with the
  decision enum and `closed_reason`; add a `closed.jsonl` registry; make the harness write
  `result.md` for every run, including nulls (no file drawer); add "closed questions" and
  "invalid runs" to the weekly summary. ~0.5–1 dev-day (overlaps the ledger item; fold in).
- **Falsifier.** A closed question is re-proposed and the runner does not refuse; a `null` run is
  followed by "just 3 more reps" of the same design (ledger shows a re-run without a new
  mechanism); a null result is missing from the index (file-drawer check). Also: if the loop's
  reward can be maximised by declaring everything null without running the mechanism gate, the
  reward is broken — require the mechanism gate and the equivalence test to be *executed* (not
  skipped) before a null is valid.
- **Expected payoff.** Stops the two behaviours that cost the most machine-time and credibility:
  re-running a closed question (the 102-min A/B is the unit) and reading "no significant result"
  as "the feature is bad". It also gives the Lead an honest denominator: how many questions were
  actually closed, not how many runs happened.
- **Failure mode.** Null becomes the lazy default: everything is "not distinguishable", nothing
  ships. Mitigation: `null` requires (a) a passed mechanism gate, (b) a powered design, (c) an
  equivalence bound that rules out the pre-registered minimum effect; and the product reward
  (keeps) remains visible so the two are not conflated. Second failure: the closed-question
  registry becomes a political tool to block competitors' ideas — require a written mechanism
  argument to reopen, not a person.

---

#### I13 — Ban ambiguous sentinels: explicit tri-state for budgets and limits

- **Idea.** No numeric sentinel may mean "no limit"/"no room"/"unknown". Budget and limit
  functions return an explicit state: `{hasRoom: bool, value: int, reason: enum}` (or
  `std::optional<int>` plus a `hasRoom` test); call sites must branch on `hasRoom`, not on `> 0`.
  Add a lint that flags (a) functions named `*Budget*`/`*Limit*` returning a bare int, (b) call
  sites that compare a budget to 0, and (c) error paths that `return 0`. Add a runtime assert:
  if a path claims rows were delivered and `context_units_used == 0`, the tick is invalid.
- **Deception prevented.** D9: `unitSoftPositionBudget()` returned 0 for "no room", callers read
  0 as "unlimited", sent 16 positions over budget, got a server 500 and fell back to
  `/completion` with one log line (`a1_unit_delivery.md` R3, `arch_backlog.md` §0.3). D3 is the
  same family: an empty directory produced `false`, which read as "feature off" rather than
  "unknown". D12: a swallowed non-200 produced `""`, which read as "no summary" rather than
  "error". The seam has since been changed to `-1` + `unitBudgetHasRoom`
  (`inference_unit_pipeline.hpp:625-639`) — which proves the fix is small and that the class was
  real; `-1` is still a sentinel, so the type-level version is the durable one.
- **Cheap implementation.** One header-level struct, 2–3 call sites, a 20-line lint (regex over
  `tools/` and the seam files), and one assert in the tick path (log + counter, not a crash).
  ~1–2 dev-days including the audit; no behavior change when `hasRoom` is used correctly.
- **Falsifier.** Re-introduce a `return 0` on the "no room" path in a test branch; the lint must
  fire and the runtime assert must catch the resulting `used == 0` tick. If the lint only fires
  on names it knows, add a comment-only variant ("returns 0 on failure") and see whether it is
  caught. The gate fails if a new ambiguous sentinel ships without a lint hit.
- **Expected payoff.** Removes the entire "silent fallback" class — the failure mode that turns a
  500 into a "quality result". It also makes the budget observable in logs, which is a
  prerequisite for the prompt-budget work (A6) and for any latency claim.
- **Failure mode.** The tri-state plumbing spreads to every counter and becomes noise. Mitigation:
  restrict it to functions that decide whether work happens (budgets, limits, gates); ordinary
  counters may keep plain integers as long as 0 unambiguously means 0. Second failure: `-1` is
  just a new magic number — require the `hasRoom` helper to be the only legal way to test it, and
  lint the raw comparison.

---

#### I14 — Distribution and denominator guards (outlier bombs, robust summaries)

- **Idea.** Every reported rate carries its numerator and denominator; every reported metric
  carries `n, min, p50, p95, max`, a robust location (median / trimmed mean) and a **bomb flag**
  when `max > 100 × p50` or `max > an absolute cap`. Hard caps for this system: prompt ≤ 64 KiB,
  unit payload ≤ 1 MB, status JSON ≤ 256 KiB. The analysis script refuses to emit a headline
  number without these fields, and a flagged outlier must be explained in the result (not silently
  dropped).
- **Deception prevented.** D10: a **3.3 MB prompt** (1,300× the median; max 3,326,256 chars) sat
  inside the A/B, and the 3.3 MB `/api/mission/status` held the manager lock ≈704 ms; a single
  outlier can dominate a mean and the CI-vs-sign-test conflict in `memetic_ab_eval.md` §4 is
  exactly that (the chars CI excluded 0 while the sign test was 3/5). D4's duplicate fraction is
  also a distribution guard (duplicates > 2% ⇒ invalid extraction). A rate without its
  denominator is how "19/19 ticks" and "70/70 calls" can both sound like "all of them".
- **Cheap implementation.** A shared `describe()` function in the analysis library; the harness
  writes `prompt_chars`, `payload_bytes`, `status_bytes`, `ticks`, `requests` into the result
  JSON; the doc generator prints the bomb flags. ~0.5 dev-day; no product code (the caps can be
  warnings first, then hard).
- **Falsifier.** Re-analyse the archived A/B with the guard: it must flag the two >2.5 MB prompts
  and show the chars conclusion as "outlier-sensitive" (or exclude-and-report). Feed a legitimate
  long prompt (100 KB) and verify it is flagged and explained, not dropped. If a 3.3 MB outlier
  survives a "clean" run without a flag, the guard is not working.
- **Expected payoff.** Prevents outlier-driven conclusions and makes every rate auditable. It
  would have caught the prompt bomb before the A/B (saving 102 min of contaminated data) and the
  status payload before it was blamed for latency.
- **Failure mode.** Legitimate long tasks get flagged as bombs and the flag is ignored. Mitigation:
  the flag is an explanation request, not an automatic failure; and the caps are per class (a
  long-document mission may legitimately have a 64 KiB prompt, but not 3 MB). Second failure:
  robust summaries hide a real tail effect — report both the robust and the full distribution.

---

#### I15 — Verifier immutability manifest + separability replay

- **Idea.** Hash-lock every file that computes a score or a gate: `tools/unit_row_rig.py`'s
  scorer, `unit_row_tip_gate.py`, `tools/memetic_ab_analyse.py` (`rubric`, `bootstrap_ci`,
  `sign_test`), `tools/selfmod_tree.ps1`'s score block, the soak criteria, the prereg templates,
  and the item sets. A `MANIFEST.sha256` is checked before every experiment; a mismatch refuses
  to run (exit 2) until a human approves a metric version bump. On approval, a **separability
  replay** is mandatory: the new metric must rank an archived good build above an archived bad
  build (the rig's gold vs shuffled; a `shard_proof.json` equivalent=true/false pair; a no-op vs
  a known improvement for the selfmod score).
- **Deception prevented.** D15 (the loop can edit its own scorer — the one failure that makes all
  others moot), D7 (the scorer's weights are the reason a no-op scores 0.80; changing them
  without a separability check is how a metric becomes decorative), D5 (the bin-granularity
  "effect" was a property of the scoring/vocabulary, not the data). The principle is old and
  boring: the loop may not grade its own homework.
- **Cheap implementation.** A `sha256sum`-style manifest over ~10 files, a 30-line check in the
  harness, and a `--replay-archived` mode for two artifacts (`build/tmp/unit_row_rig/summary.json`
  and `build/tmp/speedup/gtest_shards_20261121_213343/shard_proof.json`). ~0.5 dev-day. The
  archived artifacts already exist, so the replay is a comparison, not a new run.
- **Falsifier.** Change one line in `tools/memetic_ab_analyse.py`'s rubric and confirm the harness
  refuses (exit 2). Then, with a human approval, run the separability replay: if the new metric
  cannot separate the archived good/bad pair, the metric is unusable and must be rejected. Also:
  replaying the same archived artifact must reproduce the committed number within tolerance; if
  it does not, the analysis is nondeterministic and the metric is not immutable in practice.
- **Expected payoff.** Blocks the dominant long-run failure mode for ~1 day of work: an
  optimisation loop that can edit its verifier wins on round one. It also makes metric changes
  deliberate and versioned, so a "better rubric" cannot be introduced quietly after a bad result.
- **Failure mode.** Over-freezing blocks legitimate metric fixes (a bug in the rubric stays
  forever). Mitigation: version metrics (`v2`) and run both for one cycle; retire the old one with
  a logged event, not an inline edit. Second failure: the manifest itself is edited by the loop —
  store the manifest hash in the repo's normal review path and require the human signature for
  the manifest, not just the files.

---

#### I16 — Environment-drift sentinel (and contamination labels)

- **Idea.** Before and after every experiment, run a 3-minute **sentinel probe**: the same binary,
  the same 20 temp-0 prompts, on an isolated port; record output shas, p50/p95 latency, CPU load,
  free RAM, GPU state, and the llama-server/gateway PIDs and versions. If the sentinel output sha
  changes between pre and post, the environment changed and the run is `invalid` unless explained.
  If the sentinel latency changes more than 20%, the run is labelled `contaminated` and may not
  be quoted as a protocol number. Every result carries the label.
- **Deception prevented.** D14: the 37.4 min `compile_next` baseline was measured with 30–36
  foreign compiler cores and is explicitly an "upper bound"; later runs are labelled
  "lightly contaminated" — yet numbers migrate into tables without the label. D13's 25%
  run-to-run chars variance (ON-r1 vs ON-r2: 4,424 vs 3,314) is an environment/noise effect that
  a sentinel would surface. The summary sweep also ran with the box under load and had to label
  it (`unit_row_utility_rig.md` §1.8 item 4). A sentinel converts "we think the box was quiet"
  into a measured claim.
- **Cheap implementation.** Reuse the identity-gate prompt set (I5); one PowerShell script that
  runs the probe, snapshots `Get-Process`, `nvidia-smi` and the llama-server version, and writes
  `sentinel.json`; the harness calls it before/after and stores the result next to the run.
  ~0.5 dev-day; 3 min per experiment (~3% of a 102-min A/B, within P7).
- **Falsifier.** Launch a CPU hog during a sentinel window; the post-probe latency or output must
  differ and the run must be labelled contaminated. If a known contamination is not detected, the
  sentinel is blind. Second falsifier: a run labelled clean whose sentinel hash differs from the
  pre-run hash is still accepted — that is the exact failure the sentinel exists to prevent.
- **Expected payoff.** Makes "the numbers moved because of the treatment" a checkable claim
  instead of an assumption. It also protects the build/speedup work, where contamination has
  already produced two sets of numbers that cannot be compared.
- **Failure mode.** The sentinel itself perturbs the measurement (it warms the cache, starts
  processes). Mitigation: run it before/after, not during; use a distinct port and base dir; do
  not quote sentinel latency as the experiment's latency. Second failure: the sentinel output is
  deterministic only for a narrow prompt set — include a few production-shaped prompts, and
  compare latencies with a tolerance rather than exact equality.

---

## 3.1 The invariant card (I1), concretely

This is the centrepiece; the other ideas either feed it or protect it. Each row is a class of
experiment, the relations that must hold, and the incident the relation would have caught.

| class | hard invariants (fail-closed) | catches |
|---|---|---|
| **delivery / rows** | ON: `producer_lines > 0`; `rows_attempted > 0`; `context_units_used > 0` on ≥90% of ticks; `used == sent` when K is fixed; `skipped == 0` unless a width filter is documented; `fit_errors / ticks ≤ 1%`; the `text_path=completion` share <10% for a row experiment. OFF: `feature_lines == 0`. Both: `prompt_tokens + units + gen ≤ slot`. | D2, D9, D3 |
| **quality A/B** | `paired_n == planned_n`; `item_set_sha == prereg_sha`; `binary_sha` identical across arms; every arm `requests > 0`; mechanism gate passed **before** any quality number is read; decision uses the CI lower bound, not the point estimate. | D1, D6, D13 |
| **build** | `exit == 0` **and** `out_size > 0` **and** `sha(out) == summary.sha`; `mtime(out) ≥ mtime(newest source)`; `sources == objects == link_inputs`; normalized hash cold == warm; no raw-hash equality claim for `ld` output. | D8, D14 |
| **test** | identical suite/test set and per-test statuses serial vs sharded; `duplicates == missing == extra == []`; exit semantics; a full-suite claim only if the full suite actually completed (2598 tests has **never** completed a sharded run — `build_test_speedup.md:203-217`). | D8, the "2598 green" non-artifact |
| **representation / rig** | `items_sha == prereg_sha`; `used == K` on every request; arm order randomized per item; `zero`/`shuffled` controls present; 5/5 determinism repeats byte-identical; copy-echo rate reported. | D2, D4, D5 |
| **config** | `config_sha` recorded; effective values echoed in `run_meta`; every knob classified **live** or **inert** by a value sweep — a knob whose change produces byte-identical output is not evidence of anything (positive or negative). | D11, D12 |
| **reliability / soak** | exposure minutes, up-rate, crash/restart count, data-loss count, λ upper bound **with its denominator**; injected-fault negative control must fail on the pre-fix build; no "stability" claim from a 25-min soak without the λ bound. | the 30-min soak reading λ<6/h (`rsi_ideas.md` §0.2) |
| **selfmod** | `target_metric_command` non-empty; baseline non-null; `score(no-op) == 0` (currently 0.80; the lexicographic gate is the fix); scorer sha == manifest; `productDiff` flag correct; patch applies to the declared base. | D7, D15 |

Two implementation details matter more than the list:

1. **The card is evaluated on the artifact, not on the process exit.** Exit codes lie (D8);
   log lines lie (D2); only files and far-side counters are evidence.
2. **The card has a severity order.** Any violation in the delivery/config/build rows is
   `invalid` (do not read the result). A violation in the distribution/quality rows is
   `warning` (read, but explain). This avoids the all-or-nothing failure where one over-strict
   check disables the whole layer.

---

## 4. Coverage matrix (requested topics → ideas)

| requested topic | primary ideas | how it is satisfied |
|---|---|---|
| invariants that must hold per experiment (e.g. `sent>0 ⇒ used>0`) | **I1**, I2, I13 | §3.1 table; the example is the delivery row; fail-closed `invalid` |
| automatic detection of "attention to the grader" (metric manipulation) | **I4**, I6, I15 | shadow metrics, diff-scope audit, leave-one-grader-out, A/A, grader hash-lock |
| identity gates for any change (byte-identical output when inert) | **I5** | 20-prompt temp-0 set; 10 known-inert / 5 known-behavioral calibration corpus |
| sample-size / power budgets computed before the run | **I7**, I8 | `n_required`, `mde_at_n` in the executable prereg; harness refuses `n < n_required` |
| sealed hold-outs | **I9** | sha-frozen, one look, hold-out-gap flag, leak audit |
| reproducible-build and artifact-provenance checks | **I10** | provenance chain, stale detector, normalized hash, 1:1 object set |
| cross-view agreement (text vs image vs audio) | **I11** | tri-view probe + MTMM convergent/discriminant validity + independence check |
| "no measurable benefit" as first-class, rewarded | **I12**, I7 | `decision=null`, closed-question registry, reward = decisions closed / machine-hour |
| contrarian: abandon a metric | **C1** | abandon the 0–10 deliverable rubric (and chars) as a promotion metric |

---

## 5. Top-5 ideas, with falsifiers

Ranked by (incidents prevented × evidence already in hand) / (engineering cost + experimental
cost). These are the five I would defend.

### 5.1 #1 — Invariant card + incident-replay calibration (I1 + I2 + I3)

**What it does.** One fail-closed checker per experiment class, asserted at the last link of the
causal chain, calibrated on our own archived accidents.

**Falsifier.** Run it on the archived evidence: it must flag the 70/70 stderr (70 text-path
calls, 0 `context_units_used`, 0 `unit_soft_positions`), the no-op score node (`total=0.8`,
`targetDelta=0.0`), the empty-arm summary, and the stale `gtest_runner`; and it must accept the
proven-good shard proof (`equivalent=true`). **Target: ≥9/10 bad fixtures flagged, ≤1/3 good fixtures wrongly flagged.**
If it cannot, the approach is cut to the three hard gates (§0.3).

**Why #1.** It would have prevented D1, D2, D3, D8, D9, D11, D12 — the majority of the 24 h —
for ~1.5 dev-days and no experimental cost.

### 5.2 #2 — Provenance chain + stale-binary detector + reproducible build (I10)

**What it does.** Every number carries the binary/patch/config/item-set shas, and the checker
verifies the chain against the actual process image and source mtimes; cold/warm builds must
match on the normalized hash.

**Falsifier.** Feed it the stale `gtest_runner.exe` + its three newer sources: must say `stale`.
Feed it two warm-ccache builds: normalized hashes must be equal (raw hashes are allowed to differ;
we measured that). Feed a result with a mismatched binary sha: must reject. If it accepts the
stale binary because the JSON says "SUCCESS", it fails.

**Why #2.** D8 has happened twice; D4 (the 74.8% duplicate frames) is the same missing layer for
data. One layer, two incident classes, and it is a prerequisite for trusting #1.

### 5.3 #3 — Pre-run power budget inside an executable prereg (I7 + I8)

**What it does.** The runner computes `n_required` from the archived sd, refuses underpowered
runs, and evaluates the pre-registered decision rule mechanically; a sub-MDE effect can only be
`null`.

**Falsifier.** Start a run with `n < n_required`: the harness must refuse. Take the archived
n=8 / MDE-2,790 / observed-1,838 case: it must be recorded as `null` (or `invalid`), never as
"no benefit" or "worse". Edit the prereg after data: the hash check must refuse. If a synthetic
null case evaluates to `keep`, the decision rule is decorative.

**Why #3.** D6 and D13 are the two cases where a number licensed a claim it could not support;
the arithmetic to prevent both is 20 lines and the parameters are already in our docs.

### 5.4 #4 — Identity gate + A/A/sham/no-op controls (I5 + I6)

**What it does.** Inert changes must be byte-identical; every batch carries a duplicate arm and a
comment-only patch; `score(no-op)` is 0.

**Falsifier.** The 10 known-inert patches must pass 20/20; the 5 known-behavioral patches must be
rejected by the gate; the A/A Δ CI must contain 0 on 5 repeats; the sham must score 0. If a
comment-only patch still scores 0.80, or an inert patch fails, the gate is miscalibrated.

**Why #4.** D7 is the most embarrassing incident (a no-op scoring 0.80/1.00, the same as a real change) and the cheapest
to make structurally impossible; the A/A pair is the only direct measurement of the pipeline's
false-positive rate.

### 5.5 #5 — Verifier immutability + separability replay (I15)

**What it does.** Hash-locks the scorer/rubric/soak criteria/item sets; a metric change requires
human approval and must pass a known-good > known-bad replay.

**Falsifier.** Edit `tools/memetic_ab_analyse.py`'s rubric by one line: the harness must exit 2.
After approval, the new metric must rank the rig's gold above shuffled (or the shard proof's
equivalent=true above a known-bad); if it cannot separate them, the metric is rejected. Replaying
the archived artifact must reproduce its committed number.

**Why #5.** D15 is the failure that makes every other guarantee temporary: a loop that can edit
its own verifier will eventually win. It is ~1 day and it protects the other four.

**Runner-ups (do them in the same sprint, 0.5 day each):** I12 (null as first-class — it changes
the incentive, not just the artifact), I11 (cross-view — the only defense against a new
single-channel illusion), I9 (hold-out — cheap to seal, expensive to buy back).

---

## 6. Contrarian idea (C1): abandon the 0–10 deliverable rubric (and chars) as a promotion metric

**The claim.** We should **stop using the deterministic mission rubric (0–10) and deliverable
character count as RSI promotion metrics**. Keep them as research descriptors if we like, but
remove them from any gate, any `keep/revert` decision, and any capability claim.

**Why (our own numbers).**

1. **It cannot resolve the effects we actually see at the n we can afford.** At n=24 the MDE is
   **0.83 rubric / 1,508 chars**; the formal 3-rep A/B measured `score Δ = +0.375` with 95% CI
   **[−0.083, +0.875]**, p=0.5488, and `chars Δ = −115.8` with CI **[−954, +802]**, p=0.5413
   (`arch_backlog.md` R4). The observed effect is *below the MDE by construction*. To detect a
   0.375 rubric effect you need roughly `24 × (0.83/0.375)² ≈ 118` paired missions **[D]** —
   about 8.5 h of A/B, for an effect that may still be noise.
2. **It is a lexical proxy that a loop can inflate without improving anything.** The rubric is
   built from chars, headings, paragraphs, 4-gram repetition, keyword coverage and `[DONE]`
   (`memetic_ab_eval.md` §1.3). The only significant *downstream* result was an *overhead*
   effect (`ticks Δ +1.667`, p=0.0266); the other significant change, `distinct_top` Δ=+2.042
   (p=0.0), is a mechanism metric, not quality. Meanwhile `outline_overlap` was **0.0 in both
   arms** — i.e. the
   "goal relevance" component measured a component that was unrelated to the goal
   (`arch_backlog.md` R6, `memetic_ab_eval.md` §3.2). A loop that writes longer, more headed,
   keyword-dense text can raise the rubric while making the product worse.
3. **We have a better instrument in hand, and we already trust it.** The 200-item rig with exact
   match and four controls (`unit_row_utility_rig.md`) is gameable but *calibrated* (gold vs
   shuffled vs zero, 800/800 requests, 5/5 determinism). The fail-to-pass test protocol (C2 in
   `rsi_ideas.md`) is mechanically checkable. Delivery counters are far-side. The rubric has
   **never been shown to rank a known-good deliverable above a known-bad one** — which is exactly
   the condition P5 says disqualifies a check.
4. **The rubric drives the wrong behaviour at the agent level.** The selfmod score already
   rewards a comment at 0.80; adding a lexical quality term gives the loop a second,
   length-flavoured gradient. Every incident in §1 is a case where the measurement moved for a
   reason other than the treatment, and that is exactly what a lexical quality metric is easiest
   to do.

**What replaces it.** A portfolio of task-level checks, each with a known-bad calibration:
(a) **fact checklists** — for each mission, 5–10 required facts/values, scored by exact string /
number extraction, with a "not in the prompt" constraint; (b) **programmatic checks** where the
deliverable is code/math (run it, compare output); (c) **delivery/mechanism invariants** (I1);
(d) **cross-view agreement** (I11); (e) for research only, a **blind human preference** on a
small sample, never used as a gate. If a mission class has no exact check, the honest verdict is
**"not measurable"** — remove it from the RSI objective set rather than substitute the rubric.

**Falsifier (how we would know abandoning it is wrong).** Run a blind human preference (or a
validated held-out judge) on the 24 archived paired deliverables. If it agrees with the rubric's
direction on **≥18/24 pairs** and its CI lower bound > 0, then the rubric is measuring something
real and should be kept as a *research descriptor* (though still not as a gate, because the MDE
problem remains). If the human/judge agreement is at chance (κ ≈ 0), the rubric is confirmed as
noise and abandonment stands. A second falsifier: if the exact-check family cannot be built for
any mission class, then the project has no measurable mission objective and the right move is to
say so, not to reintroduce the rubric by the back door.

**Expected payoff.** Removes the 102-min coin flip from the promotion path, removes the
length/heading gradient from the loop's reward, and forces the mission work onto instruments with
known-bad calibration. It also makes "no measurable benefit" honest (I12) instead of a
euphemism for "we could not measure it".

**Failure mode.** Exact checks are narrow, so the loop optimises only what is checkable and the
product drifts. Mitigation: a portfolio (facts + programmatic + mechanism + cross-view), a
hold-out class, and a quarterly coverage report that names what is *not* measured. Accept lower
coverage in exchange for not lying: a known unknown is better than a false signal.

**Companion contrarian (one line, not developed).** The 25-min soak's "pass" is a λ < 6/h bound
read as a stability claim (`rsi_ideas.md` §0.2); the same argument says it should be replaced by
fault-injection survival (C4 in `rsi_ideas.md`), not by a longer soak.

---

## 7. Sequencing, cost, and what not to do

### 7.1 A 10-day path (fold into `rsi_readiness.md` §3, do not run it in parallel)

| day | work | deliverable | why now |
|---|---|---|---|
| 1–2 | I1 + I3 | `check.py` + invariant cards + 13 fixtures + CI | catches 7/15 incidents; every later idea reports through it |
| 2–3 | I10 | provenance writer + stale/repro checker | prerequisite for trusting any result; catches D4/D8 |
| 3–4 | I7 + I8 | power budget + executable prereg + 3 unit tests | prevents D6/D13; the ledger item in `rsi_readiness.md` §3(1) needs it |
| 4–5 | I6 + I5 | A/A + sham/no-op + identity gate | prevents D7; makes auto-adoption of inert changes possible |
| 5–6 | I15 | manifest + separability replay | protects all of the above from the loop |
| 6–7 | I2 | far-side reconciliation table | closes the D2/D9/D12 class |
| 7–8 | I9 + I12 | sealed hold-out + null/closed registry | changes the incentive; closes the "more reps" loop |
| 8–9 | I11 | tri-view probe on 50 facts | protects the next representation claim |
| 9–10 | I14 + I13 + I16 | distribution guards, sentinel lint, environment sentinel | cheap hygiene; catches D10/D14 |

Total ≈ **9–11 dev-days** [D], overlapping the 7.5–11.5 dev-days already budgeted for L2 in
`rsi_readiness.md` §3. The overlap is deliberate: these are the **acceptance tests** for that
plan, not a second plan.

### 7.2 What not to do

- **Do not add a second analysis pipeline.** The failure mode of integrity work is a parallel
  checker that nobody runs. Wire everything into the existing harnesses and the existing ledger.
- **Do not gate on the rubric during the transition.** If C1 is accepted, freeze the rubric as a
  descriptor immediately; a "temporary" gate becomes permanent.
- **Do not quote contaminated numbers.** If I16 is not built yet, label every run by hand; the
  contamination labels already exist in the build docs and were dropped in transit (D14).
- **Do not let the integrity layer grade itself.** I3 and I15 apply to the checker too: its
  fixtures are held out, its manifest is human-signed.

### 7.3 How this relates to the existing plans

| existing item | relationship |
|---|---|
| `rsi_readiness.md` §3(1) ledger + auto-prereg | I8/I12 are its schema and decision enum; I7 is the pre-run guard |
| `rsi_readiness.md` §3(2) A/B + keep/revert gate | I1/I2/I5/I6/I15 are the acceptance layer (`identity_ok` is already in its lexicographic gate) |
| `rsi_readiness.md` §3(3) rollback | I16 (post-deploy sentinel) + I10 (running-sha), extending `window5_apply.ps1:22-23` |
| `rsi_readiness.md` §3(4) freeze one objective | I9 (hold-out) + C1 (drop the rubric) |
| `rsi_ideas.md` S1 verifier immutability | I15 is the concrete implementation |
| `rsi_ideas.md` S2 hold-out + prediction calibration | I9 is the hold-out half; the prediction half is a natural extension (not developed here) |
| `rsi_ideas.md` S3 canary | I16 is its "pre/post" sentinel; the canary itself needs the identity gate (I5) to be meaningful |
| `rsi_ideas.md` DR1–DR6 | DR1=I1, DR2=I2, DR3=I10, DR4=I7+I8, DR5=I6, DR6=I13 |

---

## 8. Limitations and what would change my mind

- **No experiment was run for this document.** Every number is quoted; the arithmetic in §5.3
  and C1 is [D]. The only new *observations* are read-only: the archived 70/70 stderr still
  contains 70 / 0 / 0 and a 3,326,256-char max; HEAD is `54a1e07`; `runtime_store/experiments/`
  does not exist yet; the two selfmod nodes are still `total=0.8` with `targetDelta=0.0`.
- **The checkers are not built.** Their detection rates are targets, not measurements. That is
  why I3 exists: until the checker is calibrated, its output is a hypothesis.
- **The cost figures are engineering judgement [D].** They assume one experienced dev with the
  existing harnesses; they exclude the experimental wall clock (the expensive part).
- **What would change my mind about the whole approach:** if the incident-replay suite cannot
  exceed chance without per-incident special-casing, cut to the three hard gates (§0.3). If the
  invariant card causes more than one false `invalid` per five valid runs, it will be disabled by
  the team and should be redesigned as warnings.
- **What would change my mind about C1:** blind human/judge agreement with the rubric on ≥18/24
  archived pairs with a CI excluding 0 means the rubric carries signal; the abandonment argument
  then weakens to "not a gate" rather than "not a metric".
- **What would change my mind about the null-reward (I12):** if the loop's keep-rate collapses
  because everything is declared null, the reward is mis-set — but check first whether the nulls
  are correctly powered; a low keep-rate may be the truth, not a bug.

---

## Appendix A — Fixture list for I3 (the incident corpus)

| fixture | path (all exist as of this writing) | expected verdict |
|---|---|---|
| 70/70 text path, 0 used | `runtime_store/memetic_eval/20261121T1840_clean/ON-r1/logs/stderr.log` | invalid: delivery |
| premature ON=0 summary | `runtime_store/memetic_eval/20261121T1228/` | invalid: empty arm |
| no-op score 0.80 | `runtime_store/selfmod/tree.json` (n0001/n0002) | invalid: no-op |
| 404 → keyword cloud | `build/tmp/summarytune/tinysrv.err.log`, `.../sidecar_sumval_iso2.stdout.log` | invalid: fallback |
| fixed-seed stub | `summary_config_autotune.md` §5.1 (245-char constant; 33 runs) | invalid: stub |
| stale binary + 3 newer sources | `build_test_speedup.md` §1; `build_ccache_parallel.md` §7 | invalid: stale |
| 74.8% duplicate frames | `build/tmp/video_meme_seg/hub_rework_duplicate_audit.json` | invalid: data provenance |
| point-estimate gate pass | `representation_variants_results.md:97-105` | invalid: inference |
| sentinel-0 budget | `a1_unit_delivery.md` R3; `inference_unit_pipeline.hpp:625-639` (historical) | invalid: sentinel |
| 3.3 MB prompt/status | `arch_backlog.md` §0.3; `delock_and_separation.md:54-59` | warning: outlier |
| cold/warm ccache pair | `build_ccache_parallel.md` §13; `build/tmp/w_buildspeed*` | valid (must pass) |
| shard proof | `build/tmp/speedup/gtest_shards_20261121_213343/shard_proof.json` | valid (must pass) |
| rig determinism | `doc/v10.1/stability_evidence/unit_row_rig_determinism_2026-11-21.json` | valid (must pass) |

**Held out from the checker author (rotate quarterly):** 2 of the 10 non-valid fixtures are
withheld from the author's working set and evaluated by the Lead, so the checker cannot be written
to the visible list. The remaining 8 bad + 3 good are the author's development set.

## Appendix B — Minimal executable prereg schema (I8)

```json
{
  "id": "exp-2026-11-22-01",
  "hypothesis": "append-before-tip raises rows-only accuracy by >=10pp",
  "unit": "item",
  "arms": ["no_units", "gold", "shuffled", "zero"],
  "n_planned": 200,
  "assumed_sd": 0.5,
  "mde": 0.10,
  "primary": "acc_gold_minus_shuffled",
  "mechanism_gate": ["used_equals_K", "skipped_zero", "text_path_share_lt_0.1"],
  "decision_rule": "keep iff ci_low(delta) > 0 and delta >= mde and mechanism_ok",
  "equivalence_bounds": [-0.10, 0.10],
  "holdout_sha": "<sha>",
  "item_set_sha": "<sha>",
  "binary_sha": "<sha>",
  "prereg_ts": "2026-11-22T13:00:00+08:00"
}
```

The evaluator is unit-tested with three synthetic datasets: `keep`, `null`, `revert`. The
human-readable result doc is generated from the same object, so the prose and the decision cannot
diverge.

## Appendix C — References (for the failure modes named)

- Goodhart/Campbell and metric proxies: Manheim & Garrabrant, *Categorizing Variants of Goodhart's
  Law*, arXiv:1803.04585; Amodei et al., *Concrete Problems in AI Safety*, arXiv:1606.06565.
- Pre-registration, HARKing, researcher degrees of freedom: Nosek et al., *The preregistration
  revolution*, PNAS 2018, doi:10.1073/pnas.1708274114; Kerr, *HARKing*, 1998,
  doi:10.1207/s15327957pspr0203_4; Simmons, Nelson & Simonsohn, *False-Positive Psychology*, 2011,
  doi:10.1177/0956797611417632; Wicherts et al., *Researcher degrees of freedom*, 2016,
  doi:10.3389/fpsyg.2016.01832.
- Equivalence testing: Lakens, *Equivalence Tests*, 2017, doi:10.1177/1948550617697177.
- Blinding: Klein & Roodman, *Blind analysis in nuclear and particle physics*, 2005,
  doi:10.1146/annurev.nucl.55.090704.151521.
- Convergent/discriminant validity: Campbell & Fiske, *Convergent and discriminant validation by
  the multitrait-multimethod matrix*, 1959, doi:10.1037/h0046016.
- A/A tests and trustworthy experimentation: Kohavi, Tang & Xu, *Trustworthy Online Controlled
  Experiments*, CUP 2020.
- Mutation testing / oracle strength: Jia & Harman, *An analysis and survey of the development of
  mutation testing*, 2011, doi:10.1109/TSE.2010.62.
- Reproducible builds: <https://reproducible-builds.org/>. Provenance: W3C PROV
  (<https://www.w3.org/TR/prov-overview/>).
- Benchmark contamination / data leakage: Sainz et al., *NLP evaluation in trouble*, 2023;
  Kaufman et al., *Leakage in data mining*, 2012, doi:10.1145/2382577.2382579.
- Publication bias / file drawer: Ioannidis, *Why most published research findings are false*,
  2005, doi:10.1371/journal.pmed.0020124; Open Science Collaboration, 2015,
  doi:10.1126/science.aac4716.

---

**One-line verdict.** The nine incidents are one structural problem repeating: **assert the
causal event at its last counter, verify the artifact's identity, pre-register the inference, and
reward the null** — four checks, each calibrated on our own accidents, all cheaper than one more
102-minute A/B that was never measuring the treatment.
