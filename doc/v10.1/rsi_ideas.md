# RSI ideas for Phoenix (v10.1) — what would let it improve itself productively

Status: **doc-only, idea generation.** No build was run, no production process/config was
touched, no git action was taken, no source file was modified. Every number below is either
quoted from an existing v10.1 doc/evidence file (with the path) or explicitly flagged as an
estimate.

Date: 2026-11-22 (Asia/Shanghai). Author: thinking-partner agent.

Evidence classes used throughout:

- **[M]** measured in this repo, with a file reference (reproducible).
- **[D]** derived/estimated from our own measurements (arithmetic, cost model) — not measured.
- **[S]** speculative hypothesis, stated so it can be falsified.

Baseline documents: `STATE_2026-11-21_2155.md`, `arch_backlog.md`,
`append_before_tip_impl.md`, `unit_rows_signal_tracing.md`, `memetic_ab_eval.md`,
`lnn_fair_evaluation.md`, `hub_dominance_rework.md`, `paper_library.json` (182 entries),
plus the files this doc additionally leaned on: `self_modification_protocol.md`,
`selfmod_tree.md`, `branch_batched_selfmod.md`, `methods_backlog.md` §M4/M5,
`operating_rules.md`, `unit_row_utility_rig.md`, `a1_unit_delivery.md`, `io_training.md`,
`stability_protocol.md`, `build_test_speedup.md`.

---

## 0. Answer first

### 0.1 What "RSI" can mean here — a 5-rung ladder

The word "recursive" is doing the work, and it is an **economic** claim, not a capability
claim: an improvement is recursive only if it raises the rate of *future* improvements.
On that definition, five distinct rungs:

| rung | loop | verifier | who adopts | Phoenix status |
|---|---|---|---|---|
| **R0** | human proposes, human verifies | human | human | the last 3 weeks of v10.1 |
| **R1** | machine proposes **parameter/config** changes, machine verifies | frozen, machine-run | machine canary, human sign-off | **almost there** — `selfmod_tree.ps1` L1 path, `auto_tune_phoenix_params.py`, soak harness all exist |
| **R2** | machine proposes **code** patches (repair/test/refactor), machine verifies | frozen, machine-run | human merges | **harness exists, never had a real round** (only dry-run comment nodes, `selfmod_tree.md` §8) |
| **R3** | machine **strengthens the verifier itself** (new tests, new fault oracles, better metrics) | human-approved metric changes | human approves metric | **not built** — this is the only rung that compounds |
| **R4** | machine sets its own goals and changes architecture and metrics freely | none | machine | **not supported, not safe** — and our own incident list (§0.5) is why |

Verdict in one sentence: **yes to R1 and narrow R2 now, yes to R3 as the real target, no to
R4** — and the binding constraint is verification throughput and measurement honesty, not
proposal intelligence or FLOPs.

### 0.2 Why this verdict (three facts from our own evidence)

1. **The harness is real but the score has no dynamic range.** `selfmod_tree.md` §3 defines
   `score = 0.5·pass + 0.3·soak + 0.2·clamp(target)`; in the dry run a **comment-only,
   zero-effect node scored 0.80** (`selfmod_tree.md` §8), `minScore` is 0.75, and the maximum
   is 1.0. A no-op and a real improvement are separated by **0.2 points on a 1.0 scale**, and
   the first two terms saturate for almost any change that compiles. **[M]**
2. **The soak oracle cannot see reliability regressions.** A 30-min soak with zero crashes
   bounds the crash rate at **λ < 6/h** by the rule of three (`methods_backlog.md` §M5,
   citing Hanley 1983, <https://doi.org/10.1001/jama.1983.03330370053031>). Our own production
   ladder is S1 = 179 min / S2 = 719 min / S3 = 1799 min (`stability_protocol.md` §5), and the
   best production exposure on record is a single S3-class run (30.27 h, WER = 0, λ < 0.1/h —
   `STATE` commit `3ef7685`). So the loop's "pass" is a bound 60× weaker than the claim it will
   be read as.
3. **The expensive part is verification, not thinking.** Per candidate: sidecar build
   **20–25 min**, node gtest build **30–60 min**, targeted+wide tests 1–3 min, soak 25 min ⇒
   a W=3 round is **2.5–3 h serial** (`selfmod_tree.md` §7). The compiler phase alone is
   **2238.8 s** and the ccache hot hit is **0.15 s / 0.44 s** (143× / 223×) while parallel
   compile is still **unproven** (`build_test_speedup.md`, `STATE` §1). **[M]**
   The loop is IO-bound on build+soak, and any FLOPs we rent do not touch that.

### 0.3 GPU verdict (short; full triage in §6)

**Almost nothing we currently need is GPU-bound.** The one thing a rented GPU genuinely
changes is **dataset scale for media matrices** — which changes *n* and therefore *CI width*,
not model quality. Concretely:

- Rent for **1–3 days of extraction** (video T=32/64 with `-vsync 0`, LLaVA 4096 frame means,
  Qwen audio frames at ≥10× the current 30 wavs), because every representation verdict we
  currently hold is n-limited (held-out 60 clips; T=16; 30 wavs; 320 projector pairs).
- Do **not** rent for LNN step counts (a 3–5k re-test is ≈1–4 CPU-hours, §6 G3), for A4
  projector training (0.5 M parameters; data-bound, §6 G2), or for the 0.1B-sample encoder
  pretraining (no verified downstream consumer — heads are not wired, `io_training.md` §7).
- The A2 rig (the cheapest causal measurement device we have) already runs on CPU. A GPU
  version needs a **CUDA rebuild of the patched server** (1–2 days of engineering, §6 GC) and
  buys speed and sample size — not a new capability.

### 0.4 The metric that makes "recursive" testable: CPI

Define **CPI = (machine-minutes + 3 × human-minutes) / accepted improvements**, where
"accepted" means merged *and* survives a 72 h canary without rollback. RSI is then a falsifiable
statement: **CPI must fall across ≥4 consecutive rounds while acceptance rate does not fall.**

We cannot compute CPI today because **the harness has never completed a real round** (only
dry-run comment nodes). That is itself the first milestone — one real W=3 round, cost measured,
acceptance rate measured. Rough current-cost model **[D]**:

| component | now [M] | with ccache + 4-shard gtest (§C5) |
|---|---|---|
| expand + patch | ~3 s | ~3 s |
| sidecar build | 20–25 min | 5–10 min (68 TUs, one changed ⇒ cached rest) |
| node gtest build | 30–60 min | 30–60 min (cannot cache a new binary) |
| targeted + wide tests | 1–3 min | 1–3 min (4-shard: 20.6 s → 7.2 s at 2.85×) |
| soak | 25 min | 25 min |
| human review | ~20 min | ~20 min |
| **per candidate** | **~75-110 min machine + 20 min human** | **~60-95 min machine + 20 min human** |

If the acceptance rate is 1 in 3 (unknown — must be measured), CPI ≈ 300–400 weighted minutes
per accepted improvement today. **Cutting verification cost is the single most direct way to
raise the RSI rate**; that is why §3 C5 and §4 P1 are ranked where they are.

### 0.5 Nine recorded times this project's own measurement loop lied to itself

This is the most important input to the safety design, because an RSI loop will find and
exploit every one of these. All are ours.

| # | incident | what it produced | countermeasure it forces |
|---|---|---|---|
| 1 | analyzer ran while ON arm was still empty and **overwrote `summary.json` with ON = 0** (`memetic_ab_eval.md` §2.1) | a fake "ON failed" verdict | result files immutably scoped to completed arms |
| 2 | formal 3-rep A/B ON arm was **70/70 on `/completion`**: rows never sent, `context_units_used = 0` (`unit_rows_signal_tracing.md` §0) | "no quality benefit" that was never measured | mechanism gate **before** quality metric |
| 3 | empty directory read as `producer_active = false` (`memetic_ab_eval.md` §2.1) | a false negative | liveness evidence must be a positive counter |
| 4 | ffmpeg missing `-vsync 0` ⇒ **74.8% duplicate frames** (`hub_dominance_rework.md` §2.0) | a 4/5-PASS segmentation verdict, invalidated later | artifact provenance + duplicate audit gate |
| 5 | K=256 "−22.5% dominance" was **bin granularity**, not a representation effect (`hub_dominance_rework.md` §2.4–2.5) | a promoted variant | shared-vocabulary / norm-matched controls |
| 6 | representation variant C promoted on a **point estimate** whose bootstrap CI lower bound (18.0%) was below the 20% gate (`arch_backlog.md` R5) | a default flip that almost shipped | CI lower bound, pre-registration |
| 7 | **no-op scored 0.80** in the selfmod scorer; threshold 0.75 (`selfmod_tree.md` §8) | the loop cannot tell progress from a comment | no-op baseline must score 0 |
| 8 | "**SUCCESS but stale binary**" twice; parallel-compile baseline `exit=1, out_size=0` (`STATE` §6, `build_test_speedup.md`) | build claims without a product | verify artifact sha/mtime, not exit code |
| 9 | `unitSoftPositionBudget()` returned **0 for "no room"** and callers read 0 as "unlimited" ⇒ server 500 ⇒ **silent `/completion` fallback** (`a1_unit_delivery.md` R3) | a delivery arm that silently wasn't one | fail-loud sentinels; counter on the far side of the interface |

Plus one that is not a lie but a blind spot: **a 3.3 MB prompt** (1,300× the median) survived
into the A/B, and p95 prompt ≈ 2,838 tokens vs a **682-token slot** (`arch_backlog.md` §0.3).

**Six design rules distilled** (these are the requirements any RSI loop in §3–§7 must meet):

- **DR1** mechanism gate before quality metric (from #2, #7).
- **DR2** every metric must have a counter on the **far side** of an interface we do not
  control (vendor server `context_units_used`, WER event log, the compiler's artifact) —
  our own log asserting delivery is not evidence (from #2, #5, #9).
- **DR3** every number carries provenance (patch sha, binary sha, item-set sha, pre-reg
  timestamp); a result without provenance is not a result (from #4, #8).
- **DR4** pre-register, compute MDE first, gate on the **CI lower bound** (from #6, and the
  MDE table in `arch_backlog.md` §1).
- **DR5** the no-op must score 0 and the perfect result must score 1 in any selection function
  (from #7).
- **DR6** ambiguous sentinels are banned; "no room" must be a distinct state, not 0 (from #9).

---

## 1. Assets and baselines (what the loop may stand on)

### 1.1 Verification assets

| asset | value | ref |
|---|---|---|
| gtest suite | 268 tests / 37 suites, 20.7–21.3 s serial | `build_test_speedup.md` |
| sharded gtest | 4 shards 20.62 → 7.24 s (**2.85×**), `equivalent=true`; 8 shards 2.43×; 16 shards 2.18× | same |
| ccache | single TU 21.4 s → **0.15 s** (143×); app TU 98.0 s → **0.44 s** (223×); cold slightly slower; **PCH slower** (26.1 vs 21.4 s) | `build/tmp/ccache_eval/` via `arch_backlog.md` §1 |
| sidecar build | compiler phase **2238.8 s**, link 5.7 s, total 2244.6 s | `build_test_speedup.md` |
| node build | 20–25 min; node gtest build 30–60 min; soak 25 min | `selfmod_tree.md` §7 |
| stability ladder | S1 ≥ 179 min, S2 ≥ 719 min, S3 ≥ 1799 min; C1–C8 criteria; up-rate ≥ 0.99 | `stability_protocol.md` §5 |
| best production exposure | 30.27 h, WER = 0, λ < 0.1/h | `STATE` §2 (`3ef7685`) |
| selfmod rails | checkpoint tag, path whitelist/deny, 200 KB patch cap, no push/rebase/reset, human adoption, evidence per node | `self_modification_protocol.md` §2, `selfmod_tree.md` §6 |

### 1.2 Measurement devices (cost per evaluation)

| device | what it measures | cost | determinism |
|---|---|---|---|
| A2 rig (`tools/unit_row_rig.py`) | does a hidden-row payload steer a single-token answer? | 800 req ≈ **50 min** CPU, 2.45–3.94 s/req; n=200 gate run 80.6 min | temp 0, seed 0; 5/5 byte-identical repeats **[M]** |
| memetic A/B harness | mission deliverable quality | **102 min** for 3 reps × 2 arms; n=24 MDE rubric 0.83 / chars 1,508 | stochastic (temp 0.35) |
| stability harness | exposure, up-rate, λ upper bound, lifecycle | 3 h (S1) / 12 h (S2) / 30 h (S3) | per-PID sampling |
| matrix extraction | 4096-d media rows | **2.20 s/frame** CPU (100 clips × 8 = 1,759 s) **[M]** | deterministic |
| io head trainer | retrieval quality of a concept head | 6,000 images: 205 s features + seconds training (4 m 37 s total) | fixed seed |
| LNN bench | per-budget one-step/rollout/few-shot MSE | 4 datasets × 3 budgets × 9 models, 800 steps ≈ **45–60 min** CPU | 3 seeds, real init variance |
| MMLU protocol | capability regression | `tools/eval_mmlu_protocol.py`, paired McNemar + bootstrap | pre-registered |

### 1.3 Levers with a measured effect (these are the only ones worth optimizing first)

| lever | measured effect | ref |
|---|---|---|
| row placement (prepend → append-before-tip) | rows-only gold−shuffled **+60.0 pp**, CI [+36.6, +76.6]; same rows, same model, same scoring | `unit_row_utility_rig.md` §2.7 |
| row norm (raw ≈24 → 0.55) | content effect preserved: 53.0%/46.0% vs 55.0%/46.0%; 2.5 is worse than 0.55 (non-monotone) | `append_before_tip_impl.md` §5.3.1 |
| server `context_units_used` counter | 8×128-d → used 0/skipped 8; 8×4096-d@0.55 → used 8/skipped 0 | `a1_unit_delivery.md` §3 |
| ccache | 143× / 223× on hot TUs | `build_test_speedup.md` |
| gtest 4-shard | 2.85× with `equivalent=true` | same |
| image concept head (128×128 linear) | kNN top-1 **+5.75 pp**, top-5 **+6.0 pp** (200-way, 2,000 held-out) | `io_training.md` §5.1 |
| `httpThreads` 4→8 / status split | *not yet measured* — status holds `mu_` ≈704 ms for a 3.3 MB payload; tick p95 64.97 s baseline | `delock_and_separation.md:59`, `arch_backlog.md` §1 |
| LNN | **negative**: rollout loses to mean 0.886, few-shot loses to linear +4.2% | `lnn_fair_evaluation.md` §4 |
| hub prototype variants | **negative**: all CI lower bounds ≤ 0; static component is the hub | `hub_dominance_rework.md` §2.9 |

### 1.4 Closed questions — do not let the loop reopen them

LNN replacing `LatentTransitionModel` (10×/170× worse in v1, direction confirmed at 3 budgets
in v2); clip-local/per-segment prototypes for hub dominance (all fail, both sets); rows in the
**prepend** layout as a quality path (rows-only 0/100, and gold is *worse* than no rows on
factual: 100% → 77.5%); PCH for build speed; larger K for dominance (bin artefact); "just run
more reps" after a failed mechanism gate. A loop without a closed-question ledger will spend
its budget rediscovering these.

---

## 2. Objective menu (priority 1: cheap to verify, hard to game)

Gameability is scored 1 (hard) … 5 (easy) **for a machine that can also write code**.

| objective | instrument | cost / eval | our baseline | leverage | gameability | required countermeasure |
|---|---|---|---|---|---|---|
| mission tick p95 / HTTP p95 | sidecar soak, 60 s sampling | 10 min | p50 29.18 / **p95 64.97 s** (1,542 ticks); 5xx = 0 | high | 3 | **output-identity gate** (temp-0 sha unchanged for pure-perf changes) + quality floor |
| crash-free exposure, λ95upper | stability harness C1–C8 | 3 h (S1) | 30.27 h, λ<0.1/h | medium | 2 | normalize per unit of work; injected faults (30-min absence tests bound λ<6/h) |
| fault-recovery matrix | fault-injection rig (**new**) | ~20 min | n/a (never measured) | high | **1** — ground truth is injected | anchor each fault to a real incident signature |
| gtest pass count / fail-to-pass | gtest 268 | 1–3 min (+build) | 268/268 green | high | 4 | F2P semantics + mutation check + runtime cap |
| mutation score | mutant runner (**new**) | 10–20 min / 200 mutants | unknown (measure first) | high | **1** | equivalent-mutant filter |
| edit→build→test cycle wall clock | build scripts + ccache | 1 build | 20–25 min / node | very high | 2 | sha-equivalence of the produced binary |
| matrix **delivery rate** | vendor server `context_units_used` | 15 min | **19/19 ticks** used=8, skipped=0 | medium | **1** — counter is outside our process | keep the 8×128 negative arm |
| row-utility rig accuracy (rows-only) | rig, frozen item set | ~50 min / 800 req | **0%** prepend / **60%** tip (n=25) | high | 4 (it is a copy task) | frozen items + shuffled/zero/random_scaled controls + held-out family |
| retrieval EM/F1 on a frozen QA set | rig-style harness (**new**) | 1–2 h | outline↔goal overlap **0.0** | high | 3 | shuffled + oracle arms; multi-hop subset that copying cannot pass |
| mission deliverable quality (rubric/chars) | A/B harness | 102 min | MDE 0.83 rubric / 1,508 chars (n=24) | low | 4 (writing metric) | blind judge + exact-check tasks |
| throughput (completed missions/hour) | trace replay | 30 min | not measured | medium | 4 | `minDeliverableChars` floor + max-starvation metric |

Read this table as the answer to "what should the loop be allowed to touch": **the top five
rows have verifiers that live outside the loop's own code or are mechanically generated**;
the bottom two are writing metrics and should not be the primary objective of an autonomous
loop (see contrarian RC).

---

## 3. CODE-axis loops (program repair, test generation, refactor with regression gating)

Common gate for every C-idea: `self_modification_protocol.md` L2 (checkpoint tag → whitelist
patch → sidecar build → targeted gtest → 268 wide regression → soak) and the §7 safety rules.

### C1 — Repair on a sealed historical bug corpus (10 dev / 5 held-out)

- **Idea.** Build a corpus from the real fixes we already have (`STATE` §8 lists 15 commits
  with root-cause messages: lock-out serialisation `a8b764c`, supervisor false restart
  `97c5c1a`, producer hub collapse `1646bc2`, unit-row delivery `4a1b06b`, …), each packaged
  as `{parent commit, failing evidence (crash log / assert / server error), fix commit, hidden
  test}`. The loop proposes patches; the oracle is fail-to-pass on the hidden test **plus**
  268/268 wide regression. Ten bugs dev, five bugs sealed by sha and never shown to the loop.
- **Why it could work.** Execution-guided repair is the best-evidenced code loop we can run
  offline: MCTS over execution feedback (arXiv [2602.00129](https://arxiv.org/abs/2602.00129)),
  fault localisation as the first step (arXiv [2601.18044](https://arxiv.org/abs/2601.18044)),
  and "sample more, reflect less" — at equal token cost repeated sampling beats self-refine
  ([2607.28576](https://arxiv.org/abs/2607.28576)), so budget should go to samples + verifier,
  not to a critique loop. Our side: the verifier already exists (268 tests, sidecar build,
  path whitelist) and the candidate space is small (patch cap 200 KB, whitelisted paths).
- **What to measure.** fix rate at k ∈ {1, 4, 8} samples; cost per accepted fix (machine-min);
  **false-fix rate** (passes F2P, breaks held-out bug or 268); patch size; localisation hit@1.
- **MVE.** 10 dev bugs × 8 samples, temp 0.8, greedy test selection. Gate: ≥3/10 fixed with
  0 wide-regression failures and 0 false fixes; then 5 held-out bugs for a transfer claim
  (≥1/5). Total ≈ 10 × 8 × 25 min build ≈ 33 h machine **[D]** — run over a week, or cut the
  build by pre-building the parent binary once per bug.
- **Expected payoff.** If ≥30% fix rate, the loop becomes a junior maintainer and CPI starts
  falling; even at 10% the corpus + localisation data is the training set for C2.
- **Failure mode.** The 8B model cannot hold a 68-TU C++ tree in context; patches compile but
  special-case the test string. Detect via held-out bugs + mutation check; if it fails, keep
  only fault localisation (which is still a real product: it shortens human debugging).

### C2 — Fail-to-pass regression-test synthesis (the capability ratchet)

- **Idea.** For each historical fix, ask the model, given (parent code region, fix diff, crash
  evidence), to write a gtest that **fails on the parent and passes on the fix**. Verify
  mechanically in two worktrees. Merged wins become permanent regression tests, so the
  verifier grows monotonically (a ratchet).
- **Why it could work.** F2P is mechanically checkable and cannot be satisfied by `assert(true)`;
  it is the same F2P/P2P discipline used by SWE-bench-style evaluation. AI-augmented test
  generation is explicitly flagged as the opportunity for correctness testing
  ([2602.02614](https://arxiv.org/abs/2602.02614)); fuzzing + human-in-the-loop gives the
  complementary "generate inputs, not assertions" path ([2603.13411](https://arxiv.org/abs/2603.13411)).
  Our incidents #1, #5, #7 in §0.5 are exactly the class a stronger test suite would have caught.
- **What to measure.** F2P rate; P2P preservation (268); flake rate over 5 repeats; added
  runtime; **mutant-kill check** — the new test must also fail on a mutated version of the fix
  (proves it tests behavior, not the diff text).
- **MVE.** 10 fixes × 5 samples = 50 candidates; gate ≥6/10 F2P, 0 P2P regressions, ≤+20 s
  total runtime, 0 flakes. Cost ≈ 50 × (1–3 min test run) + a handful of builds ≈ 4–6 h **[D]**.
- **Expected payoff.** The only idea here that **compounds**: n accepted tests make every later
  candidate cheaper to judge, and make C1/C3 harder to fool. This is the concrete path to R3.
- **Failure mode.** Tests of implementation details (log strings, internal counters) that block
  good refactors; or test-count inflation. Mitigation: mutant-kill requirement + runtime cap +
  "the test must be expressible against the public contract" review.

### C3 — Mutation score as the anti-Goodhart verifier metric

- **Idea.** Generate source-level mutants (relational/boundary/return-value/arithmetic) for
  3 modules, run the suite against each, and make the loop write tests that kill survivors.
  Primary objective = **mutation score** (killed / non-equivalent), not coverage, not test count.
- **Why it could work.** Coverage and pass count are both trivially inflatable; mutation score
  is generated mechanically and cannot be moved by editing the test file without actually
  detecting behavior. Fault-injection methodology has a 30-year literature
  ([doi:10.1109/2.585157](https://doi.org/10.1109/2.585157)); reliability-growth modelling
  gives the right way to read defect-detection curves over time
  ([doi:10.1109/tse.1985.232179](https://doi.org/10.1109/tse.1985.232179)). Our own
  "SUCCESS but stale binary" incidents (§0.5 #8) are the same lesson one level down: the
  instrument itself must be checked.
- **What to measure.** mutation score per module; suite runtime; flake rate; ratio of
  "test added / mutant killed" (efficiency).
- **MVE.** ~200 mutants over 3 modules (e.g. `inference_unit_pipeline.hpp` helpers,
  `mission_lifecycle`, `meme_producer` loaders), baseline score, then ≤20 loop-written tests.
  Gate: +10 pp mutation score, runtime ≤ +20%, 0 flakes. Cost 10–20 min per full mutant run.
- **Expected payoff.** A permanently sharper oracle for C1/C2/C4; also exposes the untested
  defensive code the incident list keeps pointing at.
- **Failure mode.** Equivalent mutants dominate the denominator and the loop chases them;
  runtime explodes. Mitigate with an equivalence heuristic + a hard runtime cap + reporting
  "score excluding equivalent candidates" both ways.

### C4 — Fault-injection survival, not crash absence (the reliability loop)

- **Idea.** Replace "no crash in 25 min" with a **survival matrix**: inject the faults we have
  actually suffered — hold the status lock ≈700 ms; force `SQLITE_BUSY` on the emotion DB;
  delay a llama-server response past the slot timeout; drop the matrix-service WS; kill a child
  process; make a probe slow but healthy (the false-restart case) — and require a *defined*
  recovery behavior within a bound.
- **Why it could work.** Absence tests are weak by construction: 30 min clean ⇒ λ < 6/h
  (`methods_backlog.md` §M5). Injection gives a **per-trial ground truth**, so the objective is
  hard to game and each trial is minutes. Every one of our incidents maps to an injectable
  seam: `database is locked` (`arch_backlog.md` §0.2), supervisor STALL vs restart
  (`97c5c1a`), 704 ms lock convoy, silent `/completion` fallback.
- **What to measure.** per-fault recovery success (must be 100% on the 3 critical faults);
  time-to-recover p95; duplicate/missing deliverables (data loss); false-restart count;
  **negative control**: the pre-fix build must FAIL the harness (proves injection is real).
- **MVE.** 6 fault types × 10 repeats × 2 builds (pre-fix, current), isolated sidecar, ≈20 min
  per sweep. Gate: pre-fix fails ≥3/6, current passes 6/6 with zero data loss.
- **Expected payoff.** Turns reliability from a 3 h/12 h question into a 20 min question, which
  is what makes R2 viable at all; directly feeds P3 (probe calibration).
- **Failure mode.** Faults that do not resemble production, so the loop optimises theatre.
  Anchor every injection to a logged incident; keep one held-out fault type.

### C5 — Iteration-rate refactor (objective = seconds per canonical edit, not LOC)

- **Idea.** Refactor for **build fan-out**, scored by wall clock of a fixed
  edit→build→test cycle. Candidates: split the `main.cpp` hub (`main.cpp` is ≈540 CPU-s of the
  2238.8 s compiler phase, ≈24% per `build_test_speedup.md`), isolate the `loggerCXX` global
  lock (`delock_and_separation.md:66`), move status serialisation out of the hot header.
- **Why it could work.** Every experiment in §1.2 is paid in build minutes: a node build is
  20–25 min and a gtest build 30–60 min, so cutting the cycle 20–30 min → 8–12 min roughly
  **doubles** the number of candidates per week. Our own backlog already calls this "利率"
  (the interest rate on all other proposals, `arch_backlog.md` A11). Correctness is cheap to
  check here: 268 tests + byte-identical outputs on a fixed prompt set at temp 0.
- **What to measure.** canonical edit cycle (3-line edit in 3 different TUs) before/after;
  link time; gtest build time; binary equivalence (sha of a normalised build + output-identity
  on 20 prompts); 268/268.
- **MVE.** 3 candidate refactors; each must pass 268 and produce identical temp-0 outputs on
  20 fixed prompts, and cut the canonical edit cycle ≥20%.
- **Expected payoff.** Double candidate throughput ⇒ direct CPI reduction; also makes the
  102-min A/B and 50-min rig cheaper to repeat, which raises statistical power.
- **Failure mode.** Include-order/ODR breakage that no test catches today; "build time" gamed
  by disabling warnings (PCH is measured *slower*: 26.1 vs 21.4 s). Require warning-clean,
  and keep the equivalence check as a hard gate.

---

## 4. POLICY-axis loops (config, flags, scheduler, resource allocation)

Policy loops need different rules from code loops: the verifier is often **behavioral
identity** rather than tests, and the gaming risk is "silently do less work".

### P1 — Latency p95 search with a byte-identity gate (highest-value policy loop)

- **Idea.** Coordinate-descent / Bayesian search over a small, already-wired config space —
  `frontend_server.httpThreads` (4→8), `main.inference.splitWhenUnits`, `io.matrix.softPositions`,
  `io.decomp.send128`, `cache_prompt`/`id_slot`, `mission.ctxSize`, `mission.deliberateMaxTokens`,
  `main.inference.maxPromptChars` — with the primary objective **mission tick p95** and a hard
  **output-identity gate**: for 20 fixed prompts at temp 0/seed 0, the generated shas must be
  unchanged, otherwise the change is a *behavior* change and must go through quality A/B.
- **Why it could work.** The two biggest measured latency suspects are already quantified:
  `/api/mission/status` is 3.3 MB and holds `mu_` for ≈**704 ms** with only 4 HTTP threads
  (`delock_and_separation.md:59`, `arch_backlog.md` §1), and tick p95 is **64.97 s** over 1,542
  ticks (41.83/76.58 under load). Prompt size is the third: p95 ≈ 2,838 estimated tokens vs a
  682-token slot, with a 3.3 MB outlier (`arch_backlog.md` §0.3). The identity gate is what
  makes this hard to game — it converts "faster by doing less" into a visible behavior change.
  Prefix-cache retention theory says hit rate is a policy policy, not a workload property
  ([hit-rate-is-a-retention-policy](https://zenodo.org/records/23519028/files/a-hit-rate-is-a-retention-policy.pdf),
  [UniCache](https://dlnext.acm.org/doi/pdf/10.1145/3801489.3806861)) — exactly the kind of
  policy knob this loop should own.
- **What to measure.** tick p95 (primary), HTTP p95, 5xx count, RSS growth, slot-busy/1000,
  **identity rate** (% of 20 prompts with unchanged sha), units delivered per tick.
- **MVE.** 8 keys × ~3 values ≈ 24 evals × 10 min = **4 h**, on an isolated port with its own
  `AI_BASE_DIR`. Gate: p95 −20%, identity 20/20 for the accepted config, 0 crashes, up-rate
  ≥0.99.
- **Expected payoff.** Plausibly 20–40% tick-p95 reduction with zero product code; cheaper
  experiments everywhere downstream.
- **Failure mode.** The loop picks configs that drop units or truncate prompts (p95 improves,
  quality silently dies). Mitigation: identity gate + a rubric floor Δ ≥ −0.3 + the
  `requireDelivery=true` counter (server-side `context_units_used`, §1.3).

### P2 — Admission control / slot arbitration as a throughput objective

- **Idea.** Policies for chat-vs-mission priority, `maxMissionsPerTick`, per-mission token
  budget, and slot arbitration. Objective: **completed missions per hour** at fixed p95 and
  **zero starvation** (max wait for the oldest running mission).
- **Why it could work.** Slot contention is measured (`llama-slot-busy` 11.7/1000 ticks), the
  token budget is tiny (682/slot, mission `max_tokens` 256), and a chat-priority CV already
  exists (`STATE` §1; AGENTS notes on `llamaChatWaiters_`). Throughput is countable, unlike
  quality, and trace replay removes LLM variance.
- **What to measure.** completions/hour, p95 tick, max starvation seconds, slot-busy/1000,
  crash count, and the fraction of "completions" below `minDeliverableChars`.
- **MVE.** One fixed 8-mission trace replayed under 3 policies (current, fair-share,
  deadline-aware) × 3 reps, isolated instance, 30 min each. Gate: +15% completions/hour, p95
  not worse than 1.05×, starvation ≤ current, no deliverable-size gaming.
- **Expected payoff.** Real throughput gain with no model change; also protects the chat path.
- **Failure mode.** Goodhart: fast, short deliverables count as completions (we already have
  `minDeliverableChars` 1,200 / child 200 — use them as a floor); long missions starve
  (measure max wait, not mean).

### P3 — Supervisor / probe calibration against injected stalls (a 1-knob loop with ground truth)

- **Idea.** The supervisor's probe timeout and STALL-vs-restart rule is a policy with a
  measurable ROC. Use the C4 injection rig to generate stalls of known duration (30 s … 15 min)
  and calibrate the threshold to: **0 false restarts** on stalls the gateway survives,
  **100% detection** on stalls beyond a chosen horizon.
- **Why it could work.** This exact policy already caused a production incident (false restart
  when the port was listening but slow, fixed in `97c5c1a`), and the wrapper kills an
  unresponsive gateway only after 5 consecutive unhealthy minutes. Because the oracle is
  *injected ground truth*, gameability is near zero — the loop cannot fake a stall duration.
- **What to measure.** false restarts per 100 injected stalls; detection latency; restart
  events per 72 h; exposure λ95upper; and, as a guard, mission completion rate (a supervisor
  that never restarts and never recovers is also a failure).
- **MVE.** 6 stall profiles × 5 repeats × 3 threshold settings ≈ 90 trials × ~3 min ≈ 4.5 h.
- **Expected payoff.** Removes a whole outage class (restart storms burn exposure and 30 min of
  warm-up each time); a clean example of a policy the loop can own safely.
- **Failure mode.** Overfitting to the injected distribution; hold out one stall profile
  (e.g. "slow but eventually healthy") and require it to pass before adoption.

### P4 — Experiment-budget allocator (choose the next experiment by information per machine-hour)

- **Idea.** Maintain a decision ledger and rank candidate experiments by
  `EVPI/hour ≈ P(result flips a decision) × cost-of-wrong-decision / machine-hours`, using our
  own MDE table. Let the loop propose the *order*, not the conclusions.
- **Why it could work.** Our queue spans three orders of magnitude in cost with very different
  information: A2 rig <1 h; LNN re-test 1–2 h; A/B 102 min; M4 search policy **≈45 h**
  (`methods_backlog.md` §M4) — and M4 is explicitly blocked on M5 (measurement-system analysis)
  because nobody knows the scorer's ICC. We have also paid for underpowered runs: rows-only
  n=25, A/B 1 rep/arm, MDE 2,790 chars vs an observed 1,838 (`memetic_ab_eval.md` §4).
  Power analysis is cheap and standard ([arXiv:1806.08295](https://arxiv.org/abs/1806.08295),
  [arXiv:1909.03004](https://arxiv.org/abs/1909.03004),
  [doi:10.1037/0033-2909.112.1.155](https://doi.org/10.1037/0033-2909.112.1.155)).
- **What to measure.** decisions changed per 10 machine-hours; % of runs invalidated by a
  mechanism gate; predicted-vs-actual duration error; spend on already-closed questions
  (must be 0).
- **MVE.** Retrospectively score the last 12 experiments with EVPI/hour and compare the ranking
  to the human order. If the ranking disagrees on ≥2 items with a >4 h cost difference, run a
  4-week AB on ordering. Cost: a spreadsheet, 1 h.
- **Expected payoff.** Possibly 2× decision throughput; mainly it prevents a 45 h spend before
  a 15 h M5.
- **Failure mode.** The allocator prefers cheap certainties; the EVPI inputs are subjective.
  Mitigation: a "decided" ledger, MDE-based upper bounds, and a rule that no experiment costing
  >8 h may run before its MDE is written down.

### PC — Contrarian (policy axis): it is verification-bound, not intelligence-bound

- **Idea.** Stop improving the proposer; spend the next month on **making verification cheap
  and sharp**. Concretely: ccache in the sidecar path, 4-shard gtest as default, node gtest
  build caching, fault injection instead of 30-min soaks, and a decision ledger. **Do not**
  build M4 (MCTS search) yet.
- **Why it could work (and why the opposite is likely false).** The measured cost structure
  says proposals are cheap and verification is expensive: generating a patch is one LLM call;
  judging it costs 50–85 machine-minutes and a human review. The dry run scored a no-op 0.80,
  so better search over that score function is search over noise. Our own backlog already
  ordered M5 before M4 (`methods_backlog.md` §M4/§M5) — this contrarian idea just makes that
  the *main* line rather than a prerequisite.
- **What to measure.** CPI (§0.4) before/after the verification upgrades; candidates per week;
  acceptance rate; invalid-run rate.
- **MVE.** Same as C5 + C3 + C4 combined, but evaluated as a bundle on CPI over 4 weeks.
- **Payoff.** If CPI halves, the effective RSI rate doubles without any new model capability.
- **Failure mode.** The premise is wrong: maybe proposals are the bottleneck (acceptance rate
  <5%), in which case verification speed is irrelevant and the next buy is a stronger coder
  model, not more CI. **This is the single most important unknown to measure first** (one real
  W=3 round gives it).

---

## 5. REPRESENTATION / RETRIEVAL loops

### R1 — Rig-first row-channel loop (frozen items, four controls, server-side delivery counter)

- **Idea.** Freeze the 200-item rig + 4 control arms (`no_units`/`gold`/`shuffled`/`zero` +
  `random_scaled`) and a 50-item hold-out family. The loop may change only the row pipeline:
  placement (`tip` vs `instruction_head`), K ∈ {4,8,16}, `rowNormTarget`, `poolMode`
  (gist/block), `dedupCos`, and the projector. It must move **rows-only gold−shuffled** with CI
  lower > 0 while keeping `zero ≈ no_units` and payload/latency inside bounds.
- **Why it could work.** This is the only representation knob with a measured causal effect:
  the same rows, model and scoring move from 0/25 to 15/25 rows-only when moved from prepend to
  append-before-tip (**+60.0 pp**, CI [+36.6, +76.6], McNemar 6.1e−5), and norm 0.55 preserves
  the effect (53.0%/46.0% vs 55.0%/46.0% raw). Delivery is independently checkable: the vendor
  server reports `context_units_used` (19/19 ticks at used=8, and the 8×128 negative arm gives
  used=0/skipped=8). Recency/position effects are exactly what "Lost in the Middle" predicts
  ([arXiv:2307.03172](https://arxiv.org/abs/2307.03172),
  [arXiv:2605.27105](https://arxiv.org/abs/2605.27105)).
- **What to measure.** rows-only rig accuracy (primary); control deltas; delivery rate from the
  **server**; payload KB and per-request latency; and (new) a **non-copy arm** — multi-token
  answers, where the current mechanism only copies the last token (`igoigo`, `altalt`).
- **MVE.** Automated rig on the current build + 3 variants (K=8 tip; K=16 tip @0.55; gist-pooled
  tip) × 200 items ≈ 800–1,000 requests ≈ **1 h** on one CPU server with the patched binary.
- **Expected payoff.** Turns the row channel from a narrative into an objective with a known
  lever; can settle "does pooled gateway payload behave like the raw rows?" (explicitly still
  unproven, `append_before_tip_impl.md` §6.1 item 2).
- **Failure mode.** The rig measures **copying**, so the loop will optimise copyability — the
  metric has a 4/5 gameability rating for a reason. Required guards: the non-copy arm, a
  held-out family, and a frozen item set (any item edit invalidates the run).

### R2 — Retrieval-quality loop (the channel that is actually a retrieval channel)

- **Idea.** Optimise retrieval into the prompt — graphContext selection, chunk size, position
  (head vs middle vs tip), rerank (MMR), and the **682-token budget** — scored by exact-match on
  a frozen QA set built from our own corpus, with four arms: no context, shuffled context,
  top-k retrieval, oracle passage.
- **Why it could work.** This is where the row evidence points: tip-adjacent content is read as
  copyable context, and prepend content 14–17 tokens away is read as a formatting cue
  (`unit_row_utility_rig.md` §3.1) — i.e. **the mechanism is retrieval/recency, not reasoning**.
  Retrieval has a mature, cheap, exact-match verifier (RAG, DPR:
  [arXiv:2005.11401](https://arxiv.org/abs/2005.11401),
  [arXiv:2004.04906](https://arxiv.org/abs/2004.04906)), and position/size effects are
  documented ([arXiv:2307.03172](https://arxiv.org/abs/2307.03172),
  [arXiv:2605.27105](https://arxiv.org/abs/2605.27105)). Chunking specifically changes RAG
  accuracy ([arXiv:2607.24767](https://arxiv.org/abs/2607.24767),
  [arXiv:2607.01852](https://arxiv.org/abs/2607.01852)), and MMR gives a rerank lever
  ([doi:10.1145/290941.291025](https://doi.org/10.1145/290941.291025)). Our own signal that
  this is broken: outline↔goal overlap **0.0 in both arms** while 12 outline items are injected
  every tick (`memetic_ab_eval.md` §3.2, `arch_backlog.md` R6), and prompts run 4.2× over the
  slot budget.
- **What to measure.** EM/F1 on 200 frozen questions; context tokens; latency; position bucket;
  a multi-hop subset (≥30 questions) where copying a single passage cannot answer.
- **MVE.** 200 questions × 4 arms × 3 chunk sizes ≈ 2,400 short generations ≈ **1–2 h**.
  Gate: top-k − shuffled ≥ +15 pp with CI lower > 0; oracle ceiling reached within 10 pp by
  top-k; multi-hop subset improves too (this blocks the copy shortcut).
- **Expected payoff.** Direct product effect (every mission prompt), a hard-to-game verifier,
  and it uses the *same* mechanism the row work revealed rather than fighting it.
- **Failure mode.** Question/corpus leakage (our corpus pretraining ingests wikitext — questions
  must be authored and never ingested); position effects are model-specific (8B Q4); and
  "retrieval" can degenerate into copying the answer sentence, hence the multi-hop subset.

### RC — Contrarian (representation axis): the row channel is a **retrieval** channel, so do not RSI reasoning through it

- **Idea.** Treat the append-before-tip result as a **negative** result about reasoning: the
  model *echoes* the row (` peach peach`), and for multi-token answers only the final token is
  copied (`igoigo`, `altalt`, `yme`). Therefore: (a) never define an RSI objective as "reasoning
  quality via rows"; (b) use rows for memory/retrieval (R1/R2) where copying *is* the task;
  (c) if you want a reasoning objective, build a verifier that requires composition — arithmetic
  with intermediate steps, code execution, exact multi-token answers.
- **Why it could work.** Our own data: rows-only gold is 0/100 in prepend and 46–55/100 in tip,
  but the *copied* answers are incomplete for multi-token targets; and the effect survives at
  0.55 norm while contentless 0.55 rows are −21 pp — direction matters, but what direction buys
  is readability, not inference. The literature is consistent: position/recency dominates
  utilization ([2307.03172](https://arxiv.org/abs/2307.03172),
  [2605.27105](https://arxiv.org/abs/2605.27105)).
- **What to measure.** A "use, don't echo" probe: rows that must be *combined* with the question
  (e.g. two rows whose sum is the answer) — if accuracy stays at the shuffled floor, the channel
  is copy-only and the reasoning claim is dead.
- **MVE.** 100 two-row composition items × 4 arms (gold-pair, one-gold-one-shuffled, shuffled,
  none) ≈ 400 requests ≈ 30 min.
- **Payoff (of believing it).** Saves GPU-weeks aimed at "rows as reasoning"; redirects effort to
  retrieval (real, cheap, measurable) and to code/math verifiers (where composition is
  checkable).
- **Failure mode.** The premise is too strong: maybe a trained projector/adapter *can* convert
  copy into use (`append_before_tip_impl.md` §6 item 3 says exactly this). The composition probe
  is the falsifier; run it before G2.

---

## 6. GPU plan — what is actually worth rented hours

### 6.1 The principle

We are **n-limited and verification-limited, not FLOP-limited**. Every representation verdict
we hold is limited by distinct *sources*, not by frames: held-out 60 clips
(`hub_dominance_rework.md` §0.1), T=16 single-action clips, LNN D3 **30 wavs / 9 test sources**
(`lnn_fair_evaluation.md` §7.3), A4 **320 pairs** (`a1_unit_delivery.md` §2.2). Renting FLOPs
buys *n* only if the hours go into **data generation and cleaning**; it buys nothing for
training loops whose parameters are ≤0.5 M.

### 6.2 G1 — Extraction at scale (the one clearly-worth-it purchase)

- **Idea.** 1–3 GPU-days to produce three clean corpora: (a) HMDB **T=32/64** with 3 injected
  known boundaries and `-vsync 0` mandatory; (b) LLaVA-1.5 4096-d frame means for ≥2,000 pairs
  (ideally 20k, clip-disjoint); (c) Qwen2-Audio 40 ms frames for ≥300 wavs (10× current).
- **Why it could work.** CPU extraction is **2.20 s/frame** (100 clips × 8 = 1,759 s) and video
  4096 at 1.7–3.4 s/frame means 1,920 frames ≈ 1–2 h for *one* 60-clip set. And the extraction
  bug already cost us a published verdict (74.8% duplicate frames invalidated a 4/5 PASS,
  `hub_dominance_rework.md` §2.0) — so extraction quality *is* the science. GPU turns a 60-clip
  afternoon into a 300-clip hour and makes source-level CIs narrow enough to decide.
- **What to measure.** distinct frames/clip ≥ 15.5/16; duplicate rate <2%; sources per class;
  frames/s; and then the *existing* pre-registered gates (A13/H2: boundary recall ≥0.70,
  precision ≥0.60, B/I ≥2.0, G ≥ +0.10) on the new data.
- **MVE.** One GPU node, 1 day: 300 clips × 64 frames with boundaries + duplicate audit; then
  re-run H2's segmentation-validity gate before any dominance number (the doc requires this
  order).
- **Expected payoff.** Converts two currently-closed questions (hub, segmentation) into decided
  ones; unlocks A4's paired set; gives D3 enough wavs that its CI can separate models.
- **Failure mode.** Bigger data with the same encoder just reproduces the same near-collinear
  128-d features (within-clip cosine **0.919**, frame→clip-mean **0.961**) — scale does not fix
  a static-dominated encoder. Also: a GPU pipeline that forgets `-vsync 0` repeats the exact
  bug; make the duplicate audit a hard gate.

### 6.3 G2 — A4 projector: generate data first, train second (and only 0.5 M params)

- **Idea.** Stage-gate the 128→4096 bridge: (1) capture ≥2,000 paired (128-d concept, 4096-d
  hidden) rows, clip-disjoint; (2) fit **mean-removed** ridge and report **centred** cosine and
  residual R²; (3) only if R² > 0, train a 2-layer MLP (128→256→4096); (4) accept only if the
  A2 rig shows `acc(proj) ≥ acc(gold-4096) − 5 pp` **and** `acc(proj) − acc(shuffled) ≥ +10 pp`
  (the pre-registered A4 gate).
- **Why it could work / why it is not a GPU purchase.** Current 320 pairs: raw cosine 0.970 is
  beaten by the global-mean baseline (0.9735), off-mean cosine 0.206, residual R² **−0.22** ⇒
  the map is just the mean (`a1_unit_delivery.md` §2.2). The model is 524,288 parameters; ridge
  is closed-form (seconds). **The bottleneck is paired data and an objective, not compute.**
  Literature for the width bridge: LLaVA-style projectors
  ([arXiv:2304.08485](https://arxiv.org/abs/2304.08485),
  [arXiv:2301.12597](https://arxiv.org/abs/2301.12597)); the failure we measured is exactly
  the "wrong embedding basis" failure those models solve by training in the target space.
- **What to measure.** centred cosine, residual R², rig accuracy (proj vs gold-4096 vs
  shuffled), payload size, and a shuffled-rows control.
- **MVE.** 2,000 pairs: CPU ≈ 1.2 h at 2.2 s/frame (so this is feasible **without** GPU); GPU
  makes 20k pairs a coffee break instead of a night. Train (seconds), run 4 rig arms × 200.
- **Expected payoff.** Text missions currently produce 128-d rows that are **100% dropped**; a
  passing projector is the only way to make them deliverable — but only if the rig says
  projections beat shuffled.
- **Failure mode.** 128→4096 is underdetermined; the 128-d view may simply not contain
  projectable 4096-d information (then close the text-row line and keep 4096 media rows). And
  the rig's copy mechanism can reward a *bad* projector that happens to copy — controls required.

### 6.4 G3 — LNN 3–5k re-test + the readout-with-skip fix (settle it for CPU-hours, not GPU)

- **Idea.** Re-run the fair protocol at 3,000–5,000 steps **and** with the structural fix the
  doc itself names as the biggest unfairness: allow `y = W_h h + W_x x` instead of a pure
  hidden-state readout. Add the missing few-shot lr grid (1e-3, readout-only).
- **Why it could work.** §7.1 says 800 steps is not a converged value; §7.2 says the missing skip
  is "the most important re-test direction". But the *direction* of the verdict is not a
  step-count artefact: rollout loses to the mean (0.886 vs ≥1.06), few-shot loses to linear
  (+4.2% vs −22%…−200%), and D1 linear (0.0509) beats the best liquid at 3 budgets. So this is
  a **cheap closing experiment**, not a GPU programme. Cost **[D]**: LTC 7.57 ms/step at 100k
  ⇒ 4k steps ≈ 30 s/run; 4 datasets × 3 budgets × 3 candidates × 3 seeds = 108 runs ⇒
  **≈2–4 CPU-hours total**, not per grid.
- **What to measure.** the same table + cross-seed sd + the pre-registered decision rule
  (win + tolerance + budget + ≥2 datasets incl. real).
- **MVE.** 4 datasets × 3 budgets × {LTC, CfC, S4} × 3 seeds × 4k steps ≈ **2–4 CPU-hours**
  (parallel across 6 threads).
- **Expected payoff.** Removes the last honest caveat; if it flips (unlikely) the async
  integration path is already specified (`lnn_fair_evaluation.md` §6).
- **Failure mode.** The risk is *not* that it fails; it is that someone reads "need more
  compute" and rents GPU-weeks for a 2 CPU-hour question.

### 6.5 GC — Contrarian (GPU axis): GPU does not buy improvement; it buys *n*

- **Idea.** Reframe the rental: **rent data and CI, not training**. A credible 1-week rental
  budget is ~5–15 GPU-days of extraction (G1) and **zero** GPU-days of A4/LNN training.
  If the goal is "more accepted improvements per week", the cheaper purchase is **CI
  throughput** (cores for parallel node builds + soak windows), because per-node verification
  is 50–85 machine-minutes and it parallelises trivially across worktrees/ports.
- **Why it could work.** Builds are serial in our current flow (two compiles cannot run in
  parallel — `round_2026-11-15.md` §9; `compile.bat` kills llama-server; sidecar builds are the
  workaround). A heterogeneous CI box with 2–4 concurrent node builds + 4 shards + ccache cuts
  the W=3 round from ~3 h to <1 h, i.e. **CPI ×3**. No model on a rented GPU can do that.
- **What to measure.** wall-clock of one W=3 round; candidates/week; CPI; GPU utilisation during
  those runs (expected ≈0).
- **MVE.** Run one W=3 round on the current box (measure), then the same round with parallel
  sidecar builds + 4-shard gtest + ccache (measure). 2 days.
- **Payoff.** The measured difference is the honest case for (or against) renting.
- **Failure mode.** If acceptance rate is tiny, neither CI nor data helps; the bottleneck is
  proposal quality. **Measure acceptance rate first** (§0.4).

### 6.6 Worth / not-worth table

| GPU spend | verdict | why (our numbers) |
|---|---|---|
| video T=32/64 extraction with `-vsync 0`, 300+ clips | **do** | 1.7–3.4 s/frame CPU; duplicate audit is mandatory; H2 is a prerequisite for any dominant-meme claim |
| LLaVA 4096 pairs at 10–100× scale | **do (if G2 gate is pre-registered first)** | 320 pairs → residual R² −0.22; n is the constraint |
| audio 40 ms frames for ≥300 wavs | **do** | D3 has 30 wavs / 9 test sources; CIs cannot separate models |
| A4 projector training | **don't (yet)** | 0.5 M params, closed-form ridge; data-bound |
| LNN 3–5k steps | **don't** | 1–4 CPU-hours; direction already falsified at 3 budgets |
| 0.1B-sample encoder pretraining | **don't** | no verified consumer: trained heads are not wired (`io_training.md` §7); GTX 1660-class box would take months for 0.1B samples |
| a CUDA rebuild of the patched server for the rig | **maybe** | only if you want rig n≥1,000 and a second model family; it is 1–2 days of engineering, not GPU-hours |
| hub variant search on the same encoder | **don't** | closed: all candidates CI ≤ 0; the hub is the static component |

---

## 7. SAFETY — how an RSI loop degrades the system, and the rails that stop it

The threat model is not "the model becomes malicious". It is **§0.5**: measurement pipelines
that lie without anyone lying. Every rail below maps to a recorded incident.

### S1 — Verifier immutability (the loop may not grade its own homework)

- **Idea.** Hash-lock every file that computes a score or a gate: `tools/unit_row_rig.py`'s
  scoring, `unit_row_tip_gate.py`, the soak analyzer, the selfmod `score` script, the A/B
  analyzer, and the pre-registration templates. Any change requires (a) human approval and
  (b) a **separability re-baseline**: the new metric must rank one archived good build above one
  archived bad build (e.g. `gate_all.json`'s gold vs shuffled, `shard_proof.json`'s
  `equivalent=true/false` pair).
- **Why it could work.** Incident #1 (analyzer overwrote a running arm) and #5 (binary-vocabulary
  illusion) are both scorer-side. An RSI loop with write access to its scorer wins on round one;
  one without write access cannot. This is the cheapest rail with the largest effect.
- **What to measure.** unapproved metric diffs = 0; separability check pass; archived-result
  replay within tolerance.
- **MVE.** Hash manifest + a CI check + a "metric regression" job that replays 2 archived
  artifacts (rig gate, shard proof) and compares to the committed numbers.
- **Expected payoff.** Blocks the dominant failure mode for ~1 day of work.
- **Failure mode.** Over-freezing blocks legitimate metric fixes → version metrics (`v2`), run
  both for one cycle, retire the old one with a logged event.

### S2 — Hold-out quarantine + prediction calibration (anti-overfit, anti-delusion)

- **Idea.** Two sealed hold-outs (missions, rig items, bugs) that the loop never sees, plus a
  requirement that every proposal **pre-registers a numeric expected effect**. Score includes
  calibration: `|predicted − measured|` against the MDE, and hold-out gap.
- **Why it could work.** Our predictions have been repeatedly wrong in both directions:
  warm-up estimated 7–13 min, measured **0.2 s** (`memetic_ab_eval.md` §2.2); a predicted
  quality gain measured p=0.5488; representation C promoted on a point estimate whose CI lower
  bound was 18% vs a 20% gate. Calibration is itself measurable and cheap, and proper scoring
  rules penalise both overconfidence and trivially wide intervals.
- **What to measure.** calibration MAE / Brier; hold-out gap (% of dev effect); interval width
  (sharpness); overfit flag when gap > 30% of effect.
- **MVE.** 10 proposals with numeric predictions on the rig or the A/B; compute MAE. Gate:
  MAE ≤ 0.5 × MDE and hold-out gap ≤ 30%.
- **Expected payoff.** Makes the loop's claims trustworthy and detects self-delusion in weeks
  rather than months; also forces MDE-first thinking.
- **Failure mode.** Predictions become vacuously wide → score sharpness jointly with calibration
  (a proper scoring rule), and require the *direction* to be predicted, not just a range.

### S3 — Canary + exposure-normalized acceptance + tested rollback (two-key adoption)

- **Idea.** Adoption pipeline: branch → sidecar → **S1 soak (3 h)** → canary (10% mission rate,
  1 h) → full. Automatic abort on: any WER/fatal event, up-rate < 0.99, λ95upper worse than
  baseline at comparable exposure, tick p95 > 1.2× baseline, or a deliverable-count mismatch.
  Rollback is *tested* quarterly with a deliberately bad candidate.
- **Why it could work.** The protocol and rungs already exist (`stability_protocol.md` §5,
  C1–C8, promotion guidance); what is missing is (a) automated abort, (b) a canary *quality*
  gate (random traffic cannot detect a 10% quality regression — use a fixed prompt set), and
  (c) proof that rollback fires in ≤5 min. Our exposure history (one S3-class run) shows the
  bar is real, not theoretical.
- **What to measure.** time-to-rollback (≤5 min), false-abort rate, canary detection latency for
  a seeded 10% regression, post-adoption λ over 72 h.
- **MVE.** Adopt a deliberately bad candidate in canary (e.g. +50 ms sleep in the tick, or
  `splitWhenUnits=false` regression) and verify auto-abort + rollback + evidence file. Cost: 1 h.
- **Expected payoff.** Lets the loop ship without a human watching every step; makes "accepted"
  mean something (72 h survival) so CPI is well defined.
- **Failure mode.** Canary too small to detect quality drift → seed the canary with the frozen
  prompt set and the rig, not only live traffic.

### SC — Contrarian (safety axis): give the loop a scoreboard, not a keyboard

- **Idea.** The best authority grant is **advisory**: the loop ranks candidates, writes patches,
  writes experiments and evidence — a human merges. Its product is a ranked queue with
  provenance, not commits. Automate *adoption* only for the classes whose verifier is
  mechanical (docs/tests/config with an identity gate), and keep merge authority for anything
  that changes model inputs or the metric.
- **Why it could work.** Every incident in §0.5 is an authority/measurement failure, not a
  proposal failure; our proposal side already works (an 8B model writes plausible patches; the
  pipeline compiles and tests them). A 5-candidate queue at ~20 min review each is 100 min/week
  — cheaper than one bad merge that costs a day of forensics and an exposure gap.
- **What to measure.** human minutes per accepted change; queue latency; number of post-merge
  reverts (target 0); share of candidates adopted without human reading the patch (should be 0
  for model-input changes).
- **MVE.** Run 2 weeks in advisory mode with a measured review cost, then compare to a 2-week
  auto-adopt arm limited to docs/tests/config.
- **Payoff.** Captures most of the value at near-zero risk; produces the CPI baseline the rest
  of this document needs.
- **Failure mode.** The human becomes the bottleneck (>5 candidates/week) → then expand
  auto-adoption only where S1–S3 are all green.

### 7.4 Rollback design (concrete)

Every candidate carries: `branch` + `base_commit` + `patch_sha256` + `binary_sha256` +
`config_snapshot` + `item_set_sha` + `prereg_timestamp`. Adoption = `merge --no-ff` + tag
`selfmod/<ts>-merged` (human runs it; the harness never does, `selfmod_tree.md` §5). Rollback =
`reset --hard <previous-good-tag>` (human-only) *or* the automatic canary abort, which stops the
canary process and restarts the last-good sidecar by **pid**, never by image name (the
`STATE` §6 rule about killing only your own pid exists because a production matrix service was
once killed this way).

Rollback must be **drilled**: quarterly, adopt a deliberately bad candidate into canary and
require: abort ≤ 1 min after the trigger, service restored ≤ 5 min, evidence written to
`runtime_store/self_mod/last_failure.json`, and zero data loss (deliverable count unchanged).

### 7.5 What must stay human-approved (not delegable, ever)

1. Any change to a **metric, gate, threshold, or item set** (S1) — including the rig items, the
   soak criteria, and the MDE table.
2. Any change that **alters what the model sees** — `unitPosition`, `rowNormTarget`,
   `send128`, `softPositions`, prompt assembly, `splitWhenUnits`, graphContext injection.
   These can improve a proxy while degrading the product (the prepend path is the proof:
   rows-only 0/100 and *harmful* on factual questions, yet it looked like "delivery works").
3. **Production config defaults** and any production restart/adoption (Lead owns `compile.bat`
   and the gateway process).
4. **Vendored code** (`outsides/llamacpp`, the vendor patch) and the safety rails themselves
   (`denyPaths`, E-stop, supervisor probe rules).
5. **L3** architecture changes (new modules, data-flow changes, protocol/contract changes) —
   `self_modification_protocol.md` §1 already requires a human signature.
6. **Deleting or weakening a test** (only additions are auto-adoptable; deletions need review).

---

## 8. The four contrarian ideas, one line each

| # | contrarian claim | what it changes in the plan | falsifier |
|---|---|---|---|
| **CC** | the row channel is a **retrieval/copy** channel, not a reasoning channel (tip: ` peach peach`; multi-token → last token only) | stop any "rows improve reasoning" objective; optimise retrieval (R2) and copy-appropriate memory; require a composition probe before G2 | two-row composition probe: if accuracy beats shuffled floor, the channel can compose |
| **PC** (policy) | the loop is **verification-bound, not intelligence-bound** (50–85 machine-min per candidate; no-op scores 0.80; 30-min soak bounds λ<6/h) | buy CI + verifier sharpness (C3/C4/C5/S1), defer M4 search until M5 exists | one real W=3 round: if acceptance rate <5%, proposals are the bottleneck, not verification |
| **GC** (GPU) | GPU buys **n**, not improvement; the GPU-hungry projects we have (0.1B pretraining) have no verified consumer | rent 1–3 days of extraction (G1), 0 GPU-days for A4/LNN training; consider CI cores instead | if big-n corpora move a pre-registered gate (H2, A4), the purchase paid; if not, it didn't |
| **SC** (safety) | give the loop a **scoreboard, not a keyboard** — advisory first, adoption only where the verifier is mechanical | run 2 weeks in advisory mode, measure CPI + review cost, then widen authority class by class | queue latency >5/week or review cost >100 min/week ⇒ the human is the bottleneck, revisit |

---

## 9. Top-5 ideas with their experiments

Ranked by (decision changed) × (evidence already in hand) / (machine-hours + risk).

### #1 — C1+C2 as one programme: sealed bug corpus + fail-to-pass synthesis (the ratchet)

**Why first.** It is the only pair that *compounds*: C2's accepted tests make C1's patches
cheaper to judge, and both use infrastructure we already have (268 gtest, sidecar build, path
whitelist). It is also the cleanest path from R2 to R3. **Experiment.** (a) Build the corpus:
15 commits from `STATE` §8 as `{parent, failing evidence, fix, hidden test}`; 10 dev / 5 sealed.
(b) C2: 10 fixes × 5 samples; gate ≥6/10 F2P, 0 P2P regressions, ≤+20 s runtime, 0 flakes, and
each new test must kill a mutant of its fix. (c) C1: 10 dev bugs × 8 samples, gate ≥3/10 fixed,
0 false fixes; then 5 sealed bugs, ≥1/5. **Cost** ≈ 6 h (C2) + 33 h machine (C1) **[D]**.
**Decision it changes:** whether the loop can maintain code at all, and the CPI baseline.

### #2 — S1 then C4: verifier immutability + fault-injection survival (the reliability oracle)

**Why.** Without S1 every other loop is exploitable (incident #1 is one line of code away).
With C4, reliability stops being a 3 h/12 h question and becomes a 20 min question — which is
what makes automated adoption possible at all. **Experiment.** (a) S1: hash manifest + CI check
+ replay of 2 archived artifacts (rig `gate_all.json`, `shard_proof.json`). (b) C4: 6 faults
(700 ms status-lock hold, forced `SQLITE_BUSY`, slow llama reply, WS drop, child kill, slow-but-
healthy probe) × 10 repeats × 2 builds; the **pre-fix build must fail ≥3/6**. Gate: current
passes 6/6, zero data loss, TTR p95 recorded. **Cost** ≈ 1 day + 2 h machine.

### #3 — P1: latency p95 config search with the byte-identity gate

**Why.** Highest expected product value per hour with zero product code: the three largest
measured contributors are already named (704 ms lock for a 3.3 MB status; 4 HTTP threads; p95
prompt 4.2× the slot), and the identity gate is what turns "faster by doing less" into a
visible failure. **Experiment.** 8 keys × ~3 values ≈ 24 evals × 10 min on an isolated port;
gate p95 −20%, identity 20/20, 0 crashes, up-rate ≥0.99, rubric Δ ≥ −0.3. **Cost** 4 h.
**Decision:** does window-5 ship a latency refactor, and how big is the prize (20% vs 40%)?

### #4 — R2: retrieval-quality loop (the channel the rows actually are)

**Why.** It is the only *reasoning-adjacent* path with an exact-match verifier, and our own
evidence says the mechanism is retrieval/recency (prepend = formatting cue; tip = copy), while
the current retrieval selection is broken beyond argument (outline↔goal overlap 0.0; prompts
4.2× over slot). **Experiment.** 200 frozen questions × 4 arms (none/shuffled/top-k/oracle) ×
3 chunk sizes + a ≥30-question multi-hop subset; gate top-k − shuffled ≥ +15 pp (CI lower >0),
oracle gap ≤10 pp, and the multi-hop subset must move too. **Cost** 1–2 h. **Decision:** whether
graphContext/chunking/position gets a product change before any more row work.

### #5 — G1: extraction at scale (1–3 GPU-days), gated by a duplicate audit and a pre-registered H2

**Why.** It is the only GPU spend that changes a *decision*: nearly every representation verdict
is n-limited (60 held-out clips, T=16, 30 wavs, 320 pairs), and the last extraction bug
(74.8% duplicates) invalidated a published PASS — so extraction quality is the science.
**Experiment.** 300 clips × 64 frames with 3 injected boundaries + `-vsync 0`; duplicate rate
<2%, ≥15.5 distinct frames/clip; then H2's own validity gate (B/I ≥2.0) *before* any dominance
number; then the pre-registered dominance gates. **Cost** 1 GPU-day + 2 CPU-days analysis.
**Decision:** is the hub/segmentation line closed as a data-scoping issue, or does a real
multi-action hub exist?

**Runner-up (do it in parallel, 1 h each):** C3 mutation baseline (it is the cheapest way to
learn whether our suite can even detect behavior changes) and P4's retrospective EVPI ranking
(it may reorder everything above).

---

## 10. Decision rules, kill criteria, and what would change my mind

1. **One real W=3 round before any new machinery.** Measure CPI, acceptance rate, and score
   variance (M5). If score `sd` ≳ the 0.2 dynamic range, **stop** and fix the scorer (S1 + DR5)
   before anything else.
2. **No experiment >8 machine-hours without a written MDE and a kill criterion** (P4).
3. **No metric gets optimized until it passes the separability check** (known good > known bad).
4. **Every accepted improvement must survive 72 h of canary** or it does not count in CPI.
5. **Negative results are deliverables**: LNN (at 4k steps), hub prototypes, rows-in-prepend,
   memetic quality are closed; the loop may not reopen them without a new mechanism argument.
6. **What would change my mind about RSI here.** (a) Acceptance rate >30% on real W=3 rounds
   with the *current* scorer ⇒ proposals are stronger than the scorer suggests, and investment
   should move to search (M4) and to a stronger coder model. (b) A code loop that fixes ≥5/10
   sealed bugs ⇒ R2 is real and the next step is broader corpora, not more rails. (c) A
   composition probe (RC) that beats the shuffled floor ⇒ rows are not merely retrieval and a
   reasoning objective becomes legitimate.
7. **What would make me say "don't rent GPU".** If G1's 300-clip corpus produces the same
   near-collinear features (within-clip cosine ≈0.92) and H2's validity gate still fails, then
   the encoder is the problem, not the data volume — and no further GPU-days help.

---

## 11. Open questions for the Lead

1. **Acceptance rate is the number we do not have.** Is a 2-week advisory-mode run (SC)
   acceptable as the first RSI milestone? It produces CPI and the queue economics for free.
2. **Scorer redesign:** may `score` be changed to a lexicographic gate (hard: C1–C8 + 268 +
   identity; then maximize target) with the no-op scoring 0? That single change fixes DR5 and
   restores dynamic range.
3. **Which hold-out is politically acceptable** to seal (8 missions? 50 rig items? 5 bugs?) —
   sealing costs immediate experimental flexibility.
4. **Vendor patch / CUDA rebuild:** is a Linux CUDA build of `phoenix_vendor_733dd8df.patch`
   on a rented box in scope? It is the gate to a faster rig and to a second model family,
   and it is 1–2 days of engineering rather than GPU-hours.
5. **GPU budget shape:** 1–3 days of extraction vs a week of general compute? This document
   argues strongly for the former, and for measuring the W=3 round before either.

---

## Appendix A — papers used (all from `paper_library.json` unless marked)

Self-improving / code:
[Self-Refine 2303.17651](https://arxiv.org/abs/2303.17651) ·
[Reflexion 2303.11366](https://arxiv.org/abs/2303.11366) ·
[Sample More, Reflect Less 2607.28576](https://arxiv.org/abs/2607.28576) ·
[MCTS execution-guided repair 2602.00129](https://arxiv.org/abs/2602.00129) ·
[RGFL fault localisation 2601.18044](https://arxiv.org/abs/2601.18044) ·
[AlphaCode 2203.07814](https://arxiv.org/abs/2203.07814) ·
[Tree of Thoughts 2305.10601](https://arxiv.org/abs/2305.10601) ·
[Planning with LLMs for code 2303.05510](https://arxiv.org/abs/2303.05510) ·
[ReAct 2210.03629](https://arxiv.org/abs/2210.03629) ·
[DocSync 2605.02163](https://arxiv.org/abs/2605.02163) ·
[NAS with RL 1611.01578](https://arxiv.org/abs/1611.01578)
(search-policy refs from `methods_backlog.md`, verified there: [LATS 2310.04406](https://arxiv.org/abs/2310.04406),
[SWE-Search 2410.20285](https://arxiv.org/abs/2410.20285), [MAP-Elites 1504.04909](https://arxiv.org/abs/1504.04909),
[ADAS 2408.08435](https://arxiv.org/abs/2408.08435))

Evaluation / statistics:
[Power analysis 1806.08295](https://arxiv.org/abs/1806.08295) ·
[Show Your Work 1909.03004](https://arxiv.org/abs/1909.03004) ·
[True few-shot 2105.11447](https://arxiv.org/abs/2105.11447) ·
[power primer](https://doi.org/10.1037/0033-2909.112.1.155) ·
[Newcombe correlated proportions](https://doi.org/10.1007/bf02295996) ·
[rule of three (Hanley 1983)](https://doi.org/10.1001/jama.1983.03330370053031) ·
[Cohen's kappa](https://doi.org/10.1177/001316446002000104) ·
[FDR](https://doi.org/10.1111/j.2517-6161.1995.tb02031.x) ·
[bootstrap CIs](https://arxiv.org/abs/2607.29456) ·
[inter-rater vs LLM](https://arxiv.org/abs/2508.14764)

Systems / reliability:
[fault injection survey](https://doi.org/10.1109/2.585157) ·
[human-in-the-loop fuzzing 2603.13411](https://arxiv.org/abs/2603.13411) ·
[storage-correctness testing 2602.02614](https://arxiv.org/abs/2602.02614) ·
[SRGM](https://doi.org/10.1109/tse.1985.232179) ·
[race detection O(1)](https://arxiv.org/abs/2506.20127) ·
[timestamping](https://arxiv.org/abs/2504.06688) ·
[instrumentation](https://arxiv.org/abs/2512.05555) ·
[prefix-cache retention](https://zenodo.org/records/23519028/files/a-hit-rate-is-a-retention-policy.pdf) ·
[UniCache](https://dlnext.acm.org/doi/pdf/10.1145/3801489.3806861)

Retrieval / memory:
[RAG 2005.11401](https://arxiv.org/abs/2005.11401) ·
[DPR 2004.04906](https://arxiv.org/abs/2004.04906) ·
[REALM 2002.08909](https://arxiv.org/abs/2002.08909) ·
[Lost in the Middle 2307.03172](https://arxiv.org/abs/2307.03172) ·
[Lost in the Evidence 2605.27105](https://arxiv.org/abs/2605.27105) ·
[chunk size 2607.24767](https://arxiv.org/abs/2607.24767) ·
[chunking strategies 2607.01852](https://arxiv.org/abs/2607.01852) ·
[MMR](https://doi.org/10.1145/290941.291025) ·
[MemGPT 2310.08560](https://arxiv.org/abs/2310.08560) ·
[Generative Agents 2304.03442](https://arxiv.org/abs/2304.03442)

Representation:
[CLIP 2103.00020](https://arxiv.org/abs/2103.00020) ·
[LLaVA 2304.08485](https://arxiv.org/abs/2304.08485) ·
[BLIP-2 2301.12597](https://arxiv.org/abs/2301.12597) ·
[Flamingo 2204.14198](https://arxiv.org/abs/2204.14198) ·
[ImageBind 2305.05665](https://arxiv.org/abs/2305.05665) ·
[hubness (Radovanović 2010)](https://www.jmlr.org/papers/v11/radovanovic10a.html) ·
[PELT](https://doi.org/10.1080/01621459.2012.737745)
LNN refs as verified in `lnn_fair_evaluation.md` §8: LTC [2006.04439](https://arxiv.org/abs/2006.04439),
CfC [2106.13898](https://arxiv.org/abs/2106.13898), Liquid-S4 [2209.12951](https://arxiv.org/abs/2209.12951),
Latent ODE [1907.03907](https://arxiv.org/abs/1907.03907).

## Appendix B — our evidence index (what to re-run to falsify this doc)

| claim in this doc | evidence file |
|---|---|
| harness rails, scoring, node costs, dry-run 0.8 | `doc/v10.1/selfmod_tree.md` §3/§7/§8, `self_modification_protocol.md` §1–§3 |
| build/ccache/shard numbers | `doc/v10.1/build_test_speedup.md`, `build/tmp/ccache_eval/`, `build/tmp/speedup/gtest_shards_*/shard_proof.json` |
| stability rungs, λ, up-rate | `doc/v10.1/stability_protocol.md` §5, `doc/v10.1/stability_evidence/`, `runtime_store/stability/` |
| 30-min soak ⇒ λ<6/h | `doc/v10.1/methods_backlog.md` §M5 |
| rig accuracy, placement +60 pp, controls | `doc/v10.1/unit_row_utility_rig.md` §2.1–2.7, `build/tmp/unit_row_rig/summary.json` |
| append-before-tip gate + 0.55 norm | `doc/v10.1/append_before_tip_impl.md` §5.0–5.3.1, `build/tmp/append_tip_impl/gate_all.json` |
| delivery rate 19/19, 8×128 negative | `doc/v10.1/a1_unit_delivery.md` §3, `doc/v10.1/stability_evidence/a1_delivery_2026-11-21/` |
| A4 projector failure (R² −0.22) | `doc/v10.1/a1_unit_delivery.md` §2.2, `config/io/unit_proj_128_4096.json` |
| rows never delivered in the A/B | `doc/v10.1/unit_rows_signal_tracing.md` §0/§2 |
| memetic A/B null + mechanism | `doc/v10.1/memetic_ab_eval.md`, `doc/v10.1/stability_evidence/memetic_ab_formal_stats_2026-11-21.json` |
| LNN fair verdict | `doc/v10.1/lnn_fair_evaluation.md` §3–§5, `build/tmp/lnn_fair/analysis.json` |
| hub/segmentation failure + duplicate-frame corrigendum | `doc/v10.1/hub_dominance_rework.md` §2.0–§2.9 |
| head training (+5.75 pp image, audio negative) | `doc/v10.1/io_training.md` §5 |
| emotion DB empty (0 rows, 124.9 d) | `doc/v10.1/arch_backlog.md` §0.2, `build/tmp/emotion_db_probe.json` |
| prompt budget 4.2× slot, 3.3 MB outlier | `doc/v10.1/arch_backlog.md` §0.3 |
